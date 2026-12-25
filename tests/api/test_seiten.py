"""Seiten, Vorlagen, Bilder und Einstellungen."""

import io

import pytest
from PIL import Image

from app.core import models
from app.htmx import templates_htmx
from app.services.mail_queue import PAUSE_KEY

pytestmark = pytest.mark.usefixtures("aufraeumen")


@pytest.mark.parametrize("pfad", [
    "/members", "/members/list", "/members/new", "/members/groups", "/templates", "/templates/new",
    "/jobs", "/jobs/new", "/mailer-config", "/mailer-config/admin-users",
    "/htmx/members/list", "/htmx/templates/list", "/htmx/jobs/list",
])  # fmt: skip
def test_seite_erscheint(angemeldet, pfad):
    assert angemeldet.get(pfad).status_code == 200


def test_bearbeiten_zeigt_den_bestand(angemeldet, db, mitglied):
    m = mitglied("Kim")
    vorlage = db.query(models.Template).first()
    job = models.MailerJob(
        name="Auftrag eins",
        template_id=vorlage.id,
        selection="all",
        cron="0 7 * * *",
        group_id=m.group_id,
    )
    db.add(job)
    db.commit()
    assert "Kim" in angemeldet.get(f"/members/{m.id}/edit").text
    assert vorlage.name in angemeldet.get(f"/templates/{vorlage.id}/edit").text
    assert "Auftrag eins" in angemeldet.get(f"/jobs/{job.id}/edit").text
    for pfad in ("/members/4711/edit", "/templates/4711/edit", "/jobs/4711/edit"):
        assert angemeldet.get(pfad).status_code == 404


def test_vorlage_anlegen_aendern_loeschen(angemeldet, db):
    antwort = angemeldet.post(
        "/htmx/templates/", data={"name": " Gruß ", "content_html": "<p>{{Vorname}}</p>"}
    )
    assert (antwort.status_code, antwort.headers["HX-Redirect"]) == (204, "/templates")
    v = db.query(models.Template).filter_by(name="Gruß").one()
    assert angemeldet.post("/htmx/templates/", data={"name": "Gruß"}).status_code == 400
    assert angemeldet.post("/htmx/templates/", data={"name": " "}).status_code == 400
    angemeldet.post(
        "/htmx/templates/", data={"id": v.id, "name": "Neu", "content_html": "<p>x</p>"}
    )
    db.refresh(v)
    assert (v.name, v.content_html) == ("Neu", "<p>x</p>")
    assert angemeldet.delete(f"/htmx/templates/{v.id}").status_code == 204
    assert angemeldet.delete(f"/htmx/templates/{v.id}").status_code == 404


def test_benutzte_vorlage_bleibt(angemeldet, db):
    v = models.Template(name="Benutzt", content_html="x")
    db.add(v)
    db.flush()
    gruppe = db.query(models.Group).filter_by(is_default=True).one().id
    db.add(models.MailerJob(name="Auftrag", template_id=v.id, selection="all", group_id=gruppe))
    db.commit()
    antwort = angemeldet.delete(f"/htmx/templates/{v.id}")
    assert "in Benutzung" in antwort.headers["HX-Trigger"]
    assert db.query(models.Template).filter_by(id=v.id).count() == 1


def bild(art="PNG"):
    puffer = io.BytesIO()
    Image.new("RGB", (4, 4), "red").save(puffer, art)
    return puffer.getvalue()


def hochladen(client, name, inhalt):
    return client.post("/htmx/templates/upload-image", files={"file": (name, inhalt)})


@pytest.mark.parametrize(("name", "art", "erwartet"), [
    ("Logo neu.png", "PNG", "/uploads/Logo_neu.png"), ("foto.html", "JPEG", "/uploads/foto.jpg"),
    ("../../weg.png", "PNG", "/uploads/weg.png"),
])  # fmt: skip
def test_bild_hochladen(angemeldet, name, art, erwartet):
    inhalt = bild(art)
    assert hochladen(angemeldet, name, inhalt).json() == {"location": erwartet}
    assert angemeldet.get(erwartet).content == inhalt
    assert erwartet in angemeldet.get("/htmx/templates/list-images").json()


def test_gleicher_name_ueberschreibt_nicht(angemeldet):
    orte = {hochladen(angemeldet, "doppelt.png", bild()).json()["location"] for _ in range(2)}
    assert orte == {"/uploads/doppelt.png", "/uploads/doppelt_1.png"}


@pytest.mark.parametrize("inhalt", [b"", b"<script>alert(1)</script>", bild("BMP")])
def test_kein_erlaubtes_bild(angemeldet, inhalt):
    assert hochladen(angemeldet, "bild.png", inhalt).status_code == 400


def test_bild_zu_gross(angemeldet, monkeypatch):
    monkeypatch.setattr(templates_htmx, "MAX_UPLOAD_BYTES", 10)
    assert hochladen(angemeldet, "bild.png", bild()).status_code == 400


EINSTELLUNGEN = {"smtp_host": "mail.example.com", "smtp_port": "465", "smtp_user": "konto",
                 "smtp_password": "", "from_address": "verein@example.com", "auth_method": "email"}  # fmt: skip


def test_einstellungen_speichern(angemeldet, db, redis):
    assert angemeldet.post("/mailer-config", data=EINSTELLUNGEN).headers["location"] == "/admin"
    c = db.query(models.MailerConfig).one()
    assert (c.smtp_host, c.smtp_port, c.use_tls) == ("mail.example.com", 465, False)
    assert c.from_address == "verein@example.com"
    # Ein leeres Feld lässt das Passwort stehen, und die Seite zeigt es nicht
    assert c.smtp_password == "dummy"
    redis.set(PAUSE_KEY, "{}")
    angemeldet.post("/mailer-config", data={**EINSTELLUNGEN, "smtp_password": "nur-fuer-tests"})
    assert not redis.exists(PAUSE_KEY)  # neue Zugangsdaten werden sofort versucht
    db.refresh(c)
    assert c.smtp_password == "nur-fuer-tests"
    assert "nur-fuer-tests" not in angemeldet.get("/mailer-config").text


@pytest.mark.parametrize("felder", [
    {"smtp_port": "26"}, {"from_address": "verein"}, {"auth_method": "keine"}, {"auth_method": "oauth"},
])  # fmt: skip
def test_ungueltige_einstellungen(angemeldet, db, felder):
    assert angemeldet.post("/mailer-config", data={**EINSTELLUNGEN, **felder}).status_code == 400
    assert db.query(models.MailerConfig).one().smtp_host == "smtp.example.com"
