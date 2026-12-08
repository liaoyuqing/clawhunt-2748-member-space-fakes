"""Create the stub tables (outbox, request log, faults, flows, visitor passes)."""

from __future__ import annotations

import os

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001_init"
down_revision = None
branch_labels = None
depends_on = None

SCHEMA = os.environ.get("FAKES_DB_SCHEMA") or None


def _kw() -> dict:
    return {"schema": SCHEMA} if SCHEMA else {}


def upgrade() -> None:
    op.create_table(
        "fake_outbox",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("channel", sa.String(24), nullable=False),
        sa.Column("to_addr", sa.String(256), nullable=False),
        sa.Column("template_id", sa.String(64), nullable=True),
        sa.Column("subject", sa.String(256), nullable=True),
        sa.Column("body", postgresql.JSONB(), nullable=False),
        sa.Column("buttons", postgresql.JSONB(), nullable=True),
        sa.Column("external_id", sa.String(64), nullable=True),
        sa.Column("event_id", sa.String(64), nullable=True),
        sa.Column("idempotency_key", sa.String(128), nullable=True),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        **_kw(),
    )
    op.create_index("ix_fake_outbox_channel", "fake_outbox", ["channel"], schema=SCHEMA)
    op.create_index("ix_fake_outbox_to_addr", "fake_outbox", ["to_addr"], schema=SCHEMA)
    op.create_index(
        "ix_fake_outbox_external_id", "fake_outbox", ["external_id"], schema=SCHEMA
    )
    op.create_index("ix_fake_outbox_event_id", "fake_outbox", ["event_id"], schema=SCHEMA)
    op.create_index(
        "ix_fake_outbox_created_at", "fake_outbox", ["created_at"], schema=SCHEMA
    )

    op.create_table(
        "fake_request_log",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("channel", sa.String(24), nullable=False),
        sa.Column("method", sa.String(8), nullable=False),
        sa.Column("path", sa.String(256), nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=True),
        sa.Column("body", postgresql.JSONB(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        **_kw(),
    )
    op.create_index(
        "ix_fake_request_log_channel", "fake_request_log", ["channel"], schema=SCHEMA
    )
    op.create_index(
        "ix_fake_request_log_path", "fake_request_log", ["path"], schema=SCHEMA
    )
    op.create_index(
        "ix_fake_request_log_created_at", "fake_request_log", ["created_at"], schema=SCHEMA
    )

    op.create_table(
        "fake_fault",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("channel", sa.String(16), nullable=False),
        sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("times_remaining", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("errcode", sa.Integer(), nullable=True),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("delay_ms", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        **_kw(),
    )
    op.create_index("ix_fake_fault_channel", "fake_fault", ["channel"], schema=SCHEMA)

    op.create_table(
        "fake_esign_flow",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("flow_id", sa.String(64), nullable=False, unique=True),
        sa.Column("subject", sa.String(256), nullable=False),
        sa.Column("doc_name", sa.String(256), nullable=False),
        sa.Column("signers", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("event_id", sa.String(64), nullable=False),
        sa.Column("callback_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        **_kw(),
    )
    op.create_index(
        "ix_fake_esign_flow_flow_id", "fake_esign_flow", ["flow_id"], schema=SCHEMA
    )

    op.create_table(
        "fake_visitor_pass",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("code", sa.String(16), nullable=False, unique=True),
        sa.Column("code_norm", sa.String(16), nullable=False, unique=True),
        sa.Column("site_id", sa.String(64), nullable=False),
        sa.Column("visitor_name", sa.String(64), nullable=False),
        sa.Column("host_name", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("redeemed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        **_kw(),
    )
    op.create_index(
        "ix_fake_visitor_pass_site_id", "fake_visitor_pass", ["site_id"], schema=SCHEMA
    )
    op.create_index(
        "ix_fake_visitor_pass_expires_at",
        "fake_visitor_pass",
        ["expires_at"],
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_table("fake_visitor_pass", **_kw())
    op.drop_table("fake_esign_flow", **_kw())
    op.drop_table("fake_fault", **_kw())
    op.drop_table("fake_request_log", **_kw())
    op.drop_table("fake_outbox", **_kw())
