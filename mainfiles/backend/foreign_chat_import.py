"""Foreign chat-export parsers (Phase 7, P7-1).

Idea-level adaptation only: the *idea* that a user can bring their
conversations from another chat product into Sangam. Every parser here
is Sangam's own code, written against the export shapes those products
document/produce; no upstream code, names or branding are used in the
product surface (format ids below are internal).

Supported shapes
----------------
- ``chatgpt``: the ``conversations.json`` from a ChatGPT data export —
  a list of conversations, each with a ``mapping`` node tree and a
  ``current_node`` leaf. The visible branch is recovered by walking
  ``parent`` links from ``current_node``; without one, nodes are taken
  in ``create_time`` order. Tool/system-hidden nodes and non-text
  content parts (images, code-interpreter output, …) are skipped and
  counted, never invented.
- ``claude``: the ``conversations.json`` from a Claude data export —
  a list (or ``{"conversations": [...]}``) of conversations with
  ``chat_messages`` whose ``sender`` is ``human``/``assistant`` and
  whose text is in ``text`` and/or ``content`` text blocks.
- ``gemini``: a Google Takeout "Gemini Apps" activity export, either
  ``MyActivity.json`` (entries titled ``Prompted …``) or the matching
  ``MyActivity.html``. Takeout records the prompt and the time; a
  reply is only imported when the entry actually carries one
  (``details``/``subtitles`` text) — a prompt-only entry imports as a
  one-message conversation, honestly, rather than fabricating a reply.
  Consecutive entries are NOT merged into one conversation: Takeout
  gives no conversation id, so each entry is its own chat.

Anything else raises :class:`ForeignImportError` with a message that
names what was expected. Caps bound one import so a hostile or corrupt
file cannot exhaust memory: at most ``MAX_CONVERSATIONS`` chats,
``MAX_MESSAGES`` messages total, ``MAX_MESSAGE_CHARS`` per message
(longer messages are truncated and counted, not silently dropped).
"""

from __future__ import annotations

import hashlib
import html as _html
import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime

MAX_CONVERSATIONS = 2_000
MAX_MESSAGES = 50_000
MAX_MESSAGE_CHARS = 200_000
MAX_TITLE_CHARS = 255

_FORMAT_LABELS = {
    "chatgpt": "ChatGPT export",
    "claude": "Claude export",
    "gemini": "Gemini (Google Takeout) export",
}


class ForeignImportError(ValueError):
    """The file is not a supported foreign chat export."""


_SURROGATE_RE = re.compile("[\ud800-\udfff]")


def _clean_surrogates(text: str) -> str:
    return _SURROGATE_RE.sub("\ufffd", text or "")


@dataclass
class ImportedMessage:
    role: str  # "user" | "assistant" | "system"
    content: str
    model: str | None = None
    created_at: datetime | None = None


@dataclass
class ImportedConversation:
    title: str
    messages: list[ImportedMessage]
    model: str = ""
    created_at: datetime | None = None
    updated_at: datetime | None = None
    source_id: str | None = None

    @property
    def fingerprint(self) -> str:
        """Stable content identity for re-import deduplication.

        Hashes title + ordered (role, content) pairs, so importing the
        same export twice — or an overlapping export containing the
        same conversation — is recognised even if the source id or
        timestamps differ in spelling. Editing a message in the source
        product changes the fingerprint and imports as a new chat,
        which is the honest behaviour (it is a different transcript).
        """
        digest = hashlib.sha256()
        digest.update(self.title.strip().encode("utf-8", "replace"))
        for message in self.messages:
            digest.update(b"\0")
            digest.update(message.role.encode("utf-8"))
            digest.update(b"\0")
            digest.update(message.content.encode("utf-8", "replace"))
        return digest.hexdigest()


@dataclass
class ForeignImport:
    format: str
    conversations: list[ImportedConversation]
    skipped_empty: int = 0
    skipped_parts: int = 0
    truncated_messages: int = 0

    @property
    def label(self) -> str:
        return _FORMAT_LABELS.get(self.format, self.format)

    @property
    def message_count(self) -> int:
        return sum(len(c.messages) for c in self.conversations)


