"""
api_routes/writing_routes.py — Writing Studio API (Phase 3 P3-6).

Four stateless writing aids (no DB rows, no migration):

* POST /api/writing/purge-invisible — strip invisible format
  characters from pasted text and report how many were removed.
* POST /api/writing/citation — build a deterministic BibTeX entry
  from title / authors / year / venue / type.
* POST /api/writing/rewrite — rewrite text in a tone preset via the
  configured provider (``extract_llm.complete_text`` seam).
* POST /api/writing/rewrite-comments — rewrite ONLY the comments and
  docstrings in source code; the route verifies the non-comment code
  is byte-identical afterwards and refuses (422) a rewrite that
  changed code, rather than returning a corrupted file.
* POST /api/writing/polish — Writing polish (Phase 3 P3-20): offline
  grammar check over a draft, returning suggestions with spans and
  deterministic replacements (diagnostics + code actions, Harper's
  integration shape over a local rule engine — see
  backend/writing_polish.py). Strictly local, opt-in per document,
  English only. Nothing is stored.
* POST /api/writing/polish/apply — apply accepted polish suggestions
  to text, with span verification (a decision whose span no longer
  matches is skipped with a reason, never applied blind).

Plain writing-tool language throughout: paraphrase / style
rewriting as an ordinary writing aid.
"""

from __future__ import annotations

from backend.auth import get_current_user
from backend.database import get_db
from backend.memory import extract_llm
from backend.single_call_once import KeyedIn, PreEffectRefusal, run_create_once
from backend.writing_polish import (
    ENGINE,
    LANGUAGE,
    NOT_CHECKED,
    RULE_IDS,
    apply_polish_fixes,
    polish_text,
)
from backend.writing_tools import (
    COMMENT_PERSONAS,
    REWRITE_TONES,
    build_bibtex,
    build_comment_rewrite_messages,
    build_rewrite_messages,
    code_unchanged,
    purge_invisible_characters,
    validate_citation,
)
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from .common import router

_MAX_TEXT = 200_000
_MAX_CODE = 200_000


class PurgeIn(BaseModel):
    text: str = Field(default="", max_length=_MAX_TEXT)


class CitationIn(BaseModel):
    # Optional here on purpose: a missing/empty required field is a
    # clear 400 naming the field (D-P36-4), not pydantic's 422.
    title: str | None = None
    authors: list[str] | None = None
    year: int | None = None
    venue: str = ""
    type: str = "article"


class RewriteIn(KeyedIn):
    text: str = Field(default="", max_length=_MAX_TEXT)
    tone: str = "concise"


class RewriteCommentsIn(KeyedIn):
    code: str = Field(default="", max_length=_MAX_CODE)
    persona: str = "concise"
    language: str = "python"


class PolishIn(BaseModel):
    text: str = Field(default="", max_length=_MAX_TEXT)


class PolishDecision(BaseModel):
    # FIX30-BACKEND: bounded fields (span must fit the text cap).
    rule: str = Field(default="", max_length=100)
    offset: int = Field(default=0, le=_MAX_TEXT)
    length: int = Field(default=0, le=_MAX_TEXT)
    quote: str = Field(default="", max_length=_MAX_TEXT)
    replacement: str = Field(default="", max_length=_MAX_TEXT)


class PolishApplyIn(BaseModel):
    text: str = Field(default="", max_length=_MAX_TEXT)
    accepted: list[PolishDecision] = Field(
        default_factory=list, max_length=100_000)


@router.post("/writing/purge-invisible")
async def purge_invisible(payload: PurgeIn, user=Depends(get_current_user)):
    cleaned, removed = purge_invisible_characters(payload.text)
    return {
        "cleaned_text": cleaned,
        "removed_count": removed,
        "original_length": len(payload.text),
        "cleaned_length": len(cleaned),
    }


@router.post("/writing/citation")
async def make_citation(payload: CitationIn, user=Depends(get_current_user)):
    problems = validate_citation(payload.title, payload.authors, payload.year, payload.type)
    if problems:
        raise HTTPException(
            status_code=400,
            detail="Invalid citation: " + "; ".join(problems),
        )
    bibtex, key = build_bibtex(
        payload.title.strip(),  # type: ignore[union-attr]
        [a for a in payload.authors if str(a).strip()],  # type: ignore[union-attr]
        payload.year,  # type: ignore[arg-type]
        venue=payload.venue or "",
        entry_type=payload.type,
    )
    return {"bibtex": bibtex, "key": key, "type": payload.type}


async def _complete_or_503(
    db: AsyncSession,
    messages: list[dict[str, str]],
    user_id: str,
) -> str:
    """One completion via the configured provider; 503 when none exists.

    No model is a pre-effect refusal (P41): no spend happened, so
    the intent is released and linking a model then retrying the
    same intent runs for real."""
    text = await extract_llm.complete_text(db, messages, max_tokens=4000, user_id=user_id)
    if text is None:
        raise PreEffectRefusal(
            503,
            "No model is configured. Link a provider model first, "
            "then try the rewrite again.",
        )
    return text


