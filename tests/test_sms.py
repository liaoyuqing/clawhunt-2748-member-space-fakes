"""SMS stub records template id and variables without sending anything."""

from __future__ import annotations

import os

TOKEN = os.environ["FAKES_SMS_TOKEN"]
AUTH = {"Authorization": "Bearer " + TOKEN}


def test_sms_send_records_template_and_variables(client):
    response = client.post(
        "/sms/v1/send",
        json={
            "mobile": "13800000000",
            "template_id": "SMS_VISIT_PASS",
            "variables": {"code": "K7QP-3M9X", "expires_at": "2026-12-08 21:30"},
        },
        headers=AUTH,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["code"] == "OK"
    assert body["biz_id"].startswith("sms_")
    assert "K7QP-3M9X" in body["rendered"]

    row = client.get("/__fake/outbox", params={"channel": "sms", "to": "13800000000"}).json()[
        "items"
    ][0]
    assert row["template_id"] == "SMS_VISIT_PASS"
    assert row["body"]["variables"]["code"] == "K7QP-3M9X"
    assert row["body"]["rendered"] == body["rendered"]
    assert row["external_id"] == body["biz_id"]


def test_sms_rejects_missing_bearer_token(client):
    response = client.post(
        "/sms/v1/send", json={"mobile": "13800000000", "template_id": "SMS_VISIT_PASS"}
    )
    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHORIZED"


def test_sms_rejects_malformed_mobile(client):
    response = client.post(
        "/sms/v1/send",
        json={"mobile": "not-a-number", "template_id": "SMS_VISIT_PASS"},
        headers=AUTH,
    )
    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_MOBILE"


def test_sms_template_catalogue_is_readable(client):
    body = client.get("/sms/v1/templates").json()
    assert body["count"] == 2
    assert {item["template_id"] for item in body["items"]} == {
        "SMS_VISIT_PASS",
        "SMS_SIGN_REMINDER",
    }
