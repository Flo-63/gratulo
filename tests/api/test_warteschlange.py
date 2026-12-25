"""Warteschlange: jede Mail genau einmal, auch bei Störungen, Abbruch und mehreren Prozessen."""

import json
from datetime import datetime, timedelta

import pytest
from redis.exceptions import ConnectionError as RedisWeg

from app.core import models
from app.helpers.mailer import MailRejectedError, MailserverError
from app.services import mail_queue

SCHLANGE = mail_queue.MAIL_QUEUE_KEY
PROTOKOLL = mail_queue.MAIL_LOG_KEY


@pytest.fixture
def versand(db, redis, monkeypatch):
    """Sammelt, was gesendet würde. `fehler` ordnet Adressen einen Fehler zu, `spaeter()` stellt die Uhr vor."""

    class Versand:
        def __init__(self):
            self.mails, self.fehler, self.versuche = [], {}, []
            self.jetzt = datetime(2027, 3, 10, 7, 0)

        def senden(self, config, to_address, subject, body, bcc_address=None, mail_id=None):
            self.versuche.append(to_address)
            if to_address in self.fehler:
                raise self.fehler[to_address]
            self.mails.append((to_address, subject, body, bcc_address))

        def an(self):
            return [m[0].split("@")[0] for m in self.mails]

        def spaeter(self, **dauer):
            self.jetzt += timedelta(**dauer)
            mail_queue.process_mail_queue()

    v = Versand()
    monkeypatch.setattr(mail_queue, "send_mail", v.senden)
    monkeypatch.setattr(mail_queue, "_now", lambda: v.jetzt)
    mail_queue._sent_unconfirmed.clear()
    yield v
    mail_queue.start()


def einreihen(*namen, **angaben):
    mail_queue.enqueue_mails([
        mail_queue.build_mail(f"{name}@example.com", "Betreff", f"<p>{name}</p>", **angaben) for name in namen
    ])  # fmt: skip


@pytest.fixture
def auftrag(db, aufraeumen):
    job = models.MailerJob(
        name="Probe", template_id=db.query(models.Template).first().id, selection="date1"
    )
    db.add(job)
    db.commit()
    return job


def protokoll(db):
    db.expire_all()
    return [(z.status, z.errors_count, z.details) for z in db.query(models.MailerJobLog)]


def test_reihenfolge_und_inhalt(versand, redis):
    einreihen("a", bcc_address="kopie@example.com")
    einreihen("b")
    mail_queue.process_mail_queue()
    assert versand.mails == [
        ("a@example.com", "Betreff", "<p>a</p>", "kopie@example.com"),
        ("b@example.com", "Betreff", "<p>b</p>", None),
    ]
    assert redis.llen(SCHLANGE) == 0


def test_jede_mail_genau_einmal(versand):
    einreihen("a", "b")
    mail_queue.process_mail_queue()
    mail_queue.process_mail_queue()
    assert versand.an() == ["a", "b"]


def test_doppelt_eingereiht_geht_einmal_hinaus(versand, redis):
    einreihen("a", mail_id="1:20270310:7")
    einreihen("a", mail_id="1:20270310:7")
    mail_queue.process_mail_queue()
    einreihen("a", mail_id="1:20270310:7")
    mail_queue.process_mail_queue()
    assert versand.an() == ["a"] and redis.llen(SCHLANGE) == 0


def test_eintraege_der_vorigen_version(versand, redis):
    alt = {"to": "a@example.com", "subject": "B", "body": "x", "bcc": None, "config_id": None,
           "queued_at": "2027-03-10T06:59:00.123456"}  # fmt: skip
    redis.rpush(SCHLANGE, json.dumps(alt), "kein JSON")
    mail_queue.process_mail_queue()
    assert versand.an() == ["a"] and redis.llen(SCHLANGE) == 0


def test_hoechstens_ein_paket_je_lauf(versand, redis):
    einreihen(*(f"p{i}" for i in range(5)))
    mail_queue.process_mail_queue(max_batch=3)
    assert versand.an() == ["p0", "p1", "p2"] and redis.llen(SCHLANGE) == 2


def test_fehler_haelt_die_anderen_nicht_auf(versand, redis):
    versand.fehler["a@example.com"] = MailRejectedError(450, permanent=False)
    einreihen("a", "b")
    mail_queue.process_mail_queue()
    assert versand.an() == ["b"] and redis.llen(SCHLANGE) == 1
    versand.fehler.clear()
    versand.spaeter(minutes=1)
    assert versand.an() == ["b"]
    versand.spaeter(minutes=1)
    assert versand.an() == ["b", "a"]


def test_abstaende_wachsen_und_nach_einem_tag_ist_schluss(versand, redis, db, auftrag):
    versand.fehler["a@example.com"] = MailRejectedError(450, permanent=False)
    einreihen("a", job_id=auftrag.id, member_id=7)
    for _ in range(25 * 30):
        versand.spaeter(minutes=2)
    assert 20 < len(versand.versuche) < 35
    assert redis.llen(SCHLANGE) == 0
    [(status, anzahl, text)] = protokoll(db)
    assert (
        (status, anzahl) == ("not_delivered", 1)
        and "24 Stunden" in text
        and "(450)" in text
        and "#7" in text
    )


