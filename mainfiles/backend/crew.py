"""crew.py — Phase 3 P3-16: crew mode (coordinator + workers in isolated git worktrees).

Idea-level adaptation of stablyai/orca (MIT, ADAPT P1, credit A47):
"Hand a big task to one agent. It splits the work, starts worker agents
in their own workspaces, and brings their results back to you" + Parallel
Worktrees ("split tasks into isolated environments, so multiple agents can
work side by side without interfering"). Rebuilt Sangam's way: the
coordinator is a run, each worker is a real agent-loop run bound to its
own git worktree of the target repo, and the merge is a coordinator
synthesis over per-worker attributed results. Line-anchored review notes
on a worker's diff (Orca's "Review AI Output") feed back into the agent
loop via a follow-up worker run in the same worktree. No code copied, no
names/branding in Sangam.

Workers spawn SEQUENTIALLY in sub-task order, not concurrently: the
budget gate (D-P316-6) must see exactly what earlier workers spent
before deciding whether the next one may start. Concurrent fan-out would
let the crew overshoot its budget by up to (MAX_WORKERS - 1) workers'
spend, and would make "budget exhaustion stops further workers"
timing-dependent instead of deterministic. Parallel fan-out is a
follow-up once spend is tracked per token-stream; the worktree isolation
itself does not depend on spawn order.

What this module does NOT do (recorded, not silently built): remote-server
pairing, phone steering, desktop-app driving, dictation, multi-account
switching, nested crews (workers are leaf loops, MAX_DEPTH = 1),
background/queued execution (the run is synchronous in the request, like
teams/run), posting the merge into a chat (the coordinator run's steps ARE
the coordinator chat transcript).

Isolation, stated honestly (D-P316-2): git-worktree isolation only —
separate checkouts on separate branches under ``<workspace>/worktrees/``.
The agent loop's file/shell tools are hard-contained to the workspace
root, so a worktree inside the root is reachable by a worker's
``write_file`` with a worktree-relative path, and that write lands in
exactly one checkout. Workers share the OS user, the workspace root, and
the process: this is NOT container/VM isolation, and a worker that
ignores its brief and writes another workspace-relative path is not
blocked by the tool layer. The shell guard + approval policy + per-worker
caps bound that, and the merge only ever takes each worker's OWN worktree
diff, so stray writes elsewhere never leak into the merged result.

Persistence (D-P316-3): one new table, ``crew_runs``, defined here on the
shared Base metadata (the P3-3 precedent — fresh DBs get it from
``init_db``'s ``create_all``). Workers ride as JSON in ``workers_json``
(they are never queried independently). NO Alembic revision is created in
this batch: the coordinator owns the migration chain, and must add the
revision (P3-3's ``d62db729d582`` is the pattern) or existing databases
will not have the table.
"""
from __future__ import annotations

import asyncio
import difflib
import json
import logging
import re
import subprocess
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import case, func, select, update

from .code_agent import run_code_agent
from .database import AsyncSessionLocal
from .jsonutil import dumps_bounded_list
from .llm import stream_completion
from .models import AgentRun
from .run_history import (
    RunOutcome,
    append_step,
    begin_run,
    close_run,
    step_to_dict,
)
from .tools.builtin import _get_workspace_root
from .worktrees import WorktreeError, create_worktree, remove_worktree
from .python_child import no_window_kwargs

logger = logging.getLogger("sangam.crew")

# ---------------------------------------------------------------------------
# Caps (D-P316-5)
# ---------------------------------------------------------------------------

MAX_WORKERS = 5
MAX_DEPTH = 1  # workers are leaf loops, never coordinators (no nested crews)
DEFAULT_MAX_ITERATIONS = 8  # run_agent default, per worker
WORKTREE_PARENT_NAME = "worktrees"

# Diff capture caps: the recorded diff is a review aid, not a backup.
_DIFF_CHARS_CAP = 20000
_DIFF_FILES_CAP = 50
_STATUS_LINES_CAP = 100

_SUBTASK_RE = re.compile(r"^\s*\d+[.)]\s+(.+?)\s*$")

_CREW_STATUSES = ("running", "done", "error", "cancelled", "interrupted",
                  "cancelling")
_WORKER_STATUSES = ("pending", "running", "done", "error", "skipped",
                    "cancelled")


class CrewError(RuntimeError):
    """A crew operation failed in a way the caller can act on."""


# ---------------------------------------------------------------------------
# Table (D-P316-3)
# ---------------------------------------------------------------------------

# P41-PERF: CrewRun lives in backend.crew_models (light table
# module); re-exported here so importers are unchanged.
from .crew_models import CrewRun  # noqa: F401,E402


# ---------------------------------------------------------------------------
# Small helpers: git, crew-row CRUD
# ---------------------------------------------------------------------------

def _git(repo: str | Path, args: list[str], timeout: float = 60.0) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["git", "-C", str(repo)] + args,
                              capture_output=True, text=True, timeout=timeout,
                              check=False, **no_window_kwargs())
    except (subprocess.TimeoutExpired, OSError) as exc:
        raise CrewError(f"git {' '.join(args)} failed: {exc}") from exc


async def _load_crew(crew_id: str) -> CrewRun | None:
    async with AsyncSessionLocal() as db:
        return await db.get(CrewRun, crew_id)


async def load_crew_for_user(crew_id: str, user_id: str) -> CrewRun | None:
    """The crew row when it belongs to this user, else None (404s)."""
    row = await _load_crew(crew_id)
    if row is None or row.user_id != user_id:
        return None
    return row


_WORKER_TERMINAL = ("done", "error", "skipped", "cancelled", "interrupted")


def _union_entries(current: Any, incoming: Any) -> list:
    """Append-only list union (review notes / reruns / previous
    results), deduped by canonical JSON, order preserved."""
    out: list = []
    seen: set[str] = set()
    for entry in [*(current if isinstance(current, list) else []),
                  *(incoming if isinstance(incoming, list) else [])]:
        key = json.dumps(entry, sort_keys=True, default=str)
        if key not in seen:
            seen.add(key)
            out.append(entry)
    return out


