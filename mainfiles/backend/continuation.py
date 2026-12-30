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

# P51B76-G: info string is the rest of the line (```c#,
# ```python title="x", ```{python}); a one-token tag regex
# missed those openers, so unclosed code got chips not
# Continue, and a closed ```c# block read as still open.
_FENCE_LINE = re.compile(r"^\s*(`{3,}|~{3,})\s*(.*?)\s*$")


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
        fence, info = match.group(1), match.group(2) or ""
        if fence[0] in info:  # ```code``` inline, not a fence
            continue
        lang = (info.split()[0].strip("{},;")
                if info.split() else "")
        if open_lang is None:
            open_lang, open_fence = lang, fence
        elif (fence[0] == open_fence[0]
                and len(fence) >= len(open_fence) and not info):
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
            "finish the code, then close the code fence. Output "
            "only the missing remainder, no introduction. Do not "
            "repeat any existing text, do not restart the program "
            "or send the complete file again, and do not open a "
            "new code fence."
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
    # P51B14-A: a footnote definition ("[^1]: note") is not a
    # repeated tail of its reference ("... [^1]") — dropping
    # the overlap left "[^1]: note" glued as "[^1]: note" on
    # the reference line with the label eaten.
    if re.match(r"\[\^[^\]]+\]:", continuation):
        return continuation
    if prefix.endswith("\n"):
        last = prefix.rstrip("\n").rsplit("\n", 1)[-1]
        first, sep, rest = continuation.partition("\n")
        # FIX44-B: a repeated SHORT code line ("y=2", "count
        # += 1", "}") was kept — the >=8-char floor duplicated
        # it, changing what the program does. An exact whole
        # line repeat at a line boundary is the model
        # re-emitting its tail, whatever its length; a blank
        # line repeat is kept (it may be deliberate spacing).
        if sep and last.strip() and first.rstrip() == last.rstrip():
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
            if [line.rstrip() for line in prefix_lines[-size:]] \
                    == [line.rstrip() for line in cont_lines[:size]] \
                    and any(line.strip()
                            for line in cont_lines[:size]):
                return "\n".join(cont_lines[size:])
    if not prefix.endswith("\n"):
        # Round L-A: the FIX44-B short-line repeat, without the
        # trailing newline — a cut after "x += 1" continued
        # "x += 1\ny = 2" duplicated the line (the overlap
        # floors below need 12+ chars), so the program ran the
        # step twice; a repeated "}" glued as "}}". An exact
        # whole last line re-emitted as the first continuation
        # line is the same restart. Fence/rule lines are not
        # eaten: a closing fence is structure, not a repeat.
        last = prefix.rsplit("\n", 1)[-1]
        first, sep, rest = continuation.partition("\n")
        if (last.strip() and first.rstrip() == last.rstrip()
                and not _FENCE_LINE.match(last)
                and (any(ch.isalnum() for ch in last)
                     or last.strip() in ("}", ")", "]", ";"))):
            return "\n" + rest if sep else ""
    limit = min(len(prefix), len(continuation), 2000)
    for size in range(limit, 11, -1):
        overlap = continuation[:size]
        if prefix.endswith(overlap) and ("\n" in overlap or size >= 24):
            return continuation[size:]
    # FIX47-B: repeated punctuation tail ("Hello..." cut,
    # then "...world" / "Wait," then " , then" / "word-"
    # then "-wrap") duplicated the mark ("Hello......",
    # "Wait, ,", "word--wrap"). The model re-emitted the
    # exact mark the reply stopped on; drop the repeat.
    if prefix.endswith("...") and continuation.startswith("..."):
        return continuation[3:]
    if prefix.endswith("…") and continuation.startswith("…"):
        return continuation[1:]
    if prefix.endswith("-") and not prefix.endswith("--") \
            and re.match(r"-[A-Za-z]", continuation):
        return continuation[1:]
    _punct = re.match(r"\s*([,;:])(\s)", continuation)
    if _punct and prefix.endswith(_punct.group(1)):
        return _punct.group(2) + continuation[_punct.end():]
    # FIX48-B: dash / sentence-mark repeats ("Wait—" +
    # "—then", "Hello?" + "? world") duplicated the mark,
    # a space before the comma ("Hello" + " , world") kept
    # the stray space, and a single-letter restart
    # ("A B C" + "C D E") duplicated the letter.
    if prefix and prefix[-1] in "?!.;:—–" \
            and continuation.startswith(prefix[-1]) \
            and continuation[1:2] and (
                continuation[1].isspace()
                or continuation[1].isalnum()):
        return continuation[1:]
    _space_punct = re.match(r"\s+([,.;:!?])(\s|$)",
                            continuation)
    if _space_punct and prefix and (
            prefix[-1].isalnum() or prefix[-1] in "\"'"):
        return _space_punct.group(1) + continuation[
            _space_punct.end() - len(_space_punct.group(2)):]
    _single = re.search(r"(?:^|\s)([A-Za-z])$", prefix)
    if _single and re.match(
            re.escape(_single.group(1)) + r"\s", continuation):
        return " " + continuation[2:]
    # FIX49-B: single-digit restart ("1 2 3" + "3 4 5") is
    # the single-letter twin; double-dot/double-dash repeats
    # ("Wait.." + "..then") duplicated both marks. A bare
    # number with no space boundary ("42" + "42…") is still
    # never eaten.
    _digit = re.search(r"(?:^|\s)(\d)$", prefix)
    if _digit and re.match(
            re.escape(_digit.group(1)) + r"\s", continuation):
        return " " + continuation[2:]
    # FIX50-B: sequence restart at multi-char scale
    # ("10 20 30" + "30 40", "1, 2, 3" + "3, 4",
    # "A B C" + "C, D") duplicated the last item — the
    # single-digit/letter twin. Only inside a visible
    # sequence (an earlier item before the repeated one);
    # a bare shared number/word ("42" + "42…",
    # "very" + "very good") is still never eaten. A
    # trailing space before a repeated "..." is the same
    # mark re-emitted.
    _seq = re.search(
        r"(?:^|[\s,])(\d{1,9}|[A-Za-z])\s*(?:,\s*|\s+)"
        r"(\d{1,9}|[A-Za-z])$", prefix)
    if _seq and re.match(
            re.escape(_seq.group(2)) + r"(?:\s|,)",
            continuation):
        return continuation[len(_seq.group(2)):]
    if prefix.rstrip().endswith("...") \
            and continuation.startswith("..."):
        return continuation[3:]
    if prefix.endswith("..") and not prefix.endswith("...") \
            and continuation.startswith("..") \
            and not continuation.startswith("..."):
        return continuation[2:]
    if prefix.endswith("--") and continuation.startswith("--"):
        return continuation[2:]
    # FIX45-B: a partial-line restart ("2. sec" cut, then
    # "2. second…" / "- item" then "- item two") duplicated
    # the cut fragment ("2. sec2. second"). A >=4-char overlap
    # carrying a space/punctuation is the model re-emitting
    # its tail; a bare shared word/number is never eaten.
    # FIX47-B: a 3-char overlap carrying a space/apostrophe
    # ("A B C" + "B C D", "don't" + "'t stop") is the same
    # restart at single-letter scale.
    for size in range(min(limit, 120), 1, -1):
        overlap = continuation[:size]
        if size == 3 and not any(
                ch in overlap for ch in (" ", "'")):
            continue
        if size == 2 and not (
                "'" in overlap
                and continuation[2:3] in (" ", ".", ",", "!")):
            continue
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


