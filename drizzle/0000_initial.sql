PRAGMA foreign_keys = ON;
--> statement-breakpoint

CREATE TABLE IF NOT EXISTS players (
  id TEXT PRIMARY KEY,
  email_hash TEXT NOT NULL UNIQUE,
  callsign TEXT NOT NULL,
  callsign_lc TEXT NOT NULL UNIQUE,
  xp INTEGER NOT NULL DEFAULT 0,
  equipped TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  last_seen INTEGER NOT NULL
);
--> statement-breakpoint

CREATE TABLE IF NOT EXISTS attempts (
  id TEXT PRIMARY KEY,
  player_id TEXT NOT NULL REFERENCES players(id),
  mode TEXT NOT NULL,
  date TEXT NULL,
  seed INTEGER NOT NULL,
  hero TEXT NOT NULL,
  started_at INTEGER NOT NULL,
  used_at INTEGER NULL,
  first_daily INTEGER NOT NULL CHECK (first_daily IN (0,1))
);
--> statement-breakpoint
CREATE INDEX IF NOT EXISTS idx_attempts_player_started ON attempts(player_id, started_at);
--> statement-breakpoint
CREATE INDEX IF NOT EXISTS idx_attempts_player_date ON attempts(player_id, mode, date);
--> statement-breakpoint
CREATE UNIQUE INDEX IF NOT EXISTS idx_attempts_first_daily ON attempts(player_id, date) WHERE first_daily = 1;
--> statement-breakpoint

CREATE TABLE IF NOT EXISTS quotas (
  key TEXT NOT NULL,
  day TEXT NOT NULL,
  n INTEGER NOT NULL,
  PRIMARY KEY (key, day)
);
--> statement-breakpoint

CREATE TABLE IF NOT EXISTS matches (
  id TEXT PRIMARY KEY,
  player_id TEXT NOT NULL,
  mode TEXT NOT NULL,
  date TEXT NULL,
  seed INTEGER NOT NULL,
  hero TEXT NOT NULL,
  placement INTEGER NOT NULL,
  eggs INTEGER NOT NULL,
  kills INTEGER NOT NULL,
  duration REAL NOT NULL,
  score INTEGER NOT NULL,
  xp_gained INTEGER NOT NULL,
  version TEXT NOT NULL,
  counted INTEGER NOT NULL,
  created_at INTEGER NOT NULL,
  FOREIGN KEY (player_id) REFERENCES players(id)
);
--> statement-breakpoint

CREATE INDEX IF NOT EXISTS idx_matches_player_created
  ON matches(player_id, created_at);
--> statement-breakpoint
CREATE INDEX IF NOT EXISTS idx_matches_player_date
  ON matches(player_id, date);
--> statement-breakpoint

CREATE TABLE IF NOT EXISTS daily_scores (
  date TEXT NOT NULL,
  player_id TEXT NOT NULL,
  score INTEGER NOT NULL,
  match_id TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  PRIMARY KEY (date, player_id),
  FOREIGN KEY (player_id) REFERENCES players(id),
  FOREIGN KEY (match_id) REFERENCES matches(id)
);
--> statement-breakpoint

CREATE INDEX IF NOT EXISTS idx_daily_scores_date_rank
  ON daily_scores(date, score DESC, created_at ASC);
--> statement-breakpoint

CREATE TABLE IF NOT EXISTS unlocks (
  player_id TEXT NOT NULL,
  item TEXT NOT NULL,
  at INTEGER NOT NULL,
  PRIMARY KEY (player_id, item),
  FOREIGN KEY (player_id) REFERENCES players(id)
);
--> statement-breakpoint

CREATE TABLE IF NOT EXISTS events (
  id TEXT PRIMARY KEY,
  event_id TEXT NOT NULL,
  network_key TEXT NULL,
  type TEXT NOT NULL,
  ts INTEGER NOT NULL,
  day TEXT NOT NULL,
  session_id TEXT NOT NULL,
  anon_id TEXT NOT NULL,
  player_id TEXT NULL,
  props TEXT NULL,
  received_at INTEGER NOT NULL,
  FOREIGN KEY (player_id) REFERENCES players(id)
);
--> statement-breakpoint

CREATE INDEX IF NOT EXISTS idx_events_anon_ts ON events(anon_id, ts);
--> statement-breakpoint
CREATE INDEX IF NOT EXISTS idx_events_session ON events(session_id);
--> statement-breakpoint

CREATE UNIQUE INDEX IF NOT EXISTS idx_events_dedup ON events(anon_id, event_id);
--> statement-breakpoint
CREATE INDEX IF NOT EXISTS idx_events_anon_day ON events(anon_id, day);
--> statement-breakpoint

-- Ignore retries before checking quotas; an already accepted event always stays retryable.
CREATE TRIGGER IF NOT EXISTS events_quota_check BEFORE INSERT ON events
WHEN NOT EXISTS (SELECT 1 FROM events WHERE anon_id = NEW.anon_id AND event_id = NEW.event_id)
BEGIN
  SELECT CASE WHEN COALESCE((SELECT n FROM quotas WHERE key = 'anon:' || NEW.anon_id
    AND day = strftime('%Y-%m-%d', NEW.received_at / 1000, 'unixepoch')),0) >= 300
    THEN RAISE(ABORT, 'event_quota') END;
  SELECT CASE WHEN NEW.type = 'match_start' AND COALESCE((SELECT n FROM quotas
    WHERE key = 'session:' || NEW.session_id AND day = ''),0) >= 60
    THEN RAISE(ABORT, 'event_quota') END;
  SELECT CASE WHEN NEW.network_key IS NOT NULL AND COALESCE((SELECT n FROM quotas
    WHERE key = 'network:' || NEW.network_key
    AND day = strftime('%Y-%m-%d', NEW.received_at / 1000, 'unixepoch')),0) >= 5000
    THEN RAISE(ABORT, 'event_quota') END;
END;
--> statement-breakpoint

CREATE TRIGGER IF NOT EXISTS events_quota_count AFTER INSERT ON events
BEGIN
  INSERT INTO quotas(key,day,n) VALUES ('anon:' || NEW.anon_id,
    strftime('%Y-%m-%d', NEW.received_at / 1000, 'unixepoch'),1)
    ON CONFLICT(key,day) DO UPDATE SET n = n + 1;
  INSERT INTO quotas(key,day,n) SELECT 'session:' || NEW.session_id,'',1 WHERE NEW.type = 'match_start'
    ON CONFLICT(key,day) DO UPDATE SET n = n + 1;
  INSERT INTO quotas(key,day,n) SELECT 'network:' || NEW.network_key,
    strftime('%Y-%m-%d', NEW.received_at / 1000, 'unixepoch'),1 WHERE NEW.network_key IS NOT NULL
    ON CONFLICT(key,day) DO UPDATE SET n = n + 1;
END;
