"""chat_remainder.py — Phase 8 P8-CHAT-2 chat depth remainder.

Conversation overview map, favourite marks, locked chats, response
controls (rewrite styles + multiple drafts), manual message pair, and
background-command-to-chat with approval tiers.

Background command safety (the load-bearing design): the command is
typed by the user in their own chat and the route is user-authenticated
— the model cannot invoke it. Tiers reuse
``run_guardrails.classify_shell_command`` (single source of truth):
allow runs, ask needs an explicit second confirm naming the reason,
block never runs. It runs in the workspace directory with a timeout
and capped output, and the result returns to the same chat. The model
resumes only when the user asked for that before starting — never
unprompted spend. Terminal/code-agent tools keep their own gates;
this is not a shell for the agent.
"""
from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from datetime import UTC, datetime
from typing import Any

REWRITE_STYLES = {
    "shorter": "Rewrite it much shorter, keeping every key fact.",
    "longer": "Rewrite it with more detail and explanation.",
    "simpler": "Rewrite it in simple, plain language a beginner follows.",
    "casual": "Rewrite it in a relaxed, friendly tone.",
    "professional": "Rewrite it in a polished, professional tone.",
}

MAX_COMMAND_CHARS = 2000
MAX_COMMAND_TIMEOUT = 120
MAX_OUTPUT_CHARS = 12000
_MAX_JOBS = 50

# In-memory job registry: a restart honestly loses running jobs (the
# result message, once appended, is durable in the chat).
_jobs: dict[str, dict] = {}


_WORD_RE = re.compile(r"\S+")


def excerpt(content: str, limit: int = 160) -> str:
    # FIX21-SPEED: only the first ``limit`` collapsed chars (plus
    # whether more exist) are shown, so walk words lazily instead
    # of regex-collapsing the whole message — a 50 KB reply cost
    # ~8 ms here, x500 messages in the overview map. ``\S`` splits
    # on exactly the whitespace ``re.sub(r"\s+", " ", ...)`` did,
    # so the result is byte-identical (pinned in test_fix21_speed).
    parts: list[str] = []
    length = 0
    for match in _WORD_RE.finditer(content or ""):
        word = match.group()
        if parts:
            length += 1  # the joining space
        parts.append(word)
        length += len(word)
        if length > limit:
            return " ".join(parts)[:limit] + "…"
    return " ".join(parts)


def overview_card(index: int, message: Any, generation: dict) -> dict:
    """One overview-map card for a message (pure; testable)."""
    def _count(raw: Any) -> int:
        try:
            data = json.loads(raw or "[]")
        except (ValueError, TypeError):
            return 0
        return len(data) if isinstance(data, list) else 0

    return {
        "index": index,
        "message_id": message.id,
        "role": message.role,
        "excerpt": excerpt(message.content or ""),
        "model": message.model,
        "favourite": bool(generation.get("favourite")),
        "feedback": message.feedback,
        "versions": len(generation.get("versions") or []),
        "citations": _count(message.citations_json),
        "tool_calls": _count(message.tool_calls_json),
        "artifacts": _count(message.artifacts_json),
        "has_media": bool(message.media_json),
        "created_at": message.created_at.isoformat()
        if message.created_at else None,
    }


def command_result_text(command: str, result: dict, seconds: float) -> str:
    """The chat message a finished background command leaves behind."""
    out = (result.get("stdout") or "").strip()
    err = (result.get("stderr") or "").strip()
    body = out or err or "(no output)"
    if out and err:
        body = f"{out}\n\n[stderr]\n{err}"
    body = body[:MAX_OUTPUT_CHARS].replace("```", "`` `")
    if result.get("error"):
        head = f"Command did not finish: {result['error']}"
    else:
        head = (f"Command finished (exit {result.get('returncode')}) "
                f"in {seconds:.1f}s.")
    safe_cmd = command.replace("```", "`` `")
    return f"{head}\n\n`{safe_cmd}`\n\n```\n{body}\n```"


def job_out(job: dict) -> dict:
    return {k: job.get(k) for k in (
        "job_id", "chat_id", "command", "tier", "status", "returncode",
        "message_id", "resumed", "error", "started_at", "finished_at")}


async def _execute_job(job: dict, *, resume_model: str | None) -> None:
    from .chat_depth import _collect_completion
    from .database import AsyncSessionLocal
    from .models import Chat, Message
    from .tools.builtin import run_bash_handler

    started = time.monotonic()
    try:
        result = await run_bash_handler(
            job["command"], timeout=MAX_COMMAND_TIMEOUT)
        seconds = time.monotonic() - started
        text = command_result_text(job["command"], result, seconds)
        async with AsyncSessionLocal() as db:
            chat = await db.get(Chat, job["chat_id"])
            if chat is None:
                job.update(status="failed", error="Chat was deleted.")
                return
            msg = Message(chat_id=chat.id, role="assistant", content=text,
                          model="command")
            db.add(msg)
            chat.updated_at = datetime.now(UTC)
            await db.flush()
            job["message_id"] = msg.id
            job["returncode"] = result.get("returncode")
            await db.commit()
            if resume_model:
                from sqlalchemy import select

                rows = list(await db.scalars(
                    select(Message).where(Message.chat_id == chat.id)
                    .order_by(Message.created_at, Message.id)))
                history = [{"role": m.role, "content": m.content}
                           for m in rows[-20:]
                           if m.role in ("user", "assistant")]
                history.append({
                    "role": "user",
                    "content": ("The command above just finished in this "
                                "chat. Continue from its result: explain "
                                "what it means and what to do next.")})
                answer = await _collect_completion(
                    resume_model, history, db, job["user_id"])
                if answer:
                    db.add(Message(chat_id=chat.id, role="assistant",
                                   content=answer, model=resume_model))
                    chat.updated_at = datetime.now(UTC)
                    await db.commit()
                    job["resumed"] = True
        job["status"] = "failed" if result.get("error") else "done"
        if result.get("error"):
            from .contracts import plain_failure_message  # noqa: PLC0415

            job["error"] = plain_failure_message(
                result["error"],
                "That background command could not finish. Your "
                "chat was kept — run it again when ready.")
    except Exception as exc:  # noqa: BLE001 — job records its failure
        from .contracts import plain_failure_message  # noqa: PLC0415

        job.update(status="failed", error=plain_failure_message(
            exc, "That background command could not finish. Your "
            "chat was kept — run it again when ready."))
    finally:
        job["finished_at"] = datetime.now(UTC).isoformat()


def start_background_command(*, chat_id: str, user_id: str, command: str,
                             tier: str,
                             resume_model: str | None) -> dict:
    """Register + schedule a background command; returns the job dict."""
    while len(_jobs) >= _MAX_JOBS:
        _jobs.pop(next(iter(_jobs)))
    job = {
        "job_id": f"cmd-{uuid.uuid4().hex[:12]}",
        "chat_id": chat_id, "user_id": user_id, "command": command,
        "tier": tier, "status": "running", "returncode": None,
        "message_id": None, "resumed": False, "error": None,
        "started_at": datetime.now(UTC).isoformat(), "finished_at": None,
    }
    _jobs[job["job_id"]] = job
    asyncio.create_task(_execute_job(job, resume_model=resume_model))
    return job


def get_job(job_id: str, chat_id: str, user_id: str) -> dict | None:
    job = _jobs.get(job_id)
    if job is None or job["chat_id"] != chat_id or job["user_id"] != user_id:
        return None
    return job
