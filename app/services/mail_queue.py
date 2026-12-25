"""
===============================================================================
Project   : gratulo
Module    : mail_queue.py
Created   : 15.10.2025
Author    : Florian
Purpose   : Mail queue in Redis: every mail goes out once, failures are retried or reported.

@docstyle: google
@language: english
@voice: imperative
===============================================================================
"""
import json
import logging
import threading
import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta

import redis
from redis.exceptions import LockError, RedisError

from app.core.constants import (
    MAIL_MAX_AGE_HOURS,
    MAIL_QUEUE_INTERVAL_SECONDS,
    RATE_LIMIT_MAILS,
    RATE_LIMIT_WINDOW,
    REDIS_URL,
)
from app.core.database import SessionLocal
from app.core.models import MailerConfig, MailerJob, MailerJobLog
from app.helpers.mailer import MailRejectedError, MailserverError, send_mail
from app.helpers.security_helper import anonymize

logger = logging.getLogger(__name__)

redis_client = redis.Redis.from_url(
    REDIS_URL, decode_responses=True, socket_connect_timeout=5, socket_timeout=15
)

MAIL_QUEUE_KEY = "mailer:queue"
MAIL_LOG_KEY = "mailer:log"
LOCK_KEY = "mailer:lock"
DONE_KEY = "mailer:done:"
PAUSE_KEY = "mailer:pause"
LAST_SENT_KEY = "mailer:last_sent"

# Länger, als eine einzelne Mail samt Warten auf den Mailserver dauern kann
LOCK_SECONDS = 900
FIRST_PAUSE = timedelta(minutes=2)
LONGEST_PAUSE = timedelta(hours=1)

_stopped = threading.Event()
# Versendet, aber wegen eines Redis-Fehlers noch nicht aus der Warteschlange genommen
_sent_unconfirmed: set[str] = set()


def _now() -> datetime:
    """Returns the time in UTC without zone, as stored in the queue."""
    return datetime.now(UTC).replace(tzinfo=None)


def _pause(failures: int) -> timedelta:
    """Returns the waiting time after the given number of failures: doubles up to one hour."""
    return min(FIRST_PAUSE * 2 ** min(failures - 1, 10), LONGEST_PAUSE)


def start() -> None:
    """Allows sending again after `stop()`."""
    _stopped.clear()


def stop() -> None:
    """Ends sending after the current mail. Everything else stays in the queue."""
    _stopped.set()


# -----------------------------------------------------------------------------
# Enqueue
# -----------------------------------------------------------------------------
def build_mail(
    to_address: str, subject: str, body: str, bcc_address: str | None = None,
    job_id: int | None = None, member_id: int | None = None, mail_id: str | None = None,
) -> dict:
    """
    Builds a queue entry.

    Args:
        to_address (str): The email address of the primary recipient.
        subject (str): The subject of the email.
        body (str): The HTML content of the email.
        bcc_address (str | None): Optional BCC recipient.
        job_id (int | None): Job whose log reports a failed delivery.
        member_id (int | None): Recipient named in that log.
        mail_id (str | None): Two entries with the same id are sent only once.
    """
    return {
        "id": mail_id or uuid.uuid4().hex,
        "to": to_address,
        "subject": subject,
        "body": body,
        "bcc": bcc_address,
        "job_id": job_id,
        "member_id": member_id,
        "queued_at": _now().isoformat(),
    }


def enqueue_mails(mails: list[dict]) -> None:
    """Queues all mails or, if Redis fails, none."""
    if mails:
        redis_client.rpush(MAIL_QUEUE_KEY, *(json.dumps(mail) for mail in mails))
        logger.info(f"[MailQueue] Queued {len(mails)} mails")


