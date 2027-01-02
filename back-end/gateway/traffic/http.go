package traffic

import (
	"context"
	"encoding/json"
	"io"
	"log"
	"net/http"
	"net/netip"
	"os"
	"regexp"
	"strings"
	"sync"
	"time"

	"github.com/grpc-ecosystem/grpc-gateway/v2/runtime"
	"github.com/phuslu/iploc"
)

type AdminCheck func(context.Context, string) bool

type handler struct {
	*store
	admin  AdminCheck
	mu     sync.Mutex
	second int64
	hits   int
}

var pagePattern = regexp.MustCompile(`^/(categories/[1-4](/packages/[1-9][0-9]{0,6})?|discussion|articles|search|other)$`)
var bot = regexp.MustCompile(`(?i)bot|crawler|spider|headless|preview|lighthouse|curl|wget`)

func Register(mux *runtime.ServeMux, file string, admin AdminCheck) {
	s, err := open(file)
	if err != nil {
		// An unavailable analytics volume must never take down the application.
		log.Print("traffic storage unavailable")
		return
	}
	h := &handler{store: s, admin: admin}
	mux.HandlePath("POST", "/_traffic/csp", new(cspSampler).receive)
	mux.HandlePath("POST", "/_traffic/view", h.view)
	mux.HandlePath("GET", "/_traffic/report", h.report)
}

// Bound write pressure independently of the rest of the gateway.
func (h *handler) allowed(now time.Time) bool {
	h.mu.Lock()
	defer h.mu.Unlock()
	if now.Unix() != h.second {
		h.hits = 0
		h.second = now.Unix()
	}
	h.hits++
	return h.hits <= 30
}

func (h *handler) view(w http.ResponseWriter, r *http.Request, _ map[string]string) {
	w.Header().Set("Cache-Control", "no-store")
	if r.Header.Get("Origin") != "https://san11pk.org" || r.Header.Get("Sec-Fetch-Site") == "cross-site" {
		w.WriteHeader(http.StatusForbidden)
		return
	}
	ua := r.UserAgent()
	if r.Header.Get("DNT") == "1" || r.Header.Get("Sec-GPC") == "1" || ua == "" || len(ua) > 512 || bot.MatchString(ua) {
		w.WriteHeader(http.StatusNoContent)
		return
	}
	// Caddy overwrites the header using the connected peer. Never trust XFF supplied by the browser.
	ip, err := netip.ParseAddr(r.Header.Get("X-Traffic-Address"))
	if err != nil {
		w.WriteHeader(http.StatusBadRequest)
		return
	}
	ip = ip.Unmap()
	page, err := io.ReadAll(http.MaxBytesReader(w, r.Body, 64))
	if err != nil || !pagePattern.Match(page) {
		w.WriteHeader(http.StatusBadRequest)
		return
	}
	now := time.Now()
	if !h.allowed(now) {
		w.WriteHeader(http.StatusTooManyRequests)
		return
	}
	country := "ZZ"
	if ip.IsGlobalUnicast() && !ip.IsPrivate() {
		if code := iploc.IPCountry(ip); len(code) == 2 && code != "--" {
			country = code
		}
	}
	device := "desktop"
	if strings.Contains(ua, "Mobile") || strings.Contains(ua, "Android") || strings.Contains(ua, "iPad") {
		device = "mobile"
	}
	ctx, cancel := context.WithTimeout(r.Context(), time.Second)
	defer cancel()
	if h.add(ctx, now, h.bucket(ip, ua), string(page), device, country) != nil {
		w.WriteHeader(http.StatusServiceUnavailable)
		return
	}
	w.WriteHeader(http.StatusNoContent)
}

func (h *handler) report(w http.ResponseWriter, r *http.Request, _ map[string]string) {
	w.Header().Set("Cache-Control", "private, no-store")
	ctx, cancel := context.WithTimeout(r.Context(), 3*time.Second)
	defer cancel()
	sid := r.Header.Get("sid")
	if sid == "" || len(sid) > 512 || !h.admin(ctx, sid) {
		w.WriteHeader(http.StatusForbidden)
		return
	}
	now := time.Now()
	data, err := h.read(ctx, now)
	if err != nil {
		w.WriteHeader(http.StatusServiceUnavailable)
		return
	}
	w.Header().Set("Content-Type", "application/json")
	data.Downloads = readDownloads(ctx, os.Getenv("DOWNLOAD_DB"), now)
	json.NewEncoder(w).Encode(data)
}
