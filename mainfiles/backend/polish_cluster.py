"""polish_cluster.py — Phase 7 P7-17 polish cluster cores.

Mechanisms adapted (ideas only, Sangam-native code, no names/branding
in the product; credits in THIRD_PARTY_NOTICES.md +
ADAPTED_CODE_REGISTER.md A117):

- Conversational group chat: 2-6 named participants (each own model +
  persona), explicit speaking order (sequential / reverse /
  rotating-start), every speaker sees the transcript including earlier
  speakers in the same round, per-speaker redo that preserves the
  replaced version. Distinct from council/teams deliberation: this is
  an ongoing conversation the user steers turn by turn.
- Multi-speaker podcast studio: 1-4 speakers, episode profiles
  (presets + tone/length/language/audience/structure), editable script
  lines (full script control), per-line and whole-episode TTS render
  over the existing voice engines with honest lane availability —
  no engine means a labelled 503, never fake audio.
- Search focus presets + media lane: named focus presets transform
  the query deterministically (transform disclosed in the response)
  and a media (image/video) lane rides beside web results when the
  configured provider supplies one; otherwise the lane says so.

Tables live here on the shared ``Base`` metadata (the gotify.py
precedent); the Alembic revision mirrors them.
"""
from __future__ import annotations

import json
import re
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Text, select
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base

# ---------------------------------------------------------------- group chat
ORDER_MODES = ("sequential", "reverse", "rotating_start")
MAX_PARTICIPANTS = 6
MIN_PARTICIPANTS = 2
MAX_TRANSCRIPT_MESSAGES = 60


class GroupConversation(Base):
    __tablename__ = "group_conversations"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    title: Mapped[str] = mapped_column(Text, default="Group chat")
    participants_json: Mapped[str] = mapped_column(Text, default="[]")
    order_mode: Mapped[str] = mapped_column(Text, default="sequential")
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC))


class GroupMessage(Base):
    __tablename__ = "group_messages"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    group_id: Mapped[str] = mapped_column(Text, index=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    # "user" for the human, else the participant id.
    speaker_id: Mapped[str] = mapped_column(Text)
    speaker_name: Mapped[str] = mapped_column(Text, default="")
    role: Mapped[str] = mapped_column(Text, default="assistant")
    content: Mapped[str] = mapped_column(Text, default="")
    model: Mapped[str | None] = mapped_column(Text, nullable=True)
    round_no: Mapped[int] = mapped_column(default=0)
    position: Mapped[int] = mapped_column(default=0)
    # JSON list of replaced contents (per-speaker redo history).
    versions_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))


def _loads(raw: str | None, fallback: Any) -> Any:
    try:
        value = json.loads(raw or "")
    except (ValueError, TypeError):
        return fallback
    return value if type(value) is type(fallback) else fallback


def validate_participants(participants: Any) -> list[dict]:
    """Normalise participants or raise ValueError with the reason."""
    if not isinstance(participants, list) or not (
            MIN_PARTICIPANTS <= len(participants) <= MAX_PARTICIPANTS):
        raise ValueError(
            f"A group chat needs {MIN_PARTICIPANTS}-{MAX_PARTICIPANTS} participants.")
    out, seen = [], set()
    for i, p in enumerate(participants):
        if not isinstance(p, dict):
            raise ValueError("Each participant must be an object.")
        name = str(p.get("name") or "").strip()[:60]
        model = str(p.get("model") or "").strip()[:200]
        if not name or not model:
            raise ValueError("Each participant needs a name and a model.")
        pid = re.sub(r"[^a-z0-9_-]", "-", str(p.get("id") or name).strip().lower())[:40] \
            or f"speaker-{i + 1}"
        if pid == "user" or pid in seen:
            pid = f"{pid}-{i + 1}"
        seen.add(pid)
        out.append({"id": pid, "name": name, "model": model,
                    "system_prompt": str(p.get("system_prompt") or "")[:2000]})
    return out