def _partial_word_restart(prefix: str,
                          continuation: str) -> str | None:
    """FIX47-B: case-different partial-word restart.

    "HELLO WOR" cut, continued "world again" glued as
    "WORworld" — the FIX46 overlap check was case-exact.
    When the prefix ends in a >=3-letter fragment at a word
    boundary and the continuation's first word is that
    fragment completed (any case), the fragment is replaced
    by the completed word. A whole shared word ("very" +
    "very good") is never eaten: the first word must be
    longer than the fragment.
    """
    # P51B4-A: a Hindi reply cut mid-word ("खीं" continued
    # "खींचता है") glued the fragment twice ("खींखींचता") —
    # Devanagari fragments restart the same way.
    # P51B6-A: a one-letter Hindi fragment ("एक ब" + "बल है")
    # glued twice ("बबल") — a lone Devanagari letter at a word
    # boundary is a cut word, never a complete Hindi word.
    fragment = re.search(
        r"(?:[A-Za-z]{3,}|[\u0900-\u097f]{2,}|(?<=\s)[\u0900-\u097f])$",
        prefix)
    if not fragment:
        # P51B5-A: a short contraction stem ("we" + "we're",
        # "it" + "it's") is the same restart below the 3-letter
        # floor — glued it read "wewe're".
        fragment = re.search(r"[A-Za-z]{2}$", prefix)
        if not fragment:
            return None
        contraction = re.match(
            re.escape(fragment.group(0)) + r"['’][A-Za-z]",
            continuation, flags=re.IGNORECASE)
        # "**bo" + "bold**": a 2-letter fragment is only safe
        # to replace when emphasis markers prove it is a cut
        # word, never a complete short word ("we" + "welcome").
        emphasis = prefix[:fragment.start()].endswith(
            ("**", "__", "*", "_", "`"))
        if not contraction and not emphasis:
            return None
    start = fragment.start()
    if start and prefix[start - 1].isalnum():
        return None
    if start and prefix[start - 1] == "_" and not (
            start >= 2 and prefix[start - 2] == "_"):
        # snake_case identifier tail, not a word fragment; but
        # "__bo" + "bold__" is emphasis, and "**bo" likewise —
        # markdown markers before the fragment are not a word
        # boundary problem (P51B5-A: "**bobold**").
        return None
    first = re.match(r"(?:[A-Za-z]+(?:['’][A-Za-z]+)?"
                     r"|[\u0900-\u097f]+)", continuation)
    if not first or len(first.group(0)) <= len(fragment.group(0)):
        return None
    if first.group(0).lower().startswith(
            fragment.group(0).lower()):
        return prefix[:start] + continuation
    return None