# -----------------------------------------------------------------------------
# Process Queue
# -----------------------------------------------------------------------------
def process_mail_queue(max_batch: int = 40) -> None:
    """
    Sends waiting mails. Of several processes only one does so at a time.

    A mail leaves the queue only after the server took it or after it was given up. If the process dies in
    between, the mail is still there.

    Args:
        max_batch (int): The maximum number of attempts in one run.
    """
    lock = redis_client.lock(LOCK_KEY, timeout=LOCK_SECONDS, blocking=False)
    try:
        redis_client.set("mailer:next_run_at", (_now() + timedelta(seconds=MAIL_QUEUE_INTERVAL_SECONDS)).isoformat())
        if not redis_client.llen(MAIL_QUEUE_KEY) or not lock.acquire():
            return
    except RedisError as e:
        logger.error(f"[MailQueue] ❌ Redis nicht erreichbar: {type(e).__name__}")
        return

    given_up = defaultdict(list)
    try:
        _process(lock, max_batch, given_up)
    except RedisError as e:
        logger.error(f"[MailQueue] ❌ Lauf abgebrochen, Redis: {type(e).__name__}")
    finally:
        _report(given_up)
        try:
            lock.release()
        except (LockError, RedisError):
            logger.debug("[MailQueue] Sperre war schon abgelaufen")


def _process(lock, max_batch: int, given_up: dict) -> None:
    paused = _read_pause()
    if paused and paused["until"] > _now().isoformat():
        return
    with SessionLocal() as db:
        config = db.query(MailerConfig).first()
    if not config:
        logger.error("[MailQueue] ❌ Keine Mailer-Konfiguration vorhanden – Versand wird übersprungen.")
        return

    attempts = 0
    for _ in range(redis_client.llen(MAIL_QUEUE_KEY)):
        if _stopped.is_set() or attempts >= max_batch:
            return
        lock.reacquire()  # Frist verlängern; scheitert, wenn inzwischen ein anderer Prozess sendet
        raw = redis_client.lindex(MAIL_QUEUE_KEY, 0)
        if raw is None:
            return
        try:
            mail = json.loads(raw)
            age = _now() - datetime.fromisoformat(mail["queued_at"])
        except (ValueError, KeyError, TypeError):
            logger.error("[MailQueue] ❌ Unlesbarer Eintrag entfernt")
            redis_client.lrem(MAIL_QUEUE_KEY, 1, raw)
            continue

        mail_id = mail.get("id")
        if mail_id and (mail_id in _sent_unconfirmed or redis_client.exists(DONE_KEY + mail_id)):
            _finish(raw, mail)
            continue
        if age > timedelta(hours=MAIL_MAX_AGE_HOURS):
            last_error = mail.get("error", "kein Versuch")
            reason = f"{MAIL_MAX_AGE_HOURS} Stunden lang nicht zugestellt, zuletzt: {last_error}"
            _give_up(raw, mail, reason, given_up)
            continue
        if mail.get("not_before", "") > _now().isoformat():
            _requeue(raw, mail)
            continue

        attempts += 1
        try:
            send_mail(
                config=config, to_address=mail["to"], subject=mail["subject"], body=mail["body"],
                bcc_address=mail.get("bcc"), mail_id=mail_id,
            )  # fmt: skip
        except RedisError:
            raise
        except MailserverError as e:
            # Trifft alle Mails: Pause statt weiterer Versuche. Diese hier stellt sich hinten an.
            failures = (paused["failures"] if paused else 0) + 1
            until = (_now() + _pause(failures)).isoformat()
            redis_client.set(PAUSE_KEY, json.dumps({"until": until, "failures": failures, "error": str(e)}))
            logger.error(f"[MailQueue] ❌ {e}, neuer Versuch ab {until} UTC")
            _requeue(raw, {**mail, "error": str(e)})
            return
        except Exception as e:
            error = str(e) if isinstance(e, MailRejectedError) else type(e).__name__
            _log("error", mail, error)
            if isinstance(e, MailRejectedError) and e.permanent:
                _give_up(raw, mail, error, given_up)
                continue
            tries = mail.get("attempts", 0) + 1
            retry = {**mail, "attempts": tries, "error": error, "not_before": (_now() + _pause(tries)).isoformat()}
            if isinstance(e, MailRejectedError) and e.bcc_sent:
                retry["bcc"] = None
            logger.warning(f"[MailQueue] ⚠️ Versuch {tries} gescheitert: {error}")
            _requeue(raw, retry)
        else:
            if mail_id:
                _sent_unconfirmed.add(mail_id)
            _finish(raw, mail)
            redis_client.set(LAST_SENT_KEY, _now().isoformat())
            if paused:
                redis_client.delete(PAUSE_KEY)
                paused = None
            _log("sent", mail)


