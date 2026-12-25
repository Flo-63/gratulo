"""Decides when a mailer job is due, so that every planned run happens exactly once.

The database holds the schedule and, per job, the last planned time that was handled. Every process may ask
at any time whether something is due: a run during an outage is caught up, and of several processes only one
gets it.
"""

import logging
from datetime import UTC, datetime, timedelta

from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import models
from app.core.constants import LOCAL_TZ
from app.services.mailer_service import run_mailer_job

logger = logging.getLogger(__name__)

# Cron zählt die Wochentage ab Sonntag, APScheduler ab Montag. Namen sind eindeutig.
WEEKDAY_NAMES = dict(zip("0123456", ("sun", "mon", "tue", "wed", "thu", "fri", "sat"), strict=True))


def as_utc(value: datetime | None) -> datetime | None:
    """Returns the time in UTC. SQLite returns times without zone, they are stored in UTC."""
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def build_trigger(job: models.MailerJob) -> CronTrigger | DateTrigger | None:
    """Returns the schedule of the job, None without one. Raises ValueError if it is invalid."""
    if job.cron:
        minute, hour, day, month, weekday = job.cron.split()
        return CronTrigger(
            minute=minute, hour=hour, day=day, month=month,
            day_of_week=WEEKDAY_NAMES.get(weekday, weekday), timezone=LOCAL_TZ,
        )  # fmt: skip
    if job.once_at:
        return DateTrigger(as_utc(job.once_at))
    return None


def due_times(trigger: CronTrigger | DateTrigger, after: datetime, now: datetime) -> list[datetime]:
    """Returns the planned times in UTC later than `after` and not later than `now`."""
    times = []
    while True:
        planned = as_utc(trigger.get_next_fire_time(None, after + timedelta(microseconds=1)))
        if planned is None or not after < planned <= now:
            return times
        times.append(planned)
        after = planned


def start_counting(db: Session, job_id: int, now: datetime | None = None) -> None:
    """Marks everything up to now as handled: for new jobs and for changed schedules."""
    now = now or datetime.now(UTC)
    db.merge(models.MailerJobRun(job_id=job_id, last_due=as_utc(now).replace(tzinfo=None)))
    try:
        db.commit()
    except IntegrityError:  # ein zweiter Prozess war schneller
        db.rollback()


def run_all_due() -> None:
    """Runs every job that is due, also those missed during an outage."""
    from app.core.database import SessionLocal

    with SessionLocal() as db:
        job_ids = [
            job_id for (job_id,) in db.query(models.MailerJob.id).order_by(models.MailerJob.id)
        ]
    for job_id in job_ids:
        run_due(job_id)


def run_due(job_id: int, now: datetime | None = None) -> None:
    """Runs the job if a planned time has passed that nobody handled yet.

    After an error nothing is recorded, the next call tries again.
    """
    from app.core.database import SessionLocal

    with SessionLocal() as db:
        try:
            _run_due(db, job_id, now or datetime.now(UTC))
        except Exception as e:
            db.rollback()
            logger.error(
                f"❌ Mailer-Job {job_id} nicht gelaufen, neuer Versuch folgt: {type(e).__name__}"
            )
            logger.debug(f"Details zu Job {job_id}: {e}", exc_info=True)


def _run_due(db: Session, job_id: int, now: datetime) -> None:
    job = db.get(models.MailerJob, job_id)
    if not job:
        return
    run = db.get(models.MailerJobRun, job_id)
    if run is None:  # Auftrag aus einer Version ohne diese Tabelle
        start_counting(db, job_id, now)
        return
    trigger = build_trigger(job)
    times = due_times(trigger, as_utc(run.last_due), now) if trigger else []
    if not times:
        return

    # Wer die Zeile ändert, hat den Lauf. Erst der commit am Ende des Laufs macht das endgültig.
    taken = (
        db.query(models.MailerJobRun)
        .filter(models.MailerJobRun.job_id == job_id, models.MailerJobRun.last_due == run.last_due)
        .update({"last_due": times[-1].replace(tzinfo=None)}, synchronize_session=False)
    )
    if not taken:
        db.rollback()
        return

    # Nachgeholt wird nur am selben Tag, ein Glückwunsch kommt nicht verspätet. Die Stunde fängt den Lauf
    # kurz vor Mitternacht auf.
    today = now.astimezone(LOCAL_TZ).date()
    current = [
        t for t in times if t.astimezone(LOCAL_TZ).date() == today or now - t < timedelta(hours=1)
    ]
    missed = sorted({t.astimezone(LOCAL_TZ).date() for t in times if t not in current})
    if missed:
        days = ", ".join(d.strftime("%d.%m.%Y") for d in missed[-10:])
        logger.warning(
            f"⚠️ Mailer-Job {job_id} ist an {len(missed)} Tagen nicht gelaufen, zuletzt {missed[-1]}"
        )
        db.add(models.MailerJobLog(
            job_id=job_id, logical_date=missed[-1], status="missed", mails_sent=0, errors_count=0,
            details=f"Gratulo war zur geplanten Zeit nicht bereit: {'… ' if len(missed) > 10 else ''}{days}",
        ))  # fmt: skip
    if current:
        due = current[-1]
        run_mailer_job(
            db, job_id, due.astimezone(LOCAL_TZ).date(), run_id=f"{job_id}:{due:%Y%m%d%H%M%S}"
        )
    db.commit()
