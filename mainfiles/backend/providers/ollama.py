"""
Ollama provider - local models with native streaming.
"""
import asyncio
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx

from ..config import settings
from ..http_client import async_client
from ..python_child import no_window_kwargs
from ..response_events import FinishReason, ModelCapabilities, UsageInfo, normalize_finish_reason
from .base import (
    NON_CHAT_MARKERS,
    SSE_FRAME_MAX_BYTES,
    BaseProvider,
    ModelInfo,
    ProviderStreamChunk,
    iter_bounded_lines,
)
from .inaccessible import is_inaccessible
from .resilience import provider_stream_connect_timeout, provider_stream_timeout

# Global process tracking
_ollama_process: subprocess.Popen | None = None
_ollama_start_attempted = False
_ollama_last_start_attempt = 0.0
# A failed auto-start is retried after this long instead of never:
# Ollama may be installed (or its PATH entry fixed) while Sangam is
# already running, and the local model must recover without a Sangam
# restart (P38-LOCAL-MODEL).
_OLLAMA_START_RETRY_SECONDS = 60.0
OLLAMA_SAMPLING_PARAMETERS = ("top_p", "top_k", "repeat_penalty", "seed")  # P8-MISC-1 deterministic seed

# RZ-C: absent/hung Ollama must refuse fast in plain words, not
# after the 90 s generation read timeout (measured: a server that
# accepts but never answers held a chat stream for 90 s, and
# list_models for 10 s). A bounded probe of /api/tags runs before
# streaming; any HTTP answer means a server is there (its own
# error words then apply), only connect/timeout means absent.
# A success is cached briefly so a busy chat does not probe per
# message; a failure is never cached, so starting Ollama and
# sending again works at once.
OLLAMA_PROBE_TIMEOUT_SECONDS = 1.5
_OLLAMA_PROBE_CACHE_SECONDS = 30.0
_ollama_probe_ok_at: dict[str, float] = {}


async def probe_ollama(base_url: str | None = None, *,
                       timeout: float = OLLAMA_PROBE_TIMEOUT_SECONDS,
                       use_cache: bool = False,
                       require_ok: bool = False) -> bool:
    base = (base_url or settings.OLLAMA_BASE_URL).rstrip("/")
    if use_cache:
        ok_at = _ollama_probe_ok_at.get(base, 0.0)
        if ok_at and time.monotonic() - ok_at < _OLLAMA_PROBE_CACHE_SECONDS:
            return True
    try:
        async with async_client(
                timeout=httpx.Timeout(timeout, connect=timeout)) as client:
            response = await client.get(
                f"{base}/api/tags", headers={"Accept": "application/json"})
    except (httpx.HTTPError, httpx.InvalidURL):
        _ollama_probe_ok_at.pop(base, None)
        return False
    if require_ok and response.status_code != 200:
        return False
    _ollama_probe_ok_at[base] = time.monotonic()
    return True


def _ollama_unreachable_words(base_url: str) -> str:
    return (
        "Sangam could not connect to Ollama on this computer "
        f"({base_url}) — the connection got no answer, so Ollama "
        "is not running, or not answering. Start the Ollama app "
        "(or run `ollama serve` in a terminal), then send your "
        "message again. Nothing was sent anywhere."
    )

# P51-FIX (owner laptop 2026-12-17): a tiny local model took 47 s to
# answer "hi" — cold load + prompt evaluation on a weak laptop, then
# Ollama unloaded it after its 5-minute default so the next message
# paid the cold load again. Fixes, all measured with qwen2.5:0.5b:
# keep the model resident 30 min, preload it when selected (empty
# request, single-flight), and use a small stable context for tiny
# models (a changing num_ctx forces a reload, so tiers only grow).
OLLAMA_KEEP_ALIVE = "30m"
_preload_tasks: dict[str, asyncio.Task] = {}
_preload_last: dict[str, float] = {}
_ctx_tier_by_model: dict[str, int] = {}
# FIX15-SPEED: per-model-name maps are bounded — model names are
# user/provider supplied, so distinct names grew these forever.
# Evicting the oldest only loses a cooldown / context tier (the
# tier recomputes; worst case one reload), never correctness.
_MODEL_MAP_MAX = 256


def _bounded_put(mapping: dict, key: str, value) -> None:
    mapping.pop(key, None)
    mapping[key] = value
    while len(mapping) > _MODEL_MAP_MAX:
        mapping.pop(next(iter(mapping)))
_SIZE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*([bm])\b", re.IGNORECASE)


def ollama_model_size_b(model_name: str) -> float | None:
    """Parameter size in billions from a name like smollm2:360m.

    FIX9-CHAT: the tag after the last colon is authoritative and
    its FIRST size is the model — ``deepseek-r1:1.5b-distill-qwen-7b``
    is a 1.5b model (the last match said 7b, losing every tiny-model
    speed path), ``qwen3:30b-a3b`` is 30b, and a custom
    ``my-1b-model:latest`` proves nothing (the name mention made it
    "tiny", stripping tools and capping replies). A tag with no
    size is unknown; only a tagless name is scanned whole.
    """
    name = (model_name or "").strip()
    for prefix in ("ollama::", "ollama/"):
        name = name.removeprefix(prefix)
    name = name.removeprefix("ollama/")
    if ":" in name:
        match = _SIZE_RE.search(name.rsplit(":", 1)[1])
    else:
        match = None
        for match in _SIZE_RE.finditer(name):
            pass
    if match is None:
        return None
    value = float(match.group(1))
    return value / 1000.0 if match.group(2).lower() == "m" else value


def ollama_num_ctx(model_name: str, messages: list[dict],
                   max_tokens: int | None = None) -> int:
    """Stable context tier: enough for the prompt, small for tiny
    models, and never shrinking within a process (Ollama reloads the
    model when num_ctx changes, so shrinking would re-pay cold load).
    """
    # FIX10-CHAT: image parts carry no text chars, so a vision
    # turn sized its context from the caption alone; and a list
    # content str()'d its base64 into a max-tier reload. Count
    # text parts plus a fixed per-image allowance instead.
    def _media_chars(part: dict) -> int:
        # P51B88-B: count only media that will actually be sent.
        # A non-data image_url (e.g. an unavailable /api/media
        # reference) is dropped by _native_messages, yet counting
        # it pushed a one-image turn from the 4096 tier to 8192 —
        # a needless model reload on a weak laptop.
        if part.get("type") == "image_url":
            image_url = part.get("image_url")
            url = image_url.get("url", "") if isinstance(image_url, dict) else ""
            return 3072 if isinstance(url, str) and url.startswith("data:") else 0
        if part.get("type") == "input_audio":
            audio = part.get("input_audio")
            data = audio.get("data", "") if isinstance(audio, dict) else ""
            return 3072 if data else 0
        return 0

    def _chars(message: dict) -> int:
        total = 0
        content = message.get("content")
        if isinstance(content, str):
            total += len(content)
        for part in content if isinstance(content, list) else []:
            if not isinstance(part, dict):
                continue
            if part.get("type") in ("image_url", "input_audio"):
                total += _media_chars(part)  # ~1k media tokens at chars//3
            elif isinstance(part.get("text"), str):
                total += len(part["text"])
        # content_parts repeats the text content; only its media
        # parts add anything the string did not already count.
        for part in message.get("content_parts") or []:
            if isinstance(part, dict):
                total += _media_chars(part)
        return total

    chars = sum(_chars(m) for m in messages or []
                if isinstance(m, dict))
    needed = chars // 3 + 256 + (max_tokens or 2048)
    size = ollama_model_size_b(model_name)
    cap = 8192 if size is not None and size <= 2.0 else 32768
    # Floor 4096 = Ollama's own default and the preload tier, so
    # the first real message never reloads for a context change.
    tier = 4096
    while tier < min(cap, needed) and tier < cap:
        tier *= 2
    tier = min(tier, cap)
    previous = _ctx_tier_by_model.get(model_name, 0)
    tier = max(tier, previous)
    _bounded_put(_ctx_tier_by_model, model_name, tier)
    return tier


