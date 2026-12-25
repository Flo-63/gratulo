"""Versand: wer eine Mail bekommt, wie oft, und was in der Mail steht."""

from datetime import date

import pytest

from app.core import models
from app.core.constants import SYSTEM_GROUP_ID_ALL
from app.helpers import mailer
from app.services import mailer_service

HEUTE = date(2027, 3, 10)


@pytest.fixture
def versand(db, monkeypatch):
    """Zwei Gruppen ohne Mitglieder; statt in die Warteschlange gehen Mails in eine Liste."""
    mails = []
    monkeypatch.setattr(
        mailer_service, "enqueue_mails", lambda neue: mails.extend(m["to"] for m in neue)
    )
    standard = db.query(models.Group).filter_by(is_default=True).one()
    andere = models.Group(name="Andere", is_default=False)
    db.add(andere)
    db.commit()

    class Versand:
        gruppen = {"standard": standard.id, "andere": andere.id, "alle": SYSTEM_GROUP_ID_ALL}

        def mitglied(self, name, gruppe="standard", geloescht=False):
            db.add(models.Member(
                firstname=name, lastname="Beispiel", email=f"{name}@example.com", gender="d",
                birthdate=date(1990, 3, 10), member_since=date(2010, 3, 10),
                group_id=self.gruppen[gruppe], is_deleted=geloescht,
            ))  # fmt: skip
            db.commit()

        def lauf(self, gruppe="standard", auswahl="date1"):
            job = models.MailerJob(
                name=f"{gruppe}-{auswahl}", template_id=db.query(models.Template).first().id,
                selection=auswahl, group_id=self.gruppen[gruppe],
            )  # fmt: skip
            db.add(job)
            db.commit()
            mailer_service.run_mailer_job(db, job.id, HEUTE)
            return job

    yield Versand(), mails
    db.rollback()
    for modell in (models.MailerJobLog, models.MailerJob, models.Member):
        db.query(modell).delete()
    db.delete(andere)
    db.commit()


@pytest.mark.parametrize("gruppe", ["standard", "alle"])
@pytest.mark.parametrize("auswahl", ["all", "date1", "date2"])
def test_nur_aktive_mitglieder(versand, gruppe, auswahl):
    v, mails = versand
    v.mitglied("aktiv")
    v.mitglied("papierkorb", geloescht=True)
    v.lauf(gruppe, auswahl)
    assert mails == ["aktiv@example.com"]


def test_termine_nur_fuer_aktive_mitglieder(versand, monkeypatch):
    v, mails = versand
    monkeypatch.setitem(mailer_service.LABELS, "date2_type", "EVENT")
    monkeypatch.setitem(mailer_service.LABELS, "date2_frequency_months", (HEUTE.year - 2010) * 12)
    v.mitglied("aktiv")
    v.mitglied("papierkorb", geloescht=True)
    v.lauf("standard", "date2")
    assert mails == ["aktiv@example.com"]


@pytest.mark.parametrize("auswahl", ["all", "date1", "date2"])
def test_job_bleibt_bei_seiner_gruppe(versand, db, auswahl):
    v, mails = versand
    v.mitglied("eins")
    v.lauf("standard", auswahl)
    job = v.lauf("andere", auswahl)
    assert mails == ["eins@example.com"]
    assert [log.status for log in db.query(models.MailerJobLog).filter_by(job_id=job.id)] == [
        "no_recipients"
    ]


def test_jede_gruppe_bekommt_ihre_mail(versand):
    v, mails = versand
    v.mitglied("eins")
    v.mitglied("zwei", "andere")
    v.lauf("standard")
    v.lauf("andere")
    assert mails == ["eins@example.com", "zwei@example.com"]


def test_kopie_steht_nur_im_umschlag(db, monkeypatch):
    """Der zweite Empfänger bekommt die Mail, steht aber nicht darin."""
    gesendet = []

    class Smtp:
        def __init__(self, *_, timeout):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def starttls(self, **_):
            pass

        def login(self, *_):
            pass

        def sendmail(self, _von, an, inhalt):
            gesendet.append((an, inhalt))
            return {}

    monkeypatch.setattr(mailer, "wait_for_slot", lambda *_, **__: None)
    monkeypatch.setattr(mailer.smtplib, "SMTP", Smtp)
    config = db.query(models.MailerConfig).first()
    mailer.send_mail(
        config, "an@example.com", "Betreff", "<p>Hallo</p>", bcc_address="kopie@example.com"
    )
    [(an, inhalt)] = gesendet
    assert an == ["an@example.com", "kopie@example.com"]
    assert "kopie@example.com" not in inhalt and "\nbcc:" not in inhalt.lower()