@dataclass
class _Collector:
    conversations: list[ImportedConversation] = field(default_factory=list)
    skipped_empty: int = 0
    skipped_parts: int = 0
    truncated_messages: int = 0
    _messages: int = 0

    def add(self, conversation: ImportedConversation) -> None:
        cleaned: list[ImportedMessage] = []
        for message in conversation.messages:
            # FIX14-BACKEND: JSON exports can carry lone surrogates
            # ("\ud800") — they crashed the fingerprint hash and
            # would crash storage. Replace with U+FFFD so the
            # conversation imports honestly instead of 422/500.
            content = _clean_surrogates(message.content).strip("\n")
            if not content.strip():
                self.skipped_parts += 1
                continue
            if len(content) > MAX_MESSAGE_CHARS:
                content = content[:MAX_MESSAGE_CHARS]
                self.truncated_messages += 1
            cleaned.append(ImportedMessage(
                role=message.role, content=content,
                model=(message.model or None) and str(message.model)[:64],
                created_at=message.created_at,
            ))
        if not cleaned:
            self.skipped_empty += 1
            return
        if len(self.conversations) >= MAX_CONVERSATIONS:
            raise ForeignImportError(
                f"This export has more than {MAX_CONVERSATIONS:,} conversations. "
                "Split it and import in parts.")
        self._messages += len(cleaned)
        if self._messages > MAX_MESSAGES:
            raise ForeignImportError(
                f"This export has more than {MAX_MESSAGES:,} messages. "
                "Split it and import in parts.")
        conversation.messages = cleaned
        conversation.title = _clean_surrogates(
            conversation.title).strip()[:MAX_TITLE_CHARS] \
            or _title_from_messages(cleaned)
        conversation.model = _clean_surrogates(conversation.model)[:64]
        self.conversations.append(conversation)

    def finish(self, format_id: str) -> ForeignImport:
        if not self.conversations:
            raise ForeignImportError(
                f"No conversations with messages were found in this {_FORMAT_LABELS[format_id]}.")
        return ForeignImport(
            format=format_id, conversations=self.conversations,
            skipped_empty=self.skipped_empty, skipped_parts=self.skipped_parts,
            truncated_messages=self.truncated_messages,
        )


def _title_from_messages(messages: list[ImportedMessage]) -> str:
    for message in messages:
        if message.role == "user" and message.content.strip():
            return message.content.strip().splitlines()[0][:80]
    return "Imported conversation"


def _epoch(value) -> datetime | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            return datetime.fromtimestamp(float(value), tz=UTC).replace(tzinfo=None)
        except (OverflowError, OSError, ValueError):
            return None
    return None


def _iso(value) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        try:
            parsed = parsed.astimezone(UTC).replace(tzinfo=None)
        except (OverflowError, ValueError):
            return None
    return parsed


# ---------------------------------------------------------------- ChatGPT

def _chatgpt_text(content, collector: _Collector) -> str:
    if not isinstance(content, dict):
        return ""
    content_type = content.get("content_type")
    if content_type not in ("text", "multimodal_text", None):
        collector.skipped_parts += 1
        return ""
    parts = content.get("parts")
    if not isinstance(parts, list):
        text = content.get("text")
        return text if isinstance(text, str) else ""
    out: list[str] = []
    for part in parts:
        if isinstance(part, str):
            out.append(part)
        elif isinstance(part, dict) and isinstance(part.get("text"), str):
            out.append(part["text"])
        else:
            # Image / audio / file parts have no text to import; the
            # export does not carry the bytes inline, so count & skip.
            collector.skipped_parts += 1
    return "\n".join(out)