def _markdown_block_join(tail: str, head: str,
                         text: str) -> str | None:
    # P51B12-A: a finished table row glued the next row onto
    # its line ("| A | B || 1 | 2 |", breaking the table), a
    # blockquote line glued the next quote line, a finished
    # heading glued its body ("# HeadingBody…"), a rule glued
    # the next section, closing bold/italic/code glued the
    # next word, and an emoji glued the word after it. A
    # heading cut mid-word ("# Grav" + "ity") still glues:
    # only a capital/digit body starts the new paragraph.
    _last_line = tail.rsplit("\n", 1)[-1].strip()
    if not text[:1].isspace() and (
            _last_line.startswith("|")
            and _last_line.endswith("|")
            and head.startswith("|")
            or _last_line.startswith(">")
            and head.startswith(">")):
        return f"{tail}\n{head}"
    if re.fullmatch(r"#{1,6}\s+\S.*", _last_line) \
            and (head[:1].isupper() or head[:1].isdigit()
                 or re.match(r"(?:[-*+]\s|\d+[.)]\s|#{1,6}\s|>)",
                             head)) \
            and not text[:1].isspace():
        return f"{tail}\n\n{head}"
    # P51B14-A: a setext heading underline glued its body
    # ("Title\n===body"), a footnote definition glued onto
    # its reference ("[^1][^1]: note"), and a degree/subscript
    # tail glued the next word ("90\u00b0is", "H\u2082Ois").
    if not text[:1].isspace() and (
            re.fullmatch(r"={3,}", _last_line)
            and head[:1].isalnum()
            or re.match(r"\[\^[^\]]+\]:", head)):
        return f"{tail}\n\n{head}"
    if re.fullmatch(r"(?:-{3,}|\*{3,}|_{3,})", _last_line) \
            and (head[:1].isalnum() or head[:1] == "#") \
            and not text[:1].isspace():
        return f"{tail}\n\n{head}"
    if (head[:1].isalnum() or head.startswith("**")) \
            and not text[:1].isspace() and (
            re.search(r"\*\*[^*]+\*\*$", tail)
            or re.search(r"(?<!\*)\*[^*]+\*$", tail)
            or re.search(r"`[^`]+`$", tail)
            # P51B13-A: closing strike/math/quote glued next word.
            or re.search(r"~~[^~]+~~$", tail)
            or re.search(r"\$\$[^$]+\$\$$", tail)
            or re.search(r"\$[^$\n]+\$$", tail)
            or re.search(r'"[^"]+"$', tail)
            or re.search(r"'[^']+'$", tail)
            or tail.endswith("\u00b0")
            or re.search(r"\u00b0[CF]$", tail)
            or re.search(r"[\u2080-\u2089][A-Za-z]$", tail)
            or (tail[-1:] and (0x1F000 <= ord(tail[-1]) <= 0x1FAFF
                               or 0x2600 <= ord(tail[-1]) <= 0x27BF))):
        return f"{tail} {head}"
        return None



def _same_label(tail: str, head: str) -> bool:
    # P51B18-A: the same Note:/Warning:/Tip:/Example:/Caution:/
    # Important:/Summary:/Conclusion: label on both sides
    # proves a new section, like Ans: -> Ans:.
    # P51B19-A: Problem->Solution, Cause->Effect,
    # Before->After, Input->Output, Summary->Conclusion,
    # Tip->Note and सारांश->निष्कर्ष/प्रश्न->उत्तर glued while
    # Note->Warning took a line; any labelled section on
    # both sides proves the new line.
    labels = (r"(Note|Warning|Tip|Example|Caution|Important|"
              r"Summary|Conclusion|Introduction|Problem|"
              r"Solution|Cause|Effect|Before|After|Input|"
              r"Output|Question|Answer|Pros|Cons|Advantages|"
              r"Disadvantages|सारांश|निष्कर्ष|प्रश्न|उत्तर|"
              r"लाभ|हानि|"
              # P51B20-A: Advantage/Definition/Formula/
              # Given/Theorem/Statement/Claim/Hypothesis/
              # Do/True/Morning and फायदा/कारण/उदाहरण label
              # pairs glued while Pros/Cons took a line.
              r"Advantage|Disadvantage|Definition|Formula|"
              r"Given|Find|Theorem|Proof|Statement|Reason|"
              r"Claim|Evidence|Hypothesis|Observation|"
              r"Inference|Do|Don't|Avoid|True|False|"
              r"Morning|Evening|फायदा|नुकसान|कारण|परिणाम|"
              r"उदाहरण|व्याख्या|"
              # P51B21-A: Reason->Result, Benefits->Drawbacks,
              # Old->New, Known->Unknown, Start->End, Myth->
              # Fact, Right->Wrong, Day->Night, Theory->
              # Practice, Hindi->English, Singular->Plural,
              # समस्या->समाधान label pairs glued likewise.
              r"Result|Benefits|Drawbacks|Old|New|To find|"
              r"Known|Unknown|Start|End|Trick|Myth|Fact|"
              r"Right|Wrong|Correct|Incorrect|Yes|No|For|"
              r"Against|Day|Night|Summer|Winter|Theory|"
              r"Practice|Explanation|Hindi|English|Singular|"
              r"Plural|Present|Past|Active|Passive|Direct|"
              r"Indirect|समस्या|समाधान|सही|गलत|सत्य|असत्य|"
              r"दिन|रात|"
              # P51B22-A: Good/Bad, Hot/Cold, Fast/Slow,
              # Public/Private, Online/Offline, Strength/
              # Weakness, Demand/Supply, Profit/Loss,
              # Teacher/Student and अच्छा/बुरा label pairs
              # glued while Day/Night took their own line.
              r"Good|Bad|Hot|Cold|Fast|Slow|High|Low|Big|Small|Easy|"
              r"Hard|Simple|Complex|Safe|Unsafe|Legal|Illegal|Public|"
              r"Private|Local|Global|Online|Offline|Digital|Analog|"
              r"Manual|Automatic|Free|Paid|Open|Closed|Full|Empty|"
              r"First|Last|Top|Bottom|Left|Right|North|South|East|"
              r"West|Urban|Rural|Modern|Traditional|Natural|"
              r"Artificial|Positive|Negative|Strength|Weakness|"
              r"Strengths|Weaknesses|Opportunity|Threat|"
              r"Opportunities|Threats|Demand|Supply|Income|Expense|"
              r"Revenue|Cost|Profit|Loss|Assets|Liabilities|Debit|"
              r"Credit|Import|Export|Buyer|Seller|Teacher|Student|"
              r"Doctor|Patient|Father|Mother|Brother|Sister|Husband|"
              r"Wife|King|Queen|अच्छा|बुरा|गर्म|ठंडा|तेज़|धीमा)")
    tail_label = re.search(rf"(?:^|\n)\s*{labels}:", tail)
    head_label = re.match(rf"{labels}:", head)
    return bool(tail_label and head_label)


