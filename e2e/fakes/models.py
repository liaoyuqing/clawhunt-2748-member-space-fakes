"""SQLAlchemy 2.0 tables owned by the stub service.

Records live in PostgreSQL 16 so an outbox assertion survives a restart and can
be inspected with plain SQL during integration debugging.
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

SCHEMA = os.environ.get("FAKES_DB_SCHEMA") or None
SCHEMA_KW = {"schema": SCHEMA} if SCHEMA else {}


class Base(DeclarativeBase):
    pass


class Outbox(Base):
    """One row per outbound call the stub accepted (nothing is really sent)."""

    __tablename__ = "fake_outbox"
    __table_args__ = SCHEMA_KW

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    channel: Mapped[str] = mapped_column(String(24), index=True)
    to_addr: Mapped[str] = mapped_column(String(256), index=True)
    template_id: Mapped[str | None] = mapped_column(String(64))
    subject: Mapped[str | None] = mapped_column(String(256))
    body: Mapped[dict] = mapped_column(JSONB, default=dict)
    buttons: Mapped[list | None] = mapped_column(JSONB)
    external_id: Mapped[str | None] = mapped_column(String(64), index=True)
    event_id: Mapped[str | None] = mapped_column(String(64), index=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(24), default="sent")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )

    def as_dict(self) -> dict:
        return {
            "id": str(self.id),
            "channel": self.channel,
            "to": self.to_addr,
            "template_id": self.template_id,
            "subject": self.subject,
            "body": self.body or {},
            "buttons": self.buttons or [],
            "external_id": self.external_id,
            "event_id": self.event_id,
            "status": self.status,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class RequestLog(Base):
    """Inbound request record, the assertion surface for 'did the SUT call us'."""

    __tablename__ = "fake_request_log"
    __table_args__ = SCHEMA_KW

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    channel: Mapped[str] = mapped_column(String(24), index=True)
    method: Mapped[str] = mapped_column(String(8))
    path: Mapped[str] = mapped_column(String(256), index=True)
    status_code: Mapped[int] = mapped_column(Integer)
    idempotency_key: Mapped[str | None] = mapped_column(String(128))
    body: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )

    def as_dict(self) -> dict:
        return {
            "id": str(self.id),
            "channel": self.channel,
            "method": self.method,
            "path": self.path,
            "status_code": self.status_code,
            "idempotency_key": self.idempotency_key,
            "body": self.body or {},
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class Fault(Base):
    """A programmable response queued for the next N calls of one channel."""

    __tablename__ = "fake_fault"
    __table_args__ = SCHEMA_KW

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    channel: Mapped[str] = mapped_column(String(16), index=True)
    mode: Mapped[str] = mapped_column(String(16))
    times_remaining: Mapped[int] = mapped_column(Integer, default=1)
    errcode: Mapped[int | None] = mapped_column(Integer)
    http_status: Mapped[int | None] = mapped_column(Integer)
    delay_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    def as_dict(self) -> dict:
        return {
            "id": str(self.id),
            "channel": self.channel,
            "mode": self.mode,
            "times_remaining": self.times_remaining,
            "errcode": self.errcode,
            "http_status": self.http_status,
            "delay_ms": self.delay_ms,
        }


class EsignFlow(Base):
    """Signature flow state; callbacks are signed with the shared HMAC key."""

    __tablename__ = "fake_esign_flow"
    __table_args__ = SCHEMA_KW

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    flow_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    subject: Mapped[str] = mapped_column(String(256))
    doc_name: Mapped[str] = mapped_column(String(256))
    signers: Mapped[list] = mapped_column(JSONB, default=list)
    status: Mapped[str] = mapped_column(String(24), default="created")
    event_id: Mapped[str] = mapped_column(String(64))
    callback_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    def as_dict(self) -> dict:
        return {
            "flow_id": self.flow_id,
            "subject": self.subject,
            "doc_name": self.doc_name,
            "signers": self.signers or [],
            "status": self.status,
            "event_id": self.event_id,
            "callback_count": self.callback_count,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
        }


class VisitorPass(Base):
    """Door-gate visitor code with an expiry and a single redemption."""

    __tablename__ = "fake_visitor_pass"
    __table_args__ = SCHEMA_KW

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    code: Mapped[str] = mapped_column(String(16), unique=True, index=True)
    code_norm: Mapped[str] = mapped_column(String(16), unique=True, index=True)
    site_id: Mapped[str] = mapped_column(String(64), index=True)
    visitor_name: Mapped[str] = mapped_column(String(64))
    host_name: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="active")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    redeemed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    def as_dict(self) -> dict:
        return {
            "pass_id": str(self.id),
            "code": self.code,
            "site_id": self.site_id,
            "visitor_name": self.visitor_name,
            "host_name": self.host_name,
            "status": self.status,
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "redeemed_at": self.redeemed_at.isoformat() if self.redeemed_at else None,
        }
