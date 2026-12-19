"""FIX41-B: coherent Continue for a reply cut at the length limit.

Owner laptop 2026-12-19: a gemma3:1b snake game stopped mid-code;
Continue joined with a blank line (splitting the cut line) and a
small model happily reopened the code fence or repeated its last
lines, so the joined file could not run. The instruction and the
join are code-aware now: inside an unclosed fence the continuation
is glued exactly where the text stopped, a reopened fence and a
repeated tail are dropped, and prose keeps its paragraph break.
"""
from __future__ import annotations

import re

_FENCE_LINE = re.compile(r"^\s*(`{3,}|~{3,})\s*([A-Za-z0-9_+.-]*)\s*$")


def unclosed_fence_language(text: str) -> str | None:
    """Language tag of a still-open code fence, else None.

    A bare closing fence toggles the state; an opener carries its
    language. Returns "" for an unclosed fence with no language.
    """
    open_lang: str | None = None
    open_fence = ""
    for line in (text or "").splitlines():
        match = _FENCE_LINE.match(line)
        if not match:
            continue
        fence, lang = match.group(1), match.group(2) or ""
        if open_lang is None:
            open_lang, open_fence = lang, fence
        elif (fence[0] == open_fence[0]
                and len(fence) >= len(open_fence) and not lang):
            # FIX43-B: a fence only closes on the same character
            # at least as long, with no language tag — a ```
            # line inside a ```` block, a ~~~ line inside a
            # ``` block, or a ```python line inside a block is
            # content, and toggling on it made Continue treat
            # still-open code as prose (blank-line glue).
            open_lang, open_fence = None, ""
    return open_lang


def continuation_instruction(prefix: str) -> str:
    """The user-turn instruction that asks for the continuation."""
    if unclosed_fence_language(prefix) is not None:
        return (
            "Continue the previous response from exactly where it "
            "stopped. It stopped inside a code block: carry on "
            "inside that same code block from the last character, "
            "finish the code, then close the code fence. Do not "
            "repeat any existing text, do not restart the program, "
            "and do not open a new code fence."
        )
    return (
        "Continue the previous response from where it stopped. "
        "Do not repeat the existing text and do not restart it."
    )


def _drop_repeated_tail(prefix: str, continuation: str) -> str:
    """Drop a continuation head that repeats the prefix tail.

    Small models often re-emit their last line or two before
    carrying on; glued verbatim that duplicates code (and can
    break indentation). Only a substantial overlap (>= 12 chars
    and containing a newline or ending a line) is dropped, so a
    coincidental shared word is never eaten.
    """
    if prefix.endswith("\n"):
        last = prefix.rstrip("\n").rsplit("\n", 1)[-1]
        first, sep, rest = continuation.partition("\n")
        # FIX44-B: a repeated SHORT code line ("y=2", "count
        # += 1", "}") was kept — the >=8-char floor duplicated
        # it, changing what the program does. An exact whole
        # line repeat at a line boundary is the model
        # re-emitting its tail, whatever its length; a blank
        # line repeat is kept (it may be deliberate spacing).
        if sep and last.strip() and first == last:
            return rest
        # FIX44-B: a reopened fence dropped above left the
        # whole repeated block ("x=1\ny=2\n" then new code) —
        # the overlap check below needs the repeat to be a
        # suffix, and the leading newline broke that. Drop
        # leading continuation lines that repeat the prefix's
        # last lines in order.
        prefix_lines = prefix.rstrip("\n").split("\n")
        cont_lines = continuation.split("\n")
        for size in range(min(len(prefix_lines),
                              len(cont_lines) - 1), 0, -1):
            if prefix_lines[-size:] == cont_lines[:size] and \
                    any(line.strip()
                        for line in cont_lines[:size]):
                return "\n".join(cont_lines[size:])
    limit = min(len(prefix), len(continuation), 2000)
    for size in range(limit, 11, -1):
        overlap = continuation[:size]
        if prefix.endswith(overlap) and ("\n" in overlap or size >= 24):
            return continuation[size:]
    # FIX45-B: a partial-line restart ("2. sec" cut, then
    # "2. second…" / "- item" then "- item two") duplicated
    # the cut fragment ("2. sec2. second"). A >=4-char overlap
    # carrying a space/punctuation is the model re-emitting
    # its tail; a bare shared word/number is never eaten.
    for size in range(min(limit, 120), 3, -1):
        overlap = continuation[:size]
        if prefix.endswith(overlap) and any(
                not ch.isalnum() for ch in overlap) and \
                overlap.strip():
            return continuation[size:]
    # FIX46-B: partial-word restart ("Hello wor" cut, then
    # "world again" / "ret" then "return 1" / "pri" then
    # "print(…)") duplicated the fragment ("worworld",
    # "retreturn"). A >=3-letter overlap that is a proper
    # prefix of the continuation's first word, starting at a
    # word boundary in the prefix, is the model re-emitting
    # the cut word. A whole shared word ("very" + "very
    # good") and a bare number ("42" + "42…") are never eaten.
    for size in range(min(limit, 60), 2, -1):
        overlap = continuation[:size]
        if not overlap.isalpha() or not prefix.endswith(overlap):
            continue
        before = prefix[:len(prefix) - size]
        if before and (before[-1].isalnum() or before[-1] == "_"):
            continue
        after = continuation[size:size + 1]
        if after.isalpha():
            return continuation[size:]
    return continuation