def _list_indent_join(tail: str, head: str,
                      text: str) -> str | None:
    # P51B13-A: a bare decimal cut ("3." + "14 is pi") was
    # read as a numbered list and spaced apart.
    if re.fullmatch(r"\d+\.", tail) and head[:1].isdigit():
        return f"{tail}{head}"
    if re.search(r"(?:^|\n)\d{1,3}[.)]$", tail) \
            and head[:1].isalnum():
        return f"{tail} {head}"
    if tail.endswith(" /") and head[:1].isalnum() \
            and not text[:1].isspace():
        return f"{tail} {head}"  # P51B13-A: "Hello /world"
    # P51B13-A: letter/parenthesised/nested list items glued
    # onto the previous item ("a) Firstb) Second",
    # "  - nested  - next"); indent is kept on its own line.
    # P51B14-A: roman/Devanagari-letter items glued onto the
    # previous item ("i. Firstii. Second", "\u0915) ...\u0916)")
    # while a)/1. items took their own line (JS already did
    # roman via \w+, so display and saved disagreed).
    _item = (r"(?:[-*+\u2022]|\d+[.)]|"  # P51B16-A bullet
             r"(?:i{1,3}|iv|v|vi{0,3}|ix|x)[.)]|[A-Za-z][.)]|"
             r"[\u0900-\u097f][.)]|\([A-Za-z0-9]+\))")
    if re.search(rf"(?:^|\n)\s*{_item}\s+\S", tail,
                 flags=re.IGNORECASE) \
            and re.match(rf"{_item}\s", head,
                         flags=re.IGNORECASE):
        return f"{tail}\n{text.lstrip(chr(10))}"
    _joined = f"{tail}\n{text}" if re.match(
        r"(?:\t| {2,})\S", text) and (
        tail.endswith(":")
        or re.match(r"(?:return|pass|print|if|for|while)\b",
                    head)) else None  # P51B13-A indented code
    # P51B15-A: a labelled numbered section glued onto the
    # previous one ("Step 1: Open itStep 2: Close it",
    # "Q1. WhatQ2. Why", "प्रश्न 1: क्याप्रश्न 2: क्यों") and a
    # bold-label section likewise ("**Q:** What**A:** This").
    # The same label on both sides (or a Q/A, Pros/Cons pair)
    # proves a new section; a complete-word prose cut still
    # glues, as before.
    # P51B25-A: after a sentence terminator the paragraph break
    # below owns the join ("First part." + "Second part." kept
    # only one newline via the First/Second label rule).
    if not text[:1].isspace() and not tail.endswith(
            (".", "!", "?", "।")):
        _label = (r"(?:Step|Part|Chapter|Question|Example|"
                  r"Case|Method|Day|Level|Rule|Note|Figure|"
                  r"Table|Unit|Lesson|Section|Topic|Week|Option|"
                  r"Phase|Round|Match|Game|Set|Act|Scene|Verse|"
                  r"Line|Point|Tip|Stanza|Couplet|Hymn|Psalm|"
                  r"Module|Lecture|Session|चरण|प्रश्न|"  # P51B22-A
                  r"भाग|अध्याय|उदाहरण)")
        # P51B16-A: word-number/letter labels glued too
        # ("Step one: doStep two:", "Section A: xSection B:")
        # and plain Q:/A:, Question:/Answer:, Note:/Warning:
        # pairs glued while their bold twins took a line.
        _num = (r"(?:\d+|[A-Za-z]|one|two|three|four|five|"
                r"six|seven|eight|nine|ten)")
        # P51B17-A: dash-labelled sections glued too
        # ("Step 1 - openStep 2 - close").
        # P51B119-A: the JS mirror matches these labels
        # case-insensitively, so a lowercase restart
        # ("Step 1: Open it" + "step 2: Close it") showed a
        # new line on screen but was SAVED glued ("itstep").
        # Saved now takes the same line break as display.
        _tail_label = re.search(
            rf"(?:^|\n)\s*(?:\*\*)?({_label})\s+{_num}"
            r"(?:\s*[:.)]|\s+[-–—])",
            tail, flags=re.IGNORECASE)
        _head_label = re.match(
            rf"(?:\*\*)?({_label})\s+{_num}"
            r"(?:\s*[:.)]|\s+[-–—])", head,
            flags=re.IGNORECASE)
        if (_tail_label and _head_label and (
                _tail_label.group(1).lower()
                == _head_label.group(1).lower())
                or re.search(r"(?:^|\n)\s*Q\.?\d+[.)]\s", tail,
                              flags=re.IGNORECASE)  # P51B119-A
                and re.match(r"Q\.?\d+[.)]\s", head,
                             flags=re.IGNORECASE)
                or re.search(
                    r"(?:^|\n)\s*\*\*[^*\n]{1,40}:\*\*", tail)
                and re.match(r"\*\*[^*\n]{1,40}:\*\*", head)
                or re.search(r"(?:^|\n)\s*(?:Pros|Advantages):",
                             tail)
                and re.match(r"(?:Cons|Disadvantages):", head)
                or re.search(r"(?:^|\n)\s*(?:Q|Question):", tail)
                and re.match(r"(?:A|Answer):", head)
                or re.search(r"(?:^|\n)\s*Note:", tail)
                and re.match(r"Warning:", head)
                # P51B17-A: Ans:/numbered-colon/First-Second
                # sections glued ("Ans: thisAns: that",
                # "1: open2: close", "First, doSecond, do").
                or re.search(r"(?:^|\n)\s*Ans:", tail)
                and re.match(r"Ans:", head)
                or re.search(r"(?:^|\n)\s*\d{1,3}:\s", tail)
                and re.match(r"\d{1,3}:\s", head)
                or re.search(
                    r"(?:^|\n)\s*(?:First|Firstly)[,:]?\s", tail)
                and re.match(r"(?:Second|Secondly)[,:]?\s",
                             head)
                # P51B18-A: same-label Note/Warning/Tip/Example
                # sections glued ("Note: thisNote: that") while
                # Ans:/Note->Warning took their own line; Laabh->
                # Haani, Finally->In conclusion and Hindi
                # ordinal sections likewise.
                or _same_label(tail, head)
                or re.search(
                    r"(?:^|\n)\s*(?:Laabh|लाभ):", tail)
                and re.match(r"(?:Haani|हानि):", head)
                or re.search(
                    r"(?:^|\n)\s*Finally[,:]?\s", tail)
                and re.match(r"In conclusion[,:]?\s", head)
                or re.search(
                    r"(?:^|\n)\s*(?:पहला|पहली|Pehla)[\s:]", tail)
                and re.match(r"(?:दूसरा|दूसरी|Doosra|Dusra)[\s:]",
                             head)):
            _joined = f"{tail}\n{head}"
    return _joined


