"""Smoke test for a running stack: all four stubs plus signature and reset.

Run inside the compose network (see README):

    docker compose --profile smoke run --rm smoke
"""

from __future__ import annotations

import os
import sys
import time

import httpx

BASE = os.environ.get("FAKES_BASE_URL", "http://fakes:8080").rstrip("/")
SUT = os.environ.get("SUT_BASE_URL", "http://sut-demo:8099").rstrip("/")
CORP_ID = os.environ.get("FAKES_WECOM_CORP_ID", "ww_demo_corp")
CORP_SECRET = os.environ.get("FAKES_WECOM_CORP_SECRET", "demo_corp_secret")
SMS_TOKEN = os.environ.get("FAKES_SMS_TOKEN", "demo-sms-token")

FAILURES: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    print("[" + ("PASS" if condition else "FAIL") + "] " + name + (" " + detail if detail else ""))
    if not condition:
        FAILURES.append(name)


def main() -> int:
    with httpx.Client(base_url=BASE, timeout=10.0) as client:
        health = client.get("/healthz")
        check("AC3 /healthz", health.status_code == 200 and health.json()["status"] == "ok", str(health.json()))

        reset = client.post("/__fake/reset")
        check("AC3 reset", reset.status_code == 200, str(reset.json()["cleared"]))
        check("AC3 outbox empty after reset", client.get("/__fake/outbox").json()["count"] == 0)

        token = client.get(
            "/cgi-bin/gettoken", params={"corpid": CORP_ID, "corpsecret": CORP_SECRET}
        ).json()["access_token"]
        sent = client.post(
            "/cgi-bin/message/send",
            params={"access_token": token},
            json={
                "touser": "zhangsan",
                "msgtype": "text",
                "agentid": 1000012,
                "text": {"content": "冒烟：访客张三已到访 A 座前台"},
            },
        ).json()
        rows = client.get("/__fake/outbox", params={"channel": "wecom", "to": "zhangsan"}).json()
        check(
            "AC1 wecom outbox=1 with recipient and content",
            sent.get("errcode") == 0
            and rows["count"] == 1
            and rows["items"][0]["to"] == "zhangsan"
            and rows["items"][0]["body"]["text"]["content"].startswith("冒烟"),
            "msgid=" + str(sent.get("msgid")),
        )

        sms = client.post(
            "/sms/v1/send",
            json={
                "mobile": "13800000000",
                "template_id": "SMS_VISIT_PASS",
                "variables": {"code": "K7QP-3M9X", "expires_at": "2026-12-08 21:30"},
            },
            headers={"Authorization": "Bearer " + SMS_TOKEN},
        ).json()
        sms_rows = client.get("/__fake/outbox", params={"channel": "sms"}).json()
        check(
            "SMS template and variables recorded",
            sms.get("code") == "OK"
            and sms_rows["count"] == 1
            and sms_rows["items"][0]["template_id"] == "SMS_VISIT_PASS",
            "biz_id=" + str(sms.get("biz_id")),
        )

        flow = client.post(
            "/esign/v1/flows",
            json={
                "subject": "会员空间服务协议（示例）",
                "signers": [{"name": "张三", "role": "party_a"}, {"name": "李四", "role": "party_b"}],
            },
        ).json()
        completed = client.post("/__fake/esign/" + flow["flow_id"] + "/complete")
        completion = completed.json()
        check(
            "AC2 signed callback accepted by SUT (200)",
            completed.status_code == 200
            and completion["delivery"]["delivered"] is True
            and completion["delivery"]["http_status"] == 200,
            "flow=" + flow["flow_id"],
        )
        events = httpx.get(SUT + "/__sut/events", timeout=10.0).json()
        check(
            "AC2 SUT verified the signature",
            events["count"] >= 1 and events["items"][-1]["verified"] is True,
            "events=" + str(events["count"]),
        )

        tampered = httpx.post(
            SUT + "/callbacks/esign",
            content=b'{"event_id":"evt_smoke_tampered"}',
            headers={
                "Content-Type": "application/json",
                "X-Fake-Signature": "t=" + str(int(time.time())) + ",v1=" + "0" * 64,
            },
            timeout=10.0,
        )
        check(
            "AC2 tampered signature rejected with 401",
            tampered.status_code == 401 and tampered.json()["reason"] == "signature_mismatch",
            str(tampered.json()),
        )

        pass_body = client.post(
            "/visitor/v1/passes", json={"visitor_name": "张三", "site_id": "site-demo-01"}
        ).json()
        first = client.post("/visitor/v1/passes/" + pass_body["visitor_code"] + "/redeem")
        second = client.post("/visitor/v1/passes/" + pass_body["visitor_code"] + "/redeem")
        check(
            "Visitor pass issued, redeemed once, second redeem 409",
            pass_body["status"] == "active"
            and first.status_code == 200
            and second.status_code == 409
            and second.json()["code"] == "PASS_ALREADY_REDEEMED",
            "code=" + pass_body["visitor_code"],
        )

        client.post(
            "/__fake/faults",
            json={"channel": "wecom", "mode": "timeout", "times": 1, "delay_ms": 1200},
        )
        timed_out = False
        try:
            with httpx.Client(base_url=BASE, timeout=0.4) as impatient:
                impatient.post(
                    "/cgi-bin/message/send",
                    params={"access_token": token},
                    json={"touser": "zhangsan", "msgtype": "text", "text": {"content": "timeout"}},
                )
        except httpx.TimeoutException:
            timed_out = True
        client.delete("/__fake/faults")
        check("Programmable timeout makes the caller time out", timed_out)

        final_reset = client.post("/__fake/reset").json()
        check(
            "reset clears everything again",
            client.get("/__fake/outbox").json()["count"] == 0,
            "cleared=" + str(final_reset["cleared"]),
        )

    print("")
    if FAILURES:
        print("SMOKE FAILED: " + ", ".join(FAILURES))
        return 1
    print("SMOKE PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
