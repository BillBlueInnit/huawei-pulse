import asyncio
import json
import math
from datetime import timezone
from email.utils import parsedate_to_datetime

import httpx

from .samples import milliseconds, parse_page

AUTH = "https://healthsession.things.dbankcloud.cn/commonAbility/userAccessToken/"
POINTS = "https://healthdata.dbankcloud.cn/dataQuery/health/getHealthData"
APP_ID = "10414141"
VERSION = "and_health_17.0.10.300"


class Fault(Exception):
    def __init__(self, kind, retry_after=None):
        super().__init__(kind)
        self.kind = kind
        self.retry_after = retry_after


def retry_delay(header, now):
    if not header:
        return None
    try:
        if header.isascii() and header.isdigit():
            return int(header) if len(header) < 12 else 253402300799 - int(now)
        when = parsedate_to_datetime(header)
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        return max(0, math.ceil(when.timestamp() - now))
    except (ValueError, TypeError, OverflowError):
        return None


def session_fields(data):
    if not isinstance(data, dict) or type(data.get("uid")) not in (int, str):
        raise ValueError("invalid_session")
    uid = str(data["uid"])
    if not uid.isascii() or not uid.isalnum() or len(uid) > 128:
        raise ValueError("invalid_session")
    expiry = milliseconds(data.get("accessTokenExpireTime"))
    if not expiry or not all(isinstance(data.get(k), str) and 0 < len(data[k]) <= 16384
                             for k in ("accessToken", "refreshToken")):
        raise ValueError("invalid_session")
    return dict(uid=uid, accessToken=data["accessToken"], refreshToken=data["refreshToken"],
                accessTokenExpireTime=expiry)


class Cloud:
    def __init__(self, client, clock, store, config):
        self.http = client
        self.now = clock
        self.store = store
        self.config = config

    async def post(self, url, body, uid, batch):
        # A retry of a rotating refresh token could invalidate a successful first rotation.
        attempts = 1 if url == AUTH + "refresh" else 2
        for attempt in range(attempts):
            batch.requests += 1
            try:
                async with self.http.stream("POST", url, json=body, headers={
                    "x-huid": uid, "x-ts": str(int(self.now()*1000)), "x-version": VERSION
                }) as response:
                    status = response.status_code
                    delay = retry_delay(response.headers.get("Retry-After"), self.now())
                    if status == 429:
                        raise Fault("rate_limited", delay)
                    if status == 401:
                        raise Fault("reauth")
                    if status >= 500:
                        raise Fault("network", delay)
                    if status not in (200, 400):
                        raise Fault("access_denied" if status == 403 else "upstream_error")
                    raw = bytearray()
                    async for chunk in response.aiter_bytes(65536):
                        raw.extend(chunk)
                        if len(raw) > 8 * 1024 * 1024:
                            raise Fault("incomplete")
                    value = json.loads(raw)
                    if isinstance(value, dict) and value.get("error") in ("invalid_token", "invalid_grant"):
                        raise Fault("reauth")
                    if status == 400:
                        raise Fault("upstream_error")
                    if not isinstance(value, dict) or type(value.get("resultCode")) is not int:
                        raise Fault("parse_error")
                    if value["resultCode"] == 429:
                        raise Fault("rate_limited", delay)
                    if value["resultCode"] != 0:
                        raise Fault("upstream_error")
                    return value
            except (ValueError, RecursionError):
                raise Fault("parse_error") from None
            except httpx.RequestError:
                problem = Fault("network")
            except Fault as exc:
                if exc.kind != "network" or exc.retry_after is not None:
                    raise
                problem = exc
            if attempt + 1 == attempts:
                raise problem
            await asyncio.sleep(0.25)

    async def collect(self, session, left, right, batch):
        uid = session["uid"]
        if session["accessTokenExpireTime"] <= int(self.now()*1000) + 120000:
            value = await self.post(AUTH + "refresh", {"appId": APP_ID, "refreshToken": session["refreshToken"]}, uid, batch)
            if str(value.get("uid", uid)) != uid:
                raise Fault("account_mismatch")
            if not value.get("accessToken") or not value.get("accessTokenExpireTime"):
                raise Fault("parse_error")
            try:
                session = session_fields(session | value)
            except ValueError:
                raise Fault("parse_error") from None
            if session["accessTokenExpireTime"] <= int(self.now()*1000) + 120000:
                raise Fault("reauth")
            await self.store.rotate(session)
            batch.refreshes += 1
        context = await self.post(AUTH + "query", {"accessToken": session["accessToken"], "appId": APP_ID}, uid, batch)
        if not all(key in context for key in ("uid", "siteId", "nationalCode")):
            raise Fault("parse_error")
        if str(context.get("uid")) != uid or context.get("siteId") != 1 or context.get("nationalCode") != "CN":
            raise Fault("account_mismatch")
        batch.verified = self.now()
        for _ in range(self.config.max_parts):
            stop = min(right, left + 6 * 3600000 - 1)
            body = dict(type=7, dataType=2, queryType=2, deviceCode=0, startTime=left, endTime=stop,
                        appId="com.huawei.health", siteId="1", tokenType=2, token=session["accessToken"],
                        ts=int(self.now()*1000), source=1, deviceId="clientnull", deviceType="-1",
                        language="zh", isManually=1)
            page = await self.post(POINTS, body, uid, batch)
            parse_page(page, left, stop, batch)
            if stop == right:
                return
            left = stop + 1
        batch.issues.add("incomplete")

