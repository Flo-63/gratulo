"""Rechte nach der Anmeldung, Administratoren verwalten und Anmeldung über Google."""

import re
from urllib.parse import parse_qs, urlparse

import pyotp
import pytest

from app.core import models
from app.helpers.security_helper import set_password, verify_password
from app.services import oauth_service

pytestmark = pytest.mark.usefixtures("aufraeumen")
PASSWORT = "nur-fuer-tests"
ADMINS = "/mailer-config/admin-users"


@pytest.fixture
def browser(client):
    client.cookies.clear()
    yield client
    client.cookies.clear()


@pytest.fixture
def admin(db):
    def _admin(name="admin@example.com", **felder):
        user = models.AdminUser(
            username=name, password_hash=set_password(PASSWORT), **{"is_active": True, **felder}
        )
        db.add(user)
        db.commit()
        return user

    return _admin


def anmelden(browser, name="admin@example.com", passwort=PASSWORT):
    return browser.post("/login", data={"email": name, "password": passwort})


def test_anmelden_und_abmelden(browser, admin):
    admin()
    assert anmelden(browser).headers["location"] == "/"
    assert browser.get("/").headers["location"] == "/admin"
    assert browser.get("/admin").status_code == browser.get("/members").status_code == 200
    assert browser.get("/logout").headers["location"] == "/login"
    assert browser.get("/members").headers["location"] == "/login"


@pytest.mark.parametrize(("name", "passwort"), [
    ("admin@example.com", "falsch"), ("wer@example.com", PASSWORT), ("", ""), ("admin@example.com", ""),
])  # fmt: skip
def test_abgelehnt(browser, admin, name, passwort):
    admin()
    assert anmelden(browser, name, passwort).status_code == 401
    assert browser.get("/members").status_code == 303


def test_gesperrtes_konto(browser, admin, db):
    user = admin()
    anmelden(browser)
    assert browser.get("/members").status_code == 200
    user.is_active = False
    db.commit()
    # Die offene Sitzung verliert ihre Rechte sofort
    assert browser.get("/members").status_code == 403
    assert anmelden(browser).status_code == 401


def test_geloeschtes_konto(browser, admin, db):
    user = admin()
    anmelden(browser)
    db.delete(user)
    db.commit()
    assert browser.get("/members").status_code == 403


def test_zweiter_faktor_ist_pflicht(browser, admin):
    user = admin(is_2fa_enabled=True, totp_secret=pyotp.random_base32())
    assert browser.get("/2fa-verify").headers["location"] == "/login"
    assert browser.post("/2fa-verify", data={"token": "000000"}).headers["location"] == "/login"
    assert anmelden(browser).headers["location"] == "/2fa-verify"
    assert browser.get("/2fa-verify").status_code == 200
    falsch = str((int(pyotp.TOTP(user.totp_secret).now()) + 1) % 1_000_000).zfill(6)
    antwort = browser.post("/2fa-verify", data={"token": falsch})
    gueltig = pyotp.TOTP(user.totp_secret).verify(falsch, valid_window=1)
    assert gueltig or antwort.status_code == 401
    assert gueltig or browser.get("/members").status_code == 303


def test_administrator_anlegen_und_aendern(angemeldet, db):
    antwort = angemeldet.post(f"{ADMINS}/save", data={
        "username": " neu@example.com ", "password": PASSWORT, "is_active": "true"})  # fmt: skip
    assert "neu@example.com" in antwort.text
    user = db.query(models.AdminUser).one()
    assert user.username == "neu@example.com" and verify_password(PASSWORT, user.password_hash)
    # Ohne neues Passwort bleibt das alte
    angemeldet.post(
        f"{ADMINS}/save",
        data={"user_id": user.id, "username": "anders@example.com", "is_active": "true"},
    )
    db.refresh(user)
    assert user.username == "anders@example.com" and verify_password(PASSWORT, user.password_hash)
    assert angemeldet.get(f"{ADMINS}/{user.id}/edit").status_code == 200
    assert angemeldet.get(f"{ADMINS}/new").status_code == 200


def test_administrator_loeschen(angemeldet, admin, db):
    user = admin()
    admin("bleibt@example.com")
    antwort = angemeldet.delete(f"{ADMINS}/{user.id}")
    assert "bleibt@example.com" in antwort.text and "admin@example.com" not in antwort.text
    assert angemeldet.delete(f"{ADMINS}/{user.id}").status_code == 404


def test_zweiten_faktor_einrichten_und_abschalten(angemeldet, admin, db):
    user = admin()
    antwort = angemeldet.post(f"{ADMINS}/save", data={
        "user_id": user.id, "username": user.username,
        "is_active": "true", "is_2fa_enabled": "true"})  # fmt: skip
    assert "data:image/png;base64," in antwort.text
    db.refresh(user)
    assert user.is_2fa_enabled and user.totp_secret
    code = pyotp.TOTP(user.totp_secret).now()
    assert (
        angemeldet.post(f"{ADMINS}/{user.id}/2fa-verify", data={"token": code}).status_code == 200
    )
    assert angemeldet.post(f"{ADMINS}/{user.id}/2fa-verify", data={"token": "x"}).status_code == 401
    assert angemeldet.post(f"{ADMINS}/{user.id}/disable-2fa").status_code == 200
    db.refresh(user)
    assert not user.is_2fa_enabled and user.totp_secret is None