async def _resolved_model(db, user_id):
    from backend.llm import default_model_id  # noqa: PLC0415

    return await default_model_id(db, user_id=user_id)


@router.post("/writing/rewrite")
async def rewrite_text(
    payload: RewriteIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """P41-AUTO-AGENT: model spend with no key/budget — a retry
    spent again and a hard-stopped account could spend through
    it. Reserve-then-claim; exact rewritten text rides shown-once
    to the winner, the stored replay is secret-scrubbed."""
    if payload.tone not in REWRITE_TONES:
        raise HTTPException(
            status_code=400,
            detail="That tone is not supported. Choose how it should sound.",  # P51B66-B
        )
    if not payload.text.strip():
        raise HTTPException(status_code=400, detail="Write some text first.")
    shown_once: dict = {}

    async def _produce():
        rewritten = await _complete_or_503(
            db, build_rewrite_messages(payload.text, payload.tone), user.id
        )
        shown_once["rewritten_text"] = rewritten
        return {"rewritten_text": rewritten, "tone": payload.tone}

    return await run_create_once(
        user.id, scope="writing-rewrite", label="rewrite",
        kind="writing", key=payload.idempotency_key, produce=_produce,
        shown_once=shown_once, status_code=200, text=payload.text,
        model_id=await _resolved_model(db, user.id),
        output_tokens=4000)


@router.post("/writing/rewrite-comments")
async def rewrite_comments(
    payload: RewriteCommentsIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """P41-AUTO-AGENT: same spend shape as /writing/rewrite."""
    if payload.persona not in COMMENT_PERSONAS:
        raise HTTPException(
            status_code=400,
            detail="That comment style is not supported. Choose who should comment.",  # P51B66-B
        )
    if not payload.code.strip():
        raise HTTPException(status_code=400, detail="Paste some code first.")
    shown_once: dict = {}

    async def _produce():
        rewritten = await _complete_or_503(
            db,
            build_comment_rewrite_messages(
                payload.code, payload.persona, payload.language),
            user.id,
        )
        if not rewritten.strip():
            raise HTTPException(
                status_code=422,
                detail="The rewrite came back empty; nothing was returned.",
            )
        # D-P36-5: the rewrite must touch comments only. A model that
        # changed code is refused outright — returning it would hand
        # the user a corrupted file.
        if not code_unchanged(payload.code, rewritten, payload.language):
            raise HTTPException(
                status_code=422,
                detail="The rewrite changed code outside the comments, so it "
                "was refused rather than returned. Try again or pick a "
                "different persona.",
            )
        shown_once["code"] = rewritten
        return {
            "code": rewritten,
            "persona": payload.persona,
            "language": payload.language,
            "code_verified_unchanged": True,
        }

    return await run_create_once(
        user.id, scope="writing-rewrite-comments",
        label="comment rewrite", kind="writing",
        key=payload.idempotency_key, produce=_produce,
        shown_once=shown_once, status_code=200, text=payload.code,
        model_id=await _resolved_model(db, user.id),
        output_tokens=4000)


@router.post("/writing/polish")
async def polish_draft(payload: PolishIn, user=Depends(get_current_user)):
    """Offline grammar check over a draft (P3-20).

    Returns suggestions with spans and replacements — diagnostics +
    code actions, Harper's integration shape over Sangam's own local
    rule engine (``backend/writing_polish.py``). Detect-only: the text
    is never rewritten here; the caller applies accepted suggestions
    via /writing/polish/apply. Runs only when asked (opt-in per
    document); nothing is stored.
    """
    suggestions = polish_text(payload.text)
    return {
        "text": payload.text,
        "language": LANGUAGE,
        "engine": ENGINE,
        "engine_note": (
            "A small deterministic rule set built for Sangam — not "
            "Harper's full grammar coverage. The exact rule list is "
            "documented in batches/P3-20.md (D-P320-7)."
        ),
        "suggestions": suggestions,
        "counts": {
            "fix": sum(1 for s in suggestions if s["kind"] == "fix"),
            "review": sum(1 for s in suggestions if s["kind"] == "review"),
            "total": len(suggestions),
        },
        "rules_checked": RULE_IDS,
        "not_checked": NOT_CHECKED,
        "opt_in": (
            "Per-document: this check only runs when you press "
            "'Check writing'. Nothing is stored."
        ),
    }


@router.post("/writing/polish/apply")
async def apply_polish(payload: PolishApplyIn, user=Depends(get_current_user)):
    """Apply accepted polish suggestions to text.

    Each accepted decision is verified against the live text; a span
    that no longer matches is skipped with a reason, never applied
    blind. Review-only suggestions carry no replacement, so accepting
    one is a no-op here — the caller marks it reviewed instead.
    """
    new_text, applied, skipped = apply_polish_fixes(
        payload.text, [d.model_dump() for d in payload.accepted]
    )
    return {
        "text": new_text,
        "applied": applied,
        "skipped": skipped,
        "applied_count": len(applied),
    }