def _parse_chatgpt(data: list) -> ForeignImport:
    collector = _Collector()
    for entry in data:
        if not isinstance(entry, dict) or not isinstance(entry.get("mapping"), dict):
            collector.skipped_empty += 1
            continue
        mapping = entry["mapping"]
        # Recover the visible branch: current_node -> parent chain.
        ordered: list[dict] = []
        current = entry.get("current_node")
        seen: set[str] = set()
        while isinstance(current, str) and current in mapping and current not in seen:
            seen.add(current)
            node = mapping[current]
            if isinstance(node, dict):
                ordered.append(node)
                current = node.get("parent")
            else:
                break
        ordered.reverse()
        if not ordered:
            nodes = [n for n in mapping.values() if isinstance(n, dict)]
            def _sort_key(n):
                msg = n.get("message")
                stamp = msg.get("create_time") if isinstance(msg, dict) \
                    else None
                return float(stamp) if isinstance(stamp, (int, float)) \
                    and not isinstance(stamp, bool) else 0.0

            nodes.sort(key=_sort_key)
            ordered = nodes
        messages: list[ImportedMessage] = []
        model = entry.get("default_model_slug") or ""
        for node in ordered:
            message = node.get("message")
            if not isinstance(message, dict):
                continue
            author = message.get("author") or {}
            role = author.get("role") if isinstance(author, dict) else None
            if role not in ("user", "assistant", "system"):
                # tool / function nodes are machinery, not conversation.
                collector.skipped_parts += 1
                continue
            metadata = message.get("metadata") or {}
            if isinstance(metadata, dict) and metadata.get("is_visually_hidden_from_conversation"):
                collector.skipped_parts += 1
                continue
            text = _chatgpt_text(message.get("content"), collector)
            msg_model = metadata.get("model_slug") if isinstance(metadata, dict) else None
            if role == "assistant" and isinstance(msg_model, str) and msg_model:
                model = model or msg_model
            messages.append(ImportedMessage(
                role=role, content=text,
                model=msg_model if isinstance(msg_model, str) else None,
                created_at=_epoch(message.get("create_time")),
            ))
        collector.add(ImportedConversation(
            title=entry.get("title") if isinstance(entry.get("title"), str) else "",
            messages=messages, model=model if isinstance(model, str) else "",
            created_at=_epoch(entry.get("create_time")),
            updated_at=_epoch(entry.get("update_time")),
            source_id=str(entry.get("id") or entry.get("conversation_id") or "") or None,
        ))
    return collector.finish("chatgpt")


# ----------------------------------------------------------------- Claude

def _claude_text(message: dict, collector: _Collector) -> str:
    blocks = message.get("content")
    if isinstance(blocks, list) and blocks:
        out: list[str] = []
        for block in blocks:
            if isinstance(block, dict) and block.get("type") == "text" \
                    and isinstance(block.get("text"), str):
                out.append(block["text"])
            elif isinstance(block, dict):
                # thinking / tool_use / image blocks: not conversation text.
                collector.skipped_parts += 1
        if out:
            return "\n".join(out)
    text = message.get("text")
    return text if isinstance(text, str) else ""


def _parse_claude(data) -> ForeignImport:
    entries = data.get("conversations") if isinstance(data, dict) else data
    if not isinstance(entries, list):
        raise ForeignImportError("This Claude export has no conversations list.")
    collector = _Collector()
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("chat_messages"), list):
            collector.skipped_empty += 1
            continue
        messages: list[ImportedMessage] = []
        for raw in entry["chat_messages"]:
            if not isinstance(raw, dict):
                collector.skipped_parts += 1
                continue
            sender = raw.get("sender")
            role = {"human": "user", "assistant": "assistant"}.get(sender)
            if role is None:
                collector.skipped_parts += 1
                continue
            messages.append(ImportedMessage(
                role=role, content=_claude_text(raw, collector),
                created_at=_iso(raw.get("created_at")),
            ))
        collector.add(ImportedConversation(
            title=entry.get("name") if isinstance(entry.get("name"), str) else "",
            messages=messages,
            created_at=_iso(entry.get("created_at")),
            updated_at=_iso(entry.get("updated_at")),
            source_id=str(entry.get("uuid") or "") or None,
        ))
    return collector.finish("claude")


# ----------------------------------------------------------------- Gemini

_PROMPTED = re.compile(r"^Prompted\s+", re.IGNORECASE)


def _gemini_entry_conversation(entry: dict, collector: _Collector) -> ImportedConversation | None:
    title = entry.get("title")
    if not isinstance(title, str) or not _PROMPTED.match(title.strip()):
        return None
    prompt = _PROMPTED.sub("", title.strip(), count=1).strip()
    if not prompt:
        return None
    stamp = _iso(entry.get("time"))
    messages = [ImportedMessage(role="user", content=prompt, created_at=stamp)]
    # A reply is imported only when the entry really carries one.
    reply_parts: list[str] = []
    for key in ("details", "subtitles"):
        value = entry.get(key)
        items = value if isinstance(value, list) else [value]
        for item in items:
            text = item.get("name") if isinstance(item, dict) else item
            if isinstance(text, str) and text.strip() \
                    and not text.strip().lower().startswith(("used gemini", "gemini apps")):
                reply_parts.append(text.strip())
    if reply_parts:
        messages.append(ImportedMessage(
            role="assistant", content="\n".join(reply_parts), created_at=stamp))
    return ImportedConversation(
        title=prompt.splitlines()[0][:80], messages=messages,
        created_at=stamp, updated_at=stamp,
    )