def speaking_order(participants: list[dict], order_mode: str,
                   round_no: int, only: list[str] | None = None) -> list[dict]:
    """The speakers for one round, in speaking order.

    ``only`` restricts to a subset (ids) while keeping the mode's
    relative order. rotating_start moves the first speaker each round
    so nobody always frames the discussion.
    """
    chosen = [p for p in participants if not only or p["id"] in only]
    if order_mode == "reverse":
        return list(reversed(chosen))
    if order_mode == "rotating_start" and len(chosen) > 1:
        shift = (round_no - 1) % len(chosen)
        return chosen[shift:] + chosen[:shift]
    return chosen


def group_out(group: GroupConversation, messages: list[GroupMessage] | None = None) -> dict:
    data = {
        "id": group.id, "title": group.title,
        "participants": _loads(group.participants_json, []),
        "order_mode": group.order_mode,
        "created_at": group.created_at.isoformat() if group.created_at else None,
        "updated_at": group.updated_at.isoformat() if group.updated_at else None,
    }
    if messages is not None:
        data["messages"] = [group_message_out(m) for m in messages]
    return data


def group_message_out(msg: GroupMessage) -> dict:
    return {
        "id": msg.id, "speaker_id": msg.speaker_id,
        "speaker_name": msg.speaker_name, "role": msg.role,
        "content": msg.content, "model": msg.model,
        "round_no": msg.round_no, "position": msg.position,
        "versions": _loads(msg.versions_json, []),
        "created_at": msg.created_at.isoformat() if msg.created_at else None,
    }


async def _collect(model_id: str, messages: list[dict], db: Any, user_id: str) -> str:
    from . import llm  # noqa: PLC0415 — lazy: provider graph loads on first turn

    parts: list[str] = []
    async for chunk in llm.stream_completion(
            model_id, messages, db, user_id=user_id, usage_modality="chat"):
        text = chunk if isinstance(chunk, str) else getattr(chunk, "text", "") or ""
        if text:
            parts.append(text)
    return "".join(parts).strip()


def _speaker_prompt(participant: dict, participants: list[dict],
                    transcript: list[dict], instruction: str = "") -> list[dict]:
    others = ", ".join(p["name"] for p in participants if p["id"] != participant["id"])
    system = (
        f"You are {participant['name']} in a group conversation with {others} "
        "and the user. Reply as yourself only — do not speak for the others, "
        "do not prefix your reply with your name. Build on what was actually "
        "said; disagree plainly when you do.")
    if participant.get("system_prompt"):
        system += f"\nYour persona: {participant['system_prompt']}"
    lines = []
    for m in transcript[-MAX_TRANSCRIPT_MESSAGES:]:
        who = "User" if m["speaker_id"] == "user" else m["speaker_name"]
        lines.append(f"{who}: {m['content']}")
    user = "Conversation so far:\n" + "\n\n".join(lines)
    if instruction:
        user += f"\n\nRedo instruction from the user: {instruction}"
    user += f"\n\nNow reply as {participant['name']}."
    return [{"role": "system", "content": system},
            {"role": "user", "content": user}]


async def run_group_turn(db: Any, group: GroupConversation, *, content: str,
                         only: list[str] | None = None) -> dict:
    """One user turn -> each speaker replies in speaking order.

    A speaker whose model fails is reported in ``failures`` and gets
    no fabricated message; the remaining speakers still reply.
    Caller commits.
    """
    participants = _loads(group.participants_json, [])
    group_id, user_id, order_mode = group.id, group.user_id, group.order_mode
    rows = list(await db.scalars(
        select(GroupMessage).where(GroupMessage.group_id == group_id)
        .order_by(GroupMessage.round_no, GroupMessage.position, GroupMessage.created_at)))
    round_no = (max((r.round_no for r in rows), default=0)) + 1
    user_msg = GroupMessage(
        id=f"gm-{uuid.uuid4().hex[:12]}", group_id=group_id, user_id=user_id,
        speaker_id="user", speaker_name="You", role="user",
        content=content[:8000], round_no=round_no, position=0)
    db.add(user_msg)
    await db.flush()
    transcript = [group_message_out(r) for r in rows] + [group_message_out(user_msg)]
    user_out = transcript[-1]
    speakers = speaking_order(participants, order_mode, round_no, only)
    # Commit before any model call: the completion path writes its
    # usage ledger on another session, and SQLite has one writer —
    # holding this transaction open across speakers would lock it.
    await db.commit()
    replies, failures = [], []
    for pos, participant in enumerate(speakers, start=1):
        try:
            text = await _collect(
                participant["model"],
                _speaker_prompt(participant, participants, transcript),
                db, user_id)
            if not text:
                raise RuntimeError("model returned an empty reply")
        except Exception as exc:  # noqa: BLE001 — one speaker never blocks the rest
            failures.append({"speaker_id": participant["id"],
                             "speaker_name": participant["name"],
                             "error": f"{type(exc).__name__}: {exc}"[:300]})
            continue
        msg = GroupMessage(
            id=f"gm-{uuid.uuid4().hex[:12]}", group_id=group_id,
            user_id=user_id, speaker_id=participant["id"],
            speaker_name=participant["name"], role="assistant",
            content=text, model=participant["model"],
            round_no=round_no, position=pos)
        db.add(msg)
        await db.flush()
        out = group_message_out(msg)
        await db.commit()
        transcript.append(out)
        replies.append(out)
    fresh = await db.get(GroupConversation, group_id)
    if fresh is not None:
        fresh.updated_at = datetime.now(UTC)
        await db.flush()
    return {"round_no": round_no,
            "speaking_order": [p["id"] for p in speakers],
            "user_message": user_out,
            "replies": replies, "failures": failures}


