"""Anmeldung, zweiter Faktor und API-Token nehmen nur begrenzt viele Versuche an."""

import uuid

import pyotp
import pytest
from fastapi_limiter import FastAPILimiter

from app.core.models import AdminUser
from app.core.rate_limit import client_identifier
from app.helpers.security_helper import set_password

# Das Präfix steht im Router und beim Einbinden
TOKEN = "/api/auth/api/auth/token"
PASSWORT = "nur-fuer-tests"


class FakeRedis:
    """Zählt wie das Skript von fastapi-limiter: 0 heißt erlaubt, sonst Restzeit in ms."""

    def __init__(self):
        self.zaehler = {}

    async def script_load(self, _skript):
        return "sha"

    async def evalsha(self, _sha, _anzahl, key, limit, ablauf):
        if self.zaehler.get(key, 0) >= int(limit):
            return int(ablauf)
        self.zaehler[key] = self.zaehler.get(key, 0) + 1
        return 0


@pytest.fixture
def limiter(client, monkeypatch):
    redis = FakeRedis()
    for name, wert in {
        "redis": redis,
        "prefix": "test",
        "lua_sha": "sha",
        "identifier": client_identifier,
    }.items():
        monkeypatch.setattr(FastAPILimiter, name, wert)
    if FastAPILimiter.http_callback is None:
        from fastapi_limiter import http_default_callback

        monkeypatch.setattr(FastAPILimiter, "http_callback", http_default_callback)
    client.cookies.clear()
    yield redis
    client.cookies.clear()


@pytest.fixture
def konto(db):
    angelegt = []

    def _konto():
        user = AdminUser(
            username=f"{uuid.uuid4().hex}@example.test",
            password_hash=set_password(PASSWORT),
            is_active=True,
            is_2fa_enabled=True,
            totp_secret=pyotp.random_base32(),
        )
        db.add(user)
        db.commit()
        angelegt.append(user)
        return user

    yield _konto
    for user in angelegt:
        db.delete(user)
    db.commit()


def erster_schritt(client, user, ip):
    client.cookies.clear()
    antwort = client.post(
        "/login",
        data={"email": user.username, "password": PASSWORT},
        headers={"X-Forwarded-For": ip},
    )
    assert antwort.headers["location"] == "/2fa-verify"


def code(client, wert, ip):
    return client.post("/2fa-verify", data={"token": wert}, headers={"X-Forwarded-For": ip})


def test_anmeldung_zaehlt_je_adresse(client, limiter):
    def anmelden(ip):
        return client.post(
            "/login",
            data={"email": "a@example.test", "password": "falsch"},
            headers={"X-Forwarded-For": ip},
        ).status_code

    assert [anmelden("192.0.2.1") for _ in range(6)] == [401] * 5 + [429]
    assert anmelden("192.0.2.2") == 401


def test_zweiter_faktor_zaehlt_je_konto(client, limiter, konto):
    user, anderes = konto(), konto()
    richtig = pyotp.TOTP(user.totp_secret)
    # Neue Anmeldung und neue IP-Adresse setzen den Zähler nicht zurück
    for i in range(5):
        erster_schritt(client, user, f"192.0.2.{i}")
        assert code(client, "falsch", f"192.0.2.{i}").status_code == 401
    antwort = code(client, richtig.now(), "192.0.2.99")
    assert antwort.status_code == 429
    assert int(antwort.headers["retry-after"]) > 0

    erster_schritt(client, anderes, "192.0.2.50")
    assert (
        code(client, pyotp.TOTP(anderes.totp_secret).now(), "192.0.2.50").headers["location"] == "/"
    )


def test_zweiter_faktor_ohne_begrenzer(client, konto, monkeypatch):
    """Ohne Redis bleibt die Anmeldung möglich."""
    monkeypatch.setattr(FastAPILimiter, "redis", None)
    user = konto()
    erster_schritt(client, user, "192.0.2.1")
    assert code(client, pyotp.TOTP(user.totp_secret).now(), "192.0.2.1").headers["location"] == "/"
    client.cookies.clear()


def test_api_token(client, limiter):
    def anfordern(ip, passwort="falsch"):
        return client.post(
            TOKEN,
            data={"username": "service_api", "password": passwort},
            headers={"X-Forwarded-For": ip},
        ).status_code

    assert [anfordern("192.0.2.1") for _ in range(30)] == [401] * 30
    assert anfordern("192.0.2.1") == 429
    assert anfordern("192.0.2.2", PASSWORT) == 200