def _merge_workers(current: list[dict], incoming: list[dict]) -> list[dict]:
    """P41-STRESS merge rule for concurrent worker-list writers.

    Two writers race on ``workers_json``: the executor (progress:
    status/result/tokens/diff) and review notes (append-only
    notes/rerun markers). Last-writer-wins lost whichever landed
    first. The merge, per worker id: append-only lists union;
    a terminal status never regresses to pending/running (the
    executor's result/error/tokens/diff ride with it); tokens and
    cost take the max; every other field takes the incoming
    writer's value. Workers only in ``current`` are kept.
    """
    current_by_id = {w.get("id"): w for w in current if isinstance(w, dict)}
    merged: list[dict] = []
    seen_ids: set = set()
    for inc in incoming:
        if not isinstance(inc, dict):
            continue
        cur = current_by_id.get(inc.get("id")) or {}
        seen_ids.add(inc.get("id"))
        worker = {**cur, **inc}
        for field in ("review_notes", "previous_results"):
            if field in cur or field in inc:
                worker[field] = _union_entries(cur.get(field), inc.get(field))
        if "review_reruns" in cur or "review_reruns" in inc:
            # Markers are updated in place (reran False -> True with
            # tokens): identity is claim_id and the incoming (later)
            # state wins, or a replay reads the stale first marker
            # and reports reran=False (Phase 41 seam).
            by_claim: dict = {}
            order: list = []
            for entry in [*(cur.get("review_reruns") or []),
                          *(inc.get("review_reruns") or [])]:
                key = entry.get("claim_id") if isinstance(entry, dict) \
                    else None
                if key is None:
                    key = ("entry", len(order))
                if key not in by_claim:
                    order.append(key)
                by_claim[key] = entry
            worker["review_reruns"] = [by_claim[k] for k in order]
        if cur.get("status") in _WORKER_TERMINAL \
                and inc.get("status") not in _WORKER_TERMINAL:
            for field in ("status", "result", "error", "diff", "run_id"):
                if field in cur:
                    worker[field] = cur[field]
        # Tokens/cost take the max within one run; a rerun (new
        # run_id) legitimately resets them to the new run's spend.
        if cur.get("run_id") == inc.get("run_id"):
            for field in ("tokens", "cost_usd"):
                try:
                    worker[field] = max(float(cur.get(field) or 0),
                                        float(inc.get(field) or 0))
                except (TypeError, ValueError):
                    pass
                if field == "tokens":
                    worker[field] = int(worker[field])
        merged.append(worker)
    for cur in current:
        if isinstance(cur, dict) and cur.get("id") not in seen_ids:
            merged.append(cur)
    return merged


# P44-AUTO-AGENT: one save_workers critical section per crew
# (refcounted so the table cannot grow without bound).
_SAVE_WORKERS_LOCKS: dict[str, list] = {}


class _CrossLoopLock:
    """Threading lock acquired off-loop (see single_call_once
    CrossLoopLock; duplicated here so crew stays free of the
    FastAPI-importing helper module)."""

    def __init__(self):
        self._lock = threading.Lock()

    async def __aenter__(self):
        await asyncio.to_thread(self._lock.acquire)
        return self

    async def __aexit__(self, *exc):
        self._lock.release()
        return False


def _save_workers_lock(crew_id: str) -> _CrossLoopLock:
    entry = _SAVE_WORKERS_LOCKS.get(crew_id)
    if entry is None:
        entry = [_CrossLoopLock(), 0]
        _SAVE_WORKERS_LOCKS[crew_id] = entry
    entry[1] += 1
    return entry[0]


def _release_save_workers_lock(crew_id: str) -> None:
    entry = _SAVE_WORKERS_LOCKS.get(crew_id)
    if entry is not None:
        entry[1] -= 1
        if entry[1] <= 0:
            _SAVE_WORKERS_LOCKS.pop(crew_id, None)


async def save_workers(crew_id: str, workers: list[dict]) -> None:
    """Persist a mutated worker list (review notes, rerun bookkeeping,
    executor progress) without losing a concurrent writer.

    P41-STRESS: read-merge-write with a conditional UPDATE on the
    exact ``workers_json`` read; a loser re-reads and re-merges.
    P44-AUTO-AGENT: the named last-writer-wins leftover was the
    fallback after the CAS retries — a plain write of a stale
    merge that clobbered writers who landed meanwhile (reproduced
    with 12 concurrent writers losing a note). In-process writers
    now serialise per crew (single-process desktop shape), the CAS
    still guards a second process, and if the CAS still keeps
    losing there is NO plain overwrite: the merge is dropped with
    a warning rather than clobbering newer state. Best-effort,
    like every crew recording write.
    """
    lock = _save_workers_lock(crew_id)
    try:
        async with lock:
            for _attempt in range(8):
                async with AsyncSessionLocal() as db:
                    row = await db.get(CrewRun, crew_id)
                    if row is None:
                        return
                    read_json = row.workers_json
                    merged = _merge_workers(row.workers(), workers)
                    result = await db.execute(
                        update(CrewRun)
                        .where(CrewRun.id == crew_id,
                               CrewRun.workers_json == read_json)
                        .values(workers_json=json.dumps(merged),
                                updated_at=datetime.now(UTC))
                        .execution_options(synchronize_session=False))
                    await db.commit()
                    if result.rowcount == 1:
                        return
            logger.warning(
                "crew %s workers merge kept losing races; dropping "
                "this merge instead of overwriting newer state",
                crew_id)
    except Exception:  # noqa: BLE001 — recording never breaks the run
        logger.warning("could not update crew %s", crew_id, exc_info=True)
    finally:
        _release_save_workers_lock(crew_id)


async def _save_crew_fields(crew_id: str, **fields: Any) -> None:
    """Update crew row fields in a short-lived session (best-effort)."""
    try:
        async with AsyncSessionLocal() as db:
            row = await db.get(CrewRun, crew_id)
            if row is None:
                return
            for key, value in fields.items():
                setattr(row, key, value)
            await db.commit()
    except Exception:  # noqa: BLE001 — recording never breaks the run
        logger.warning("could not update crew %s", crew_id, exc_info=True)


# P43-STRESS: rerun claims, one per (crew, worker). Two reruns of the
# same worker share one worktree — concurrent runners would edit the
# same checkout and each overwrite the other's result/tokens. The
# claim is in-process (single-owner local app; the hunt/podcast
# precedent) and always released, even on failure.
_RERUN_CLAIMS: set[tuple[str, str]] = set()


async def _add_crew_spend(crew_id: str, *, tokens_delta: int,
                          cost_delta: float, synthesis: str,
                          synthesis_source: str) -> None:
    """P43-STRESS: add a rerun's spend atomically (best-effort).

    The rerun used to write ``stale_row.tokens + worker.tokens`` from
    a row loaded before the (long) worker run — a concurrent rerun of
    another worker, or any spend landing meanwhile, was silently
    lost. The UPDATE now increments whatever is stored at write
    time, so concurrent increments compose exactly. Synthesis is
    still last-writer-wins (each rerun regenerates it over its own
    worker snapshot; recorded leftover).
    """
    try:
        async with AsyncSessionLocal() as db:
            await db.execute(
                update(CrewRun)
                .where(CrewRun.id == crew_id)
                .values(
                    tokens=func.coalesce(CrewRun.tokens, 0) + tokens_delta,
                    cost_usd=func.coalesce(CrewRun.cost_usd, 0.0) + cost_delta,
                    synthesis=synthesis,
                    synthesis_source=synthesis_source,
                    updated_at=datetime.now(UTC))
                .execution_options(synchronize_session=False))
            await db.commit()
    except Exception:  # noqa: BLE001 — recording never breaks the run
        logger.warning("could not add crew %s spend", crew_id, exc_info=True)