_TOOL_INTENT_WORDS = frozenset({
    "create", "make", "open", "search", "find", "list", "show", "run",
    "delete", "remove", "edit", "write", "read", "send", "book",
    "schedule", "remind", "note", "task", "calendar", "email",
    "file", "image", "draw", "generate", "download", "upload",
    "check", "save", "add", "update", "cancel", "play", "convert",
    # FIX7-BB (live mini-model test): "Use the calculator tool to
    # compute 17*24" matched no intent word, so tools were stripped
    # from an explicit tool request and the model answered from
    # memory. Calculation/tool/automation words keep the loop.
    "calculate", "calculator", "compute", "multiply", "divide",
    "subtract", "tool", "tools", "undo", "automation", "workflow",
    # FIX9-CHAT: live-information questions need web search; a tiny
    # model answering weather/news/prices from memory invents them.
    "weather", "forecast", "news", "headlines", "latest", "current",
    "currently", "price", "prices", "stock", "stocks", "score",
    # FIX11-CHAT: booking/rain/win are tool/live-info asks too.
    "book", "flight", "hotel", "ticket", "rain", "win",
    # FIX13-CHAT: message/call/buy/order/pay/timer/paint/merge
    # and live snow/temperature/traffic asks stripped the loop,
    # so the tiny model answered them from memory. "reminders"
    # stemmed to reminder, never the listed "remind".
    "message", "call", "buy", "order", "pay", "transfer",
    "timer", "alarm", "paint", "transcribe", "merge", "snow",
    "temperature", "traffic", "reminder", "song", "video",
    "record", "lock", "text", "whatsapp",
})

_IRREGULAR_INTENT = {"won": "win", "sent": "send", "wrote": "write",
                     "made": "make", "built": "build", "ran": "run"}


def _intent_words(text: str) -> set[str]:
    """Query words plus their base verb forms, so 'booking',
    'scheduling', 'reminding' and 'searching' keep the tool loop
    exactly as 'book'/'schedule'/'remind'/'search' do (FIX11)."""
    words: set[str] = set()
    for token in re.findall(r"[a-z]+", text.lower()):
        words.add(token)
        if token in _IRREGULAR_INTENT:
            words.add(_IRREGULAR_INTENT[token])
        if len(token) > 4 and token.endswith("ied"):
            words.add(token[:-3] + "y")
        if len(token) > 4 and token.endswith("ing"):
            words.add(token[:-3])
            words.add(token[:-3] + "e")
            if len(token) > 6 and token[-4] == token[-5]:
                words.add(token[:-4])
        if len(token) > 3 and token.endswith("ed"):
            words.add(token[:-2])
            words.add(token[:-1])
        if len(token) > 3 and token.endswith("s"):
            words.add(token[:-1])
    return words


def tiny_local_plain_chat(model_name: str, prompt: str) -> bool:
    """True when a tiny local model should answer directly, without
    the agent/tool loop. Measured: the tool loop adds a second
    model call (~230 prompt tokens of tool schemas) before the
    answer, doubling first-token time for a plain "hi" on a weak
    laptop. Short prompts with any tool-intent word keep tools."""
    size = ollama_model_size_b(model_name)
    if size is None or size > 2.0:
        return False
    text = (prompt or "").strip()
    # FIX47-E2E: a code ask on a tiny model died fresh-chat with
    # context_length — tool schemas + code guidance + the 2048
    # reply reserve exceed the 8192 tiny cap, so "write a snake
    # game" got "conversation too long, start a new chat" in a
    # brand-new chat (allow_tools=False answered fine). A code
    # reply needs no tool loop; explicit tool actions keep it.
    if len(text) <= 600 and is_code_ask(text) and not (
            _intent_words(text) & {
                "search", "open", "save", "file", "download",
                "send", "email", "calendar", "remind", "delete",
                "book", "schedule"}):
        return True
    if len(text) > 80:
        return False
    return not (_intent_words(text) & _TOOL_INTENT_WORDS)


