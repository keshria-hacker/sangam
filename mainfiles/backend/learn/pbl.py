"""
learn/pbl.py — project-based learning with milestones (P3-61).

OpenMAIC runs PBL with milestones and a tutor companion. Sangam's
version: given a topic, the teacher proposes a small project (goal,
deliverables, 3–5 milestones with a check each); the learner works
through milestones, and the tutor reviews each milestone's submission
and marks it done / needs-work with a hint.

D-P61-4: milestone state lives in owner-scoped rows on the shared
Base, following the ``durable_tasks`` module-table precedent — the
table is defined here, so ``Base.metadata.create_all`` creates it
once this module is imported (the learn routes import it). No Alembic
revision inside this batch; the coordinator adds one afterwards.
Submissions are text only in this batch (no file upload review).

Milestone lifecycle: ``todo → submitted → done`` or
``submitted → needs-work → submitted → done`` (a needs-work milestone
can be reworked and resubmitted). The tutor's verdict comes from the
tutor agent as strict JSON; a verdict the tutor cannot express as
JSON is an honest error, never a guessed mark.
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Text, desc, select, update
from sqlalchemy.orm import Mapped, mapped_column

import backend.learn.classroom as classroom_mod
from backend.database import Base
from backend.learn.classroom import LearnError

logger = logging.getLogger(__name__)

MIN_MILESTONES = 3
MAX_MILESTONES = 5
MILESTONE_STATUSES = ("todo", "submitted", "done", "needs-work")
MAX_SUBMISSION_CHARS = 5000

PBL_PROMPT = """You are a skilled teacher designing a small project-based
learning project.

Return ONLY a JSON object, no other text, in exactly this shape:

{"goal": "What the learner will be able to do when finished.",
 "deliverables": ["One concrete thing to produce", "Another deliverable"],
 "milestones": [{"title": "Milestone title",
                 "check": "How the learner (and tutor) can tell this milestone is done."}]}

Rules:
- 3 to 5 milestones, in the order the learner should do them.
- Each milestone's "check" is one concrete, checkable sentence.
- Deliverables: 1 to 4 concrete artefacts, not vague outcomes.
- Keep the goal under 40 words."""


REVIEW_PROMPT = """You are a Socratic tutor reviewing one project milestone
submission. Given the milestone, its check, and the learner's text:

- If the submission meets the check: verdict "done", with a hint that
  points at the next milestone.
- If it does not meet the check yet: verdict "needs-work", with a
  hint that names the specific gap and one concrete step to close it
  — do not just give the answer.

