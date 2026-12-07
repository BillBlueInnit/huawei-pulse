import asyncio
import logging
import time

from .cloud import Cloud, Fault
from .display import LABELS, render
from .samples import Batch

log = logging.getLogger("pulse")


class Refused(Exception):
    def __init__(self, status, reason):
        self.status = status
        self.reason = reason


class Scheduler:
    def __init__(self, config, store, client, clock=time.time):
        self.config = config
        self.store = store
        self.now = clock
        self.cloud = Cloud(client, clock, store, config)
        self.gate = asyncio.Lock()
        self.display_lock = asyncio.Lock()
        self.wake = asyncio.Event()
        self.closing = False
        self.collecting = False

    def next_due(self, state):
        if state["paused"] or state["halted"] or not state["session"]:
            return None
        regular = state["ended"] + state["poll_interval_seconds"] if state["ended"] is not None else self.now()
        return max(regular, state["cooldown"])

    def window(self, state, now):
        if state["scanned"] is None:
            return self.config.first_hours, True
        if (state["wide_scan"] is None or now - state["wide_scan"] >= 86400 or
                now - state["scanned"] >= self.config.normal_hours * 3600):
            return self.config.recovery_hours, True
        return self.config.normal_hours, False

    async def publish(self):
        async with self.display_lock:
            state = await self.store.values()
            render(self.config, await self.store.latest(), "paused" if state["paused"] else state["status"])

    async def status(self):
        state = await self.store.values()
        session = state["session"]
        status = "running" if self.collecting else state["status"]
        return dict(poll_interval_seconds=state["poll_interval_seconds"], paused=state["paused"],
                    session_saved=session is not None, verified_at=state["verified"],
                    status=status, reason=LABELS[status], timezone=self.config.zone,
                    attempted_at=state["attempted"], succeeded_at=state["succeeded"],
                    next_attempt_at=None if self.collecting else self.next_due(state),
                    cooldown_until=state["cooldown"] or None, samples=await self.store.latest(),
                    runs=await self.store.runs())

    async def install(self, session):
        if self.gate.locked():
            raise Refused(409, "busy")
        async with self.gate:
            await self.store.install(session)
            await self.publish()
        self.wake.set()

    async def configure(self, interval, paused):
        await self.store.settings(interval, paused)
        self.wake.set()
        await self.publish()

    async def run(self, trigger):
        if self.gate.locked() or self.closing:
            raise Refused(409, "busy")
        async with self.gate:
            state = await self.store.values()
            now = self.now()
            if not state["session"] or state["halted"]:
                raise Refused(409, "authorization_required")
            if state["cooldown"] > now:
                raise Refused(429, "cooldown")
            if trigger == "auto":
                due = self.next_due(state)
                if due is None or due > now:
                    return
            self.collecting = True
            try:
                hours, wide = self.window(state, now)
                right = int(now * 1000)
                left = right - hours * 3600000 + 1
                start = time.monotonic()
                run_id = await self.store.begin(now, trigger, left, right)
                batch = Batch()
                fault = None
                try:
                    async with asyncio.timeout(self.config.deadline):
                        await self.cloud.collect(state["session"], left, right, batch)
                except TimeoutError:
                    fault = Fault("incomplete")
                except Fault as problem:
                    fault = problem
                except Exception as exc:
                    log.error("Collection failed (%s)", type(exc).__name__)
                    fault = Fault("local_error")
                status = await self.store.finish(run_id, batch, fault, state, self.now(),
                                                 round((time.monotonic()-start)*1000), wide, self.config)
                await self.publish()
                return status
            finally:
                self.collecting = False
                self.wake.set()

    async def loop(self):
        while not self.closing:
            self.wake.clear()
            state = await self.store.values()
            due = None if self.gate.locked() else self.next_due(state)
            if due is not None and due <= self.now():
                try:
                    await self.run("auto")
                except Refused:
                    pass
                continue
            try:
                delay = None if due is None else min(86400, max(0, due-self.now()))
                await asyncio.wait_for(self.wake.wait(), timeout=delay)
            except TimeoutError:
                pass

