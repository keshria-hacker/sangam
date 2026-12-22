"""writing_tools.py — Writing Studio pure mechanisms (Phase 3 P3-6).

Ordinary writing aids, implemented from first principles (no code from
the reference project):

* invisible-character purge — defensive hygiene for pasted text: strip
  zero-width / format characters and report how many were removed.
* citation generation — deterministic BibTeX entries from metadata.
* style rewrite + code-comment rewrite — prompt builders for the LLM
  seam (``extract_llm.complete_text``); the comment rewriter verifies
  afterwards that the non-comment code is byte-identical.

These are ordinary writing aids, implemented from first principles
(no code from the reference project): the purge only removes
invisible characters from pasted text, the rewrite only restyles
text, and nothing here is designed to disguise authorship.
"""

from __future__ import annotations

import io
import re
import tokenize
import unicodedata

# ---------------------------------------------------------------------------
# Invisible-character purge (D-P36-3)
# ---------------------------------------------------------------------------

# Every Unicode "format" (Cf) character is invisible by definition: the
# zero-width joiner/non-joiners (U+200B/U+200C/U+200D), word joiner
# (U+2060), byte-order mark (U+FEFF), LRM/RLM, bidi controls, soft
# hyphen and the rest of the class. Pasting text from the web or a PDF
# routinely smuggles these in; stripping them is paste hygiene.
_FORMAT_CATEGORY = "Cf"


def purge_invisible_characters(text: str) -> tuple[str, int]:
    """Remove every Cf-format character from ``text``.

    Returns ``(cleaned_text, removed_count)``. Clean text is a no-op:
    the text comes back unchanged with a count of 0.
    """
    removed = 0
    kept: list[str] = []
    for ch in text:
        if unicodedata.category(ch) == _FORMAT_CATEGORY:
            removed += 1
        else:
            kept.append(ch)
    return "".join(kept), removed


# ---------------------------------------------------------------------------
# Citation generation (D-P36-4)
# ---------------------------------------------------------------------------

CITATION_TYPES = ("article", "book", "inproceedings", "thesis", "misc")

# Per-type field the venue lands in.
_VENUE_FIELD = {
    "article": "journal",
    "book": "publisher",
    "inproceedings": "booktitle",
    "thesis": "school",
    "misc": "howpublished",
}

_TITLE_SKIP_WORDS = {"a", "an", "the"}


def _alnum_lower(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


def _author_last_name(author: str) -> str:
    """Last name of one author, handling both "Jane Doe" and "Doe, Jane"."""
    author = author.strip()
    if "," in author:
        author = author.split(",", 1)[0].strip()
        return _alnum_lower(author)
    parts = author.split()
    return _alnum_lower(parts[-1]) if parts else ""


def _first_title_word(title: str) -> str:
    for word in title.split():
        clean = _alnum_lower(word)
        if clean and clean not in _TITLE_SKIP_WORDS:
            return clean
    return ""


def build_citation_key(title: str, authors: list[str], year: int) -> str:
    """Deterministic key: first-author last name + year + first title word.

    E.g. ``doe2024neural`` for Jane Doe, 2024, "Neural Approaches…".
    """
    last = _author_last_name(authors[0]) if authors else ""
    return f"{last}{year}{_first_title_word(title)}"


def _clean_field(value: str) -> str:
    # BibTeX values are single-line; collapse any pasted newlines.
    return " ".join(str(value).split()).strip()


# Characters BibTeX/LaTeX treat specially inside a field value: an
# unescaped % comments out the rest of the line, &/$/#/_ error or
# misrender, and a stray } closes the field early (P51B97-A).
_BIBTEX_ESCAPES = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}


def _escape_bibtex(value: str) -> str:
    return "".join(_BIBTEX_ESCAPES.get(ch, ch) for ch in value)


def validate_citation(
    title: str | None,
    authors: list[str] | None,
    year: int | None,
    entry_type: str | None,
) -> list[str]:
    """Return a list of missing/invalid-field messages (empty = valid)."""
    problems: list[str] = []
    if not title or not str(title).strip():
        problems.append("title is required")
    if not authors or not [a for a in authors if str(a).strip()]:
        problems.append("at least one author is required")
    if year is None:
        problems.append("year is required")
    elif not isinstance(year, int) or isinstance(year, bool) or not 1000 <= year <= 2100:
        problems.append("year must be a four-digit year (1000-2100)")
    if entry_type is not None and entry_type not in CITATION_TYPES:
        problems.append(f"type must be one of {', '.join(CITATION_TYPES)}")
    return problems


