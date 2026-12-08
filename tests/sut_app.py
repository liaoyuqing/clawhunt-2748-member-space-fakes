"""Reference receiver that stands in for the platform during E2E runs.

It is deliberately tiny: verify the HMAC-SHA256 callback signature, reject with
401 when it does not match, and de-duplicate by event id.  The business system
under test owns its own implementation; this module only proves the stub's
signature contract end to end.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from e2e.fakes.signing import verify_signature

app = FastAPI(title="Reference SUT callback receiver", version="1.0.0")

_received: list[dict] = []
_events: dict[str, dict] = {}


def _secret() -> str:
    return os.environ.get("ESIGN_CALLBACK_SECRET", "")


def _tolerance() -> int:
    return int(os.environ.get("ESIGN_SIGNATURE_TOLERANCE", "300"))


def received_events() -> list[dict]:
    return [dict(item) for item in _received]


def reset() -> None:
    _received.clear()
    _events.clear()


@app.post("/callbacks/esign")
async def esign_callback(request: Request):
    raw = await request.body()
    ok, reason = verify_signature(
        _secret(),
        request.headers.get("x-fake-signature", ""),
        raw,
        tolerance=_tolerance(),
    )
    if not ok:
        return JSONResponse(
            {"code": "SIGNATURE_INVALID", "reason": reason}, status_code=401
        )
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JSONResponse({"code": "BAD_JSON"}, status_code=400)

    event_id = str(payload.get("event_id", ""))
    duplicate = event_id in _events
    if not duplicate:
        _events[event_id] = payload
    _received.append(
        {
            "event_id": event_id,
            "event_type": payload.get("event_type"),
            "flow_id": payload.get("flow_id"),
            "duplicate": duplicate,
            "verified": True,
            "received_at": datetime.now(timezone.utc).isoformat(),
        }
    )
    return {"code": "OK", "duplicate": duplicate, "processed": 0 if duplicate else 1}


@app.get("/__sut/events")
def list_events():
    return {"count": len(_received), "items": received_events()}


@app.post("/__sut/reset")
def reset_endpoint():
    reset()
    return {"ok": True}
