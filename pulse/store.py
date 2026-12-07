import json
from contextlib import asynccontextmanager
from pathlib import Path

import aiosqlite


class Store:
    def __init__(self, directory):
        self.path = directory / "pulse.db"

    @asynccontextmanager
    async def connection(self, write=False):
        async with aiosqlite.connect(self.path, timeout=10) as db:
            db.row_factory = aiosqlite.Row
            if write:
                await db.execute("BEGIN IMMEDIATE")
            yield db
            if write:
                await db.commit()

    async def initialize(self, interval, now):
        migrations = sorted(Path(__file__).with_name("migrations").glob("*.sql"))
        async with self.connection() as db:
            await db.execute("PRAGMA journal_mode=WAL")
            version = (await db.execute_fetchall("PRAGMA user_version"))[0][0]
            if version > len(migrations):
                raise RuntimeError("Database schema is newer than this service")
            for number, file in enumerate(migrations, 1):
                if number > version:
                    await db.executescript("BEGIN IMMEDIATE;\n" + file.read_text(encoding="utf8")
                                           + f"\nPRAGMA user_version={number};\nCOMMIT;")
        async with self.connection(True) as db:
            await db.execute("INSERT OR IGNORE INTO settings(id,poll_interval_seconds) VALUES(1,?)", (interval,))
            interrupted = await db.execute("UPDATE runs SET status='interrupted',ended=? WHERE ended IS NULL", (now,))
            if interrupted.rowcount:
                await db.execute("UPDATE state SET status='interrupted',ended=?,wide=NULL,wide_scan=NULL", (now,))

    async def values(self):
        async with self.connection() as db:
            rows = await db.execute_fetchall("SELECT * FROM state JOIN settings USING(id)")
            row = dict(rows[0])
            row["session"] = json.loads(row["session"]) if row["session"] else None
            row["paused"] = bool(row["paused"])
            return row

    async def settings(self, interval, paused):
        async with self.connection(True) as db:
            await db.execute("""UPDATE settings SET poll_interval_seconds=COALESCE(?,poll_interval_seconds),
                                paused=COALESCE(?,paused)""", (interval, paused))

    async def rotate(self, session):
        async with self.connection(True) as db:
            await db.execute("UPDATE state SET session=?", (json.dumps(session),))

    async def install(self, session):
        async with self.connection(True) as db:
            old = (await db.execute_fetchall("SELECT session FROM state"))[0][0]
            if old and json.loads(old)["uid"] != session["uid"]:
                raise ValueError("account_mismatch")
            await db.execute("""UPDATE state SET session=?,verified=NULL,wide=NULL,wide_scan=NULL,halted=0,
                                ended=NULL,status='unverified'""", (json.dumps(session),))

    async def begin(self, now, trigger, left, right):
        async with self.connection(True) as db:
            cursor = await db.execute("INSERT INTO runs(trigger,started,window_start_ms,window_end_ms) VALUES(?,?,?,?)",
                                      (trigger, now, left, right))
            await db.execute("UPDATE state SET attempted=?", (now,))
            return cursor.lastrowid

    async def finish(self, run_id, batch, fault, initial, now, duration, wide, config):
        inserted = updated = 0
        complete = not fault and not batch.issues
        scanned = complete or (not fault and batch.issues == {"unsupported_fields"} and bool(batch.samples))
        coverage = "complete" if complete else "partial"
        async with self.connection(True) as db:
            for p in batch.samples:
                old = await db.execute_fetchall("SELECT * FROM samples WHERE key=?", (p.key,))
                if not old:
                    await db.execute("""INSERT INTO samples(key,measured_ms,bpm,source,device,raw_id,modified_ms,
                                      first_seen,updated,coverage) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                                     (p.key,p.measured_ms,p.bpm,p.source,p.device,p.raw_id,p.modified_ms,now,now,coverage))
                    inserted += 1
                    continue
                prev = old[0]
                if prev["modified_ms"] and p.modified_ms and prev["modified_ms"] > p.modified_ms:
                    continue
                changed = (prev["measured_ms"],prev["bpm"]) != (p.measured_ms,p.bpm)
                newer_version = p.modified_ms is not None and p.modified_ms != prev["modified_ms"]
                better_coverage = complete and prev["coverage"] == "partial"
                if changed or newer_version or better_coverage:
                    await db.execute("""UPDATE samples SET measured_ms=?,bpm=?,modified_ms=COALESCE(?,modified_ms),
                                        updated=?,coverage=? WHERE key=?""",
                                     (p.measured_ms,p.bpm,p.modified_ms,now,coverage,p.key))
                    updated += int(changed or newer_version)
            issues = sorted(batch.issues | ({fault.kind} if fault else set()))
            if fault:
                status = fault.kind
            elif issues:
                status = "partial" if batch.samples else issues[0]
            else:
                status = "ok" if inserted or updated else "unchanged" if batch.samples else "empty"
            failures = 0 if complete else (initial["failures"] + 1 if initial["status"] == status else 1)
            cooldown = 0
            if fault and fault.kind == "rate_limited":
                delay = config.backoff[min(failures-1, len(config.backoff)-1)]
                cooldown = now + (fault.retry_after if fault.retry_after is not None else delay)
            elif fault and fault.kind == "network":
                cooldown = now + max(min(60 * 2**min(failures-1, 6), 3600), fault.retry_after or 0)
            halt = status in ("reauth", "account_mismatch", "access_denied")
            await db.execute("""UPDATE runs SET ended=?,duration_ms=?,status=?,issues=?,requests=?,refreshes=?,
                              rows_seen=?,valid=?,inserted=?,updated=? WHERE id=?""",
                             (now,duration,status,json.dumps(issues),batch.requests,batch.refreshes,
                              batch.rows,len(batch.samples),inserted,updated,run_id))
            await db.execute("""UPDATE state SET ended=?,status=?,verified=COALESCE(?,verified),
                              succeeded=COALESCE(?,succeeded),wide=COALESCE(?,wide),
                              scanned=COALESCE(?,scanned),wide_scan=COALESCE(?,wide_scan),cooldown=?,failures=?,halted=?""",
                             (now,status,batch.verified,now if complete else None,
                              now if complete and wide else None,now if scanned else None,
                              now if scanned and wide else None,cooldown,failures,int(halt)))
        return status

    async def latest(self):
        async with self.connection() as db:
            return [dict(r) for r in await db.execute_fetchall(
                "SELECT measured_ms,bpm,unit,source,device,raw_id,first_seen,updated,quality,coverage FROM samples "
                "ORDER BY measured_ms DESC,key LIMIT 5")]

    async def runs(self):
        async with self.connection() as db:
            return [dict(r) | {"issues": json.loads(r["issues"])} for r in
                    await db.execute_fetchall("SELECT * FROM runs ORDER BY id DESC LIMIT 30")]