# FIX41-B (owner laptop 2026-12-19): the flat 512-token tiny cap
# cut a gemma3:1b single-file snake game mid-code ("Stopped at
# the length limit", then Run failed on the broken file). A code
# request — or continuing a reply that stopped inside a code
# fence — gets room for one whole small file; plain chat keeps
# the fast 512 cap (auto-continue covers a long prose reply),
# and an explicit Tune limit still wins over both.
TINY_CHAT_REPLY_TOKENS = 512
TINY_CODE_REPLY_TOKENS = 2048
# FIX42-B: the two code-ask regexes (budget here, complete-code
# guidance in chat_stream_routes) had drifted apart and both
# missed plain owner phrasings — "snake game please", "I want a
# snake game", "game banao", "todo app", "algorithm for binary
# search" all kept the 512 cap and got no guidance, so the reply
# still stopped mid-file. One shared detector now; a false
# positive only costs a longer allowance the model may not use,
# while a false negative cuts the file. "who won the game
# yesterday" stays plain chat (no ask verb, no code noun).
_CODE_ASK_RE = re.compile(
    r"\b(?:code|coding|program|programming|script|function|class|"
    r"algorithm|implement(?:ation)?|leetcode|python|javascript|"
    r"typescript|java|c\+\+|c#|html|css|sql|database|pygame|tkinter|"
    r"turtle|single[ -]file|debug)\b"
    # FIX43-B: "create a login page" / "build a landing page" /
    # "make a portfolio" / "make an api" / "react component
    # banao" / "game kaise banaye" kept the 512 cap and got no
    # complete-code guidance, so the file still stopped midway.
    r"|\b(?:write|make|create|build|give|generate|develop|want|"
    r"need|banao|likho|chahiye)\b[^.?!]{0,40}"
    r"\b(?:game|app|calculator|website|webpage|snake|tetris|"
    r"pong|todo|chatbot|login\s+page|landing\s+page|"
    r"portfolio|api|component|dashboard|form|"
    r"sign[ -]?up\s+page|home\s?page|web\s+app|"
    # FIX44-B: "make a stopwatch" / "quiz banao" / "make tic
    # tac toe" / "website bana do" kept the 512 cap while
    # "calculator banao" worked — bana do is banao, and a
    # stopwatch/quiz/timer/clock is the same small program.
    r"stopwatch|timer|clock|quiz|tic[ -]?tac[ -]?toe|chess|"
    r"weather\s+app|notes?\s+app|chat\s+app|music\s+player|"
    # FIX45-B: "chatbot banao" / "database design karo" kept
    # the 512 cap (chatbot was only in the verb-first list).
    r"chatbot|database|"
    r"password\s+generator|qr\s+code\s+generator)\b"
    r"|\b(?:snake|tetris|pong)\s+game\b"
    r"|\b(?:game|app|website|webpage|calculator|todo\s+app|"
    r"login\s+page|landing\s+page|portfolio|api|component|"
    # FIX50-B: dashboard/form were verb-first only, so
    # "dashboard banao" / "form banao" kept the 512 cap.
    r"stopwatch|quiz|timer|clock|chatbot|dashboard|form)\s+"
    r"(?:please|banao|bana\s+do|likho|chahiye|do|de)\b"
    r"|\b(?:game|app|website|code|program)\s+kaise\s+"
    r"(?:banaye|banayein|banau|banta)\b"
    # FIX46-B: "webpage design karo" / "fix this bug" kept
    # the 512 cap while "website banao" / "debug this code"
    # got room — same code reply, other words.
    r"|\b(?:webpage|website|web\s+page|landing\s+page|"
    r"login\s+page|portfolio|dashboard)\s+design\s+"
    r"(?:karo|kar\s+do|banao)\b"
    r"|\b(?:fix|solve|correct)\b[^.?!]{0,20}"
    r"\b(?:bug|error|code|program)\b"
    r"|\b(?:bug|error)\s+(?:fix|theek)\s+(?:karo|kar\s+do)\b"
    # FIX47-B: "regex banao email ke liye" / "sql query likho"
    # twins — regex/query/script/function/class asks kept 512.
    r"|\b(?:regex|regular\s+expression|sql\s+query|query|"
    r"script|function|class|program|code)\s+"
    r"(?:banao|bana\s+do|likho|likh\s+do)\b"
    r"|\b(?:write|make|create|generate)\b[^.?!]{0,30}"
    r"\b(?:regex|regular\s+expression|sql\s+query)\b",
    re.IGNORECASE)
# Long-form asks (analyze/research/essay/report/…) also die at
# 512 on a tiny model, then auto-continue stitches prose legs
# that drift. They get the same one-reply room as code.
_LONG_FORM_RE = re.compile(
    r"\b(?:analyze|analyse|analysis|research|essay|report|"
    r"summarize|summarise|summary|in\s+detail|detailed|"
    r"step\s+by\s+step|full\s+(?:story|letter|explanation)|"
    r"long\s+(?:story|essay|letter|answer|explanation))\b"
    r"|\bwrite\b[^.?!]{0,30}\b(?:story|letter|poem|essay)\b"
    # FIX43-B: Hinglish long-form ("detail me batao", "poem
    # likho", "story likho", "lamba jawab do") died at 512
    # while the English twin got room.
    r"|\bdetail\s+me(?:in)?\s+(?:batao|samjhao|likho)\b"
    r"|\b(?:story|poem|essay|letter|kahani|kavita)\s+"
    r"(?:likho|likh\s+do|banao|sunao)\b"
    r"|\b(?:lamba|bada)\s+(?:jawab|answer)\b"
    r"|\bstep\s+by\s+step\s+(?:samjhao|batao)\b"
    # FIX44-B: "application likho" / "resume banao" / "kahani
    # sunao" / "gravity samjhao detail me" / "detail answer" /
    # "pros and cons" / "advantages and disadvantages" /
    # "make a table of planets" died at 512 while essay/letter
    # twins got room — same long reply, other words.
    r"|\b(?:application|resume|cover\s+letter|speech|"
    r"paragraph|article|blog|notice|invitation)\s+"
    r"(?:likho|likh\s+do|banao|bana\s+do)\b"
    r"|\b(?:write|make|create|draft)\b[^.?!]{0,30}"
    r"\b(?:application|resume|speech|paragraph|article|"
    r"blog\s+post|table|chart|list\s+of)\b"
    r"|\bsamjhao\s+detail\s+me(?:in)?\b"
    r"|\bdetail\s+(?:answer|jawab|explanation)\b"
    r"|\bpros\s+and\s+cons\b"
    r"|\badvantages\s+and\s+disadvantages\b"
    r"|\bcompare\b[^.?!]{0,40}\b(?:and|with|vs\.?|versus)\b"
    r"|\btable\s+(?:of|banao|bana\s+do)\b"
    # FIX45-B: "email likho" / "bhashan/nibandh likho" /
    # "assignment likho" / "notes/study/diet/business plan
    # banao" / bare "photosynthesis samjhao" died at 512
    # while letter/essay/detail-me twins got room.
    r"|\b(?:email|bhashan|nibandh|assignment|prarthna\s+patra)"
    r"\s+(?:likho|likh\s+do|banao|bana\s+do)\b"
    r"|\b(?:write|draft|compose)\b[^.?!]{0,30}\bemail\b"
    r"|\b(?:notes|study\s+plan|diet\s+plan|workout\s+plan|"
    r"business\s+plan|project\s+plan)\s+"
    r"(?:banao|bana\s+do|likho|banaye|banayein)\b"
    r"|\b(?:make|create|write)\b[^.?!]{0,30}"
    r"\b(?:study|diet|workout|business)\s+plan\b"
    r"|\b\w+\s+samjhao\b"
    # FIX46-B: "presentation/ppt/slides banao", "letter to
    # principal", "dialogue likho", "interview questions",
    # "exam notes" and bare "explain X" died at 512 while
    # essay/samjhao twins got room. A short-form qualifier
    # ("explain in one line") keeps the small cap.
    r"|\b(?:presentation|ppt|slides?|dialogue|samvad)\s+"
    r"(?:likho|likh\s+do|banao|bana\s+do|banaye)\b"
    r"|\b(?:make|create|write|prepare)\b[^.?!]{0,30}"
    r"\b(?:presentation|ppt|slides?|dialogue)\b"
    r"|\bletter\s+(?:to|for)\s+\w+"
    r"|\binterview\s+(?:ki\s+)?(?:questions?|taiyari|preparation|prep)\b"
    r"|\b(?:exam|revision|study)\s+notes\b"
    r"|\bexplain\s+(?!(?:in\s+)?(?:one|1|two|2|short|brief|"
    r"simple)\b)\w+"
    # FIX47-B: "blog post likho", "questions/mcq banao",
    # "samjhao photosynthesis" (verb-first), "project report
    # banao", "homework karo" died at 512 while their twins
    # got room.
    r"|\b(?:blog\s+post|questions?|mcqs?|quiz\s+questions?|"
    r"project\s+report|homework|assignment)\s+"
    r"(?:likho|likh\s+do|banao|bana\s+do|karo|kar\s+do)\b"
    r"|\bsamjhao\s+\w+"
    r"|\b(?:make|create|write|prepare|generate)\b[^.?!]{0,30}"
    r"\b(?:mcqs?|quiz\s+questions?|exam\s+questions?)\b"
    # FIX48-B: "exam ke liye important questions", "mcq do
    # history ke 20", "project banao", "teach me algebra" and
    # trailing-"explain" asks died at 512 while questions-
    # banao / explain-first twins got room.
    r"|\b(?:important\s+)?(?:questions?|mcqs?)\b[^.?!]{0,30}"
    r"\b(?:exam|history|science|maths?|physics|chemistry|"
    r"biology|english|hindi|geography|civics)\b"
    r"|\bexam\b[^.?!]{0,30}\b(?:questions?|mcqs?)\b"
    r"|\bmcqs?\s+(?:do|de|batao)\b"
    r"|\bproject\s+(?:banao|bana\s+do|likho)\b"
    r"|\bteach\s+me\b"
    r"|\b(?:how\s+does|difference\s+between)\b[^.?!]{0,60}"
    r"\bexplain\b"
    # FIX49-B: "step-by-step solution", "story batao",
    # "test banao", "elaborate on …", "sikhao/padhao mujhe"
    # (teach-me twins) died at 512.
    r"|\bstep[- ]by[- ]step\b"
    r"|\b(?:story|kahani|test|quiz)\s+(?:batao|banao|sunao|likho)\b"
    r"|\belaborate\b"
    r"|\b(?:sikhao|padhao)\b"
    r"|\b\w+\s+(?:sikhao|padhao)\b"
    # FIX50-B: nibandh/patra/timetable/chart/flowchart/
    # mind-map/saransh/vistar-se/paribhasha/udaharan/
    # important-topics/question-paper/solution/hal/
    # derivation/proof/formula/project-file/practical-file/
    # experiment died at 512 while essay/letter/notes twins
    # got room — same long reply, other words.
    r"|\b(?:nibandh|patra|saransh)\s+"
    r"(?:batao|likho|likh\s+do|banao|bana\s+do)\b"
    r"|\b(?:timetable|time\s+table|chart|flowchart|"
    r"mind\s+map|diet\s+chart|workout\s+chart)\s+"
    r"(?:banao|bana\s+do|likho)\b"
    r"|\bvistar\s+(?:se|me(?:in)?)\s+"
    r"(?:batao|samjhao|likho)\b"
    r"|\b(?:paribhasha|derivation|proof|formula)\s+batao\b"
    r"|\b(?:udaharan|examples?)\s+(?:do|batao)\b"
    r"|\bimportant\s+topics\b"
    r"|\bquestion\s+paper\s+(?:banao|bana\s+do)\b"
    r"|\b(?:solution|hal)\s+batao\b"
    r"|\bsolve\s+karo\b[^.?!]{0,30}\bquestion\b"
    r"|\b(?:project|practical)\s+file\s+"
    r"(?:banao|bana\s+do|likho|likh\s+do)\b"
    r"|\bexperiment\s+(?:likho|batao)\b",
    re.IGNORECASE)
