"""Programmable response injection (error / timeout / duplicate callback)."""

from __future__ import annotations

import asyncio
from typing import Sequence

from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Fault

ERROR_MODES = ("error", "timeout", "http_status")


def pop_fault(
    session: Session, channel: str, modes: Sequence[str] | None = None
) -> Fault | None:
    """Take the oldest armed fault for this channel, decrementing its budget."""
    stmt = (
        select(Fault)
        .where(Fault.channel == channel, Fault.times_remaining > 0)
        .order_by(Fault.created_at.asc())
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if modes:
        stmt = stmt.where(Fault.mode.in_(list(modes)))
    fault = session.scalar(stmt)
    if fault is None:
        return None
    fault.times_remaining -= 1
    if fault.times_remaining <= 0:
        session.delete(fault)
    session.flush()
    return fault


async def consume_fault(
    session: Session,
    channel: str,
    style: str = "generic",
    modes: Sequence[str] = ERROR_MODES,
) -> JSONResponse | None:
    """Apply the next scripted failure, or return None when the channel is healthy."""
    fault = pop_fault(session, channel, modes=modes)
    if fault is None:
        return None
    if fault.mode == "timeout":
        delay = min(fault.delay_ms or 5000, 60000) / 1000.0
        await asyncio.sleep(delay)
        return _fault_response(style, fault, "fake timeout injected", 504)
    status = fault.http_status or 200
    return _fault_response(style, fault, "fake fault injected", status)


def _fault_response(
    style: str, fault: Fault, message: str, status_code: int
) -> JSONResponse:
    errcode = fault.errcode if fault.errcode is not None else 40001
    if style == "wecom":
        body = {"errcode": errcode, "errmsg": message}
    else:
        body = {"code": "FAKE_FAULT", "errcode": errcode, "message": message}
    return JSONResponse(body, status_code=status_code)