def _code_statement_join(prefix: str, text: str) -> bool:
    # P51B16-A: a complete code statement glued the next
    # statement onto its line ("print(1)print(2)",
    # "x = 5y = 6" inside the fence) — broken code. A
    # closing bracket/semicolon tail, or an assignment/
    # keyword head after a value tail, proves a new line;
    # a split word/expression ("pri"+"nt(1)",
    # "foo("+"bar)") still glues exactly.
    # P51B17-A: import/JS-declaration statements glued too
    # ("import osimport sys", "let x = 1let y = 2"), and a
    # return/pass tail glued the next statement
    # ("return xy = 2"). A keyword head after a word tail, or
    # any statement head after a return/pass/break/continue
    # line, proves the new line; split words still glue.
    return bool(text and not prefix.endswith(("\n", " ", "\t"))
                and (prefix[-1:] in ")]};"
                     and re.match(r"[A-Za-z_#]", text)
                     or prefix[-1:].isdigit()
                     and re.match(
                         r"(?:[A-Za-z_]\w*\s*=(?!=)|return\b|"
                         r"if\b|for\b|while\b|def\b|class\b|"
                         r"import\b|from\b|print\b)", text)
                     or (prefix[-1:].isalnum()
                         or prefix[-1:] in "_'\"")
                     and re.match(
                         r"(?:import|from|let|var|const)\s+\w",
                         text)
                     or re.search(
                         r"(?:^|\n)\s*(?:return\b.*|pass|break|"
                         r"continue)$", prefix)
                     and re.match(
                         r"(?:[A-Za-z_]\w*\s*=(?!=)|return\b|"
                         r"if\b|for\b|while\b|def\b|class\b|"
                         r"import\b|from\b|print\b|let\b|var\b|"
                         r"const\b)", text)))


# Defect B (owner Continue screenshot): a model told to carry on
# inside the open block often answers "Here is the full code:" and
# restarts the whole file in a new fence. Glued verbatim that put
# the preamble inside the code and duplicated the file (the old
# repeated-tail window also stopped at 2,000 chars, so a long HTML
# file restarted in full). The preamble, the reopened fence and a
# restarted copy of the code already present are dropped; only
# the missing remainder joins the same block. JS mirror:
# continuation_join.js, case for case.
_PREAMBLE = re.compile(
    # Refine A: "Sure! Here is…", "Of course — continuing…",
    # "Sorry about that, here is the rest:" glued the preamble
    # inside the code; a greeting/apology lead-in is the same
    # preamble, never code.
    r"(?i)^\s*(?:(?:sure|of course|certainly|great|okay|ok|"
    r"absolutely|no problem)[!,.—–-]?\s+)?"
    r"(?:sorry[^\n,]{0,40},\s*)?(?:\.\.\.|…)?\s*"
    r"(?:here(?:'s| is)|continuing|continued|"
    r"the (?:completed|complete|full|rest(?: of)?)|"
    r"complete(?:d)? (?:code|reply|file)|full code|"
    r"remaining (?:code|part))\b[^\n]{0,100}[:.]\s*\n")


def _prose_line(line: str) -> bool:
    # A preamble line, never code: short, no code punctuation, and
    # sentence-shaped or carrying a lead-in word.
    return (0 < len(line) <= 120
            and not re.search(r"[{}();=<>]", line)
            and (line.rstrip().endswith((":", ".", "!", "।"))
                 or re.search(
                     r"(?i)\b(?:here|continu\w*|rest|complete\w*|"
                     r"full|remaining|code|reply|file)\b", line)))


