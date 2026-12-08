"""Unit coverage for the HMAC-SHA256 callback signature format."""

from __future__ import annotations

from e2e.fakes.signing import signature_header, sign, verify_signature

SECRET = "unit-test-secret"
BODY = b'{"event_id":"evt_unit","event_type":"esign.completed"}'


def test_round_trip_signature_verifies():
    header = signature_header(SECRET, 1700000000, BODY)
    ok, reason = verify_signature(SECRET, header, BODY, tolerance=0, now=1700000000)
    assert ok is True
    assert reason == "ok"


def test_tampered_body_fails():
    header = signature_header(SECRET, 1700000000, BODY)
    ok, reason = verify_signature(
        SECRET, header, BODY + b" ", tolerance=0, now=1700000000
    )
    assert ok is False
    assert reason == "signature_mismatch"


def test_wrong_secret_fails():
    header = signature_header("another-secret", 1700000000, BODY)
    ok, reason = verify_signature(SECRET, header, BODY, tolerance=0, now=1700000000)
    assert (ok, reason) == (False, "signature_mismatch")


def test_stale_timestamp_fails_even_with_valid_hmac():
    header = signature_header(SECRET, 1700000000, BODY)
    ok, reason = verify_signature(SECRET, header, BODY, tolerance=300, now=1700000401)
    assert (ok, reason) == (False, "timestamp_out_of_window")


def test_malformed_and_missing_headers():
    assert verify_signature(SECRET, "", BODY) == (False, "missing_header")
    assert verify_signature(SECRET, "v1=abc", BODY)[1] == "malformed_header"
    assert verify_signature(SECRET, "t=abc,v1=def", BODY)[1] == "malformed_header"


def test_sign_is_deterministic_sha256_hex():
    digest = sign(SECRET, 1700000000, BODY)
    assert len(digest) == 64
    assert digest == sign(SECRET, 1700000000, BODY)
    assert digest != sign(SECRET, 1700000001, BODY)
