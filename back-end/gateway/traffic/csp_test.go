package traffic

import (
	"bytes"
	"log"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestReportsAreSampledAndRedacted(t *testing.T) {
	var output bytes.Buffer
	defer log.SetOutput(log.Writer())
	log.SetOutput(&output)
	var sampler cspSampler
	for _, directive := range []string{"unexpected", "script-src", "script-src"} {
		body := `{"csp-report":{"effective-directive":"` + directive + `","document-uri":"private-url"}}`
		req := httptest.NewRequest("POST", "/_traffic/csp", strings.NewReader(body))
		req.Header.Set("Content-Type", "application/csp-report")
		req.Header.Set("Origin", "https://san11pk.org")
		w := httptest.NewRecorder()
		sampler.receive(w, req, nil)
		if w.Code != 204 {
			t.Fatal(w.Code)
		}
	}
	if strings.Count(output.String(), "script-src") != 1 ||
		strings.Contains(output.String(), "private") || strings.Contains(output.String(), "unexpected") {
		t.Fatal("expected only one sanitized directive sample")
	}
}
