"""
===============================================================================
Project   : gratulo
Module    : app/services/scheduler.py
Created   : 2025-10-05
Author    : Florian
Purpose   : This module provides functionality for scheduling and executing jobs.

@docstyle: google
@language: english
@voice: imperative
===============================================================================
"""


import logging
from datetime import datetime
from typing import Optional

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.events import EVENT_JOB_EXECUTED, EVENT_JOB_ERROR

from app.services import mail_queue
from app.services.job_runs import build_trigger, run_all_due, run_due
from app.core import models

from app.core.constants import LOCAL_TZ, MAIL_QUEUE_INTERVAL_SECONDS

logger = logging.getLogger(__name__)

_scheduler: Optional[BackgroundScheduler] = None

def _get_scheduler() -> BackgroundScheduler:
    """
    Initializes and returns a global `BackgroundScheduler` instance.

    This function ensures that there is a single instance of a `BackgroundScheduler`
    shared globally. If the scheduler has not been initialized yet, it creates a new
    instance, sets up necessary listeners, and assigns it to the global variable.

    Returns:
        BackgroundScheduler: The single instance of the global background scheduler.
    """
    global _scheduler
    if _scheduler is None:
        _scheduler = BackgroundScheduler(
            timezone=LOCAL_TZ,
            # Verspätet ist besser als gar nicht; ob ein Lauf noch fällig ist, entscheidet run_due()
            job_defaults={"misfire_grace_time": None, "coalesce": True, "max_instances": 1},
        )
        _scheduler.add_listener(_on_job_event, EVENT_JOB_EXECUTED | EVENT_JOB_ERROR)
    return _scheduler

def _on_job_event(event) -> None:
    """
    Handles job events during the scheduler's runtime.

    This function is used as a callback for job events, logging the outcome of each
    job based on whether it completed successfully or encountered an exception.

    Args:
        event: The event object containing details about the job execution, such
            as job ID and exception details.
    """
    if event.exception:
        logger.error(f"❌ [Scheduler] Job {event.job_id} fehlgeschlagen: {type(event.exception).__name__}")
        logger.debug(f"[Scheduler] Exception Details: {str(event.exception)}")
        if hasattr(event, 'traceback') and event.traceback:
            logger.debug(f"[Scheduler] Traceback:\n{event.traceback}")
    else:
        logger.debug(f"✅ [Scheduler] Job {event.job_id} beendet")

def start_scheduler() -> None:
    """
    Starts the task scheduler.
    """
    sched = _get_scheduler()
    if not sched.running:
        mail_queue.start()
        sched.start()
        logger.info("✅ [Scheduler] gestartet")

        # 📨 Mail-Queue-Worker hinzufügen
        try:
            sched.add_job(
                mail_queue.process_mail_queue,
                "interval",
                seconds=MAIL_QUEUE_INTERVAL_SECONDS,
                id="mail_queue_worker",
                replace_existing=True,
            )
            # Holt Läufe nach, die während eines Ausfalls fällig waren
            sched.add_job(
                run_all_due,
                "interval",
                seconds=MAIL_QUEUE_INTERVAL_SECONDS,
                id="missed_runs",
                replace_existing=True,
                next_run_time=datetime.now(LOCAL_TZ),
            )
            logger.info(f"✅ [Scheduler] Mail-Queue-Worker aktiviert (alle {MAIL_QUEUE_INTERVAL_SECONDS}s)")
        except Exception as e:
            logger.error(f"❌ [Scheduler] Fehler beim Starten des Mail-Queue-Workers: {type(e).__name__}")
            logger.debug(f"[Scheduler] Exception Details: {str(e)}", exc_info=True)

def stop_scheduler() -> None:
    """
    Stops the scheduler. Waits for the mail that is being sent, the rest stays in the queue.
    """
    global _scheduler
    if _scheduler and _scheduler.running:
        mail_queue.stop()
        _scheduler.shutdown(wait=True)
        logger.info("[Scheduler] gestoppt")
    _scheduler = None

def _job_id(job_id: int) -> str:
    """
    Constructs a string identifier for a job using the provided job ID.

    Args:
        job_id (int): The ID of the job.

    Returns:
        str: The constructed job identifier string in the format "job_{job_id}".
    """
    return f"job_{job_id}"

def unschedule(job_id: int) -> None:
    """
    Unschedules a job that matches the given job ID.

    This function removes a job from the scheduler if it exists. The job is identified
    based on the provided job ID. After removal, a log entry is created to confirm
    the job has been removed.

    Args:
        job_id (int): The ID of the job to be removed from the scheduler.

    Returns:
        None
    """
    sched = _get_scheduler()
    job = sched.get_job(_job_id(job_id))
    if job:
        sched.remove_job(job.id)
        logger.debug(f"[Scheduler] Job {job_id} entfernt")

def register_job(job: models.MailerJob) -> None:
    """
    Registers a job in the scheduler using specified job attributes. This function handles jobs
    with either a cron schedule or a specific one-time execution schedule. If a cron string or
    execution date is invalid, the job will not be scheduled.

    Args:
        job: The MailerJob instance representing the job to be scheduled.
            It must include an ID and definitions for its execution schedule
            (either as a cron string or a specific execution time).

    Raises:
        ValueError: Raised internally if the provided cron string is invalid or malformed.
    """
    sched = _get_scheduler()
    # Zuerst ggf. vorhandene Definition entfernen
    unschedule(job.id)

    try:
        trigger = build_trigger(job)
    except ValueError as e:
        logger.error(f"❌ [Scheduler] Ungültiger Zeitplan für Job {job.id} ({job.name}): '{job.cron}'")
        logger.debug(f"[Scheduler] Exception Details: {str(e)}", exc_info=True)
        return
    if trigger is None:
        logger.debug(f"[Scheduler] Job {job.id} ({job.name}) hat keinen Zeitplan - nicht geplant")
        return
    if job.once_at and not job.cron and trigger.run_date <= datetime.now(LOCAL_TZ):
        logger.warning(f"⚠️ [Scheduler] Job {job.id} ({job.name}) liegt in Vergangenheit - nicht geplant")
        return

    sched.add_job(run_due, trigger=trigger, id=_job_id(job.id), name=job.name, replace_existing=True, args=[job.id])
    logger.info(f"✅ [Scheduler] Job {job.id} ({job.name}) registriert ({job.cron or trigger.run_date})")

def resync_all_jobs(jobs: list[models.MailerJob]) -> None:
    """
    Resynchronizes all mailer jobs by registering each given job through the job registration
    process. This ensures all specified mailer jobs are synchronized and ready for dispatch.

    Args:
        jobs (list[models.MailerJob]): A list of MailerJob instances to be resynchronized.

    Returns:
        None
    """
    for j in jobs:
        register_job(j)

def get_scheduler() -> BackgroundScheduler:
    """
    Returns the active global BackgroundScheduler instance, initializing it if necessary.
    """
    return _get_scheduler()
