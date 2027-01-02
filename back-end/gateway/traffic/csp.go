package traffic

import (
	"encoding/json"
	"log"
	"mime"
	"net/http"
	"sync"
	"time"
)

// Log only the first occurrence of each directive per minute. Reports may
// include private URLs, queries and snippets. Never log or store raw reports.
type cspSampler struct {
	mu     sync.Mutex
	last   map[string]int64
	second int64
	hits   int
}

func (s *cspSampler) receive(w http.ResponseWriter, r *http.Request, _ map[string]string) {
	w.WriteHeader(http.StatusNoContent)
	kind, _, err := mime.ParseMediaType(r.Header.Get("Content-Type"))
	if err != nil || kind != "application/csp-report" ||
		(r.Header.Get("Origin") != "https://san11pk.org" && r.Header.Get("Sec-Fetch-Site") != "same-origin") {
		return
	}
	now := time.Now().Unix()
	s.mu.Lock()
	if s.second != now {
		s.second, s.hits = now, 0
	}
	s.hits++
	over := s.hits > 10
	s.mu.Unlock()
	if over {
		return
	}
	var report struct {
		Body struct {
			Directive string `json:"effective-directive"`
		} `json:"csp-report"`
	}
	if json.NewDecoder(http.MaxBytesReader(w, r.Body, 8192)).Decode(&report) != nil {
		return
	}
	key := report.Body.Directive
	switch key {
	case "script-src", "script-src-elem", "script-src-attr", "img-src", "style-src",
		"style-src-elem", "font-src", "connect-src", "frame-src", "object-src",
		"form-action", "base-uri", "media-src", "worker-src", "default-src":
	default:
		return
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.last == nil {
		s.last = make(map[string]int64)
	}
	if now-s.last[key] >= 60 {
		s.last[key] = now
		log.Print("CSP report-only directive=", key)
	}
}