# FIX47-B: an explicit short-form ask ("short me samjhao",
# "ek line me batao", "brief me batao", "chhota jawab do")
# keeps the small cap even when a long-form word rides along —
# the user asked for short, the budget must not fight them.
_SHORT_FORM_RE = re.compile(
    r"\b(?:short|brief)\s+me(?:in)?\b|\bek\s+line\s+me(?:in)?\b"
    r"|\bone\s+line\b|\bin\s+short\b|\bchhota\s+(?:jawab|answer)\b"
    r"|\bsankshep\s+me(?:in)?\b"
    # FIX48-B: "sirf 2 line me essay" / "chhota sa paragraph"
    # are explicit short asks too — the budget must not
    # fight them with the long-form allowance.
    r"|\bsirf\s+(?:\d+|ek|do|teen)\s+line\b"
    # FIX49-B: "2-3 line me essay" is an explicit short ask.
    r"|\b\d+\s*-\s*\d+\s+line\b"
    r"|\b(?:sirf\s+)?(?:\d+|ek|do|teen|char|paanch)\s+line\s+me(?:in)?\b"
    r"|\b(?:chhota|chhoti|small|short)\s+(?:sa\s+|si\s+)?"
    r"(?:paragraph|essay|jawab|answer|note|summary)\b"
    # FIX50-B: lines-plural, one/ek paragraph, a word-count
    # cap and chhoti-si-kahani are explicit short asks too.
    r"|\b\d+\s*-\s*\d+\s+lines\b"
    r"|\b(?:\d+|ek|do|teen)\s+lines\s+me(?:in)?\b"
    r"|\b(?:ek|one|1)\s+paragraph\b"
    r"|\b\d+\s+(?:words|shabdon|shabd)\s+me(?:in)?\b"
    r"|\b(?:chhota|chhoti)\s+(?:sa\s+|si\s+)?"
    r"(?:kahani|story)\b",
    re.IGNORECASE)


# P51-B: a school/biology ask naming class/function/a language is
# NOT a code ask — "explain class 10 maths", "function of heart",
# "python kya hai" got complete-runnable-program guidance and the
# model answered with code instead of the lesson. Only an explicit
# produce-code verb or a code/program/script noun overrides.
_NON_CODE_TOPIC_RE = re.compile(
    r"\b(?:class\s+\d+|function\s+of\s+(?:the\s+)?"
    r"(?:heart|brain|kidney|liver|lungs?|cell|blood|plant|leaf)|"
    r"(?:python|java|javascript)\s+(?:kya\s+hai|what\s+is)|"
    r"what\s+is\s+(?:python|java|javascript|a\s+class|a\s+function)\b|"
    r"explain\s+(?:class\s+\d+|the\s+function\s+of))",
    re.IGNORECASE)
_CODE_PRODUCE_RE = re.compile(
    r"\b(?:write|make|create|build|give|generate|banao|likho|code|"
    r"program|script)\b", re.IGNORECASE)


def is_code_ask(text: str) -> bool:
    """True when the ask is for code (shared budget + guidance)."""
    if not text or not _CODE_ASK_RE.search(text):
        return False
    if _NON_CODE_TOPIC_RE.search(text) \
            and not _CODE_PRODUCE_RE.search(text):
        return False
    return True


def is_long_form_ask(text: str) -> bool:
    """True when the ask plainly needs a longer-than-chat reply."""
    if not text or _SHORT_FORM_RE.search(text):
        return False
    return bool(_LONG_FORM_RE.search(text))


