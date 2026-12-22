"""
rag.py — chunk + retrieve for document RAG.

Replaces the old approach of stuffing the full extracted document text into
the chat prompt.  Instead, at ingest time we chunk the text and compute
embeddings (via chromadb's built-in ONNX model).  At query time we retrieve
only the top-k most relevant chunks.

Architecture
------------
* ChromaDB in persistent embedded mode (no external server).
* Default embedding: all-MiniLM-L6-v2 (ONNX, ~80 MB on first download).
* Chunking uses a simple character heuristic (~4 chars ≈ 1 token) with
  paragraph-boundary awareness.

Graceful degradation
--------------------
Any failure during indexing or retrieval is caught and logged — the caller
falls back to the full extracted text stored in the database, so a broken
RAG never takes down a chat request.
"""

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

# .. envvar:: CHROMA_DB_PATH
#    Override the persistent chromadb directory (useful in tests).
#

import importlib
import json
import logging
import math
import os
import re
import tempfile
import threading
import unicodedata
from pathlib import Path
from typing import Any


# OPT-3 (D-OPT3-1): chromadb is imported lazily, NOT here — it costs
# ~0.4–0.5 s of startup (1.44 s standalone) and is only needed on
# first RAG use. The tests patch backend.rag.chromadb.PersistentClient
# at module level, so the name is resolved lazily through the module
# __getattr__ below (PEP 562) and the functions resolve it through
# _lazy() — a bare global lookup inside a function does NOT consult
# __getattr__ (NameError), and _lazy() also honours a patched value
# sitting in the module __dict__. See backend/document.py for the
# same pattern (found the hard way: document.py needed two neighbour
# runs to get its patchable surface right).
def __getattr__(name: str):
    """Lazily resolve the chromadb module (PEP 562)."""
    if name == "chromadb":
        return importlib.import_module("chromadb")
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def _lazy(name: str):
    """Return a lazily-imported module global, honouring a patched value."""
    if name in globals():
        return globals()[name]
    value = __getattr__(name)
    globals()[name] = value
    return value

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

# ~500 tokens per chunk (1 token ≈ 4 chars for English prose)
CHUNK_SIZE = 500
# Overlap between consecutive chunks (tokens)
CHUNK_OVERLAP = 100
# Number of chunks to retrieve at query time
TOP_K = 5
# D-STAB4-3 / D-STAB4-5: hard cap on the keyword-side pool fetch. The
# pool is normally bounded by term relevance (see
# hybrid_retrieval.keyword_where_document); this cap only bounds the
# degenerate case (a term matching most of the index) and the
# zero-match fallback fetch. Same value as the memory path's
# KEYWORD_POOL_LIMIT.
KEYWORD_POOL_LIMIT = 500

# P22-RAG-EXTRACT: which chunker produced a chunk, stamped into
# chunk metadata at index time. Version 1 is everything indexed
# before the stamp existed (no metadata key) — including chunks
# made by the pre-P21 chunker that silently dropped the tail of
# oversized paragraphs. Bump when chunking changes in a way that
# makes old chunks worth refreshing; kb-status then reports those
# files as outdated and the reindex path can refresh only them.
CHUNKER_VERSION = 2

# Directory where chromadb stores its persistent index.
# Placed alongside the uploads directory, which is sibling of this file's
# parent (backend/ → backend/../.chromadb).
# Override via the CHROMA_DB_PATH env var (useful in tests).
_env_path = os.environ.get("CHROMA_DB_PATH")
if _env_path:
    CHROMA_DB_DIR = Path(_env_path)
elif os.environ.get("TEST_MODE") == "1":
    # P4-G8: test/probe backends booted from mainfiles/ must never write
    # fixture memories into the real store (38 bench/e2e records had to
    # be cleaned out of it). Explicit CHROMA_DB_PATH still wins above.
    CHROMA_DB_DIR = Path(tempfile.gettempdir()) / "sangam-test-chromadb"
else:
    CHROMA_DB_DIR = Path(__file__).resolve().parent.parent / ".chromadb"

# ---------------------------------------------------------------------------
# Lazy-init singleton client / collection
# ---------------------------------------------------------------------------

# Note: chromadb.PersistentClient and chromadb.Collection are functions (not
# classes) in chromadb 1.5.x, so we use Any for the type annotations rather
# than the | union syntax which requires class types.
_client: Any = None
_collection: Any = None
# WB-STARTUP: the background first-chat warm-up can race a
# real first chat; singleton creation must happen once.
_client_lock = threading.Lock()
_collection_lock = threading.Lock()

# P17-PERF: chunk-count cache for list_chunk_file_ids (kb-status
# re-scanned the whole index per call: 30k chunks = 908 ms measured;
# a $in-filtered scan was slower when the caller owns most files).
# The cache is served only when (a) no in-process mutation has
# happened since the scan — index_document / delete_document_chunks /
# reset_vector_index bump the generation BEFORE mutating — and
# (b) collection.count() still equals the scanned total, which
# catches external changes that move the total. An external
# same-total swap is the documented residual (single-process app;
# SANGAM_KB_COUNTS_CACHE=0 is the kill switch).
_chunk_counts_generation = 0
# (generation, total, counts, outdated file_ids) — P22 summary shape.
_chunk_counts_cache: tuple[int, int, dict[str, int], frozenset] | None = None


def _bump_chunk_counts_generation() -> None:
    global _chunk_counts_generation  # noqa: PLW0603 — module singleton, _collection precedent
    _chunk_counts_generation += 1


def _reset_chunk_counts_cache_for_testing() -> None:
    global _chunk_counts_cache  # noqa: PLW0603 — module singleton, _collection precedent
    _chunk_counts_cache = None
    _bump_chunk_counts_generation()


def _get_client() -> Any:
    global _client
    if _client is not None:
        return _client
    with _client_lock:
        if _client is not None:
            return _client
        return _create_client()


def _create_client() -> Any:
    global _client
    if _client is None:
        # OPT-3: lazy import via _lazy (see the module header note).
        chromadb = _lazy("chromadb")
        # Deliberately function-level: importing chromadb.config at
        # module top level would pull chromadb into startup (same
        # tolerance as OPT-1/OPT-2 lazy imports).
        from chromadb.config import Settings as ChromaSettings  # noqa: PLC0415

        CHROMA_DB_DIR.mkdir(parents=True, exist_ok=True)
        _client = chromadb.PersistentClient(
            path=str(CHROMA_DB_DIR),
            settings=ChromaSettings(anonymized_telemetry=False),
        )
    return _client


def _get_collection() -> Any:
    global _collection
    if _collection is not None:
        return _collection
    with _collection_lock:
        if _collection is not None:
            return _collection
        return _create_collection()


def _create_collection() -> Any:
    global _collection
    if _collection is None:
        # OPT-3: lazy import via _lazy (see the module header note).
        chromadb = _lazy("chromadb")

        client = _get_client()
        try:
            _collection = client.get_collection("document_chunks")
        except ValueError:
            _collection = client.create_collection("document_chunks")
        except chromadb.errors.NotFoundError:
            _collection = client.create_collection("document_chunks")
    return _collection


# ---------------------------------------------------------------------------
# Chunking
# ---------------------------------------------------------------------------

CHUNK_MODES = ("paragraph", "sentence", "heading", "separator")


def _separator_pattern_safe(pattern: str) -> bool:
    """Reject separator regexes with catastrophic-backtracking shape.

    P24-EXTRACT-RAG: the separator is user-supplied and split runs
    over the whole document; "(a+)+$" against 60 a's + "!" hung
    chunking (and the request indexing the file) effectively
    forever. A quantified group whose body itself contains a
    quantifier or an alternation — the classic exponential shape —
    and backreferences fall back to paragraph chunking, the same
    honest fallback an invalid pattern already gets. Ordinary
    separators ("\\n---\\n", "^## ", "\\n\\n+") are unaffected.
    """
    stack: list[dict] = []  # per open group: risky-body flag
    i = 0
    while i < len(pattern):
        ch = pattern[i]
        if ch == "\\":
            nxt = pattern[i + 1:i + 2]
            if nxt.isdigit() and nxt != "0":
                return False  # backreference
            i += 2
            continue
        if ch == "[":
            # Skip a character class (] first is literal).
            i += 1
            if pattern[i:i + 1] == "^":
                i += 1
            if pattern[i:i + 1] == "]":
                i += 1
            while i < len(pattern) and pattern[i] != "]":
                i += 2 if pattern[i] == "\\" else 1
            i += 1
            continue
        if ch == "(":
            stack.append({"risky": False})
            # Skip group prefix (?: (?= (?P<name> (?i) etc.
            if pattern[i + 1:i + 2] == "?":
                j = i + 2
                while j < len(pattern) and pattern[j] not in "):":
                    j += 1
                if pattern[j:j + 1] == ")":
                    stack.pop()  # flag group, no body
                    i = j + 1
                    continue
                i = j + 1
                continue
            i += 1
            continue
        if ch == ")":
            frame = stack.pop() if stack else {"risky": False}
            nxt = pattern[i + 1:i + 2]
            if frame["risky"] and nxt in ("*", "+", "{"):
                return False
            if stack and (frame["risky"] or nxt in ("*", "+", "{")):
                # A quantified/risky inner group makes the outer
                # body risky if the outer is quantified in turn.
                stack[-1]["risky"] = True
            i += 1
            continue
        if ch in ("*", "+", "{", "|") and stack:
            stack[-1]["risky"] = True
        i += 1
    return True

def _separator_non_capturing(pattern: str) -> str:
    """The separator pattern with capture groups made
    non-capturing (P30-EXTRACT-RAG), so re.split does not
    return the separator itself as a chunk. Escapes, character
    classes and group prefixes (lookarounds, flags) are kept
    exactly; named groups become plain non-capturing."""
    out: list[str] = []
    i = 0
    while i < len(pattern):
        ch = pattern[i]
        if ch == "\\":
            out.append(pattern[i:i + 2])
            i += 2
            continue
        if ch == "[":
            j = i + 1
            if pattern[j:j + 1] == "^":
                j += 1
            if pattern[j:j + 1] == "]":
                j += 1
            while j < len(pattern) and pattern[j] != "]":
                j += 2 if pattern[j] == "\\" else 1
            out.append(pattern[i:j + 1])
            i = j + 1
            continue
        if ch == "(":
            if pattern[i + 1:i + 2] == "?":
                if pattern[i + 2:i + 3] == "P" \
                        and pattern[i + 3:i + 4] == "<":
                    end = pattern.find(">", i + 4)
                    if end > 0:
                        out.append("(?:")
                        i = end + 1
                        continue
                out.append("(")
                i += 1
                continue
            out.append("(?:")
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _chunk_units(  # noqa: PLR0911, PLR0912 — one branch per chunk mode
        text: str, mode: str, separator: str) -> list[str] | None:
    """Split text into accrual units for a chunk mode (P8-MEM-1).

    None means "use the paragraph path" (default mode, or an invalid
    separator pattern — a bad user regex falls back, never raises).
    """
    if mode == "sentence":
        # P21-EXTRACT: abbreviation-aware ("Dr. Smith", "D.C. He"
        # stay whole) instead of splitting on every period+space.
        from .hybrid_retrieval import split_sentences  # noqa: PLC0415

        return split_sentences(text) or None
    if mode == "heading":
        # Topic sections: each markdown heading starts a unit and
        # stays with its body; preamble before the first heading is
        # its own unit. P21-EXTRACT: "#" lines inside fenced code
        # blocks are comments, not headings.
        # P30-EXTRACT-RAG: a longer fence (````) is not closed
        # by a shorter one inside it, and setext headings
        # (Title / =====) start a unit like ATX headings.
        units: list[str] = []
        current: list[str] = []
        fence = ""
        for line in text.strip().splitlines():
            stripped = line.lstrip()
            fence_match = re.match(r"(`{3,}|~{3,})", stripped)
            if fence_match:
                marker = fence_match.group(1)
                if not fence:
                    fence = marker
                elif marker[0] == fence[0] \
                        and len(marker) >= len(fence):
                    fence = ""
                current.append(line)
                continue
            if not fence and re.match(r"#{1,6}\s+", line) and current:
                units.append("\n".join(current).strip())
                current = []
            elif not fence and re.fullmatch(r"=+|-+", stripped) \
                    and len(current) >= 1 \
                    and current[-1].strip() \
                    and not re.match(r"#{1,6}\s+", current[-1]) \
                    and not current[-1].lstrip().startswith(
                        ("-", "*", "+", "|", ">")):
                # Setext underline: the previous line is the
                # heading, so the unit boundary is before it.
                heading = current.pop()
                if current:
                    units.append("\n".join(current).strip())
                current = [heading]
            current.append(line)
        if current:
            units.append("\n".join(current).strip())
        return [u for u in units if u] or None
    if mode == "separator" and separator:
        # P24-EXTRACT-RAG + P24-PERF-STRESS: the separator is a user
        # regex over a whole document; a catastrophic one ((a|aa)+$)
        # must fall back to the paragraph path — refused up front by
        # the shape check, and bounded by the regex budget if it
        # slips through — instead of hanging indexing.
        if not _separator_pattern_safe(separator[:200]):
            return None
        # P30-EXTRACT-RAG: capture groups in the separator
        # ("(---)") used to land in the index as their own
        # chunks, and an empty-matching separator ("x*")
        # shredded the text into single characters. Captures
        # become non-capturing; a pattern that matches empty
        # at an arbitrary position falls back to paragraphs
        # (zero-width lookahead separators like "(?=##)" do
        # not match empty on plain text and still work).
        pattern = _separator_non_capturing(separator[:200])
        try:
            probe = re.compile(pattern)
        except re.error:
            return None
        if probe.match("a") and probe.match("a").end() == 0:
            return None
        from .resource_limits import UserRegexError, user_regex_split  # noqa: PLC0415

        try:
            parts = user_regex_split(pattern, text)
        except UserRegexError:
            return None
        units = [p.strip() for p in parts if p and p.strip()]
        # P21-EXTRACT: no silent 5,000-unit cap dropping the tail of
        # the document from the index; accrual bounds chunk size.
        return units or None
    return None


_WHITESPACE_RE = re.compile(r"\s")


def _rfind_whitespace(text: str, start: int, end: int) -> int:
    """Last whitespace index in text[start:end], or -1.

    P24-EXTRACT-RAG: word-boundary cuts searched only for ASCII
    space, so NBSP-joined text (word-processor exports) and
    tab/newline-joined text hard-cut mid-word."""
    found = -1
    for match in _WHITESPACE_RE.finditer(text, start, end):
        found = match.start()
    return found

def _split_oversized(  # noqa: PLR0912, PLR0915 — boundary preference ladder
        unit: str, target_chars: int, overlap_chars: int) -> list[str]:
    """Split one oversized unit into <=target pieces with overlap.

    P21-EXTRACT: cuts prefer sentence/word boundaries in the back
    half of the window (a hard mid-word cut only when the text has
    no boundary at all, e.g. a base64 blob), and the overlap carry
    starts on a word boundary so no chunk begins mid-word. Every
    character of the unit lands in some piece — the old paragraph
    path kept only the first window plus an overlap slice and
    silently discarded the rest of the paragraph.
    """
    pieces: list[str] = []
    start = 0
    while len(unit) - start > target_chars:
        window_end = start + target_chars
        cut = window_end
        # Sentence boundary, skipping abbreviation periods
        # ("Prof. Jones" is not a cut point).
        from .hybrid_retrieval import _SENTENCE_ABBREVS  # noqa: PLC0415

        boundary = unit.rfind("\n", start, window_end)
        probe = window_end
        while True:
            dot = unit.rfind(". ", start, probe)
            if dot < 0:
                break
            word = unit[start:dot].rsplit(None, 1)[-1].casefold() \
                if unit[start:dot].split() else ""
            if word.rstrip(".") not in _SENTENCE_ABBREVS and len(word) > 1:
                boundary = max(boundary, dot)
                break
            probe = dot
        if boundary > start + target_chars // 2:
            cut = boundary + 1
        else:
            space = _rfind_whitespace(unit, start, window_end)
            # Do not end a piece on an abbreviation ("... met
            # Prof.") when an earlier word boundary exists.
            while space > start + target_chars // 2:
                word = unit[start:space].rsplit(None, 1)[-1].casefold()
                if not (word.endswith(".") and (
                        word.rstrip(".") in _SENTENCE_ABBREVS
                        or len(word) == 2)):
                    break
                space = _rfind_whitespace(unit, start, space)
            if space > start + target_chars // 2:
                cut = space
        # Never separate a base letter from its combining marks
        # (a chunk starting with a bare accent renders/searches
        # as a different word). P30-EXTRACT-RAG: Mc vowel signs
        # have combining class 0, so the old check let a chunk
        # start on a bare ा; ZWJ sequences, skin-tone modifiers,
        # variation selectors and regional-indicator pairs are
        # likewise one grapheme and must not be split.
        def _is_joiner_char(ch: str) -> bool:
            return bool(unicodedata.combining(ch)) \
                or unicodedata.category(ch) in ("Mn", "Mc", "Me") \
                or ch in ("\u200c", "\u200d") \
                or "\ufe00" <= ch <= "\ufe0f" \
                or "\U0001f3fb" <= ch <= "\U0001f3ff"

        while cut < len(unit) and _is_joiner_char(unit[cut]):
            cut += 1
            # A virama/ZWJ pulls the next consonant into the
            # same cluster; keep it with its base.
            if cut < len(unit) and unit[cut - 1] in (
                    "\u200d", "\u094d", "\u09cd", "\u0a4d",
                    "\u0acd", "\u0b4d", "\u0bcd", "\u0c4d",
                    "\u0ccd", "\u0d4d", "\u0dca", "\u17d2",
                    "\u1039"):
                cut += 1
        if 0 < cut < len(unit) \
                and "\U0001f1e6" <= unit[cut - 1] <= "\U0001f1ff" \
                and "\U0001f1e6" <= unit[cut] <= "\U0001f1ff":
            # Do not split a flag's regional-indicator pair
            # when the first half is unpaired in this piece.
            run = 0
            probe = cut - 1
            while probe >= start and \
                    "\U0001f1e6" <= unit[probe] <= "\U0001f1ff":
                run += 1
                probe -= 1
            if run % 2 == 1:
                cut += 1
        piece = unit[start:cut].strip()
        if piece:
            pieces.append(piece)
        nxt = max(start + 1, cut - overlap_chars)
        while nxt > start + 1 and _is_joiner_char(unit[nxt]):
            nxt -= 1
        if overlap_chars:
            # Snap back to a word start so the overlap carry never
            # begins mid-word ("gton D.C. ...").
            space = _rfind_whitespace(unit, start, nxt)
            if space >= start:
                nxt = space + 1
        start = nxt if nxt > start else cut
    tail = unit[start:].strip()
    if tail:
        pieces.append(tail)
    return pieces


def _split_table_unit(unit: str, target_chars: int) -> list[str] | None:
    """Split an oversized markdown table by rows, repeating the
    header (and any heading above it on the first piece) so no
    chunk starts mid-row or loses what its columns mean
    (P31-EXTRACT-RAG). None when the unit is not a clean table."""
    lines = [line for line in unit.splitlines() if line.strip()]
    header_at = None
    for i in range(len(lines) - 1):
        if lines[i].lstrip().startswith("|") and re.fullmatch(
                r"\|?[\s:|-]+\|?", lines[i + 1].strip()) \
                and "-" in lines[i + 1]:
            header_at = i
            break
    if header_at is None:
        return None
    prefix = lines[:header_at]
    header = lines[header_at:header_at + 2]
    rows = lines[header_at + 2:]
    if not rows or any(not row.lstrip().startswith("|")
                       for row in rows):
        return None
    if any(len(row) > target_chars for row in rows):
        return None  # a giant row needs the generic splitter
    # P38-EXTRACT-RAG: the heading above the table rides on
    # every piece, like a fence prefix (P37) — continuation
    # table chunks kept their columns but lost their topic.
    if prefix and sum(len(line) for line in prefix) \
            >= target_chars // 2:
        prefix = []
    pieces: list[str] = []
    current = [*prefix, *header]
    current_len = sum(len(line) + 1 for line in current)
    for row in rows:
        if current_len + len(row) + 1 > target_chars \
                and len(current) > len(prefix) + len(header):
            pieces.append("\n".join(current))
            current = [*prefix, *header]
            current_len = sum(len(line) + 1 for line in current)
        current.append(row)
        current_len += len(row) + 1
    if len(current) > len(header):
        pieces.append("\n".join(current))
    return pieces or None


def _split_fence_unit(unit: str, target_chars: int) -> list[str] | None:
    """Split an oversized fenced code block by lines, repeating
    the opening fence (with its language) and closing each piece,
    so no chunk is bare code with no stated language
    (P31-EXTRACT-RAG). None when not a clean fenced block."""
    lines = unit.splitlines()
    if len(lines) < 3:
        return None
    # P37-EXTRACT-RAG: a heading/intro above the fence (the
    # heading merge puts "# Code" over the block) defeated
    # this splitter, and the generic split's continuation
    # chunks were bare code with no fence or language. The
    # prefix rides on every piece, like a table header.
    fence_at = next(
        (i for i, line in enumerate(lines[:3])
         if re.fullmatch(r"(`{3,}|~{3,})[^\s`~]*",
                         line.strip())), None)
    if fence_at is None:
        return None
    prefix = [line for line in lines[:fence_at] if line.strip()]
    if prefix and sum(len(line) for line in prefix) \
            >= target_chars // 2:
        return None
    opening = lines[fence_at].strip()
    match = re.fullmatch(r"(`{3,}|~{3,})[^\s`~]*", opening)
    fence = match.group(1)
    body = lines[fence_at + 1:]
    if body and re.fullmatch(r"`{3,}|~{3,}", body[-1].strip()) \
            and body[-1].strip()[0] == fence[0] \
            and len(body[-1].strip()) >= len(fence):
        body = body[:-1]
    if any(len(line) > target_chars - len(opening) - len(fence) - 2
           for line in body):
        return None
    head = "\n".join([*prefix, opening]) if prefix else opening
    pieces: list[str] = []
    current: list[str] = []
    current_len = len(head) + len(fence) + 2
    for line in body:
        if current and current_len + len(line) + 1 > target_chars:
            pieces.append("\n".join([head, *current, fence]))
            current, current_len = [], len(head) + len(fence) + 2
        current.append(line)
        current_len += len(line) + 1
    if current:
        pieces.append("\n".join([head, *current, fence]))
    return pieces or None


def _split_list_unit(unit: str, target_chars: int) -> list[str] | None:  # noqa: PLR0911, PLR0912, PLR0915 — one branch per list shape
    """Split an oversized list/blockquote by items/lines
    (P32-EXTRACT-RAG), like the table/fence splitters: the
    generic splitter's overlap carry opened continuation
    chunks mid-item ("descriptive words here\n- Item 4"),
    losing the marker that says what the lines are. None
    when the unit is not a clean list or blockquote."""
    lines = [line for line in unit.splitlines() if line.strip()]
    item_re = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\S")
    # P35-EXTRACT-RAG: a short list intro ("Shopping list:")
    # rides on every piece like a heading, instead of
    # chunking alone or defeating the list splitter.
    first_item = next(
        (i for i, line in enumerate(lines) if item_re.match(line)),
        None)
    # P38-EXTRACT-RAG: a heading above a blockquote defeated
    # this splitter (quote lines are not list items), so the
    # generic overlap split opened continuations mid-line
    # with no heading and no ">" marker. The prefix rides on
    # every piece, like a list intro.
    first_quote = next(
        (i for i, line in enumerate(lines)
         if line.lstrip().startswith(">")), None)
    if first_quote and first_quote <= 2 and all(
            line.lstrip().startswith(">")
            for line in lines[first_quote:]):
        prefix = "\n".join(lines[:first_quote])
        if len(prefix) < target_chars // 2:
            pieces = _split_list_unit(
                "\n".join(lines[first_quote:]),
                target_chars - len(prefix) - 2)
            if pieces:
                return [f"{prefix}\n\n{piece}" for piece in pieces]
    if first_item and first_item <= 2:
        prefix = "\n".join(lines[:first_item])
        if len(prefix) < target_chars // 2:
            pieces = _split_list_unit(
                "\n".join(lines[first_item:]),
                target_chars - len(prefix) - 2)
            if pieces:
                return [f"{prefix}\n\n{piece}" for piece in pieces]
    if len(lines) < 2:
        # P35-EXTRACT-RAG: one long blockquote line split
        # generically lost the ">" marker on continuations.
        if lines and lines[0].lstrip().startswith(">"):
            body = re.sub(r"^\s*>\s?", "", lines[0])
            return ["\n".join(
                        f"> {line}" if line else ">"
                        for line in piece.splitlines())
                    for piece in _split_oversized(
                        body, max(40, target_chars - 4), 0)]
        return None
    if all(line.lstrip().startswith(">") for line in lines):
        if any(len(line) > target_chars for line in lines):
            body = "\n".join(
                re.sub(r"^\s*>\s?", "", line) for line in lines)
            return ["\n".join(
                        f"> {line}" if line else ">"
                        for line in piece.splitlines())
                    for piece in _split_oversized(
                        body, max(40, target_chars - 4), 0)]
        items = [[line] for line in lines]
        # P39-EXTRACT-RAG: an admonition's kind line
        # (> [!NOTE]/[!WARNING]) is the quote's heading;
        # continuation chunks lost whether it was a note
        # or a warning. It rides on every piece, like a
        # table header.
        if re.match(r"^\s*>\s*\[!(?:NOTE|TIP|IMPORTANT|"
                    r"WARNING|CAUTION)\]", lines[0],
                    re.IGNORECASE) and len(items) > 1:
            header, rest = items[0], items[1:]
            pieces = []
            current = [header]
            current_len = len(header[0]) + 1
            for item in rest:
                item_len = len(item[0]) + 1
                if item_len > target_chars:
                    return None
                if len(current) > 1 and \
                        current_len + item_len > target_chars:
                    pieces.append(
                        "\n".join(line for group in current
                                  for line in group))
                    current, current_len = [header], \
                        len(header[0]) + 1
                current.append(item)
                current_len += item_len
            if len(current) > 1:
                pieces.append(
                    "\n".join(line for group in current
                              for line in group))
            return pieces or None
    elif item_re.match(lines[0]):
        # P33-EXTRACT-RAG: only a marker at the list's own
        # indent starts an item — a deeper-indented sub-item
        # belongs to its parent, and splitting between them
        # orphaned the sub-item at a chunk head with no parent
        # stating what it details.
        base_indent = len(lines[0]) - len(lines[0].lstrip())
        items = []
        for line in lines:
            indent = len(line) - len(line.lstrip())
            if item_re.match(line) and indent <= base_indent:
                items.append([line])
            elif line[:1] in (" ", "\t") and items:
                items[-1].append(line)  # nested/wrapped item line
            else:
                return None
    else:
        return None
    if len(items) < 2:
        return None
    pieces: list[str] = []
    current: list[str] = []
    current_len = 0
    for item in items:
        item_len = sum(len(line) + 1 for line in item)
        if item_len > target_chars:
            # A parent with many sub-items: split by sub-lines,
            # repeating the parent line on every piece (like a
            # table header) instead of orphaning sub-items.
            if len(item) < 2 or any(
                    len(line) > target_chars for line in item):
                return None  # a giant item needs the generic splitter
            if current:
                pieces.append("\n".join(current))
                current, current_len = [], 0
            parent, rest = item[0], item[1:]
            piece = [parent]
            piece_len = len(parent) + 1
            for line in rest:
                if len(piece) > 1 and \
                        piece_len + len(line) + 1 > target_chars:
                    pieces.append("\n".join(piece))
                    piece, piece_len = [parent], len(parent) + 1
                piece.append(line)
                piece_len += len(line) + 1
            if len(piece) > 1:
                current, current_len = piece, piece_len
            continue
        if current and current_len + item_len > target_chars:
            pieces.append("\n".join(current))
            current, current_len = [], 0
        current.extend(item)
        current_len += item_len
    if current:
        pieces.append("\n".join(current))
    return pieces or None


