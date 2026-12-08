"""Health, inspection and control endpoints used by tests and CI."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from . import SERVICE_VERSION
from .db import get_db, get_engine
from .models import Fault
from .redisx import clear_prefix
from .store import clear_all, count_outbox, log_request, query_outbox, rows_as_dicts

router = APIRouter(tags=["admin"])


class FaultIn(BaseModel):
    channel: Literal["wecom", "sms", "esign", "visitor"]
    mode: Literal["error", "timeout", "http_status", "duplicate"] = "error"
    times: int = Field(default=1, ge=1, le=100)
    errcode: int | None = None
    http_status: int | None = Field(default=None, ge=200, le=599)
    delay_ms: int | None = Field(default=None, ge=0, le=60000)


@router.get("/healthz")
def healthz(request: Request):
    checks = {"db": "ok", "redis": "ok"}
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:
        checks["db"] = "error"
    try:
        request.app.state.redis.ping()
    except Exception:
        checks["redis"] = "error"
    healthy = all(value == "ok" for value in checks.values())
    payload = {
        "status": "ok" if healthy else "degraded",
        "service": "e2e-fakes",
        "version": SERVICE_VERSION,
        "checks": checks,
    }
    return JSONResponse(payload, status_code=200 if healthy else 503)


@router.post("/__fake/reset")
def reset(request: Request, db: Session = Depends(get_db)):
    counts = clear_all(db)
    removed = clear_prefix(request.app.state.redis, request.app.state.settings.redis_prefix)
    return {"ok": True, "cleared": counts, "redis_keys_removed": removed}


@router.get("/__fake/outbox")
def outbox(
    db: Session = Depends(get_db),
    channel: str | None = None,
    to: str | None = None,
    since: datetime | None = None,
    limit: int = Query(default=100, ge=1, le=500),
):
    rows = query_outbox(db, channel=channel, to_addr=to, since=since, limit=limit)
    return {"ok": True, "count": len(rows), "items": rows_as_dicts(rows)}


@router.get("/__fake/requests")
def requests_log(
    db: Session = Depends(get_db),
    channel: str | None = None,
    path: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
):
    from .models import RequestLog

    stmt = select(RequestLog).order_by(RequestLog.created_at.asc())
    if channel:
        stmt = stmt.where(RequestLog.channel == channel)
    if path:
        stmt = stmt.where(RequestLog.path == path)
    rows = list(db.scalars(stmt.limit(limit)))
    return {"ok": True, "count": len(rows), "items": rows_as_dicts(rows)}


@router.get("/__fake/assert/outbox")
def assert_outbox(
    db: Session = Depends(get_db),
    channel: str | None = None,
    to: str | None = None,
    count: int | None = Query(default=None, ge=0),
):
    matched = count_outbox(db, channel=channel, to_addr=to)
    expected = count if count is not None else 1
    return {
        "ok": matched == expected,
        "matched": matched,
        "expected": expected,
        "channel": channel,
        "to": to,
    }


@router.post("/__fake/faults")
def arm_fault(payload: FaultIn, request: Request, db: Session = Depends(get_db)):
    created = []
    for _ in range(payload.times):
        row = Fault(
            channel=payload.channel,
            mode=payload.mode,
            times_remaining=1,
            errcode=payload.errcode,
            http_status=payload.http_status,
            delay_ms=payload.delay_ms,
        )
        db.add(row)
        created.append(row)
    db.flush()
    return {"ok": True, "armed": len(created), "faults": [row.as_dict() for row in created]}


@router.get("/__fake/faults")
def list_faults(db: Session = Depends(get_db)):
    rows = list(db.scalars(select(Fault).order_by(Fault.created_at.asc())))
    return {"ok": True, "count": len(rows), "items": [row.as_dict() for row in rows]}


@router.delete("/__fake/faults")
def clear_faults(db: Session = Depends(get_db)):
    rows = list(db.scalars(select(Fault)))
    for row in rows:
        db.delete(row)
    db.flush()
    return {"ok": True, "cleared": len(rows)}


@router.get("/__fake/state")
def state(request: Request, db: Session = Depends(get_db)):
    return {
        "ok": True,
        "service": "e2e-fakes",
        "version": SERVICE_VERSION,
        "outbox_total": count_outbox(db),
        "callback_url_configured": bool(request.app.state.settings.esign_callback_url),
        "callback_secret_configured": bool(
            request.app.state.settings.esign_callback_secret
        ),
    }