def _strip_reopen(text: str, open_fence: str = "") -> str:
    """Drop a continuation preamble and/or reopened fence line.

    Round L-A: only a fence that could reopen the still-open
    block (same character, at least as long) is a reopen. A
    shorter or other-character fence inside a ````markdown /
    ~~~ block is inner content — stripping it ate the inner
    example's closing fence and left the block broken.
    """
    def _can_reopen(fence: str) -> bool:
        return (not open_fence
                or (fence[0] == open_fence[0]
                    and len(fence) >= len(open_fence)))
    # PPT lane B: loop — "```\\nHere is the rest:\\n```html" hid its
    # preamble behind a bare fence, so one pass glued it into the
    # code and left a second block. Each pass drops one layer.
    for _ in range(3):
        before = text
        text = text.lstrip("\n")
        preamble = _PREAMBLE.match(text)
        if preamble:
            text = text[preamble.end():].lstrip("\n")
        # Refine A: a short plain line before a reopened fence is
        # a preamble even without its colon. PPT lane B: small
        # models write two or three such lines ("I will continue
        # the code now. / The remaining part completes the game:")
        # before the fence — up to four prose lines, all of them
        # sentence-shaped, are the same preamble.
        lines = text.split("\n")
        for at in range(1, min(5, len(lines))):
            fence = _FENCE_LINE.match(lines[at])
            if fence and fence.group(2) \
                    and _can_reopen(fence.group(1)) \
                    and fence.group(1)[0] not in fence.group(2) \
                    and all(_prose_line(line) or not line.strip()
                            for line in lines[:at]) \
                    and any(line.strip() for line in lines[:at]):
                text = "\n".join(lines[at:])
                break
            if lines[at].strip() and not _prose_line(lines[at]):
                break
        first, sep, rest = text.partition("\n")
        match = _FENCE_LINE.match(first)
        if match and _can_reopen(match.group(1)) \
                and match.group(1)[0] not in (match.group(2) or ""):
            if match.group(2):
                text = rest if sep else ""
            elif sep and re.search(
                    r"(?m)^[ \t]*" + re.escape(match.group(1)[0])
                    + r"{3,}[ \t]*$", rest):
                # Refine A: a bare reopened fence (``` remainder
                # ```) is a reopen, not a close — a later bare
                # fence closes the block. Close-then-prose keeps
                # its fence.
                text = rest
        if text == before:
            break
    return text


def _open_code(prefix: str) -> str:
    """Code already inside the still-open fence ('' if none)."""
    open_at = None
    open_fence = ""
    pos = 0
    for line in prefix.split("\n"):
        match = _FENCE_LINE.match(line)
        if match and match.group(1)[0] not in (match.group(2) or ""):
            if open_at is None:
                open_at = pos + len(line) + 1
                open_fence = match.group(1)
            elif match.group(1)[0] == open_fence[0] \
                    and len(match.group(1)) >= len(open_fence) \
                    and not match.group(2):
                open_at = None
                open_fence = ""
        pos += len(line) + 1
    return prefix[open_at:] if open_at is not None else ""


def _open_fence(prefix: str) -> str:
    """The still-open fence itself ('' when no fence is open)."""
    open_fence = ""
    for line in prefix.split("\n"):
        match = _FENCE_LINE.match(line)
        if match and match.group(1)[0] not in (match.group(2) or ""):
            if not open_fence:
                open_fence = match.group(1)
            elif (match.group(1)[0] == open_fence[0]
                    and len(match.group(1)) >= len(open_fence)
                    and not match.group(2)):
                open_fence = ""
    return open_fence


def _restart_tail(code: str, text: str) -> str | None:
    """Remainder after a restarted copy of ``code``, else None.

    A restart still streaming (text is a head of the code already
    present) yields '' so the screen holds the prefix instead of
    painting the file twice.
    """
    if not code.strip() or not text.strip():
        return None
    if text.startswith(code):
        return text[len(code):]
    if code.startswith(text):
        return ""
    # Refine A: a restarted file whose lines drifted only in
    # trailing spaces / indent (or CRLF, normalised by the
    # caller) duplicated the whole file. Lines match stripped;
    # the cut last line must be a prefix of its restarted line,
    # so only the true remainder joins. A changed line is not a
    # restart and is never eaten.
    code_lines = code.split("\n")
    text_lines = text.split("\n")
    n = len(code_lines)
    if n >= 2 and len(text_lines) >= n and all(
            code_lines[i].strip() == text_lines[i].strip()
            for i in range(n - 1)):
        last = code_lines[-1].strip()
        restarted = text_lines[n - 1].lstrip()
        if not last:
            return "\n".join(text_lines[n - 1:])
        if restarted.startswith(last):
            rest = restarted[len(last):]
            return "\n".join([rest, *text_lines[n:]]) \
                if rest or len(text_lines) > n else ""
    m = len(text_lines)
    if 1 <= m <= n and text_lines[-1].strip() and all(
            code_lines[i].strip() == text_lines[i].strip()
            for i in range(m - 1)) and code_lines[m - 1].strip(
            ).startswith(text_lines[-1].strip()):
        return ""  # drifted restart still streaming
    return None


def _merge_split_fences(text: str) -> str:
    # Close + reopen of the same block mid-continuation
    # ("```\n```html\n") is one block, not two.
    text = re.sub(r"\n(`{3,}|~{3,})[ \t]*\n[ \t]*\n?[ \t]*\1[^\n]*\n",
                  "\n", text)
    # PPT lane B: the same split with a lead-in between the fences
    # ("```\nNow the rest:\n```html\n") stacked a second html block
    # under the main code (owner PPT 9/10). One or two prose lines
    # between close and reopen of the same fence are that lead-in,
    # never a reason to split the file; real prose after code
    # (no reopened fence) is untouched.
    def _merge(match: re.Match) -> str:
        lines = [line for line in match.group(2).split("\n")
                 if line.strip()]
        return "\n" if lines and all(
            _prose_line(line) for line in lines) else match.group(0)

    return re.sub(
        r"\n(`{3,}|~{3,})[ \t]*\n((?:[^\n]{1,120}\n){1,2}?)"
        r"[ \t]*\1[^\n]*\n", _merge, text)


