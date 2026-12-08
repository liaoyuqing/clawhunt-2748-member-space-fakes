"""Inspection surface: request log, outbox assertions and service state."""

from __future__ import annotations

import os

CORP_ID = os.environ["FAKES_WECOM_CORP_ID"]
CORP_SECRET = os.environ["FAKES_WECOM_CORP_SECRET"]


def test_request_log_records_inbound_calls(client):
    client.get(
        "/cgi-bin/gettoken", params={"corpid": CORP_ID, "corpsecret": CORP_SECRET}
    )
    log = client.get("/__fake/requests", params={"channel": "wecom"}).json()
    assert log["count"] >= 1
    entry = log["items"][-1]
    assert entry["path"] == "/cgi-bin/gettoken"
    assert entry["method"] == "GET"
    assert entry["status_code"] == 200


def test_assert_outbox_endpoint_reports_match_and_mismatch(client):
    token = client.get(
        "/cgi-bin/gettoken", params={"corpid": CORP_ID, "corpsecret": CORP_SECRET}
    ).json()["access_token"]
    client.post(
        "/cgi-bin/message/send",
        params={"access_token": token},
        json={"touser": "zhangsan", "msgtype": "text", "text": {"content": "assert"}},
    )

    matched = client.get(
        "/__fake/assert/outbox",
        params={"channel": "wecom", "to": "zhangsan", "count": 1},
    ).json()
    assert matched["ok"] is True
    assert matched["matched"] == 1

    mismatched = client.get(
        "/__fake/assert/outbox",
        params={"channel": "wecom", "to": "zhangsan", "count": 2},
    ).json()
    assert mismatched["ok"] is False
    assert mismatched["matched"] == 1
    assert mismatched["expected"] == 2


def test_state_endpoint_reports_configuration_flags(client):
    body = client.get("/__fake/state").json()
    assert body["service"] == "e2e-fakes"
    assert body["version"] == "1.0.0"
    assert body["callback_url_configured"] is True
    assert body["callback_secret_configured"] is True


def test_sms_outbox_filter_matches_only_the_addressed_number(client):
    headers = {"Authorization": "Bearer " + os.environ["FAKES_SMS_TOKEN"]}
    for mobile in ("13800000000", "13900000001"):
        client.post(
            "/sms/v1/send",
            json={"mobile": mobile, "template_id": "SMS_VISIT_PASS", "variables": {}},
            headers=headers,
        )
    body = client.get("/__fake/outbox", params={"channel": "sms", "to": "13900000001"}).json()
    assert body["count"] == 1
    assert body["items"][0]["to"] == "13900000001"


def test_unknown_route_is_404(client):
    assert client.get("/does-not-exist").status_code == 404