def ollama_tiny_reply_budget(model_name: str,
                             messages: list[dict]) -> int | None:
    """Reply-token cap for a tiny local model, else None (uncapped).

    Only the latest user ask decides a fresh reply; a continuation
    whose partial reply stopped inside a code fence is a code
    reply whatever the original wording was.
    """
    size = ollama_model_size_b(model_name)
    if size is None or size > 2.0:
        return None
    from ..continuation import unclosed_fence_language  # noqa: PLC0415
    latest_user = ""
    continuing_code = False
    # FIX42-B: Analyze mode and Research (web material in the
    # prompt) are long-form by construction, whatever the exact
    # wording — the 512 cap cut their sections/citations.
    long_form_context = False
    for message in messages or []:
        if not isinstance(message, dict):
            continue
        content = message.get("content")
        if not isinstance(content, str):
            continue
        if message.get("role") == "system" and (
                content.startswith("Analyze mode.")
                or "complete, runnable program" in content):
            long_form_context = True
        if "[Web search reference material]" in content \
                or "[Web search result]" in content:
            long_form_context = True
        if message.get("role") == "assistant":
            continuing_code = \
                unclosed_fence_language(content) is not None
        elif message.get("role") == "user":
            # A continuation instruction is not the ask: keep the
            # original wording so a long-form/code reply keeps its
            # budget on the Continue leg too.
            if content.lstrip().lower().startswith(
                    "continue the previous response"):
                continue
            latest_user = content
            continuing_code = False
    if continuing_code or long_form_context \
            or is_code_ask(latest_user) \
            or is_long_form_ask(latest_user):
        return TINY_CODE_REPLY_TOKENS
    return TINY_CHAT_REPLY_TOKENS


# P51B25-A: tiny models sometimes fall into a repetition loop on a
# long code reply (snake game: same lines again and again until the
# 2048-token budget dies mid-file — run-to-run variance). Ollama's
# default repeat window (64 tokens) is shorter than one loop cycle,
# so widen it and raise the penalty a little for tiny long replies
# only; an explicit Tune sampling value always wins.
TINY_ANTI_LOOP_OPTIONS = {"repeat_penalty": 1.18, "repeat_last_n": 256}


def tiny_anti_loop_options(model_name: str, messages: list[dict],
                           sampling: dict | None) -> dict:
    """Anti-loop sampling defaults for a tiny long reply, else {}."""
    if sampling and "repeat_penalty" in sampling:
        return {}
    if ollama_tiny_reply_budget(model_name, messages) \
            != TINY_CODE_REPLY_TOKENS:
        return {}
    return dict(TINY_ANTI_LOOP_OPTIONS)


def repetition_loop_detected(text: str) -> bool:
    """True when the reply tail is plainly looping, not writing.

    Same substantial line 7+ times among the last 12 non-empty
    lines, or a 2-4 line cycle repeated 4+ times at the very tail.
    Short lines (braces, ``else:``) never count — real code repeats
    those honestly.
    """
    lines = [line.strip() for line in (text or "").splitlines()]
    lines = [line for line in lines if len(line) >= 12]
    if len(lines) < 8:
        return False
    tail = lines[-12:]
    if max(tail.count(line) for line in set(tail)) >= 7:
        return True
    for cycle in (2, 3, 4):
        block = lines[-cycle:]
        if len(set(block)) < cycle:
            continue
        repeats = 0
        pos = len(lines)
        while pos >= cycle and lines[pos - cycle:pos] == block:
            repeats += 1
            pos -= cycle
        if repeats >= 4:
            return True
    return False


async def preload_ollama_model(model_name: str) -> bool:
    """Load a local model into memory now (empty request), so the
    first real message does not pay the cold load. Best-effort."""
    name = (model_name or "").removeprefix("ollama::").removeprefix("ollama/")
    if not name:
        return False
    await _try_start_ollama()
    try:
        async with async_client(timeout=httpx.Timeout(120.0, connect=5.0)) as client:
            response = await client.post(
                f"{settings.OLLAMA_BASE_URL.rstrip('/')}/api/chat",
                json={"model": name, "messages": [], "stream": False,
                      "keep_alive": OLLAMA_KEEP_ALIVE,
                      "options": {"num_ctx": ollama_num_ctx(name, [])}},
            )
            response.raise_for_status()
        return True
    except (httpx.HTTPError, ValueError):
        return False


def schedule_ollama_preload(model_name: str) -> bool:
    """Fire-and-forget preload, single-flight with a 60 s cooldown
    per model so model-picker browsing cannot thrash the laptop.

    FIX6-SPEED: a *failed* preload (Ollama not up yet at app open)
    clears its cooldown, so the next trigger — picker open, model
    select, first message path — retries at once instead of being
    blocked for the full 60 s by a failure that may already have
    healed. A successful preload keeps the cooldown."""
    name = (model_name or "").removeprefix("ollama::").removeprefix("ollama/")
    if not name:
        return False
    now = time.monotonic()
    task = _preload_tasks.get(name)
    if task is not None and not task.done():
        return False
    if now - _preload_last.get(name, 0.0) < 60.0:
        return False
    try:
        task = asyncio.get_running_loop().create_task(
            preload_ollama_model(name))
    except RuntimeError:
        # FIX9-CHAT: nothing was scheduled (sync caller) — do not
        # poison the cooldown and block the next real trigger.
        return False
    _bounded_put(_preload_last, name, now)
    # Finished preload tasks are dropped, not kept per model name.
    for _done in [k for k, v in _preload_tasks.items() if v.done()]:
        del _preload_tasks[_done]
    _bounded_put(_preload_tasks, name, task)

    def _clear_cooldown_on_failure(done: asyncio.Task, _name: str = name) -> None:
        if done.cancelled() or done.exception() is not None or not done.result():
            _preload_last.pop(_name, None)

    task.add_done_callback(_clear_cooldown_on_failure)
    return True


def saved_default_ollama_model(settings_json: object) -> str | None:
    """The installed-model name from a saved ``defaultModel``
    setting, or None for cloud/empty/malformed defaults."""
    if not isinstance(settings_json, str) or not settings_json:
        return None
    try:
        blob = json.loads(settings_json)
    except (ValueError, RecursionError):
        return None
    saved = str(blob.get("defaultModel") or "") if isinstance(blob, dict) else ""
    saved = saved.strip()
    # FIX9-CHAT: catalogue ids are ollama::<name> (legacy
    # ollama:<name>); only ollama::ollama/<name> warmed before, so
    # most saved defaults paid the full cold load on first message.
    for prefix in ("ollama::ollama/", "ollama::", "ollama/", "ollama:"):
        if saved.startswith(prefix) and saved[len(prefix):].strip():
            return saved[len(prefix):].strip()
    return None


async def warm_saved_default_local_model() -> bool:
    """FIX6-SPEED: preload the saved default local model at backend
    startup — before the browser opens, let alone sign-in and the
    catalogue probe. The frontend already warms on app open
    (FIX5-SPEED), but that is a full page load later than the
    launcher starting this backend, and cold load is seconds on a
    weak laptop. Only the model the user actually saved as default
    is warmed (never a guess), only when Ollama lists it installed,
    single-flight via schedule_ollama_preload. Best-effort."""
    try:
        from sqlalchemy import select

        from ..database import AsyncSessionLocal
        from ..models import UserPreference
        from .model_discovery import fetch_ollama_models

        async with AsyncSessionLocal() as session:
            rows = (await session.execute(
                select(UserPreference.settings_json))).scalars().all()
        names = {name for row in rows
                 if (name := saved_default_ollama_model(row))}
        if not names:
            return False
        installed = {
            m.litellm_id.removeprefix("ollama/")
            for m in await fetch_ollama_models()
        }
        warmed = False
        for name in sorted(names & installed):
            warmed = schedule_ollama_preload(name) or warmed
        return warmed
    except Exception:  # noqa: BLE001 — warm-up never breaks startup
        return False


