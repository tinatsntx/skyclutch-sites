-- Run once on an existing pre-hardening database, before applying schema.sql.
-- Fresh databases use schema.sql directly. Legacy ids become their dedup ids.
ALTER TABLE events ADD COLUMN event_id TEXT;
ALTER TABLE events ADD COLUMN network_key TEXT;
UPDATE events SET event_id = id;

CREATE TABLE IF NOT EXISTS quotas (
  key TEXT NOT NULL,
  day TEXT NOT NULL,
  n INTEGER NOT NULL,
  PRIMARY KEY (key, day)
);
INSERT INTO quotas(key,day,n)
  SELECT 'anon:' || anon_id,strftime('%Y-%m-%d', received_at / 1000, 'unixepoch'),COUNT(*)
  FROM events GROUP BY anon_id,strftime('%Y-%m-%d', received_at / 1000, 'unixepoch');
INSERT INTO quotas(key,day,n)
  SELECT 'session:' || session_id,'',COUNT(*) FROM events
  WHERE type = 'match_start' GROUP BY session_id;
-- No historical network counters: raw IPs were never stored.
