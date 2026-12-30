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
    returns how many rows were settled.

    FIX12-PERF: id/stamp-only reads and chunked bulk conditional
    updates (was a full-row load of every pending/running row —
    media result/input JSON included — plus one UPDATE per row).
    The conditional status guard is unchanged, so a job that
    finished meanwhile still wins.
    """
    from .crawl_models import CrawlJob
    from .models import AutomationRun, DataAnalysisRun, MediaJob

    now = datetime.now(UTC).replace(tzinfo=None)
    settled = 0

    async def _settle(model, status_where, stamp_cols, values) -> int:
        rows = (await db.execute(
            select(model.id, *stamp_cols).where(status_where))).all()
        stale_ids = [
            row.id for row in rows
            if _is_stale(next(
                (getattr(row, col.key) for col in stamp_cols
                 if getattr(row, col.key) is not None), None), now)]
        count = 0
        for offset in range(0, len(stale_ids), 500):
            result = await db.execute(
                update(model)
                .where(model.id.in_(stale_ids[offset:offset + 500]),
                       status_where)
                .values(**values)
                .execution_options(synchronize_session=False))
            count += result.rowcount or 0
        return count

    settled += await _settle(
        MediaJob, MediaJob.status.in_(("pending", "running")),
        (MediaJob.updated_at, MediaJob.created_at),
        {"status": "failed",
         "error": ("This job was interrupted (Sangam stopped while "
                   "it was running), so it did not finish. "
                   "Use Retry to run it again."),
         "updated_at": datetime.now(UTC)})
    settled += await _settle(
        CrawlJob, CrawlJob.status == "running",
        (CrawlJob.created_at,),
        {"status": "failed",
         "error": ("This crawl was interrupted (Sangam stopped "
                   "while it was running), so it did not finish. "
                   "Pages already saved are kept; start the crawl "
                   "again to continue.")})
    settled += await _settle(
        AutomationRun, AutomationRun.status == "running",
        (AutomationRun.created_at,),
        {"status": "interrupted",
         "detail": ("Run was interrupted (Sangam stopped while it "
                    "was running), so it did not finish.")})
    # FIX11-PERF: data-analysis runs had no recovery at all — a
    # crash mid-run left the row ``running`` forever and the
    # workspace polled it every second, forever. Same stale window
    # and conditional settle as the other kinds; rerun is one click.
    settled += await _settle(
        DataAnalysisRun, DataAnalysisRun.status == "running",
        (DataAnalysisRun.updated_at, DataAnalysisRun.created_at),
        {"status": "failed",
         "error": ("This analysis was interrupted (Sangam stopped "
                   "while it was running), so it did not finish. "
                   "Use Rerun to run it again."),
         "updated_at": datetime.now(UTC)})

    if settled:
        await db.commit()
    return settled