def _finish(raw: str, mail: dict) -> None:
    """Removes a mail from the queue for good and remembers its id."""
    pipe = redis_client.pipeline()
    if mail.get("id"):
        pipe.set(DONE_KEY + mail["id"], 1, ex=timedelta(hours=2 * MAIL_MAX_AGE_HOURS))
    pipe.lrem(MAIL_QUEUE_KEY, 1, raw)
    pipe.execute()
    _sent_unconfirmed.discard(mail.get("id"))


def _requeue(raw: str, mail: dict) -> None:
    """Moves a mail to the end of the queue."""
    pipe = redis_client.pipeline()
    pipe.lrem(MAIL_QUEUE_KEY, 1, raw)
    pipe.rpush(MAIL_QUEUE_KEY, json.dumps(mail))
    pipe.execute()


def _give_up(raw: str, mail: dict, reason: str, given_up: dict) -> None:
    logger.error(f"[MailQueue] ❌ Nicht zustellbar an {anonymize(mail.get('to'))}: {reason}")
    given_up[mail.get("job_id"), reason].append(mail.get("member_id"))
    _finish(raw, mail)


def _report(given_up: dict) -> None:
    """Writes undeliverable mails to the log of their job, with member numbers instead of names."""
    if not given_up:
        return
    with SessionLocal() as db:
        for (job_id, reason), members in given_up.items():
            if job_id is None or db.get(MailerJob, job_id) is None:
                continue
            numbers = ", ".join(f"#{n}" for n in members[:50]) + (" …" if len(members) > 50 else "")
            db.add(MailerJobLog(
                job_id=job_id, status="not_delivered", mails_sent=0, errors_count=len(members),
                details=f"{reason}: {numbers}",
            ))  # fmt: skip
        db.commit()


def _read_pause() -> dict | None:
    raw = redis_client.get(PAUSE_KEY)
    return json.loads(raw) if raw else None


def end_pause() -> None:
    """Lets the next run try the mail server at once, for example after its settings were changed."""
    try:
        redis_client.delete(PAUSE_KEY)
    except RedisError as e:
        logger.warning(f"[MailQueue] Pause nicht beendet: {type(e).__name__}")


def _log(status: str, mail: dict, error: str | None = None) -> None:
    """Records an attempt with anonymized addresses; keeps the last 500."""
    entry = {
        "status": status,
        "to_hash": anonymize(mail["to"]),
        "bcc_hash": anonymize(mail["bcc"]) if mail.get("bcc") else None,
        "subject": mail["subject"],
        "timestamp": _now().isoformat(),
    }
    if error:
        entry["error"] = error
    redis_client.lpush(MAIL_LOG_KEY, json.dumps(entry))
    redis_client.ltrim(MAIL_LOG_KEY, 0, 499)


# -----------------------------------------------------------------------------
# Status
# -----------------------------------------------------------------------------
def get_queue_status() -> dict:
    """
    Returns the current status of the mail queue.

    Returns:
        dict: `queued`, `rate_limit_remaining`, `last_sent` (UTC, ISO), `next_run_in` (seconds),
            `paused_until` (UTC, ISO) and `last_error` while the mail server fails, and `error`
            if Redis is unreachable.
    """
    try:
        next_run_in = 0
        next_run_raw = redis_client.get("mailer:next_run_at")
        if next_run_raw:
            next_run_in = max(int((datetime.fromisoformat(next_run_raw) - _now()).total_seconds()), 0)
        paused = _read_pause() or {}
        return {
            "queued": redis_client.llen(MAIL_QUEUE_KEY),
            "rate_limit_remaining": RATE_LIMIT_MAILS,
            "rate_limit_window": RATE_LIMIT_WINDOW,
            "last_sent": redis_client.get(LAST_SENT_KEY),
            "next_run_in": next_run_in,
            "paused_until": paused.get("until"),
            "last_error": paused.get("error"),
        }
    except Exception as e:
        logger.error(f"[MailQueue] Error reading queue status: {type(e).__name__}")
        return {
            "queued": 0,
            "rate_limit_remaining": 0,
            "last_sent": None,
            "next_run_in": 0,
            "error": type(e).__name__,
        }
