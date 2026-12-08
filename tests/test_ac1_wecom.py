"""AC1 - one WeCom application message produces exactly one complete outbox row."""

from __future__ import annotations

import os

CORP_ID = os.environ["FAKES_WECOM_CORP_ID"]
CORP_SECRET = os.environ["FAKES_WECOM_CORP_SECRET"]
TEXT = "会员空间平台联调：访客张三已到访 A 座前台。"


def _token(client) -> str:
    response = client.get(
        "/cgi-bin/gettoken", params={"corpid": CORP_ID, "corpsecret": CORP_SECRET}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["errcode"] == 0
    return body["access_token"]


def test_ac1_wecom_text_send_records_one_complete_row(client):
    token = _token(client)
    sent = client.post(
        "/cgi-bin/message/send",
        params={"access_token": token},
        json={
            "touser": "zhangsan",
            "msgtype": "text",
            "agentid": 1000012,
            "text": {"content": TEXT},
        },
    )
    assert sent.status_code == 200
    assert sent.json()["errcode"] == 0
    msgid = sent.json()["msgid"]
    assert msgid.startswith("wcmsg_")

    outbox = client.get("/__fake/outbox", params={"channel": "wecom", "to": "zhangsan"})
    assert outbox.status_code == 200
    payload = outbox.json()
    assert payload["count"] == 1
    row = payload["items"][0]
    assert row["channel"] == "wecom"
    assert row["to"] == "zhangsan"
    assert row["body"]["text"]["content"] == TEXT
    assert row["body"]["agentid"] == 1000012
    assert row["external_id"] == msgid
    assert row["status"] == "sent"
    assert row["created_at"]


def test_wecom_card_send_records_buttons_and_title(client):
    token = _token(client)
    card = {
        "card_type": "text_notice",
        "main_title": {"title": "访客到访提醒", "desc": "张三 已到达前台"},
        "sub_title_text": "请到 A 座一层接待",
        "jump_list": [
            {"title": "查看访客详情", "url": "https://example.test/visits/1001"},
            {"title": "放行指引", "url": "https://example.test/help/access"},
        ],
        "card_action": {"type": "1", "url": "https://example.test/visits/1001"},
    }
    sent = client.post(
        "/cgi-bin/message/send",
        params={"access_token": token},
        json={
            "touser": "lisi",
            "msgtype": "template_card",
            "agentid": 1000012,
            "template_card": card,
        },
    )
    assert sent.json()["errcode"] == 0

    row = client.get("/__fake/outbox", params={"channel": "wecom", "to": "lisi"}).json()[
        "items"
    ][0]
    assert row["subject"] == "访客到访提醒"
    assert row["body"]["template_card"]["main_title"]["desc"] == "张三 已到达前台"
    assert [item["title"] for item in row["buttons"]] == [
        "查看访客详情",
        "放行指引",
        "查看详情",
    ]
    assert row["buttons"][0]["url"] == "https://example.test/visits/1001"


def test_wecom_rejects_invalid_access_token(client):
    _token(client)
    sent = client.post(
        "/cgi-bin/message/send",
        params={"access_token": "not-a-real-token"},
        json={"touser": "zhangsan", "msgtype": "text", "text": {"content": TEXT}},
    )
    assert sent.status_code == 200
    assert sent.json()["errcode"] == 40014
    assert client.get("/__fake/outbox").json()["count"] == 0


def test_wecom_idempotency_key_prevents_duplicate_outbox(client):
    token = _token(client)
    body = {"touser": "zhangsan", "msgtype": "text", "text": {"content": TEXT}}
    headers = {"Idempotency-Key": "visit-1001-notify"}
    first = client.post(
        "/cgi-bin/message/send", params={"access_token": token}, json=body, headers=headers
    )
    second = client.post(
        "/cgi-bin/message/send", params={"access_token": token}, json=body, headers=headers
    )
    assert first.json()["msgid"] == second.json()["msgid"]
    assert second.headers.get("x-fake-idempotent-replay") == "true"
    assert client.get("/__fake/outbox").json()["count"] == 1
