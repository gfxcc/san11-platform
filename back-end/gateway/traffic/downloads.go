package traffic

import (
	"context"
	"database/sql"
	"os"
	"time"
)

type downloadDay struct {
	Day       string `json:"day"`
	Web       int64  `json:"web"`
	Gateway   int64  `json:"gateway"`
	Other     int64  `json:"other"`
	Bytes     int64  `json:"bytes"`
	External  int64  `json:"external"`
	Estimated int64  `json:"estimated"`
	Unknown   int64  `json:"unknown"`
	Alert     bool   `json:"alert"`
}

// The backend owns the shared aggregate. A missing database before the first
// download is normal. An unreadable report must not hide page analytics.
func readDownloads(ctx context.Context, file string, now time.Time) []downloadDay {
	if file == "" {
		return nil
	}
	if _, err := os.Stat(file); os.IsNotExist(err) {
		return []downloadDay{}
	}
	db, err := sql.Open("sqlite3", "file:"+file+"?mode=ro&_busy_timeout=100")
	if err != nil {
		return nil
	}
	defer db.Close()
	now = now.In(beijing)
	rows, err := db.QueryContext(ctx, `SELECT day,web,gateway,other,bytes,external,estimated,unknown,alert
		FROM download_days WHERE day BETWEEN ? AND ? ORDER BY day DESC`,
		now.AddDate(0, 0, -29).Format(time.DateOnly), now.Format(time.DateOnly))
	if err != nil {
		return nil
	}
	defer rows.Close()
	days := []downloadDay{}
	for rows.Next() {
		var d downloadDay
		if rows.Scan(&d.Day, &d.Web, &d.Gateway, &d.Other, &d.Bytes, &d.External, &d.Estimated, &d.Unknown, &d.Alert) != nil {
			return nil
		}
		days = append(days, d)
	}
	if rows.Err() != nil {
		return nil
	}
	return days
}
