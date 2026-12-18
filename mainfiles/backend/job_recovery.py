"""job_recovery.py — crash-stuck background rows (FIX7-REL).

Workflow/agent/crew/durable-task/backup runs already reconcile on
startup; media jobs, crawl jobs and automation runs did not. A crash
(or Sangam being closed) mid-job left those rows ``running`` forever:
media/crawl cancel only sets an in-process flag a dead worker never
consumes, media retry refuses a ``running`` job, and automation
history kept claiming a run was still going. The user had no way to
clear any of them.

``reconcile_stale_jobs`` settles only rows that cannot still be
alive: untouched for longer than the stale window (generous, like
the FIX6 backup window — a second Sangam process sharing the
database must not falsely fail the first process's live job, and a
slow engine on a weak disk legitimately takes a while), or stamped
implausibly far in the future (corrupt/clock-skewed stamp that
would otherwise never age, the FIX6 lease lesson). Fresh rows,
checkpoint-paused media jobs (``awaiting_approval`` — waiting on
the user, not a worker) and terminal rows are never touched. Each
row settles by conditional update, so a job that finished meanwhile
wins. Plain words say what happened and how to run it again.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, update

#: Hours without a touch before a pending/running row is treated as
#: crash-orphaned. Matches the FIX6 backup stale window.
STALE_JOB_HOURS = 6


def _is_stale(stamp: datetime | None, now: datetime) -> bool:
    if stamp is None:
        return True  # corrupt/missing stamp can never age out
    if stamp.tzinfo is not None:
        stamp = stamp.astimezone(UTC).replace(tzinfo=None)
    window = timedelta(hours=STALE_JOB_HOURS)
    return stamp < now - window or stamp > now + window


async def reconcile_stale_jobs(db: Any) -> int:
    """Settle crash-orphaned media/crawl/automation rows. Commits;
    returns how many rows were settled."""
    from .crawl_models import CrawlJob
    from .models import AutomationRun, DataAnalysisRun, MediaJob

    now = datetime.now(UTC).replace(tzinfo=None)
    settled = 0

    media_rows = list((await db.execute(
        select(MediaJob).where(
            MediaJob.status.in_(("pending", "running"))))).scalars().all())
    for row in media_rows:
        if not _is_stale(row.updated_at or row.created_at, now):
            continue
        result = await db.execute(
            update(MediaJob)
            .where(MediaJob.id == row.id,
                   MediaJob.status.in_(("pending", "running")))
            .values(
                status="failed",
                error=("This job was interrupted (Sangam stopped while "
                       "it was running), so it did not finish. "
                       "Use Retry to run it again."),
                updated_at=datetime.now(UTC))
            .execution_options(synchronize_session=False))
        settled += 1 if result.rowcount == 1 else 0

    crawl_rows = list((await db.execute(
        select(CrawlJob).where(CrawlJob.status == "running")
    )).scalars().all())
    for row in crawl_rows:
        if not _is_stale(row.created_at, now):
            continue
        result = await db.execute(
            update(CrawlJob)
            .where(CrawlJob.id == row.id, CrawlJob.status == "running")
            .values(
                status="failed",
                error=("This crawl was interrupted (Sangam stopped "
                       "while it was running), so it did not finish. "
                       "Pages already saved are kept; start the crawl "
                       "again to continue."))
            .execution_options(synchronize_session=False))
        settled += 1 if result.rowcount == 1 else 0

    run_rows = list((await db.execute(
        select(AutomationRun).where(AutomationRun.status == "running")
    )).scalars().all())
    for row in run_rows:
        if not _is_stale(row.created_at, now):
            continue
        result = await db.execute(
            update(AutomationRun)
            .where(AutomationRun.id == row.id,
                   AutomationRun.status == "running")
            .values(
                status="interrupted",
                detail=("Run was interrupted (Sangam stopped while it "
                        "was running), so it did not finish."))
            .execution_options(synchronize_session=False))
        settled += 1 if result.rowcount == 1 else 0

    # FIX11-PERF: data-analysis runs had no recovery at all — a
    # crash mid-run left the row ``running`` forever and the
    # workspace polled it every second, forever. Same stale window
    # and conditional settle as the other kinds; rerun is one click.
    analysis_rows = list((await db.execute(
        select(DataAnalysisRun).where(
            DataAnalysisRun.status == "running"))).scalars().all())
    for row in analysis_rows:
        if not _is_stale(row.updated_at or row.created_at, now):
            continue
        result = await db.execute(
            update(DataAnalysisRun)
            .where(DataAnalysisRun.id == row.id,
                   DataAnalysisRun.status == "running")
            .values(
                status="failed",
                error=("This analysis was interrupted (Sangam stopped "
                       "while it was running), so it did not finish. "
                       "Use Rerun to run it again."),
                updated_at=datetime.now(UTC))
            .execution_options(synchronize_session=False))
        settled += 1 if result.rowcount == 1 else 0

    if settled:
        await db.commit()
    return settled
