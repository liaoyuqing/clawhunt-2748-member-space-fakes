"""Test fixtures: real PostgreSQL 16 schema, real Redis, ASGI callback receiver."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("FAKES_DB_SCHEMA", "fakes_ci")
os.environ.setdefault("FAKES_REDIS_PREFIX", "fakesci")
os.environ.setdefault("ESIGN_CALLBACK_SECRET", "callback-secret-for-tests")
os.environ.setdefault("ESIGN_CALLBACK_URL", "http://sut.invalid/callbacks/esign")
os.environ.setdefault("FAKES_WECOM_CORP_ID", "ww_demo_corp")
os.environ.setdefault("FAKES_WECOM_CORP_SECRET", "demo_corp_secret")
os.environ.setdefault("FAKES_SMS_TOKEN", "demo-sms-token")
os.environ.setdefault("FAKES_VISITOR_TTL_SECONDS", "3600")

if not os.environ.get("FAKES_DATABASE_URL"):
    pytest.exit(
        "FAKES_DATABASE_URL must point at a PostgreSQL 16 database, "
        "for example postgresql+psycopg://<user>:<password>@<host>:<port>/<db>",
        returncode=2,
    )

from tests import sut_app  # noqa: E402  (env must be set first)


@pytest.fixture(scope="session")
def database() -> str:
    from sqlalchemy import create_engine, text

    url = os.environ["FAKES_DATABASE_URL"]
    schema = os.environ["FAKES_DB_SCHEMA"]

    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(text('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE'))
    engine.dispose()

    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(ROOT),
        env=dict(os.environ),
        check=True,
    )
    yield schema

    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(text('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE'))
    engine.dispose()


@pytest.fixture(scope="session")
def application(database: str):
    from e2e.fakes.app import create_app
    from e2e.fakes.config import Settings

    app = create_app(Settings.from_env())
    app.state.callback_transport = httpx.ASGITransport(app=sut_app.app)
    return app


@pytest.fixture()
def client(application):
    with TestClient(application) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def clean_state(client):
    sut_app.reset()
    response = client.post("/__fake/reset")
    assert response.status_code == 200
    yield
