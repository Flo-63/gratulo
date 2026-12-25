"""Ein Auftrag läuft: Empfänger, Vorlage, Betreff und Protokoll."""

from datetime import UTC, date, datetime

import pytest

from app.core import models
from app.core.constants import SYSTEM_GROUP_ID_ALL
from app.services import mailer_service

HEUTE = date(2027, 3, 10)


@pytest.fixture
def auftrag(db, aufraeumen):
    def _auftrag(auswahl="date1", gruppe=None, **felder):
        werte = {
            "name": "Probe", "selection": auswahl,
            "template_id": db.query(models.Template).order_by(models.Template.id).first().id,
            "group_id": gruppe or db.query(models.Group).filter_by(is_default=True).one().id, **felder,
        }  # fmt: skip
        job = models.MailerJob(**werte)
        db.add(job)
        db.commit()
        return job

    return _auftrag


@pytest.fixture
def mails(monkeypatch):
    liste = []
    monkeypatch.setattr(mailer_service, "enqueue_mail", lambda **mail: liste.append(mail))
    return liste


def protokoll(db, job):
    return db.query(models.MailerJobLog).filter_by(job_id=job.id).all()


def test_nur_wer_heute_dran_ist(db, auftrag, mitglied, mails):
    mitglied("Heute", birthdate=date(1980, 3, 10))
    mitglied("Morgen", birthdate=date(1980, 3, 11))
    mitglied("Monat", birthdate=date(1980, 4, 10))
    mailer_service.run_mailer_job(db, auftrag().id, HEUTE)
    assert [m["to_address"] for m in mails] == ["heute@example.com"]


def test_eintritt_ist_freiwillig(db, auftrag, mitglied, mails):
    mitglied("Ohne", member_since=None)
    mitglied("Mit", member_since=date(2015, 3, 10))
    mailer_service.run_mailer_job(db, auftrag("date2").id, HEUTE)
    assert [m["to_address"] for m in mails] == ["mit@example.com"]


def test_alle_gruppen(db, auftrag, mitglied, mails):
    andere = models.Group(name="Andere", is_default=False)
    db.add(andere)
    db.commit()
    mitglied("Eins")
    mitglied("Zwei", group_id=andere.id)
    mailer_service.run_mailer_job(db, auftrag("all", SYSTEM_GROUP_ID_ALL).id, HEUTE)
    assert sorted(m["to_address"] for m in mails) == ["eins@example.com", "zwei@example.com"]


def test_betreff_kopie_und_text(db, auftrag, mitglied, mails):
    vorlage = models.Template(name="Gruß", content_html="<p>{{Anrede}} {{Vorname}}, {{years}} Jahre!</p>")
    db.add(vorlage)
    db.commit()
    mitglied("Kim", gender="w")
    job = auftrag(template_id=vorlage.id, subject=" Alles Gute ", bcc_address="kopie@example.com")
    mailer_service.run_mailer_job(db, job.id, HEUTE)
    assert mails == [{
        "to_address": "kim@example.com", "subject": "Alles Gute",
        "body": "<p>Liebe Kim, 37 Jahre!</p>", "bcc_address": "kopie@example.com",
    }]  # fmt: skip


def test_ohne_betreff_gilt_der_name(db, auftrag, mitglied, mails):
    mitglied()
    mailer_service.run_mailer_job(db, auftrag().id, HEUTE)
    assert mails[0]["subject"] == "Probe" and mails[0]["bcc_address"] is None


@pytest.mark.parametrize(("jahrgang", "text"), [(1987, "rund"), (1986, "normal")])
def test_runder_geburtstag(db, auftrag, mitglied, mails, jahrgang, text):
    rund = models.Template(name="Rund", content_html="rund")
    normal = models.Template(name="Normal", content_html="normal")
    db.add_all([rund, normal])
    db.commit()
    mitglied(birthdate=date(jahrgang, 3, 10))
    mailer_service.run_mailer_job(db, auftrag(template_id=normal.id, round_template_id=rund.id).id, HEUTE)
    assert mails[0]["body"] == text


def test_protokoll(db, auftrag, mitglied, mails):
    mitglied("Eins")
    mitglied("Zwei")
    job = auftrag()
    mailer_service.run_mailer_job(db, job.id, HEUTE)
    [zeile] = protokoll(db, job)
    assert (zeile.status, zeile.mails_sent, zeile.errors_count, zeile.logical_date) == ("ok", 2, 0, HEUTE)


@pytest.mark.parametrize(("defekt", "status", "zahlen"), [
    ({"eins@example.com"}, "partial_error", (1, 1)),
    ({"eins@example.com", "zwei@example.com"}, "error", (0, 2)),
])  # fmt: skip
def test_fehler_im_protokoll(db, auftrag, mitglied, monkeypatch, defekt, status, zahlen):
    def einreihen(to_address, **_):
        if to_address in defekt:
            raise ConnectionError

    monkeypatch.setattr(mailer_service, "enqueue_mail", einreihen)
    mitglied("Eins")
    mitglied("Zwei")
    job = auftrag()
    mailer_service.run_mailer_job(db, job.id, HEUTE)
    [zeile] = protokoll(db, job)
    assert zeile.status == status and (zeile.mails_sent, zeile.errors_count) == zahlen
    assert "example.com" not in zeile.details


def test_vom_auftrag_bis_zum_mailserver(db, auftrag, mitglied, redis, monkeypatch):
    """Beide Hälften zusammen: einreihen und abarbeiten."""
    from app.services import mail_queue

    gesendet = []
    monkeypatch.setattr(mail_queue, "send_mail", lambda **mail: gesendet.append(mail["to_address"]))
    mitglied()
    mailer_service.execute_job_by_id(auftrag().id, HEUTE)
    assert gesendet == [] and redis.llen(mail_queue.MAIL_QUEUE_KEY) == 1
    mail_queue.process_mail_queue()
    assert gesendet == ["alex@example.com"]


@pytest.mark.parametrize(("tag", "erwartet"), [
    (date(2027, 2, 28), []), (date(2027, 3, 1), ["schalttag", "maerz"]),
    (date(2028, 2, 29), ["schalttag"]), (date(2028, 3, 1), ["maerz"]),
])  # fmt: skip
def test_am_29_februar_geboren(db, auftrag, mitglied, mails, tag, erwartet):
    """In Jahren ohne Schalttag kommt die Mail am 1. März."""
    vorlage = models.Template(name="Jahre", content_html="{{years}}")
    db.add(vorlage)
    db.commit()
    mitglied("Schalttag", birthdate=date(1988, 2, 29))
    mitglied("Maerz", birthdate=date(1988, 3, 1))
    mailer_service.run_mailer_job(db, auftrag(template_id=vorlage.id).id, tag)
    assert sorted(m["to_address"] for m in mails) == sorted(f"{n}@example.com" for n in erwartet)
    assert {m["body"] for m in mails} <= {str(tag.year - 1988)}


def test_heute_gilt_in_deutschland(db, auftrag, mitglied, mails, monkeypatch):
    """Um 23:30 Uhr UTC ist hier schon der nächste Tag."""

    class Uhr(datetime):
        @classmethod
        def now(cls, tz=None):
            jetzt = datetime(2027, 3, 9, 23, 30, tzinfo=UTC)
            return jetzt.astimezone(tz) if tz else jetzt.replace(tzinfo=None)

    monkeypatch.setattr(mailer_service, "datetime", Uhr)
    mitglied()
    mailer_service.execute_job_by_id(auftrag().id)
    assert [m["to_address"] for m in mails] == ["alex@example.com"]
