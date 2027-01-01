// Package traffic stores daily counts only. Visitor sketches are separate from
// the page, device and country totals. No visitor history can be queried.
package traffic

import (
	"context"
	"crypto/hmac"
	"crypto/rand"
	"crypto/sha256"
	"database/sql"
	"encoding/binary"
	"errors"
	"math"
	"math/bits"
	"net/netip"
	"time"

	_ "github.com/mattn/go-sqlite3"
)

const buckets = 65536

var beijing = time.FixedZone("UTC+8", 8*3600)

type store struct {
	db  *sql.DB
	key []byte
}

func open(file string) (*store, error) {
	db, err := sql.Open("sqlite3", file+"?_busy_timeout=500&_journal_mode=WAL&_txlock=immediate")
	if err != nil {
		return nil, err
	}
	db.SetMaxOpenConns(1)
	s := &store{db: db}
	if _, err = db.Exec(`
 CREATE TABLE IF NOT EXISTS config(id INTEGER PRIMARY KEY, secret BLOB NOT NULL, started TEXT);
 CREATE TABLE IF NOT EXISTS days(day TEXT PRIMARY KEY, views INTEGER NOT NULL, sketch BLOB NOT NULL);
 CREATE TABLE IF NOT EXISTS totals(day TEXT, dimension TEXT, label TEXT, views INTEGER NOT NULL,
   PRIMARY KEY(day,dimension,label));`); err == nil {
		key := make([]byte, 32)
		if _, err = rand.Read(key); err == nil {
			_, err = db.Exec("INSERT OR IGNORE INTO config VALUES(1,?,NULL)", key)
		}
		if err == nil {
			err = db.QueryRow("SELECT secret FROM config WHERE id=1").Scan(&s.key)
		}
	}
	if err != nil {
		db.Close()
		return nil, err
	}
	return s, nil
}

// A keyed 16-bit bucket, not a unique identifier. A different network or
// browser can split one person, and shared clients can look like one visitor.
func (s *store) bucket(ip netip.Addr, ua string) uint16 {
	h := hmac.New(sha256.New, s.key)
	h.Write(ip.AsSlice())
	h.Write([]byte(ua))
	return binary.BigEndian.Uint16(h.Sum(nil))
}

func (s *store) add(ctx context.Context, now time.Time, bucket uint16, page, device, country string) error {
	now = now.In(beijing)
	day := now.Format(time.DateOnly)
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()
	var sketch []byte
	err = tx.QueryRowContext(ctx, "SELECT sketch FROM days WHERE day=?", day).Scan(&sketch)
	if err == sql.ErrNoRows {
		if _, err = tx.ExecContext(ctx, "UPDATE config SET started=? WHERE started IS NULL", day); err != nil {
			return err
		}
		sketch = make([]byte, buckets/8)
		cutoff := now.AddDate(0, 0, -30).Format(time.DateOnly)
		for _, stmt := range []string{"DELETE FROM days WHERE day < ?", "DELETE FROM totals WHERE day < ?"} {
			if _, err = tx.ExecContext(ctx, stmt, cutoff); err != nil {
				return err
			}
		}
	} else if err != nil {
		return err
	}
	if len(sketch) != buckets/8 {
		return errors.New("invalid visitor sketch")
	}
	sketch[bucket/8] |= 1 << (bucket % 8)
	if _, err = tx.ExecContext(ctx, `INSERT INTO days VALUES(?,1,?)
 ON CONFLICT(day) DO UPDATE SET views=views+1,sketch=excluded.sketch`, day, sketch); err != nil {
		return err
	}
	for dimension, label := range map[string]string{"pages": page, "devices": device, "countries": country} {
		_, err = tx.ExecContext(ctx, `INSERT INTO totals VALUES(?,?,?,1)
 ON CONFLICT(day,dimension,label) DO UPDATE SET views=views+1`, day, dimension, label)
		if err != nil {
			return err
		}
	}
	return tx.Commit()
}

type daily struct {
	Day      string `json:"day"`
	Views    int    `json:"views"`
	Visitors int    `json:"visitors"`
}
type report struct {
	Downloads []downloadDay `json:"downloads"`
	Today    string                    `json:"today"`
	Days     []daily                   `json:"days"`
	Visitors int                       `json:"visitors"`
	Views    int                       `json:"views"`
	Totals   map[string]map[string]int `json:"totals"`
	// Only available after 30 full calendar days, excluding launch day and today.
	CompleteViews *int `json:"completeViews"`
}

// Estimate distinct visitors from the fraction of untouched buckets (linear counting).
func estimate(sketch []byte) int {
	used := 0
	for _, v := range sketch {
		used += bits.OnesCount8(v)
	}
	if used == buckets {
		return buckets
	}
	return int(math.Round(-buckets * math.Log1p(-float64(used)/buckets)))
}

func (s *store) read(ctx context.Context, now time.Time) (report, error) {
	now = now.In(beijing)
	r := report{Today: now.Format(time.DateOnly), Days: []daily{}, Totals: map[string]map[string]int{
		"pages": {}, "countries": {}, "devices": {},
	}}
	from := now.AddDate(0, 0, -29).Format(time.DateOnly)
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return r, err
	}
	defer tx.Rollback()
	rows, err := tx.QueryContext(ctx, "SELECT day,views,sketch FROM days WHERE day BETWEEN ? AND ? ORDER BY day", from, r.Today)
	if err != nil {
		return r, err
	}
	defer rows.Close()
	union := make([]byte, buckets/8)
	for rows.Next() {
		var d daily
		var b []byte
		if err = rows.Scan(&d.Day, &d.Views, &b); err != nil {
			return r, err
		}
		if len(b) != len(union) {
			return r, errors.New("invalid visitor sketch")
		}
		d.Visitors = estimate(b)
		r.Days = append(r.Days, d)
		r.Views += d.Views
		for i, v := range b {
			union[i] |= v
		}
	}
	if err = rows.Err(); err != nil {
		return r, err
	}
	r.Visitors = estimate(union)
	var full int
	err = tx.QueryRowContext(ctx, `SELECT SUM(views) FROM days WHERE day>=?1 AND day<?2 AND (SELECT started FROM config WHERE id=1)<?1 HAVING count(*)=30`, now.AddDate(0, 0, -30).Format(time.DateOnly), r.Today).Scan(&full)
	if err == nil {
		r.CompleteViews = &full
	} else if err != sql.ErrNoRows {
		return r, err
	}
	rows, err = tx.QueryContext(ctx, `SELECT dimension,label,sum(views) FROM totals WHERE day BETWEEN ? AND ? GROUP BY dimension,label ORDER BY 3 DESC,2`, from, r.Today)
	if err != nil {
		return r, err
	}
	defer rows.Close()
	for rows.Next() {
		var dimension, label string
		var count int
		if err = rows.Scan(&dimension, &label, &count); err != nil {
			return r, err
		}
		if labels := r.Totals[dimension]; labels != nil && len(labels) < 10 {
			labels[label] = count
		}
	}
	return r, rows.Err()
}