def test_unbekanntes_postfach_wird_sofort_gemeldet(
    versand, redis, db, auftrag, angemeldet, mitglied
):
    kim = mitglied("Kim")
    versand.fehler |= {
        f"{n}@example.com": MailRejectedError(550, permanent=True) for n in ("a", "b")
    }
    einreihen("a", job_id=auftrag.id, member_id=kim.id)
    einreihen("b", job_id=auftrag.id, member_id=4711)
    einreihen("c", job_id=auftrag.id)
    mail_queue.process_mail_queue()
    assert versand.an() == ["c"] and redis.llen(SCHLANGE) == 0
    assert protokoll(db) == [
        ("not_delivered", 2, f"Vom Mailserver abgelehnt (550): #{kim.id}, #4711")
    ]
    seite = angemeldet.get(f"/htmx/jobs/{auftrag.id}/logs").text
    assert (
        "2 Mails nicht zugestellt" in seite
        and "Kim Beispiel" in seite
        and "gelöschtes Mitglied #4711" in seite
    )


def test_kopie_geht_beim_naechsten_versuch_nicht_noch_einmal(versand):
    versand.fehler["a@example.com"] = MailRejectedError(450, permanent=False, bcc_sent=True)
    einreihen("a", bcc_address="kopie@example.com")
    mail_queue.process_mail_queue()
    versand.fehler.clear()
    versand.spaeter(minutes=5)
    assert versand.mails == [("a@example.com", "Betreff", "<p>a</p>", None)]


def test_gestoerter_mailserver(versand, redis, angemeldet):
    """Ein Versuch je Pause statt einer je Mail, und danach geht alles hinaus."""
    versand.fehler = {
        f"{n}@example.com": MailserverError("Mailserver: TimeoutError") for n in "abc"
    }
    einreihen("a", "b", "c")
    for _ in range(60):
        versand.spaeter(minutes=2)
    assert len(versand.versuche) < 10 and redis.llen(SCHLANGE) == 3
    # Eine einzelne Mail, an der die Verbindung stirbt, blockiert die anderen nicht
    assert set(versand.versuche) == {"a@example.com", "b@example.com", "c@example.com"}
    assert "Mailserver gestört" in angemeldet.get("/htmx/jobs/job-status").text
    versand.fehler.clear()
    versand.spaeter(hours=1)
    assert sorted(versand.an()) == ["a", "b", "c"]
    assert "gestört" not in angemeldet.get("/htmx/jobs/job-status").text


def test_neue_einstellungen_beenden_die_pause(versand):
    versand.fehler["a@example.com"] = MailserverError("Mailserver: SMTPAuthenticationError (535)")
    einreihen("a")
    mail_queue.process_mail_queue()
    versand.fehler.clear()
    mail_queue.process_mail_queue()
    assert versand.an() == []
    mail_queue.end_pause()
    mail_queue.process_mail_queue()
    assert versand.an() == ["a"]


def test_abbruch_mitten_im_versand_verliert_nichts(versand, redis):
    versand.fehler["a@example.com"] = SystemExit()
    einreihen("a", "b")
    with pytest.raises(SystemExit):
        mail_queue.process_mail_queue()
    assert redis.llen(SCHLANGE) == 2
    versand.fehler.clear()
    mail_queue.process_mail_queue()
    assert versand.an() == ["a", "b"]


def test_beenden_nach_der_laufenden_mail(versand, redis, monkeypatch):
    def senden(**mail):
        mail_queue.stop()
        versand.senden(**mail)

    monkeypatch.setattr(mail_queue, "send_mail", senden)
    einreihen("a", "b")
    mail_queue.process_mail_queue()
    assert versand.an() == ["a"] and redis.llen(SCHLANGE) == 1


def test_nur_ein_prozess_sendet(versand, redis):
    einreihen("a")
    sperre = redis.lock(mail_queue.LOCK_KEY, timeout=60)
    assert sperre.acquire(blocking=False)
    mail_queue.process_mail_queue()
    assert versand.an() == []
    sperre.release()
    mail_queue.process_mail_queue()
    assert versand.an() == ["a"]
    assert not redis.exists(mail_queue.LOCK_KEY)


def test_redis_faellt_nach_dem_versand_aus(versand, monkeypatch):
    einreihen("a")
    with monkeypatch.context() as m:
        m.setattr(mail_queue, "_finish", lambda *_: (_ for _ in ()).throw(RedisWeg()))
        mail_queue.process_mail_queue()
    mail_queue.process_mail_queue()
    assert versand.an() == ["a"]


def test_protokoll_ohne_klartextadresse(versand, redis):
    versand.fehler["a@example.com"] = ValueError("a@example.com")
    einreihen("a", "b")
    mail_queue.process_mail_queue()
    eintraege = redis.lrange(PROTOKOLL, 0, -1)
    assert [json.loads(e)["status"] for e in eintraege] == ["sent", "error"]
    assert "example.com" not in "".join(eintraege)


def test_stand(versand):
    einreihen("a", "b")
    assert mail_queue.get_queue_status()["queued"] == 2
    mail_queue.process_mail_queue()
    stand = mail_queue.get_queue_status()
    assert stand["queued"] == 0 and stand["last_sent"] == "2027-03-10T07:00:00"
    assert 0 < stand["next_run_in"] <= mail_queue.MAIL_QUEUE_INTERVAL_SECONDS


def test_ohne_redis(db, angemeldet):
    """Die Seite zeigt auch ohne Redis etwas an, der Lauf bricht nicht ab."""
    mail_queue.process_mail_queue()
    stand = mail_queue.get_queue_status()
    assert stand["queued"] == 0 and stand["error"]
    assert "nicht erreichbar" in angemeldet.get("/htmx/jobs/job-status").text