async def redo_group_message(db: Any, group: GroupConversation,
                             msg: GroupMessage, *, instruction: str = "") -> dict:
    """Regenerate one speaker's message from the transcript before it.

    The replaced text is kept in ``versions``; later messages stay as
    they were (the response flags that they now follow a changed
    message). Caller commits.
    """
    participants = _loads(group.participants_json, [])
    participant = next((p for p in participants if p["id"] == msg.speaker_id), None)
    if participant is None:
        raise ValueError("That speaker is no longer in the group.")
    rows = list(await db.scalars(
        select(GroupMessage).where(GroupMessage.group_id == group.id)
        .order_by(GroupMessage.round_no, GroupMessage.position, GroupMessage.created_at)))
    before, later = [], 0
    for row in rows:
        if row.id == msg.id:
            later = len(rows) - len(before) - 1
            break
        before.append(group_message_out(row))
    group_id, user_id, msg_id = group.id, group.user_id, msg.id
    old_content, old_versions = msg.content, msg.versions_json
    # Release the read transaction before the model call (usage-ledger
    # writer on another session; SQLite single-writer).
    await db.commit()
    text = await _collect(
        participant["model"],
        _speaker_prompt(participant, participants, before, instruction),
        db, user_id)
    if not text:
        raise RuntimeError("model returned an empty reply")
    msg = await db.get(GroupMessage, msg_id)
    versions = _loads(old_versions, [])
    versions.append(old_content)
    msg.versions_json = json.dumps(versions[-10:])
    msg.content = text
    msg.model = participant["model"]
    fresh = await db.get(GroupConversation, group_id)
    if fresh is not None:
        fresh.updated_at = datetime.now(UTC)
    await db.flush()
    return {"message": group_message_out(msg),
            "later_messages_follow_changed_text": later}


# ------------------------------------------------------------------- podcast
MAX_SPEAKERS = 4
MAX_SCRIPT_LINES = 200
EPISODE_PROFILES = {
    "explainer": {"label": "Explainer", "structure": "hook, core idea, examples, recap",
                  "tone": "clear and curious"},
    "interview": {"label": "Interview", "structure": "intro, questions with follow-ups, closing takeaway",
                  "tone": "warm and probing"},
    "debate": {"label": "Debate", "structure": "opening positions, rebuttals, synthesis",
               "tone": "sharp but fair"},
    "story": {"label": "Story", "structure": "scene, tension, turning point, resolution",
              "tone": "narrative and vivid"},
    "news_brief": {"label": "News brief", "structure": "headline, what happened, why it matters, what next",
                   "tone": "concise and neutral"},
    "custom": {"label": "Custom", "structure": "", "tone": ""},
}


