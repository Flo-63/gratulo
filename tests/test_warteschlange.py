"""Warteschlange: Reihenfolge, Umfang je Lauf und Verhalten bei Fehlern."""

import json
from datetime import datetime

import pytest

from app.services import mail_queue

SCHLANGE = mail_queue.MAIL_QUEUE_KEY
PROTOKOLL = mail_queue.MAIL_LOG_KEY


@pytest.fixture
def versand(db, redis, monkeypatch):
    """Sammelt, was gesendet würde; Adressen in `defekt` scheitern."""

    class Versand:
        mails, defekt = [], set()

    v = Versand()
    v.mails, v.defekt = [], set()

    def senden(config, to_address, subject, body, bcc_address=None):
        if to_address in v.defekt:
            raise OSError("Mailserver nicht erreichbar")
        v.mails.append((to_address, subject, body, bcc_address))

    monkeypatch.setattr(mail_queue, "send_mail", senden)
    monkeypatch.setattr(mail_queue.time, "sleep", lambda _: None)
    return v


def einreihen(*namen):
    for name in namen:
        mail_queue.enqueue_mail(f"{name}@example.com", "Betreff", f"<p>{name}</p>")


def test_reihenfolge_und_inhalt(versand, redis):
    mail_queue.enqueue_mail("a@example.com", "Grüße", "<p>Ä</p>", bcc_address="kopie@example.com")
    einreihen("b")
    mail_queue.process_mail_queue()
    assert versand.mails == [
        ("a@example.com", "Grüße", "<p>Ä</p>", "kopie@example.com"),
        ("b@example.com", "Betreff", "<p>b</p>", None),
    ]
    assert redis.llen(SCHLANGE) == 0


def test_jede_mail_genau_einmal(versand):
    einreihen("a", "b")
    mail_queue.process_mail_queue()
    mail_queue.process_mail_queue()
    assert [m[0] for m in versand.mails] == ["a@example.com", "b@example.com"]


def test_hoechstens_ein_paket_je_lauf(versand, redis):
    einreihen(*(f"p{i}" for i in range(5)))
    mail_queue.process_mail_queue(max_batch=3)
    assert len(versand.mails) == 3 and redis.llen(SCHLANGE) == 2


def test_fehler_haelt_die_anderen_nicht_auf(versand, redis):
    versand.defekt.add("a@example.com")
    einreihen("a", "b")
    mail_queue.process_mail_queue()
    assert [m[0] for m in versand.mails] == ["b@example.com"]
    assert [json.loads(m)["to"] for m in redis.listen[SCHLANGE]] == ["a@example.com"]
    versand.defekt.clear()
    mail_queue.process_mail_queue()
    assert [m[0] for m in versand.mails] == ["b@example.com", "a@example.com"]


def test_protokoll_ohne_klartextadresse(versand, redis):
    versand.defekt.add("a@example.com")
    einreihen("a", "b")
    mail_queue.process_mail_queue()
    assert [json.loads(e)["status"] for e in redis.listen[PROTOKOLL]] == ["sent", "error"]
    assert "example.com" not in "".join(redis.listen[PROTOKOLL])


def test_stand(versand):
    einreihen("a", "b")
    assert mail_queue.get_queue_status()["queued"] == 2
    mail_queue.process_mail_queue()
    stand = mail_queue.get_queue_status()
    assert stand["queued"] == 0 and datetime.fromisoformat(stand["last_sent"])
    assert 0 < stand["next_run_in"] <= mail_queue.MAIL_QUEUE_INTERVAL_SECONDS


def test_stand_ohne_redis(db):
    """Die Seite zeigt auch ohne Redis etwas an."""
    stand = mail_queue.get_queue_status()
    assert stand["queued"] == 0 and stand["error"]
