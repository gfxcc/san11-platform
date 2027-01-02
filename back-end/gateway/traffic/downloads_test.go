package traffic

import (
	"context"
	"database/sql"
	"path/filepath"
	"testing"
	"time"
)

func TestReadDownloadDays(t *testing.T) {
	file := filepath.Join(t.TempDir(), "daily.db")
	ctx := context.Background()
	now := time.Date(2026, 12, 31, 16, 0, 0, 0, time.UTC)
	if readDownloads(ctx, file, now) == nil {
		t.Fatal("no downloads yet should be an empty report")
	}
	db, err := sql.Open("sqlite3", file)
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	_, err = db.Exec(`CREATE TABLE download_days(day TEXT, web INTEGER, gateway INTEGER, other INTEGER,
		bytes INTEGER, external INTEGER, estimated INTEGER, unknown INTEGER, alert INTEGER);
		INSERT INTO download_days VALUES('2027-01-01',2,4,1,8589934592,0,0,0,1),
		('2026-12-02',1,0,0,0,1,0,0,0)`)
	if err != nil {
		t.Fatal(err)
	}
	days := readDownloads(ctx, file, now)
	if len(days) != 1 || days[0].Bytes != 8589934592 || days[0].Gateway != 4 || !days[0].Alert {
		t.Fatalf("invalid report: %+v", days)
	}
}
