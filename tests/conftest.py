"""Wegwerf-Umgebung für alle Tests: eigene Datenbank, eigene Schlüssel, kein Netz, kein Mailversand.

Auch die `.env`, die Logs und die Bilder der laufenden Installation bleiben unberührt. Die Tests nehmen
SQLite oder mit `TEST_DB_URL` eine andere, leere Datenbank, deren Name „test“ enthalten muss.
"""

import logging
import os
import socket
import tempfile
from datetime import date
from pathlib import Path

import dotenv
import email_validator
from cryptography.fernet import Fernet
from sqlalchemy.engine import make_url

ORDNER = Path(tempfile.mkdtemp(prefix="gratulo-test-"))
DB_URL = os.environ.get("TEST_DB_URL") or f"sqlite:///{ORDNER}/test.db"
if "test" not in (make_url(DB_URL).database or ""):
    raise RuntimeError("TEST_DB_URL: Der Name der Datenbank muss „test“ enthalten, die Tests löschen darin.")

# Vor dem ersten Import der App: Sie liest ihre Einstellungen beim Laden der Module.
for name in [n for n in os.environ if n.startswith(("LABEL_", "MAILER_", "LOCAL_TZ", "CLUB_", "BASE_URL"))]:
    del os.environ[name]
os.environ.update(
    APP_SECRET=Fernet.generate_key().decode(),
    DB_URL=DB_URL,
    HTTPS_ONLY="false",
    ENABLE_REST_API="true",
    JWT_SECRET_KEY="nur-fuer-tests-" + "x" * 40,
    SERVICE_USER_NAME="service_api",
    SERVICE_USER_PASSWORD="nur-fuer-tests",
    REDIS_URL="redis://127.0.0.1:1",
    INITIAL_ADMIN_USER="",
    INITIAL_PASSWORD="",
)
dotenv.load_dotenv = lambda *_, **__: False

# Kein Test spricht mit dem Netz, auch nicht versehentlich
email_validator.CHECK_DELIVERABILITY = False
_verbinden = socket.socket.connect


def _nur_lokal(self, ziel):
    if isinstance(ziel, tuple) and ziel[0] not in ("127.0.0.1", "::1", "localhost"):
        raise OSError(f"Kein Netz in Tests: {ziel[0]}")
    return _verbinden(self, ziel)


socket.socket.connect = _nur_lokal

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.core.deps as deps  # noqa: E402
import app.core.logging as app_logging  # noqa: E402

deps.UPLOADS_DIR = ORDNER / "uploads"
deps.UPLOADS_DIR.mkdir()
app_logging.setup_logging = lambda *_, **__: None
for name in ("audit", "csp"):
    logging.getLogger(name).addHandler(logging.NullHandler())

from app.core import models  # noqa: E402
from app.core.auth import require_admin  # noqa: E402
from app.core.constants import SYSTEM_GROUP_ID_ALL  # noqa: E402
from app.main import app  # noqa: E402
from app.services import scheduler  # noqa: E402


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


@pytest.fixture
def angemeldet(client):
    """Client mit Adminrechten, ohne den Weg über die Anmeldung."""
    app.dependency_overrides[require_admin] = lambda: None
    yield client
    app.dependency_overrides.pop(require_admin)


@pytest.fixture
def aufraeumen(db):
    """Stellt nach dem Test den Bestand einer frischen Installation wieder her."""
    config = db.query(models.MailerConfig).one()
    vorher = {s.name: getattr(config, s.name) for s in models.MailerConfig.__table__.columns}
    vorlage = db.query(models.Template.id).order_by(models.Template.id).first().id
    standard = db.query(models.Group.id).filter_by(is_default=True).one().id
    db.commit()
    yield
    db.rollback()
    for (nummer,) in db.query(models.MailerJob.id).all():
        scheduler.unschedule(nummer)
    for modell in (models.MailerJobLog, models.MailerJob, models.Member, models.AdminUser):
        db.query(modell).delete()
    db.query(models.Group).filter(models.Group.id.notin_([standard, SYSTEM_GROUP_ID_ALL])).delete()
    db.query(models.Group).filter_by(id=standard).update({"name": "Standard", "is_default": True})
    db.query(models.Template).filter(models.Template.id != vorlage).delete()
    config = db.query(models.MailerConfig).one()
    for name, wert in vorher.items():
        setattr(config, name, wert)
    db.commit()


@pytest.fixture
def mitglied(db, aufraeumen):
    """Legt ein Mitglied an; ohne Angabe in der Standardgruppe."""

    def _mitglied(name="Alex", **felder):
        if "group_id" not in felder:
            felder["group_id"] = db.query(models.Group.id).filter_by(is_default=True).one().id
        werte = {
            "firstname": name, "lastname": "Beispiel", "email": f"{name.lower()}@example.com", "gender": "d",
            "birthdate": date(1990, 3, 10), "member_since": date(2010, 5, 20), **felder,
        }  # fmt: skip
        m = models.Member(**werte)
        db.add(m)
        db.commit()
        return m

    return _mitglied


class Redis:
    """Die wenigen Befehle, die Warteschlange und Protokoll brauchen, im Speicher."""

    def __init__(self):
        self.listen, self.werte = {}, {}

    def rpush(self, key, wert):
        self.listen.setdefault(key, []).append(wert)

    def lpush(self, key, wert):
        self.listen.setdefault(key, []).insert(0, wert)

    def lpop(self, key):
        return self.listen[key].pop(0) if self.listen.get(key) else None

    def llen(self, key):
        return len(self.listen.get(key, []))

    def lindex(self, key, i):
        liste = self.listen.get(key, [])
        return liste[i] if i < len(liste) else None

    def ltrim(self, key, von, bis):
        self.listen[key] = self.listen.get(key, [])[von : bis + 1]

    def set(self, key, wert):
        self.werte[key] = wert

    def get(self, key):
        return self.werte.get(key)


@pytest.fixture
def redis(monkeypatch):
    from app.services import mail_queue

    r = Redis()
    monkeypatch.setattr(mail_queue, "redis_client", r)
    return r