Return ONLY a JSON object, no other text:
{"verdict": "done", "hint": "..."} — verdict is exactly "done" or "needs-work"."""


class PBLSession(Base):
    """One project-based learning session, owned by one account.

    ``milestones_json`` is the milestone list:
    ``[{id, title, check, status, submission, tutor_note}]`` — the
    whole session is one row because a PBL session is small (≤5
    milestones) and is always read and written as a unit.
    """

    __tablename__ = "pbl_sessions"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    topic: Mapped[str] = mapped_column(Text, default="")
    goal: Mapped[str] = mapped_column(Text, default="")
    deliverables_json: Mapped[str] = mapped_column(Text, default="[]")
    milestones_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC)
    )


def _new_id() -> str:
    return f"pbl-{uuid.uuid4().hex[:12]}"


def pbl_session_out(row: PBLSession) -> dict:
    """Public dict for one PBL session row."""
    try:
        deliverables = json.loads(row.deliverables_json or "[]")
    except (ValueError, TypeError, RecursionError):
        deliverables = []
    try:
        milestones = json.loads(row.milestones_json or "[]")
    except (ValueError, TypeError, RecursionError):
        milestones = []
    return {
        "id": row.id,
        "topic": row.topic,
        "goal": row.goal,
        "deliverables": deliverables if isinstance(deliverables, list) else [],
        "milestones": milestones if isinstance(milestones, list) else [],
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def _load_milestones(row: PBLSession) -> list[dict]:
    try:
        milestones = json.loads(row.milestones_json or "[]")
    except (ValueError, TypeError, RecursionError):
        milestones = []
    return milestones if isinstance(milestones, list) else []


def _save_milestones(row: PBLSession, milestones: list[dict]) -> None:
    row.milestones_json = json.dumps(milestones, ensure_ascii=False)


def validate_project(data: object) -> dict:
    """Validate a decoded teacher project object; raises ``LearnError``."""
    if not isinstance(data, dict):
        raise LearnError("A PBL project must be a JSON object.")
    goal = data.get("goal")
    if not isinstance(goal, str) or not goal.strip():
        raise LearnError("A PBL project needs a goal.")
    deliverables = data.get("deliverables")
    if not isinstance(deliverables, list) or not deliverables or len(deliverables) > 4:
        raise LearnError("A PBL project needs 1–4 deliverables.")
    clean_deliverables = []
    for item in deliverables:
        if not isinstance(item, str) or not item.strip():
            raise LearnError("A PBL deliverable must be non-empty text.")
        clean_deliverables.append(item.strip())
    raw_milestones = data.get("milestones")
    if not isinstance(raw_milestones, list):
        raise LearnError("A PBL project needs milestones.")
    if not MIN_MILESTONES <= len(raw_milestones) <= MAX_MILESTONES:
        raise LearnError(f"A PBL project has {MIN_MILESTONES}–{MAX_MILESTONES} milestones.")
    milestones: list[dict] = []
    for index, raw in enumerate(raw_milestones, start=1):
        if not isinstance(raw, dict):
            raise LearnError(f"Milestone {index} is not an object.")
        title = raw.get("title")
        check = raw.get("check")
        if not isinstance(title, str) or not title.strip():
            raise LearnError(f"Milestone {index} needs a title.")
        if not isinstance(check, str) or not check.strip():
            raise LearnError(f"Milestone {index} needs a check.")
        milestones.append(
            {
                "id": f"m{index}",
                "title": title.strip(),
                "check": check.strip(),
                "status": "todo",
                "submission": "",
                "tutor_note": "",
            }
        )
    return {
        "goal": goal.strip(),
        "deliverables": clean_deliverables,
        "milestones": milestones,
    }


def _extract_json_object(raw: str) -> object:
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if not match:
        raise LearnError("The teacher produced a project that is not JSON.")
    try:
        return json.loads(match.group(0))
    except json.JSONDecodeError as exc:
        raise LearnError(f"The teacher produced a malformed project: {exc.msg}") from exc


async def create_pbl_session(topic: str, model_id: str, db: Any, user_id: str) -> PBLSession:
    """Teacher proposes a project for *topic*; the session row is stored."""
    if not (topic or "").strip():
        raise LearnError("Empty topic.")
    if not user_id:
        raise LearnError("A PBL session needs an owner.")
    raw = await classroom_mod._complete(
        model_id,
        [
            {"role": "system", "content": PBL_PROMPT},
            {"role": "user", "content": f"Design a small project about: {topic.strip()}"},
        ],
        db,
        temperature=0.7,
    )
    if not raw:
        raise LearnError("The teacher produced an empty project.")
    project = validate_project(_extract_json_object(raw))
    # P37: model text is secret-scrubbed before storage — a teacher
    # echoing a labelled credential must not persist it in the row
    # (list/get would ride it back out).
    from backend.run_history import scrub_replay_value  # noqa: PLC0415 — lazy: avoids import cycle

    project = scrub_replay_value(project)
    row = PBLSession(
        id=_new_id(),
        user_id=user_id,
        topic=topic.strip(),
        goal=project["goal"],
        deliverables_json=json.dumps(project["deliverables"], ensure_ascii=False),
        milestones_json=json.dumps(project["milestones"], ensure_ascii=False),
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


async def get_pbl_session(db: Any, *, session_id: str, user_id: str) -> PBLSession | None:
    """One PBL session, owner-scoped (another account's id is a miss)."""
    row = await db.get(PBLSession, session_id)
    if row is None or row.user_id != user_id:
        return None
    return row


async def list_pbl_sessions(db: Any, *, user_id: str, limit: int = 50) -> list[PBLSession]:
    """The caller's PBL sessions, newest first."""
    stmt = (
        select(PBLSession)
        .where(PBLSession.user_id == user_id)
        .order_by(desc(PBLSession.created_at))
        .limit(max(1, min(limit, 200)))
    )
    return list((await db.execute(stmt)).scalars().all())


def _find_milestone(row: PBLSession, milestone_id: str) -> tuple[list[dict], dict]:
    milestones = _load_milestones(row)
    milestone = next((m for m in milestones if m.get("id") == milestone_id), None)
    if milestone is None:
        raise LearnError(f"Unknown milestone: {milestone_id}")
    return milestones, milestone


async def submit_milestone(
    db: Any, *, session_id: str, milestone_id: str, text: str, user_id: str
) -> PBLSession:
    """Learner submits text for a milestone: todo/needs-work → submitted.

    A ``done`` milestone cannot be resubmitted (the work is finished);
    a ``submitted`` milestone awaiting review cannot be overwritten.
    """
    row = await get_pbl_session(db, session_id=session_id, user_id=user_id)
    if row is None:
        raise LearnError("Unknown PBL session.")
    text = (text or "").strip()
    if not text:
        raise LearnError("A milestone submission cannot be empty.")
    if len(text) > MAX_SUBMISSION_CHARS:
        raise LearnError(f"A milestone submission is at most {MAX_SUBMISSION_CHARS} characters.")
    milestones, milestone = _find_milestone(row, milestone_id)
    if milestone.get("status") == "done":
        raise LearnError("That milestone is already done.")
    if milestone.get("status") == "submitted":
        raise LearnError("That milestone is already submitted and awaiting review.")
    old_json = row.milestones_json
    milestone["status"] = "submitted"
    milestone["submission"] = text
    milestone["tutor_note"] = ""
    # P37 conditional transition: the write lands only if the
    # stored milestones are still exactly what was read — a
    # concurrent submit/review that landed first is never
    # overwritten by this stale copy.
    result = await db.execute(
        update(PBLSession)
        .where(PBLSession.id == row.id,
               PBLSession.user_id == user_id,
               PBLSession.milestones_json == old_json)
        .values(milestones_json=json.dumps(milestones, ensure_ascii=False)))
    if not result.rowcount:
        await db.rollback()
        raise LearnError(
            "That milestone changed while you were submitting, so "
            "this submission was not saved. Reload and try again.")
    await db.commit()
    await db.refresh(row)
    return row


def parse_review(raw: str) -> dict:
    """Parse a tutor review reply into ``{"verdict", "hint"}``."""
    data = _extract_json_object(raw or "")
    if not isinstance(data, dict):
        raise LearnError("The tutor produced a review that is not a JSON object.")
    verdict = data.get("verdict")
    hint = data.get("hint")
    if verdict not in ("done", "needs-work"):
        raise LearnError("The tutor produced a review without a done/needs-work verdict.")
    if not isinstance(hint, str) or not hint.strip():
        raise LearnError("The tutor produced a review without a hint.")
    return {"verdict": verdict, "hint": hint.strip()}


async def review_milestone(
    db: Any, *, session_id: str, milestone_id: str, model_id: str, user_id: str
) -> PBLSession:
    """Tutor reviews a submitted milestone and marks it done/needs-work.

    The verdict comes from the tutor agent as strict JSON; a review
    the tutor cannot express is an honest error and the milestone
    stays ``submitted`` — never a guessed mark.
    """
    row = await get_pbl_session(db, session_id=session_id, user_id=user_id)
    if row is None:
        raise LearnError("Unknown PBL session.")
    milestones, milestone = _find_milestone(row, milestone_id)
    if milestone.get("status") != "submitted":
        raise LearnError("Only a submitted milestone can be reviewed.")
    review = parse_review(
        await classroom_mod._complete(
            model_id,
            [
                {"role": "system", "content": REVIEW_PROMPT},
                {
                    "role": "user",
                    "content": (
                        f"Topic: {row.topic}\n"
                        f"Milestone: {milestone.get('title')}\n"
                        f"Check: {milestone.get('check')}\n\n"
                        f"Learner's submission:\n{milestone.get('submission')}"
                    ),
                },
            ],
            db,
            temperature=0.6,
        )
        or ""
    )
    from backend.run_history import scrub_replay_value  # noqa: PLC0415 — lazy: avoids import cycle

    old_json = row.milestones_json
    milestone["status"] = review["verdict"]
    # P37: the tutor hint is model text — scrubbed before storage.
    milestone["tutor_note"] = scrub_replay_value(review["hint"])
    # P37 conditional transition (see submit_milestone): a verdict
    # computed from a stale copy never overwrites a newer state.
    result = await db.execute(
        update(PBLSession)
        .where(PBLSession.id == row.id,
               PBLSession.user_id == user_id,
               PBLSession.milestones_json == old_json)
        .values(milestones_json=json.dumps(milestones, ensure_ascii=False)))
    if not result.rowcount:
        await db.rollback()
        raise LearnError(
            "That milestone changed while it was being reviewed, so "
            "the verdict was not recorded.")
    await db.commit()
    await db.refresh(row)
    return row


__all__ = [
    "MAX_MILESTONES",
    "MAX_SUBMISSION_CHARS",
    "MILESTONE_STATUSES",
    "MIN_MILESTONES",
    "PBLSession",
    "create_pbl_session",
    "get_pbl_session",
    "list_pbl_sessions",
    "parse_review",
    "review_milestone",
    "submit_milestone",
    "validate_project",
    "pbl_session_out",
]
