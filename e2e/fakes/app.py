"""FastAPI application factory for the unified external-dependency stub."""

from __future__ import annotations

import json
from typing import Iterator

from fastapi import FastAPI, Request
from redis import Redis

from . import SERVICE_VERSION
from . import api_admin, api_esign, api_sms, api_visitor, api_wecom
from .config import Settings
from .db import init_engine, session_scope
from .store import log_request

MAX_LOGGED_BODY = 65536


def channel_for(path: str) -> str:
    if path.startswith("/cgi-bin"):
        return "wecom"
    if path.startswith("/sms"):
        return "sms"
    if "esign" in path:
        return "esign"
    if "visitor" in path:
        return "visitor"
    return "admin"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    init_engine(settings.database_url, settings.db_schema)

    app = FastAPI(
        title="Member-space external dependency fakes",
        version=SERVICE_VERSION,
        description="WeCom / SMS / e-signature / visitor-pass stubs for E2E integration",
    )
    app.state.settings = settings
    app.state.redis = Redis.from_url(
        settings.redis_url, decode_responses=True, socket_connect_timeout=3
    )
    app.state.callback_transport = None

    for module in (api_admin, api_wecom, api_sms, api_esign, api_visitor):
        app.include_router(module.router)

    @app.middleware("http")
    async def record_request(request: Request, call_next):
        body = b""
        if request.method in ("POST", "PUT", "PATCH"):
            body = await request.body()
        response = await call_next(request)
        path = request.url.path
        if path in ("/healthz", "/__fake/reset"):
            return response
        payload = None
        if body:
            try:
                parsed = json.loads(body.decode("utf-8"))
                payload = parsed if isinstance(parsed, dict) else {"value": parsed}
            except (UnicodeDecodeError, json.JSONDecodeError):
                payload = None
        try:
            with session_scope() as db:
                log_request(
                    db,
                    channel=channel_for(path),
                    method=request.method,
                    path=path,
                    status_code=response.status_code,
                    idempotency_key=request.headers.get("idempotency-key"),
                    body=payload,
                )
        except Exception:
            # Logging must never break the stub's own response.
            pass
        return response

    return app


app = create_app()