def _split_math_unit(unit: str, target_chars: int) -> list[str] | None:
    """Split an oversized $$ math block by lines, repeating
    the heading and the $$ fences (P39-EXTRACT-RAG): the
    generic split opened continuations mid-expression
    ("+ hills_53") with no fence stating it is math.
    None when not a clean math block."""
    lines = unit.splitlines()
    if len(lines) < 3:
        return None
    fence_at = next(
        (i for i, line in enumerate(lines[:3])
         if line.strip() in ("$$", r"\[")), None)
    if fence_at is None:
        return None
    opening = lines[fence_at].strip()
    closing = "$$" if opening == "$$" else r"\]"
    prefix = [line for line in lines[:fence_at] if line.strip()]
    if prefix and sum(len(line) for line in prefix) \
            >= target_chars // 2:
        return None
    body = lines[fence_at + 1:]
    if body and body[-1].strip() == closing:
        body = body[:-1]
    if not body or any(
            len(line) > target_chars - len(opening) * 2 - 2
            for line in body):
        return None
    head = "\n\n".join([*prefix, opening]) if prefix else opening
    pieces: list[str] = []
    current: list[str] = []
    current_len = len(head) + len(closing) + 2
    for line in body:
        if current and current_len + len(line) + 1 > target_chars:
            pieces.append("\n".join([head, *current, closing]))
            current, current_len = [], \
                len(head) + len(closing) + 2
        current.append(line)
        current_len += len(line) + 1
    if current:
        pieces.append("\n".join([head, *current, closing]))
    return pieces or None


def _split_definition_unit(
        unit: str, target_chars: int) -> list[str] | None:
    """Split an oversized definition list (Term / : definition)
    by term, repeating the heading (P39-EXTRACT-RAG): the
    generic split opened a continuation mid-definition with
    its term lost. None when not a clean definition list."""
    lines = [line for line in unit.splitlines() if line.strip()]
    prefix: list[str] = []
    while lines and len(prefix) < 2 and re.match(
            r"#{1,6}\s+\S", lines[0]):
        prefix.append(lines.pop(0))
    if prefix and sum(len(line) for line in prefix) \
            >= target_chars // 2:
        return None
    items: list[list[str]] = []
    for line in lines:
        if line.lstrip().startswith(":"):
            if not items:
                return None
            items[-1].append(line)
        elif items and len(items[-1]) == 1:
            return None  # a term with no definition
        else:
            items.append([line])
    if len(items) < 2 or any(len(item) < 2 for item in items):
        return None
    if any(sum(len(line) + 1 for line in item) > target_chars
           for item in items):
        return None
    head = "\n\n".join(prefix)
    pieces: list[str] = []
    current: list[str] = []
    current_len = len(head) + 2 if head else 0
    for item in items:
        item_len = sum(len(line) + 1 for line in item)
        if current and current_len + item_len > target_chars:
            body = "\n".join(current)
            pieces.append(f"{head}\n\n{body}" if head else body)
            current, current_len = [], len(head) + 2 if head else 0
        current.extend(item)
        current_len += item_len
    if current:
        body = "\n".join(current)
        pieces.append(f"{head}\n\n{body}" if head else body)
    return pieces or None


def _split_reference_unit(  # noqa: PLR0911, PLR0912 — one branch per entry family
        unit: str, target_chars: int) -> list[str] | None:
    """Split an oversized footnote/reference/abbreviation
    list by entry, repeating the heading (P40-EXTRACT-RAG):
    the generic split opened a continuation mid-entry
    ("about monsoon rainfall") with the [^n]: marker that
    names the entry lost, like a definition without its
    term. P41-EXTRACT-RAG: a transcript's speaker turns, a
    Step N: instruction list and a timestamped log are the
    same entry shape — the generic split orphaned "river."
    / "soup gently…" / a log line's tail with the speaker,
    step or timestamp that names it lost. P42-EXTRACT-RAG:
    an agenda's time entries, a Day N: itinerary, a diary's
    date entries, a [time] chat export and a year timeline
    are the same shape — continuations opened mid-entry
    ("today", "entry 23 today") with the time/day/date/year
    that names it lost. P43-EXTRACT-RAG: labelled numbered
    entries (Question/Unit/Chapter/Item/Subject/Set/
    Version/Class/Period/Lecture/Episode/Page/Slide/Rule/
    Article/Section/Clause/Para/Week/Month N:) and a bank
    statement's DD/MM/YYYY lines are the same shape — the
    generic split orphaned the question/unit/chapter and
    the transaction date that names the entry. P44-EXTRACT-
    RAG: act/scene/part/module/lesson/topic/exercise/
    example/figure/table/equation/theorem/appendix/
    annexure/exhibit/schedule/paragraph/verse/answer/
    solution/order/ticket/case/issue/task/quarter/year/
    stop/visit/release/volume/book entries and a bank
    statement's DD-Mon-YYYY / DD Mon YYYY lines likewise.
    P45-EXTRACT-RAG: level/round/stage/phase/sprint/
    milestone/requirement/feature/entry/record/session/
    semester/term/match/inning/over/lap/floor/room/
    platform/track/lane/dose/ingredient/instruction/
    note/warning/comment/post/message/goal/priority/
    group/team/grade/division entries and a bank
    statement's DD.MM.YYYY / YYYY/MM/DD / Mon DD YYYY
    lines likewise.
    P46-EXTRACT-RAG: problem/point/test/bug/story/
    epic/tutorial/assignment/quiz/exam/paper/annex/
    form/field/column/row/cell/sheet/line/stanza/
    season/disc/edition/revision/build/patch/hotfix/
    commit/branch/tag/node/server/cluster/shard/
    replica/worker/job/run/pipeline/gate/check/
    control/policy/standard/criterion/objective/
    deliverable/program/project/account/customer/
    invoice/payment/transaction/receipt/shipment/
    delivery/return/refund/claim/premium/loan/
    deposit/withdrawal/transfer/balance/statement/
    ledger/voucher/batch/lot/serial/asset/device/
    sensor/meter/reading/sample/specimen/patient/
    appointment/prescription/diagnosis/treatment/
    procedure/surgery/therapy/workout/rep/kilometre/
    mile/heat/race/game/foul/penalty/corner/throw/
    serve/rally entries and a bank statement's
    YYYY.MM.DD / DD-MM-YYYY / weekday / ordinal
    lines likewise.
    P49-DOCS-EXTRACT: initiative/workstream/portfolio/
    backlog/roadmap/timeline/calendar/agenda/minutes/
    action/decision/risk/dependency/assumption/constraint/
    scope/budget/cost/estimate/forecast/actual/variance/
    revenue/expense/profit/loss/margin/growth/retention/
    churn/conversion/engagement/traffic/visitor/client/
    vendor/supplier/partner/stakeholder/sponsor/owner/
    manager/leader/member/participant/attendee/speaker/
    panelist/moderator/organizer/volunteer/guest/host/
    judge/referee/umpire/coach/player/captain and the
    other people/role entries below, and a bank
    statement's 1/1/2026 / Jan 1st 2026 / 2026 Jan 01 /
    Thu, 01 Jan 2026 lines likewise.
    P50-EXTRACT: definition/activity/category/
    department and the other document/work/people/
    transport labelled entries below, and TODO/FIXME/
    XXX/HACK/NOTE marker, #issue, [reference],
    section-sign, decimal-section, A1. appendix and
    (1) entry shapes likewise (the P49 leftovers).
    P51-EXTRACT-RAG: outcome/theme/pillar and the
    other plan/work/event/course/venue labelled
    entries below, roman/letter entry numbers
    (Section I, Appendix A), and letter/roman,
    bracketed-letter, number-colon/dash, abbreviated
    Fig./Eq./No. and time-range entry shapes likewise
    (the P50 leftovers).
    None when
    not a clean entry list of one family."""
    lines = [line for line in unit.splitlines() if line.strip()]
    prefix: list[str] = []
    while lines and len(prefix) < 2 and re.match(
            r"#{1,6}\s+\S", lines[0]):
        prefix.append(lines.pop(0))
    if prefix and sum(len(line) for line in prefix) \
            >= target_chars // 2:
        return None
    families = (
        re.compile(r"^\s*(?:\[\^[^\]]+\]|\[[^\]]+\]"
                   r"|\*\[[^\]]+\]):\s+\S"),
        re.compile(r"^\s*Step\s+\d+\s*[:.)]\s+\S",
                   re.IGNORECASE),
        re.compile(r"^\s*\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}"
                   r"(?::\d{2})?\b.*\S"),
        # P50-EXTRACT: a TODO/FIXME/XXX/HACK/NOTE marker
        # line is a task entry, not a transcript speaker;
        # claiming it here orphaned its continuation.
        re.compile(r"^(?!(?:TODO|FIXME|XXX|HACK|NOTE)\s*:)"
                   r"([A-Z][\w.'-]*"
                   r"(?: [A-Z][\w.'-]*){0,2}):\s+\S"),
        # P42-EXTRACT-RAG: agenda / itinerary / diary /
        # timestamped-chat / timeline entries.
        re.compile(r"^\s*\[\d{1,2}:\d{2}(?::\d{2})?\]\s+\S"),
        re.compile(r"^\s*Day\s+\d+\s*[:.)-]\s+\S",
                   re.IGNORECASE),
        re.compile(r"^\s*\d{4}-\d{2}-\d{2}\s+\S"),
        re.compile(r"^\s*\d{1,2}:\d{2}(?::\d{2})?"
                   r"\s*(?:am|pm)?\s+\S", re.IGNORECASE),
        re.compile(r"^\s*\d{4}\s*:\s+\S"),
        # P43-EXTRACT-RAG: labelled numbered entries and
        # bank-statement date lines. A clean list only,
        # like the families above — every line must carry
        # the same entry shape.
        re.compile(
            r"^\s*(?:Question|Unit|Chapter|Item|Subject|Set|"
            r"Class|Period|Lecture|Episode|Page|Slide|Rule|"
            r"Article|Section|Clause|Para|Week|Month|"
            # P44-EXTRACT-RAG: the labelled-entry list
            # continued (play/course/paper/report/court/
            # exam/order/support/plan/route/clinic/book).
            r"Act|Scene|Part|Module|Lesson|Topic|Exercise|"
            r"Example|Figure|Table|Equation|Theorem|"
            r"Appendix|Annexure|Exhibit|Schedule|Paragraph|"
            r"Verse|Answer|Solution|Order|Ticket|Case|"
            r"Issue|Task|Quarter|Year|Stop|Visit|Release|"
            r"Volume|Book|"
            # P45-EXTRACT-RAG: the labelled-entry list
            # continued (course/work/sport/venue/medical/
            # recipe/support/plan/school entries).
            r"Level|Round|Stage|Phase|Sprint|Milestone|"
            r"Requirement|Feature|Entry|Record|Session|"
            r"Semester|Term|Match|Inning|Over|Lap|Floor|"
            r"Room|Platform|Track|Lane|Dose|Ingredient|"
            r"Instruction|Note|Warning|Comment|Post|"
            r"Message|Goal|Priority|Group|Team|Grade|"
            # P46-EXTRACT-RAG: the labelled-entry list
            # continued (school/work/software/ops/plan/
            # finance/asset/medical/sport entries).
            r"Division|Problem|Point|Test|Bug|Story|Epic|Tutorial|"
            r"Assignment|Quiz|Exam|Paper|Annex|Form|Field|Column|"
            r"Row|Cell|Sheet|Line|Stanza|Season|Disc|Edition|"
            r"Revision|Build|Patch|Hotfix|Commit|Branch|Tag|Node|"
            r"Server|Cluster|Shard|Replica|Worker|Job|Run|Pipeline|"
            r"Gate|Check|Control|Policy|Standard|Criterion|"
            r"Objective|Deliverable|Program|Project|Account|"
            r"Customer|Invoice|Payment|Transaction|Receipt|"
            r"Shipment|Delivery|Return|Refund|Claim|Premium|Loan|"
            r"Deposit|Withdrawal|Transfer|Balance|Statement|Ledger|"
            r"Voucher|Batch|Lot|Serial|Asset|Device|Sensor|Meter|"
            r"Reading|Sample|Specimen|Patient|Appointment|"
            r"Prescription|Diagnosis|Treatment|Procedure|Surgery|"
            r"Therapy|Workout|Rep|Kilometre|Mile|Heat|Race|Game|"
            r"Foul|Penalty|Corner|Throw|Serve|Rally|"
            # P49-DOCS-EXTRACT: the labelled-entry list
            # continued (plan/work/people/role entries).
            r"Initiative|Workstream|Portfolio|Backlog|Roadmap|Timeline|"
            r"Calendar|Agenda|Minutes|Action|Decision|Risk|Dependency|"
            r"Assumption|Constraint|Scope|Budget|Cost|Estimate|Forecast|"
            r"Actual|Variance|Revenue|Expense|Profit|Loss|Margin|Growth|"
            r"Retention|Churn|Conversion|Engagement|Traffic|Visitor|"
            r"Client|Vendor|Supplier|Partner|Stakeholder|Sponsor|Owner|"
            r"Manager|Leader|Member|Participant|Attendee|Speaker|Panelist|"
            r"Moderator|Organizer|Volunteer|Guest|Host|Judge|Referee|"
            r"Umpire|Coach|Player|Captain|Athlete|Runner|Swimmer|Cyclist|"
            r"Boxer|Wrestler|Gymnast|Skater|Skier|Surfer|Diver|Climber|"
            r"Hiker|Camper|Fisher|Hunter|Farmer|Gardener|Cook|Chef|Baker|"
            r"Waiter|Barista|Cashier|Clerk|Officer|Inspector|Auditor|"
            r"Accountant|Engineer|Architect|Designer|Developer|Tester|"
            r"Analyst|Consultant|Advisor|Lawyer|Doctor|Nurse|Teacher|"
            r"Student|Principal|Professor|Lecturer|Scholar|Researcher|"
            r"Scientist|Artist|Musician|Singer|Dancer|Actor|Director|"
            r"Producer|Writer|Author|Editor|Publisher|Journalist|Reporter|"
            r"Photographer|Animator|Illustrator|Painter|Sculptor|Potter|"
            r"Weaver|Tailor|Carpenter|Plumber|Electrician|Mechanic|"
            r"Technician|Operator|Driver|Pilot|Sailor|Soldier|Guard|"
            # P50-EXTRACT: the labelled-entry list
            # continued (document/work/people/transport
            # entries).
            r"Definition|Activity|Category|Department|Introduction|Conclusion|Summary|Overview|Background|Method|Result|Discussion|Reference|Bibliography|Glossary|Index|Preface|Foreword|Afterword|Epilogue|Prologue|Interlude|Finale|Opening|Closing|Arrival|Departure|Journey|Trip|Tour|Stay|Night|Morning|Evening|Afternoon|Weekend|Holiday|Vacation|Festival|Ceremony|Ritual|Prayer|Hymn|Psalm|Mantra|Shloka|Chorus|Refrain|Intro|Outro|Solo|Duet|Trio|Quartet|Orchestra|Band|Choir|Ensemble|Cast|Crew|Staff|Faculty|Management|Leadership|Committee|Board|Council|Assembly|Senate|Parliament|Court|Tribunal|Commission|Authority|Agency|Bureau|Office|Wing|Squad|Platoon|Company|Battalion|Regiment|Brigade|Corps|Army|Navy|Police|Force|Patrol|Watch|Shift|Duty|Roster|Timetable|Itinerary|Route|Vehicle|Train|Bus|Flight|Ship|Boat|Bicycle|Motorcycle|Scooter|Truck|Tractor|Ambulance|Firetruck|"
            # P51-EXTRACT-RAG: the labelled-entry list
            # continued (plan/work/event/course/venue
            # entries).
            r"Outcome|Theme|Pillar|Focus|Area|Domain|Stream|Pod|Tribe|Guild|Circle|Forum|Panel|Review|Audit|Inspection|Survey|Study|Trial|Experiment|Prototype|Demo|Workshop|Seminar|Webinar|Conference|Summit|Expo|Fair|Show|Concert|Play|Opera|Ballet|Tournament|League|Cup|Marathon|Triathlon|Course|Curriculum|Syllabus|Lab|Studio|Clinic|Camp|Retreat|Expedition|Voyage|Ferry|Cruise|Drive|Ride|Walk|Hike|Trek|Climb|Swim|Dive|Ski|Surf|Venue|Hall|Arena|Stadium|Theatre|Cinema|Gallery|Library|Museum|School|College|Hospital|Pharmacy|Market|Mall|Shop|Store|Hotel|Resort|Hostel|Lodge|Cottage|Villa|Apartment|House|Flat|Room|Suite|Cabin|Tent)"
            # P51-EXTRACT-RAG: a roman-numeral or letter
            # entry number (Section I, Chapter IV,
            # Appendix A, Grade A) is the same labelled
            # entry; the punctuation after it is optional
            # for the roman/letter form, as published.
            r"\s+(?:\d+\s*[:.)-]|[IVXLCDM]+\s*[:.)-]?"
            r"|[A-Z]\s*[:.)-]?)\s+\S", re.IGNORECASE),
        re.compile(r"^\s*Q\d+\s*[.)]\s+\S"),
        re.compile(
            r"^\s*Version\s+\d+(?:\.\d+)*\s*[:.)-]\s+\S",
            re.IGNORECASE),
        re.compile(r"^\s*\d{2}/\d{2}/\d{4}\s+\S"),
        # P44-EXTRACT-RAG: a bank statement's other date
        # spellings (01-Jan-2026 / 01 Jan 2026); a two-digit
        # year still does not fold (century is a guess).
        re.compile(
            r"^\s*\d{1,2}-[A-Za-z]{3,9}-\d{4}\s+\S"),
        re.compile(
            r"^\s*\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4}\s+\S"),
        # P45-EXTRACT-RAG: a bank statement's remaining
        # date spellings (01.01.2026 / 2026/01/01 /
        # Jan 01 2026); a two-digit year still does not
        # fold (century is a guess).
        re.compile(
            r"^\s*\d{1,2}\.\d{1,2}\.\d{4}\s+\S"),
        re.compile(
            r"^\s*\d{4}/\d{1,2}/\d{1,2}\s+\S"),
        re.compile(
            r"^\s*[A-Za-z]{3,9}\s+\d{1,2},?\s+\d{4}\s+\S"),
        # P46-EXTRACT-RAG: a bank statement's remaining
        # date spellings (2026.01.01 / 01-01-2026 /
        # Thu 01 Jan 2026 / 1st January 2026); a
        # two-digit year still does not fold (century
        # is a guess). The entry boundary is the shape
        # only — no day/month order is interpreted.
        re.compile(
            r"^\s*\d{4}\.\d{1,2}\.\d{1,2}\s+\S"),
        re.compile(
            r"^\s*\d{1,2}-\d{1,2}-\d{4}\s+\S"),
        re.compile(
            r"^\s*(?:Mon|Tue|Tues|Wed|Thu|Thur|Thurs|Fri|Sat|Sun)"
            r"\s+\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4}\s+\S",
            re.IGNORECASE),
        re.compile(
            r"^\s*\d{1,2}(?:st|nd|rd|th)\s+[A-Za-z]{3,9}"
            r"\s+\d{4}\s+\S", re.IGNORECASE),
        # P49-DOCS-EXTRACT: a bank statement's remaining
        # date spellings (1/1/2026 single-digit, Jan 1st
        # 2026 / January 1st, 2026 month-first ordinal,
        # 2026 Jan 01 year-first, Thu, 01 Jan 2026 weekday
        # comma); a two-digit year still does not fold
        # (century is a guess) and no day/month order is
        # interpreted for the slash spelling.
        re.compile(r"^\s*\d{1,2}/\d{1,2}/\d{4}\s+\S"),
        re.compile(
            r"^\s*[A-Za-z]{3,9}\s+\d{1,2}(?:st|nd|rd|th),?"
            r"\s+\d{4}\s+\S", re.IGNORECASE),
        re.compile(
            r"^\s*\d{4}\s+[A-Za-z]{3,9}\s+\d{1,2}\s+\S"),
        re.compile(
            r"^\s*(?:Mon|Tue|Tues|Wed|Thu|Thur|Thurs|Fri|Sat|Sun),"
            r"\s+\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4}\s+\S",
            re.IGNORECASE),
        # P50-EXTRACT: marker/issue/reference/section/
        # decimal/appendix entry shapes (the P49
        # leftovers). A clean list only, like the
        # families above — every line must carry the
        # same entry shape, so prose mentioning a TODO
        # or a #123 in passing never splits by it.
        re.compile(
            r"^\s*(?:TODO|FIXME|XXX|HACK|NOTE)\s*:\s+\S"),
        re.compile(r"^\s*#\d+\s+\S"),
        re.compile(r"^\s*\[\d+\]\s+\S"),
        re.compile(r"^\s*\u00a7\s*\d+\s+\S"),
        re.compile(r"^\s*\d+\.\d+(?:\.\d+)*\s+\S"),
        re.compile(r"^\s*[A-Z]\d+\.\s+\S"),
        re.compile(r"^\s*\(\d+\)\s+\S"),
        # P51-EXTRACT-RAG: letter/roman entry shapes (the
        # P50 leftovers), bracketed/paren letters, a
        # number-colon/dash item, an abbreviated Fig./
        # Eq./No./Ref./Sec. entry and a time-range
        # session are the same entry shape. A clean list
        # only, like the families above - every line
        # must carry the same entry shape, so prose
        # mentioning a Fig. 1 or a time range in passing
        # never splits by it.
        re.compile(
            r"^\s*(?:[a-z]|[ivxlcdm]{2,}|[A-Z]"
            r"|[IVXLCDM]{2,})[.)]\s+\S"),
        re.compile(
            r"^\s*(?:\[(?:[a-zA-Z]|[ivxlcdm]{2,}"
            r"|[IVXLCDM]{2,})\]"
            r"|\((?:[a-zA-Z]|[ivxlcdm]{2,}"
            r"|[IVXLCDM]{2,})\))\s+\S"),
        re.compile(r"^\s*\d+\s*(?::|-)\s+\S"),
        re.compile(
            r"^\s*(?:Fig|Eq|No|Ref|Sec|Art|Para|Vol|Ch|Pt)"
            r"\.\s*\d+\s+\S"),
        re.compile(
            r"^\s*\d{1,2}:\d{2}(?::\d{2})?\s*[-\u2013-]"
            r"\s*\d{1,2}:\d{2}(?::\d{2})?\s+\S"),
    )
    entry_re = next(
        (family for family in families
         if lines and family.match(lines[0])), None)
    if entry_re is None:
        return None
    if entry_re is families[3]:
        # A speaker list needs at least two speakers; one
        # repeated label is prose with colons, not a
        # transcript.
        speakers = {match.group(1) for line in lines
                    if (match := entry_re.match(line))}
        if len(speakers) < 2:
            return None
    items: list[list[str]] = []
    for line in lines:
        if entry_re.match(line):
            items.append([line])
        elif line[:1] in (" ", "\t") and items:
            items[-1].append(line)  # wrapped entry line
        else:
            return None
    if len(items) < 2:
        return None
    if any(sum(len(line) + 1 for line in item) > target_chars
           for item in items):
        return None
    head = "\n\n".join(prefix)
    pieces: list[str] = []
    current: list[str] = []
    current_len = len(head) + 2 if head else 0
    for item in items:
        item_len = sum(len(line) + 1 for line in item)
        if current and current_len + item_len > target_chars:
            body = "\n".join(current)
            pieces.append(f"{head}\n\n{body}" if head else body)
            current, current_len = [], len(head) + 2 if head else 0
        current.extend(item)
        current_len += item_len
    if current:
        body = "\n".join(current)
        pieces.append(f"{head}\n\n{body}" if head else body)
    return pieces or None


def _split_headed_unit(unit: str, target_chars: int,
                       overlap_chars: int) -> list[str]:
    """Generic split that repeats a leading heading on every
    piece (P32-EXTRACT-RAG): a long headed section's
    continuation chunks kept the body but lost the topic the
    heading states, like a table chunk without its header."""
    lines = unit.splitlines()
    head = 0
    while head < len(lines) and head < 3 and re.match(
            r"#{1,6}\s+\S", lines[head]):
        head += 1
    if not head and len(lines) > 2 and lines[0].strip() \
            and re.fullmatch(r"=+|-+", lines[1].strip()) \
            and not lines[0].lstrip().startswith(
                ("-", "*", "+", "|", ">", "#")):
        # P38-EXTRACT-RAG: a setext heading (Title / =====)
        # is a heading; its continuation chunks lost the
        # topic the ATX shape kept.
        head = 2
    if not head or head >= len(lines):
        return _split_oversized(unit, target_chars, overlap_chars)
    heading = "\n".join(lines[:head])
    body = "\n".join(lines[head:]).strip()
    room = target_chars - len(heading) - 2
    if not body or room < target_chars // 2:
        return _split_oversized(unit, target_chars, overlap_chars)
    return [f"{heading}\n\n{piece}" for piece in
            _split_oversized(body, room, overlap_chars)]


