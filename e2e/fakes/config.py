"""Runtime configuration.

Every endpoint, credential and signing key comes from the environment so the
system under test only has to swap base URLs / secrets to hit the stub.
"""

from __future__ import annotations

import os
from dataclasses import dataclass


def _env(name: str, default: str = "") -> str:
    value = os.environ.get(name)
    return value.strip() if value and value.strip() else default


@dataclass(frozen=True)
class Settings:
    database_url: str
    db_schema: str
    redis_url: str
    redis_prefix: str
    wecom_corp_id: str
    wecom_corp_secret: str
    sms_token: str
    esign_callback_url: str
    esign_callback_secret: str
    esign_signature_tolerance: int
    visitor_default_ttl: int
    request_log_limit: int

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            database_url=_env(
                "FAKES_DATABASE_URL",
                "postgresql+psycopg://fakes:fakes_dev_only@db:5432/fakes",
            ),
            db_schema=_env("FAKES_DB_SCHEMA"),
            redis_url=_env("FAKES_REDIS_URL", "redis://redis:6379/0"),
            redis_prefix=_env("FAKES_REDIS_PREFIX", "fakes"),
            wecom_corp_id=_env("FAKES_WECOM_CORP_ID"),
            wecom_corp_secret=_env("FAKES_WECOM_CORP_SECRET"),
            sms_token=_env("FAKES_SMS_TOKEN"),
            esign_callback_url=_env("ESIGN_CALLBACK_URL"),
            esign_callback_secret=_env("ESIGN_CALLBACK_SECRET"),
            esign_signature_tolerance=int(_env("ESIGN_SIGNATURE_TOLERANCE", "300")),
            visitor_default_ttl=int(_env("FAKES_VISITOR_TTL_SECONDS", "3600")),
            request_log_limit=int(_env("FAKES_REQUEST_LOG_LIMIT", "200")),
        )
