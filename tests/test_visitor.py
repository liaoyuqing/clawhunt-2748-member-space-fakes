"""Visitor pass stub: code format, expiry window and single redemption."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from e2e.fakes.db import session_scope
from e2e.fakes.models import VisitorPass

CODE_PATTERN = re.compile(r"^[A-Z2-9]{4}-[A-Z2-9]{4}$")


def _create_pass(client, **overrides) -> dict:
    payload = {
        "site_id": "site-demo-01",
        "visitor_name": "张三",
        "host_name": "李四",
        "ttl_seconds": 1800,
    }
    payload.update(overrides)
    response = client.post("/visitor/v1/passes", json=payload)
    assert response.status_code == 200
    return response.json()


def test_visitor_pass_code_and_expiry(client):
    body = _create_pass(client)
    assert body["code"] == "OK"
    assert CODE_PATTERN.match(body["visitor_code"])
    expires = datetime.fromisoformat(body["expires_at"])
    assert expires > datetime.now(timezone.utc)
    assert body["qr_payload"] == "MEMBERSPACE-VISIT:" + body["visitor_code"].replace("-", "")


def test_visitor_redeem_once_then_conflict(client):
    body = _create_pass(client)
    code = body["visitor_code"]

    first = client.post("/visitor/v1/passes/" + code + "/redeem")
    assert first.status_code == 200
    assert first.json()["status"] == "redeemed"
    assert first.json()["redeemed_at"]

    second = client.post("/visitor/v1/passes/" + code + "/redeem")
    assert second.status_code == 409
    assert second.json()["code"] == "PASS_ALREADY_REDEEMED"
    assert second.json()["redeemed_at"] == first.json()["redeemed_at"]

    # Case and dash-insensitive lookup hits the same pass.
    relaxed = client.post("/visitor/v1/passes/" + code.replace("-", "").lower() + "/redeem")
    assert relaxed.status_code == 409


def test_expired_pass_is_rejected(client):
    body = _create_pass(client)
    code = body["visitor_code"]
    with session_scope() as session:
        row = (
            session.query(VisitorPass)
            .filter(VisitorPass.code_norm == code.replace("-", ""))
            .one()
        )
        row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)

    response = client.post("/visitor/v1/passes/" + code + "/redeem")
    assert response.status_code == 410
    assert response.json()["code"] == "PASS_EXPIRED"


def test_unknown_visitor_code_returns_404(client):
    response = client.post("/visitor/v1/passes/ZZZZ-9999/redeem")
    assert response.status_code == 404
    assert response.json()["code"] == "PASS_NOT_FOUND"


def test_visitor_pass_inspection_endpoint(client):
    created = _create_pass(client)
    listed = client.get(
        "/__fake/visitor/passes", params={"code": created["visitor_code"]}
    ).json()
    assert listed["count"] == 1
    assert listed["items"][0]["site_id"] == "site-demo-01"
    assert listed["items"][0]["status"] == "active"
