"""E-signature stub: flows, fake signing page and signed completion callbacks."""

from __future__ import annotations

import json
import secrets
import time
import uuid
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import get_db
from .faults import consume_fault, pop_fault
from .models import EsignFlow
from .signing import signature_header
from .store import record_outbox

router = APIRouter(tags=["esign"])


class SignerIn(BaseModel):
    name: str
    mobile: str | None = None
    role: str = "signer"


class FlowIn(BaseModel):
    subject: str
    doc_name: str = "会员空间服务协议（示例）"
    signers: list[SignerIn] = Field(default_factory=list)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


@router.post("/esign/v1/flows")
async def create_flow(
    payload: FlowIn, request: Request, db: Session = Depends(get_db)
):
    fault = await consume_fault(db, "esign", style="generic")
    if fault is not None:
        return fault

    flow_id = "es_" + uuid.uuid4().hex[:16]
    signers = [
        {
            "name": signer.name,
            "role": signer.role,
            "mobile": signer.mobile,
            "sign_url": "/__fake/esign/"
            + flow_id
            + "/sign?token="
            + secrets.token_hex(8),
        }
        for signer in (payload.signers or [SignerIn(name="张三")])
    ]
    flow = EsignFlow(
        flow_id=flow_id,
        subject=payload.subject,
        doc_name=payload.doc_name,
        signers=signers,
        status="created",
        event_id="evt_" + secrets.token_hex(8),
    )
    db.add(flow)
    db.flush()
    return {
        "code": 0,
        "flow_id": flow_id,
        "status": flow.status,
        "doc_name": flow.doc_name,
        "sign_urls": [
            {"name": item["name"], "url": item["sign_url"]} for item in signers
        ],
    }


@router.get("/esign/v1/flows/{flow_id}")
def get_flow(flow_id: str, db: Session = Depends(get_db)):
    flow = db.scalar(select(EsignFlow).where(EsignFlow.flow_id == flow_id))
    if flow is None:
        return JSONResponse(
            {"code": "FLOW_NOT_FOUND", "flow_id": flow_id}, status_code=404
        )
    return {"code": 0, "flow": flow.as_dict()}


@router.get("/__fake/esign/{flow_id}")
def inspect_flow(flow_id: str, db: Session = Depends(get_db)):
    flow = db.scalar(select(EsignFlow).where(EsignFlow.flow_id == flow_id))
    if flow is None:
        return JSONResponse(
            {"code": "FLOW_NOT_FOUND", "flow_id": flow_id}, status_code=404
        )
    return {"ok": True, "flow": flow.as_dict()}


@router.get("/__fake/esign/{flow_id}/sign")
def fake_sign_page(flow_id: str, token: str = Query(default="")):
    """Placeholder signing page: the stub never renders a real contract."""
    return {
        "ok": True,
        "flow_id": flow_id,
        "token_present": bool(token),
        "hint": "POST /__fake/esign/<flow_id>/complete to simulate a signature",
    }


def _event_payload(flow: EsignFlow, event_type: str, occurred_at: datetime) -> dict:
    return {
        "event_id": flow.event_id,
        "event_type": event_type,
        "flow_id": flow.flow_id,
        "subject": flow.subject,
        "doc_name": flow.doc_name,
        "status": flow.status,
        "occurred_at": occurred_at.isoformat(),
        "signers": [
            {
                "name": item.get("name"),
                "role": item.get("role"),
                "signed_at": occurred_at.isoformat()
                if flow.status == "completed"
                else None,
            }
            for item in (flow.signers or [])
        ],
    }


async def deliver_callback(
    request: Request, db: Session, flow: EsignFlow, payload: dict
) -> dict:
    """POST the signed event to ESIGN_CALLBACK_URL and journal the attempt."""
    settings = request.app.state.settings
    url = settings.esign_callback_url
    if not url or not settings.esign_callback_secret:
        record_outbox(
            db,
            channel="esign_callback",
            to_addr=url or "(callback url not configured)",
            subject=payload["event_type"],
            body={"event_type": payload["event_type"], "reason": "not_configured"},
            event_id=payload["event_id"],
            status="skipped",
        )
        return {"delivered": False, "reason": "callback_not_configured"}

    raw = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    timestamp = int(time.time())
    headers = {
        "Content-Type": "application/json",
        "X-Fake-Signature": signature_header(
            settings.esign_callback_secret, timestamp, raw
        ),
        "X-Fake-Event-Id": payload["event_id"],
        "X-Fake-Event-Type": payload["event_type"],
    }
    transport = getattr(request.app.state, "callback_transport", None)
    try:
        async with httpx.AsyncClient(transport=transport, timeout=5.0) as client:
            response = await client.post(url, content=raw, headers=headers)
        result = {
            "delivered": response.status_code < 400,
            "http_status": response.status_code,
            "response_body": response.text[:400],
        }
    except httpx.HTTPError as exc:
        result = {
            "delivered": False,
            "http_status": None,
            "error": type(exc).__name__,
        }

    flow.callback_count = (flow.callback_count or 0) + 1
    record_outbox(
        db,
        channel="esign_callback",
        to_addr=url,
        subject=payload["event_type"],
        body={
            "event_type": payload["event_type"],
            "http_status": result.get("http_status"),
            "delivered": result["delivered"],
            "response_body": result.get("response_body"),
            "error": result.get("error"),
        },
        event_id=payload["event_id"],
        status="delivered" if result["delivered"] else "failed",
    )
    return result


async def _close_flow(
    request: Request,
    db: Session,
    flow_id: str,
    event_type: str,
    target_status: str,
    replay: bool,
):
    fault = await consume_fault(db, "esign", style="generic")
    if fault is not None:
        return fault

    flow = db.scalar(
        select(EsignFlow).where(EsignFlow.flow_id == flow_id).with_for_update()
    )
    if flow is None:
        return JSONResponse(
            {"code": "FLOW_NOT_FOUND", "flow_id": flow_id}, status_code=404
        )
    already_closed = flow.status in ("completed", "rejected")
    if already_closed and not replay:
        return JSONResponse(
            {
                "code": "FLOW_ALREADY_CLOSED",
                "flow_id": flow_id,
                "status": flow.status,
            },
            status_code=409,
        )

    occurred_at = _now()
    if not already_closed:
        flow.status = target_status
        flow.completed_at = occurred_at
        db.flush()

    payload = _event_payload(flow, event_type, occurred_at)
    deliveries = [await deliver_callback(request, db, flow, payload)]

    duplicate_fault = pop_fault(db, "esign", modes=("duplicate",))
    if duplicate_fault is not None:
        deliveries.append(await deliver_callback(request, db, flow, payload))

    return {
        "code": "OK",
        "flow_id": flow_id,
        "status": flow.status,
        "event_id": payload["event_id"],
        "event_type": event_type,
        "replayed": replay,
        "delivery_count": len(deliveries),
        "deliveries": deliveries,
        "delivery": deliveries[0],
    }


@router.post("/__fake/esign/{flow_id}/complete")
async def complete_flow(
    flow_id: str,
    request: Request,
    replay: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    return await _close_flow(
        request, db, flow_id, "esign.completed", "completed", replay
    )


@router.post("/__fake/esign/{flow_id}/reject")
async def reject_flow(
    flow_id: str,
    request: Request,
    replay: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    return await _close_flow(request, db, flow_id, "esign.rejected", "rejected", replay)
