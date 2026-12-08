"""Programmable responses: error codes, delays, duplicate callbacks."""

from __future__ import annotations

import os
import time

from tests import sut_app

CORP_ID = os.environ["FAKES_WECOM_CORP_ID"]
CORP_SECRET = os.environ["FAKES_WECOM_CORP_SECRET"]


def _token(client) -> str:
    return client.get(
        "/cgi-bin/gettoken", params={"corpid": CORP_ID, "corpsecret": CORP_SECRET}
    ).json()["access_token"]


def test_error_fault_returns_errcode_and_skips_outbox(client):
    token = _token(client)
    armed = client.post(
        "/__fake/faults",
        json={"channel": "wecom", "mode": "error", "times": 1, "errcode": 45009},
    )
    assert armed.json()["armed"] == 1

    sent = client.post(
        "/cgi-bin/message/send",
        params={"access_token": token},
        json={"touser": "zhangsan", "msgtype": "text", "text": {"content": "fault"}},
    )
    assert sent.status_code == 200
    assert sent.json()["errcode"] == 45009
    assert client.get("/__fake/outbox").json()["count"] == 0


def test_http_status_fault_is_passed_through(client):
    token = _token(client)
    client.post(
        "/__fake/faults",
        json={
            "channel": "wecom",
            "mode": "http_status",
            "times": 1,
            "http_status": 503,
            "errcode": 40001,
        },
    )
    sent = client.post(
        "/cgi-bin/message/send",
        params={"access_token": token},
        json={"touser": "zhangsan", "msgtype": "text", "text": {"content": "fault"}},
    )
    assert sent.status_code == 503
    assert sent.json()["errcode"] == 40001


def test_timeout_fault_delays_then_returns_504(client):
    client.post(
        "/__fake/faults",
        json={"channel": "visitor", "mode": "timeout", "times": 1, "delay_ms": 400},
    )
    started = time.perf_counter()
    response = client.post("/visitor/v1/passes", json={"visitor_name": "张三"})
    elapsed = time.perf_counter() - started

    assert response.status_code == 504
    assert elapsed >= 0.35
    assert client.get("/__fake/visitor/passes").json()["count"] == 0


def test_duplicate_fault_sends_the_same_event_twice(client):
    client.post(
        "/__fake/faults",
        json={"channel": "esign", "mode": "duplicate", "times": 1},
    )
    flow = client.post(
        "/esign/v1/flows", json={"subject": "重复回调用例", "signers": [{"name": "张三"}]}
    ).json()
    completed = client.post("/__fake/esign/" + flow["flow_id"] + "/complete")
    assert completed.status_code == 200
    assert completed.json()["delivery_count"] == 2

    events = sut_app.received_events()
    assert len(events) == 2
    assert events[0]["event_id"] == events[1]["event_id"]
    assert events[1]["duplicate"] is True


def test_fault_inventory_and_clear(client):
    client.post("/__fake/faults", json={"channel": "sms", "mode": "error", "times": 2})
    listed = client.get("/__fake/faults").json()
    assert listed["count"] == 2
    assert {item["channel"] for item in listed["items"]} == {"sms"}

    cleared = client.delete("/__fake/faults").json()
    assert cleared["cleared"] == 2
    assert client.get("/__fake/faults").json()["count"] == 0
