"""Wegwerf-Umgebung für alle Tests: eigene Datenbank, eigene Schlüssel, kein Redis, kein Mailversand."""

import os
import tempfile

from cryptography.fernet import Fernet

# Vor dem ersten Import der App: Sie liest ihre Einstellungen beim Laden der Module.
os.environ.update(
    APP_SECRET=Fernet.generate_key().decode(),
    DB_URL=f"sqlite:///{tempfile.mkdtemp()}/test.db",
    HTTPS_ONLY="false",
    ENABLE_REST_API="true",
    JWT_SECRET_KEY="nur-fuer-tests-" + "x" * 40,
    SERVICE_USER_NAME="service_api",
    SERVICE_USER_PASSWORD="nur-fuer-tests",
    REDIS_URL="redis://127.0.0.1:1",
    INITIAL_ADMIN_USER="",
    INITIAL_PASSWORD="",
)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app, follow_redirects=False) as c:
        yield c


@pytest.fixture
def db(client):
    from app.core.database import SessionLocal

    with SessionLocal() as session:
        yield session
        session.rollback()
