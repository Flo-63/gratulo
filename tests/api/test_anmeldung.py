"""Anmeldung: Die Schreibweise der E-Mail-Adresse ändert nichts am Ablauf."""

import uuid

import pyotp
import pytest

from app.core.models import AdminUser
from app.helpers.security_helper import set_password
from app.ui import auth_ui

PASSWORT = "nur-fuer-tests"


@pytest.fixture
def konto(client, db):
    angelegt = []

    def _konto(name=None, zweiter_faktor=True):
        user = AdminUser(
            username=name or f"{uuid.uuid4().hex}@example.com",
            password_hash=set_password(PASSWORT),
            is_active=True,
            is_2fa_enabled=zweiter_faktor,
            totp_secret=pyotp.random_base32() if zweiter_faktor else None,
        )
        db.add(user)
        db.commit()
        angelegt.append(user)
        return user

    client.cookies.clear()
    yield _konto
    client.cookies.clear()
    for user in angelegt:
        db.delete(user)
    db.commit()


def anmelden(client, adresse):
    return client.post("/login", data={"email": adresse, "password": PASSWORT}).headers["location"]


SCHREIBWEISEN = pytest.mark.parametrize(
    "schreibweise", [str, str.upper, str.title, lambda a: f"  {a} "]
)


@SCHREIBWEISEN
def test_mit_zweitem_faktor(client, konto, schreibweise):
    user = konto()
    assert anmelden(client, schreibweise(user.username)) == "/2fa-verify"
    assert client.get("/members").status_code == 303
    antwort = client.post("/2fa-verify", data={"token": pyotp.TOTP(user.totp_secret).now()})
    assert antwort.headers["location"] == "/"
    assert client.get("/members").status_code == 200


@SCHREIBWEISEN
def test_ohne_zweiten_faktor(client, konto, schreibweise):
    user = konto(zweiter_faktor=False)
    assert anmelden(client, schreibweise(user.username)) == "/"
    assert client.get("/members").status_code == 200


def test_adresse_mit_grossbuchstaben_gespeichert(client, konto, monkeypatch):
    user = konto(f"Gross-{uuid.uuid4().hex}@example.com")
    monkeypatch.setattr(auth_ui, "verify_login", lambda *_: (True, None))
    assert anmelden(client, user.username) == "/2fa-verify"
    assert anmelden(client, user.username.lower()) == "/2fa-verify"