async def cancel_crew(db: Any, crew_id: str,
                      user_id: str) -> tuple[bool, str | None]:
    """P38-STRESS: request cancellation as one conditional UPDATE.

    The route used to mutate the detached row ``load_crew_for_user``
    returned (its own session, already closed) and commit the
    *request* session — the ``cancelling`` write never reached the
    database, so a cancel that answered ok was silently lost and
    the crew ran to ``done``. Now exactly one racer wins:
    ``running -> cancelling`` only while still running; a crew that
    finished first answers (False, its terminal status), a missing
    or foreign crew (False, None).
    """
    result = await db.execute(
        update(CrewRun)
        .where(CrewRun.id == crew_id, CrewRun.user_id == user_id,
               CrewRun.status == "running")
        .values(status="cancelling", updated_at=datetime.now(UTC))
        .execution_options(synchronize_session=False))
    await db.commit()
    if result.rowcount == 1:
        return True, "cancelling"
    row = await db.scalar(select(CrewRun.status).where(
        CrewRun.id == crew_id, CrewRun.user_id == user_id))
    return False, row


async def _finalize_crew_fields(crew_id: str, **fields: Any) -> bool:
    """P38-STRESS: terminal crew write, conditional on non-terminal.

    The finalize used to read the cancel flag, then unconditionally
    write ``done`` — a cancel landing between the read and the
    write was clobbered back to ``done``. The UPDATE now matches
    only ``running``/``cancelling`` rows and a ``cancelling`` row
    finalizes as ``cancelled`` whatever the executor concluded;
    an already-terminal row is never overwritten. Best-effort.
    """
    status = fields.pop("status")
    try:
        async with AsyncSessionLocal() as db:
            result = await db.execute(
                update(CrewRun)
                .where(CrewRun.id == crew_id,
                       CrewRun.status.in_(("running", "cancelling")))
                .values(
                    status=case(
                        (CrewRun.status == "cancelling",
                         "cancelled" if status == "done" else status),
                        else_=status),
                    updated_at=datetime.now(UTC), **fields)
                .execution_options(synchronize_session=False))
            await db.commit()
            return result.rowcount == 1
    except Exception:  # noqa: BLE001 — recording never breaks the run
        logger.warning("could not finalize crew %s", crew_id, exc_info=True)
        return False


async def _crew_cancel_requested(crew_id: str) -> bool:
    row = await _load_crew(crew_id)
    return row is not None and row.status in ("cancelling", "cancelled")


async def reconcile_interrupted_crews() -> int:
    """Startup reconciliation (P3-3 pattern): crews left ``running``
    when the process died can never still be executing.

    Marks them ``interrupted`` and their live worktrees ``orphaned``
    (paths kept on the record). Nothing is auto-deleted at boot: an
    orphaned worktree is removed by hand via the existing
    ``POST /teams/worktrees/remove`` route. Best-effort, never raises.
    """
    try:
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(
                select(CrewRun).where(CrewRun.status == "running")
            )).scalars().all()
            reconciled = 0
            for row in rows:
                workers = row.workers()
                for worker in workers:
                    wt = worker.get("worktree") or {}
                    if wt.get("path") and worker.get("status") in (
                            "pending", "running"):
                        worker["status"] = "interrupted"
                        wt["orphaned"] = True
                # P38-STRESS: conditional per row — a cancel/finalize
                # that landed after the read is never clobbered, and
                # only wins are counted.
                result = await db.execute(
                    update(CrewRun)
                    .where(CrewRun.id == row.id,
                           CrewRun.status == "running",
                           CrewRun.workers_json == row.workers_json)
                    .values(
                        status="interrupted",
                        error=("Crew was interrupted by an application "
                               "restart; review its checkpointed workers or "
                               "start a fresh crew run."),
                        workers_json=json.dumps(workers),
                        updated_at=datetime.now(UTC))
                    .execution_options(synchronize_session=False))
                reconciled += result.rowcount
            await db.commit()
            return reconciled
    except Exception:  # noqa: BLE001 — reconciliation never breaks startup
        logger.warning("could not reconcile interrupted crews", exc_info=True)
        return 0


# ---------------------------------------------------------------------------
# Decomposition (D-P316-7)
# ---------------------------------------------------------------------------

def parse_subtasks(text: str) -> list[str]:
    """Strict numbered-line parser: ``1. Do X`` / ``2) Do Y`` only.

    Anything else is ignored — in particular the decomposition prompt
    itself contains NO example numbered lines, so a provider that echoes
    the prompt (the mock) parses to zero instead of fake sub-tasks.
    """
    seen: set[str] = set()
    out: list[str] = []
    for line in (text or "").splitlines():
        match = _SUBTASK_RE.match(line)
        if not match:
            continue
        item = match.group(1).strip()
        if item and item not in seen:
            seen.add(item)
            out.append(item)
        if len(out) >= MAX_WORKERS:
            break
    return out


_DECOMPOSE_SYSTEM = (
    "You are the coordinator of a crew of worker agents. Split the user's "
    "task into sub-tasks that can be done in parallel by different workers, "
    "each in its own git worktree. Reply with NOTHING but one numbered "
    "sub-task per line, at most {max_workers} lines. No introduction, no "
    "explanation, no bullet points, no extra text."
)


async def _complete_once(model_id: str, messages: list[dict], db: Any,
                         user_id: str | None = None) -> str:
    """Collect a streamed completion into a single string (teams pattern)."""
    parts: list[str] = []
    async for chunk in stream_completion(
        model_id, messages, db, temperature=0.3, max_tokens=1000,
        user_id=user_id,
    ):
        text = chunk if isinstance(chunk, str) else getattr(chunk, "text", None)
        if text:
            parts.append(text)
    return "".join(parts).strip()


async def decompose_task(task: str, model_id: str, db: Any,
                         user_id: str | None = None,
                         completer: Any = None) -> dict[str, Any]:
    """Ask the model to split a task; parse strictly, never invent.

    Returns ``{"subtasks", "raw", "source"}`` where source is ``"llm"``
    (at least one numbered line parsed) or ``"fallback"`` (zero parsed —
    the caller runs a single worker on the whole task and records that).
    """
    complete = completer or _complete_once
    raw = await complete(
        model_id,
        [{"role": "system",
          "content": _DECOMPOSE_SYSTEM.format(max_workers=MAX_WORKERS)},
         {"role": "user", "content": task}],
        db, user_id=user_id)
    subtasks = parse_subtasks(raw or "")
    return {"subtasks": subtasks, "raw": raw or "",
            "source": "llm" if subtasks else "fallback"}


