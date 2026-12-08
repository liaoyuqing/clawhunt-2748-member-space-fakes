"""AC3 - healthz is 200 after compose up and reset empties the outbox."""

from __future__ import annotations

import os

import redis

CORP_ID = os.environ["FAKES_WECOM_CORP_ID"]
CORP_SECRET = os.environ["FAKES_WECOM_CORP_SECRET"]


def _seed_one_message(client) -> None:
    token = client.get(
        "/cgi-bin/gettoken", params={"corpid": CORP_ID, "corpsecret": CORP_SECRET}
    ).json()["access_token"]
    sent = client.post(
        "/cgi-bin/message/send",
        params={"access_token": token},
        json={"touser": "zhangsan", "msgtype": "text", "text": {"content": "reset 用例"}},
    )
    assert sent.json()["errcode"] == 0


def test_ac3_healthz_returns_200(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["checks"] == {"db": "ok", "redis": "ok"}
    assert body["service"] == "e2e-fakes"


def test_ac3_reset_empties_outbox(client):
    _seed_one_message(client)
    assert client.get("/__fake/outbox").json()["count"] == 1

    reset = client.post("/__fake/reset")
    assert reset.status_code == 200
    body = reset.json()
    assert body["ok"] is True
    assert body["cleared"]["outbox"] == 1

    outbox = client.get("/__fake/outbox").json()
    assert outbox["count"] == 0
    assert outbox["items"] == []


def test_healthz_reports_degraded_when_redis_is_down(client, monkeypatch):
    unreachable = redis.Redis(
        host="redis.invalid", port=6390, socket_connect_timeout=0.2
    )
    monkeypatch.setattr(client.app.state, "redis", unreachable)
    response = client.get("/healthz")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "degraded"
    assert body["checks"]["redis"] == "error"
    assert body["checks"]["db"] == "ok"
