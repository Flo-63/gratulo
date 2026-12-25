"""Aus Vorlage und Mitglied wird eine Mail: Platzhalter, Bilder, Verbindung zum Mailserver."""

import email
from datetime import date, datetime
from types import SimpleNamespace

import pytest
from PIL import Image

from app.helpers import mailer, placeholders
from app.helpers.placeholders import resolve_placeholders


def person(**felder):
    return SimpleNamespace(**{
        "firstname": "Änne", "lastname": "Beispiel", "email": "aenne@example.com", "gender": "w",
        "birthdate": date(1990, 3, 10), "member_since": date(2010, 5, 20), **felder,
    })  # fmt: skip


@pytest.fixture
def heute(monkeypatch):
    class Uhr(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2027, 3, 10, 9, 0, tzinfo=tz)

    monkeypatch.setattr(placeholders, "datetime", Uhr)


@pytest.mark.parametrize("schreibweise", ["{{Vorname}}", "{{ Vorname }}", "{{vorname}}", "{{ vorname }}"])
def test_schreibweisen(schreibweise):
    assert resolve_placeholders(f"Hallo {schreibweise}!", person()) == "Hallo Änne!"


@pytest.mark.parametrize(("geschlecht", "erwartet"), [
    ("m", "Lieber|Sehr geehrter|Herr|er|sein"),
    ("w", "Liebe|Sehr geehrte|Frau|sie|ihr"),
    ("d", "Liebe*r|Sehr geehrte*r|Mitglied|sie|ihr"),
    (None, "Liebe*r|Sehr geehrte*r|Mitglied|sie|ihr"),
])  # fmt: skip
def test_anrede(geschlecht, erwartet):
    vorlage = "{{Anrede}}|{{AnredeLang}}|{{Bezeichnung}}|{{Pronomen}}|{{Possessiv}}"
    assert resolve_placeholders(vorlage, person(gender=geschlecht)) == erwartet


def test_daten_und_jahre(heute):
    vorlage = "{{Geburtstag}} {{Geburtstagsnummer}} {{GeburtstagNummer}} {{Eintritt}} {{Eintrittsnummer}} {{Nachname}}"
    assert resolve_placeholders(vorlage, person()) == "10.03.1990 37 37 20.05.2010 16 Beispiel"


def test_zusatzwerte_und_unbekanntes():
    assert resolve_placeholders("{{years}} {{Unbekannt}}", person(), years=40) == "40 {{Unbekannt}}"
    assert resolve_placeholders("", person()) == ""
    assert resolve_placeholders("{{Eintritt}}", person(member_since=None)) == "{{Eintritt}}"


@pytest.fixture
def smtp(monkeypatch):
    """Ersetzt beide Verbindungsarten und merkt sich den Ablauf."""
    ablauf = []

    class Verbindung:
        def __init__(self, art, host, port, **_):
            ablauf.append((art, host, port))

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def starttls(self, **_):
            ablauf.append("starttls")

        def login(self, name, _passwort):
            ablauf.append(("login", name))

        def sendmail(self, von, an, inhalt):
            ablauf.append(("mail", von, an, email.message_from_string(inhalt)))

    monkeypatch.setattr(mailer, "wait_for_slot", lambda *_, **__: None)
    monkeypatch.setattr(mailer.smtplib, "SMTP", lambda *a, **k: Verbindung("SMTP", *a, **k))
    monkeypatch.setattr(mailer.smtplib, "SMTP_SSL", lambda *a, **k: Verbindung("SSL", *a, **k))
    return ablauf


def konfiguration(**felder):
    return SimpleNamespace(**{
        "smtp_host": "smtp.example.com", "smtp_port": 587, "smtp_user": "konto", "smtp_password": "nur-fuer-tests",
        "use_tls": True, "from_address": "verein@example.com", **felder,
    })  # fmt: skip


def test_starttls_vor_der_anmeldung(smtp):
    mailer.send_mail(konfiguration(), "an@example.com", "Glückwunsch", "<p>Hallo Änne</p>")
    assert smtp[:3] == [("SMTP", "smtp.example.com", 587), "starttls", ("login", "konto")]
    _, von, an, nachricht = smtp[3]
    assert (von, an) == ("verein@example.com", ["an@example.com"])
    assert nachricht["To"] == "an@example.com" and nachricht["From"] == "verein@example.com"
    betreff = email.header.make_header(email.header.decode_header(nachricht["Subject"]))
    assert str(betreff) == "Glückwunsch"
    [html] = [t for t in nachricht.walk() if t.get_content_type() == "text/html"]
    assert "Hallo Änne" in html.get_payload(decode=True).decode()


def test_ssl_und_ohne_anmeldung(smtp):
    mailer.send_mail(
        konfiguration(use_tls=False, smtp_port=465, smtp_user="-", smtp_password="-"), "an@example.com", "B", "<p>x</p>"
    )
    assert smtp[0] == ("SSL", "smtp.example.com", 465)
    assert smtp[1][0] == "mail"


def test_fehler_kommt_beim_aufrufer_an(smtp, monkeypatch):
    def kaputt(*_, **__):
        raise OSError("nicht erreichbar")

    monkeypatch.setattr(mailer.smtplib, "SMTP", kaputt)
    with pytest.raises(OSError, match="nicht erreichbar"):
        mailer.send_mail(konfiguration(), "an@example.com", "B", "<p>x</p>")


@pytest.mark.parametrize("adresse", ["/uploads/bild.png", "https://gratulo.example.com/uploads/bild.png"])
def test_bild_wird_eingebettet_und_verkleinert(smtp, adresse):
    Image.new("RGB", (1600, 400), "red").save(mailer.UPLOADS_DIR / "bild.png")
    mailer.send_mail(konfiguration(), "an@example.com", "B", f'<p><img alt="x" src="{adresse}"></p>')
    nachricht = smtp[-1][3]
    [bild] = [t for t in nachricht.walk() if t.get_content_type() == "image/png"]
    [html] = [t for t in nachricht.walk() if t.get_content_type() == "text/html"]
    text = html.get_payload(decode=True).decode()
    assert f'src="cid:{bild["Content-ID"].strip("<>")}"' in text and "/uploads/" not in text
    import io

    assert Image.open(io.BytesIO(bild.get_payload(decode=True))).size == (800, 200)


def test_fehlendes_bild_verhindert_die_mail_nicht(smtp):
    mailer.send_mail(konfiguration(), "an@example.com", "B", '<img src="/uploads/gibt-es-nicht.png">')
    assert smtp[-1][0] == "mail"
