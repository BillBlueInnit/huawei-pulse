ALTER TABLE settings RENAME TO previous_settings;
CREATE TABLE settings (
 id INTEGER PRIMARY KEY CHECK (id=1),
 poll_interval_seconds INTEGER NOT NULL CHECK (poll_interval_seconds BETWEEN 60 AND 86400),
 paused INTEGER NOT NULL DEFAULT 0 CHECK (paused IN (0,1))
);
INSERT INTO settings SELECT id,poll_interval_seconds,paused FROM previous_settings;
DROP TABLE previous_settings;
ALTER TABLE state ADD COLUMN scanned REAL;
ALTER TABLE state ADD COLUMN wide_scan REAL;
UPDATE state SET scanned=succeeded,wide_scan=wide;