def build_bibtex(
    title: str,
    authors: list[str],
    year: int,
    venue: str = "",
    entry_type: str = "article",
) -> tuple[str, str]:
    """Build a BibTeX entry. Returns ``(bibtex_text, citation_key)``.

    Raises ``ValueError`` listing the problems when required fields
    are missing or invalid (the route turns this into a 400).
    """
    problems = validate_citation(title, authors, year, entry_type)
    if problems:
        raise ValueError("Invalid citation: " + "; ".join(problems))
    clean_authors = [_clean_field(a) for a in authors if str(a).strip()]
    key = build_citation_key(_clean_field(title), clean_authors, year)
    fields: list[tuple[str, str]] = [
        ("author", " and ".join(_escape_bibtex(a) for a in clean_authors)),
        ("title", _escape_bibtex(_clean_field(title))),
        ("year", str(year)),
    ]
    venue = _clean_field(venue)
    if venue:
        fields.append((_VENUE_FIELD[entry_type], _escape_bibtex(venue)))
    lines = [f"@{entry_type}{{{key},"]
    for name, value in fields:
        lines.append(f"  {name} = {{{value}}},")
    lines.append("}")
    return "\n".join(lines), key


# ---------------------------------------------------------------------------
# Style rewrite + code-comment rewrite prompts
# ---------------------------------------------------------------------------

REWRITE_TONES = ("concise", "explanatory", "formal", "friendly")

_TONE_GUIDANCE = {
    "concise": "Shorten ruthlessly: cut filler and repetition, keep every fact.",
    "explanatory": "Explain clearly for a reader who is new to the topic; add brief clarifications where a term needs one.",
    "formal": "Use a formal, professional register suitable for a report or paper.",
    "friendly": "Use a warm, conversational register while keeping the content accurate.",
}

COMMENT_PERSONAS = ("concise", "explanatory", "tutorial")

_PERSONA_GUIDANCE = {
    "concise": "Keep each comment short — one line where possible — and say only what the code does not already say.",
    "explanatory": "Write comments that explain the why: the intent, the edge cases, and any non-obvious choice.",
    "tutorial": "Write comments as if teaching a newcomer: explain each step in plain language.",
}


def build_rewrite_messages(text: str, tone: str) -> list[dict[str, str]]:
    """System + user messages for a tone rewrite of ``text``."""
    return [
        {
            "role": "system",
            "content": (
                "You rewrite text in a requested tone. Preserve the meaning, "
                "facts, names, numbers and structure of the original; do not "
                "add new claims or drop content. Return only the rewritten "
                "text, with no preamble or explanation."
            ),
        },
        {
            "role": "user",
            "content": (
                f"Rewrite the following text in a {tone} tone. {_TONE_GUIDANCE[tone]}\n\n{text}"
            ),
        },
    ]


def build_comment_rewrite_messages(code: str, persona: str, language: str) -> list[dict[str, str]]:
    """System + user messages for a comments-only rewrite of ``code``.

    The model must rewrite ONLY comments and docstrings and return the
    complete file with the code itself untouched; the route verifies
    that afterwards and refuses the result if any code changed.
    """
    return [
        {
            "role": "system",
            "content": (
                "You rewrite ONLY the comments and docstrings in source "
                "code. Do not change any code: not the logic, not names, "
                "not literals, not whitespace outside comments. Do not add "
                "or remove code lines. Return the complete file with the "
                "rewritten comments in place, and nothing else — no "
                "preamble, no explanation, no markdown fences."
            ),
        },
        {
            "role": "user",
            "content": (
                f"Rewrite the comments and docstrings in this {language} "
                f"code in a {persona} style. "
                f"{_PERSONA_GUIDANCE[persona]}\n\n{code}"
            ),
        },
    ]


# ---------------------------------------------------------------------------
# Comment stripping + code-identity verification (D-P36-5)
# ---------------------------------------------------------------------------

# Languages handled by the generic C-style state machine.
GENERIC_LANGUAGES = (
    "javascript",
    "js",
    "typescript",
    "ts",
    "java",
    "c",
    "cpp",
    "c++",
    "csharp",
    "c#",
    "go",
    "rust",
    "ruby",
    "shell",
    "sh",
    "bash",
    "generic",
)


def _delete_spans(code: str, spans: list[tuple[int, int]]) -> str:
    """Delete the (start, end) absolute-offset spans from ``code``.

    Spans are deleted right-to-left so earlier offsets stay valid.
    Deleting (rather than blanking with spaces) means two files whose
    comments differ in length still compare equal after stripping.
    """
    for start, end in sorted(spans, reverse=True):
        code = code[:start] + code[end:]
    return code


def _line_offsets(code: str) -> list[int]:
    offsets = [0]
    for line in code.splitlines(keepends=True):
        offsets.append(offsets[-1] + len(line))
    return offsets


def _normalize_stripped(code: str) -> str:
    """Rstrip every line of stripped code.

    Deleting a comment leaves the whitespace that preceded it; the
    two sides may differ there by a space, which is not code. Blank
    lines and code layout are otherwise preserved.
    """
    return "\n".join(line.rstrip() for line in code.split("\n"))


