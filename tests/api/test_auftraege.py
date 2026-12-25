"""Aufträge anlegen, ändern und löschen, und wann sie laufen."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

from app.core import models
from app.core.constants import SYSTEM_GROUP_ID_ALL
from app.helpers.cron_helper import build_cron, cron_to_human
from app.services import scheduler

pytestmark = pytest.mark.usefixtures("aufraeumen")
BERLIN = ZoneInfo("Europe/Berlin")


@pytest.fixture
def senden(angemeldet, db):
    vorlage = db.query(models.Template).order_by(models.Template.id).first().id

    def _senden(**felder):
        daten = {"name": "Probe", "template_id": vorlage, "mode": "regular", "selection": "date1",
                 "interval_type": "daily", "time": "07:30", **felder}  # fmt: skip
        return angemeldet.post("/htmx/jobs", data={k: v for k, v in daten.items() if v is not None})

    return _senden


def auftraege(db):
    db.expire_all()
    return db.query(models.MailerJob).order_by(models.MailerJob.id).all()


def geplant(job):
    return scheduler.get_scheduler().get_job(f"job_{job.id}")


@pytest.mark.parametrize(("art", "tag", "cron", "text"), [
    ("daily", None, "5 7 * * *", "Täglich um 07:05"),
    ("weekly", "3", "5 7 * * 3", "Wöchentlich am Mittwoch um 07:05"),
    ("monthly", "28", "5 7 28 * *", "Monatlich am 28. um 07:05"),
])  # fmt: skip
def test_zeitplan(art, tag, cron, text):
    assert build_cron(art, "07:05", tag, tag) == cron
    assert cron_to_human(cron) == text


@pytest.mark.parametrize("angaben", [
    ("daily", "", None, None), ("daily", "24:00", None, None), ("daily", "7", None, None),
    ("weekly", "07:00", None, None), ("weekly", "07:00", "7", None), ("weekly", "07:00", "x", None),
    ("monthly", "07:00", None, None), ("monthly", "07:00", None, "0"), ("monthly", "07:00", None, "29"),
    ("yearly", "07:00", None, None),
])  # fmt: skip
def test_ungueltiger_zeitplan(angaben):
    with pytest.raises(HTTPException) as e:
        build_cron(*angaben)
    assert e.value.status_code == 400


def test_anlegen_plant_den_auftrag(senden, db):
    antwort = senden(subject=" Gruß ", bcc_address="kopie@example.com")
    assert (antwort.status_code, antwort.headers["HX-Redirect"]) == (200, "/jobs")
    [job] = auftraege(db)
    assert (job.cron, job.subject, job.bcc_address) == ("30 7 * * *", "Gruß", "kopie@example.com")
    naechster = geplant(job).next_run_time
    assert (naechster.hour, naechster.minute) == (7, 30)
    assert timedelta() < naechster - datetime.now(UTC) <= timedelta(days=1, hours=1)


def test_monatlich(senden, db):
    senden(interval_type="monthly", monthday="15", time="06:00")
    lauf = geplant(auftraege(db)[0]).next_run_time
    assert (lauf.day, lauf.hour, lauf.minute) == (15, 6, 0)


@pytest.mark.parametrize("tag", range(7))
def test_wochentag(senden, db, tag):
    """0 ist Sonntag, wie im Formular."""
    senden(interval_type="weekly", weekday=str(tag))
    lauf = geplant(auftraege(db)[0]).next_run_time
    assert lauf.isoweekday() % 7 == tag and (lauf.hour, lauf.minute) == (7, 30)


def test_uhrzeit_gilt_in_deutschland(senden, db):
    """Auch wenn der Rechner in einer anderen Zeitzone läuft."""
    assert scheduler.get_scheduler().timezone == BERLIN
    senden()
    assert geplant(auftraege(db)[0]).next_run_time.astimezone(BERLIN).strftime("%H:%M") == "07:30"


def test_aendern_ersetzt_den_zeitplan(senden, db):
    senden()
    [job] = auftraege(db)
    assert senden(id=job.id, name="Neu", time="21:45").status_code == 200
    [job] = auftraege(db)
    assert (job.name, job.cron) == ("Neu", "45 21 * * *")
    assert geplant(job).next_run_time.hour == 21
    assert len([j for j in scheduler.get_scheduler().get_jobs() if j.id.startswith("job_")]) == 1


def test_einmalig_gilt_in_ortszeit(senden, db):
    tag = (datetime.now() + timedelta(days=3)).strftime("%Y-%m-%d")
    assert senden(mode="once", once_at=f"{tag}T09:15", selection="all").status_code == 200
    [job] = auftraege(db)
    assert job.cron is None
    assert (
        geplant(job).next_run_time.astimezone(BERLIN).strftime("%Y-%m-%dT%H:%M") == f"{tag}T09:15"
    )


def test_vergangener_zeitpunkt_laeuft_nicht(senden, db):
    senden()
    [job] = auftraege(db)
    assert geplant(job)
    # Auch der alte, regelmäßige Zeitplan ist dann weg
    assert (
        senden(id=job.id, mode="once", once_at="2020-01-01T09:15", selection="all").status_code
        == 200
    )
    assert geplant(job) is None


def test_alle_gruppen(senden, db):
    assert senden(group_id="all", selection="all").status_code == 200
    assert auftraege(db)[0].group_id == SYSTEM_GROUP_ID_ALL


@pytest.mark.parametrize("felder", [
    {"name": "  "}, {"template_id": "x"}, {"selection": "unbekannt"}, {"mode": "nie"}, {"time": None},
    {"group_id": "all", "selection": "date1"},
    {"mode": "once", "once_at": None}, {"mode": "once", "once_at": "morgen"},
])  # fmt: skip
def test_ungueltige_angaben(senden, db, felder):
    assert senden(**felder).status_code == 400
    assert auftraege(db) == []


def test_name_und_auswahl_nur_einmal(senden, db):
    senden()
    assert senden(selection="date2").status_code == 400
    assert senden(name="Zweiter").status_code == 400
    assert senden(name="Zweiter", selection="date2").status_code == 200
    andere = models.Group(name="Andere", is_default=False)
    db.add(andere)
    db.commit()
    assert senden(name="Dritter", group_id=andere.id).status_code == 200
    assert len(auftraege(db)) == 3


def test_start_plant_gespeicherte_auftraege(senden, db):
    senden()
    [job] = auftraege(db)
    scheduler.unschedule(job.id)
    assert geplant(job) is None
    scheduler.resync_all_jobs([job])
    assert geplant(job)


def test_loeschen_samt_protokoll(senden, angemeldet, db):
    senden()
    [job] = auftraege(db)
    db.add(models.MailerJobLog(job_id=job.id, status="ok", mails_sent=3))
    db.commit()
    assert angemeldet.get(f"/htmx/jobs/{job.id}/logs").status_code == 200
    antwort = angemeldet.delete(f"/htmx/jobs/{job.id}")
    assert antwort.status_code == 200 and "Probe" not in antwort.text
    assert auftraege(db) == [] and db.query(models.MailerJobLog).count() == 0


def test_protokoll_leeren(senden, angemeldet, db):
    senden()
    [job] = auftraege(db)
    db.add(models.MailerJobLog(job_id=job.id, status="ok"))
    db.commit()
    assert angemeldet.delete(f"/htmx/jobs/{job.id}/logs").status_code == 200
    assert db.query(models.MailerJobLog).count() == 0 and len(auftraege(db)) == 1


@pytest.mark.parametrize(
    ("methode", "pfad"), [("GET", "/logs"), ("DELETE", "/logs"), ("DELETE", "")]
)
def test_unbekannter_auftrag(angemeldet, methode, pfad):
    assert angemeldet.request(methode, f"/htmx/jobs/4711{pfad}").status_code == 404


def test_uebersicht(senden, angemeldet, redis):
    senden()
    liste = angemeldet.get("/htmx/jobs/list").text
    assert "Probe" in liste and "Täglich um 07:30" in liste
    stand = angemeldet.get("/jobs/admin/scheduler-check").json()
    assert stand["running"] and {"mail_queue_worker"} < {j["id"] for j in stand["jobs"]}
    assert "<strong>0</strong> in Queue" in angemeldet.get("/htmx/jobs/queue-status").text
    assert angemeldet.get("/htmx/jobs/job-status").status_code == 200


def test_geloeschter_auftrag_laeuft_nicht_mehr(senden, angemeldet, db):
    senden()
    [job] = auftraege(db)
    kennung = f"job_{job.id}"
    angemeldet.delete(f"/htmx/jobs/{job.id}")
    assert scheduler.get_scheduler().get_job(kennung) is None


HINWEIS = "Ohne eigenen Auftrag"


def test_hinweis_auf_gruppe_ohne_auftrag(senden, angemeldet, db, mitglied):
    andere = models.Group(name="Rennrad", is_default=False)
    db.add_all([andere, models.Group(name="Leer", is_default=False)])
    db.commit()
    senden()
    # Eine Gruppe ohne Mitglieder braucht keinen Auftrag
    assert HINWEIS not in angemeldet.get("/htmx/jobs/list").text
    mitglied(group_id=andere.id)
    seite = angemeldet.get("/htmx/jobs/list").text
    assert HINWEIS in seite and "Geburtstag: Rennrad" in seite and "Leer" not in seite
    # Eintritte verschickt hier niemand, also fehlt auch nichts
    assert "Eintritt: " not in seite
    senden(name="Zweiter", group_id=andere.id)
    assert HINWEIS not in angemeldet.get("/htmx/jobs/list").text


def test_hinweis_auch_nach_dem_loeschen(senden, angemeldet, db, mitglied):
    andere = models.Group(name="Rennrad", is_default=False)
    db.add(andere)
    db.commit()
    mitglied(group_id=andere.id)
    senden()
    senden(name="Zweiter", group_id=andere.id)
    zweiter = auftraege(db)[1]
    antwort = angemeldet.delete(f"/htmx/jobs/{zweiter.id}").text
    assert HINWEIS in antwort and "Probe" in antwort and "Standard" in antwort
