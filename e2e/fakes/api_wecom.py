"""WeCom application-message stub (company WeChat 'message/send' shape)."""

from __future__ import annotations

import secrets

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .db import get_db
from .faults import consume_fault
from .models import Outbox
from .redisx import Idempotency
from .store import record_outbox

router = APIRouter(prefix="/cgi-bin", tags=["wecom"])


class TextBody(BaseModel):
    content: str


class CardAction(BaseModel):
    type: str = "1"
    url: str


class JumpItem(BaseModel):
    title: str
    url: str


class TemplateCard(BaseModel):
    card_type: str = "text_notice"
    main_title: dict = Field(default_factory=dict)
    sub_title_text: str | None = None
    jump_list: list[JumpItem] = Field(default_factory=list)
    card_action: CardAction | None = None


class WecomSendIn(BaseModel):
    touser: str
    msgtype: str = "text"
    agentid: int | None = None
    text: TextBody | None = None
    template_card: TemplateCard | None = None


@router.get("/gettoken")
def get_token(
    request: Request,
    corpid: str = Query(default=""),
    corpsecret: str = Query(default=""),
) -> dict:
    settings = request.app.state.settings
    if settings.wecom_corp_id and corpid != settings.wecom_corp_id:
        return {"errcode": 40013, "errmsg": "invalid corpid"}
    if settings.wecom_corp_secret and corpsecret != settings.wecom_corp_secret:
        return {"errcode": 40001, "errmsg": "invalid credential"}
    token = "wc_" + secrets.token_hex(16)
    request.app.state.redis.setex(
        settings.redis_prefix + ":wecom:token:" + corpid, 7200, token
    )
    return {
        "errcode": 0,
        "errmsg": "ok",
        "access_token": token,
        "expires_in": 7200,
    }


@router.post("/message/send")
async def send_message(
    payload: WecomSendIn,
    request: Request,
    access_token: str = Query(default=""),
    db: Session = Depends(get_db),
):
    fault = await consume_fault(db, "wecom", style="wecom")
    if fault is not None:
        return fault

    settings = request.app.state.settings
    if settings.wecom_corp_id:
        cached = request.app.state.redis.get(
            settings.redis_prefix + ":wecom:token:" + settings.wecom_corp_id
        )
        if not access_token or cached != access_token:
            return JSONResponse(
                {"errcode": 40014, "errmsg": "invalid access_token"}, status_code=200
            )

    if payload.msgtype == "text" and payload.text is None:
        return JSONResponse(
            {"errcode": 40008, "errmsg": "text.content is required"}, status_code=200
        )
    if payload.msgtype == "template_card" and payload.template_card is None:
        return JSONResponse(
            {"errcode": 40008, "errmsg": "template_card is required"}, status_code=200
        )
    if payload.msgtype not in ("text", "template_card"):
        return JSONResponse(
            {"errcode": 40006, "errmsg": "unsupported msgtype"}, status_code=200
        )

    idem_key = request.headers.get("idempotency-key")
    cache = Idempotency(request.app.state.redis, settings.redis_prefix)
    if idem_key:
        state, cached_payload = cache.begin("wecom:" + idem_key)
        if state == "hit" and cached_payload is not None:
            return JSONResponse(
                cached_payload, headers={"X-Fake-Idempotent-Replay": "true"}
            )
        if state == "busy":
            return JSONResponse(
                {"errcode": -1, "errmsg": "idempotent request in progress"},
                status_code=409,
            )

    msgid = "wcmsg_" + secrets.token_hex(8)
    body: dict = {
        "msgtype": payload.msgtype,
        "touser": payload.touser,
        "agentid": payload.agentid,
        "msgid": msgid,
    }
    buttons: list[dict] = []
    subject: str | None = None
    if payload.text is not None:
        body["text"] = {"content": payload.text.content}
        subject = payload.text.content[:64]
    if payload.template_card is not None:
        card = payload.template_card
        body["template_card"] = card.model_dump()
        buttons = [{"title": item.title, "url": item.url} for item in card.jump_list]
        if card.card_action is not None:
            buttons.append({"title": "查看详情", "url": card.card_action.url})
        if isinstance(card.main_title, dict):
            subject = str(card.main_title.get("title") or "")[:64] or None

    record_outbox(
        db,
        channel="wecom",
        to_addr=payload.touser,
        subject=subject,
        body=body,
        buttons=buttons,
        external_id=msgid,
        idempotency_key=idem_key,
        status="sent",
    )

    response = {"errcode": 0, "errmsg": "ok", "msgid": msgid}
    if idem_key:
        cache.finish("wecom:" + idem_key, response)
    return response


@router.get("/messages")
def list_sent(
    db: Session = Depends(get_db),
    touser: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict:
    """Convenience read used by integration checks before the outbox exists."""
    stmt = db.query(Outbox).filter(Outbox.channel == "wecom")
    if touser:
        stmt = stmt.filter(Outbox.to_addr == touser)
    rows = stmt.order_by(Outbox.created_at.asc()).limit(limit).all()
    return {"errcode": 0, "count": len(rows), "items": [row.as_dict() for row in rows]}