def _fence_join(prefix: str, continuation: str) -> str:
    # Refine A: CRLF continuations never matched the LF prefix,
    # so a restarted file duplicated and saved mixed endings.
    text = _strip_reopen(
        continuation.replace("\r\n", "\n").replace("\r", "\n"),
        _open_fence(prefix))
    tail = _restart_tail(_open_code(prefix), text)
    if tail is not None:
        text = tail
        if not text:
            return prefix
    text = _merge_split_fences(_drop_repeated_tail(prefix, text))
    # P51B11-A: a closing fence glued onto the last code
    # line ("print(1)```") never closes the block, so the
    # finished code rendered as still-open. The fence is
    # its own line; code itself still glues exactly.
    if _FENCE_LINE.match(text.strip()) \
            and not prefix.endswith("\n"):
        return prefix + "\n" + text.strip()
    # Round L-A: a fence line that starts the continuation
    # (the inner example's close inside a ````/~~~ block, or
    # the block's own close before prose) glued onto the cut
    # code line ("x = 1```") and never closed anything. A
    # fence is its own line, whatever follows it.
    _first = _FENCE_LINE.match(text.split("\n", 1)[0])
    if _first and _first.group(1)[0] not in (_first.group(2) or "") \
            and not prefix.endswith("\n"):
        return prefix + "\n" + text
    # P51B13-A: an indented next code line glued onto the
    # cut line ("def f():" + "    return 1" in one line,
    # a syntax error) — indent proves a new line.
    if re.match(r"(?:\t| {2,})\S", text) \
            and not prefix.endswith(("\n", " ")):
        return prefix + "\n" + text
    # P51B18-A: a block opener cut at its colon glued its body
    # onto the opener line ("def f():return 1", "while True:
    # move()") — valid but unreadable, and the body indent was
    # lost. The opener's own indent + 4 is the body line.
    _opener = re.search(
        r"(?:^|\n)([ \t]*)(?:def|class|if|elif|else|for|while|"
        r"try|except|finally|with)\b[^\n]*:\s*$", prefix)
    if _opener and re.match(
            r"(?!(?:else|elif|except|finally)\b)[A-Za-z_#'\"]",
            text):
        return prefix.rstrip() + "\n" + _opener.group(1) \
            + "    " + text
    # Glue exactly where it stopped: a blank line here splits
    # the cut line (range(\n\n10)) into a syntax error.
    if _code_statement_join(prefix, text):
        return prefix + "\n" + text
    return prefix + text