@pytest.fixture
def google(browser, db, monkeypatch):
    """Google-Anmeldung eingerichtet; `antwort` ist, was Google über die Person sagt."""
    config = db.query(models.MailerConfig).one()
    config.auth_method = "oauth"
    config.oauth_client_id, config.oauth_client_secret = "kennung", "nur-fuer-tests"
    config.admin_emails = "chef@example.com, Zweite@Example.com"
    db.commit()
    antwort = {"email": "chef@example.com", "email_verified": True}
    codes = []
    monkeypatch.setattr(
        oauth_service, "fetch_userinfo", lambda _c, code: codes.append(code) or antwort
    )

    class Google:
        person, eingeloest = antwort, codes

        def start(self):
            ziel = urlparse(browser.get("/oauth/start").headers["location"])
            assert ziel.hostname == "accounts.google.com"
            return parse_qs(ziel.query)["state"][0]

        def zurueck(self, **angaben):
            return browser.get("/oauth/callback", params=angaben)

    return Google()


@pytest.mark.parametrize("adresse", ["chef@example.com", "ZWEITE@example.com"])
def test_google(google, browser, adresse):
    google.person["email"] = adresse
    assert google.zurueck(code="c1", state=google.start()).headers["location"] == "/admin"
    assert google.eingeloest == ["c1"]
    assert browser.get("/members").status_code == 200


def test_google_liste_gilt_bei_jeder_anfrage(google, browser, db):
    google.zurueck(code="c1", state=google.start())
    db.query(models.MailerConfig).one().admin_emails = "zweite@example.com"
    db.commit()
    assert browser.get("/members").status_code == 403


@pytest.mark.parametrize("person", [
    {"email": "fremd@example.com"}, {"email_verified": False}, {"email_verified": None}, {"email": ""},
])  # fmt: skip
def test_google_falsche_person(google, browser, person):
    google.person.update(person)
    assert google.zurueck(code="c1", state=google.start()).status_code == 403
    assert browser.get("/members").status_code == 303


def test_google_nur_mit_eigenem_state(google, browser):
    assert google.zurueck(code="c1", state="fremd").status_code == 400
    state = google.start()
    assert google.zurueck(code="c1", state="fremd").status_code == 400
    # Ein Fehlversuch verbraucht den State
    assert google.zurueck(code="c1", state=state).status_code == 400
    assert google.zurueck(state=google.start()).status_code == 400
    assert google.zurueck(error="access_denied").status_code == 400
    assert google.eingeloest == [] and browser.get("/members").status_code == 303


def test_google_nicht_eingerichtet(browser):
    assert browser.get("/oauth/start").status_code == 400


def test_grossbuchstaben_im_namen(browser, admin, angemeldet, db):
    admin("Chef@Example.com")
    assert anmelden(browser, "chef@example.com").headers["location"] == "/"
    angemeldet.post(
        f"{ADMINS}/save",
        data={"username": "Neu@Example.com", "password": PASSWORT, "is_active": "true"},
    )
    assert db.query(models.AdminUser).filter_by(username="neu@example.com").count() == 1


def test_grossbuchstaben_mit_rechten(browser, admin):
    admin("Chef@Example.com")
    anmelden(browser, "CHEF@example.com")
    assert browser.get("/members").status_code == 200


def test_name_nur_einmal(angemeldet, admin, db):
    admin()
    antwort = angemeldet.post(
        f"{ADMINS}/save", data={"username": "ADMIN@example.com", "password": PASSWORT}
    )
    assert antwort.status_code == 400 and "vergeben" in antwort.json()["detail"]
    assert db.query(models.AdminUser).count() == 1


def test_loeschknopf_trifft_die_richtige_adresse(angemeldet, admin, db):
    admin()
    [ziel] = re.findall(r'hx-delete="([^"]+)"', angemeldet.get(ADMINS).text)
    assert angemeldet.delete(ziel).status_code == 200
    assert db.query(models.AdminUser).count() == 0


def test_abgewaehlter_faktor_vergisst_das_geheimnis(angemeldet, admin, db):
    """So steht es im Formular; beim nächsten Einschalten gibt es einen neuen QR-Code."""
    user = admin(is_2fa_enabled=True, totp_secret=pyotp.random_base32())
    daten = {"user_id": user.id, "username": user.username, "is_active": "true"}
    angemeldet.post(f"{ADMINS}/save", data=daten)
    db.refresh(user)
    assert not user.is_2fa_enabled and user.totp_secret is None
    assert (
        "data:image/png"
        in angemeldet.post(f"{ADMINS}/save", data={**daten, "is_2fa_enabled": "true"}).text
    )