class PodcastEpisode(Base):
    __tablename__ = "podcast_episodes"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    title: Mapped[str] = mapped_column(Text, default="Untitled episode")
    topic: Mapped[str] = mapped_column(Text, default="")
    source_text: Mapped[str] = mapped_column(Text, default="")
    profile_json: Mapped[str] = mapped_column(Text, default="{}")
    speakers_json: Mapped[str] = mapped_column(Text, default="[]")
    script_json: Mapped[str] = mapped_column(Text, default="[]")
    script_source: Mapped[str] = mapped_column(Text, default="")  # model|manual|extractive_fallback
    status: Mapped[str] = mapped_column(Text, default="draft")  # draft|scripted|rendered
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC))


def validate_speakers(speakers: Any) -> list[dict]:
    if not isinstance(speakers, list) or not (1 <= len(speakers) <= MAX_SPEAKERS):
        raise ValueError(f"A podcast needs 1-{MAX_SPEAKERS} speakers.")
    out, seen = [], set()
    for s in speakers:
        if not isinstance(s, dict):
            raise ValueError("Each speaker must be an object.")
        name = str(s.get("name") or "").strip()[:60]
        if not name:
            raise ValueError("Each speaker needs a name.")
        if name.lower() in seen:
            raise ValueError(f"Duplicate speaker name: {name}.")
        seen.add(name.lower())
        out.append({"name": name,
                    "role": str(s.get("role") or "")[:80],
                    "voice": str(s.get("voice") or "")[:80],
                    "personality": str(s.get("personality") or "")[:500]})
    return out


def validate_profile(profile: Any) -> dict:
    profile = profile if isinstance(profile, dict) else {}
    preset = str(profile.get("preset") or "explainer")
    if preset not in EPISODE_PROFILES:
        raise ValueError(f"Unknown episode profile: {preset}. "
                         f"Use: {', '.join(EPISODE_PROFILES)}.")
    base = EPISODE_PROFILES[preset]
    length = profile.get("length_minutes", 5)
    if not isinstance(length, (int, float)) or isinstance(length, bool) \
            or not 1 <= length <= 60:
        raise ValueError("length_minutes must be between 1 and 60.")
    return {"preset": preset,
            "tone": str(profile.get("tone") or base["tone"])[:120],
            "structure": str(profile.get("structure") or base["structure"])[:300],
            "length_minutes": length,
            "language": str(profile.get("language") or "English")[:40],
            "audience": str(profile.get("audience") or "")[:200]}


def validate_script(script: Any, speakers: list[dict]) -> list[dict]:
    if not isinstance(script, list) or len(script) > MAX_SCRIPT_LINES:
        raise ValueError(f"Script must be a list of at most {MAX_SCRIPT_LINES} lines.")
    names = {s["name"].lower(): s["name"] for s in speakers}
    out = []
    for line in script:
        if not isinstance(line, dict):
            raise ValueError("Each script line must be an object.")
        speaker = names.get(str(line.get("speaker") or "").strip().lower())
        text = str(line.get("text") or "").strip()
        if speaker is None:
            raise ValueError(f"Script speaker is not in the cast: {line.get('speaker')!r}.")
        if not text:
            raise ValueError("Script lines need text.")
        pause = line.get("pause_ms", 250)
        if not isinstance(pause, int) or isinstance(pause, bool) or not 0 <= pause <= 5000:
            raise ValueError("pause_ms must be an integer between 0 and 5000.")
        out.append({"speaker": speaker, "text": text[:2000], "pause_ms": pause})
    return out


def episode_out(ep: PodcastEpisode) -> dict:
    return {
        "id": ep.id, "title": ep.title, "topic": ep.topic,
        "source_text": ep.source_text,
        "profile": _loads(ep.profile_json, {}),
        "speakers": _loads(ep.speakers_json, []),
        "script": _loads(ep.script_json, []),
        "script_source": ep.script_source, "status": ep.status,
        "created_at": ep.created_at.isoformat() if ep.created_at else None,
        "updated_at": ep.updated_at.isoformat() if ep.updated_at else None,
    }


