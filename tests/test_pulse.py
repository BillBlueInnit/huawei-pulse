"""Offline tests. All identities, device IDs, tokens and heart rates are fictional."""
import asyncio
import json
import tempfile
import unittest
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path
from xml.etree import ElementTree

import httpx

from pulse.cloud import AUTH, POINTS, retry_delay
from pulse.config import Config, owner
from pulse.samples import Batch, parse_page
from pulse.scheduler import Refused
from pulse.web import create_app

NOW = 1796000000
PASSWORD = "fictional-admin-password-for-tests"
TOKEN = {"uid":"fictional1","accessToken":"fictional-at","refreshToken":"fictional-rt",
         "accessTokenExpireTime":(NOW+7200)*1000}
AUTHZ = ("admin",PASSWORD)
WRITE = {"X-Pulse-Action":"1"}


def row(stamp=NOW*1000-1000, bpm=73, raw_id="synthetic-one", device="fictional-watch"):
    return {"startTime":stamp,"endTime":stamp,"dataId":raw_id,"deviceCode":device,
            "samplePoints":[{"key":"DATA_POINT_DYNAMIC_HEARTRATE","value":str(bpm)}]}


class Mocks:
    def __init__(self):
        self.now = float(NOW)
        self.calls = []
        self.rows = []
        self.handler = None

    async def handle(self, req):
        url = str(req.url)
        body = json.loads(req.content)
        self.calls.append((url,body))
        if self.handler:
            result = await self.handler(url,body)
            if result is not None:
                return result
        if url == AUTH+"query":
            return httpx.Response(200,json={"resultCode":0,"uid":TOKEN["uid"],"nationalCode":"CN","siteId":1})
        if url == AUTH+"refresh":
            return httpx.Response(200,json={"resultCode":0,"refreshToken":"fictional-rotated",
                                            "accessToken":"fictional-new","accessTokenExpireTime":int((self.now+3600)*1000)})
        assert url == POINTS and (body["type"],body["queryType"]) == (7,2)
        return httpx.Response(200,json={"resultCode":0,"detailInfos":self.rows})


class PulseTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cfg = Config(Path(self.tmp.name),PASSWORD)
        self.mock = Mocks()

    @asynccontextmanager
    async def service(self, **overrides):
        app = create_app(replace(self.cfg,**overrides),httpx.MockTransport(self.mock.handle),lambda:self.mock.now)
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://local",
                                         auth=AUTHZ, headers=WRITE) as client:
                yield app.state.service, client, app

    async def setup_account(self, s, token=None):
        await s.configure(None,True)
        await s.install(token or TOKEN.copy())

    async def test_parse_timestamp_source_and_unsupported(self):
        t = NOW*1000
        b = Batch()
        points = [row(t),row(t//1000),row(t*1000),row(t,0),row(t,"NaN")]
        points += [{"modifiedTime":t,"samplePoints":row()["samplePoints"]},
                   {"recordDay":20261130,"heartRateBasic":{"maxHeartRate":90}},
                   {"startTime":t,"samplePoints":[{"key":"DATA_POINT_REST_HEARTRATE","value":"60"}]}]
        parse_page({"data":{"7":points}},t-1,t,b)
        self.assertEqual((len(b.samples),b.samples[0].measured_ms,b.samples[0].device),(1,t,"fictional-watch"))
        self.assertEqual(b.issues,{"unsupported_fields","parse_error"})
        from zoneinfo import ZoneInfo
        local = datetime.fromtimestamp(t/1000,ZoneInfo("Asia/Shanghai"))
        self.assertEqual((local.timestamp(),local.utcoffset().total_seconds()),(NOW,28800))

    async def test_sample_time_numeric_key_and_partial_page(self):
        p=row()
        p["samplePoints"]=[{"startTime":NOW*1000,"key":2002,"value":'{"heartRate":89}'}]
        b=Batch()
        parse_page({"data":{"7":[p]},"hasMore":True},NOW*1000,NOW*1000,b)
        self.assertEqual((b.samples[0].bpm,b.samples[0].measured_ms,b.issues),(89,NOW*1000,{"incomplete"}))
        p["samplePoints"][0].pop("startTime")
        p["endTime"]+=10000
        b=Batch()
        parse_page({"data":{"7":[p]}},0,NOW*1000,b)
        self.assertEqual((b.samples,b.issues),([],{"parse_error"}))

    async def test_idempotent_late_correction_partial_and_empty(self):
        async with self.service(first_hours=2) as (s,c,_):
            await self.setup_account(s)
            self.mock.rows=[row()]
            self.assertEqual(await s.run("manual"),"ok")
            first=(await s.store.latest())[0]
            svg=self.cfg.directory/"heart.svg"
            mtime=svg.stat().st_mtime_ns
            self.assertEqual(await s.run("manual"),"unchanged")
            self.assertEqual(svg.stat().st_mtime_ns,mtime)
            self.mock.now+=10
            self.mock.rows=[row(bpm=84),row(NOW*1000-90000,73,"old"),row(NOW*1000-80000,73,None),
                            row(NOW*1000-70000,73,None),row(device="fictional-other"),{"summary":100}]
            self.assertEqual(await s.run("manual"),"partial")
            samples=await s.store.latest()
            self.assertEqual(len(samples),5)
            fixed=next(v for v in samples if v["device"]==first["device"] and v["raw_id"]==first["raw_id"])
            self.assertEqual((fixed["bpm"],fixed["first_seen"],fixed["updated"]),(84,first["first_seen"],self.mock.now))
            self.assertEqual(samples[0]["measured_ms"],first["measured_ms"])
            self.assertEqual((await s.store.runs())[0]["updated"],1)
            self.assertEqual((await s.store.values())["succeeded"],NOW)
            self.mock.rows=[]
            self.assertEqual(await s.run("manual"),"empty")
            self.assertEqual(await s.store.latest(),samples)
            before=len(self.mock.calls)
            for url in ("/","/assets/panel.js","/api/status","/api/settings","/heart.svg","/healthz"):
                self.assertEqual((await c.get(url)).status_code,200)
            self.assertEqual(len(self.mock.calls),before)
            ElementTree.fromstring(svg.read_bytes())

    async def test_themed_cards_show_sample_update_time(self):
        async with self.service(public_svg=True,svg_time=True,first_hours=2) as (s,c,_):
            await self.setup_account(s)
            self.assertNotIn("Updated", (await c.get("/heart.svg?theme=light")).text)
            self.mock.rows=[row(bpm=84)]
            await s.run("manual")
            self.mock.now += 120
            await s.run("manual")
            calls=len(self.mock.calls)
            for theme,bg,stroke in (("light","#ffffff","#d0d7de"),("dark","#161b22","#30363d")):
                response=await c.get("/heart.svg?theme="+theme,auth=None)
                self.assertEqual(response.status_code,200)
                root=ElementTree.fromstring(response.content)
                rect=root.find("{*}rect")
                self.assertEqual((rect.get("fill"),rect.get("stroke"),rect.get("rx")),(bg,stroke,"6"))
                value, caption = root.findall(".//{*}text")
                self.assertEqual("".join(value.itertext()),"84bpm")
                self.assertEqual(caption.text,"Updated 2026-11-30 08:53 · UTC+08:00")
                self.assertIn(caption.text,root.find("{*}title").text)
            self.assertEqual((await c.get("/heart.svg?theme=unknown")).status_code,422)
            self.assertEqual(len(self.mock.calls),calls)

    async def test_auth_privacy_and_settings_validation(self):
        async with self.service() as (_,c,_app):
            disconnected=(await c.get("/api/status")).json()
            self.assertEqual((disconnected["status"],disconnected["next_attempt_at"]),("disconnected",None))
            self.assertEqual((await c.get("/healthz",auth=None)).status_code,200)
            for path in ("/","/api/status","/api/settings","/heart.svg"):
                self.assertEqual((await c.get(path,auth=None)).status_code,401)
            c.headers.pop("X-Pulse-Action")
            self.assertEqual((await c.post("/api/sync")).status_code,403)
            c.headers.update(WRITE)
            for value in (59,86401,True,600.1,"600"):
                self.assertEqual((await c.patch("/api/settings",json={"poll_interval_seconds":value})).status_code,422)
            self.assertEqual((await c.patch("/api/settings",json={"poll_interval_seconds":60})).json()["poll_interval_seconds"],60)
            self.assertEqual((await c.post("/api/session",json={"password":"fictional-private"})).text,
                             '{"detail":"invalid_session"}')
            await c.patch("/api/settings",json={"paused":True})
            self.assertEqual((await c.post("/api/session",json=TOKEN)).status_code,200)
            self.assertEqual((await c.post("/api/session",json=TOKEN|{"uid":"other"})).status_code,409)
            self.assertNotIn("fictional-at",(await c.get("/api/status")).text)
            self.assertFalse(self.mock.calls)

    async def test_limiter_survives_restart_and_cannot_be_bypassed(self):
        async def limited(url,body):
            if url==POINTS:
                return httpx.Response(429,headers={"Retry-After":"4200"})
        self.mock.handler=limited
        async with self.service(first_hours=2) as (s,c,_):
            await self.setup_account(s)
            await s.configure(300,None)
            self.assertEqual(await s.run("manual"),"rate_limited")
            self.assertEqual((await s.store.runs())[0]["requests"],2)
            r=await c.post("/api/sync")
            self.assertEqual((r.status_code,r.headers["Retry-After"]),(429,"4200"))
        async with self.service(interval=3600,first_hours=2) as (s,c,_):
            st=await s.store.values()
            self.assertEqual((st["poll_interval_seconds"],st["paused"],st["session"]),(300,True,TOKEN))
            await s.configure(None,False)
            self.assertEqual(s.next_due(await s.store.values()),NOW+4200)
            await s.install(TOKEN)
            self.assertEqual((await c.post("/api/sync")).status_code,429)
            self.mock.handler=None
            self.mock.now+=4201
            await s.configure(None,True)
            self.assertEqual(await s.run("manual"),"empty")
            await s.configure(None,False)
            self.assertEqual(s.next_due(await s.store.values()),self.mock.now+300)
        date=format_datetime(datetime.fromtimestamp(NOW+225,timezone.utc),usegmt=True)
        self.assertEqual(retry_delay(date,NOW),225)

    async def test_refresh_and_query_share_lock_with_import(self):
        entered=asyncio.Event()
        release=asyncio.Event()
        async def hold(url,body):
            if url==AUTH+"refresh":
                entered.set()
                await release.wait()
        self.mock.handler=hold
        async with self.service(first_hours=2) as (s,c,app):
            await self.setup_account(s,TOKEN|{"accessTokenExpireTime":NOW*1000})
            run=asyncio.create_task(s.run("manual"))
            await asyncio.wait_for(entered.wait(),3)
            self.assertEqual((await c.post("/api/sync")).status_code,409)
            self.assertEqual((await c.post("/api/session",json=TOKEN)).status_code,409)
            await s.configure(600,False)
            await s.configure(1200,False)
            release.set()
            self.assertEqual(await run,"empty")
            self.assertEqual([url for url,_ in self.mock.calls],[AUTH+"refresh",AUTH+"query",POINTS])
            self.assertEqual(self.mock.calls[-1][1]["token"],"fictional-new")
            self.assertEqual((await s.store.values())["session"]["refreshToken"],"fictional-rotated")
            self.assertEqual(len(await s.store.runs()),1)
            self.assertFalse(app.state.scheduler_task.done())

    async def test_scheduler_wakes_and_recalculates_from_end(self):
        async with self.service(first_hours=2) as (s,c,app):
            await self.setup_account(s)
            await s.run("manual")
            original=app.state.scheduler_task
            self.mock.now+=700
            await s.configure(3600,False)
            self.assertEqual(s.next_due(await s.store.values()),NOW+3600)
            await s.configure(600,None)
            async with asyncio.timeout(4):
                while True:
                    state=await s.store.values()
                    if state["ended"]==self.mock.now:
                        break
                    await asyncio.sleep(.005)
            self.assertEqual(len(await s.store.runs()),2)
            self.assertIs(original,app.state.scheduler_task)
            self.assertEqual(s.next_due(state),self.mock.now+600)
            await s.configure(None,True)
        self.mock.now+=86400*4
        async with self.service(interval=300) as (s,_,app):
            self.assertTrue((await s.store.values())["paused"])
            await s.configure(None,False)
            async with asyncio.timeout(4):
                while (await s.store.values())["ended"]!=self.mock.now:
                    await asyncio.sleep(.005)
            runs=await s.store.runs()
            self.assertEqual(len(runs),3)
            self.assertEqual(runs[0]["window_end_ms"]-runs[0]["window_start_ms"]+1,48*3600000)

    async def test_errors_do_not_replace_measurements(self):
        async with self.service(first_hours=2) as (s,_,app):
            await self.setup_account(s)
            self.mock.rows=[row()]
            await s.run("manual")
            rows=await s.store.latest()
            for failure,expected in [(503,"network"),("timeout","network"),(429,"rate_limited"),(401,"reauth")]:
                async def fail(url,body):
                    if url==POINTS:
                        if failure=="timeout":
                            raise httpx.ReadTimeout("synthetic timeout")
                        return httpx.Response(failure)
                self.mock.handler=fail
                self.assertEqual(await s.run("manual"),expected)
                state=await s.store.values()
                if expected=="rate_limited":
                    self.assertEqual(state["cooldown"]-self.mock.now,1800)
                if expected=="network":
                    self.assertEqual((await s.store.runs())[0]["requests"],3)
                self.mock.now=max(self.mock.now+1,state["cooldown"])
                self.assertEqual(await s.store.latest(),rows)
            with self.assertRaises(Refused):
                await s.run("manual")
            self.assertTrue((await s.store.values())["halted"])

    async def test_partial_window_keeps_valid_points_without_success(self):
        async with self.service(max_parts=1) as (s,_,app):
            await self.setup_account(s)
            self.mock.rows=[row((NOW-23*3600)*1000)]
            self.assertEqual(await s.run("manual"),"partial")
            self.assertEqual((await s.store.runs())[0]["issues"],["incomplete"])
            self.assertIsNone((await s.store.values())["succeeded"])
            self.assertEqual(len(await s.store.latest()),1)
        async with self.service(public_svg=True) as (s,c,_):
            self.assertEqual((await c.get("/heart.svg",auth=None)).status_code,200)
            self.assertEqual(len(await s.store.latest()),1)

    async def test_single_owner(self):
        with owner(self.cfg.directory):
            with self.assertRaises(RuntimeError):
                with owner(self.cfg.directory):
                    self.fail("Second process acquired the same data directory")

    async def test_manifest_partial_and_stale_revision(self):
        async with self.service(first_hours=2) as (s,_,app):
            await self.setup_account(s)
            async def partial(url,body):
                if url==POINTS:
                    return httpx.Response(200,json={"resultCode":0,"manifest":{"status":"partial"},
                        "data":{"7":[row(bpm=82)|{"modifiedTime":NOW*1000}]}})
            self.mock.handler=partial
            self.assertEqual(await s.run("manual"),"partial")
            self.assertIsNone((await s.store.values())["succeeded"])
            self.mock.handler=None
            self.mock.rows=[row(bpm=75)|{"modifiedTime":NOW*1000-1000}]
            self.assertEqual(await s.run("manual"),"unchanged")
            self.assertEqual((await s.store.latest())[0]["bpm"],82)

    async def test_backoff_tiers_and_explicit_auth_failure(self):
        async with self.service(first_hours=2) as (s,_,app):
            await self.setup_account(s)
            async def rate(url,body):
                if url==POINTS:
                    return httpx.Response(200,json={"resultCode":429})
            self.mock.handler=rate
            for delay in (1800,3600,7200,7200):
                self.assertEqual(await s.run("manual"),"rate_limited")
                self.assertEqual((await s.store.values())["cooldown"],self.mock.now+delay)
                self.mock.now+=delay
            async def invalid(url,body):
                return httpx.Response(400,json={"error":"invalid_grant"})
            self.mock.handler=invalid
            self.assertEqual(await s.run("manual"),"reauth")
            self.assertIsNone(s.next_due(await s.store.values()))

    async def test_deadline_and_unknown_payload_are_visible(self):
        async with self.service(deadline=.05,first_hours=2) as (s,_,app):
            await self.setup_account(s)
            async def hang(url,body):
                await asyncio.Event().wait()
            self.mock.handler=hang
            self.assertEqual(await s.run("manual"),"incomplete")
            self.assertIsNone((await s.store.values())["succeeded"])
            async def changed(url,body):
                if url==POINTS:
                    return httpx.Response(200,json={"resultCode":0,"dailyMaximum":120})
            self.mock.handler=changed
            self.assertEqual(await s.run("manual"),"unsupported_fields")

    async def test_first_daily_and_normal_rolling_windows(self):
        async with self.service() as (s,_,app):
            await self.setup_account(s)
            for advance,hours in ((0,24),(900,2),(86400,48)):
                self.mock.now+=advance
                self.mock.calls.clear()
                self.assertEqual(await s.run("manual"),"empty")
                slices=[body for url,body in self.mock.calls if url==POINTS]
                self.assertEqual(slices[0]["startTime"],int(self.mock.now*1000)-hours*3600000+1)
                self.assertEqual(slices[-1]["endTime"],int(self.mock.now*1000))
                for prev,nxt in zip(slices,slices[1:]):
                    self.assertEqual(prev["endTime"]+1,nxt["startTime"])

    async def test_supported_points_in_a_mixed_window_allow_short_recheck(self):
        async with self.service() as (s,_,app):
            await self.setup_account(s)
            self.mock.rows=[row(),{"unsupported":True}]
            self.assertEqual(await s.run("manual"),"partial")
            state=await s.store.values()
            self.assertIsNone(state["succeeded"])
            self.assertEqual(s.window(state,self.mock.now+60),(2,False))
            self.assertEqual(s.window(state,self.mock.now+86400),(48,True))

