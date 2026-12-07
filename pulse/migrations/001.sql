CREATE TABLE settings (
 id INTEGER PRIMARY KEY CHECK (id=1),
 poll_interval_seconds INTEGER NOT NULL CHECK (poll_interval_seconds BETWEEN 300 AND 86400),
 paused INTEGER NOT NULL DEFAULT 0 CHECK (paused IN (0,1))
);
CREATE TABLE state (
 id INTEGER PRIMARY KEY CHECK (id=1), session TEXT, verified REAL,
 attempted REAL, ended REAL, succeeded REAL, wide REAL,
 cooldown REAL NOT NULL DEFAULT 0, failures INTEGER NOT NULL DEFAULT 0,
 halted INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'disconnected'
);
INSERT INTO state(id) VALUES(1);
CREATE TABLE samples (
 key TEXT PRIMARY KEY, measured_ms INTEGER NOT NULL, bpm INTEGER NOT NULL CHECK (bpm BETWEEN 1 AND 255),
 unit TEXT NOT NULL DEFAULT 'bpm', source TEXT NOT NULL, device TEXT NOT NULL, raw_id TEXT,
 modified_ms INTEGER, first_seen REAL NOT NULL, updated REAL NOT NULL,
 quality TEXT NOT NULL DEFAULT 'valid_dynamic_point', coverage TEXT NOT NULL
);
CREATE INDEX sample_time ON samples(measured_ms DESC, key);
CREATE TABLE runs (
 id INTEGER PRIMARY KEY, trigger TEXT NOT NULL, started REAL NOT NULL, ended REAL,
 duration_ms INTEGER, window_start_ms INTEGER NOT NULL, window_end_ms INTEGER NOT NULL,
 status TEXT NOT NULL DEFAULT 'running', issues TEXT NOT NULL DEFAULT '[]',
 requests INTEGER NOT NULL DEFAULT 0, refreshes INTEGER NOT NULL DEFAULT 0,
 rows_seen INTEGER NOT NULL DEFAULT 0, valid INTEGER NOT NULL DEFAULT 0,
 inserted INTEGER NOT NULL DEFAULT 0, updated INTEGER NOT NULL DEFAULT 0
);

