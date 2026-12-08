"""Persistence helpers shared by the channel routers."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .models import EsignFlow, Fault, Outbox, RequestLog, VisitorPass

TABLES = (
    (Outbox, "outbox"),
    (RequestLog, "requests"),
    (Fault, "faults"),
    (EsignFlow, "esign_flows"),
    (VisitorPass, "visitor_passes"),
)


def record_outbox(session: Session, **fields: Any) -> Outbox:
    row = Outbox(**fields)
    session.add(row)
    session.flush()
    return row


def query_outbox(
    session: Session,
    channel: str | None = None,
    to_addr: str | None = None,
    since: datetime | None = None,
    limit: int = 100,
) -> list[Outbox]:
    stmt = select(Outbox).order_by(Outbox.created_at.asc(), Outbox.id.asc())
    if channel:
        stmt = stmt.where(Outbox.channel == channel)
    if to_addr:
        stmt = stmt.where(Outbox.to_addr == to_addr)
    if since:
        stmt = stmt.where(Outbox.created_at >= since)
    return list(session.scalars(stmt.limit(limit)))


def count_outbox(
    session: Session, channel: str | None = None, to_addr: str | None = None
) -> int:
    stmt = select(func.count()).select_from(Outbox)
    if channel:
        stmt = stmt.where(Outbox.channel == channel)
    if to_addr:
        stmt = stmt.where(Outbox.to_addr == to_addr)
    return int(session.scalar(stmt) or 0)


def log_request(
    session: Session,
    channel: str,
    method: str,
    path: str,
    status_code: int,
    idempotency_key: str | None,
    body: dict | None,
) -> None:
    session.add(
        RequestLog(
            channel=channel,
            method=method,
            path=path,
            status_code=status_code,
            idempotency_key=idempotency_key,
            body=body,
        )
    )
    session.flush()


def clear_all(session: Session) -> dict[str, int]:
    """Truncate every stub table and report what was removed before doing it."""
    cleared: dict[str, int] = {}
    for model, name in TABLES:
        cleared[name] = int(
            session.scalar(select(func.count()).select_from(model)) or 0
        )
        session.execute(delete(model))
    session.flush()
    return cleared


def rows_as_dicts(rows: Iterable[Any]) -> list[dict]:
    return [row.as_dict() for row in rows]