def _parse_gemini_json(data: list) -> ForeignImport:
    collector = _Collector()
    matched = 0
    for entry in data:
        if not isinstance(entry, dict):
            continue
        header = entry.get("header")
        if isinstance(header, str) and header and "gemini" not in header.lower() \
                and "bard" not in header.lower():
            continue
        conversation = _gemini_entry_conversation(entry, collector)
        if conversation is None:
            continue
        matched += 1
        collector.add(conversation)
    if not matched:
        raise ForeignImportError(
            "No Gemini prompts were found. Choose the MyActivity.json from the "
            "Gemini Apps folder of a Google Takeout export.")
    return collector.finish("gemini")


def _parse_gemini_html(text: str) -> ForeignImport:
    # Takeout HTML renders each activity as a block whose text starts
    # with "Prompted …" followed by a timestamp line. Strip tags to
    # text lines and take each Prompted line as one prompt; replies are
    # not reliably present in this shape, so none are invented.
    plain = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", text)
    plain = re.sub(r"(?i)<br\s*/?>|</(div|p|li|tr|h\d)>", "\n", plain)
    plain = re.sub(r"<[^>]+>", " ", plain)
    lines = [_html.unescape(line).strip() for line in plain.splitlines()]
    collector = _Collector()
    matched = 0
    for raw_line in lines:
        line = re.sub(r"\s+", " ", raw_line).strip()
        if not _PROMPTED.match(line):
            continue
        prompt = _PROMPTED.sub("", line, count=1).strip()
        # Drop a trailing Takeout timestamp glued onto the same line.
        prompt = re.sub(
            r"\s+(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+\d{1,2},\s+\d{4}.*$",
            "", prompt).strip()
        if not prompt:
            continue
        matched += 1
        collector.add(ImportedConversation(
            title=prompt.splitlines()[0][:80],
            messages=[ImportedMessage(role="user", content=prompt)],
        ))
    if not matched:
        raise ForeignImportError(
            "No Gemini prompts were found in this HTML file. Choose the "
            "MyActivity.html from the Gemini Apps folder of a Google Takeout export.")
    return collector.finish("gemini")


# ------------------------------------------------------------------ entry

_UNSUPPORTED = (
    "Choose a Sangam conversation JSON, a ChatGPT or Claude "
    "conversations.json export, or a Gemini MyActivity.json / "
    "MyActivity.html from Google Takeout."
)


def parse_foreign_export(data: bytes) -> ForeignImport:
    """Parse a foreign chat export, or raise ForeignImportError honestly."""
    if not data or not data.strip():
        raise ForeignImportError("This file is empty. " + _UNSUPPORTED)
    text = data.decode("utf-8-sig", errors="replace").strip()
    if text.startswith("<"):
        if "prompted" in text.lower():
            return _parse_gemini_html(text)
        raise ForeignImportError(_UNSUPPORTED)
    try:
        parsed = json.loads(text)
    except (ValueError, RecursionError) as exc:
        raise ForeignImportError("This file is not valid JSON. " + _UNSUPPORTED) from exc

    if isinstance(parsed, dict):
        if isinstance(parsed.get("conversations"), list) and parsed["conversations"] \
                and isinstance(parsed["conversations"][0], dict) \
                and "chat_messages" in parsed["conversations"][0]:
            return _parse_claude(parsed)
        raise ForeignImportError(_UNSUPPORTED)
    if not isinstance(parsed, list) or not parsed:
        raise ForeignImportError(_UNSUPPORTED)
    first = next((item for item in parsed if isinstance(item, dict)), None)
    if first is None:
        raise ForeignImportError(_UNSUPPORTED)
    if "mapping" in first:
        return _parse_chatgpt(parsed)
    if "chat_messages" in first:
        return _parse_claude(parsed)
    if "title" in first and ("header" in first or "time" in first):
        return _parse_gemini_json(parsed)
    raise ForeignImportError(_UNSUPPORTED)