def _strip_python_comments(code: str) -> str:
    """Delete comments and docstrings from Python source (tokenize-based).

    Docstrings are lone-string expression statements: a STRING token
    whose previous significant token is NEWLINE/INDENT/DEDENT, the `:`
    ending a def/class header, or the start of file, and whose next
    significant token is NEWLINE. The same rule deletes them on both
    sides of a comparison, so the check stays valid even for a stray
    standalone string literal.
    """
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(code).readline))
    except (tokenize.TokenError, SyntaxError, IndentationError):
        return _strip_generic_comments(code)
    offsets = _line_offsets(code)
    spans: list[tuple[int, int]] = []
    # Boundary tokens for the docstring check: NEWLINE / INDENT / DEDENT
    # (kept) plus the `:` that ends a def/class header. NL (non-logical
    # newlines), ENCODING, ENDMARKER and COMMENT never count as a boundary.
    _IGNORED = (tokenize.NL, tokenize.ENCODING, tokenize.ENDMARKER, tokenize.COMMENT)
    significant_idx = [i for i, t in enumerate(tokens) if t.type not in _IGNORED]
    significant_pos = {tok_idx: pos for pos, tok_idx in enumerate(significant_idx)}
    for index, tok in enumerate(tokens):
        if tok.type == tokenize.COMMENT:
            spans.append(
                (
                    offsets[tok.start[0] - 1] + tok.start[1],
                    offsets[tok.end[0] - 1] + tok.end[1],
                )
            )
        elif tok.type == tokenize.STRING:
            pos = significant_pos.get(index, -1)
            prev = tokens[significant_idx[pos - 1]] if pos > 0 else None
            nxt = tokens[significant_idx[pos + 1]] if 0 <= pos < len(significant_idx) - 1 else None
            starts_statement = (
                prev is None
                or prev.type in (tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT)
                or (prev.type == tokenize.OP and prev.string == ":")
            )
            ends_statement = nxt is None or nxt.type == tokenize.NEWLINE
            if starts_statement and ends_statement:
                spans.append(
                    (
                        offsets[tok.start[0] - 1] + tok.start[1],
                        offsets[tok.end[0] - 1] + tok.end[1],
                    )
                )
    return _normalize_stripped(_delete_spans(code, spans))


def _copy_string(code: str, i: int) -> tuple[str, int]:
    """Copy one string literal starting at ``code[i]``; return (text, next_i).

    Handles single/double/backtick quotes with backslash escapes. A
    non-template string ends at the newline if it is unterminated.
    """
    quote = code[i]
    out = [quote]
    i += 1
    n = len(code)
    while i < n:
        c = code[i]
        out.append(c)
        if c == "\\" and i + 1 < n:
            out.append(code[i + 1])
            i += 2
            continue
        if c == quote:
            return "".join(out), i + 1
        if c == "\n" and quote != "`":
            return "".join(out), i
        i += 1
    return "".join(out), i


def _strip_generic_comments(code: str) -> str:
    """Delete //, # and /* */ comments, honouring string literals.

    A small state machine: string literals are copied verbatim (see
    ``_copy_string``); comment characters are dropped. Block-comment
    newlines are dropped with the comment, so a rewritten block
    comment of a different length still compares equal; code layout
    outside comments is preserved.
    """
    out: list[str] = []
    i = 0
    n = len(code)
    while i < n:
        ch = code[i]
        two = code[i : i + 2]
        if ch in ("'", '"', "`"):
            text, i = _copy_string(code, i)
            out.append(text)
            continue
        if two == "//":
            while i < n and code[i] != "\n":
                i += 1
            continue
        if ch == "#" and (i == 0 or code[i - 1] in "\n;"):
            while i < n and code[i] != "\n":
                i += 1
            continue
        if two == "/*":
            i += 2
            while i < n and code[i : i + 2] != "*/":
                i += 1
            if i < n:
                i += 2
            continue
        out.append(ch)
        i += 1
    return _normalize_stripped("".join(out))


def strip_comments(code: str, language: str = "generic") -> str:
    """Return ``code`` with comments (and Python docstrings) removed.

    The result keeps every non-comment character in place, so two
    files whose code is identical differ only in their comments.
    """
    lang = (language or "generic").strip().lower()
    if lang in ("python", "py"):
        return _strip_python_comments(code)
    return _strip_generic_comments(code)


def code_unchanged(original: str, rewritten: str, language: str = "generic") -> bool:
    """True when ``rewritten`` differs from ``original`` only in comments.

    Both sides are stripped with the same stripper and compared
    byte-for-byte (D-P36-5).
    """
    return strip_comments(original, language) == strip_comments(rewritten, language)
