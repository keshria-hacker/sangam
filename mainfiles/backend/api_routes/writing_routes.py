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

Plain writing-tool language throughout: paraphrase / style
rewriting as an ordinary writing aid.
"""

from __future__ import annotations

from backend.auth import get_current_user
from backend.database import get_db
from backend.memory import extract_llm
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


class RewriteIn(BaseModel):
    text: str = Field(default="", max_length=_MAX_TEXT)
    tone: str = "concise"


class RewriteCommentsIn(BaseModel):
    code: str = Field(default="", max_length=_MAX_CODE)
    persona: str = "concise"
    language: str = "python"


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
    """One completion via the configured provider; 503 when none exists."""
    text = await extract_llm.complete_text(db, messages, max_tokens=4000, user_id=user_id)
    if text is None:
        raise HTTPException(
            status_code=503,
            detail="No model is configured. Link a provider model first, "
            "then try the rewrite again.",
        )
    return text


@router.post("/writing/rewrite")
async def rewrite_text(
    payload: RewriteIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    if payload.tone not in REWRITE_TONES:
        raise HTTPException(
            status_code=400,
            detail=f"tone must be one of {', '.join(REWRITE_TONES)}",
        )
    if not payload.text.strip():
        raise HTTPException(status_code=400, detail="text is required")
    rewritten = await _complete_or_503(
        db, build_rewrite_messages(payload.text, payload.tone), user.id
    )
    return {"rewritten_text": rewritten, "tone": payload.tone}


@router.post("/writing/rewrite-comments")
async def rewrite_comments(
    payload: RewriteCommentsIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    if payload.persona not in COMMENT_PERSONAS:
        raise HTTPException(
            status_code=400,
            detail=f"persona must be one of {', '.join(COMMENT_PERSONAS)}",
        )
    if not payload.code.strip():
        raise HTTPException(status_code=400, detail="code is required")
    rewritten = await _complete_or_503(
        db,
        build_comment_rewrite_messages(payload.code, payload.persona, payload.language),
        user.id,
    )
    if not rewritten.strip():
        raise HTTPException(
            status_code=422,
            detail="The rewrite came back empty; nothing was returned.",
        )
    # D-P36-5: the rewrite must touch comments only. A model that
    # changed code is refused outright — returning it would hand the
    # user a corrupted file.
    if not code_unchanged(payload.code, rewritten, payload.language):
        raise HTTPException(
            status_code=422,
            detail="The rewrite changed code outside the comments, so it "
            "was refused rather than returned. Try again or pick a "
            "different persona.",
        )
    return {
        "code": rewritten,
        "persona": payload.persona,
        "language": payload.language,
        "code_verified_unchanged": True,
    }