def join_continuation(prefix: str, continuation: str) -> str:
    """Join a length-cut reply with its continuation, coherently."""
    if not prefix:
        return continuation
    if not continuation:
        return prefix
    if unclosed_fence_language(prefix) is not None:
        text = continuation
        # A reopened fence (```python ...) inside the still-open
        # block is a restart marker, not code: drop that line.
        # A bare ``` is kept — it closes the block, as asked.
        first, sep, rest = text.lstrip("\n").partition("\n")
        match = _FENCE_LINE.match(first)
        if match and match.group(2):
            text = rest if sep else ""
        text = _drop_repeated_tail(prefix, text)
        # Glue exactly where it stopped: a blank line here splits
        # the cut line (range(\n\n10)) into a syntax error.
        return prefix + text
    # FIX42-B: prose was always joined with a blank line, so a
    # reply cut mid-word/mid-sentence was SAVED as "Hello wor\n\nld"
    # / "The answer is\n\n42" while the screen showed the glued
    # text — display and history disagreed and the saved reply was
    # corrupted. Glue where it stopped; only a clean sentence end
    # followed by a fresh sentence/heading/list keeps the
    # paragraph break.
    text = _drop_repeated_tail(prefix, continuation)
    if not text:
        return prefix
    if prefix.endswith(("\n\n", "\n")) or text.startswith("\n"):
        return prefix.rstrip("\n") + "\n\n" + text.lstrip("\n") \
            if prefix.rstrip().endswith((".", "!", "?", "।")) \
            else prefix + text.lstrip("\n") \
            if prefix.endswith("\n") else prefix + text
    tail = prefix.rstrip()
    head = text.lstrip()
    if tail.endswith((".", "!", "?", "।", ":", ";", ",")) \
            and head[:1] and head[0].isalnum() \
            and not text[:1].isspace() \
            and not (len(tail) >= 2 and tail[-2].isdigit()
                     and head[0].isdigit()):
        # A new sentence after a full stop keeps the paragraph
        # break; FIX43-B: a lowercase continuation after a
        # terminator/colon/comma was glued with no space at
        # all ("First sentence.second…", "Note:this") — one
        # space, like the colon mid-thought form. A digit cut
        # ("3." + "14") still glues.
        # FIX44-B: a trailing space before the cut left
        # "First. \n\nSecond" — the paragraph break replaces it.
        if tail.endswith((".", "!", "?", "।")) and (
                head[0].isupper() or head[0] in "#>-*0123456789"):
            return f"{tail}\n\n{head}"
        return f"{tail} {head}"
    if tail.endswith((".", "!", "?", "।", ":", ";")) and head[:1] \
            and (head[0].isupper() or head[0] in "#>-*0123456789") \
            and not (len(tail) >= 2 and tail[-2].isdigit()
                     and head[0].isdigit()):
        if tail.endswith((".", "!", "?", "।")):
            return f"{tail}\n\n{head}"
        return f"{tail} {head}" if not text[:1].isspace() \
            else prefix + text
    return prefix + text


__all__ = ["continuation_instruction", "join_continuation",
           "unclosed_fence_language"]