def _accrue_units(  # noqa: PLR0912, PLR0915 — accrual + carry branches
        units: list[str], chunk_size: int, overlap: int,
        *, tail_carry: bool = False) -> list[str]:
    """Accrue units into ~chunk_size-token chunks with overlap carry."""
    target_chars = chunk_size * 4
    overlap_chars = overlap * 4
    chunks: list[str] = []
    current: list[str] = []
    current_len = 0
    # P36-EXTRACT-RAG: nested-heading parent context — a long
    # subsection's pieces repeated only their own heading, so
    # "### Windows" chunks never said Guide > Install. Track
    # the heading stack across units; oversized headed pieces
    # carry their parents above their own heading.
    heading_stack: list[tuple[int, str]] = []
    for unit in units:
        unit_headings = [
            (len(m.group(1)), m.group(0).strip())
            for m in re.finditer(
                r"(?m)^(#{1,6})\s+\S.*$", unit)]
        parents: list[str] = []
        if unit_headings:
            first_level = unit_headings[0][0]
            parents = [line for level, line in heading_stack
                       if level < first_level]
            for level, line in unit_headings:
                heading_stack = [
                    entry for entry in heading_stack
                    if entry[0] < level]
                heading_stack.append((level, line))
        if len(unit) > target_chars:
            # Oversized unit: flush, then boundary-split it whole —
            # never stuff it into one giant chunk, never drop its
            # tail (P21-EXTRACT; the paragraph path did both).
            # P35-EXTRACT-RAG: a tiny unit before it (a claim, an
            # intro) rides on the first piece instead of
            # chunking alone as bare evidence.
            tiny = ""
            if current:
                joined = "\n\n".join(current)
                if len(joined) <= max(80, target_chars // 4):
                    tiny = joined
                else:
                    chunks.append(joined)
                current, current_len = [], 0
            pieces = (_split_table_unit(unit, target_chars)
                      or _split_fence_unit(unit, target_chars)
                      or _split_math_unit(unit, target_chars)
                      or _split_definition_unit(unit, target_chars)
                      or _split_reference_unit(unit, target_chars)
                      or _split_list_unit(unit, target_chars)
                      or _split_headed_unit(unit, target_chars,
                                            overlap_chars))
            if parents and unit_headings:
                chain = "\n\n".join(parents)
                pieces = [
                    piece if piece.startswith(chain)
                    else f"{chain}\n\n{piece}"
                    for piece in pieces]
            if tiny and pieces:
                first = pieces[0]
                for parent in parents:
                    if parent in tiny:
                        first = first.replace(
                            parent + "\n\n", "", 1)
                pieces = [f"{tiny}\n\n{first}", *pieces[1:]]
            chunks.extend(pieces[:-1])
            if pieces:
                current, current_len = [pieces[-1]], len(pieces[-1])
            continue
        unit_len = len(unit) + 2
        if current_len + unit_len > target_chars and current:
            chunks.append("\n\n".join(current))
            carry: list[str] = []
            carry_len = 0
            for prev in reversed(current):
                if carry_len + len(prev) + 2 <= overlap_chars:
                    carry.insert(0, prev)
                    carry_len += len(prev) + 2
                else:
                    break
            if tail_carry and not carry and overlap_chars and current:
                # No whole unit fits the overlap: carry the tail of
                # the last unit (word-snapped) so the next chunk
                # still opens with its context instead of cold.
                tail = current[-1][-overlap_chars:]
                space_match = _WHITESPACE_RE.search(tail)
                space = space_match.start() if space_match else -1
                if 0 <= space < len(tail) - 1:
                    tail = tail[space + 1:]
                if tail.strip():
                    carry, carry_len = [tail.strip()], len(tail.strip())
            current, current_len = carry, carry_len
        if unit:
            current.append(unit)
            current_len += unit_len
    if current:
        chunks.append("\n\n".join(current))
    return [c for c in chunks if c.strip()]


def chunk_text(
    text: str,
    chunk_size: int = CHUNK_SIZE,
    overlap: int = CHUNK_OVERLAP,
    mode: str = "paragraph",
    separator: str = "",
) -> list[str]:
    """
    Split *text* into overlapping chunks of approximately *chunk_size* tokens.

    Parameters
    ----------
    text:
        Plain-text content to split.
    chunk_size:
        Target chunk size in tokens (approximate — uses 4 chars/token).
    overlap:
        Overlap between consecutive chunks, in tokens.

    Returns
    -------
    list[str]
        Non-empty chunk strings in order.  Returns ``[text]`` when the input
        is shorter than one chunk; returns ``[]`` for empty/whitespace input.
    """
    if chunk_size <= 0:
        raise ValueError("chunk_size must be greater than zero")
    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("overlap must be between zero and chunk_size - 1")

    # P24-EXTRACT-RAG: old-Mac CR-only and Unicode line/paragraph
    # separators are paragraph breaks too; without this a CR-only
    # file chunked as one blob with \r glued inside every chunk.
    text = (text.replace("\r\n", "\n").replace("\r", "\n")
            .replace("\u2028", "\n").replace("\u2029", "\n\n")
            # P30-EXTRACT-RAG: form feed is a PDF page break,
            # vertical tab / NEL are line breaks — glued inside
            # chunks they polluted search and citations.
            .replace("\f", "\n\n").replace("\v", "\n")
            .replace("\u0085", "\n"))
    text = text.strip()
    if not text:
        return []
    # P8-MEM-1 chunk modes; paragraph (default) keeps the exact
    # historical path below.
    if mode in CHUNK_MODES and mode != "paragraph":
        units = _chunk_units(text, mode, separator)
        if units:
            return _accrue_units(units, chunk_size, overlap,
                                 tail_carry=(mode == "sentence"))

    # Split on paragraph boundaries first (double newline), then
    # accrue with the same machinery as the other modes.
    # P21-EXTRACT: this path used to hard-split a lone oversized
    # paragraph keeping only its first window + overlap slice
    # (everything after ~2,000 chars of a long paragraph never
    # reached the index), and stuffed an oversized paragraph whole
    # into one giant chunk when a small paragraph preceded it.
    raw_paras = re.split(r"\n\s*\n", text)
    paragraphs = [p.strip() for p in raw_paras if p.strip()]
    # P31-EXTRACT-RAG: a heading alone is not a chunk — it
    # accrues with the paragraph it heads, so retrieval never
    # returns a bare title as evidence and the body chunk keeps
    # its stated topic.
    merged: list[str] = []
    caption_re = re.compile(
        r"(?i)^(table|figure|fig\.?|chart|image|photo)\s*"
        r"\d*\s*[:.\-–—]\s*\S")
    for para in paragraphs:
        if merged and all(
                re.match(r"#{1,6}\s+\S", line)
                for line in merged[-1].splitlines()):
            merged[-1] = merged[-1] + "\n\n" + para
        elif merged and caption_re.match(merged[-1]) and \
                "\n" not in merged[-1] and (
                    para.lstrip().startswith(("|", "!["))):
            # P34-EXTRACT-RAG: a table/figure caption alone is
            # not a chunk either — it accrues with the table
            # or image it captions (the table splitter keeps
            # it as the prefix of the first piece).
            merged[-1] = merged[-1] + "\n\n" + para
        elif merged and merged[-1].lstrip().startswith("![") \
                and caption_re.match(para) and "\n" not in para:
            merged[-1] = merged[-1] + "\n\n" + para
        elif merged and "\n" not in merged[-1] \
                and merged[-1].rstrip().endswith(":") \
                and len(merged[-1]) <= 120 \
                and re.match(r"\s*(?:[-*+]|\d+[.)])\s+\S", para):
            # P35-EXTRACT-RAG: a list intro ending in a colon
            # accrues with its list (the caption defect, one
            # shape over).
            merged[-1] = merged[-1] + "\n\n" + para
        else:
            merged.append(para)
    paragraphs = merged
    if not paragraphs:
        return []
    return _accrue_units(paragraphs, chunk_size, overlap, tail_carry=True)


# ---------------------------------------------------------------------------
# Indexing
# ---------------------------------------------------------------------------

def index_document(file_id: str, text: str, filename: str,
                   chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP,
                   mode: str = "paragraph", separator: str = "") -> int:
    """
    Chunk, embed, and store *text* in the vector index.

    Parameters
    ----------
    file_id:
        Primary key of the ``UploadedFile`` row (used as id-prefix for chunks
        and as a filter key at retrieval time).
    text:
        Full extracted text (already extracted by ``document.extract_text``).
    filename:
        Original filename (stored in metadata for display).

    Returns
    -------
    int
        Number of chunks indexed, or ``-1`` on failure (caller should fall
        back to full-text stuffing).
    """
    try:
        if not isinstance(text, str):
            text = ""
        filename = filename if isinstance(filename, str) else ""
        chunks = chunk_text(text, chunk_size=chunk_size, overlap=overlap,
                            mode=mode, separator=separator)
        if not chunks:
            # P32-EXTRACT-RAG: reindexing a file whose text is
            # now empty must remove its stale chunks — returning
            # 0 with the old chunks still searchable presented
            # deleted content as current evidence. A failed
            # cleanup reports -1; retrying is idempotent.
            _bump_chunk_counts_generation()
            _get_collection().delete(where={"file_id": file_id})
            return 0

        collection = _get_collection()
        ids = [f"{file_id}_{i}" for i in range(len(chunks))]
        # P3-25 (#88 RAG-Anything, ADAPT): belongs_to hierarchy at
        # ingest. Each text chunk is tagged with its section and its
        # document -> section chain, and table / equation / image
        # elements are indexed as first-class element chunks alongside
        # the text (same add, same file_id filter). Plain-text docs
        # produce zero element chunks, so existing counts are unchanged.
        from backend.multimodal_rag import (  # noqa: PLC0415 — lazy: multimodal_rag imports rag helpers
            assign_chunk_sections,
            element_chunks_for,
            parse_document_structure,
        )

        structure = parse_document_structure(text, file_id, filename)
        sections = assign_chunk_sections(text, chunks, structure)
        metadatas: list[dict[str, Any]] = []
        _search_from = 0
        for i in range(len(chunks)):
            sec = sections[i]
            # P8-MEM-1 citation depth: char offsets of this chunk in
            # the source text (sequential find; -1 when the chunk is
            # a re-joined accrual that does not appear verbatim —
            # honest, never a guessed offset).
            # P27-EXTRACT-RAG: a 120-char prefix match is not proof
            # the chunk sits there — an accrual joining paragraphs
            # with "\n\n" where the source had "\n\n\n\n" matched
            # at the first paragraph and claimed a span ending
            # before the chunk's real tail. Claim offsets only
            # when the whole chunk is verbatim at that offset.
            _at = text.find(chunks[i], _search_from)
            if _at < 0:
                _at = text.find(chunks[i])
            _char_start = _at
            _char_end = _at + len(chunks[i]) if _at >= 0 else -1
            if _at >= 0:
                _search_from = _at + 1
            chain = [
                {"id": f"doc:{file_id}", "kind": "document",
                 "label": filename},
                {"id": sec["section_id"], "kind": "section",
                 "label": sec["section_title"]},
            ]
            metadatas.append({
                "file_id": file_id, "filename": filename, "chunk_index": i,
                "element_kind": "text",
                "section_id": sec["section_id"],
                "section_title": sec["section_title"],
                "belongs_to": json.dumps(chain),
                "char_start": _char_start,
                "char_end": _char_end,
                "chunk_mode": mode if mode in CHUNK_MODES else "paragraph",
                "chunker_version": CHUNKER_VERSION,
            })
        element_chunks = element_chunks_for(file_id, text, filename)
        all_ids = ids + [e["id"] for e in element_chunks]
        all_docs = chunks + [e["text"] for e in element_chunks]
        all_metas = metadatas + [
            {**e["metadata"], "chunker_version": CHUNKER_VERSION}
            for e in element_chunks]

        # P22-RAG-EXTRACT safe swap: the old order deleted every old
        # chunk first, then added the new ones — any embedding/store
        # failure in between left the file with NO chunks (search
        # silently lost the document until a successful reindex).
        # Now: read the existing ids first (a failure here aborts
        # before anything mutates), upsert the new chunks over the
        # same ids, and only then delete ids the new chunking no
        # longer produces. A failed upsert keeps the old chunks; a
        # failed stale-cleanup is reported (-1) with the new chunks
        # already in place, and retrying is idempotent.
        existing_ids: list[str] = []
        offset = 0
        while True:
            batch = collection.get(
                where={"file_id": file_id}, include=["metadatas"],
                limit=1000, offset=offset) or {}
            batch_ids = batch.get("ids") or []
            existing_ids.extend(batch_ids)
            if len(batch_ids) < 1000:
                break
            offset += len(batch_ids)
        _bump_chunk_counts_generation()  # P17-PERF: before mutating
        # OPT-4 (D-OPT4-1): precomputed embeddings — the collection's
        # default EF would rebuild the ONNX session per add. Falls
        # back to a plain upsert (collection's own EF embeds) when
        # the tuned embedding fails.
        from backend.embeddings import upsert_embedded  # noqa: PLC0415 — lazy (OPT-3): embeddings imports chromadb

        upsert_embedded(
            collection,
            ids=all_ids,
            documents=all_docs,
            metadatas=all_metas,
        )
        stale_ids = [cid for cid in existing_ids if cid not in set(all_ids)]
        for start in range(0, len(stale_ids), 1000):
            collection.delete(ids=stale_ids[start:start + 1000])

        logger.info(
            "Indexed %d chunks for file %s (%s)", len(all_ids), file_id, filename
        )
        return len(all_ids)
    except Exception:
        logger.exception("index_document(%s) failed", file_id)
        return -1


# ---------------------------------------------------------------------------
# Retrieval
# ---------------------------------------------------------------------------

def retrieve_relevant_chunks(
    query: str,
    file_ids: list[str],
    top_k: int = TOP_K,
) -> list[dict[str, Any]]:
    """
    Retrieve the top-*top_k* most relevant chunks for *query*.

    Parameters
    ----------
    query:
        The user's latest message text (embedded at query time).
    file_ids:
        The ``UploadedFile`` primary keys to search within.
    top_k:
        Maximum number of chunks to return.

    Returns
    -------
    list[dict]
        Each dict has keys ``text``, ``filename``, and ``score`` (chromadb
        L2 distance; lower is more similar).  Empty list on any error or
        when no data is available.
    """
    if not query or not file_ids or top_k <= 0:
        return []

    try:
        from backend.embeddings import query_embedded  # noqa: PLC0415 — lazy (OPT-3): embeddings imports chromadb

        collection = _get_collection()
        results = query_embedded(
            collection, query,
            n_results=min(top_k, 50),  # cap to avoid excessive I/O
            where={"file_id": {"$in": file_ids}},
            include=["documents", "metadatas", "distances"],
        )

        chunks: list[dict[str, Any]] = []
        docs = (results or {}).get("documents", [[]])[0]
        metas = (results or {}).get("metadatas", [[]])[0]
        dists = (results or {}).get("distances", [[]])[0]

        for i, doc in enumerate(docs):
            if not isinstance(doc, str) or not doc:
                continue
            meta = metas[i] if i < len(metas) else {}
            if not isinstance(meta, dict):
                meta = {}  # P32: corrupt metadata, not a crash
            score = dists[i] if i < len(dists) else None
            chunks.append({
                "text": doc,
                "filename": meta.get("filename", ""),
                "score": score,
                # Provenance (Phase 2): chat provenance previously fell
                # back to the filename because these keys were absent.
                "file_id": meta.get("file_id", ""),
                "chunk_index": meta.get("chunk_index"),
            })

        logger.debug(
            "Retrieved %d chunks for query (top_k=%d)", len(chunks), top_k
        )
        return chunks
    except Exception:
        logger.exception(
            "retrieve_relevant_chunks failed (query=%r, file_ids=%r)",
            query, file_ids,
        )
        return []


# ---------------------------------------------------------------------------
# Hybrid retrieval (Phase 2)
# ---------------------------------------------------------------------------

def _candidate_id(meta: dict[str, Any], i: int) -> str:
    """Stable fusion key for a chunk. Element chunks carry no
    ``chunk_index`` (P3-25) — keying them ``{file_id}_None`` would
    collapse every element of one file into a single fused entry —
    so element chunks key on their ``element_id`` instead."""
    if meta.get("element_id"):
        return f"{meta.get('file_id', '')}_{meta.get('element_id')}"
    return f"{meta.get('file_id', '')}_{meta.get('chunk_index', i)}"


def retrieve_hybrid_chunks(  # noqa: PLR0912 — vector + keyword + corrupt-shape branches
    query: str,
    file_ids: list[str],
    top_k: int = TOP_K,
) -> list[dict[str, Any]]:
    """Hybrid retrieval: vector ranking fused with BM25 keyword ranking.

    Fetches up to ``top_k * 3`` vector candidates, then the keyword
    pool for the given files — full chunk texts only for the
    term-matching shortlist (D-STAB4-5: ``where_document`` prefilter
    over the query terms, 500 hard cap as the degenerate-case bound;
    a stopwords-only query skips the keyword fetch, and a prefilter
    that matches nothing falls back to the unfiltered pool) — from
    the same collection, fuses them with RRF and reranks deterministically
    (see ``backend.hybrid_retrieval``). On any keyword-side failure it
    degrades to the vector ranking rather than failing the request;
    on vector failure it returns ``[]`` like the vector-only path.
    Each result carries a ``citation`` (file_id, filename,
    chunk_index, excerpt, source) plus ``vector_score`` /
    ``keyword_score`` / ``score`` (fused blend, higher = better).
    """
    if not query or not file_ids or top_k <= 0:
        return []
    try:
        from backend.embeddings import query_embedded  # noqa: PLC0415 — lazy (OPT-3): embeddings imports chromadb

        from .hybrid_retrieval import hybrid_rank, keyword_where_document

        collection = _get_collection()
        results = query_embedded(
            collection, query,
            n_results=min(top_k * 3, 50),
            where={"file_id": {"$in": file_ids}},
            include=["documents", "metadatas", "distances"],
        )
        docs = (results or {}).get("documents", [[]])[0]
        metas = (results or {}).get("metadatas", [[]])[0]
        dists = (results or {}).get("distances", [[]])[0]
        vector_candidates: list[dict[str, Any]] = []
        for i, doc in enumerate(docs):
            if not isinstance(doc, str) or not doc:
                continue
            meta = metas[i] if i < len(metas) else {}
            if not isinstance(meta, dict):
                meta = {}
            vector_candidates.append({
                "id": _candidate_id(meta, i),
                "text": doc,
                "filename": meta.get("filename", ""),
                "file_id": meta.get("file_id", ""),
                "chunk_index": meta.get("chunk_index"),
                "vector_score": dists[i] if i < len(dists) else None,
                # P3-25 (#88 RAG-Anything): multimodal metadata rides
                # through so the multimodal wrapper can enrich results
                # (chain, section, interpretation). Absent on legacy
                # chunks — the wrapper flags those context-incomplete.
                "element_kind": meta.get("element_kind", "text"),
                "element_id": meta.get("element_id"),
                "section_id": meta.get("section_id"),
                "section_title": meta.get("section_title"),
                "belongs_to": meta.get("belongs_to"),
                "interpretation": meta.get("interpretation"),
                "caption": meta.get("caption"),
                "char_start": meta.get("char_start", -1),
                "char_end": meta.get("char_end", -1),
            })
        if not vector_candidates:
            return []
        # Keyword side (D-STAB4-5): same treatment as the memory path
        # (D-STAB4-3) — full chunk texts only for the term-matching
        # shortlist, via keyword_where_document; a stopwords-only
        # query skips the fetch; when the prefilter matches nothing,
        # fall back to the unfiltered pool for the given files (same
        # result when the terms are genuinely absent, rescues
        # mixed-case-only occurrences). The 500 cap stays as the
        # degenerate-case bound.
        keyword_candidates: list[dict[str, Any]] = []
        try:
            clause = keyword_where_document(query)
            pool: dict[str, Any] = {}
            if clause is not None:
                try:
                    pool = collection.get(
                        where={"file_id": {"$in": file_ids}},
                        where_document=clause,
                        limit=KEYWORD_POOL_LIMIT,
                        include=["documents", "metadatas"],
                    ) or {}
                except Exception:
                    # Prefilter failed: fall back to the unfiltered pool.
                    pool = collection.get(
                        where={"file_id": {"$in": file_ids}},
                        limit=KEYWORD_POOL_LIMIT,
                        include=["documents", "metadatas"],
                    ) or {}
                if not (pool.get("ids") or []):
                    pool = collection.get(
                        where={"file_id": {"$in": file_ids}},
                        limit=KEYWORD_POOL_LIMIT,
                        include=["documents", "metadatas"],
                    ) or {}
            pool_docs = pool.get("documents", []) or []
            pool_metas = pool.get("metadatas", []) or []
            for i, doc in enumerate(pool_docs):
                if not isinstance(doc, str) or not doc:
                    continue
                meta = pool_metas[i] if i < len(pool_metas) else {}
                if not isinstance(meta, dict):
                    meta = {}
                keyword_candidates.append({
                    "id": _candidate_id(meta, i),
                    "text": doc,
                    "filename": meta.get("filename", ""),
                    "file_id": meta.get("file_id", ""),
                    "chunk_index": meta.get("chunk_index"),
                    # P3-25: same multimodal passthrough as the vector side.
                    "element_kind": meta.get("element_kind", "text"),
                    "element_id": meta.get("element_id"),
                    "section_id": meta.get("section_id"),
                    "section_title": meta.get("section_title"),
                    "belongs_to": meta.get("belongs_to"),
                    "interpretation": meta.get("interpretation"),
                    "caption": meta.get("caption"),
                })
        except Exception:
            logger.exception("hybrid keyword pool fetch failed; vector-only")
            keyword_candidates = []
        return hybrid_rank(query, vector_candidates, keyword_candidates, top_k=top_k)
    except Exception:
        logger.exception(
            "retrieve_hybrid_chunks failed (query=%r, file_ids=%r)",
            query, file_ids,
        )
        return []


# ---------------------------------------------------------------------------
# Cleanup
# ---------------------------------------------------------------------------

def chunk_index_summary() -> dict[str, Any] | None:
    """Chunk counts per file plus which files carry outdated chunks.

    ``{"counts": {file_id: n}, "outdated": {file_id, ...}}`` — a file
    is outdated when any of its chunks was made by an older chunker
    (``chunker_version`` missing or below :data:`CHUNKER_VERSION`),
    which is exactly the set a refresh-only reindex should touch.
    Metadata-only, paginated ``collection.get``. Returns ``None``
    when the store is unreachable (the caller must fail loudly, not
    report "0 indexed").

    P17-PERF: repeat calls serve the generation+count-guarded cache
    above instead of re-scanning; a fresh process always scans.
    """
    global _chunk_counts_cache  # noqa: PLW0603 — module singleton, _collection precedent
    try:
        collection = _get_collection()
        cache_on = os.environ.get("SANGAM_KB_COUNTS_CACHE") != "0"
        if cache_on and _chunk_counts_cache is not None:
            generation, total, cached, cached_outdated = _chunk_counts_cache
            if generation == _chunk_counts_generation \
                    and collection.count() == total:
                return {"counts": dict(cached),
                        "outdated": set(cached_outdated)}
        counts: dict[str, int] = {}
        outdated: set[str] = set()
        offset = 0
        page = 1000
        while True:
            batch = collection.get(include=["metadatas"], limit=page, offset=offset) or {}
            metas = batch.get("metadatas", []) or []
            if not metas:
                break
            for meta in metas:
                fid = (meta or {}).get("file_id")
                if fid:
                    counts[fid] = counts.get(fid, 0) + 1
                    version = (meta or {}).get("chunker_version")
                    if not isinstance(version, int) \
                            or version < CHUNKER_VERSION:
                        outdated.add(fid)
            if len(metas) < page:
                break
            offset += len(metas)
        if cache_on:
            _chunk_counts_cache = (
                _chunk_counts_generation, collection.count(),
                dict(counts), frozenset(outdated))
        return {"counts": counts, "outdated": outdated}
    except Exception:
        logger.exception("chunk_index_summary failed")
        return None


def list_chunk_file_ids() -> dict[str, int] | None:
    """Map every ``file_id`` present in the vector index to its chunk
    count (the orphan-chunk sweep's view; see
    :func:`chunk_index_summary`). ``None`` when unreachable."""
    summary = chunk_index_summary()
    return None if summary is None else summary["counts"]


def delete_document_chunks(file_id: str) -> bool:
    """Remove all chunks belonging to *file_id* from the vector index."""
    _bump_chunk_counts_generation()  # P17-PERF: before mutating
    try:
        _get_collection().delete(where={"file_id": file_id})
        logger.info("Deleted chunks for file %s", file_id)
        return True
    except Exception:
        logger.exception("delete_document_chunks(%s) failed", file_id)
        return False


def reset_vector_index() -> None:
    """Drop and recreate the collection (useful in tests)."""
    global _collection
    _reset_chunk_counts_cache_for_testing()  # P17-PERF
    # OPT-3: lazy import via _lazy (see the module header note).
    chromadb = _lazy("chromadb")

    try:
        client = _get_client()
        client.delete_collection("document_chunks")
    except ValueError:
        pass  # collection didn't exist (older chromadb versions)
    except chromadb.errors.NotFoundError:
        pass  # collection didn't exist (chromadb 1.5.x+)
    _collection = None


def close_client() -> None:
    """Close the chromadb client and clear singletons.

    Primarily used in test teardown so that the temporary SQLite file can
    be cleaned up on Windows (which locks open database files).
    """
    global _client, _collection
    _client = None
    _collection = None
    _reset_chunk_counts_cache_for_testing()  # P17-PERF
    # chromadb caches its underlying System per (path, settings) for the
    # lifetime of the process.  Leaving that entry alive keeps an open
    # SQLite handle: on Windows the tmpdir cleanup then silently fails
    # (ignore_cleanup_errors), but on Linux the delete succeeds and any
    # later client reusing the same path inherits the dead handle and
    # fails with "attempt to write a readonly database".  Evict the cache
    # so the next PersistentClient() rebuilds cleanly.
    try:
        from chromadb.api.shared_system_client import SharedSystemClient
        SharedSystemClient.clear_system_cache()
    except Exception:
        logger.debug("could not clear chromadb system cache", exc_info=True)


# ---------------------------------------------------------------------------
# Corrective retrieval + typed refusal (Phase F P3-75, #37 A1/A2)
# ---------------------------------------------------------------------------

def grade_chunks(query: str, chunks: list[dict[str, Any]],
                 threshold: float = 0.35) -> tuple[str, float]:
    """Same rule as the knowledge route's grader (knowledge_routes
    grade_results: score threshold + query-term coverage floor),
    implemented here over hybrid_retrieval to avoid a route import."""
    from .hybrid_retrieval import GRADE_MIN_COVERAGE, query_term_coverage

    # P32: a corrupt score ("high", NaN) grades weak, never
    # crashes the grader or poisons the comparison.
    def _score(chunk) -> float:
        value = chunk.get("score") if isinstance(chunk, dict) else None
        return float(value) if isinstance(value, (int, float)) \
            and not isinstance(value, bool) \
            and math.isfinite(value) else 0.0

    chunks = [c for c in chunks if isinstance(c, dict)]
    if not chunks:
        return "weak", 0.0
    top_chunk = max(chunks, key=_score)
    top = _score(top_chunk)
    if top < threshold:
        return "weak", top
    citation = top_chunk.get("citation")
    text = top_chunk.get("text") if isinstance(
        top_chunk.get("text"), str) else ""
    if not text and isinstance(citation, dict):
        text = citation.get("excerpt") or ""
    if query_term_coverage(query, text) <= GRADE_MIN_COVERAGE:
        return "weak", top
    return "strong", top


def retrieve_corrective_chunks(
        query: str, file_ids: list[str], top_k: int = TOP_K,
        explicit_file_ids: Any = None) -> dict[str, Any]:
    """Hybrid retrieval that grades itself and retries once with a
    rewritten (content-terms) query when weak. Returns
    {chunks, grade, top_score, retried, answered, explicit}. `answered`
    is the typed-refusal gate: False when evidence is still weak after
    the retry — the caller must refuse/insufficient-evidence rather
    than ground an answer in weak chunks. Falls back to vector-only
    chunks (graded by coverage) if hybrid retrieval returns nothing.

    P4-G5: `explicit_file_ids` are files the user attached or picked
    for this question — explicit selection is intent, so their chunks
    are never withheld by the grade (a generic "what do the documents
    say?" over a picked file grades weak on term coverage yet must
    still ground the answer). The grade itself is reported honestly
    and still drives the rewrite retry; when the grade is weak only
    the explicit chunks are returned and ambient chunks (sources the
    system chose) stay withheld behind the refusal. With no explicit
    ids the behaviour is exactly the pre-P4-G5 ambient gate."""
    from .hybrid_retrieval import content_terms

    explicit = {str(fid) for fid in (explicit_file_ids or []) if fid}

    def is_explicit(chunk: dict[str, Any]) -> bool:
        return str(chunk.get("file_id") or "") in explicit

    def rewrite_query(q: str) -> str:
        # P25-EXTRACT-RAG: unexpanded terms, not n-gram soup.
        terms = content_terms(q)
        return " ".join(terms) if terms else q

    def settle(chunks: list[dict[str, Any]], grade: str, top: float,
               retried: bool) -> dict[str, Any]:
        if grade == "strong":
            return {"chunks": chunks, "grade": grade, "top_score": top,
                    "retried": retried, "answered": True,
                    "explicit": any(is_explicit(c) for c in chunks)}
        picked = [c for c in chunks if is_explicit(c)]
        if picked:
            # Weak grade, but the user picked these files: ground on
            # them; ambient chunks in the same pool stay withheld.
            return {"chunks": picked, "grade": grade, "top_score": top,
                    "retried": retried, "answered": True,
                    "explicit": True}
        return {"chunks": chunks, "grade": grade, "top_score": top,
                "retried": retried, "answered": False,
                "explicit": False}

    chunks = retrieve_hybrid_chunks(query, file_ids, top_k=top_k)
    retried = False
    if chunks:
        grade, top = grade_chunks(query, chunks)
        if grade == "weak":
            rewritten = rewrite_query(query)
            if rewritten and rewritten != query:
                retry = retrieve_hybrid_chunks(rewritten, file_ids,
                                               top_k=top_k)
                retried = True
                if retry:
                    retry_grade, retry_top = grade_chunks(query, retry)
                    # A still-weak retry must not trade the user's
                    # picked chunks for ambient ones with a higher
                    # score: only adopt it when it grades strong, or
                    # when it keeps the explicit chunks (or there
                    # were none to keep).
                    keeps_picked = (
                        any(is_explicit(c) for c in retry)
                        or not any(is_explicit(c) for c in chunks))
                    if retry_grade == "strong" or (
                            retry_top > top and keeps_picked):
                        chunks, grade, top = retry, retry_grade, retry_top
        return settle(chunks, grade, top, retried)
    # Hybrid empty (index/keyword failure): vector-only fallback, still
    # graded — coverage floor decides answered, score is distance-based
    # so it is not compared against the hybrid threshold.
    vector = retrieve_relevant_chunks(query, file_ids, top_k=top_k)
    if not vector:
        return {"chunks": [], "grade": "weak", "top_score": 0.0,
                "retried": False, "answered": False, "explicit": False}
    from .hybrid_retrieval import GRADE_MIN_COVERAGE, query_term_coverage

    best = max(query_term_coverage(query, c.get("text") or "")
               for c in vector)
    strong = best > GRADE_MIN_COVERAGE
    return settle(vector, "strong" if strong else "weak",
                  round(best, 3), False)


def _normalize_quote(text: str) -> str:  # noqa: PLR0912, PLR0915 — one fold per presentation family
    """Quote/evidence folding for citation matching: smart
    quotes, dash styles, whitespace (incl. NBSP), case and
    line-break hyphenation are presentation, not wording
    (P31-EXTRACT-RAG). P32-EXTRACT-RAG: accents, punctuation,
    contraction expansion (don't/do not), hyphen-vs-space
    compounds and %/percent are presentation too. Words
    themselves must still match, in order — a decimal point
    between digits stays (3.14 is not 314)."""
    import unicodedata  # noqa: PLC0415

    from .hybrid_retrieval import (  # noqa: PLC0415
        _AMOUNT_DIGIT_RE,
        _AMOUNT_PHRASE_RE,
        _AMOUNT_SCALES,
        _CARDINALS,
        _DURATION_RE,
        _FREQUENCY_RE,
        _GLUED_UNIT_RE,
        _HALF_AMOUNT_RE,
        _K_AMOUNT_RE,
        _LANDLINE_RE,
        _MILITARY_TIME_RE,
        _NIGHT_TIME_RE,
        _ORDINALS,
        _PERIOD_RES,
        _PHONE_RE,
        _SPOKEN_TIME_RE,
        _SPOKEN_YEAR_RE,
        _TIME_RE,
        _fold_token,
        _parse_amount_phrase,
        _phrase_canonicals,
    )

    # P34-EXTRACT-RAG: fraction glyphs are the spelled
    # fraction (½/half); NFKC alone turns ½ into 1⁄2, which
    # matched neither.
    folded = (text or "").translate(str.maketrans({
        "½": " half ", "¼": " quarter ",
        "¾": " three quarters ", "⅓": " one third ",
        "⅔": " two thirds ", "⅛": " one eighth ",
    }))
    folded = unicodedata.normalize("NFKC", folded)
    folded = re.sub(r"([^\W_])[-­][ \t]*\n[ \t]*(?=[^\W_])",
                    r"\1", folded)
    folded = folded.translate(str.maketrans({
        "“": '"', "”": '"', "„": '"', "«": '"', "»": '"',
        "‘": "'", "’": "'", "‚": "'",
        "—": "-", "–": "-", "‐": "-", "‑": "-", "−": "-",
        "…": "...", "­": "",
    })).casefold()
    # P39-EXTRACT-RAG: a citation/footnote marker ([1],
    # [^1]) is presentation pointing at evidence, not
    # quoted words; a quote carrying one was refused
    # against the same words without it.
    folded = re.sub(r"\[\^?\d+(?:\s*,\s*\d+)*\]", " ", folded)
    folded = re.sub(r"(?<=\d)\s*%", " percent", folded)
    folded = re.sub(r"\bper\s+cent\b", "percent", folded)
    # P33-EXTRACT-RAG: currency symbols/abbreviations, grouped
    # digits, month names, number words, amount phrases and
    # clock times are presentation too (₹500/Rs 500/500 rupees,
    # 1,00,000/100000, December/Dec, fifty percent/50%,
    # five lakh/500000, 3 pm/15:00). A different currency or
    # amount still mismatches — dollars is not rupees.
    folded = folded.replace("₹", " rupees ").replace(
        "€", " euros ").replace("£", " pounds ")
    folded = re.sub(r"\$(?=\d)|(?<=\d)\$", " dollars ", folded)
    folded = re.sub(r"\brs\.?(?=\s*\d)", "rupees", folded)
    folded = re.sub(r"\brupees?\b", "rupees", folded)
    # P34-EXTRACT-RAG: k-amounts fold before the currency
    # reorder below (5k rupees -> rupees 5000, like 5000
    # rupees); folding after it left the word order apart.
    folded = _K_AMOUNT_RE.sub(
        lambda m: str(int(float(m.group(1)) * 1_000))
        if float(m.group(1)) * 1_000
        == int(float(m.group(1)) * 1_000) else m.group(0),
        folded)
    # P36-EXTRACT-RAG: spoken half-amounts fold before the
    # currency reorder, like k-amounts above.
    folded = _HALF_AMOUNT_RE.sub(
        lambda m: next(
            (c for c, _s in _phrase_canonicals(m.group(0))
             if c.isdigit()), m.group(0)), folded)
    folded = re.sub(
        r"(\d+(?:\.\d+)?)\s+(rupees|euros|pounds|dollars)\b",
        r"\2 \1", folded)
    while re.search(r"(?<=\d),(?=\d)", folded):
        folded = re.sub(r"(?<=\d),(?=\d)", "", folded)
    folded = re.sub(r"(?<!\d)\.(\d)", r"0.\1", folded)
    def _amount_sub(match):
        words = re.split(r"[ -]+", match.group(0).casefold())
        value = _parse_amount_phrase(words)
        return str(value) if value is not None else match.group(0)

    folded = _AMOUNT_PHRASE_RE.sub(_amount_sub, folded)
    folded = _AMOUNT_DIGIT_RE.sub(
        lambda m: str(int(float(m.group(1)) * _AMOUNT_SCALES[
            m.group(2).casefold().rstrip("s")]))
        if float(m.group(1)) * _AMOUNT_SCALES[
            m.group(2).casefold().rstrip("s")] == int(
                float(m.group(1)) * _AMOUNT_SCALES[
                    m.group(2).casefold().rstrip("s")])
        else m.group(0), folded)
    def _time_sub(match):
        canonicals = [canonical for canonical, _s
                      in _phrase_canonicals(match.group(0))
                      if canonical.startswith("time")]
        return canonicals[0] if canonicals else match.group(0)

    folded = _TIME_RE.sub(_time_sub, folded)
    # P34-EXTRACT-RAG: spoken times with a stated meridiem
    # (half past three pm/15:30 — a spoken time without one
    # does not prove a half-day, so it stays words), and
    # date spellings (16/12/2026, 16 Dec 2026, December 16
    # 2026, 2026-12-16 are one date; slash dates read
    # day-first, the Indian format, unless only month-first
    # names a real date).
    def _spoken_sub(match):
        # P35-EXTRACT-RAG: noon/midnight state the half-day
        # themselves, like a meridiem.
        if not match.group(4) and match.group(3).casefold() \
                not in ("noon", "midnight"):
            return match.group(0)
        canonicals = [canonical for canonical, _s
                      in _phrase_canonicals(match.group(0))
                      if canonical.startswith("time")]
        return canonicals[0] if canonicals else match.group(0)

    folded = _SPOKEN_TIME_RE.sub(_spoken_sub, folded)
    # P35-EXTRACT-RAG: spoken years, STD landlines, frequency
    # phrases and night times fold as presentation; a
    # different year/number/count still proves nothing.
    def _canonical_sub(match, prefix=""):
        canonicals = [canonical for canonical, _s
                      in _phrase_canonicals(match.group(0))
                      if canonical.startswith(prefix)]
        return canonicals[0] if canonicals else match.group(0)

    folded = _SPOKEN_YEAR_RE.sub(_canonical_sub, folded)
    folded = _LANDLINE_RE.sub(
        lambda m: min(
            (c for c, _s in _phrase_canonicals(m.group(0))
             if c.isdigit()), key=len, default=m.group(0)),
        folded)
    folded = _NIGHT_TIME_RE.sub(
        lambda m: _canonical_sub(m, "time"), folded)

    def _frequency_sub(match):
        canonicals = [c for c, _s
                      in _phrase_canonicals(match.group(0))
                      if c.startswith("freq")]
        # Unit + bare count both ride, so "thrice" (bare)
        # matches "three times daily" while a stated unit
        # must still agree.
        return " ".join(canonicals) if canonicals \
            else match.group(0)

    folded = _FREQUENCY_RE.sub(_frequency_sub, folded)
    # P37-EXTRACT-RAG: period phrases fold to their canonical
    # (every day is daily, hourly is per hour); a different
    # period still proves nothing.
    for canonical, pattern in _PERIOD_RES:
        folded = pattern.sub(canonical, folded)
    # P36-EXTRACT-RAG: durations, military times, spoken
    # half-amounts, glued trunk-0 mobiles, glued units and
    # form shortenings fold as presentation — still
    # normalized, never claimed exact; a different
    # duration/number still proves nothing.
    folded = _MILITARY_TIME_RE.sub(
        lambda m: _canonical_sub(m, "time"), folded)
    folded = _DURATION_RE.sub(
        lambda m: _canonical_sub(m, "dur"), folded)
    folded = _PHONE_RE.sub(
        lambda m: min(
            (c for c, _s in _phrase_canonicals(m.group(0))
             if c.isdigit() and len(c) == 10),
            key=len, default=m.group(0)), folded)
    folded = _GLUED_UNIT_RE.sub(r"\1 \2", folded)
    for short, words in (
            ("ml", "millilitres"), ("kg", "kilograms"),
            ("kgs", "kilograms"), ("km", "kilometres"),
            ("cm", "centimetres"), ("mm", "millimetres"),
            ("mg", "milligrams"), ("hrs", "hours"),
            ("mins", "minutes"), ("secs", "seconds"),
            ("yrs", "years"), ("ft", "feet"),
            ("oz", "ounces"), ("lbs", "pounds"),
            ("lb", "pounds")):
        folded = re.sub(rf"\b{short}\b", words, folded)
    for short, words in (("c/o", "care of"), ("s/o", "son of"),
                         ("d/o", "daughter of")):
        folded = re.sub(
            rf"(?<!\w){short}(?!\w)", words, folded)
    folded = re.sub(r"\ba\.m\.?(?!\w)", "am", folded)
    folded = re.sub(r"\bp\.m\.?(?!\w)", "pm", folded)
    folded = re.sub(r"\bok\b", "okay", folded)
    # P37-EXTRACT-RAG: glued rs/litre, degree/country
    # acronyms, address shortenings, compass/pincode/cannot
    # compounds, kWh, cubic units and the serial/reference
    # phrases fold as presentation — still normalized, never
    # claimed exact.
    folded = re.sub(r"(?<!\w)rs\.?(?=\d)", "rupees ", folded)
    folded = re.sub(
        r"(?<!\w)(\d+(?:\.\d+)?)(rs|l)\b", r"\1 \2", folded)
    folded = re.sub(r"\brs\b", "rupees", folded)
    folded = re.sub(r"(?<=\d\s)l\b", "litres", folded)
    folded = re.sub(r"\b(b|m)\.(tech|sc|com)\b",
                    lambda m: m.group(1) + m.group(2), folded)
    for short, words in (
            ("btech", "bachelor of technology"),
            ("mtech", "master of technology"),
            ("bsc", "bachelor of science"),
            ("msc", "master of science"),
            ("bcom", "bachelor of commerce"),
            ("mcom", "master of commerce"),
            ("mba", "master of business administration"),
            ("mbbs", "bachelor of medicine"),
            ("usa", "united states"),
            ("uk", "united kingdom"),
            ("uae", "united arab emirates"),
            ("inst", "institute"), ("assoc", "association"),
            ("extn", "extension"), ("blk", "block"),
            ("flr", "floor"), ("etc", "etcetera"),
            ("paisa", "paise"), ("kwh", "kilowatt hour")):
        folded = re.sub(rf"\b{short}\b", words, folded)
    folded = re.sub(r"\bkilowatt[ -]hours?\b",
                    "kilowatt hour", folded)
    folded = re.sub(r"\bcu\.?\s*m\.?\b", "cubic metre", folded)
    folded = re.sub(r"\bcu\.?\s*ft\.?\b", "cubic feet", folded)
    folded = re.sub(r"\bsl\.?\s*no\.?\b",
                    "serial number", folded)
    folded = re.sub(r"\bref\.?\s*no\.?\b",
                    "reference number", folded)
    for joined, spaced in (
            ("southwest", "south west"),
            ("northeast", "north east"),
            ("southeast", "south east"),
            ("northwest", "north west"),
            ("pincode", "pin code"),
            ("cannot", "can not")):
        folded = re.sub(rf"\b{joined}\b", spaced, folded)
    # The glued-rs fold above runs after the currency
    # reorder; "500rs" must land in the same order.
    folded = re.sub(
        r"(\d+(?:\.\d+)?)\s+(rupees|euros|pounds|dollars)\b",
        r"\2 \1", folded)
    # P38-EXTRACT-RAG: renamed cities, festival/title
    # spellings, unit-plural shortenings, glued watt/volt,
    # finance acronyms, form phrases and space compounds
    # fold as presentation — still normalized, never exact;
    # a different city/date still proves nothing.
    for short, words in (
            ("bangalore", "bengaluru"), ("bombay", "mumbai"),
            ("madras", "chennai"), ("calcutta", "kolkata"),
            ("banaras", "varanasi"),
            ("allahabad", "prayagraj"), ("poona", "pune"),
            ("deepavali", "diwali"), ("dussehra", "dasara"),
            ("shri", "sri"), ("smt", "shrimati"),
            ("adv", "advocate"), ("engr", "engineer"),
            ("veg", "vegetarian"), ("agri", "agriculture"),
            ("cert", "certificate"), ("gms", "grams"),
            ("cms", "centimetres"), ("mtrs", "metres"),
            ("mths", "months"), ("kms", "kilometres"),
            ("mls", "millilitres"), ("ltrs", "litres"),
            ("itr", "income tax return"),
            ("tds", "tax deducted at source"),
            ("pf", "provident fund"),
            ("epf", "employees provident fund"),
            ("nps", "national pension system"),
            ("sip", "systematic investment plan"),
            ("bhk", "bedroom hall kitchen"),
            ("mbps", "megabits per second"),
            ("kmph", "kilometres per hour")):
        folded = re.sub(rf"\b{short}\b", words, folded)
    folded = re.sub(r"(?<!\w)(\d+(?:\.\d+)?)\s*(w|v)\b",
                    lambda m: m.group(1) + " " + (
                        "watt" if m.group(2) == "w" else "volt"),
                    folded)
    folded = re.sub(r"\bwatts?\b", "watt", folded)
    folded = re.sub(r"\bvolts?\b", "volt", folded)
    folded = re.sub(r"\bph\.?\s*no\.?\b", "phone number",
                    folded)
    folded = re.sub(r"\bmob\.?\s*no\.?\b", "mobile number",
                    folded)
    folded = re.sub(r"\btel\.?\s*no\.?\b",
                    "telephone number", folded)
    folded = re.sub(r"\bemail\s+id\b", "email address",
                    folded)
    folded = re.sub(r"\bpan\s+card\b",
                    "permanent account number card", folded)
    folded = re.sub(r"\bhall\s+ticket\b", "admit card",
                    folded)
    folded = re.sub(r"\bstd\.?\s*(?=\d)", "class ", folded)
    folded = re.sub(r"\bpin(?=\s*\d{6}\b)", "pincode",
                    folded)
    for joined, spaced in (
            ("online", "on line"), ("takeaway", "take away"),
            ("antivirus", "anti virus"),
            ("microfinance", "micro finance"),
            ("upto", "up to"), ("payslip", "pay slip"),
            ("marksheet", "mark sheet"),
            ("autorickshaw", "auto rickshaw")):
        folded = re.sub(rf"\b{joined}\b", spaced, folded)
    # P39-EXTRACT-RAG: renamed places continued, everyday
    # acronyms/shortenings, INR/lac, logout, rakhi and
    # non-veg spellings fold as presentation — still
    # normalized, never exact; a different city/amount
    # still proves nothing.
    for short, words in (
            ("gurgaon", "gurugram"), ("baroda", "vadodara"),
            ("cochin", "kochi"),
            ("trivandrum", "thiruvananthapuram"),
            ("mysore", "mysuru"), ("orissa", "odisha"),
            ("pondicherry", "puducherry"),
            ("vizag", "visakhapatnam"),
            ("gauhati", "guwahati"), ("hubli", "hubballi"),
            ("belgaum", "belagavi"),
            ("gulbarga", "kalaburagi"),
            ("uttaranchal", "uttarakhand"),
            ("mrp", "maximum retail price"),
            ("cod", "cash on delivery"),
            ("bp", "blood pressure"),
            ("opd", "outpatient department"),
            ("icu", "intensive care unit"),
            ("bmi", "body mass index"),
            ("pnr", "passenger name record"),
            ("phd", "doctor of philosophy"),
            ("rbi", "reserve bank of india"),
            ("isro", "indian space research organisation"),
            ("hosp", "hospital"), ("acct", "account"),
            ("capt", "captain"),
            ("centigrade", "celsius"), ("inr", "rupees"),
            ("lac", "lakh"), ("logout", "log out"),
            ("rakhi", "raksha bandhan")):
        folded = re.sub(rf"\b{short}\b", words, folded)
    folded = re.sub(
        r"\bnon[ -]?veg(?:etarian)?\b|\bnon\s+vegetarian\b",
        "nonvegetarian", folded)
    # P40-EXTRACT-RAG: renamed places continued again,
    # institution/everyday acronyms, subject shortenings,
    # transliterations and joined compounds fold as
    # presentation — still normalized, never exact; a
    # different city/institution still proves nothing.
    for short, words in (
            ("aurangabad", "chhatrapati sambhajinagar"),
            ("osmanabad", "dharashiv"),
            ("faizabad", "ayodhya"), ("simla", "shimla"),
            ("ooty", "udhagamandalam"),
            ("tanjore", "thanjavur"),
            ("tinnevelly", "tirunelveli"),
            ("cawnpore", "kanpur"), ("dacca", "dhaka"),
            ("rangoon", "yangon"), ("peking", "beijing"),
            ("atm", "automated teller machine"),
            ("gps", "global positioning system"),
            ("usb", "universal serial bus"),
            ("pdf", "portable document format"),
            ("html", "hypertext markup language"),
            ("cng", "compressed natural gas"),
            ("lpg", "liquefied petroleum gas"),
            ("dth", "direct to home"),
            ("ott", "over the top"),
            ("nri", "non resident indian"),
            ("huf", "hindu undivided family"),
            ("msme", "micro small and medium enterprises"),
            ("fssai",
             "food safety and standards authority of india"),
            ("irctc",
             "indian railway catering and tourism corporation"),
            ("uidai",
             "unique identification authority of india"),
            ("sebi",
             "securities and exchange board of india"),
            ("nse", "national stock exchange"),
            ("bse", "bombay stock exchange"),
            ("iit", "indian institute of technology"),
            ("iim", "indian institute of management"),
            ("aiims",
             "all india institute of medical sciences"),
            ("neet", "national eligibility entrance test"),
            ("jee", "joint entrance examination"),
            ("upsc", "union public service commission"),
            ("ssc", "staff selection commission"),
            ("cbse", "central board of secondary education"),
            ("icse",
             "indian certificate of secondary education"),
            ("lic", "life insurance corporation"),
            ("sbi", "state bank of india"),
            ("sci", "science"), ("chem", "chemistry"),
            ("phy", "physics"), ("hist", "history"),
            ("geo", "geography"), ("resv", "reservation"),
            ("regn", "registration"),
            ("navratri", "navaratri"),
            ("muharram", "moharam"),
            ("biryani", "biriyani"), ("idli", "idly"),
            ("sabzi", "sabji"), ("lab", "laboratory"),
            ("dept", "department")):
        folded = re.sub(rf"\b{short}\b", words, folded)
    folded = re.sub(r"\bnon-resident\b", "non resident", folded)
    for joined, spaced in (
            ("signin", "sign in"), ("backup", "back up"),
            ("offline", "off line"),
            ("cellphone", "cell phone"),
            ("smartwatch", "smart watch"),
            ("handbag", "hand bag"),
            ("sunglasses", "sun glasses"),
            ("toothbrush", "tooth brush"),
            ("goodnight", "good night"),
            ("goodmorning", "good morning"),
            ("thankyou", "thank you"),
            ("newyear", "new year")):
        folded = re.sub(rf"\b{joined}\b", spaced, folded)
    # P41-EXTRACT-RAG: renamed places continued, tech/
    # everyday acronyms, transliterations and joined
    # compounds fold as presentation — still normalized,
    # never exact; a different city/institution still
    # proves nothing.
    for short, words in (
            ("jubbulpore", "jabalpur"), ("quilon", "kollam"),
            ("alleppey", "alappuzha"),
            ("calicut", "kozhikode"),
            ("trichur", "thrissur"), ("palghat", "palakkad"),
            ("cannanore", "kannur"),
            ("tuticorin", "thoothukudi"),
            ("conjeevaram", "kanchipuram"),
            ("trichinopoly", "tiruchirappalli"),
            ("benares", "varanasi"), ("burma", "myanmar"),
            ("siam", "thailand"), ("formosa", "taiwan"),
            ("swaziland", "eswatini"),
            ("cpu", "central processing unit"),
            ("gpu", "graphics processing unit"),
            ("ssd", "solid state drive"),
            ("hdd", "hard disk drive"),
            ("api", "application programming interface"),
            ("sdk", "software development kit"),
            ("url", "uniform resource locator"),
            ("faq", "frequently asked questions"),
            ("wfh", "work from home"),
            ("ceo", "chief executive officer"),
            ("cfo", "chief financial officer"),
            ("cto", "chief technology officer"),
            ("ias", "indian administrative service"),
            ("ips", "indian police service"),
            ("ncert",
             "national council of educational research "
             "and training"),
            ("hra", "house rent allowance"),
            ("ctc", "cost to company"),
            ("lpa", "lakhs per annum"),
            ("hdmi",
             "high definition multimedia interface"),
            ("diy", "do it yourself"),
            ("asap", "as soon as possible"),
            ("koran", "quran"), ("mohammed", "muhammad"),
            ("mohammad", "muhammad"), ("mecca", "makkah"),
            ("medina", "madinah"), ("ramzan", "ramadan"),
            ("hajj", "haj"), ("laxmi", "lakshmi"),
            ("ganpati", "ganesh"), ("cauvery", "kaveri"),
            ("dosai", "dosa"), ("sambhar", "sambar"),
            ("poori", "puri"), ("parantha", "paratha")):
        folded = re.sub(rf"\b{short}\b", words, folded)
    for joined, spaced in (
            ("backpack", "back pack"),
            ("download", "down load"),
            ("chatbot", "chat bot"),
            ("checkout", "check out"),
            ("feedback", "feed back"),
            ("supermarket", "super market"),
            ("earthquake", "earth quake"),
            ("playground", "play ground"),
            ("workplace", "work place"),
            ("marketplace", "market place")):
        folded = re.sub(rf"\b{joined}\b", spaced, folded)
    # P42-EXTRACT-RAG: renamed places continued, river/food
    # transliterations, network/app/medical acronyms and
    # joined compounds fold as presentation — still
    # normalized, never exact; a different city still
    # proves nothing.
    for short, words in (
            ("mangalore", "mangaluru"),
            ("shimoga", "shivamogga"), ("tumkur", "tumakuru"),
            ("bellary", "ballari"), ("bijapur", "vijayapura"),
            ("cuddapah", "kadapa"), ("bezwada", "vijayawada"),
            ("cocanada", "kakinada"),
            ("masulipatnam", "machilipatnam"),
            ("tellicherry", "thalassery"),
            ("kasargod", "kasaragod"), ("wynad", "wayanad"),
            ("chingleput", "chengalpattu"),
            ("negapatam", "nagapattinam"),
            ("ramnad", "ramanathapuram"),
            ("burdwan", "bardhaman"),
            ("midnapore", "medinipur"),
            ("berhampore", "baharampur"),
            ("balasore", "baleshwar"),
            ("keonjhar", "kendujhar"), ("nowgong", "nagaon"),
            ("monghyr", "munger"), ("purnea", "purnia"),
            ("brindavan", "vrindavan"),
            ("rhodesia", "zimbabwe"),
            ("abyssinia", "ethiopia"), ("dahomey", "benin"),
            ("basutoland", "lesotho"),
            ("bechuanaland", "botswana"),
            ("nyasaland", "malawi"),
            ("constantinople", "istanbul"),
            ("smyrna", "izmir"), ("angora", "ankara"),
            ("ganga", "ganges"), ("jumna", "yamuna"),
            ("kistna", "krishna"), ("nerbudda", "narmada"),
            ("satluj", "sutlej"), ("hugli", "hooghly"),
            ("bagdad", "baghdad"), ("teheran", "tehran"),
            ("baisakhi", "vaisakhi"),
            ("rasogolla", "rasgulla"), ("burfi", "barfi"),
            ("laddoo", "laddu"), ("jilapi", "jalebi"),
            ("halva", "halwa"), ("chapatti", "chapati"),
            ("wada", "vada"), ("oothappam", "uttapam"),
            ("sms", "short message service"),
            ("vpn", "virtual private network"),
            ("lan", "local area network"),
            ("dns", "domain name system"),
            ("seo", "search engine optimization"),
            ("crm", "customer relationship management"),
            ("erp", "enterprise resource planning"),
            ("iot", "internet of things"),
            ("nfc", "near field communication"),
            ("lcd", "liquid crystal display"),
            ("dna", "deoxyribonucleic acid"),
            ("hiv", "human immunodeficiency virus"),
            ("ecg", "electrocardiogram"),
            ("mri", "magnetic resonance imaging"),
            ("vip", "very important person"),
            ("rto", "regional transport office"),
            ("puc", "pollution under control"),
            ("aka", "also known as"),
            ("fyi", "for your information"),
            ("ui", "user interface"),
            ("ux", "user experience")):
        folded = re.sub(rf"\b{short}\b", words, folded)
    for joined, spaced in (
            ("upload", "up load"), ("haircut", "hair cut"),
            ("toothpaste", "tooth paste"),
            ("sunscreen", "sun screen"),
            ("lipstick", "lip stick"), ("makeup", "make up"),
            ("handshake", "hand shake"),
            ("eyebrow", "eye brow"), ("forehead", "fore head"),
            ("dishwasher", "dish washer"),
            ("microwave", "micro wave"),
            ("bookshelf", "book shelf"),
            ("bedsheet", "bed sheet"), ("raincoat", "rain coat"),
            ("volleyball", "volley ball"),
            ("chessboard", "chess board"),
            ("wallpaper", "wall paper"),
            ("wristwatch", "wrist watch")):
        folded = re.sub(rf"\b{joined}\b", spaced, folded)
    # P43-EXTRACT-RAG: renamed places continued, food
    # transliterations, Indian everyday acronyms and
    # joined compounds fold as presentation — still
    # normalized, never exact; a different city still
    # proves nothing.
    for short, words in (
            ("saugor", "sagar"),
            ("hoshangabad", "narmadapuram"),
            ("bhilsa", "vidisha"), ("amdavad", "ahmedabad"),
            ("bhaunagar", "bhavnagar"),
            ("junagarh", "junagadh"), ("kotah", "kota"),
            ("ulwar", "alwar"), ("bhurtpore", "bharatpur"),
            ("lakhnao", "lucknow"), ("akbarabad", "agra"),
            ("bareli", "bareilly"), ("muttra", "mathura"),
            ("dharmshala", "dharamshala"),
            ("aijal", "aizawl"), ("pataliputra", "patna"),
            ("tatanagar", "jamshedpur"),
            ("kataka", "cuttack"),
            ("bhuvaneswar", "bhubaneswar"),
            ("orugallu", "warangal"),
            ("indur", "nizamabad"),
            ("tirupathi", "tirupati"),
            ("rajamahendravaram", "rajahmundry"),
            ("madhurai", "madurai"),
            ("davanagere", "davangere"),
            ("udipi", "udupi"), ("dharwar", "dharwad"),
            ("bagalkote", "bagalkot"), ("panjim", "panaji"),
            ("madgaon", "margao"), ("mapuca", "mapusa"),
            ("karikal", "karaikal"),
            ("stalingrad", "volgograd"),
            ("batavia", "jakarta"),
            ("kampuchea", "cambodia"),
            ("byzantium", "istanbul"), ("edo", "tokyo"),
            ("canton", "guangzhou"),
            ("katmandu", "kathmandu"),
            ("thimpu", "thimphu"),
            ("chhole", "chole"), ("dal", "daal"),
            ("gobhi", "gobi"), ("mooli", "muli"),
            ("pao", "pav"), ("missal", "misal"),
            ("pohe", "poha"), ("uppuma", "upma"),
            ("kheema", "keema"), ("kabab", "kebab"),
            ("pakoda", "pakora"), ("bhajia", "bhajiya"),
            ("rabdi", "rabri"), ("faluda", "falooda"),
            ("chhas", "chaas"), ("sharbat", "sherbet"),
            ("hsrp", "high security registration plate"),
            ("rac", "reservation against cancellation"),
            ("gnwl", "general waiting list"),
            ("uan", "universal account number"),
            ("esic", "employees state insurance corporation"),
            ("esi", "employees state insurance"),
            ("cghs", "central government health scheme"),
            ("bpl", "below poverty line"),
            ("apl", "above poverty line"),
            ("ews", "economically weaker section"),
            ("obc", "other backward classes"),
            ("gstin",
             "goods and services tax identification number"),
            ("llpin",
             "limited liability partnership identification "
             "number"),
            ("noc", "no objection certificate"),
            ("ckyc", "central know your customer"),
            ("npa", "non performing asset"),
            ("kcc", "kisan credit card"),
            ("mgnrega",
             "mahatma gandhi national rural employment "
             "guarantee act"),
            ("nrega",
             "national rural employment guarantee act"),
            ("pds", "public distribution system"),
            ("anm", "auxiliary nurse midwife"),
            ("phc", "primary health centre"),
            ("chc", "community health centre"),
            ("ipd", "inpatient department"),
            ("nicu", "neonatal intensive care unit"),
            ("picu", "paediatric intensive care unit"),
            ("hdu", "high dependency unit"),
            ("eeg", "electroencephalogram"),
            ("usg", "ultrasonography"),
            ("cbc", "complete blood count"),
            ("lft", "liver function test"),
            ("kft", "kidney function test"),
            ("rft", "renal function test"),
            ("tsh", "thyroid stimulating hormone"),
            ("pmjay", "pradhan mantri jan arogya yojana")):
        folded = re.sub(rf"\b{short}\b", words, folded)
    for joined, spaced in (
            ("handwash", "hand wash"),
            ("facewash", "face wash"),
            ("bodywash", "body wash"),
            ("dishwash", "dish wash"),
            ("headphone", "head phone"),
            ("dustbin", "dust bin"),
            ("dumbbell", "dumb bell"),
            ("shuttlecock", "shuttle cock"),
            ("suitcase", "suit case"),
            ("bandaid", "band aid"),
            ("saucepan", "sauce pan"),
            ("buttermilk", "butter milk"),
            ("jaljeera", "jal jeera"),
            ("sugarcane", "sugar cane"),
            ("watermelon", "water melon"),
            ("muskmelon", "musk melon"),
            ("pineapple", "pine apple"),
            ("beetroot", "beet root"),
            ("wheatgrass", "wheat grass"),
            ("xray", "x ray")):
        folded = re.sub(rf"\b{joined}\b", spaced, folded)
    # P44-EXTRACT-RAG: renamed places continued, food
    # transliterations, Indian everyday acronyms and
    # joined compounds fold as presentation — still
    # normalized, never exact; a different city still
    # proves nothing.
    for short, words in (
            ("sholapur", "solapur"), ("nasik", "nashik"),
            ("ahmednagar", "ahilyanagar"),
            ("broach", "bharuch"), ("cambay", "khambhat"),
            ("ajmere", "ajmer"), ("jeypore", "jaipur"),
            ("ferozepore", "ferozepur"),
            ("jullundur", "jalandhar"), ("hissar", "hisar"),
            ("sonepat", "sonipat"), ("hardwar", "haridwar"),
            ("mussorie", "mussoorie"), ("chapra", "chhapra"),
            ("maldah", "malda"), ("srirampur", "serampore"),
            ("sibsagar", "sivasagar"), ("coorg", "kodagu"),
            ("kovai", "coimbatore"), ("kadalur", "cuddalore"),
            ("ujjayini", "ujjain"), ("gwaliyar", "gwalior"),
            ("nimach", "neemuch"),
            ("chittagong", "chattogram"),
            ("comilla", "cumilla"), ("barisal", "barishal"),
            ("jessore", "jashore"), ("tiflis", "tbilisi"),
            ("erivan", "yerevan"), ("frunze", "bishkek"),
            ("stalinabad", "dushanbe"),
            ("tsaritsyn", "volgograd"), ("kiev", "kyiv"),
            ("kharkov", "kharkiv"), ("odessa", "odesa"),
            ("lvov", "lviv"), ("nanking", "nanjing"),
            ("chungking", "chongqing"), ("amoy", "xiamen"),
            ("foochow", "fuzhou"), ("tientsin", "tianjin"),
            ("mukden", "shenyang"), ("danzig", "gdansk"),
            ("breslau", "wroclaw"),
            ("konigsberg", "kaliningrad"),
            ("reval", "tallinn"), ("wilno", "vilnius"),
            ("cracow", "krakow"), ("praha", "prague"),
            ("warszawa", "warsaw"),
            ("khichri", "khichdi"), ("alu", "aloo"),
            ("pyaz", "pyaaz"), ("dhania", "dhaniya"),
            ("amchoor", "amchur"), ("shira", "sheera"),
            ("khir", "kheer"), ("sondesh", "sandesh"),
            ("loochi", "luchi"), ("aviyal", "avial"),
            ("aappam", "appam"), ("pittu", "puttu"),
            ("ilish", "hilsa"), ("pulav", "pulao"),
            ("kachauri", "kachori"), ("gujia", "gujiya"),
            ("tahri", "tehri"),
            ("imps", "immediate payment service"),
            ("rtgs", "real time gross settlement"),
            ("micr", "magnetic ink character recognition"),
            ("tcs", "tax collected at source"),
            ("hsn", "harmonised system of nomenclature"),
            ("cin", "corporate identification number"),
            ("roc", "registrar of companies"),
            ("mca", "ministry of corporate affairs"),
            ("ugc", "university grants commission"),
            ("aicte",
             "all india council for technical education"),
            ("naac",
             "national assessment and accreditation council"),
            ("nta", "national testing agency"),
            ("cuet", "common university entrance test"),
            ("clat", "common law admission test"),
            ("icds", "integrated child development services"),
            ("nhm", "national health mission"),
            ("nhai",
             "national highways authority of india"),
            ("fci", "food corporation of india"),
            ("nabard",
             "national bank for agriculture and rural "
             "development"),
            ("sidbi",
             "small industries development bank of india"),
            ("drdo",
             "defence research and development organisation"),
            ("ongc", "oil and natural gas corporation"),
            ("bhel", "bharat heavy electricals limited"),
            ("epfo",
             "employees provident fund organisation"),
            ("pmay", "pradhan mantri awas yojana"),
            ("apy", "atal pension yojana"),
            ("idv", "insured declared value"),
            ("ncb", "no claim bonus"),
            ("rrb", "railway recruitment board"),
            ("ibps",
             "institute of banking personnel selection"),
            ("vpa", "virtual payment address"),
            ("nach", "national automated clearing house"),
            ("ecs", "electronic clearing service")):
        folded = re.sub(rf"\b{short}\b", words, folded)
    for joined, spaced in (
            ("earphone", "ear phone"), ("earbud", "ear bud"),
            ("powerbank", "power bank"),
            ("mousepad", "mouse pad"), ("webcam", "web cam"),
            ("pendrive", "pen drive"),
            ("memorycard", "memory card"),
            ("simcard", "sim card"),
            ("debitcard", "debit card"),
            ("creditcard", "credit card"),
            ("giftcard", "gift card"),
            ("boardingpass", "boarding pass"),
            ("idcard", "id card"),
            ("rationcard", "ration card"),
            ("pressurecooker", "pressure cooker"),
            ("washingmachine", "washing machine"),
            ("ceilingfan", "ceiling fan"),
            ("tablefan", "table fan"),
            ("exhaustfan", "exhaust fan"),
            ("waterpurifier", "water purifier"),
            ("icecream", "ice cream"),
            ("coldcoffee", "cold coffee"),
            ("peanutbutter", "peanut butter"),
            ("coconutwater", "coconut water"),
            ("lunchbox", "lunch box"),
            ("tiffinbox", "tiffin box"),
            ("storybook", "story book"),
            ("comicbook", "comic book"),
            ("hairfall", "hair fall"),
            ("weightloss", "weight loss"),
            ("bloodtest", "blood test"),
            ("bloodsugar", "blood sugar"),
            ("heartrate", "heart rate")):
        folded = re.sub(rf"\b{joined}\b", spaced, folded)
    # P45-EXTRACT-RAG: renamed places continued, food
    # transliterations, Indian everyday acronyms and
    # joined compounds fold as presentation — still
    # normalized, never exact; a different city, and a
    # GST phrase without the network, still prove nothing.
    for short, words in (
            ("surrat", "surat"), ("dvaraka", "dwarka"),
            ("beekaneer", "bikaner"), ("oodypore", "udaipur"),
            ("jessulmer", "jaisalmer"),
            ("umritsar", "amritsar"),
            ("loodianah", "ludhiana"), ("umballa", "ambala"),
            ("paniput", "panipat"), ("mirut", "meerut"),
            ("allygurh", "aligarh"),
            ("goruckpore", "gorakhpur"), ("jhansee", "jhansi"),
            ("indoore", "indore"), ("bhopaul", "bhopal"),
            ("rutlam", "ratlam"),
            ("boorhanpoor", "burhanpur"), ("reewah", "rewa"),
            ("gya", "gaya"), ("bhaugulpore", "bhagalpur"),
            ("durbhunga", "darbhanga"), ("pooree", "puri"),
            ("sumbulpore", "sambalpur"),
            ("dibrooghur", "dibrugarh"), ("madura", "madurai"),
            ("velore", "vellore"),
            ("sikandarabad", "secunderabad"),
            ("nelloor", "nellore"), ("goontoor", "guntur"),
            ("kurnul", "kurnool"), ("cottayam", "kottayam"),
            ("dhulia", "dhule"), ("bhir", "beed"),
            ("cabool", "kabul"), ("candahar", "kandahar"),
            ("athina", "athens"), ("milano", "milan"),
            ("napoli", "naples"), ("venezia", "venice"),
            ("firenze", "florence"), ("torino", "turin"),
            ("genova", "genoa"), ("lisboa", "lisbon"),
            ("sevilla", "seville"), ("cordova", "cordoba"),
            ("wien", "vienna"), ("geneve", "geneva"),
            ("bruxelles", "brussels"),
            ("antwerpen", "antwerp"), ("brugge", "bruges"),
            ("helsingfors", "helsinki"),
            ("christiania", "oslo"), ("moskva", "moscow"),
            ("pressburg", "bratislava"),
            ("bucuresti", "bucharest"),
            ("beograd", "belgrade"), ("agram", "zagreb"),
            ("laibach", "ljubljana"),
            ("titograd", "podgorica"),
            ("leopoldville", "kinshasa"),
            ("tananarive", "antananarivo"),
            ("habana", "havana"), ("chuquisaca", "sucre"),
            ("biriani", "biriyani"), ("qorma", "korma"),
            ("nehari", "nihari"), ("shaami", "shami"),
            ("galawati", "galouti"), ("qeema", "keema"),
            ("murg", "murgh"), ("karahi", "kadai"),
            ("bhoona", "bhuna"), ("tarka", "tadka"),
            ("zeera", "jeera"), ("ajowan", "ajwain"),
            ("kalaunji", "kalonji"), ("thoren", "thoran"),
            ("erisheri", "erissery"), ("koottu", "kootu"),
            ("idiappam", "idiyappam"),
            ("punukulu", "punugulu"),
            ("shondesh", "sandesh"), ("misti", "mishti"),
            ("pedha", "peda"), ("motichur", "motichoor"),
            ("gajjak", "gajak"), ("fulka", "phulka"),
            ("samoosa", "samosa"), ("vadai", "vada"),
            ("imarati", "imarti"), ("chatni", "chutney"),
            ("rayta", "raita"), ("papadum", "papad"),
            ("pappadam", "papad"), ("achaar", "achar"),
            ("murraba", "murabba"),
            ("irdai",
             "insurance regulatory and development "
             "authority of india"),
            ("trai", "telecom regulatory authority of india"),
            ("npci",
             "national payments corporation of india"),
            ("gstn", "goods and services tax network"),
            ("cbdt", "central board of direct taxes"),
            ("cbic",
             "central board of indirect taxes and customs"),
            ("cag",
             "comptroller and auditor general of india"),
            ("niti",
             "national institution for transforming india"),
            ("barc", "bhabha atomic research centre"),
            ("ctet", "central teacher eligibility test"),
            ("kvs", "kendriya vidyalaya sangathan"),
            ("nvs", "navodaya vidyalaya samiti"),
            ("nios", "national institute of open schooling"),
            ("ignou",
             "indira gandhi national open university"),
            ("nsdl",
             "national securities depository limited"),
            ("cdsl", "central depository services limited"),
            ("hudco",
             "housing and urban development corporation"),
            ("irfc", "indian railway finance corporation"),
            ("ntpc", "national thermal power corporation"),
            ("iocl", "indian oil corporation limited"),
            ("hpcl",
             "hindustan petroleum corporation limited"),
            ("bpcl", "bharat petroleum corporation limited"),
            ("nalco", "national aluminium company limited"),
            ("mtnl", "mahanagar telephone nigam limited"),
            ("bsnl", "bharat sanchar nigam limited"),
            ("pgimer",
             "postgraduate institute of medical education "
             "and research"),
            ("nimhans",
             "national institute of mental health and "
             "neuro sciences"),
            ("icmr", "indian council of medical research"),
            ("iiser",
             "indian institute of science education "
             "and research"),
            ("iisc", "indian institute of science"),
            ("cibil",
             "credit information bureau india limited"),
            ("pmkisan", "pradhan mantri kisan samman nidhi"),
            ("pmjjby",
             "pradhan mantri jeevan jyoti bima yojana"),
            ("pmsby", "pradhan mantri suraksha bima yojana"),
            ("pmuy", "pradhan mantri ujjwala yojana"),
            ("pmfby", "pradhan mantri fasal bima yojana"),
            ("nrlm", "national rural livelihoods mission"),
            ("jjm", "jal jeevan mission"),
            ("dmrc", "delhi metro rail corporation"),
            ("mmrda",
             "mumbai metropolitan region development "
             "authority"),
            ("cidco",
             "city and industrial development corporation"),
            ("mhada",
             "maharashtra housing and area development "
             "authority"),
            ("dda", "delhi development authority"),
            ("rera", "real estate regulatory authority"),
            ("pfrda",
             "pension fund regulatory and development "
             "authority"),
            ("ibbi",
             "insolvency and bankruptcy board of india"),
            ("nclt", "national company law tribunal"),
            ("nhb", "national housing bank"),
            ("rvnl", "rail vikas nigam limited")):
        folded = re.sub(rf"\b{short}\b", words, folded)
    for joined, spaced in (
            ("hairdryer", "hair dryer"),
            ("handsanitizer", "hand sanitizer"),
            ("facemask", "face mask"),
            ("safetypin", "safety pin"),
            ("hairpin", "hair pin"),
            ("nailcutter", "nail cutter"),
            ("nailpolish", "nail polish"),
            ("lipbalm", "lip balm"),
            ("facecream", "face cream"),
            ("bodylotion", "body lotion"),
            ("hairoil", "hair oil"),
            ("coconutoil", "coconut oil"),
            ("mustardoil", "mustard oil"),
            ("babypowder", "baby powder"),
            ("bakingpowder", "baking powder"),
            ("bakingsoda", "baking soda"),
            ("rocksalt", "rock salt"),
            ("brownsugar", "brown sugar"),
            ("gasstove", "gas stove"),
            ("gascylinder", "gas cylinder"),
            ("mixergrinder", "mixer grinder"),
            ("airfryer", "air fryer"),
            ("ricecooker", "rice cooker"),
            ("waterheater", "water heater"),
            ("aircooler", "air cooler"),
            ("workbook", "work book"),
            ("handbook", "hand book"),
            ("guidebook", "guide book"),
            ("cookbook", "cook book"),
            ("passbook", "pass book"),
            ("chequebook", "cheque book"),
            ("logbook", "log book"),
            ("yearbook", "year book"),
            ("scrapbook", "scrap book"),
            ("photoalbum", "photo album"),
            ("trainticket", "train ticket"),
            ("busticket", "bus ticket"),
            ("buspass", "bus pass"), ("gatepass", "gate pass"),
            ("metrocard", "metro card"),
            ("smartcard", "smart card"),
            ("pancard", "permanent account number card"),
            ("aadhaarcard", "aadhaar card"),
            ("birthcertificate", "birth certificate"),
            ("masaladosa", "masala dosa"),
            ("butterchicken", "butter chicken"),
            ("chickencurry", "chicken curry"),
            ("fishcurry", "fish curry"),
            ("dalfry", "daal fry"),
            ("palakpaneer", "palak paneer")):
        folded = re.sub(rf"\b{joined}\b", spaced, folded)
    # P46-EXTRACT-RAG: renamed places continued, food
    # transliterations, Indian everyday acronyms and
    # joined compounds fold as presentation — still
    # normalized, never exact; a different city, and a
    # state-board phrase for a central-board quote,
    # still prove nothing. (dal/veg compounds fold to
    # the P43 daal/vegetarian forms the spaced side
    # already took; dalfry likewise.)
    for short, words in (
            ("roma", "rome"), ("oporto", "porto"),
            ("saragossa", "zaragoza"), ("majorca", "mallorca"),
            ("minorca", "menorca"), ("eivissa", "ibiza"),
            ("nizza", "nice"), ("berne", "bern"), ("lucerne", "luzern"),
            ("munchen", "munich"), ("koln", "cologne"),
            ("nurnberg", "nuremberg"), ("hannover", "hanover"),
            ("braunschweig", "brunswick"), ("kobenhavn", "copenhagen"),
            ("goteborg", "gothenburg"), ("trondhjem", "trondheim"),
            ("tammerfors", "tampere"), ("kovno", "kaunas"),
            ("memel", "klaipeda"), ("posen", "poznan"),
            ("stettin", "szczecin"), ("brunn", "brno"),
            ("klausenburg", "cluj"), ("temesvar", "timisoara"),
            ("jassy", "iasi"), ("uskub", "skopje"),
            ("philippopolis", "plovdiv"), ("salonika", "thessaloniki"),
            ("trebizond", "trabzon"), ("adalia", "antalya"),
            ("brussa", "bursa"), ("iconium", "konya"),
            ("dnipropetrovsk", "dnipro"), ("elisabethville", "lubumbashi"),
            ("stanleyville", "kisangani"), ("gaberones", "gaborone"),
            ("singapura", "singapore"), ("soerabaja", "surabaya"),
            ("bandoeng", "bandung"), ("samarang", "semarang"),
            ("djokjakarta", "yogyakarta"), ("hankow", "wuhan"),
            ("dairen", "dalian"), ("tsingtao", "qingdao"),
            ("swatow", "shantou"), ("chefoo", "yantai"),
            ("hanseong", "seoul"), ("pusan", "busan"),
            ("inchon", "incheon"), ("taegu", "daegu"),
            ("kwangju", "gwangju"), ("taejon", "daejeon"),
            ("jodhpore", "jodhpur"), ("puttiala", "patiala"),
            ("bhatinda", "bathinda"), ("hushiarpur", "hoshiarpur"),
            ("rohtuck", "rohtak"), ("kurnal", "karnal"),
            ("mooradabad", "moradabad"), ("seharunpore", "saharanpur"),
            ("furruckabad", "farrukhabad"), ("seetapore", "sitapur"),
            ("oonao", "unnao"), ("joanpore", "jaunpur"),
            ("mozuffarpore", "muzaffarpur"), ("haora", "howrah"),
            ("moorshedabad", "murshidabad"), ("julpigoree", "jalpaiguri"),
            ("dorjiling", "darjeeling"), ("kurrugpore", "kharagpur"),
            ("brahmapur", "berhampur"), ("bolangir", "balangir"),
            ("jajapore", "jajpur"), ("nagpore", "nagpur"),
            ("umravati", "amravati"), ("kolhapore", "kolhapur"),
            ("sattara", "satara"), ("julgaon", "jalgaon"),
            ("rutnagherry", "ratnagiri"), ("chittledroog", "chitradurga"),
            ("raichore", "raichur"), ("carwar", "karwar"),
            ("anantapoor", "anantapur"), ("nawanagar", "jamnagar"),
            ("mogadiscio", "mogadishu"), ("suji", "sooji"),
            ("mung", "moong"), ("channa", "chana"), ("rajmah", "rajma"),
            ("tanduri", "tandoori"), ("jhunka", "zhunka"),
            ("chenna", "chhena"), ("hummous", "hummus"),
            ("tahina", "tahini"), ("szechwan", "schezwan"),
            ("khakhra", "khakra"), ("muthiya", "muthia"),
            ("undhiyo", "undhiyu"), ("qahwa", "kahwa"),
            ("shirmal", "sheermal"), ("vindalu", "vindaloo"),
            ("shakuti", "xacuti"), ("bibik", "bebinca"),
            ("khichuri", "khichdi"), ("sheekh", "seekh"),
            ("shammi", "shami"), ("phirni", "firni"), ("bundi", "boondi"),
            ("chiwda", "chivda"), ("gathia", "gathiya"),
            ("bhujiya", "bhujia"), ("namkin", "namkeen"),
            ("thalipith", "thalipeeth"), ("sarso", "sarson"),
            ("bajri", "bajra"), ("jowari", "jowar"), ("satoo", "sattu"),
            ("makana", "makhana"), ("thekuwa", "thekua"),
            ("balushai", "balushahi"),
            ("cpcb", "central pollution control board"),
            ("ngt", "national green tribunal"),
            ("imd", "india meteorological department"),
            ("hal", "hindustan aeronautics limited"),
            ("npcil", "nuclear power corporation of india"),
            ("csir", "council of scientific and industrial research"),
            ("icar", "indian council of agricultural research"),
            ("iari", "indian agricultural research institute"),
            ("ndri", "national dairy research institute"),
            ("gsi", "geological survey of india"),
            ("nrsc", "national remote sensing centre"),
            ("vssc", "vikram sarabhai space centre"),
            ("jipmer",
             "jawaharlal institute of postgraduate medical "
             "education and research"),
            ("ccras", "central council for research in ayurvedic sciences"),
            ("iiit", "indian institute of information technology"),
            ("nift", "national institute of fashion technology"),
            ("exim", "export import bank of india"),
            ("ireda", "indian renewable energy development agency"),
            ("nhpc", "national hydroelectric power corporation"),
            ("dfccil", "dedicated freight corridor corporation of india"),
            ("dgca", "directorate general of civil aviation"),
            ("iwai", "inland waterways authority of india"),
            ("cdac", "centre for development of advanced computing"),
            ("stpi", "software technology parks of india"),
            ("meity", "ministry of electronics and information technology"),
            ("apeda",
             "agricultural and processed food products export "
             "development authority"),
            ("mpeda", "marine products export development authority"),
            ("dgft", "directorate general of foreign trade"),
            ("ficci",
             "federation of indian chambers of commerce "
             "and industry"),
            ("cii", "confederation of indian industry"),
            ("nclat", "national company law appellate tribunal"),
            ("sfio", "serious fraud investigation office"),
            ("icai", "institute of chartered accountants of india"),
            ("icsi", "institute of company secretaries of india"),
            ("nhrc", "national human rights commission"),
            ("ncw", "national commission for women"),
            ("cic", "central information commission"),
            ("cvc", "central vigilance commission"),
            ("cbi", "central bureau of investigation"),
            ("nia", "national investigation agency"),
            ("nsg", "national security guard"),
            ("crpf", "central reserve police force"),
            ("bsf", "border security force"),
            ("cisf", "central industrial security force"),
            ("itbp", "indo tibetan border police"),
            ("ndrf", "national disaster response force"),
            ("ndma", "national disaster management authority"),
            ("pmgsy", "pradhan mantri gram sadak yojana"),
            ("pmjdy", "pradhan mantri jan dhan yojana"),
            ("nptel", "national programme on technology enhanced learning"),
            ("inflibnet", "information and library network"),
            ("ippb", "india post payments bank"),
            ("ircon", "indian railway construction"),
            ("krcl", "konkan railway corporation limited"),
            ("bmrc", "bangalore metro rail corporation"),
            ("cmrl", "chennai metro rail limited"),
            ("kmrl", "kochi metro rail limited"),
            ("mrpl", "mangalore refinery and petrochemicals limited"),
            ("nmdc", "national mineral development corporation"),
            ("itdc", "india tourism development corporation"),
            ("cbfc", "central board of film certification"),
            ("ftii", "film and television institute of india"),
            ("bcci", "board of control for cricket in india"),
            ("aiff", "all india football federation"),
            ("nalsa", "national legal services authority"),
            ("icfre", "indian council of forestry research and education"),
            ("dae", "department of atomic energy"),
            ("anrf", "anusandhan national research foundation"),
            ("tifr", "tata institute of fundamental research"),
            ("prl", "physical research laboratory"),
            ("cdri", "central drug research institute"),
            ("cftri", "central food technological research institute"),
            ("ngri", "national geophysical research institute"),
            ("niot", "national institute of ocean technology"),
            ("incois",
             "indian national centre for ocean information "
             "services"),
            ("spcb", "state pollution control board"),
            ("cgwb", "central ground water board"),
            ("grse", "garden reach shipbuilders and engineers"),
            ("irel", "indian rare earths limited"),
            ("ucil", "uranium corporation of india"),
            ("ecil", "electronics corporation of india limited"),
            ("icssr", "indian council of social science research"),
            ("ivri", "indian veterinary research institute"),
            ("cmfri", "central marine fisheries research institute"),
            ("lpsc", "liquid propulsion systems centre"),
            ("aiia", "all india institute of ayurveda")):
        folded = re.sub(rf"\b{short}\b", words, folded)
    for joined, spaced in (
            ("schoolbus", "school bus"), ("pencilbox", "pencil box"),
            ("geometrybox", "geometry box"), ("sketchbook", "sketch book"),
            ("drawingbook", "drawing book"),
            ("questionpaper", "question paper"),
            ("answerkey", "answer key"), ("answersheet", "answer sheet"),
            ("reportcard", "report card"), ("timetable", "time table"),
            ("keychain", "key chain"), ("shoulderbag", "shoulder bag"),
            ("slingbag", "sling bag"), ("totebag", "tote bag"),
            ("travelbag", "travel bag"), ("shoppingbag", "shopping bag"),
            ("paperbag", "paper bag"), ("plasticbag", "plastic bag"),
            ("storeroom", "store room"), ("guestroom", "guest room"),
            ("studyroom", "study room"), ("poojaroom", "pooja room"),
            ("doorbell", "door bell"), ("doormat", "door mat"),
            ("pillowcover", "pillow cover"),
            ("cushioncover", "cushion cover"),
            ("tablecloth", "table cloth"), ("handtowel", "hand towel"),
            ("bathtowel", "bath towel"), ("broomstick", "broom stick"),
            ("garbagebag", "garbage bag"), ("laundrybag", "laundry bag"),
            ("sewingmachine", "sewing machine"), ("matchbox", "match box"),
            ("matchstick", "match stick"), ("flashlight", "flash light"),
            ("nightlamp", "night lamp"), ("tablelamp", "table lamp"),
            ("tubelight", "tube light"), ("powercut", "power cut"),
            ("extensionboard", "extension board"),
            ("switchboard", "switch board"),
            ("chargingcable", "charging cable"),
            ("phonecover", "phone cover"), ("screenguard", "screen guard"),
            ("temperedglass", "tempered glass"),
            ("mobilecharger", "mobile charger"),
            ("solarpanel", "solar panel"), ("watertank", "water tank"),
            ("borewell", "bore well"), ("handpump", "hand pump"),
            ("foodprocessor", "food processor"),
            ("coffeemaker", "coffee maker"),
            ("electrickettle", "electric kettle"),
            ("waterfilter", "water filter"),
            ("deepfreezer", "deep freezer"),
            ("sandwichmaker", "sandwich maker"),
            ("rollingpin", "rolling pin"),
            ("choppingboard", "chopping board"), ("spicebox", "spice box"),
            ("masalabox", "masala box"), ("pavbhaji", "pav bhaji"),
            ("vadapav", "vada pav"), ("puranpoli", "puran poli"),
            ("solkadhi", "sol kadhi"), ("rasmalai", "ras malai"),
            ("gulabjamun", "gulab jamun"), ("kalajamun", "kala jamun"),
            ("besanladdu", "besan laddu"), ("milkcake", "milk cake"),
            ("mysorepak", "mysore pak"), ("gajarhalwa", "gajar halwa"),
            ("masalatea", "masala tea"), ("greentea", "green tea"),
            ("blacktea", "black tea"), ("blackcoffee", "black coffee"),
            ("filtercoffee", "filter coffee"),
            ("sweetlassi", "sweet lassi"), ("mangolassi", "mango lassi"),
            ("alooparatha", "aloo paratha"),
            ("paneerparatha", "paneer paratha"),
            ("dalmakhani", "daal makhani"), ("daltadka", "daal tadka"),
            ("chanamasala", "chana masala"), ("eggcurry", "egg curry"),
            ("muttoncurry", "mutton curry"), ("prawncurry", "prawn curry"),
            ("chickenfry", "chicken fry"), ("fishfry", "fish fry"),
            ("roganjosh", "rogan josh"), ("dumaloo", "dum aloo"),
            ("kadhaipaneer", "kadhai paneer"),
            ("matarpaneer", "matar paneer"),
            ("shahipaneer", "shahi paneer"),
            ("paneertikka", "paneer tikka"),
            ("paneerbhurji", "paneer bhurji"), ("aloogobi", "aloo gobi"),
            ("bainganbharta", "baingan bharta"), ("mixveg", "mix vegetarian"),
            ("mushroommasala", "mushroom masala"),
            ("chowmein", "chow mein"), ("springroll", "spring roll"),
            ("friedrice", "fried rice"), ("hakkanoodles", "hakka noodles"),
            ("chillichicken", "chilli chicken"),
            ("lemonrice", "lemon rice"), ("curdrice", "curd rice"),
            ("coconutrice", "coconut rice"), ("tomatorice", "tomato rice"),
            ("jeerarice", "jeera rice"),
            ("coconutchutney", "coconut chutney"),
            ("tomatochutney", "tomato chutney"),
            ("mintchutney", "mint chutney"),
            ("peanutchutney", "peanut chutney"),
            ("mangopickle", "mango pickle"),
            ("lemonpickle", "lemon pickle"),
            ("mixedpickle", "mixed pickle"),
            ("sambarpowder", "sambar powder"),
            ("rasampowder", "rasam powder"),
            ("garammasala", "garam masala"),
            ("chaatmasala", "chaat masala"),
            ("bananachips", "banana chips"),
            ("jackfruitchips", "jackfruit chips")):
        folded = re.sub(rf"\b{joined}\b", spaced, folded)
    # P49-DOCS-EXTRACT: renamed places continued, food
    # transliterations, Indian everyday acronyms and
    # joined compounds fold as presentation — still
    # normalized, never exact; a different city, and a
    # Maharashtra-board phrase for a Gujarat-board quote,
    # still prove nothing. (veg compounds fold to the
    # vegetarian form the spaced side already took.)
    for short, words in (
            ("strassburg", "strasbourg"), ("mayence", "mainz"),
            ("louvain", "leuven"), ("doornik", "tournai"),
            ("luxemburg", "luxembourg"), ("padova", "padua"),
            ("mantova", "mantua"), ("siracusa", "syracuse"),
            ("ragusa", "dubrovnik"), ("zara", "zadar"),
            ("fiume", "rijeka"), ("pola", "pula"), ("trst", "trieste"),
            ("cilli", "celje"), ("kaschau", "kosice"),
            ("debreczin", "debrecen"), ("kronstadt", "brasov"),
            ("hermannstadt", "sibiu"), ("nagyvarad", "oradea"),
            ("sofija", "sofia"), ("rustchuk", "ruse"), ("widdin", "vidin"),
            ("monastir", "bitola"), ("durazzo", "durres"),
            ("scutari", "shkoder"), ("kerkyra", "corfu"),
            ("rodos", "rhodes"), ("kriti", "crete"), ("patra", "patras"),
            ("hania", "chania"), ("iraklio", "heraklion"),
            ("lefkosia", "nicosia"), ("adrianople", "edirne"),
            ("erzerum", "erzurum"), ("antep", "gaziantep"),
            ("halab", "aleppo"), ("dimashq", "damascus"),
            ("basrah", "basra"), ("arbil", "erbil"),
            ("kerbala", "karbala"), ("esfahan", "isfahan"),
            ("tabreez", "tabriz"), ("meshed", "mashhad"), ("ghom", "qom"),
            ("ahwaz", "ahvaz"), ("jellalabad", "jalalabad"),
            ("peshawur", "peshawar"), ("karachee", "karachi"),
            ("mooltan", "multan"), ("sealkote", "sialkot"),
            ("silhet", "sylhet"), ("pokhra", "pokhara"),
            ("moulmein", "mawlamyine"), ("bassein", "pathein"),
            ("akyab", "sittwe"), ("ayuthaya", "ayutthaya"),
            ("tourane", "danang"), ("viangchan", "vientiane"),
            ("pinang", "penang"), ("melaka", "malacca"),
            ("ujungpandang", "makassar"), ("kharbin", "harbin"),
            ("urumchi", "urumqi"), ("chengtu", "chengdu"),
            ("sian", "xian"), ("loyang", "luoyang"), ("tsinan", "jinan"),
            ("hangchow", "hangzhou"), ("soochow", "suzhou"),
            ("ningpo", "ningbo"), ("wenchow", "wenzhou"),
            ("hofei", "hefei"), ("chengchow", "zhengzhou"),
            ("taihoku", "taipei"), ("takao", "kaohsiung"),
            ("taichu", "taichung"), ("chonju", "jeonju"),
            ("ulanbator", "ulaanbaatar"), ("nursultan", "astana"),
            ("chimkent", "shymkent"), ("aktyubinsk", "aktobe"),
            ("zhambyl", "taraz"), ("semipalatinsk", "semey"),
            ("guryev", "atyrau"), ("kustanay", "kostanay"),
            ("tashkend", "tashkent"), ("samarqand", "samarkand"),
            ("bokhara", "bukhara"), ("andizhan", "andijan"),
            ("ferghana", "fergana"), ("leninabad", "khujand"),
            ("ashkhabad", "asgabat"), ("charjou", "turkmenabat"),
            ("baki", "baku"), ("gandzha", "ganja"),
            ("sumgait", "sumqayit"), ("batum", "batumi"),
            ("leninakan", "gyumri"), ("kirovakan", "vanadzor"),
            ("homyel", "gomel"), ("vitsyebsk", "vitebsk"),
            ("hrodna", "grodno"), ("mahilyow", "mogilev"),
            ("zaporozhye", "zaporizhzhia"), ("nikolayev", "mykolaiv"),
            ("chernigov", "chernihiv"), ("cherkassy", "cherkasy"),
            ("zhitomir", "zhytomyr"), ("rovno", "rivne"),
            ("ternopol", "ternopil"), ("uzhgorod", "uzhhorod"),
            ("kirovograd", "kropyvnytskyi"),
            ("khmelnitsky", "khmelnytskyi"), ("vinnitsa", "vinnytsia"),
            ("novonikolaevsk", "novosibirsk"),
            ("sverdlovsk", "yekaterinburg"), ("kuibyshev", "samara"),
            ("molotov", "perm"), ("ustinov", "izhevsk"),
            ("simbirsk", "ulyanovsk"), ("petrovsk", "makhachkala"),
            ("chkalov", "orenburg"), ("stalinsk", "novokuznetsk"),
            ("vyatka", "kirov"), ("kalinin", "tver"),
            ("archangel", "arkhangelsk"), ("oryol", "orel"),
            ("ordzhonikidze", "vladikavkaz"), ("groznyy", "grozny"),
            ("assuan", "aswan"), ("ismailiya", "ismailia"),
            ("mansura", "mansoura"), ("khartum", "khartoum"),
            ("hargeysa", "hargeisa"), ("kismaayo", "kismayo"),
            ("maramba", "livingstone"), ("umtali", "mutare"),
            ("gwelo", "gweru"), ("quekwe", "kwekwe"),
            ("tamatave", "toamasina"), ("majunga", "mahajanga"),
            ("loanda", "luanda"), ("windhuk", "windhoek"),
            ("coomassie", "kumasi"), ("tombouctou", "timbuktu"),
            ("fortlamy", "ndjamena"), ("alger", "algiers"),
            ("wahran", "oran"), ("qacentina", "constantine"),
            ("susa", "sousse"), ("qayrawan", "kairouan"),
            ("bizerta", "bizerte"), ("tarabulus", "tripoli"),
            ("bengasi", "benghazi"), ("misurata", "misrata"),
            ("tobruch", "tobruk"), ("marrakesh", "marrakech"),
            ("fez", "fes"), ("tanja", "tangier"), ("meknas", "meknes"),
            ("tetuan", "tetouan"), ("elaiun", "laayoune"),
            ("cuzco", "cusco"), ("costermansville", "bukavu"),
            ("luluabourg", "kananga"), ("hrishikesh", "rishikesh"),
            ("futtehpore", "fatehpur"), ("mynpooree", "mainpuri"),
            ("hatras", "hathras"), ("gaziabad", "ghaziabad"),
            ("sooltanpore", "sultanpur"), ("partabgarh", "pratapgarh"),
            ("raibareli", "raebareli"), ("bulrampore", "balrampur"),
            ("bustee", "basti"), ("deorea", "deoria"),
            ("azimgarh", "azamgarh"), ("gazeepore", "ghazipur"),
            ("mirzapoor", "mirzapur"), ("kosambi", "kaushambi"),
            ("pesarat", "pesarattu"), ("chukkuli", "chakkuli"),
            ("masoor", "masur"), ("chowli", "chawli"), ("lobiya", "lobia"),
            ("vaal", "val"), ("hurbhara", "harbhara"),
            ("vutana", "vatana"), ("shreekhand", "shrikhand"),
            ("basundee", "basundi"), ("kulfee", "kulfi"),
            ("kalakund", "kalakand"), ("mathree", "mathri"),
            ("farsun", "farsan"), ("khumun", "khaman"),
            ("chikkee", "chikki"), ("revdee", "revdi"),
            ("patisa", "patisha"), ("karanjee", "karanji"),
            ("ragee", "ragi"), ("nuchnee", "nachni"),
            ("kungnee", "kangni"), ("rajgeera", "rajgira"),
            ("singhura", "singhara"), ("saboodana", "sabudana"),
            ("choora", "chura"), ("bhakree", "bhakri"),
            ("bhatoora", "bhatura"), ("dabelee", "dabeli"),
            ("yomaree", "yomari"), ("chatamaree", "chatamari"),
            ("kwatee", "kwati"), ("sukutee", "sukuti"),
            ("halim", "haleem"), ("kalejee", "kaleji"), ("botee", "boti"),
            ("kulmee", "kalmi"), ("tungdee", "tangdi"),
            ("reshmee", "reshmi"), ("hariyalee", "hariyali"),
            ("afghanee", "afghani"), ("kolambee", "kolambi"),
            ("machlee", "machli"), ("singhee", "singhi"),
            ("putee", "puti"), ("kachkee", "kachki"), ("akoori", "akuri"),
            ("maleedo", "malido"), ("sadhya", "sadya"),
            ("pachchadi", "pachadi"), ("khichadi", "kichadi"),
            ("pulisseree", "pulissery"), ("rasum", "rasam"),
            ("payusum", "payasam"), ("ghugnee", "ghugni"),
            ("makunee", "makuni"), ("faralee", "farali"),
            ("khichoo", "khichu"), ("modaka", "modak"),
            ("satoree", "satori"), ("khaprolee", "khaproli"),
            ("ambolee", "amboli"), ("obattu", "obbattu"),
            ("putharekulu", "pootharekulu"), ("arisa", "ariselu"),
            ("sunnunda", "sunnundalu"), ("bobattu", "bobbatlu"),
            ("baksham", "bakshalu"), ("suyyam", "seeyam"),
            ("pongala", "pongal"), ("sakkara", "sakkarai"),
            ("bajjee", "bajji"), ("omapodee", "omapodi"), ("tur", "toor"),
            ("panir", "paneer"), ("sonpapdi", "soanpapdi"),
            ("chuklee", "chakli"),
            ("cisce", "council for the indian school certificate examinations"),
            ("nata", "national aptitude test in architecture"),
            ("pfc", "power finance corporation limited"),
            ("cpwd", "central public works department"),
            ("nbcc", "national buildings construction corporation limited"),
            ("beml", "bharat earth movers limited"),
            ("moil", "manganese ore india limited"),
            ("aai", "airports authority of india"),
            ("sjvn", "satluj jal vidyut nigam limited"),
            ("thdc", "tehri hydro development corporation limited"),
            ("neepco", "north eastern electric power corporation limited"),
            ("igcar", "indira gandhi centre for atomic research"),
            ("rrcat", "raja ramanna centre for advanced technology"),
            ("vecc", "variable energy cyclotron centre"),
            ("hwb", "heavy water board"),
            ("aerb", "atomic energy regulatory board"),
            ("sgpgi", "sanjay gandhi postgraduate institute of medical sciences"),
            ("ncdc", "national centre for disease control"),
            ("niv", "national institute of virology"),
            ("gic", "general insurance corporation of india"),
            ("hmrl", "hyderabad metro rail limited"),
            ("mmrc", "mumbai metro rail corporation limited"),
            ("nmrc", "noida metro rail corporation limited"),
            ("upmrc", "uttar pradesh metro rail corporation limited"),
            ("jmrc", "jaipur metro rail corporation limited"),
            ("gmrc", "gujarat metro rail corporation limited"),
            ("bmtc", "bengaluru metropolitan transport corporation"),
            ("dtc", "delhi transport corporation"),
            ("msrtc", "maharashtra state road transport corporation"),
            ("gsrtc", "gujarat state road transport corporation"),
            ("rsrtc", "rajasthan state road transport corporation"),
            ("hrtc", "himachal road transport corporation"),
            ("upsrtc", "uttar pradesh state road transport corporation"),
            ("tnstc", "tamil nadu state transport corporation"),
            ("apsrtc", "andhra pradesh state road transport corporation"),
            ("tsrtc", "telangana state road transport corporation"),
            ("osrtc", "odisha state road transport corporation"),
            ("astc", "assam state transport corporation"),
            ("prtc", "pepsu road transport corporation"),
            ("pmpml", "pune mahanagar parivahan mahamandal limited"),
            ("amts", "ahmedabad municipal transport service"),
            ("bescom", "bengaluru electricity supply company limited"),
            ("mescom", "mangalore electricity supply company limited"),
            ("hescom", "hubballi electricity supply company limited"),
            ("gescom", "kalaburagi electricity supply company limited"),
            ("cescom", "chamundeshwari electricity supply corporation limited"),
            ("tangedco", "tamil nadu generation and distribution corporation limited"),
            ("msedcl", "maharashtra state electricity distribution company limited"),
            ("uppcl", "uttar pradesh power corporation limited"),
            ("kseb", "kerala state electricity board limited"),
            ("apdcl", "assam power distribution company limited"),
            ("cesc", "kolkata electric supply corporation limited"),
            ("bses", "mumbai suburban electric supply limited"),
            ("niser", "national institute of science education and research"),
            ("iucaa", "inter university centre for astronomy and astrophysics"),
            ("hbcse", "homi bhabha centre for science education"),
            ("nbri", "national botanical research institute"),
            ("cimap", "central institute of medicinal and aromatic plants"),
            ("neeri", "national environmental engineering research institute"),
            ("nio", "national institute of oceanography"),
            ("igib", "institute of genomics and integrative biology"),
            ("imtech", "institute of microbial technology"),
            ("ihbt", "institute of himalayan bioresource technology"),
            ("iicb", "indian institute of chemical biology"),
            ("iict", "indian institute of chemical technology"),
            ("iip", "indian institute of petroleum"),
            ("immt", "institute of minerals and materials technology"),
            ("nml", "national metallurgical laboratory"),
            ("cgcri", "central glass and ceramic research institute"),
            ("ceeri", "central electronics engineering research institute"),
            ("csio", "central scientific instruments organisation"),
            ("cmeri", "central mechanical engineering research institute"),
            ("ncl", "national chemical laboratory"),
            ("nal", "national aerospace laboratories"),
            ("dlrl", "defence electronics research laboratory"),
            ("drde", "defence research and development establishment"),
            ("irde", "instruments research and development establishment"),
            ("npol", "naval physical and oceanographic laboratory"),
            ("rci", "research centre imarat"),
            ("sspl", "solid state physics laboratory"),
            ("vrde", "vehicles research and development establishment"),
            ("hemrl", "high energy materials research laboratory"),
            ("gtre", "gas turbine research establishment"),
            ("dfrl", "defence food research laboratory"),
            ("inmas", "institute of nuclear medicine and allied sciences"),
            ("pxe", "proof and experimental establishment"),
            ("tbrl", "terminal ballistics research laboratory"),):
        folded = re.sub(rf"\b{short}\b", words, folded)
    for joined, spaced in (
            ("misalpav", "misal pav"), ("meduvada", "medu vada"),
            ("masalavada", "masala vada"), ("dahivada", "dahi vada"),
            ("sambarvada", "sambar vada"), ("aloobonda", "aloo bonda"),
            ("breadpakoda", "bread pakoda"),
            ("paneerpakoda", "paneer pakoda"),
            ("chickenpakoda", "chicken pakoda"),
            ("fishpakoda", "fish pakoda"), ("eggpakoda", "egg pakoda"),
            ("onionpakoda", "onion pakoda"),
            ("palakpakoda", "palak pakoda"),
            ("gobimanchurian", "gobi manchurian"),
            ("paneermanchurian", "paneer manchurian"),
            ("chickenmanchurian", "chicken manchurian"),
            ("vegmanchurian", "vegetarian manchurian"),
            ("manchowsoup", "manchow soup"), ("tomatosoup", "tomato soup"),
            ("mushroomsoup", "mushroom soup"),
            ("chickensoup", "chicken soup"), ("muttonsoup", "mutton soup"),
            ("sweetcornsoup", "sweetcorn soup"),
            ("lemonrasam", "lemon rasam"), ("pepperrasam", "pepper rasam"),
            ("garlicrasam", "garlic rasam"),
            ("tomatorasam", "tomato rasam"), ("jeerarasam", "jeera rasam"),
            ("gingerrasam", "ginger rasam"), ("sevpuri", "sev puri"),
            ("dahipuri", "dahi puri"), ("alootikki", "aloo tikki"),
            ("samosachaat", "samosa chaat"), ("papdichaat", "papdi chaat"),
            ("rajkachori", "raj kachori"), ("bedmipuri", "bedmi puri"),
            ("cholekulche", "chole kulche"),
            ("besanchilla", "besan chilla"), ("ravachilla", "rava chilla"),
            ("paneerchilla", "paneer chilla"),
            ("littichokha", "litti chokha"),
            ("sattuparatha", "sattu paratha"),
            ("aloobhujia", "aloo bhujia"),
            ("coconutladdu", "coconut laddu"), ("ravaladdu", "rava laddu"),
            ("sevkhamani", "sev khamani"), ("usalpav", "usal pav"),
            ("sabudanakhichdi", "sabudana khichdi"),
            ("sabudanavada", "sabudana vada"),
            ("coconutbarfi", "coconut barfi"), ("kajukatli", "kaju katli"),
            ("kajuroll", "kaju roll"), ("pistaroll", "pista roll"),
            ("chocolatebarfi", "chocolate barfi"),
            ("pistabarfi", "pista barfi"), ("besanburfi", "besan burfi"),
            ("godpoli", "god poli"), ("naralpoli", "naral poli"),
            ("tilpoli", "til poli"), ("neerdosa", "neer dosa"),
            ("korirotti", "kori rotti"), ("akkirotti", "akki rotti"),
            ("ragimudde", "ragi mudde"), ("masaladosa", "masala dosa"),
            ("setdosa", "set dosa"), ("ravadosa", "rava dosa"),
            ("oniondosa", "onion dosa"), ("paperdosa", "paper dosa"),
            ("thatteidli", "thatte idli"), ("buttonidli", "button idli"),
            ("miniidli", "mini idli"), ("sambaridli", "sambar idli"),
            ("idlivada", "idli vada"), ("mirchibajji", "mirchi bajji"),
            ("aloobajji", "aloo bajji"), ("onionbajji", "onion bajji"),
            ("breadbajji", "bread bajji"), ("paneerbajji", "paneer bajji"),
            ("chickenbajji", "chicken bajji"), ("fishbajji", "fish bajji"),
            ("eggbajji", "egg bajji"), ("gobibajji", "gobi bajji"),
            ("potatobajji", "potato bajji"),
            ("waterbottle", "water bottle"), ("schoolbag", "school bag"),
            ("laptopbag", "laptop bag"), ("handbag", "hand bag"),
            ("keyring", "key ring"), ("doorlock", "door lock"),
            ("padlock", "pad lock"), ("maingate", "main gate"),
            ("frontdoor", "front door"), ("backdoor", "back door"),
            ("livingroom", "living room"), ("diningroom", "dining room"),
            ("drawingroom", "drawing room"), ("busstop", "bus stop"),
            ("railwaystation", "railway station"),
            ("policestation", "police station"),
            ("firestation", "fire station"), ("postoffice", "post office"),
            ("headoffice", "head office"),
            ("branchoffice", "branch office"),
            ("homeoffice", "home office"), ("toolkit", "tool kit"),
            ("sewingkit", "sewing kit"), ("makeupkit", "makeup kit"),
            ("travelkit", "travel kit"), ("emergencykit", "emergency kit"),
            ("cricketkit", "cricket kit"), ("skincare", "skin care"),
            ("haircare", "hair care"), ("nailcare", "nail care"),
            ("bodycare", "body care"), ("oralcare", "oral care"),
            ("eyecare", "eye care"), ("footcare", "foot care"),
            ("handcare", "hand care"), ("facecare", "face care"),
            ("neurosciences", "neuro sciences"),):
        folded = re.sub(rf"\b{joined}\b", spaced, folded)
    # P50-EXTRACT: renamed places continued, food/
    # ingredient transliterations, Indian everyday
    # acronyms and joined compounds fold as
    # presentation — still normalized, never exact;
    # a different city, and a fashion-institute
    # phrase for a design-institute quote, still
    # prove nothing. A dropped PSU "Limited" after
    # an organisation word is presentation too.
    for short, words in (
            ("center", "centre"), ("centers", "centres"),
            ("organization", "organisation"),
            ("fertilizer", "fertiliser"),
            ("fertilizers", "fertilisers"), ("ashgabat", "asgabat"),
            ("kowno", "kaunas"), ("dorpat", "tartu"), ("abo", "turku"),
            ("salonica", "thessaloniki"), ("brusa", "bursa"),
            ("beyrouth", "beirut"), ("iskandariya", "alexandria"),
            ("keijo", "seoul"), ("heijo", "pyongyang"),
            ("chemulpo", "incheon"), ("lanchow", "lanzhou"),
            ("yunnanfu", "kunming"), ("vizagapatam", "visakhapatnam"),
            ("masulipatam", "machilipatnam"),
            ("wagadugu", "ouagadougou"), ("lemberg", "lviv"),
            ("czernowitz", "chernivtsi"), ("ungvar", "uzhhorod"),
            ("munkacs", "mukachevo"), ("nikolaev", "mykolaiv"),
            ("almaata", "almaty"), ("mewat", "nuh"),
            ("chikmagalur", "chikkamagaluru"),
            ("badagara", "vadakara"), ("conjeeveram", "kanchipuram"),
            ("mahabalipuram", "mamallapuram"),
            ("rameswaram", "rameshwaram"),
            ("mahbubnagar", "mahabubnagar"), ("amraoti", "amravati"),
            ("chanda", "chandrapur"), ("koil", "aligarh"),
            ("brindaban", "vrindavan"), ("itwa", "etawah"),
            ("shahjehanpur", "shahjahanpur"),
            ("seharunpoor", "saharanpur"), ("badaon", "budaun"),
            ("pilleebheet", "pilibhit"), ("hurdoi", "hardoi"),
            ("barabunkee", "barabanki"), ("byraich", "bahraich"),
            ("gondah", "gonda"), ("bullia", "ballia"),
            ("jounpore", "jaunpur"), ("mozufferpore", "muzaffarpur"),
            ("purneah", "purnia"), ("chupra", "chhapra"),
            ("betteeah", "bettiah"), ("moteeharee", "motihari"),
            ("sewan", "siwan"), ("ranchee", "ranchi"),
            ("hazareebaugh", "hazaribagh"), ("girideeh", "giridih"),
            ("baidyanath", "deoghar"), ("doomka", "dumka"),
            ("chyebassa", "chaibasa"), ("medininagar", "daltonganj"),
            ("chuttra", "chatra"), ("goddah", "godda"),
            ("sahebganj", "sahibganj"), ("pakour", "pakur"),
            ("goumla", "gumla"), ("khoontee", "khunti"),
            ("katak", "cuttack"), ("bhubaneshwar", "bhubaneswar"),
            ("bhudruck", "bhadrak"), ("khurda", "khordha"),
            ("kandhamal", "phulbani"), ("baudh", "boudh"),
            ("subarnapur", "sonepur"), ("nowrangpur", "nabarangpur"),
            ("parlakimedi", "paralakhemundi"), ("jorehaut", "jorhat"),
            ("tezpore", "tezpur"), ("dhoobree", "dhubri"),
            ("gowalpara", "goalpara"), ("burpettah", "barpeta"),
            ("munguldai", "mangaldai"), ("sribhumi", "karimganj"),
            ("golaghaut", "golaghat"), ("tinsookia", "tinsukia"),
            ("lungleh", "lunglei"), ("oodeypore", "udaipur"),
            ("bickaneer", "bikaner"), ("seekur", "sikar"),
            ("jhunjhnoo", "jhunjhunu"), ("chooroo", "churu"),
            ("nagore", "nagaur"), ("barmere", "barmer"),
            ("bheelwara", "bhilwara"), ("chittore", "chittorgarh"),
            ("doongurpore", "dungarpur"), ("banswarra", "banswara"),
            ("boondee", "bundi"), ("doosa", "dausa"),
            ("kerowlee", "karauli"), ("dholpore", "dholpur"),
            ("soorat", "surat"), ("rajkote", "rajkot"),
            ("joonaghur", "junagadh"), ("nuddead", "nadiad"),
            ("bulsar", "valsad"), ("nowsaree", "navsari"),
            ("porbunder", "porbandar"), ("morvee", "morbi"),
            ("wadhwan", "surendranagar"), ("mahesana", "mehsana"),
            ("pahlunpore", "palanpur"), ("bhooj", "bhuj"),
            ("verawul", "veraval"), ("dohad", "dahod"),
            ("eedur", "idar"), ("radhunpore", "radhanpur"),
            ("umrellee", "amreli"), ("furreedabad", "faridabad"),
            ("paneeput", "panipat"), ("kurnaul", "karnal"),
            ("bhewanee", "bhiwani"), ("jeend", "jind"),
            ("kythal", "kaithal"), ("rewaree", "rewari"),
            ("pulwul", "palwal"), ("loodhiana", "ludhiana"),
            ("umritsur", "amritsar"), ("hooshiarpore", "hoshiarpur"),
            ("puthankote", "pathankot"), ("mogah", "moga"),
            ("abohur", "abohar"), ("khunnah", "khanna"),
            ("phugwara", "phagwara"), ("mooktsur", "muktsar"),
            ("burnala", "barnala"), ("rajpoora", "rajpura"),
            ("kuppoorthulla", "kapurthala"), ("sungroor", "sangrur"),
            ("ferozepore", "firozpur"), ("fureedkote", "faridkot"),
            ("goordaspore", "gurdaspur"), ("ropar", "rupnagar"),
            ("dharmsala", "dharamshala"), ("koolloo", "kullu"),
            ("munalee", "manali"), ("bilaspore", "bilaspur"),
            ("chumba", "chamba"), ("pulampore", "palampur"),
            ("nahun", "nahan"), ("buddee", "baddi"),
            ("nulaghur", "nalagarh"), ("kussowlee", "kasauli"),
            ("hurdwar", "haridwar"), ("huldwanee", "haldwani"),
            ("kasheepore", "kashipur"), ("roodurpore", "rudrapur"),
            ("kotdwara", "kotdwar"), ("pithoragurh", "pithoragarh"),
            ("ulmore", "almora"), ("raneekhet", "ranikhet"),
            ("mussooree", "mussoorie"), ("powree", "pauri"),
            ("chumolee", "chamoli"), ("ooturkashi", "uttarkashi"),
            ("tehree", "tehri"), ("bageshur", "bageshwar"),
            ("chumpawut", "champawat"),
            ("roodurprayag", "rudraprayag"),
            ("jyotirmath", "joshimath"), ("budrinath", "badrinath"),
            ("gungotree", "gangotri"), ("jamnotri", "yamunotri"),
            ("serinagur", "srinagar"), ("jummoo", "jammu"),
            ("baramula", "baramulla"), ("sopoor", "sopore"),
            ("oodumpore", "udhampur"), ("kuthua", "kathua"),
            ("rajouree", "rajouri"), ("gantok", "gangtok"),
            ("namchee", "namchi"), ("geyzing", "gyalshing"),
            ("agartallah", "agartala"), ("kailasahar", "kailashahar"),
            ("kioto", "kyoto"), ("oosaka", "osaka"), ("koobe", "kobe"),
            ("hukuoka", "fukuoka"), ("hirosima", "hiroshima"),
            ("maynila", "manila"), ("sebu", "cebu"),
            ("dabaw", "davao"), ("bakolod", "bacolod"),
            ("kagayan", "cagayan"), ("samboanga", "zamboanga"),
            ("bagyo", "baguio"), ("bigan", "vigan"),
            ("lawag", "laoag"), ("tugegarao", "tuguegarao"),
            ("legaspi", "legazpi"), ("takloban", "tacloban"),
            ("kutabato", "cotabato"), ("krungthep", "bangkok"),
            ("jesselton", "kotakinabalu"), ("hollandia", "jayapura"),
            ("amboina", "ambon"), ("cheribon", "cirebon"),
            ("soekaboemi", "sukabumi"), ("buitenzorg", "bogor"),
            ("solo", "surakarta"), ("madioen", "madiun"),
            ("modjokerto", "mojokerto"), ("pasoeroean", "pasuruan"),
            ("banjoewangi", "banyuwangi"), ("djember", "jember"),
            ("poerwokerto", "purwokerto"), ("tjilatjap", "cilacap"),
            ("koedoes", "kudus"), ("djapara", "jepara"),
            ("bodjonegoro", "bojonegoro"), ("grissee", "gresik"),
            ("sidoardjo", "sidoarjo"), ("soemenep", "sumenep"),
            ("uthappam", "uttapam"), ("kolukattai", "kozhukattai"),
            ("soondal", "sundal"), ("jalebee", "jalebi"),
            ("chumchum", "chamcham"), ("pantuya", "pantua"),
            ("lyangcha", "langcha"), ("khajja", "khaja"),
            ("anarasa", "anarsa"), ("shankarpali", "shankarapali"),
            ("thepala", "thepla"), ("dhokala", "dhokla"),
            ("handwa", "handvo"), ("pathra", "patra"),
            ("chhola", "chole"), ("erisery", "erissery"),
            ("porial", "poriyal"), ("lasi", "lassi"),
            ("kokam", "kokum"), ("amras", "aamras"),
            ("badusha", "balushahi"), ("ghevar", "ghewar"),
            ("feeni", "pheni"), ("bisibelabath", "bisibelebath"),
            ("puliyodharai", "puliyogare"), ("sevvai", "sevai"),
            ("venpongala", "venpongal"), ("kesaree", "kesari"),
            ("kushka", "kuska"), ("chettinadu", "chettinad"),
            ("malpoa", "malpua"), ("thekwa", "thekua"),
            ("littee", "litti"), ("kaaju", "kaju"),
            ("badaam", "badam"), ("pistah", "pista"),
            ("akhroat", "akhrot"), ("kishmis", "kishmish"),
            ("khajur", "khajoor"), ("anjir", "anjeer"),
            ("nariyel", "nariyal"), ("imlee", "imli"),
            ("heeng", "hing"), ("huldi", "haldi"),
            ("mirchee", "mirchi"), ("adraq", "adrak"),
            ("lahsun", "lehsun"), ("tamaatar", "tamatar"),
            ("aalu", "aloo"), ("bhindee", "bhindi"),
            ("baigan", "baingan"), ("kareela", "karela"),
            ("louki", "lauki"), ("toree", "tori"),
            ("parval", "parwal"), ("kaddoo", "kaddu"),
            ("muttar", "matar"), ("paalak", "palak"),
            ("methee", "methi"), ("bathuwa", "bathua"),
            ("chaulaee", "chaulai"), ("kulfaa", "kulfa"),
            ("arbee", "arbi"), ("zimikand", "jimikand"),
            ("sooran", "suran"), ("shakarkandi", "shakarkand"),
            ("magaj", "magaz"), ("alsee", "alsi"),
            ("ajwaiin", "ajwain"), ("sauf", "saunf"),
            ("ilaichi", "elaichi"), ("lavang", "laung"),
            ("dalcheenee", "dalchini"), ("tejpat", "tejpatta"),
            ("jaifal", "jaiphal"), ("jaavitri", "javitri"),
            ("keshar", "kesar"), ("gulaab", "gulab"),
            ("kevda", "kewra"), ("misri", "mishri"), ("boora", "bura"),
            ("gud", "gur"), ("khandsaree", "khandsari"),
            ("batasa", "batasha"), ("rewri", "revdi"),
            ("gachak", "gajak"), ("tilkuta", "tilkut"),
            ("amitti", "imarti"), ("rabdee", "rabri"),
            ("malaee", "malai"), ("chhana", "chenna"),
            ("gulabjaman", "gulab jamun"), ("kalajaman", "kala jamun"),
            ("rasmalaee", "ras malai"),
            ("nid", "national institute of design"),
            ("srfti", "satyajit ray film and television institute"),
            ("iimc", "indian institute of mass communication"),
            ("bhu", "varanasi hindu university"),
            ("amu", "aligarh muslim university"),
            ("jnu", "jawaharlal nehru university"),
            ("emrs", "eklavya model residential schools"),
            ("scert", "state council of educational research and training"),
            ("iocl", "indian oil corporation"),
            ("bpcl", "bharat petroleum corporation"),
            ("hpcl", "hindustan petroleum corporation"),
            ("cpcl", "chennai petroleum corporation"),
            ("nrl", "numaligarh refinery"),
            ("bcpl", "brahmaputra cracker and polymer"),
            ("hocl", "hindustan organic chemicals"),
            ("rcf", "rashtriya chemicals and fertilisers"),
            ("mfl", "chennai fertilisers"),
            ("kribhco", "krishak bharati cooperative"),
            ("iffco", "indian farmers fertiliser cooperative"),
            ("nafed", "national agricultural cooperative marketing federation"),
            ("trifed", "tribal cooperative marketing development federation"),
            ("kvic", "khadi and village industries commission"),
            ("nsic", "national small industries corporation"),
            ("ifsca", "international financial services centres authority"),
            ("tdsat", "telecom disputes settlement and appellate tribunal"),
            ("cerc", "central electricity regulatory commission"),
            ("pngrb", "petroleum and natural gas regulatory board"),
            ("bdl", "bharat dynamics"),
            ("mdl", "mazagon dock shipbuilders"),
            ("gsl", "goa shipyard"), ("hsl", "hindustan shipyard"),
            ("midhani", "mishra dhatu nigam"),
            ("bsnl", "bharat sanchar nigam"),
            ("mtnl", "mahanagar telephone nigam"),
            ("tcil", "telecommunications consultants india"),
            ("railtel", "rail tel corporation of india"),
            ("rvnl", "rail vikas nigam"),
            ("concor", "container corporation of india"),
            ("nhsrcl", "national high speed rail corporation"),
            ("nhidcl", "national highways and infrastructure development corporation"),
            ("bcas", "bureau of civil aviation security"),
            ("ssb", "sashastra seema bal"),
            ("spg", "special protection group"),
            ("ntro", "national technical research organisation"),
            ("natgrid", "national intelligence grid"),
            ("certin", "indian computer emergency response team"),
            ("sctimst", "sree chitra tirunal institute for medical sciences and technology"),
            ("ilbs", "institute of liver and biliary sciences"),
            ("lhmc", "lady hardinge medical college"),
            ("mamc", "maulana azad medical college"),
            ("ucms", "university college of medical sciences"),
            ("vmmc", "vardhman mahavir medical college"),
            ("sdsc", "satish dhawan space centre"),
            ("ursc", "u r rao satellite centre"),
            ("iirs", "indian institute of remote sensing"),
            ("narl", "national atmospheric research laboratory"),
            ("iist", "indian institute of space science and technology"),
            ("nsil", "newspace india"),
            ("cssri", "central soil salinity research institute"),
            ("crida", "central research institute for dryland agriculture"),
            ("icrisat", "international crops research institute for the semi arid tropics"),
            ("cimmyt", "international maize and wheat improvement center"),
            ("irri", "international rice research institute"),
            ("cgiar", "consultative group on international agricultural research"),
            # P51-EXTRACT-RAG: renamed places continued,
            # food/ingredient transliterations and Indian
            # everyday acronyms fold as presentation -
            # still normalized, never exact; a different
            # city and a biotechnology-department phrase
            # for a benefit-transfer quote still prove
            # nothing.
            ("sanchee", "sanchi"), ("oorchha", "orchha"),
            ("oojein", "ujjain"), ("baitool", "betul"),
            ("seonee", "seoni"), ("mundlah", "mandla"),
            ("punnah", "panna"), ("sutna", "satna"), ("rewah", "rewa"),
            ("seedhee", "sidhi"), ("rypoor", "raipur"), ("doorg", "durg"),
            ("jugdalpore", "jagdalpur"), ("dantewara", "dantewada"),
            ("sanglee", "sangli"), ("rutnagiri", "ratnagiri"),
            ("tanna", "thane"), ("nandair", "nanded"), ("latoor", "latur"),
            ("parbhanee", "parbhani"), ("jalnah", "jalna"),
            ("wurdha", "wardha"), ("bhundara", "bhandara"),
            ("chitaldroog", "chitradurga"), ("colar", "kolar"),
            ("raichoor", "raichur"), ("beeder", "bidar"),
            ("gudduk", "gadag"), ("cassergode", "kasaragod"),
            ("comorin", "kanyakumari"), ("bezawada", "vijayawada"),
            ("guntoor", "guntur"), ("ellore", "eluru"),
            ("karimnugur", "karimnagar"), ("doorgapore", "durgapur"),
            ("asansole", "asansol"), ("khurrugpore", "kharagpur"),
            ("kishnagar", "krishnanagar"), ("bancoora", "bankura"),
            ("purolia", "purulia"), ("kochbihar", "coochbehar"),
            ("deebroogurh", "dibrugarh"), ("khoolna", "khulna"),
            ("kurrachee", "karachi"), ("lyallpur", "faisalabad"),
            ("rawalpindee", "rawalpindi"), ("ispahan", "isfahan"),
            ("tauris", "tabriz"), ("kirman", "kerman"),
            ("bussora", "basra"), ("kerkuk", "kirkuk"),
            ("caesarea", "kayseri"), ("gizeh", "giza"),
            ("luksor", "luxor"), ("saigon", "hochiminh"),
            ("ayudhya", "ayutthaya"), ("dnepropetrovsk", "dnipro"),
            ("christianiya", "oslo"), ("caerdydd", "cardiff"),
            ("donostia", "sansebastian"), ("iraklion", "heraklion"),
            ("ostrau", "ostrava"), ("kassa", "kosice"),
            ("constanza", "constanta"), ("sofiya", "sofia"),
            ("neusatz", "novisad"), ("nish", "nis"), ("skoplje", "skopje"),
            ("marburg", "maribor"), ("tirane", "tirana"),
            ("prishtina", "pristina"), ("mombassa", "mombasa"),
            ("usumbura", "bujumbura"), ("lourencomarques", "maputo"),
            ("tanger", "tangier"), ("manaos", "manaus"),
            ("otautahi", "christchurch"), ("otepoti", "dunedin"),
            ("kirikiriroa", "hamilton"), ("seepree", "shivpuri"),
            ("goona", "guna"), ("duteea", "datia"),
            ("teekumgurh", "tikamgarh"), ("chutterpore", "chhatarpur"),
            ("chindwara", "chhindwara"), ("nursingpore", "narsinghpur"),
            ("hurdah", "harda"), ("kundwa", "khandwa"),
            ("burwanee", "barwani"), ("jhabooa", "jhabua"),
            ("mundisore", "mandsaur"), ("shujapore", "shajapur"),
            ("rajgurh", "rajgarh"), ("ryseen", "raisen"),
            ("oomaria", "umaria"), ("gurchirolee", "gadchiroli"),
            ("hingolee", "hingoli"), ("palghur", "palghar"),
            ("dhoolia", "dhule"), ("booldana", "buldhana"),
            ("eotmal", "yavatmal"), ("ahmadabad", "ahmedabad"),
            ("anund", "anand"), ("wapee", "vapi"), ("kaira", "kheda"),
            ("puttun", "patan"), ("ulwur", "alwar"),
            ("kishengurh", "kishangarh"), ("byawur", "beawar"),
            ("serohi", "sirohi"), ("pratapgurh", "pratapgarh"),
            ("jhalawur", "jhalawar"), ("madhopore", "sawaimadhopur"),
            ("hanumangurh", "hanumangarh"),
            ("ganganagar", "sriganganagar"),
            ("chotaudepur", "chhotaudaipur"), ("khichudi", "khichdi"),
            ("chapathi", "chapati"), ("kulchaa", "kulcha"),
            ("paniyaaram", "paniyaram"), ("aadai", "adai"),
            ("upama", "upma"), ("pohaa", "poha"), ("khandavi", "khandvi"),
            ("chakali", "chakli"), ("muruku", "murukku"),
            ("kachodi", "kachori"), ("ladoo", "laddu"),
            ("karaji", "karanji"), ("ghi", "ghee"), ("neembu", "nimbu"),
            ("santara", "santra"), ("mosambi", "mausambi"),
            ("annanas", "ananas"), ("papeeta", "papita"),
            ("tarbuj", "tarbooz"), ("kharbuja", "kharbooja"),
            ("kelaa", "kela"), ("nashpatee", "nashpati"),
            ("amrud", "amrood"), ("chiku", "chikoo"), ("anaar", "anar"),
            ("jamoon", "jamun"), ("katahal", "kathal"),
            ("kundroo", "kundru"), ("bajraa", "bajra"),
            ("makkee", "makki"), ("gehoon", "gehu"),
            ("kalonjee", "kalonji"), ("pudeena", "pudina"),
            ("murgee", "murgi"), ("machhli", "machli"),
            ("jheenga", "jhinga"), ("kekdaa", "kekda"), ("andaa", "anda"),
            ("paaya", "paya"), ("payasama", "payasam"),
            ("modakam", "modak"), ("pitha", "pithe"), ("rotti", "roti"),
            ("thorana", "thoran"), ("olana", "olan"),
            ("pachadee", "pachadi"), ("puttoo", "puttu"),
            ("pesaratto", "pesarattu"), ("fafdaa", "fafda"),
            ("thattaee", "thattai"), ("samosaa", "samosa"),
            ("kalakanda", "kalakand"), ("amrakhanda", "amrakhand"),
            ("patisapta", "patishapta"), ("shimlamirchi", "shimlamirch"),
            ("daliya", "dalia"), ("aata", "atta"), ("chiraa", "chira"),
            ("moori", "muri"), ("chhachh", "chaach"), ("tila", "til"),
            ("dicgc", "deposit insurance and credit guarantee corporation"),
            ("ecgc", "export credit guarantee corporation"),
            ("pgcil", "power grid corporation of india"),
            ("aptel", "appellate tribunal for electricity"),
            ("cea", "central electricity authority"),
            ("mnre", "ministry of new and renewable energy"),
            ("seci", "solar energy corporation of india"),
            ("eil", "engineers india"), ("igl", "indraprastha gas"),
            ("mgl", "mahanagar gas"),
            ("ppac", "petroleum planning and analysis cell"),
            ("dgh", "directorate general of hydrocarbons"),
            ("cil", "coal india"),
            ("sccl", "singareni collieries company"),
            ("rinl", "rashtriya ispat nigam"), ("hzl", "hindustan zinc"),
            ("kiocl", "kudremukh iron ore company"),
            ("mecl", "mineral exploration and consultancy"),
            ("nwda", "national water development agency"),
            ("mrvc", "mumbai railway vikas corporation"),
            ("csl", "kochi shipyard"),
            ("niacl", "new india assurance company"),
            ("oicl", "oriental insurance company"),
            ("uiic", "united india insurance company"),
            ("nfra", "national financial reporting authority"),
            ("icmai", "institute of cost accountants of india"),
            ("cife", "central institute of fisheries education"),
            ("ctcri", "central tuber crops research institute"),
            ("iihr", "indian institute of horticultural research"),
            ("iisr", "indian institute of sugar cane research"),
            ("iipr", "indian institute of pulses research"),
            ("iimr", "indian institute of millets research"),
            ("igfri", "indian grassland and fodder research institute"),
            ("cazri", "central arid zone research institute"),
            ("nbpgr", "national bureau of plant genetic resources"),
            ("nbair", "national bureau of agricultural insect resources"),
            ("naco", "national aids control organisation"),
            ("idsp", "integrated disease surveillance programme"),
            ("cdsco", "central drugs standard control organisation"),
            ("niper", "national institute of pharmaceutical education and research"),
            ("ccrh", "central council for research in homoeopathy"),
            ("ccrum", "central council for research in unani medicine"),
            ("ccrs", "central council for research in siddha"),
            ("ccryn", "central council for research in yoga and naturopathy"),
            ("dbt", "direct benefit transfer"),
            ("dsir", "department of scientific and industrial research"),
            ("ncpor", "national centre for polar and ocean research"),
            ("ncmrwf", "national centre for medium range weather forecasting"),
            ("hsfc", "human space flight centre"),
            ("istrac", "indian space research organisation telemetry tracking and command network"),
            ("kgmu", "king george medical university"),
            ):
        folded = re.sub(rf"\b{short}\b", words, folded)
    folded = re.sub(
        r"\b(company|corporation|nigam|board|shipbuilders)"
        r" limited\b", r"\1", folded)
    for joined, spaced in (
            ("washingpowder", "washing powder"),
            ("dishsoap", "dish soap"),
            ("floorcleaner", "floor cleaner"),
            ("toiletcleaner", "toilet cleaner"),
            ("roomfreshener", "room freshener"),
            ("mosquitocoil", "mosquito coil"),
            ("mosquitorepellent", "mosquito repellent"),
            ("incensestick", "incense stick"),
            ("cottonbud", "cotton bud"), ("hairclip", "hair clip"),
            ("hairband", "hair band"), ("nailfile", "nail file"),
            ("kitchentowel", "kitchen towel"),
            ("dustcloth", "dust cloth"), ("mopstick", "mop stick"),
            ("dustpan", "dust pan"), ("garbagebin", "garbage bin"),
            ("wastebin", "waste bin"), ("waterjug", "water jug"),
            ("steelbottle", "steel bottle"), ("lunchbag", "lunch bag"),
            ("schooluniform", "school uniform"),
            ("sportsshoes", "sports shoes"),
            ("runningshoes", "running shoes"),
            ("formalshirt", "formal shirt"),
            ("cottonshirt", "cotton shirt"),
            ("silksaree", "silk saree"),
            ("weddingcard", "wedding card"),
            ("birthdaycake", "birthday cake"),
            ("chocolatecake", "chocolate cake"),
            ("fruitcake", "fruit cake"), ("teacup", "tea cup"),
            ("coffeemug", "coffee mug"), ("waterglass", "water glass"),
            ("steelplate", "steel plate"),
            ("dinnerplate", "dinner plate"),
            ("servingspoon", "serving spoon"),
            ("tablespoon", "table spoon"), ("teaspoon", "tea spoon"),
            ("soupspoon", "soup spoon"), ("idlimaker", "idli maker"),
            ("dosatawa", "dosa tawa"), ("ironbox", "iron box"),
            ("steamiron", "steam iron"),
            ("hairstraightener", "hair straightener"),
            ("electricshaver", "electric shaver"),
            ("mobilestand", "mobile stand"),
            ("laptopstand", "laptop stand"),
            ("keyboardcover", "keyboard cover"),
            ("earphonecase", "earphone case"),
            ("chargingpoint", "charging point"),
            ("powersocket", "power socket"),
            ("extensioncord", "extension cord"),
            ("inverterbattery", "inverter battery"),
            ("solarlight", "solar light"),
            ("ceilinglight", "ceiling light"),
            ("wallclock", "wall clock"), ("alarmclock", "alarm clock"),
            ("fitnessband", "fitness band"),
            ("sugartest", "sugar test"),
            ("pregnancytest", "pregnancy test"),
            ("examhall", "exam hall"), ("answerbook", "answer book"),
            ("roughbook", "rough book"),
            ("drawingsheet", "drawing sheet"),
            ("chartpaper", "chart paper"),
            ("graphpaper", "graph paper"),
            ("brownpaper", "brown paper"),
            ("carbonpaper", "carbon paper"),
            ("tissuepaper", "tissue paper"),
            ("toiletpaper", "toilet paper"),
            ("magazinerack", "magazine rack"),
            ("studytable", "study table"),
            ("computertable", "computer table"),
            ("diningtable", "dining table"),
            ("sidetable", "side table"),
            ("dressingtable", "dressing table"),
            ("coffeetable", "coffee table"), ("teatable", "tea table"),
            ("officechair", "office chair"),
            ("plasticchair", "plastic chair"),
            ("woodenchair", "wooden chair"), ("sofaset", "sofa set"),
            ("blanketcover", "blanket cover"),
            ("curtainrod", "curtain rod"),
            ("doorcurtain", "door curtain"),
            ("windowcurtain", "window curtain"),
            ("mosquitonet", "mosquito net"), ("busstand", "bus stand"),
            ("busdepot", "bus depot"), ("autostand", "auto stand"),
            ("taxistand", "taxi stand"),
            ("metrostation", "metro station"),
            ("airportterminal", "airport terminal"),
            ("boardinggate", "boarding gate"),
            ("luggagebag", "luggage bag"),
            ("trolleybag", "trolley bag"), ("duffelbag", "duffel bag"),
            ("waistbag", "waist bag"), ("moneypurse", "money purse"),
            ("coinpurse", "coin purse"), ("cardholder", "card holder"),
            ("keyholder", "key holder"), ("penstand", "pen stand"),
            ("mobileholder", "mobile holder"),
            ("bottleholder", "bottle holder"),
            ("soapdish", "soap dish"), ("towelrod", "towel rod"),
            ("towelring", "towel ring"),
            ("tomatosauce", "tomato sauce"),
            ("chillisauce", "chilli sauce"),
            ("soyasauce", "soya sauce"), ("cookingoil", "cooking oil"),
            ("sunfloweroil", "sunflower oil"),
            ("groundnutoil", "groundnut oil"),
            ("sesameoil", "sesame oil"), ("oliveoil", "olive oil"),
            ("castoroil", "castor oil"), ("almondoil", "almond oil"),
            ("teapowder", "tea powder"),
            ("coffeepowder", "coffee powder"),
            ("milkpowder", "milk powder"),
            ("proteinpowder", "protein powder"),
            ("turmericpowder", "turmeric powder"),
            ("chillipowder", "chilli powder"),
            ("corianderpowder", "coriander powder"),
            ("cuminpowder", "cumin powder"),
            ("blackpepper", "black pepper"),
            ("whitepepper", "white pepper"), ("bayleaf", "bay leaf"),
            ("curryleaf", "curry leaf"), ("mintleaf", "mint leaf"),
            ("corianderleaf", "coriander leaf"),
            ("bananaleaf", "banana leaf"),
            ("mangojuice", "mango juice"),
            ("orangejuice", "orange juice"),
            ("applejuice", "apple juice"),
            ("grapejuice", "grape juice"),
            ("lemonjuice", "lemon juice"),
            ("coconutmilk", "coconut milk"),
            ("almondmilk", "almond milk"), ("soyamilk", "soya milk"),
            ("oatmilk", "oat milk"), ("tamarindrice", "tamarind rice"),
            ("vegetablerice", "vegetable rice"),
            ("eggrice", "egg rice"), ("chickenrice", "chicken rice"),
            ("prawnfry", "prawn fry"), ("crabcurry", "crab curry"),
            ("eggroast", "egg roast"),
            ("chickenroast", "chicken roast"),
            ("muttonroast", "mutton roast"),
            ("fishmolee", "fish molee"),
            # P51-EXTRACT-RAG: joined compounds fold as
            # presentation, like the families above; the
            # spaced form uses the already-folded word
            # (biriyani/daal/vegetarian/pine apple) so it
            # meets the folded source, like khichdi/kochi
            # in the acronym/place list above.
            ("schoolshoes", "school shoes"),
            ("leathershoes", "leather shoes"),
            ("canvasshoes", "canvas shoes"), ("sportsbag", "sports bag"),
            ("gymbag", "gym bag"), ("travelpillow", "travel pillow"),
            ("neckpillow", "neck pillow"), ("eyemask", "eye mask"),
            ("earplugs", "ear plugs"), ("airpurifier", "air purifier"),
            ("roomheater", "room heater"), ("watergeyser", "water geyser"),
            ("gasgeyser", "gas geyser"), ("solarcooker", "solar cooker"),
            ("pressurepan", "pressure pan"), ("fryingpan", "frying pan"),
            ("tawapan", "tawa pan"), ("kadaipan", "kadai pan"),
            ("mixerjar", "mixer jar"), ("blenderjar", "blender jar"),
            ("juicejar", "juice jar"), ("spicejar", "spice jar"),
            ("cookiejar", "cookie jar"), ("jamjar", "jam jar"),
            ("picklejar", "pickle jar"), ("glassjar", "glass jar"),
            ("steelglass", "steel glass"),
            ("copperbottle", "copper bottle"),
            ("plasticbottle", "plastic bottle"),
            ("glassbottle", "glass bottle"), ("milkbottle", "milk bottle"),
            ("feedingbottle", "feeding bottle"), ("hotwater", "hot water"),
            ("coldwater", "cold water"),
            ("drinkingwater", "drinking water"),
            ("mineralwater", "mineral water"), ("sodawater", "soda water"),
            ("rosewater", "rose water"), ("lemonwater", "lemon water"),
            ("buttermilkglass", "butter milk glass"),
            ("vegbiryani", "vegetarian biriyani"),
            ("chickenbiryani", "chicken biriyani"),
            ("muttonbiryani", "mutton biriyani"),
            ("eggbiryani", "egg biriyani"),
            ("prawnbiryani", "prawn biriyani"),
            ("fishbiryani", "fish biriyani"),
            ("hyderabadibiryani", "hyderabadi biriyani"),
            ("masalachai", "masala chai"), ("gingerchai", "ginger chai"),
            ("elaichichai", "elaichi chai"), ("tulsichai", "tulsi chai"),
            ("lemonchai", "lemon chai"), ("honeylemon", "honey lemon"),
            ("hotchocolate", "hot chocolate"), ("colddrink", "cold drink"),
            ("softdrink", "soft drink"), ("energydrink", "energy drink"),
            ("fruitjuice", "fruit juice"), ("mixedjuice", "mixed juice"),
            ("pineapplejuice", "pine apple juice"),
            ("watermelonjuice", "water melon juice"),
            ("pomegranatejuice", "pomegranate juice"),
            ("carrotjuice", "carrot juice"),
            ("beetrootjuice", "beet root juice"),
            ("sugarcanejuice", "sugar cane juice"),
            ("butternaan", "butter naan"), ("garlicnaan", "garlic naan"),
            ("cheesenaan", "cheese naan"), ("plainnaan", "plain naan"),
            ("tandooriroti", "tandoori roti"),
            ("rumaliroti", "rumali roti"), ("missiroti", "missi roti"),
            ("bajraroti", "bajra roti"), ("jowarroti", "jowar roti"),
            ("makkiroti", "makki roti"), ("ragiroti", "ragi roti"),
            ("wheatflour", "wheat flour"), ("riceflour", "rice flour"),
            ("besanflour", "besan flour"), ("maidaflour", "maida flour"),
            ("attaflour", "atta flour"), ("ragiflour", "ragi flour"),
            ("jowarflour", "jowar flour"), ("bajraflour", "bajra flour"),
            ("cornflour", "corn flour"), ("oatflour", "oat flour"),
            ("almondflour", "almond flour"),
            ("coconutflour", "coconut flour"), ("soyaflour", "soya flour"),
            ("gramflour", "gram flour"), ("uraddal", "urad daal"),
            ("moongdal", "moong daal"), ("masoordal", "masoor daal"),
            ("toordal", "toor daal"), ("arhardal", "arhar daal"),
            ("chanadal", "chana daal"), ("kalachana", "kala chana"),
            ("kabulichana", "kabuli chana"), ("rajmacurry", "rajma curry"),
            ("cholecurry", "chole curry"), ("aloocurry", "aloo curry"),
            ("gobicurry", "gobi curry"), ("bhindicurry", "bhindi curry"),
            ("baingancurry", "baingan curry"),
            ("karelacurry", "karela curry"), ("laukicurry", "lauki curry"),
            ("mushroomcurry", "mushroom curry"),
            ("paneercurry", "paneer curry"), ("soyacurry", "soya curry"),
            ("mixedveg", "mixed vegetarian"), ("vegcurry", "vegetarian curry"),
            ("vegsoup", "vegetarian soup"), ("vegsalad", "vegetarian salad"),
            ("fruitsalad", "fruit salad"), ("onionsalad", "onion salad"),
            ("cucumbersalad", "cucumber salad"),
            ("tomatosalad", "tomato salad"),
            ("sproutsalad", "sprout salad"),
            ("chickensalad", "chicken salad"), ("eggsalad", "egg salad"),
            ("potatosalad", "potato salad"), ("pastasalad", "pasta salad"),
            ("greeksalad", "greek salad"), ("caesarsalad", "caesar salad"),
            ):
        folded = re.sub(rf"\b{joined}\b", spaced, folded)
    # "mrp 500 rupees" reorders to "maximum retail price
    # rupees 500" above; the currency word between the
    # phrase and its amount is presentation.
    folded = re.sub(r"\bmaximum retail price rupees (\d)",
                    r"maximum retail price \1", folded)
    folded = re.sub(r"\bsq\.?\s*m\.?\b", "square metres", folded)
    folded = re.sub(r"\bbldg\b", "building", folded)
    folded = re.sub(r"\bhwy\b", "highway", folded)
    from datetime import date as _date  # noqa: PLC0415

    def _date_canonical(year, month, day, original):
        try:
            _date(year, month, day)
        except ValueError:
            return original
        return f"date{year:04d}{month:02d}{day:02d}"

    folded = re.sub(
        r"(?<!\d)(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)",
        lambda m: _date_canonical(
            int(m.group(1)), int(m.group(2)), int(m.group(3)),
            m.group(0)), folded)

    def _slash_date(match):
        first, second, year = (int(match.group(i))
                               for i in (1, 2, 3))
        if second > 12 and first <= 12:
            month, day = first, second
        else:
            day, month = first, second
        return _date_canonical(year, month, day, match.group(0))

    # P38-EXTRACT-RAG: dash dates (16-12-2026) fold like
    # slash/dot ones; search learned them in this batch.
    folded = re.sub(
        r"(?<!\d)(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})(?!\d)",
        _slash_date, folded)
    _months = {name: index for index, name in enumerate(
        ("january", "february", "march", "april", "may", "june",
         "july", "august", "september", "october", "november",
         "december"), start=1)}
    _months.update({name[:3]: index
                    for name, index in list(_months.items())})
    _months["sept"] = 9
    _month_alt = "|".join(sorted(_months, key=len, reverse=True))
    folded = re.sub(
        rf"\b(\d{{1,2}})(?:st|nd|rd|th)?[ -]({_month_alt})"
        rf"\.?[ -](\d{{4}})\b",
        lambda m: _date_canonical(
            int(m.group(3)), _months[m.group(2)], int(m.group(1)),
            m.group(0)), folded)
    folded = re.sub(
        rf"\b({_month_alt})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+"
        r"(\d{4})\b",
        lambda m: _date_canonical(
            int(m.group(3)), _months[m.group(1)], int(m.group(2)),
            m.group(0)), folded)
    for month, abbrev in (
            ("january", "jan"), ("february", "feb"),
            ("march", "mar"), ("april", "apr"), ("june", "jun"),
            ("july", "jul"), ("august", "aug"),
            ("september", "sep"), ("sept", "sep"),
            ("october", "oct"), ("november", "nov"),
            ("december", "dec")):
        folded = re.sub(rf"\b{month}\b", abbrev, folded)
    folded = re.sub(
        r"\b(" + "|".join(_CARDINALS) + r")\b",
        lambda m: _CARDINALS[m.group(1)], folded)
    folded = re.sub(
        r"\b(" + "|".join(_ORDINALS) + r")\b",
        lambda m: _ORDINALS[m.group(1)], folded)
    for contraction, expansion in (
            ("can't", "cannot"), ("won't", "will not"),
            ("it's", "it is"), ("that's", "that is"),
            ("there's", "there is"), ("what's", "what is"),
            ("let's", "let us")):
        folded = folded.replace(contraction, expansion)
    folded = re.sub(r"n't\b", " not", folded)
    folded = re.sub(r"'re\b", " are", folded)
    folded = re.sub(r"'ve\b", " have", folded)
    folded = re.sub(r"'ll\b", " will", folded)
    folded = folded.replace("'", "")
    # Hyphen between letters is a space compound spelled with
    # a hyphen (well-known / well known); a minus sign stays.
    folded = re.sub(r"(?<=[^\W\d_])-(?=[^\W\d_])", " ", folded)
    # Accent-fold each word the way search folds it (café/cafe),
    # conservatively per script — Indic vowel signs stay.
    folded = re.sub(r"[^\W_]+",
                    lambda m: _fold_token(m.group(0)), folded)
    # An ellipsis is a segment join, not punctuation: keep it
    # as the marker validate_citations splits on.
    folded = folded.replace("...", " … ")
    # Punctuation is presentation; a decimal point is not.
    folded = re.sub(r"(?<!\d)\.(?!\d)", " ", folded)
    folded = re.sub(r"[,;:!?()\[\]{}\"“”«»/\\|@#^&*_+=<>~`]",
                    " ", folded)
    return " ".join(folded.split())


def validate_citations(  # noqa: PLR0912 — one branch per citation shape
        citations: list[dict[str, Any]],
        chunks: list[dict[str, Any]]) -> dict[str, Any]:
    """Quote-backed citation check: every citation's quote must
    appear in a retrieved chunk (optionally the named file/chunk
    or chunk range). Verbatim is ``exact``; a quote differing
    only in presentation (smart quotes, whitespace, dash style,
    case, line-break hyphenation) or joined by an ellipsis whose
    sides appear in order is ``normalized`` — valid, but never
    claimed as verbatim. Any invalid or missing citation makes
    the answer a refusal."""
    if not citations:
        return {"valid": False, "answered": False,
                "reason": "no citations — an uncited answer is a refusal"}
    from .hybrid_retrieval import count_words  # noqa: PLC0415

    # P32: corrupt shapes (a non-dict citation/chunk, a
    # non-string chunk text) prove nothing — they must not
    # crash the check that exists to refuse bad citations.
    chunks = [c for c in (chunks or []) if isinstance(c, dict)]
    checked = []
    for cit in citations:
        if not isinstance(cit, dict):
            checked.append({"quote": "", "exact": False,
                            "match": "none", "valid": False})
            continue
        quote = str(cit.get("quote") or "").strip()
        pool = chunks
        if cit.get("file_id"):
            pool = [c for c in chunks
                    if str(c.get("file_id") or "") == str(cit["file_id"])]
        # P30-EXTRACT-RAG: a named chunk_index is part of the
        # claim — a quote found in a different chunk of the
        # same file does not prove the cited position. A
        # one-word quote proves nothing either ("river" appears
        # in almost any evidence); require a real phrase.
        # P31-EXTRACT-RAG: chunk_index_end names a range; the
        # quote may span those chunks in order. A reversed or
        # non-integer range proves nothing.
        chunk_index = cit.get("chunk_index")
        chunk_end = cit.get("chunk_index_end")
        if isinstance(chunk_index, int) \
                and not isinstance(chunk_index, bool):
            if chunk_end is None:
                pool = [c for c in pool
                        if c.get("chunk_index") == chunk_index]
            elif isinstance(chunk_end, int) \
                    and not isinstance(chunk_end, bool) \
                    and chunk_end >= chunk_index:
                pool = sorted(
                    (c for c in pool
                     if isinstance(c.get("chunk_index"), int)
                     and not isinstance(c.get("chunk_index"), bool)
                     and chunk_index <= c["chunk_index"] <= chunk_end),
                    key=lambda c: c["chunk_index"])
            else:
                pool = []
        texts = [c.get("text") if isinstance(c.get("text"), str)
                 else "" for c in pool]
        # Adjacent chunks of one file join in index order, so a
        # quote spanning a chunk boundary (or an ellipsis quote
        # whose sides sit in neighbouring chunks) can match;
        # chunks of different files never join.
        by_file: dict[str, list] = {}
        for chunk in pool:
            by_file.setdefault(
                str(chunk.get("file_id") or ""), []).append(chunk)
        for group in by_file.values():
            if len(group) > 1:
                ordered = sorted(
                    group,
                    key=lambda c: c.get("chunk_index")
                    if isinstance(c.get("chunk_index"), int) else 0)
                texts.append(" ".join(
                    c.get("text") if isinstance(c.get("text"), str)
                    else "" for c in ordered))
        exact = count_words(quote) >= 2 and any(
            quote in text for text in texts)
        normalized = False
        if not exact and count_words(quote) >= 2:
            folded_quote = _normalize_quote(quote)
            segments = [seg.strip() for seg in
                        re.split(r"\.\.\.|…", folded_quote)
                        if seg.strip()]
            for text in texts:
                folded_text = _normalize_quote(text)
                at = 0
                for segment in segments:
                    found = folded_text.find(segment, at)
                    if found < 0:
                        break
                    at = found + len(segment)
                else:
                    normalized = bool(segments)
                    break
        ok = exact or normalized
        checked.append({**cit, "exact": exact,
                        "match": "exact" if exact else
                        "normalized" if normalized else "none",
                        "valid": ok})
    valid = all(c["valid"] for c in checked)
    return {"valid": valid, "answered": valid, "citations": checked,
            "reason": "" if valid else
            "a citation quote does not match the retrieved evidence"}


def get_indexed_chunk(
    file_id: str,
    chunk_index: int | None = None,
    element_id: str | None = None,
) -> dict[str, Any] | None:
    """P4-G1 (G-08, D-P4G1-5): the exact indexed chunk a citation
    points at, with its neighbouring text chunks for context.

    Text chunks are addressed by their ingest id ``{file_id}_{i}``;
    element chunks (P3-25) by ``element_id`` metadata. Returns
    ``{text, chunk_index, before, after}`` or ``None`` when the index
    has no such chunk (never a guessed passage)."""
    if not file_id or (chunk_index is None and not element_id):
        return None
    try:
        collection = _get_collection()
        if element_id:
            found = collection.get(
                where={"$and": [{"file_id": file_id},
                                {"element_id": element_id}]},
                include=["documents", "metadatas"],
            ) or {}
            docs = found.get("documents") or []
            metas = found.get("metadatas") or []
            if not docs or not docs[0]:
                return None
            meta = metas[0] if metas else {}
            if not isinstance(meta, dict):
                meta = {}
            return {"text": docs[0],
                    "chunk_index": meta.get("chunk_index"),
                    "before": "", "after": ""}
        ids = [f"{file_id}_{chunk_index}"]
        if chunk_index > 0:
            ids.append(f"{file_id}_{chunk_index - 1}")
        ids.append(f"{file_id}_{chunk_index + 1}")
        found = collection.get(ids=ids, include=["documents"]) or {}
        by_id = dict(zip(found.get("ids") or [],
                         found.get("documents") or [], strict=False))
        text = by_id.get(f"{file_id}_{chunk_index}")
        if not text:
            return None
        return {
            "text": text,
            "chunk_index": chunk_index,
            "before": by_id.get(f"{file_id}_{chunk_index - 1}", "") or "",
            "after": by_id.get(f"{file_id}_{chunk_index + 1}", "") or "",
        }
    except Exception:
        logger.exception(
            "get_indexed_chunk failed (file_id=%r, chunk_index=%r)",
            file_id, chunk_index)
        return None


def retrieve_keyword_chunks(
    query: str,
    file_ids: list[str],
    top_k: int = TOP_K,
) -> list[dict[str, Any]]:
    """Keyword-only (BM25) retrieval — the C09 query-mode leg.

    No embedding is computed: exact-term evidence only, ranked by
    BM25 over the term-matching pool, citations quote-backed like
    the hybrid path. Empty on any failure (never raises).
    """
    if not query or not file_ids or top_k <= 0:
        return []
    try:
        from .hybrid_retrieval import (
            bm25_scores,
            keyword_where_document,
            make_citation,
        )

        collection = _get_collection()
        clause = keyword_where_document(query)
        pool: dict[str, Any] = {}
        if clause is not None:
            try:
                pool = collection.get(
                    where={"file_id": {"$in": file_ids}},
                    where_document=clause, limit=KEYWORD_POOL_LIMIT,
                    include=["documents", "metadatas"]) or {}
            except Exception:
                pool = {}
        if not (pool.get("ids") or []):
            pool = collection.get(
                where={"file_id": {"$in": file_ids}},
                limit=KEYWORD_POOL_LIMIT,
                include=["documents", "metadatas"]) or {}
        docs = pool.get("documents") or []
        metas = pool.get("metadatas") or []
        candidates: list[dict[str, Any]] = []
        for i, doc in enumerate(docs):
            if not isinstance(doc, str) or not doc:
                continue
            meta = metas[i] if i < len(metas) else {}
            if not isinstance(meta, dict):
                meta = {}
            candidates.append({
                "id": _candidate_id(meta, i), "text": doc,
                "filename": meta.get("filename", ""),
                "file_id": meta.get("file_id", ""),
                "chunk_index": meta.get("chunk_index"),
                "element_kind": meta.get("element_kind", "text"),
                "element_id": meta.get("element_id"),
                "section_title": meta.get("section_title"),
                "char_start": meta.get("char_start", -1),
                "char_end": meta.get("char_end", -1),
                "source": "keyword",
            })
        if not candidates:
            return []
        scores = bm25_scores(query, [c["text"] for c in candidates])
        top = max(scores) if scores else 0.0
        ranked = sorted(
            (dict(c, keyword_score=s,
                  score=round(s / top, 4) if top > 0 else 0.0)
             for c, s in zip(candidates, scores, strict=True) if s > 0),
            key=lambda c: c["keyword_score"], reverse=True)[:top_k]
        for cand in ranked:
            cand["citation"] = make_citation(cand, query=query)
        return ranked
    except Exception:
        logger.exception(
            "retrieve_keyword_chunks failed (query=%r, file_ids=%r)",
            query, file_ids)
        return []
