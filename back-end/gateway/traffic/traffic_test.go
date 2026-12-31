package traffic

import (
	"context"
	"net/http/httptest"
	"net/netip"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/grpc-ecosystem/grpc-gateway/v2/runtime"
)

func TestDailyAndRollingVisitors(t *testing.T) {
	ctx := context.Background()
	file := filepath.Join(t.TempDir(), "traffic.db")
	s, err := open(file)
	if err != nil {
		t.Fatal(err)
	}
	defer s.db.Close()
	start := time.Date(2026, 12, 1, 15, 59, 0, 0, time.UTC)
	add := func(now time.Time, id uint16) {
		if err := s.add(ctx, now, id, "/search", "desktop", "CN"); err != nil {
			t.Fatal(err)
		}
	}
	read := func(now time.Time) report {
		r, err := s.read(ctx, now)
		if err != nil {
			t.Fatal(err)
		}
		return r
	}
	if r := read(start); len(r.Days) != 0 || r.CompleteViews != nil {
		t.Fatalf("empty: %+v", r)
	}
	add(start, 1)
	add(start, 1)
	midnight := start.Add(time.Minute)
	add(midnight, 1)
	add(midnight, 65535)
	r := read(midnight)
	if len(r.Days) != 2 || r.Days[0].Visitors != 1 || r.Days[1].Visitors != 2 || r.Visitors != 2 || r.Views != 4 || r.Today != "2026-12-02" {
		t.Fatalf("distinct: %+v", r)
	}
	for i := 2; i <= 30; i++ {
		add(start.AddDate(0, 0, i), 1)
	}
	if r := read(start.AddDate(0, 0, 30)); r.CompleteViews != nil {
		t.Fatal("included launch day")
	}
	day31 := start.AddDate(0, 0, 31)
	add(day31, 1)
	r = read(day31)
	if r.Visitors != 1 || r.Views != 30 || r.CompleteViews == nil || *r.CompleteViews != 31 || r.Totals["pages"]["/search"] != 30 {
		t.Fatalf("rolling: %+v", r)
	}
	var n int
	if err := s.db.QueryRow("SELECT COUNT(*) FROM days").Scan(&n); err != nil || n != 31 {
		t.Fatal(n, err)
	}
	other, err := open(file)
	if err != nil {
		t.Fatal(err)
	}
	defer other.db.Close()
	ip := netip.MustParseAddr("192.0.2.20")
	if other.bucket(ip, "ua") != s.bucket(ip, "ua") {
		t.Fatal("key changed on switch")
	}
}

func TestIngestionAndReportAccess(t *testing.T) {
	mux := runtime.NewServeMux()
	Register(mux, filepath.Join(t.TempDir(), "traffic.db"), func(_ context.Context, sid string) bool { return sid == "admin" })
	post := func(page, origin, ua, dnt, gpc string, want int) {
		t.Helper()
		r := httptest.NewRequest("POST", "/_traffic/view", strings.NewReader(page))
		r.Header.Set("Origin", origin)
		r.Header.Set("User-Agent", ua)
		r.Header.Set("X-Traffic-Address", "8.8.8.8")
		r.Header.Set("DNT", dnt)
		r.Header.Set("Sec-GPC", gpc)
		w := httptest.NewRecorder()
		mux.ServeHTTP(w, r)
		if w.Code != want {
			t.Fatalf("%s got %d want %d", page, w.Code, want)
		}
	}
	origin := "https://san11pk.org"
	post("/search", "https://example.org", "test", "", "", 403)
	for _, bad := range []string{"/users/21", "/search?query=secret", "/categories/1/packages/1#secret", strings.Repeat("x", 100)} {
		post(bad, origin, "test", "", "", 400)
	}
	post("/search", origin, "bot", "", "", 204)
	post("/search", origin, "test", "1", "", 204)
	post("/search", origin, "test", "", "1", 204)
	post("/categories/4/packages/23", origin, "test Mobile", "", "", 204)
	post("/discussion", origin, "test Mobile", "", "", 204)
	for _, sid := range []string{"", "regular", "admin"} {
		r := httptest.NewRequest("GET", "/_traffic/report", nil)
		r.Header.Set("sid", sid)
		w := httptest.NewRecorder()
		mux.ServeHTTP(w, r)
		if sid != "admin" {
			if w.Code != 403 || w.Body.Len() != 0 {
				t.Fatal("exposed report")
			}
			continue
		}
		body := w.Body.String()
		if w.Code != 200 || !strings.Contains(body, `"mobile":2`) || !strings.Contains(body, `"visitors":1`) || strings.Contains(body, "8.8.8.8") || strings.Contains(body, "test Mobile") || strings.Contains(body, "search") {
			t.Fatal(body)
		}
	}
}
