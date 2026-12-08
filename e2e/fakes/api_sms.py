"""SMS stub: template id + variables are recorded, nothing leaves the process."""

from __future__ import annotations

import re
import uuid

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .db import get_db
from .faults import consume_fault
from .store import record_outbox

router = APIRouter(prefix="/sms/v1", tags=["sms"])

MOBILE_PATTERN = re.compile(r"^1[3-9][0-9]{9}$")

SMS_TEMPLATES: dict[str, str] = {
    "SMS_VISIT_PASS": "您的访客码 {code} 将于 {expires_at} 失效，请在前台出示。",
    "SMS_SIGN_REMINDER": "您有一份《{doc_name}》待签署，请打开 {sign_url} 完成签署。",
}


class SmsSendIn(BaseModel):
    mobile: str
    template_id: str
    variables: dict[str, str] = Field(default_factory=dict)
    sign_name: str = "会员空间平台"


def render_template(template_id: str, variables: dict[str, str]) -> str:
    template = SMS_TEMPLATES.get(template_id, "模板 " + template_id)
    rendered = template
    for key, value in variables.items():
        rendered = rendered.replace("{" + key + "}", str(value))
    return rendered


@router.post("/send")
async def send_sms(
    payload: SmsSendIn,
    request: Request,
    authorization: str = Header(default=""),
    db: Session = Depends(get_db),
):
    fault = await consume_fault(db, "sms", style="generic")
    if fault is not None:
        return fault

    settings = request.app.state.settings
    if settings.sms_token:
        expected = "Bearer " + settings.sms_token
        if authorization != expected:
            return JSONResponse(
                {"code": "UNAUTHORIZED", "message": "bearer token mismatch"},
                status_code=401,
            )

    if not MOBILE_PATTERN.match(payload.mobile):
        return JSONResponse(
            {"code": "INVALID_MOBILE", "message": "mobile must be 11 digits"},
            status_code=400,
        )

    biz_id = "sms_" + uuid.uuid4().hex
    idem_key = request.headers.get("idempotency-key")
    if idem_key:
        cached = request.app.state.redis.get(
            settings.redis_prefix + ":idem:sms:" + idem_key
        )
        if isinstance(cached, bytes):
            cached = cached.decode("utf-8")
        if cached:
            return JSONResponse({"code": "OK", "biz_id": cached}, headers={"X-Fake-Idempotent-Replay": "true"})
        request.app.state.redis.set(
            settings.redis_prefix + ":idem:sms:" + idem_key, biz_id, ex=86400
        )

    rendered = render_template(payload.template_id, payload.variables)
    row = record_outbox(
        db,
        channel="sms",
        to_addr=payload.mobile,
        template_id=payload.template_id,
        subject=rendered[:64],
        body={
            "template_id": payload.template_id,
            "variables": payload.variables,
            "rendered": rendered,
            "sign_name": payload.sign_name,
        },
        external_id=biz_id,
        idempotency_key=idem_key,
        status="sent",
    )
    return {
        "code": "OK",
        "biz_id": biz_id,
        "outbox_id": str(row.id),
        "rendered": rendered,
    }


@router.get("/templates")
def list_templates(limit: int = Query(default=50, ge=1, le=100)) -> dict:
    items = [
        {"template_id": key, "content": value}
        for key, value in list(SMS_TEMPLATES.items())[:limit]
    ]
    return {"code": "OK", "count": len(items), "items": items}
