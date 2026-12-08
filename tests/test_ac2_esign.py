"""AC2 - signed callback passes at the SUT, a tampered signature returns 401."""

from __future__ import annotations

import time

from fastapi.testclient import TestClient

from e2e.fakes.signing import sign
from tests import sut_app


def _create_flow(client) -> dict:
    response = client.post(
        "/esign/v1/flows",
        json={
            "subject": "会员空间服务协议（示例）",
            "doc_name": "示例合同.pdf",
            "signers": [
                {"name": "张三", "role": "party_a"},
                {"name": "李四", "role": "party_b"},
            ],
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 0
    return body


def test_ac2_valid_callback_passes_and_tampered_signature_returns_401(client):
    flow = _create_flow(client)
    assert flow["flow_id"].startswith("es_")
    assert len(flow["sign_urls"]) == 2
    assert flow["sign_urls"][0]["url"].startswith("/__fake/esign/")

    completed = client.post("/__fake/esign/" + flow["flow_id"] + "/complete")
    assert completed.status_code == 200
    payload = completed.json()
    assert payload["status"] == "completed"
    assert payload["delivery"]["delivered"] is True
    assert payload["delivery"]["http_status"] == 200

    events = sut_app.received_events()
    assert len(events) == 1
    assert events[0]["verified"] is True
    assert events[0]["event_type"] == "esign.completed"
    assert events[0]["flow_id"] == flow["flow_id"]
    assert events[0]["duplicate"] is False

    # The same receiver rejects a body whose signature does not match.
    with TestClient(sut_app.app) as sut_client:
        raw = b'{"event_id":"evt_tampered","event_type":"esign.completed"}'
        ts = int(time.time())
        tampered = sut_client.post(
            "/callbacks/esign",
            content=raw,
            headers={"X-Fake-Signature": "t=" + str(ts) + ",v1=" + "0" * 64},
        )
        assert tampered.status_code == 401
        assert tampered.json() == {
            "code": "SIGNATURE_INVALID",
            "reason": "signature_mismatch",
        }

        # Correct signature over different bytes must fail the same way.
        genuine_header = "t=" + str(ts) + ",v1=" + sign(sut_app._secret(), ts, b"other-body")
        swapped = sut_client.post(
            "/callbacks/esign", content=raw, headers={"X-Fake-Signature": genuine_header}
        )
        assert swapped.status_code == 401
        assert swapped.json()["reason"] == "signature_mismatch"


def test_stale_callback_timestamp_is_rejected(client):
    with TestClient(sut_app.app) as sut_client:
        raw = b'{"event_id":"evt_stale"}'
        old_ts = int(time.time()) - 3600
        header = "t=" + str(old_ts) + ",v1=" + sign(sut_app._secret(), old_ts, raw)
        response = sut_client.post(
            "/callbacks/esign", content=raw, headers={"X-Fake-Signature": header}
        )
        assert response.status_code == 401
        assert response.json()["reason"] == "timestamp_out_of_window"


def test_reject_flow_emits_rejected_event(client):
    flow = _create_flow(client)
    response = client.post("/__fake/esign/" + flow["flow_id"] + "/reject")
    assert response.status_code == 200
    assert response.json()["event_type"] == "esign.rejected"
    last = sut_app.received_events()[-1]
    assert last["event_type"] == "esign.rejected"
    flow_state = client.get("/__fake/esign/" + flow["flow_id"]).json()["flow"]
    assert flow_state["status"] == "rejected"


def test_second_complete_conflicts_and_replay_redelivers(client):
    flow = _create_flow(client)
    assert client.post("/__fake/esign/" + flow["flow_id"] + "/complete").status_code == 200

    conflict = client.post("/__fake/esign/" + flow["flow_id"] + "/complete")
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "FLOW_ALREADY_CLOSED"
    assert len(sut_app.received_events()) == 1

    replay = client.post(
        "/__fake/esign/" + flow["flow_id"] + "/complete", params={"replay": "true"}
    )
    assert replay.status_code == 200
    assert replay.json()["replayed"] is True
    events = sut_app.received_events()
    assert len(events) == 2
    assert events[1]["duplicate"] is True
    assert events[1]["event_id"] == events[0]["event_id"]


def test_unknown_flow_returns_404(client):
    missing = client.post("/__fake/esign/es_missing/complete")
    assert missing.status_code == 404
    assert missing.json()["code"] == "FLOW_NOT_FOUND"