def parse_script_reply(text: str, speakers: list[dict]) -> list[dict]:
    """Parse a model script reply: JSON list, else ``Name: line`` lines."""
    start, end = text.find("["), text.rfind("]")
    if start >= 0 and end > start:
        try:
            return validate_script(json.loads(text[start:end + 1]), speakers)
        except (ValueError, TypeError):
            pass
    names = {s["name"].lower(): s["name"] for s in speakers}
    lines = []
    for raw in text.splitlines():
        match = re.match(r"^\s*([^:]{1,60}):\s*(.+)$", raw)
        if match and match.group(1).strip().lower() in names:
            lines.append({"speaker": names[match.group(1).strip().lower()],
                          "text": match.group(2).strip(), "pause_ms": 250})
    return validate_script(lines, speakers) if lines else []


def extractive_script(ep: PodcastEpisode, speakers: list[dict],
                      profile: dict) -> list[dict]:
    """Deterministic fallback script from the topic/source — labelled,
    never passed off as model-written."""
    source = (ep.source_text or ep.topic or ep.title).strip()
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", source) if s.strip()]
    if not sentences:
        sentences = [ep.topic or ep.title]
    target = max(4, min(40, int(profile.get("length_minutes", 5)) * 6))
    lines = []
    host = speakers[0]["name"]
    lines.append({"speaker": host,
                  "text": f"Welcome. Today: {ep.topic or ep.title}.",
                  "pause_ms": 400})
    idx = 0
    while len(lines) < target - 1:
        speaker = speakers[idx % len(speakers)]["name"]
        lines.append({"speaker": speaker,
                      "text": sentences[idx % len(sentences)][:500],
                      "pause_ms": 250})
        idx += 1
        if idx >= len(sentences) and len(speakers) == 1 and idx > target:
            break
    lines.append({"speaker": host, "text": "That is the episode. Thanks for listening.",
                  "pause_ms": 0})
    return lines


async def generate_script(db: Any, ep: PodcastEpisode, *, model: str) -> dict:
    """Model-written script when a model answers; extractive fallback
    (labelled) otherwise. Caller commits."""
    speakers = _loads(ep.speakers_json, [])
    profile = _loads(ep.profile_json, {})
    cast = "; ".join(
        f"{s['name']}" + (f" ({s['role']})" if s.get("role") else "")
        + (f" — {s['personality']}" if s.get("personality") else "")
        for s in speakers)
    target_lines = max(6, min(80, int(profile.get("length_minutes", 5)) * 8))
    prompt = [
        {"role": "system", "content":
         "You write podcast scripts. Reply with ONLY a JSON list of "
         '{"speaker": name, "text": line} objects, no markdown.'},
        {"role": "user", "content":
         f"Episode: {ep.title}\nTopic: {ep.topic}\nCast ({len(speakers)}): {cast}\n"
         f"Profile: {profile.get('preset')}; tone {profile.get('tone')}; "
         f"structure {profile.get('structure')}; language {profile.get('language')}; "
         f"audience {profile.get('audience') or 'general'}.\n"
         f"About {target_lines} lines, spoken naturally, each line 1-3 sentences. "
         + (f"Base it on this source material:\n{ep.source_text[:6000]}"
            if ep.source_text else "No source material — use general knowledge and "
            "avoid inventing precise figures.")},
    ]
    script, source, error = [], "extractive_fallback", None
    if model:
        try:
            text = await _collect(model, prompt, db, ep.user_id)
            script = parse_script_reply(text, speakers)
            if script:
                source = "model"
        except Exception as exc:  # noqa: BLE001 — fallback is labelled, not hidden
            error = f"{type(exc).__name__}: {exc}"[:300]
    if not script:
        script = extractive_script(ep, speakers, profile)
    ep.script_json = json.dumps(script)
    ep.script_source = source
    ep.status = "scripted"
    ep.updated_at = datetime.now(UTC)
    await db.flush()
    return {"script": script, "script_source": source, "model_error": error}


def tts_lanes() -> dict:
    """Honest TTS lane report: which engine/voices can render now."""
    try:
        from .voice import list_voices, voice_status  # noqa: PLC0415 — lazy: engines load on first use

        status = voice_status()
        voices = [{"id": v.id, "name": v.name, "engine": v.engine}
                  for v in list_voices()]
        engine = status.get("tts_engine")
    except Exception as exc:  # noqa: BLE001 — report, never crash the studio
        return {"available": False, "engine": None, "voices": [],
                "detail": f"Voice status unavailable: {type(exc).__name__}"}
    return {"available": bool(engine), "engine": engine, "voices": voices,
            "detail": ("Ready to render." if engine else
                       "No TTS engine is available. Install a local engine or "
                       "configure a voice endpoint in Voice settings; the "
                       "script stays saved and editable meanwhile.")}


