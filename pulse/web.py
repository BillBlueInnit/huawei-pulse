import asyncio
import hmac
import json
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel, ConfigDict, Field

from .cloud import session_fields
from .config import Config, owner
from .scheduler import Refused, Scheduler
from .store import Store

ASSETS = Path(__file__).with_name("static")
basic = HTTPBasic(auto_error=False)


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    poll_interval_seconds: int | None = Field(default=None, ge=60, le=86400)
    paused: bool | None = None


def create_app(config=None, transport=None, clock=time.time):
    @asynccontextmanager
    async def lifespan(app):
        settings = config or Config.environment()
        os.umask(0o077)
        with owner(settings.directory):
            store = Store(settings.directory)
            await store.initialize(settings.interval, clock())
            async with httpx.AsyncClient(timeout=httpx.Timeout(15, connect=8), transport=transport,
                                         follow_redirects=False, trust_env=False) as client:
                service = Scheduler(settings, store, client, clock)
                app.state.service = service
                await service.publish()
                task = asyncio.create_task(service.loop(), name="heart-rate-poll")
                app.state.scheduler_task = task
                try:
                    yield
                finally:
                    service.closing = True
                    service.wake.set()
                    await task

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    def admin(request: Request, credentials: HTTPBasicCredentials | None = Depends(basic)):
        password = request.app.state.service.config.password
        if not credentials or not (hmac.compare_digest(credentials.password.encode(), password.encode())
                                   and hmac.compare_digest(credentials.username.encode(), b"admin")):
            raise HTTPException(401, "authentication_required", headers={"WWW-Authenticate": 'Basic realm="huawei-pulse"'})

    def write(request: Request, _=Depends(admin)):
        if request.headers.get("X-Pulse-Action") != "1":
            raise HTTPException(403, "action_header_required")

    @app.middleware("http")
    async def headers(request, call_next):
        response = await call_next(request)
        response.headers.setdefault("Cache-Control", "private, no-store")
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = ("default-src 'self'; frame-ancestors 'none'; "
                                                      "base-uri 'none'; object-src 'none'; style-src 'self' 'unsafe-inline'")
        return response

    @app.exception_handler(Refused)
    async def refused(request, exc):
        headers = {}
        if exc.status == 429:
            import math
            state = await request.app.state.service.store.values()
            headers["Retry-After"] = str(max(0, math.ceil(state["cooldown"]-clock())))
        return JSONResponse({"detail": exc.reason}, status_code=exc.status, headers=headers)

    @app.get("/healthz")
    async def health():
        if app.state.scheduler_task.done():
            raise HTTPException(503, "scheduler_stopped")
        return {"status": "ok"}

    @app.get("/", dependencies=[Depends(admin)])
    async def home():
        return FileResponse(ASSETS / "index.html")

    @app.get("/assets/{name}", dependencies=[Depends(admin)])
    async def asset(name: str):
        if name not in {"panel.css", "panel.js"}:
            raise HTTPException(404)
        return FileResponse(ASSETS / name)

    @app.get("/heart.svg")
    async def svg(request: Request, theme: Literal["light", "dark"] | None = None):
        service = app.state.service
        if not service.config.public_svg:
            admin(request, await basic(request))
        # Atomic replacement can happen during a request. Derive the body and length
        # from the same open file instead of stat-ing a path before streaming it.
        filename = f"heart-{theme}.svg" if theme else "heart.svg"
        content = (service.config.directory / filename).read_bytes()
        return Response(content, media_type="image/svg+xml",
                        headers={"Cache-Control": "public, max-age=60" if service.config.public_svg else "private, no-store"})

    @app.get("/api/status", dependencies=[Depends(admin)])
    async def status():
        return await app.state.service.status()

    @app.get("/api/settings", dependencies=[Depends(admin)])
    async def settings():
        state = await app.state.service.store.values()
        return {key: state[key] for key in ("poll_interval_seconds", "paused")}

    @app.patch("/api/settings", dependencies=[Depends(write)])
    async def change(body: Settings):
        if body.poll_interval_seconds is None and body.paused is None:
            raise HTTPException(422, "empty_settings")
        await app.state.service.configure(body.poll_interval_seconds, body.paused)
        return await settings()

    @app.post("/api/sync", dependencies=[Depends(write)])
    async def sync():
        return {"status": await app.state.service.run("manual")}

    @app.post("/api/session", dependencies=[Depends(write)])
    async def install(request: Request):
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            raise HTTPException(415, "json_required")
        raw = bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > 65536:
                raise HTTPException(413, "session_too_large")
        try:
            await app.state.service.install(session_fields(json.loads(raw)))
        except (ValueError, RecursionError) as exc:
            if str(exc) == "account_mismatch":
                raise HTTPException(409, "account_mismatch") from None
            raise HTTPException(422, "invalid_session") from None
        return {"session_saved": True}

    return app


app = create_app()

