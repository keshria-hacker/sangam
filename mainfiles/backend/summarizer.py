"""
summarizer.py — Lightweight session summarizer (Implementation Plan Phase 5).

Called after assistant replies once a chat crosses MESSAGE_THRESHOLD
messages (checked every threshold so long chats keep rolling). Produces a
short structured summary, stores it on the Chat row and in the cross-session
memory vector store.

Failure contract: summarization is best-effort. Every failure is caught and
logged; callers fire-and-forget via asyncio.create_task.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .database import AsyncSessionLocal
from .llm import stream_completion
from .memory import store_memory
from .models import Chat, Message

logger = logging.getLogger(__name__)

# Summarize when a chat crosses N messages (checked with modulo so the
# threshold re-triggers every N messages in long conversations).
MESSAGE_THRESHOLD = 20

SUMMARIZE_PROMPT = """You are a concise conversation summarizer.
Given this conversation history, produce a 2-3 sentence summary covering:
1. The main topic or task
2. Key decisions or conclusions reached
3. Any open questions remaining

Be specific. Output only the summary text, no labels or formatting."""


async def should_summarize(chat_id: str, db: AsyncSession) -> bool:
    """True when the chat's message count crossed the latest threshold."""
    try:
        count = await db.scalar(
            select(func.count(Message.id)).where(Message.chat_id == chat_id)
        )
        return bool(count) and count % MESSAGE_THRESHOLD == 0
    except Exception as exc:  # noqa: BLE001
        logger.warning("should_summarize check failed: %s", exc)
        return False


async def summarize_chat_for_account(chat_id: str, model_id: str, user_id: str) -> None:
    """Run on a session owned by the background task."""
    async with AsyncSessionLocal() as db:
        await summarize_chat(chat_id, model_id, db, user_id=user_id)


async def summarize_chat(chat_id: str, model_id: str, db: AsyncSession, *, user_id: str = "") -> str | None:
    """Generate and persist a summary for the chat. Returns it, or None on failure."""
    try:
        scope = [Chat.id == chat_id]
        if user_id:
            scope.append(Chat.visible_to(user_id))
        chat = await db.scalar(select(Chat).where(*scope))
        if chat is None:
            return None
        recent = (await db.execute(
            select(Message.role, func.substr(Message.content, 1, 300).label("content"))
            .join(Chat, Chat.id == Message.chat_id).where(*scope)
            .order_by(Message.created_at.desc(), Message.id.desc()).limit(MESSAGE_THRESHOLD)
        )).all()
        messages = list(reversed(recent))
        if not messages:
            return None

        # Condense the most recent window (older context is reflected in the
        # existing rolling summary when present).
        convo = "\n".join(
            f"{m.role.upper()}: {m.content or ''}" for m in messages
        )
        if chat.summary:
            convo = f"[Previous summary]\n{chat.summary}\n\n[New messages]\n{convo}"

        summary_messages = [
            {"role": "system", "content": SUMMARIZE_PROMPT},
            {"role": "user", "content": convo},
        ]

        summary_text = ""
        async for chunk in stream_completion(
            model_id=model_id,
            messages=summary_messages,
            db=db,
            temperature=0.3,
            max_tokens=200,
            user_id=user_id or None,
        ):
            if isinstance(chunk, str):
                summary_text += chunk

        summary_text = summary_text.strip()
        if not summary_text:
            logger.info("summarize_chat(%s): model returned empty summary", chat_id)
            return None

        old_topics = (chat.key_topics or "").split(",")
        key_topics = list(dict.fromkeys([*_extract_topics(messages), *(word for word in old_topics if word)]))[:5]

        recorded_at = datetime.now(UTC)
        saved_chat = (await db.execute(update(Chat).where(
            *scope, Chat.project_id == chat.project_id, Chat.owner_id == chat.owner_id, Chat.updated_at == chat.updated_at,
            Chat.summarized_at == chat.summarized_at,
        ).values(
            summary=summary_text, key_topics=",".join(key_topics)[:500] or None,
            summarized_at=recorded_at, updated_at=Chat.updated_at,
        ).returning(Chat.id))).scalar_one_or_none()
        if saved_chat is None:
            await db.rollback()
            return None
        await db.commit()

        if await db.scalar(select(Chat.id).where(
            Chat.id == chat_id, Chat.visible_to(user_id),
            Chat.project_id.is_(None), Chat.use_saved_memory.is_(True),
            Chat.summarized_at == recorded_at,
        )):
            await store_memory(chat_id=chat_id, summary=summary_text, key_topics=key_topics, user_id=user_id)
        logger.info("summarize_chat(%s): stored summary (%d chars)", chat_id, len(summary_text))
        return summary_text
    except Exception as exc:  # noqa: BLE001 — best-effort by contract
        logger.warning("summarize_chat(%s) failed: %s", chat_id, exc)
        try:
            await db.rollback()
        except Exception:  # noqa: BLE001
            pass
        return None


def _extract_topics(messages: list, max_topics: int = 5) -> list[str]:
    """Very light keyword extraction: frequent non-stopword user words."""
    try:
        stopwords = {
            "the", "a", "an", "and", "or", "but", "is", "are", "was", "were",
            "to", "of", "in", "on", "for", "with", "that", "this", "it", "as",
            "at", "by", "from", "be", "have", "has", "had", "do", "does",
            "i", "you", "we", "they", "my", "your", "can", "could", "would",
            "how", "what", "why", "when", "where", "who", "not", "no", "yes",
        }
        counts: dict[str, int] = {}
        for m in messages:
            if m.role != "user":
                continue
            for word in (m.content or "").lower().split():
                w = "".join(c for c in word if c.isalnum())
                if len(w) > 3 and w not in stopwords:
                    counts[w] = counts.get(w, 0) + 1
        ranked = sorted(counts.items(), key=lambda kv: kv[1], reverse=True)
        return [w for w, _ in ranked[:max_topics]]
    except Exception:  # noqa: BLE001
        return []