# FIX3-PERF: /api/show metadata (capabilities/thinking options) is
# static for an installed model, yet every GET /models (boot + each
# picker open) re-POSTed it once per installed model, and the chat
# reasoning path re-POSTed it per message. Successful non-empty
# documents are cached 120 s per (base_url, model); failures are
# never cached, so a model pulled or Ollama restarted mid-session is
# picked up on the next call after at most the TTL. Bounded: the
# cache clears rather than growing past 64 models.
_DETAILS_CACHE_TTL_SECONDS = 120.0
_DETAILS_CACHE_MAX = 64
_details_cache: dict[tuple[str, str], tuple[float, dict]] = {}


def reset_model_details_cache() -> None:
    """Forget cached /api/show documents (tests; model swaps)."""
    _details_cache.clear()


async def read_model_details(client: httpx.AsyncClient, base_url: str, model: str) -> dict:
    """Read capability metadata for one installed model."""
    key = (base_url, model)
    cached = _details_cache.get(key)
    if cached is not None and time.monotonic() - cached[0] < _DETAILS_CACHE_TTL_SECONDS:
        return dict(cached[1])
    try:
        response = await client.post(f"{base_url}/api/show", json={"model": model})
        response.raise_for_status()
        document = response.json()
    except (httpx.HTTPError, ValueError):
        return {}
    if not isinstance(document, dict):
        return {}
    if document:
        if len(_details_cache) >= _DETAILS_CACHE_MAX:
            _details_cache.clear()
        _details_cache[key] = (time.monotonic(), document)
    return dict(document)


def thinking_options(document: dict) -> dict[str, str | bool]:
    thinking = document.get("thinking")
    values = thinking.get("values") if isinstance(thinking, dict) else None
    if not isinstance(values, list):
        return {}
    options: dict[str, str | bool] = {
        level: level for level in ("minimal", "low", "medium", "high", "extra_high", "max") if level in values
    }
    if any(value is True for value in values):
        options["on"] = True
    if options and any(value is False for value in values):
        options["off"] = False
    return options


def model_details_support_vision(document: dict) -> bool:
    capabilities = document.get("capabilities")
    return isinstance(capabilities, list) and "vision" in capabilities


def ollama_chat_capabilities(document: dict) -> ModelCapabilities:
    values = document.get("capabilities")
    advertised = values if isinstance(values, list) else []
    levels = thinking_options(document)
    vision = "vision" in advertised
    return ModelCapabilities(
        tools="tools" in advertised, vision=vision, chat_image_input=vision,
        reasoning="thinking" in advertised or bool(levels), reasoning_efforts=list(levels),
        temperature_adjustable=True, max_tokens_adjustable=True,
        sampling_parameters=list(OLLAMA_SAMPLING_PARAMETERS),
    )


def ollama_models_from_tags(payload: object) -> list[ModelInfo]:
    entries = payload.get("models") if isinstance(payload, dict) else None
    if not isinstance(entries, list):
        return []
    models = []
    seen = set()
    for entry in entries:
        name = entry.get("name") if isinstance(entry, dict) else None
        if not isinstance(name, str) or not name or name in seen:
            continue
        if any(marker in name.lower() for marker in NON_CHAT_MARKERS):
            continue
        litellm_id = f"ollama/{name}"
        if is_inaccessible(litellm_id):
            continue
        seen.add(name)
        models.append(ModelInfo(
            id=f"ollama::{litellm_id}", name=name, provider_id="ollama", provider_label="Ollama",
            litellm_id=litellm_id, capabilities=ollama_chat_capabilities({}),
        ))
    return models


async def read_ollama_chat_details(model_id: str) -> dict:
    if model_id.startswith("ollama::"):
        name = model_id.removeprefix("ollama::").removeprefix("ollama/")
    elif model_id.startswith("ollama:"):
        name = model_id.removeprefix("ollama:")
    else:
        return {}
    if not name:
        return {}
    async with async_client(timeout=OLLAMA_PROBE_TIMEOUT_SECONDS) as client:
        return await read_model_details(client, settings.OLLAMA_BASE_URL.rstrip("/"), name)


async def ollama_accepts_chat_images(model_id: str) -> bool:
    return model_details_support_vision(await read_ollama_chat_details(model_id))


def _native_messages(messages: list[dict]) -> list[dict]:
    result = []
    for message in messages:
        if not message.get("content_parts"):
            result.append(message)
            continue
        native = {key: value for key, value in message.items() if key != "content_parts"}
        images = []
        parts = message["content_parts"]
        for part in parts if isinstance(parts, list) else []:
            if isinstance(part, dict) and part.get("type") == "image_url":
                image_url = part.get("image_url")
                url = image_url.get("url", "") if isinstance(image_url, dict) else ""
                if not isinstance(url, str):
                    continue  # FIX9-CHAT: malformed part, never a crash
                header, separator, data = url.partition(",")
                if separator and header.startswith("data:image/") and header.endswith(";base64") and data:
                    images.append(data)
        if images:
            native["images"] = images
        result.append(native)
    return result


