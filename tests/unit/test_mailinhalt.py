"""Aus Vorlage und Mitglied wird eine Mail: Platzhalter, Bilder, Verbindung zum Mailserver."""

import email
import socket
import threading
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


@pytest.mark.parametrize(
    "schreibweise", ["{{Vorname}}", "{{ Vorname }}", "{{vorname}}", "{{ vorname }}"]
)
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
    vorlage = (
        "{{Geburtstag}} {{Geburtstagsnummer}} {{GeburtstagNummer}} "
        "{{Eintritt}} {{Eintrittsnummer}} {{Nachname}}"
    )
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
        def __init__(self, art, host, port, timeout, **_):
            assert timeout == mailer.SMTP_TIMEOUT_SECONDS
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
            return {}

    monkeypatch.setattr(mailer, "wait_for_slot", lambda *_, **__: None)
    monkeypatch.setattr(mailer.smtplib, "SMTP", lambda *a, **k: Verbindung("SMTP", *a, **k))
    monkeypatch.setattr(mailer.smtplib, "SMTP_SSL", lambda *a, **k: Verbindung("SSL", *a, **k))
    return ablauf


def konfiguration(**felder):
    return SimpleNamespace(**{
        "smtp_host": "smtp.example.com", "smtp_port": 587,
        "smtp_user": "konto", "smtp_password": "nur-fuer-tests",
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
        konfiguration(use_tls=False, smtp_port=465, smtp_user="-", smtp_password="-"),
        "an@example.com",
        "B",
        "<p>x</p>",
    )
    assert smtp[0] == ("SSL", "smtp.example.com", 465)
    assert smtp[1][0] == "mail"


def test_fehler_kommt_beim_aufrufer_an(smtp, monkeypatch):
    def kaputt(*_, **__):
        raise OSError("nicht erreichbar")

    monkeypatch.setattr(mailer.smtplib, "SMTP", kaputt)
    with pytest.raises(mailer.MailserverError, match="OSError"):
        mailer.send_mail(konfiguration(), "an@example.com", "B", "<p>x</p>")


def test_kennung_bleibt_bei_jedem_versuch_gleich(smtp):
    for kennung in ("1:20270310:7", "1:20270310:7", "1:20270310:8", None):
        mailer.send_mail(konfiguration(), "an@example.com", "B", "<p>x</p>", mail_id=kennung)
    a, b, c, ohne = (ablauf[3]["Message-ID"] for ablauf in smtp if ablauf[0] == "mail")
    assert a == b and len({a, c, ohne}) == 3
    assert a.endswith("@example.com>") and "20270310" not in a
    assert smtp[-1][3]["Date"]


class Mailserver:
    """Echter SMTP-Dialog auf diesem Rechner; `antworten` ersetzt einzelne Antworten."""

    def __init__(self, **antworten):
        self.antworten, self.mails = antworten, []

    def __enter__(self):
        self.lauscher = socket.create_server(("127.0.0.1", 0))
        threading.Thread(target=self._bedienen, daemon=True).start()
        return konfiguration(smtp_host="127.0.0.1", smtp_port=self.lauscher.getsockname()[1])

    def __exit__(self, *_):
        self.lauscher.close()

    def _bedienen(self):
        leitung, _ = self.lauscher.accept()
        with leitung, leitung.makefile("rb") as eingang:

            def sagen(text):
                leitung.sendall(f"{text}\r\n".encode())

            sagen("220 bereit")
            for zeile in eingang:
                befehl = zeile.decode().split()[0].upper()
                antwort = self.antworten.get("KOPIE" if b"kopie@" in zeile else befehl)
                if antwort == "SCHWEIGEN":
                    continue
                if befehl == "DATA":
                    sagen("354 los")
                    for text in eingang:
                        if text == b".\r\n":
                            break
                sagen(antwort or ("221 bis bald" if befehl == "QUIT" else "250 gut"))
                if befehl == "QUIT":
                    return


@pytest.fixture
def ohne_tls(monkeypatch):
    monkeypatch.setattr(mailer, "wait_for_slot", lambda *_, **__: None)
    monkeypatch.setattr(mailer, "SMTP_TIMEOUT_SECONDS", 0.3)
    monkeypatch.setattr(mailer.smtplib.SMTP, "starttls", lambda *_, **__: None)
    monkeypatch.setattr(mailer.smtplib.SMTP, "login", lambda *_: None)


def senden(config, kopie=None):
    mailer.send_mail(config, "an@example.com", "B", "<p>x</p>", bcc_address=kopie)


@pytest.mark.parametrize("antworten", [
    {"MAIL": "SCHWEIGEN"}, {"MAIL": "550 Absender unbekannt"}, {"DATA": "421 bitte spaeter"},
    {"EHLO": "SCHWEIGEN"},
])  # fmt: skip
def test_stoerung_des_mailservers(ohne_tls, antworten):
    with Mailserver(**antworten) as config, pytest.raises(mailer.MailserverError):
        senden(config)


@pytest.mark.parametrize(("antworten", "endgueltig"), [
    ({"RCPT": "550 kein Postfach"}, True), ({"RCPT": "450 Postfach voll"}, False),
    ({"DATA": "550 Tagesmenge erreicht"}, False), ({"DATA": "451 spaeter"}, False),
])  # fmt: skip
def test_eine_mail_abgelehnt(ohne_tls, antworten, endgueltig):
    with Mailserver(**antworten) as config, pytest.raises(mailer.MailRejectedError) as fehler:
        senden(config)
    assert fehler.value.permanent is endgueltig and not fehler.value.bcc_sent


def test_kopie_und_empfaenger_zaehlen_einzeln(ohne_tls):
    with Mailserver(KOPIE="550 kein Postfach") as config:
        senden(config, "kopie@example.com")
    with (
        Mailserver(RCPT="450 spaeter", KOPIE="250 gut") as config,
        pytest.raises(mailer.MailRejectedError) as fehler,
    ):
        senden(config, "kopie@example.com")
    assert fehler.value.bcc_sent


@pytest.mark.parametrize("abschied", ["SCHWEIGEN", "500 was?"])
def test_angenommen_bleibt_angenommen(ohne_tls, abschied):
    """Ein Fehler beim Verabschieden darf keinen zweiten Versand auslösen."""
    with Mailserver(QUIT=abschied) as config:
        senden(config)


@pytest.mark.parametrize(
    "adresse", ["/uploads/bild.png", "https://gratulo.example.com/uploads/bild.png"]
)
def test_bild_wird_eingebettet_und_verkleinert(smtp, adresse):
    Image.new("RGB", (1600, 400), "red").save(mailer.UPLOADS_DIR / "bild.png")
    mailer.send_mail(
        konfiguration(), "an@example.com", "B", f'<p><img alt="x" src="{adresse}"></p>'
    )
    nachricht = smtp[-1][3]
    [bild] = [t for t in nachricht.walk() if t.get_content_type() == "image/png"]
    [html] = [t for t in nachricht.walk() if t.get_content_type() == "text/html"]
    text = html.get_payload(decode=True).decode()
    assert f'src="cid:{bild["Content-ID"].strip("<>")}"' in text and "/uploads/" not in text
    import io

    assert Image.open(io.BytesIO(bild.get_payload(decode=True))).size == (800, 200)


def test_fehlendes_bild_verhindert_die_mail_nicht(smtp):
    mailer.send_mail(
        konfiguration(), "an@example.com", "B", '<img src="/uploads/gibt-es-nicht.png">'
    )
    assert smtp[-1][0] == "mail"
