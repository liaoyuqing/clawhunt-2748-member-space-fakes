"""HMAC-SHA256 callback signing shared by the stub and the reference receiver.

Wire format (compatible with the common 'Stripe style' scheme):

    X-Fake-Signature: t=<unix-seconds>,v1=<hex hmac-sha256(secret, "t." + body)>

The timestamp is part of the signed payload, so replaying an old header outside
the tolerance window fails even when the body is untouched.
"""

from __future__ import annotations

import hashlib
import hmac
import time


def sign(secret: str, timestamp: int, body: bytes) -> str:
    message = str(timestamp).encode("ascii") + b"." + body
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def signature_header(secret: str, timestamp: int, body: bytes) -> str:
    return "t=" + str(timestamp) + ",v1=" + sign(secret, timestamp, body)


def parse_header(header: str) -> tuple[int, str]:
    parts: dict[str, str] = {}
    for chunk in header.split(","):
        if "=" not in chunk:
            continue
        key, value = chunk.split("=", 1)
        parts[key.strip()] = value.strip()
    if "t" not in parts or "v1" not in parts:
        raise ValueError("signature header must contain t= and v1=")
    return int(parts["t"]), parts["v1"]


def verify_signature(
    secret: str,
    header: str,
    body: bytes,
    tolerance: int = 300,
    now: float | None = None,
) -> tuple[bool, str]:
    """Return (ok, reason); reason is stable so tests can assert the failure mode."""
    if not header:
        return False, "missing_header"
    if not secret:
        return False, "secret_not_configured"
    try:
        timestamp, provided = parse_header(header)
    except (ValueError, TypeError):
        return False, "malformed_header"
    current = time.time() if now is None else now
    if abs(current - timestamp) > tolerance:
        return False, "timestamp_out_of_window"
    expected = sign(secret, timestamp, body)
    if not hmac.compare_digest(expected, provided):
        return False, "signature_mismatch"
    return True, "ok"