def _find_ollama_exe() -> str | None:
    """Locate the Ollama executable, PATH first, then standard installs.

    P38-LOCAL-MODEL: on Windows the Ollama app installs under
    ``%LOCALAPPDATA%\\Programs\\Ollama`` and adds itself to the user
    PATH — but a Sangam process launched from a terminal opened before
    that edit (or where the edit never landed) inherits a PATH without
    it, so ``shutil.which`` alone reported "not installed" on machines
    where Ollama was present and auto-start silently never happened.
    """
    exe = shutil.which("ollama") or shutil.which("ollama.exe")
    if exe:
        return exe
    candidates: list[Path] = []
    for env_name in ("LOCALAPPDATA", "ProgramFiles", "ProgramFiles(x86)"):
        base = os.environ.get(env_name)
        if base:
            candidates.append(Path(base) / "Programs" / "Ollama" / "ollama.exe")
            candidates.append(Path(base) / "Ollama" / "ollama.exe")
    candidates += [
        Path("/usr/local/bin/ollama"),
        Path("/opt/homebrew/bin/ollama"),
        Path("/usr/bin/ollama"),
    ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


async def _try_start_ollama() -> bool:
    """Return whether this process started a local runtime that can be probed."""
    global _ollama_process, _ollama_start_attempted, _ollama_last_start_attempt
    if not settings.OLLAMA_AUTO_START:
        return False
    if _ollama_process is not None and _ollama_process.poll() is None:
        return True
    now = time.monotonic()
    if _ollama_start_attempted and now - _ollama_last_start_attempt < _OLLAMA_START_RETRY_SECONDS:
        return False
    _ollama_start_attempted = True
    _ollama_last_start_attempt = now

    exe = _find_ollama_exe()
    if not exe:
        return False
    try:
        _ollama_process = subprocess.Popen(
            [exe, "serve"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            **no_window_kwargs(),
        )
        # RZ-C: poll for readiness with a deadline instead of a
        # fixed sleep — a dead process refuses at once, a live
        # one is usable as soon as it answers, and a hung start
        # is bounded (~2.5 s) instead of stacking retries.
        deadline = time.monotonic() + 2.5
        while time.monotonic() < deadline:
            if _ollama_process.poll() is not None:
                return False
            if await probe_ollama(timeout=0.5):
                return True
            await asyncio.sleep(0.2)
        return _ollama_process.poll() is None
    except Exception:
        _ollama_process = None
        return False


def _cleanup_ollama() -> None:
    """Cleanup Ollama process on shutdown."""
    global _ollama_process
    if _ollama_process:
        try:
            _ollama_process.terminate()
            _ollama_process.wait(timeout=5)
        except Exception:
            from contextlib import suppress

            with suppress(Exception):
                _ollama_process.kill()
        _ollama_process = None


async def _ollama_status_message(exc: httpx.HTTPStatusError, model_name: str) -> str:
    """Plain words for an Ollama HTTP error, using Ollama's own reason.

    ``raise_for_status`` alone surfaced httpx boilerplate (status line,
    URL, an MDN link) and threw away Ollama's JSON ``error`` text —
    the one part that says what to do (P38-LOCAL-MODEL).
    """
    status = exc.response.status_code
    detail = ""
    try:
        await exc.response.aread()
        payload = exc.response.json()
        if isinstance(payload, dict) and isinstance(payload.get("error"), str):
            detail = payload["error"].strip()
    except (httpx.HTTPError, ValueError):
        detail = ""
    if status == 404 and ("not found" in detail.lower() or not detail):
        return (
            f"The local model '{model_name}' is not downloaded in "
            "Ollama yet (model not found). Download it in Settings "
            f"→ Model Fit, or run `ollama pull {model_name}` in a "
            "terminal, then send your message again."
        )
    if detail:
        return (
            f"Ollama on this computer could not answer (error "
            f"{status}: {detail}). Check that Ollama is running and "
            "the model is downloaded, then send again."
        )
    return (
        f"Ollama on this computer could not answer (error {status}). "
        "Check that Ollama is running and the model is downloaded, "
        "then send again."
    )


class OllamaProvider(BaseProvider):
    """Ollama local model provider with native streaming API."""

    async def list_models(self, api_key: str | None = None) -> list[ModelInfo]:
        # RZ-C: fetch first with a bounded probe timeout (was
        # auto-start sleep + 10 s total even when Ollama was
        # already running or absent); auto-start only on failure,
        # then one bounded retry.
        async def _fetch() -> list[ModelInfo]:
            timeout = httpx.Timeout(
                OLLAMA_PROBE_TIMEOUT_SECONDS,
                connect=OLLAMA_PROBE_TIMEOUT_SECONDS)
            async with async_client(timeout=timeout) as client:
                response = await client.get(
                    f"{settings.OLLAMA_BASE_URL.rstrip('/')}/api/tags",
                    headers={"Accept": "application/json"},
                )
                response.raise_for_status()
                return ollama_models_from_tags(response.json())

        try:
            return await _fetch()
        except (httpx.HTTPError, ValueError, KeyError):
            pass
        if await _try_start_ollama():
            try:
                return await _fetch()
            except (httpx.HTTPError, ValueError, KeyError):
                pass
        return []

    async def stream_completion(  # noqa: PLR0917
        self,
        model_id: str,
        messages: list[dict],
        temperature: float | None = 0.7,
        max_tokens: int | None = None,
        reasoning_effort: str | None = None,
        api_key: str | None = None,
        **kwargs: Any,
    ) -> Any:
        """Use Ollama's native /api/chat endpoint for streaming."""
        # RZ-C: bounded probe first — absent/hung Ollama refuses
        # in plain words within ~1.5 s (plus one bounded
        # auto-start attempt for a local base), instead of the
        # 90 s generation timeout. The long read timeout below
        # stays for a model that is really generating.
        _base = settings.OLLAMA_BASE_URL.rstrip("/")
        if not await probe_ollama(_base, use_cache=True):
            _local = httpx.URL(_base).host in {
                "localhost", "127.0.0.1", "::1"}
            if not (_local and await _try_start_ollama()
                    and await probe_ollama(_base)):
                raise RuntimeError(_ollama_unreachable_words(_base))

        # Extract model name from litellm_id
        litellm_id = model_id
        if "::" in model_id:
            litellm_id = model_id.split("::", 1)[1]

        model_name = litellm_id
        if model_name.startswith("ollama/"):
            model_name = model_name[len("ollama/"):]

        base_url = settings.OLLAMA_BASE_URL.rstrip("/")
        endpoint = f"{base_url}/api/chat"

        payload = {
            "model": model_name,
            "messages": _native_messages(messages),
            "stream": True,
            "keep_alive": OLLAMA_KEEP_ALIVE,
        }
        tool_chars = len(json.dumps(kwargs.get("tools") or []))
        # FIX41-B: explicit Tune limit wins; otherwise a tiny model
        # gets 512 for chat / 2048 for code (see budget helper), and
        # num_ctx reserves room for that whole reply so the context
        # window cannot cut the file the budget just allowed.
        reply_budget = max_tokens if max_tokens is not None else \
            ollama_tiny_reply_budget(model_name, messages)
        options = {"num_ctx": ollama_num_ctx(
            model_name,
            [*messages, {"content": "x" * tool_chars}], reply_budget)}
        if temperature is not None:
            options["temperature"] = temperature
        if reply_budget is not None:
            options["num_predict"] = reply_budget
        sampling = kwargs.get("sampling") or {}
        # P51B25-A: anti-loop defaults first, Tune sampling wins.
        options.update(tiny_anti_loop_options(model_name, messages, sampling))
        options.update({field: sampling[field] for field in OLLAMA_SAMPLING_PARAMETERS if field in sampling})
        if options:
            payload["options"] = options
        if kwargs.get("tools"):
            payload["tools"] = kwargs["tools"]

        # Connection timeout: 5s, Total timeout: 90s (longer for streaming)
        timeout = httpx.Timeout(
            provider_stream_timeout("ollama"),
            connect=provider_stream_connect_timeout("ollama"),
        )
        yielded_content = False
        streamed_text = ""
        saw_terminal = False
        saw_tool_calls = False
        call_prefix = uuid4().hex[:12]
        next_tool_index = 0

        try:
            async with async_client(timeout=timeout) as client:
                if reasoning_effort and reasoning_effort != "none":
                    details = kwargs.get("ollama_details")
                    if details is None:
                        async with async_client(timeout=settings.HTTP_PROBE_TIMEOUT_SECONDS) as discovery:
                            details = await read_model_details(discovery, base_url, model_name)
                    levels = thinking_options(details)
                    if reasoning_effort in levels:
                        payload["think"] = levels[reasoning_effort]
                async with client.stream("POST", endpoint, json=payload) as response:
                    try:
                        response.raise_for_status()
                        async for line in iter_bounded_lines(response, SSE_FRAME_MAX_BYTES):  # P14-STRESS bounded line
                            if not line:
                                continue
                            try:
                                chunk = json.loads(line)
                            except ValueError as exc:
                                raise RuntimeError(
                                    "Ollama returned a malformed JSON stream chunk"
                                ) from exc
                            if not isinstance(chunk, dict):
                                raise RuntimeError(
                                    "Ollama returned a malformed stream chunk")
                            if chunk.get("error"):
                                detail = str(chunk["error"])
                                if "not found" in detail.lower():
                                    raise RuntimeError(
                                        f"The local model '{model_name}' is not "
                                        "downloaded in Ollama yet (model not "
                                        "found). Download it in Settings → "
                                        "Model Fit, or run "
                                        f"`ollama pull {model_name}` in a "
                                        "terminal, then send your message again."
                                    )
                                raise RuntimeError(detail)
                            message = chunk.get("message") or {}
                            if not isinstance(message, dict):
                                raise RuntimeError(
                                    "Ollama returned a malformed stream chunk")
                            content = message.get("content", "")
                            if not isinstance(content, str):
                                content = ""
                            thinking = message.get("thinking")
                            if content:
                                yielded_content = True
                                streamed_text += content
                            # P51B25-A: a looping tiny model would
                            # burn the whole budget repeating lines
                            # and still stop mid-file. Stop early as
                            # a length finish so Continue is offered
                            # from the last honest line instead.
                            if content and not chunk.get("done") \
                                    and repetition_loop_detected(streamed_text):
                                saw_terminal = True
                                yield ProviderStreamChunk(
                                    text=None,
                                    finish_reason=FinishReason.LENGTH,
                                    metadata={"provider_finish_reason": "repetition_loop"},
                                    terminal=True,
                                )
                                break
                            if chunk.get("done"):
                                saw_terminal = True
                            raw_finish = chunk.get("done_reason") if chunk.get("done") else None
                            usage = {
                                "input_tokens": chunk.get("prompt_eval_count"),
                                "output_tokens": chunk.get("eval_count"),
                            }
                            # FIX9-CHAT: bool is an int subclass and
                            # counts cannot be negative.
                            usage = {key: value for key, value in usage.items()
                                     if type(value) is int and value >= 0}
                            # Check for tool calls in the message - normalize Ollama format to OpenAI format
                            ollama_tool_calls = message.get("tool_calls") or []
                            if not isinstance(ollama_tool_calls, list):
                                ollama_tool_calls = []
                            ollama_tool_calls = [
                                tc for tc in ollama_tool_calls if isinstance(tc, dict)]
                            tool_calls = None
                            if ollama_tool_calls:
                                # Normalize Ollama tool call format to OpenAI format
                                # Ollama: {"id": "...", "function": {"index": 0, "name": "...", "arguments": {...}}}
                                # OpenAI: {"id": "...", "type": "function", "function": {"name": "...", "arguments": "..."}}
                                tool_calls = []
                                for tc in ollama_tool_calls:
                                    func = tc.get("function") or {}
                                    if not isinstance(func, dict):
                                        func = {}
                                    # FIX9-CHAT: a nameless call can
                                    # never run; dropping it beats
                                    # handing downstream name=None.
                                    name = func.get("name")
                                    if not isinstance(name, str) or not name.strip():
                                        continue
                                    index = func.get("index")
                                    if type(index) is not int or index < 0:
                                        index = next_tool_index
                                    next_tool_index = max(next_tool_index, index + 1)
                                    # Arguments might be a dict (Ollama) or string (OpenAI);
                                    # anything else is JSON-encoded, never passed raw.
                                    args = func.get("arguments", {})
                                    if not isinstance(args, str):
                                        args = json.dumps(args if args is not None else {})
                                    call_id = tc.get("id")
                                    normalized = {
                                        "id": call_id if isinstance(call_id, str) and call_id
                                        else f"ollama-{call_prefix}-{index}",
                                        "index": index,
                                        "type": "function",
                                        "function": {
                                            "name": name,
                                            "arguments": args,
                                        },
                                    }
                                    tool_calls.append(normalized)
                                if tool_calls:
                                    yielded_content = True
                                    saw_tool_calls = True
                                else:
                                    tool_calls = None
                            # FIX9-CHAT: a bare done frame is still
                            # the terminal chunk — dropping it left
                            # the reply without a finish.
                            if content or thinking or raw_finish or usage or tool_calls or chunk.get("done"):
                                # Determine finish reason - Ollama uses "stop" even for tool calls
                                finish_reason_val = None
                                if raw_finish:
                                    finish_reason_val = normalize_finish_reason(raw_finish)
                                elif chunk.get("done"):
                                    finish_reason_val = FinishReason.STOP
                                # Ollama reports stop even if it emitted tool calls in earlier frames.
                                if chunk.get("done") and saw_tool_calls and finish_reason_val == FinishReason.STOP:
                                    finish_reason_val = FinishReason.TOOL

                                yield ProviderStreamChunk(
                                    text=content or None,
                                    reasoning=thinking if isinstance(thinking, str) else None,
                                    tool_calls=tool_calls,
                                    finish_reason=finish_reason_val,
                                    usage=UsageInfo(**usage) if usage else None,
                                    metadata={"provider_finish_reason": str(raw_finish)} if raw_finish else None,
                                    terminal=bool(chunk.get("done")),
                                )
                    except httpx.HTTPStatusError as exc:
                        raise RuntimeError(
                            await _ollama_status_message(exc, model_name)
                        ) from exc
            if not saw_terminal:
                raise RuntimeError("Ollama response stream ended before its terminal chunk")
            if not yielded_content:
                raise RuntimeError(
                    "Ollama returned no visible text. Try increasing the output token limit."
                )
        except httpx.ConnectError as exc:
            # P38-LOCAL-MODEL: the raw httpx text ("All connection
            # attempts failed") told a beginner nothing. Name the
            # problem and the one next step; the typed prompt is kept
            # by the chat layer, so sending again after starting
            # Ollama just works. "connection" keeps the error
            # categorised as a retryable network error upstream.
            raise RuntimeError(
                "Sangam could not connect to Ollama on this computer "
                f"({base_url}) — the connection was refused, so Ollama "
                "is probably not running. Start the Ollama app (or run "
                "`ollama serve` in a terminal), then send your message "
                "again. Nothing was sent anywhere."
            ) from exc
        except httpx.TimeoutException as exc:
            raise RuntimeError(
                "Ollama on this computer took too long to answer. The "
                "model may still be loading — wait a few seconds and "
                "send again, or pick a smaller local model in the "
                "model list."
            ) from exc
        except httpx.HTTPStatusError as exc:
            raise RuntimeError(
                await _ollama_status_message(exc, model_name)
            ) from exc
        except (httpx.HTTPError, json.JSONDecodeError, RuntimeError) as exc:
            raise RuntimeError(f"Ollama request failed: {exc}") from exc