# ---------------------------------------------------------------------------
# Worker diff (status + unified diff, untracked files included)
# ---------------------------------------------------------------------------

def _git_diff_capped(wt: Path, cap_chars: int) -> tuple[str, bool]:
    """``git diff HEAD`` stdout, reading at most cap+1 chars.

    Returns (text, capped). A diff that fits is returned whole and
    byte-identical to the uncaptured read; a larger one is cut at
    cap+1 (enough for the caller's truncation slice and flag) and
    the git process is stopped instead of streaming megabytes
    into memory only to be discarded.
    """
    try:
        # FIX14-BACKEND: secret-like files never render in a diff
        # (code_workspace precedent) — a worker touching .env must
        # not leak its contents into the crew record / model view.
        from .code_workspace import SECRET_PATHSPEC_EXCLUDES

        proc = subprocess.Popen(
            ["git", "-C", str(wt), "diff", "HEAD", "--", ".",
             *SECRET_PATHSPEC_EXCLUDES],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, **no_window_kwargs())
    except OSError:
        return "", False
    try:
        text = proc.stdout.read(cap_chars + 1) if proc.stdout else ""
        capped = len(text) > cap_chars
        if capped:
            proc.kill()
        proc.wait(timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        proc.kill()
        return "", False
    if proc.returncode not in (0, -9) and not capped:
        return "", False
    return text, capped


def worker_diff(repo: str | Path, worktree_path: str | Path,
                cap_chars: int = _DIFF_CHARS_CAP) -> dict[str, Any]:
    """The worker's change set: file list + unified diff vs HEAD.

    Tracked modifications come from ``git diff HEAD``; untracked files
    are rendered as proper unified diffs (``+++ b/<file>`` +
    ``@@ -0,0 +1,N @@``) so the review-note validator
    (``worktrees.annotate_diff``) can anchor notes on them. Capped:
    a worker that dumps megabytes does not blow up the crew record.
    """
    wt = Path(worktree_path)
    status_proc = _git(wt, ["status", "--porcelain=v1"])
    if status_proc.returncode != 0:
        raise CrewError(
            f"git status failed in worktree: {status_proc.stderr.strip()[:300]}")
    status_lines = [ln for ln in status_proc.stdout.splitlines() if ln.strip()]
    files: list[str] = []
    untracked: list[str] = []
    for line in status_lines[:_STATUS_LINES_CAP]:
        # Porcelain v1: XY + space + path (rename: "R  old -> new").
        path = line[3:].strip()
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        files.append(path)
        if line[:2].strip() == "??":
            untracked.append(path)
    # P28-PERF: capture is capped at the budget the record keeps.
    # Before, `git diff` stdout and every untracked file were read
    # whole and only then truncated to cap_chars, so a worker that
    # dumped a huge generated file made this read it all into
    # memory on every diff view. Output within the cap is
    # byte-identical; past it, `truncated` says so honestly.
    diff_text, diff_capped = _git_diff_capped(wt, cap_chars)
    truncated = diff_capped
    from .code_workspace import is_secret_name

    for rel in untracked:
        if len(diff_text) > cap_chars:
            truncated = True
            break
        # FIX14-BACKEND: never render secret-like untracked files,
        # and never follow a symlink out of the worktree (an
        # untracked link to ~/.ssh/id_rsa rendered its target).
        if is_secret_name(Path(rel).name):
            continue
        target = wt / rel
        if target.is_symlink() or not target.is_file():
            continue
        try:
            target.resolve().relative_to(wt.resolve())
        except (OSError, ValueError):
            continue
        budget = cap_chars - len(diff_text) + 1
        try:
            with target.open("rb") as handle:
                raw = handle.read(budget + 1)
        except OSError:
            continue
        if len(raw) > budget:
            truncated = True
            raw = raw[:budget]
        content = raw.decode("utf-8", errors="replace")
        lines = content.splitlines()
        hunks = "".join(difflib.unified_diff(
            [], lines, fromfile="/dev/null", tofile=f"b/{rel}",
            lineterm="\n"))
        if hunks:
            diff_text += hunks if hunks.endswith("\n") else hunks + "\n"
    truncated = (truncated
                 or len(status_lines) > _STATUS_LINES_CAP
                 or len(files) > _DIFF_FILES_CAP
                 or len(diff_text) > cap_chars)
    return {"files": files[:_DIFF_FILES_CAP],
            "diff": diff_text[:cap_chars],
            "truncated": truncated}


def _diff_stat(diff: dict[str, Any]) -> str:
    files = diff.get("files") or []
    if not files:
        return "no file changes"
    shown = ", ".join(files[:5])
    extra = f" (+{len(files) - 5} more)" if len(files) > 5 else ""
    return f"{len(files)} file(s) changed: {shown}{extra}"


# ---------------------------------------------------------------------------
# Worker execution (D-P316-1)
# ---------------------------------------------------------------------------

def _worktree_brief(subtask: str, worktree_rel: str, branch: str) -> str:
    """The worker's task + its worktree brief.

    The brief names the worktree's workspace-relative path so the
    loop's workspace-contained tools can genuinely reach it, and tells
    the worker to record its deliverable there. Under the mock provider
    the deterministic verb heuristic carries the ``write file`` line
    out with default content; under a real provider the model writes
    its own words — either way the write lands in the worker's own
    checkout, which is what the isolation test proves.
    """
    return (
        f"{subtask}\n\n"
        f"Your worktree is {worktree_rel} (branch {branch}). Do all file "
        f"work inside it — never outside it. Write file "
        f"{worktree_rel}/result.md there to record your deliverable."
    )


async def _default_worker_runner(*, subtask: str, worktree_path: str,  # noqa: PLR0913 — one worker invocation, all inputs named
                                 worktree_rel: str, branch: str,
                                 model_id: str, db: Any,
                                 user_id: str | None, run_id: str | None,
                                 max_tokens: int,
                                 max_iterations: int = DEFAULT_MAX_ITERATIONS,
                                 ) -> dict[str, Any]:
    """One worker: the real code-agent loop, collected (not streamed).

    Returns ``{"result", "steps", "tokens", "cost_usd", "error"}``.
    Usage comes from the CostMeter snapshot — a provider that reports no
    usage leaves tokens/cost unknown (0), never estimated (D-P316-6).

    Approval (D-P316-14): workers run with approval_policy="automatic"
    — the crew start is the authorization for the worker's writes, and
    a 120 s gate per file write would make workers unusable. The P3-3
    shell-guard block tier still denies destructive commands under any
    policy, and ask-tier shell commands still open a gate (backstop
    approval_timeout 30 s — no human watches a worker's gate, so a
    gated call fails fast as a skipped tool instead of stalling the
    crew). A "done" step clears an earlier "error" step: a skipped tool
    (e.g. an approval timeout) is not a failed worker when the loop
    goes on to finish.
    """
    usage: dict[str, Any] = {}
    steps: list[dict] = []
    result = ""
    error: str | None = None
    try:
        async for step in run_code_agent(
            _worktree_brief(subtask, worktree_rel, branch),
            model_id=model_id, db=db, user_id=user_id, run_id=run_id,
            max_tokens=max_tokens, max_iterations=max_iterations,
            on_usage_detail=usage.update,
            approval_policy="automatic", approval_timeout=30.0,
        ):
            append_step(steps, step_to_dict(step))
            if step.kind == "done":
                result = step.content
                error = None
            elif step.kind == "error":
                error = step.content
    except Exception as exc:  # noqa: BLE001 — per-worker failure, not fatal
        logger.warning("worker run failed: %s", exc)
        error = str(exc)
    if not result and not error:
        result = "(worker produced no final answer)"
    return {"result": result, "steps": steps,
            "tokens": int(usage.get("total_tokens") or 0),
            "cost_usd": float(usage.get("cost_usd") or 0.0),
            "error": error}


async def _run_single_worker(*, worker: dict, workers: list[dict],  # noqa: PLR0913 — one worker spawn, all inputs named
                             repo: str, model_id: str,
                             db: Any, user_id: str,
                             per_worker_max_tokens: int,
                             worker_runner: Any,
                             crew_id: str) -> dict[str, Any]:
    """Spawn one worker's loop run and record its outcome on the worker.

    Creates the worker's AgentRun row (kind ``crew-worker``) first so a
    crashed worker still leaves a row, runs the loop, then closes the
    row. The worktree diff is captured after the loop (the worker's
    change set is what the merge and the review notes read). The whole
    ``workers`` list is saved after each mutation — the engine's
    in-memory list is the source of truth, never a re-read row (a
    concurrent cancel only flips the crew status, which the engine
    re-reads separately).
    """
    subtask = worker["subtask"]
    wt = worker["worktree"]
    run_id = await begin_run(
        user_id=user_id, kind="crew-worker",
        title=f"Worker {worker['index'] + 1} — {subtask[:120]}",
        model=model_id)
    worker["run_id"] = run_id
    worker["status"] = "running"
    await save_workers(crew_id, workers)  # P41-STRESS: merge, not LWW
    outcome = await worker_runner(
        subtask=subtask, worktree_path=wt["path"], worktree_rel=wt["rel"],
        branch=wt["branch"], model_id=model_id, db=db, user_id=user_id,
        run_id=run_id, max_tokens=per_worker_max_tokens)
    worker["result"] = outcome.get("result") or ""
    worker["error"] = outcome.get("error")
    worker["tokens"] = int(outcome.get("tokens") or 0)
    worker["cost_usd"] = float(outcome.get("cost_usd") or 0.0)
    worker["status"] = "error" if outcome.get("error") else "done"
    try:
        worker["diff"] = worker_diff(repo, wt["path"])
    except CrewError as exc:
        worker["diff"] = {"files": [], "diff": "", "truncated": False}
        logger.warning("could not capture diff for %s: %s",
                       worker["id"], exc)
    if run_id is not None:
        # close_run takes its tokens/cost from ``usage``, not from the
        # outcome (the stream callers pass the CostMeter snapshot there)
        # — passing the worker's reported usage is what lands the real
        # tokens on the durable row. Without it the row recorded 0 even
        # though the worker reported real tokens (found by the P3-31
        # monitor, which reads this row).
        await close_run(run_id, user_id, RunOutcome(
            status="error" if outcome.get("error") else "done",
            error=outcome.get("error"),
            steps=outcome.get("steps") or [],
            tokens=worker["tokens"], cost_usd=worker["cost_usd"]),
            usage={"total_tokens": worker["tokens"],
                   "cost_usd": worker["cost_usd"]})
    await save_workers(crew_id, workers)  # P41-STRESS: merge, not LWW
    return worker


# ---------------------------------------------------------------------------
# Merge (D-P316-8)
# ---------------------------------------------------------------------------

_SYNTH_SYSTEM = (
    "You are the coordinator of a crew of worker agents. Each worker did one "
    "sub-task in its own git worktree and reported back. Merge their results "
    "into one coherent answer to the user's task. Keep each worker's "
    "contribution attributed (say which worker did what). If a worker failed "
    "or was skipped, say so plainly and say what is missing — never invent "
    "its result. If review notes were left on a worker's diff, mention "
    "whether they were addressed."
)


def _merge_prompt(task: str, workers: list[dict]) -> str:
    sections: list[str] = [f"Task: {task}\n"]
    for worker in workers:
        wt = worker.get("worktree") or {}
        notes = worker.get("review_notes") or []
        notes_text = ""
        if notes:
            notes_text = "\nReview notes on this worker's diff:\n" + "\n".join(
                f"- {n.get('file')}:{n.get('line')}: {n.get('comment')}"
                for n in notes)
        if worker.get("status") == "done":
            body = worker.get("result") or "(no result text)"
        elif worker.get("status") == "skipped":
            body = f"SKIPPED — {worker.get('error') or 'not run'}"
        elif worker.get("status") == "error":
            body = (f"FAILED — {worker.get('error') or 'unknown error'}. "
                    f"Partial result: {worker.get('result') or '(none)'}")
        else:
            body = (f"NOT FINISHED (status {worker.get('status')}). "
                    f"Partial result: {worker.get('result') or '(none)'}")
        sections.append(
            f"--- Worker {worker['index'] + 1} — {worker['subtask']} "
            f"(worktree {wt.get('rel') or wt.get('path') or '?'}, "
            f"branch {wt.get('branch') or '?'}, "
            f"{_diff_stat(worker.get('diff') or {})}) ---\n{body}{notes_text}\n")
    return "\n".join(sections)


def _fallback_synthesis(task: str, workers: list[dict]) -> str:
    """The merge when the synthesis call fails: attributed concatenation.

    Never fails the crew because the synthesis model failed — the
    workers' results are all there, attributed, in order.
    """
    parts = [f"Merged crew result for: {task}\n"]
    for worker in workers:
        header = (f"\n--- Worker {worker['index'] + 1} — "
                  f"{worker['subtask']} ---")
        if worker.get("status") == "done":
            parts.append(f"{header}\n{worker.get('result') or ''}")
        elif worker.get("status") == "skipped":
            parts.append(f"{header}\n[skipped: {worker.get('error') or ''}]")
        else:
            parts.append(
                f"{header}\n[failed: {worker.get('error') or 'unknown error'}]")
    return "\n".join(parts)


async def _synthesize(task: str, workers: list[dict], model_id: str,  # noqa: PLR0913 — one merge call, all inputs named
                      db: Any, user_id: str | None,
                      *, completer: Any = None) -> tuple[str, str]:
    """Merge worker results into the coordinator synthesis.

    Returns ``(synthesis, source)`` — source ``"llm"`` or
    ``"fallback-concat"`` (the synthesis call failed; the fallback is
    attributed concatenation, recorded honestly).
    """
    complete = completer or _complete_once
    try:
        text = await complete(
            model_id,
            [{"role": "system", "content": _SYNTH_SYSTEM},
             {"role": "user", "content": _merge_prompt(task, workers)}],
            db, user_id=user_id)
        if (text or "").strip():
            return text.strip(), "llm"
    except Exception:  # noqa: BLE001 — synthesis failure never fails the crew
        logger.warning("crew synthesis failed, using fallback", exc_info=True)
    return _fallback_synthesis(task, workers), "fallback-concat"


# ---------------------------------------------------------------------------
# Worktree lifecycle (D-P316-4)
# ---------------------------------------------------------------------------

def _worktree_parent() -> Path:
    return _get_workspace_root() / WORKTREE_PARENT_NAME


def create_crew_worktree(repo: str | Path, crew_short: str,
                         index: int) -> dict[str, Any]:
    """One worker's worktree: new branch, own checkout under the parent.

    Name ``crew-<short>-w<index>`` (plain dir name, no traversal);
    branch ``crew/<short>/w<index>``. Raises CrewError (via
    WorktreeError) when git fails.
    """
    name = f"crew-{crew_short}-w{index + 1}"
    branch = f"crew/{crew_short}/w{index + 1}"
    try:
        created = create_worktree(repo, _worktree_parent(), name,
                                  branch=branch)
    except WorktreeError as exc:
        raise CrewError(str(exc)) from exc
    rel = str(Path(created.path).relative_to(_get_workspace_root()))
    return {"path": created.path, "rel": rel, "branch": branch,
            "name": name, "head": created.head}


def cleanup_crew_worktree(repo: str | Path, worker: dict,
                          keep: bool = False) -> dict[str, Any]:
    """Remove one worker's worktree + branch after the merge (D-P316-4).

    The diff is captured into the worker record BEFORE this runs, so
    uncommitted changes survive only as that recorded diff. ``keep``
    leaves the worktree + branch in place for inspection / review
    rerun. Returns ``{"removed": bool, "reason": str}`` — a missing
    worktree is reported, not an error.
    """
    wt = worker.get("worktree") or {}
    name = wt.get("name")
    path = wt.get("path")
    if keep:
        return {"removed": False, "reason": "kept (keep_worktrees)"}
    if not name or not path:
        return {"removed": False, "reason": "no worktree recorded"}
    if not Path(path).exists():
        return {"removed": False, "reason": "worktree already gone"}
    try:
        remove_worktree(repo, _worktree_parent(), name, force=True)
    except WorktreeError as exc:
        return {"removed": False, "reason": str(exc)}
    branch = wt.get("branch")
    if branch:
        proc = _git(repo, ["branch", "-D", branch])
        if proc.returncode != 0:
            logger.warning("could not delete branch %s: %s",
                           branch, proc.stderr.strip()[:200])
    return {"removed": True, "reason": "removed after merge"}


# ---------------------------------------------------------------------------
# The crew run (D-P316-6, D-P316-8, D-P316-10)
# ---------------------------------------------------------------------------

async def _create_crew_worktrees(*, repo: str, crew_short: str,
                                 crew_id: str,
                                 subtasks: list[str]) -> list[dict]:
    """One worktree per sub-task, recorded on the crew row as they land.

    A worktree that cannot be created raises CrewError before any
    worker starts: without its worktree a worker has no isolated
    checkout, and starting it anyway would lie. The caller records the
    failure on the crew row and the coordinator run.
    """
    workers: list[dict] = []
    for index, subtask in enumerate(subtasks):
        wt = create_crew_worktree(repo, crew_short, index)
        workers.append({
            "id": f"{crew_id}-w{index + 1}", "index": index,
            "subtask": subtask, "run_id": None, "worktree": wt,
            "status": "pending", "result": "", "error": None,
            "tokens": 0, "cost_usd": 0.0,
            "diff": {"files": [], "diff": "", "truncated": False},
            "review_notes": [], "reruns": 0, "previous_results": [],
        })
        await save_workers(crew_id, workers)  # P41-STRESS: merge, not LWW
    return workers


def _coordinator_steps(*, task: str, repo: str, decomposition: str,  # noqa: PLR0913 — one transcript builder, all inputs named
                       workers: list[dict], synthesis: str,
                       partial_reason: str | None) -> list[dict]:
    """The coordinator chat transcript: decomposition note, one
    attributed answer step per worker, the merged synthesis, and a
    partial-result note when the crew did not finish whole."""
    steps: list[dict] = []
    append_step(steps, {
        "kind": "thought",
        "content": (f"Crew decomposed into {len(workers)} sub-task(s) "
                    f"({decomposition}); one worker per sub-task, each in "
                    f"its own git worktree of {repo}."),
    })
    for worker in workers:
        wt = worker.get("worktree") or {}
        label = (f"[Worker {worker['index'] + 1} · {worker['subtask']} · "
                 f"worktree {wt.get('rel') or wt.get('path') or '?'} · "
                 f"{_diff_stat(worker.get('diff') or {})}]")
        if worker.get("status") == "done":
            content = f"{label}\n{worker.get('result') or ''}"
        elif worker.get("status") == "skipped":
            content = f"{label}\n[skipped: {worker.get('error') or ''}]"
        else:
            content = (f"{label}\n[failed: {worker.get('error') or ''}]"
                       f"\nPartial result: {worker.get('result') or '(none)'}")
        append_step(steps, {"kind": "answer", "content": content})
    append_step(steps, {"kind": "done", "content": synthesis})
    if partial_reason:
        append_step(steps, {"kind": "thought",
                            "content": f"Partial crew result: {partial_reason}."})
    return steps


async def _spawn_workers_sequential(*, workers: list[dict], repo: str,  # noqa: PLR0913 — one spawn pass, all inputs named
                                    model_id: str, db: Any, user_id: str,
                                    per_worker_max_tokens: int,
                                    runner: Any, crew_id: str,
                                    token_budget: int,
                                    cost_budget_usd: float) -> dict[str, Any]:
    """Spawn the workers one after another in sub-task order.

    The budget gate is sequential (a later worker must see what the
    earlier ones spent), and sequential spawn keeps the spend ledger
    exact — concurrency here would buy wall-clock time and lose the
    exact budget stop. Returns the spend ledger: ``{"tokens", "cost",
    "partial", "reason"}``.
    """
    ledger: dict[str, Any] = {"tokens": 0, "cost": 0.0,
                              "partial": False, "reason": None}

    async def _spawn(worker: dict) -> None:
        """One worker, with the budget gate in front of it (D-P316-6)."""
        if token_budget > 0 and ledger["tokens"] >= token_budget:
            worker["status"] = "skipped"
            worker["error"] = (f"budget exhausted: crew token budget "
                               f"{token_budget} reached "
                               f"({ledger['tokens']} spent)")
            ledger["partial"] = True
            ledger["reason"] = "crew token budget exhausted"
            return
        if cost_budget_usd > 0 and ledger["cost"] >= cost_budget_usd:
            worker["status"] = "skipped"
            worker["error"] = (f"budget exhausted: crew cost budget "
                               f"${cost_budget_usd:.2f} reached "
                               f"(${ledger['cost']:.2f} spent)")
            ledger["partial"] = True
            ledger["reason"] = "crew cost budget exhausted"
            return
        if await _crew_cancel_requested(crew_id):
            worker["status"] = "skipped"
            worker["error"] = "crew cancelled before this worker started"
            ledger["partial"] = True
            ledger["reason"] = "crew cancelled"
            return
        await _run_single_worker(
            worker=worker, workers=workers, repo=repo, model_id=model_id,
            db=db, user_id=user_id,
            per_worker_max_tokens=per_worker_max_tokens,
            worker_runner=runner, crew_id=crew_id)
        ledger["tokens"] += worker.get("tokens") or 0
        ledger["cost"] += worker.get("cost_usd") or 0.0

    for worker in workers:
        await _spawn(worker)
        if await _crew_cancel_requested(crew_id):
            for remaining in workers:
                if remaining.get("status") == "pending":
                    remaining["status"] = "skipped"
                    remaining["error"] = "crew cancelled"
            ledger["partial"] = True
            ledger["reason"] = "crew cancelled"
            break
    failed = [w for w in workers if w.get("status") == "error"]
    if failed and not ledger["partial"]:
        ledger["partial"] = True
        ledger["reason"] = (f"{len(failed)} of {len(workers)} worker(s) failed")
    return ledger


async def run_crew(*, user_id: str, task: str, repo: str,  # noqa: PLR0913 — one crew invocation, all inputs named
                   subtasks: list[str], model_id: str, db: Any,
                   token_budget: int = 0, cost_budget_usd: float = 0.0,
                   keep_worktrees: bool = False,
                   per_worker_max_tokens: int = 0,
                   decomposition: str = "explicit",
                   worker_runner: Any = None,
                   completer: Any = None,
                   crew_id: str | None = None) -> dict[str, Any]:
    """Run a whole crew synchronously (teams/run precedent, D-P316-10).

    Creates the coordinator AgentRun row (kind ``crew``) + the CrewRun
    row + one worktree per sub-task up-front, so polling
    ``GET /api/crew/runs/{id}`` shows workers appearing while the POST
    is still running. Workers spawn sequentially in sub-task order (the
    budget gate must see exact spend before the next spawn); per-worker
    failure is reported, never fatal. The merge is recorded as the
    coordinator run's final ``done`` step with one attributed ``answer``
    step per worker — the coordinator run's steps ARE the coordinator
    chat transcript.

    Budget (D-P316-6): before each worker spawn, spent tokens/cost
    (reported usage only) are checked against the crew budgets; when
    exhausted, the remaining sub-tasks are marked skipped with the
    reason and the crew finishes with a partial merge. ``worker_runner``
    / ``completer`` are injectable for tests (the budget arithmetic is
    proven with a fake runner that reports declared usage).
    """
    if not subtasks:
        raise CrewError("a crew needs at least one sub-task")
    if len(subtasks) > MAX_WORKERS:
        raise CrewError(
            f"at most {MAX_WORKERS} workers per crew, got {len(subtasks)}")
    # P32-AUTO-AGENT: the route may mint the crew id up-front so
    # its idempotency claim names the crew before decomposition
    # spends anything; a replay then returns this crew, never a
    # second one.
    crew_id = crew_id or f"crew-{uuid.uuid4().hex[:12]}"
    crew_short = crew_id.removeprefix("crew-")
    coordinator_run_id = await begin_run(
        user_id=user_id, kind="crew", title=f"Crew: {task[:160]}",
        model=model_id)
    if coordinator_run_id is None:
        raise CrewError("could not record the coordinator run")
    # The crew row exists BEFORE any worktree is created, so a
    # worktree failure is recorded on the crew instead of vanishing.
    async with AsyncSessionLocal() as session:
        session.add(CrewRun(
            id=crew_id, user_id=user_id,
            coordinator_run_id=coordinator_run_id, repo=str(repo),
            task=task, status="running", workers_json="[]",
            token_budget=max(0, int(token_budget)),
            cost_budget_usd=max(0.0, float(cost_budget_usd)),
            decomposition=decomposition, keep_worktrees=keep_worktrees))
        await session.commit()
    try:
        workers = await _create_crew_worktrees(
            repo=repo, crew_short=crew_short, crew_id=crew_id,
            subtasks=subtasks)
    except CrewError as exc:
        # A worktree that cannot be created fails the crew before any
        # worker starts: without its worktree a worker has no isolated
        # checkout, and starting it anyway would lie.
        await _finalize_crew_fields(crew_id, status="error",
                                    error=f"worktree creation failed: {exc}")
        await close_run(coordinator_run_id, user_id, RunOutcome(
            status="error", error=f"worktree creation failed: {exc}",
            steps=[]))
        raise

    runner = worker_runner or _default_worker_runner
    ledger = await _spawn_workers_sequential(
        workers=workers, repo=repo, model_id=model_id, db=db,
        user_id=user_id, per_worker_max_tokens=per_worker_max_tokens,
        runner=runner, crew_id=crew_id, token_budget=token_budget,
        cost_budget_usd=cost_budget_usd)
    spent_tokens = ledger["tokens"]
    spent_cost = ledger["cost"]
    partial = ledger["partial"]
    partial_reason = ledger["reason"]
    synthesis, synthesis_source = await _synthesize(
        task, workers, model_id, db, user_id, completer=completer)
    steps = _coordinator_steps(
        task=task, repo=repo, decomposition=decomposition,
        workers=workers, synthesis=synthesis,
        partial_reason=partial_reason if partial else None)

    cancelled = await _crew_cancel_requested(crew_id)
    crew_status = "cancelled" if cancelled else "done"
    # Cleanup AFTER the diffs are captured on the workers (D-P316-4).
    for worker in workers:
        worker["cleanup"] = cleanup_crew_worktree(
            repo, worker, keep=keep_worktrees)
    await _finalize_crew_fields(
        crew_id, status=crew_status, workers_json=json.dumps(workers),
        synthesis=synthesis, synthesis_source=synthesis_source,
        tokens=spent_tokens, cost_usd=spent_cost,
        partial=partial, partial_reason=partial_reason)
    row = await _load_crew(crew_id)
    # The stored status is the truth (a late cancel finalizes as
    # cancelled even when the executor concluded done).
    stored_cancelled = row is not None and row.status == "cancelled"
    await close_run(coordinator_run_id, user_id, RunOutcome(
        status="cancelled" if stored_cancelled else "done",
        steps=steps, tokens=spent_tokens, cost_usd=spent_cost),
        usage={"total_tokens": spent_tokens, "cost_usd": spent_cost})
    out = row.to_dict() if row is not None else {"id": crew_id}
    out["spent_tokens"] = spent_tokens
    out["spent_cost_usd"] = spent_cost
    return out


# ---------------------------------------------------------------------------
# Review feedback loop (D-P316-9)
# ---------------------------------------------------------------------------

async def _append_coordinator_steps(coordinator_run_id: str, user_id: str,
                                    new_steps: list[dict]) -> None:
    """Append steps to the (already closed) coordinator run's transcript.

    The coordinator chat stays current after a review rerun: the rerun
    result + the regenerated synthesis land as new steps on the same
    run row. Best-effort — the crew record is the source of truth.
    """
    try:
        async with AsyncSessionLocal() as db:
            row = await db.get(AgentRun, coordinator_run_id)
            if row is None or row.user_id != user_id:
                return
            try:
                steps = json.loads(row.steps_json or "[]")
            except (ValueError, TypeError, RecursionError):
                steps = []
            if not isinstance(steps, list):
                steps = []
            steps.extend(new_steps)
            row.steps_json = dumps_bounded_list(steps, 50000)
            await db.commit()
    except Exception:  # noqa: BLE001 — transcript append never breaks the rerun
        logger.warning("could not append coordinator steps for %s",
                       coordinator_run_id, exc_info=True)


async def rerun_worker_with_notes(*, crew_id: str, worker_id: str,  # noqa: PLR0913 — one rerun invocation, all inputs named
                                  notes: list[dict], model_id: str,
                                  db: Any, user_id: str,
                                  per_worker_max_tokens: int = 0,
                                  worker_runner: Any = None,
                                  completer: Any = None) -> dict[str, Any]:
    """P43-STRESS: exactly one rerun per worker at a time.

    A second concurrent rerun of the same worker is refused plainly
    (callers already map CrewError to 409) instead of running two
    agents in the same worktree. Different workers still rerun in
    parallel; their spend now composes via ``_add_crew_spend``.
    """
    claim = (crew_id, worker_id)
    if claim in _RERUN_CLAIMS:
        raise CrewError(
            "this worker is already re-running; wait for it to finish, "
            "then send the notes again")
    _RERUN_CLAIMS.add(claim)
    try:
        return await _rerun_worker_with_notes_once(
            crew_id=crew_id, worker_id=worker_id, notes=notes,
            model_id=model_id, db=db, user_id=user_id,
            per_worker_max_tokens=per_worker_max_tokens,
            worker_runner=worker_runner, completer=completer)
    finally:
        _RERUN_CLAIMS.discard(claim)


async def _rerun_worker_with_notes_once(*, crew_id: str, worker_id: str,  # noqa: PLR0913
                                       notes: list[dict], model_id: str,
                                       db: Any, user_id: str,
                                       per_worker_max_tokens: int = 0,
                                       worker_runner: Any = None,
                                       completer: Any = None) -> dict[str, Any]:
    """Run a follow-up worker in the SAME worktree (D-P316-9).

    The kept review notes become the worker's instruction. Requires the
    worktree to still exist — a cleaned-up worktree raises CrewError
    (its uncommitted changes are gone; only the recorded diff remains).
    The worker's previous result is kept in ``previous_results``, the
    diff is recaptured, and the synthesis is regenerated over all
    workers. Returns ``{"crew", "worker", "tokens", "cost_usd"}``.
    """
    row = await _load_crew(crew_id)
    if row is None:
        raise CrewError("crew not found")
    if row.user_id != user_id:
        raise CrewError("crew not found")
    workers = row.workers()
    worker = next((w for w in workers if w.get("id") == worker_id), None)
    if worker is None:
        raise CrewError("worker not found")
    wt = worker.get("worktree") or {}
    if not wt.get("path") or not Path(wt["path"]).is_dir():
        raise CrewError(
            "worktree was cleaned up after the merge; start a new crew "
            "run to iterate (or start crews with keep_worktrees=true)")
    notes_text = "\n".join(
        f"- {n.get('file')}:{n.get('line')}: {n.get('comment')}"
        for n in notes)
    original_subtask = worker["subtask"]
    worker["previous_results"].append(worker.get("result") or "")
    worker["reruns"] = int(worker.get("reruns") or 0) + 1
    worker["subtask"] = (
        f"{original_subtask}\n\nAddress these review notes on your diff:\n"
        f"{notes_text}")
    try:
        await _run_single_worker(
            worker=worker, workers=workers, repo=row.repo,
            model_id=model_id, db=db, user_id=user_id,
            per_worker_max_tokens=per_worker_max_tokens,
            worker_runner=worker_runner or _default_worker_runner,
            crew_id=crew_id)
    finally:
        worker["subtask"] = original_subtask
    synthesis, synthesis_source = await _synthesize(
        row.task, workers, model_id, db, user_id, completer=completer)
    new_steps: list[dict] = []
    append_step(new_steps, {
        "kind": "answer",
        "content": (f"[Worker {worker['index'] + 1} · rerun "
                    f"{worker['reruns']} after review notes · "
                    f"worktree {wt.get('rel') or wt.get('path') or '?'}]\n"
                    f"{worker.get('result') or ''}"),
    })
    append_step(new_steps, {"kind": "done", "content": synthesis})
    await _append_coordinator_steps(row.coordinator_run_id, user_id,
                                    new_steps)
    await save_workers(crew_id, workers)  # P41-STRESS: merge, not LWW
    # P43-STRESS: worker tokens/cost are this rerun's spend (the
    # runner overwrites them); add them atomically, never from the
    # stale row loaded before the run.
    await _add_crew_spend(
        crew_id,
        tokens_delta=int(worker.get("tokens") or 0),
        cost_delta=float(worker.get("cost_usd") or 0.0),
        synthesis=synthesis, synthesis_source=synthesis_source)
    fresh = await _load_crew(crew_id)
    return {"crew": fresh.to_dict() if fresh is not None else row.to_dict(),
            "worker": worker,
            "tokens": int(worker.get("tokens") or 0),
            "cost_usd": float(worker.get("cost_usd") or 0.0)}
