"""Jeder geplante Lauf findet genau einmal statt, auch nach einem Ausfall und mit mehreren Prozessen."""

import asyncio
import threading
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from redis.exceptions import ConnectionError as RedisWeg

from app import main
from app.core import models
from app.services import job_runs, mail_queue, mailer_service, scheduler
from app.services.job_service import save_job

BERLIN = ZoneInfo("Europe/Berlin")


def um(tag, stunde, minute=0, monat=3):
    return datetime(2027, monat, tag, stunde, minute, tzinfo=BERLIN)


@pytest.fixture
def auftrag(db, mitglied, redis):
    """Täglich um 07:00 Uhr, zuletzt gelaufen am 9. März 2027. Alex hat am 10. März Geburtstag."""
    mitglied("Alex")
    job = models.MailerJob(
        name="Probe", selection="date1", cron="0 7 * * *", template_id=db.query(models.Template).first().id,
        group_id=db.query(models.Group).filter_by(is_default=True).one().id,
    )  # fmt: skip
    db.add(job)
    db.commit()
    job_runs.start_counting(db, job.id, um(9, 7))
    return job


def protokoll(db):
    db.expire_all()
    return [
        (z.status, z.logical_date.day)
        for z in db.query(models.MailerJobLog).order_by(models.MailerJobLog.id)
    ]


def eingereiht():
    return mail_queue.redis_client.llen(mail_queue.MAIL_QUEUE_KEY)


def test_laeuft_zur_geplanten_zeit_genau_einmal(db, auftrag):
    job_runs.run_due(auftrag.id, um(10, 6, 59))
    assert protokoll(db) == []
    for minute in (0, 0, 2):
        job_runs.run_due(auftrag.id, um(10, 7, minute))
    assert protokoll(db) == [("ok", 10)] and eingereiht() == 1


def test_am_selben_tag_nachgeholt(db, auftrag):
    job_runs.run_due(auftrag.id, um(10, 21))
    assert protokoll(db) == [("ok", 10)] and eingereiht() == 1


def test_spaeter_nicht_mehr_nachgeholt_aber_vermerkt(db, auftrag, angemeldet):
    job_runs.run_due(auftrag.id, um(12, 6))
    assert protokoll(db) == [("missed", 11)] and eingereiht() == 0
    seite = angemeldet.get(f"/htmx/jobs/{auftrag.id}/logs").text
    assert "Nicht gelaufen" in seite and "10.03.2027, 11.03.2027" in seite
    job_runs.run_due(auftrag.id, um(12, 7))
    assert protokoll(db) == [("missed", 11), ("no_recipients", 12)]


def test_kurz_vor_mitternacht(db, auftrag):
    auftrag.cron = "59 23 * * *"
    db.commit()
    job_runs.start_counting(db, auftrag.id, um(10, 12))
    job_runs.run_due(auftrag.id, um(11, 0, 1))
    assert protokoll(db) == [("ok", 10)]


def test_einmaliger_auftrag(db, auftrag):
    auftrag.cron, auftrag.once_at = None, um(10, 9).astimezone(UTC)
    db.commit()
    job_runs.run_due(auftrag.id, um(10, 8))
    assert protokoll(db) == []
    for stunde in (9, 10):
        job_runs.run_due(auftrag.id, um(10, stunde))
    assert protokoll(db) == [("ok", 10)]


