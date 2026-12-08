"""AC4 - README documents all four stubs and every environment variable."""

from __future__ import annotations

from pathlib import Path

README = Path(__file__).resolve().parents[1] / "README.md"

REQUIRED_ENDPOINTS = [
    "/healthz",
    "/cgi-bin/gettoken",
    "/cgi-bin/message/send",
    "/sms/v1/send",
    "/esign/v1/flows",
    "/__fake/esign/{flow_id}/complete",
    "/__fake/esign/{flow_id}/reject",
    "/visitor/v1/passes",
    "/visitor/v1/passes/{code}/redeem",
    "/__fake/outbox",
    "/__fake/reset",
    "/__fake/requests",
    "/__fake/faults",
]

REQUIRED_ENV = [
    "FAKES_DATABASE_URL",
    "FAKES_DB_SCHEMA",
    "FAKES_REDIS_URL",
    "FAKES_REDIS_PREFIX",
    "FAKES_WECOM_CORP_ID",
    "FAKES_WECOM_CORP_SECRET",
    "FAKES_SMS_TOKEN",
    "FAKES_VISITOR_TTL_SECONDS",
    "ESIGN_CALLBACK_URL",
    "ESIGN_CALLBACK_SECRET",
    "ESIGN_SIGNATURE_TOLERANCE",
]


def test_readme_exists_and_covers_four_stub_channels():
    text = README.read_text(encoding="utf-8")
    assert "企业微信" in text
    assert "短信" in text
    assert "电子签" in text
    assert "访客码" in text


def test_readme_lists_every_endpoint():
    text = README.read_text(encoding="utf-8")
    missing = [item for item in REQUIRED_ENDPOINTS if item not in text]
    assert missing == []


def test_readme_lists_every_environment_variable():
    text = README.read_text(encoding="utf-8")
    missing = [item for item in REQUIRED_ENV if item not in text]
    assert missing == []


def test_readme_documents_run_and_test_commands():
    text = README.read_text(encoding="utf-8")
    assert "docker compose up" in text
    assert "pytest" in text
    assert "alembic upgrade head" in text
