"""Door-gate visitor pass stub: issue, expire, redeem exactly once."""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import get_db
from .faults import consume_fault
from .models import VisitorPass

router = APIRouter(tags=["visitor"])

CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def new_code() -> tuple[str, str]:
    raw = "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
    display = raw[:4] + "-" + raw[4:]
    return display, raw


def normalise(code: str) -> str:
    return code.replace("-", "").replace(" ", "").upper()


def _iso(value: datetime | None) -> str | None:
    return value.astimezone(timezone.utc).isoformat() if value else None


class PassIn(BaseModel):
    site_id: str = "site-demo-01"
    visitor_name: str = "张三"
    host_name: str = "李四"
    ttl_seconds: int | None = Field(default=None, ge=1, le=86400)


@router.post("/visitor/v1/passes")
async def create_pass(
    payload: PassIn, request: Request, db: Session = Depends(get_db)
):
    fault = await consume_fault(db, "visitor", style="generic")
    if fault is not None:
        return fault

    settings = request.app.state.settings
    ttl = payload.ttl_seconds or settings.visitor_default_ttl
    code, norm = new_code()
    row = VisitorPass(
        code=code,
        code_norm=norm,
        site_id=payload.site_id,
        visitor_name=payload.visitor_name,
        host_name=payload.host_name,
        status="active",
        expires_at=datetime.now(timezone.utc) + timedelta(seconds=ttl),
    )
    db.add(row)
    db.flush()
    return {
        "code": "OK",
        "pass_id": str(row.id),
        "visitor_code": row.code,
        "site_id": row.site_id,
        "expires_at": _iso(row.expires_at),
        "ttl_seconds": ttl,
        "status": row.status,
        "qr_payload": "MEMBERSPACE-VISIT:" + row.code_norm,
    }


@router.post("/visitor/v1/passes/{code}/redeem")
async def redeem_pass(code: str, request: Request, db: Session = Depends(get_db)):
    fault = await consume_fault(db, "visitor", style="generic")
    if fault is not None:
        return fault

    row = db.scalar(
        select(VisitorPass)
        .where(VisitorPass.code_norm == normalise(code))
        .with_for_update()
    )
    if row is None:
        return JSONResponse(
            {"code": "PASS_NOT_FOUND", "visitor_code": code}, status_code=404
        )

    now = datetime.now(timezone.utc)
    if row.status == "redeemed":
        return JSONResponse(
            {
                "code": "PASS_ALREADY_REDEEMED",
                "pass_id": str(row.id),
                "redeemed_at": _iso(row.redeemed_at),
            },
            status_code=409,
        )
    if row.expires_at <= now or row.status == "expired":
        row.status = "expired"
        return JSONResponse(
            {
                "code": "PASS_EXPIRED",
                "pass_id": str(row.id),
                "expires_at": _iso(row.expires_at),
            },
            status_code=410,
        )

    row.status = "redeemed"
    row.redeemed_at = now
    db.flush()
    return {
        "code": "OK",
        "pass_id": str(row.id),
        "status": row.status,
        "site_id": row.site_id,
        "visitor_name": row.visitor_name,
        "redeemed_at": _iso(now),
    }


@router.get("/__fake/visitor/passes")
def list_passes(
    db: Session = Depends(get_db),
    code: str | None = None,
    site_id: str | None = None,
    status: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
):
    stmt = select(VisitorPass).order_by(VisitorPass.created_at.asc())
    if code:
        stmt = stmt.where(VisitorPass.code_norm == normalise(code))
    if site_id:
        stmt = stmt.where(VisitorPass.site_id == site_id)
    if status:
        stmt = stmt.where(VisitorPass.status == status)
    rows = list(db.scalars(stmt.limit(limit)))
    return {"ok": True, "count": len(rows), "items": [row.as_dict() for row in rows]}