def test_ohne_redis_wird_der_ganze_lauf_wiederholt(db, auftrag, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(mailer_service, "enqueue_mails", lambda _: (_ for _ in ()).throw(RedisWeg()))
        job_runs.run_due(auftrag.id, um(10, 7))
    assert protokoll(db) == []
    job_runs.run_due(auftrag.id, um(10, 7, 2))
    assert protokoll(db) == [("ok", 10)] and eingereiht() == 1


def test_absturz_nach_dem_einreihen(db, auftrag, monkeypatch):
    """Dann steht die Mail zweimal in der Warteschlange, geht aber nur einmal hinaus."""
    einreihen = mailer_service.enqueue_mails
    gesendet = []
    with monkeypatch.context() as m:
        m.setattr(mailer_service, "enqueue_mails", lambda mails: (einreihen(mails), 1 / 0))
        job_runs.run_due(auftrag.id, um(10, 7))
    job_runs.run_due(auftrag.id, um(10, 7, 2))
    assert eingereiht() == 2
    monkeypatch.setattr(mail_queue, "send_mail", lambda **mail: gesendet.append(mail["to_address"]))
    mail_queue.process_mail_queue()
    assert gesendet == ["alex@example.com"]


def test_mehrere_prozesse_gleichzeitig(db, auftrag):
    db.commit()
    start = threading.Barrier(6)

    def prozess():
        start.wait()
        job_runs.run_due(auftrag.id, um(10, 7))

    faeden = [threading.Thread(target=prozess) for _ in range(6)]
    [f.start() for f in faeden]
    [f.join() for f in faeden]
    assert protokoll(db) == [("ok", 10)] and eingereiht() == 1


def test_auftrag_aus_einer_aelteren_version(db, auftrag):
    """Ohne Vermerk ist unklar, ob der heutige Lauf schon war. Dann zählt erst der nächste."""
    db.query(models.MailerJobRun).delete()
    db.commit()
    job_runs.run_due(auftrag.id, um(9, 12))
    assert protokoll(db) == []
    job_runs.run_due(auftrag.id, um(10, 7))
    assert protokoll(db) == [("ok", 10)]


def test_zeitumstellung():
    trigger = job_runs.build_trigger(models.MailerJob(cron="30 7 * * *"))
    zeiten = job_runs.due_times(trigger, um(27, 12), um(30, 12))
    assert [z.astimezone(BERLIN).strftime("%d %H:%M") for z in zeiten] == [
        "28 07:30",
        "29 07:30",
        "30 07:30",
    ]


def test_neuer_oder_geaenderter_zeitplan_holt_nichts_nach(db, aufraeumen):
    vorher = datetime.now(UTC) - timedelta(seconds=5)
    angaben = {"name": "Probe", "subject": None, "template_id": db.query(models.Template).first().id,
               "round_template_id": None, "mode": "regular", "once_at": None, "selection": "date1",
               "interval_type": "daily", "weekday": None, "monthday": None}  # fmt: skip
    job = save_job(db, None, time="00:00", **angaben)
    assert job_runs.as_utc(job.run.last_due) > vorher

    def zurueckstellen():
        job_runs.start_counting(db, job.id, um(1, 0, monat=1))

    zurueckstellen()
    save_job(db, job.id, time="00:00", **{**angaben, "name": "Neuer Name"})
    db.expire_all()
    assert job_runs.as_utc(job.run.last_due) == um(1, 0, monat=1)
    save_job(db, job.id, time="00:01", **angaben)
    db.expire_all()
    assert job_runs.as_utc(job.run.last_due) > vorher


def test_vermerk_verschwindet_mit_dem_auftrag(db, auftrag):
    db.delete(auftrag)
    db.commit()
    assert db.query(models.MailerJobRun).count() == 0


def test_start_und_ende_der_app(client, monkeypatch):
    """Beim Start wird sofort nachgesehen, Verspätung ist erlaubt, beim Ende stoppt der Versand."""
    alt = scheduler.get_scheduler()
    gelaufen = threading.Event()
    with monkeypatch.context() as m:
        m.setattr(scheduler, "_scheduler", None)
        m.setattr(scheduler, "run_all_due", gelaufen.set)
        scheduler.start_scheduler()
        assert gelaufen.wait(5)
        neu = scheduler.get_scheduler()
        assert neu is not alt and all(j.misfire_grace_time is None for j in neu.get_jobs())
        m.setattr(main, "stop_scheduler", lambda: (scheduler.stop_scheduler(), gelaufen.clear()))
        m.setattr(main.FastAPILimiter, "redis", None)
        asyncio.run(main.shutdown_event())
        assert not neu.running and not gelaufen.is_set() and mail_queue._stopped.is_set()
    mail_queue.start()