def join_continuation(prefix: str, continuation: str) -> str:
    """Join a length-cut reply with its continuation, coherently."""
    if not prefix:
        return continuation
    if not continuation:
        return prefix
    restarted = _partial_word_restart(prefix, continuation)
    if restarted is not None:
        return restarted
    # P51B6-A: a digit fragment restarted whole ("Year 202" +
    # "2026 plan", "status 20" + "200 OK") glued into a wrong
    # number. A >=2-digit fragment that is a proper prefix of
    # the continuation's number is the model re-emitting the
    # cut number; a plain digit cut ("12" + "34") still glues,
    # and a bare shared number ("42" + "42") is never eaten.
    # P51B7-B: a decimal/version restart ("Pi is 3.1" +
    # "3.14159", "Version 1.2" + "1.2.3") glued into a wrong
    # number ("3.13.14159") — the digit rule below excludes a
    # fragment after a dot. A dotted number the continuation
    # properly extends replaces the cut fragment; a bare shared
    # number ("3.14" + "3.14 is pi") is never eaten.
    _decimal = re.search(r"(?<![\d.])(\d+(?:\.\d+)+)$", prefix)
    if _decimal:
        _dnum = re.match(r"\d+(?:\.\d+)+", continuation)
        if _dnum and len(_dnum.group(0)) > len(_decimal.group(1)) \
                and _dnum.group(0).startswith(_decimal.group(1)):
            return prefix[:_decimal.start(1)] + continuation
    _digits = re.search(r"(?<![\d.,])(\d{2,})$", prefix)
    if _digits:
        _num = re.match(r"\d+", continuation)
        if _num and len(_num.group(0)) > len(_digits.group(1)) \
                and _num.group(0).startswith(_digits.group(1)):
            return prefix[:_digits.start(1)] + continuation
    if unclosed_fence_language(prefix) is not None:
        return _fence_join(prefix, continuation)
    # Defect B: the cut landed just after a closing fence and the
    # continuation opens a fresh block — that is the same reply's
    # code carrying on, so merge into the one block instead of
    # gluing "``````html" or stacking a second block. Only when
    # the prefix ends at the fence and the continuation really is
    # a reopened block (preamble allowed); prose after code and a
    # plain-prose continuation keep the prose join below.
    closed = re.search(r"\n[ \t]*(`{3,}|~{3,})[ \t]*\n?$", prefix)
    continuation = continuation.replace("\r\n", "\n").replace("\r", "\n")
    reopened = continuation.lstrip("\n")
    preamble = _PREAMBLE.match(reopened)
    if preamble:
        reopened = reopened[preamble.end():].lstrip("\n")
    fence = _FENCE_LINE.match(reopened.split("\n", 1)[0])
    if closed and fence and fence.group(2) \
            and fence.group(1)[0] not in fence.group(2):
        stripped = _strip_reopen(continuation)
        body = prefix[:closed.start() + 1]
        opener = list(re.finditer(
            r"(?m)^[ \t]*(`{3,}|~{3,})[^\n]*\n", body))
        code = body[opener[-1].end():] if opener else ""
        tail = _restart_tail(code, stripped)
        if tail == "":
            return prefix
        text = _merge_split_fences(
            _drop_repeated_tail(body, tail if tail is not None
                                else stripped))
        if not body.endswith("\n"):
            body += "\n"
        return body + text.lstrip("\n")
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
    # P51B8-A: an abbreviation/acronym dot is not a sentence end —
    # "Dr." + "Sharma", "U.S." + "Army" gained a paragraph break,
    # and "U.S." + "A. is big" split the acronym itself.
    _token = tail.rsplit(None, 1)[-1] if tail.split() else tail
    if re.fullmatch(r"(?:[A-Z]\.){2,}", _token) \
            and re.match(r"[A-Z]\.", head):
        return f"{tail}{head}"
    # P51B9-A: an abbreviation before a NUMBER ("approx." +
    # "50 log", "Jan." + "15 ko", "Rs." + "500") gained a
    # paragraph break — the join above only allowed a capital.
    # Months/Rs/etc are the same abbreviation form.
    if (head[:1].isupper() or head[:1].isdigit()) and (
            re.fullmatch(r"(?:[A-Z]\.)+", _token)
            or re.fullmatch(
                r"(?:Dr|Mr|Mrs|Ms|Prof|St|Sr|Jr|vs|approx|fig|no|"
                r"etc|Rs|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|"
                r"Nov|Dec)\.",
                _token, flags=re.IGNORECASE)):
        return f"{tail} {head}"
    # P51B9-A: a URL/email cut at its dot spaced apart
    # ("https://example." + "com" -> "example. com"); the last
    # token carrying ://, www. or @ is one address, glued.
    if tail.endswith(".") and head[:1].isalnum() and (
            "://" in _token or "@" in _token
            or _token.lower().startswith("www.")):
        return f"{tail}{head}"
    # P51B9-A: percent/operator/closing-mark/number cuts glued
    # the next word on ("50%" + "discount", "x =" + "5",
    # "3.14" + "is pi", "(hello)" + "world"). One space; a
    # short unit after a number ("100" + "km") still glues.
    # P51B10-A: a numbered-list cut ("1." + "First") gained a
    # paragraph break; a mailto/filename cut spaced apart
    # ("mailto:" + "a@b.com", "file." + "txt").
    _listed = _list_indent_join(tail, head, text)  # P51B13-A
    if _listed is not None:
        return _listed
    if tail.endswith(":") and re.match(
            r"(?:mailto|tel):$", _token, flags=re.IGNORECASE):
        return f"{tail}{head}"
    if re.fullmatch(r"[A-Za-z0-9_-]+\.", _token) and re.match(
            r"(?:txt|pdf|py|js|html|css|json|csv|md|docx|xlsx|"
            r"png|jpg|jpeg|zip)(?:\s|$|[.,;:!?])", head,
            flags=re.IGNORECASE):
        return f"{tail}{head}"
    if not text[:1].isspace() and head[:1].isalnum() and (
            tail.endswith(("%", ")", "]", "}", "\u201d", "\u2019"))
            # P51B10-A: operator cuts glued ("a ==" + "b").
            or re.search(r"\s(?:==|!=|<=|>=|\+=|-=|\*=|/=|"
                         r"\*\*|//|&&|\|\||<<|>>|[=+<>&|^])$", tail)
            or (tail[-1:].isdigit() and re.match(r"[A-Za-z]+", head)
                and (len(re.match(r"[A-Za-z]+", head).group(0)) >= 3
                     or "." in _token))):
        return f"{tail} {head}"
    # P51B11-A: an em/en-dash cut glued the next word on
    # ("Hello —" + "world"), a finished list item glued the
    # next item onto its line ("- First item" + "- Second"),
    # a bare bullet glued its text ("Steps:\n-" + "Do this"),
    # a complete filename glued the next word ("file.txt" +
    # "now"), and a list comma glued its next number
    # ("[1, 2," + "3]") while a grouping comma ("1," +
    # "00,000") still glues.
    # P51B89-A: only the spaced dash style ("Hello —") takes a
    # space after; a glued dash ("Wait—" + "—then", FIX48-B
    # repeat stripped) stays glued, not half-spaced.
    if tail.endswith((" —", " –")) and head[:1].isalnum() \
            and not text[:1].isspace():
        return f"{tail} {head}"
    if re.search(r"(?:^|\n)\s*(?:[-*+]|\d+[.)])\s+\S", tail) \
            and re.match(r"(?:[-*+]\s|\d+[.)]\s)", head) \
            and not text[:1].isspace():
        return f"{tail}\n{head}"
    if re.search(r"(?:^|\n)\s*[-*+]$", tail) \
            and head[:1].isalnum() and not text[:1].isspace():
        return f"{tail} {head}"
    if re.search(r"\.(?:txt|pdf|py|js|html|css|json|csv|md|"
                 r"docx|xlsx|png|jpg|jpeg|zip)$", _token,
                 flags=re.IGNORECASE) \
            and re.match(r"[A-Za-z]{3,}", head) \
            and not text[:1].isspace():
        return f"{tail} {head}"
    if tail.endswith(",") and ", " in tail.rsplit("\n", 1)[-1] \
            and head[:1].isdigit() and not text[:1].isspace():
        return f"{tail} {head}"
    _block = _markdown_block_join(tail, head, text)
    if _block is not None:
        return _block
    # P51B7-B: a list/heading after a colon cut glued onto the
    # same line ("Items: - one", "Steps: 1. First"), so the
    # markdown list never rendered. It starts on its own line.
    if tail.endswith(":") and re.match(
            r"(?:[-*+]\s|\d+[.)]\s|#{1,6}\s)", head):
        return f"{tail}\n{head}"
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
    # P51B6-A: both sides carried the space ("Hello " +
    # " world" saved a double space), and an ellipsis cut
    # glued the next word on ("Wait…" + "then").
    if prefix.endswith(" ") and text.startswith(" "):
        return prefix + text.lstrip(" ")
    if tail.endswith("…") and head[:1].isalpha() \
            and not text[:1].isspace():
        return f"{tail} {head}"
    return prefix + text


__all__ = ["continuation_instruction", "join_continuation",
           "unclosed_fence_language"]