# ------------------------------------------------------------- search focus
FOCUS_PRESETS = {
    "all": {"label": "All web", "suffix": "", "category": "general",
            "description": "Unfiltered web results."},
    "academic": {"label": "Academic",
                 "suffix": "(site:arxiv.org OR site:pubmed.ncbi.nlm.nih.gov OR "
                           "site:semanticscholar.org OR site:scholar.google.com)",
                 "category": "general",
                 "description": "Papers and scholarly sources."},
    "news": {"label": "News", "suffix": "latest news", "category": "general",
             "description": "Recent reporting; newest first where dated."},
    "code": {"label": "Code",
             "suffix": "(site:github.com OR site:stackoverflow.com OR site:gitlab.com)",
             "category": "general", "description": "Repositories and Q&A."},
    "docs": {"label": "Docs", "suffix": "documentation reference",
             "category": "general", "description": "Official documentation first."},
    "discussion": {"label": "Discussion",
                   "suffix": "(site:reddit.com OR site:news.ycombinator.com)",
                   "category": "general", "description": "Forums and community threads."},
    "images": {"label": "Images", "suffix": "", "category": "images",
               "description": "Image results lane."},
    "videos": {"label": "Videos", "suffix": "", "category": "videos",
               "description": "Video results lane."},
}


def effective_query(query: str, focus: str) -> str:
    preset = FOCUS_PRESETS[focus]
    return f"{query} {preset['suffix']}".strip() if preset["suffix"] else query


def _result_out(r: Any) -> dict:
    return {"title": r.title, "url": r.url, "snippet": r.snippet,
            "published_at": getattr(r, "published_at", None),
            "kind": getattr(r, "kind", "web"),
            "media_url": getattr(r, "media_url", None)}


async def focused_search(query: str, *, focus: str = "all",
                         max_results: int = 8) -> dict:
    """Web results under a focus preset + a media lane beside them.

    The media lane is real only when the configured provider supplies
    image/video categories; otherwise it returns empty with the honest
    reason instead of pretending. A media-lane failure never fails the
    web lane (and vice versa for image/video focus).
    """
    from . import websearch  # noqa: PLC0415 — lazy: search stack on first query

    if focus not in FOCUS_PRESETS:
        raise ValueError(f"Unknown focus preset: {focus}. "
                         f"Use: {', '.join(FOCUS_PRESETS)}.")
    provider = websearch.configured_search_provider()
    eff = effective_query(query, focus)
    category = FOCUS_PRESETS[focus]["category"]
    results: list[dict] = []
    media: list[dict] = []
    web_error = media_error = None
    if category == "general":
        found = await websearch.web_search(eff, max_results=max_results,
                                           provider=provider)
        results = [_result_out(r) for r in found]
        if focus == "news":
            results.sort(key=lambda r: r["published_at"] or "", reverse=True)
        # Media lane beside web results.
        try:
            found_media = await websearch.web_search(
                query, max_results=6, provider=provider, category="images")
            media = [_result_out(r) for r in found_media]
        except RuntimeError as exc:
            media_error = str(exc)
    else:
        try:
            found_media = await websearch.web_search(
                query, max_results=max_results, provider=provider,
                category=category)
            media = [_result_out(r) for r in found_media]
        except RuntimeError as exc:
            media_error = str(exc)
        try:
            found = await websearch.web_search(query, max_results=max_results,
                                               provider=provider)
            results = [_result_out(r) for r in found]
        except RuntimeError as exc:
            web_error = str(exc)
        if media_error and web_error:
            raise RuntimeError(media_error)
    return {
        "query": query, "effective_query": eff, "focus": focus,
        "focus_label": FOCUS_PRESETS[focus]["label"], "provider": provider,
        "results": results, "media": media,
        "media_status": ("ok" if media else
                         (media_error or "No media results for this query.")),
        "web_error": web_error,
    }
