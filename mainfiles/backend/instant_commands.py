"""backend.instant_commands — P48-WAKE instant no-model commands.

Deterministic commands parsed and run with NO model call, so they
work with no provider, no key, no net and a weak laptop — the
voice/chat floor from REQ-L-05. A spoken turn reaches here through
the same chat send a typed turn uses (voice session transcribes,
then sends), so voice and text share this router by construction.

Grammar is strict on purpose: a command must be the whole message
in a known shape. Anything else returns ``handled: False`` and the
normal chat pipeline (model) decides — the router never guesses,
never half-runs a compound request, and never fakes a capability
(wake word, general undo, OS volume/media/lock are answered
honestly as not available in this form of Sangam).

Commands: open <surface>, time/date, what needs me, note: <text>,
remind me to <text> [in N minutes/hours | tomorrow | at H[:MM]
am/pm], calculate <arithmetic> / what is <arithmetic>, speak
replies aloud on/off, stop (speaking), undo (honest scope), wake
word (honest not-available), instant help.

Writes (note/reminder) are the signed-in user's own explicit
command — the same consent as creating them in the UI — owner
scoped, and carry an undo handle the frontend can act on.
"""
from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any

_MAX_TEXT = 500

_HELP = (
    "Instant commands work with no model, no key and no internet:\n"
    "- Open image tab (or any Sangam place: documents, workflows, "
    "settings, calendar…)\n"
    "- What time is it? / What is today's date?\n"
    "- What needs me?\n"
    "- Note: buy milk  (saves a quick note)\n"
    "- Remind me to call home in 2 hours (or tomorrow, or at 5 pm)\n"
    "- Set a timer for 5 minutes\n"
    "- Are you listening? (honest microphone status)\n"
    "- Calculate 12 * 30 (also square/cube root, half/triple of 50, "
    "average of 10, 20 and 30, dedh sau jod pachas, "
    "das aur bees ka ausat, "
    "samay kya hai, kal ki tareekh kya hai)\n"
    "- Convert 5 km to miles\n"
    "- Speak replies aloud / Stop speaking replies\n"
    "- Stop (stops Sangam talking)\n"
    "- Undo (undoes your last instant note or reminder, even "
    "after a reload)\n"
    "Anything else goes to your chosen model as usual."
)

_WAKE_ANSWER = (
    "Wake word is not available yet, so Sangam is not listening "
    "for one — I will not pretend otherwise. The detector "
    "itself is now proven in the lab on sample audio (a small "
    "on-device keyword model, zero false 'hey Sangam' accepts "
    "in that test), but it is not bundled, Sangam has no "
    "always-on microphone capture outside a browser tab, and "
    "it has not been measured with your voice on your laptop. "
    "Use push-to-talk instead: hold the microphone button to "
    "talk, release to send, or start Voice conversation from "
    "the composer's More menu. The microphone is only on while "
    "you speak."
)

_LISTENING_ANSWER = (
    "No — Sangam is not always listening and cannot hear you "
    "right now. The microphone is only on while you dictate "
    "(hold the microphone button, or Ctrl+Shift+Space inside "
    "Sangam), and briefly at low level while Sangam speaks in "
    "a voice session so you can interrupt; that level check "
    "never records or sends audio. There is no wake word yet."
)

_UNDO_ANSWER = (
    "There is nothing to undo right now, so I have not undone "
    "anything."
)

_OS_ANSWER = (
    "I cannot do that instantly yet: Sangam runs in its own "
    "window and does not control your computer's volume, media, "
    "brightness or lock screen. That belongs to the desktop-app "
    "phase, with its own safety design. Nothing was changed."
)


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def _strip_prefix(text: str) -> str:
    """Drop a leading 'Sangam,' / 'please' so spoken forms match.

    FIX8-CHAT: 'Sangam, please …' and 'hey Sangam …' are how people
    actually speak to it; both prefixes may stack.
    FIX43-B: 'can/could/would you (please) …' is the same polite
    prefix — "can you remind me…" / "could you analyze…" fell
    through while the "please …" twin worked, so a no-model user
    got nothing for the most ordinary spoken form."""
    for _ in range(4):
        stripped = re.sub(r"^(?:hey\s+)?sangam[,!\s]+", "", text,
                          flags=re.IGNORECASE)
        stripped = re.sub(r"^please\s+", "", stripped,
                          flags=re.IGNORECASE)
        stripped = re.sub(
            r"^(?:can|could|would)\s+you\s+(?:please\s+)?", "",
            stripped, flags=re.IGNORECASE)
        if stripped == text:
            break
        text = stripped
    return text.strip()


_ONES = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4,
         "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
         "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
         "fourteen": 14, "fifteen": 15, "sixteen": 16,
         "seventeen": 17, "eighteen": 18, "nineteen": 19}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
         "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
# P51B77-B: arab..shankh and million/billion/trillion were
# missing here, so "one arab plus one arab" / "one million
# plus one million" fell through while "one lakh plus fifty
# thousand" answered.
_SCALES = {"shankh": 10**17, "padma": 10**15, "neel": 10**13,
           "trillion": 10**12, "kharab": 10**11,
           "billion": 10**9, "arab": 10**9, "million": 10**6,
           "crore": 10_000_000, "lakh": 100_000, "lac": 100_000,
           # P51B78-B: "50 hazaar plus 50 hazaar" / "5 sau plus
           # 5 sau" fell through while the jama twins answered.
           "thousand": 1_000, "hazaar": 1_000, "hazar": 1_000,
           "hundred": 100, "sau": 100}


def _word_number(tokens: list[str], i: int) -> tuple[int, int] | None:
    """Parse an English number phrase at tokens[i] ('one hundred
    and five', 'twenty-one', 'five lakh'); return (value, next_i)
    or None. Strict: a malformed phrase ('five five') is not a
    number, so ordinary chat is never hijacked."""
    def under_hundred(j: int) -> tuple[int, int] | None:
        if j < len(tokens) and tokens[j] in _TENS:
            value, j = _TENS[tokens[j]], j + 1
            if j < len(tokens) and tokens[j] in _ONES \
                    and 1 <= _ONES[tokens[j]] <= 9:
                value += _ONES[tokens[j]]
                j += 1
            return value, j
        if j < len(tokens) and tokens[j] in _ONES:
            return _ONES[tokens[j]], j + 1
        return None

    def under_thousand(j: int) -> tuple[int, int] | None:
        head = under_hundred(j)
        if head and head[0] < 10 and head[1] < len(tokens) \
                and tokens[head[1]] in ("hundred", "sau"):
            value, j = head[0] * 100, head[1] + 1
            if j < len(tokens) and tokens[j] == "and":
                j += 1
            tail = under_hundred(j)
            if tail:
                value += tail[0]
                j = tail[1]
            return value, j
        return head

    total, j, seen = 0, i, False
    for scale_word in ("shankh", "padma", "neel", "trillion",
                       "kharab", "billion", "arab", "million",
                       "crore", "lakh", "lac", "thousand",
                       "hazaar", "hazar"):
        group = under_thousand(j)
        if group and group[1] < len(tokens) \
                and tokens[group[1]] == scale_word:
            total += group[0] * _SCALES[scale_word]
            j, seen = group[1] + 1, True
            if j < len(tokens) and tokens[j] == "and":
                j += 1
    tail = under_thousand(j)
    if tail:
        total += tail[0]
        j, seen = tail[1], True
    if not seen or j == i:
        return None
    # A number word immediately after means the phrase was
    # malformed ('five five', 'ten twenty') — refuse it whole.
    if j < len(tokens) and (tokens[j] in _ONES or tokens[j] in _TENS
                            or tokens[j] in _SCALES):
        return None
    return total, j


def _normalise_word_numbers(low: str) -> str:  # noqa: PLR0912
    """'calculate five plus three' -> 'calculate 5 plus 3'.

    FIX13-E2E: voice transcription spells numbers out, so spoken
    sums fell through to the model and a no-model user got no
    answer. Only inside a calculate/what-is arithmetic shape:
    every token must be a number word, an operator word, percent
    or of — anything else returns the input unchanged."""
    match = re.fullmatch(
        r"(calculate|compute|what is|what's)\s+(.+)", low)
    # FIX23-E2E: bare "ten divided by four" is a whole-message
    # spoken sum (every token checked below); it fell through.
    prefix, body = (match.group(1), match.group(2)) if match \
        else ("calculate", low)
    tokens = body.replace("-", " ").split()
    # P51B77-B: money marks add no value ("₹1 lakh plus ₹50
    # thousand", "500 rupees plus 300 rupees" fell through).
    tokens = [t.lstrip("₹$") for t in tokens]
    # P51B78-B: invoice "500/- plus 300/-" fell through while
    # "500 rupees plus 300 rupees" answered; /- adds no value.
    tokens = [t[:-2] if t.endswith("/-") and len(t) > 2 else t
              for t in tokens]
    tokens = [t for t in tokens if t not in (
        "₹", "rupees", "rupee", "rupaye", "rupaya", "rupaiya", "रुपये", "रुपए")]
    allowed = (set(_ONES) | set(_TENS) | set(_SCALES) |
               {"and", "plus", "minus", "times", "divided",
                "multiplied", "by", "to", "the", "power", "of",
                "percent", "a", "an", "point", "half"})
    # FIX14-E2E: 'a thousand plus a hundred' has no ones/tens word,
    # so the old guard rejected it whole; 'five point five' and a
    # leading 'minus five' are equally ordinary spoken sums.
    # P51B77-B: digit+scale ("1 lakh plus 50 thousand", the
    # b76 remaining) has no number word either.
    has_number = any(t in _ONES or t in _TENS or t == "point"
                     for t in tokens) or any(
        re.fullmatch(r"[0-9][0-9,]*(?:\.[0-9]+)?k?", tokens[k])
        and k + 1 < len(tokens) and tokens[k + 1] in _SCALES
        for k in range(len(tokens))) or any(
        tokens[k] in ("a", "an") and k + 1 < len(tokens)
        and tokens[k + 1] in _SCALES for k in range(len(tokens))) or (
        tokens[:1] == ["minus"] and len(tokens) > 1)
    if not tokens or not has_number \
            or any(t not in allowed and not re.fullmatch(
                r"-?[0-9][0-9,]*(?:\.[0-9]+)?k?%?", t)
                for t in tokens):
        return low
    out, i, negate = [], 0, False
    while i < len(tokens):
        if i == 0 and tokens[i] == "minus":
            negate, i = True, 1
            continue
        if tokens[i] in ("a", "an", "half") and i + 1 < len(tokens) \
                and tokens[i + 1] in _SCALES:
            # "half lakh" = 50000: 0.5 x scale, via digit path.
            if tokens[i] == "half":
                out.append(_fmt_num(0.5 * _SCALES[tokens[i + 1]]))
                i += 2
                continue
            tokens[i] = "one"
        if tokens[i] in _SCALES and _SCALES[tokens[i]] <= 1_000:
            # P51B81-B: "fifty plus hundred" normalised to
            # "calculate 50 plus hundred" and fell through
            # while "50 plus hundred" answered; a bare scale
            # is 1x the scale here too. Doubles ("hundred
            # hundred plus fifty") hit the adjacent-number
            # guard below and stay unguessed.
            value, i = _fmt_num(float(_SCALES[tokens[i]])), i + 1
        elif tokens[i] in _ONES or tokens[i] in _TENS:
            parsed = _word_number(tokens, i)
            if parsed is None:
                return low
            value, i = str(parsed[0]), parsed[1]
        elif re.fullmatch(r"[0-9][0-9,]*(?:\.[0-9]+)?k?",
                          tokens[i]):
            raw = tokens[i].replace(",", "")
            if raw.endswith("k"):
                value = _fmt_num(float(raw[:-1]) * 1_000)
                i += 1
            elif i + 1 < len(tokens) and tokens[i + 1] in _SCALES:
                # P51B78-B: compound "1 lakh 50 thousand plus
                # 50 thousand" normalised to the broken
                # expression "100000 50000 + 50000" ("I cannot
                # calculate that") while the word twin answered
                # 200000. Merge descending digit+scale parts
                # (optional "and" between) and a bare tail
                # smaller than the last scale ("1 lakh 500").
                total = float(raw) * _SCALES[tokens[i + 1]]
                last_scale = _SCALES[tokens[i + 1]]
                i += 2
                while True:
                    j = i + 1 if tokens[i:i + 1] == ["and"] else i
                    if j + 1 < len(tokens) and re.fullmatch(
                            r"[0-9][0-9,]*(?:\.[0-9]+)?",
                            tokens[j]) and tokens[j + 1] in _SCALES \
                            and _SCALES[tokens[j + 1]] < last_scale:
                        total += (float(tokens[j].replace(",", ""))
                                  * _SCALES[tokens[j + 1]])
                        last_scale = _SCALES[tokens[j + 1]]
                        i = j + 2
                        continue
                    if j < len(tokens) and re.fullmatch(
                            r"[0-9][0-9,]*(?:\.[0-9]+)?",
                            tokens[j]) and float(
                                tokens[j].replace(",", "")) \
                            < last_scale and (
                                j + 1 >= len(tokens) or tokens[j + 1]
                                in ("plus", "minus", "times",
                                    "divided", "multiplied", "of",
                                    "percent")):
                        total += float(tokens[j].replace(",", ""))
                        i = j + 1
                    break
                value = _fmt_num(total)
            else:
                value, i = raw, i + 1
        else:
            out.append(tokens[i])
            i += 1
            continue
        if i < len(tokens) and tokens[i] == "point":
            digits, j = [], i + 1
            while j < len(tokens) and (
                    (tokens[j] in _ONES and _ONES[tokens[j]] <= 9)
                    or re.fullmatch(r"[0-9]", tokens[j])):
                digits.append(str(_ONES[tokens[j]])
                              if tokens[j] in _ONES else tokens[j])
                j += 1
            if not digits:
                return low
            value = f"{value}." + "".join(digits)
            i = j
        out.append(("-" if negate else "") + value)
        negate = False
    if negate:
        return low
    # P51B78-B: adjacent numbers left over ("1 lakh 2 lakh
    # plus 1", ascending/malformed) would become a broken
    # expression the calculator refuses; fall through whole
    # instead of answering "I cannot calculate that".
    def _is_num(tok):
        return bool(re.fullmatch(r"-?[0-9][0-9.]*(?:%|k)?", tok))
    if any(_is_num(out[k]) and (_is_num(out[k + 1]) or (
            out[k + 1] == "and" and k + 2 < len(out)
            and _is_num(out[k + 2])))
           for k in range(len(out) - 1)):
        return low
    return f"{prefix} " + " ".join(out)


def _parse_spoken_arithmetic(low: str) -> dict[str, Any] | None:
    low = _normalise_word_numbers(low)
    # FIX12-E2E: spoken arithmetic is how voice users ask — "what
    # is 15% of 200", "7 times 8", "100 divided by 4", "1,000 plus
    # 500" all fell through to the model, so a no-model user got no
    # answer to plain sums. Normalise spoken operators (only after
    # a calculate/what-is prefix, numbers only) into the same exact
    # calculator expression; anything else still falls through.
    # FIX16-E2E: bare '15% of 200' (no what-is) is the same sum.
    percent = re.fullmatch(
        r"(?:(?:calculate|compute|what is|what's)\s+)?"
        r"(-?[0-9][0-9,]*(?:\.[0-9]+)?)\s*(?:%|percent)\s+of\s+"
        r"(-?[0-9][0-9,]*(?:\.[0-9]+)?)", low)
    if percent:
        a = percent.group(1).replace(",", "")
        b = percent.group(2).replace(",", "")
        return {"command": "calculate",
                "expression": f"({a}/100)*{b}"}
    # FIX17-E2E: word-number percent ('fifteen percent of 200',
    # '15% of two hundred') and percent change ('10 percent
    # increase on 200') fell through to the model; average/sum of
    # a spoken list likewise. Strict whole-message shapes only.
    word_percent = re.fullmatch(
        r"(?:(?:calculate|compute|what is|what's)\s+)?(.+?)\s*"
        r"(?:%|percent)\s+of\s+(.+)", low)
    if word_percent:
        a = _number_value(word_percent.group(1))
        if a is None:
            hindi = _hindi_number_phrase(word_percent.group(1).split())
            a = _fmt_num(hindi) if hindi is not None else None
        b = _number_value(word_percent.group(2))
        if a is not None and b is not None:
            return {"command": "calculate",
                    "expression": f"({a}/100)*{b}"}
    change = re.fullmatch(
        r"(?:(?:calculate|compute|what is|what's)\s+)?(.+?)\s*"
        r"(?:%|percent)\s+(increase|decrease|more|less)\s+"
        r"(?:on|of|than)\s+(.+)", low)
    if change:
        a = _number_value(change.group(1))
        b = _number_value(change.group(3))
        if a is not None and b is not None:
            sign = "+" if change.group(2) in ("increase", "more") else "-"
            return {"command": "calculate",
                    "expression": f"({b}){sign}(({a}/100)*({b}))"}
    # FIX25-E2E: "product of 2 3 4" / "difference between 20 and
    # 5" / bare "100 divided by 4" fell through to the model —
    # the same plain-sums floor as sum/average/verb arithmetic.
    listing = re.fullmatch(
        r"(?:(?:calculate|compute|what is|what's)\s+)?(?:the\s+)?"
        r"(average|mean|sum|total|product)\s+of\s+(.+)", low)
    if listing:
        parts = [part.strip() for part in re.split(
            r",|\band\b", listing.group(2)) if part.strip()]
        values = [_number_value(part) for part in parts]
        if len(values) >= 2 and all(v is not None for v in values):
            if listing.group(1) == "product":
                expr = "*".join(f"({v})" for v in values)
            else:
                joined = "+".join(f"({v})" for v in values)
                expr = (f"({joined})/{len(values)}"
                        if listing.group(1) in ("average", "mean")
                        else joined)
            return {"command": "calculate", "expression": expr}
    difference = re.fullmatch(
        r"(?:(?:calculate|compute|what is|what's)\s+)?(?:the\s+)?"
        r"difference\s+between\s+(.+?)\s+and\s+(.+)", low)
    if difference:
        a = _number_value(difference.group(1))
        b = _number_value(difference.group(2))
        if a is not None and b is not None:
            hi, lo_v = (a, b) if float(a) >= float(b) else (b, a)
            return {"command": "calculate",
                    "expression": f"({hi})-({lo_v})"}
        return None
    # FIX26-E2E: bare "2 to the power of 10" (only the what-is
    # form worked), money forms "20% off 500" / "10 percent tip
    # on 1000" and "split 900 among 3 people" fell through to the
    # model — plain everyday sums a no-model user lost. Strict
    # whole-message, numbers only; look-alikes fall through.
    # Bare only: the calculate/what-is form already worked and
    # keeps its expression shape (FIX12 pin).
    power = re.fullmatch(
        r"(.+?)\s+(?:to the power(?: of)?|raised to"
        r"(?: the power of)?)\s+(.+)", low)
    if power:
        a = _number_value(power.group(1))
        b = _number_value(power.group(2))
        if a is not None and b is not None:
            return {"command": "calculate",
                    "expression": f"({a})**({b})"}
    money = re.fullmatch(
        r"(?:(?:calculate|compute|what is|what's)\s+)?(.+?)\s*"
        r"(?:%|percent)\s+(off on|off|discount on|tip on)\s+(.+)",
        low)
    if money:
        a = _number_value(money.group(1))
        b = _number_value(money.group(3))
        if a is not None and b is not None:
            expr = (f"({a}/100)*({b})" if money.group(2) == "tip on"
                    else f"({b})-(({a}/100)*({b}))")
            return {"command": "calculate", "expression": expr}
    split = re.fullmatch(
        r"(?:(?:calculate|compute|what is|what's)\s+)?"
        r"(?:split\s+(.+?)\s+(?:among|between)\s+(.+?)"
        r"|(.+?)\s+split\s+(?:among|between)\s+(.+?))"
        r"(?:\s+(?:equal\s+)?(?:people|persons|friends|parts?))?", low)  # P51B93-B dictated among-parts
    if split:
        total = _number_value(split.group(1) or split.group(3))
        count = _number_value(split.group(2) or split.group(4))
        if total is not None and count is not None \
                and float(count) > 0:
            return {"command": "calculate",
                    "expression": f"({total})/({count})"}
    # FIX27-E: everyday spoken sums a no-model user lost while
    # sibling forms/tools existed — "12 x 8" (only what-is worked),
    # fraction sums "1/2 + 1/3", "remainder of 17 divided by 5" /
    # "17 mod 5", GST "18% gst on 1000" / "gst on 1000 at 18
    # percent" (money tool has gst_add), simple/compound interest
    # (money tool has interest), "how many minutes in 3 hours"
    # (converter exists; only "3 hours in minutes" worked).
    # Strict whole-message, numbers only; look-alikes fall through.
    nxm = re.fullmatch(
        r"(?:(?:calculate|compute|what is|what's)\s+)?"
        r"(-?[0-9][0-9,]*(?:\.[0-9]+)?)\s*[x×]\s*"
        r"(-?[0-9][0-9,]*(?:\.[0-9]+)?)", low)
    if nxm:
        return {"command": "calculate",
                "expression": f"({nxm.group(1).replace(',', '')})*"
                              f"({nxm.group(2).replace(',', '')})"}
    fraction = re.fullmatch(
        r"(?:(?:calculate|compute|what is|what's)\s+)?"
        r"(-?[0-9]+)\s*/\s*([0-9]+)\s*([+\-*/])\s*"
        r"(-?[0-9]+)\s*/\s*([0-9]+)", low)
    if fraction and int(fraction.group(2)) and int(fraction.group(5)):
        return {"command": "calculate",
                "expression": f"({fraction.group(1)}/{fraction.group(2)})"
                              f"{fraction.group(3)}"
                              f"({fraction.group(4)}/{fraction.group(5)})"}
    remainder = re.fullmatch(
        r"(?:(?:calculate|compute|what is|what's)\s+)?(?:the\s+)?"
        r"(?:remainder\s+(?:of\s+)?(.+?)\s+divided\s+by\s+(.+)"
        r"|(.+?)\s+(?:mod|modulo)\s+(.+))", low)
    if remainder:
        a = _number_value(remainder.group(1) or remainder.group(3))
        b = _number_value(remainder.group(2) or remainder.group(4))
        if a is not None and b is not None and float(b) != 0:
            return {"command": "calculate",
                    "expression": f"({a})%({b})"}
        return None
    gst = re.fullmatch(
        r"(?:(?:calculate|compute|what is|what's)\s+)?"
        r"(?:(.+?)\s*(?:%|percent)\s+gst\s+on\s+(.+)"
        r"|gst\s+on\s+(.+?)\s+at\s+(.+?)\s*(?:%|percent))", low)
    if gst:
        rate = _number_value(gst.group(1) or gst.group(4))
        amount = _number_value(gst.group(2) or gst.group(3))
        if rate is not None and amount is not None:
            return {"command": "calculate",
                    "expression": f"({rate}/100)*({amount})"}
        return None
    interest = re.fullmatch(
        r"(?:(?:calculate|compute|what is|what's)\s+)?"
        r"(simple|compound)\s+interest\s+on\s+(.+?)\s+at\s+(.+?)"
        r"\s*(?:%|percent)(?:\s+per\s+(?:year|annum))?\s+for\s+(.+?)"
        r"\s+years?", low)
    if interest:
        principal = _number_value(interest.group(2))
        rate = _number_value(interest.group(3))
        years = _number_value(interest.group(4))
        if None not in (principal, rate, years):
            if interest.group(1) == "simple":
                expr = f"({principal})*({rate}/100)*({years})"
            else:
                expr = (f"({principal})*((1+({rate}/100))**({years}))"
                        f"-({principal})")
            return {"command": "calculate", "expression": expr}
        return None
    _units_words = (
        r"(?:seconds?|secs?|minutes?|mins?|hours?|hrs?|days?|weeks?"
        r"|months?|years?|metres?|meters?|kilometres?|kilometers?"
        r"|centimetres?|centimeters?|millimetres?|millimeters?"
        r"|miles?|yards?|feet|foot|inches|inch|grams?|kilograms?"
        r"|kg|g|mg|pounds?|lbs?|ounces?|litres?|liters?"
        r"|millilitres?|milliliters?|ml|l|km|cm|mm|m)")
    how_many = re.fullmatch(
        rf"how many\s+({_units_words})\s+(?:in|are in)\s+"
        rf"(-?[0-9][0-9,]*(?:\.[0-9]+)?)\s+({_units_words})", low)
    if how_many:
        # FIX36-E2E: "how many months in 2 years" reached the
        # converter, which does not know years and refused a
        # plain calendar fact. Exact calendar pairs only.
        _small = how_many.group(1).strip().rstrip("s")
        _big = how_many.group(3).strip().rstrip("s")
        _amount = how_many.group(2).replace(",", "")
        _calendar = {("month", "year"): f"({_amount})*12",
                     ("year", "month"): f"({_amount})/12",
                     ("day", "week"): f"({_amount})*7",
                     ("week", "day"): f"({_amount})/7"}
        if (_small, _big) in _calendar:
            return {"command": "calculate",
                    "expression": _calendar[(_small, _big)]}
        return {"command": "convert", "explicit": True,
                "text": f"{how_many.group(2).replace(',', '')} "
                        f"{how_many.group(3).strip()} to "
                        f"{how_many.group(1).strip()}"}
    # FIX28-E: verb-first everyday sums fell through to the model —
    # "increase 200 by 10 percent" / "decrease 200 by 10 percent"
    # (only "10 percent increase on 200" worked), "discount 20
    # percent on 500" / "tip 10 percent on 800" (only the
    # percent-first forms worked), "factorial of 5" / "5 factorial",
    # "gcd of 12 and 18" / "lcm of 4 and 6", "is 17 prime",
    # "is 2028 a leap year", "days until 2027-01-01", "42 in roman
    # numerals", "10 in binary" / "255 in hex". Strict whole-message,
    # numbers only; look-alikes fall through.
    verb_change = re.fullmatch(
        r"(?:(?:calculate|compute|what is|what's)\s+)?"
        r"(increase|decrease|raise|lower|reduce)\s+(.+?)\s+by\s+(.+?)"
        r"\s*(?:%|percent)", low)
    if verb_change:
        base = _number_value(verb_change.group(2))
        rate = _number_value(verb_change.group(3))
        if base is not None and rate is not None:
            sign = "+" if verb_change.group(1) in (
                "increase", "raise") else "-"
            return {"command": "calculate",
                    "expression": f"({base}){sign}(({rate}/100)*({base}))"}
        return None
    # P51B91-B: amount-first percent sums fell through (or
    # "calculate 500 + 10%" answered "cannot calculate") while
    # increased/decreased-by and discount-on twins answered —
    # "500 plus/minus/less 10%", "500 + 18% gst" (only the
    # word-plus GST form worked), "500 after 10% discount",
    # "500 with 10% off". Dictation lands exactly these
    # shapes ("500+18% gst", "500-10%"). GST only added;
    # removing GST still routes onward, never guessed.
    def _pct_operand(part):
        part = re.sub(r"^(?:₹|rs\.?|rupees?|rupaye|rupaya|"
                      r"rupaiya)\s*", "", part.strip())
        part = re.sub(r"\s*(?:rupees?|rupaye|rupaya|rupaiya|"
                      r"rs\.?|/-)$", "", part)
        value = _number_value(part)
        if value is None:
            hindi = _hindi_number_phrase(part.split())
            value = _fmt_num(hindi) if hindi is not None else None
        return value

    pct_sum = re.fullmatch(
        r"(?:(?:calculate|compute|what is|what's)\s+)?(.+?)\s*"
        r"(plus|\+|minus|-|less)\s*(.+?)\s*(?:%|percent)"
        r"(?:\s+(gst|discount|off))?", low) or re.fullmatch(
        r"(?:(?:calculate|compute|what is|what's)\s+)?(.+?)\s+"
        r"(after|with)\s+(.+?)\s*(?:%|percent)\s+(discount|off)",
        low)
    if pct_sum:
        amount = _pct_operand(pct_sum.group(1))
        rate = _pct_operand(pct_sum.group(3))
        word = pct_sum.group(2)
        tail = pct_sum.group(4)
        if amount is not None and rate is not None \
                and 0 <= float(amount) <= 10**9 \
                and 0 <= float(rate) <= 1000:
            if tail == "gst":
                if word in ("plus", "+"):
                    return {"command": "gst_calc",
                            "rate": float(rate),
                            "amount": float(amount)}
            elif tail in ("discount", "off") and word in (
                    "plus", "+"):
                pass  # "500 plus 10% discount" is ambiguous
            else:
                sign = "+" if word in ("plus", "+") else "-"
                return {"command": "calculate",
                        "expression": f"({amount}){sign}"
                                      f"(({rate}/100)*({amount}))"}
        return None
    # P51B92-B: "590 including 18% gst" answered gst_calc
    # (total 696.2) — GST already inside was added again;
    # inclusive forms must extract it (gst_reverse), and
    # "590 including gst at 18%" / "590 gst included at 18%"
    # fell through while "gst included 590 at 18%" worked.
    # Verb twins also fell through: "add 10% to 500",
    # "subtract/deduct/remove 10% from 500", "take 10% off
    # 500", "add 18% gst to five hundred" (numeric worked).
    gst_incl = re.fullmatch(
        r"(?:(?:calculate|compute|what is|what's)\s+)?"
        r"(?:base price of\s+)?(.+?)\s+"  # P51B93-B base-price
        r"(?:(?:including|inclusive of)\s+(.+?)\s*(?:%|percent)"
        r"\s+gst|(?:including|inclusive of)\s+gst\s+"
        r"(?:at\s+)?(.+?)\s*(?:%|percent)|gst\s+included\s+at\s+"
        r"(.+?)\s*(?:%|percent)|with\s+gst\s+included\s+at\s+"
        r"(.+?)\s*(?:%|percent))", low)
    if gst_incl:
        amount = _pct_operand(gst_incl.group(1))
        rate = _pct_operand(next(g for g in gst_incl.groups()[1:]
                                 if g is not None))
        if amount is not None and rate is not None \
                and 0 <= float(amount) <= 10**9 \
                and 0 <= float(rate) <= 1000:
            return {"command": "gst_reverse", "rate": float(rate),
                    "amount": float(amount)}
        return None
    verb_pct = re.fullmatch(
        r"(?:(?:calculate|compute|what is|what's)\s+)?"
        r"(?:add\s+(?:gst\s+)?(.+?)\s*(?:%|percent)"
        r"(\s+gst)?\s+to\s+(.+)"
        r"|(subtract|deduct|remove)\s+(.+?)\s*(?:%|percent)"
        r"\s+from\s+(.+)"
        r"|take\s+(.+?)\s*(?:%|percent)\s+off\s+(.+))", low)
    if verb_pct:
        g = verb_pct.groups()
        rate = _pct_operand(g[0] or g[4] or g[6])
        amount = _pct_operand(g[2] or g[5] or g[7])
        if amount is not None and rate is not None \
                and 0 <= float(amount) <= 10**9 \
                and 0 <= float(rate) <= 1000:
            if g[1] or (g[0] and "gst" in low.split("%")[0]
                        and re.match(r"(?:(?:calculate|compute|what is|what's)\s+)?add\s+gst\b",
                                     low)):
                return {"command": "gst_calc", "rate": float(rate),
                        "amount": float(amount)}
            sign = "+" if g[0] else "-"
            return {"command": "calculate",
                    "expression": f"({amount}){sign}"
                                  f"(({rate}/100)*({amount}))"}
        return None
    # P51B93-B: split/divide-into-parts fell through while
    # split-among answered ("split 500 into 4 parts", "500
    # divided into 4 equal parts", bare "500 into 4 parts";
    # dictated "split five hundred into four" was corrupted
    # to "Split 500x4" by voice into-multiply). Apply/give
    # discount and GST excluding/how-much/remove/without/
    # base-price twins also fell through. Rate/amount must
    # be stated; "remove 18% gst from 590" stays unguessed.
    into_parts = re.fullmatch(
        r"(?:(?:calculate|compute|what is|what's)\s+)?"
        r"(?:(?:split|divide|share)\s+(.+?)\s+into\s+(.+?)"
        r"|(.+?)\s+(?:divided|split)\s+into\s+(.+?)"
        r"|(.+?)\s+into\s+(.+?)\s+(?:equal\s+)?parts?"
        r"|share\s+([a-z].+?)\s+among\s+(.+?))"
        r"(?:\s+(?:equal\s+)?(?:parts?|people|persons|friends))?",
        low)
    if into_parts:
        g = [x for x in into_parts.groups() if x is not None]
        total, count = _pct_operand(g[0]), _pct_operand(g[1])
        if total is not None and count is not None \
                and float(count) > 0:
            return {"command": "calculate",
                    "expression": f"({total})/({count})"}
        return None
    disc_verb = re.fullmatch(
        r"(?:(?:calculate|compute|what is|what's)\s+)?"
        r"(?:apply|give|get)\s+(.+?)\s*(?:%|percent)\s+discount"
        r"\s+(?:to|on)\s+(.+)", low)
    if disc_verb:
        rate, amount = (_pct_operand(disc_verb.group(1)),
                        _pct_operand(disc_verb.group(2)))
        if amount is not None and rate is not None \
                and 0 <= float(amount) <= 10**9 \
                and 0 <= float(rate) <= 1000:
            return {"command": "calculate",
                    "expression": f"({amount})-(({rate}/100)*({amount}))"}
        return None
    gst_forms = re.fullmatch(
        r"(?:(?:calculate|compute|what is|what's)\s+)?"
        r"(?:(.+?)\s+(?:excluding|exclusive of)\s+"
        r"(?:gst\s+(?:at\s+)?(.+?)\s*(?:%|percent)"
        r"|(.+?)\s*(?:%|percent)\s+gst)"
        r"|how much gst\s+(?:on|for)\s+(.+?)\s+at\s+(.+?)"
        r"\s*(?:%|percent)"
        r"|remove gst from\s+(.+?)\s+at\s+(.+?)\s*(?:%|percent)"
        r"|(.+?)\s+without gst\s+at\s+(.+?)\s*(?:%|percent)"
        r"|base price of\s+(.+?)\s+including\s+(.+?)"
        r"\s*(?:%|percent)\s+gst)", low)
    if gst_forms:
        g = gst_forms.groups()
        if g[0] is not None:
            amount, rate, cmd = g[0], g[1] or g[2], "gst_calc"
        elif g[3] is not None:
            amount, rate, cmd = g[3], g[4], "gst_calc"
        elif g[5] is not None:
            amount, rate, cmd = g[5], g[6], "gst_reverse"
        elif g[7] is not None:
            amount, rate, cmd = g[7], g[8], "gst_reverse"
        else:
            amount, rate, cmd = g[9], g[10], "gst_reverse"
        amount, rate = _pct_operand(amount), _pct_operand(rate)
        if amount is not None and rate is not None \
                and 0 <= float(amount) <= 10**9 \
                and 0 <= float(rate) <= 1000:
            return {"command": cmd, "rate": float(rate),
                    "amount": float(amount)}
        return None
    # FIX45-B: "tip on 1000 at 10%" / "1000 par 20% discount"
    # / "1000 par 18% gst" fell through while the percent-first
    # and verb-first twins worked.
    # P51B13-B: the spoken tails fell through — "1000 par 18
    # percent GST kitna lagega", "500 par 20 percent chhoot ke
    # baad kitna", "100 rupaye me 10 percent discount ke baad
    # kitna dena hoga" — while the bare "1000 par 18% gst"
    # worked. Rate is stated, so the sum is exact; a GST ask
    # with no rate still falls through (never fabricated).
    gst_tail = re.fullmatch(
        r"(.+?)\s+(?:par|पर)\s+(.+?)\s*(?:%|percent|pratishat|"
        r"प्रतिशत)\s+gst\s+(?:kitna\s+)?(?:lagega|hoga|hai)",
        low)
    if gst_tail:
        amount = _number_value(re.sub(
            r"\s+(?:rupees?|rupaye|rupaya|rupaiya|रुपये|रुपए)$", "",
            gst_tail.group(1)))
        rate = _number_value(gst_tail.group(2))
        if amount is not None and rate is not None:
            return {"command": "gst_calc", "rate": float(rate),
                    "amount": float(amount)}
        return None
    # P51B17-B: "500 rupaye me se 10 percent chhoot ke baad
    # kitna dena padega" and "1000 par 10 percent chhoot ke
    # baad keemat kitni hogi" fell through while the par /
    # kitna forms answered.
    discount_tail = re.fullmatch(
        r"(.+?)\s+(?:par|me\s+se|me|mein|पर|में)\s+(.+?)\s*"
        r"(?:%|percent|pratishat|प्रतिशत)\s+"
        r"(?:discount|chhoot|chhut|छूट)\s+ke\s+baad\s+"
        r"(?:kitna(?:\s+(?:dena\s+)?(?:hoga|hai|padega))?"
        r"|keemat\s+kitni(?:\s+(?:hogi|hai))?)", low)
    if discount_tail:
        amount = _number_value(re.sub(
            r"\s+(?:rupees?|rupaye|rupaya|rupaiya|रुपये|रुपए)$", "",
            discount_tail.group(1)))
        rate = _number_value(discount_tail.group(2))
        if amount is not None and rate is not None:
            return {"command": "calculate",
                    "expression": f"({amount})-(({rate}/100)*({amount}))"}
        return None
    # P51B16-B: the chhoot ask without "ke baad" — "1000
    # par 10 percent chhoot kitni hogi", "1000 ka 10 percent
    # discount kitna hai", "1000 rupees par 10% discount
    # kitna padega", "1000 par das percent chhoot" — fell
    # through while the ke-baad form answered. "kitni hogi /
    # kitna hai" asks the discount itself; "kitna padega"
    # and the bare form ask the price after it (as the bare
    # "1000 par 10% discount" already answered). A chhoot
    # ask with no rate still falls through.
    def _money_operand(part):
        value = _number_value(re.sub(
            r"\s+(?:rupees?|rupaye|rupaya|rupaiya|रुपये|रुपए)$", "", part))
        if value is None:
            hindi = _hindi_number_phrase(re.sub(
                r"\s+(?:rupees?|rupaye|rupaya|rupaiya|रुपये|रुपए)$", "",
                part).split())
            value = _fmt_num(hindi) if hindi is not None else None
        return value

    chhoot_ask = re.fullmatch(
        r"(.+?)\s+(?:par|me|mein|ka|पर|में)\s+(.+?)\s*"
        r"(?:%|percent|pratishat|प्रतिशत)\s+(?:ki\s+)?"
        r"(?:discount|chhoot|chhut|छूट)"
        r"(?:\s+(kitni\s+(?:hogi|hai)|kitna\s+(?:hai|hoga)"
        r"|kitna\s+padega))?", low)
    if chhoot_ask:
        amount = _money_operand(chhoot_ask.group(1))
        rate = _money_operand(chhoot_ask.group(2))
        if amount is not None and rate is not None:
            tail = chhoot_ask.group(3) or ""
            if tail.startswith("kitni") or tail in (
                    "kitna hai", "kitna hoga"):
                expr = f"({rate}/100)*({amount})"
            else:
                expr = f"({amount})-(({rate}/100)*({amount}))"
            return {"command": "calculate", "expression": expr}
        return None
    # P51B16-B: byaj (simple interest) in Hinglish — "5000
    # par 12 percent byaj 1 saal ke liye kitna hoga", "5000
    # rupees par 12 percent saalana byaj 2 saal me kitna
    # hoga" — fell through while the English simple-interest
    # form answered. The period must be stated; a byaj ask
    # with no rate or no period still falls through (never
    # fabricated).
    byaj = re.fullmatch(
        # P51B17-B: "5000 ka 12 percent byaj ek saal me
        # kitna" fell through while the par form answered.
        r"(.+?)\s+(?:par|ka|पर)\s+(.+?)\s*"
        r"(?:%|percent|pratishat|प्रतिशत)\s+"
        r"(?:saalana\s+)?(?:byaj|byaaj|ब्याज)\s+(.+?)\s+"
        r"(?:saal|saalon|years?|वर्ष)"
        r"(?:\s+(?:ke\s+liye|me|mein|में))?"
        r"(?:\s+kitna(?:\s+(?:hoga|hai))?)?", low)
    if byaj:
        principal = _money_operand(byaj.group(1))
        rate = _money_operand(byaj.group(2))
        years = _money_operand(byaj.group(3))
        if None not in (principal, rate, years):
            return {"command": "calculate",
                    "expression": f"({principal})*({rate}/100)"
                                  f"*({years})"}
        return None
    # P51B16-B: "500 rupaye me 18 percent GST jodkar kul
    # kitna" / "500 me GST jodkar kul kitna hoga 18 percent
    # par" fell through while "500 me 18 percent GST jodo"
    # answered. Rate stated, sum exact.
    gst_kul = re.fullmatch(
        r"(.+?)\s+(?:(?:rupaye|rupaya|rupaiya)\s+)?me(?:in)?\s+(.+?)\s*"
        r"(?:%|percent|pratishat)\s+gst\s+jodkar\s+kul\s+"
        r"kitna(?:\s+(?:hoga|hai))?", low) or re.fullmatch(
        r"(.+?)\s+(?:(?:rupaye|rupaya|rupaiya)\s+)?me(?:in)?\s+gst\s+jodkar\s+"
        r"kul\s+kitna(?:\s+(?:hoga|hai))?\s+(.+?)\s*"
        r"(?:%|percent|pratishat)(?:\s+par)?", low)
    if gst_kul:
        amount = _money_operand(gst_kul.group(1))
        rate = _money_operand(gst_kul.group(2))
        if amount is not None and rate is not None \
                and 0 <= float(rate) <= 100 \
                and 0 < float(amount) <= 10**9:
            return {"command": "gst_calc", "rate": float(rate),
                    "amount": float(amount)}
        return None
    # P51B17-B: percent change between two stated values —
    # "500 se 600 kitne percent badha", "600 se 500 kitne
    # percent kam hua", "500 se 600 tak kitne percent ki
    # badhotri hui" — fell through while "10 percent
    # increase on 200" answered. Both values stated, so the
    # change is exact; a zero base still routes onward.
    pct_change = re.fullmatch(
        # P51B98-B: "price 500 se 600 ho gaya kitne percent
        # badha" matched here with a non-numeric base and
        # refused whole.
        r"(?:(?:price|daam|keemat)\s+)?(.+?)\s+se\s+(.+?)"
        r"(?:\s+tak|\s+ho\s+gaya)?\s+kitn[ae]\s+"
        r"(?:%|percent|pratishat|प्रतिशत)\s+(?:ki\s+)?"
        r"(badha|badhi|badhotri|ghata|kam)"
        r"(?:\s+(?:hua|hui|hoga|hai))?", low)
    if pct_change:
        base17 = _money_operand(pct_change.group(1))
        new17 = _money_operand(pct_change.group(2))
        if base17 is not None and new17 is not None \
                and float(base17) > 0:
            # "kitne percent kam" asks the size of the fall,
            # so it answers positive, not a negative percent.
            if pct_change.group(3) in ("ghata", "kam"):
                expr17 = (f"(({base17})-({new17}))"
                          f"/({base17})*100")
            else:
                expr17 = (f"(({new17})-({base17}))"
                          f"/({base17})*100")
            return {"command": "calculate",
                    "expression": expr17}
        return None
    # P51B17-B: a stated percent added to / taken from a
    # stated amount without the GST/chhoot word — "500 me
    # 10 percent jodkar kitna hoga", "500 ka 10 percent
    # badha kar kitna", "500 me se 10 percent ghata kar
    # kitna bachega" — fell through while the GST/chhoot
    # twins answered.
    pct_jod_ghata = re.fullmatch(
        r"(.+?)\s+(?:me\s+se|me(?:in)?|ka)\s+(.+?)\s*"
        r"(?:%|percent|pratishat|प्रतिशत)\s+"
        r"(jodkar|jod\s+kar|badha\s+kar|ghata\s+kar|"
        r"kam\s+kar(?:ke)?|ghata\s+karke)\s+kitna"
        r"(?:\s+(?:hoga|hai|bachega|bacha))?", low)
    if pct_jod_ghata:
        amount17 = _money_operand(pct_jod_ghata.group(1))
        rate17 = _money_operand(pct_jod_ghata.group(2))
        if amount17 is not None and rate17 is not None:
            sign17 = ("+" if pct_jod_ghata.group(3).startswith(
                ("jod", "badha")) else "-")
            return {"command": "calculate",
                    "expression": f"({amount17}){sign17}"
                                  f"(({rate17}/100)*({amount17}))"}
        return None
    # P51B96-B: the plain verb twins fell through — "500 me
    # 200 jodo", "500 me 200 kam karo", "500 me 18 percent
    # jodo", "500 ko 10 percent badha do", "500 me 10 percent
    # kam karo" — while "500 me se 200 kam karo" and the
    # jodkar/badha-kar kitna forms answered. Both operands
    # stated, so the sum is exact.
    pct_verb96 = re.fullmatch(
        r"(.+?)\s+(?:me(?:in)?(?:\s+se)?|ko)\s+(.+?)\s*"
        r"(?:%|percent|pratishat|प्रतिशत)\s+"
        r"(jodo|jod\s+do|badhao|badha\s+do|kam\s+karo|"
        r"kam\s+kar\s+do|ghatao|ghata\s+do)", low)
    if pct_verb96:
        amount96 = _money_operand(pct_verb96.group(1))
        rate96 = _money_operand(pct_verb96.group(2))
        if amount96 is not None and rate96 is not None \
                and 0 <= float(amount96) <= 10**9 \
                and 0 <= float(rate96) <= 1000:
            sign96 = ("+" if pct_verb96.group(3).startswith(
                ("jod", "badha")) else "-")
            return {"command": "calculate",
                    "expression": f"({amount96}){sign96}"
                                  f"(({rate96}/100)*({amount96}))"}
        return None
    me_verb96 = re.fullmatch(
        r"(.+?)\s+me(?:in)?\s+(.+?)\s+"
        r"(jodo|jod\s+do|kam\s+karo|kam\s+kar\s+do|ghatao|"
        r"ghata\s+do|kam\s+kitna(?:\s+(?:bacha|bachega|hai))?)",
        low)
    if me_verb96:
        left96 = _money_operand(me_verb96.group(1))
        right96 = _money_operand(me_verb96.group(2))
        if left96 is not None and right96 is not None \
                and abs(float(left96)) <= 10**12 \
                and abs(float(right96)) <= 10**12:
            sign96 = "+" if me_verb96.group(3).startswith("jod") \
                else "-"
            return {"command": "calculate",
                    "expression": f"({left96}){sign96}({right96})"}
        if "percent" in me_verb96.group(2) or "%" in me_verb96.group(2):
            pass  # Suite Y1: percent form handled by pct_kam below
        else:
            return None
    # P51B98-B: bare-kam remainder + fresh twins fell through
    # — "500 rupaye me 200 rupaye kam" (no karo/kitna),
    # "500 me 50 jodkar kitna", "500 plus 200 kitna hoga",
    # "500 ko 3 se guna karo" (bhaag twin answered),
    # "price 500 discount 10%" / "500 price discount 10%"
    # (mrp twin answered), bill-tip forms, doston/friends
    # split, space-list average with kitna, and price
    # percent-change with ho-gaya. Both operands stated.
    bare_kam98 = re.fullmatch(
        r"(.+?)\s+me(?:in)?(?:\s+se)?\s+(.+?)\s+kam"
        r"(?:\s+(?:kitna(?:\s+(?:bacha|bachega|hoga|hai))?"
        r"|hoga|hai|bachega))?", low)
    if bare_kam98:
        left98 = _money_operand(bare_kam98.group(1))
        right98 = _money_operand(bare_kam98.group(2))
        if left98 is not None and right98 is not None \
                and abs(float(left98)) <= 10**12 \
                and abs(float(right98)) <= 10**12:
            return {"command": "calculate",
                    "expression": f"({left98})-({right98})"}
        if "percent" not in bare_kam98.group(2) \
                and "%" not in bare_kam98.group(2):
            return None
    jod_ghata98 = re.fullmatch(
        r"(.+?)\s+me(?:in)?(?:\s+se)?\s+(.+?)\s+"
        r"(jodkar|jod\s+kar|jodne\s+(?:par|se)|ghatakar|"
        r"ghata\s+kar|ghataane\s+(?:par|se)|kam\s+karke)"
        r"\s+kitna(?:\s+(?:hoga|hai|bachega|bacha))?", low)
    if jod_ghata98:
        left98 = _money_operand(jod_ghata98.group(1))
        right98 = _money_operand(jod_ghata98.group(2))
        if left98 is not None and right98 is not None \
                and abs(float(left98)) <= 10**12 \
                and abs(float(right98)) <= 10**12:
            sign98 = ("+" if jod_ghata98.group(3).startswith("jod")
                      else "-")
            return {"command": "calculate",
                    "expression": f"({left98}){sign98}({right98})"}
        return None
    plus_minus98 = re.fullmatch(
        r"(.+?)\s+(plus|minus)\s+(.+?)\s+kitna"
        r"(?:\s+(?:hoga|hai|hua))?", low)
    if plus_minus98:
        left98 = _money_operand(plus_minus98.group(1))
        right98 = _money_operand(plus_minus98.group(3))
        if left98 is not None and right98 is not None \
                and abs(float(left98)) <= 10**12 \
                and abs(float(right98)) <= 10**12:
            sign98 = "+" if plus_minus98.group(2) == "plus" else "-"
            return {"command": "calculate",
                    "expression": f"({left98}){sign98}({right98})"}
        return None
    guna_se98 = re.fullmatch(
        r"(.+?)\s+ko\s+(.+?)\s+se\s+guna"
        r"(?:\s+(?:karo|kar\s+do))?", low)
    if guna_se98:
        left98 = _money_operand(guna_se98.group(1))
        right98 = _money_operand(guna_se98.group(2))
        if left98 is not None and right98 is not None \
                and abs(float(left98)) <= 10**12 \
                and abs(float(right98)) <= 10**6:
            return {"command": "calculate",
                    "expression": f"({left98})*({right98})"}
        return None
    price_disc98 = re.fullmatch(
        r"(?:price|daam|keemat)\s+(.+?)\s+discount\s+(.+?)"
        r"\s*(?:%|percent)(?:\s+off)?"
        r"(?:\s+kitna(?:\s+(?:padega|hoga|hai))?)?", low) \
        or re.fullmatch(
        r"(.+?)\s+price\s+discount\s+(.+?)"
        r"\s*(?:%|percent)(?:\s+off)?"
        r"(?:\s+kitna(?:\s+(?:padega|hoga|hai))?)?", low) \
        or re.fullmatch(
        r"(.+?)\s+wali\s+cheez\s+(.+?)"
        r"\s*(?:%|percent|pratishat)\s+(?:chhoot|discount)"
        r"\s+ke\s+baad\s+kitne\s+ki", low)
    if price_disc98:
        amount98 = _money_operand(price_disc98.group(1))
        rate98 = _money_operand(price_disc98.group(2))
        if amount98 is not None and rate98 is not None \
                and 0 < float(amount98) <= 10**9 \
                and 0 <= float(rate98) <= 100:
            return {"command": "calculate",
                    "expression": f"({amount98})-"
                                  f"(({rate98}/100)*({amount98}))"}
        return None
    tip98 = re.fullmatch(
        r"(?:mera\s+)?bill\s+(.+?)\s+hai\s+(.+?)"
        r"\s*(?:%|percent)\s+tip\s+kitna"
        r"(?:\s+(?:hoga|hai|dena\s+hoga))?", low) \
        or re.fullmatch(
        r"(.+?)\s+bill\s+par\s+(.+?)\s*(?:%|percent)"
        r"\s+tip\s+kitna(?:\s+(?:hoga|hai))?", low) \
        or re.fullmatch(
        r"(.+?)\s+ka\s+(.+?)\s*(?:%|percent)\s+tip"
        r"(?:\s+kitna(?:\s+(?:hoga|hai))?)?", low) \
        or re.fullmatch(
        r"(.+?)\s*(?:%|percent)\s+tip\s+on\s+(.+?)"
        r"\s+bill", low)
    if tip98:
        # The tip-on-bill form states rate first.
        if low.rstrip().endswith("bill") and "tip on" in low:
            rate98 = _money_operand(tip98.group(1))
            amount98 = _money_operand(tip98.group(2))
        else:
            amount98 = _money_operand(tip98.group(1))
            rate98 = _money_operand(tip98.group(2))
        if amount98 is not None and rate98 is not None \
                and 0 < float(amount98) <= 10**9 \
                and 0 <= float(rate98) <= 100:
            return {"command": "calculate",
                    "expression": f"({rate98}/100)*({amount98})"}
        return None
    tip_total98 = re.fullmatch(
        r"(.+?)\s+par\s+(.+?)\s*(?:%|percent)\s+tip"
        r"\s+jodkar\s+kitna(?:\s+(?:hoga|hai))?", low) \
        or re.fullmatch(
        r"(.+?)\s+bill\s+(.+?)\s*(?:%|percent)\s+tip"
        r"\s+ke\s+saath\s+kitna(?:\s+(?:hoga|hai))?", low)
    if tip_total98:
        amount98 = _money_operand(tip_total98.group(1))
        rate98 = _money_operand(tip_total98.group(2))
        if amount98 is not None and rate98 is not None \
                and 0 < float(amount98) <= 10**9 \
                and 0 <= float(rate98) <= 100:
            return {"command": "calculate",
                    "expression": f"({amount98})+"
                                  f"(({rate98}/100)*({amount98}))"}
        return None
    split98 = re.fullmatch(
        r"(.+?)(?:\s+ko)?\s+(.+?)\s+"
        r"(?:doston|dost|friends?)\s+me(?:in)?\s+"
        r"(?:barabar\s+)?(?:baanto|baant\s+do)", low) \
        or re.fullmatch(
        r"(.+?)\s+ko\s+(.+?)\s+me(?:in)?\s+"
        r"(?:baanto|baant\s+do)", low) \
        or re.fullmatch(
        r"(.+?)\s+ko\s+(.+?)\s+se\s+"
        r"(?:baanto|baant\s+do)", low) \
        or re.fullmatch(
        r"(.+?)\s+(.+?)\s+me(?:in)?\s+"
        r"(?:baanto|baant\s+do)", low) \
        or re.fullmatch(
        r"split\s+(?:the\s+)?bill\s+(.+?)\s+among\s+(.+?)"
        r"\s+(?:friends?|people|persons?)", low) \
        or re.fullmatch(
        r"bill\s+(.+?)\s+hai\s+hum\s+(.+?)\s+"
        r"(?:dost|log|friends?)\s+hain\s+kitna\s+kitna"
        r"(?:\s+dena\s+hoga)?", low)
    if split98:
        amount98 = _money_operand(split98.group(1))
        people98 = _money_operand(split98.group(2))
        if amount98 is not None and people98 is not None \
                and 0 <= float(amount98) <= 10**9 \
                and float(people98).is_integer() \
                and 1 <= int(float(people98)) <= 100000:
            return {"command": "divided_among",
                    "amount": float(amount98),
                    "people": int(float(people98))}
        return None
    avg98 = re.fullmatch(
        r"(?:average|mean)\s+"
        r"(-?\d+(?:\.\d+)?(?:[ ,]+-?\d+(?:\.\d+)?)+)", low) \
        or re.fullmatch(
        r"(-?\d+(?:\.\d+)?(?:[ ,]+-?\d+(?:\.\d+)?)+"
        r"(?:\s+aur\s+-?\d+(?:\.\d+)?)?)"
        r"\s+ka\s+(?:average|mean|ausat)"
        r"(?:\s+kitna(?:\s+(?:hoga|hai))?)?", low)
    if avg98:
        values98 = re.findall(r"-?\d+(?:\.\d+)?",
                              avg98.group(1))
        if 2 <= len(values98) <= 50:
            joined98 = "+".join(f"({v})" for v in values98)
            return {"command": "calculate",
                    "expression": f"({joined98})/{len(values98)}"}
        return None
    # P51B17-B: dozen/darjan — "ek darjan me kitne hote
    # hain", "do darjan ande kitne hue" — fell through
    # while every other exact count answered.
    darjan = re.fullmatch(
        r"(.+?)\s+(?:darjan|dozen)(?:\s+ande)?"
        r"(?:\s+me(?:in)?)?\s+kitne"
        r"(?:\s+(?:hote\s+hain|hue|hain|hai))?", low)
    if darjan:
        count17 = _money_operand(darjan.group(1))
        if count17 is not None and float(count17) > 0:
            return {"command": "calculate",
                    "expression": f"({count17})*12"}
        return None
    # P51B14-B: "1000 ka 18 percent GST jodkar kitna hoga"
    # and "1000 me se 10 percent kam kitna bachega" fell
    # through while "1000 plus 18 percent GST" / "10 percent
    # off 1000" answered. Rate stated, sum exact.
    gst_jodkar = re.fullmatch(
        r"(.+?)\s+(?:ka|par)\s+(.+?)\s*(?:%|percent|pratishat)"
        r"\s+gst\s+jodkar\s+kitna(?:\s+(?:hoga|hai))?", low)
    if gst_jodkar:
        amount = _number_value(re.sub(
            r"\s+(?:rupees?|rupaye|rupaya|rupaiya|रुपये|रुपए)$", "",
            gst_jodkar.group(1)))
        rate = _number_value(gst_jodkar.group(2))
        if amount is not None and rate is not None:
            return {"command": "gst_calc", "rate": float(rate),
                    "amount": float(amount)}
        return None
    # P51B15-B: the GST-inclusive ask in Hinglish — "1180
    # rupaye me 18 percent GST kitna hai" / "1180 rupaye GST
    # sahit hai 18 percent par asal keemat kitni" — fell
    # through while "gst included 1180 at 18 percent"
    # answered. Rate stated, sum exact.
    gst_sahit = re.fullmatch(
        r"(.+?)\s+(?:(?:rupaye|rupaya|rupaiya)\s+)?me(?:in)?\s+(.+?)\s*"
        r"(?:%|percent|pratishat)\s+gst\s+kitna"
        r"(?:\s+(?:hai|hoga))?", low) or re.fullmatch(
        r"(.+?)\s+(?:(?:rupaye|rupaya|rupaiya)\s+)?gst\s+sahit\s+hai\s+(.+?)\s*"
        r"(?:%|percent|pratishat)\s+par\s+asal\s+keemat\s+"
        r"kitni(?:\s+(?:hai|hogi))?", low)
    if gst_sahit:
        amount = _number_value(re.sub(
            r"\s+(?:rupees?|rupaye|rupaya|rupaiya|रुपये|रुपए)$", "",
            gst_sahit.group(1)))
        rate = _number_value(gst_sahit.group(2))
        if amount is not None and rate is not None \
                and 0 <= float(rate) <= 100 \
                and 0 < float(amount) <= 10**9:
            return {"command": "gst_reverse",
                    "rate": float(rate),
                    "amount": float(amount)}
        return None
    pct_kam = re.fullmatch(
        r"(.+?)\s+me(?:in)?\s+se\s+(.+?)\s*"
        r"(?:%|percent|pratishat)\s+kam\s+kitna\s+"
        r"(?:bachega|bache|hoga|hai)", low)
    if pct_kam:
        amount = _number_value(re.sub(
            r"\s+(?:rupees?|rupaye|rupaya|rupaiya|रुपये|रुपए)$", "",
            pct_kam.group(1)))
        rate = _number_value(pct_kam.group(2))
        if amount is not None and rate is not None:
            return {"command": "calculate",
                    "expression": f"({amount})-(({rate}/100)*({amount}))"}
        return None
    # P51B14-B: temperature in Hinglish — "100 fahrenheit
    # kitna celsius hota hai", "37 degree celsius fahrenheit
    # me kitna" — fell through while "100 fahrenheit to
    # celsius" answered exactly.
    temp_hindi = re.fullmatch(
        r"(-?[\d,]+(?:\.\d+)?)\s*(?:degree\s+)?"
        r"(fahrenheit|celsius|kelvin)\s+"
        r"(?:kitna\s+|me(?:in)?\s+kitna\s+)?"
        r"(fahrenheit|celsius|kelvin)"
        r"(?:\s+me(?:in)?)?(?:\s+kitna)?"
        r"(?:\s+(?:hota\s+hai|hoga|hai))?", low)
    if temp_hindi and temp_hindi.group(2) != temp_hindi.group(3):
        return {"command": "convert", "explicit": True,
                "text": f"{temp_hindi.group(1).replace(',', '')} "
                        f"{temp_hindi.group(2)} to "
                        f"{temp_hindi.group(3)}"}
    # P51B13-B: compound units — "1 ghanta 30 minute kitne
    # minute", "2 kilo 500 gram kitne gram" — fell through
    # while each single conversion worked.
    compound_unit = re.fullmatch(
        r"([\d,]+(?:\.\d+)?)\s+(ghanta|ghante|hour|hours|"
        # P51B14-B: "5 feet 6 inch kitne cm hote hain" fell
        # through while "5 feet 6 inches in cm" answered.
        r"kilo|kg|liter|litre|l|feet|foot)\s+"
        r"([\d,]+(?:\.\d+)?)\s+"
        r"(minute|minutes|gram|grams|ml|inch|inches)\s+kitne\s+"
        r"(minute|minutes|gram|grams|ml|cm|inch|inches)"
        r"(?:\s+hote\s+hain)?",
        low)
    if compound_unit:
        pairs = {("ghanta", "minute"): 60, ("ghante", "minute"): 60,
                 ("hour", "minute"): 60, ("hours", "minute"): 60,
                 ("kilo", "gram"): 1000, ("kg", "gram"): 1000,
                 ("liter", "ml"): 1000, ("litre", "ml"): 1000,
                 ("l", "ml"): 1000,
                 ("feet", "inch"): 12, ("foot", "inch"): 12}
        big = compound_unit.group(2)
        small = compound_unit.group(4).rstrip("s")
        target = compound_unit.group(5).rstrip("s")
        factor = pairs.get((big, small))
        if factor and target == small:
            a = compound_unit.group(1).replace(",", "")
            b = compound_unit.group(3).replace(",", "")
            return {"command": "calculate",
                    "expression": f"({a})*{factor}+({b})"}
        if factor and small == "inch" and target == "cm":
            a = compound_unit.group(1).replace(",", "")
            b = compound_unit.group(3).replace(",", "")
            return {"command": "calculate",
                    "expression": f"(({a})*{factor}+({b}))*2.54"}
        return None
    par_money = re.fullmatch(
        r"(.+?)\s+par\s+(.+?)\s*(?:%|percent)\s+"
        r"(discount|tip|gst)", low)
    if par_money:
        amount = _number_value(par_money.group(1))
        rate = _number_value(par_money.group(2))
        if amount is not None and rate is not None:
            expr = (f"({amount})-(({rate}/100)*({amount}))"
                    if par_money.group(3) == "discount"
                    else f"({rate}/100)*({amount})")
            return {"command": "calculate", "expression": expr}
        return None
    verb_money = re.fullmatch(
        r"(?:(?:calculate|compute|what is|what's)\s+)?"
        r"(?:(discount|tip)\s+(.+?)\s*(?:%|percent)\s+on\s+(.+)"
        r"|(discount|tip)\s+on\s+(.+?)\s+at\s+(.+?)"
        r"\s*(?:%|percent))", low)
    if verb_money:
        rate = _number_value(
            verb_money.group(2) or verb_money.group(6))
        amount = _number_value(
            verb_money.group(3) or verb_money.group(5))
        if rate is not None and amount is not None:
            expr = (f"({rate}/100)*({amount})"
                    if (verb_money.group(1)
                        or verb_money.group(4)) == "tip"
                    else f"({amount})-(({rate}/100)*({amount}))")
            return {"command": "calculate", "expression": expr}
        return None
    factorial = re.fullmatch(
        r"(?:(?:calculate|compute|what is|what's)\s+)?"
        # P51B18-B: "5 factorial kitna hota hai" / "5 ka
        # factorial" fell through while "5 factorial" worked.
        r"(?:factorial\s+of\s+(.+)|(.+?)\s+(?:ka\s+)?factorial"
        r"(?:\s+kitna(?:\s+hota\s+hai)?)?)", low)
    if factorial:
        value = _number_value(factorial.group(1) or factorial.group(2))
        if value is not None and float(value).is_integer() \
                and 0 <= int(float(value)) <= 20:
            n = int(float(value))
            expr = "*".join(f"({i})" for i in range(1, n + 1)) or "(1)"
            return {"command": "calculate", "expression": expr}
        return None
    gcd_lcm = re.fullmatch(
        r"(?:(?:calculate|compute|what is|what's)\s+)?(?:the\s+)?"
        # FIX45-B: bare "gcd 12 18" / "lcm 12, 18" fell through.
        r"(gcd|hcf|lcm)(?:\s+of)?\s+(.+?)"
        r"(?:\s+and\s+|,\s*|\s+)(.+)", low)
    if gcd_lcm:
        a = _number_value(gcd_lcm.group(2))
        b = _number_value(gcd_lcm.group(3))
        if a is not None and b is not None \
                and float(a).is_integer() and float(b).is_integer() \
                and int(float(a)) > 0 and int(float(b)) > 0:
            return {"command": "gcd_lcm",
                    "kind": "lcm" if gcd_lcm.group(1) == "lcm" else "gcd",
                    "a": int(float(a)), "b": int(float(b))}
        return None
    prime = re.fullmatch(
        # P51B18-B: "7 prime number hai kya" fell through
        # while "is 7 prime" worked.
        r"(?:is\s+)?(.+?)\s+(?:a\s+)?prime(?:\s+number)?"
        r"(?:\s+hai\s+kya)?", low)
    if prime:
        value = _number_value(prime.group(1))
        if value is not None and float(value).is_integer() \
                and 0 <= int(float(value)) <= 10_000_000:
            return {"command": "prime_check",
                    "value": int(float(value))}
        return None
    # P51B18-B: school-maths Hindi twins fell through while
    # the English forms answered — sam/visham (even/odd),
    # reversed LCM/HCF ("12 aur 18 ka LCM kitna hai"), bhag
    # (divide), shesh (remainder), ki power, and barabar
    # baantna among doston/logo. Numbers only, strict shapes;
    # look-alike prose still routes onward.
    parity = re.fullmatch(
        # P51B99-B: bare "47 sam hai" / "47 even hai" fell
        # through while "47 visham hai kya" answered.
        r"(.+?)\s+(sam|visham|even|odd)"
        r"(?:\s+(?:sankhya|number))?(?:\s+hai(?:\s+kya)?)?", low)
    if parity:
        value = _number_value(parity.group(1))
        if value is not None and float(value).is_integer() \
                and abs(int(float(value))) <= 10_000_000:
            return {"command": "parity_check",
                    "kind": ("even" if parity.group(2)
                             in ("sam", "even") else "odd"),
                    "value": int(float(value))}
        return None
    ka_gcd_lcm = re.fullmatch(
        r"(.+?)\s+(?:aur|and)\s+(.+?)\s+ka\s+(lcm|hcf|gcd)"
        r"(?:\s+kitna(?:\s+(?:hai|hoga|hota\s+hai))?)?", low)
    if ka_gcd_lcm:
        a = _number_value(ka_gcd_lcm.group(1))
        b = _number_value(ka_gcd_lcm.group(2))
        if a is not None and b is not None \
                and float(a).is_integer() and float(b).is_integer() \
                and int(float(a)) > 0 and int(float(b)) > 0:
            return {"command": "gcd_lcm",
                    "kind": ("lcm" if ka_gcd_lcm.group(3) == "lcm"
                             else "gcd"),
                    "a": int(float(a)), "b": int(float(b))}
        return None
    bhag = re.fullmatch(
        r"(.+?)\s+ko\s+(.+?)\s+se\s+bhag"
        r"(?:\s+(?:do|dene\s+par|diya\s+jaye))?"
        r"(?:\s+kitna(?:\s+(?:aayega|hoga|hota\s+hai))?)?", low)
    if bhag:
        a, b = _number_value(bhag.group(1)), _number_value(
            bhag.group(2))
        if a is not None and b is not None and float(b) != 0:
            return {"command": "calculate",
                    "expression": f"({a})/({b})"}
        return None
    shesh = re.fullmatch(
        r"(.+?)\s+ko\s+(.+?)\s+se\s+bhag\s+dene\s+par"
        r"\s+shesh\s+kitna(?:\s+bachega)?", low)
    if shesh:
        a, b = _number_value(shesh.group(1)), _number_value(
            shesh.group(2))
        if a is not None and b is not None and float(b) != 0:
            return {"command": "calculate",
                    "expression": f"({a})%({b})"}
        return None
    ki_power = re.fullmatch(
        r"(.+?)\s+ki\s+power\s+(.+?)"
        r"(?:\s+kitna(?:\s+hota\s+hai)?)?", low)
    if ki_power:
        a, b = _number_value(ki_power.group(1)), _number_value(
            ki_power.group(2))
        if a is not None and b is not None \
                and abs(float(b)) <= 100:
            return {"command": "calculate",
                    "expression": f"({a})**({b})"}
        return None
    baantna = re.fullmatch(
        r"(.+?)\s+(?:(?:rupaye|rupaya|rupaiya)\s+)?(.+?)\s+"
        r"(?:doston|dosto|logo|logon|aadmi|bachcho|bachchon)"
        r"\s+me\s+barabar\s+baantna\s+hai"
        r"(?:\s+har\s+ek\s+kitna\s+dega)?", low)
    if baantna:
        a, b = _number_value(baantna.group(1)), _number_value(
            baantna.group(2))
        if a is not None and b is not None and float(b) > 0:
            return {"command": "calculate",
                    "expression": f"({a})/({b})"}
        return None
    leap = re.fullmatch(
        r"(?:is\s+)?([0-9]{1,4})\s+(?:a\s+)?leap\s+year", low)
    if leap:
        return {"command": "leap_year", "year": int(leap.group(1))}
    days_until = re.fullmatch(
        r"(?:how\s+many\s+)?days\s+(?:until|till|to)\s+"
        r"([0-9]{4}-[0-9]{2}-[0-9]{2})", low)
    if days_until:
        return {"command": "days_until", "end": days_until.group(1)}
    roman = re.fullmatch(
        r"(?:(?:calculate|compute|what is|what's)\s+)?"
        r"(?:(.+?)\s+in\s+roman(?:\s+numerals?)?"
        r"|roman(?:\s+numerals?)?\s+(?:of\s+)?(.+))", low)
    if roman:
        value = _number_value(roman.group(1) or roman.group(2))
        if value is not None and float(value).is_integer() \
                and 1 <= int(float(value)) <= 3999:
            return {"command": "roman", "value": int(float(value))}
        return None
    base_conv = re.fullmatch(
        r"(?:(?:calculate|compute|what is|what's)\s+)?"
        r"(?:(.+?)\s+in\s+(binary|hex(?:adecimal)?)"
        r"|(binary|hex(?:adecimal)?)\s+(?:of\s+)?(.+))", low)
    if base_conv:
        value = _number_value(base_conv.group(1) or base_conv.group(4))
        kind = base_conv.group(2) or base_conv.group(3)
        if value is not None and float(value).is_integer() \
                and 0 <= int(float(value)) <= 10_000_000:
            return {"command": "base_convert",
                    "kind": "hex" if kind.startswith("hex") else "binary",
                    "value": int(float(value))}
        return None
    bare = re.fullmatch(
        r"(.+?)\s+(divided by|multiplied by|times|plus|minus)\s+(.+)",
        low)
    if bare and not re.search(
            r"\b(calculate|compute|what|how|explain|tell)\b", low):
        a = _number_value(bare.group(1))
        b = _number_value(bare.group(3))
        if a is not None and b is not None:
            op = {"divided by": "/", "multiplied by": "*",
                  "times": "*", "plus": "+", "minus": "-"}[bare.group(2)]
            return {"command": "calculate",
                    "expression": f"({a}){op}({b})"}
    # FIX24-E2E: verb arithmetic ("divide 100 by 4", "multiply 6
    # by 7", "subtract 5 from 20", "add 5 and 7") and a spaced
    # list ("average of 10 20 30") fell through to the model.
    verb = re.fullmatch(
        r"(?:calculate|compute|what is|what's)?\s*"
        r"(divide|multiply|subtract|add)\s+(.+?)\s+"
        r"(by|from|and|to)\s+(.+)", low)
    if verb:
        a = _number_value(verb.group(2))
        b = _number_value(verb.group(4))
        pairs = {("divide", "by"): f"({a})/({b})",
                 ("multiply", "by"): f"({a})*({b})",
                 ("subtract", "from"): f"({b})-({a})",
                 ("add", "and"): f"({a})+({b})",
                 ("add", "to"): f"({b})+({a})"}
        expr = pairs.get((verb.group(1), verb.group(3)))
        if a is not None and b is not None and expr:
            return {"command": "calculate", "expression": expr}
        return None
    # P51B78-B (b77 remaining): verbless "50 thousand from
    # 1 lakh" fell through while "subtract 50 thousand from
    # 1 lakh" answered; "take/deduct … from" and "… less
    # than …" are the same spoken subtraction. Both sides
    # must be whole numbers, so ordinary chat ("50 thousand
    # from Delhi") still falls through.
    from_sub = re.fullmatch(
        r"(?:(?:calculate|compute|what is|what's)\s+)?"
        r"(?:(?:take(?:\s+out)?|deduct|remove)\s+)?(.+?)"
        r"\s+(?:deducted\s+from|from|less\s+than)\s+(.+)", low)
    if from_sub:
        a = _number_value(from_sub.group(1))
        b = _number_value(from_sub.group(2))
        if a is not None and b is not None:
            return {"command": "calculate",
                    "expression": f"({b})-({a})"}
    # P51B79-B (b78 remaining, ambiguous): bare "50 thousand
    # out of 1 lakh" / "1 lakh me se 50 hazaar" / "1 lakh se
    # 50 hazaar" can mean the share or the remainder, so they
    # still fall through unguessed. The marked forms are not
    # ambiguous and fell through while their twins answered:
    # out-of + bacha/left (remainder) or percent/marks
    # (share), me-se + bacha/nikalo or kitna percent, Hindi
    # se-kam (the less-than twin), verbless "1 lakh less 50
    # thousand". Both sides must be whole numbers.
    # P51B80-B (b79 remaining): the marks context around an
    # out-of pair fell through ("marks me 50 out of 100",
    # "mere 50 out of 100 marks aaye", "50/100 marks",
    # "100 me se 50 marks") and "50 out of 100 in marks" was
    # misread as a unit conversion, while "50 marks out of
    # 100" answered. Explicit marks/number/exam context only;
    # bare "50 out of 100" / "50 out of 100 students" stay
    # unguessed. Both sides must be whole numbers.
    _marks_tail = (r"(?:\s+(?:marks|number|नंबर))?"
                   r"(?:\s+(?:aaye|aaya|mile|mila|hai|hain|आए|आया|मिले|मिला|है|हैं))?"
                   r"(?:\s+kitn[ae]\s+(?:percent|percentage|"
                   r"pratishat))?")
    _marks_forms = [
        (r"(?:(?:my|mere|meri|exam|total)\s+)?"
         r"(?:marks|score|number)\s*(?:mein|me|in|:|-)?\s*"
         r"(.+?)\s*(?:out of|/)\s*(.+?)" + _marks_tail, False),
        (r"exam\s+(?:mein|me)\s+(.+?)\s+"
         r"(?:marks|number|नंबर)\s+out of\s+(.+?)" + _marks_tail,
         False),
        (r"(?:exam\s+(?:mein|me)|in\s+(?:marks|exam))\s+"
         r"(.+?)\s+out of\s+(.+?)" + _marks_tail, False),
        (r"(?:mere|meri|mujhe|my|मेरे|मेरी|मुझे)\s+(.+?)\s+out of\s+(.+?)\s+"
         r"(?:marks|number|नंबर)(?:\s+(?:aaye|aaya|mile|mila|आए|आया|मिले|मिला))?",
         False),
        (r"(?:(?:mere|meri|my|मेरे|मेरी)\s+)?(.+?)\s+(?:marks|number|score|नंबर)\s+out of\s+(.+?)"
         + _marks_tail, False),
        (r"(.+?)\s+out of\s+(.+?)\s+"
         r"(?:in\s+(?:marks|exam)|marks\s+(?:mein|me)|score|"
         r"(?:marks|number|नंबर)\s+(?:aaye|aaya|mile|mila|आए|आया|मिले|मिला))"
         r"(?:\s+(?:kitn[ae]|कितना|कितने)\s+(?:percent|percentage|pratishat|प्रतिशत))?",
         False),
        (r"(.+?)\s*/\s*(.+?)\s+marks" + _marks_tail, False),
        (r"(?:(?:mere|meri|my|मेरे|मेरी)\s+)?(.+?)\s+(?:me(?:in)?|में)\s+(?:se|से)\s+(.+?)\s+"
         r"(?:marks|number|नंबर)(?:\s+(?:aaye|aaya|mile|mila|आए|आया|मिले|मिला))?",
         True),
        (r"(?:(?:mere|meri|my|मेरे|मेरी)\s+)?(.+?)\s+(?:marks|number|नंबर)\s+"
         r"(?:aaye|aaya|mile|mila|आए|आया|मिले|मिला)\s+(.+?)\s+(?:me(?:in)?|में)\s+(?:se|से)",
         False),
        (r"(?:(?:mere|meri|my|मेरे|मेरी)\s+)?(.+?)\s+(?:marks|number|नंबर)\s+(.+?)\s+(?:me(?:in)?|में)\s+(?:se|से)"
         r"(?:\s+(?:aaye|aaya|mile|mila|आए|आया|मिले|मिला))?", False),
        (r"(?:total\s+)?marks\s+(.+?)\s+(?:me(?:in)?|में)(?:\s+(?:se|से))?\s+"
         r"(.+?)(?:\s+(?:aaye|aaya|mile|mila|आए|आया|मिले|मिला))?", True),
        (r"(?:total\s+)?(.+?)\s+marks\s+(?:me(?:in)?|में)(?:\s+(?:se|से))?\s+"
         r"(.+?)(?:\s+(?:aaye|aaya|mile|mila|आए|आया|मिले|मिला))?", True),
    ]
    for _pattern, _whole_first in _marks_forms:
        marks_ctx = re.fullmatch(_pattern, low)
        if not marks_ctx:
            continue
        _got = _number_value(marks_ctx.group(
            2 if _whole_first else 1))
        _total = _number_value(marks_ctx.group(
            1 if _whole_first else 2))
        if _got is not None and _total is not None \
                and float(_total) != 0:
            return {"command": "marks_percent",
                    "got": float(_got), "total": float(_total)}
    # P51B81-B: the explicit got/percentage/attendance twins
    # were digit-only ("i got 50 out of 100" answered, "i got
    # fifty out of hundred" / "percentage fifty out of
    # hundred" / "attendance fifty out of hundred" fell
    # through). Explicit context only, whole numbers only;
    # bare "fifty out of hundred" stays unguessed.
    _share_forms = [
        (r"(?:i\s+)?(?:got|scored)\s+(.+?)\s+out of\s+(.+?)"
         r"(?:\s+marks)?(?:\s+(?:percentage|percent))?",
         "marks_percent"),
        (r"(?:percentage|percent)\s+(.+?)\s+out of\s+(.+)",
         "share_percent"),
        (r"attendance\s+(?:(?:percentage|percent)\s+)?(.+?)"
         r"\s+(?:present\s+)?out of\s+(.+?)"
         r"(?:\s+(?:percentage|percent))?",
         "attendance_pct"),
        (r"(.+?)\s+present\s+out of\s+(.+?)"
         r"(?:\s+attendance)?(?:\s+(?:percentage|percent))?",
         "attendance_pct"),
        (r"(.+?)\s+out of\s+(.+?)\s+attendance"
         r"(?:\s+(?:percentage|percent))?",
         "attendance_pct"),
    ]
    for _pattern, _kind in _share_forms:
        _share = re.fullmatch(_pattern, low)
        if not _share:
            continue
        _got = _number_value(_share.group(1))
        _total = _number_value(_share.group(2))
        if _got is None or _total is None \
                or float(_total) == 0:
            continue
        if _kind == "share_percent":
            return {"command": "calculate",
                    "expression": f"({_got}/{_total})*100"}
        if _kind == "attendance_pct":
            return {"command": "attendance_pct",
                    "present": float(_got),
                    "total": float(_total)}
        return {"command": "marks_percent",
                "got": float(_got), "total": float(_total)}
    out_of = re.fullmatch(
        r"(?:(?:calculate|compute|what is|what's)\s+)?"
        r"(?:how much (?:is )?(?:left|remaining|remains)"
        r"(?: if| from)?\s+)?(.+?)\s+out of\s+(.+?)\s+"
        r"(kitna\s+bacha|kitna\s+bachega|bacha(?:\s+kitna)?|"
        r"bachega(?:\s+kitna)?|"
        r"how much (?:is )?(?:left|remaining|remains)|"
        r"left|remaining|remains|"
        r"(?:kitn[ae]|कितना|कितने)\s+(?:percent|percentage|pratishat|प्रतिशत)|"
        r"(?:percent|percentage|pratishat)(?:\s+kitn[ae])?|"
        r"marks)", low)
    if out_of:
        a = _number_value(out_of.group(1))
        b = _number_value(out_of.group(2))
        # P51B80-B: "aadha out of 100 kitna percent" read the
        # part as 0.5 absolute (0.5%); a bare fraction part is
        # that share of the whole, as in "100 me se aadha".
        _frac_part = _fraction_phrase_value(out_of.group(1))
        if _frac_part is not None and b is not None:
            a = _fmt_num(_frac_part * float(b))
        if a is not None and b is not None:
            if "percent" in out_of.group(3) \
                    or "pratishat" in out_of.group(3) \
                    or out_of.group(3) == "marks":
                if float(b) != 0:
                    return {"command": "calculate",
                            "expression": f"({a}/{b})*100"}
            else:
                return {"command": "calculate",
                        "expression": f"({b})-({a})"}
    remains = re.fullmatch(
        r"(?:how much (?:is )?(?:left|remaining|remains)"
        r"(?: if| from)?\s+)(.+?)\s+out of\s+(.+)"
        r"|what remains of\s+(.+?)\s+after\s+(.+)"
        r"|remaining\s+(.+?)\s+from\s+(.+)", low)
    if remains:
        if remains.group(1) is not None:
            part = _number_value(remains.group(1))
            whole = _number_value(remains.group(2))
        elif remains.group(3) is not None:
            whole = _number_value(remains.group(3))
            part = _number_value(remains.group(4))
        else:
            part = _number_value(remains.group(5))
            whole = _number_value(remains.group(6))
        if whole is not None and part is not None:
            return {"command": "calculate",
                    "expression": f"({whole})-({part})"}
    me_se = re.fullmatch(
        r"(.+?)\s+(?:me(?:in)?|में)\s+(?:se|से)\s+(.+?)"
        r"(?:\s+(?:kharch|gaya))?\s+"
        r"((?:kitn[ae]|कितना|कितने)\s+(?:percent|percentage|pratishat|प्रतिशत)|"
        r"(?:percent|percentage|pratishat|प्रतिशत)\s+(?:kitn[ae]|कितना|कितने)|"
        r"(?:(?:kitna|कितना)\s+)?(?:bacha|bachega|bachi|बचा|बचेगा|बची)(?:\s+(?:kitna|कितना))?|"
        r"nikalo|minus)", low)
    if me_se:
        whole = _number_value(me_se.group(1))
        part = _number_value(me_se.group(2))
        # P51B80-B: "100 me se aadha/pauna kitna bacha"
        # answered (100)-(0.5)/(0.75) — the bare fraction is
        # that share of the whole taken, not an absolute.
        _frac_part = _fraction_phrase_value(me_se.group(2))
        if _frac_part is not None and whole is not None:
            part = _fmt_num(_frac_part * float(whole))
        if whole is not None and part is not None:
            if ("percent" in me_se.group(3) or "प्रतिशत" in me_se.group(3)) \
                    or "pratishat" in me_se.group(3):
                if float(whole) != 0:
                    return {"command": "calculate",
                            "expression": f"({part}/{whole})*100"}
            else:
                return {"command": "calculate",
                        "expression": f"({whole})-({part})"}
    me_se_frac = re.fullmatch(
        r"(.+?)\s+(?:me(?:in)?|में)\s+(?:se|से)\s+(.+?)"
        r"(?:\s+kitna(?:\s+(?:hai|hoga))?)?", low)
    if me_se_frac:
        _whole = _number_value(me_se_frac.group(1))
        _frac = _fraction_phrase_value(me_se_frac.group(2))
        if _whole is not None and _frac is not None:
            return {"command": "calculate",
                    "expression": f"({_whole})*{_fmt_num(_frac)}"}
    se_kam = re.fullmatch(
        r"(.+?)\s+se\s+(.+?)\s+"
        r"(?:kam|ghatao|nikalo)(?:\s+kitna)?(?:\s+hai)?", low)
    if se_kam:
        whole = _number_value(se_kam.group(1))
        part = _number_value(se_kam.group(2))
        if whole is not None and part is not None:
            return {"command": "calculate",
                    "expression": f"({whole})-({part})"}
    nikalo_se = re.fullmatch(
        r"(.+?)\s+nikalo\s+(.+?)\s+se", low)
    if nikalo_se:
        part = _number_value(nikalo_se.group(1))
        whole = _number_value(nikalo_se.group(2))
        if whole is not None and part is not None:
            return {"command": "calculate",
                    "expression": f"({whole})-({part})"}
    # "50 hazaar 1 lakh se kam" (part whole se kam): split
    # the left side at every point; both halves must be
    # whole numbers.
    _kam_tokens = low.split()
    if _kam_tokens[-2:] == ["kam", "hai"]:
        _kam_tokens = _kam_tokens[:-1]
    if _kam_tokens[-2:] == ["kam", "kitna"]:
        _kam_tokens = _kam_tokens[:-1]
    if len(_kam_tokens) >= 4 and _kam_tokens[-1] == "kam" \
            and _kam_tokens[-2] == "se":
        _left = _kam_tokens[:-2]
        for _split in range(1, len(_left)):
            part = _number_value(" ".join(_left[:_split]))
            whole = _number_value(" ".join(_left[_split:]))
            if part is not None and whole is not None:
                return {"command": "calculate",
                        "expression": f"({whole})-({part})"}
    less = re.fullmatch(r"(.+?)\s+less\s+(.+)", low)
    if less:
        a = _number_value(less.group(1))
        b = _number_value(less.group(2))
        if a is not None and b is not None:
            return {"command": "calculate",
                    "expression": f"({a})-({b})"}
    if listing:
        spaced = listing.group(2).split()
        # P51B77-B: "average of 1 lakh 2 lakh" — pair digit+scale
        # tokens before valuing, else each half is not a number.
        paired, _i = [], 0
        while _i < len(spaced):
            if _i + 1 < len(spaced) and spaced[_i + 1] in _SCALES \
                    and re.fullmatch(r"[0-9][0-9,]*(?:\.[0-9]+)?",
                                     spaced[_i]):
                paired.append(f"{spaced[_i]} {spaced[_i + 1]}")
                _i += 2
            else:
                paired.append(spaced[_i])
                _i += 1
        values = [_number_value(part) for part in paired]
        if len(values) >= 2 and all(v is not None for v in values):
            if listing.group(1) == "product":
                expr = "*".join(f"({v})" for v in values)
            else:
                joined = "+".join(f"({v})" for v in values)
                expr = (f"({joined})/{len(values)}"
                        if listing.group(1) in ("average", "mean")
                        else joined)
            return {"command": "calculate", "expression": expr}
    # P51B77-B: "what is 1 lakh + 50 thousand" / "1 lakh / 2"
    # fell through (word-operator twin answered). Single symbol
    # op, both sides whole numbers, and a scale/money marker so
    # plain "5+3" keeps its existing expression shape.
    # P51B90-B: "500/- + 200/-" fell through / "calculate
    # 500/- * 2" answered "cannot calculate" while the word
    # twin answered; invoice /- (never before a digit, so
    # "500/-2" stays division) adds no value.
    _sym_low = re.sub(r"(?<=\d)\s*/-(?![0-9.])", "", low)
    symbol = re.fullmatch(
        r"(?:(?:calculate|compute|what is|what's)\s+)?"
        r"(.+?)\s*([+\-*/])\s*(.+)", _sym_low)
    if symbol and re.search(
            r"lakh|lac|crore|arab|kharab|neel|padma|shankh|"
            r"million|billion|trillion|thousand|₹|rupees|rupaye|"
            r"rupaya|rupaiya|/-|\brs\.?\b|\d\s*k\b", low):
        a = _number_value(symbol.group(1))
        b = _number_value(symbol.group(3))
        if a is not None and b is not None and not (
                symbol.group(2) == "/" and float(b) == 0):
            return {"command": "calculate",
                    "expression": f"({a}){symbol.group(2)}({b})"}
    spoken = re.fullmatch(
        r"(?:calculate|compute|what is|what's)\s+(.+)", low)
    if spoken and re.search(
            r"\b(plus|minus|times|divided by|multiplied by|"
            r"to the power(?: of)?)\b", spoken.group(1)):
        expr = spoken.group(1)
        expr = re.sub(r"(?<=\d),(?=\d)", "", expr)
        for word, symbol in (("divided by", "/"),
                             ("multiplied by", "*"),
                             ("to the power of", "**"),
                             ("to the power", "**"),
                             ("times", "*"), ("plus", "+"),
                             ("minus", "-")):
            expr = re.sub(rf"\b{word}\b", symbol, expr)
        expr = expr.strip()
        if re.fullmatch(r"-?[0-9][0-9.+*/() %\-]*", expr) and \
                re.search(r"[+*/%\-]", expr[1:]):
            return {"command": "calculate", "expression": expr}
    return None


# FIX15-E2E: Hindi spoken sums ('das jod panch kitna hota hai',
# 'दस जोड़ पांच') fell through to the model, so a no-model Hindi
# voice user got no answer to a plain sum — the same defect class
# as the English word-number rounds. Roman + Devanagari number
# words to 100 plus sau/hazaar/lakh scales; strict whole-message
# shape so ordinary Hindi chat is never hijacked.
_HINDI_NUMBERS = {
    "shunya": 0, "ek": 1, "do": 2, "teen": 3, "chaar": 4, "char": 4,
    "paanch": 5, "panch": 5, "chhe": 6, "chhah": 6, "saat": 7,
    "aath": 8, "nau": 9, "das": 10, "gyarah": 11, "barah": 12,
    "baarah": 12,  # P51B17-B: "baarah guna aath" fell through
    "terah": 13, "chaudah": 14, "pandrah": 15, "solah": 16,
    "satrah": 17, "atharah": 18, "unnis": 19, "bees": 20,
    # FIX16-E2E: 21-99 were mostly missing (only ikkees/baais),
    # so 'ikkis jod das' fell through; common spellings included.
    "ikkees": 21, "ikkis": 21, "baais": 22, "bais": 22,
    "teis": 23, "chaubees": 24, "chaubis": 24, "pachis": 25, "pachchis": 25,
    "pachchees": 25, "chhabbis": 26, "sattavan": 57,
    "atthavan": 58, "tiresath": 63, "chhiyasath": 66,
    "sadsath": 67, "adsath": 68, "chhihattar": 76,
    "sattasi": 87, "chhabis": 26, "chhabbees": 26, "sattais": 27,
    "atthais": 28, "untees": 29, "untis": 29, "tees": 30,
    "iktis": 31, "iktees": 31, "battis": 32, "taintis": 33,
    "chauntis": 34, "paintis": 35, "chhattis": 36, "saintis": 37,
    "adtis": 38, "untalis": 39, "chaalees": 40, "iktalis": 41,
    "bayalis": 42, "taintalis": 43, "chavalis": 44, "paintalis": 45,
    "chhiyalis": 46, "saintalis": 47, "adtalis": 48, "unchas": 49,
    "ikyavan": 51, "bavan": 52, "tirpan": 53, "chauvan": 54,
    "pachpan": 55, "chhappan": 56, "sattavan": 57, "atthavan": 58,
    "unsath": 59, "iksath": 61, "basath": 62, "tirsath": 63,
    "chaunsath": 64, "painsath": 65, "chhiyasath": 66, "sadsath": 67,
    "adsath": 68, "unhattar": 69, "ikhattar": 71, "bahattar": 72,
    "tihattar": 73, "chauhattar": 74, "pachhattar": 75,
    "chhihattar": 76, "sathattar": 77, "athhattar": 78, "unasi": 79,
    "ikyasi": 81, "bayasi": 82, "tirasi": 83, "chaurasi": 84,
    "pachasi": 85, "chhiyasi": 86, "satasi": 87, "athasi": 88,
    "navasi": 89, "ikyanve": 91, "banve": 92, "tiranve": 93,
    "chauranve": 94, "pachanve": 95, "chhiyanve": 96,
    "satanve": 97, "athanve": 98, "ninyanve": 99,
    "chalis": 40, "pachaas": 50, "pachas": 50, "saath": 60,
    "sattar": 70, "assi": 80, "nabbe": 90, "sau": 100,
    "hazaar": 1000, "hazar": 1000, "lakh": 100_000,
    "शून्य": 0, "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5,
    "पाँच": 5, "छह": 6, "सात": 7, "आठ": 8, "नौ": 9, "दस": 10,
    "ग्यारह": 11, "बारह": 12, "तेरह": 13, "चौदह": 14, "पंद्रह": 15,
    "सोलह": 16, "सत्रह": 17, "अठारह": 18, "उन्नीस": 19, "बीस": 20,
    "इक्कीस": 21, "बाईस": 22, "तेईस": 23, "चौबीस": 24, "पच्चीस": 25,
    "छब्बीस": 26, "सत्ताईस": 27, "अट्ठाईस": 28, "उनतीस": 29,
    "इकतीस": 31, "बत्तीस": 32, "तैंतीस": 33, "चौंतीस": 34,
    "पैंतीस": 35, "छत्तीस": 36, "सैंतीस": 37, "अड़तीस": 38,
    "उनतालीस": 39, "इकतालीस": 41, "बयालीस": 42, "तैंतालीस": 43,
    "चौवालीस": 44, "पैंतालीस": 45, "छियालीस": 46, "सैंतालीस": 47,
    "अड़तालीस": 48, "उनचास": 49, "इक्यावन": 51, "बावन": 52,
    "तिरेपन": 53, "चौवन": 54, "पचपन": 55, "छप्पन": 56,
    "सत्तावन": 57, "अट्ठावन": 58, "उनसठ": 59, "इकसठ": 61,
    "बासठ": 62, "तिरेसठ": 63, "चौंसठ": 64, "पैसठ": 65,
    "छियासठ": 66, "सड़सठ": 67, "अड़सठ": 68, "उनहत्तर": 69,
    "इकहत्तर": 71, "बहत्तर": 72, "तिहत्तर": 73, "चौहत्तर": 74,
    "पचहत्तर": 75, "छिहत्तर": 76, "सतहत्तर": 77, "अठहत्तर": 78,
    "उनासी": 79, "इक्यासी": 81, "बयासी": 82, "तिरासी": 83,
    "चौरासी": 84, "पचासी": 85, "छियासी": 86, "सत्तासी": 87,
    "अट्ठासी": 88, "नवासी": 89, "इक्यानवे": 91, "बानवे": 92,
    "तिरानवे": 93, "चौरानवे": 94, "पचानवे": 95, "छियानवे": 96,
    "सत्तानवे": 97, "अट्ठानवे": 98, "निन्यानवे": 99,
    "तीस": 30, "चालीस": 40, "पचास": 50, "साठ": 60, "सत्तर": 70,
    "अस्सी": 80, "नब्बे": 90, "सौ": 100, "हज़ार": 1000, "हजार": 1000,
    "लाख": 100_000,
}
_HINDI_OPERATORS = {
    # P51B10-B: roman "jama" was missing — "paanch jama teen"
    # fell through while "पाँच जमा तीन" and digit "5 jama 3"
    # worked.
    "jod": "+", "jodkar": "+", "jama": "+", "जोड़": "+", "जोड़": "+",
    "जमा": "+",
    "ghata": "-", "ghatao": "-", "घटा": "-", "घटाओ": "-",
    "guna": "*", "गुणा": "*", "गुना": "*",  # P51B76-B: गुना spelling fell through
    "jodo": "+", "जोड़ो": "+", "जोड़ो": "+", "bhaag": "/", "bhag": "/",
    "भाग": "/",
}
_HINDI_TAIL = {"kitna", "hota", "hai", "hoga", "कितना", "होता", "है",
               "होगा", "बताओ", "batao"}


_HINDI_SCALES = {"sau": 100, "सौ": 100, "hazaar": 1000, "hazar": 1000,
                 "हज़ार": 1000, "हजार": 1000, "lakh": 100_000,
                 "लाख": 100_000, "crore": 10_000_000, "करोड़": 10_000_000,
                 # P51B76-B: "ek arab jama ek arab" fell through.
                 "arab": 10**9, "अरब": 10**9, "kharab": 10**11,
                 "खरब": 10**11, "neel": 10**13, "नील": 10**13,
                 "padma": 10**15, "पद्म": 10**15, "shankh": 10**17,
                 "शंख": 10**17}


# FIX18-E2E: Hindi fraction words are how people actually say
# amounts ('dedh sau' = 150, 'dhai hazaar' = 2500, 'sadhe teen
# sau' = 350, 'sava sau' = 125, 'paune do sau' = 175); every one
# fell through to the model (FIX17 honest-remaining).
_HINDI_FRACTIONS = {"dedh": 1.5, "डेढ़": 1.5, "dhai": 2.5,
                    "ढाई": 2.5, "sava": 1.25, "सवा": 1.25,
                    # P51B77-B: aadha/आधा missing, so "aadha
                    # lakh jama aadha lakh" fell through while
                    # dedh/sava twins answered.
                    "aadha": 0.5, "आधा": 0.5,
                    # P51B78-B: pauna/पौना (three-quarters,
                    # before a scale) fell through while the
                    # paune/पौने spelling answered.
                    "pauna": 0.75, "पौना": 0.75}


# P51B80-B (b79 remaining): a bare fraction phrase as a
# multiplier of a stated whole — "1 lakh ka pauna" (0.75 of
# it), "100 ka sava/dedh/dhai", "aadha of 100", "100 ka teen
# chauthai" — fell through while "100 ka aadha" and "half of
# 100" answered. One reader for the ka/of/me-se forms.
_FRACTION_PHRASES = {
    **_HINDI_FRACTIONS, "aadhaa": 0.5, "chauthai": 0.25,
    "चौथाई": 0.25, "half": 0.5, "quarter": 0.25,
    "ek chauthai": 0.25, "एक चौथाई": 0.25,
    "teen chauthai": 0.75, "तीन चौथाई": 0.75,
    "paav": 0.25, "pav": 0.25,
    "one half": 0.5, "one quarter": 0.25,
    "one fourth": 0.25, "two quarters": 0.5,
    "three quarters": 0.75, "three fourths": 0.75}


def _fraction_phrase_value(text: str) -> float | None:
    text = re.sub(r"\s+(?:hissa|हिस्सा|guna|गुना)$", "",
                  text.strip().lower())
    if text in _FRACTION_PHRASES:
        return _FRACTION_PHRASES[text]
    match = re.fullmatch(
        r"(paune|पौने|sava|सवा|sadhe|sade|saadhe|साढ़े)\s+(.+)",
        text)
    if match:
        unit = _HINDI_NUMBERS.get(match.group(2))
        if unit is None and match.group(2).isdigit():
            unit = int(match.group(2))
        if unit is not None and 1 <= unit <= 99:
            offset = {"paune": -0.25, "पौने": -0.25,
                      "sava": 0.25, "सवा": 0.25}.get(
                          match.group(1), 0.5)
            return unit + offset
    return None


def _fmt_num(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else str(value)


# FIX29-E: number in words in the Indian system (lakh/crore) —
# how a cheque or form is filled here, not million/billion.
# FIX32-E2E: these tuples shadowed the _ONES/_TENS dicts above,
# so every word-number parse (spoken sums, "timer for five
# minutes", "remind me in five minutes/at five pm") crashed
# with TypeError since FIX29 — the endpoint 500'd and chat fell
# to the model. Distinct names; both tables live.
_ONES_WORDS = ("zero", "one", "two", "three", "four", "five", "six",
         "seven", "eight", "nine", "ten", "eleven", "twelve",
         "thirteen", "fourteen", "fifteen", "sixteen",
         "seventeen", "eighteen", "nineteen")
_TENS_WORDS = ("", "", "twenty", "thirty", "forty", "fifty", "sixty",
         "seventy", "eighty", "ninety")


def _under_hundred_words(value: int) -> str:
    if value < 20:
        return _ONES_WORDS[value]
    tens, ones = divmod(value, 10)
    return _TENS_WORDS[tens] + (f"-{_ONES_WORDS[ones]}" if ones else "")


def _indian_number_words(value: int) -> str:
    if value == 0:
        return "zero"
    parts = []
    for scale, name in ((10_000_000, "crore"), (100_000, "lakh"),
                        (1_000, "thousand"), (100, "hundred")):
        count, value = divmod(value, scale)
        if count:
            parts.append(f"{_under_hundred_words(count)} {name}")
    if value:
        parts.append(_under_hundred_words(value))
    return " ".join(parts)


def _hindi_number_phrase(tokens: list[str]) -> float | None:
    """FIX17-E2E: compound Hindi numbers ('do sau pachas' = 250,
    'ek hazaar do sau' = 1200, 'ek lakh pachaas hazaar') — the
    single-token table made every compound sum fall through.
    Strict: [unit scale]+ remainder, each scale once, descending.
    FIX18-E2E: fraction prefix (dedh/dhai/sava/paune/sadhe)."""
    if not tokens:
        return None
    if len(tokens) == 1:
        if tokens[0] in _HINDI_FRACTIONS:
            return _HINDI_FRACTIONS[tokens[0]]
        return _HINDI_NUMBERS.get(tokens[0])
    # Fraction prefix: [dedh|dhai|sava] [scale] [remainder], or
    # 'sadhe <unit>' / 'paune <unit>' then optional scale/remainder.
    frac, rest = None, tokens
    # P51B79-B: "sava do lakh" (2.25 lakh) fell through in
    # instant while paune do / sadhe teen answered and
    # Analyze/the sheet/documents counted sava do — sava
    # before a unit is unit + a quarter, like paune/sadhe.
    if tokens[0] in ("sava", "सवा") and len(tokens) >= 2:
        _unit = _HINDI_NUMBERS.get(tokens[1])
        if _unit is None and tokens[1].isdigit():
            _unit = int(tokens[1])
        if _unit is not None and 1 <= _unit <= 99 and (
                len(tokens) == 2
                or tokens[2] in _HINDI_SCALES):
            frac, rest = _unit + 0.25, tokens[2:]
    if frac is None and tokens[0] in _HINDI_FRACTIONS:
        frac, rest = _HINDI_FRACTIONS[tokens[0]], tokens[1:]
    # P51B14-B: "sade teen lakh kitna hota hai" — the typed
    # spellings of साढ़े were missing from the phrase reader.
    elif tokens[0] in ("sadhe", "sade", "saadhe", "साढ़े",
                       "paune", "पौने") \
            and len(tokens) >= 2:
        # P51B15-B: "paune sau kitna hota hai" / "paune lakh
        # kitna hota hai" fell through while "sava sau" /
        # "sava lakh" answered — paune before a bare scale
        # is three-quarters of it.
        if tokens[0] in ("paune", "पौने") \
                and tokens[1] in _HINDI_SCALES:
            frac, rest = 0.75, tokens[1:]
            total = frac * _HINDI_SCALES[rest[0]]
            if len(rest) == 1:
                return total
            remainder = _hindi_number_phrase(rest[1:])
            if remainder is None:
                # P51B79-B: "sava do lakh 50 thousand" — the
                # digit+thousand tail Analyze counted.
                _tail = _number_value(" ".join(rest[1:]))
                remainder = (float(_tail)
                             if _tail is not None else None)
            if remainder is None or remainder >= _HINDI_SCALES[rest[0]]:
                return None
            return total + remainder
        unit = _HINDI_NUMBERS.get(tokens[1])
        if unit is None or not 1 <= unit <= 99:
            return None
        frac = unit + 0.5 if tokens[0] in (
            "sadhe", "sade", "saadhe", "साढ़े") \
            else unit - 0.25
        rest = tokens[2:]
    if frac is not None:
        if not rest:
            return frac
        if rest[0] in _HINDI_SCALES:
            total = frac * _HINDI_SCALES[rest[0]]
            if len(rest) == 1:
                return total
            remainder = _hindi_number_phrase(rest[1:])
            if remainder is None:
                # P51B79-B: "sava do lakh 50 thousand" — the
                # digit+thousand tail Analyze counted.
                _tail = _number_value(" ".join(rest[1:]))
                remainder = (float(_tail)
                             if _tail is not None else None)
            if remainder is None or remainder >= _HINDI_SCALES[rest[0]]:
                return None
            return total + remainder
        return None
    total, i, last_scale = 0, 0, None
    while i < len(tokens):
        word = tokens[i]
        if word in _HINDI_SCALES and i == 0:
            total += _HINDI_SCALES[word]
            last_scale = _HINDI_SCALES[word]
            i += 1
            continue
        value = _HINDI_NUMBERS.get(word)
        if value is None or value >= 100:
            return None
        if i + 1 < len(tokens) and tokens[i + 1] in _HINDI_SCALES:
            scale = _HINDI_SCALES[tokens[i + 1]]
            if last_scale is not None and scale >= last_scale:
                return None
            total += value * scale
            last_scale = scale
            i += 2
            continue
        if i != len(tokens) - 1:
            return None
        total += value
        i += 1
    return total


def _parse_hindi_arithmetic(low: str) -> dict[str, Any] | None:
    tokens = low.replace("-", " ").split()
    if tokens and tokens[0] in ("calculate", "compute"):
        tokens = tokens[1:]
    while tokens and tokens[-1] in _HINDI_TAIL:
        tokens.pop()
    joined = " ".join(tokens)
    # FIX18-E2E: Hindi average ('das aur bees ka ausat') and
    # percent change ('200 par 10 percent vriddhi/kami') fell
    # through (FIX17 honest-remaining); English forms already work.
    ausat = re.fullmatch(
        r"(.+?)\s+(?:ka|का)\s+(?:ausat|औसत)", joined)
    if ausat:
        # P51B18-B: "100 200 300 ka ausat" (space list) fell
        # through while "100 aur 200 ka ausat" worked. Digit
        # lists split on spaces; word numbers keep phrases.
        if re.fullmatch(r"[\d,\s.]+", ausat.group(1)):
            parts = ausat.group(1).replace(",", " ").split()
        else:
            parts = re.split(r"\s*(?:,|aur|और)\s*",
                             ausat.group(1))
        values = []
        for part in parts:
            value = _number_value(part)
            if value is None:
                hindi = _hindi_number_phrase(part.split())
                value = _fmt_num(hindi) if hindi is not None else None
            if value is None:
                values = []
                break
            values.append(value)
        if len(values) >= 2:
            return {"command": "calculate",
                    "expression": f"({'+'.join(values)})/{len(values)}"}
        return None
    change = re.fullmatch(
        r"(.+?)\s+(?:par|पर)\s+(.+?)\s*(?:%|percent|pratishat|प्रतिशत)"
        r"\s+(?:ki\s+|की\s+)?(vriddhi|kami|वृद्धि|कमी)", joined)
    if change:
        base = _number_value(change.group(1))
        if base is None:
            hindi = _hindi_number_phrase(change.group(1).split())
            base = _fmt_num(hindi) if hindi is not None else None
        pct = _number_value(change.group(2))
        if pct is None:
            hindi = _hindi_number_phrase(change.group(2).split())
            pct = _fmt_num(hindi) if hindi is not None else None
        if base is not None and pct is not None:
            sign = "+" if change.group(3) in ("vriddhi", "वृद्धि") else "-"
            return {"command": "calculate",
                    "expression": f"({base}){sign}({base})*({pct})/100"}
        return None
    # P51B15-B: scale-to-scale asks — "1 lakh me kitne
    # hazaar hote hain", "ek lakh me kitne hazaar hote
    # hain" (which the converter answered with a bogus
    # unknown-unit "me" refusal), "1 crore me kitne lakh",
    # "10 lakh me kitne crore" — fell through / mis-answered
    # while "1 lakh kitna hota hai" answered. Both scales
    # named, so the ratio is exact.
    scale_conv = re.fullmatch(
        r"(.+?)\s+(sau|hundred|hazaar|hazar|thousand|lakh|lac|"
        r"crore|सौ|हजार|हज़ार|लाख|करोड़)\s+me(?:in)?\s+kitne\s+"
        r"(sau|hundred|hazaar|hazar|thousand|lakh|lac|crore|सौ|"
        r"हजार|हज़ार|लाख|करोड़)(?:\s+(?:hote\s+hain|hota\s+hai|"
        r"honge|hai))?", joined)
    if scale_conv:
        scales15 = {"sau": 100, "hundred": 100, "सौ": 100,
                    "hazaar": 1_000, "hazar": 1_000,
                    "thousand": 1_000, "हजार": 1_000,
                    "हज़ार": 1_000, "lakh": 100_000,
                    "lac": 100_000, "लाख": 100_000,
                    "crore": 10_000_000, "करोड़": 10_000_000}
        amount15 = _hindi_number_phrase(
            f"{scale_conv.group(1)} {scale_conv.group(2)}".split())
        if amount15 is None:
            digit15 = _number_value(scale_conv.group(1))
            if digit15 is not None:
                amount15 = (float(digit15)
                            * scales15[scale_conv.group(2)])
        if amount15 is not None and amount15 >= 0:
            return {"command": "calculate",
                    "expression": f"({ _fmt_num(amount15)})/"
                                  f"({scales15[scale_conv.group(3)]})"}
        return None
    # P51B15-B: "das me se teen gaya kitna bacha" / "10 me
    # se 3 gaya" — the spoken subtraction — fell through
    # while "das me se teen kam" style percent forms and
    # "paanch aur teen" (plus) answered. Both sides must
    # parse as numbers.
    gaya = re.fullmatch(
        r"(.+?)\s+me(?:in)?\s+se\s+(.+?)\s+gaya"
        r"(?:\s+kitna\s+(?:bacha|bachega|hai))?", joined)
    if gaya:
        def _gaya_operand(part):
            value = _hindi_number_phrase(part.split())
            if value is None:
                digit = _number_value(part)
                value = float(digit) if digit is not None else None
            return value
        left15 = _gaya_operand(gaya.group(1))
        right15 = _gaya_operand(gaya.group(2))
        if left15 is not None and right15 is not None:
            return {"command": "calculate",
                    "expression": f"{_fmt_num(left15)}-"
                                  f"{_fmt_num(right15)}"}
        return None
    # P51B15-B: "200 ka chautha hissa kitna hai" / "200 ka
    # teesra hissa" fell through while "200 ka aadha"
    # answered — the named fraction of a number.
    hissa = re.fullmatch(
        r"(.+?)\s+(?:ka|का)\s+(dusra|दूसरा|teesra|तीसरा|"
        r"chautha|चौथा|paanchva|panchva|पाँचवाँ|chhatha|छठा|"
        r"saatva|सातवाँ|aathva|आठवाँ|nauva|नौवाँ|dasva|दसवाँ)"
        r"\s+(?:hissa|हिस्सा)(?:\s+kitna(?:\s+(?:hai|hoga))?)?",
        joined)
    if hissa:
        value = _number_value(hissa.group(1))
        if value is None:
            hindi = _hindi_number_phrase(hissa.group(1).split())
            value = _fmt_num(hindi) if hindi is not None else None
        if value is not None:
            denom = {"dusra": 2, "दूसरा": 2, "teesra": 3,
                     "तीसरा": 3, "chautha": 4, "चौथा": 4,
                     "paanchva": 5, "panchva": 5, "पाँचवाँ": 5,
                     "chhatha": 6, "छठा": 6, "saatva": 7,
                     "सातवाँ": 7, "aathva": 8, "आठवाँ": 8,
                     "nauva": 9, "नौवाँ": 9, "dasva": 10,
                     "दसवाँ": 10}[hissa.group(2)]
            return {"command": "calculate",
                    "expression": f"({value})/{denom}"}
        return None
    # FIX17-E2E: '50 ka aadha/dugna', '144 ka vargmool',
    # '200 ka 10 percent' (digit or Hindi-word amounts).
    ka = re.fullmatch(
        # P51B15-B: "teen ka varg" / "5 ka varg kitna hota
        # hai" fell through while "9 ka vargmool" answered.
        r"(.+?)\s+(?:ka|का)\s+(aadha|aadhaa|आधा|dugna|दुगना|"
        # P51B18-B: "16 ka vargmul" (the common spelling)
        # and "5 ka ghan" (cube) fell through while
        # vargmool/varg answered.
        r"tiguna|तिगुना|chauguna|panchguna|paanchguna|"
        r"chhahguna|saatguna|aathguna|nauguna|dasguna|"
        r"vargmool|vargmul|वर्गमूल|varg|वर्ग|"
        r"ghan|घन)(?:\s+karo)?",
        " ".join(tokens))
    if ka:
        value = _number_value(ka.group(1))
        if value is None:
            hindi = _hindi_number_phrase(ka.group(1).split())
            value = _fmt_num(hindi) if hindi is not None else None
        if value is not None:
            word = ka.group(2)
            if word in ("vargmool", "vargmul", "वर्गमूल"):
                return {"command": "square_root", "value": value}
            if word in ("varg", "वर्ग"):
                return {"command": "calculate",
                        "expression": f"({value})*({value})"}
            if word in ("ghan", "घन"):
                return {"command": "calculate",
                        "expression": (f"({value})*({value})"
                                       f"*({value})")}
            _guna96 = {"dugna": 2, "दुगना": 2, "tiguna": 3,
                       "तिगुना": 3, "chauguna": 4, "panchguna": 5,
                       "paanchguna": 5, "chhahguna": 6,
                       "saatguna": 7, "aathguna": 8, "nauguna": 9,
                       "dasguna": 10}
            op = ("/2" if word in ("aadha", "aadhaa", "आधा")
                  else f"*{_guna96[word]}")
            return {"command": "calculate",
                    "expression": f"({value}){op}"}
        return None
    # P51B96-B: "500 ka teen guna" / "500 ko double karo"
    # fell through while "chaar guna 500" and "500 ka dugna"
    # answered — the stated multiple of a stated amount.
    guna96 = re.fullmatch(
        r"(.+?)\s+(?:ka|का)\s+(.+?)\s+(?:guna|गुना)"
        r"(?:\s+karo)?", joined) or re.fullmatch(
        r"(.+?)\s+ko\s+(double|triple)(?:\s+karo)?", joined)
    if guna96:
        def _guna_operand(part):
            value = _number_value(part)
            if value is None:
                hindi = _hindi_number_phrase(part.split())
                value = _fmt_num(hindi) if hindi is not None \
                    else None
            return value
        base96 = _guna_operand(guna96.group(1))
        factor96 = ({"double": "2", "triple": "3"}.get(
            guna96.group(2)) or _guna_operand(guna96.group(2)))
        if base96 is not None and factor96 is not None \
                and 0 < float(factor96) <= 10**6:
            return {"command": "calculate",
                    "expression": f"({base96})*({factor96})"}
        return None
    ka_pct = re.fullmatch(
        # P51B17-B: "500 rupaye ke 20 percent kitne hue" /
        # "das hazaar ke paanch percent kitne" fell through
        # while the ka form answered — ke is the same ask.
        r"(.+?)\s+(?:ka|ke|का|के)\s+(.+?)\s*(?:%|percent|pratishat|प्रतिशत)"
        # P51B14-B: "500 rupaye ka 10 percent kitna" fell
        # through while "500 ka 10 percent" answered — the
        # rupee word and the kitna tail were not accepted.
        r"(?:\s+kitn[ae](?:\s+(?:hota\s+hai|hoga|hai|hue|huye))?)?",
        " ".join(tokens))
    if ka_pct:
        base = _number_value(re.sub(
            r"\s+(?:rupees?|rupaye|rupaya|rupaiya|रुपये|रुपए)$", "",
            ka_pct.group(1)))
        if base is None:
            # P51B16-B: "das hazaar ka 5 percent kitna" /
            # "ek lakh ka das percent" fell through while
            # "10000 ka paanch percent" answered — the rate
            # read Hindi words, the amount did not.
            hindi = _hindi_number_phrase(re.sub(
                r"\s+(?:rupees?|rupaye|rupaya|rupaiya|रुपये|रुपए)$", "",
                ka_pct.group(1)).split())
            base = _fmt_num(hindi) if hindi is not None else None
        pct = _number_value(ka_pct.group(2))
        if pct is None:
            hindi = _hindi_number_phrase(ka_pct.group(2).split())
            pct = _fmt_num(hindi) if hindi is not None else None
        if base is not None and pct is not None:
            return {"command": "calculate",
                    "expression": f"({pct}/100)*({base})"}
        return None
    # P51B17-B: the difference ask — "500 aur 300 ka antar",
    # "paanch sau aur teen sau me antar kitna", "500 aur 300
    # ke beech antar kitna hai" — and the ghata-kar
    # subtraction "500 me se 200 ghata kar kitna bacha" fell
    # through while "difference between 500 and 300" and
    # "500 me se 200 ghatao" answered.
    def _antar_operand(part):
        value = _hindi_number_phrase(part.split())
        if value is None:
            digit = _number_value(part)
            value = float(digit) if digit is not None else None
        return value

    antar = re.fullmatch(
        r"(.+?)\s+(?:aur|और)\s+(.+?)\s+"
        r"(?:ka|ke\s+beech|me(?:in)?)\s+antar", joined)
    if antar:
        left17 = _antar_operand(antar.group(1))
        right17 = _antar_operand(antar.group(2))
        if left17 is not None and right17 is not None:
            hi17, lo17 = ((left17, right17)
                          if left17 >= right17
                          else (right17, left17))
            return {"command": "calculate",
                    "expression": f"{_fmt_num(hi17)}-"
                                  f"{_fmt_num(lo17)}"}
        return None
    ghata_kar = re.fullmatch(
        r"(.+?)\s+me(?:in)?\s+se\s+(.+?)\s+"
        r"(?:ghata\s+kar|kam\s+karo|ghatao)"
        r"(?:\s+kitna\s+(?:bacha|bachega|hai))?", joined)
    if ghata_kar:
        left17 = _antar_operand(ghata_kar.group(1))
        right17 = _antar_operand(ghata_kar.group(2))
        if left17 is not None and right17 is not None:
            return {"command": "calculate",
                    "expression": f"{_fmt_num(left17)}-"
                                  f"{_fmt_num(right17)}"}
        return None
    # P51B10-B: "do aur teen kitna hota hai" / "दो और तीन कितना
    # होता है" fell through — aur/और between two number phrases
    # (after the kitna-hota-hai tail above) is the spoken plus.
    # Both sides must parse as numbers, so "ram aur shyam" and
    # the ausat form above are untouched.
    # P51B16-B: "teen sau aur do sau jodo" / "300 aur 200
    # jodo" / "teen sau aur do sau ka yog kitna" fell through
    # while "teen sau jama do sau" answered — the jodo/yog
    # tail was not accepted.
    if tokens[-1:] == ["jodo"] or tokens[-2:] == ["jod", "do"]:
        tokens = tokens[:-1] if tokens[-1:] == ["jodo"] \
            else tokens[:-2]
    if tokens[-2:] in (["ka", "yog"], ["का", "योग"]):
        tokens = tokens[:-2]
    aur = [i for i, t in enumerate(tokens) if t in ("aur", "और")]
    if len(aur) == 1:
        i = aur[0]

        def _aur_operand(part):
            value = _hindi_number_phrase(part)
            if value is None and len(part) == 1:
                digit = _number_value(part[0])
                value = float(digit) if digit is not None else None
            return value

        left = _aur_operand(tokens[:i])
        right = _aur_operand(tokens[i + 1:])
        if left is not None and right is not None:
            return {"command": "calculate",
                    "expression": f"{_fmt_num(left)}+"
                                  f"{_fmt_num(right)}"}
        return None
    ops = [i for i, t in enumerate(tokens) if t in _HINDI_OPERATORS]
    if len(ops) != 1:
        return None
    i = ops[0]
    # P51B7-C: "2 जमा 3" fell through — operands were Hindi words
    # only, while people type digits with a Hindi operator word.
    def _operand(part):
        # P51B76-B: money operands ("₹500 jama ₹300",
        # "500 rupaye ghata 200 rupaye", "पाँच सौ रुपये जमा
        # तीन सौ रुपये") fell through while bare numbers
        # answered — the rupee mark adds no value.
        part = [t for t in part if t not in (
            "₹", "rs", "rs.", "rupees", "rupee", "rupaye", "rupaya", "rupaiya",
            "रुपये", "रुपए", "रुपया")]
        part = [t[1:] if t.startswith("₹") else t for t in part]
        part = [t[:-1] if t.endswith("₹") and len(t) > 1 else t
                for t in part]
        value = _hindi_number_phrase(part)
        if value is None and len(part) == 2 \
                and part[1] in _HINDI_SCALES \
                and part[0] not in _HINDI_SCALES \
                and part[0] not in _SCALES:
            # P51B81-B: "sau sau jod das" read the first sau
            # as a unit of the second (10000); a scale before
            # a scale is malformed, not a product.
            digit = _number_value(part[0])
            if digit is not None:
                value = float(digit) * _HINDI_SCALES[part[1]]
        if value is None and len(part) == 1:
            digit = _number_value(part[0])
            value = float(digit) if digit is not None else None
        return value

    left = _operand(tokens[:i])
    right = _operand(tokens[i + 1:])
    if left is not None and right is not None:
        return {"command": "calculate",
                "expression": f"{_fmt_num(left)}"
                              f"{_HINDI_OPERATORS[tokens[i]]}{_fmt_num(right)}"}
    return None


def _parse_square_root(low: str) -> dict[str, Any] | None:
    """FIX15-E2E: 'what is the square root of 144' / 'square root of
    one hundred forty four' fell through to the model."""
    # FIX27-E: "sqrt 81" / "square root 144" (no "of") fell
    # through while "square root of 144" worked.
    match = re.fullmatch(
        r"(?:calculate|compute|what is|what's)?\s*(?:the\s+)?"
        r"(?:square root|sqrt|vargmool|vargmul)(?: of)?\s+(.+)", low)
    if not match:
        # P51B99-B: dictation lands "√900" (vargmool + Hindi
        # number) and typed "√144 kitna" fell through — the
        # symbol the voice path itself produces was unreadable
        # in chat. Same for the ka form below.
        match = re.fullmatch(
            r"√\s*(.+?)(?:\s+kitna(?:\s+(?:hai|hoga))?)?", low)
    if not match:
        # FIX45-B: "144 ka square root" fell through.
        match = re.fullmatch(
            r"(.+?)\s+ka\s+(?:square root|sqrt|vargmool|vargmul)", low)
    if not match:
        return None
    rest = match.group(1).strip()
    # P51B77-B: "square root of 1 lakh" fell through.
    value = _number_value(rest)
    if value is not None:  # runner states negative plainly
        return {"command": "square_root", "value": value}
    return None


def _number_value(rest: str) -> str | None:  # noqa: PLR0911, PLR0912
    """Digit or English word number as a plain string, else None.

    P51B77-B: digit+scale and money forms ("1 lakh", "1.5 lakh",
    "₹1 lakh", "one lakh rupees", "10k", "dedh/aadha lakh",
    "half lakh", "1 lakh 50 thousand") returned None, so every
    sum naming them ("1 lakh plus 50 thousand", "add 1 lakh
    and 50 thousand", "half of 1 lakh", "15% of 1 lakh") fell
    through while the word twin answered. The money mark adds
    no value; scales must descend in a compound.
    """
    # P51B80-B: Devanagari digits ("१ लाख का पौना") fell
    # through while "१०० का पौना" answered; fold them like
    # Analyze/the sheet do.
    rest = rest.strip().lower().translate(
        {0x0966 + i: str(i) for i in range(10)})
    # P51B90-B: "rupees 500" / "500 rupees/-" / "500 rs/-"
    # fell through while "rupaye 500" / "500/-" answered; the
    # rupee word and invoice /- add no value in either order.
    rest = re.sub(
        r"^(?:₹|\$|rs\.?|inr|rupees?(?: (?:sign|symbol))?|"
        r"rupaye|rupaya|rupaiya|rupya|rupay)\s*", "", rest)
    for _ in range(3):
        rest = re.sub(r"\s*/-$", "", rest.strip()).strip()
        rest = re.sub(
            r"\s*(?:₹|rupees?|rupaye|rupaya|rupaiya|rupya|rupay|"
            r"rs\.?|inr|dollars?|euros?|pounds?|"
            r"रुपये|रुपए|रुपया|only|matra|मात्र)$", "", rest).strip()
    # P51B79-B: ".5 lakh" fell through here and typed text /
    # #VALUE! in Analyze/the sheet, while documents read it
    # as "5 lakh" — ten times the amount stated.
    if re.fullmatch(
            r"-?(?:[0-9][0-9,]*(?:\.[0-9]+)?|\.[0-9]+)", rest):
        return _fmt_num(float(rest.replace(",", ""))) \
            if rest.lstrip("-").startswith(".") \
            else rest.replace(",", "")
    digit_scale = re.fullmatch(
        r"(-?(?:[0-9][0-9,]*(?:\.[0-9]+)?|\.[0-9]+))"
        r"\s*([a-z]+|लाख|करोड़|हजार|हज़ार|सौ|अरब|खरब|नील|पद्म|शंख)",
        rest)
    if digit_scale and (digit_scale.group(2) in _SCALES
                        or digit_scale.group(2) in _HINDI_SCALES):
        _scale = _SCALES.get(digit_scale.group(2)) or \
            _HINDI_SCALES[digit_scale.group(2)]
        return _fmt_num(float(digit_scale.group(1).replace(",", ""))
                        * _scale)
    if re.fullmatch(
            r"-?(?:[0-9][0-9,]*(?:\.[0-9]+)?|\.[0-9]+)k", rest):
        return _fmt_num(float(rest[:-1].replace(",", "")) * 1_000)
    tokens = rest.replace("-", " ").split()
    if tokens[:1] == ["half"]:
        tail = tokens[2:] if tokens[1:2] in (["a"], ["an"]) \
            else tokens[1:]
        if len(tail) == 1 and tail[0] in _SCALES:
            return _fmt_num(0.5 * _SCALES[tail[0]])
        # P51B80-B: "half of 100" as an operand fell through
        # here; the ka/of fraction reader below owns it.
    if tokens[:1] in (["a"], ["an"]) and len(tokens) == 2 \
            and tokens[1] in _SCALES:
        return _fmt_num(float(_SCALES[tokens[1]]))
    parsed = _word_number(tokens, 0)
    if parsed and parsed[1] == len(tokens):
        return str(parsed[0])
    # P51B81-B (b80 remaining): a bare scale word is 1x the
    # scale — "fifty out of hundred marks" / "marks me 50 out
    # of hundred" / "sau me se pachas marks" fell through
    # while "fifty out of one hundred marks" and "sau jod
    # pachas" answered. Malformed doubles stay malformed:
    # "sau sau" / "hundred hundred" reach the compound reader
    # below as a single part and still return None.
    # Only the everyday totals (hundred/sau/thousand/hazaar):
    # a bare lakh/million is not a stated amount ("million
    # plus million" stays unguessed, b77 pin), while a
    # rupee-closed or cell amount reads whole on the other
    # surfaces.
    if len(tokens) == 1 and (tokens[0] in _SCALES
                             or tokens[0] in _HINDI_SCALES):
        _bare_scale = (_SCALES.get(tokens[0])
                       or _HINDI_SCALES[tokens[0]])
        if _bare_scale <= 1_000:
            return _fmt_num(float(_bare_scale))
        return None
    hindi = _hindi_number_phrase(tokens)
    if hindi is not None:
        return _fmt_num(hindi)
    # P51B80-B: "1 lakh ka pauna/sava", "aadha of 100",
    # "aadha hissa 100 ka" as an operand, so compounds
    # ("100 ka pauna plus 25", "half of 100 plus half of
    # 100") answer like their pauna-lakh twins. The base
    # must itself be a whole number phrase.
    ka_frac = re.fullmatch(r"(.+?)\s+(?:ka|का)\s+(.+)", rest)
    if ka_frac:
        _frac = _fraction_phrase_value(ka_frac.group(2))
        _base = (_number_value(ka_frac.group(1))
                 if _frac is not None else None)
        if _frac is not None and _base is not None:
            return _fmt_num(float(_base) * _frac)
    of_frac = re.fullmatch(r"(.+?)\s+of\s+(.+)", rest)
    if of_frac:
        _frac = _fraction_phrase_value(of_frac.group(1))
        _base = (_number_value(of_frac.group(2))
                 if _frac is not None else None)
        if _frac is not None and _base is not None:
            return _fmt_num(float(_base) * _frac)
    _tokens = rest.split()
    if _tokens[-1:] in (["ka"], ["का"]) and len(_tokens) >= 3:
        for _split in (3, 2, 1):
            if _split >= len(_tokens) - 1:
                continue
            _frac = _fraction_phrase_value(
                " ".join(_tokens[:_split]))
            _base = (_number_value(
                " ".join(_tokens[_split:-1]))
                if _frac is not None else None)
            if _frac is not None and _base is not None:
                return _fmt_num(float(_base) * _frac)
    # Compound digit scales: "1 lakh 50 thousand" (descending).
    parts, i, last = [], 0, None
    while i < len(tokens):
        if tokens[i] == "and" and parts:
            i += 1
            continue
        # P51B81-B: "sau sau pachas" read as 100x100+50; a
        # bare scale before a scale is malformed.
        if tokens[i] in _SCALES or tokens[i] in _HINDI_SCALES:
            if i + 1 < len(tokens) and tokens[i + 1] in _SCALES:
                return None
        head = _number_value(tokens[i]) if i + 1 < len(tokens) \
            and tokens[i + 1] in _SCALES else None
        if head is None:
            # P51B78-B: bare tail "1 lakh 500" (smaller than
            # the last scale) is part of the compound.
            if parts and i == len(tokens) - 1:
                tail = _number_value(tokens[i])
                if tail is not None and float(tail) < last:
                    parts.append(float(tail))
                    i += 1
                    break
            return None
        scale = _SCALES[tokens[i + 1]]
        if last is not None and scale >= last:
            return None
        parts.append(float(head) * scale)
        last, i = scale, i + 2
    if len(parts) >= 2:
        return _fmt_num(sum(parts))
    return None


def _parse_root_and_parts(low: str) -> dict[str, Any] | None:
    """FIX16-E2E: cube root / square / half / double fell through
    to the model ('cube root of 27', '12 squared', 'half of
    fifty'), so a no-model/voice user got no answer to plain
    everyday maths — same class as FIX15 square root. Strict
    whole-message shapes; look-alikes still fall through."""
    # P51B99-B: "cube root 27" (no of; sqrt twin answered),
    # "ghanmool 27" / "27 ka ghanmool" / "27 ka cube root"
    # (vargmool twins answered) and dictated "∛27" fell
    # through. Kitna tail adds no value.
    match = re.fullmatch(
        r"(?:calculate|compute|what is|what's)?\s*(?:the\s+)?"
        r"(?:cube root|ghanmool|ghanmul)(?: of)?\s+(.+?)"
        r"(?:\s+kitna(?:\s+(?:hai|hoga))?)?", low) or re.fullmatch(
        r"∛\s*(.+?)(?:\s+kitna(?:\s+(?:hai|hoga))?)?", low) \
        or re.fullmatch(
            r"(.+?)\s+ka\s+(?:cube root|ghanmool|ghanmul)", low)
    if match:
        value = _number_value(match.group(1))
        if value is not None:
            return {"command": "cube_root", "value": value}
        return None
    # FIX25-E2E: "cube of 3" and the bare forms "12 squared" /
    # "3 cubed" fell through (only "what is 12 squared" worked).
    # P51B99-B: prefix "varg 12" / "ghan 3" (ka twins answered)
    # and dictated/typed "12²" / "3³" fell through.
    match = re.fullmatch(
        r"(?:calculate|compute|what is|what's)?\s*(?:the\s+)?"
        r"(square|cube) of\s+(.+)", low) or re.fullmatch(
        r"(varg|ghan)\s+(.+?)"
        r"(?:\s+kitna(?:\s+(?:hai|hoga))?)?", low) or re.fullmatch(
        r"(.+?)(²|³)(?:\s+kitna(?:\s+(?:hai|hoga))?)?", low)
    if match:
        _kind99 = match.group(1)
        _rest99 = match.group(2)
        if _kind99 and _rest99 in ("²", "³"):
            _kind99, _rest99 = _rest99, _kind99
        value = _number_value(_rest99)
        if value is not None:
            expr = (f"({value})*({value})"
                    if _kind99 in ("square", "varg", "²")
                    else f"({value})*({value})*({value})")
            return {"command": "calculate", "expression": expr}
        return None
    match = re.fullmatch(
        r"(?:(?:calculate|compute|what is|what's)\s+)?(.+)\s+"
        r"(squared|cubed)", low)
    if match:
        value = _number_value(match.group(1))
        if value is not None:
            expr = (f"({value})*({value})"
                    if match.group(2) == "squared"
                    else f"({value})*({value})*({value})")
            return {"command": "calculate", "expression": expr}
        return None
    # P51B80-B (b79 remaining): "1 lakh ka pauna/sava",
    # "aadha/pauna/sava of 100", "100 ka teen chauthai",
    # "three quarters of 1 lakh" fell through while "100 ka
    # aadha" / "half of 100" / "three quarters of 100"
    # answered. Kitna tail and rupee tail add no value.
    frac_whole = re.fullmatch(
        r"(?:(?:calculate|compute|what is|what's)\s+)?"
        r"(?:kitna\s+(?:hai\s+)?)?(.+?)"
        r"(?:\s+kitn[ae](?:\s+(?:hota\s+hai|hai|hoga))?)?"
        r"(?:\s+(?:hai|hoga))?",
        low)
    if frac_whole:
        _body = re.sub(
            r"\s+(?:rupees?|rupaye|rupaya|rupaiya|रुपये|रुपए)$", "",
            frac_whole.group(1).strip())
        _pair = None
        _m = re.fullmatch(r"(.+?)\s+(?:ka|का)\s+(.+)", _body)
        if _m:
            _pair = (_m.group(1), _m.group(2))
        else:
            _m = re.fullmatch(r"(.+?)\s+of\s+(.+)", _body)
            if _m:
                _pair = (_m.group(2), _m.group(1))
        if _pair is None:
            _tokens = _body.split()
            if _tokens[-1:] in (["ka"], ["का"]):
                for _split in (3, 2, 1):
                    if _split < len(_tokens) - 1 and \
                            _fraction_phrase_value(
                                " ".join(_tokens[:_split])) \
                            is not None:
                        _pair = (" ".join(_tokens[_split:-1]),
                                 " ".join(_tokens[:_split]))
                        break
        if _pair:
            _frac = _fraction_phrase_value(_pair[1])
            _base = (_number_value(_pair[0])
                     if _frac is not None else None)
            if _frac is not None and _base is not None:
                _op = {0.5: "/2", 0.25: "/4"}.get(
                    _frac, f"*{_fmt_num(_frac)}")
                return {"command": "calculate",
                        "expression": f"({_base}){_op}"}
    match = re.fullmatch(
        r"(?:calculate|compute|what is|what's)?\s*"
        # FIX23-E2E: bare "double twenty one" (no "of") is the
        # same spoken sum; it fell through to the model.
        r"(half|double|triple|quarter)(?: of)?\s+(.+)", low)
    if match:
        value = _number_value(match.group(2))
        if value is not None:
            op = {"half": "/2", "double": "*2",
                  "triple": "*3", "quarter": "/4"}[match.group(1)]
            return {"command": "calculate",
                    "expression": f"({value}){op}"}
        return None
    return None


def _parse_logarithm(low: str) -> dict[str, Any] | None:
    """P51B99-B (P51B98-B remainder): "log 100" / "ln 10" routed
    onward. The exact calculator has no log, but the runner
    already evaluates square/cube root with math directly —
    log/ln/antilog use that same safe path, never eval. Base
    is stated in the answer: bare log is base 10 (school/
    calculator reading), ln is natural. Strict whole-message
    shapes; "log file kholo" / "log in karo" still route
    onward because the operand must be a number (or e)."""
    def _operand(part: str) -> str | None:
        part = part.strip()
        if part == "e":
            return "e"
        return _number_value(part)

    match = re.fullmatch(
        r"(?:calculate|compute|what is|what's)?\s*(?:the\s+)?"
        r"log(?:arithm)?\s+base\s+(.+?)\s+of\s+(.+?)"
        r"(?:\s+kitna(?:\s+(?:hai|hoga))?)?", low)
    if match:
        base, value = _operand(match.group(1)), _operand(
            match.group(2))
        if base is not None and value is not None:
            return {"command": "logarithm", "value": value,
                    "base": base}
        return None
    match = re.fullmatch(
        r"(?:calculate|compute|what is|what's)?\s*(?:the\s+)?"
        r"(ln|natural log(?:arithm)?|log10|log|logarithm|antilog)"
        r"(?:\s+of)?\s+(.+?)"
        r"(?:\s+kitna(?:\s+(?:hai|hoga))?)?", low) or re.fullmatch(
        r"(.+?)\s+ka\s+(ln|log)"
        r"(?:\s+kitna(?:\s+(?:hai|hoga))?)?", low)
    if not match:
        return None
    if match.re.pattern.startswith("(.+?)"):
        value, kind = _operand(match.group(1)), match.group(2)
    else:
        kind, value = match.group(1), _operand(match.group(2))
    if value is None:
        return None
    if kind == "antilog":
        return {"command": "antilog", "value": value}
    base = "e" if kind.startswith(("ln", "natural")) else "10"
    return {"command": "logarithm", "value": value, "base": base}


def _parse_fresh_twins(  # noqa: PLR0911, PLR0912, PLR0915
        low: str) -> dict[str, Any] | None:
    """P51B99-B fresh sweep: Hinglish profit/change/unit-price
    and parity/roman/factors/median/yog twins fell through
    while their English/labelled twins answered (bought-sold
    profit, even-or-odd, in-roman, factors-of, median-of,
    yog-nikalo). Strict whole-message shapes, operands must
    be numbers; look-alike prose routes onward."""
    # Profit/loss: "500 me kharida 600 me becha munafa kitna",
    # word amounts too; cost/selling-price order twin.
    match = re.fullmatch(
        r"(.+?)\s+me(?:in)?\s+kharida\s+(.+?)\s+me(?:in)?\s+becha"
        r"\s+(munafa|ghata|nuksan|profit|loss)"
        r"(?:\s+(?:percent|percentage))?"
        r"(?:\s+kitna(?:\s+(?:hua|hoga|hai))?)?", low) \
        or re.fullmatch(
            r"kharida\s+(.+?)\s+becha\s+(.+?)"
            r"\s+(munafa|ghata|nuksan|profit|loss)"
            r"(?:\s+(?:percent|percentage))?"
            r"(?:\s+kitna(?:\s+(?:hua|hoga|hai))?)?", low)
    if match:
        cost = _number_value(match.group(1))
        selling = _number_value(match.group(2))
        if cost is not None and selling is not None \
                and 0 < float(cost) <= 10**9 \
                and 0 <= float(selling) <= 10**9:
            return {"command": "profit_calc",
                    "kind": ("loss" if match.group(3) in
                             ("ghata", "nuksan", "loss")
                             else "profit"),
                    "cost": float(cost),
                    "selling": float(selling)}
        return None
    match = re.fullmatch(
        r"(?:cost price\s+(.+?)\s+selling price\s+(.+?)"
        r"|selling price\s+(.+?)\s+cost price\s+(.+?))"
        r"\s+(profit|loss)(?:\s+(?:percent|percentage))?"
        r"(?:\s+kitna)?", low)
    if match:
        _first = _number_value(match.group(1) or match.group(3))
        _second = _number_value(match.group(2) or match.group(4))
        if _first is not None and _second is not None:
            cost, selling = ((_first, _second) if match.group(1)
                             else (_second, _first))
            if 0 < float(cost) <= 10**9 \
                    and 0 <= float(selling) <= 10**9:
                return {"command": "profit_calc",
                        "kind": match.group(5),
                        "cost": float(cost),
                        "selling": float(selling)}
        return None
    # Change back: "1000 diye 650 ka saaman baki kitna",
    # "500 ka note diya 320 kharcha baki kitna", reversed twin.
    match = re.fullmatch(
        r"(.+?)\s+(?:diye|diya)\s+(.+?)"
        r"\s+ka\s+(?:saaman|saman|kharcha)"
        r"\s+baki\s+kitna(?:\s+(?:milega|hoga|hai))?", low) \
        or re.fullmatch(
            r"(.+?)\s+ka\s+note\s+diya\s+(.+?)"
            r"\s+(?:kharcha|saaman|saman)"
            r"\s+baki\s+kitna(?:\s+(?:milega|hoga|hai))?", low)
    if match:
        paid, spent = (_number_value(match.group(1)),
                       _number_value(match.group(2)))
        if paid is not None and spent is not None:
            return {"command": "calculate",
                    "expression": f"({paid})-({spent})"}
        return None
    match = re.fullmatch(
        r"(.+?)\s+ka\s+(?:saaman|saman|kharcha)\s+(.+?)"
        r"\s+(?:diye|diya)\s+baki\s+kitna"
        r"(?:\s+(?:milega|hoga|hai))?", low)
    if match:
        spent, paid = (_number_value(match.group(1)),
                       _number_value(match.group(2)))
        if paid is not None and spent is not None:
            return {"command": "calculate",
                    "expression": f"({paid})-({spent})"}
        return None
    # Unit price: "2 kilo aalu 80 rupaye 1 kilo kitna",
    # "12 ande 72 rupaye ek anda kitna",
    # "80 rupees for 2 kg per kg".
    match = re.fullmatch(
        r"(.+?)\s+kilo\s+[a-z]+\s+(.+?)"
        r"\s+(?:rupaye|rupees)\s+(?:1|ek)\s+kilo\s+kitna"
        r"(?:\s+(?:hoga|hai|padega))?", low) \
        or re.fullmatch(
            r"(.+?)\s+[a-z]+\s+(.+?)\s+(?:rupaye|rupees)"
            r"\s+ek\s+[a-z]+\s+kitna"
            r"(?:\s+(?:hoga|hai|padega))?", low)
    if match:
        count, price = (_number_value(match.group(1)),
                        _number_value(match.group(2)))
        if count is not None and price is not None \
                and float(count) > 0:
            return {"command": "calculate",
                    "expression": f"({price})/({count})"}
        return None
    match = re.fullmatch(
        r"(.+?)\s+(?:rupees|rupaye)\s+for\s+(.+?)"
        r"\s+(?:kg|kilo)\s+per\s+(?:kg|kilo)", low)
    if match:
        price, count = (_number_value(match.group(1)),
                        _number_value(match.group(2)))
        if count is not None and price is not None \
                and float(count) > 0:
            return {"command": "calculate",
                    "expression": f"({price})/({count})"}
        return None
    # Speed/distance Hinglish twins of sdt_calc.
    match = re.fullmatch(
        r"(.+?)\s+km\s+per\s+hour\s+se\s+(.+?)"
        r"\s+ghante\s+me(?:in)?\s+kitna\s+distance", low) \
        or re.fullmatch(
            r"(.+?)\s+km\s+(.+?)\s+ghante\s+me(?:in)?"
            r"\s+speed\s+kitni", low)
    if match:
        first, second = (_number_value(match.group(1)),
                         _number_value(match.group(2)))
        if first is not None and second is not None \
                and float(first) > 0 and float(second) > 0:
            return {"command": "sdt_calc",
                    "kind": ("distance" if "per hour" in low
                             else "speed"),
                    "a": float(first), "b": float(second)}
        return None
    # Parity choice: "47 sam hai ya visham" / "47 even hai ya
    # odd" — a choice ask, so even_odd (not yes/no parity).
    match = re.fullmatch(
        r"(.+?)\s+(?:sam|visham|even|odd)\s+hai\s+ya"
        r"\s+(?:sam|visham|even|odd)", low)
    if match:
        value = _number_value(match.group(1))
        if value is not None and float(value).is_integer() \
                and abs(int(float(value))) <= 10_000_000:
            return {"command": "even_odd",
                    "value": int(float(value))}
        return None
    # Roman/factors Hinglish order twins.
    match = re.fullmatch(
        r"(.+?)\s+roman\s+me(?:in)?"
        r"(?:\s+(?:kya\s+hoga|kitna\s+hoga|likho))?", low) \
        or re.fullmatch(r"roman\s+me(?:in)?\s+(.+)", low)
    if match:
        value = _number_value(match.group(1))
        if value is not None and float(value).is_integer() \
                and 1 <= int(float(value)) <= 3999:
            return {"command": "roman",
                    "value": int(float(value))}
        return None
    match = re.fullmatch(
        r"(.+?)\s+ke\s+factors(?:\s+(?:kya\s+hain|batao))?", low) \
        or re.fullmatch(r"factors\s+(.+)", low)
    if match:
        value = _number_value(match.group(1))
        if value is not None and float(value).is_integer() \
                and 1 <= int(float(value)) <= 10**9:
            return {"command": "factors",
                    "value": int(float(value))}
        return None
    # Space-list median/yog twins of the b98 average form.
    _list99 = (r"(-?\d+(?:\.\d+)?"
               r"(?:[ ,]+(?:aur\s+|and\s+)?-?\d+(?:\.\d+)?)+)")
    match = re.fullmatch(
        _list99 + r"\s+ka\s+(median|yog|total)"
        r"(?:\s+kitna(?:\s+(?:hoga|hai))?)?", low) \
        or re.fullmatch(
            r"(median|yog|total)\s+" + _list99
            + r"(?:\s+kitna(?:\s+(?:hoga|hai))?)?", low)
    if match:
        if match.group(2) in ("median", "yog", "total"):
            kind, raw_list = match.group(2), match.group(1)
        else:
            kind, raw_list = match.group(1), match.group(2)
        values = [float(v) for v in re.findall(
            r"-?\d+(?:\.\d+)?", raw_list)]
        if not 2 <= len(values) <= 50:
            return None
        if kind == "median":
            return {"command": "stats_list", "kind": "median",
                    "values": values}
        expr = "+".join(f"({_fmt_num(v)})" for v in values)
        return {"command": "calculate", "expression": expr}
    return None


def _parse_b100_twins(low: str) -> dict[str, Any] | None:  # noqa: PLR0911, PLR0912, PLR0915
    """P51B100-B: P51B99-B remainders (ratio/area/age/words/
    chain-add) + fresh sweep twins. Strict whole-message
    shapes; operands must be numbers; prose routes onward.
    Day-part reminders live with the reminder grammar below
    (English day-part hours already existed: 9/15/18/20)."""

    def _num(part: str) -> float | None:
        value = _number_value(part.strip())
        if value is None or abs(float(value)) > 10**9:
            return None
        return float(value)

    # Ratio: "500 aur 300 ka ratio kitna", "500:300 ratio
    # simplify karo", "4 aur 6 ka anupaat saral karo".
    match = re.fullmatch(
        r"(.+?)\s+(?:aur|and)\s+(.+?)\s+ka\s+"
        r"(?:ratio|anupaat|anupat)"
        r"(?:\s+(?:kitna(?:\s+(?:hoga|hai))?|saral\s+karo|"
        r"simplify(?:\s+karo)?))?", low) or re.fullmatch(
        r"(\d{1,9})\s*:\s*(\d{1,9})"
        r"(?:\s+(?:ka\s+)?(?:ratio|anupaat|anupat))?"
        r"(?:\s+(?:simplify|saral)(?:\s+karo)?)?"
        r"(?:\s+kitna)?", low)
    if match:
        first, second = _num(match.group(1)), _num(match.group(2))
        if first is not None and second is not None \
                and first > 0 and second > 0 \
                and float(first).is_integer() \
                and float(second).is_integer():
            return {"command": "ratio_calc",
                    "a": int(first), "b": int(second)}
        return None
    # Area/geometry Hinglish + label-first twins of geometry.
    _area = r"(?:area|kshetrafal|kshetrphal)"
    _perim = r"(?:perimeter|parimaap|parimap)"
    geo2 = (
        (re.fullmatch(r"(.+?)\s+(?:by|x|×)\s+(.+?)"
                      r"(?:\s+(?:kamre|kamra|room|rectangle|"
                      r"aayat|plot|khet))?\s+ka\s+("
                      + _area + r"|" + _perim + r")"
                      r"(?:\s+kitna(?:\s+(?:hoga|hai))?)?", low),
         None),
        (re.fullmatch(r"(?:rectangle\s+)?(?:length|lambai)\s+"
                      r"(.+?)\s+(?:breadth|width|chaudai)\s+(.+?)"
                      r"\s+(?:ka\s+)?(" + _area + r"|" + _perim
                      + r")(?:\s+kitna)?", low), None),
        (re.fullmatch(r"(?:triangle|tribhuj)\s+"
                      r"(?:base|aadhar|adhar)\s+(.+?)\s+"
                      r"(?:height|unchai|oonchai)\s+(.+?)"
                      r"(?:\s+ka)?\s+" + _area
                      + r"(?:\s+kitna)?", low), "area_triangle"),
    )
    for match, fixed in geo2:
        if match:
            first, second = (_num(match.group(1)),
                             _num(match.group(2)))
            if first is None or second is None \
                    or not 0 < first <= 10**6 \
                    or not 0 < second <= 10**6:
                return None
            kind = fixed or (
                "perimeter_rectangle"
                if match.group(3) in ("perimeter", "parimaap",
                                      "parimap")
                else "area_rectangle")
            return {"command": "geometry", "kind": kind,
                    "a": first, "b": second}
    geo1 = (
        (re.fullmatch(r"(?:circle|vritt|vrit)(?:\s+ki)?\s+"
                      r"(?:radius|trijya)\s+(.+?)\s+(?:ka\s+)?"
                      r"(?:area|kshetrafal|circumference|"
                      r"paridhi)(?:\s+kitna(?:\s+(?:hoga|hai))?)?",
                      low), None),
        (re.fullmatch(r"(?:circle|vritt|vrit)\s+"
                      r"(?:circumference|paridhi|area|"
                      r"kshetrafal)\s+(?:radius|trijya)\s+(.+)",
                      low), None),
        (re.fullmatch(r"(?:circumference|paridhi)\s+"
                      r"(?:of\s+)?(?:circle\s+)?(?:radius|"
                      r"trijya)\s+(.+)", low), "circumference"),
        (re.fullmatch(r"(?:square|varg)\s+(?:side|bhuja)\s+"
                      r"(.+?)(?:\s+ka)?\s+(area|kshetrafal|"
                      r"perimeter|parimaap|parimap)"
                      r"(?:\s+kitna)?", low), None),
        (re.fullmatch(r"(?:varg|square)\s+ki\s+bhuja\s+(.+?)"
                      r"(?:\s+ka)?\s+(area|kshetrafal|"
                      r"perimeter|parimaap|parimap)"
                      r"(?:\s+kitna)?", low), None),
        (re.fullmatch(r"(?:ghan|cube)\s+ka\s+"
                      r"(?:aayatan|ayatan|volume)\s+"
                      r"(?:bhuja|side)\s+(.+)", low),
         "volume_cube"),
    )
    for match, fixed in geo1:
        if match:
            value = _num(match.group(1))
            if value is None or not 0 < value <= 10**6:
                return None
            if fixed:
                kind = fixed
            elif match.lastindex and match.lastindex >= 2 \
                    and match.group(2):
                kind = ("perimeter_square" if match.group(2)
                        in ("perimeter", "parimaap", "parimap")
                        else "area_square")
            else:
                kind = ("circumference" if any(
                    word in low for word in
                    ("circumference", "paridhi"))
                    else "area_circle")
            return {"command": "geometry", "kind": kind,
                    "a": value, "b": None}
    # Age: "meri umar 20 hai 5 saal baad kitni hogi" and twins.
    match = re.fullmatch(
        r"(?:meri\s+)?umar\s+(.+?)(?:\s+saal)?\s+hai\s+(.+?)"
        r"\s+saal\s+(baad|pehle|pahle)\s+"
        r"(?:umar\s+)?kitni\s+(?:hogi|thi|hoga|tha)", low) \
        or re.fullmatch(
            r"(.+?)\s+saal\s+ka\s+(?:hun|hoon|hu)\s+(.+?)"
            r"\s+saal\s+(baad|pehle|pahle)\s+"
            r"(?:umar\s+)?kitni\s+(?:hogi|thi|hoga|tha)", low) \
        or re.fullmatch(
            r"(?:my\s+)?age\s+is\s+(.+?)\s+"
            r"(?:after|in)\s+(.+?)\s+years?\s+"
            r"(?:how\s+old(?:\s+will\s+i\s+be)?|age\s+kitni)",
            low)
    if match:
        age, span = _num(match.group(1)), _num(match.group(2))
        past = match.lastindex >= 3 and match.group(3) \
            in ("pehle", "pahle")
        if age is not None and span is not None \
                and 0 <= age <= 150 and 0 <= span <= 150:
            return {"command": "age_calc", "age": age,
                    "span": span, "past": bool(past)}
        return None
    # Number words Hinglish: "500 ko shabdon me likho",
    # "shabdon me 1000", "paanch sau ko shabdon me"; reverse
    # "do sau number me likho".
    match = re.fullmatch(
        r"(.+?)(?:\s+ko)?\s+(?:shabdon|shabdo|words?)\s+"
        r"me(?:in)?(?:\s+(?:likho|batao|kya\s+hoga|"
        r"kitna\s+hoga))?", low) or re.fullmatch(
        r"(?:shabdon|shabdo|words?)\s+me(?:in)?\s+(.+)", low)
    if match:
        value = _num(match.group(1))
        if value is not None and float(value).is_integer() \
                and 0 <= value <= 999_999_999:
            return {"command": "number_words",
                    "value": int(value)}
        return None
    match = re.fullmatch(
        r"(.+?)(?:\s+ko)?\s+(?:number|ankon|anko|digits?)\s+"
        r"me(?:in)?(?:\s+(?:likho|batao))?", low)
    if match:
        value = _num(match.group(1))
        if value is not None and float(value).is_integer() \
                and 0 <= value <= 999_999_999:
            return {"command": "words_number",
                    "value": int(value)}
        return None
    # Chain add: "10 aur 20 aur 30 jodo" (word operands too),
    # "10, 20, 30 jodo", "10 20 30 jodo", fraction chain.
    match = re.fullmatch(
        r"(.+?)\s+(?:jodo|jod\s+do|jodna\s+hai)", low)
    if match:
        body = match.group(1).strip()
        parts = re.split(r"\s+(?:aur|and)\s+", body)
        if len(parts) == 1:
            parts = [p for p in re.split(r"[,\s]+", body) if p]
        values = []
        for part in parts:
            frac = re.fullmatch(r"(\d{1,9})/(\d{1,9})", part)
            if frac and int(frac.group(2)) != 0:
                values.append(f"({frac.group(1)}/"
                              f"{frac.group(2)})")
                continue
            value = _num(part)
            if value is None:
                values = []
                break
            values.append(f"({_fmt_num(value)})")
        if 2 <= len(values) <= 50:
            return {"command": "calculate",
                    "expression": "+".join(values)}
        return None
    match = re.fullmatch(
        r"(.+?)\s+me(?:in)?\s+se\s+(.+?)\s+"
        r"(?:ghatao|ghata\s+do|kam\s+karo)", low)
    if match:
        base = _num(match.group(1))
        parts = re.split(r"\s+(?:aur|and)\s+", match.group(2))
        values = [_num(part) for part in parts]
        if base is not None and 1 <= len(values) <= 50 \
                and all(v is not None for v in values):
            expr = f"({_fmt_num(base)})" + "".join(
                f"-({_fmt_num(v)})" for v in values)
            return {"command": "calculate", "expression": expr}
        return None
    # Fresh sweep: table/chhoot/gst-order/duration/date/prime/
    # power/zero/sdt/byaj/reverse-profit twins.
    match = re.fullmatch(
        r"(.+?)\s+ka\s+(?:table|pahada|paahada)"
        r"(?:\s+(?:sunao|batao|likho))?", low)
    if match:
        value = _num(match.group(1))
        if value is not None and float(value).is_integer() \
                and 1 <= value <= 1000:
            return {"command": "times_table",
                    "value": int(value)}
        return None
    match = re.fullmatch(
        r"(.+?)\s+(?:rupaye|rupees)?\s*me(?:in)?\s+(.+?)"
        r"\s*(?:%|percent|pratishat)\s+"
        r"(?:chhoot|chhut|discount)"
        r"(?:\s+kitna\s+(?:dena|padega|hoga))?", low) \
        or re.fullmatch(
            r"(.+?)\s+par\s+(.+?)\s*(?:%|percent|pratishat)"
            r"\s+(?:chhoot|chhut|discount)"
            r"(?:\s+kitna(?:\s+(?:dena|padega|hoga))?)?", low)
    if match:
        amount, pct = _num(match.group(1)), _num(match.group(2))
        if amount is not None and pct is not None \
                and amount > 0 and 0 <= pct <= 100:
            return {"command": "calculate",
                    "expression": f"({_fmt_num(amount)})-"
                    f"(({_fmt_num(pct)}/100)*"
                    f"({_fmt_num(amount)}))"}
        return None
    match = re.fullmatch(
        r"gst\s+(.+?)\s*(?:%|percent)\s+on\s+(.+?)"
        r"(?:\s+(?:total|kitna))?", low)
    if match:
        rate, amount = _num(match.group(1)), _num(match.group(2))
        if rate is not None and amount is not None \
                and 0 <= rate <= 100 and amount > 0:
            return {"command": "gst_calc", "rate": rate,
                    "amount": amount}
        return None
    match = re.fullmatch(
        r"(.+?)\s+(?:ghanta|ghante|hour|hours)\s+(.+?)"
        r"\s+(?:minute|minutes|min)\s+kitne\s+"
        r"(?:second|seconds|sec)", low)
    if match:
        hours = _num(match.group(1))
        minutes = _num(match.group(2))
        if hours is not None and minutes is not None \
                and 0 <= hours <= 10000 and 0 <= minutes < 60:
            return {"command": "calculate",
                    "expression": f"({_fmt_num(hours)}*3600)+"
                    f"({_fmt_num(minutes)}*60)"}
        return None
    match = re.fullmatch(
        r"(?:aaj\s+se\s+)?(.+?)\s+din\s+(baad|pehle|pahle)"
        r"(?:\s+ki)?\s+(?:date|tareekh|taarikh)"
        r"(?:\s+kya\s+(?:hogi|thi|hai))?", low) or re.fullmatch(
        r"kal\s+ki\s+date\s+kya\s+hai", low)
    if match:
        if match.lastindex is None or match.lastindex < 2:
            return {"command": "date", "offset_days": 1}
        count = _num(match.group(1))
        if count is not None and float(count).is_integer() \
                and 1 <= count <= 3660:
            days = int(count) * (-1 if match.group(2)
                                 in ("pehle", "pahle") else 1)
            return {"command": "relative_date", "days": days}
        return None
    match = re.fullmatch(
        r"prime\s+(?:number\s+)?hai\s+kya\s+(.+)", low) \
        or re.fullmatch(
            r"(.+?)\s+prime(?:\s+number)?\s+hai\s+ya\s+nahi",
            low)
    if match:
        value = _num(match.group(1))
        if value is not None and float(value).is_integer() \
                and 0 <= value <= 10**9:
            return {"command": "prime_check",
                    "value": int(value)}
        return None
    match = re.fullmatch(
        r"(.+?)\s+tak\s+prime\s+numbers?", low)
    if match:
        value = _num(match.group(1))
        if value is not None and float(value).is_integer() \
                and 2 <= value <= 1000:
            return {"command": "prime_list", "value": int(value)}
        return None
    match = re.fullmatch(
        r"(\d+(?:\.\d+)?)\s*\^\s*(\d{1,3})"
        r"(?:\s+kitna(?:\s+(?:hoga|hai))?)?", low)
    if match and float(match.group(1)) <= 10**6:
        return {"command": "calculate",
                "expression": f"({match.group(1)})**"
                              f"({match.group(2)})"}
    match = re.fullmatch(
        r"(.+?)\s+me(?:in)?\s+kitne\s+(?:zero|shunya)", low)
    if match:
        value = _num(match.group(1))
        if value is not None and value >= 10 \
                and float(value).is_integer() \
                and re.fullmatch(r"10+", str(int(value))):
            return {"command": "zeros_calc",
                    "value": int(value)}
        return None
    match = re.fullmatch(
        r"speed\s+(.+?)\s+time\s+(.+?)\s+distance"
        r"(?:\s+kitna)?", low) or re.fullmatch(
        r"distance\s+(.+?)\s+speed\s+(.+?)\s+time"
        r"(?:\s+kitna)?", low) or re.fullmatch(
        r"distance\s+(.+?)\s+time\s+(.+?)\s+speed"
        r"(?:\s+kitni)?", low)
    if match:
        first, second = _num(match.group(1)), _num(match.group(2))
        if first is not None and second is not None \
                and first > 0 and second > 0:
            kind = ("distance" if low.startswith("speed")
                    else "time" if " speed" in low
                    and low.index(" speed")
                    < low.rindex("time") else "speed")
            return {"command": "sdt_calc", "kind": kind,
                    "a": first, "b": second}
        return None
    match = re.fullmatch(
        r"(?:byaj|byaaj|interest)\s+(.+?)\s+"
        r"(?:dar|rate)\s+(.+?)\s+(?:samay|time)\s+(.+?)"
        r"(?:\s+(?:saal|years?))?", low)
    if match:
        principal = _num(match.group(1))
        rate, years = _num(match.group(2)), _num(match.group(3))
        if principal is not None and rate is not None \
                and years is not None and principal > 0 \
                and 0 <= rate <= 100 and 0 < years <= 100:
            return {"command": "interest_calc", "kind": "simple",
                    "principal": principal, "rate": rate,
                    "years": years}
        return None
    match = re.fullmatch(
        r"(.+?)\s+me(?:in)?\s+becha\s+(.+?)\s+me(?:in)?\s+"
        r"kharida\s+(munafa|ghata|nuksan|profit|loss)"
        r"(?:\s+(?:percent|percentage))?"
        r"(?:\s+kitna(?:\s+(?:hua|hoga|hai))?)?", low)
    if match:
        selling, cost = _num(match.group(1)), _num(match.group(2))
        if cost is not None and selling is not None \
                and cost > 0 and selling >= 0:
            return {"command": "profit_calc",
                    "kind": ("loss" if match.group(3) in
                             ("ghata", "nuksan", "loss")
                             else "profit"),
                    "cost": cost, "selling": selling}
        return None
    return None


def _parse_b101_twins(low: str) -> dict[str, Any] | None:  # noqa: PLR0911, PLR0912, PLR0915
    """P51B101-B: P51B100-B remainders (birth-year age,
    word-fraction chain; bare day-part reminders live with
    the reminder grammar) + fresh sweep twins. Year-only
    age answers as an honest two-year range in the runner,
    never one invented exact age. Strict whole-message
    shapes; prose routes onward."""

    def _num(part: str) -> float | None:
        value = _number_value(part.strip())
        if value is None or abs(float(value)) > 10**9:
            return None
        return float(value)

    def _calc(expr: str) -> dict[str, Any]:
        return {"command": "calculate", "expression": expr}

    # Birth year -> age (range), and age -> birth year.
    match = re.fullmatch(
        r"(?:mera\s+)?(?:janm|janam|birth)\s+"
        r"(?:saal|sal|varsh|year)\s+(\d{4})"
        r"(?:\s+(?:umar|age)\s+kitni(?:\s+(?:hai|hogi))?)?"
        r"|(?:mera\s+)?janm\s+(\d{4})\s+me(?:in)?\s+hua"
        r"(?:\s+(?:ab\s+)?umar\s+kitni(?:\s+hai)?)?"
        r"|(\d{4})\s+me(?:in)?\s+paida\s+hu[ai]"
        r"(?:\s+(?:ab\s+)?umar(?:\s+kitni(?:\s+hai)?)?)?"
        r"|born\s+in\s+(\d{4})\s+how\s+old(?:\s+am\s+i)?", low)
    if match:
        year = int(next(g for g in match.groups() if g))
        if 1900 <= year <= 2100:
            return {"command": "age_year", "year": year}
        return None
    match = re.fullmatch(
        r"(?:meri\s+)?umar\s+(\d{1,3})\s+(?:saal\s+)?hai\s+"
        r"(?:janm|janam)\s+(?:saal|varsh)\s+kitna(?:\s+hoga)?"
        r"|age\s+(\d{1,3})\s+born\s+year\s+kitna"
        r"|i\s+am\s+(\d{1,3})\s+years?\s+old\s+born\s+in\s+"
        r"which\s+year", low)
    if match:
        age = int(next(g for g in match.groups() if g))
        if 0 <= age <= 150:
            return {"command": "born_year", "age": age}
        return None
    # Word-fraction chain: "aadha aur chauthai jodo",
    # "teen chauthai aur aadha aur paav jodo",
    # "aadha me se chauthai ghatao", "aadha guna chauthai",
    # "half plus quarter".
    _frac = (r"(?:teen\s+chauthai|ek\s+chauthai|three\s+"
             r"quarters?|one\s+half|one\s+quarter|aadhaa?|"
             r"chauthai|paav|pav|dedh|dhai|sava|pauna|half|"
             r"quarter)")
    match = re.fullmatch(
        r"(" + _frac + r"(?:\s+(?:aur|and)\s+" + _frac
        + r"){1,3})\s+(?:jodo|jod\s+do|add\s+karo)", low)
    if match:
        parts = re.split(r"\s+(?:aur|and)\s+", match.group(1))
        values = [_fraction_phrase_value(part) for part in parts]
        if all(value is not None for value in values):
            return _calc("+".join(f"({value:g})"
                                  for value in values))
        return None
    match = re.fullmatch(
        r"(" + _frac + r")\s+me(?:in)?\s+se\s+(" + _frac
        + r")\s+(?:ghatao|ghata\s+do|kam\s+karo)", low) \
        or re.fullmatch(
            r"(" + _frac + r")\s+(guna|times|plus|minus)\s+("
            + _frac + r")(?:\s+kitna)?", low)
    if match:
        first = _fraction_phrase_value(match.group(1))
        if "guna" in low or "times" in low or "plus" in low \
                or "minus" in low:
            op = {"guna": "*", "times": "*", "plus": "+",
                  "minus": "-"}[match.group(2)]
            second = _fraction_phrase_value(match.group(3))
        else:
            op = "-"
            second = _fraction_phrase_value(match.group(2))
        if first is not None and second is not None:
            return _calc(f"({first:g}){op}({second:g})")
        return None
    # Unit price: "5 kilo aata 250 rupaye 1 kilo kitne ka",
    # "dozen kele 60 rupaye ek kela kitne ka".
    match = re.fullmatch(
        r"(.+?)\s+kilo\s+[a-z]+\s+(.+?)\s+"
        r"(?:rupaye|rupees)\s+(?:1|ek)\s+kilo\s+kitne\s+ka",
        low)
    if match:
        qty, price = _num(match.group(1)), _num(match.group(2))
        if qty and price is not None and qty > 0 and price >= 0:
            return _calc(f"({price:g})/({qty:g})")
        return None
    match = re.fullmatch(
        r"(?:1\s+|ek\s+)?dozen\s+[a-z]+\s+(.+?)\s+"
        r"(?:rupaye|rupees)\s+ek\s+[a-z]+\s+kitne\s+ka", low)
    if match:
        price = _num(match.group(1))
        if price is not None and price >= 0:
            return _calc(f"({price:g})/(12)")
        return None
    # Named day, no year: this year's date, stated in reply.
    match = re.fullmatch(
        r"(\d{1,2})\s+([a-z]+)\s+ko\s+kaun\s+sa\s+din"
        r"(?:\s+(?:hai|hoga|padega))?", low)
    if match:
        _months = {"january": 1, "february": 2, "march": 3,
                   "april": 4, "may": 5, "june": 6, "july": 7,
                   "august": 8, "september": 9, "october": 10,
                   "november": 11, "december": 12, "jan": 1,
                   "feb": 2, "mar": 3, "apr": 4, "jun": 6,
                   "jul": 7, "aug": 8, "sep": 9, "sept": 9,
                   "oct": 10, "nov": 11, "dec": 12}
        month = _months.get(match.group(2))
        day = int(match.group(1))
        if month and 1 <= day <= 31:
            return {"command": "weekday", "month": month,
                    "day": day}
        return None
    # BMI with feet/inch height.
    match = re.fullmatch(
        r"(?:mera\s+)?bmi(?:\s+kitna)?\s+height\s+(\d{1,2})"
        r"\s*(?:feet|foot|ft)\s+(\d{1,2})\s*(?:inch|in)\s+"
        r"weight\s+(.+?)(?:\s*kg)?", low)
    if match:
        weight = _num(match.group(3))
        height_m = (int(match.group(1)) * 12
                    + int(match.group(2))) * 0.0254
        if weight and 0 < weight <= 1000 \
                and 0.5 <= height_m <= 2.5:
            return {"command": "bmi", "weight_kg": weight,
                    "height_m": round(height_m, 4)}
        return None
    # Speed twins: "train 60 km per hour 120 km kitna time",
    # "car 40 kmph 2 ghante kitni door".
    match = re.fullmatch(
        r"(?:train|car|bus|bike|gaadi)?\s*(.+?)\s+km\s+per\s+"
        r"hour\s+(.+?)\s+km\s+kitna\s+time(?:\s+lagega)?", low)
    if match:
        speed, dist = _num(match.group(1)), _num(match.group(2))
        if speed and dist and speed > 0 and dist > 0:
            return {"command": "sdt_calc", "kind": "time",
                    "a": dist, "b": speed}
        return None
    match = re.fullmatch(
        r"(?:train|car|bus|bike|gaadi)?\s*(.+?)\s*kmph\s+"
        r"(?:se\s+)?(.+?)\s+ghante(?:\s+me(?:in)?)?\s+"
        r"(?:kitni\s+door|kitna\s+distance)", low)
    if match:
        speed, hours = _num(match.group(1)), _num(match.group(2))
        if speed and hours and speed > 0 and hours > 0:
            return {"command": "sdt_calc", "kind": "distance",
                    "a": speed, "b": hours}
        return None
    # EMI label order: "loan 100000 emi 12 percent 5 saal".
    match = re.fullmatch(
        r"loan\s+(.+?)\s+emi\s+(.+?)\s*(?:%|percent)\s+(.+?)"
        r"\s+(saal|years?|mahine|months?)", low)
    if match:
        principal = _num(match.group(1))
        rate, span = _num(match.group(2)), _num(match.group(3))
        months = span * (1 if match.group(4).startswith(
            ("mahine", "month")) else 12) if span else 0
        if principal and rate is not None and principal > 0 \
                and 0 <= rate <= 100 and 1 <= months <= 600 \
                and float(months).is_integer():
            return {"command": "emi_calc",
                    "principal": principal, "rate": rate,
                    "months": int(months)}
        return None
    # Marks percent: "450/500 percentage kitna",
    # "80 me se 60 marks percent".
    match = re.fullmatch(
        r"(.+?)\s*/\s*(.+?)\s+(?:percentage|percent)"
        r"(?:\s+kitna)?", low)
    if match:
        got, total = _num(match.group(1)), _num(match.group(2))
        if got is not None and total and 0 <= got <= total:
            return {"command": "marks_percent", "got": got,
                    "total": total}
        return None
    match = re.fullmatch(
        r"(.+?)\s+me(?:in)?\s+se\s+(.+?)\s+marks\s+"
        r"(?:percentage|percent)(?:\s+kitna)?", low)
    if match:
        total, got = _num(match.group(1)), _num(match.group(2))
        if got is not None and total and 0 <= got <= total:
            return {"command": "marks_percent", "got": got,
                    "total": total}
        return None
    # Factorial bang, first-N primes, parity range, gunaank.
    match = re.fullmatch(r"(\d{1,2})!(?:\s+kitna)?", low)
    if match and int(match.group(1)) <= 20:
        count = int(match.group(1))
        return _calc("*".join(f"({n})"
                              for n in range(1, count + 1))
                     or "(1)")
    match = re.fullmatch(
        r"(?:pehle|first)\s+(.+?)\s+prime\s+numbers?", low)
    if match:
        count = _num(match.group(1))
        if count and float(count).is_integer() \
                and 1 <= count <= 100:
            return {"command": "prime_first",
                    "count": int(count)}
        return None
    match = re.fullmatch(
        r"(even|odd|sam|visham)\s+numbers?\s+(.+?)\s+se\s+"
        r"(.+?)\s+tak", low)
    if match:
        lo_v, hi_v = _num(match.group(2)), _num(match.group(3))
        if lo_v is not None and hi_v is not None \
                and float(lo_v).is_integer() \
                and float(hi_v).is_integer() \
                and 0 <= lo_v <= hi_v <= lo_v + 1000:
            return {"command": "parity_between",
                    "kind": ("even" if match.group(1)
                             in ("even", "sam") else "odd"),
                    "lo": int(lo_v), "hi": int(hi_v)}
        return None
    match = re.fullmatch(
        r"(.+?)\s+ke\s+gunaank\s+(.+?)\s+tak", low)
    if match:
        step, limit = _num(match.group(1)), _num(match.group(2))
        if step and limit and float(step).is_integer() \
                and float(limit).is_integer() and step > 0 \
                and limit // step <= 100:
            return {"command": "multiples", "step": int(step),
                    "limit": int(limit)}
        return None
    # Range sum: "1 se 100 tak jodo", "100 tak ke number ka yog".
    match = re.fullmatch(
        r"(.+?)\s+se\s+(.+?)\s+tak\s+(?:jodo|ka\s+yog|yog)",
        low) or re.fullmatch(
            r"(.+?)\s+tak\s+ke\s+numbers?\s+ka\s+yog", low)
    if match:
        if match.lastindex == 2:
            first, last = _num(match.group(1)), _num(match.group(2))
        else:
            first, last = 1.0, _num(match.group(1))
        if first is not None and last is not None \
                and float(first).is_integer() \
                and float(last).is_integer() \
                and 0 <= first <= last <= 10**7:
            return _calc(
                f"(({last:g}-{first:g}+1)*({first:g}+{last:g}))/2")
        return None
    # Smallest twin: "chota number 5 9 2".
    match = re.fullmatch(
        r"(?:sabse\s+)?(?:chota|chhota|chhoti)\s+number\s+"
        r"([\d][\d\s,.]*)", low)
    if match:
        values = [float(v) for v in
                  re.split(r"[\s,]+", match.group(1).strip()) if v]
        if 2 <= len(values) <= 20:
            return {"command": "extreme", "kind": "smallest",
                    "values": values}
        return None
    # Temperature word order: "temperature 100 fahrenheit
    # celsius me", "37 celsius fahrenheit me".
    match = re.fullmatch(
        r"(?:temperature\s+)?(.+?)\s*(?:degree\s+)?"
        r"(fahrenheit|celsius)\s+(?:ko\s+)?(celsius|fahrenheit)"
        r"\s+me(?:in)?(?:\s+kitna)?", low)
    if match and match.group(2) != match.group(3):
        value = _num(match.group(1))
        if value is not None:
            return {"command": "convert", "explicit": True,
                    "text": f"{value:g} {match.group(2)} to "
                            f"{match.group(3)}"}
        return None
    # Day/time Hinglish twins.
    if low in ("aaj ka din kaun sa hai", "aaj ka din kya hai"):
        return {"command": "date", "offset_days": 0}
    if low in ("abhi time kitna hai", "abhi kitne baje hain",
               "abhi kitne baje hai"):
        return {"command": "time"}
    if re.fullmatch(r"parso\s+date\s+kya\s+(?:hogi|hai)", low):
        return {"command": "date", "offset_days": 2}
    # "7 into 8 kitna" (Indian-English times).
    match = re.fullmatch(r"(.+?)\s+into\s+(.+?)(?:\s+kitna)?",
                         low)
    if match:
        first, second = _num(match.group(1)), _num(match.group(2))
        if first is not None and second is not None:
            return _calc(f"({first:g})*({second:g})")
        return None
    # Percent-first change: "10 percent badha do 500 ko".
    match = re.fullmatch(
        r"(.+?)\s*(?:%|percent)\s+(badha|kam|ghata)\s+do\s+"
        r"(.+?)(?:\s+ko)?", low)
    if match:
        pct, amount = _num(match.group(1)), _num(match.group(3))
        if pct is not None and amount is not None \
                and 0 <= pct <= 1000:
            sign = "+" if match.group(2) == "badha" else "-"
            return _calc(f"({amount:g}){sign}"
                         f"(({pct:g}/100)*({amount:g}))")
        return None
    # Discount/tip label-first.
    match = re.fullmatch(
        r"discount\s+(.+?)\s*(?:%|percent)\s+(.+?)\s+par\s+"
        r"kitna\s+dena(?:\s+hoga)?", low) or re.fullmatch(
            r"mrp\s+(.+?)\s+discount\s+(.+?)\s*(?:%|percent)"
            r"(?:\s+price\s+kitna)?", low)
    if match:
        if low.startswith("mrp"):
            amount, pct = _num(match.group(1)), _num(match.group(2))
        else:
            pct, amount = _num(match.group(1)), _num(match.group(2))
        if pct is not None and amount is not None \
                and 0 <= pct <= 100 and amount >= 0:
            return _calc(f"({amount:g})-"
                         f"(({pct:g}/100)*({amount:g}))")
        return None
    match = re.fullmatch(
        r"tip\s+(.+?)\s*(?:%|percent)\s+bill\s+(.+)", low) \
        or re.fullmatch(
            r"bill\s+(.+?)\s+tip\s+(?:kitna\s+)?(.+?)"
            r"\s*(?:%|percent)(?:\s+kitna)?", low)
    if match:
        if low.startswith("tip"):
            pct, amount = _num(match.group(1)), _num(match.group(2))
        else:
            amount, pct = _num(match.group(1)), _num(match.group(2))
        if pct is not None and amount is not None \
                and 0 <= pct <= 100 and amount >= 0:
            return _calc(f"(({pct:g}/100)*({amount:g}))")
        return None
    # Split among friends: "900 rupaye 3 doston me baanto".
    match = re.fullmatch(
        r"(.+?)\s+(?:rupaye|rupees)\s+(.+?)\s+"
        r"(?:doston|dost|logo|logon|aadmi)\s+me(?:in)?\s+"
        r"baanto(?:\s+per\s+person)?", low)
    if match:
        amount, people = _num(match.group(1)), _num(match.group(2))
        if amount is not None and people \
                and float(people).is_integer() \
                and 1 <= people <= 1000 and amount >= 0:
            return {"command": "divided_among",
                    "amount": amount, "people": int(people)}
        return None
    # Currency with hai tail: "1 dollar kitne rupaye hai".
    match = re.fullmatch(
        r"(.+?)\s+(dollar|dollars|euro|euros|pound|pounds)\s+"
        r"kitne\s+rupaye(?:\s+(?:hai|hain|honge))?", low)
    if match:
        amount = _num(match.group(1))
        if amount is not None and amount > 0:
            return {"command": "currency_live_rate",
                    "amount": f"{amount:g}",
                    "from": match.group(2), "to": "rupees"}
        return None
    return None


def _parse_b104_twins(low: str) -> dict[str, Any] | None:  # noqa: PLR0911, PLR0912, PLR0915
    """P51B104-B: P51B101-B remainders (bare fraction,
    compound fraction duration) + fresh sweep twins
    (everyday money, study, date/time, units, text).
    Strict whole-message shapes; prose routes onward.
    Ambiguous forms (bare baje span, roz salary, plot
    gaj, har-roz recurring) stay unanswered here."""

    def _num(part: str) -> float | None:
        value = _number_value(part.strip())
        if value is None or abs(float(value)) > 10**9:
            return None
        return float(value)

    def _calc(expr: str) -> dict[str, Any]:
        return {"command": "calculate", "expression": expr}

    _months = {"january": 1, "february": 2, "march": 3,
               "april": 4, "may": 5, "june": 6, "july": 7,
               "august": 8, "september": 9, "october": 10,
               "november": 11, "december": 12, "jan": 1,
               "feb": 2, "mar": 3, "apr": 4, "jun": 6,
               "jul": 7, "aug": 8, "sep": 9, "sept": 9,
               "oct": 10, "nov": 11, "dec": 12}
    # Bare fraction remainder: "aadha kitna hota hai".
    match = re.fullmatch(
        r"(aadhaa?|chauthai|paav|dedh|dhai|sava|pauna|half|"
        r"quarter)\s+kitna(?:\s+hota\s+hai)?", low)
    if match:
        value = _fraction_phrase_value(match.group(1))
        if value is not None:
            return _calc(f"({value:g})")
        return None
    # Compound duration remainder: "ek ghanta aadha ghanta
    # jodo minute me", "film 2 ghante 30 minute kitne minute".
    _span = (r"(ek|aadhaa?|dedh|sava|pauna|chauthai|"
             r"\d+(?:\.\d+)?)")
    match = re.fullmatch(
        _span + r"\s+ghant[ae]\s+" + _span
        + r"\s+ghant[ae]\s+jodo\s+minute\s+me(?:in)?", low)
    if match:
        first = _fraction_phrase_value(match.group(1))
        if first is None:
            first = _num(match.group(1))
        second = _fraction_phrase_value(match.group(2))
        if second is None:
            second = _num(match.group(2))
        if first is not None and second is not None:
            return _calc(f"({first:g}*60)+({second:g}*60)")
        return None
    match = re.fullmatch(
        r"(?:film\s+)?(.+?)\s+ghant[ae]\s+(.+?)\s+minute\s+"
        r"kitne\s+minute(?:\s+ki)?", low)
    if match:
        hours, mins = _num(match.group(1)), _num(match.group(2))
        if hours is not None and mins is not None \
                and 0 <= hours <= 1000 and 0 <= mins <= 10000:
            return _calc(f"({hours:g}*60)+({mins:g})")
        return None
    # Everyday money: change with rupaye tail, grocery
    # list total, notes count, rent split, proportion,
    # ratio share, petrol litres, mileage petrol,
    # electricity bill, monthly salary to yearly,
    # compound interest (chakravriddhi).
    match = re.fullmatch(
        r"(.+?)\s+(?:diye|diya)\s+(.+?)\s+ka\s+"
        r"(?:saaman|saman|kharcha)\s+baki\s+kitne"
        r"(?:\s+rupaye)?", low)
    if match:
        paid, cost = _num(match.group(1)), _num(match.group(2))
        if paid is not None and cost is not None \
                and paid >= cost >= 0:
            return _calc(f"({paid:g})-({cost:g})")
        return None
    match = re.fullmatch(
        r"((?:[a-z]+\s+\d+(?:\.\d+)?\s+){1,5}[a-z]+\s+"
        r"\d+(?:\.\d+)?)\s+total\s+kitna", low)
    if match:
        amounts = re.findall(r"[a-z]+\s+(\d+(?:\.\d+)?)",
                             match.group(1))
        if 2 <= len(amounts) <= 6:
            return _calc("+".join(f"({a})" for a in amounts))
        return None
    match = re.fullmatch(
        r"(.+?)\s+rupaye\s+me(?:in)?\s+(.+?)\s+ke\s+kitne\s+"
        r"note", low)
    if match:
        total, note = _num(match.group(1)), _num(match.group(2))
        if total is not None and note and total >= 0 and note > 0:
            return _calc(f"({total:g})/({note:g})")
        return None
    match = re.fullmatch(
        r"kiraya\s+(.+?)\s+(.+?)\s+(?:log|dost|aadmi)\s+"
        r"barabar\s+kitna\s+dena", low)
    if match:
        amount = _num(match.group(1))
        people = _num(match.group(2))
        if amount is not None and people \
                and float(people).is_integer() \
                and 1 <= people <= 1000 and amount >= 0:
            return {"command": "divided_among",
                    "amount": amount, "people": int(people)}
        return None
    match = re.fullmatch(
        r"(.+?)\s+kilo\s+(.+?)\s+rupaye\s+(.+?)\s+kilo\s+"
        r"kitne\s+rupaye", low)
    if match:
        qty, price = _num(match.group(1)), _num(match.group(2))
        want = _num(match.group(3))
        if qty and price is not None and want is not None \
                and qty > 0 and price >= 0 and want >= 0:
            return _calc(f"(({price:g})/({qty:g}))*({want:g})")
        return None
    match = re.fullmatch(
        r"(.+?)(?:\s+rupaye)?\s+ko\s+(\d{1,6})\s*:\s*(\d{1,6})"
        r"\s+ratio\s+me(?:in)?\s+baanto", low)
    if match:
        amount = _num(match.group(1))
        first, second = int(match.group(2)), int(match.group(3))
        if amount is not None and amount >= 0 \
                and first > 0 and second > 0:
            return {"command": "ratio_share", "amount": amount,
                    "a": first, "b": second}
        return None
    match = re.fullmatch(
        r"(?:petrol|diesel)\s+(.+?)\s+rupaye\s+(?:per\s+)?"
        r"litre\s+(.+?)\s+rupaye\s+me(?:in)?\s+kitna\s+litre",
        low)
    if match:
        rate, money = _num(match.group(1)), _num(match.group(2))
        if rate and money is not None and rate > 0 and money >= 0:
            return _calc(f"({money:g})/({rate:g})")
        return None
    match = re.fullmatch(
        r"(?:car|bike|gaadi)?\s*(.+?)\s+km\s+per\s+litre\s+"
        r"(.+?)\s+km\s+kitna\s+petrol(?:\s+lagega)?", low)
    if match:
        mileage = _num(match.group(1))
        dist = _num(match.group(2))
        if mileage and dist is not None \
                and mileage > 0 and dist >= 0:
            return _calc(f"({dist:g})/({mileage:g})")
        return None
    match = re.fullmatch(
        r"(.+?)\s+unit\s+bijli\s+(.+?)\s+rupaye\s+per\s+unit\s+"
        r"bill\s+kitna", low)
    if match:
        units, rate = _num(match.group(1)), _num(match.group(2))
        if units is not None and rate is not None \
                and 0 <= units <= 10**7 and 0 <= rate <= 10**5:
            return {"command": "electricity_calc",
                    "units": units, "rate": rate}
        return None
    match = re.fullmatch(
        r"(?:mahina|monthly)\s+salary\s+(.+?)\s+saal\s+ki\s+"
        r"kitni", low)
    if match:
        amount = _num(match.group(1))
        if amount is not None and 0 < amount <= 10**9:
            return {"command": "salary_calc", "amount": amount,
                    "to_monthly": False}
        return None
    match = re.fullmatch(
        r"chakravriddhi\s+byaj\s+(.+?)\s+dar\s+(.+?)\s+samay\s+"
        r"(.+?)(?:\s+saal)?", low)
    if match:
        principal = _num(match.group(1))
        rate, years = _num(match.group(2)), _num(match.group(3))
        if principal is not None and rate is not None \
                and years is not None and principal > 0 \
                and 0 <= rate <= 100 and 0 < years <= 100:
            return {"command": "interest_calc",
                    "kind": "compound", "principal": principal,
                    "rate": rate, "years": years}
        return None
    # Study twins: attendance days, CGPA, marks needed,
    # ghanmul/vyutkram tails, round, saral, gunankhand,
    # fibonacci, next/between primes, divisible, shesh,
    # linear equation, sequence, alphabet, polygon,
    # circle paridhi bare, karn, Indian scale steps.
    match = re.fullmatch(
        r"(?:college|school)?\s*(.+?)\s+din\s+me(?:in)?\s+"
        r"(.+?)\s+din\s+gaya\s+attendance\s+"
        r"(?:percent|percentage)\s+kitna", low)
    if match:
        total = _num(match.group(1))
        present = _num(match.group(2))
        if total and present is not None \
                and 0 <= present <= total <= 10**6:
            return {"command": "attendance_pct",
                    "present": present, "total": total}
        return None
    match = re.fullmatch(
        r"cgpa\s+(.+?)\s+(?:percentage|percent)\s+kitna"
        r"(?:\s+hota\s+hai)?", low)
    if match:
        value = _num(match.group(1))
        if value is not None and 0 <= value <= 10:
            return {"command": "cgpa_calc", "value": value,
                    "to_percent": True}
        return None
    match = re.fullmatch(
        r"(.+?)\s+me(?:in)?\s+(.+?)\s*(?:%|percent)\s+ke\s+"
        r"liye\s+kitne\s+marks\s+chahiye", low)
    if match:
        total, pct = _num(match.group(1)), _num(match.group(2))
        if total is not None and pct is not None \
                and total > 0 and 0 <= pct <= 100:
            return _calc(f"(({pct:g}/100))*({total:g})")
        return None
    match = re.fullmatch(
        r"(.+?)\s+ka\s+(?:ghanmool|ghanmul|cube\s+root)\s+"
        r"kitna", low)
    if match:
        value = _number_value(match.group(1).strip())
        if value is not None:
            return {"command": "cube_root", "value": value}
        return None
    match = re.fullmatch(r"(.+?)\s+ka\s+vyutkram\s+kitna", low)
    if match:
        value = _num(match.group(1))
        if value:
            return {"command": "reciprocal", "value": value}
        return None
    match = re.fullmatch(
        r"(-?\d+(?:\.\d+)?)\s+ko\s+(\d{1,2})\s+decimal\s+tak\s+"
        r"round\s+karo", low)
    if match and int(match.group(2)) <= 10:
        return {"command": "round_number",
                "value": float(match.group(1)),
                "places": int(match.group(2))}
    match = re.fullmatch(
        r"(-?\d{1,9})\s*/\s*(-?\d{1,9})\s+saral\s+karo", low)
    if match and int(match.group(2)) != 0:
        return {"command": "simplify", "kind": "fraction",
                "a": int(match.group(1)),
                "b": int(match.group(2))}
    match = re.fullmatch(
        r"(.+?)\s+ke\s+gunankhand(?:\s+batao)?", low)
    if match:
        value = _num(match.group(1))
        if value and float(value).is_integer() \
                and 1 <= value <= 10**9:
            return {"command": "factors", "value": int(value)}
        return None
    match = re.fullmatch(
        r"fibonacci\s+ke\s+pehle\s+(.+?)\s+numbers?", low)
    if match:
        count = _num(match.group(1))
        if count and float(count).is_integer() \
                and 1 <= count <= 50:
            return {"command": "fibonacci", "count": int(count)}
        return None
    match = re.fullmatch(
        r"(.+?)\s+ke\s+baad\s+agla\s+prime\s+number"
        r"(?:\s+kaun\s+sa)?", low)
    if match:
        value = _num(match.group(1))
        if value is not None and float(value).is_integer() \
                and 0 <= value <= 10**9:
            return {"command": "next_prime", "value": int(value)}
        return None
    match = re.fullmatch(
        r"(.+?)\s+aur\s+(.+?)\s+ke\s+beech\s+prime\s+numbers?"
        r"(?:\s+batao)?", low)
    if match:
        lo_v, hi_v = _num(match.group(1)), _num(match.group(2))
        if lo_v is not None and hi_v is not None \
                and float(lo_v).is_integer() \
                and float(hi_v).is_integer() \
                and 0 <= lo_v < hi_v <= 10000:
            return {"command": "prime_between",
                    "lo": int(lo_v), "hi": int(hi_v)}
        return None
    match = re.fullmatch(
        r"(.+?)\s+(.+?)\s+se\s+kat-?ta\s+hai\s+kya", low)
    if match:
        value, divisor = _num(match.group(1)), _num(match.group(2))
        if value is not None and divisor \
                and float(value).is_integer() \
                and float(divisor).is_integer() and divisor > 0:
            return {"command": "divisible_check",
                    "value": int(value), "divisor": int(divisor)}
        return None
    match = re.fullmatch(
        r"(.+?)\s+ko\s+(.+?)\s+se\s+bhaag\s+do\s+shesh\s+kitna",
        low)
    if match:
        value, divisor = _num(match.group(1)), _num(match.group(2))
        if value is not None and divisor:
            return _calc(f"({value:g})%({divisor:g})")
        return None
    match = re.fullmatch(
        r"(\d+(?:\.\d+)?)?x\s*([+-])\s*(\d+(?:\.\d+)?)\s*=\s*"
        r"(-?\d+(?:\.\d+)?)(?:\s+x\s+kitna)?", low)
    if match:
        coeff = float(match.group(1) or 1)
        const = float(match.group(3))
        if match.group(2) == "-":
            const = -const
        rhs = float(match.group(4))
        if coeff:
            return _calc(f"(({rhs:g})-({const:g}))/({coeff:g})")
        return None
    match = re.fullmatch(
        r"(-?\d+(?:\.\d+)?(?:[ ,]+-?\d+(?:\.\d+)?){2,9})\s+"
        r"agla\s+number\s+kya", low)
    if match:
        values = [float(v) for v in
                  re.split(r"[ ,]+", match.group(1).strip()) if v]
        diffs = [b - a for a, b in zip(values, values[1:], strict=False)]
        if all(abs(d - diffs[0]) < 1e-9 for d in diffs):
            return _calc(f"({values[-1]:g})+({diffs[0]:g})")
        if values[0] and all(
                abs(b / a - values[1] / values[0]) < 1e-9
                for a, b in zip(values, values[1:], strict=False) if a):
            ratio = values[1] / values[0]
            return _calc(f"({values[-1]:g})*({ratio:g})")
        return None
    match = re.fullmatch(
        r"([a-z])\s+alphabet\s+me(?:in)?\s+kaun\s+sa\s+number"
        r"(?:\s+hai)?", low)
    if match:
        return _calc(f"({ord(match.group(1)) - 96})")
    _poly = {"tribhuj": 3, "chaturbhuj": 4, "panchbhuj": 5,
             "shatbhuj": 6, "saptbhuj": 7, "ashtbhuj": 8,
             "navbhuj": 9, "dashbhuj": 10}
    match = re.fullmatch(
        r"(tribhuj|chaturbhuj|panchbhuj|shatbhuj|saptbhuj|"
        r"ashtbhuj|navbhuj|dashbhuj)\s+ke\s+kitne\s+kone"
        r"(?:\s+hote\s+hai)?", low)
    if match:
        return _calc(f"({_poly[match.group(1)]})")
    if low in ("tribhuj ke kono ka yog kitna",
               "triangle ke kono ka yog kitna"):
        return _calc("((3-2)*180)")
    match = re.fullmatch(
        r"(?:circle|vritt|vrit)\s+(?:radius|trijya)\s+(.+?)\s+"
        r"paridhi\s+kitni", low)
    if match:
        value = _num(match.group(1))
        if value is not None and 0 < value <= 10**6:
            return {"command": "geometry",
                    "kind": "circumference",
                    "a": value, "b": None}
        return None
    match = re.fullmatch(
        r"tribhuj\s+(.+?)\s+(.+?)\s+karn\s+kitna", low)
    if match:
        first, second = _num(match.group(1)), _num(match.group(2))
        if first is not None and second is not None \
                and 0 < first <= 10**6 and 0 < second <= 10**6:
            return {"command": "geometry", "kind": "hypotenuse",
                    "a": first, "b": second}
        return None
    _scale = {"hazar": 10**3, "thousand": 10**3,
              "lakh": 10**5, "million": 10**6,
              "karod": 10**7, "crore": 10**7,
              "arab": 10**9, "billion": 10**9}
    match = re.fullmatch(
        r"(.+?)\s+(hazar|thousand|lakh|million|karod|crore|"
        r"arab|billion)\s+kitne\s+(hazar|thousand|lakh|million|"
        r"karod|crore|arab|billion)", low)
    if match and match.group(2) != match.group(3):
        amount = _num(match.group(1))
        if amount is not None and amount >= 0:
            ratio = _scale[match.group(2)] / _scale[match.group(3)]
            return _calc(f"({amount:g})*({ratio:g})")
        return None
    # Date/time twins: year-end days, month days, leap
    # question order, day-part clock span, named-date
    # span, birthday countdown, saal-mahine.
    if low in ("saal khatam hone me kitne din bache",
               "saal khatam hone mein kitne din bache",
               "is saal kitne din bache"):
        return {"command": "days_left_year", "year": None}
    match = re.fullmatch(
        r"(?:is\s+saal\s+)?([a-z]+)\s+me(?:in)?\s+kitne\s+din"
        r"(?:\s+hote\s+hai)?", low) or re.fullmatch(
            r"is\s+saal\s+([a-z]+)\s+kitne\s+din", low)
    if match and match.group(1) in _months:
        month = [name for name, num in _months.items()
                 if num == _months[match.group(1)]
                 and len(name) > 3][0]
        return {"command": "month_days", "month": month,
                "year": None}
    match = re.fullmatch(
        r"(?:kya\s+)?(\d{4})\s+leap\s+year\s+hai(?:\s+kya)?",
        low)
    if match:
        return {"command": "leap_year",
                "year": int(match.group(1))}
    _part = {"subah": 0, "dopahar": 12, "shaam": 12,
             "sham": 12, "raat": 12}
    match = re.fullmatch(
        r"(subah|dopahar|shaam|sham|raat)\s+(\d{1,2})\s+baje\s+"
        r"se\s+(subah|dopahar|shaam|sham|raat)\s+(\d{1,2})\s+"
        r"baje\s+tak\s+kitne\s+ghante", low)
    if match:
        start = (int(match.group(2)) % 12
                 + _part[match.group(1)]) * 60
        end = (int(match.group(4)) % 12
               + _part[match.group(3)]) * 60
        if int(match.group(2)) <= 12 \
                and int(match.group(4)) <= 12:
            return {"command": "time_diff",
                    "start": start, "end": end}
        return None
    match = re.fullmatch(
        r"(\d{1,2})\s+([a-z]+)\s+se\s+(\d{1,2})\s+([a-z]+)\s+"
        r"kitne\s+din", low)
    if match and match.group(2) in _months \
            and match.group(4) in _months:
        year = datetime.now(UTC).year
        return {"command": "days_between",
                "start": f"{year}-{_months[match.group(2)]:02d}-"
                         f"{int(match.group(1)):02d}",
                "end": f"{year}-{_months[match.group(4)]:02d}-"
                       f"{int(match.group(3)):02d}"}
    match = re.fullmatch(
        r"(?:mera\s+)?birthday\s+(\d{1,2})\s+([a-z]+)\s+"
        r"kitne\s+din\s+bache", low)
    if match and match.group(2) in _months \
            and 1 <= int(match.group(1)) <= 31:
        return {"command": "birthday_countdown",
                "month": _months[match.group(2)],
                "day": int(match.group(1))}
    match = re.fullmatch(
        r"(.+?)\s+saal\s+kitne\s+mahine", low)
    if match:
        value = _num(match.group(1))
        if value is not None and value >= 0:
            # Converter has no month unit; 12 is exact.
            return _calc(f"({value:g})*(12)")
        return None
    # Unit twins through the existing converter, plus
    # plot square feet (gaj stays blocked: feet assumed).
    _unit = {"cm": "cm", "centimetre": "cm",
             "kilo": "kg", "kg": "kg", "gb": "gb",
             "mb": "mb", "fahrenheit": "fahrenheit",
             "celsius": "celsius"}
    _to = {"feet": "feet", "foot": "feet", "pound": "pound",
           "pounds": "pound", "mb": "mb", "gb": "gb",
           "celsius": "celsius", "fahrenheit": "fahrenheit"}
    match = re.fullmatch(
        r"(?:bukhar\s+)?(.+?)\s+(cm|centimetre|kilo|kg|gb|mb|"
        r"fahrenheit|celsius)\s+(?:kitne\s+)?"
        r"(feet|foot|pound|pounds|mb|gb|celsius|fahrenheit)"
        r"(?:\s+me(?:in)?\s+kitna)?", low)
    if match and _unit[match.group(2)] != _to[match.group(3)]:
        value = _num(match.group(1))
        if value is not None:
            return {"command": "convert", "explicit": True,
                    "text": f"{value:g} {_unit[match.group(2)]} "
                            f"to {_to[match.group(3)]}"}
        return None
    match = re.fullmatch(
        r"(?:plot\s+)?(.+?)\s+by\s+(.+?)\s+"
        r"(?:plot\s+)?square\s+feet\s+kitna", low)
    if match:
        first, second = _num(match.group(1)), _num(match.group(2))
        if first is not None and second is not None \
                and 0 < first <= 10**6 and 0 < second <= 10**6:
            return {"command": "geometry",
                    "kind": "area_rectangle",
                    "a": first, "b": second}
        return None
    # Text/action twins: random beech, ulta, spelling,
    # kaise ho, task add, dark mode karo.
    match = re.fullmatch(
        r"(.+?)\s+se\s+(.+?)\s+ke\s+beech\s+koi\s+number\s+bolo",
        low)
    if match:
        lo_v, hi_v = _num(match.group(1)), _num(match.group(2))
        if lo_v is not None and hi_v is not None \
                and float(lo_v).is_integer() \
                and float(hi_v).is_integer() \
                and lo_v <= hi_v and hi_v - lo_v <= 10**9:
            return {"command": "random_number",
                    "lo": int(lo_v), "hi": int(hi_v)}
        return None
    match = re.fullmatch(r"([a-z][a-z'-]{0,60})\s+ulta\s+likho",
                         low)
    if match:
        return {"command": "reverse_text",
                "text": match.group(1)}
    match = re.fullmatch(
        r"([a-z][a-z'-]{0,40})\s+ki\s+spelling\s+batao", low)
    if match:
        return {"command": "spell_word", "word": match.group(1)}
    if low in ("kaise ho", "kaise hain aap", "kya haal hai"):
        return {"command": "greeting", "kind": "status"}
    match = re.fullmatch(r"task\s+add\s+karo\s+(.+)", low)
    if match and match.group(1).strip(" ."):
        return {"command": "task",
                "title": match.group(1).strip()[:200]}
    if low in ("dark mode karo", "dark mode on karo"):
        return {"command": "theme", "value": "dark"}
    if low in ("light mode karo", "light mode on karo"):
        return {"command": "theme", "value": "light"}
    return None


def _parse_b105_twins(low: str) -> dict[str, Any] | None:  # noqa: PLR0911, PLR0912, PLR0915
    """P51B105-B: fresh sweep twins (everyday money, study,
    date/time, units, text/action, timer/alarm/reminder
    orders) + note-money hijack. Strict whole-message
    shapes; prose routes onward. Ambiguous forms (cup/
    chammach/katori/glass sizes, font/screenshot/new-chat
    surfaces) stay unanswered here."""

    def _num(part: str) -> float | None:
        value = _number_value(part.strip())
        if value is None or abs(float(value)) > 10**9:
            return None
        return float(value)

    def _fnum(part: str) -> float | None:
        value = _fraction_phrase_value(part.strip())
        return value if value is not None else _num(part)

    def _calc(expr: str) -> dict[str, Any]:
        return {"command": "calculate", "expression": expr}

    _months = {"january": 1, "february": 2, "march": 3,
               "april": 4, "may": 5, "june": 6, "july": 7,
               "august": 8, "september": 9, "october": 10,
               "november": 11, "december": 12, "jan": 1,
               "feb": 2, "mar": 3, "apr": 4, "jun": 6,
               "jul": 7, "aug": 8, "sep": 9, "sept": 9,
               "oct": 10, "nov": 11, "dec": 12}
    # Note-money hijack: "note 100 ke 7 note kul kitne
    # rupaye" saved a note instead of answering 700.
    match = re.fullmatch(
        r"(?:note\s+)?(.+?)\s+ke\s+(.+?)\s+note\s+"
        r"(?:kul\s+)?kitne(?:\s+rupaye)?"
        r"|(.+?)\s+note\s+(.+?)\s+ke\s+(?:kul\s+)?kitne"
        r"(?:\s+rupaye)?", low)
    if match:
        first = _num(match.group(1) or match.group(4))
        second = _num(match.group(2) or match.group(3))
        if first is not None and second is not None \
                and first >= 0 and second >= 0:
            return _calc(f"({first:g})*({second:g})")
        return None
    # Everyday money: fraction kilo price (typed aadha and
    # dictated ½ normalise to the same low), dozen unit
    # price, percent-off final, down payment, unit price,
    # ticket total, daily fare, simple-interest order,
    # udhaar baki, per-head, litre-ml price, tank total,
    # EMI total paid, discount bacha, coin.
    match = re.fullmatch(
        r"(.+?)\s+(?:kilo|kg)\s+(?:[a-z]+\s+)?(.+?)\s+rupaye\s+"
        r"(.+?)\s+(?:kilo|kg)\s+kitne(?:\s+rupaye)?"
        r"|(.+?)\s+rupaye\s+(?:kilo|kg)\s+(.+?)\s+(?:kilo|kg)\s+kitne"
        r"(?:\s+rupaye)?"
        r"|(.+?)\s+(?:kilo|kg)\s+[a-z]+\s+(.+?)\s+rupaye\s+(?:kilo|kg)\s+"
        r"kitne(?:\s+rupaye)?", low)
    if match:
        if match.group(1) is not None:
            qty = _fnum(match.group(1))
            price, want = _num(match.group(2)), _fnum(match.group(3))
        elif match.group(4) is not None:
            qty, price = 1.0, _num(match.group(4))
            want = _fnum(match.group(5))
        else:
            qty, price, want = 1.0, _num(match.group(7)), \
                _fnum(match.group(6))
        if qty and price is not None and want is not None \
                and qty > 0 and price >= 0 and want >= 0:
            return _calc(f"(({price:g})/({qty:g}))*({want:g})")
        return None
    match = re.fullmatch(
        r"(.+?)\s+dozen\s+(?:[a-z]+\s+)?(.+?)"
        r"(?:\s+rupaye)?\s+ek\s+[a-z]+\s+kitne?\s+ka"
        r"|dozen\s+(?:[a-z]+\s+)?(.+?)(?:\s+rupaye)?\s+ek\s+"
        r"[a-z]+\s+kitna"
        r"|(.+?)\s+rupaye\s+dozen\s+ek\s+kitna", low)
    if match:
        if match.group(1) is not None:
            dozens, price = _fnum(match.group(1)), _num(match.group(2))
        elif match.group(3) is not None:
            dozens, price = 1.0, _num(match.group(3))
        else:
            dozens, price = 1.0, _num(match.group(4))
        if dozens and price is not None and dozens > 0 \
                and price >= 0:
            return _calc(f"({price:g})/({dozens:g}*12)")
        return None
    match = re.fullmatch(
        r"(?:[a-z]+\s+)?(.+?)\s+par\s+(.+?)\s*"
        r"(?:%|percent)\s+off\s+(?:final\s+price|kitna\s+dena)"
        r"\s+kitna"
        r"|discount\s+ke\s+baad\s+(.+?)\s+ka\s+(.+?)\s*"
        r"(?:%|percent)\s+kam\s+kitna\s+bacha", low)
    if match:
        amount = _num(match.group(1) or match.group(3))
        pct = _num(match.group(2) or match.group(4))
        if amount is not None and pct is not None \
                and amount >= 0 and 0 <= pct <= 100:
            return _calc(
                f"({amount:g})-(({pct:g}/100)*({amount:g}))")
        return None
    match = re.fullmatch(
        r"(?:[a-z]+\s+)?(.+?)\s+ka\s+(.+?)\s*(?:%|percent)\s+"
        r"down\s+payment\s+kitna", low)
    if match:
        amount, pct = _num(match.group(1)), _num(match.group(2))
        if amount is not None and pct is not None \
                and amount >= 0 and 0 <= pct <= 100:
            return _calc(f"({pct:g}/100)*({amount:g})")
        return None
    match = re.fullmatch(
        r"(.+?)\s+rupaye\s+me(?:in)?\s+(.+?)\s+[a-z]+\s+ek\s+"
        r"[a-z]+\s+kitne?\s+ka", low)
    if match:
        amount, count = _num(match.group(1)), _fnum(match.group(2))
        if amount is not None and count and amount >= 0 \
                and count > 0:
            return _calc(f"({amount:g})/({count:g})")
        return None
    match = re.fullmatch(
        r"(?:train\s+|bus\s+|movie\s+)?ticket\s+(.+?)\s+"
        r"(.+?)\s+(?:log|aadmi|dost)\s+ka\s+total\s+kitna"
        r"|bus\s+kiraya\s+(.+?)\s+rupaye\s+roz\s+(.+?)\s+"
        r"din\s+ka\s+kitna", low)
    if match:
        first = _num(match.group(1) or match.group(3))
        second = _fnum(match.group(2) or match.group(4))
        if first is not None and second is not None \
                and first >= 0 and second >= 0:
            return _calc(f"({first:g})*({second:g})")
        return None
    match = re.fullmatch(
        r"(.+?)\s+par\s+(.+?)\s*(?:%|percent)\s+"
        r"(?:(?:(.+?)\s+)?saal\s+ka\s+)?byaj\s+kitna"
        r"(?:\s+simple)?", low)
    if match:
        principal, rate = _num(match.group(1)), _num(match.group(2))
        years = _fnum(match.group(3)) if match.group(3) else 1.0
        if principal is not None and rate is not None \
                and years is not None and principal >= 0 \
                and rate >= 0 and years > 0:
            return {"command": "interest_calc", "kind": "simple",
                    "principal": principal, "rate": rate,
                    "years": years}
        return None
    match = re.fullmatch(
        r"udhaar\s+(.+?)\s+liya\s+(.+?)\s+wapas\s+diye\s+"
        r"baki\s+kitna", low)
    if match:
        taken, repaid = _num(match.group(1)), _num(match.group(2))
        if taken is not None and repaid is not None \
                and taken >= repaid >= 0:
            return _calc(f"({taken:g})-({repaid:g})")
        return None
    match = re.fullmatch(
        r"(dono|teeno|chaaro|chaaron)\s+(?:doston|dost|logon|"
        r"log)\s+ne\s+(.+?)\s+ka\s+(?:khana|bill|kharcha)\s+"
        r"(?:khaya\s+)?per\s+head\s+kitna"
        r"|(.+?)\s+ka\s+(?:khana|bill)\s+(.+?)\s+"
        r"(?:dost|log|aadmi)\s+per\s+head\s+kitna", low)
    if match:
        if match.group(1) is not None:
            people = {"dono": 2, "teeno": 3}.get(
                match.group(1), 4)
            amount = _num(match.group(2))
        else:
            amount, people = _num(match.group(3)), _fnum(match.group(4))
        if amount is not None and people and amount >= 0 \
                and float(people).is_integer() and people > 0:
            return {"command": "divided_among",
                    "amount": amount, "people": int(people)}
        return None
    match = re.fullmatch(
        r"(.+?)\s+litre\s+(?:[a-z]+\s+)?(.+?)\s+rupaye\s+"
        r"(.+?)\s+ml\s+kitne?\s+ka"
        r"|(?:petrol|diesel)\s+tank\s+(.+?)\s+litre\s+(.+?)"
        r"\s+rupaye\s+litre\s+full\s+tank\s+kitna"
        r"|emi\s+(.+?)\s+mahina\s+(.+?)\s+mahine\s+total\s+"
        r"kitna\s+diya", low)
    if match:
        if match.group(1) is not None:
            litres, price = _fnum(match.group(1)), _num(match.group(2))
            ml = _num(match.group(3))
            if litres and price is not None and ml is not None \
                    and litres > 0 and price >= 0 and ml >= 0:
                return _calc(
                    f"(({price:g})/({litres:g}*1000))*({ml:g})")
            return None
        first = _fnum(match.group(4) or match.group(6))
        second = _num(match.group(5) or match.group(7))
        if first is not None and second is not None \
                and first >= 0 and second >= 0:
            return _calc(f"({first:g})*({second:g})")
        return None
    if low in ("sikka uchalo", "sikka uchalo heads ya tails",
               "coin flip karo", "heads tails karo",
               "heads ya tails"):
        return {"command": "coin_flip"}
    # Study: third angle, square perimeter, rectangle area,
    # root+square, ghaat/power, me-se-ghataya, guna-jama
    # chain, marks out-of, average/median/mode order,
    # squares sequence, x equations, hcf/lcm/roman/binary/
    # hex orders, angle kind.
    match = re.fullmatch(
        r"(?:triangle|tribhuj)\s+ke\s+do\s+kon\s+(.+?)\s+"
        r"(?:aur\s+)?(.+?)\s+teesra\s+kon\s+kitna", low)
    if match:
        first, second = _num(match.group(1)), _num(match.group(2))
        if first is not None and second is not None \
                and 0 < first < 180 and 0 < second < 180 \
                and first + second < 180:
            return _calc(f"(180)-({first:g})-({second:g})")
        return None
    match = re.fullmatch(
        r"varg\s+ka\s+parimap\s+(?:bhujha|bhuja|side)\s+(.+?)"
        r"(?:\s+cm)?\s+kitna"
        r"|ayat\s+lambai\s+(.+?)\s+chaudai\s+(.+?)\s+"
        r"kshetrafal\s+kitna"
        r"|area\s+(.+?)\s+feet\s+by\s+(.+?)\s+feet\s+"
        r"square\s+feet\s+kitna", low)
    if match:
        if match.group(1) is not None:
            side = _num(match.group(1))
            if side is not None and side > 0:
                return {"command": "geometry",
                        "kind": "perimeter_square",
                        "a": side, "b": None}
            return None
        first = _num(match.group(2) or match.group(4))
        second = _num(match.group(3) or match.group(5))
        if first is not None and second is not None \
                and first > 0 and second > 0:
            return {"command": "geometry",
                    "kind": "area_rectangle",
                    "a": first, "b": second}
        return None
    match = re.fullmatch(
        r"(.+?)\s+ka\s+vargmul\s+aur\s+(.+?)\s+ka\s+varg\s+"
        r"jodo"
        r"|(.+?)\s+ki\s+ghaat\s+(.+?)\s+kitna(?:\s+hota\s+hai)?"
        r"|(.+?)\s+power\s+(.+?)\s+kitna"
        r"|(.+?)\s+me(?:in)?\s+se\s+(.+?)\s+ghataya\s+kitna\s+"
        r"bacha", low)
    if match:
        if match.group(1) is not None:
            first, second = _num(match.group(1)), _num(match.group(2))
            if first is not None and second is not None \
                    and first >= 0:
                return _calc(f"({first:g})**0.5+({second:g})**2")
            return None
        if match.group(7) is not None:
            first, second = _num(match.group(7)), _num(match.group(8))
            if first is not None and second is not None:
                return _calc(f"({first:g})-({second:g})")
            return None
        base = _num(match.group(3) or match.group(5))
        power = _num(match.group(4) or match.group(6))
        if base is not None and power is not None \
                and abs(power) <= 1000:
            return _calc(f"({base:g})**({power:g})")
        return None
    match = re.fullmatch(
        r"(.+?)\s+guna\s+(.+?)\s+(jama|ghata)\s+(.+?)\s+kitna",
        low)
    if match:
        first, second = _num(match.group(1)), _num(match.group(2))
        third = _num(match.group(4))
        if first is not None and second is not None \
                and third is not None:
            sign = "+" if match.group(3) == "jama" else "-"
            return _calc(
                f"({first:g})*({second:g}){sign}({third:g})")
        return None
    match = re.fullmatch(
        r"marks\s+(.+?)\s+out\s+of\s+(.+?)\s+percent\s+kitna"
        r"|(.+?)\s+me(?:in)?\s+(.+?)\s+marks\s+percent\s+kitna",
        low)
    if match:
        got = _num(match.group(1) or match.group(4))
        total = _num(match.group(2) or match.group(3))
        if got is not None and total and total > 0 \
                and 0 <= got <= total:
            return {"command": "marks_percent",
                    "got": got, "total": total}
        return None
    match = re.fullmatch(
        r"(average|median|mode)\s+"
        r"(-?\d+(?:\.\d+)?(?:[ ,]+-?\d+(?:\.\d+)?)+)\s+ka\s+"
        r"kitna", low)
    if match:
        values = [float(v) for v in re.findall(
            r"-?\d+(?:\.\d+)?", match.group(2))]
        if 2 <= len(values) <= 50:
            if match.group(1) == "average":
                joined = "+".join(f"({v:g})" for v in values)
                return _calc(f"({joined})/{len(values)}")
            return {"command": "stats_list",
                    "kind": match.group(1), "values": values}
        return None
    match = re.fullmatch(
        r"(\d+(?:[ ,]+\d+){2,9})\s+agla\s+number\s+kya", low)
    if match:
        values = [int(v) for v in re.findall(r"\d+", match.group(1))]
        roots = [round(v ** 0.5) for v in values]
        if all(r * r == v for r, v in zip(roots, values)) \
                and all(b == a + 1 for a, b in
                        zip(roots, roots[1:])):
            return _calc(f"({roots[-1] + 1})**2")
        return None
    match = re.fullmatch(
        r"x\s+plus\s+(.+?)\s+barabar\s+(.+?)\s+x\s+kitna"
        r"|(.+?)\s*x\s+barabar\s+(.+?)\s+x\s+ki\s+value\s+kitni"
        r"|(\d+(?:\.\d+)?)x\s*=\s*(-?\d+(?:\.\d+)?)", low)
    if match:
        if match.group(1) is not None:
            add, total = _num(match.group(1)), _num(match.group(2))
            if add is not None and total is not None:
                return _calc(f"({total:g})-({add:g})")
            return None
        coeff = _num(match.group(3) or match.group(5))
        total = _num(match.group(4) or match.group(6))
        if coeff and total is not None and coeff != 0:
            return _calc(f"({total:g})/({coeff:g})")
        return None
    match = re.fullmatch(
        r"(hcf|lcm)\s+(.+?)\s+aur\s+(.+?)\s+ka\s+kitna"
        r"|roman\s+me(?:in)?\s+(.+?)\s+kaise\s+likhte\s+hain"
        r"|(binary|hex)\s+me(?:in)?\s+(.+?)\s+kitna"
        r"(?:\s+hota\s+hai)?"
        r"|(.+?)\s+(binary|hex)\s+me(?:in)?", low)
    if match:
        if match.group(1) is not None:
            first, second = _num(match.group(2)), _num(match.group(3))
            if first is not None and second is not None \
                    and float(first).is_integer() \
                    and float(second).is_integer() \
                    and first > 0 and second > 0:
                return {"command": "gcd_lcm",
                        "kind": "gcd" if match.group(1) == "hcf"
                        else "lcm",
                        "a": int(first), "b": int(second)}
            return None
        if match.group(4) is not None:
            value = _num(match.group(4))
            if value is not None and float(value).is_integer() \
                    and 1 <= value <= 3999:
                return {"command": "roman", "value": int(value)}
            return None
        kind = match.group(5) or match.group(8)
        value = _num(match.group(6) or match.group(7))
        if value is not None and float(value).is_integer() \
                and 0 <= value <= 10**15:
            return {"command": "base_convert", "kind": kind,
                    "value": int(value)}
        return None
    match = re.fullmatch(
        r"(?:angle\s+)?(.+?)\s+degree\s+kaisa\s+kon\s+hota\s+hai",
        low)
    if match:
        value = _num(match.group(1))
        if value is not None and 0 < value <= 360:
            return {"command": "angle_kind", "value": value}
        return None
    # Date/time: aaj tarikh orders, is-saal din, month days
    # bare, umr spellings + full birth date.
    if low in ("aaj mahine ki kaun si tarikh hai",
               "aaj mahine ki tarikh kya hai",
               "aaj tarikh kya hai", "aaj ki tarikh kya hai"):
        return {"command": "date"}
    if low in ("is saal kitne din hain", "is saal kitne din hai",
               "saal me kitne din hote hain"):
        return {"command": "year_days"}
    match = re.fullmatch(
        r"([a-z]+)(?:\s+(?:me(?:in)?|ke))?\s+kitne\s+din"
        r"(?:\s+hote\s+hain)?", low)
    if match and match.group(1) in _months:
        return {"command": "month_days",
                "month": match.group(1), "year": None}
    match = re.fullmatch(
        r"(?:mera\s+)?janm\s+(\d{4})\s+me(?:in)?\s+hua\s+"
        r"(?:ab\s+)?(?:umr|umar|age)\s+kitni(?:\s+hai)?"
        r"|(\d{4})\s+me(?:in)?\s+paida\s+hu[ai]\s+"
        r"(?:ab\s+)?(?:umr|umar)\s+kitni"
        r"|umr\s+(\d{4})\s+me(?:in)?\s+paida\s+hu[ai]\s+"
        r"(?:ab\s+)?kitni\s+(?:umr|umar)", low)
    if match:
        year = int(next(g for g in match.groups() if g))
        if 1900 <= year <= 2100:
            return {"command": "age_year", "year": year}
        return None
    match = re.fullmatch(
        r"(?:janm|janam|birth)\s+(\d{1,2})\s+([a-z]+)\s+"
        r"(\d{4})\s+(?:umr|umar|age)\s+kitni"
        r"|age\s+(\d{1,2})\s+([a-z]+)\s+(\d{4})", low)
    if match:
        day = int(match.group(1) or match.group(4))
        month = _months.get(match.group(2) or match.group(5))
        year = int(match.group(3) or match.group(6))
        if month and 1 <= day <= 31 and 1900 <= year <= 2100:
            return {"command": "age_born",
                    "date": f"{year:04d}-{month:02d}-{day:02d}"}
        return None
    # Units: height feet-inch order, bmi orders, aata roti,
    # speed-distance order, acre square feet (exact).
    match = re.fullmatch(
        r"(?:height\s+)?(.+?)\s+feet\s+(.+?)\s+inch\s+cm\s+me(?:in)?(?:\s+kitna)?"
        r"|bmi\s+weight\s+(.+?)\s+height\s+(.+?)(?:\s+kitna)?"
        r"|bmi\s+height\s+(.+?)\s+cm\s+weight\s+(.+?)"
        r"|aata\s+(.+?)\s+kilo\s+roti\s+(.+?)\s+gram\s+ki\s+"
        r"kitni\s+roti"
        r"|speed\s+(.+?)\s+km\s+per\s+ghanta\s+(.+?)\s+"
        r"ghante\s+me(?:in)?\s+kitni\s+door"
        r"|(.+?)\s+km\s+per\s+hour\s+(.+?)\s+hours?\s+distance"
        r"|(?:ek\s+|1\s+)?acre\s+(?:me(?:in)?\s+)?kitne\s+"
        r"square\s+feet"
        r"|(?:ek\s+|1\s+)?acre\s+square\s+feet\s+me(?:in)?\s+"
        r"kitna", low)
    if match:
        if match.group(1) is not None:
            feet, inch = _num(match.group(1)), _num(match.group(2))
            if feet is not None and inch is not None \
                    and feet >= 0 and 0 <= inch < 12:
                return _calc(f"(({feet:g})*12+({inch:g}))*2.54")
            return None
        if match.group(3) is not None or match.group(5) is not None:
            if match.group(3) is not None:
                weight, height = _num(match.group(3)), _num(match.group(4))
            else:
                height_cm = _num(match.group(5))
                weight = _num(match.group(6))
                height = height_cm / 100 if height_cm else None
            if weight is not None and height \
                    and 0 < weight <= 1000 and 0.3 <= height <= 3:
                return {"command": "bmi", "weight_kg": weight,
                        "height_m": height}
            return None
        if match.group(7) is not None:
            kilos, grams = _fnum(match.group(7)), _num(match.group(8))
            if kilos is not None and grams and kilos > 0 \
                    and grams > 0:
                return _calc(f"({kilos:g}*1000)/({grams:g})")
            return None
        if match.group(9) is not None or match.group(11) is not None:
            speed = _num(match.group(9) or match.group(11))
            hours = _fnum(match.group(10) or match.group(12))
            if speed is not None and hours is not None \
                    and speed >= 0 and hours >= 0:
                return {"command": "sdt_calc", "kind": "distance",
                        "a": speed, "b": hours}
            return None
        return _calc("(43560)")
    # Text/action: thanks/help orders, volume Hinglish
    # (honest os_unavailable, same as English twin).
    if low in ("shukriya sangam", "thanks sangam",
               "thank you sangam", "dhanyavaad sangam"):
        return {"command": "greeting", "kind": "thanks"}
    if low in ("help karo", "madad karo", "kya kar sakte ho",
               "tum kya kar sakte ho", "help chahiye"):
        return {"command": "help"}
    if low in ("awaz band karo", "mute karo",
               "volume kam karo", "volume zyada karo",
               "volume badhao", "volume ghatao",
               "awaz kam karo", "awaz zyada karo"):
        return {"command": "os_unavailable"}
    # Timer/alarm/reminder orders: lagao forms, title-first
    # yaad-dilao, bare reminder Hinglish clock.
    match = re.fullmatch(
        r"timer\s+(.+?)\s+(minute|minutes|min|ghante|ghanta|"
        r"second|seconds)\s+lagao"
        r"|(.+?)\s+(minute|minutes|min|ghante|ghanta|second|"
        r"seconds)\s+ka\s+timer\s+lagao"
        r"|timer\s+lagao\s+(.+?)\s+(minute|minutes|min|"
        r"ghante|ghanta|second|seconds)", low)
    if match:
        amount = _fnum(match.group(1) or match.group(3)
                       or match.group(5))
        unit = match.group(2) or match.group(4) or match.group(6)
        mult = (60 if unit.startswith(("minute", "min"))
                else 3600 if unit.startswith("ghant") else 1)
        if amount is not None and amount > 0:
            seconds = int(round(amount * mult))
            if 1 <= seconds <= 60 * 60 * 24:
                return {"command": "reminder", "title": "Timer",
                        "due": {"kind": "in_seconds",
                                "seconds": seconds},
                        "timer_seconds": seconds}
        return None
    _part_hour = {"subah": "am", "dopahar": "pm",
                  "shaam": "pm", "sham": "pm", "raat": "pm"}
    match = re.fullmatch(
        r"alarm\s+(?:(kal|aaj|parso)\s+)?"
        r"(?:(subah|dopahar|shaam|sham|raat)\s+)?"
        r"(\d{1,2})(?::(\d{2}))?\s+baje\s+lagao"
        r"|(?:(kal|aaj|parso)\s+)?"
        r"(subah|dopahar|shaam|sham|raat)\s+"
        r"(\d{1,2})(?::(\d{2}))?\s+baje\s+alarm\s+lagao"
        r"|reminder\s+(kal|aaj|parso)\s+"
        r"(subah|dopahar|shaam|sham|raat)\s+"
        r"(\d{1,2})(?::(\d{2}))?\s+baje\s+(.+)", low)
    if match:
        groups = match.groups()
        if groups[0] is not None or groups[2] is not None:
            day_word, part = groups[0], groups[1]
            hour, minute, title = int(groups[2]), groups[3], "Alarm"
        elif groups[6] is not None:
            day_word, part = groups[4], groups[5]
            hour, minute, title = int(groups[6]), groups[7], "Alarm"
        else:
            day_word, part = groups[8], groups[9]
            hour, minute = int(groups[10]), groups[11]
            title = groups[12].strip()
        if 1 <= hour <= 12 and (minute is None
                                or int(minute) <= 59) \
                and title.strip(" ."):
            meridiem = _part_hour.get(part or "", "am")
            hour24 = hour % 12 + (12 if meridiem == "pm" else 0)
            if day_word == "parso":
                due = {"kind": "in_days_at", "days": 2,
                       "hour": hour24,
                       "minute": int(minute or 0)}
            elif day_word == "kal":
                due = {"kind": "day_at", "day": "tomorrow",
                       "hour": hour24,
                       "minute": int(minute or 0)}
            elif day_word == "aaj":
                due = {"kind": "day_at", "day": "today",
                       "hour": hour24,
                       "minute": int(minute or 0)}
            else:
                due = {"kind": "next_at", "hour": hour24,
                       "minute": int(minute or 0)}
            return {"command": "reminder",
                    "title": title[:200], "due": due}
        return None
    match = re.fullmatch(
        r"yaad\s+(?:dilao|dilana|dila\s+do)\s+(.+?)\s+"
        r"(kal|aaj|parso)\s+(subah|dopahar|shaam|sham|raat)\s+"
        r"(\d{1,2})(?::(\d{2}))?\s+baje", low)
    if match and match.group(1).strip(" ."):
        hour, minute = int(match.group(4)), match.group(5)
        if 1 <= hour <= 12 and (minute is None
                                or int(minute) <= 59):
            meridiem = _part_hour[match.group(3)]
            hour24 = hour % 12 + (12 if meridiem == "pm" else 0)
            day_word = match.group(2)
            due = ({"kind": "in_days_at", "days": 2,
                    "hour": hour24, "minute": int(minute or 0)}
                   if day_word == "parso" else
                   {"kind": "day_at",
                    "day": "tomorrow" if day_word == "kal"
                    else "today",
                    "hour": hour24, "minute": int(minute or 0)})
            return {"command": "reminder",
                    "title": match.group(1).strip()[:200],
                    "due": due}
        return None
    return None


def _parse_b106_twins(low: str) -> dict[str, Any] | None:  # noqa: PLR0911, PLR0912, PLR0915
    """P51B106-B: fresh sweep twins (everyday money, study,
    date/time, units, text/action, timer/alarm orders).
    Strict whole-message shapes; prose routes onward.
    Ambiguous forms (cup-aata gram density, tablespoon
    ml standard) stay unanswered here."""

    def _num(part: str) -> float | None:
        value = _number_value(part.strip())
        if value is None or abs(float(value)) > 10**9:
            return None
        return float(value)

    def _fnum(part: str) -> float | None:
        value = _fraction_phrase_value(part.strip())
        if value is not None:
            return value
        people = {"ek": 1, "do": 2, "teen": 3, "chaar": 4,
                  "paanch": 5, "chhe": 6, "saat": 7,
                  "aath": 8, "nau": 9, "das": 10,
                  "dono": 2, "teeno": 3, "chaaro": 4,
                  "chaaron": 4}
        if part.strip() in people:
            return float(people[part.strip()])
        return _num(part)

    def _calc(expr: str) -> dict[str, Any]:
        return {"command": "calculate", "expression": expr}

    # Everyday money: bill split orders, change from a note,
    # qty-kilo price (typed + dictated kg/½), monthly/yearly
    # totals, item+item total, salary/bank remainder, unit
    # price orders, petrol litres, gram price, loan interest,
    # discount final/saving, note count, hourly/daily saving.
    match = re.fullmatch(
        r"(?:bijli\s+)?bill\s+(.+?)\s+(.+?)\s+"
        r"(?:logo|logon|doston|aadmi)\s+me(?:in)?\s+barabar\s+baanto"
        r"|(.+?)\s+(?:logo|logon|doston)\s+me(?:in)?\s+(.+?)\s+"
        r"barabar\s+baanto"
        r"|(.+?)\s+(?:dost|logo|log)\s+(.+?)\s+ka\s+bill\s+"
        r"barabar\s+kitna\s+kitna", low)
    if match:
        if match.group(1) is not None:
            amount, people = _num(match.group(1)), _fnum(match.group(2))
        elif match.group(3) is not None:
            people, amount = _fnum(match.group(3)), _num(match.group(4))
        else:
            people, amount = _fnum(match.group(5)), _num(match.group(6))
        if amount is not None and people and amount >= 0 \
                and float(people).is_integer() and people > 0:
            return {"command": "divided_among",
                    "amount": amount, "people": int(people)}
        return None
    match = re.fullmatch(
        r"(?:kirana\s+)?(.+?)\s+diya\s+(.+?)\s+ka\s+note\s+"
        r"baki\s+kitna\s+milega"
        r"|salary\s+(.+?)\s+kharcha\s+(.+?)\s+bachat\s+kitni"
        r"|bank\s+me(?:in)?\s+(.+?)\s+jama\s+(.+?)\s+nikale\s+"
        r"balance\s+kitna", low)
    if match:
        if match.group(1) is not None:
            first, second = _num(match.group(2)), _num(match.group(1))
        elif match.group(3) is not None:
            first, second = _num(match.group(3)), _num(match.group(4))
        else:
            first, second = _num(match.group(5)), _num(match.group(6))
        if first is not None and second is not None \
                and first >= second >= 0:
            return _calc(f"({first:g})-({second:g})")
        return None
    match = re.fullmatch(
        r"(?:[a-z]+\s+)?(.+?)\s+(?:kilo|kg)\s+(?:[a-z]+\s+)?"
        r"(.+?)\s+rupaye\s+(?:kilo|kg)"
        r"(?:\s+(?:kul|total)\s+kitna)?"
        r"|(?:[a-z]+\s+)?(.+?)\s+litre\s+(?:[a-z]+\s+)?(.+?)\s+"
        r"rupaye\s+litre\s+kul\s+kitna", low)
    if match:
        qty = _fnum(match.group(1) or match.group(3))
        price = _num(match.group(2) or match.group(4))
        if qty is not None and price is not None \
                and qty > 0 and price >= 0:
            return _calc(f"({qty:g})*({price:g})")
        return None
    match = re.fullmatch(
        r"(?:mobile\s+recharge|recharge)\s+(.+?)\s+mahina\s+"
        r"saal\s+bhar\s+kitna"
        r"|mahine\s+(.+?)\s+bachat\s+saal\s+me(?:in)?\s+kitna"
        r"|(?:ghar\s+kiraya|school\s+fees|fees|kiraya|emi)\s+"
        r"(.+?)\s+mahina\s+(.+?)\s+mahine\s+(?:ka\s+kitna|"
        r"kul\s+kitni|total\s+kitna\s+dena\s+hoga)"
        r"|mazdoor\s+(.+?)\s+roz\s+(.+?)\s+din\s+ki\s+"
        r"mazdoori\s+kitni"
        r"|roz\s+(.+?)\s+bachat\s+(.+?)\s+din\s+me(?:in)?\s+kitna"
        r"|ek\s+ghante\s+ki\s+fees\s+(.+?)\s+(.+?)\s+ghante\s+kitna"
        r"|auto\s+kiraya\s+(.+?)\s+(.+?)\s+baar\s+gaya\s+kul\s+kitna",
        low)
    if match:
        if match.group(1) is not None or match.group(2) is not None:
            amount = _num(match.group(1) or match.group(2))
            if amount is not None and amount >= 0:
                return _calc(f"({amount:g})*(12)")
            return None
        first = _num(match.group(3) or match.group(5)
                     or match.group(7) or match.group(9)
                     or match.group(11))
        second = _fnum(match.group(4) or match.group(6)
                       or match.group(8) or match.group(10)
                       or match.group(12))
        if first is not None and second is not None \
                and first >= 0 and second >= 0:
            return _calc(f"({first:g})*({second:g})")
        return None
    match = re.fullmatch(
        r"[a-z]+\s+(.+?)\s+[a-z]+\s+(.+?)\s+kul\s+kharcha\s+kitna"
        r"|ek\s+[a-z]+\s+(.+?)\s+rupaye\s+(.+?)\s+[a-z]+\s+"
        r"kitne\s+rupaye"
        r"|[a-z]+\s+(.+?)\s+ki\s+(.+?)\s+[a-z]+\s+total"
        r"|[a-z]+\s+(.+?)\s+rupaye\s+ek\s+(.+?)\s+[a-z]+\s+"
        r"kitne\s+ke"
        r"|kapda\s+(.+?)\s+rupaye\s+meter\s+(.+?)\s+meter\s+kitna",
        low)
    if match:
        groups = [g for g in match.groups() if g is not None]
        first, second = _num(groups[0]), _fnum(groups[1])
        if first is not None and second is not None \
                and first >= 0 and second >= 0:
            if "kul kharcha" in low:
                return _calc(f"({first:g})+({second:g})")
            return _calc(f"({first:g})*({second:g})")
        return None
    match = re.fullmatch(
        r"(?:petrol|diesel)\s+(.+?)\s+ka\s+dalwaya\s+(.+?)\s+"
        r"rupaye\s+litre\s+kitne\s+litre\s+aaya"
        r"|(.+?)\s+rupaye\s+ke\s+(.+?)\s+wale\s+kitne\s+note", low)
    if match:
        amount = _num(match.group(1) or match.group(3))
        rate = _num(match.group(2) or match.group(4))
        if amount is not None and rate and amount >= 0 and rate > 0:
            return _calc(f"({amount:g})/({rate:g})")
        return None
    match = re.fullmatch(
        r"[a-z]+\s+(.+?)\s+(?:kilo|kg)\s+(.+?)\s+gram\s+kitne\s+ki",
        low)
    if match:
        price, grams = _num(match.group(1)), _num(match.group(2))
        if price is not None and grams is not None \
                and price >= 0 and grams >= 0:
            return _calc(f"(({price:g})/(1000))*({grams:g})")
        return None
    match = re.fullmatch(
        r"loan\s+(.+?)\s+par\s+(.+?)\s*(?:%|percent)\s+"
        r"(?:(?:(.+?)\s+)?saal\s+ka\s+)?byaj\s+kitna", low)
    if match:
        principal, rate = _num(match.group(1)), _num(match.group(2))
        years = _fnum(match.group(3)) if match.group(3) else 1.0
        if principal is not None and rate is not None \
                and years is not None and principal >= 0 \
                and rate >= 0 and years > 0:
            return {"command": "interest_calc", "kind": "simple",
                    "principal": principal, "rate": rate,
                    "years": years}
        return None
    match = re.fullmatch(
        r"(.+?)\s+par\s+(.+?)\s*(?:%|percent)\s+discount\s+ke\s+"
        r"baad\s+kitna\s+dena"
        r"|mrp\s+(.+?)\s+par\s+(.+?)\s*(?:%|percent)\s+chhoot\s+"
        r"kitni\s+bachat", low)
    if match:
        amount = _num(match.group(1) or match.group(3))
        pct = _num(match.group(2) or match.group(4))
        if amount is not None and pct is not None \
                and amount >= 0 and 0 <= pct <= 100:
            if match.group(1) is not None:
                return _calc(
                    f"({amount:g})-(({pct:g}/100)*({amount:g}))")
            return _calc(f"({pct:g}/100)*({amount:g})")
        return None
    # Study: cube, ghato, pahada, fraction decimal/percent,
    # angle facts, square/circle orders, range sum, linear
    # equation with coefficient, trig degree, marks order.
    match = re.fullmatch(
        r"(.+?)\s+ka\s+cube\s+kitna"
        r"|(.+?)\s+me(?:in)?\s+se\s+(.+?)\s+ghato", low)
    if match:
        if match.group(1) is not None:
            value = _num(match.group(1))
            if value is not None:
                return _calc(f"({value:g})**3")
            return None
        first, second = _num(match.group(2)), _num(match.group(3))
        if first is not None and second is not None:
            return _calc(f"({first:g})-({second:g})")
        return None
    match = re.fullmatch(
        r"(.+?)\s+ka\s+pahada(?:\s+.+?\s+tak)?\s+sunao", low)
    if match:
        value = _num(match.group(1))
        if value and float(value).is_integer() \
                and 1 <= value <= 1000:
            return {"command": "times_table", "value": int(value)}
        return None
    match = re.fullmatch(
        r"(.+?)\s+kitna\s+hota\s+hai\s+decimal\s+me(?:in)?", low)
    if match:
        value = _fnum(match.group(1))
        if value is not None:
            return _calc(f"({value:g})")
        return None
    match = re.fullmatch(
        r"(-?\d+)\s*/\s*(-?\d+)\s+ko\s+percent\s+me(?:in)?\s+badlo"
        r"|(-?\d+(?:\.\d+)?)\s+ko\s+fraction\s+me(?:in)?\s+badlo",
        low)
    if match:
        if match.group(1) is not None:
            top, bottom = int(match.group(1)), int(match.group(2))
            if bottom != 0:
                return _calc(f"(({top})/({bottom}))*100")
            return None
        from fractions import Fraction  # noqa: PLC0415
        frac = Fraction(match.group(3)).limit_denominator(10000)
        return {"command": "simplify", "kind": "fraction",
                "a": frac.numerator, "b": frac.denominator}
    if low in ("samkon kitne degree ka hota hai",
               "samkon kitne degree hota hai"):
        return {"command": "angle_kind", "value": 90.0}
    if low in ("trikon ke teeno kon ka yog kitna",
               "trikon ke kono ka yog kitna hota hai"):
        return _calc("(180)")
    match = re.fullmatch(
        r"varg\s+ki\s+ek\s+bhuja\s+(.+?)\s+parimap\s+kitna"
        r"|vrit\s+ki\s+trijya\s+(.+?)\s+paridhi\s+kitni"
        r"|(.+?)\s+feet\s+by\s+(.+?)\s+feet\s+kamra\s+"
        r"square\s+feet\s+kitna", low)
    if match:
        if match.group(3) is not None:
            first, second = _num(match.group(3)), _num(match.group(4))
            if first is not None and second is not None \
                    and first > 0 and second > 0:
                return {"command": "geometry",
                        "kind": "area_rectangle",
                        "a": first, "b": second}
            return None
        value = _num(match.group(1) or match.group(2))
        if value is not None and value > 0:
            kind = ("perimeter_square" if match.group(1)
                    else "circumference")
            return {"command": "geometry", "kind": kind,
                    "a": value, "b": None}
        return None
    match = re.fullmatch(
        r"(.+?)\s+se\s+(.+?)\s+tak\s+ka\s+yog\s+kitna"
        r"|pehle\s+(.+?)\s+sankhyaon\s+ka\s+yog", low)
    if match:
        if match.group(3) is not None:
            count = _num(match.group(3))
            if count and float(count).is_integer() \
                    and 1 <= count <= 10**6:
                return _calc(
                    f"(({count:g})*({count + 1:g}))/2")
            return None
        first, second = _num(match.group(1)), _num(match.group(2))
        if first is not None and second is not None \
                and float(first).is_integer() \
                and float(second).is_integer() \
                and -10**6 <= first <= second <= 10**6:
            count = second - first + 1
            return _calc(
                f"(({count:g})*(({first:g})+({second:g})))/2")
        return None
    match = re.fullmatch(
        r"(.+?)x\s+plus\s+(.+?)\s+barabar\s+(.+?)"
        r"|(sin|cos|tan)\s+(.+?)\s+degree\s+kitna"
        r"|marks\s+(.+?)\s+me(?:in)?\s+se\s+(.+?)\s+percent\s+kitna",
        low)
    if match:
        if match.group(1) is not None:
            coeff = _num(match.group(1))
            add, total = _num(match.group(2)), _num(match.group(3))
            if coeff and add is not None and total is not None:
                return _calc(f"(({total:g})-({add:g}))/({coeff:g})")
            return None
        if match.group(4) is not None:
            degrees = _num(match.group(5))
            if degrees is not None:
                return {"command": "trig", "kind": match.group(4),
                        "degrees": degrees}
            return None
        total, got = _num(match.group(6)), _num(match.group(7))
        if total and got is not None and total > 0 \
                and 0 <= got <= total:
            return {"command": "marks_percent",
                    "got": got, "total": total}
        return None
    # Date/time: current month days, leap hai-ya-nahi, umr
    # order, day-part span without baje/tak, h+m minutes,
    # next month/weekday in cycle.
    if low in ("is mahine me kitne din hai",
               "is mahine me kitne din hain",
               "is mahine kitne din hai"):
        return {"command": "month_days_current"}
    match = re.fullmatch(
        r"(\d{4})\s+leap\s+year\s+hai\s+ya\s+nahi"
        r"|meri\s+umar\s+(\d{4})\s+me(?:in)?\s+paida\s+hua\s+kitni",
        low)
    if match:
        year = int(match.group(1) or match.group(2))
        if match.group(1) is not None:
            return {"command": "leap_year", "year": year}
        if 1900 <= year <= 2100:
            return {"command": "age_year", "year": year}
        return None
    match = re.fullmatch(
        r"(subah|dopahar|shaam|sham|raat)\s+(\d{1,2})\s+se\s+"
        r"(subah|dopahar|shaam|sham|raat)\s+(\d{1,2})\s+"
        r"kitne\s+ghante"
        r"|(.+?)\s+ghante\s+(.+?)\s+minute\s+kul\s+kitne\s+minute",
        low)
    if match:
        if match.group(5) is not None:
            hours, minutes = _fnum(match.group(5)), _num(match.group(6))
            if hours is not None and minutes is not None \
                    and hours >= 0 and minutes >= 0:
                return _calc(f"(({hours:g})*60)+({minutes:g})")
            return None
        def _hour24(part: str, hour: int) -> int | None:
            if not 1 <= hour <= 12:
                return None
            pm = part in ("dopahar", "shaam", "sham", "raat")
            return hour % 12 + (12 if pm else 0)
        start = _hour24(match.group(1), int(match.group(2)))
        end = _hour24(match.group(3), int(match.group(4)))
        if start is not None and end is not None:
            span = (end - start) % 24
            return _calc(f"({span})")
        return None
    match = re.fullmatch(
        r"([a-z]+)\s+ke\s+baad\s+kaun\s+sa\s+(mahina|din)", low)
    if match:
        months = ("january", "february", "march", "april",
                  "may", "june", "july", "august", "september",
                  "october", "november", "december")
        days = {"somvaar": "Monday", "mangalvaar": "Tuesday",
                "budhvaar": "Wednesday", "guruvaar": "Thursday",
                "shukravaar": "Friday", "shanivaar": "Saturday",
                "ravivaar": "Sunday", "somvar": "Monday",
                "mangalvar": "Tuesday", "budhvar": "Wednesday",
                "guruvar": "Thursday", "shukravar": "Friday",
                "shanivar": "Saturday", "ravivar": "Sunday"}
        if match.group(2) == "mahina" \
                and match.group(1) in months:
            return {"command": "cycle_next", "kind": "month",
                    "value": match.group(1)}
        if match.group(2) == "din" and match.group(1) in days:
            return {"command": "cycle_next", "kind": "weekday",
                    "value": days[match.group(1)]}
        return None
    # Units: bare exact pairs, speed-distance doori order,
    # bmi mera-weight order.
    match = re.fullmatch(
        r"(.+?)\s+(cm|km|gram|litre|kilo|kg|meter|ml)\s+"
        r"(meter|kg|ml|gram|cm|litre)\s+me(?:in)?(?:\s+(kitna))?",
        low)
    if match:
        value = _fnum(match.group(1))
        factors = {("cm", "meter"): "/100",
                   ("km", "meter"): "*1000",
                   ("gram", "kg"): "/1000",
                   ("litre", "ml"): "*1000",
                   ("kilo", "gram"): "*1000",
                   ("kg", "gram"): "*1000",
                   ("meter", "cm"): "*100",
                   ("ml", "litre"): "/1000"}
        factor = factors.get((match.group(2), match.group(3)))
        if value is not None and factor and value >= 0:
            # bfix-dates: the "kitna" ask ("100 cm meter me
            # kitna") is the calculate twin with the factor
            # shown; the bare "5 kilo gram mein" order stays
            # the explicit convert. Returning convert for
            # both left the factor table dead and broke the
            # kitna twins.
            if match.group(4):
                return _calc(f"({value:g}){factor}")
            return {"command": "convert", "explicit": True,
                    "text": f"{value:g} {match.group(2)} to "
                            f"{match.group(3)}"}
        return None
    match = re.fullmatch(
        r"(.+?)\s+km\s+per\s+ghanta\s+(.+?)\s+ghante\s+"
        r"me(?:in)?\s+kitni\s+doori"
        r"|mera\s+weight\s+(.+?)\s+kg\s+height\s+(.+?)\s+cm\s+"
        r"bmi\s+kitna", low)
    if match:
        if match.group(1) is not None:
            speed, hours = _num(match.group(1)), _fnum(match.group(2))
            if speed is not None and hours is not None \
                    and speed >= 0 and hours >= 0:
                return {"command": "sdt_calc", "kind": "distance",
                        "a": speed, "b": hours}
            return None
        weight, height_cm = _num(match.group(3)), _num(match.group(4))
        if weight is not None and height_cm \
                and 0 < weight <= 1000 \
                and 30 <= height_cm <= 300:
            return {"command": "bmi", "weight_kg": weight,
                    "height_m": height_cm / 100}
        return None
    # Text/action: shabd ginno, ultaa likho, random order,
    # greeting/help/volume orders.
    match = re.fullmatch(
        r"shabd\s+(?:ginno|gino)\s+(.+)"
        r"|ulta+a?\s+likho\s+(.+)"
        r"|(.+?)\s+se\s+(.+?)\s+ke\s+beech\s+random\s+number\s+do",
        low)
    if match:
        if match.group(1) is not None:
            return {"command": "word_count",
                    "text": match.group(1).strip()}
        if match.group(2) is not None:
            # P51B108-B: "ulta likho namaste shabd ko" reversed
            # the filler too — shabd ko/ke/ka names the word.
            reversed_text = re.sub(
                r"\s+shabd\s+(?:ko|ke|ka)$", "",
                match.group(2).strip()).strip()
            return {"command": "reverse_text",
                    "text": reversed_text
                    or match.group(2).strip()}
        lo, hi = _num(match.group(3)), _num(match.group(4))
        if lo is not None and hi is not None \
                and float(lo).is_integer() \
                and float(hi).is_integer() and lo <= hi \
                and hi - lo <= 10**9:
            return {"command": "random_number",
                    "lo": int(lo), "hi": int(hi)}
        return None
    if low in ("namaste sangam kaise ho", "namaste kaise ho",
               "sangam kaise ho"):
        return {"command": "greeting", "kind": "status"}
    if low in ("madad chahiye kya kar sakte ho",
               "madad chahiye", "help chahiye kya kar sakte ho"):
        return {"command": "help"}
    if low in ("awaz tez karo", "awaz tez kar do",
               "volume tez karo"):
        return {"command": "os_unavailable"}
    # Timer/alarm lagao/set orders (ka-timer, set karo,
    # alarm-first day-part).
    match = re.fullmatch(
        r"timer\s+lagao\s+(.+?)\s+(minute|minutes|min|ghante|"
        r"ghanta|second|seconds)\s+ka"
        r"|(.+?)\s+(minute|minutes|min|ghante|ghanta|second|"
        r"seconds)\s+ka\s+timer\s+set\s+karo", low)
    if match:
        amount = _fnum(match.group(1) or match.group(3))
        unit = match.group(2) or match.group(4)
        mult = (60 if unit.startswith(("minute", "min"))
                else 3600 if unit.startswith("ghant") else 1)
        if amount is not None and amount > 0:
            seconds = int(round(amount * mult))
            if 1 <= seconds <= 60 * 60 * 24:
                return {"command": "reminder", "title": "Timer",
                        "due": {"kind": "in_seconds",
                                "seconds": seconds},
                        "timer_seconds": seconds}
        return None
    match = re.fullmatch(
        r"alarm\s+lagao\s+(?:(kal|aaj|parso)\s+)?"
        r"(?:(subah|dopahar|shaam|sham|raat)\s+)?"
        r"(\d{1,2})(?::(\d{2}))?\s+baje", low)
    if match:
        hour, minute = int(match.group(3)), match.group(4)
        if 1 <= hour <= 12 and (minute is None
                                or int(minute) <= 59):
            part = match.group(2)
            pm = part in ("dopahar", "shaam", "sham", "raat")
            hour24 = hour % 12 + (12 if pm else 0)
            day_word = match.group(1)
            due = ({"kind": "in_days_at", "days": 2,
                    "hour": hour24, "minute": int(minute or 0)}
                   if day_word == "parso" else
                   {"kind": "day_at",
                    "day": "tomorrow" if day_word == "kal"
                    else "today",
                    "hour": hour24, "minute": int(minute or 0)}
                   if day_word else
                   {"kind": "next_at", "hour": hour24,
                    "minute": int(minute or 0)})
            return {"command": "reminder", "title": "Alarm",
                    "due": due}
        return None
    return None


def _parse_b107_twins(low: str) -> dict[str, Any] | None:  # noqa: PLR0911, PLR0912, PLR0915
    """P51B107-B: fresh sweep twins (everyday money, study,
    date/time, units, text/action, timer/reminder orders)
    plus dictated-symbol parity (%, °, ^, kg/L/g/ft² forms
    cleanup writes). Strict whole-message shapes; prose and
    ambiguous forms (glass/katori size, live price/weather,
    month-days unstated) stay unanswered here."""

    def _num(part: str) -> float | None:
        value = _number_value(part.strip())
        if value is None or abs(float(value)) > 10**9:
            return None
        return float(value)

    def _fnum(part: str) -> float | None:
        value = _fraction_phrase_value(part.strip())
        if value is not None:
            return value
        people = {"ek": 1, "do": 2, "teen": 3, "chaar": 4,
                  "paanch": 5, "chhe": 6, "saat": 7,
                  "aath": 8, "nau": 9, "das": 10,
                  "dono": 2, "teeno": 3, "chaaro": 4,
                  "chaaron": 4}
        if part.strip() in people:
            return float(people[part.strip()])
        return _num(part)

    def _calc(expr: str) -> dict[str, Any]:
        return {"command": "calculate", "expression": expr}

    def _pair(first: str | None, second: str | None,
              template: str) -> dict[str, Any] | None:
        a, b = _fnum(first or ""), _fnum(second or "")
        if a is None or b is None or a < 0 or b < 0:
            return None
        return _calc(template.format(a=f"{a:g}", b=f"{b:g}"))

    # Money: split orders, change after a kilo buy, dozen
    # price, ticket/item unit price, fuel litre total,
    # monthly/yearly totals, percent saving/discount/GST,
    # udhaar remainder, two-item kilo bill, note count.
    match = re.fullmatch(
        r"(?:bijli\s+)?bill\s+(.+?)\s+(.+?)\s+logo\s+me(?:in)?\s+"
        r"baanto\s+har\s+ek\s+kitna"
        r"|rent\s+(.+?)\s+(.+?)\s+roommate\s+barabar\s+"
        r"kitna\s+kitna", low)
    if match:
        amount = _num(match.group(1) or match.group(3))
        people = _fnum(match.group(2) or match.group(4))
        if amount is not None and people and amount >= 0 \
                and float(people).is_integer() and people > 0:
            return {"command": "divided_among",
                    "amount": amount, "people": int(people)}
        return None
    match = re.fullmatch(
        r"(.+?)\s+rupaye\s+me(?:in)?\s+(.+?)\s+(?:kilo|kg)\s+"
        r"[a-z]+\s+(.+?)\s+(?:kilo|kg)\s+baki\s+kitna"
        r"|(.+?)\s+(?:darjan|dozen)\s+[a-z]+\s+(.+?)\s+"
        r"(?:darjan|dozen)\s+kul\s+kitna"
        r"|(?:ek|1)\s+(?:darjan|dozen)\s+[a-z]+\s+(.+?)\s+ke\s+"
        r"(.+?)\s+[a-z]+\s+kitne\s+ke", low)
    if match:
        if match.group(1) is not None:
            total, qty, price = (_num(match.group(1)),
                                 _fnum(match.group(2)),
                                 _num(match.group(3)))
            if None not in (total, qty, price) \
                    and total >= qty * price >= 0:
                return _calc(
                    f"({total:g})-(({qty:g})*({price:g}))")
            return None
        if match.group(4) is not None:
            return _pair(match.group(4), match.group(5),
                         "({a})*({b})")
        return _pair(match.group(6), match.group(7),
                     "(({a})/12)*({b})")
    match = re.fullmatch(
        r"(?:bus|train|movie)\s+ticket\s+(.+?)\s+(?:ka|ki)\s+"
        r"(.+?)\s+(?:ticket|logo\s+ka)\s+"
        r"(?:kitna|total\s+kitna|kul)"
        r"|chai\s+(.+?)\s+ki\s+(.+?)\s+chai\s+kul\s+kitna\s+hua"
        r"|samosa\s+(.+?)\s+ka\s+(.+?)\s+samose\s+kitne", low)
    if match:
        return _pair(match.group(1) or match.group(3)
                     or match.group(5),
                     match.group(2) or match.group(4)
                     or match.group(6), "({a})*({b})")
    match = re.fullmatch(
        r"petrol\s+(.+?)\s+rupaye\s+litre\s+(.+?)\s+"
        r"(?:litre|l)\s+kitna"
        r"|diesel\s+(.+?)\s+(?:litre|l)\s+(.+?)\s+"
        r"(?:litre|l)\s+total"
        r"|gas\s+cylinder\s+(.+?)\s+ka\s+saal\s+me(?:in)?\s+"
        r"(.+?)\s+cylinder\s+kul"
        r"|internet\s+(.+?)\s+mahina\s+(.+?)\s+mahine\s+ka\s+"
        r"plan\s+kitna"
        r"|bijli\s+unit\s+(.+?)\s+rupaye\s+(.+?)\s+unit\s+"
        r"bill\s+kitna"
        r"|dukaan\s+kiraya\s+(.+?)\s+mahina\s+(.+?)\s+saal\s+"
        r"kitna", low)
    if match:
        groups = [g for g in match.groups() if g is not None]
        if "dukaan" in low:
            return _pair(groups[0], groups[1],
                         "({a})*({b})*12")
        return _pair(groups[0], groups[1], "({a})*({b})")
    match = re.fullmatch(
        r"paani\s+bill\s+(.+?)\s+mahina\s+saal\s+ka\s+kitna"
        r"|roz\s+kharcha\s+(.+?)\s+hafte\s+ka\s+kul\s+kitna"
        r"|(?:ek|1)\s+saal\s+me(?:in)?\s+(.+?)\s+mahina\s+"
        r"jama\s+kul\s+kitna\s+hoga", low)
    if match:
        if match.group(2) is not None:
            amount = _num(match.group(2))
            return (_calc(f"({amount:g})*7")
                    if amount is not None and amount >= 0
                    else None)
        amount = _num(match.group(1) or match.group(3))
        return (_calc(f"({amount:g})*12")
                if amount is not None and amount >= 0 else None)
    match = re.fullmatch(
        r"salary\s+(.+?)\s+se\s+(.+?)\s*(?:percent|%)\s+"
        r"bachat\s+kitni"
        r"|(.+?)\s+ka\s+phone\s+(.+?)\s*(?:percent|%)\s+"
        r"discount\s+final\s+price"
        r"|(.+?)\s+par\s+(.+?)\s*(?:percent|%)\s+gst\s+kul\s+"
        r"kitna\s+dena"
        r"|gst\s+(.+?)\s*(?:percent|%)\s+(.+?)\s+par\s+kitna\s+"
        r"tax", low)
    if match:
        if match.group(1) is not None:
            return _pair(match.group(1), match.group(2),
                         "({b}/100)*({a})")
        if match.group(3) is not None:
            return _pair(match.group(3), match.group(4),
                         "({a})-(({b}/100)*({a}))")
        if match.group(5) is not None:
            return _pair(match.group(5), match.group(6),
                         "({a})+(({b}/100)*({a}))")
        return _pair(match.group(8), match.group(7),
                     "({b}/100)*({a})")
    match = re.fullmatch(
        r"(.+?)\s+udhaar\s+(.+?)\s+wapas\s+baki\s+kitna"
        r"|(.+?)\s+(?:kilo|kg)\s+[a-z]+\s+(.+?)\s+(?:kilo|kg)\s+"
        r"aur\s+(.+?)\s+(?:kilo|kg)\s+[a-z]+\s+(.+?)\s+"
        r"(?:kilo|kg)\s+kul"
        r"|[a-z]+\s+(.+?)\s+(?:kilo|kg)\s+(.+?)\s+(?:kilo|kg)\s+"
        r"aur\s+[a-z]+\s+(.+?)\s+kul\s+bill"
        r"|note\s+badlo\s+(.+?)\s+ke\s+(.+?)\s+wale\s+kitne\s+"
        r"note"
        r"|(.+?)\s+ke\s+note\s+(.+?)\s+hai\s+kul\s+kitne\s+"
        r"rupaye", low)
    if match:
        if match.group(1) is not None:
            return _pair(match.group(1), match.group(2),
                         "({a})-({b})")
        if match.group(3) is not None:
            values = [_fnum(match.group(i)) for i in (3, 4, 5, 6)]
            if all(v is not None and v >= 0 for v in values):
                q1, p1, q2, p2 = values
                return _calc(f"(({q1:g})*({p1:g}))+"
                             f"(({q2:g})*({p2:g}))")
            return None
        if match.group(7) is not None:
            values = [_fnum(match.group(i)) for i in (7, 8, 9)]
            if all(v is not None and v >= 0 for v in values):
                price, qty, extra = values
                return _calc(f"(({price:g})*({qty:g}))+"
                             f"({extra:g})")
            return None
        if match.group(10) is not None:
            return _pair(match.group(10), match.group(11),
                         "({a})/({b})")
        return _pair(match.group(12), match.group(13),
                     "({a})*({b})")

    # Study: vargmul order, fraction/decimal/percent badlo
    # (dictated % too), mode/prime/lcm/hcf/roman/binary
    # prefix orders, angle kind/definition, triangle third
    # angle, ayat parimap, vrit vyas, x equations, marks
    # orders, pahada order, yog orders, dictated ^/°.
    match = re.fullmatch(r"(.+?)\s+ka\s+vargmul\s+nikalo", low)
    if match:
        value = _num(match.group(1))
        if value is not None and value >= 0:
            return {"command": "square_root",
                    "value": f"{value:g}"}
        return None
    match = re.fullmatch(
        r"(\d+)\s*/\s*(\d+)\s+ko\s+decimal\s+me(?:in)?\s+badlo"
        r"|(.+?)\s+ko\s+percent\s+me(?:in)?\s+badlo"
        r"|(.+?)\s*(?:percent|%)\s+ko\s+fraction\s+me(?:in)?\s+"
        r"badlo", low)
    if match:
        if match.group(1) is not None:
            if int(match.group(2)) == 0:
                return None
            return _calc(
                f"({match.group(1)})/({match.group(2)})")
        if match.group(3) is not None:
            value = _num(match.group(3))
            return (_calc(f"({value:g})*100")
                    if value is not None else None)
        value = _num(match.group(4))
        if value is not None and float(value).is_integer() \
                and value >= 0:
            return {"command": "simplify", "kind": "fraction",
                    "a": int(value), "b": 100}
        return None
    match = re.fullmatch(
        r"mode\s+([\d\s.]+?)\s+kitna"
        r"|prime\s+hai\s+ya\s+nahi\s+(.+?)"
        r"|(lcm|hcf)\s+(.+?)\s+(?:aur\s+)?(.+?)(?:\s+ka|\s+"
        r"nikalo)?"
        r"|roman\s+me(?:in)?\s+(.+?)\s+likho"
        r"|(.+?)\s+roman\s+numeral\s+me(?:in)?"
        r"|binary\s+me(?:in)?\s+(.+?)\s+decimal\s+kitna"
        r"|([01]+)\s+binary\s+decimal\s+me(?:in)?\s+kitna",
        low)
    if match:
        if match.group(1) is not None:
            values = [_num(v) for v in match.group(1).split()]
            if len(values) >= 2 and all(
                    v is not None for v in values):
                return {"command": "stats_list", "kind": "mode",
                        "values": values}
            return None
        if match.group(2) is not None:
            value = _num(match.group(2))
            if value is not None and float(value).is_integer() \
                    and 0 <= value <= 10**7:
                return {"command": "prime_check",
                        "value": int(value)}
            return None
        if match.group(3) is not None:
            a, b = _num(match.group(4)), _num(match.group(5))
            if a is not None and b is not None \
                    and float(a).is_integer() \
                    and float(b).is_integer() and a > 0 and b > 0:
                return {"command": "gcd_lcm",
                        "kind": "lcm" if match.group(3) == "lcm"
                        else "gcd",
                        "a": int(a), "b": int(b)}
            return None
        if match.group(6) is not None or match.group(7) is not None:
            value = _num(match.group(6) or match.group(7))
            if value is not None and float(value).is_integer() \
                    and 1 <= value <= 3999:
                return {"command": "roman", "value": int(value)}
            return None
        if match.group(8) is not None:
            value = _num(match.group(8))
            if value is not None and float(value).is_integer() \
                    and 0 <= value <= 10**9:
                return {"command": "base_convert",
                        "kind": "binary", "value": int(value)}
            return None
        return _calc(f"({int(match.group(9), 2)})")
    match = re.fullmatch(
        r"angle\s+(.+?)\s*(?:degree|°)\s+kaisa\s+kon\s+hai"
        r"|(nyun|adhik)\s+kon\s+(?:kitne\s+degree\s+tak\s+"
        r"hota|matlab\s+kitne\s+degree)"
        r"|trikon\s+do\s+kon\s+(.+?)\s+(.+?)\s+teesra\s+kitna"
        r"|ayat\s+lambai\s+(.+?)\s+chaudai\s+(.+?)\s+parimap"
        r"|vrit\s+vyas\s+(.+?)\s+trijya\s+kitni", low)
    if match:
        if match.group(1) is not None:
            value = _num(match.group(1))
            if value is not None and 0 < value <= 360:
                return {"command": "angle_kind", "value": value}
            return None
        if match.group(2) is not None:
            return {"command": "angle_def",
                    "kind": "acute" if match.group(2) == "nyun"
                    else "obtuse"}
        if match.group(3) is not None:
            a, b = _num(match.group(3)), _num(match.group(4))
            if a is not None and b is not None \
                    and a > 0 and b > 0 and a + b < 180:
                return _calc(f"(180)-({a:g})-({b:g})")
            return None
        if match.group(5) is not None:
            a, b = _num(match.group(5)), _num(match.group(6))
            if a is not None and b is not None and a > 0 and b > 0:
                return {"command": "geometry",
                        "kind": "perimeter_rectangle",
                        "a": a, "b": b}
            return None
        value = _num(match.group(7))
        return (_calc(f"({value:g})/2")
                if value is not None and value > 0 else None)
    match = re.fullmatch(
        r"x\s+minus\s+(.+?)\s+barabar\s+(.+?)\s+x\s+kitna"
        r"|(.+?)x\s+(?:barabar|=)\s+(.+?)\s+x\s+ki\s+value"
        r"|marks\s+(.+?)\s+me(?:in)?\s+se\s+(.+?)\s*"
        r"(?:percent|%)"
        r"|percent\s+nikalo\s+(.+?)\s+out\s+of\s+(.+?)"
        r"|pahada\s+(.+?)\s+ka\s+sunao"
        r"|1\s+se\s+(.+?)\s+tak\s+yog\s+kitna"
        r"|pehle\s+(.+?)\s+sankhyaon\s+ka\s+yog\s+kitna"
        r"|(.+?)\s+ki\s+\^\s+(.+?)\s+kitna"
        r"|(sin|cos|tan)\s+(.+?)\s*°\s+kitna", low)
    if match:
        if match.group(1) is not None:
            return _pair(match.group(2), match.group(1),
                         "({a})+({b})")
        if match.group(3) is not None:
            a, b = _num(match.group(3)), _num(match.group(4))
            if a and b is not None and a != 0:
                return _calc(f"({b:g})/({a:g})")
            return None
        if match.group(5) is not None or match.group(7) is not None:
            total = _num(match.group(5) or match.group(8))
            got = _num(match.group(6) or match.group(7))
            if got is not None and total and total > 0 \
                    and 0 <= got <= total:
                return {"command": "marks_percent",
                        "got": got, "total": total}
            return None
        if match.group(9) is not None:
            value = _num(match.group(9))
            if value is not None and float(value).is_integer() \
                    and 1 <= value <= 1000:
                return {"command": "times_table",
                        "value": int(value)}
            return None
        if match.group(10) is not None:
            value = _num(match.group(10))
            if value is not None and float(value).is_integer() \
                    and value >= 1:
                return _calc(
                    f"(({value:g})*((1)+({value:g})))/2")
            return None
        if match.group(11) is not None:
            value = _num(match.group(11))
            if value is not None and float(value).is_integer() \
                    and value >= 1:
                return _calc(f"(({value:g})*({value + 1:g}))/2")
            return None
        if match.group(12) is not None:
            return _pair(match.group(12), match.group(13),
                         "({a})**({b})")
        value = _num(match.group(15))
        if value is not None and -3600 <= value <= 3600:
            return {"command": "trig", "kind": match.group(14),
                    "degrees": value}
        return None

    # Date/time: kal tarikh, abhi time, is-saal leap,
    # month-days order, din-minute, pauna ghanta (dictated
    # 0.75 too), night span with soya, age-born order,
    # cycle pehle/baad orders.
    if low == "kal kaun si tarikh hogi":
        return {"command": "date", "offset_days": 1}
    if low == "abhi time kya hua hai":
        return {"command": "time"}
    if low == "is saal leap year hai kya":
        return {"command": "leap_year", "year": None}
    match = re.fullmatch(
        r"(january|february|march|april|may|june|july|august|"
        r"september|october|november|december)\s+mahine\s+"
        r"me(?:in)?\s+kitne\s+din"
        r"|(?:ek|1)\s+din\s+me(?:in)?\s+kitne\s+minute\s+hote"
        r"|(?:pauna|0\.75)\s+ghanta\s+minute\s+me(?:in)?\s+"
        r"kitna"
        r"|(subah|dopahar|shaam|sham|raat)\s+(\d{1,2})\s+se\s+"
        r"(subah|dopahar|shaam|sham|raat)\s+(\d{1,2})\s+kitne\s+"
        r"ghante\s+(?:soya|kaam\s+kiya)"
        r"|meri\s+age\s+(\d{4})\s+me(?:in)?\s+born\s+kitni\s+"
        r"hogi", low)
    if match:
        if match.group(1) is not None:
            return {"command": "month_days",
                    "month": match.group(1), "year": None}
        if match.group(2) is not None:
            def _h24(part: str, hour: int) -> int | None:
                if not 1 <= hour <= 12:
                    return None
                pm = part in ("dopahar", "shaam", "sham", "raat")
                return hour % 12 + (12 if pm else 0)
            start = _h24(match.group(2), int(match.group(3)))
            end = _h24(match.group(4), int(match.group(5)))
            if start is not None and end is not None:
                return _calc(f"({(end - start) % 24})")
            return None
        if match.group(6) is not None:
            return {"command": "age_year",
                    "year": int(match.group(6))}
        return _calc("(1440)" if "din" in low else "(45)")
    match = re.fullmatch(
        r"([a-z]+)\s+se\s+pehle\s+kaun\s+sa\s+(mahina|din)"
        r"|december\s+ke\s+baad\s+saal\s+kaun\s+sa\s+mahina\s+"
        r"aata", low)
    if match:
        if match.group(1) is None:
            return {"command": "cycle_next", "kind": "month",
                    "value": "december"}
        months = ("january", "february", "march", "april",
                  "may", "june", "july", "august", "september",
                  "october", "november", "december")
        days = {"somvaar": "Monday", "somvar": "Monday",
                "monday": "Monday", "mangalvaar": "Tuesday",
                "budhvaar": "Wednesday", "guruvaar": "Thursday",
                "shukravaar": "Friday", "shanivaar": "Saturday",
                "ravivaar": "Sunday", "tuesday": "Tuesday",
                "wednesday": "Wednesday", "thursday": "Thursday",
                "friday": "Friday", "saturday": "Saturday",
                "sunday": "Sunday"}
        if match.group(2) == "mahina" \
                and match.group(1) in months:
            return {"command": "cycle_next", "kind": "month",
                    "value": match.group(1), "direction": -1}
        if match.group(2) == "din" and match.group(1) in days:
            return {"command": "cycle_next", "kind": "weekday",
                    "value": days[match.group(1)],
                    "direction": -1}
        return None

    # Units: cm feet-inch, pound/kg, km/mile, acre pairs
    # (dictated ft² too), litre-ml badlo, gram-kilo,
    # speed-time, kamra/deewar area, dictated °F/°C.
    match = re.fullmatch(
        r"(.+?)\s+(?:feet|ft)\s+(.+?)\s+(?:inch|in)\s+cm\s+"
        r"me(?:in)?\s+kitna", low)
    if match:
        feet, inches = _num(match.group(1)), _num(match.group(2))
        if feet is not None and inches is not None \
                and feet >= 0 and 0 <= inches < 12:
            return _calc(
                f"(({feet:g})*12+({inches:g}))*2.54")
        return None
    match = re.fullmatch(
        r"(.+?)\s+cm\s+feet\s+inch\s+me(?:in)?\s+kitna"
        r"|(.+?)\s+pound\s+kg\s+me(?:in)?\s+kitna"
        r"|(.+?)\s+km\s+mile\s+me(?:in)?\s+kitna"
        r"|(.+?)\s+mile\s+km\s+me(?:in)?\s+kitna"
        r"|(.+?)\s+acre\s+square\s+feet\s+kitna"
        r"|(.+?)\s+(?:square\s+feet|ft²)\s+acre\s+me(?:in)?"
        r"|(.+?)\s+(?:litre|l)\s+ml\s+me(?:in)?\s+badlo"
        r"|(.+?)\s+(?:gram|g)\s+kilo\s+me(?:in)?\s+kitna"
        r"|(.+?)\s*°f\s+celsius\s+me(?:in)?\s+kitna"
        r"|(.+?)\s*°c\s+fahrenheit\s+kitna", low)
    if match:
        groups = match.groups()
        index = next(i for i, g in enumerate(groups)
                     if g is not None)
        value = _num(groups[index])
        if value is None:
            return None
        if index == 0:
            if value > 0:
                return {"command": "feet_inch", "cm": value}
            return None
        if index == 1:
            return {"command": "convert", "explicit": True,
                    "text": f"{value:g} pound to kg"}
        if index == 2:
            return {"command": "convert", "explicit": True,
                    "text": f"{value:g} km to mile"}
        if index == 3:
            return {"command": "convert", "explicit": True,
                    "text": f"{value:g} mile to km"}
        if index == 4:
            return _calc(f"({value:g})*43560")
        if index == 5:
            return _calc(f"({value:g})/43560")
        if index == 6:
            return _calc(f"({value:g})*1000")
        if index == 7:
            return _calc(f"({value:g})/1000")
        if index == 8:
            return {"command": "convert", "explicit": True,
                    "text": f"{value:g} fahrenheit to celsius"}
        return {"command": "convert", "explicit": True,
                "text": f"{value:g} celsius to fahrenheit"}
    match = re.fullmatch(
        r"speed\s+(.+?)\s+km\s+ghanta\s+(.+?)\s+km\s+kitna\s+"
        r"time\s+lagega"
        r"|kamra\s+(.+?)\s+by\s+(.+?)\s+(?:feet|ft)\s+area\s+"
        r"kitna"
        r"|deewar\s+(.+?)\s+(?:feet|ft)\s+unchi\s+(.+?)\s+"
        r"(?:feet|ft)\s+chaudi\s+paint\s+area", low)
    if match:
        if match.group(1) is not None:
            speed, dist = _num(match.group(1)), _num(match.group(2))
            if speed and dist is not None and speed > 0 \
                    and dist >= 0:
                return {"command": "sdt_calc", "kind": "time",
                        "a": dist, "b": speed}
            return None
        a = _num(match.group(3) or match.group(5))
        b = _num(match.group(4) or match.group(6))
        if a is not None and b is not None and a > 0 and b > 0:
            return {"command": "geometry",
                    "kind": "area_rectangle", "a": a, "b": b}
        return None

    # Text/action: akshar ginno, bade-akshar badlo, pasa,
    # random orders, greeting/thanks/identity sangam
    # orders, timer ka-lagao/pomodoro, reminder bare-clock
    # (morning convention, reply states due), volume/awaz,
    # light-mode lagao.
    match = re.fullmatch(
        r"akshar\s+(?:ginno|gino)\s+(.+)"
        r"|bade\s+akshar\s+me(?:in)?\s+badlo\s+(.+)"
        r"|random\s+number\s+(.+?)\s+se\s+(.+?)\s+ke\s+beech"
        r"|(.+?)\s+se\s+(.+?)\s+random\s+number\s+chuno", low)
    if match:
        if match.group(1) is not None:
            # P51B108-B: "akshar ginno sangam shabd ke" counted
            # the filler too — shabd ke/ka/ko names the word.
            counted = re.sub(
                r"\s+shabd\s+(?:ke|ka|ko)$", "",
                match.group(1).strip()).strip()
            return {"command": "char_count",
                    "text": counted or match.group(1).strip()}
        if match.group(2) is not None:
            return {"command": "case_text", "kind": "uppercase",
                    "text": match.group(2).strip()}
        lo = _num(match.group(3) or match.group(5))
        hi = _num(match.group(4) or match.group(6))
        if lo is not None and hi is not None \
                and float(lo).is_integer() \
                and float(hi).is_integer() and lo <= hi:
            return {"command": "random_number",
                    "lo": int(lo), "hi": int(hi)}
        return None
    if low in ("pasa phenko number batao", "pasa phenko"):
        return {"command": "dice_roll"}
    if low in ("namaskar sangam", "good morning sangam",
               "namaskar"):
        return {"command": "greeting", "kind": "hello"}
    if low in ("shubh ratri sangam",):
        return {"command": "greeting", "kind": "night"}
    if low in ("dhanyavaad sangam bahut madad hui",
               "dhanyavaad sangam"):
        return {"command": "greeting", "kind": "thanks"}
    if low in ("tumhara naam kya hai sangam",):
        return {"command": "greeting", "kind": "identity"}
    if low in ("volume kam karo awaz", "awaz kam karo"):
        return {"command": "os_unavailable"}
    if low in ("light mode lagao", "light mode on karo"):
        return {"command": "theme", "value": "light"}
    match = re.fullmatch(
        r"(?:pomodoro\s+)?timer\s+(.+?)\s+"
        r"(minute|minutes|min|ghante|ghanta|second|seconds)"
        r"(?:\s+ka)?\s+lagao"
        r"|pomodoro\s+timer\s+(.+?)\s+"
        r"(minute|minutes|min)\s+lagao", low)
    if match:
        amount = _fnum(match.group(1) or match.group(3))
        unit = match.group(2) or match.group(4)
        mult = (60 if unit.startswith(("minute", "min"))
                else 3600 if unit.startswith("ghant") else 1)
        if amount is not None and amount > 0:
            seconds = int(round(amount * mult))
            if 1 <= seconds <= 60 * 60 * 24:
                return {"command": "reminder", "title": "Timer",
                        "due": {"kind": "in_seconds",
                                "seconds": seconds},
                        "timer_seconds": seconds}
        return None
    match = re.fullmatch(
        r"reminder\s+(kal|aaj|parso)\s+(\d{1,2})"
        r"(?::(\d{2}))?\s+baje\s+(.+)", low)
    if match:
        hour, minute = int(match.group(2)), match.group(3)
        title = match.group(4).strip()
        if title.endswith(" hai") and len(title.split()) > 1:
            title = title[:-4].strip()
        if 1 <= hour <= 12 and (minute is None
                                or int(minute) <= 59) and title:
            day_word = match.group(1)
            due = ({"kind": "in_days_at", "days": 2,
                    "hour": hour % 12,
                    "minute": int(minute or 0)}
                   if day_word == "parso" else
                   {"kind": "day_at",
                    "day": "tomorrow" if day_word == "kal"
                    else "today",
                    "hour": hour % 12,
                    "minute": int(minute or 0)})
            return {"command": "reminder",
                    "title": title[:200], "due": due}
        return None
    return None


def _parse_b108_twins(low: str) -> dict[str, Any] | None:  # noqa: PLR0911, PLR0912, PLR0915
    """P51B108-B: fresh sweep twins (everyday money, study,
    date/time, units, text/voice orders) plus dictated-symbol
    parity (kg/L/%/^/fraction forms cleanup writes). Strict
    whole-message shapes; prose and ambiguous forms (live
    price/weather, vessel size, month-days unstated, timer
    remaining/alarm cancel with no live state) stay
    unanswered here."""

    def _num(part: str) -> float | None:
        value = _number_value(part.strip())
        if value is None or abs(float(value)) > 10**9:
            return None
        return float(value)

    def _fnum(part: str) -> float | None:
        value = _fraction_phrase_value(part.strip())
        if value is not None:
            return value
        people = {"ek": 1, "do": 2, "teen": 3, "chaar": 4,
                  "paanch": 5, "chhe": 6, "saat": 7,
                  "aath": 8, "nau": 9, "das": 10,
                  "dono": 2, "teeno": 3, "chaaro": 4,
                  "chaaron": 4}
        if part.strip() in people:
            return float(people[part.strip()])
        return _num(part)

    def _calc(expr: str) -> dict[str, Any]:
        return {"command": "calculate", "expression": expr}

    def _pair(first: str | None, second: str | None,
              template: str) -> dict[str, Any] | None:
        a, b = _fnum(first or ""), _fnum(second or "")
        if a is None or b is None or a < 0 or b < 0:
            return None
        return _calc(template.format(a=f"{a:g}", b=f"{b:g}"))

    def _groups(match: re.Match) -> list[str]:
        return [g for g in match.groups() if g is not None]

    # Money: monthly/weekly/daily totals, fuel and milk
    # orders, percent chhoot/off/tip, delivery/auto totals,
    # sikke count, kharch remainder, hissa splits, kilo
    # price with dhai/aadha (dictated 2.5/0.5 too), item
    # unit price, note-ginno count (was saved as a note),
    # recharge daily cost, two-item price-first kilo bill.
    match = re.fullmatch(
        r"(?:hostel\s+fees|gym\s+fees|data\s+pack)\s+(.+?)\s+"
        r"mahina\s+(.+?)\s+mahine\s+kul\s+kitna"
        r"|canteen\s+kharcha\s+roz\s+(.+?)\s+(.+?)\s+din\s+"
        r"kul\s+kitna"
        r"|sabzi\s+(.+?)\s+hafte\s+me(?:in)?\s+(.+?)\s+hafte\s+"
        r"kul\s+kitna"
        r"|rickshaw\s+(.+?)\s+roz\s+college\s+(.+?)\s+din\s+"
        r"kul\s+kitna", low)
    if match:
        groups = _groups(match)
        return _pair(groups[0], groups[1], "({a})*({b})")
    match = re.fullmatch(
        r"bike\s+petrol\s+(.+?)\s+(?:litre|l)\s+(.+?)\s+"
        r"(?:litre|l)\s+kul\s+paisa"
        r"|doodh\s+(.+?)\s+(?:litre|l)\s+roz\s+(.+?)\s+"
        r"(?:litre|l)\s+(.+?)\s+din\s+kul\s+kitna"
        r"|ghar\s+kharcha\s+(.+?)\s+mahina\s+saal\s+ka\s+"
        r"budget\s+kitna"
        r"|library\s+fees\s+(.+?)\s+saal\s+mahina\s+average\s+"
        r"kitna"
        r"|mobile\s+(.+?)\s+(.+?)\s+mahine\s+emi\s+har\s+"
        r"mahina\s+kitna", low)
    if match:
        if match.group(1) is not None:
            return _pair(match.group(2), match.group(1),
                         "({a})*({b})")
        if match.group(3) is not None:
            values = [_fnum(match.group(i)) for i in (3, 4, 5)]
            if all(v is not None and v >= 0 for v in values):
                price, qty, days = values
                return _calc(f"({price:g})*({qty:g})*({days:g})")
            return None
        if match.group(6) is not None:
            amount = _num(match.group(6))
            return (_calc(f"({amount:g})*12")
                    if amount is not None and amount >= 0
                    else None)
        if match.group(7) is not None:
            amount = _num(match.group(7))
            return (_calc(f"({amount:g})/12")
                    if amount is not None and amount >= 0
                    else None)
        a, b = _num(match.group(8)), _fnum(match.group(9))
        if a is not None and b and a >= 0 and b > 0:
            return _calc(f"({a:g})/({b:g})")
        return None
    match = re.fullmatch(
        r"[a-z]+\s+(.+?)\s+par\s+(.+?)\s*(?:percent|%)\s+"
        r"(?:chhoot\s+ke\s+baad\s+daam|off\s+final\s+daam\s+"
        r"kitna)"
        r"|khana\s+bill\s+(.+?)\s+tip\s+(.+?)\s*"
        r"(?:percent|%)\s+kul\s+dena\s+kitna"
        r"|delivery\s+charge\s+(.+?)\s+khana\s+(.+?)\s+kul\s+"
        r"kitna\s+hua"
        r"|auto\s+bhada\s+(.+?)\s+aana\s+jaana\s+dono\s+kul\s+"
        r"kitna"
        r"|sikkon\s+me(?:in)?\s+(.+?)\s+ke\s+(.+?)\s+wale\s+"
        r"kitne\s+sikke\s+honge"
        r"|(.+?)\s+me(?:in)?\s+(.+?)\s+kharch\s+baki\s+paisa\s+"
        r"kitna", low)
    if match:
        if match.group(1) is not None:
            return _pair(match.group(1), match.group(2),
                         "({a})-(({b}/100)*({a}))")
        if match.group(3) is not None:
            return _pair(match.group(3), match.group(4),
                         "({a})+(({b}/100)*({a}))")
        if match.group(5) is not None:
            return _pair(match.group(5), match.group(6),
                         "({a})+({b})")
        if match.group(7) is not None:
            amount = _num(match.group(7))
            return (_calc(f"({amount:g})*2")
                    if amount is not None and amount >= 0
                    else None)
        if match.group(8) is not None:
            a, b = _num(match.group(8)), _num(match.group(9))
            if a is not None and b and a >= 0 and b > 0:
                return _calc(f"({a:g})/({b:g})")
            return None
        a, b = _num(match.group(10)), _num(match.group(11))
        if a is not None and b is not None and a >= b >= 0:
            return _calc(f"({a:g})-({b:g})")
        return None
    match = re.fullmatch(
        r"party\s+kharcha\s+(.+?)\s+(.+?)\s+dost\s+har\s+ek\s+"
        r"hissa\s+kitna"
        r"|bijli\s+bill\s+(.+?)\s+(.+?)\s+bhai\s+barabar\s+"
        r"hissa\s+kitna"
        r"|kiraya\s+(.+?)\s+(.+?)\s+dost\s+hissa\s+kitna\s+"
        r"kitna"
        r"|(.+?)\s+dost\s+khana\s+(.+?)\s+barabar\s+baanto\s+"
        r"har\s+ek\s+kitna", low)
    if match:
        if match.group(7) is not None:
            amount = _num(match.group(8))
            people = _fnum(match.group(7))
        else:
            groups = _groups(match)
            amount, people = _num(groups[0]), _fnum(groups[1])
        if amount is not None and people and amount >= 0 \
                and float(people).is_integer() and people > 0:
            return {"command": "divided_among",
                    "amount": amount, "people": int(people)}
        return None
    match = re.fullmatch(
        r"[a-z]+\s+(.+?)\s+(?:kilo|kg)\s+(.+?)\s+(?:kilo|kg)\s+"
        r"(?:kitne\s+ke\s+honge|kitna\s+paisa)"
        r"|ande\s+(.+?)\s+rupaye\s+ek\s+(.+?)\s+ande\s+kitna\s+"
        r"paisa"
        r"|copy\s+(.+?)\s+ki\s+(.+?)\s+copy\s+kul\s+kitna"
        r"|pen\s+(.+?)\s+ka\s+(.+?)\s+pen\s+kitna\s+paisa\s+hua"
        r"|note\s+ginno\s+(.+?)\s+ke\s+(.+?)\s+note\s+kul\s+"
        r"kitna"
        r"|recharge\s+(.+?)\s+(.+?)\s+din\s+roz\s+ka\s+kharcha\s+"
        r"kitna", low)
    if match:
        groups = _groups(match)
        if "recharge" in low:
            a, b = _num(groups[0]), _fnum(groups[1])
            if a is not None and b and a >= 0 and b > 0:
                return _calc(f"({a:g})/({b:g})")
            return None
        return _pair(groups[0], groups[1], "({a})*({b})")
    match = re.fullmatch(
        r"[a-z]+\s+(.+?)\s+(?:kilo|kg)\s+(.+?)\s+(?:kilo|kg)\s+"
        r"aur\s+[a-z]+\s+(.+?)\s+(?:kilo|kg)\s+(.+?)\s+"
        r"(?:kilo|kg)\s+kul\s+bill", low)
    if match:
        values = [_fnum(match.group(i)) for i in (1, 2, 3, 4)]
        if all(v is not None and v >= 0 for v in values):
            p1, q1, p2, q2 = values
            return _calc(f"(({p1:g})*({q1:g}))+"
                         f"(({p2:g})*({q2:g}))")
        return None

    # Study: ghanmul order, power (dictated ^ too), marks
    # percentage orders, sabse bada/chhota, even batao,
    # bhajya (composite, stated as such), gunankhand,
    # lcm/hcf nikalo prefix, bhinn jodo and fraction
    # plus/minus (dictated symbols already calculate),
    # dasamlav, roman ank and roman reverse, trig maan/
    # value, kshetraphal/paridhi, x equations.
    match = re.fullmatch(r"(.+?)\s+ka\s+ghanmul\s+nikalo", low)
    if match:
        value = _num(match.group(1))
        if value is not None:
            return {"command": "cube_root",
                    "value": f"{value:g}"}
        return None
    match = re.fullmatch(
        r"(.+?)\s+ki\s+(?:power|\^)\s+(.+?)\s+kitna\s+hoga"
        r"|(.+?)\s+(?:power|\^)\s+(.+?)\s+kitna\s+hota\s+hai",
        low)
    if match:
        groups = _groups(match)
        a, b = _num(groups[0]), _num(groups[1])
        if a is not None and b is not None and abs(a) <= 10**6 \
                and 0 <= b <= 100:
            return _calc(f"({a:g})**({b:g})")
        return None
    match = re.fullmatch(
        r"marks\s+(.+?)\s+me(?:in)?\s+se\s+(.+?)\s+percentage\s+"
        r"nikalo"
        r"|percentage\s+nikalo\s+(.+?)\s+(.+?)\s+me(?:in)?\s+se",
        low)
    if match:
        if match.group(1) is not None:
            total, got = _num(match.group(1)), _num(match.group(2))
        else:
            got, total = _num(match.group(3)), _num(match.group(4))
        if got is not None and total and total > 0 \
                and 0 <= got <= total:
            return {"command": "marks_percent",
                    "got": got, "total": total}
        return None
    match = re.fullmatch(
        r"sabse\s+(bada|chhota)\s+number\s+([\d\s.]+?)\s+konsa"
        r"(?:\s+hai)?", low)
    if match:
        values = [_num(v) for v in match.group(2).split()]
        if len(values) >= 2 and all(v is not None for v in values):
            return {"command": "extreme",
                    "kind": "largest" if match.group(1) == "bada"
                    else "smallest",
                    "values": values}
        return None
    match = re.fullmatch(
        r"(.+?)\s+even\s+hai\s+ya\s+odd\s+batao"
        r"|bhajya\s+sankhya\s+hai\s+kya\s+(.+?)"
        r"|gunankhand\s+nikalo\s+(.+?)\s+ke"
        r"|(lcm|hcf)\s+nikalo\s+(.+?)\s+aur\s+(.+?)\s+ka", low)
    if match:
        if match.group(1) is not None:
            value = _num(match.group(1))
            if value is not None and float(value).is_integer():
                return {"command": "even_odd",
                        "value": int(value)}
            return None
        if match.group(2) is not None:
            value = _num(match.group(2))
            if value is not None and float(value).is_integer() \
                    and 0 <= value <= 10**7:
                return {"command": "prime_check",
                        "kind": "composite",
                        "value": int(value)}
            return None
        if match.group(3) is not None:
            value = _num(match.group(3))
            if value is not None and float(value).is_integer() \
                    and 1 <= value <= 10**7:
                return {"command": "factors",
                        "value": int(value)}
            return None
        a, b = _num(match.group(5)), _num(match.group(6))
        if a is not None and b is not None \
                and float(a).is_integer() \
                and float(b).is_integer() and a > 0 and b > 0:
            return {"command": "gcd_lcm",
                    "kind": "lcm" if match.group(4) == "lcm"
                    else "gcd",
                    "a": int(a), "b": int(b)}
        return None
    match = re.fullmatch(
        r"bhinn\s+jodo\s+(\d+)\s*/\s*(\d+)\s+aur\s+(\d+)\s*/\s*"
        r"(\d+)"
        r"|(\d+)\s*/\s*(\d+)\s+(plus|minus)\s+(\d+)\s*/\s*(\d+)"
        r"\s+kitna\s+hoga"
        r"|dasamlav\s+me(?:in)?\s+badlo\s+(\d+)\s*/\s*(\d+)\s+ko",
        low)
    if match:
        if match.group(10) is not None:
            if int(match.group(11)) == 0:
                return None
            return _calc(
                f"({match.group(10)})/({match.group(11)})")
        if match.group(1) is not None:
            nums = [int(match.group(i)) for i in (1, 2, 3, 4)]
            op = "+"
        else:
            nums = [int(match.group(i)) for i in (5, 6, 8, 9)]
            op = "+" if match.group(7) == "plus" else "-"
        if nums[1] == 0 or nums[3] == 0:
            return None
        return _calc(f"({nums[0]}/{nums[1]}){op}"
                     f"({nums[2]}/{nums[3]})")
    match = re.fullmatch(
        r"roman\s+ank\s+me(?:in)?\s+(.+?)\s+likho"
        r"|([ivxlcdm]+)\s+roman\s+kitna\s+hota\s+hai"
        r"|(sin|cos|tan)\s+(.+?)\s+degree\s+"
        r"(?:ka\s+maan\s+kitna|value\s+kitni\s+hai)", low)
    if match:
        if match.group(1) is not None:
            value = _num(match.group(1))
            if value is not None and float(value).is_integer() \
                    and 1 <= value <= 3999:
                return {"command": "roman", "value": int(value)}
            return None
        if match.group(2) is not None:
            return {"command": "roman_value",
                    "text": match.group(2).upper()}
        value = _num(match.group(4))
        if value is not None and -3600 <= value <= 3600:
            return {"command": "trig", "kind": match.group(3),
                    "degrees": value}
        return None
    match = re.fullmatch(
        r"trikon\s+kshetraphal\s+aadhar\s+(.+?)\s+unchai\s+"
        r"(.+?)\s+kitna"
        r"|varg\s+kshetraphal\s+bhuja\s+(.+?)\s+kitna\s+hoga"
        r"|ayat\s+kshetraphal\s+lambai\s+(.+?)\s+chaudai\s+"
        r"(.+?)\s+kitna"
        r"|vrit\s+paridhi\s+trijya\s+(.+?)\s+kitni\s+hogi", low)
    if match:
        if match.group(1) is not None:
            kind = "area_triangle"
            a, b = _num(match.group(1)), _num(match.group(2))
        elif match.group(3) is not None:
            kind, a, b = "area_square", _num(match.group(3)), None
        elif match.group(4) is not None:
            kind = "area_rectangle"
            a, b = _num(match.group(4)), _num(match.group(5))
        else:
            kind, a, b = "circumference", _num(match.group(6)), None
        # P51B112-B: a two-side kind with an unparsed side
        # (b None) answered with a missing side; refuse so
        # a later strict shape can answer truly.
        if a is not None and a > 0 and (
                b is not None and b > 0
                or kind in ("area_square", "circumference")):
            return {"command": "geometry", "kind": kind,
                    "a": a, "b": b}
        return None
    match = re.fullmatch(
        r"x\s*(?:plus|\+)\s*(.+?)\s+barabar\s+(.+?)\s+x\s+kitna"
        r"\s+hoga"
        r"|(.+?)x\s*(?:minus|-)\s*(.+?)\s+barabar\s+(.+?)\s+x\s+"
        r"kitna", low)
    if match:
        if match.group(1) is not None:
            a, b = _num(match.group(1)), _num(match.group(2))
            if a is not None and b is not None:
                return _calc(f"({b:g})-({a:g})")
            return None
        n = _num(match.group(3))
        a, b = _num(match.group(4)), _num(match.group(5))
        if n and a is not None and b is not None:
            return _calc(f"(({b:g})+({a:g}))/({n:g})")
        return None

    # Date/time: din/tarikh padta-padegi orders, calendar
    # facts stated honestly (52 weeks + 1 day, not 52.14),
    # ghante-minute totals and splits, kaam span, janm
    # saal umar, mahina/din cycle konsa orders, february
    # saal din, leap year batao order.
    _dates = {"aaj konsa din padta hai": 0,
              "din batao aaj ka": 0,
              "kal konsi tarikh padegi": 1,
              "date batao kal ki": 1,
              "parso kya din hoga batao": 2}
    if low in _dates:
        return {"command": "date",
                "offset_days": _dates[low]}
    _facts = {"hafte me kitne din hote hai": "week_days",
              "saal me kitne hafte hote hai": "year_weeks",
              "saal me kitne mahine hote hai": "year_months",
              "ek ghante me kitne second hote hai":
                  "hour_seconds",
              "ek din me kitne ghante hote hai": "day_hours"}
    if low in _facts:
        return {"command": "calendar_fact",
                "kind": _facts[low]}
    match = re.fullmatch(
        r"(.+?)\s+ghante\s+(.+?)\s+minute\s+kul\s+minute\s+kitne"
        r"|(.+?)\s+minute\s+kitne\s+ghante\s+minute\s+honge"
        r"|(.+?)\s+second\s+kitne\s+minute\s+second\s+honge",
        low)
    if match:
        if match.group(1) is not None:
            a, b = _num(match.group(1)), _num(match.group(2))
            if a is not None and b is not None \
                    and a >= 0 and b >= 0:
                return _calc(f"({a:g})*60+({b:g})")
            return None
        value = _num(match.group(3) or match.group(4))
        if value is not None and float(value).is_integer() \
                and value >= 0:
            return {"command": "duration_split",
                    "kind": "minute" if match.group(3)
                    else "second",
                    "value": int(value)}
        return None
    match = re.fullmatch(
        r"(subah|dopahar|shaam|sham|raat)\s+(\d{1,2})\s+se\s+"
        r"(subah|dopahar|shaam|sham|raat)\s+(\d{1,2})\s+kitne\s+"
        r"ghante\s+kaam\s+hua"
        r"|meri\s+janm\s+tarikh\s+(\d{4})\s+umar\s+kitni\s+hogi"
        r"|february\s+(\d{4})\s+me(?:in)?\s+kitne\s+din\s+the"
        r"|(\d{4})\s+leap\s+year\s+hai\s+kya\s+batao", low)
    if match:
        if match.group(1) is not None:
            part = {"subah": 0, "dopahar": 12, "shaam": 12,
                    "sham": 12, "raat": 12}
            start_h, end_h = int(match.group(2)), int(match.group(4))
            if 1 <= start_h <= 12 and 1 <= end_h <= 12:
                return {"command": "time_diff",
                        "start": (start_h % 12
                                  + part[match.group(1)]) * 60,
                        "end": (end_h % 12
                                + part[match.group(3)]) * 60}
            return None
        if match.group(5) is not None:
            return {"command": "age_year",
                    "year": int(match.group(5))}
        if match.group(6) is not None:
            return {"command": "month_days",
                    "month": "february",
                    "year": int(match.group(6))}
        return {"command": "leap_year",
                "year": int(match.group(7))}
    match = re.fullmatch(
        r"([a-z]+)\s+(ke\s+baad|se\s+pehle)\s+konsa\s+"
        r"(mahina|din)(?:\s+aata\s+hai|\s+hota\s+hai)?", low)
    if match:
        months = ("january", "february", "march", "april",
                  "may", "june", "july", "august", "september",
                  "october", "november", "december")
        days = {"somvaar": "Monday", "somvar": "Monday",
                "monday": "Monday", "mangalvaar": "Tuesday",
                "budhvaar": "Wednesday", "guruvaar": "Thursday",
                "shukravar": "Friday", "shukravaar": "Friday",
                "shanivaar": "Saturday", "ravivaar": "Sunday",
                "tuesday": "Tuesday", "wednesday": "Wednesday",
                "thursday": "Thursday", "friday": "Friday",
                "saturday": "Saturday", "sunday": "Sunday"}
        direction = 1 if match.group(2) == "ke baad" else -1
        if match.group(3) == "mahina" \
                and match.group(1) in months:
            return {"command": "cycle_next", "kind": "month",
                    "value": match.group(1),
                    "direction": direction}
        if match.group(3) == "din" and match.group(1) in days:
            return {"command": "cycle_next", "kind": "weekday",
                    "value": days[match.group(1)],
                    "direction": direction}
        return None

    # Units: feet-inch cm and cm feet-inch hote/hoga
    # orders, kilo-pound, km-mile, litre-ml, kilo-gram,
    # speed doori and km-ghante speed, kamra/plot
    # kshetraphal, acre-hectare both orders.
    match = re.fullmatch(
        r"(.+?)\s+(?:feet|ft)\s+(.+?)\s+(?:inch|in)\s+kitne\s+"
        r"cm\s+hote\s+hai"
        r"|(.+?)\s+cm\s+kitne\s+feet\s+inch\s+hoga", low)
    if match:
        if match.group(1) is not None:
            feet, inches = _num(match.group(1)), _num(match.group(2))
            if feet is not None and inches is not None \
                    and feet >= 0 and 0 <= inches < 12:
                return _calc(
                    f"(({feet:g})*12+({inches:g}))*2.54")
            return None
        value = _num(match.group(3))
        if value is not None and value > 0:
            return {"command": "feet_inch", "cm": value}
        return None
    match = re.fullmatch(
        r"(.+?)\s+(?:kilo|kg)\s+kitne\s+pound\s+hote\s+hai"
        r"|(.+?)\s+pound\s+kitne\s+(?:kilo|kg)\s+hoga"
        r"|(.+?)\s+km\s+kitne\s+mile\s+hote\s+hai"
        r"|(.+?)\s+mile\s+kitne\s+km\s+hote\s+hai"
        r"|(.+?)\s+(?:litre|l)\s+kitne\s+ml\s+hote\s+hai"
        r"|(.+?)\s+ml\s+kitne\s+(?:litre|l)\s+hoga"
        r"|(.+?)\s+(?:kilo|kg)\s+kitne\s+gram\s+hote\s+hai"
        r"|(.+?)\s+gram\s+kitne\s+(?:kilo|kg)\s+hoga"
        r"|hectare\s+me(?:in)?\s+(.+?)\s+acre\s+kitna\s+hoga"
        r"|(.+?)\s+acre\s+hectare\s+me(?:in)?\s+kitna\s+hoga",
        low)
    if match:
        groups = match.groups()
        index = next(i for i, g in enumerate(groups)
                     if g is not None)
        value = _num(groups[index])
        if value is None or value < 0:
            return None
        if index in (4, 6):
            return _calc(f"({value:g})*1000")
        if index in (5, 7):
            return _calc(f"({value:g})/1000")
        text = {
            0: f"{value:g} kg to pound",
            1: f"{value:g} pound to kg",
            2: f"{value:g} km to mile",
            3: f"{value:g} mile to km",
            8: f"{value:g} acre to hectare",
            9: f"{value:g} acre to hectare",
        }[index]
        return {"command": "convert", "explicit": True,
                "text": text}
    match = re.fullmatch(
        r"speed\s+(.+?)\s+km\s+per\s+ghanta\s+(.+?)\s+ghante\s+"
        r"doori\s+kitni"
        r"|(.+?)\s+km\s+(.+?)\s+ghante\s+speed\s+kitni\s+hogi"
        r"|kamra\s+(.+?)\s+(?:feet|ft)\s+(.+?)\s+(?:feet|ft)\s+"
        r"kshetraphal\s+kitna"
        r"|plot\s+(.+?)\s+by\s+(.+?)\s+(?:feet|ft)\s+square\s+"
        r"feet\s+kitna\s+hoga", low)
    if match:
        if match.group(1) is not None:
            speed, hours = _num(match.group(1)), _num(match.group(2))
            if speed and hours and speed > 0 and hours > 0:
                return {"command": "sdt_calc",
                        "kind": "distance",
                        "a": speed, "b": hours}
            return None
        if match.group(3) is not None:
            dist, hours = _num(match.group(3)), _num(match.group(4))
            if dist is not None and hours and dist >= 0 \
                    and hours > 0:
                return {"command": "sdt_calc", "kind": "speed",
                        "a": dist, "b": hours}
            return None
        groups = _groups(match)
        a, b = _num(groups[0]), _num(groups[1])
        if a is not None and b is not None and a > 0 and b > 0:
            return {"command": "geometry",
                    "kind": "area_rectangle", "a": a, "b": b}
        return None

    # Text/voice: chhote-akshar badlo, sikka/coin/pasa,
    # random do/chuno orders, greeting sangam orders,
    # timer ke-liye title, alarm lagao title, awaz/volume
    # badhao (honest os_unavailable), dark/light sangam
    # orders, bolna-band/chup stop, mic status, bol-kar
    # jawab spoken replies.
    match = re.fullmatch(
        r"chhote\s+akshar\s+me(?:in)?\s+badlo\s+(.+)"
        r"|random\s+number\s+do\s+(.+?)\s+se\s+(.+?)\s+tak"
        r"|koi\s+number\s+chuno\s+(.+?)\s+se\s+(.+?)\s+ke\s+"
        r"beech", low)
    if match:
        if match.group(1) is not None:
            return {"command": "case_text", "kind": "lowercase",
                    "text": match.group(1).strip()}
        groups = _groups(match)
        lo, hi = _num(groups[0]), _num(groups[1])
        if lo is not None and hi is not None \
                and float(lo).is_integer() \
                and float(hi).is_integer() and lo <= hi:
            return {"command": "random_number",
                    "lo": int(lo), "hi": int(hi)}
        return None
    if low in ("sikka uchhalo heads ya tails",
               "coin toss karo ek baar"):
        return {"command": "coin_flip"}
    if low == "pasa phenko ek baar sangam":
        return {"command": "dice_roll"}
    if low == "namaste sangam kaise ho tum":
        return {"command": "greeting", "kind": "status"}
    if low in ("shubh prabhat sangam", "good evening sangam"):
        return {"command": "greeting", "kind": "hello"}
    if low == "dhanyavaad tumhara sangam":
        return {"command": "greeting", "kind": "thanks"}
    if low == "alvida sangam phir milenge":
        return {"command": "greeting", "kind": "bye"}
    match = re.fullmatch(
        r"timer\s+lagao\s+(.+?)\s+(minute|minutes|min|ghante|"
        r"ghanta|second|seconds)\s+ka\s+(.+?)\s+ke\s+liye"
        r"|(.+?)\s+(minute|minutes|min|ghante|ghanta|second|"
        r"seconds)\s+ka\s+timer\s+lagao\s+(.+?)\s+ke\s+liye",
        low)
    if match:
        groups = _groups(match)
        amount = _fnum(groups[0])
        unit, title = groups[1], groups[2].strip()
        mult = (60 if unit.startswith(("minute", "min"))
                else 3600 if unit.startswith("ghant") else 1)
        if amount is not None and amount > 0 and title:
            seconds = int(round(amount * mult))
            if 1 <= seconds <= 60 * 60 * 24:
                return {"command": "reminder",
                        "title": title[:200],
                        "due": {"kind": "in_seconds",
                                "seconds": seconds},
                        "timer_seconds": seconds}
        return None
    match = re.fullmatch(
        r"alarm\s+(kal|aaj|parso)\s+(subah|dopahar|shaam|sham|"
        r"raat)\s+(\d{1,2})(?::(\d{2}))?\s+baje\s+lagao\s+(.+)",
        low)
    if match:
        hour = int(match.group(3))
        minute = match.group(4)
        title = match.group(5).strip()
        if title.endswith(" hai") and len(title.split()) > 1:
            title = title[:-4].strip()
        if 1 <= hour <= 12 and (minute is None
                                or int(minute) <= 59) and title:
            part = match.group(2)
            hour24 = hour % 12 + (
                12 if part in ("dopahar", "shaam", "sham",
                               "raat") else 0)
            if match.group(1) == "parso":
                due = {"kind": "in_days_at", "days": 2,
                       "hour": hour24,
                       "minute": int(minute or 0)}
            else:
                due = {"kind": "day_at",
                       "day": "tomorrow"
                       if match.group(1) == "kal" else "today",
                       "hour": hour24,
                       "minute": int(minute or 0)}
            return {"command": "reminder",
                    "title": title[:200], "due": due}
        return None
    if low in ("awaz badhao thodi si sangam",
               "volume badha do sangam"):
        return {"command": "os_unavailable"}
    if low == "dark mode lagao abhi sangam":
        return {"command": "theme", "value": "dark"}
    if low == "light mode kar do sangam":
        return {"command": "theme", "value": "light"}
    if low in ("bolna band karo sangam", "chup ho jao sangam"):
        return {"command": "stop"}
    if low == "mic on hai kya sangam":
        return {"command": "listening_status"}
    if low in ("jawab bol kar sunao sangam",
               "bol kar jawab do sangam"):
        return {"command": "spoken_replies", "value": True}
    return None


def _parse_b109_twins(low: str) -> dict[str, Any] | None:  # noqa: PLR0911, PLR0912, PLR0915
    """P51B109-B: fresh sweep twins (everyday money incl.
    simple-interest orders, study, date/time, units,
    text/voice orders) plus dictated-symbol parity
    (kg/L/% forms cleanup writes). Strict whole-message
    shapes; prose and ambiguous forms (live price/
    weather, vessel size, bigha region size, month-days
    unstated, timer-remaining/alarm-cancel with no live
    state, advice) stay unanswered here."""

    def _num(part: str) -> float | None:
        value = _number_value(part.strip())
        if value is None or abs(float(value)) > 10**9:
            return None
        return float(value)

    def _fnum(part: str) -> float | None:
        value = _fraction_phrase_value(part.strip())
        if value is not None:
            return value
        people = {"ek": 1, "do": 2, "teen": 3, "chaar": 4,
                  "paanch": 5, "chhe": 6, "saat": 7,
                  "aath": 8, "nau": 9, "das": 10,
                  "dono": 2, "teeno": 3, "chaaro": 4,
                  "chaaron": 4}
        if part.strip() in people:
            return float(people[part.strip()])
        return _num(part)

    def _calc(expr: str) -> dict[str, Any]:
        return {"command": "calculate", "expression": expr}

    def _pair(first: str | None, second: str | None,
              template: str) -> dict[str, Any] | None:
        a, b = _fnum(first or ""), _fnum(second or "")
        if a is None or b is None or a < 0 or b < 0:
            return None
        return _calc(template.format(a=f"{a:g}", b=f"{b:g}"))

    def _groups(match: re.Match) -> list[str]:
        return [g for g in match.groups() if g is not None]

    # Money: tuition/bus-pass/ott/yoga monthly totals,
    # chai/parking daily, phal weekly, metro office daily,
    # scooter qty-first petrol, dahi litre-roz, bijli
    # saal budget, course saal average, fridge emi,
    # restaurant tip, courier total, taxi both-ways,
    # bus college daily, dinner/paani/hostel/pizza
    # splits, nimbu/notebook/pencil/samosa unit price,
    # salary saal, bachat roz, loan/FD simple interest.
    match = re.fullmatch(
        r"(?:tuition\s+fees|bus\s+pass|ott\s+pack|yoga\s+fees)"
        r"\s+(.+?)\s+mahina\s+(.+?)\s+mahine\s+kul\s+kitna"
        r"|(?:chai|parking(?:\s+charge)?)\s*(?:kharcha\s+)?roz"
        r"\s+(.+?)\s+(.+?)\s+din\s+kul\s+kitna"
        r"|phal\s+(.+?)\s+hafte\s+me(?:in)?\s+(.+?)\s+hafte\s+"
        r"kul\s+kitna"
        r"|metro\s+card\s+(.+?)\s+roz\s+office\s+(.+?)\s+din\s+"
        r"kul\s+kitna"
        r"|bus\s+bhada\s+(.+?)\s+roz\s+college\s+(.+?)\s+din\s+"
        r"kul\s+kitna"
        r"|bachat\s+roz\s+(.+?)\s+(.+?)\s+din\s+kul\s+kitna",
        low)
    if match:
        groups = _groups(match)
        return _pair(groups[0], groups[1], "({a})*({b})")
    match = re.fullmatch(
        r"scooter\s+petrol\s+(.+?)\s+(?:litre|l)\s+(.+?)\s+"
        r"(?:litre|l)\s+kul\s+paisa"
        r"|dahi\s+(.+?)\s+(?:litre|l)\s+roz\s+(.+?)\s+"
        r"(?:litre|l)\s+(.+?)\s+din\s+kul\s+kitna"
        r"|bijli\s+kharcha\s+(.+?)\s+mahina\s+saal\s+ka\s+"
        r"budget\s+kitna"
        r"|course\s+fees\s+(.+?)\s+saal\s+mahina\s+average\s+"
        r"kitna"
        r"|salary\s+(.+?)\s+mahina\s+saal\s+kul\s+kitna"
        r"|fridge\s+(.+?)\s+(.+?)\s+mahine\s+emi\s+har\s+"
        r"mahina\s+kitna", low)
    if match:
        if match.group(1) is not None:
            return _pair(match.group(2), match.group(1),
                         "({a})*({b})")
        if match.group(3) is not None:
            values = [_fnum(match.group(i)) for i in (3, 4, 5)]
            if all(v is not None and v >= 0 for v in values):
                price, qty, days = values
                return _calc(f"({price:g})*({qty:g})*({days:g})")
            return None
        for index, template in ((6, "({a})*12"), (7, "({a})/12"),
                                (8, "({a})*12")):
            if match.group(index) is not None:
                amount = _num(match.group(index))
                return (_calc(template.format(a=f"{amount:g}"))
                        if amount is not None and amount >= 0
                        else None)
        a, b = _num(match.group(9)), _fnum(match.group(10))
        if a is not None and b and a >= 0 and b > 0:
            return _calc(f"({a:g})/({b:g})")
        return None
    match = re.fullmatch(
        r"restaurant\s+bill\s+(.+?)\s+tip\s+(.+?)\s*"
        r"(?:percent|%)\s+kul\s+dena\s+kitna"
        r"|courier\s+charge\s+(.+?)\s+parcel\s+(.+?)\s+kul\s+"
        r"kitna\s+hua"
        r"|taxi\s+bhada\s+(.+?)\s+aana\s+jaana\s+dono\s+kul\s+"
        r"kitna"
        r"|loan\s+(.+?)\s+byaaj\s+(.+?)\s*(?:percent|%)\s+saal"
        r"\s+ka\s+byaaj\s+kitna"
        r"|fixed\s+deposit\s+(.+?)\s+byaaj\s+(.+?)\s*"
        r"(?:percent|%)\s+(.+?)\s+saal\s+kul\s+byaaj\s+kitna",
        low)
    if match:
        if match.group(1) is not None:
            return _pair(match.group(1), match.group(2),
                         "({a})+(({b}/100)*({a}))")
        if match.group(3) is not None:
            return _pair(match.group(3), match.group(4),
                         "({a})+({b})")
        if match.group(5) is not None:
            amount = _num(match.group(5))
            return (_calc(f"({amount:g})*2")
                    if amount is not None and amount >= 0
                    else None)
        if match.group(6) is not None:
            return _pair(match.group(6), match.group(7),
                         "({a})*({b}/100)")
        values = [_fnum(match.group(i)) for i in (8, 9, 10)]
        if all(v is not None and v >= 0 for v in values):
            principal, rate, years = values
            return _calc(f"({principal:g})*({rate:g}/100)"
                         f"*({years:g})")
        return None
    match = re.fullmatch(
        r"dinner\s+kharcha\s+(.+?)\s+(.+?)\s+dost\s+har\s+ek\s+"
        r"hissa\s+kitna"
        r"|paani\s+bill\s+(.+?)\s+(.+?)\s+bhai\s+barabar\s+"
        r"hissa\s+kitna"
        r"|hostel\s+kiraya\s+(.+?)\s+(.+?)\s+dost\s+hissa\s+"
        r"kitna\s+kitna"
        r"|(.+?)\s+dost\s+pizza\s+(.+?)\s+barabar\s+baanto\s+"
        r"har\s+ek\s+kitna", low)
    if match:
        if match.group(7) is not None:
            amount = _num(match.group(8))
            people = _fnum(match.group(7))
        else:
            groups = _groups(match)
            amount, people = _num(groups[0]), _fnum(groups[1])
        if amount is not None and people and amount >= 0 \
                and float(people).is_integer() and people > 0:
            return {"command": "divided_among",
                    "amount": amount, "people": int(people)}
        return None
    match = re.fullmatch(
        r"nimbu\s+(.+?)\s+rupaye\s+ek\s+(.+?)\s+nimbu\s+kitna"
        r"\s+paisa"
        r"|notebook\s+(.+?)\s+ki\s+(.+?)\s+notebook\s+kul\s+"
        r"kitna"
        r"|pencil\s+(.+?)\s+ka\s+(.+?)\s+pencil\s+kitna\s+"
        r"paisa\s+hua"
        r"|samosa\s+(.+?)\s+ka\s+ek\s+(.+?)\s+samosa\s+kul\s+"
        r"kitna", low)
    if match:
        groups = _groups(match)
        return _pair(groups[0], groups[1], "({a})*({b})")

    # Study: bhajya number-first, gunankhand number-first,
    # decimal-to-bhinn, dasamlav badlo order, roman ank
    # kya-hoga, roman matlab, trig maan/value without
    # degree, kshetraphal without kitna, table batao.
    match = re.fullmatch(
        r"(.+?)\s+bhajya\s+sankhya\s+hai\s+kya"
        r"|(.+?)\s+ke\s+gunankhand\s+nikalo"
        r"|table\s+batao\s+(.+?)\s+ka", low)
    if match:
        if match.group(3) is not None:
            value = _num(match.group(3))
            if value is not None and float(value).is_integer() \
                    and 1 <= value <= 1000:
                return {"command": "times_table",
                        "value": int(value)}
            return None
        value = _num(match.group(1) or match.group(2))
        if value is not None and float(value).is_integer() \
                and 0 <= value <= 10**7:
            if match.group(1) is not None:
                return {"command": "prime_check",
                        "kind": "composite", "value": int(value)}
            if value >= 1:
                return {"command": "factors", "value": int(value)}
        return None
    match = re.fullmatch(
        r"(-?\d+(?:\.\d+)?)\s+ko\s+bhinn\s+me(?:in)?\s+badlo"
        r"|dasamlav\s+badlo\s+(\d+)\s*/\s*(\d+)\s+ko", low)
    if match:
        if match.group(1) is not None:
            from fractions import Fraction  # noqa: PLC0415
            frac = Fraction(match.group(1)).limit_denominator(
                10000)
            return {"command": "simplify", "kind": "fraction",
                    "a": frac.numerator, "b": frac.denominator}
        if int(match.group(3)) == 0:
            return None
        return _calc(f"({match.group(2)})/({match.group(3)})")
    match = re.fullmatch(
        r"roman\s+ank\s+(.+?)\s+kya\s+hoga"
        r"|([ivxlcdm]+)\s+ka\s+matlab\s+number\s+kitna"
        r"|(sin|cos|tan)\s+(.+?)\s+(?:ka\s+maan|value)\s+kitna",
        low)
    if match:
        if match.group(1) is not None:
            value = _num(match.group(1))
            if value is not None and float(value).is_integer() \
                    and 1 <= value <= 3999:
                return {"command": "roman", "value": int(value)}
            return None
        if match.group(2) is not None:
            return {"command": "roman_value",
                    "text": match.group(2).upper()}
        value = _num(match.group(4))
        if value is not None and -3600 <= value <= 3600:
            return {"command": "trig", "kind": match.group(3),
                    "degrees": value}
        return None
    match = re.fullmatch(
        r"trikon\s+kshetraphal\s+aadhar\s+(.+?)\s+unchai\s+(.+?)"
        r"|varg\s+kshetraphal\s+bhuja\s+(.+?)"
        r"|ayat\s+kshetraphal\s+lambai\s+(.+?)\s+chaudai\s+(.+?)",
        low)
    if match:
        if match.group(1) is not None:
            kind = "area_triangle"
            a, b = _num(match.group(1)), _num(match.group(2))
        elif match.group(3) is not None:
            kind, a, b = "area_square", _num(match.group(3)), None
        else:
            kind = "area_rectangle"
            a, b = _num(match.group(4)), _num(match.group(5))
        # P51B112-B: a two-side kind with an unparsed side
        # (b None) answered with a missing side; refuse so
        # a later strict shape can answer truly.
        if a is not None and a > 0 and (
                b is not None and b > 0
                or kind in ("area_square", "circumference")):
            return {"command": "geometry", "kind": kind,
                    "a": a, "b": b}
        return None

    # Date/time: parso din batao, date-aur-din, calendar
    # facts hain order, duration splits without honge,
    # kaam span tak order, cycle tha order, february din
    # without the, abhi time.
    _dates = {"parso konsa din batao": 2,
              "aaj date aur din batao": 0}
    if low in _dates:
        return {"command": "date",
                "offset_days": _dates[low]}
    if low == "abhi time batao":
        return {"command": "time"}
    _facts = {"hafte me kitne din hote hain": "week_days",
              "saal me kitne hafte hote hain": "year_weeks",
              "saal me kitne mahine hote hain": "year_months"}
    if low in _facts:
        return {"command": "calendar_fact",
                "kind": _facts[low]}
    match = re.fullmatch(
        r"(.+?)\s+minute\s+kitne\s+ghante\s+minute"
        r"|(.+?)\s+second\s+kitne\s+minute\s+second", low)
    if match:
        value = _num(match.group(1) or match.group(2))
        if value is not None and float(value).is_integer() \
                and value >= 0:
            return {"command": "duration_split",
                    "kind": "minute" if match.group(1)
                    else "second",
                    "value": int(value)}
        return None
    match = re.fullmatch(
        r"(subah|dopahar|shaam|sham|raat)\s+(\d{1,2})\s+se\s+"
        r"(subah|dopahar|shaam|sham|raat)\s+(\d{1,2})\s+tak\s+"
        r"kitne\s+ghante\s+kaam"
        r"|february\s+(\d{4})\s+me(?:in)?\s+kitne\s+din", low)
    if match:
        if match.group(5) is not None:
            return {"command": "month_days",
                    "month": "february",
                    "year": int(match.group(5))}
        part = {"subah": 0, "dopahar": 12, "shaam": 12,
                "sham": 12, "raat": 12}
        start_h, end_h = int(match.group(2)), int(match.group(4))
        if 1 <= start_h <= 12 and 1 <= end_h <= 12:
            return {"command": "time_diff",
                    "start": (start_h % 12
                              + part[match.group(1)]) * 60,
                    "end": (end_h % 12
                            + part[match.group(3)]) * 60}
        return None
    match = re.fullmatch(
        r"([a-z]+)\s+(ke\s+baad|se\s+pehle)\s+konsa\s+"
        r"(mahina|din)\s+tha", low)
    if match:
        months = ("january", "february", "march", "april",
                  "may", "june", "july", "august", "september",
                  "october", "november", "december")
        days = {"somvaar": "Monday", "somvar": "Monday",
                "monday": "Monday", "mangalvaar": "Tuesday",
                "budhvaar": "Wednesday", "guruvaar": "Thursday",
                "shukravar": "Friday", "shukravaar": "Friday",
                "shanivaar": "Saturday", "ravivaar": "Sunday",
                "tuesday": "Tuesday", "wednesday": "Wednesday",
                "thursday": "Thursday", "friday": "Friday",
                "saturday": "Saturday", "sunday": "Sunday"}
        direction = 1 if match.group(2) == "ke baad" else -1
        if match.group(3) == "mahina" \
                and match.group(1) in months:
            return {"command": "cycle_next", "kind": "month",
                    "value": match.group(1),
                    "direction": direction}
        if match.group(3) == "din" and match.group(1) in days:
            return {"command": "cycle_next", "kind": "weekday",
                    "value": days[match.group(1)],
                    "direction": direction}
        return None

    # Units: me-kitna/hote orders, speed without per,
    # doori-samay speed, kamra/plot kshetraphal order,
    # hectare-to-acre order.
    match = re.fullmatch(
        r"(.+?)\s+(?:feet|ft)\s+(.+?)\s+(?:inch|in)\s+cm\s+"
        r"me(?:in)?\s+kitne\s+hote"
        r"|(.+?)\s+cm\s+feet\s+inch\s+me(?:in)?\s+kitna\s+hoga",
        low)
    if match:
        if match.group(1) is not None:
            feet, inches = _num(match.group(1)), _num(
                match.group(2))
            if feet is not None and inches is not None \
                    and feet >= 0 and 0 <= inches < 12:
                return _calc(
                    f"(({feet:g})*12+({inches:g}))*2.54")
            return None
        value = _num(match.group(3))
        if value is not None and value > 0:
            return {"command": "feet_inch", "cm": value}
        return None
    match = re.fullmatch(
        r"(.+?)\s+(?:kilo|kg)\s+pound\s+me(?:in)?\s+kitna\s+hoga"
        r"|(.+?)\s+pound\s+(?:kilo|kg)\s+me(?:in)?\s+kitna\s+hoga"
        r"|(.+?)\s+km\s+mile\s+me(?:in)?\s+kitna\s+hoga"
        r"|(.+?)\s+mile\s+km\s+me(?:in)?\s+kitna\s+hoga"
        r"|(.+?)\s+(?:litre|l)\s+ml\s+me(?:in)?\s+kitna\s+hoga"
        r"|(.+?)\s+(?:gram|g)\s+(?:kilo|kg)\s+me(?:in)?\s+kitna\s+hoga"
        r"|(.+?)\s+hectare\s+acre\s+me(?:in)?\s+kitna\s+hoga",
        low)
    if match:
        groups = match.groups()
        index = next(i for i, g in enumerate(groups)
                     if g is not None)
        value = _num(groups[index])
        if value is None or value < 0:
            return None
        if index == 4:
            return _calc(f"({value:g})*1000")
        if index == 5:
            return _calc(f"({value:g})/1000")
        text = {
            0: f"{value:g} kg to pound",
            1: f"{value:g} pound to kg",
            2: f"{value:g} km to mile",
            3: f"{value:g} mile to km",
            6: f"{value:g} hectare to acre",
        }[index]
        return {"command": "convert", "explicit": True,
                "text": text}
    match = re.fullmatch(
        r"speed\s+(.+?)\s+km\s+ghante\s+(.+?)\s+ghante\s+doori"
        r"\s+kitni"
        r"|doori\s+(.+?)\s+km\s+samay\s+(.+?)\s+ghante\s+speed"
        r"\s+kitni"
        r"|(?:kamra|plot)\s+kshetraphal\s+(.+?)\s+(?:feet|ft)"
        r"\s+(.+?)\s+(?:feet|ft)", low)
    if match:
        if match.group(1) is not None:
            speed, hours = _num(match.group(1)), _num(
                match.group(2))
            if speed and hours and speed > 0 and hours > 0:
                return {"command": "sdt_calc",
                        "kind": "distance",
                        "a": speed, "b": hours}
            return None
        if match.group(3) is not None:
            dist, hours = _num(match.group(3)), _num(
                match.group(4))
            if dist is not None and hours and dist >= 0 \
                    and hours > 0:
                return {"command": "sdt_calc", "kind": "speed",
                        "a": dist, "b": hours}
            return None
        a, b = _num(match.group(5)), _num(match.group(6))
        if a is not None and b is not None and a > 0 and b > 0:
            return {"command": "geometry",
                    "kind": "area_rectangle", "a": a, "b": b}
        return None

    # Text/voice: pasa sangam, ek number chuno, namaste
    # kaise-ho, alvida bare, timer title-first orders,
    # alarm lagao order, awaz badhao bare, dark/light
    # karo sangam, bolna-band bare, mic bare.
    if low == "pasa phenko sangam":
        return {"command": "dice_roll"}
    if low == "namaste kaise ho sangam":
        return {"command": "greeting", "kind": "status"}
    if low == "alvida sangam":
        return {"command": "greeting", "kind": "bye"}
    if low == "awaz badhao sangam":
        return {"command": "os_unavailable"}
    if low == "dark mode karo sangam":
        return {"command": "theme", "value": "dark"}
    if low == "light mode karo sangam":
        return {"command": "theme", "value": "light"}
    if low == "bolna band karo":
        return {"command": "stop"}
    if low == "mic on hai kya":
        return {"command": "listening_status"}
    match = re.fullmatch(
        r"ek\s+number\s+chuno\s+(.+?)\s+se\s+(.+?)", low)
    if match:
        lo, hi = _num(match.group(1)), _num(match.group(2))
        if lo is not None and hi is not None \
                and float(lo).is_integer() \
                and float(hi).is_integer() and lo <= hi:
            return {"command": "random_number",
                    "lo": int(lo), "hi": int(hi)}
        return None
    match = re.fullmatch(
        r"(.+?)\s+(minute|minutes|min|ghante|ghanta|second|"
        r"seconds)\s+timer\s+lagao\s+(.+?)\s+ke\s+liye"
        r"|(.+?)\s+ke\s+liye\s+(.+?)\s+(minute|minutes|min|"
        r"ghante|ghanta|second|seconds)\s+timer\s+lagao", low)
    if match:
        if match.group(1) is not None:
            amount_raw, unit = match.group(1), match.group(2)
            title = match.group(3).strip()
        else:
            title = match.group(4).strip()
            amount_raw, unit = match.group(5), match.group(6)
        amount = _fnum(amount_raw)
        mult = (60 if unit.startswith(("minute", "min"))
                else 3600 if unit.startswith("ghant") else 1)
        if amount is not None and amount > 0 and title:
            seconds = int(round(amount * mult))
            if 1 <= seconds <= 60 * 60 * 24:
                return {"command": "reminder",
                        "title": title[:200],
                        "due": {"kind": "in_seconds",
                                "seconds": seconds},
                        "timer_seconds": seconds}
        return None
    match = re.fullmatch(
        r"alarm\s+lagao\s+(kal|aaj|parso)\s+"
        r"(subah|dopahar|shaam|sham|raat)\s+(\d{1,2})"
        r"(?::(\d{2}))?\s+baje\s+(.+)", low)
    if match:
        hour = int(match.group(3))
        minute = match.group(4)
        title = match.group(5).strip()
        if title.endswith(" hai") and len(title.split()) > 1:
            title = title[:-4].strip()
        if 1 <= hour <= 12 and (minute is None
                                or int(minute) <= 59) and title:
            part = match.group(2)
            hour24 = hour % 12 + (
                12 if part in ("dopahar", "shaam", "sham",
                               "raat") else 0)
            if match.group(1) == "parso":
                due = {"kind": "in_days_at", "days": 2,
                       "hour": hour24,
                       "minute": int(minute or 0)}
            else:
                due = {"kind": "day_at",
                       "day": "tomorrow"
                       if match.group(1) == "kal" else "today",
                       "hour": hour24,
                       "minute": int(minute or 0)}
            return {"command": "reminder",
                    "title": title[:200], "due": due}
        return None
    return None


def _parse_b110_twins(low: str) -> dict[str, Any] | None:  # noqa: PLR0911, PLR0912, PLR0915
    """P51B110-B: fresh sweep twins (everyday money, study,
    date/time, units, text/voice orders) plus dictated
    %/L parity. Strict whole-message shapes; prose/live/
    ambiguous forms (live score/price/weather, medical
    advice, vessel/handful size, month-weeks, gana/joke
    prose, naam-yaad) stay unanswered here."""

    def _num(part: str) -> float | None:
        value = _number_value(part.strip())
        if value is None or abs(float(value)) > 10**9:
            return None
        return float(value)

    def _fnum(part: str) -> float | None:
        value = _fraction_phrase_value(part.strip())
        if value is not None:
            return value
        people = {"ek": 1, "do": 2, "teen": 3, "chaar": 4,
                  "paanch": 5, "chhe": 6, "saat": 7,
                  "aath": 8, "nau": 9, "das": 10,
                  "dono": 2, "teeno": 3, "chaaro": 4,
                  "chaaron": 4}
        if part.strip() in people:
            return float(people[part.strip()])
        return _num(part)

    def _calc(expr: str) -> dict[str, Any]:
        return {"command": "calculate", "expression": expr}

    def _pair(first: str | None, second: str | None,
              template: str) -> dict[str, Any] | None:
        a, b = _fnum(first or ""), _fnum(second or "")
        if a is None or b is None or a < 0 or b < 0:
            return None
        return _calc(template.format(a=f"{a:g}", b=f"{b:g}"))

    def _groups(match: re.Match) -> list[str]:
        return [g for g in match.groups() if g is not None]

    # Money: library/mobile/internet mahina, sabzi/auto/
    # akhbaar roz, gas/train/movie/ande/tanker/unit-price
    # counts, bijli unit-rate, parking ghanta, hotel roz,
    # dhaba thali, kilo/litre price-first (dictated L/kg).
    match = re.fullmatch(
        r"(?:library\s+membership)\s+(.+?)\s+mahina\s+(.+?)\s+"
        r"mahine\s+kul\s+kitna"
        r"|mobile\s+recharge\s+(.+?)\s+mahina\s+saal\s+kul\s+kitna"
        r"|internet\s+bill\s+(.+?)\s+mahina\s+(.+?)\s+mahine\s+"
        r"total\s+batao"
        r"|bai\s+salary\s+(.+?)\s+mahina\s+saal\s+kul\s+kitna",
        low)
    if match:
        if match.group(3) is not None:
            amount = _num(match.group(3))
            return (_calc(f"({amount:g})*12")
                    if amount is not None and amount >= 0
                    else None)
        if match.group(6) is not None:
            amount = _num(match.group(6))
            return (_calc(f"({amount:g})*12")
                    if amount is not None and amount >= 0
                    else None)
        groups = _groups(match)
        return _pair(groups[0], groups[1], "({a})*({b})")
    match = re.fullmatch(
        r"sabzi\s+kharcha\s+roz\s+(.+?)\s+(.+?)\s+din\s+kul\s+kitna"
        r"|auto\s+bhada\s+roz\s+(.+?)\s+school\s+(.+?)\s+din\s+"
        r"kul\s+kitna"
        r"|akhbaar\s+(.+?)\s+roz\s+(.+?)\s+din\s+kul\s+kitna"
        r"|hotel\s+kamra\s+(.+?)\s+roz\s+(.+?)\s+din\s+kul\s+kitna"
        r"|parking\s+(.+?)\s+ghanta\s+(.+?)\s+ghante\s+kul\s+kitna",
        low)
    if match:
        groups = _groups(match)
        return _pair(groups[0], groups[1], "({a})*({b})")
    match = re.fullmatch(
        r"gas\s+cylinder\s+(.+?)\s+ka\s+(.+?)\s+cylinder\s+kul\s+"
        r"kitna"
        r"|train\s+ticket\s+(.+?)\s+ek\s+(.+?)\s+ticket\s+kul\s+kitna"
        r"|movie\s+ticket\s+(.+?)\s+ka\s+(.+?)\s+dost\s+kul\s+kitna"
        r"\s+hua"
        r"|paani\s+tanker\s+(.+?)\s+ka\s+(.+?)\s+tanker\s+kul\s+kitna"
        r"|ande\s+(.+?)\s+dozen\s+(.+?)\s+dozen\s+kul\s+kitna"
        r"|bijli\s+unit\s+(.+?)\s+rate\s+(.+?)\s+unit\s+kul\s+bill\s+"
        r"kitna"
        r"|dhaba\s+khana\s+(.+?)\s+thali\s+(.+?)\s+thali\s+kul\s+kitna"
        r"|maggi\s+(.+?)\s+ka\s+ek\s+(.+?)\s+maggi\s+kul\s+kitna"
        r"|pen\s+(.+?)\s+ka\s+(.+?)\s+pen\s+kul\s+paisa\s+kitna"
        r"|copy\s+(.+?)\s+ki\s+(.+?)\s+copy\s+kul\s+kitna\s+hua",
        low)
    if match:
        groups = _groups(match)
        return _pair(groups[0], groups[1], "({a})*({b})")
    match = re.fullmatch(
        r"atta\s+(.+?)\s+(?:kilo|kg)\s+(.+?)\s+(?:kilo|kg)\s+kul\s+"
        r"paisa\s+kitna"
        r"|chini\s+(.+?)\s+(?:kilo|kg)\s+(.+?)\s+(?:kilo|kg)\s+kul\s+"
        r"kitna\s+hua"
        r"|chai\s+patti\s+(.+?)\s+(?:kilo|kg)\s+(.+?)\s+(?:kilo|kg)\s+"
        r"kitna\s+paisa"
        r"|tel\s+(.+?)\s+(?:litre|l)\s+(.+?)\s+(?:litre|l)\s+kul\s+"
        r"kitna\s+dena"
        r"|petrol\s+(.+?)\s+(?:litre|l)\s+(.+?)\s+(?:litre|l)\s+"
        r"bharwaya\s+kul\s+kitna"
        r"|diesel\s+(.+?)\s+(?:litre|l)\s+(.+?)\s+(?:litre|l)\s+kul\s+"
        r"paisa\s+kitna", low)
    if match:
        groups = _groups(match)
        return _pair(groups[0], groups[1], "({a})*({b})")
    # Splits, discount/chhoot (dictated %), kist/emi,
    # byaaj mahina + bank-jama saal, fees saal-mahina,
    # mileage, aana-jaana/dono-taraf.
    match = re.fullmatch(
        r"gift\s+(.+?)\s+ka\s+(.+?)\s+dost\s+barabar\s+hissa\s+kitna"
        r"|kamra\s+kiraya\s+(.+?)\s+(.+?)\s+roommate\s+barabar\s+"
        r"hissa\s+kitna", low)
    if match:
        groups = _groups(match)
        amount, people = _num(groups[0]), _fnum(groups[1])
        if amount is not None and people and amount >= 0 \
                and float(people).is_integer() and people > 0:
            return {"command": "divided_among",
                    "amount": amount, "people": int(people)}
        return None
    match = re.fullmatch(
        r"shirt\s+(.+?)\s+discount\s+(.+?)\s*(?:percent|%)\s+dena\s+"
        r"kitna"
        r"|jute\s+(.+?)\s+par\s+(.+?)\s*(?:percent|%)\s+chhoot\s+ke\s+"
        r"baad\s+kitna"
        r"|mobile\s+(.+?)\s+(.+?)\s+mahine\s+kist\s+har\s+mahina\s+"
        r"kitna"
        r"|laptop\s+(.+?)\s+(.+?)\s+mahine\s+emi\s+mahina\s+kitna\s+"
        r"padega"
        r"|udhaar\s+(.+?)\s+byaaj\s+(.+?)\s*(?:percent|%)\s+mahina\s+"
        r"byaaj\s+kitna", low)
    if match:
        if match.group(1) is not None or match.group(3) is not None:
            groups = _groups(match)
            return _pair(groups[0], groups[1],
                         "({a})-(({b}/100)*({a}))")
        if match.group(9) is not None:
            return _pair(match.group(9), match.group(10),
                         "({a})*({b}/100)/12")
        groups = _groups(match)
        a, b = _num(groups[0]), _fnum(groups[1])
        if a is not None and b and a >= 0 and b > 0:
            return _calc(f"({a:g})/({b:g})")
        return None
    match = re.fullmatch(
        r"bank\s+jama\s+(.+?)\s+byaaj\s+(.+?)\s*(?:percent|%)\s+"
        r"(.+?)\s+saal\s+kul\s+byaaj\s+kitna"
        r"|(?:school|hostel)\s+fees\s+(.+?)\s+saal\s+mahina\s+"
        r"(?:hisaab\s+kitna|kitna\s+padega)"
        r"|car\s+petrol\s+(.+?)\s+(?:litre|l)\s+(.+?)\s+km\s+chali\s+"
        r"mileage\s+kitna"
        r"|rickshaw\s+bhada\s+(.+?)\s+aana\s+jaana\s+kul\s+kitna"
        r"|cab\s+bhada\s+(.+?)\s+ek\s+taraf\s+dono\s+taraf\s+kul\s+"
        r"kitna", low)
    if match:
        if match.group(1) is not None:
            values = [_fnum(match.group(i)) for i in (1, 2, 3)]
            if all(v is not None and v >= 0 for v in values):
                principal, rate, years = values
                return _calc(f"({principal:g})*({rate:g}/100)"
                             f"*({years:g})")
            return None
        if match.group(4) is not None:
            amount = _num(match.group(4))
            return (_calc(f"({amount:g})/12")
                    if amount is not None and amount >= 0
                    else None)
        if match.group(5) is not None:
            fuel, dist = _fnum(match.group(5)), _num(
                match.group(6))
            if fuel and dist is not None and fuel > 0 \
                    and dist >= 0:
                return {"command": "mileage_calc",
                        "distance": dist, "fuel": fuel}
            return None
        amount = _num(match.group(7) or match.group(8))
        return (_calc(f"({amount:g})*2")
                if amount is not None and amount >= 0 else None)

    # Study: mahattam/laghuttam, abhajya, marks percent
    # bana, average nikalo order, trikon teesra kon,
    # vritt/varg/ayat/ghana geometry, x equations,
    # bhinn/decimal percent, roman matlab hai, cos degree
    # value, table sunao/pahada batao sangam.
    match = re.fullmatch(
        r"(.+?)\s+aur\s+(.+?)\s+ka\s+mahattam\s+samapvartak\s+kitna"
        r"|(.+?)\s+aur\s+(.+?)\s+ka\s+laghuttam\s+samapvartya\s+kitna"
        r"|(.+?)\s+abhajya\s+sankhya\s+hai\s+kya", low)
    if match:
        if match.group(5) is not None:
            value = _num(match.group(5))
            if value is not None and float(value).is_integer() \
                    and 0 <= value <= 10**7:
                return {"command": "prime_check",
                        "value": int(value)}
            return None
        kind = "gcd" if match.group(1) is not None else "lcm"
        groups = _groups(match)
        a, b = _num(groups[0]), _num(groups[1])
        if a is not None and b is not None \
                and float(a).is_integer() \
                and float(b).is_integer() and a > 0 and b > 0:
            return {"command": "gcd_lcm", "kind": kind,
                    "a": int(a), "b": int(b)}
        return None
    match = re.fullmatch(
        r"marks\s+(.+?)\s+kul\s+(.+?)\s+percent\s+kitna\s+bana"
        r"|average\s+nikalo\s+([0-9][0-9 ]*?)\s+ka"
        r"|trikon\s+ke\s+kon\s+(.+?)\s+(.+?)\s+teesra\s+kon\s+kitna",
        low)
    if match:
        if match.group(1) is not None:
            got, total = _num(match.group(1)), _num(
                match.group(2))
            if got is not None and total and got >= 0 \
                    and total > 0:
                return {"command": "marks_percent",
                        "got": got, "total": total}
            return None
        if match.group(3) is not None:
            values = [float(v) for v in match.group(3).split()]
            if 2 <= len(values) <= 20:
                joined = "+".join(f"({v:g})" for v in values)
                return _calc(f"({joined})/{len(values)}")
            return None
        return _pair(match.group(4), match.group(5),
                     "180-({a})-({b})")
    match = re.fullmatch(
        r"vritt\s+paridhi\s+trijya\s+(.+?)\s+kitni\s+hogi"
        r"|vritt\s+kshetraphal\s+trijya\s+(.+?)\s+kitna\s+hoga"
        r"|varg\s+parimap\s+bhuja\s+(.+?)\s+kitna\s+hoga"
        r"|ayat\s+parimap\s+lambai\s+(.+?)\s+chaudai\s+(.+?)\s+kitna"
        r"|ghana\s+aaytan\s+bhuja\s+(.+?)\s+kitna\s+hoga", low)
    if match:
        kinds = {1: "circumference", 2: "area_circle",
                 3: "perimeter_square", 6: "volume_cube"}
        for index, kind in kinds.items():
            if match.group(index) is not None:
                value = _num(match.group(index))
                if value is not None and value > 0:
                    return {"command": "geometry", "kind": kind,
                            "a": value, "b": None}
                return None
        a, b = _num(match.group(4)), _num(match.group(5))
        if a is not None and b is not None and a > 0 and b > 0:
            return {"command": "geometry",
                    "kind": "perimeter_rectangle", "a": a, "b": b}
        return None
    match = re.fullmatch(
        r"(.+?)x\s+barabar\s+(.+?)\s+x\s+kitna\s+hoga"
        r"|x\s+jod\s+(.+?)\s+barabar\s+(.+?)\s+x\s+kitna"
        r"|bhinn\s+(\d+)\s*/\s*(\d+)\s+ko\s+percent\s+me(?:in)?\s+badlo"
        r"|(\d+(?:\.\d+)?)\s+ko\s+percent\s+me(?:in)?\s+badlo\s+sangam"
        r"|([ivxlcdm]+)\s+ka\s+matlab\s+number\s+kitna\s+hai"
        r"|(sin|cos|tan)\s+(.+?)\s+degree\s+value\s+kitna\s+hoga"
        r"|table\s+sunao\s+(.+?)\s+ka\s+sangam"
        r"|(.+?)\s+ka\s+pahada\s+batao\s+sangam", low)
    if match:
        if match.group(1) is not None:
            return _pair(match.group(2), match.group(1),
                         "({a})/({b})")
        if match.group(3) is not None:
            return _pair(match.group(4), match.group(3),
                         "({a})-({b})")
        if match.group(5) is not None:
            if int(match.group(6)) == 0:
                return None
            return {"command": "fraction_calc", "kind": "percent",
                    "a": int(match.group(5)),
                    "b": int(match.group(6))}
        if match.group(7) is not None:
            return _calc(f"({match.group(7)})*100")
        if match.group(8) is not None:
            return {"command": "roman_value",
                    "text": match.group(8).upper()}
        if match.group(9) is not None:
            value = _num(match.group(10))
            if value is not None and -3600 <= value <= 3600:
                return {"command": "trig", "kind": match.group(9),
                        "degrees": value}
            return None
        value = _num(match.group(11) or match.group(12))
        if value is not None and float(value).is_integer() \
                and 1 <= value <= 1000:
            return {"command": "times_table", "value": int(value)}
        return None

    # Date/time: kal din, janm-saal umar hogi, minute
    # ghante hue, leap sangam, mahina din hote, span
    # hue/sone, samay/date sangam orders, calendar facts
    # hafte-ghante/saal-din (leap stated), din-hafte.
    _dates = {"kal konsa din hoga sangam": 1,
              "aaj ki date kya hai sangam": 0,
              "parso date kya hogi batao": 2}
    if low in _dates:
        return {"command": "date", "offset_days": _dates[low]}
    if low == "abhi samay kya hai sangam":
        return {"command": "time"}
    _facts = {"hafte me kitne ghante hote hain": "week_hours",
              "saal me kitne din hote hain sangam": "year_days"}
    if low in _facts:
        return {"command": "calendar_fact", "kind": _facts[low]}
    match = re.fullmatch(
        r"janm\s+saal\s+(\d{4})\s+umar\s+kitni\s+hogi\s+abhi"
        r"|(\d{4})\s+leap\s+year\s+hai\s+kya\s+sangam"
        r"|([a-z]+)\s+(?:mahine\s+)?me(?:in)?\s+kitne\s+din\s+hote\s+"
        r"hain(?:\s+sangam)?"
        r"|(.+?)\s+minute\s+kitne\s+ghante\s+hue\s+batao"
        r"|(.+?)\s+din\s+kitne\s+hafte\s+hue\s+batao", low)
    if match:
        if match.group(1) is not None:
            return {"command": "age_year",
                    "year": int(match.group(1))}
        if match.group(2) is not None:
            return {"command": "leap_year",
                    "year": int(match.group(2))}
        if match.group(3) is not None:
            months = ("january", "february", "march", "april",
                      "may", "june", "july", "august",
                      "september", "october", "november",
                      "december")
            if match.group(3) in months:
                return {"command": "month_days",
                        "month": match.group(3), "year": None}
            return None
        if match.group(4) is not None:
            value = _num(match.group(4))
            if value is not None and float(value).is_integer() \
                    and value >= 0:
                return {"command": "duration_split",
                        "kind": "minute", "value": int(value)}
            return None
        value = _num(match.group(5))
        if value is not None and value >= 0:
            return _calc(f"({value:g})/7")
        return None
    match = re.fullmatch(
        r"(subah|dopahar|shaam|sham|raat)\s+(\d{1,2})\s+se\s+"
        r"(subah|dopahar|shaam|sham|raat)\s+(\d{1,2})\s+tak\s+"
        r"kitne\s+ghante\s+(?:hue|sone)", low)
    if match:
        part = {"subah": 0, "dopahar": 12, "shaam": 12,
                "sham": 12, "raat": 12}
        start_h, end_h = int(match.group(2)), int(match.group(4))
        if 1 <= start_h <= 12 and 1 <= end_h <= 12:
            return {"command": "time_diff",
                    "start": (start_h % 12
                              + part[match.group(1)]) * 60,
                    "end": (end_h % 12
                            + part[match.group(3)]) * 60}
        return None

    # Units: me-kitna/hote exact-factor orders (inch/cm,
    # cm/meter, meter/feet, ton/kilo, ml/litre, dozen/
    # piece, km/meter, feet/inch, acre/square-feet,
    # hectare/square-meter, kilo/gram), speed minute
    # doori, doori-speed samay, kamra/plot lambai order.
    match = re.fullmatch(
        r"(.+?)\s+inch\s+cm\s+me(?:in)?\s+kitna\s+hoga"
        r"|(.+?)\s+cm\s+meter\s+me(?:in)?\s+kitna\s+hoga"
        r"|(.+?)\s+meter\s+feet\s+me(?:in)?\s+kitna\s+hoga"
        r"|(.+?)\s+ton\s+(?:kilo|kg)\s+me(?:in)?\s+kitna\s+hota\s+hai"
        r"|(.+?)\s+ml\s+(?:litre|l)\s+me(?:in)?\s+kitna\s+hoga"
        r"|(.+?)\s+dozen\s+kitne\s+piece\s+hote\s+hain"
        r"|(.+?)\s+km\s+meter\s+me(?:in)?\s+kitna\s+hota\s+hai"
        r"|(.+?)\s+meter\s+km\s+me(?:in)?\s+kitna\s+hoga"
        r"|(.+?)\s+feet\s+inch\s+me(?:in)?\s+kitne\s+hote\s+hain"
        r"|(.+?)\s+inch\s+feet\s+me(?:in)?\s+kitna\s+hoga"
        r"|(.+?)\s+acre\s+square\s+feet\s+me(?:in)?\s+kitna\s+hota\s+hai"
        r"|(.+?)\s+hectare\s+square\s+meter\s+me(?:in)?\s+kitna"
        r"|(.+?)\s+(?:kilo|kg)\s+gram\s+me(?:in)?\s+kitna\s+hota\s+hai",
        low)
    if match:
        groups = match.groups()
        index = next(i for i, g in enumerate(groups)
                     if g is not None)
        value = _num(groups[index])
        if value is None or value < 0:
            return None
        factor = ("*2.54", "/100", "/0.3048", "*1000", "/1000",
                  "*12", "*1000", "/1000", "*12", "/12",
                  "*43560", "*10000", "*1000")[index]
        return _calc(f"({value:g}){factor}")
    match = re.fullmatch(
        r"speed\s+(.+?)\s+km\s+ghanta\s+(.+?)\s+minute\s+doori\s+kitni"
        r"|doori\s+(.+?)\s+km\s+speed\s+(.+?)\s+samay\s+kitna\s+lagega"
        r"|kamra\s+lambai\s+(.+?)\s+(?:feet|ft)\s+chaudai\s+(.+?)\s+"
        r"(?:feet|ft)\s+kshetraphal\s+kitna"
        r"|plot\s+(.+?)\s+(?:feet|ft)\s+(.+?)\s+(?:feet|ft)\s+"
        r"kshetraphal\s+kitna\s+hoga", low)
    if match:
        if match.group(1) is not None:
            speed, minutes = _num(match.group(1)), _num(
                match.group(2))
            if speed and minutes and speed > 0 and minutes > 0:
                return {"command": "sdt_calc", "kind": "distance",
                        "a": speed, "b": minutes / 60}
            return None
        if match.group(3) is not None:
            dist, speed = _num(match.group(3)), _num(
                match.group(4))
            if dist is not None and speed and dist >= 0 \
                    and speed > 0:
                return {"command": "sdt_calc", "kind": "time",
                        "a": dist, "b": speed}
            return None
        groups = _groups(match)
        a, b = _num(groups[0]), _num(groups[1])
        if a is not None and b is not None and a > 0 and b > 0:
            return {"command": "geometry",
                    "kind": "area_rectangle", "a": a, "b": b}
        return None

    # Text/voice: sikka/coin sangam, shabd ulta karo,
    # bada/chhota akshar likho, namaskar/tum-kaun,
    # alarm/timer set karo, awaz kam/band (honest
    # os_unavailable), mic/sunna band (honest listening
    # status), theme badlo dark, yaad rakho note,
    # bolna shuru, chup/ruk stop.
    if low in ("sikka uchhalo sangam", "coin toss karo sangam"):
        return {"command": "coin_flip"}
    if low == "namaskar sangam kaise ho":
        return {"command": "greeting", "kind": "status"}
    if low == "tum kaun ho sangam batao":
        return {"command": "greeting", "kind": "identity"}
    if low in ("awaz kam karo sangam", "awaz band karo sangam"):
        return {"command": "os_unavailable"}
    if low in ("mic band karo sangam", "sunna band karo sangam"):
        return {"command": "listening_status"}
    if low == "theme badlo sangam dark karo":
        return {"command": "theme", "value": "dark"}
    if low == "bolna shuru karo sangam":
        return {"command": "spoken_replies", "value": True}
    if low in ("chup ho jao sangam abhi",
               "ruk jao sangam bolna band"):
        return {"command": "stop"}
    match = re.fullmatch(
        r"shabd\s+ulta\s+karo\s+([a-z][a-z'-]{0,60})"
        r"|bada\s+akshar\s+me(?:in)?\s+likho\s+(.+)"
        r"|chhota\s+akshar\s+me(?:in)?\s+likho\s+(.+)"
        r"|yaad\s+rakho\s+(.+)", low)
    if match:
        if match.group(1) is not None:
            return {"command": "reverse_text",
                    "text": match.group(1)}
        if match.group(2) is not None:
            return {"command": "case_text", "kind": "uppercase",
                    "text": match.group(2).strip()}
        if match.group(3) is not None:
            return {"command": "case_text", "kind": "lowercase",
                    "text": match.group(3).strip()}
        text = match.group(4).strip()
        if text:
            return {"command": "note", "text": text[:2000]}
        return None
    match = re.fullmatch(
        r"timer\s+set\s+karo\s+(.+?)\s+"
        r"(minute|minutes|min|ghante|ghanta|second|seconds)\s+"
        r"(.+?)\s+ke\s+liye"
        r"|alarm\s+set\s+karo\s+"
        r"(subah|dopahar|shaam|sham|raat)\s+(\d{1,2})"
        r"(?::(\d{2}))?\s+baje\s+(.+)", low)
    if match:
        if match.group(1) is not None:
            amount = _fnum(match.group(1))
            unit = match.group(2)
            title = match.group(3).strip()
            mult = (60 if unit.startswith(("minute", "min"))
                    else 3600 if unit.startswith("ghant") else 1)
            if amount is not None and amount > 0 and title:
                seconds = int(round(amount * mult))
                if 1 <= seconds <= 60 * 60 * 24:
                    return {"command": "reminder",
                            "title": title[:200],
                            "due": {"kind": "in_seconds",
                                    "seconds": seconds},
                            "timer_seconds": seconds}
            return None
        hour = int(match.group(5))
        minute = match.group(6)
        title = match.group(7).strip()
        # P51B111-B: "alarm set karo subah 5 baje uthna hai
        # sangam" kept the address word in the title.
        if title.endswith(" sangam") and len(title.split()) > 1:
            title = title[:-7].strip()
        if title.endswith(" hai") and len(title.split()) > 1:
            title = title[:-4].strip()
        if 1 <= hour <= 12 and (minute is None
                                or int(minute) <= 59) and title:
            part = match.group(4)
            hour24 = hour % 12 + (
                12 if part in ("dopahar", "shaam", "sham",
                               "raat") else 0)
            return {"command": "reminder", "title": title[:200],
                    "due": {"kind": "next_at", "hour": hour24,
                            "minute": int(minute or 0)}}
        return None
    return None


def _parse_b111_twins(low: str) -> dict[str, Any] | None:  # noqa: PLR0911, PLR0912, PLR0915
    """P51B111-B: fresh sweep twins (bill/salary mahina,
    roz/ghanta/km counts, kilo/litre/dozen price-first,
    study batao/sangam orders, calendar facts, sangam-
    suffix units, bare voice orders). Strict whole-message
    shapes; live/medical/advice/prose/unknown forms stay
    unanswered here."""

    def _num(part: str) -> float | None:
        value = _number_value(part.strip())
        if value is None or abs(float(value)) > 10**9:
            return None
        return float(value)

    def _fnum(part: str) -> float | None:
        value = _fraction_phrase_value(part.strip())
        if value is not None:
            return value
        words = {"ek": 1, "do": 2, "teen": 3, "chaar": 4,
                 "paanch": 5, "chhe": 6, "saat": 7,
                 "aath": 8, "nau": 9, "das": 10,
                 "dono": 2, "teeno": 3, "chaaro": 4,
                 "chaaron": 4}
        if part.strip() in words:
            return float(words[part.strip()])
        return _num(part)

    def _calc(expr: str) -> dict[str, Any]:
        return {"command": "calculate", "expression": expr}

    def _pair(first: str | None, second: str | None,
              template: str) -> dict[str, Any] | None:
        a, b = _fnum(first or ""), _fnum(second or "")
        if a is None or b is None or a < 0 or b < 0:
            return None
        return _calc(template.format(a=f"{a:g}", b=f"{b:g}"))

    def _groups(match: re.Match) -> list[str]:
        return [g for g in match.groups() if g is not None]

    # Money: bill/kiraya mahina, salary saal, roz-din,
    # ghanta/km/packet, kilo/litre/dozen/ka price-first.
    match = re.fullmatch(
        r"(?:bijli|gas)\s+bill\s+(.+?)\s+mahina\s+(.+?)\s+mahine\s+"
        r"(?:kul\s+kitna|total\s+batao)"
        r"|kiraya\s+(.+?)\s+mahina\s+(.+?)\s+mahine\s+kul\s+kitna"
        r"|doodh\s+kharcha\s+roz\s+(.+?)\s+(.+?)\s+din\s+kul\s+kitna"
        r"|bus\s+bhada\s+roz\s+(.+?)\s+college\s+(.+?)\s+din\s+kul\s+"
        r"kitna"
        r"|(?:chai|hostel\s+kamra)\s+(.+?)\s+roz\s+(.+?)\s+din\s+kul\s+"
        r"kitna"
        r"|mazdoor\s+(.+?)\s+roz\s+(.+?)\s+din\s+kul\s+kitna\s+dena"
        r"|mistri\s+(.+?)\s+roz\s+(.+?)\s+din\s+kul\s+kitna\s+hua"
        r"|plumber\s+(.+?)\s+ghanta\s+(.+?)\s+ghante\s+kul\s+kitna"
        r"|taxi\s+(.+?)\s+km\s+(.+?)\s+km\s+kul\s+bhada\s+kitna"
        r"|rickshaw\s+(.+?)\s+km\s+(.+?)\s+km\s+kul\s+kitna\s+hua"
        r"|courier\s+(.+?)\s+packet\s+(.+?)\s+packet\s+kul\s+kitna",
        low)
    if match:
        groups = _groups(match)
        return _pair(groups[0], groups[1], "({a})*({b})")
    match = re.fullmatch(
        r"(?:paani\s+bill|cook\s+salary|salary)\s+(.+?)\s+mahina\s+"
        r"saal\s+kul\s+kitna(?:\s+hoga)?", low)
    if match:
        amount = _num(match.group(1))
        return (_calc(f"({amount:g})*12")
                if amount is not None and amount >= 0 else None)
    match = re.fullmatch(
        r"(?:mithaas|ghee|cheeni)\s+(.+?)\s+(?:kilo|kg)\s+(.+?)\s+"
        r"(?:kilo|kg)\s+kul\s+kitna\s+hua"
        r"|aam\s+(.+?)\s+(?:kilo|kg)\s+(.+?)\s+(?:kilo|kg)\s+kul\s+"
        r"kitna\s+dena"
        r"|kela\s+(.+?)\s+dozen\s+(.+?)\s+dozen\s+kul\s+kitna\s+hua"
        r"|samosa\s+(.+?)\s+ka\s+(.+?)\s+samosa\s+kul\s+kitna"
        r"|doodh\s+(.+?)\s+(?:litre|l)\s+(.+?)\s+(?:litre|l)\s+kul\s+"
        r"kitna\s+dena", low)
    if match:
        groups = _groups(match)
        return _pair(groups[0], groups[1], "({a})*({b})")
    # Splits, discount/chhoot, kist/emi, karz/fd byaaj,
    # tuition saal-mahina, bike mileage, aana-jaana/taraf.
    match = re.fullmatch(
        r"party\s+kharcha\s+(.+?)\s+(.+?)\s+dost\s+barabar\s+hissa\s+"
        r"kitna"
        r"|flat\s+kiraya\s+(.+?)\s+(.+?)\s+dost\s+barabar\s+hissa\s+"
        r"kitna", low)
    if match:
        groups = _groups(match)
        amount, people = _num(groups[0]), _fnum(groups[1])
        if amount is not None and people and amount >= 0 \
                and float(people).is_integer() and people > 0:
            return {"command": "divided_among",
                    "amount": amount, "people": int(people)}
        return None
    match = re.fullmatch(
        r"kurta\s+(.+?)\s+discount\s+(.+?)\s*(?:percent|%)\s+dena\s+"
        r"kitna"
        r"|ghadi\s+(.+?)\s+par\s+(.+?)\s*(?:percent|%)\s+chhoot\s+ke\s+"
        r"baad\s+kitna"
        r"|fridge\s+(.+?)\s+(.+?)\s+mahine\s+kist\s+har\s+mahina\s+kitna"
        r"|tv\s+(.+?)\s+(.+?)\s+mahine\s+emi\s+mahina\s+kitna\s+padega"
        r"|karz\s+(.+?)\s+byaaj\s+(.+?)\s*(?:percent|%)\s+saal\s+byaaj\s+"
        r"kitna", low)
    if match:
        groups = _groups(match)
        if match.group(1) is not None or match.group(3) is not None:
            return _pair(groups[0], groups[1],
                         "({a})-(({b}/100)*({a}))")
        if match.group(9) is not None:
            return _pair(groups[0], groups[1], "({a})*({b}/100)")
        a, b = _num(groups[0]), _fnum(groups[1])
        if a is not None and b and a >= 0 and b > 0:
            return _calc(f"({a:g})/({b:g})")
        return None
    match = re.fullmatch(
        r"fd\s+jama\s+(.+?)\s+byaaj\s+(.+?)\s*(?:percent|%)\s+(.+?)\s+"
        r"saal\s+kul\s+byaaj\s+kitna"
        r"|tuition\s+fees\s+(.+?)\s+saal\s+mahina\s+hisaab\s+kitna"
        r"|bike\s+petrol\s+(.+?)\s+(?:litre|l)\s+(.+?)\s+km\s+chali\s+"
        r"mileage\s+kitna"
        r"|metro\s+bhada\s+(.+?)\s+aana\s+jaana\s+kul\s+kitna"
        r"|auto\s+bhada\s+(.+?)\s+ek\s+taraf\s+dono\s+taraf\s+kul\s+"
        r"kitna", low)
    if match:
        if match.group(1) is not None:
            values = [_fnum(match.group(i)) for i in (1, 2, 3)]
            if all(v is not None and v >= 0 for v in values):
                principal, rate, years = values
                return _calc(f"({principal:g})*({rate:g}/100)"
                             f"*({years:g})")
            return None
        if match.group(4) is not None:
            amount = _num(match.group(4))
            return (_calc(f"({amount:g})/12")
                    if amount is not None and amount >= 0 else None)
        if match.group(5) is not None:
            fuel, dist = _fnum(match.group(5)), _num(match.group(6))
            if fuel and dist is not None and fuel > 0 and dist >= 0:
                return {"command": "mileage_calc",
                        "distance": dist, "fuel": fuel}
            return None
        amount = _num(match.group(7) or match.group(8))
        return (_calc(f"({amount:g})*2")
                if amount is not None and amount >= 0 else None)

    # Study: mahattam/laghuttam batao, abhajya ya-nahi,
    # marks/trikon/geometry/equation/percent/roman/trig/
    # table sangam orders, percent-first, series jod.
    match = re.fullmatch(
        r"(.+?)\s+aur\s+(.+?)\s+ka\s+mahattam\s+samapvartak\s+batao"
        r"|(.+?)\s+aur\s+(.+?)\s+ka\s+laghuttam\s+samapvartya\s+batao"
        r"|(.+?)\s+abhajya\s+sankhya\s+hai\s+ya\s+nahi", low)
    if match:
        if match.group(5) is not None:
            value = _num(match.group(5))
            if value is not None and float(value).is_integer() \
                    and 0 <= value <= 10**7:
                return {"command": "prime_check", "value": int(value)}
            return None
        kind = "gcd" if match.group(1) is not None else "lcm"
        groups = _groups(match)
        a, b = _num(groups[0]), _num(groups[1])
        if a is not None and b is not None \
                and float(a).is_integer() \
                and float(b).is_integer() and a > 0 and b > 0:
            return {"command": "gcd_lcm", "kind": kind,
                    "a": int(a), "b": int(b)}
        return None
    match = re.fullmatch(
        r"marks\s+(.+?)\s+kul\s+(.+?)\s+percent\s+kitna\s+bana\s+sangam"
        r"|trikon\s+ke\s+kon\s+(.+?)\s+(.+?)\s+teesra\s+kon\s+batao"
        r"|(.+?)\s+percent\s+(.+?)\s+ka\s+kitna\s+hota\s+hai"
        r"|(.+?)\s+se\s+(.+?)\s+tak\s+jod\s+kitna\s+hota\s+hai", low)
    if match:
        if match.group(1) is not None:
            got, total = _num(match.group(1)), _num(match.group(2))
            if got is not None and total and got >= 0 and total > 0:
                return {"command": "marks_percent",
                        "got": got, "total": total}
            return None
        if match.group(3) is not None:
            return _pair(match.group(3), match.group(4),
                         "180-({a})-({b})")
        if match.group(5) is not None:
            return _pair(match.group(5), match.group(6),
                         "({a}/100)*({b})")
        a, b = _fnum(match.group(7)), _fnum(match.group(8))
        if a is not None and b is not None \
                and float(a).is_integer() \
                and float(b).is_integer() and 0 <= a < b <= 10000:
            return _calc(f"(({a:g})+({b:g}))*"
                         f"(({b:g})-({a:g})+1)/2")
        return None
    match = re.fullmatch(
        r"vritt\s+paridhi\s+trijya\s+(.+?)\s+kitni\s+hogi\s+sangam"
        r"|vritt\s+kshetraphal\s+trijya\s+(.+?)\s+kitna\s+hoga\s+sangam"
        r"|ghana\s+aaytan\s+bhuja\s+(.+?)\s+kitna\s+hoga\s+sangam",
        low)
    if match:
        kinds = ("circumference", "area_circle", "volume_cube")
        index = next(i for i, g in enumerate(match.groups())
                     if g is not None)
        value = _num(match.groups()[index])
        if value is not None and value > 0:
            return {"command": "geometry", "kind": kinds[index],
                    "a": value, "b": None}
        return None
    match = re.fullmatch(
        r"(.+?)x\s+barabar\s+(.+?)\s+x\s+kitna\s+hoga\s+sangam"
        r"|x\s+jod\s+(.+?)\s+barabar\s+(.+?)\s+x\s+kitna\s+hoga"
        r"|bhinn\s+(\d+)/(\d+)\s+ko\s+percent\s+me(?:in)?\s+badlo\s+"
        r"sangam"
        r"|(\d+(?:\.\d+)?)\s+ko\s+percent\s+me(?:in)?\s+badlo\s+"
        r"sangam\s+batao"
        r"|([ivxlcdm]+)\s+ka\s+matlab\s+number\s+kitna\s+hai\s+sangam"
        r"|(sin|cos|tan)\s+(.+?)\s+degree\s+value\s+kitna\s+hoga\s+"
        r"sangam"
        r"|table\s+sunao\s+(.+?)\s+ka\s+sangam\s+batao"
        r"|(.+?)\s+ka\s+pahada\s+batao\s+sangam\s+jaldi", low)
    if match:
        if match.group(1) is not None:
            return _pair(match.group(2), match.group(1),
                         "({a})/({b})")
        if match.group(3) is not None:
            return _pair(match.group(4), match.group(3),
                         "({a})-({b})")
        if match.group(5) is not None:
            if int(match.group(6)) == 0:
                return None
            return {"command": "fraction_calc", "kind": "percent",
                    "a": int(match.group(5)),
                    "b": int(match.group(6))}
        if match.group(7) is not None:
            return _calc(f"({match.group(7)})*100")
        if match.group(8) is not None:
            return {"command": "roman_value",
                    "text": match.group(8).upper()}
        if match.group(9) is not None:
            value = _num(match.group(10))
            if value is not None and -3600 <= value <= 3600:
                return {"command": "trig", "kind": match.group(9),
                        "degrees": value}
            return None
        value = _num(match.group(11) or match.group(12))
        if value is not None and float(value).is_integer() \
                and 1 <= value <= 1000:
            return {"command": "times_table", "value": int(value)}
        return None

    # Date/time: din/time sangam orders, calendar facts
    # (hafte-din, din-ghante, ghante-minute, minute-second,
    # 31-din mahine), janm/leap sangam, hue batao sangam.
    _dates = {"kal konsa din hoga batao sangam": 1,
              "aaj din kya hai sangam batao": 0,
              "parso konsa din hoga sangam": 2}
    if low in _dates:
        return {"command": "date", "offset_days": _dates[low]}
    if low == "abhi time kya hai sangam batao":
        return {"command": "time"}
    _facts = {
        "hafte me kitne din hote hain sangam": "week_days",
        "din me kitne ghante hote hain sangam": "day_hours",
        "ghante me kitne minute hote hain": "hour_minutes",
        "minute me kitne second hote hain sangam": "minute_seconds",
        "saal me kitne mahine me 31 din hote hain": "months_31_days",
    }
    if low in _facts:
        return {"command": "calendar_fact", "kind": _facts[low]}
    match = re.fullmatch(
        r"janm\s+saal\s+(\d{4})\s+umar\s+kitni\s+hogi\s+abhi\s+sangam"
        r"|(\d{4})\s+leap\s+year\s+hai\s+kya\s+sangam\s+batao"
        r"|(.+?)\s+minute\s+kitne\s+ghante\s+hue\s+batao\s+sangam"
        r"|(.+?)\s+din\s+kitne\s+hafte\s+hue\s+batao\s+sangam", low)
    if match:
        if match.group(1) is not None:
            return {"command": "age_year", "year": int(match.group(1))}
        if match.group(2) is not None:
            return {"command": "leap_year",
                    "year": int(match.group(2))}
        if match.group(3) is not None:
            value = _num(match.group(3))
            if value is not None and float(value).is_integer() \
                    and value >= 0:
                return {"command": "duration_split",
                        "kind": "minute", "value": int(value)}
            return None
        value = _num(match.group(4))
        if value is not None and value >= 0:
            return _calc(f"({value:g})/7")
        return None

    # Units: sangam-suffix exact-factor orders plus
    # litre-ml and inch-feet kitne-hote; plot sangam.
    match = re.fullmatch(
        r"(.+?)\s+inch\s+cm\s+me(?:in)?\s+kitna\s+hoga\s+sangam"
        r"|(.+?)\s+cm\s+meter\s+me(?:in)?\s+kitna\s+hoga\s+sangam"
        r"|(.+?)\s+meter\s+feet\s+me(?:in)?\s+kitna\s+hoga\s+sangam"
        r"|(.+?)\s+ton\s+(?:kilo|kg)\s+me(?:in)?\s+kitna\s+hota\s+hai\s+"
        r"sangam"
        r"|(.+?)\s+ml\s+(?:litre|l)\s+me(?:in)?\s+kitna\s+hoga\s+sangam"
        r"|(.+?)\s+dozen\s+kitne\s+piece\s+hote\s+hain\s+sangam"
        r"|(.+?)\s+km\s+meter\s+me(?:in)?\s+kitna\s+hota\s+hai\s+sangam"
        r"|(.+?)\s+meter\s+km\s+me(?:in)?\s+kitna\s+hoga\s+sangam"
        r"|(.+?)\s+feet\s+inch\s+me(?:in)?\s+kitne\s+hote\s+hain\s+"
        r"sangam"
        r"|(.+?)\s+inch\s+feet\s+me(?:in)?\s+kitna\s+hoga\s+sangam"
        r"|(.+?)\s+hectare\s+square\s+meter\s+me(?:in)?\s+kitna\s+sangam"
        r"|(.+?)\s+(?:kilo|kg)\s+gram\s+me(?:in)?\s+kitna\s+hota\s+hai\s+"
        r"sangam"
        r"|(.+?)\s+(?:litre|l)\s+ml\s+me(?:in)?\s+kitna\s+hoga\s+sangam"
        r"|(.+?)\s+inch\s+feet\s+me(?:in)?\s+kitne\s+hote\s+hain",
        low)
    if match:
        groups = match.groups()
        index = next(i for i, g in enumerate(groups) if g is not None)
        value = _num(groups[index])
        if value is None or value < 0:
            return None
        factor = ("*2.54", "/100", "/0.3048", "*1000", "/1000",
                  "*12", "*1000", "/1000", "*12", "/12",
                  "*10000", "*1000", "*1000", "/12")[index]
        return _calc(f"({value:g}){factor}")
    match = re.fullmatch(
        r"plot\s+(.+?)\s+(?:feet|ft)\s+(.+?)\s+(?:feet|ft)\s+"
        r"kshetraphal\s+kitna\s+hoga\s+sangam", low)
    if match:
        a, b = _num(match.group(1)), _num(match.group(2))
        if a is not None and b is not None and a > 0 and b > 0:
            return {"command": "geometry",
                    "kind": "area_rectangle", "a": a, "b": b}
        return None

    # Text/voice bare orders: sikka/coin batao, pranam,
    # tum-kaun jaldi, awaz tez/badhao (honest
    # os_unavailable), mic/sunna chalu-shuru (honest
    # listening status), theme light, bolna band abhi,
    # chup/rukho stop.
    _exact = {
        "sikka uchhalo sangam batao": {"command": "coin_flip"},
        "coin toss karo sangam batao": {"command": "coin_flip"},
        "pranam sangam kaise ho tum":
            {"command": "greeting", "kind": "status"},
        "tum kaun ho sangam batao jaldi":
            {"command": "greeting", "kind": "identity"},
        "awaz tez karo sangam": {"command": "os_unavailable"},
        "awaz badhao sangam jaldi": {"command": "os_unavailable"},
        "mic chalu karo sangam": {"command": "listening_status"},
        "sunna shuru karo sangam": {"command": "listening_status"},
        "theme badlo sangam light karo":
            {"command": "theme", "value": "light"},
        "bolna band karo sangam abhi":
            {"command": "spoken_replies", "value": False},
        "chup karo sangam abhi jaldi": {"command": "stop"},
        "rukho sangam bolna band karo": {"command": "stop"},
    }
    if low in _exact:
        return dict(_exact[low])
    return None


def _parse_b112_twins(low: str) -> dict[str, Any] | None:  # noqa: PLR0911, PLR0912, PLR0915
    """P51B112-B: fresh sweep twins (new money nouns,
    batao/jaldi/sangam tails, alarm/timer lagao, bare
    voice orders). Strict whole-message shapes; live/
    medical/advice/prose/unknown/ambiguous forms stay
    unanswered here."""

    def _num(part: str) -> float | None:
        value = _number_value(part.strip())
        if value is None or abs(float(value)) > 10**9:
            return None
        return float(value)

    def _fnum(part: str) -> float | None:
        value = _fraction_phrase_value(part.strip())
        if value is not None:
            return value
        words = {"ek": 1, "do": 2, "teen": 3, "chaar": 4,
                 "paanch": 5, "chhe": 6, "saat": 7,
                 "aath": 8, "nau": 9, "das": 10,
                 "dono": 2, "teeno": 3, "chaaro": 4,
                 "chaaron": 4}
        if part.strip() in words:
            return float(words[part.strip()])
        return _num(part)

    def _calc(expr: str) -> dict[str, Any]:
        return {"command": "calculate", "expression": expr}

    def _pair(first: str | None, second: str | None,
              template: str) -> dict[str, Any] | None:
        a, b = _fnum(first or ""), _fnum(second or "")
        if a is None or b is None or a < 0 or b < 0:
            return None
        return _calc(template.format(a=f"{a:g}", b=f"{b:g}"))

    def _groups(match: re.Match) -> list[str]:
        return [g for g in match.groups() if g is not None]

    # Money multiply: bill/fees mahina, roz/ghanta/km/
    # packet/kilo/kg/litre/dozen/ka price-first, tails
    # sangam/batao/dena/hua.
    match = re.fullmatch(
        r"(?:internet\s+bill|gym\s+fees|bijli\s+bill|gas\s+bill)\s+"
        r"(.+?)\s+mahina\s+(.+?)\s+mahine\s+kul\s+kitna(?:\s+sangam)?"
        r"|kiraya\s+(.+?)\s+mahina\s+(.+?)\s+mahine\s+kul\s+kitna\s+"
        r"batao"
        r"|(?:dhoodh\s+wala|akhbaar|parking|carpenter|chai)\s+(.+?)\s+"
        r"roz\s+(.+?)\s+din\s+kul\s+kitna(?:\s+(?:dena|hua|sangam))?"
        r"|electrician\s+(.+?)\s+ghanta\s+(.+?)\s+ghante\s+kul\s+kitna"
        r"|ola\s+(.+?)\s+km\s+(.+?)\s+km\s+kul\s+bhada\s+kitna"
        r"|tempo\s+(.+?)\s+km\s+(.+?)\s+km\s+kul\s+kitna\s+hua"
        r"|parcel\s+(.+?)\s+packet\s+(.+?)\s+packet\s+kul\s+kitna"
        r"|(?:atta|seb)\s+(.+?)\s+(?:kilo|kg)\s+(.+?)\s+(?:kilo|kg)\s+"
        r"kul\s+kitna\s+hua"
        r"|chawal\s+(.+?)\s+(?:kilo|kg)\s+(.+?)\s+(?:kilo|kg)\s+kul\s+"
        r"kitna\s+dena"
        r"|anda\s+(.+?)\s+dozen\s+(.+?)\s+dozen\s+kul\s+kitna\s+dena"
        r"|tel\s+(.+?)\s+(?:litre|l)\s+(.+?)\s+(?:litre|l)\s+kul\s+"
        r"kitna\s+hua"
        r"|petrol\s+(.+?)\s+(?:litre|l)\s+(.+?)\s+(?:litre|l)\s+kul\s+"
        r"kitna\s+dena"
        r"|sabun\s+(.+?)\s+ka\s+(.+?)\s+sabun\s+kul\s+kitna", low)
    if match:
        groups = _groups(match)
        return _pair(groups[0], groups[1], "({a})*({b})")
    match = re.fullmatch(
        r"(?:mobile\s+recharge|salary)\s+(.+?)\s+mahina\s+saal\s+kul\s+"
        r"kitna(?:\s+batao)?"
        r"|college\s+fees\s+(.+?)\s+saal\s+mahina\s+hisaab\s+kitna"
        r"|train\s+bhada\s+(.+?)\s+aana\s+jaana\s+kul\s+kitna", low)
    if match:
        if match.group(1) is not None:
            amount = _num(match.group(1))
            return (_calc(f"({amount:g})*12")
                    if amount is not None and amount >= 0 else None)
        if match.group(2) is not None:
            amount = _num(match.group(2))
            return (_calc(f"({amount:g})/12")
                    if amount is not None and amount >= 0 else None)
        amount = _num(match.group(3))
        return (_calc(f"({amount:g})*2")
                if amount is not None and amount >= 0 else None)
    match = re.fullmatch(
        r"(?:dinner\s+kharcha|room\s+kiraya)\s+(.+?)\s+(.+?)\s+dost\s+"
        r"barabar\s+hissa\s+kitna"
        r"|saree\s+(.+?)\s+discount\s+(.+?)\s*(?:percent|%)\s+dena\s+"
        r"kitna"
        r"|jacket\s+(.+?)\s+par\s+(.+?)\s*(?:percent|%)\s+chhoot\s+ke\s+"
        r"baad\s+kitna"
        r"|washing\s+machine\s+(.+?)\s+(.+?)\s+mahine\s+kist\s+har\s+"
        r"mahina\s+kitna"
        r"|udhaar\s+(.+?)\s+byaaj\s+(.+?)\s*(?:percent|%)\s+saal\s+"
        r"byaaj\s+kitna", low)
    if match:
        groups = _groups(match)
        if match.group(1) is not None:
            amount, people = _num(groups[0]), _fnum(groups[1])
            if amount is not None and people and amount >= 0 \
                    and float(people).is_integer() and people > 0:
                return {"command": "divided_among",
                        "amount": amount, "people": int(people)}
            return None
        if match.group(3) is not None or match.group(5) is not None:
            return _pair(groups[0], groups[1],
                         "({a})-(({b}/100)*({a}))")
        if match.group(9) is not None:
            return _pair(groups[0], groups[1], "({a})*({b}/100)")
        a, b = _num(groups[0]), _fnum(groups[1])
        if a is not None and b and a >= 0 and b > 0:
            return _calc(f"({a:g})/({b:g})")
        return None

    # Study batao/jaldi/sangam tails.
    match = re.fullmatch(
        r"(.+?)\s+aur\s+(.+?)\s+ka\s+mahattam\s+samapvartak\s+kitna\s+hai"
        r"|(.+?)\s+aur\s+(.+?)\s+ka\s+laghuttam\s+samapvartya\s+kitna\s+"
        r"hai"
        r"|(.+?)\s+abhajya\s+sankhya\s+hai\s+kya\s+batao", low)
    if match:
        if match.group(5) is not None:
            value = _num(match.group(5))
            if value is not None and float(value).is_integer() \
                    and 0 <= value <= 10**7:
                return {"command": "prime_check", "value": int(value)}
            return None
        kind = "gcd" if match.group(1) is not None else "lcm"
        groups = _groups(match)
        a, b = _num(groups[0]), _num(groups[1])
        if a is not None and b is not None \
                and float(a).is_integer() \
                and float(b).is_integer() and a > 0 and b > 0:
            return {"command": "gcd_lcm", "kind": kind,
                    "a": int(a), "b": int(b)}
        return None
    match = re.fullmatch(
        r"marks\s+(.+?)\s+kul\s+(.+?)\s+percent\s+kitna\s+bana\s+batao"
        r"|trikon\s+ke\s+kon\s+(.+?)\s+(.+?)\s+teesra\s+kon\s+kitna\s+"
        r"hoga"
        r"|(.+?)\s+percent\s+(.+?)\s+ka\s+kitna\s+hoga\s+batao"
        r"|(.+?)\s+se\s+(.+?)\s+tak\s+jod\s+kitna\s+hoga"
        r"|(.+?)\s+ka\s+(.+?)\s*(?:percent|%)\s+kitna\s+hota\s+hai\s+"
        r"sangam"
        r"|average\s+nikalo\s+([0-9][0-9 ]*?)\s+ka\s+sangam", low)
    if match:
        if match.group(1) is not None:
            got, total = _num(match.group(1)), _num(match.group(2))
            if got is not None and total and got >= 0 and total > 0:
                return {"command": "marks_percent",
                        "got": got, "total": total}
            return None
        if match.group(3) is not None:
            return _pair(match.group(3), match.group(4),
                         "180-({a})-({b})")
        if match.group(5) is not None:
            return _pair(match.group(5), match.group(6),
                         "({a}/100)*({b})")
        if match.group(9) is not None:
            return _pair(match.group(10), match.group(9),
                         "({a}/100)*({b})")
        if match.group(11) is not None:
            values = [float(v) for v in match.group(11).split()]
            if 2 <= len(values) <= 20:
                joined = "+".join(f"({v:g})" for v in values)
                return _calc(f"({joined})/{len(values)}")
            return None
        a, b = _fnum(match.group(7)), _fnum(match.group(8))
        if a is not None and b is not None \
                and float(a).is_integer() \
                and float(b).is_integer() and 0 <= a < b <= 10000:
            return _calc(f"(({a:g})+({b:g}))*"
                         f"(({b:g})-({a:g})+1)/2")
        return None
    match = re.fullmatch(
        r"vritt\s+paridhi\s+trijya\s+(.+?)\s+kitni\s+hogi\s+batao"
        r"|vritt\s+kshetraphal\s+trijya\s+(.+?)\s+kitna\s+hoga\s+batao"
        r"|ghana\s+aaytan\s+bhuja\s+(.+?)\s+kitna\s+hoga\s+batao"
        r"|varg\s+kshetraphal\s+bhuja\s+(.+?)\s+kitna\s+hoga\s+sangam"
        r"|varg\s+parimap\s+bhuja\s+(.+?)\s+kitna\s+hoga\s+sangam"
        r"|ayat\s+kshetraphal\s+lambai\s+(.+?)\s+chaudai\s+(.+?)\s+"
        r"kitna\s+sangam"
        r"|ayat\s+parimap\s+lambai\s+(.+?)\s+chaudai\s+(.+?)\s+kitna\s+"
        r"sangam", low)
    if match:
        kinds = {1: "circumference", 2: "area_circle",
                 3: "volume_cube", 4: "area_square",
                 5: "perimeter_square"}
        for index, kind in kinds.items():
            if match.group(index) is not None:
                value = _num(match.group(index))
                if value is not None and value > 0:
                    return {"command": "geometry", "kind": kind,
                            "a": value, "b": None}
                return None
        kind = ("area_rectangle" if match.group(6) is not None
                else "perimeter_rectangle")
        groups = _groups(match)
        a, b = _num(groups[0]), _num(groups[1])
        if a is not None and b is not None and a > 0 and b > 0:
            return {"command": "geometry", "kind": kind,
                    "a": a, "b": b}
        return None
    match = re.fullmatch(
        r"(.+?)x\s+barabar\s+(.+?)\s+x\s+kitna\s+hoga\s+batao"
        r"|x\s+jod\s+(.+?)\s+barabar\s+(.+?)\s+x\s+kitna\s+hoga\s+batao"
        r"|bhinn\s+(\d+)/(\d+)\s+ko\s+percent\s+me(?:in)?\s+badlo\s+"
        r"batao"
        r"|(\d+(?:\.\d+)?)\s+ko\s+percent\s+me(?:in)?\s+badlo\s+batao"
        r"|([ivxlcdm]+)\s+ka\s+matlab\s+number\s+kitna\s+hai\s+batao"
        r"|(sin|cos|tan)\s+(.+?)\s+degree\s+value\s+kitna\s+hoga\s+"
        r"batao"
        r"|table\s+sunao\s+(.+?)\s+ka\s+batao"
        r"|(.+?)\s+ka\s+pahada\s+batao\s+jaldi", low)
    if match:
        if match.group(1) is not None:
            return _pair(match.group(2), match.group(1),
                         "({a})/({b})")
        if match.group(3) is not None:
            return _pair(match.group(4), match.group(3),
                         "({a})-({b})")
        if match.group(5) is not None:
            if int(match.group(6)) == 0:
                return None
            return {"command": "fraction_calc", "kind": "percent",
                    "a": int(match.group(5)),
                    "b": int(match.group(6))}
        if match.group(7) is not None:
            return _calc(f"({match.group(7)})*100")
        if match.group(8) is not None:
            return {"command": "roman_value",
                    "text": match.group(8).upper()}
        if match.group(9) is not None:
            value = _num(match.group(10))
            if value is not None and -3600 <= value <= 3600:
                return {"command": "trig", "kind": match.group(9),
                        "degrees": value}
            return None
        value = _num(match.group(11) or match.group(12))
        if value is not None and float(value).is_integer() \
                and 1 <= value <= 1000:
            return {"command": "times_table", "value": int(value)}
        return None

    # Date/time sangam/batao orders, calendar facts,
    # janm batao, duration/span sangam.
    _dates = {"kal date kya hogi sangam": 1,
              "aaj tarikh kya hai sangam batao": 0,
              "parso din kya hoga batao sangam": 2}
    if low in _dates:
        return {"command": "date", "offset_days": _dates[low]}
    if low == "abhi samay kitna hai sangam":
        return {"command": "time"}
    _facts = {
        "hafte me kitne ghante hote hain sangam": "week_hours",
        "saal me kitne hafte hote hain sangam": "year_weeks",
    }
    if low in _facts:
        return {"command": "calendar_fact", "kind": _facts[low]}
    match = re.fullmatch(
        r"janm\s+saal\s+(\d{4})\s+umar\s+kitni\s+hogi\s+abhi\s+batao"
        r"|(.+?)\s+second\s+kitne\s+minute\s+hue\s+batao\s+sangam"
        r"|(.+?)\s+ghante\s+kitne\s+din\s+hue\s+batao\s+sangam", low)
    if match:
        if match.group(1) is not None:
            return {"command": "age_year", "year": int(match.group(1))}
        if match.group(2) is not None:
            value = _num(match.group(2))
            if value is not None and float(value).is_integer() \
                    and value >= 0:
                return {"command": "duration_split",
                        "kind": "second", "value": int(value)}
            return None
        value = _num(match.group(3))
        if value is not None and value >= 0:
            return _calc(f"({value:g})/24")
        return None
    match = re.fullmatch(
        r"(subah|dopahar|shaam|sham|raat)\s+(\d{1,2})\s+se\s+"
        r"(subah|dopahar|shaam|sham|raat)\s+(\d{1,2})\s+tak\s+"
        r"kitne\s+ghante\s+(?:hue|sone)\s+sangam", low)
    if match:
        part = {"subah": 0, "dopahar": 12, "shaam": 12,
                "sham": 12, "raat": 12}
        start_h, end_h = int(match.group(2)), int(match.group(4))
        if 1 <= start_h <= 12 and 1 <= end_h <= 12:
            return {"command": "time_diff",
                    "start": (start_h % 12
                              + part[match.group(1)]) * 60,
                    "end": (end_h % 12
                            + part[match.group(3)]) * 60}
        return None

    # Units batao tails + acre/gram sangam, plot batao,
    # kamra/speed/doori sangam.
    match = re.fullmatch(
        r"(.+?)\s+inch\s+cm\s+me(?:in)?\s+kitna\s+hoga\s+batao"
        r"|(.+?)\s+cm\s+meter\s+me(?:in)?\s+kitna\s+hoga\s+batao"
        r"|(.+?)\s+meter\s+feet\s+me(?:in)?\s+kitna\s+hoga\s+batao"
        r"|(.+?)\s+ton\s+(?:kilo|kg)\s+me(?:in)?\s+kitna\s+hota\s+hai\s+"
        r"batao"
        r"|(.+?)\s+ml\s+(?:litre|l)\s+me(?:in)?\s+kitna\s+hoga\s+batao"
        r"|(.+?)\s+dozen\s+kitne\s+piece\s+hote\s+hain\s+batao"
        r"|(.+?)\s+km\s+meter\s+me(?:in)?\s+kitna\s+hota\s+hai\s+batao"
        r"|(.+?)\s+meter\s+km\s+me(?:in)?\s+kitna\s+hoga\s+batao"
        r"|(.+?)\s+feet\s+inch\s+me(?:in)?\s+kitne\s+hote\s+hain\s+"
        r"batao"
        r"|(.+?)\s+inch\s+feet\s+me(?:in)?\s+kitna\s+hoga\s+batao"
        r"|(.+?)\s+hectare\s+square\s+meter\s+me(?:in)?\s+kitna\s+batao"
        r"|(.+?)\s+(?:kilo|kg)\s+gram\s+me(?:in)?\s+kitna\s+hota\s+hai\s+"
        r"batao"
        r"|(.+?)\s+(?:litre|l)\s+ml\s+me(?:in)?\s+kitna\s+hoga\s+batao"
        r"|(.+?)\s+acre\s+square\s+feet\s+me(?:in)?\s+kitna\s+hota\s+"
        r"hai\s+sangam"
        r"|(.+?)\s+gram\s+(?:kilo|kg)\s+me(?:in)?\s+kitna\s+hoga\s+"
        r"sangam", low)
    if match:
        groups = match.groups()
        index = next(i for i, g in enumerate(groups) if g is not None)
        value = _num(groups[index])
        if value is None or value < 0:
            return None
        factor = ("*2.54", "/100", "/0.3048", "*1000", "/1000",
                  "*12", "*1000", "/1000", "*12", "/12",
                  "*10000", "*1000", "*1000", "*43560",
                  "/1000")[index]
        return _calc(f"({value:g}){factor}")
    match = re.fullmatch(
        r"plot\s+(.+?)\s+(?:feet|ft)\s+(.+?)\s+(?:feet|ft)\s+"
        r"kshetraphal\s+kitna\s+hoga\s+batao"
        r"|kamra\s+lambai\s+(.+?)\s+(?:feet|ft)\s+chaudai\s+(.+?)\s+"
        r"(?:feet|ft)\s+kshetraphal\s+kitna\s+sangam"
        r"|speed\s+(.+?)\s+km\s+ghanta\s+(.+?)\s+minute\s+doori\s+"
        r"kitni\s+sangam"
        r"|doori\s+(.+?)\s+km\s+speed\s+(.+?)\s+samay\s+kitna\s+"
        r"lagega\s+sangam", low)
    if match:
        groups = _groups(match)
        a, b = _num(groups[0]), _num(groups[1])
        if a is None or b is None or a <= 0 or b <= 0:
            return None
        if match.group(5) is not None:
            return _calc(f"({a:g})*({b:g})/60")
        if match.group(7) is not None:
            return _calc(f"({a:g})/({b:g})")
        return {"command": "geometry",
                "kind": "area_rectangle", "a": a, "b": b}

    # Alarm/timer lagao twins of set-karo forms.
    match = re.fullmatch(
        r"timer\s+lagao\s+(.+?)\s+"
        r"(minute|minutes|min|ghante|ghanta|second|seconds)\s+"
        r"(.+?)\s+ke\s+liye(?:\s+sangam)?"
        r"|alarm\s+lagao\s+"
        r"(subah|dopahar|shaam|sham|raat)\s+(\d{1,2})"
        r"(?::(\d{2}))?\s+baje\s+(.+)", low)
    if match:
        if match.group(1) is not None:
            amount = _fnum(match.group(1))
            unit = match.group(2)
            title = match.group(3).strip()
            mult = (60 if unit.startswith(("minute", "min"))
                    else 3600 if unit.startswith("ghant") else 1)
            if amount is not None and amount > 0 and title:
                seconds = int(round(amount * mult))
                if 1 <= seconds <= 60 * 60 * 24:
                    return {"command": "reminder",
                            "title": title[:200],
                            "due": {"kind": "in_seconds",
                                    "seconds": seconds},
                            "timer_seconds": seconds}
            return None
        hour = int(match.group(5))
        minute = match.group(6)
        title = match.group(7).strip()
        if title.endswith(" sangam") and len(title.split()) > 1:
            title = title[:-7].strip()
        if title.endswith(" hai") and len(title.split()) > 1:
            title = title[:-4].strip()
        if 1 <= hour <= 12 and (minute is None
                                or int(minute) <= 59) and title:
            part = match.group(4)
            hour24 = hour % 12 + (
                12 if part in ("dopahar", "shaam", "sham",
                               "raat") else 0)
            return {"command": "reminder", "title": title[:200],
                    "due": {"kind": "next_at", "hour": hour24,
                            "minute": int(minute or 0)}}
        return None

    # Text/voice bare orders jaldi/batao tails.
    _exact = {
        "sikka uchhalo batao sangam": {"command": "coin_flip"},
        "coin toss karo batao": {"command": "coin_flip"},
        "tumhara naam kya hai sangam batao":
            {"command": "greeting", "kind": "identity"},
        "awaz kam karo sangam jaldi": {"command": "os_unavailable"},
        "mic band karo sangam jaldi":
            {"command": "listening_status"},
        "theme badlo sangam dark karo jaldi":
            {"command": "theme", "value": "dark"},
        "bolna shuru karo sangam jaldi":
            {"command": "spoken_replies", "value": True},
        "chup ho jao sangam jaldi": {"command": "stop"},
        "ruk jao sangam abhi": {"command": "stop"},
    }
    if low in _exact:
        return dict(_exact[low])
    match = re.fullmatch(
        r"shabd\s+ulta\s+karo\s+([a-z][a-z'-]{0,60})\s+ka", low)
    if match:
        return {"command": "reverse_text", "text": match.group(1)}
    return None


def _parse_b113_twins(low: str) -> dict[str, Any] | None:  # noqa: PLR0911, PLR0912, PLR0915
    """P51B113-B: fresh sweep twins (new money nouns,
    please/zara tails, sangam-less voice orders, ghaat).
    Strict whole-message shapes; live/medical/advice/
    prose/unknown forms stay unanswered here."""

    def _num(part: str) -> float | None:
        value = _number_value(part.strip())
        if value is None or abs(float(value)) > 10**9:
            return None
        return float(value)

    def _calc(expr: str) -> dict[str, Any]:
        return {"command": "calculate", "expression": expr}

    def _pair(first: str, second: str,
              template: str) -> dict[str, Any] | None:
        a, b = _num(first), _num(second)
        if a is None or b is None or a < 0 or b < 0:
            return None
        return _calc(template.format(a=f"{a:g}", b=f"{b:g}"))

    def _groups(match: re.Match) -> list[str]:
        return [g for g in match.groups() if g is not None]

    # Money multiply: new mahina/roz/packet/ghanta/ka/
    # kilo/dozen/litre nouns, please stripped upstream,
    # watchman zara tail.
    match = re.fullmatch(
        r"(?:wifi\s+bill|coaching\s+fees|driver|metro\s+card|"
        r"tiffin|mess|rent)\s+(.+?)\s+mahina\s+(.+?)\s+mahine\s+"
        r"kul\s+kitna"
        r"|watchman\s+(.+?)\s+mahina\s+(.+?)\s+mahine\s+kul\s+"
        r"kitna\s+zara"
        r"|(?:dhobi|press\s+wala|sabzi\s+wala|painter|mason)\s+"
        r"(.+?)\s+roz\s+(.+?)\s+din\s+kul\s+kitna"
        r"(?:\s+(?:dena|hua))?"
        r"|delivery\s+(.+?)\s+packet\s+(.+?)\s+packet\s+kul\s+"
        r"kitna"
        r"|porter\s+(.+?)\s+ghanta\s+(.+?)\s+ghante\s+kul\s+"
        r"kitna"
        r"|(?:haircut|book|pen|copy|shampoo|toothpaste)\s+(.+?)\s+"
        r"ka\s+(.+?)\s+(?:haircut|book|pen|copy|shampoo|"
        r"toothpaste)\s+kul\s+kitna"
        r"|(?:angoor|paneer)\s+(.+?)\s+(?:kilo|kg)\s+(.+?)\s+"
        r"(?:kilo|kg)\s+kul\s+kitna\s+hua"
        r"|santra\s+(.+?)\s+dozen\s+(.+?)\s+dozen\s+kul\s+"
        r"kitna\s+dena"
        r"|shahad\s+(.+?)\s+(?:litre|l)\s+(.+?)\s+(?:litre|l)\s+"
        r"kul\s+kitna\s+dena"
        r"|movie\s+ticket\s+(.+?)\s+ka\s+(.+?)\s+ticket\s+kul\s+"
        r"kitna", low)
    if match:
        groups = _groups(match)
        return _pair(groups[0], groups[1], "({a})*({b})")
    match = re.fullmatch(
        r"(?:sip|savings)\s+(.+?)\s+mahina\s+saal\s+kul\s+kitna"
        r"|(?:taxi|bus)\s+bhada\s+(.+?)\s+aana\s+jaana\s+kul\s+"
        r"kitna", low)
    if match:
        groups = _groups(match)
        amount = _num(groups[0])
        factor = 12 if match.group(1) is not None else 2
        if amount is not None and amount >= 0:
            return _calc(f"({amount:g})*{factor}")
        return None
    match = re.fullmatch(
        r"(?:picnic|hotel)\s+kharcha\s+(.+?)\s+(.+?)\s+dost\s+"
        r"barabar\s+hissa\s+kitna"
        r"|joota\s+(.+?)\s+discount\s+(.+?)\s*(?:percent|%)\s+"
        r"dena\s+kitna"
        r"|shirt\s+(.+?)\s+par\s+(.+?)\s*(?:percent|%)\s+"
        r"chhoot\s+ke\s+baad\s+kitna"
        r"|bike\s+(.+?)\s+(.+?)\s+mahine\s+emi\s+mahina\s+"
        r"kitna\s+padega"
        r"|loan\s+(.+?)\s+byaaj\s+(.+?)\s*(?:percent|%)\s+"
        r"saal\s+byaaj\s+kitna", low)
    if match:
        groups = _groups(match)
        if match.group(1) is not None:
            amount, people = _num(groups[0]), _num(groups[1])
            if amount is not None and people and amount >= 0 \
                    and float(people).is_integer() and people > 0:
                return {"command": "divided_among",
                        "amount": amount, "people": int(people)}
            return None
        if match.group(3) is not None or match.group(5) is not None:
            return _pair(groups[0], groups[1],
                         "({a})-(({b}/100)*({a}))")
        if match.group(9) is not None:
            return _pair(groups[0], groups[1], "({a})*({b}/100)")
        a, b = _num(groups[0]), _num(groups[1])
        if a is not None and b and a >= 0 and b > 0:
            return _calc(f"({a:g})/({b:g})")
        return None

    # Ghaat (power) batao twin of varg/ghan.
    match = re.fullmatch(
        r"(.+?)\s+ki\s+ghaat\s+(.+?)\s+kitna\s+hota\s+hai\s+"
        r"batao", low)
    if match:
        a, b = _num(match.group(1)), _num(match.group(2))
        if a is not None and b is not None and a >= 0 \
                and 0 <= b <= 1000:
            return _calc(f"({a:g})**({b:g})")
        return None

    # Date/time please-tail twins (please stripped above,
    # sangam-less forms of the b112 exacts).
    _dates = {"kal date kya hogi": 1,
              "aaj tarikh kya hai batao": 0,
              "parso din kya hoga batao": 2}
    if low in _dates:
        return {"command": "date", "offset_days": _dates[low]}
    if low == "abhi samay kitna hai":
        return {"command": "time"}

    # Text/voice sangam-less jaldi/batao orders.
    _exact = {
        "sikka uchhalo batao": {"command": "coin_flip"},
        "tumhara naam kya hai batao":
            {"command": "greeting", "kind": "identity"},
        "awaz kam karo jaldi": {"command": "os_unavailable"},
        "mic band karo jaldi": {"command": "listening_status"},
        "theme badlo dark karo jaldi":
            {"command": "theme", "value": "dark"},
        "bolna shuru karo jaldi":
            {"command": "spoken_replies", "value": True},
        "chup ho jao jaldi": {"command": "stop"},
        "ruk jao abhi": {"command": "stop"},
    }
    if low in _exact:
        return dict(_exact[low])
    return None


def _parse_b114_twins(low: str) -> dict[str, Any] | None:  # noqa: PLR0911
    """P51B114-B: fresh sweep twins (new money nouns;
    bhai/yaar vocative stripped upstream, so study/unit/
    voice bhai forms answer via existing grammars).
    Strict whole-message shapes only."""

    def _num(part: str) -> float | None:
        value = _number_value(part.strip())
        if value is None or abs(float(value)) > 10**9:
            return None
        return float(value)

    def _calc(expr: str) -> dict[str, Any]:
        return {"command": "calculate", "expression": expr}

    def _pair(first: str, second: str,
              template: str) -> dict[str, Any] | None:
        a, b = _num(first), _num(second)
        if a is None or b is None or a < 0 or b < 0:
            return None
        return _calc(template.format(a=f"{a:g}", b=f"{b:g}"))

    def _groups(match: re.Match) -> list[str]:
        return [g for g in match.groups() if g is not None]

    # Money multiply: new mahina/roz/ghanta/ka/dozen/
    # kilo/litre nouns.
    match = re.fullmatch(
        r"(?:broadband|tuition\s+fees|dance\s+class|"
        r"swimming\s+fees|cable\s+tv|maid|maali|bai)\s+"
        r"(.+?)\s+mahina\s+(.+?)\s+mahine\s+kul\s+kitna"
        r"|(?:fruit\s+wala|chaat\s+wala|kulfi\s+wala|nai|"
        r"darzi|mistri)\s+(.+?)\s+roz\s+(.+?)\s+din\s+kul\s+"
        r"kitna(?:\s+(?:dena|hua))?"
        r"|plumber\s+(.+?)\s+ghanta\s+(.+?)\s+ghante\s+kul\s+"
        r"kitna"
        r"|(?:samosa|idli|dosa|chhata|bag|bottle|notebook|"
        r"diary|charger|earphone|kurta|jeans|topi|moje|"
        r"tauliya)\s+(.+?)\s+ka\s+(.+?)\s+(?:samosa|idli|"
        r"dosa|chhata|bag|bottle|notebook|diary|charger|"
        r"earphone|kurta|jeans|topi|moje|tauliya)\s+kul\s+"
        r"kitna"
        r"|kela\s+(.+?)\s+dozen\s+(.+?)\s+dozen\s+kul\s+kitna"
        r"|(?:aam|amrood|papita|tarbooj)\s+(.+?)\s+"
        r"(?:kilo|kg)\s+(.+?)\s+(?:kilo|kg)\s+kul\s+kitna"
        r"(?:\s+(?:dena|hua))?"
        r"|(?:ghee|sarso\s+tel)\s+(.+?)\s+(?:litre|l)\s+"
        r"(.+?)\s+(?:litre|l)\s+kul\s+kitna", low)
    if match:
        groups = _groups(match)
        return _pair(groups[0], groups[1], "({a})*({b})")
    match = re.fullmatch(
        r"(?:rd|bachat)\s+(.+?)\s+mahina\s+saal\s+kul\s+kitna"
        r"|(?:rickshaw|metro)\s+bhada\s+(.+?)\s+aana\s+jaana\s+"
        r"kul\s+kitna", low)
    if match:
        groups = _groups(match)
        amount = _num(groups[0])
        factor = 12 if match.group(1) is not None else 2
        if amount is not None and amount >= 0:
            return _calc(f"({amount:g})*{factor}")
        return None
    match = re.fullmatch(
        r"(?:birthday|trip)\s+kharcha\s+(.+?)\s+(.+?)\s+dost\s+"
        r"barabar\s+hissa\s+kitna"
        r"|kurti\s+(.+?)\s+discount\s+(.+?)\s*(?:percent|%)\s+"
        r"dena\s+kitna"
        r"|ghadi\s+(.+?)\s+par\s+(.+?)\s*(?:percent|%)\s+"
        r"chhoot\s+ke\s+baad\s+kitna"
        r"|fridge\s+(.+?)\s+(.+?)\s+mahine\s+kist\s+har\s+"
        r"mahina\s+kitna"
        r"|scooter\s+(.+?)\s+(.+?)\s+mahine\s+emi\s+mahina\s+"
        r"kitna\s+padega"
        r"|karz\s+(.+?)\s+byaaj\s+(.+?)\s*(?:percent|%)\s+"
        r"saal\s+byaaj\s+kitna", low)
    if match:
        groups = _groups(match)
        if match.group(1) is not None:
            amount, people = _num(groups[0]), _num(groups[1])
            if amount is not None and people and amount >= 0 \
                    and float(people).is_integer() and people > 0:
                return {"command": "divided_among",
                        "amount": amount, "people": int(people)}
            return None
        if match.group(3) is not None or match.group(5) is not None:
            return _pair(groups[0], groups[1],
                         "({a})-(({b}/100)*({a}))")
        if match.group(11) is not None:
            return _pair(groups[0], groups[1], "({a})*({b}/100)")
        a, b = _num(groups[0]), _num(groups[1])
        if a is not None and b and a >= 0 and b > 0:
            return _calc(f"({a:g})/({b:g})")
        return None
    match = re.fullmatch(
        r"scooter\s+petrol\s+(.+?)\s+(?:litre|l)\s+(.+?)\s+km\s+"
        r"chali\s+mileage\s+kitna"
        r"|library\s+fees\s+(.+?)\s+saal\s+mahina\s+hisaab\s+"
        r"kitna", low)
    if match:
        groups = _groups(match)
        if match.group(1) is not None:
            a, b = _num(groups[0]), _num(groups[1])
            if a and b is not None and a > 0 and b >= 0:
                return _calc(f"({b:g})/({a:g})")
            return None
        amount = _num(groups[0])
        if amount is not None and amount >= 0:
            return _calc(f"({amount:g})/12")
        return None
    if low == "theme badlo light karo jaldi":
        return {"command": "theme", "value": "light"}
    return None


def _parse_b115_twins(low: str) -> dict[str, Any] | None:  # noqa: PLR0911
    """P51B115-B: fresh sweep twins (new money nouns;
    dost vocative stripped upstream, so study/unit/
    voice dost forms answer via existing grammars).
    Strict whole-message shapes only."""

    def _num(part: str) -> float | None:
        value = _number_value(part.strip())
        if value is None or abs(float(value)) > 10**9:
            return None
        return float(value)

    def _calc(expr: str) -> dict[str, Any]:
        return {"command": "calculate", "expression": expr}

    def _pair(first: str, second: str,
              template: str) -> dict[str, Any] | None:
        a, b = _num(first), _num(second)
        if a is None or b is None or a < 0 or b < 0:
            return None
        return _calc(template.format(a=f"{a:g}", b=f"{b:g}"))

    def _groups(match: re.Match) -> list[str]:
        return [g for g in match.groups() if g is not None]

    # Money multiply: new mahina/roz/ghanta/ka/dozen/
    # kilo/litre nouns.
    match = re.fullmatch(
        r"(?:yoga\s+class|karate\s+class|music\s+class|"
        r"drawing\s+class|hostel\s+fees|society\s+maintenance|"
        r"parking|akhbaar\s+wala|doodh\s+wala|"
        r"computer\s+course)\s+(.+?)\s+mahina\s+(.+?)\s+"
        r"mahine\s+kul\s+kitna"
        r"|(?:phool\s+wala|juice\s+wala|momos\s+wala|"
        r"golgappa\s+wala|badhai|bijli\s+wala|mechanic|"
        r"halwai)\s+(.+?)\s+roz\s+(.+?)\s+din\s+kul\s+kitna"
        r"(?:\s+(?:dena|hua))?"
        r"|(?:tutor|coach|photographer)\s+(.+?)\s+ghanta\s+"
        r"(.+?)\s+ghante\s+kul\s+kitna"
        r"|(?:pencil|eraser|scale|geometry\s+box|"
        r"tiffin\s+box|mug|plate|kambal|takiya|chadar|parda|"
        r"pankha|bulb|tubelight)\s+(.+?)\s+ka\s+(.+?)\s+"
        r"(?:pencil|eraser|scale|geometry\s+box|tiffin\s+box|"
        r"mug|plate|kambal|takiya|chadar|parda|pankha|bulb|"
        r"tubelight)\s+kul\s+kitna"
        r"|(?:anda|nimbu)\s+(.+?)\s+dozen\s+(.+?)\s+dozen\s+"
        r"kul\s+kitna"
        r"|(?:seb|nashpati|kheera|tamatar|pyaaz|aalu|lehsun)"
        r"\s+(.+?)\s+(?:kilo|kg)\s+(.+?)\s+(?:kilo|kg)\s+kul\s+"
        r"kitna(?:\s+(?:dena|hua))?"
        r"|(?:doodh|petrol|diesel|nariyal\s+tel|refined\s+tel)"
        r"\s+(.+?)\s+(?:litre|l)\s+(.+?)\s+(?:litre|l)\s+kul\s+"
        r"kitna", low)
    if match:
        groups = _groups(match)
        return _pair(groups[0], groups[1], "({a})*({b})")
    match = re.fullmatch(
        r"(?:pocket\s+money|gullak)\s+(.+?)\s+mahina\s+saal\s+"
        r"kul\s+kitna"
        r"|(?:cab|train|tempo)\s+bhada\s+(.+?)\s+aana\s+jaana\s+"
        r"kul\s+kitna", low)
    if match:
        groups = _groups(match)
        amount = _num(groups[0])
        factor = 12 if match.group(1) is not None else 2
        if amount is not None and amount >= 0:
            return _calc(f"({amount:g})*{factor}")
        return None
    match = re.fullmatch(
        r"(?:party|dinner|lunch)\s+kharcha\s+(.+?)\s+(.+?)\s+"
        r"dost\s+barabar\s+hissa\s+kitna"
        r"|(?:saree|sweater)\s+(.+?)\s+discount\s+(.+?)\s*"
        r"(?:percent|%)\s+dena\s+kitna"
        r"|jacket\s+(.+?)\s+par\s+(.+?)\s*(?:percent|%)\s+"
        r"chhoot\s+ke\s+baad\s+kitna"
        r"|(?:washing\s+machine|laptop)\s+(.+?)\s+(.+?)\s+"
        r"mahine\s+kist\s+har\s+mahina\s+kitna"
        r"|(?:tv|ac)\s+(.+?)\s+(.+?)\s+mahine\s+emi\s+mahina\s+"
        r"kitna\s+padega"
        r"|udhaar\s+(.+?)\s+byaaj\s+(.+?)\s*(?:percent|%)\s+"
        r"saal\s+byaaj\s+kitna", low)
    if match:
        groups = _groups(match)
        if match.group(1) is not None:
            amount, people = _num(groups[0]), _num(groups[1])
            if amount is not None and people and amount >= 0 \
                    and float(people).is_integer() and people > 0:
                return {"command": "divided_among",
                        "amount": amount, "people": int(people)}
            return None
        if match.group(3) is not None or match.group(5) is not None:
            return _pair(groups[0], groups[1],
                         "({a})-(({b}/100)*({a}))")
        if match.group(11) is not None:
            return _pair(groups[0], groups[1], "({a})*({b}/100)")
        a, b = _num(groups[0]), _num(groups[1])
        if a is not None and b and a >= 0 and b > 0:
            return _calc(f"({a:g})/({b:g})")
        return None
    match = re.fullmatch(
        r"(?:bike|car)\s+petrol\s+(.+?)\s+(?:litre|l)\s+(.+?)\s+"
        r"km\s+chali\s+mileage\s+kitna"
        r"|(?:school\s+fees|insurance)\s+(.+?)\s+saal\s+mahina\s+"
        r"hisaab\s+kitna", low)
    if match:
        groups = _groups(match)
        if match.group(1) is not None:
            a, b = _num(groups[0]), _num(groups[1])
            if a and b is not None and a > 0 and b >= 0:
                return _calc(f"({b:g})/({a:g})")
            return None
        amount = _num(groups[0])
        if amount is not None and amount >= 0:
            return _calc(f"({amount:g})/12")
        return None
    return None


def _parse_b116_twins(low: str) -> dict[str, Any] | None:  # noqa: PLR0911
    """P51B116-B: fresh sweep twins (new money nouns;
    bhaiya vocative stripped upstream, so study/unit/
    voice bhaiya forms answer via existing grammars).
    Strict whole-message shapes only."""

    def _num(part: str) -> float | None:
        value = _number_value(part.strip())
        if value is None or abs(float(value)) > 10**9:
            return None
        return float(value)

    def _calc(expr: str) -> dict[str, Any]:
        return {"command": "calculate", "expression": expr}

    def _pair(first: str, second: str,
              template: str) -> dict[str, Any] | None:
        a, b = _num(first), _num(second)
        if a is None or b is None or a < 0 or b < 0:
            return None
        return _calc(template.format(a=f"{a:g}", b=f"{b:g}"))

    def _groups(match: re.Match) -> list[str]:
        return [g for g in match.groups() if g is not None]

    # Money multiply: new mahina/roz/ghanta/ka/dozen/
    # kilo/litre nouns.
    match = re.fullmatch(
        r"(?:cricket\s+academy|football\s+academy|"
        r"spoken\s+english|typing\s+course|cooking\s+class|"
        r"photography\s+course|dth\s+recharge|water\s+bill|"
        r"security\s+guard|gardener)\s+(.+?)\s+mahina\s+"
        r"(.+?)\s+mahine\s+kul\s+kitna"
        r"|(?:sabziwala|machhli\s+wala|chicken\s+wala|"
        r"dry\s+cleaner|car\s+wash\s+wala|tiles\s+wala|"
        r"plaster\s+wala)\s+(.+?)\s+roz\s+(.+?)\s+din\s+kul\s+"
        r"kitna(?:\s+(?:dena|hua))?"
        r"|(?:car\s+mechanic|ac\s+technician|cctv\s+wala|"
        r"generator\s+wala)\s+(.+?)\s+ghanta\s+(.+?)\s+"
        r"ghante\s+kul\s+kitna"
        r"|(?:marker|stapler|kainchi|tape|glue|folder|"
        r"lifafa|calendar|sheesha|balti|jug|chammach|katora)"
        r"\s+(.+?)\s+ka\s+(.+?)\s+(?:marker|stapler|kainchi|"
        r"tape|glue|folder|lifafa|calendar|sheesha|balti|jug|"
        r"chammach|katora)\s+kul\s+kitna"
        r"|(?:santra|mombatti|matchis)\s+(.+?)\s+dozen\s+(.+?)\s+"
        r"dozen\s+kul\s+kitna"
        r"|(?:bhindi|baingan|gobhi|palak|methi|adrak|"
        r"hari\s+mirch)\s+(.+?)\s+(?:kilo|kg)\s+(.+?)\s+"
        r"(?:kilo|kg)\s+kul\s+kitna(?:\s+(?:dena|hua))?"
        r"|(?:til\s+tel|moongphali\s+tel|engine\s+oil|"
        r"coolant|paint)\s+(.+?)\s+(?:litre|l)\s+(.+?)\s+"
        r"(?:litre|l)\s+kul\s+kitna", low)
    if match:
        groups = _groups(match)
        return _pair(groups[0], groups[1], "({a})*({b})")
    match = re.fullmatch(
        r"ppf\s+(.+?)\s+mahina\s+saal\s+kul\s+kitna"
        r"|(?:auto|scooter)\s+bhada\s+(.+?)\s+aana\s+jaana\s+"
        r"kul\s+kitna", low)
    if match:
        groups = _groups(match)
        amount = _num(groups[0])
        factor = 12 if match.group(1) is not None else 2
        if amount is not None and amount >= 0:
            return _calc(f"({amount:g})*{factor}")
        return None
    match = re.fullmatch(
        r"(?:movie|taxi|canteen)\s+kharcha\s+(.+?)\s+(.+?)\s+"
        r"dost\s+barabar\s+hissa\s+kitna"
        r"|(?:shirt|pant|sunglasses)\s+(.+?)\s+discount\s+"
        r"(.+?)\s*(?:percent|%)\s+dena\s+kitna"
        r"|(?:jute|perfume)\s+(.+?)\s+par\s+(.+?)\s*"
        r"(?:percent|%)\s+chhoot\s+ke\s+baad\s+kitna"
        r"|(?:bike|sofa)\s+(.+?)\s+(.+?)\s+mahine\s+kist\s+"
        r"har\s+mahina\s+kitna"
        r"|(?:mobile\s+phone|bed)\s+(.+?)\s+(.+?)\s+mahine\s+"
        r"emi\s+mahina\s+kitna\s+padega", low)
    if match:
        groups = _groups(match)
        if match.group(1) is not None:
            amount, people = _num(groups[0]), _num(groups[1])
            if amount is not None and people and amount >= 0 \
                    and float(people).is_integer() and people > 0:
                return {"command": "divided_among",
                        "amount": amount, "people": int(people)}
            return None
        if match.group(3) is not None or match.group(5) is not None:
            return _pair(groups[0], groups[1],
                         "({a})-(({b}/100)*({a}))")
        a, b = _num(groups[0]), _num(groups[1])
        if a is not None and b and a >= 0 and b > 0:
            return _calc(f"({a:g})/({b:g})")
        return None
    match = re.fullmatch(
        r"(?:truck|auto)\s+petrol\s+(.+?)\s+(?:litre|l)\s+"
        r"(.+?)\s+km\s+chali\s+mileage\s+kitna"
        r"|(?:gym\s+fees|club\s+fees)\s+(.+?)\s+saal\s+mahina\s+"
        r"hisaab\s+kitna", low)
    if match:
        groups = _groups(match)
        if match.group(1) is not None:
            a, b = _num(groups[0]), _num(groups[1])
            if a and b is not None and a > 0 and b >= 0:
                return _calc(f"({b:g})/({a:g})")
            return None
        amount = _num(groups[0])
        if amount is not None and amount >= 0:
            return _calc(f"({amount:g})/12")
        return None
    return None


def _parse_b118_twins(low: str) -> dict[str, Any] | None:  # noqa: PLR0911
    """P51B118-B: fresh sweep twins (new money nouns;
    didi vocative stripped upstream, so study/unit/
    voice didi forms answer via existing grammars).
    Strict whole-message shapes only."""

    def _num(part: str) -> float | None:
        value = _number_value(part.strip())
        if value is None or abs(float(value)) > 10**9:
            return None
        return float(value)

    def _calc(expr: str) -> dict[str, Any]:
        return {"command": "calculate", "expression": expr}

    def _pair(first: str, second: str,
              template: str) -> dict[str, Any] | None:
        a, b = _num(first), _num(second)
        if a is None or b is None or a < 0 or b < 0:
            return None
        return _calc(template.format(a=f"{a:g}", b=f"{b:g}"))

    def _groups(match: re.Match) -> list[str]:
        return [g for g in match.groups() if g is not None]

    # Money multiply: new mahina/roz/ghanta/ka/dozen/
    # kilo/litre nouns.
    match = re.fullmatch(
        r"(?:badminton\s+academy|table\s+tennis\s+class|"
        r"chess\s+class|abacus\s+class|french\s+class|"
        r"german\s+class|japanese\s+class|"
        r"taekwondo\s+class)\s+(.+?)\s+mahina\s+"
        r"(.+?)\s+mahine\s+kul\s+kitna"
        r"|(?:paan\s+wala|nashta\s+wala|bartan\s+wala|"
        r"jhaadu\s+wala|kapda\s+wala|ration\s+wala|"
        r"kirana\s+wala)\s+(.+?)\s+roz\s+(.+?)\s+din\s+kul\s+"
        r"kitna(?:\s+(?:dena|hua))?"
        r"|(?:lift\s+wala|ro\s+technician|inverter\s+wala|"
        r"fridge\s+mechanic)\s+(.+?)\s+ghanta\s+(.+?)\s+"
        r"ghante\s+kul\s+kitna"
        r"|(?:sharpener|compass|divider|highlighter|crayon|"
        r"sketch\s+pen|chart\s+paper|thermocol|fevicol|"
        r"postcard)\s+(.+?)\s+ka\s+(.+?)\s+(?:sharpener|"
        r"compass|divider|highlighter|crayon|sketch\s+pen|"
        r"chart\s+paper|thermocol|fevicol|postcard)\s+kul\s+"
        r"kitna"
        r"|(?:anar|lichi|gulab)\s+(.+?)\s+dozen\s+(.+?)\s+"
        r"dozen\s+kul\s+kitna"
        r"|(?:karela|lauki|turai|arbi|mooli|shimla\s+mirch)"
        r"\s+(.+?)\s+(?:kilo|kg)\s+(.+?)\s+"
        r"(?:kilo|kg)\s+kul\s+kitna(?:\s+(?:dena|hua))?"
        r"|(?:badam\s+tel|alsi\s+tel|olive\s+oil|"
        r"mitti\s+tel)\s+(.+?)\s+(?:litre|l)\s+(.+?)\s+"
        r"(?:litre|l)\s+kul\s+kitna", low)
    if match:
        groups = _groups(match)
        return _pair(groups[0], groups[1], "({a})*({b})")
    match = re.fullmatch(
        r"nps\s+(.+?)\s+mahina\s+saal\s+kul\s+kitna"
        r"|(?:ferry|jeep|flight)\s+bhada\s+(.+?)\s+aana\s+jaana\s+"
        r"kul\s+kitna", low)
    if match:
        groups = _groups(match)
        amount = _num(groups[0])
        factor = 12 if match.group(1) is not None else 2
        if amount is not None and amount >= 0:
            return _calc(f"({amount:g})*{factor}")
        return None
    match = re.fullmatch(
        r"(?:shaadi|function|outing)\s+kharcha\s+(.+?)\s+(.+?)\s+"
        r"dost\s+barabar\s+hissa\s+kitna"
        r"|(?:lehenga|blazer|coat)\s+(.+?)\s+discount\s+"
        r"(.+?)\s*(?:percent|%)\s+dena\s+kitna"
        r"|(?:dupatta|shawl)\s+(.+?)\s+par\s+(.+?)\s*"
        r"(?:percent|%)\s+chhoot\s+ke\s+baad\s+kitna"
        r"|(?:inverter|generator)\s+(.+?)\s+(.+?)\s+mahine\s+kist\s+"
        r"har\s+mahina\s+kitna"
        r"|(?:tablet|camera)\s+(.+?)\s+(.+?)\s+mahine\s+"
        r"emi\s+mahina\s+kitna\s+padega", low)
    if match:
        groups = _groups(match)
        if match.group(1) is not None:
            amount, people = _num(groups[0]), _num(groups[1])
            if amount is not None and people and amount >= 0 \
                    and float(people).is_integer() and people > 0:
                return {"command": "divided_among",
                        "amount": amount, "people": int(people)}
            return None
        if match.group(3) is not None or match.group(5) is not None:
            return _pair(groups[0], groups[1],
                         "({a})-(({b}/100)*({a}))")
        a, b = _num(groups[0]), _num(groups[1])
        if a is not None and b and a >= 0 and b > 0:
            return _calc(f"({a:g})/({b:g})")
        return None
    match = re.fullmatch(
        r"(?:jeep|van)\s+petrol\s+(.+?)\s+(?:litre|l)\s+"
        r"(.+?)\s+km\s+chali\s+mileage\s+kitna"
        r"|(?:mess\s+fees|transport\s+fees)\s+(.+?)\s+saal\s+mahina\s+"
        r"hisaab\s+kitna", low)
    if match:
        groups = _groups(match)
        if match.group(1) is not None:
            a, b = _num(groups[0]), _num(groups[1])
            if a and b is not None and a > 0 and b >= 0:
                return _calc(f"({b:g})/({a:g})")
            return None
        amount = _num(groups[0])
        if amount is not None and amount >= 0:
            return _calc(f"({amount:g})/12")
        return None
    return None


def _parse_b120_twins(low: str) -> dict[str, Any] | None:  # noqa: PLR0911
    """P51B120-B: fresh sweep twins (new money nouns;
    sir/madam vocative stripped upstream, so study/
    unit/voice sir/madam forms answer via existing
    grammars). Strict whole-message shapes only."""

    def _num(part: str) -> float | None:
        value = _number_value(part.strip())
        if value is None or abs(float(value)) > 10**9:
            return None
        return float(value)

    def _calc(expr: str) -> dict[str, Any]:
        return {"command": "calculate", "expression": expr}

    def _pair(first: str, second: str,
              template: str) -> dict[str, Any] | None:
        a, b = _num(first), _num(second)
        if a is None or b is None or a < 0 or b < 0:
            return None
        return _calc(template.format(a=f"{a:g}", b=f"{b:g}"))

    def _groups(match: re.Match) -> list[str]:
        return [g for g in match.groups() if g is not None]

    # Money multiply: new mahina/roz/ghanta/ka/dozen/
    # kilo/litre nouns.
    match = re.fullmatch(
        r"(?:judo\s+class|kung\s+fu\s+class|salsa\s+class|"
        r"ballet\s+class|skating\s+class|swimming\s+pool|"
        r"archery\s+class|gymnastics\s+class)\s+(.+?)\s+"
        r"mahina\s+(.+?)\s+mahine\s+kul\s+kitna"
        r"|(?:bhel\s+wala|pakoda\s+wala|jalebi\s+wala|"
        r"lassi\s+wala|shikanji\s+wala|poha\s+wala|"
        r"khichdi\s+wala)\s+(.+?)\s+roz\s+(.+?)\s+din\s+kul\s+"
        r"kitna(?:\s+(?:dena|hua))?"
        r"|(?:welder|fitter|turner|operator)\s+(.+?)\s+"
        r"ghanta\s+(.+?)\s+ghante\s+kul\s+kitna"
        r"|(?:register|envelope|stamp|battery|torch|"
        r"umbrella|raincoat|socks|candle)\s+(.+?)\s+ka\s+"
        r"(.+?)\s+(?:register|envelope|stamp|battery|torch|"
        r"umbrella|raincoat|socks|candle)\s+kul\s+kitna"
        r"|(?:chiku|imli|ber)\s+(.+?)\s+dozen\s+(.+?)\s+"
        r"dozen\s+kul\s+kitna"
        r"|(?:gajar|sem|beans|patta\s+gobhi|kaddu|"
        r"shakarkand)\s+(.+?)\s+(?:kilo|kg)\s+(.+?)\s+"
        r"(?:kilo|kg)\s+kul\s+kitna(?:\s+(?:dena|hua))?"
        r"|(?:surajmukhi\s+tel|nariyal\s+paani|"
        r"ganne\s+ka\s+ras|aam\s+panna)\s+(.+?)\s+"
        r"(?:litre|l)\s+(.+?)\s+(?:litre|l)\s+kul\s+kitna", low)
    if match:
        groups = _groups(match)
        return _pair(groups[0], groups[1], "({a})*({b})")
    match = re.fullmatch(
        r"(?:mutual\s+fund|lic)\s+(.+?)\s+mahina\s+saal\s+"
        r"kul\s+kitna"
        r"|(?:boat|cycle|helicopter)\s+bhada\s+(.+?)\s+"
        r"aana\s+jaana\s+kul\s+kitna", low)
    if match:
        groups = _groups(match)
        amount = _num(groups[0])
        factor = 12 if match.group(1) is not None else 2
        if amount is not None and amount >= 0:
            return _calc(f"({amount:g})*{factor}")
        return None
    match = re.fullmatch(
        r"(?:reunion|farewell|griha\s+pravesh)\s+kharcha\s+"
        r"(.+?)\s+(.+?)\s+dost\s+barabar\s+hissa\s+kitna"
        r"|(?:sandal|belt|wallet)\s+(.+?)\s+discount\s+"
        r"(.+?)\s*(?:percent|%)\s+dena\s+kitna"
        r"|(?:goggles|watch)\s+(.+?)\s+par\s+(.+?)\s*"
        r"(?:percent|%)\s+chhoot\s+ke\s+baad\s+kitna"
        r"|(?:cooler|geyser)\s+(.+?)\s+(.+?)\s+mahine\s+"
        r"kist\s+har\s+mahina\s+kitna"
        r"|(?:printer|monitor)\s+(.+?)\s+(.+?)\s+mahine\s+"
        r"emi\s+mahina\s+kitna\s+padega", low)
    if match:
        groups = _groups(match)
        if match.group(1) is not None:
            amount, people = _num(groups[0]), _num(groups[1])
            if amount is not None and people and amount >= 0 \
                    and float(people).is_integer() and people > 0:
                return {"command": "divided_among",
                        "amount": amount, "people": int(people)}
            return None
        if match.group(3) is not None or match.group(5) is not None:
            return _pair(groups[0], groups[1],
                         "({a})-(({b}/100)*({a}))")
        a, b = _num(groups[0]), _num(groups[1])
        if a is not None and b and a >= 0 and b > 0:
            return _calc(f"({a:g})/({b:g})")
        return None
    match = re.fullmatch(
        r"(?:tractor|minibus)\s+petrol\s+(.+?)\s+"
        r"(?:litre|l)\s+(.+?)\s+km\s+chali\s+mileage\s+kitna"
        r"|(?:exam\s+fees|activity\s+fees)\s+(.+?)\s+saal\s+"
        r"mahina\s+hisaab\s+kitna", low)
    if match:
        groups = _groups(match)
        if match.group(1) is not None:
            a, b = _num(groups[0]), _num(groups[1])
            if a and b is not None and a > 0 and b >= 0:
                return _calc(f"({b:g})/({a:g})")
            return None
        amount = _num(groups[0])
        if amount is not None and amount >= 0:
            return _calc(f"({amount:g})/12")
        return None
    # Date/voice jaldi/batao twins of the sangam forms.
    _exact = {
        "aaj din kya hai batao": {"command": "date"},
        "awaz tez karo jaldi": {"command": "os_unavailable"},
        "mic chalu karo jaldi": {"command": "listening_status"},
        "bolna band karo jaldi":
            {"command": "spoken_replies", "value": False},
    }
    if low in _exact:
        return dict(_exact[low])
    return None



def _parse_b121_twins(low: str) -> dict[str, Any] | None:  # noqa: PLR0911
    """P51B121-B: fresh sweep twins (new money nouns;
    uncle/aunty vocative stripped upstream, so study/
    unit/voice uncle/aunty forms answer via existing
    grammars). Strict whole-message shapes only."""

    def _num(part: str) -> float | None:
        value = _number_value(part.strip())
        if value is None or abs(float(value)) > 10**9:
            return None
        return float(value)

    def _calc(expr: str) -> dict[str, Any]:
        return {"command": "calculate", "expression": expr}

    def _pair(first: str, second: str,
              template: str) -> dict[str, Any] | None:
        a, b = _num(first), _num(second)
        if a is None or b is None or a < 0 or b < 0:
            return None
        return _calc(template.format(a=f"{a:g}", b=f"{b:g}"))

    def _groups(match: re.Match) -> list[str]:
        return [g for g in match.groups() if g is not None]

    # Money multiply: new mahina/roz/ghanta/ka/dozen/
    # kilo/litre nouns.
    match = re.fullmatch(
        r"(?:zumba\s+class|piano\s+class|guitar\s+class|"
        r"violin\s+class|tabla\s+class|harmonium\s+class|"
        r"flute\s+class|singing\s+class)\s+(.+?)\s+"
        r"mahina\s+(.+?)\s+mahine\s+kul\s+kitna"
        r"|(?:vada\s+wala|uttapam\s+wala|dhokla\s+wala|"
        r"kachori\s+wala|falooda\s+wala|rabri\s+wala|"
        r"coffee\s+wala)\s+(.+?)\s+roz\s+(.+?)\s+din\s+kul\s+"
        r"kitna(?:\s+(?:dena|hua))?"
        r"|(?:lohar|sonar|kumhar|mochi)\s+(.+?)\s+"
        r"ghanta\s+(.+?)\s+ghante\s+kul\s+kitna"
        r"|(?:handkerchief|towel|bedsheet|bucket|spoon|"
        r"mirror|comb|soap|keychain)\s+(.+?)\s+ka\s+"
        r"(.+?)\s+(?:handkerchief|towel|bedsheet|bucket|spoon|"
        r"mirror|comb|soap|keychain)\s+kul\s+kitna"
        r"|(?:mausami|jamun|phalsa)\s+(.+?)\s+dozen\s+(.+?)\s+"
        r"dozen\s+kul\s+kitna"
        r"|(?:tinda|parwal|kundru|chaulai|bathua|"
        r"shalgam)\s+(.+?)\s+(?:kilo|kg)\s+(.+?)\s+"
        r"(?:kilo|kg)\s+kul\s+kitna(?:\s+(?:dena|hua))?"
        r"|(?:chaas|sattu\s+sharbat|kokum\s+sharbat|"
        r"jaljeera)\s+(.+?)\s+"
        r"(?:litre|l)\s+(.+?)\s+(?:litre|l)\s+kul\s+kitna", low)
    if match:
        groups = _groups(match)
        return _pair(groups[0], groups[1], "({a})*({b})")
    match = re.fullmatch(
        r"(?:ulip|annuity)\s+(.+?)\s+mahina\s+saal\s+"
        r"kul\s+kitna"
        r"|(?:tram|monorail|gondola)\s+bhada\s+(.+?)\s+"
        r"aana\s+jaana\s+kul\s+kitna", low)
    if match:
        groups = _groups(match)
        amount = _num(groups[0])
        factor = 12 if match.group(1) is not None else 2
        if amount is not None and amount >= 0:
            return _calc(f"({amount:g})*{factor}")
        return None
    match = re.fullmatch(
        r"(?:kitty\s+party|alumni\s+meet|potluck)\s+kharcha\s+"
        r"(.+?)\s+(.+?)\s+dost\s+barabar\s+hissa\s+kitna"
        r"|(?:sneakers|backpack|handbag)\s+(.+?)\s+discount\s+"
        r"(.+?)\s*(?:percent|%)\s+dena\s+kitna"
        r"|(?:loafers|suitcase)\s+(.+?)\s+par\s+(.+?)\s*"
        r"(?:percent|%)\s+chhoot\s+ke\s+baad\s+kitna"
        r"|(?:microwave|chimney)\s+(.+?)\s+(.+?)\s+mahine\s+"
        r"kist\s+har\s+mahina\s+kitna"
        r"|(?:wardrobe|bookshelf)\s+(.+?)\s+(.+?)\s+mahine\s+"
        r"emi\s+mahina\s+kitna\s+padega", low)
    if match:
        groups = _groups(match)
        if match.group(1) is not None:
            amount, people = _num(groups[0]), _num(groups[1])
            if amount is not None and people and amount >= 0 \
                    and float(people).is_integer() and people > 0:
                return {"command": "divided_among",
                        "amount": amount, "people": int(people)}
            return None
        if match.group(3) is not None or match.group(5) is not None:
            return _pair(groups[0], groups[1],
                         "({a})-(({b}/100)*({a}))")
        a, b = _num(groups[0]), _num(groups[1])
        if a is not None and b and a >= 0 and b > 0:
            return _calc(f"({a:g})/({b:g})")
        return None
    match = re.fullmatch(
        r"(?:pickup|hatchback)\s+petrol\s+(.+?)\s+"
        r"(?:litre|l)\s+(.+?)\s+km\s+chali\s+mileage\s+kitna"
        r"|(?:admission\s+fees|laboratory\s+fees)\s+(.+?)\s+saal\s+"
        r"mahina\s+hisaab\s+kitna", low)
    if match:
        groups = _groups(match)
        if match.group(1) is not None:
            a, b = _num(groups[0]), _num(groups[1])
            if a and b is not None and a > 0 and b >= 0:
                return _calc(f"({b:g})/({a:g})")
            return None
        amount = _num(groups[0])
        if amount is not None and amount >= 0:
            return _calc(f"({amount:g})/12")
        return None
    return None

def _parse_b123_twins(low: str) -> dict[str, Any] | None:  # noqa: PLR0911
    """P51B123-B: fresh sweep twins (new money nouns;
    mama/mami vocative stripped upstream, so study/
    unit/voice mama/mami forms answer via existing
    grammars). Strict whole-message shapes only."""

    def _num(part: str) -> float | None:
        value = _number_value(part.strip())
        if value is None or abs(float(value)) > 10**9:
            return None
        return float(value)

    def _calc(expr: str) -> dict[str, Any]:
        return {"command": "calculate", "expression": expr}

    def _pair(first: str, second: str,
              template: str) -> dict[str, Any] | None:
        a, b = _num(first), _num(second)
        if a is None or b is None or a < 0 or b < 0:
            return None
        return _calc(template.format(a=f"{a:g}", b=f"{b:g}"))

    def _groups(match: re.Match) -> list[str]:
        return [g for g in match.groups() if g is not None]

    # Money multiply: new mahina/roz/ghanta/ka/dozen/
    # kilo/litre nouns.
    match = re.fullmatch(
        r"(?:coding\s+class|robotics\s+class|"
        r"calligraphy\s+class|origami\s+class|"
        r"pottery\s+class|baking\s+class|"
        r"embroidery\s+class|crochet\s+class)\s+(.+?)\s+"
        r"mahina\s+(.+?)\s+mahine\s+kul\s+kitna"
        r"|(?:paratha\s+wala|bhature\s+wala|biryani\s+wala|"
        r"kebab\s+wala|tikka\s+wala|litti\s+wala|"
        r"chole\s+wala)\s+(.+?)\s+roz\s+(.+?)\s+din\s+kul\s+"
        r"kitna(?:\s+(?:dena|hua))?"
        r"|(?:mali|halwai|rangsaaz|baghban)\s+(.+?)\s+"
        r"ghanta\s+(.+?)\s+ghante\s+kul\s+kitna"
        r"|(?:ruler|scissors|calculator|protractor|duster|"
        r"chalkbox|inkpot|clipboard|waterbottle)\s+(.+?)\s+ka\s+"
        r"(.+?)\s+(?:ruler|scissors|calculator|protractor|duster|"
        r"chalkbox|inkpot|clipboard|waterbottle)\s+kul\s+kitna"
        r"|(?:amrud|narangi|seetaphal)\s+(.+?)\s+dozen\s+(.+?)\s+"
        r"dozen\s+kul\s+kitna"
        r"|(?:jimikand|kathal|sahjan|gwar|arbi|"
        r"surajmukhi\s+beej)\s+(.+?)\s+(?:kilo|kg)\s+(.+?)\s+"
        r"(?:kilo|kg)\s+kul\s+kitna(?:\s+(?:dena|hua))?"
        r"|(?:thandai|aamras|bel\s+sharbat|"
        r"khus\s+sharbat)\s+(.+?)\s+"
        r"(?:litre|l)\s+(.+?)\s+(?:litre|l)\s+kul\s+kitna", low)
    if match:
        groups = _groups(match)
        return _pair(groups[0], groups[1], "({a})*({b})")
    match = re.fullmatch(
        r"(?:pension|chanda)\s+(.+?)\s+mahina\s+saal\s+"
        r"kul\s+kitna"
        r"|(?:tempo|ferry|houseboat)\s+bhada\s+(.+?)\s+"
        r"aana\s+jaana\s+kul\s+kitna", low)
    if match:
        groups = _groups(match)
        amount = _num(groups[0])
        factor = 12 if match.group(1) is not None else 2
        if amount is not None and amount >= 0:
            return _calc(f"({amount:g})*{factor}")
        return None
    match = re.fullmatch(
        r"(?:sangeet|mehndi|haldi)\s+kharcha\s+"
        r"(.+?)\s+(.+?)\s+dost\s+barabar\s+hissa\s+kitna"
        r"|(?:blazer|overcoat|lehenga)\s+(.+?)\s+discount\s+"
        r"(.+?)\s*(?:percent|%)\s+dena\s+kitna"
        r"|(?:trouser|cardigan)\s+(.+?)\s+par\s+(.+?)\s*"
        r"(?:percent|%)\s+chhoot\s+ke\s+baad\s+kitna"
        r"|(?:dishwasher|airfryer)\s+(.+?)\s+(.+?)\s+mahine\s+"
        r"kist\s+har\s+mahina\s+kitna"
        r"|(?:recliner|dresser)\s+(.+?)\s+(.+?)\s+mahine\s+"
        r"emi\s+mahina\s+kitna\s+padega", low)
    if match:
        groups = _groups(match)
        if match.group(1) is not None:
            amount, people = _num(groups[0]), _num(groups[1])
            if amount is not None and people and amount >= 0 \
                    and float(people).is_integer() and people > 0:
                return {"command": "divided_among",
                        "amount": amount, "people": int(people)}
            return None
        if match.group(3) is not None or match.group(5) is not None:
            return _pair(groups[0], groups[1],
                         "({a})-(({b}/100)*({a}))")
        a, b = _num(groups[0]), _num(groups[1])
        if a is not None and b and a >= 0 and b > 0:
            return _calc(f"({a:g})/({b:g})")
        return None
    match = re.fullmatch(
        r"(?:moped|van)\s+petrol\s+(.+?)\s+"
        r"(?:litre|l)\s+(.+?)\s+km\s+chali\s+mileage\s+kitna"
        r"|(?:transport\s+fees|canteen\s+fees)\s+(.+?)\s+saal\s+"
        r"mahina\s+hisaab\s+kitna", low)
    if match:
        groups = _groups(match)
        if match.group(1) is not None:
            a, b = _num(groups[0]), _num(groups[1])
            if a and b is not None and a > 0 and b >= 0:
                return _calc(f"({b:g})/({a:g})")
            return None
        amount = _num(groups[0])
        if amount is not None and amount >= 0:
            return _calc(f"({amount:g})/12")
        return None
    return None



def _parse_b124_twins(low: str) -> dict[str, Any] | None:  # noqa: PLR0911
    """P51B124-B: fresh sweep twins (new money nouns;
    chacha/chachi vocative stripped upstream, so study/
    unit/voice chacha/chachi forms answer via existing
    grammars). Strict whole-message shapes only."""

    def _num(part: str) -> float | None:
        value = _number_value(part.strip())
        if value is None or abs(float(value)) > 10**9:
            return None
        return float(value)

    def _calc(expr: str) -> dict[str, Any]:
        return {"command": "calculate", "expression": expr}

    def _pair(first: str, second: str,
              template: str) -> dict[str, Any] | None:
        a, b = _num(first), _num(second)
        if a is None or b is None or a < 0 or b < 0:
            return None
        return _calc(template.format(a=f"{a:g}", b=f"{b:g}"))

    def _groups(match: re.Match) -> list[str]:
        return [g for g in match.groups() if g is not None]

    # Money multiply: new mahina/roz/ghanta/ka/dozen/
    # kilo/litre nouns.
    match = re.fullmatch(
        r"(?:animation\s+class|shorthand\s+class|"
        r"tailoring\s+class|driving\s+class|"
        r"stenography\s+class|beautician\s+class|"
        r"makeup\s+class|tally\s+class)\s+(.+?)\s+"
        r"mahina\s+(.+?)\s+mahine\s+kul\s+kitna"
        r"|(?:chowmein\s+wala|soup\s+wala|manchurian\s+wala|"
        r"springroll\s+wala|sandwich\s+wala|burger\s+wala|"
        r"pizza\s+wala)\s+(.+?)\s+roz\s+(.+?)\s+din\s+kul\s+"
        r"kitna(?:\s+(?:dena|hua))?"
        r"|(?:badhai|mason|tile\s+wala|shuttering\s+wala)\s+(.+?)\s+"
        r"ghanta\s+(.+?)\s+ghante\s+kul\s+kitna"
        r"|(?:stapler|glue|marker|highlighter|sharpener|"
        r"geometrybox|cellotape|sketchpen|crayon)\s+(.+?)\s+ka\s+"
        r"(.+?)\s+(?:stapler|glue|marker|highlighter|sharpener|"
        r"geometrybox|cellotape|sketchpen|crayon)\s+kul\s+kitna"
        r"|(?:nashpati|kiwi|anjeer)\s+(.+?)\s+dozen\s+(.+?)\s+"
        r"dozen\s+kul\s+kitna"
        r"|(?:torai|lauki|karela|bhindi|baingan|"
        r"nenua)\s+(.+?)\s+(?:kilo|kg)\s+(.+?)\s+"
        r"(?:kilo|kg)\s+kul\s+kitna(?:\s+(?:dena|hua))?"
        r"|(?:ananas\s+ras|santra\s+ras|seb\s+ras|"
        r"angoor\s+ras)\s+(.+?)\s+"
        r"(?:litre|l)\s+(.+?)\s+(?:litre|l)\s+kul\s+kitna", low)
    if match:
        groups = _groups(match)
        return _pair(groups[0], groups[1], "({a})*({b})")
    match = re.fullmatch(
        r"(?:buzurg\s+bhatta|kisan\s+bhatta)\s+(.+?)\s+mahina\s+saal\s+"
        r"kul\s+kitna"
        r"|(?:bailgadi|thela|naav)\s+bhada\s+(.+?)\s+"
        r"aana\s+jaana\s+kul\s+kitna", low)
    if match:
        groups = _groups(match)
        amount = _num(groups[0])
        factor = 12 if match.group(1) is not None else 2
        if amount is not None and amount >= 0:
            return _calc(f"({amount:g})*{factor}")
        return None
    match = re.fullmatch(
        r"(?:sagai|godbharai|mundan)\s+kharcha\s+"
        r"(.+?)\s+(.+?)\s+dost\s+barabar\s+hissa\s+kitna"
        r"|(?:sherwani|saree|ghagra)\s+(.+?)\s+discount\s+"
        r"(.+?)\s*(?:percent|%)\s+dena\s+kitna"
        r"|(?:pajama|muffler)\s+(.+?)\s+par\s+(.+?)\s*"
        r"(?:percent|%)\s+chhoot\s+ke\s+baad\s+kitna"
        r"|(?:washingmachine|refrigerator)\s+(.+?)\s+(.+?)\s+mahine\s+"
        r"kist\s+har\s+mahina\s+kitna"
        r"|(?:sofa\s+set|dining\s+table)\s+(.+?)\s+(.+?)\s+mahine\s+"
        r"emi\s+mahina\s+kitna\s+padega", low)
    if match:
        groups = _groups(match)
        if match.group(1) is not None:
            amount, people = _num(groups[0]), _num(groups[1])
            if amount is not None and people and amount >= 0 \
                    and float(people).is_integer() and people > 0:
                return {"command": "divided_among",
                        "amount": amount, "people": int(people)}
            return None
        if match.group(3) is not None or match.group(5) is not None:
            return _pair(groups[0], groups[1],
                         "({a})-(({b}/100)*({a}))")
        a, b = _num(groups[0]), _num(groups[1])
        if a is not None and b and a >= 0 and b > 0:
            return _calc(f"({a:g})/({b:g})")
        return None
    match = re.fullmatch(
        r"(?:jeep|suv)\s+petrol\s+(.+?)\s+"
        r"(?:litre|l)\s+(.+?)\s+km\s+chali\s+mileage\s+kitna"
        r"|(?:sports\s+fees|hostel\s+fees)\s+(.+?)\s+saal\s+"
        r"mahina\s+hisaab\s+kitna", low)
    if match:
        groups = _groups(match)
        if match.group(1) is not None:
            a, b = _num(groups[0]), _num(groups[1])
            if a and b is not None and a > 0 and b >= 0:
                return _calc(f"({b:g})/({a:g})")
            return None
        amount = _num(groups[0])
        if amount is not None and amount >= 0:
            return _calc(f"({amount:g})/12")
        return None
    return None

def _parse_b125_twins(low: str) -> dict[str, Any] | None:  # noqa: PLR0911
    """P51B125-B: fresh sweep twins (new money nouns;
    tau/tai vocative stripped upstream, so study/
    unit/voice tau/tai forms answer via existing
    grammars). Strict whole-message shapes only."""

    def _num(part: str) -> float | None:
        value = _number_value(part.strip())
        if value is None or abs(float(value)) > 10**9:
            return None
        return float(value)

    def _calc(expr: str) -> dict[str, Any]:
        return {"command": "calculate", "expression": expr}

    def _pair(first: str, second: str,
              template: str) -> dict[str, Any] | None:
        a, b = _num(first), _num(second)
        if a is None or b is None or a < 0 or b < 0:
            return None
        return _calc(template.format(a=f"{a:g}", b=f"{b:g}"))

    def _groups(match: re.Match) -> list[str]:
        return [g for g in match.groups() if g is not None]

    # Money multiply: new mahina/roz/ghanta/ka/dozen/
    # kilo/litre nouns.
    match = re.fullmatch(
        r"(?:astrology\s+class|numerology\s+class|"
        r"vastu\s+class|knitting\s+class|"
        r"weaving\s+class|sculpture\s+class|"
        r"theatre\s+class|kathak\s+class)\s+(.+?)\s+"
        r"mahina\s+(.+?)\s+mahine\s+kul\s+kitna"
        r"|(?:tehri\s+wala|pulao\s+wala|khaman\s+wala|"
        r"fafda\s+wala|thepla\s+wala|handvo\s+wala|"
        r"appam\s+wala)\s+(.+?)\s+roz\s+(.+?)\s+din\s+kul\s+"
        r"kitna(?:\s+(?:dena|hua))?"
        r"|(?:blacksmith|goldsmith|cobbler|barber)\s+(.+?)\s+"
        r"ghanta\s+(.+?)\s+ghante\s+kul\s+kitna"
        r"|(?:needle|thread|zipper|ribbon|elastic|"
        r"velcro|buckle|hairpin)\s+(.+?)\s+ka\s+"
        r"(.+?)\s+(?:needle|thread|zipper|ribbon|elastic|"
        r"velcro|buckle|hairpin)\s+kul\s+kitna"
        r"|(?:cheeku|kharbuja|singhada)\s+(.+?)\s+dozen\s+(.+?)\s+"
        r"dozen\s+kul\s+kitna"
        r"|(?:suran|cholai|kankoda|gilki|bhatua|"
        r"kulfa)\s+(.+?)\s+(?:kilo|kg)\s+(.+?)\s+"
        r"(?:kilo|kg)\s+kul\s+kitna(?:\s+(?:dena|hua))?"
        r"|(?:mausambi\s+ras|tarbuj\s+ras|ganna\s+ras|"
        r"bel\s+ras)\s+(.+?)\s+"
        r"(?:litre|l)\s+(.+?)\s+(?:litre|l)\s+kul\s+kitna", low)
    if match:
        groups = _groups(match)
        return _pair(groups[0], groups[1], "({a})*({b})")
    match = re.fullmatch(
        r"(?:vidhwa\s+bhatta|divyang\s+bhatta)\s+(.+?)\s+mahina\s+saal\s+"
        r"kul\s+kitna"
        r"|(?:tonga|steamer|cycle\s+rickshaw)\s+bhada\s+(.+?)\s+"
        r"aana\s+jaana\s+kul\s+kitna", low)
    if match:
        groups = _groups(match)
        amount = _num(groups[0])
        factor = 12 if match.group(1) is not None else 2
        if amount is not None and amount >= 0:
            return _calc(f"({amount:g})*{factor}")
        return None
    match = re.fullmatch(
        r"(?:janamdin|grihapravesh|vidaai)\s+kharcha\s+"
        r"(.+?)\s+(.+?)\s+dost\s+barabar\s+hissa\s+kitna"
        r"|(?:achkan|bandhgala|pathani)\s+(.+?)\s+discount\s+"
        r"(.+?)\s*(?:percent|%)\s+dena\s+kitna"
        r"|(?:dastane|rumal)\s+(.+?)\s+par\s+(.+?)\s*"
        r"(?:percent|%)\s+chhoot\s+ke\s+baad\s+kitna"
        r"|(?:waterpurifier|airpurifier|vacuumcleaner)\s+(.+?)\s+(.+?)\s+mahine\s+"
        r"kist\s+har\s+mahina\s+kitna"
        r"|(?:almirah|shoerack)\s+(.+?)\s+(.+?)\s+mahine\s+"
        r"emi\s+mahina\s+kitna\s+padega", low)
    if match:
        groups = _groups(match)
        if match.group(1) is not None:
            amount, people = _num(groups[0]), _num(groups[1])
            if amount is not None and people and amount >= 0 \
                    and float(people).is_integer() and people > 0:
                return {"command": "divided_among",
                        "amount": amount, "people": int(people)}
            return None
        if match.group(3) is not None or match.group(5) is not None:
            return _pair(groups[0], groups[1],
                         "({a})-(({b}/100)*({a}))")
        a, b = _num(groups[0]), _num(groups[1])
        if a is not None and b and a >= 0 and b > 0:
            return _calc(f"({a:g})/({b:g})")
        return None
    match = re.fullmatch(
        r"(?:minibus|pickup)\s+petrol\s+(.+?)\s+"
        r"(?:litre|l)\s+(.+?)\s+km\s+chali\s+mileage\s+kitna"
        r"|(?:development\s+fees|computer\s+fees)\s+(.+?)\s+saal\s+"
        r"mahina\s+hisaab\s+kitna", low)
    if match:
        groups = _groups(match)
        if match.group(1) is not None:
            a, b = _num(groups[0]), _num(groups[1])
            if a and b is not None and a > 0 and b >= 0:
                return _calc(f"({b:g})/({a:g})")
            return None
        amount = _num(groups[0])
        if amount is not None and amount >= 0:
            return _calc(f"({amount:g})/12")
        return None
    return None

def _parse_b126_twins(low: str) -> dict[str, Any] | None:  # noqa: PLR0911
    """P51B126-B: fresh sweep twins (new money nouns;
    bua/phupha vocative stripped upstream, so study/
    unit/voice bua/phupha forms answer via existing
    grammars). Strict whole-message shapes only."""

    def _num(part: str) -> float | None:
        value = _number_value(part.strip())
        if value is None or abs(float(value)) > 10**9:
            return None
        return float(value)

    def _calc(expr: str) -> dict[str, Any]:
        return {"command": "calculate", "expression": expr}

    def _pair(first: str, second: str,
              template: str) -> dict[str, Any] | None:
        a, b = _num(first), _num(second)
        if a is None or b is None or a < 0 or b < 0:
            return None
        return _calc(template.format(a=f"{a:g}", b=f"{b:g}"))

    def _groups(match: re.Match) -> list[str]:
        return [g for g in match.groups() if g is not None]

    # Money multiply: new mahina/roz/ghanta/ka/dozen/
    # kilo/litre nouns.
    match = re.fullmatch(
        r"(?:macrame\s+class|rangoli\s+class|"
        r"ikebana\s+class|quilling\s+class|"
        r"decoupage\s+class|resinart\s+class|"
        r"candlemaking\s+class|soapmaking\s+class)\s+(.+?)\s+"
        r"mahina\s+(.+?)\s+mahine\s+kul\s+kitna"
        r"|(?:chivda\s+wala|khakhra\s+wala|farsan\s+wala|"
        r"sev\s+wala|bhujia\s+wala|namkeen\s+wala|"
        r"mathri\s+wala)\s+(.+?)\s+roz\s+(.+?)\s+din\s+kul\s+"
        r"kitna(?:\s+(?:dena|hua))?"
        r"|(?:machinist|glazier|upholsterer|locksmith)\s+(.+?)\s+"
        r"ghanta\s+(.+?)\s+ghante\s+kul\s+kitna"
        r"|(?:button|hook|lace|fringe|tassel|"
        r"sequin|bead|pompom)\s+(.+?)\s+ka\s+"
        r"(.+?)\s+(?:button|hook|lace|fringe|tassel|"
        r"sequin|bead|pompom)\s+kul\s+kitna"
        r"|(?:karonda|shahtoot|loquat)\s+(.+?)\s+dozen\s+(.+?)\s+"
        r"dozen\s+kul\s+kitna"
        r"|(?:ratalu|barbati|semphali|guarphali|drumstick|"
        r"kamalkakdi)\s+(.+?)\s+(?:kilo|kg)\s+(.+?)\s+"
        r"(?:kilo|kg)\s+kul\s+kitna(?:\s+(?:dena|hua))?"
        r"|(?:kokam\s+ras|kairi\s+ras|khas\s+ras|"
        r"tulsi\s+ras)\s+(.+?)\s+"
        r"(?:litre|l)\s+(.+?)\s+(?:litre|l)\s+kul\s+kitna", low)
    if match:
        groups = _groups(match)
        return _pair(groups[0], groups[1], "({a})*({b})")
    match = re.fullmatch(
        r"(?:berojgari\s+bhatta|prasuti\s+bhatta)\s+(.+?)\s+mahina\s+saal\s+"
        r"kul\s+kitna"
        r"|(?:shikara|pony|camel)\s+bhada\s+(.+?)\s+"
        r"aana\s+jaana\s+kul\s+kitna", low)
    if match:
        groups = _groups(match)
        amount = _num(groups[0])
        factor = 12 if match.group(1) is not None else 2
        if amount is not None and amount >= 0:
            return _calc(f"({amount:g})*{factor}")
        return None
    match = re.fullmatch(
        r"(?:annaprashan|naamkaran|upnayan)\s+kharcha\s+"
        r"(.+?)\s+(.+?)\s+dost\s+barabar\s+hissa\s+kitna"
        r"|(?:waistcoat|bundi|mojari)\s+(.+?)\s+discount\s+"
        r"(.+?)\s*(?:percent|%)\s+dena\s+kitna"
        r"|(?:jutti|pagdi)\s+(.+?)\s+par\s+(.+?)\s*"
        r"(?:percent|%)\s+chhoot\s+ke\s+baad\s+kitna"
        r"|(?:aircooler|roomheater|induction)\s+(.+?)\s+(.+?)\s+mahine\s+"
        r"kist\s+har\s+mahina\s+kitna"
        r"|(?:divan|bunkbed)\s+(.+?)\s+(.+?)\s+mahine\s+"
        r"emi\s+mahina\s+kitna\s+padega", low)
    if match:
        groups = _groups(match)
        if match.group(1) is not None:
            amount, people = _num(groups[0]), _num(groups[1])
            if amount is not None and people and amount >= 0 \
                    and float(people).is_integer() and people > 0:
                return {"command": "divided_among",
                        "amount": amount, "people": int(people)}
            return None
        if match.group(3) is not None or match.group(5) is not None:
            return _pair(groups[0], groups[1],
                         "({a})-(({b}/100)*({a}))")
        a, b = _num(groups[0]), _num(groups[1])
        if a is not None and b and a >= 0 and b > 0:
            return _calc(f"({a:g})/({b:g})")
        return None
    match = re.fullmatch(
        r"(?:sedan|coupe)\s+petrol\s+(.+?)\s+"
        r"(?:litre|l)\s+(.+?)\s+km\s+chali\s+mileage\s+kitna"
        r"|(?:examination\s+fees|annual\s+fees)\s+(.+?)\s+saal\s+"
        r"mahina\s+hisaab\s+kitna", low)
    if match:
        groups = _groups(match)
        if match.group(1) is not None:
            a, b = _num(groups[0]), _num(groups[1])
            if a and b is not None and a > 0 and b >= 0:
                return _calc(f"({b:g})/({a:g})")
            return None
        amount = _num(groups[0])
        if amount is not None and amount >= 0:
            return _calc(f"({amount:g})/12")
        return None
    return None

def _parse_b127_twins(low: str) -> dict[str, Any] | None:  # noqa: PLR0911
    """P51B127-B: fresh sweep twins (new money nouns;
    nana/nani vocative stripped upstream, so study/
    unit/voice nana/nani forms answer via existing
    grammars). Strict whole-message shapes only."""

    def _num(part: str) -> float | None:
        value = _number_value(part.strip())
        if value is None or abs(float(value)) > 10**9:
            return None
        return float(value)

    def _calc(expr: str) -> dict[str, Any]:
        return {"command": "calculate", "expression": expr}

    def _pair(first: str, second: str,
              template: str) -> dict[str, Any] | None:
        a, b = _num(first), _num(second)
        if a is None or b is None or a < 0 or b < 0:
            return None
        return _calc(template.format(a=f"{a:g}", b=f"{b:g}"))

    def _groups(match: re.Match) -> list[str]:
        return [g for g in match.groups() if g is not None]

    # Money multiply: new mahina/roz/ghanta/ka/dozen/
    # kilo/litre nouns.
    match = re.fullmatch(
        r"(?:floristry\s+class|jewellery\s+class|"
        r"painting\s+class|sculpting\s+class|"
        r"gardening\s+class|carpentry\s+class|"
        r"plumbing\s+class|welding\s+class)\s+(.+?)\s+"
        r"mahina\s+(.+?)\s+mahine\s+kul\s+kitna"
        r"|(?:khandvi\s+wala|muthia\s+wala|patra\s+wala|"
        r"undhiyu\s+wala|gathiya\s+wala|locho\s+wala|"
        r"sevai\s+wala)\s+(.+?)\s+roz\s+(.+?)\s+din\s+kul\s+"
        r"kitna(?:\s+(?:dena|hua))?"
        r"|(?:roofer|tiler|rangrez|sunar)\s+(.+?)\s+"
        r"ghanta\s+(.+?)\s+ghante\s+kul\s+kitna"
        r"|(?:rivet|eyelet|thimble|bobbin|spool|"
        r"shuttle|cushion|chalk)\s+(.+?)\s+ka\s+"
        r"(.+?)\s+(?:rivet|eyelet|thimble|bobbin|spool|"
        r"shuttle|cushion|chalk)\s+kul\s+kitna"
        r"|(?:khajur|aamla|makhana)\s+(.+?)\s+dozen\s+(.+?)\s+"
        r"dozen\s+kul\s+kitna"
        r"|(?:kachri|sangri|ker|tori|parmal|"
        r"bakla)\s+(.+?)\s+(?:kilo|kg)\s+(.+?)\s+"
        r"(?:kilo|kg)\s+kul\s+kitna(?:\s+(?:dena|hua))?"
        r"|(?:jamun\s+ras|anar\s+ras|mausami\s+ras|"
        r"sattu\s+ras)\s+(.+?)\s+"
        r"(?:litre|l)\s+(.+?)\s+(?:litre|l)\s+kul\s+kitna", low)
    if match:
        groups = _groups(match)
        return _pair(groups[0], groups[1], "({a})*({b})")
    match = re.fullmatch(
        r"(?:mahangai\s+bhatta|yatra\s+bhatta)\s+(.+?)\s+mahina\s+saal\s+"
        r"kul\s+kitna"
        r"|(?:tanga|ekka|tractor)\s+bhada\s+(.+?)\s+"
        r"aana\s+jaana\s+kul\s+kitna", low)
    if match:
        groups = _groups(match)
        amount = _num(groups[0])
        factor = 12 if match.group(1) is not None else 2
        if amount is not None and amount >= 0:
            return _calc(f"({amount:g})*{factor}")
        return None
    match = re.fullmatch(
        r"(?:chhatti|grihashanti|satyanarayan)\s+kharcha\s+"
        r"(.+?)\s+(.+?)\s+dost\s+barabar\s+hissa\s+kitna"
        r"|(?:angrakha|dhoti|gamchha)\s+(.+?)\s+discount\s+"
        r"(.+?)\s*(?:percent|%)\s+dena\s+kitna"
        r"|(?:nagra|khadau)\s+(.+?)\s+par\s+(.+?)\s*"
        r"(?:percent|%)\s+chhoot\s+ke\s+baad\s+kitna"
        r"|(?:oven|toaster|kettle)\s+(.+?)\s+(.+?)\s+mahine\s+"
        r"kist\s+har\s+mahina\s+kitna"
        r"|(?:takhat|palang)\s+(.+?)\s+(.+?)\s+mahine\s+"
        r"emi\s+mahina\s+kitna\s+padega", low)
    if match:
        groups = _groups(match)
        if match.group(1) is not None:
            amount, people = _num(groups[0]), _num(groups[1])
            if amount is not None and people and amount >= 0 \
                    and float(people).is_integer() and people > 0:
                return {"command": "divided_among",
                        "amount": amount, "people": int(people)}
            return None
        if match.group(3) is not None or match.group(5) is not None:
            return _pair(groups[0], groups[1],
                         "({a})-(({b}/100)*({a}))")
        a, b = _num(groups[0]), _num(groups[1])
        if a is not None and b and a >= 0 and b > 0:
            return _calc(f"({a:g})/({b:g})")
        return None
    match = re.fullmatch(
        r"(?:convertible|motorcycle)\s+petrol\s+(.+?)\s+"
        r"(?:litre|l)\s+(.+?)\s+km\s+chali\s+mileage\s+kitna"
        r"|(?:lab\s+fees|bus\s+fees)\s+(.+?)\s+saal\s+"
        r"mahina\s+hisaab\s+kitna", low)
    if match:
        groups = _groups(match)
        if match.group(1) is not None:
            a, b = _num(groups[0]), _num(groups[1])
            if a and b is not None and a > 0 and b >= 0:
                return _calc(f"({b:g})/({a:g})")
            return None
        amount = _num(groups[0])
        if amount is not None and amount >= 0:
            return _calc(f"({amount:g})/12")
        return None
    return None

def _parse_convert(low: str) -> dict[str, Any] | None:  # noqa: PLR0911, PLR0912, PLR0915
    """FIX15-E2E: 'convert 5 km to miles' / 'five km to miles' —
    the everyday unit converter exists, but voice/no-model chat
    could not reach it. Whole-message shape only; the converter
    itself refuses unknown/mismatched units plainly."""
    # FIX18-E2E: Devanagari conversion ask ('५ किलोमीटर कितने
    # मील होते हैं', '5 किलोमीटर को मील में बदलो') fell through
    # (FIX17 honest-remaining). Known units only; unknown falls
    # through rather than hijacking ordinary Hindi chat.
    # FIX49-E: currency conversion reached the unit converter,
    # which declined, so the ask fell through to the model /
    # "Connect a model first". Answer honestly: a live rate is
    # needed and Sangam does not guess one.
    # P51B77-B: Hindi currency asks fell through ("100 rupaye
    # dollar mein", "सौ रुपये कितने डॉलर", "ek lakh rupaye
    # dollar mein", word amounts "one hundred rupees in
    # dollars") while the digit English twin answered honestly
    # that a live rate is needed. Same honest answer, never a
    # guessed rate; both sides must be currency words, so
    # "5 kilo kitne pound" stays a weight conversion.
    _cur = {"usd": "dollars", "dollar": "dollars",
            "dollars": "dollars", "डॉलर": "dollars",
            "eur": "euros", "euro": "euros", "euros": "euros",
            "यूरो": "euros", "gbp": "pounds", "pound": "pounds",
            "pounds": "pounds", "पाउंड": "pounds",
            "inr": "rupees", "rupee": "rupees",
            "rupees": "rupees", "rupaye": "rupees", "rupaya": "rupees", "rupaiya": "rupees",
            "rupya": "rupees", "रुपये": "rupees",
            "रुपए": "rupees", "रुपया": "rupees",
            "aed": "dirhams", "dirham": "dirhams",
            "dirhams": "dirhams", "दिरहम": "dirhams",
            "yen": "yen", "येन": "yen"}
    _cur_alt = "|".join(sorted(_cur, key=len, reverse=True))
    currency = re.fullmatch(
        r"(?:convert )?(.+?)\s+(" + _cur_alt + r")\s+"
        r"(?:(?:to|in|into|mein|me|में)\s+|"
        r"(?:kitne|कितने|कितना)\s+)?(" + _cur_alt + r")"
        r"(?:\s+(?:mein|me|में|hote hain|होते हैं|honge|होंगे))?",
        low)
    if currency:
        amount = _number_value(currency.group(1))
        if amount is None:
            hindi = _hindi_number_phrase(
                currency.group(1).split())
            amount = _fmt_num(hindi) if hindi is not None else None
        if amount is not None:
            return {"command": "currency_live_rate",
                    "amount": amount,
                    "from": _cur[currency.group(2)],
                    "to": _cur[currency.group(3)]}
        return None
    # P51B77-B: bare "पाँच किलोमीटर कितने मील" (no होते हैं
    # tail), किलो/गैलन/टन/क्विंटल/तोला and temperature words
    # fell through while the Roman twins answered.
    dev_units = {"किलोमीटर": "kilometre", "मीटर": "metre",
                 "सेंटीमीटर": "centimetre", "मिलीमीटर": "millimetre",
                 "मील": "mile", "गज": "yard", "फुट": "foot",
                 "फ़ुट": "foot", "इंच": "inch", "किलोग्राम": "kilogram",
                 "किलो": "kg", "ग्राम": "gram", "पाउंड": "pound",
                 "लीटर": "litre", "गैलन": "gallon", "टन": "tonne",
                 "क्विंटल": "quintal", "तोला": "tola",
                 "कैरेट": "carat", "औंस": "ounce",
                 "मिलीलीटर": "millilitre", "एकड़": "acre",
                 "हेक्टेयर": "hectare", "सेल्सियस": "celsius",
                 "फारेनहाइट": "fahrenheit", "केल्विन": "kelvin",
                 "घंटा": "hour", "घंटे": "hour", "मिनट": "minute",
                 "सेकंड": "second", "दिन": "day", "हफ्ता": "week",
                 "हफ़्ता": "week"}
    low = re.sub(r"\bdegree\s+(?=celsius|fahrenheit|kelvin)",
                 "", low)
    low = re.sub(r"डिग्री\s+(?=सेल्सियस|फारेनहाइट|केल्विन)",
                 "", low)
    dev_conv = re.fullmatch(
        r"(.+?)\s+(\S+)\s+(?:कितने|कितना|कितनी)\s+(\S+)"
        r"(?:\s+(?:होते हैं|होता है|होंगे|हैं))?", low) \
        or re.fullmatch(
        r"(.+?)\s+(\S+)\s+को\s+(\S+)\s+में\s+(?:बदलो|बदल दो)",
        low) or re.fullmatch(
        r"(.+?)\s+(\S+)\s+(\S+)\s+में", low)
    if dev_conv and dev_conv.group(2) in dev_units \
            and dev_conv.group(3) in dev_units:
        amount = _number_value(dev_conv.group(1))
        if amount is None:
            hindi = _hindi_number_phrase(dev_conv.group(1).split())
            amount = _fmt_num(hindi) if hindi is not None else None
        if amount is not None:
            return {"command": "convert", "explicit": True,
                    "text": f"{amount} {dev_units[dev_conv.group(2)]} to "
                            f"{dev_units[dev_conv.group(3)]}"}
        return None
    # FIX17-E2E: Hindi conversion ask ('5 kilometre ko mile mein
    # badlo', 'paanch kilometre kitne mile hote hain') fell through.
    hindi_conv = re.fullmatch(
        r"(.+?)\s+([a-z]+)\s+ko\s+([a-z]+)\s+"
        r"(?:mein|me|main)\s+(?:badlo|badal do|convert karo)", low)
    if not hindi_conv:
        # P51B77-B: "5 kilo gram mein" / "37 degree celsius
        # fahrenheit mein" (unit unit mein, no kitne/badlo).
        hindi_conv = re.fullmatch(
            r"(.+?)\s+([a-z]+)\s+([a-z]+)\s+(?:mein|me)", low)
    if not hindi_conv:
        hindi_conv = re.fullmatch(
            # P51B18-B: "1 inch me kitne cm hote hain" fell
            # through while "1 inch kitne cm" answered.
            r"(.+?)\s+([a-z]+)\s+(?:me\s+|mein\s+)?kitne\s+"
            r"([a-z]+)"
            # P51B18-B: bare tail ("1 kg me kitne pound")
            # fell through while "...hote hain" answered.
            r"(?:\s+(?:hote hain|hota hai|honge))?", low)
    if hindi_conv:
        # P51B18-B: only known units convert here — "ek
        # mahine me kitne din" (varying day count) must route
        # onward, never reach the converter as a fake unit.
        _known = {
            "km", "kilometre", "kilometres", "kilometer",
            "kilometers", "mile", "miles", "metre", "metres",
            "meter", "meters", "cm", "centimetre", "centimetres",
            "centimeter", "centimeters", "mm", "millimetre",
            "millimetres", "inch", "inches", "foot", "feet",
            "yard", "yards", "kg", "kilo", "kilogram",
            "kilograms", "gram", "grams", "pound", "pounds",
            "tola", "quintal", "carat", "litre", "litres",
            "liter", "liters", "ml", "millilitre",
            "millilitres", "acre", "hectare", "second",
            "seconds", "minute", "minutes", "hour", "hours",
            # P51B77-B: gallon/tonne/temperature twins.
            "gallon", "gallons", "tonne", "tonnes", "ton",
            "tons", "ounce", "ounces", "celsius",
            "fahrenheit", "kelvin",
            # P51B96-B: "ek saal me kitne din" / "ek hafte me
            # kitne din" fell through while "ek ghante me
            # kitne second" answered. Mahina stays out: its
            # day count varies, never guessed.
            # bfix-dates: saal/din were mapped in _unit96
            # below but missing here, so the known-unit guard
            # swallowed "ek saal me kitne din hote hain".
            "hafta", "hafte", "ghante", "ghanta", "saal", "din"}
        if hindi_conv.group(2) not in _known \
                or hindi_conv.group(3) not in _known:
            return None
        amount = _number_value(hindi_conv.group(1))
        if amount is None:
            hindi = _hindi_number_phrase(hindi_conv.group(1).split())
            amount = _fmt_num(hindi) if hindi is not None else None
        if amount is not None:
            _unit96 = {"saal": "year", "din": "day",
                       "hafta": "week", "hafte": "week",
                       "ghante": "hour", "ghanta": "hour"}
            return {"command": "convert", "explicit": True,
                    "text": f"{amount} "
                            f"{_unit96.get(hindi_conv.group(2), hindi_conv.group(2))} to "
                            f"{_unit96.get(hindi_conv.group(3), hindi_conv.group(3))}"}
        return None
    # FIX45-B: "celsius to fahrenheit 100" (unit-first, the
    # spoken order) fell through while "100 celsius in
    # fahrenheit" worked. Known units only.
    _known_units = (
        "celsius|fahrenheit|kelvin|km|kilometres?|kilometers?|"
        "miles?|metres?|meters?|cm|centimetres?|centimeters?|"
        "mm|feet|foot|inches|inch|kg|kilograms?|grams?|"
        "pounds?|lbs?|litres?|liters?|ml|hours?|minutes?|"
        "seconds?|days?|weeks?")
    reversed_conv = re.fullmatch(
        rf"({_known_units})\s+(?:to|in|into)\s+({_known_units})\s+"
        r"(-?[0-9][0-9,]*(?:\.[0-9]+)?)", low)
    if reversed_conv:
        return {"command": "convert", "explicit": False,
                "text": f"{reversed_conv.group(3).replace(',', '')} "
                        f"{reversed_conv.group(1)} to "
                        f"{reversed_conv.group(2)}"}
    # P51B115-A: height the way people say it ("convert 5 ft
    # 6 in to cm", "convert five feet six inches into cm")
    # was mangled by the generic shape below, which read the
    # inches "in" as the conversion word and built the fake
    # text "5 ft 6 to to cm" — a valid ask refused as an
    # unknown unit. Whole shape only, digits or word numbers.
    _height_tokens = low.replace("-", " ").split()
    _height_at = 1 if _height_tokens[:1] == ["convert"] else 0

    def _height_number(at):
        if at < len(_height_tokens) and re.fullmatch(
                r"[0-9][0-9,]*(?:\.[0-9]+)?",
                _height_tokens[at]):
            return (_height_tokens[at].replace(",", ""),
                    at + 1)
        parsed = _word_number(_height_tokens, at)
        return (str(parsed[0]), parsed[1]) if parsed else None

    _feet = _height_number(_height_at)
    if _feet and _feet[1] < len(_height_tokens) and \
            _height_tokens[_feet[1]] in ("ft", "feet", "foot"):
        _inches = _height_number(_feet[1] + 1)
        if _inches and _inches[1] + 1 < len(_height_tokens) \
                and _height_tokens[_inches[1]] in (
                    "in", "inch", "inches") \
                and _height_tokens[_inches[1] + 1] in (
                    "to", "in", "into"):
            _dst = " ".join(_height_tokens[_inches[1] + 2:])
            if _dst and all(
                    word.isalpha() for word in _dst.split()):
                return {
                    "command": "convert",
                    "explicit": bool(_height_at),
                    "text": f"{_feet[0]} ft {_inches[0]} in "
                            f"to {_dst}"}
    match = re.fullmatch(
        r"(convert\s+)?(-?[0-9][0-9,]*(?:\.[0-9]+)?)\s*°?\s*"
        r"([a-z][a-z0-9 /]*?)\s+(?:to|in|into)\s+°?\s*([a-z][a-z0-9 /]*)",
        low)
    if match:
        return {"command": "convert", "explicit": bool(match.group(1)),
                "text": f"{match.group(2).replace(',', '')} "
                        f"{match.group(3).strip()} to "
                        f"{match.group(4).strip()}"}
    match = re.fullmatch(r"(convert\s+)?.+", low)
    if match:
        body = low[len(match.group(1)):] if match.group(1) else low
        tokens = body.replace("-", " ").split()
        parsed = _word_number(tokens, 0)
        if parsed and parsed[1] < len(tokens) and (
                " to " in " " + " ".join(tokens[parsed[1]:]) + " "
                # P51B77-B: "five kilometres in miles".
                or " in " in " " + " ".join(tokens[parsed[1]:])
                + " "
                # P51B96-B: "convert five feet into cm".
                or " into " in " " + " ".join(
                    tokens[parsed[1]:]) + " "):
            rest = " ".join(tokens[parsed[1]:])
            return {"command": "convert",
                    "explicit": bool(match.group(1)),
                    "text": f"{parsed[0]} {rest}"}
    return None


def parse_instant_command(  # noqa: PLR0911, PLR0912 — one branch per command, strict grammar
        text: str) -> dict[str, Any] | None:
    """Parse one deterministic command, or None (not a command).

    Pure: no I/O, no model. The returned dict is the plan;
    ``run_instant_command`` executes it owner-scoped.
    """
    if not isinstance(text, str) or len(text) > _MAX_TEXT:
        return None
    raw = _strip_prefix(_clean(text))
    low = raw.lower().rstrip(".!?").strip()
    # FIX8-CHAT: 'time please' / 'stop now' / 'what time is it now'
    # are the same commands with polite filler; the filler is not
    # part of the command. (Note/reminder text uses ``raw``.)
    # P51B114-B: bhai/yaar vocative tail is filler like
    # please ("...kul kitna bhai" fell through whole).
    # P51B115-B: dost is the same vocative, and mixed
    # tails ("...please dost", "...bhai dost") fell
    # through when each filler was stripped in its own
    # pass in one fixed order; one repeated tail strip.
    # P51B116-B: bhaiya is the same vocative tail
    # ("...kul kitna bhaiya", "...please bhaiya").
    # P51B118-B: didi is the same vocative tail
    # ("...kul kitna didi", "...please didi").
    # P51B120-B: sir/madam are the same polite vocative
    # tail ("...kul kitna sir", "...please madam").
    # P51B121-B: uncle/aunty are the same vocative tail
    # ("...kul kitna uncle", "...please aunty").
    # P51B123-B: mama/mami are the same vocative tail
    # ("...kul kitna mama", "...please mami").
    # P51B124-B: chacha/chachi are the same vocative
    # tail ("...kul kitna chacha", "...please chachi").
    # P51B125-B: tau/tai are the same vocative
    # tail ("...kul kitna tau", "...please tai").
    # P51B126-B: bua/phupha are the same vocative
    # tail ("...kul kitna bua", "...please phupha").
    # P51B127-B: nana/nani are the same vocative
    # tail ("...kul kitna nana", "...please nani").
    _tail = re.sub(
        r"(?:\s+(?:please|now|bhai|yaar|dost|bhaiya|didi|sir|madam|uncle|aunty|mama|mami|chacha|chachi|tau|tai|bua|phupha|nana|nani))+$", "",
        low).strip()
    # ...but "bada akshar mein likho dost please" names
    # dost as the word to write; stripping it leaves the
    # verb with no text (b113 regression). Keep the
    # vocative word as content after likho, strip only
    # the polite filler.
    low = _tail if not _tail.endswith(" likho") else re.sub(
        r"(?:\s+(?:please|now))+$", "", low).strip()
    # FIX18-E2E: Devanagari digits ('५ किलोमीटर') are how a Hindi
    # keyboard types numbers; normalise for matching only (raw
    # note/reminder text is untouched).
    low = low.translate(str.maketrans("०१२३४५६७८९", "0123456789"))
    # P51B104-B: dictation cleanup writes aadha/chauthai as
    # ½/¼, which then fell through ("½ ghanta kitne minute"
    # routed onward while the typed twin answered).
    _frac_sym = {"½": 0.5, "¼": 0.25, "¾": 0.75,
                 "⅓": 1 / 3, "⅔": 2 / 3}
    low = re.sub(
        r"(\d)([½¼¾⅓⅔])",
        lambda m: f"{int(m.group(1)) + _frac_sym[m.group(2)]:g}",
        low)
    for _sym, _val in _frac_sym.items():
        low = low.replace(_sym, f"{_val:g}")
    if not low:
        return None

    # FIX31-E2E: bare "help" / "what can you do" fell through —
    # the first words a new no-model customer tries.
    if low in ("instant help", "instant commands", "help",
               "what can you do",
               "what can you do without a model",
               "what works without a model",
               "commands without a model"):
        return {"command": "help"}
    # FIX32-E2E: the very first words a customer tries — "hi",
    # "who are you", "thank you", "bye" — fell through to the
    # model, so a no-model user got silence for a greeting.
    # Whole-message only; "hello world program" still chats.
    if low in ("hi", "hello", "hey", "hi there", "hello there",
               "namaste", "नमस्ते", "good morning", "good afternoon",
               "good evening"):
        return {"command": "greeting", "kind": "hello"}
    if low in ("who are you", "what is your name",
               "what's your name", "tum kaun ho",
               "tumhara naam kya hai", "mera naam kya hai"):
        return {"command": "greeting", "kind": "identity"}
    if low in ("how are you", "are you there", "are you online",
               "are you working"):
        return {"command": "greeting", "kind": "status"}
    # FIX33-E2E: "thanks a lot" / "good night" fell through
    # while "thank you"/"good evening" worked.
    if low in ("thank you", "thanks", "thank you so much",
               "thanks a lot", "thanks so much",
               "dhanyavaad", "dhanyavad", "shukriya",
               # P51B7-C: Devanagari twins fell through to the model.
               "धन्यवाद", "शुक्रिया", "बहुत धन्यवाद"):
        return {"command": "greeting", "kind": "thanks"}
    if low in ("bye", "goodbye", "good bye", "see you",
               "see you later"):
        return {"command": "greeting", "kind": "bye"}
    if low in ("good night", "goodnight", "shubh ratri",
               "शुभ रात्रि"):
        return {"command": "greeting", "kind": "night"}
    # FIX32-E2E: "dark mode" / "turn on dark mode" fell through
    # though the theme setting is one switch (paper/ink).
    # FIX33-E2E: "dark theme" is the same switch in the words
    # the settings screen itself uses ("theme").
    if low in ("dark mode", "turn on dark mode",
               "switch to dark mode", "enable dark mode",
               "make it dark", "dark theme",
               "switch to dark theme", "turn on dark theme",
               "enable dark theme", "dark mode on",
               "dark theme on"):
        return {"command": "theme", "value": "dark"}
    if low in ("light mode", "turn on light mode",
               "switch to light mode", "enable light mode",
               "make it light", "turn off dark mode",
               "light theme", "switch to light theme",
               "turn on light theme", "enable light theme",
               "turn off dark theme", "light mode on",
               "light theme on", "dark mode off",
               "dark theme off"):
        return {"command": "theme", "value": "light"}
    if low in ("stop", "stop talking", "stop speaking",
               "be quiet", "quiet"):
        return {"command": "stop"}
    if low in ("undo", "undo that", "undo it", "undo karo",
               # FIX23-E2E: "undo last" is the ordinary spoken form.
               "undo last", "undo the last one", "undo last action"):
        return {"command": "undo"}
    if low in ("are you listening", "can you hear me", "hear me",
               "are you always listening", "mic status",
               "microphone status", "is the microphone on",
               "is the mic on"):
        return {"command": "listening_status"}
    if re.fullmatch(
            r"(turn on|enable|start|use|set up)?\s*(the\s+)?"
            r"wake[ -]?word( please| status)?", low) or low in (
            "hey sangam", "wake up sangam", "wake word status"):
        return {"command": "wake_word"}
    # FIX22-E2E: voice transcription spells numbers out, so
    # "set a timer for five minutes" fell through to the model
    # (same class as FIX13 spoken sums) — a no-model user got no
    # timer. Word numbers use the strict _word_number grammar.
    # FIX36-BACKEND: a compound/abbreviated timer ("1 hour 30
    # minutes", "2 minutes 30 seconds", "5m", "1h") fell through
    # to the model while the reminder compound span worked.
    # FIX37-BACKEND: "timer for 1h30m" / "1h30" fell through
    # while the reminder abbreviated span worked (the compound
    # timer required a space between the parts), and "half
    # hour" fell through while "half an hour" worked.
    low = re.sub(r"\b(\d+)h(\d{1,2})\b", r"\1h \2m", low)
    # FIX43-B: "timer for 10 minutes to check the oven" fell
    # through while the bare timer worked — the stated task is
    # the timer's title, not a reason to lose the timer.
    _timer_task = r"(?:\s+(?:to|for)\s+(.+))?"
    match = re.fullmatch(
        r"(?:set (?:a )?timer|timer)(?: lagao)?(?: for)? (\d+)\s*"
        r"(hours?|hrs?|h|minutes?|mins?|m)(?:\s+(?:and\s+)?|\s*)"
        r"(\d+)\s*(minutes?|mins?|m|seconds?|secs?|s)"
        + _timer_task, low)
    if match:
        def _unit_seconds(unit: str) -> int:
            return (3600 if unit.startswith(("hour", "hr", "h"))
                    else 60 if unit.startswith(("min", "m")) else 1)
        seconds = (int(match.group(1))
                   * _unit_seconds(match.group(2))
                   + int(match.group(3))
                   * _unit_seconds(match.group(4)))
        if _unit_seconds(match.group(2)) \
                <= _unit_seconds(match.group(4)) \
                or not 1 <= seconds <= 60 * 60 * 24:
            return None
        return {"command": "reminder",
                "title": (match.group(5) or "Timer").strip()[:200],
                "due": {"kind": "in_seconds", "seconds": seconds},
                "timer_seconds": seconds}
    match = re.fullmatch(
        r"(?:set (?:a )?timer|timer)(?: lagao)?(?: for)? (\d+)\s*(h|m|s)"
        + _timer_task, low)
    if match:
        seconds = int(match.group(1)) * {
            "h": 3600, "m": 60, "s": 1}[match.group(2)]
        if not 1 <= seconds <= 60 * 60 * 24:
            return None
        return {"command": "reminder",
                "title": (match.group(3) or "Timer").strip()[:200],
                "due": {"kind": "in_seconds", "seconds": seconds},
                "timer_seconds": seconds}
    match = re.fullmatch(
        r"(?:set (?:a )?timer|timer)(?: lagao)?(?: for)? (.+?)\s*"
        r"(seconds?|secs?|minutes?|mins?|hours?|hrs?)"
        + _timer_task, low)
    if match:
        amount_text = match.group(1).strip()
        unit = match.group(2)
        unit_seconds = (1 if unit.startswith("sec") else
                        60 if unit.startswith("min") else 3600)
        # FIX23-E2E: "timer for an hour" / "half an hour" are how
        # people say it; both fell through to the model.
        if amount_text in ("a", "an"):
            seconds = unit_seconds
        elif amount_text in ("half a", "half an", "half"):
            seconds = unit_seconds // 2
        elif amount_text in ("three quarters of an",
                             "three quarters of a",
                             "three quarters", "three quarter"):
            # FIX39-BACKEND: "timer for three quarters of an
            # hour" fell through while "quarter hour" worked.
            seconds = unit_seconds * 3 // 4
        elif amount_text in ("one and a half", "1 and a half",
                             "an and a half", "a and a half"):
            # FIX39-BACKEND: "timer for one and a half hours"
            # fell through while the reminder span worked.
            seconds = unit_seconds * 3 // 2
        elif amount_text in ("quarter a", "quarter an",
                             "quarter", "a quarter",
                             "quarter of an", "quarter of a"):
            # FIX38-BACKEND: "timer for quarter hour" / "a
            # quarter hour" fell through while "half hour"
            # worked (the reminder twin below saved due-less).
            seconds = unit_seconds // 4
        elif re.fullmatch(r"\d+\.\d+", amount_text):
            # FIX38-BACKEND: "timer for 1.5 hours" fell through
            # while "remind me in 1.5 hours" worked.
            value = float(amount_text) * unit_seconds
            seconds = int(value) if value == int(value) else -1
        else:
            if amount_text.isdigit():
                amount = int(amount_text)
            else:
                tokens = amount_text.replace("-", " ").split()
                parsed = _word_number(tokens, 0)
                amount = parsed[0] if parsed and \
                    parsed[1] == len(tokens) else -1
            seconds = amount * unit_seconds
        if 1 <= seconds <= 60 * 60 * 24:
            return {"command": "reminder",
                    "title": (match.group(3) or "Timer")
                    .strip()[:200],
                    "due": {"kind": "in_seconds",
                            "seconds": seconds},
                    "timer_seconds": seconds}
        return None
    # FIX30-E2E: "turn on voice replies" / "enable voice replies"
    # fell through — the toggle only knew the word "spoken", but a
    # customer says "voice replies" for the same switch.
    if re.fullmatch(
            r"(speak|read) (replies|responses|answers) aloud"
            r"( by default)?", low) or low in (
            "speak replies", "read replies aloud by default",
            "turn on spoken replies", "spoken replies on",
            "turn on voice replies", "voice replies on",
            "enable voice replies", "enable spoken replies",
            "speak your replies"):
        return {"command": "spoken_replies", "value": True}
    if re.fullmatch(
            r"(stop|don't|do not) (speak|speaking|read|reading)"
            r" (replies|responses|answers)( aloud)?", low) or low in (
            "turn off spoken replies", "spoken replies off",
            "mute replies", "turn off voice replies",
            "voice replies off", "disable voice replies",
            "disable spoken replies"):
        return {"command": "spoken_replies", "value": False}
    if re.fullmatch(
            r"(what('s| is) the )?(time|current time)"
            r"( is it| now)?", low) or low in (
            "what time is it", "tell me the time",
            "can you tell me the time", "could you tell me the time",
            "can you tell me what time it is", "show me the time",
            "show the time",
            # FIX16-E2E: Hindi spoken time (Roman + Devanagari)
            # fell through to the model — FIX15 honest remainder.
            "samay kya hai", "kya samay hai", "samay batao",
            "kitne baje hain abhi", "kitne baje hai abhi",
            "samay kya hua hai", "kitne baje hain", "kitne baje hai",
            # P51B99-B: ghadi twin fell through.
            "ghadi me kitne baje hain", "ghadi me kitne baje hai",
            "ghadi me kitne baje",
            "समय क्या है", "क्या समय है", "समय बताओ",
            "कितने बजे हैं", "कितने बजे है"):
        return {"command": "time"}
    if re.fullmatch(
            r"(what('s| is) )?(today'?s date|the date|today)"
            r"( is it)?", low) or low in (
            "what day is it", "what is the date today",
            "what's the date today", "can you tell me the date",
            # FIX12-E2E: the spoken forms a customer actually uses.
            "date", "date today",
            "what day is today", "which day is today",
            # FIX26-E2E: "what day is it today" fell through.
            "what day is it today", "which day is it today",
            # FIX35-BACKEND: "what date is it today" fell through
            # while "what day is it today" worked.
            "what date is it today", "what date is it",
            "which date is it today",
            "tell me what day it is",
            "what is today", "tell me the date",
            # FIX32-E2E: apostrophe-less / polite date asks.
            "tell me today's date", "tell me todays date",
            "whats todays date", "what's todays date",
            "day today", "which day", "what month is it",
            "what year is it", "current year", "current month",
            # FIX16-E2E: Hindi spoken date/day, same defect class.
            "aaj ki tareekh kya hai", "aaj ki tarikh kya hai",
            "aaj ki taarikh kya hai", "aaj taarikh kya hai",
            "aaj kaun si taarikh hai",
            # FIX45-B: "aaj ki date kya hai" / "what is today
            # date" fell through while tareekh/today's-date worked.
            "aaj ki date kya hai", "aaj date kya hai",
            "aaj ki date batao", "what is today date",
            "what is todays date", "today ki date kya hai",
            "tareekh batao", "aaj kaun sa din hai",
            "aaj konsa din hai", "aaj kaunsi tareekh hai",
            "आज की तारीख क्या है", "तारीख बताओ",
            # P51B5-B: the same ask without "की" fell through.
            "आज क्या तारीख है", "आज तारीख क्या है",
            "आज कौन सा दिन है", "आज कौनसा दिन है",
            # P51B7-C: same ask, words in the other order.
            "आज का दिन कौन सा है", "आज दिन कौन सा है",
            "aaj kitni tarikh hai", "आज कितनी तारीख है",
            # P51B12-B: "aaj kaun si tarikh hai" fell through
            # while "aaj kaunsi tareekh hai" worked.
            "aaj kaun si tarikh hai", "aaj kaun si tareekh hai",
            # P51B99-B: word-order twin fell through.
            "aaj din kya hai",
            "आज कौन सी तारीख है"):
        return {"command": "date"}
    # FIX17-E2E: tomorrow's date/day (EN + Hindi 'kal') fell
    # through to the model; same instant floor as today.
    if low in ("what date is tomorrow", "what is tomorrow's date",
               "what is the date tomorrow", "what's the date tomorrow",
               "tomorrow's date", "date tomorrow", "what day is tomorrow",
               "what day is it tomorrow",
               "which day is tomorrow", "tomorrow is which day",
               "kal ki tareekh kya hai", "kal ki tarikh kya hai",
               "kal ki taarikh kya hai", "kal kaun si taarikh hogi",
               "kal kaun si taarikh hai",
               "kal ki taarikh kya hogi",
               "kal kaun sa din hai", "kal konsa din hai",
               # P51B6-B: future-tense twin fell through.
               "kal kaun sa din hoga", "kal konsa din hoga",
               "kal kya din hoga", "kal din kya hoga",
               "kal kaunsi tareekh hai",
               "कल की तारीख क्या है", "कल कौन सा दिन है",
               # P51B9-B: "kal kitni tarikh hai" fell through
               # while "kal ki tarikh kya hai" worked.
               "kal kitni tarikh hai", "kal kitni tareekh hai",
               # P51B13-B: "kal kaun si tarikh hai" fell
               # through while "aaj kaun si tarikh hai" worked.
               "kal kaun si tarikh hai", "kal kaun si tareekh hai",
               "कल कौन सी तारीख है", "कल क्या तारीख है",
               "कल कितनी तारीख है",
               # P51B8-B: Hindi future-tense twins fell through.
               "कल कौन सा दिन होगा", "कल क्या दिन होगा"):
        return {"command": "date", "offset_days": 1}
    # FIX22-E2E: day-after-tomorrow is the next ordinary spoken
    # date ask; it fell through to the model.
    # FIX23-E2E: yesterday is the same date floor, one day back.
    if low in ("what day was yesterday", "what was yesterday's date",
               "what was the date yesterday", "yesterday's date",
               "date yesterday", "which day was yesterday"):
        return {"command": "date", "offset_days": -1}
    if low in ("what is the date day after tomorrow",
               "what's the date day after tomorrow",
               "what day is day after tomorrow",
               "which day is day after tomorrow",
               "day after tomorrow's date", "date day after tomorrow",
               "day after tomorrow is which day",
               # P51B8-B: Hindi परसों twins fell through while
               # Hinglish "parso …" worked.
               "परसों कौन सा दिन है", "परसों कौन सा दिन होगा",
               "परसों की तारीख क्या है", "परसों क्या तारीख है",
               "parso kitni tarikh hai", "परसों कितनी तारीख है",
               # P51B12-B: "parso kya din hoga" fell through
               # while "kal kya din hoga" worked.
               "parso kya din hoga", "parso kya din hai",
               "parso kaun sa din hoga", "परसों क्या दिन होगा",
               # P51B99-B: tareekh/taarikh twins fell through
               # while "parso ki date" answered.
               "parso ki tareekh kya hai",
               "parso ki taarikh kya hai",
               "parso ki tareekh kya hogi",
               "parso kaun si tareekh hogi"):
        return {"command": "date", "offset_days": 2}
    # FIX27-E: "days between 2026-01-01 and 2026-02-01" (the
    # everyday dates tool does this) and "flip a coin" / "roll a
    # dice" fell through to the model — a no-model user got
    # nothing. Strict whole-message shapes only.
    # P51B13-B: "aaj se 10 din baad kaun si tarikh hogi" /
    # "10 din baad kaun si tarikh hogi" fell through while
    # kal/parso worked. Exact calendar offset, bounded.
    offset_date = re.fullmatch(
        r"(?:aaj se )?(\d{1,4}) din (baad|pehle) "
        r"(?:kaun si tarikh|kaun sa din|kya tarikh|kya din)"
        r"(?: hogi| hoga| hai)?", low)
    if offset_date:
        days = int(offset_date.group(1))
        if days <= 3660:
            return {"command": "date",
                    "offset_days": days if offset_date.group(2) == "baad"
                    else -days}
        return None
    days_between = re.fullmatch(
        r"(?:how many\s+)?days\s+between\s+"
        r"(\d{4}-\d{2}-\d{2})\s+and\s+(\d{4}-\d{2}-\d{2})", low)
    if days_between:
        return {"command": "days_between",
                "start": days_between.group(1),
                "end": days_between.group(2)}
    if low in ("flip a coin", "toss a coin", "coin flip",
               "heads or tails"):
        return {"command": "coin_flip"}
    if low in ("roll a dice", "roll a die", "roll dice",
               "throw a dice"):
        return {"command": "dice_roll"}
    # FIX29-E: everyday spoken asks fell through to the model —
    # weekday of a date, EMI (the everyday money tool does it),
    # a number in words (cheque writing, Indian lakh/crore),
    # rupees-first split, random number in a range, round /
    # absolute / reciprocal, and "how many seconds in a day"
    # (unit convert needed a leading number). Strict shapes.
    weekday = re.fullmatch(
        r"(?:what|which) (?:day|weekday) (?:is|was|will be) "
        r"(\d{4}-\d{2}-\d{2})|day of (?:the )?week "
        r"(?:is |for )?(\d{4}-\d{2}-\d{2})", low)
    if weekday:
        return {"command": "weekday",
                "date": weekday.group(1) or weekday.group(2)}
    # P51B13-B: "15 janvari 2026 ko kaun sa din hai" / "15
    # january 2026 ko kaun sa din hoga" fell through while
    # the ISO-date weekday ask worked. Named month, real
    # calendar date only.
    named_weekday = re.fullmatch(
        r"(\d{1,2})[\s\-]+([^\s\-,]+),?[\s\-]+(\d{4})\s+ko\s+"
        r"(?:kaun sa din|kya din|kaun sa vaar)"
        r"(?:\s+(?:hai|hoga|tha))?", low)
    if named_weekday:
        _months = {
            "january": 1, "february": 2, "march": 3, "april": 4,
            "may": 5, "june": 6, "july": 7, "august": 8,
            "september": 9, "october": 10, "november": 11,
            "december": 12, "jan": 1, "feb": 2, "mar": 3,
            "apr": 4, "jun": 6, "jul": 7, "aug": 8, "sep": 9,
            "sept": 9, "oct": 10, "nov": 11, "dec": 12,
            "janvari": 1, "farvari": 2, "maarch": 3,
            "aprail": 4, "mai": 5, "julai": 7, "agast": 8,
            "sitambar": 9, "sitamber": 9, "aktubar": 10,
            "navambar": 11, "disambar": 12,
            "जनवरी": 1, "फ़रवरी": 2, "फरवरी": 2, "मार्च": 3,
            "अप्रैल": 4, "मई": 5, "जून": 6, "जुलाई": 7,
            "अगस्त": 8, "सितंबर": 9, "सितम्बर": 9,
            "अक्टूबर": 10, "अक्तूबर": 10, "नवंबर": 11,
            "नवम्बर": 11, "दिसंबर": 12, "दिसम्बर": 12}
        _month = _months.get(named_weekday.group(2))
        if _month:
            from datetime import date as _date

            try:
                _day = _date(int(named_weekday.group(3)), _month,
                             int(named_weekday.group(1)))
            except ValueError:
                return None
            return {"command": "weekday",
                    "date": _day.isoformat()}
        return None
    emi = re.fullmatch(
        r"(?:monthly )?emi (?:for|on) ([\d,]+(?:\.\d+)?) "
        r"(?:rupees )?(?:at|@) (\d+(?:\.\d+)?)\s*(?:%|percent) "
        r"(?:interest )?for (\d+(?:\.\d+)?) (years?|months?)", low)
    if emi:
        principal = float(emi.group(1).replace(",", ""))
        rate = float(emi.group(2))
        span = float(emi.group(3))
        months = span * 12 if emi.group(4).startswith("year") else span
        if 0 < principal <= 10**12 and 0 <= rate <= 100 \
                and months == int(months) and 1 <= months <= 600:
            return {"command": "emi", "principal": principal,
                    "rate": rate, "months": int(months)}
        return None
    words = re.fullmatch(
        r"(?:spell )?([\d,]+)(?: rupees)? in words", low)
    if words:
        value = int(words.group(1).replace(",", ""))
        if value <= 999_999_999:
            return {"command": "number_words", "value": value}
        return None
    split_rupees = re.fullmatch(
        r"([\d,]+(?:\.\d+)?) rupees split (?:among|between) "
        r"(\d+)(?: people| persons| friends)?", low)
    if split_rupees and int(split_rupees.group(2)) > 0:
        amount = split_rupees.group(1).replace(",", "")
        return {"command": "calculate",
                "expression": f"({amount})/({split_rupees.group(2)})"}
    random_range = re.fullmatch(
        r"random number between (-?\d+) and (-?\d+)", low)
    if random_range:
        lo, hi = int(random_range.group(1)), int(random_range.group(2))
        if lo > hi:
            lo, hi = hi, lo
        if hi - lo <= 10**9:
            return {"command": "random_number", "lo": lo, "hi": hi}
        return None
    round_match = re.fullmatch(
        r"round (-?\d+(?:\.\d+)?) to (\d+) decimal places?", low)
    if round_match and int(round_match.group(2)) <= 10:
        return {"command": "round_number",
                "value": float(round_match.group(1)),
                "places": int(round_match.group(2))}
    absolute = re.fullmatch(
        r"(?:absolute value|abs) of (-?\d+(?:\.\d+)?)", low)
    if absolute:
        return {"command": "absolute_value",
                "value": float(absolute.group(1))}
    reciprocal = re.fullmatch(
        r"reciprocal of (-?\d+(?:\.\d+)?)", low)
    if reciprocal and float(reciprocal.group(1)) != 0:
        return {"command": "reciprocal",
                "value": float(reciprocal.group(1))}
    unit_span = re.fullmatch(
        r"how many (seconds?|minutes?|hours?|days?|weeks?|months?) "
        r"(?:are )?(?:in|are in) an? "
        r"(minute|hour|day|week|month|year)", low)
    if unit_span:
        return {"command": "unit_span",
                "small": unit_span.group(1).rstrip("s"),
                "big": unit_span.group(2)}
    # FIX33-E2E: everyday no-AI text/number tools fell through
    # to the model — table of 7 (school homework), prime
    # numbers up to 20, spell/reverse/uppercase/lowercase,
    # count words, days in February 2028, bare "leap year
    # 2028", "roman numeral for 42", morse code, BMI. All are
    # plain deterministic tools (Epic 15 no-AI); strict
    # whole-message grammar, look-alikes fall through.
    # FIX43-E2E: "multiplication table 9" (no "of") fell through.
    table = re.fullmatch(
        r"(?:multiplication )?table (?:of )?(\d{1,3})"
        # FIX45-B: "7 ka table" fell through.
        r"|(\d{1,3}) times table|(\d{1,3}) ka table", low)
    if table:
        return {"command": "times_table",
                "value": int(table.group(1) or table.group(2)
                             or table.group(3))}
    primes = re.fullmatch(
        r"prime numbers (?:up to|till|until|below) (\d{1,4})", low)
    if primes and 2 <= int(primes.group(1)) <= 1000:
        return {"command": "prime_list",
                "value": int(primes.group(1))}
    spell = re.fullmatch(
        r"(?:how do you )?spell ([a-z][a-z'\-]{0,40})", low)
    if spell and spell.group(1) not in ("check", "checker"):
        return {"command": "spell_word", "word": spell.group(1)}
    # Text tools keep the customer's own case (raw, not low).
    reverse = re.fullmatch(
        r"reverse[:\s]+(\S{1,100})|reverse:\s*(.{1,200})",
        raw, flags=re.IGNORECASE)
    if reverse:
        return {"command": "reverse_text",
                "text": (reverse.group(1)
                         or reverse.group(2)).strip()}
    case_tool = re.fullmatch(
        # FIX49-B: "uppercase karo hello" uppercased the
        # verb too ("KARO HELLO").
        r"(uppercase|lowercase)(?: karo| kar do|"
        r" me(?:in)? (?:likho|badlo))?[:\s]+"
        r"(.{1,300})",
        raw, flags=re.IGNORECASE)
    if case_tool:
        case_text = case_tool.group(2).strip()
        # P51B108-B: "uppercase sangam likho" uppercased the
        # trailing verb too ("SANGAM LIKHO") — in Hinglish
        # order the verb at the end is the instruction.
        case_text = re.sub(
            r"\s+(?:likho|karo|kar do)$", "", case_text,
            flags=re.IGNORECASE).strip() or case_text
        return {"command": "case_text",
                "kind": case_tool.group(1).lower(),
                "text": case_text}
    word_count = re.fullmatch(
        r"(?:count words in|how many words in)[:\s]+(.{1,500})",
        raw, flags=re.IGNORECASE)
    if word_count:
        return {"command": "word_count",
                "text": word_count.group(1).strip()}
    month_days = re.fullmatch(
        r"(?:how many )?days in (january|february|march|april|"
        r"may|june|july|august|september|october|november|"
        r"december)(?: (\d{4}))?", low)
    if month_days:
        return {"command": "month_days",
                "month": month_days.group(1),
                "year": (int(month_days.group(2))
                         if month_days.group(2) else None)}
    leap_bare = re.fullmatch(r"leap year (\d{1,4})", low)
    if leap_bare:
        return {"command": "leap_year",
                "year": int(leap_bare.group(1))}
    roman_for = re.fullmatch(
        r"roman numerals? for (\d{1,4})", low)
    if roman_for and 1 <= int(roman_for.group(1)) <= 3999:
        return {"command": "roman",
                "value": int(roman_for.group(1))}
    morse = re.fullmatch(
        r"morse code for ([a-z0-9 ]{1,100})", low)
    if morse and morse.group(1).strip():
        return {"command": "morse_code",
                "text": morse.group(1).strip()}
    bmi = re.fullmatch(
        r"bmi (?:for )?(\d+(?:\.\d+)?)\s*kg "
        r"(?:and )?(\d+(?:\.\d+)?)\s*(cm|m|metres?|meters?)",
        low)
    if bmi:
        weight = float(bmi.group(1))
        height = float(bmi.group(2))
        height_m = height / 100 if bmi.group(3) == "cm" else height
        if 10 <= weight <= 500 and 0.5 <= height_m <= 2.5:
            return {"command": "bmi", "weight_kg": weight,
                    "height_m": height_m}
        return None
    # FIX34-E2E: ordinary school/shop/date asks fell through to
    # the model — "is 100 a leap year" (only 4-digit years
    # matched), "sqrt of 144" (only "square root of" / bare
    # "sqrt 144"), "sum of 1 to 100", "discount of 20 percent
    # on 1000" (only "20% off 1000"), named dates in
    # days-between/weekday (only ISO), "number in words 123"
    # (only "123 in words"), "dark mode on" (above), "what is
    # pi". Strict whole-message grammar; look-alikes fall
    # through.
    sum_range = re.fullmatch(
        r"sum of (?:numbers )?(?:from )?(-?\d+) to (-?\d+)", low)
    if sum_range:
        first, last = int(sum_range.group(1)), int(sum_range.group(2))
        if first <= last and abs(first) <= 10**6 \
                and abs(last) <= 10**6:
            count = last - first + 1
            return {"command": "calculate",
                    "expression": f"({count})*({first}+{last})/2"}
        return None
    discount = re.fullmatch(
        r"(?:discount of )?(\d+(?:\.\d+)?)\s*(?:%|percent) "
        r"discount on ([\d,]+(?:\.\d+)?)"
        r"|discount of (\d+(?:\.\d+)?)\s*(?:%|percent) "
        r"on ([\d,]+(?:\.\d+)?)", low)
    if discount:
        pct = discount.group(1) or discount.group(3)
        amount = (discount.group(2) or discount.group(4)) \
            .replace(",", "")
        if float(pct) <= 100:
            return {"command": "calculate",
                    "expression":
                        f"({amount})-(({pct}/100)*({amount}))"}
        return None
    _months = {name: i + 1 for i, name in enumerate(
        ("january", "february", "march", "april", "may", "june",
         "july", "august", "september", "october", "november",
         "december"))}
    _named = (r"(?:(\d{1,2}) (january|february|march|april|may|"
              r"june|july|august|september|october|november|"
              r"december) (\d{4})|(january|february|march|april|"
              r"may|june|july|august|september|october|november|"
              r"december) (\d{1,2})(?:st|nd|rd|th)?,? (\d{4}))")

    def _named_iso(groups, offset):
        day = groups[offset] or groups[offset + 4]
        month = groups[offset + 1] or groups[offset + 3]
        year = groups[offset + 2] or groups[offset + 5]
        return (f"{int(year):04d}-{_months[month]:02d}-"
                f"{int(day):02d}")

    named_between = re.fullmatch(
        r"(?:how many )?days between " + _named + r" and "
        + _named, low)
    if named_between:
        groups = named_between.groups()
        return {"command": "days_between",
                "start": _named_iso(groups, 0),
                "end": _named_iso(groups, 6)}
    named_weekday = re.fullmatch(
        r"(?:weekday of|what day is|which day is) " + _named, low)
    if named_weekday:
        return {"command": "weekday",
                "date": _named_iso(named_weekday.groups(), 0)}
    words_prefix = re.fullmatch(
        r"(?:number|amount) in words ([\d,]+)(?: rupees)?", low)
    if words_prefix:
        value = int(words_prefix.group(1).replace(",", ""))
        if value <= 999_999_999:
            return {"command": "number_words", "value": value}
        return None
    if low in ("what is pi", "value of pi", "pi value"):
        return {"command": "constant", "kind": "pi"}
    # FIX35-E2E: demo-day school/shop asks fell through to the
    # model — geometry (area/perimeter/circumference),
    # "percentage 45 out of 50", "is 17 even or odd",
    # "is madam a palindrome", "word count <text>" prefix,
    # BMI height-first, "remainder when 17 divided by 5",
    # multiples, Fibonacci, dozen, profit/loss, plain
    # interest, sin/cos/tan degrees. Strict whole-message
    # grammar; look-alikes fall through.
    _num = r"(\d+(?:\.\d+)?)"
    geometry = (
        (re.fullmatch(r"area of (?:a )?circle (?:with )?radius "
                      + _num, low), "area_circle"),
        (re.fullmatch(r"circumference of (?:a )?circle "
                      r"(?:with )?radius " + _num, low),
         "circumference"),
        (re.fullmatch(r"area of (?:a )?square (?:with )?side "
                      + _num, low), "area_square"),
        (re.fullmatch(r"perimeter of (?:a )?square (?:with )?"
                      r"side " + _num, low), "perimeter_square"),
    )
    for match_g, kind_g in geometry:
        if match_g and 0 < float(match_g.group(1)) <= 10**6:
            return {"command": "geometry", "kind": kind_g,
                    "a": float(match_g.group(1)), "b": None}
    geometry2 = (
        (re.fullmatch(r"area of (?:a )?rectangle (?:with )?"
                      r"length " + _num + r"(?: and)? width "
                      + _num, low), "area_rectangle"),
        (re.fullmatch(r"perimeter of (?:a )?rectangle "
                      r"(?:with )?length " + _num
                      + r"(?: and)? width " + _num, low),
         "perimeter_rectangle"),
        (re.fullmatch(r"area of (?:a )?triangle (?:with )?"
                      r"base " + _num + r"(?: and)? height "
                      + _num, low), "area_triangle"),
    )
    for match_g, kind_g in geometry2:
        if match_g and all(
                0 < float(v) <= 10**6 for v in match_g.groups()):
            return {"command": "geometry", "kind": kind_g,
                    "a": float(match_g.group(1)),
                    "b": float(match_g.group(2))}
    percentage = re.fullmatch(
        r"(?:percentage|percent) " + _num + r" out of " + _num, low)
    if percentage and float(percentage.group(2)) != 0:
        return {"command": "calculate",
                "expression": f"({percentage.group(1)}/"
                              f"{percentage.group(2)})*100"}
    even_odd = re.fullmatch(
        r"(?:is )?(-?\d+) (?:even or odd|odd or even)"
        r"|(?:even or odd|odd or even) (-?\d+)"
        r"|is (-?\d+) (even|odd)", low)
    if even_odd:
        value = next(g for g in even_odd.groups()[:3] if g)
        return {"command": "even_odd", "value": int(value)}
    palindrome = re.fullmatch(
        r"is ([a-z0-9][a-z0-9 ]{0,60}?) a palindrome"
        r"|palindrome check[:\s]+([a-z0-9][a-z0-9 ]{0,60})", low)
    if palindrome:
        return {"command": "palindrome",
                "text": (palindrome.group(1)
                         or palindrome.group(2)).strip()}
    # FIX38-E2E: "word count of hello world" counted "of".
    word_count_prefix = re.fullmatch(
        r"word count of[:\s]+(.{1,500})", raw, flags=re.IGNORECASE) \
        or re.fullmatch(
        # P51B101-G: "word count: of mice and men" fell through
        # (FIX48-B rewrite dropped the colon form the frontend
        # candidate still advertises); after a colon the text is
        # verbatim, so a leading "of" is counted.
        r"word count:\s*(.{1,500})", raw, flags=re.IGNORECASE) \
        or re.fullmatch(
        # FIX48-B: "word count karo hello world" counted
        # the verb "karo" as a word of the text.
        r"word count (?:karo |kar do )?(.{1,500})", raw,
        flags=re.IGNORECASE)
    if word_count_prefix:
        return {"command": "word_count",
                "text": word_count_prefix.group(1).strip()}
    bmi_h = re.fullmatch(
        r"bmi (?:for )?height " + _num
        + r"\s*(cm|m|metres?|meters?)(?: and)? weight "
        + _num + r"\s*kg", low)
    if bmi_h:
        height = float(bmi_h.group(1))
        height_m = height / 100 if bmi_h.group(2) == "cm" else height
        weight = float(bmi_h.group(3))
        if 10 <= weight <= 500 and 0.5 <= height_m <= 2.5:
            return {"command": "bmi", "weight_kg": weight,
                    "height_m": height_m}
        return None
    remainder = re.fullmatch(
        r"remainder (?:when|of) (-?\d+) divided by (-?\d+)", low)
    if remainder and int(remainder.group(2)) != 0:
        return {"command": "calculate",
                "expression": f"({remainder.group(1)})%"
                              f"({remainder.group(2)})"}
    multiples = re.fullmatch(
        r"multiples of (\d{1,4}) (?:up to|till|until) (\d{1,6})",
        low)
    if multiples and int(multiples.group(1)) > 0 \
            and int(multiples.group(2)) // int(
                multiples.group(1)) <= 100:
        return {"command": "multiples",
                "step": int(multiples.group(1)),
                "limit": int(multiples.group(2))}
    fibonacci = re.fullmatch(
        r"(?:first )?(\d{1,2}) fibonacci numbers?"
        r"|fibonacci (?:numbers )?(?:up to|till) (\d{1,2})", low)
    if fibonacci:
        count = int(fibonacci.group(1) or fibonacci.group(2))
        if 1 <= count <= 50:
            return {"command": "fibonacci", "count": count}
        return None
    dozen = re.fullmatch(
        r"(\d+(?:\.\d+)?) dozen(?: eggs)? is how many"
        r"|how many (?:are )?in (\d+(?:\.\d+)?) dozen", low)
    if dozen:
        value = dozen.group(1) or dozen.group(2)
        return {"command": "calculate",
                "expression": f"({value})*12"}
    profit_loss = re.fullmatch(
        r"(profit|loss) if cost price " + _num
        + r"(?: and)? selling price " + _num, low)
    if profit_loss:
        cost, selling = profit_loss.group(2), profit_loss.group(3)
        expr = (f"({selling})-({cost})"
                if profit_loss.group(1) == "profit"
                else f"({cost})-({selling})")
        return {"command": "calculate", "expression": expr}
    plain_interest = re.fullmatch(
        r"interest " + _num + r"\s*(?:%|percent) of " + _num, low)
    if plain_interest:
        return {"command": "calculate",
                "expression": f"({plain_interest.group(1)}/100)*"
                              f"({plain_interest.group(2)})"}
    trig = re.fullmatch(
        r"(sin|cos|tan) (-?\d+(?:\.\d+)?)(?: degrees?)?", low)
    if trig:
        return {"command": "trig", "kind": trig.group(1),
                "degrees": float(trig.group(2))}
    # FIX36-E2E: next demo-day school/shop asks fell through to
    # the model — factors, volume/surface area, hypotenuse,
    # speed/distance/time, sum of first n / bare "sum 1 to 100"
    # (only "sum of" worked), largest/smallest, count
    # vowels/letters, marks percentage, price after discount,
    # next prime, "reverse the word X", capitalise. Strict
    # whole-message grammar; look-alikes fall through.
    factors = re.fullmatch(r"factors of (\d{1,9})", low)
    if factors and int(factors.group(1)) >= 1:
        return {"command": "factors",
                "value": int(factors.group(1))}
    solid1 = (
        (re.fullmatch(r"volume of (?:a )?cube (?:with )?side "
                      + _num, low), "volume_cube"),
        (re.fullmatch(r"volume of (?:a )?sphere (?:with )?"
                      r"radius " + _num, low), "volume_sphere"),
        (re.fullmatch(r"surface area of (?:a )?cube (?:with )?"
                      r"side " + _num, low), "surface_cube"),
        (re.fullmatch(r"surface area of (?:a )?sphere (?:with )?"
                      r"radius " + _num, low), "surface_sphere"),
    )
    for match_s, kind_s in solid1:
        if match_s and 0 < float(match_s.group(1)) <= 10**6:
            return {"command": "geometry", "kind": kind_s,
                    "a": float(match_s.group(1)), "b": None}
    solid2 = (
        (re.fullmatch(r"volume of (?:a )?cylinder (?:with )?"
                      r"radius " + _num + r"(?: and)? height "
                      + _num, low), "volume_cylinder"),
        (re.fullmatch(r"volume of (?:a )?cuboid (?:with )?"
                      r"length " + _num + r"(?: and)? width "
                      + _num + r"(?: and)? height " + _num, low),
         "volume_cuboid"),
        (re.fullmatch(r"hypotenuse of (?:a )?(?:right )?"
                      r"triangle (?:with )?sides? " + _num
                      + r"(?: and)? " + _num, low), "hypotenuse"),
        (re.fullmatch(r"pythagoras hypotenuse " + _num
                      + r"(?: and)? " + _num, low), "hypotenuse"),
        # FIX43-E2E: bare "pythagoras 3 4" / "hypotenuse 3 4".
        (re.fullmatch(r"(?:pythagoras|hypotenuse) " + _num
                      + r"(?: and)? " + _num, low), "hypotenuse"),
    )
    for match_s, kind_s in solid2:
        if match_s and all(
                0 < float(v) <= 10**6 for v in match_s.groups()):
            plan_s = {"command": "geometry", "kind": kind_s,
                      "a": float(match_s.group(1)),
                      "b": float(match_s.group(2))}
            if kind_s == "volume_cuboid":
                plan_s["c"] = float(match_s.group(3))
            return plan_s
    speed = re.fullmatch(
        r"speed if distance " + _num
        + r"(?:\s*(?:km|kilometres?|kilometers?|miles?|m))?"
        + r"(?: and)? time " + _num
        + r"(?:\s*(?:hours?|hrs?|minutes?|mins?|seconds?))?", low)
    if speed and float(speed.group(2)) != 0:
        return {"command": "calculate",
                "expression": f"({speed.group(1)})/"
                              f"({speed.group(2)})"}
    distance = re.fullmatch(
        r"distance if speed " + _num
        + r"(?:\s*(?:kmph|km/h|mph|m/s))?(?: and)? time " + _num
        + r"(?:\s*(?:hours?|hrs?|minutes?|mins?|seconds?))?", low)
    if distance:
        return {"command": "calculate",
                "expression": f"({distance.group(1)})*"
                              f"({distance.group(2)})"}
    travel_time = re.fullmatch(
        r"time if distance " + _num
        + r"(?:\s*(?:km|kilometres?|kilometers?|miles?|m))?"
        + r"(?: and)? speed " + _num
        + r"(?:\s*(?:kmph|km/h|mph|m/s))?", low)
    if travel_time and float(travel_time.group(2)) != 0:
        return {"command": "calculate",
                "expression": f"({travel_time.group(1)})/"
                              f"({travel_time.group(2)})"}
    sum_first = re.fullmatch(
        r"sum of first (\d{1,7}) (?:natural )?numbers?", low)
    if sum_first and int(sum_first.group(1)) >= 1:
        n_first = int(sum_first.group(1))
        return {"command": "calculate",
                "expression": f"({n_first})*({n_first}+1)/2"}
    sum_bare = re.fullmatch(r"sum (-?\d+) to (-?\d+)", low)
    if sum_bare:
        first, last = int(sum_bare.group(1)), int(sum_bare.group(2))
        if first <= last and abs(first) <= 10**6 \
                and abs(last) <= 10**6:
            count = last - first + 1
            return {"command": "calculate",
                    "expression": f"({count})*({first}+{last})/2"}
        return None
    # FIX43-E2E: "highest/maximum/minimum of ..." and
    # "lowest number of ..." fell through though largest/
    # smallest worked; numeric compare did too.
    extreme = re.fullmatch(
        # FIX45-B: "max of 10 20 30" / "min of ..." fell
        # through while maximum/minimum worked.
        r"(largest|biggest|greatest|highest|maximum|max|smallest|"
        r"lowest|minimum|min)(?: number)? of "
        r"(-?\d+(?:\.\d+)?(?:[ ,]+(?:and )?-?\d+(?:\.\d+)?)+)",
        low)
    if extreme:
        values = [float(v) for v in re.findall(
            r"-?\d+(?:\.\d+)?", extreme.group(2))]
        if 2 <= len(values) <= 50:
            kind = {"max": "maximum",
                    "min": "minimum"}.get(extreme.group(1),
                                          extreme.group(1))
            return {"command": "extreme",
                    "kind": kind, "values": values}
        return None
    # FIX45-B: "10 20 30 ka total/average" fell through while
    # "total of 10 20 30" worked.
    ka_listing = re.fullmatch(
        r"(-?\d+(?:\.\d+)?(?:[ ,]+-?\d+(?:\.\d+)?)+)"
        r"\s+ka\s+(total|sum|average|mean)", low)
    if ka_listing:
        values = re.findall(r"-?\d+(?:\.\d+)?",
                             ka_listing.group(1))
        if 2 <= len(values) <= 50:
            joined = "+".join(f"({v})" for v in values)
            expr = (f"({joined})/{len(values)}"
                    if ka_listing.group(2) in ("average", "mean")
                    else joined)
            return {"command": "calculate", "expression": expr}
        return None
    # P51B18-B: "10 50 30 me sabse bada/chhota kitna hai"
    # fell through while "largest of 10 50 30" answered.
    sabse = re.fullmatch(
        r"(-?\d+(?:\.\d+)?(?:[ ,]+-?\d+(?:\.\d+)?)+)"
        r"\s+me\s+sabse\s+(bada|badi|chhota|chhoti)"
        r"(?:\s+kaun\s+sa\s+hai|\s+kitna\s+hai)?", low)
    if sabse:
        values = [float(v) for v in re.findall(
            r"-?\d+(?:\.\d+)?", sabse.group(1))]
        if 2 <= len(values) <= 50:
            return {"command": "extreme",
                    "kind": ("largest" if sabse.group(2)
                             in ("bada", "badi") else "smallest"),
                    "values": values}
        return None
    compare_nums = re.fullmatch(
        r"(?:compare (-?\d+(?:\.\d+)?) (?:and|with|to) "
        r"(-?\d+(?:\.\d+)?)|which is (bigger|larger|greater|"
        r"smaller|less) (-?\d+(?:\.\d+)?) or "
        r"(-?\d+(?:\.\d+)?))", low)
    if compare_nums:
        if compare_nums.group(1) is not None:
            kind_c = "largest"
            pair_c = [float(compare_nums.group(1)),
                      float(compare_nums.group(2))]
        else:
            kind_c = ("largest" if compare_nums.group(3) in (
                "bigger", "larger", "greater") else "smallest")
            pair_c = [float(compare_nums.group(4)),
                      float(compare_nums.group(5))]
        return {"command": "extreme", "kind": kind_c,
                "values": pair_c}
    vowels = re.fullmatch(
        r"(?:count vowels in|how many vowels in|vowels in)"
        r"[:\s]+([A-Za-z][A-Za-z'\-]{0,60})", raw, flags=re.IGNORECASE)
    if vowels and any(ch.isalpha() for ch in vowels.group(1)):
        return {"command": "vowel_count",
                "text": vowels.group(1).strip()}
    letters = re.fullmatch(
        r"(?:count letters in|how many letters in|letters in)"
        r"[:\s]+([A-Za-z][A-Za-z'\-]{0,60})", raw, flags=re.IGNORECASE)
    if letters and any(ch.isalpha() for ch in letters.group(1)):
        return {"command": "letter_count",
                "text": letters.group(1).strip()}
    marks = re.fullmatch(
        r"marks " + _num + r" out of " + _num
        + r"(?: percentage| percent)?"
        r"|" + _num + r" out of " + _num
        + r" (?:in )?(?:percentage|percent)", low)
    if marks:
        got = marks.group(1) or marks.group(3)
        total = marks.group(2) or marks.group(4)
        if float(total) != 0:
            return {"command": "calculate",
                    "expression": f"({got}/{total})*100"}
        return None
    price_after = re.fullmatch(
        r"price after " + _num
        + r"\s*(?:%|percent) discount on ([\d,]+(?:\.\d+)?)", low)
    if price_after and float(price_after.group(1)) <= 100:
        amount = price_after.group(2).replace(",", "")
        return {"command": "calculate",
                "expression": f"({amount})-"
                              f"(({price_after.group(1)}/100)"
                              f"*({amount}))"}
    next_prime = re.fullmatch(
        r"next prime (?:number )?(?:after|above) (\d{1,9})", low)
    if next_prime:
        return {"command": "next_prime",
                "value": int(next_prime.group(1))}
    reverse_word = re.fullmatch(
        r"reverse the word[:\s]+(\S{1,100})", raw,
        flags=re.IGNORECASE)
    if reverse_word:
        return {"command": "reverse_text",
                "text": reverse_word.group(1).strip()}
    capitalise = re.fullmatch(
        # P51B108-B: "title case me likho mera naam" title-cased
        # the filler ("Me Likho Mera Naam") — me likho/badlo is
        # grammar here too, as in the uppercase root (b107).
        r"(?:capitalise|capitalize|title case)"
        r"(?: karo| kar do| me(?:in)? (?:likho|badlo))?"
        r"[:\s]+(.{1,300})",
        raw, flags=re.IGNORECASE)
    if capitalise:
        return {"command": "case_text", "kind": "capitalise",
                "text": capitalise.group(1).strip()}
    # FIX37-E2E: next demo-day stats/money/text asks fell
    # through to the model — median/mode/range, simple and
    # compound interest, primes between, sort, simplify
    # fraction/ratio, consonants, first/last letter, remove
    # spaces, fraction-of in words, date plus/minus days, BMI
    # weight-first labelled. Strict whole-message grammar;
    # look-alikes ("median income in india essay", "mode of
    # transport in india history") still fall through.
    _list = (r"(-?\d+(?:\.\d+)?"
             r"(?:[ ,]+(?:and )?-?\d+(?:\.\d+)?)+)")
    # RM-A: one number still has a median/mode/range — answer it
    # instantly instead of sending "median of 42" to a model.
    stats_list = re.fullmatch(
        r"(median|mode|range) of (-?\d+(?:\.\d+)?"
        r"(?:[ ,]+(?:and )?-?\d+(?:\.\d+)?)*)", low)
    if stats_list:
        values = [float(v) for v in re.findall(
            r"-?\d+(?:\.\d+)?", stats_list.group(2))]
        if 1 <= len(values) <= 50:
            return {"command": "stats_list",
                    "kind": stats_list.group(1), "values": values}
        return None
    # FIX42-B (owner: "analyze not working"): "analyze sales
    # 100 200 300" / "analyze this data: jan 100 feb 150" fell
    # through to a tiny model (invented arithmetic) or, with no
    # model, to nothing. Numbers are deterministic — analyze
    # them instantly, in the same plain sections Analyze mode
    # promises. Strict whole-message grammar: any stray word
    # ("analyze my life story", "analyze sales report essay")
    # still falls through to the model.
    # FIX43-E2E: "analyze the numbers ...", "analyze my
    # expenses ...", "data analysis [of] ..." and a topic word
    # before labelled pairs ("analyze expenses rent 10000
    # food 5000") still fell through — owner: analyze not
    # working. Same strict whole-message grammar.
    analyze_nums = re.fullmatch(
        r"(?:(?:analyze|analyse)(?:\s+(?:this|the|my))?"
        r"(?:\s+(data|numbers|values|sales|marks|scores|"
        r"results|expenses))?|data\s+(?:analysis|analyze|analyse)"
        # FIX44-E2E: "data analyze ...", "statistics/stats/
        # summary [of] 10 20 30" fell through while "analyze
        # ..." / "data analysis ..." worked (owner: analyze
        # not working). Same strict whole-message grammar.
        r"(?:\s+of)?|(?:statistics|stats|summary)(?:\s+of)?"
        # FIX45-B: "analysis of 100 200 300" fell through.
        r"|analysis\s+of)"
        r"\s*[:\-]?\s+(.+)", low)
    if analyze_nums:
        # FIX43-B: the FIX42 grammar still lost ordinary forms —
        # a topic before labelled pairs ("analyze expenses rent
        # 10000 food 5000", "monthly sales jan 100 feb 150"),
        # "jan: 100" / "jan=100" labels, %/currency values, a
        # bracketed list, "the/my data" — and "jan-100" was read
        # as jan = -100 (sign flip). Normalise each stated form
        # to label/value tokens; strict whole-message grammar
        # still sends stray-word asks to the model.
        rest = analyze_nums.group(2).strip()
        out_of = None
        _out_of = re.search(
            r"\s+out of\s+(\d[\d,]*(?:\.\d+)?)\s*$", rest)
        if _out_of:
            out_of = float(_out_of.group(1).replace(",", ""))
            rest = rest[:_out_of.start()].strip()
            if out_of <= 0:
                out_of = None
                rest = analyze_nums.group(2).strip()
        rest = rest.strip("[]()")
        # FIX44-E2E: "analyze 10,20,30" / "analyze numbers:
        # 10,20,30" fell through — the number token ate the
        # whole comma list as one grouped number. A bare comma
        # list whose groups are not all 3-digit grouping
        # ("1,000" stays one number) is a list of values.
        if re.fullmatch(r"-?\d+(?:\.\d+)?"
                        r"(?:,-?\d+(?:\.\d+)?)+", rest) and not all(
                len(g.lstrip("-").split(".")[0]) == 3
                for g in rest.split(",")[1:]):
            rest = rest.replace(",", " ")
        rest = rest.replace(" and ", " ")
        # FIX44-B: ordinary stated forms still fell through or,
        # worse, read wrong — "q1 100 q2 150" split the label
        # into q=1, 100…; "1e3 2e3" into 1, e=3…; "2023 100
        # 2024 150" treated years as values; "100,200,300" as
        # one giant thousands number; "80/100 90/100", "10k
        # 20k", "1.5 lakh 2 lakh", "jan 100/-", "60kg 62kg",
        # "30°c 32°c", ".5 .75", "jan|100" and a trailing
        # "average" all fell through. Normalise each stated
        # form; strict whole-message grammar still applies.
        # FIX45-B: trailing median/mode/highest/lowest/graph/
        # chart/trend asks fell through while trailing
        # average/total worked — the full analysis already
        # reports every one of those sections.
        rest = re.sub(
            r"\s+(?:average|mean|total|sum|median|mode|range|"
            r"highest|lowest|maximum|minimum|max|min|graph|"
            # FIX46-B: trailing percentage/variance/standard
            # deviation fell through while trailing average
            # worked — the full analysis reports them all.
            r"chart|trend|analysis|percentage|percent|variance|"
            r"standard deviation|std dev|deviation|summary|"
            # FIX47-B: trailing growth/percent-change likewise.
            r"statistics|stats|insights?|report|growth|"
            r"growth rate|percent(?:age)? change|change)$",
            "", rest)
        # Repeated "80 out of 100, 90 out of 100" (the trailing
        # one was already lifted into out_of above).
        if out_of is not None:
            rest = re.sub(
                r"(-?\d[\d,]*(?:\.\d+)?)\s+out of\s+"
                + re.escape(str(int(out_of))
                            if out_of == int(out_of)
                            else str(out_of)) + r"\b",
                r"\1", rest)
        # Fraction-of-total marks: one shared denominator is
        # the out-of; mixed denominators become percentages.
        _fracs = re.findall(
            r"(-?\d[\d,]*(?:\.\d+)?)\s*/\s*(\d[\d,]*(?:\.\d+)?)",
            rest)
        if _fracs and out_of is None:
            _dens = {float(d.replace(",", "")) for _n, d in _fracs}
            if len(_dens) == 1 and _dens.pop() > 0:
                out_of = float(_fracs[0][1].replace(",", ""))
                rest = re.sub(
                    r"(-?\d[\d,]*(?:\.\d+)?)\s*/\s*"
                    r"\d[\d,]*(?:\.\d+)?", r"\1", rest)
            else:
                rest = re.sub(
                    r"(-?\d[\d,]*(?:\.\d+)?)\s*/\s*"
                    r"(\d[\d,]*(?:\.\d+)?)",
                    lambda m: str(
                        float(m.group(1).replace(",", ""))
                        / float(m.group(2).replace(",", ""))
                        * 100) if float(
                            m.group(2).replace(",", "")) else "x",
                    rest)
                out_of = 100.0
        # Indian rupee suffix and scale words/letters.
        rest = re.sub(r"(-?\d[\d,]*(?:\.\d+)?)\s*/-", r"\1", rest)
        for _word, _mult in (("crore", 10_000_000),
                             ("lakh", 100_000),
                             ("thousand", 1_000),
                             ("million", 1_000_000)):
            rest = re.sub(
                r"(-?\d[\d,]*(?:\.\d+)?)\s*" + _word + r"\b",
                lambda m, mult=_mult: str(
                    float(m.group(1).replace(",", "")) * mult),
                rest)
        rest = re.sub(
            r"(-?\d[\d,]*(?:\.\d+)?)k(?=\s|$|,|;)",
            lambda m: str(
                float(m.group(1).replace(",", "")) * 1_000), rest)
        # Unit dressing on a value is not a label.
        rest = re.sub(
            r"(-?\d[\d,]*(?:\.\d+)?)\s*"
            r"(?:°c|°f|degrees?|kg|g|mg|cm|mm|km|ml|litres?|"
            r"liters?|metres?|meters?|seconds?|minutes?|hours?|"
            r"days?|weeks?|months?|years?|units?|items?|"
            r"people|persons?)(?=\s|$|,|;)", r"\1", rest)
        # Currency/percent dressing on a value is not a label.
        rest = re.sub(r"(?:₹|\$|\brs\.?|\binr)\s*"
                      r"(-?\d[\d,]*(?:\.\d+)?)", r"\1", rest)
        rest = re.sub(r"(-?\d[\d,]*(?:\.\d+)?)\s*"
                      r"(?:%|percent|rupees?|rs\.?)(?=\s|$|,|;)",
                      r"\1", rest)
        # label: value / label=value / label-value (the hyphen
        # is a separator here, never a minus sign).
        rest = re.sub(r"([a-z]+\d*)\s*[:=|]\s*(-?\d)", r"\1 \2",
                      rest)
        # A topic colon ("scores: maths 80 …", "this data:
        # jan 100 …") is a separator, not a stray symbol.
        rest = re.sub(r"([a-z]+):\s+", r"\1 ", rest)
        rest = re.sub(r"([a-z]+)-(\d)", r"\1 \2", rest)
        _num_tok = (r"-?(?:\d[\d,]*(?:\.\d+)?|\.\d+)"
                    r"(?:e[+-]?\d+)?")
        _label_tok = r"[a-z]+\d*"
        tokens = re.findall(_num_tok + "|" + _label_tok, rest)
        if re.sub(_num_tok + "|" + _label_tok + r"|[\s,;|]+", "",
                  rest):
            tokens = []
        # A comma list with no spaces ("100,200,300") tokenises
        # as one thousands number; when that leaves fewer than
        # two values, the commas were separators, not grouping
        # ("1,000 2,000" keeps its grouping — two values read).
        _bare = [t for t in tokens
                 if re.fullmatch(_num_tok, t)]
        if len(_bare) < 2 and re.search(r"\d,\d", rest):
            _split_rest = re.sub(r"(?<=\d),(?=\d)", " ", rest)
            _split_tokens = re.findall(
                _num_tok + "|" + _label_tok, _split_rest)
            if not re.sub(_num_tok + "|" + _label_tok
                          + r"|[\s,;|]+", "", _split_rest):
                tokens = _split_tokens

        def _analyze_pairs(toks):
            pairs = []
            index = 0
            while index < len(toks):
                token = toks[index]
                if re.fullmatch(_num_tok, token):
                    pairs.append((None, float(
                        token.replace(",", ""))))
                    index += 1
                elif index + 1 < len(toks) and re.fullmatch(
                        _num_tok, toks[index + 1]):
                    pairs.append((token, float(
                        toks[index + 1].replace(",", ""))))
                    index += 2
                else:
                    return None
            return pairs

        # A topic is up to two leading words ("expenses",
        # "monthly sales", "the data"); filler words name no
        # topic. Smallest topic that parses wins, so labelled
        # pairs keep their labels.
        _filler = {"this", "the", "my", "data", "numbers",
                   "values", "results", "following", "given",
                   "below",
                   # FIX48-B: "analyze karo 10 20 30" showed
                   # the verb as the topic ("for karo").
                   "karo", "kar", "do", "please",
                   # FIX49-B: "analyze these numbers …" /
                   # "analyze karna hai …" showed "these" /
                   # "karna hai" as the topic.
                   "these", "those", "karna", "hai", "ye",
                   "yeh", "in"}
        _candidates = []
        _doc_ref = {"chapter", "unit", "part", "section", "lesson",
                    "page", "question", "figure", "table", "class",
                    "grade", "step", "level", "version"}
        # Year labels: "2023 100 2024 150" is two labelled
        # pairs, not four values — only when the year/value
        # alternation is unambiguous (2+ increasing years).
        if len(tokens) >= 4 and len(tokens) % 2 == 0:
            _years = tokens[0::2]
            if all(re.fullmatch(r"(?:19|20)\d\d", y)
                   for y in _years) and all(
                    re.fullmatch(_num_tok, v)
                    for v in tokens[1::2]) and _years == sorted(
                    _years) and len(set(_years)) == len(_years):
                _candidates.append((False, 0, [
                    (y, float(v.replace(",", "")))
                    for y, v in zip(_years, tokens[1::2],
                                    strict=True)]))
        for topic_len in (0, 1, 2):
            if topic_len and (len(tokens) <= topic_len or any(
                    re.fullmatch(_num_tok, tok)
                    for tok in tokens[:topic_len])):
                continue
            pairs = _analyze_pairs(tokens[topic_len:])
            # RM-A: a single stated number ("analyze 42",
            # "analyze jan 100") earns plain instant guidance
            # instead of a model/no-model dead end — except a
            # document reference ("analyze chapter 5"), which is
            # a reading ask and still falls through.
            if pairs and len(pairs) == 1 and (
                    pairs[0][0] in _doc_ref or _doc_ref.intersection(
                        tokens[:topic_len])):
                pairs = None
            if pairs and 1 <= len(pairs) <= 50:
                # All-labelled or all-unlabelled is the stated
                # shape; a mixed read ("temperature 30 32" as
                # temperature=30, then 32) means the first word
                # was the topic, so prefer the topic reading.
                mixed = (any(label for label, _v in pairs)
                         and any(label is None
                                 for label, _v in pairs))
                _candidates.append((mixed, topic_len, pairs))
        if _candidates:
            _candidates.sort(key=lambda c: (c[0], c[1]))
            _mixed, topic_len, pairs = _candidates[0]
            topic_words = [w for w in tokens[:topic_len]
                           if w not in _filler]
            if not topic_words and analyze_nums.group(1) \
                    and analyze_nums.group(1) not in _filler:
                topic_words = [analyze_nums.group(1)]
            return {"command": "analyze_numbers",
                    "topic": " ".join(topic_words) or None,
                    "pairs": pairs, "out_of": out_of}
    # FIX44-E2E: next customer forms fell through to a tiny/no
    # model although deterministic (owner round-40 retest:
    # analyze/other features not working) — marks fraction /
    # "i got X out of Y", add-GST word order, price-after-
    # discount / mrp-discount, share/divide among, loan-EMI /
    # emi-calculator word order, cgpa value-first, attendance
    # present-first / percentage-first, circumference and
    # rectangle-diagonal bare sides, speed from km-in-hours,
    # multiply-and, how-much-is plus/minus/times, trailing
    # "=", count-words, coin toss, table-for, today-date,
    # age-from/born, todo. Strict whole-message grammar;
    # look-alikes ("marks in my story", "share my feelings",
    # "todo list app essay") still fall through.
    _amt44 = r"([\d,]+(?:\.\d+)?)"
    marks44 = re.fullmatch(
        r"(?:marks " + _amt44 + r"\s*/\s*" + _amt44
        + r"(?: percentage| percent)?|"
        + _amt44 + r"\s*/\s*" + _amt44
        + r" (?:percentage|percent|marks percentage)|"
        r"(?:i )?(?:got|scored) " + _amt44 + r" out of " + _amt44
        + r"(?: marks)?(?: percentage| percent)?)", low)
    if marks44:
        _v = [float(x.replace(",", ""))
              for x in marks44.groups() if x is not None]
        if 0 <= _v[0] <= 10**6 and 0 < _v[1] <= 10**6:
            return {"command": "marks_percent",
                    "got": _v[0], "total": _v[1]}
        return None
    gst44 = re.fullmatch(
        r"add gst " + _num + r"\s*(?:%|percent) to " + _amt44, low)
    if gst44:
        rate44 = float(gst44.group(1))
        amount44 = float(gst44.group(2).replace(",", ""))
        if 0 <= rate44 <= 100 and 0 < amount44 <= 10**9:
            return {"command": "gst_calc", "rate": rate44,
                    "amount": amount44}
        return None
    disc44 = re.fullmatch(
        r"(?:(?:final )?price after " + _num
        + r"\s*(?:%|percent) discount (?:on )?" + _amt44
        + r"|mrp " + _amt44 + r" discount " + _num
        + r"\s*(?:%|percent)(?: off)?"
        + r"|discounted price " + _amt44 + r" " + _num
        + r"\s*(?:%|percent) off)", low)
    if disc44:
        _g = [x for x in disc44.groups() if x is not None]
        if disc44.group(1) is not None:
            pct44, base44 = float(_g[0]), float(
                _g[1].replace(",", ""))
        else:
            base44, pct44 = float(_g[0].replace(",", "")), float(_g[1])
        if 0 < base44 <= 10**9 and 0 <= pct44 <= 100:
            return {"command": "calculate",
                    "expression": f"({base44})-(({pct44}/100)*({base44}))"}
        return None
    share44 = re.fullmatch(
        r"(?:share|divide)(?: bill)? " + _amt44
        + r" (?:among|between) (\d{1,6})(?: people)?", low)
    if share44:
        amount44 = float(share44.group(1).replace(",", ""))
        people44 = int(share44.group(2))
        if 0 <= amount44 <= 10**9 and people44 > 0:
            return {"command": "divided_among",
                    "amount": amount44, "people": people44}
        return None
    emi44 = re.fullmatch(
        r"(?:loan emi|emi calculator) " + _amt44
        + r"(?: rupees)?(?: at| rate)? " + _num
        + r"\s*(?:%|percent)?(?: for| time)? " + _num
        + r"\s*(years?|months?)", low)
    if emi44:
        principal44 = float(emi44.group(1).replace(",", ""))
        rate44, span44 = float(emi44.group(2)), float(emi44.group(3))
        months44 = span44 * 12 if emi44.group(4).startswith("year") \
            else span44
        if 0 < principal44 <= 10**9 and 0 <= rate44 <= 100 \
                and 1 <= months44 <= 600 \
                and months44 == int(months44):
            return {"command": "emi_calc",
                    "principal": principal44, "rate": rate44,
                    "months": int(months44)}
        return None
    cgpa44 = re.fullmatch(
        r"(?:cgpa " + _num + r" (?:to|in) percentage|"
        + _num + r" cgpa (?:to|in) percentage)", low)
    if cgpa44:
        value44 = float(cgpa44.group(1) or cgpa44.group(2))
        if 0 <= value44 <= 10:
            return {"command": "cgpa_calc", "value": value44,
                    "to_percent": True}
        return None
    att44 = re.fullmatch(
        r"(?:attendance (?:percentage|percent) " + _amt44
        + r" out of " + _amt44 + r"|" + _amt44
        + r" present out of " + _amt44
        + r"(?: attendance)?(?: percentage| percent)?|"
        r"attendance " + _amt44 + r" present out of " + _amt44
        + r"(?: percentage| percent)?|"
        + _amt44 + r" out of " + _amt44 + r" attendance)", low)
    if att44:
        _v = [float(x.replace(",", ""))
              for x in att44.groups() if x is not None]
        if 0 <= _v[0] <= 10**6 and 0 < _v[1] <= 10**6:
            return {"command": "attendance_pct",
                    "present": _v[0], "total": _v[1]}
        return None
    circ44 = re.fullmatch(
        r"circumference(?: of (?:a )?circle)? radius " + _amt44, low)
    if circ44:
        radius44 = float(circ44.group(1).replace(",", ""))
        if 0 < radius44 <= 10**6:
            return {"command": "geometry",
                    "kind": "circumference",
                    "a": radius44, "b": None}
        return None
    diag44 = re.fullmatch(
        r"diagonal of rectangle " + _amt44 + r" " + _amt44, low)
    if diag44:
        _v = [float(x.replace(",", "")) for x in diag44.groups()]
        if all(0 < v <= 10**6 for v in _v):
            return {"command": "geometry", "kind": "hypotenuse",
                    "a": _v[0], "b": _v[1]}
        return None
    speed44 = re.fullmatch(
        r"(?:speed " + _amt44 + r"\s*km in " + _amt44
        + r"\s*hours?|" + _amt44 + r"\s*km in " + _amt44
        + r"\s*hours? speed)", low)
    if speed44:
        _v = [float(x.replace(",", ""))
              for x in speed44.groups() if x is not None]
        if all(v > 0 for v in _v):
            return {"command": "sdt_calc", "kind": "speed",
                    "a": _v[0], "b": _v[1]}
        return None
    arith44 = re.fullmatch(
        r"(?:how much is |what is )?" + _amt44
        + r" (plus|minus|times) " + _amt44, low)
    if arith44 and low.startswith(("how much", "what is")):
        _op = {"plus": "+", "minus": "-",
               "times": "*"}[arith44.group(2)]
        return {"command": "calculate",
                "expression": f"({arith44.group(1).replace(',', '')})"
                              f"{_op}({arith44.group(3).replace(',', '')})"}
    mult44 = re.fullmatch(
        r"multiply " + _amt44 + r" (?:and|by) " + _amt44, low)
    if mult44:
        return {"command": "calculate",
                "expression": f"({mult44.group(1).replace(',', '')})"
                              f"*({mult44.group(2).replace(',', '')})"}
    if low in ("coin toss", "toss coin", "toss the coin"):
        return {"command": "coin_flip"}
    if low in ("today date", "todays date"):
        return {"command": "date"}
    table44 = re.fullmatch(
        r"multiplication table for (\d{1,4})", low)
    if table44:
        return {"command": "times_table",
                "value": int(table44.group(1))}
    age44 = re.fullmatch(
        r"(?:age from|my age born on|age born|born on) "
        r"(\d{4}-\d{2}-\d{2})(?: age)?", low)
    if age44:
        return {"command": "age_born", "date": age44.group(1)}
    words44 = re.fullmatch(
        r"count words(?: in)?[:\s]+(.{1,300})", raw,
        flags=re.IGNORECASE)
    if words44:
        return {"command": "word_count",
                "text": words44.group(1).strip()}
    todo44 = re.match(r"todo[:\s]+(.+)$", raw,
                      flags=re.IGNORECASE)
    if todo44 and not re.match(
            r"(?:list|app)\b",
            todo44.group(1).strip(" .").lower()):
        return {"command": "task",
                "title": todo44.group(1).strip()[:200]}
    # FIX45-E2E: next customer forms fell through to a tiny/no
    # model although deterministic — percentage-of / marks-out-
    # of-percentage / my-percentage fraction / how-many-percent,
    # profit/loss bought-sold, bare EMI (no at/for), attendance
    # fraction, age-calculator (frontend candidate existed,
    # backend declined), count-letters bare, bmi-calculator
    # bare numbers, monthly-salary-from-yearly, dice roll,
    # "10 into 3" (Indian school multiplication). Strict whole-
    # message grammar; look-alikes ("percentage in my story",
    # "profit in business essay", "dice roll game story",
    # "attendance 80/100 essay") still fall through.
    _amt45 = r"([\d,]+(?:\.\d+)?)"
    marks45 = re.fullmatch(
        r"(?:(?:percentage|percent) of " + _amt45
        + r" out of " + _amt45
        + r"|" + _amt45 + r" marks out of " + _amt45
        + r"(?: percentage| percent)?"
        r"|my (?:percentage|percent) " + _amt45
        + r"\s*/\s*" + _amt45
        + r"|how many (?:percent|percentage) is " + _amt45
        + r" (?:of|out of) " + _amt45 + r")", low)
    if marks45:
        _v = [float(x.replace(",", ""))
              for x in marks45.groups() if x is not None]
        if 0 <= _v[0] <= 10**6 and 0 < _v[1] <= 10**6:
            return {"command": "marks_percent",
                    "got": _v[0], "total": _v[1]}
        return None
    profit45 = re.fullmatch(
        r"(?:(profit|loss)(?: percent| percentage)? (?:on )?"
        + _amt45 + r" sold for " + _amt45
        + r"|bought (?:it )?for " + _amt45
        + r"(?: and)? sold (?:it )?for " + _amt45
        + r"(?: (profit|loss)(?: percent| percentage)?)?)", low)
    if profit45:
        _g = profit45.groups()
        kind45 = _g[0] or _g[5] or "profit"
        _v = [float(x.replace(",", ""))
              for x in _g if x is not None
              and x not in ("profit", "loss")]
        if 0 < _v[0] <= 10**9 and 0 <= _v[1] <= 10**9:
            return {"command": "profit_calc", "kind": kind45,
                    "cost": _v[0], "selling": _v[1]}
        return None
    emi45 = re.fullmatch(
        r"(?:monthly )?emi " + _amt45
        + r"(?: rupees)? " + _num + r"\s*(?:%|percent) "
        + _num + r"\s*(years?|months?)", low)
    if emi45:
        principal45 = float(emi45.group(1).replace(",", ""))
        rate45, span45 = float(emi45.group(2)), float(emi45.group(3))
        months45 = span45 * 12 if emi45.group(4).startswith("year") \
            else span45
        if 0 < principal45 <= 10**9 and 0 <= rate45 <= 100 \
                and 1 <= months45 <= 600 \
                and months45 == int(months45):
            return {"command": "emi_calc",
                    "principal": principal45, "rate": rate45,
                    "months": int(months45)}
        return None
    att45 = re.fullmatch(
        r"attendance " + _amt45 + r"\s*/\s*" + _amt45
        + r"(?: percentage| percent)?", low)
    if att45:
        _v = [float(x.replace(",", "")) for x in att45.groups()]
        if 0 <= _v[0] <= 10**6 and 0 < _v[1] <= 10**6:
            return {"command": "attendance_pct",
                    "present": _v[0], "total": _v[1]}
        return None
    age45 = re.fullmatch(
        r"(?:age calculator|calculate (?:my )?age)"
        r"(?: born(?: on)?| from| dob)? "
        r"(\d{4}-\d{2}-\d{2})", low)
    if age45:
        return {"command": "age_born", "date": age45.group(1)}
    letters45 = re.fullmatch(
        r"count letters[:\s]+([A-Za-z][A-Za-z'\-]{0,60})",
        raw, flags=re.IGNORECASE)
    if letters45:
        return {"command": "letter_count",
                "text": letters45.group(1).strip()}
    bmi45 = re.fullmatch(
        r"bmi calculator " + _num + r"(?:\s*kg)? " + _num
        + r"\s*(cm|m|metres?|meters?)?", low)
    if bmi45:
        weight45 = float(bmi45.group(1))
        height45 = float(bmi45.group(2))
        # Bare second number: >3 can only be centimetres.
        height_m45 = height45 / 100 if (
            bmi45.group(3) == "cm"
            or (bmi45.group(3) is None and height45 > 3)) \
            else height45
        if 10 <= weight45 <= 500 and 0.5 <= height_m45 <= 2.5:
            return {"command": "bmi", "weight_kg": weight45,
                    "height_m": height_m45}
        return None
    salary45 = re.fullmatch(
        r"(?:monthly salary from " + _amt45
        + r" (?:yearly|annual|per year)"
        r"|yearly salary from " + _amt45
        + r" (?:monthly|per month))", low)
    if salary45:
        _v = [float(x.replace(",", ""))
              for x in salary45.groups() if x is not None]
        if 0 < _v[0] <= 10**9:
            return {"command": "salary_calc", "amount": _v[0],
                    "to_monthly": salary45.group(1) is not None}
        return None
    if low in ("dice roll", "die roll", "roll the dice",
               "roll the die"):
        return {"command": "dice_roll"}
    into45 = re.fullmatch(
        _amt45 + r" into " + _amt45, low)
    if into45:
        return {"command": "calculate",
                "expression": f"({into45.group(1).replace(',', '')})"
                              f"*({into45.group(2).replace(',', '')})"}
    # FIX47-B: next natural/Hinglish twins fell through while
    # their English twins worked — "analysis karo 10 20 30",
    # "marks ka analysis karo …", "10,20,30 ka analyze karo",
    # "aaj kya date hai" / "parso ki date" / "time batao",
    # GST jodo/lagao/ke-saath, discount ka/off/baad-price,
    # "emi calculate karo", "meri age kitni hai 15 jan 2000",
    # bare BMI, "5km ko miles me", ghante/minute/din counts,
    # "12 ka square" / "5 ka cube/factorial" / "2 ki power 10"
    # / pahada, "total karo …", "600 me se 450 kitne percent",
    # baanto split, "tip calculate karo", salary monthly-yearly
    # kitni, weight-in-pounds, decimal-feet height, random
    # "1 to 100", coin toss / dice roll karo, "hello ko reverse
    # karo". Strict whole-message grammar; look-alikes
    # ("analysis karo my life", "discount story", "time batao
    # story me") still fall through to the model.
    _nums47 = r"(-?[\d,]+(?:\.\d+)?(?:[\s,]+-?[\d,]+(?:\.\d+)?)+)"
    analyze47 = re.fullmatch(
        r"(?:(?:analysis|analyze|analyse|analize) karo[:\s]+"
        + _nums47
        + r"|(?:in )?(?:numbers|data|marks|sales|scores|results|"
          r"expenses)(?: data)? (?:ka )?"
          r"(?:analysis|analyze|analyse|analize) karo[:\s]+"
        + _nums47
        + r"|(-?\d+(?:\.\d+)?(?:,-?\d+(?:\.\d+)?)+)"
          r" (?:ka )?(?:analysis|analyze|analyse|analize)"
          r"(?: karo)?"
        + r"|(?:analize)[:\s]+" + _nums47 + r")", low)
    if analyze47:
        _raw47 = next(g for g in analyze47.groups() if g)
        _vals47 = [float(x.replace(",", ""))
                   for x in re.findall(r"-?[\d,]+(?:\.\d+)?",
                                       _raw47)]
        # A comma list "10,20,30" tokenises above as one grouped
        # number per findall chunk only when groups are 3-digit;
        # re-split plain comma lists so values stay separate.
        if "," in _raw47 and " " not in _raw47.strip():
            _vals47 = [float(x) for x in _raw47.split(",")]
        if 2 <= len(_vals47) <= 50:
            return {"command": "analyze_numbers", "topic": None,
                    "pairs": [(None, v) for v in _vals47],
                    "out_of": None}
        return None
    if low in ("aaj kya date hai", "aaj ki date batao",
               "date batao", "aaj ka din kya hai",
               "aaj kya din hai"):
        return {"command": "date"}
    if low in ("kal kya date hogi", "kal ki date batao",
               "kal kya date hai"):
        return {"command": "relative_date", "days": 1}
    if low in ("parso ki date", "parso kya date hogi",
               "parson ki date"):
        return {"command": "relative_date", "days": 2}
    if low in ("abhi time kya hai", "time batao",
               "abhi kitne baje hain", "samay batao",
               # P51B5-B: ordinary Hinglish/Hindi time asks.
               "time kya hua hai", "time kya hai",
               "अभी समय क्या है", "अभी कितने बजे हैं",
               "समय बताओ", "समय क्या है"):
        return {"command": "time"}
    pct47 = re.fullmatch(
        _num + r"\s*(?:%|percent) of " + _amt45
        + r" kitna(?: hota hai| hai| hoga)?", low)
    if pct47:
        return {"command": "calculate",
                "expression": f"({pct47.group(1)}/100)*"
                              f"({pct47.group(2).replace(',', '')})"}
    gst47 = re.fullmatch(
        r"(?:" + _amt45 + r"(?: rupees)? (?:me|mein|par) " + _num
        + r"\s*(?:%|percent) gst (?:jodo|lagao|add karo)"
        r"|" + _amt45 + r"(?: rupees)? par gst lagao " + _num
        + r"\s*(?:%|percent)?"
        r"|gst ke saath " + _amt45 + r" " + _num
        + r"\s*(?:%|percent)?)", low)
    if gst47:
        _g = [x for x in gst47.groups() if x is not None]
        amount47 = float(_g[0].replace(",", ""))
        rate47 = float(_g[1])
        if 0 <= rate47 <= 100 and 0 < amount47 <= 10**9:
            return {"command": "gst_calc", "rate": rate47,
                    "amount": amount47}
        return None
    disc47 = re.fullmatch(
        r"(?:" + _amt45 + r"(?: rupees)? ka " + _num
        + r"\s*(?:%|percent) discount"
        r"|discount ke baad (?:price|daam) " + _amt45 + r" " + _num
        + r"\s*(?:%|percent)?"
        r"|" + _amt45 + r"(?: rupees)? par " + _num
        + r"\s*(?:%|percent) off)", low)
    if disc47:
        _g = [x for x in disc47.groups() if x is not None]
        amount47 = float(_g[0].replace(",", ""))
        rate47 = float(_g[1])
        if 0 <= rate47 <= 100 and 0 < amount47 <= 10**9:
            return {"command": "calculate",
                    "expression": f"({amount47:g})-"
                                  f"(({rate47:g}/100)*"
                                  f"({amount47:g}))"}
        return None
    emi47 = re.fullmatch(
        r"(?:emi calculate karo|emi batao|loan ki emi) " + _amt45
        + r"(?: rupees)? " + _num + r"\s*(?:%|percent) " + _num
        + r"\s*(years?|months?|saal|mahine?)", low)
    if emi47:
        principal47 = float(emi47.group(1).replace(",", ""))
        rate47, span47 = float(emi47.group(2)), float(emi47.group(3))
        months47 = span47 * 12 if emi47.group(4).startswith(
            ("year", "saal")) else span47
        if 0 < principal47 <= 10**9 and 0 <= rate47 <= 100 \
                and 1 <= months47 <= 600 \
                and months47 == int(months47):
            return {"command": "emi_calc",
                    "principal": principal47, "rate": rate47,
                    "months": int(months47)}
        return None
    age47 = re.fullmatch(
        r"(?:age calculate karo|meri age kitni hai|"
        r"meri umar kitni hai|age batao) "
        r"(?:(\d{4})-(\d{2})-(\d{2})|(\d{1,2}) "
        r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)"
        r"(?:uary|ruary|ch|il|e|y|ust|tember|ober|ember)? "
        r"(\d{4}))", low)
    if age47:
        if age47.group(1):
            _dob47 = (f"{age47.group(1)}-{age47.group(2)}-"
                      f"{age47.group(3)}")
        else:
            _months47 = {m: i + 1 for i, m in enumerate(
                ("jan", "feb", "mar", "apr", "may", "jun", "jul",
                 "aug", "sep", "oct", "nov", "dec"))}
            _dob47 = (f"{age47.group(6)}-"
                      f"{_months47[age47.group(5)]:02d}-"
                      f"{int(age47.group(4)):02d}")
        return {"command": "age_born", "date": _dob47}
    bmi47 = re.fullmatch(
        r"(?:bmi calculate karo|bmi batao|bmi) " + _num
        + r"(?:\s*kg)? " + _num + r"\s*(cm|m|metres?|meters?)?",
        low)
    if bmi47:
        weight47, height47 = float(bmi47.group(1)), float(
            bmi47.group(2))
        height_m47 = height47 / 100 if (
            bmi47.group(3) == "cm"
            or (bmi47.group(3) is None and height47 > 3)) \
            else height47
        if 10 <= weight47 <= 500 and 0.5 <= height_m47 <= 2.5:
            return {"command": "bmi", "weight_kg": weight47,
                    "height_m": height_m47}
        return None
    conv47 = re.fullmatch(
        r"(-?[\d,]+(?:\.\d+)?)\s*([a-z]+) ko ([a-z]+) "
        r"(?:me|mein|main)(?: badlo| convert karo)?", low)
    # P51B107-B: "45 percent ko fraction me badlo" was sent
    # to the unit converter, which refused "percent" —
    # percent/fraction/decimal are study forms (b107 twins
    # below), not units; fall through to them.
    if conv47 and conv47.group(2) not in (
            "percent", "fraction", "decimal") \
            and conv47.group(3) not in (
                "percent", "fraction", "decimal"):
        return {"command": "convert", "explicit": True,
                "text": f"{conv47.group(1).replace(',', '')} "
                        f"{conv47.group(2)} to {conv47.group(3)}"}
    span47 = re.fullmatch(
        _num + r" (ghante|ghanta|hours?|din|days?) me(?:in)? "
        r"kitne (minute|minutes|ghante|hours?)", low)
    if span47:
        _factor47 = {("ghante", "minute"): 60,
                     ("ghanta", "minute"): 60,
                     ("hour", "minute"): 60,
                     ("hours", "minute"): 60,
                     ("din", "ghante"): 24, ("din", "hours"): 24,
                     ("day", "hours"): 24, ("days", "hours"): 24,
                     ("din", "minute"): 1440,
                     ("days", "minutes"): 1440}
        _key47 = (span47.group(2), span47.group(3))
        if _key47 in _factor47:
            return {"command": "calculate",
                    "expression": f"({span47.group(1)})*"
                                  f"({_factor47[_key47]})"}
        return None
    ka47 = re.fullmatch(
        _amt45 + r" ka (square|cube|factorial)", low)
    if ka47:
        _v47 = ka47.group(1).replace(",", "")
        if ka47.group(2) == "square":
            return {"command": "calculate",
                    "expression": f"({_v47})*({_v47})"}
        if ka47.group(2) == "cube":
            return {"command": "calculate",
                    "expression": f"({_v47})*({_v47})*({_v47})"}
        if "." not in _v47 and 0 <= int(float(_v47)) <= 20:
            _n47 = int(float(_v47))
            return {"command": "calculate", "expression":
                    "*".join(f"({i})" for i in range(1, _n47 + 1))
                    or "(1)"}
        return None
    root47 = re.fullmatch(
        r"(?:square root of " + _amt45
        + r"|" + _amt45 + r" ka square root)"
        r"(?: kitna(?: hai| hota hai)?)?", low)
    if root47:
        _v47 = (root47.group(1) or root47.group(2)).replace(
            ",", "")
        return {"command": "square_root", "value": _v47}
    pow47 = re.fullmatch(
        _amt45 + r" ki power (-?\d{1,3})", low)
    if pow47:
        return {"command": "calculate",
                "expression": f"({pow47.group(1).replace(',', '')})"
                              f"**({pow47.group(2)})"}
    table47 = re.fullmatch(r"(\d{1,3}) ka pahada", low)
    if table47:
        return {"command": "times_table",
                "value": int(table47.group(1))}
    total47 = re.fullmatch(r"total karo[:\s]+" + _nums47, low)
    if total47:
        _vals47 = [x.replace(",", "") for x in re.findall(
            r"-?[\d,]+(?:\.\d+)?", total47.group(1))]
        if 2 <= len(_vals47) <= 50:
            return {"command": "calculate",
                    "expression": "+".join(
                        f"({v})" for v in _vals47)}
        return None
    marks47 = re.fullmatch(
        _amt45 + r" me(?:in)? se " + _amt45
        + r" kitne (?:percent|percentage)(?: hai)?", low)
    if marks47:
        total47v = float(marks47.group(1).replace(",", ""))
        got47 = float(marks47.group(2).replace(",", ""))
        if 0 <= got47 <= 10**6 and 0 < total47v <= 10**6:
            return {"command": "marks_percent",
                    "got": got47, "total": total47v}
        return None
    # P51B96-B: word people / barabar / baant-do / har-ek
    # tail / N-ways / bill-hai twins fell through — "500
    # chaar logo me baant do", "baarah sau ko teen logo me
    # baanto", "500 ko 4 logo me barabar baanto", "1200 bill
    # split 3 ways", "bill 1200 hai 3 log hain har ek ko
    # kitna dena hoga" — while the digit ko-baanto form
    # answered. Amount and people both stated.
    split47 = re.fullmatch(
        r"(?:(.+?)(?:\s+(?:rupees?|rupaye|rupaya))?"
        r"(?:\s+ko)?\s+([a-z]+|\d{1,6})\s+"
        r"(?:logo|logon|log|people|persons?)\s+me(?:in)?\s+"
        r"(?:barabar\s+)?(?:baanto|baant\s+do)"
        r"(?:\s+har\s+ek\s+ko\s+kitna"
        r"(?:\s+(?:dena\s+hoga|milega))?)?"
        r"|bill\s+baanto\s+" + _amt45 + r"\s+(\d{1,3})"
        r"|(?:split|divide)\s+(.+?)\s+(\d{1,3})\s+ways"
        r"|(.+?)\s+(?:bill\s+)?split\s+(\d{1,3})\s+ways"
        r"|bill\s+(.+?)\s+hai\s+([a-z]+|\d{1,6})\s+log\s+hain\s+"
        r"har\s+ek\s+ko\s+kitna(?:\s+dena\s+hoga)?)", low)
    if split47:
        _g = [x for x in split47.groups() if x is not None]

        def _split_operand(part):
            value = _number_value(re.sub(
                r"\s+(?:rupees?|rupaye|rupaya|rupaiya)$", "",
                part.strip()))
            if value is None:
                hindi = _hindi_number_phrase(re.sub(
                    r"\s+(?:rupees?|rupaye|rupaya|rupaiya)$",
                    "", part.strip()).split())
                value = _fmt_num(hindi) if hindi is not None \
                    else None
            return value

        _amt96 = _split_operand(_g[0])
        _ppl96 = _split_operand(_g[1])
        if _amt96 is not None and _ppl96 is not None:
            amount47 = float(_amt96)
            people47 = float(_ppl96)
            if 0 < amount47 <= 10**9 and people47 > 0 \
                    and people47 == int(people47) \
                    and people47 <= 100000:
                return {"command": "divided_among",
                        "amount": amount47,
                        "people": int(people47)}
        # P51B106-B: matched-but-unreadable amount ("bijli
        # bill 1200 teen logo me barabar baanto") returned
        # None for the whole parse, swallowing the ask
        # before the twins could answer it. Fall through.
    tip47 = re.fullmatch(
        r"tip calculate karo " + _amt45 + r" " + _num
        + r"\s*(?:%|percent)?", low)
    if tip47:
        amount47 = float(tip47.group(1).replace(",", ""))
        rate47 = float(tip47.group(2))
        if 0 <= rate47 <= 100 and 0 < amount47 <= 10**9:
            return {"command": "calculate",
                    "expression": f"({rate47:g}/100)*"
                                  f"({amount47:g})"}
        return None
    salary47 = re.fullmatch(
        r"(?:salary " + _amt45 + r" monthly yearly kitni"
        r"|" + _amt45 + r" mahina saal ka kitna"
        r"|" + _amt45 + r" monthly salary yearly kitni)", low)
    if salary47:
        _v47 = float(next(g for g in salary47.groups() if g)
                     .replace(",", ""))
        if 0 < _v47 <= 10**9:
            return {"command": "salary_calc", "amount": _v47,
                    "to_monthly": False}
        return None
    weight47m = re.fullmatch(
        r"(?:weight )?" + _num + r"\s*kg (?:(?:in|to) "
        r"(pounds?|lbs?)|(pounds?|lbs?) me(?:in)?)", low)
    if weight47m:
        return {"command": "convert", "explicit": False,
                "text": f"{weight47m.group(1)} kg to "
                        f"{weight47m.group(2) or weight47m.group(3)}"}
    days47 = re.fullmatch(
        r"kitne din bache hain (\d{1,2}) "
        r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)"
        r"(?:uary|ruary|ch|il|e|y|ust|tember|ober|ember)?"
        r"(?: (\d{4}))? tak", low)
    if days47:
        from datetime import date as _date47  # noqa: PLC0415

        _months47 = {m: i + 1 for i, m in enumerate(
            ("jan", "feb", "mar", "apr", "may", "jun", "jul",
             "aug", "sep", "oct", "nov", "dec"))}
        _today47 = _date47.today()
        _year47 = int(days47.group(3)) if days47.group(3) \
            else _today47.year
        try:
            _end47 = _date47(_year47,
                             _months47[days47.group(2)],
                             int(days47.group(1)))
        except ValueError:
            return None
        if not days47.group(3) and _end47 < _today47:
            _end47 = _date47(_year47 + 1,
                             _months47[days47.group(2)],
                             int(days47.group(1)))
        return {"command": "days_until",
                "end": _end47.isoformat()}
    height47m = re.fullmatch(
        r"(?:height )?([\d.]+) (?:feet|ft) (?:in|to) "
        r"(cm|centimetres?|centimeters?|m|metres?|meters?)", low)
    if height47m:
        # P51B115-A: plain converter answer ("5.6 foot =
        # 170.7 cm"), not the raw "(5.6)*30.48" expression.
        if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?",
                        height47m.group(1)):
            return {"command": "convert", "explicit": False,
                    "text": f"{height47m.group(1)} feet to "
                            f"{height47m.group(2)}"}
        _cm47 = f"({height47m.group(1)})*30.48"
        if height47m.group(2).startswith("m"):
            _cm47 = f"({_cm47})/100"
        return {"command": "calculate", "expression": _cm47}
    random47 = re.fullmatch(
        r"random number (-?\d{1,9}) to (-?\d{1,9})", low)
    if random47:
        lo47, hi47 = int(random47.group(1)), int(random47.group(2))
        if lo47 < hi47:
            return {"command": "random_number",
                    "lo": lo47, "hi": hi47}
        return None
    if low in ("coin toss karo", "coin uchhalo", "sikka uchhalo"):
        return {"command": "coin_flip"}
    if low in ("dice roll karo", "dice ghumao", "pasa phenko"):
        return {"command": "dice_roll"}
    reverse47 = re.fullmatch(
        r"(.{1,300}?) ko reverse karo", raw,
        flags=re.IGNORECASE)
    if reverse47 and not re.search(
            r"\b(?:story|essay|life|code|program)\b",
            reverse47.group(1), flags=re.IGNORECASE):
        return {"command": "reverse_text",
                "text": reverse47.group(1).strip()}
    # FIX48-B: next natural/Hinglish twins fell through while
    # their calculate-karo / English twins worked — nikalo
    # forms (average/median/gst/discount/emi/byaj/umr/bmi/
    # sqrt/factorial/tip), chhoot discount, varg/ghan/ghaat,
    # pahada sunao / ki table, jod/guna/bhag, ko ulta karo,
    # random "do 1 se 100", doston-me baanto, bill split karo,
    # kal konsa din / waqt batao / aaj ki tareekh / beeta kal,
    # days-until stated the other way round, and analyze
    # ko/ye/ka-analysis/bare-analysis forms. Strict whole-
    # message grammar; look-alikes ("chhoot par kahani",
    # "analysis my life") still fall through to the model.
    analyze48 = re.fullmatch(
        r"(?:(?:in|ye|yeh) (?:numbers|data|marks|sales|scores|"
        r"results|expenses)(?: ko)? (?:analysis|analyze|analyse|"
        r"analize) karo[:\s]+" + _nums47
        + r"|(?:numbers|data|marks|sales|scores|results|"
          r"expenses) ka (?:analysis|analyze|analyse|analize)"
          r"[:\s]+" + _nums47
        + r"|(?:analysis|analyze|analyse|analize)[:\s]+"
        + _nums47
        # FIX49-B: "marks analyze kar do …", "numbers
        # analyze kar …", "analysis kar do …" fell through
        # while the karo forms worked.
        + r"|(?:numbers|data|marks|sales|scores|results|"
          r"expenses) (?:analysis|analyze|analyse|analize)"
          r" (?:karo|kar do|kar)[:\s]+" + _nums47
        + r"|(?:analysis|analyze|analyse|analize)"
          r" (?:karo|kar do|kar)[:\s]+" + _nums47 + r")", low)
    if analyze48:
        _raw48 = next(g for g in analyze48.groups() if g)
        _vals48 = [float(x.replace(",", ""))
                   for x in re.findall(r"-?[\d,]+(?:\.\d+)?",
                                       _raw48)]
        if "," in _raw48 and " " not in _raw48.strip():
            _vals48 = [float(x) for x in _raw48.split(",")]
        if 2 <= len(_vals48) <= 50:
            return {"command": "analyze_numbers", "topic": None,
                    "pairs": [(None, v) for v in _vals48],
                    "out_of": None}
        return None
    if low in ("kal konsa din hoga", "kal kya din hoga",
               "kal konsa din hai"):
        return {"command": "relative_date", "days": 1}
    if low in ("waqt batao", "waqt kya hai", "samay kya hai"):
        return {"command": "time"}
    if low in ("date kya hai aaj ki", "aaj ki tareekh",
               "aaj ki tarikh", "tareekh kya hai",
               "aaj tareekh kya hai"):
        return {"command": "date"}
    if low in ("beeta kal kya date thi", "beeta kal ki date",
               "yesterday date kya thi", "kal kya date thi"):
        return {"command": "relative_date", "days": -1}
    stats48 = re.fullmatch(
        r"(?:(average|mean|median|sum|total) nikalo[:\s]+"
        + _nums47
        + r"|" + _nums47
        + r" ka (average|mean|median|sum|total) nikalo)", low)
    if stats48:
        _kind48 = stats48.group(1) or stats48.group(4)
        _raw48 = stats48.group(2) or stats48.group(3)
        _vals48 = [x.replace(",", "") for x in re.findall(
            r"-?[\d,]+(?:\.\d+)?", _raw48)]
        if not 2 <= len(_vals48) <= 50:
            return None
        if _kind48 == "median":
            return {"command": "stats_list", "kind": "median",
                    "values": [float(v) for v in _vals48]}
        _expr48 = "+".join(f"({v})" for v in _vals48)
        if _kind48 in ("average", "mean"):
            _expr48 = f"({_expr48})/{len(_vals48)}"
        return {"command": "calculate", "expression": _expr48}
    gst48 = re.fullmatch(
        r"(?:(?:gst nikalo|calculate gst|gst calculate karo) "
        + _amt45 + r"(?: rupees)? " + _num
        + r"\s*(?:%|percent)?"
        r"|" + _amt45 + r"(?: rupees)? par " + _num
        + r"\s*(?:%|percent) gst kitna(?: hoga| hai)?)", low)
    if gst48:
        _g = [x for x in gst48.groups() if x is not None]
        amount48 = float(_g[0].replace(",", ""))
        rate48 = float(_g[1])
        if 0 <= rate48 <= 100 and 0 < amount48 <= 10**9:
            return {"command": "gst_calc", "rate": rate48,
                    "amount": amount48}
        return None
    disc48 = re.fullmatch(
        r"(?:(?:discount|chhoot) nikalo " + _amt45 + r" " + _num
        + r"\s*(?:%|percent)?"
        r"|" + _amt45 + r"(?: rupees)? par " + _num
        + r"\s*(?:%|percent) (?:chhoot|discount)"
        r"|chhoot ke baad (?:price|daam)? ?" + _amt45 + r" "
        + _num + r"\s*(?:%|percent)?)", low)
    if disc48:
        _g = [x for x in disc48.groups() if x is not None]
        amount48 = float(_g[0].replace(",", ""))
        rate48 = float(_g[1])
        if 0 <= rate48 <= 100 and 0 < amount48 <= 10**9:
            return {"command": "calculate",
                    "expression": f"({amount48:g})-"
                                  f"(({rate48:g}/100)*"
                                  f"({amount48:g}))"}
        return None
    emi48 = re.fullmatch(
        r"(?:emi nikalo|emi for) " + _amt45
        + r"(?: rupees)? " + _num + r"\s*(?:%|percent) " + _num
        + r"\s*(years?|months?|saal|mahine?)?", low)
    if emi48:
        principal48 = float(emi48.group(1).replace(",", ""))
        rate48, span48 = float(emi48.group(2)), float(
            emi48.group(3))
        months48 = span48 * 12 if (emi48.group(4) or "").startswith(
            ("year", "saal")) else span48
        if 0 < principal48 <= 10**9 and 0 <= rate48 <= 100 \
                and 1 <= months48 <= 600 \
                and months48 == int(months48):
            return {"command": "emi_calc",
                    "principal": principal48, "rate": rate48,
                    "months": int(months48)}
        return None
    byaj48 = re.fullmatch(
        r"(?:((?:simple|compound) )?interest nikalo|byaj nikalo|"
        r"((?:simple|compound) )interest) " + _amt45
        + r"(?: rupees)? " + _num + r"\s*(?:%|percent)? " + _num
        + r"\s*(years?|saal)?", low)
    if byaj48:
        principal48 = float(byaj48.group(3).replace(",", ""))
        rate48 = float(byaj48.group(4))
        years48 = float(byaj48.group(5))
        if 0 < principal48 <= 10**9 and 0 <= rate48 <= 100 \
                and 0 < years48 <= 100:
            return {"command": "interest_calc",
                    "kind": ((byaj48.group(1) or byaj48.group(2)
                              or "simple").strip()),
                    "principal": principal48, "rate": rate48,
                    "years": years48}
        return None
    age48 = re.fullmatch(
        r"(?:umr nikalo|umar nikalo|age nikalo|umr batao) "
        r"(?:(\d{4})-(\d{2})-(\d{2})|(\d{1,2})[/-](\d{1,2})"
        r"[/-](\d{4})|(\d{1,2}) "
        r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)"
        r"(?:uary|ruary|ch|il|e|y|ust|tember|ober|ember)? "
        r"(\d{4}))", low)
    if age48:
        _g = age48.groups()
        if _g[0]:
            _dob48 = f"{_g[0]}-{_g[1]}-{_g[2]}"
        elif _g[3]:
            _dob48 = (f"{_g[5]}-{int(_g[4]):02d}-"
                      f"{int(_g[3]):02d}")
        else:
            _months48 = {m: i + 1 for i, m in enumerate(
                ("jan", "feb", "mar", "apr", "may", "jun", "jul",
                 "aug", "sep", "oct", "nov", "dec"))}
            _dob48 = (f"{_g[8]}-{_months48[_g[7]]:02d}-"
                      f"{int(_g[6]):02d}")
        return {"command": "age_born", "date": _dob48}
    bmi48 = re.fullmatch(
        r"(?:bmi nikalo|mera bmi|my bmi) " + _num
        + r"\s*kg " + _num + r"\s*(cm|m|metres?|meters?)?"
        r"|bmi nikalo " + _num + r"(?:\s*kg)? " + _num
        + r"\s*(cm|m|metres?|meters?)?", low)
    if bmi48:
        _g = [x for x in bmi48.groups() if x is not None]
        weight48, height48 = float(_g[0]), float(_g[1])
        height_m48 = height48 / 100 if (
            (len(_g) > 2 and _g[2] == "cm")
            or (len(_g) == 2 and height48 > 3)) else height48
        if 10 <= weight48 <= 500 and 0.5 <= height_m48 <= 2.5:
            return {"command": "bmi", "weight_kg": weight48,
                    "height_m": height_m48}
        return None
    root48 = re.fullmatch(
        r"(?:sqrt nikalo|square root nikalo) " + _amt45
        + r"|" + _amt45 + r" ka vargmool", low)
    if root48:
        return {"command": "square_root",
                "value": (root48.group(1) or root48.group(2))
                .replace(",", "")}
    fact48 = re.fullmatch(
        r"(\d{1,2}) factorial nikalo|factorial nikalo (\d{1,2})",
        low)
    if fact48:
        _n48 = int(fact48.group(1) or fact48.group(2))
        if _n48 <= 20:
            return {"command": "calculate", "expression":
                    "*".join(f"({i})" for i in range(1, _n48 + 1))
                    or "(1)"}
        return None
    ka48 = re.fullmatch(_amt45 + r" ka (varg|ghan)", low)
    if ka48:
        _v48 = ka48.group(1).replace(",", "")
        _expr48 = f"({_v48})*({_v48})"
        if ka48.group(2) == "ghan":
            _expr48 += f"*({_v48})"
        return {"command": "calculate", "expression": _expr48}
    # P51B9-B: Hindi-script twins fell through while Hinglish
    # worked — "२५ का वर्ग" (digits fold, words did not),
    # "1000 रुपये पर 18% GST कितना होगा", "2 घंटे में कितने
    # मिनट होते हैं", "1 km me kitne meter hote hain".
    ka48h = re.fullmatch(_amt45 + r" का (वर्ग|घन)", low)
    if ka48h:
        _v48h = ka48h.group(1).replace(",", "")
        _expr48h = f"({_v48h})*({_v48h})"
        if ka48h.group(2) == "घन":
            _expr48h += f"*({_v48h})"
        return {"command": "calculate", "expression": _expr48h}
    gst48h = re.fullmatch(
        _amt45 + r"(?: रुपये| रुपए)? पर " + _num
        + r"\s*(?:%|प्रतिशत) gst(?: कितना(?: होगा| है)?)?", low)
    if gst48h:
        _amt48h = gst48h.group(1).replace(",", "")
        return {"command": "calculate",
                "expression": f"({gst48h.group(2)}/100)*({_amt48h})"}
    span48h = re.fullmatch(
        _num + r" (घंटे|घंटा|दिन|हफ़्ते|हफ्ते|साल|मिनट) में कितने "
        r"(मिनट|घंटे|सेकंड|दिन|महीने)"
        r"(?: होते हैं| होते है| हैं| है)?", low)
    if span48h:
        # P51B10-B: exact spans only — a year is 12 months and
        # a week 7 days; days-in-a-month vary, so those still
        # route onward rather than answering a sometimes-wrong
        # number. Days-in-a-year is the standard 365 convert
        # since P51B96-B (bfix-dates Devanagari twin).
        _factor48h = {("घंटे", "मिनट"): 60, ("घंटा", "मिनट"): 60,
                      ("दिन", "घंटे"): 24, ("दिन", "मिनट"): 1440,
                      ("घंटे", "सेकंड"): 3600, ("घंटा", "सेकंड"): 3600,
                      ("मिनट", "सेकंड"): 60, ("हफ़्ते", "दिन"): 7,
                      ("हफ्ते", "दिन"): 7, ("साल", "महीने"): 12,
                      ("साल", "दिन"): 365}
        _key48h = (span48h.group(2), span48h.group(3))
        if _key48h in _factor48h:
            return {"command": "calculate",
                    "expression": f"({span48h.group(1)})*"
                                  f"({_factor48h[_key48h]})"}
        return None
    saal48h = re.fullmatch(
        _num + r" saal (?:me|mein) kitne mahine"
        r"(?: hote hain| hai)?", low)
    if saal48h:
        return {"command": "calculate",
                "expression": f"({saal48h.group(1)})*(12)"}
    # P51B16-B: "ek saal me kitne mahine hote hain" fell
    # through while "1 saal me kitne mahine" answered — the
    # word amount was not accepted here. Days in a month
    # still route onward (month lengths vary; never a
    # sometimes-wrong number); days in a year convert at
    # the standard 365 since P51B96-B.
    saal_word48h = re.fullmatch(
        r"(ek|do|teen|chaar|paanch|एक|दो|तीन|चार|पाँच) saal "
        r"(?:me|mein) kitne mahine(?: hote hain| hai)?", low)
    if saal_word48h:
        _years48h = {"ek": 1, "do": 2, "teen": 3, "chaar": 4,
                     "paanch": 5, "एक": 1, "दो": 2, "तीन": 3,
                     "चार": 4, "पाँच": 5}
        return {"command": "calculate",
                "expression": f"({_years48h[saal_word48h.group(1)]})"
                              f"*(12)"}
    # P51B17-B: "1 kilometre me kitne metre", "500 gram me
    # kitne kilo" and "1 litre me kitne millilitre" fell
    # through while the kilometer/meter/ml spellings and
    # the kilo->gram direction answered.
    unit48h = re.fullmatch(
        _num + r"\s*(km|kilometer|kilometers|kilometre|kilometres|"
        r"किलोमीटर|meter|metre|metres|gram|grams|"
        # P51B10-B: "2 kilo me kitne gram", "5 feet me kitne
        # inch", "2 ghante me kitne second", "1 hafte me kitne
        # din" fell through while the km/litre forms worked.
        r"meters|मीटर|kg|kilo|किलो|litre|litres|liter|liters|लीटर|cm|centimeter|centimeters|सेंटीमीटर|feet|foot|"
        r"फुट|फ़ुट|ghante|ghanta|minute|minutes|hafte|hafta|din) "
        # P51B14-B: "2.5 kilo kitne gram" (no "me") fell
        # through while "2 kilo me kitne gram" answered.
        r"(?:(?:me|mein|में) )?(?:kitne|kitna|कितने) "
        r"(meter|meters|metre|metres|मीटर|cm|centimeter|सेंटीमीटर|"
        r"gram|grams|ग्राम|ml|millilitre|millilitres|मिलीलीटर|"
        r"inch|inches|इंच|second|seconds|din|ghante|minute|"
        r"minutes|kilo|kg|kilogram|kilograms)"
        r"(?: hote hain| hota hai| होते हैं| हैं| hai)?", low)
    if unit48h:
        _units48h = {"किलोमीटर": "km", "मीटर": "meter",
                     "kilometre": "km", "kilometres": "km",
                     "metre": "meter", "metres": "meter",
                     "millilitre": "ml", "millilitres": "ml",
                     "किलो": "kg", "kilo": "kg", "लीटर": "litre",
                     "सेंटीमीटर": "cm", "ग्राम": "gram",
                     "मिलीलीटर": "ml", "फुट": "foot",
                     "फ़ुट": "foot", "इंच": "inch",
                     "ghante": "hour", "ghanta": "hour",
                     "hafte": "week", "hafta": "week",
                     "din": "day"}
        return {"command": "convert", "explicit": True,
                "text": f"{unit48h.group(1)} "
                        f"{_units48h.get(unit48h.group(2), unit48h.group(2))} to "
                        f"{_units48h.get(unit48h.group(3), unit48h.group(3))}"}
    # P51B12-B: fraction/word unit amounts ("aadha kilo me
    # kitne gram", "dedh liter me kitne ml", "do ghante me
    # kitne minute", "aadha ghanta kitne minute") fell
    # through while digit forms answered instantly.
    unit_word48h = re.fullmatch(
        r"(aadha|dedh|dhai|pauna|आधा|डेढ़|ढाई|पौना|sava|सवा|paune|पौने|"
        # P51B14-B: "sade teen ghante kitne minute" — the
        # typed spelling of साढ़े was missing here too.
        r"sadhe|sade|saadhe|साढ़े|ek|do|teen|chaar|paanch|"
        r"एक|दो|तीन|चार|पाँच)"
        r"(?: (do|teen|chaar|दो|तीन|चार))?"
        # P51B17-B: "ek minute me kitne second", "do litre
        # me kitne millilitre", "teen kilometre me kitne
        # metre" fell through while the digit twins answered.
        r" (kilo|kg|किलो|liter|litre|लीटर|ghante|ghanta|घंटे|घंटा|"
        r"hafte|hafta|हफ़्ते|हफ्ते|din|दिन|minute|minutes|"
        r"kilometre|kilometres|kilometer|kilometers|km)"
        r"(?: (?:me|mein|में))? (?:kitne|कितने) "
        r"(gram|ग्राम|ml|millilitre|millilitres|मिलीलीटर|minute|"
        r"मिनट|second|seconds|सेकंड|ghante|घंटे|din|दिन|"
        r"metre|metres|meter|meters)"
        r"(?: hote hain| होते हैं| हैं| hai)?", low)
    if unit_word48h:
        _head48h = {"aadha": 0.5, "आधा": 0.5, "dedh": 1.5,
                    "डेढ़": 1.5, "dhai": 2.5, "ढाई": 2.5,
                    "pauna": 0.75, "पौना": 0.75,
                    "ek": 1, "एक": 1, "do": 2, "दो": 2,
                    "teen": 3, "तीन": 3, "chaar": 4, "चार": 4,
                    "paanch": 5, "पाँच": 5}
        _off48h = {"sava": 0.25, "सवा": 0.25, "paune": -0.25,
                   "पौने": -0.25, "sadhe": 0.5, "sade": 0.5,
                   "saadhe": 0.5, "साढ़े": 0.5}
        _small48h = {"do": 2, "दो": 2, "teen": 3, "तीन": 3,
                     "chaar": 4, "चार": 4}
        _h48h, _m48h = unit_word48h.group(1), unit_word48h.group(2)
        if _h48h in _off48h:
            _v48h = ((_small48h[_m48h] if _m48h else 1)
                     + _off48h[_h48h])
        elif _m48h:
            return None
        else:
            _v48h = _head48h[_h48h]
        _from48h = {"kilo": "kg", "किलो": "kg", "liter": "litre",
                    "लीटर": "litre", "ghante": "hour",
                    "ghanta": "hour", "घंटे": "hour",
                    "घंटा": "hour", "hafte": "week",
                    "hafta": "week", "हफ़्ते": "week",
                    "हफ्ते": "week", "din": "day", "दिन": "day"}
        # P51B16-B: the roman targets were unmapped, so "ek
        # hafte me kitne din hote hain" reached the converter
        # as "1 week to din" and was refused with a bogus
        # unknown-unit "din" message (likewise "ek din me
        # kitne ghante"), while the digit forms answered.
        _to48h = {"ग्राम": "gram", "मिलीलीटर": "ml",
                  "मिनट": "minute", "सेकंड": "second",
                  "घंटे": "hour", "दिन": "day",
                  "din": "day", "ghante": "hour",
                  "ghanta": "hour", "millilitre": "ml",
                  "millilitres": "ml", "metre": "meter",
                  "metres": "meter"}
        return {"command": "convert", "explicit": True,
                "text": f"{_v48h:g} "
                        f"{_from48h.get(unit_word48h.group(3), unit_word48h.group(3))} to "
                        f"{_to48h.get(unit_word48h.group(4), unit_word48h.group(4))}"}
    pow48 = re.fullmatch(
        _amt45 + r" ki (?:ghaat|power) (-?\d{1,3})", low)
    if pow48:
        return {"command": "calculate",
                "expression": f"({pow48.group(1).replace(',', '')})"
                              f"**({pow48.group(2)})"}
    table48 = re.fullmatch(
        r"(\d{1,3}) ka pahada (?:sunao|batao|likho)"
        r"|(\d{1,3}) ki table(?: sunao| batao)?", low)
    if table48:
        return {"command": "times_table",
                "value": int(table48.group(1) or table48.group(2))}
    arith48 = re.fullmatch(
        r"(?:jod karo[:\s]+" + _nums47
        + r"|guna karo " + _amt45 + r" " + _amt45
        + r"|bhag karo " + _amt45 + r" " + _amt45 + r")", low)
    if arith48:
        if arith48.group(1):
            _vals48 = [x.replace(",", "") for x in re.findall(
                r"-?[\d,]+(?:\.\d+)?", arith48.group(1))]
            if 2 <= len(_vals48) <= 50:
                return {"command": "calculate",
                        "expression": "+".join(
                            f"({v})" for v in _vals48)}
            return None
        if arith48.group(2):
            return {"command": "calculate",
                    "expression":
                        f"({arith48.group(2).replace(',', '')})*"
                        f"({arith48.group(3).replace(',', '')})"}
        if float(arith48.group(5).replace(",", "")) == 0:
            return None
        return {"command": "calculate",
                "expression":
                    f"({arith48.group(4).replace(',', '')})/"
                    f"({arith48.group(5).replace(',', '')})"}
    tip48 = re.fullmatch(
        r"tip nikalo " + _amt45 + r" " + _num
        + r"\s*(?:%|percent)?", low)
    if tip48:
        amount48 = float(tip48.group(1).replace(",", ""))
        rate48 = float(tip48.group(2))
        if 0 <= rate48 <= 100 and 0 < amount48 <= 10**9:
            return {"command": "calculate",
                    "expression": f"({rate48:g}/100)*"
                                  f"({amount48:g})"}
        return None
    pct48 = re.fullmatch(
        _amt45 + r" me(?:in)? " + _num
        + r"\s*(?:%|percent) kitna(?: hota hai| hai| hoga)?",
        low)
    if pct48:
        return {"command": "calculate",
                "expression": f"({pct48.group(2)}/100)*"
                              f"({pct48.group(1).replace(',', '')})"}
    split48 = re.fullmatch(
        r"(?:" + _amt45 + r"(?: rupees| rupaye| rupaya| rupaiya)? (\d{1,3}) "
        r"(?:doston|dost|logo|logon|people|persons?) me(?:in)? "
        r"baanto|bill split karo " + _amt45 + r" (\d{1,3})"
        r"(?: log| people| persons?)?)", low)
    if split48:
        _g = [x for x in split48.groups() if x is not None]
        amount48 = float(_g[0].replace(",", ""))
        people48 = int(_g[1])
        if 0 < amount48 <= 10**9 and people48 > 0:
            return {"command": "divided_among",
                    "amount": amount48, "people": people48}
        return None
    random48 = re.fullmatch(
        r"random number do (-?\d{1,9}) se (-?\d{1,9})", low)
    if random48:
        lo48, hi48 = int(random48.group(1)), int(random48.group(2))
        if lo48 < hi48:
            return {"command": "random_number",
                    "lo": lo48, "hi": hi48}
        return None
    reverse48 = re.fullmatch(
        r"(.{1,300}?) ko ulta karo", raw, flags=re.IGNORECASE)
    if reverse48 and not re.search(
            r"\b(?:story|essay|life|code|program|kahani)\b",
            reverse48.group(1), flags=re.IGNORECASE):
        return {"command": "reverse_text",
                "text": reverse48.group(1).strip()}
    days48 = re.fullmatch(
        r"(?:(\d{1,2}) "
        r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)"
        r"(?:uary|ruary|ch|il|e|y|ust|tember|ober|ember)?"
        r"(?: (\d{4}))? (?:me(?:in)? kitne din bache|"
        r"tak kitne din(?: bache hain| bache)?)"
        r"|christmas tak kitne din(?: bache hain| bache)?"
        r"|days until (\d{1,2}) "
        r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)"
        r"(?:uary|ruary|ch|il|e|y|ust|tember|ober|ember)?"
        r"(?: (\d{4}))?)", low)
    if days48:
        from datetime import date as _date48  # noqa: PLC0415

        _months48 = {m: i + 1 for i, m in enumerate(
            ("jan", "feb", "mar", "apr", "may", "jun", "jul",
             "aug", "sep", "oct", "nov", "dec"))}
        _g = days48.groups()
        if _g[0] is None and _g[3] is None:
            _day48, _mon48, _yr48 = 25, 12, None
        elif _g[0] is not None:
            _day48 = int(_g[0])
            _mon48 = _months48[_g[1]]
            _yr48 = int(_g[2]) if _g[2] else None
        else:
            _day48 = int(_g[3])
            _mon48 = _months48[_g[4]]
            _yr48 = int(_g[5]) if _g[5] else None
        _today48 = _date48.today()
        _year48 = _yr48 or _today48.year
        try:
            _end48 = _date48(_year48, _mon48, _day48)
        except ValueError:
            return None
        if not _yr48 and _end48 < _today48:
            _end48 = _date48(_year48 + 1, _mon48, _day48)
        return {"command": "days_until",
                "end": _end48.isoformat()}
    # FIX49-B: batao twins of the nikalo forms, jod/guna/
    # bhag/ghata nikalo, ausat, sabse bada/chhota, shabd gin,
    # ulta-karo prefix, aaj-ka-din/samaya, sikka/dice phenko
    # fell through while their nikalo/karo twins worked.
    # Strict whole-message grammar; look-alikes ("batao
    # kahani", "ausat income india me") still fall through.
    if low in ("aaj ka din batao", "aaj konsa din hai",
               "aaj ka din kya hai"):
        return {"command": "date"}
    if low in ("aaj ka samay batao", "samay batao",
               "time batao abhi ka", "abhi ka time batao"):
        return {"command": "time"}
    if low in ("sikka phenko", "sikka toss karo"):
        return {"command": "coin_flip"}
    if low in ("dice phenko", "pasa ghumao"):
        return {"command": "dice_roll"}
    word49 = re.fullmatch(
        r"(?:words count karo|shabd gin do|shabd gino|"
        r"shabd count karo)[:\s]+(.{1,500})",
        raw, flags=re.IGNORECASE) or re.fullmatch(
        r"(.{1,500}?) me(?:in)? kitne shabd hain",
        raw, flags=re.IGNORECASE)
    if word49:
        return {"command": "word_count",
                "text": word49.group(1).strip()}
    reverse49 = re.fullmatch(
        r"(?:ulta karo|reverse karo)[:\s]+(.{1,300})",
        raw, flags=re.IGNORECASE) or re.fullmatch(
        r"(.{1,300}?) ulta (?:likho|karo)",
        raw, flags=re.IGNORECASE)
    if reverse49 and not re.search(
            r"\b(?:story|essay|life|code|program|kahani)\b",
            reverse49.group(1), flags=re.IGNORECASE):
        return {"command": "reverse_text",
                "text": reverse49.group(1).strip()}
    stats49 = re.fullmatch(
        r"(?:(average|mean|ausat|median|madhyika|mode|range|"
        r"sum|total) (?:batao|nikalo)[:\s]+" + _nums47
        + r"|(sabse bada|sabse chhota|max|min)"
          r"(?: number)? (?:batao|nikalo)?[:\s]*" + _nums47
        + r"|kul jod[:\s]+" + _nums47 + r")", low)
    if stats49:
        _g49 = stats49.groups()
        _kind49 = _g49[0] or _g49[2] or "sum"
        _raw49 = _g49[1] or _g49[3] or _g49[4]
        _vals49 = [x.replace(",", "") for x in re.findall(
            r"-?[\d,]+(?:\.\d+)?", _raw49)]
        if not 2 <= len(_vals49) <= 50:
            return None
        if _kind49 in ("median", "madhyika", "mode", "range"):
            return {"command": "stats_list",
                    "kind": "median" if _kind49 == "madhyika"
                    else _kind49,
                    "values": [float(v) for v in _vals49]}
        if _kind49 in ("sabse bada", "max", "sabse chhota",
                       "min"):
            return {"command": "extreme",
                    "kind": "largest" if _kind49 in (
                        "sabse bada", "max") else "smallest",
                    "values": [float(v) for v in _vals49]}
        _expr49 = "+".join(f"({v})" for v in _vals49)
        if _kind49 in ("average", "mean", "ausat"):
            _expr49 = f"({_expr49})/{len(_vals49)}"
        return {"command": "calculate", "expression": _expr49}
    gst49 = re.fullmatch(
        r"(?:gst batao " + _amt45 + r"(?: rupees)? " + _num
        + r"\s*(?:%|percent)?"
        r"|gst kitna(?: hoga| hai)? " + _amt45
        + r"(?: rupees)? par " + _num + r"\s*(?:%|percent)"
        r"|" + _amt45 + r"(?: rupees)? par gst " + _num
        + r"\s*(?:%|percent)?)", low)
    if gst49:
        _g49 = [x for x in gst49.groups() if x is not None]
        amount49, rate49 = float(
            _g49[0].replace(",", "")), float(_g49[1])
        if 0 <= rate49 <= 100 and 0 < amount49 <= 10**9:
            return {"command": "gst_calc", "rate": rate49,
                    "amount": amount49}
        return None
    disc49 = re.fullmatch(
        r"(?:discount|chhoot) batao " + _amt45 + r" " + _num
        + r"\s*(?:%|percent)?", low)
    if disc49:
        amount49 = float(disc49.group(1).replace(",", ""))
        rate49 = float(disc49.group(2))
        if 0 <= rate49 <= 100 and 0 < amount49 <= 10**9:
            return {"command": "calculate",
                    "expression": f"({amount49:g})-"
                                  f"(({rate49:g}/100)*"
                                  f"({amount49:g}))"}
        return None
    emi49 = re.fullmatch(
        r"emi batao " + _amt45 + r"(?: rupees)? " + _num
        + r"\s*(?:%|percent) " + _num
        + r"\s*(years?|months?|saal|mahine?)?", low)
    if emi49:
        principal49 = float(emi49.group(1).replace(",", ""))
        rate49, span49 = float(emi49.group(2)), float(
            emi49.group(3))
        months49 = span49 * 12 if (emi49.group(4) or "").startswith(
            ("year", "saal")) else span49
        if 0 < principal49 <= 10**9 and 0 <= rate49 <= 100 \
                and 1 <= months49 <= 600 \
                and months49 == int(months49):
            return {"command": "emi_calc",
                    "principal": principal49, "rate": rate49,
                    "months": int(months49)}
        return None
    byaj49 = re.fullmatch(
        r"(?:byaj batao|(sadharan|chakravriddhi) byaj) "
        + _amt45 + r"(?: rupees)? " + _num
        + r"\s*(?:%|percent)? " + _num + r"\s*(years?|saal)?",
        low)
    if byaj49:
        principal49 = float(byaj49.group(2).replace(",", ""))
        rate49 = float(byaj49.group(3))
        years49 = float(byaj49.group(4))
        if 0 < principal49 <= 10**9 and 0 <= rate49 <= 100 \
                and 0 < years49 <= 100:
            return {"command": "interest_calc",
                    "kind": "compound" if byaj49.group(1) == \
                    "chakravriddhi" else "simple",
                    "principal": principal49, "rate": rate49,
                    "years": years49}
        return None
    tip49 = re.fullmatch(
        r"tip batao " + _amt45 + r" " + _num
        + r"\s*(?:%|percent)?", low)
    if tip49:
        amount49 = float(tip49.group(1).replace(",", ""))
        rate49 = float(tip49.group(2))
        if 0 <= rate49 <= 100 and 0 < amount49 <= 10**9:
            return {"command": "calculate",
                    "expression": f"({rate49:g}/100)*"
                                  f"({amount49:g})"}
        return None
    root49 = re.fullmatch(
        r"(?:sqrt batao|vargmul batao) " + _amt45
        + r"|" + _amt45 + r" ka vargmul", low)
    if root49:
        return {"command": "square_root",
                "value": (root49.group(1) or root49.group(2))
                .replace(",", "")}
    fact49 = re.fullmatch(
        r"factorial batao (\d{1,2})(?: ka)?"
        r"|(\d{1,2}) ka factorial kitna(?: hai| hoga)?", low)
    if fact49:
        _n49 = int(fact49.group(1) or fact49.group(2))
        if _n49 <= 20:
            return {"command": "calculate", "expression":
                    "*".join(f"({i})" for i in range(1, _n49 + 1))
                    or "(1)"}
        return None
    bmi49 = re.fullmatch(
        r"(?:mera bmi batao|bmi batao) " + _num
        + r"\s*kg " + _num + r"\s*(cm|m|metres?|meters?)?",
        low)
    if bmi49:
        weight49, height49 = float(bmi49.group(1)), float(
            bmi49.group(2))
        height_m49 = height49 / 100 if (
            bmi49.group(3) == "cm" or height49 > 3) else height49
        if 10 <= weight49 <= 500 and 0.5 <= height_m49 <= 2.5:
            return {"command": "bmi", "weight_kg": weight49,
                    "height_m": height_m49}
        return None
    arith49 = re.fullmatch(
        r"(?:jod nikalo[:\s]+" + _nums47
        + r"|guna nikalo " + _amt45 + r" " + _amt45
        + r"|bhag nikalo " + _amt45 + r" " + _amt45
        + r"|(?:ghata karo|ghatao) " + _amt45 + r" " + _amt45
        + r"|" + _amt45 + r" aur " + _amt45 + r" ka jod"
        + r"|" + _amt45 + r" me(?:in)? se " + _amt45
        + r" ghatao)", low)
    if arith49:
        _g49 = arith49.groups()
        if _g49[0]:
            _vals49 = [x.replace(",", "") for x in re.findall(
                r"-?[\d,]+(?:\.\d+)?", _g49[0])]
            if 2 <= len(_vals49) <= 50:
                return {"command": "calculate",
                        "expression": "+".join(
                            f"({v})" for v in _vals49)}
            return None
        _pairs49 = [(_g49[1], _g49[2], "*"),
                    (_g49[3], _g49[4], "/"),
                    (_g49[5], _g49[6], "-"),
                    (_g49[7], _g49[8], "+"),
                    (_g49[9], _g49[10], "-")]
        for _a49, _b49, _op49 in _pairs49:
            if _a49 is not None:
                if _op49 == "/" and float(
                        _b49.replace(",", "")) == 0:
                    return None
                return {"command": "calculate",
                        "expression":
                            f"({_a49.replace(',', '')}){_op49}"
                            f"({_b49.replace(',', '')})"}
    pct49 = re.fullmatch(
        r"(?:percent|percentage) nikalo " + _amt45 + r" "
        + _amt45 + r"|" + _amt45 + r" out of " + _amt45
        + r" percent kitna(?: hai| hoga)?", low)
    if pct49:
        _g49 = [x for x in pct49.groups() if x is not None]
        if float(_g49[1].replace(",", "")) != 0:
            return {"command": "calculate",
                    "expression": f"({_g49[0].replace(',', '')}/"
                                  f"{_g49[1].replace(',', '')})*100"}
        return None
    table49 = re.fullmatch(
        r"pahada (?:batao|sunao|likho) (\d{1,3})(?: ka)?"
        r"|table sunao (\d{1,3}) ki", low)
    if table49:
        return {"command": "times_table",
                "value": int(table49.group(1)
                             or table49.group(2))}
    split49 = re.fullmatch(
        r"bill baanto " + _amt45 + r" (\d{1,3})"
        r"(?: logon| logo| log| people| persons?)?"
        r"(?: me(?:in)?)?", low)
    if split49:
        amount49 = float(split49.group(1).replace(",", ""))
        people49 = int(split49.group(2))
        if 0 < amount49 <= 10**9 and people49 > 0:
            return {"command": "divided_among",
                    "amount": amount49, "people": people49}
        return None
    random49 = re.fullmatch(
        r"random number batao (-?\d{1,9}) se (-?\d{1,9})"
        r"|(-?\d{1,9}) se (-?\d{1,9}) ke beech random number",
        low)
    if random49:
        _g49 = [x for x in random49.groups() if x is not None]
        lo49, hi49 = int(_g49[0]), int(_g49[1])
        if lo49 < hi49:
            return {"command": "random_number",
                    "lo": lo49, "hi": hi49}
        return None
    age49 = re.fullmatch(
        r"meri umr kitni hai (\d{1,2}) "
        r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)"
        r"(?:uary|ruary|ch|il|e|y|ust|tember|ober|ember)? "
        r"(\d{4})", low)
    if age49:
        _months49 = {m: i + 1 for i, m in enumerate(
            ("jan", "feb", "mar", "apr", "may", "jun", "jul",
             "aug", "sep", "oct", "nov", "dec"))}
        return {"command": "age_born",
                "date": f"{age49.group(3)}-"
                        f"{_months49[age49.group(2)]:02d}-"
                        f"{int(age49.group(1)):02d}"}
    days49 = re.fullmatch(
        r"kitne din bache hain (\d{1,2}) "
        r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)"
        r"(?:uary|ruary|ch|il|e|y|ust|tember|ober|ember)?"
        r"(?: (\d{4}))? me(?:in)?"
        r"|new year tak kitne din(?: bache hain| bache)?", low)
    if days49:
        from datetime import date as _date49  # noqa: PLC0415

        _months49 = {m: i + 1 for i, m in enumerate(
            ("jan", "feb", "mar", "apr", "may", "jun", "jul",
             "aug", "sep", "oct", "nov", "dec"))}
        if days49.group(1) is None:
            _day49, _mon49, _yr49 = 1, 1, None
        else:
            _day49 = int(days49.group(1))
            _mon49 = _months49[days49.group(2)]
            _yr49 = int(days49.group(3)) if days49.group(3) \
                else None
        _today49 = _date49.today()
        _year49 = _yr49 or _today49.year
        try:
            _end49 = _date49(_year49, _mon49, _day49)
        except ValueError:
            return None
        if not _yr49 and _end49 < _today49:
            _end49 = _date49(_year49 + 1, _mon49, _day49)
        return {"command": "days_until",
                "end": _end49.isoformat()}
    # FIX46-B: next twins fell through — numbers-first analyze
    # ("100 200 300 analyze karo"), trailing square/cube root,
    # "5 cube", "2^10", "5!", amount-with-gst, "kal ki date",
    # trailing average/total, "percentage 450/600", "marks
    # percentage 450 600", "bill split 1000 4", monthly<->yearly
    # salary word order, bare profit/loss + cp/sp, "attendance
    # percentage 80 100", "unit conversion …", feet+inches.
    # Strict whole-message grammar; look-alikes still fall
    # through to the model.
    analyze46 = re.fullmatch(
        r"(-?[\d,]+(?:\.\d+)?(?:[\s,]+-?[\d,]+(?:\.\d+)?)+)"
        r"\s+(?:ka\s+)?(?:analysis|analyze|analyse)"
        r"(?:\s+karo)?", low)
    if analyze46:
        _vals = [float(x.replace(",", ""))
                 for x in re.findall(r"-?[\d,]+(?:\.\d+)?",
                                     analyze46.group(1))]
        if 2 <= len(_vals) <= 50:
            return {"command": "analyze_numbers", "topic": None,
                    "pairs": [(None, v) for v in _vals],
                    "out_of": None}
        return None
    root46 = re.fullmatch(
        _amt45 + r" (square|cube) root", low)
    if root46:
        return {"command": "square_root"
                if root46.group(2) == "square" else "cube_root",
                "value": root46.group(1).replace(",", "")}
    cube46 = re.fullmatch(_amt45 + r" (?:cube|cubed)", low)
    if cube46:
        _v = cube46.group(1).replace(",", "")
        return {"command": "calculate",
                "expression": f"({_v})*({_v})*({_v})"}
    pow46 = re.fullmatch(
        r"(-?[\d,]+(?:\.\d+)?)\s*\^\s*(-?\d{1,3})", low)
    if pow46:
        return {"command": "calculate",
                "expression": f"({pow46.group(1).replace(',', '')})"
                              f"**({pow46.group(2)})"}
    fact46 = re.fullmatch(r"(\d{1,2})!", raw.strip())  # low strips "!"
    if fact46 and int(fact46.group(1)) <= 20:
        _n = int(fact46.group(1))
        return {"command": "calculate", "expression":
                "*".join(f"({i})" for i in range(1, _n + 1))
                or "(1)"}
    gst46 = re.fullmatch(
        _amt45 + r" (?:with|plus) " + _num
        + r"\s*(?:%|percent) gst", low)
    if gst46:
        return {"command": "gst_calc",
                "rate": float(gst46.group(2)),
                "amount": float(gst46.group(1).replace(",", ""))}
    if low in ("kal ki date", "kal ki tareekh",
               "kal ki tarikh", "kal date"):
        return {"command": "relative_date", "days": 1}
    trail46 = re.fullmatch(
        r"(-?[\d,]+(?:\.\d+)?(?:[\s,]+-?[\d,]+(?:\.\d+)?)+)"
        r"\s+(average|mean|total|sum)", low)
    if trail46:
        _vals = [x.replace(",", "") for x in re.findall(
            r"-?[\d,]+(?:\.\d+)?", trail46.group(1))]
        if 2 <= len(_vals) <= 50:
            _expr = "+".join(f"({v})" for v in _vals)
            if trail46.group(2) in ("average", "mean"):
                _expr = f"({_expr})/{len(_vals)}"
            return {"command": "calculate", "expression": _expr}
        return None
    marks46 = re.fullmatch(
        r"(?:(?:percentage|percent) " + _amt45 + r"\s*/\s*"
        + _amt45 + r"|marks (?:percentage|percent) " + _amt45
        + r" " + _amt45 + r")", low)
    if marks46:
        _v = [float(x.replace(",", ""))
              for x in marks46.groups() if x is not None]
        if 0 <= _v[0] <= 10**6 and 0 < _v[1] <= 10**6:
            return {"command": "marks_percent",
                    "got": _v[0], "total": _v[1]}
        return None
    split46 = re.fullmatch(
        r"(?:bill split|split bill) " + _amt45 + r" (\d{1,3})"
        r"(?: people| persons?)?", low)
    if split46 and int(split46.group(2)) > 0:
        return {"command": "divided_among",
                "amount": float(split46.group(1).replace(",", "")),
                "people": int(split46.group(2))}
    salary46 = re.fullmatch(
        r"(?:(monthly) to (?:yearly|annual) salary " + _amt45
        + r"|(yearly|annual) to monthly salary " + _amt45 + r")",
        low)
    if salary46:
        _v = [float(x.replace(",", ""))
              for x in salary46.groups()
              if x is not None and x not in ("monthly", "yearly",
                                             "annual")]
        if 0 < _v[0] <= 10**9:
            return {"command": "salary_calc", "amount": _v[0],
                    "to_monthly": salary46.group(1) is None}
        return None
    profit46 = re.fullmatch(
        r"(?:(profit|loss)(?: percent| percentage)? " + _amt45
        + r" " + _amt45
        + r"|(profit|loss)(?: percent| percentage)? cp " + _amt45
        + r" sp " + _amt45 + r")", low)
    if profit46:
        _g = profit46.groups()
        _v = [float(x.replace(",", ""))
              for x in _g if x is not None
              and x not in ("profit", "loss")]
        if 0 < _v[0] <= 10**9 and 0 <= _v[1] <= 10**9:
            return {"command": "profit_calc",
                    "kind": _g[0] or _g[3],
                    "cost": _v[0], "selling": _v[1]}
        return None
    att46 = re.fullmatch(
        r"attendance (?:percentage|percent) " + _amt45
        + r" " + _amt45, low)
    if att46:
        _v = [float(x.replace(",", "")) for x in att46.groups()]
        if 0 <= _v[0] <= 10**6 and 0 < _v[1] <= 10**6:
            return {"command": "attendance_pct",
                    "present": _v[0], "total": _v[1]}
        return None
    conv46 = re.fullmatch(
        r"(?:unit conversion|convert units?)[:\s]+(.+)", low)
    if conv46:
        return {"command": "convert", "explicit": True,
                "text": conv46.group(1).strip()}
    height46 = re.fullmatch(
        r"(?:height )?([\d.]+) (?:feet|ft) ([\d.]+) "
        r"(?:inches|inch|in) (?:in|to) (cm|centimetres?|"
        r"centimeters?|m|metres?|meters?)", low)
    if height46:
        # P51B115-A: plain converter answer ("5 ft 6 in =
        # 167.64 cm"), not the raw expression.
        if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?",
                        height46.group(1)) and re.fullmatch(
                        r"[0-9]+(?:\.[0-9]+)?",
                        height46.group(2)):
            return {"command": "convert", "explicit": False,
                    "text": f"{height46.group(1)} ft "
                            f"{height46.group(2)} in to "
                            f"{height46.group(3)}"}
        _cm = f"({height46.group(1)})*30.48+({height46.group(2)})*2.54"
        if height46.group(3).startswith("m"):
            _cm = f"({_cm})/100"
        return {"command": "calculate", "expression": _cm}
    # FIX46-E2E: next customer forms fell through to a tiny/no
    # model although deterministic — amount-first GST ("1000
    # with 18% gst", "1000 plus gst 18 percent"), bare simplify
    # fraction/ratio + fraction-of-a-number, distance/time
    # speed forms, rectangle area "5 by 4", bill split among
    # people, BMI with attached units / weight-height order,
    # Hinglish percentage + discount ("600 mein se 450 ka
    # percentage", "mera percentage 450/600 hai", "1000 par 20
    # percent discount kitna"). Strict whole-message grammar;
    # look-alikes ("gst story 1000", "simplify my life",
    # "bill split story", "mera percentage in life") fall through.
    gst46 = re.fullmatch(
        r"(?:" + _amt45 + r"(?: rupees)? (?:with|plus) "
        + _num + r"\s*(?:%|percent) gst"
        r"|" + _amt45 + r"(?: rupees)? (?:plus|with) gst "
        + _num + r"\s*(?:%|percent)?)", low)
    if gst46:
        _g = [x for x in gst46.groups() if x is not None]
        amount46 = float(_g[0].replace(",", ""))
        rate46 = float(_g[1])
        if 0 <= rate46 <= 100 and 0 < amount46 <= 10**9:
            return {"command": "gst_calc", "rate": rate46,
                    "amount": amount46}
        return None
    simp46 = re.fullmatch(
        r"(?:simplify (-?\d{1,9})\s*/\s*(-?\d{1,9})"
        r"|(?:simplify )?ratio (-?\d{1,9})\s*:\s*(-?\d{1,9})"
        r"(?: simplify)?)", low)
    if simp46:
        _g = [x for x in simp46.groups() if x is not None]
        if int(_g[1]) != 0:
            return {"command": "simplify",
                    "kind": "ratio" if simp46.group(3) else "fraction",
                    "a": int(_g[0]), "b": int(_g[1])}
        return None
    frac46 = re.fullmatch(
        r"(?:what is )?(-?\d{1,9})\s*/\s*(-?\d{1,9}) of "
        + _amt45, low)
    if frac46 and int(frac46.group(2)) != 0:
        return {"command": "calculate",
                "expression": f"({frac46.group(1)})/"
                              f"({frac46.group(2)})*"
                              f"({frac46.group(3).replace(',', '')})"}
    sdt46 = re.fullmatch(
        r"(?:distance (?:at )?" + _amt45
        + r"\s*(?:kmph|km/h|km per hour) for " + _amt45
        + r"\s*hours?"
        r"|time (?:to cover )?" + _amt45 + r"\s*km at " + _amt45
        + r"\s*(?:kmph|km/h|km per hour))", low)
    if sdt46:
        _g = [float(x.replace(",", ""))
              for x in sdt46.groups() if x is not None]
        if all(v > 0 for v in _g):
            return {"command": "sdt_calc",
                    "kind": "distance" if sdt46.group(1) else "time",
                    "a": _g[0], "b": _g[1]}
        return None
    rect46 = re.fullmatch(
        r"area of rectangle " + _amt45
        + r"\s*(?:by|x|×|\*)\s*" + _amt45, low)
    if rect46:
        _g = [float(x.replace(",", "")) for x in rect46.groups()]
        if all(0 < v <= 10**6 for v in _g):
            return {"command": "geometry",
                    "kind": "area_rectangle",
                    "a": _g[0], "b": _g[1]}
        return None
    bill46 = re.fullmatch(
        r"(?:bill|total bill) " + _amt45
        + r"(?: rupees)? split (?:among |between )?(\d{1,3})"
        r"(?: people| persons| friends)?", low)
    if bill46:
        amount46 = float(bill46.group(1).replace(",", ""))
        people46 = int(bill46.group(2))
        if 0 < amount46 <= 10**9 and people46 > 0:
            return {"command": "calculate",
                    "expression": f"({amount46:g})/({people46})"}
        return None
    bmi46 = re.fullmatch(
        r"(?:my bmi|bmi) " + _num + r"\s*kg " + _num
        + r"\s*(cm|m|metres?|meters?)"
        r"|weight " + _num + r"(?:\s*kg)? height " + _num
        + r"\s*(cm|m|metres?|meters?)? bmi", low)
    if bmi46:
        _g = [x for x in bmi46.groups() if x is not None]
        weight46, height46 = float(_g[0]), float(_g[1])
        unit46 = _g[2] if len(_g) > 2 else None
        height_m46 = height46 / 100 if (
            unit46 == "cm"
            or (unit46 is None and height46 > 3)) else height46
        if 10 <= weight46 <= 500 and 0.5 <= height_m46 <= 2.5:
            return {"command": "bmi", "weight_kg": weight46,
                    "height_m": height_m46}
        return None
    hindi46 = re.fullmatch(
        r"(?:" + _amt45 + r" mein se " + _amt45
        + r" ka (?:percentage|percent)(?: kitna(?: hai)?)?"
        r"|mera (?:percentage|percent) " + _amt45
        + r"\s*/\s*" + _amt45 + r"(?: hai)?)", low)
    if hindi46:
        _g = [float(x.replace(",", ""))
              for x in hindi46.groups() if x is not None]
        got46, total46 = ((_g[1], _g[0]) if hindi46.group(1)
                          else (_g[0], _g[1]))
        if 0 <= got46 <= 10**6 and 0 < total46 <= 10**6:
            return {"command": "marks_percent",
                    "got": got46, "total": total46}
        return None
    disc46 = re.fullmatch(
        _amt45 + r"(?: rupees)? par " + _num
        + r"\s*(?:%|percent) discount(?: kitna(?: hoga| hai)?)?",
        low)
    if disc46:
        amount46 = float(disc46.group(1).replace(",", ""))
        rate46 = float(disc46.group(2))
        if 0 <= rate46 <= 100 and 0 < amount46 <= 10**9:
            return {"command": "calculate",
                    "expression": f"({amount46:g})-"
                                  f"(({rate46:g}/100)*"
                                  f"({amount46:g}))"}
        return None
    # FIX47-E2E: next customer forms fell through although
    # deterministic — perimeter rectangle "5 by 4" (area twin
    # existed), bare square side, bare CGPA<->percentage
    # ("8.5 cgpa percentage"), percent increase/decrease from
    # X to Y, "born <date> age", amount divided by N people.
    # Strict whole-message grammar; look-alikes fall through.
    rect47 = re.fullmatch(
        r"(area|perimeter) of (?:a )?rectangle " + _amt45
        + r"\s*(?:by|x|×|\*)\s*" + _amt45, low)
    if rect47:
        _g = [float(x.replace(",", ""))
              for x in rect47.groups()[1:]]
        if all(0 < v <= 10**6 for v in _g):
            return {"command": "geometry",
                    "kind": rect47.group(1) + "_rectangle",
                    "a": _g[0], "b": _g[1]}
        return None
    sq47 = re.fullmatch(
        r"(area|perimeter) of (?:a )?square " + _amt45, low)
    if sq47:
        _v = float(sq47.group(2).replace(",", ""))
        if 0 < _v <= 10**6:
            return {"command": "geometry",
                    "kind": sq47.group(1) + "_square",
                    "a": _v, "b": None}
        return None
    cgpa47 = re.fullmatch(
        r"(?:" + _num + r" cgpa (?:percentage|percent)"
        r"|cgpa " + _num + r" (?:percentage|percent)"
        r"|" + _num + r" (?:percentage|percent) cgpa"
        r"|(?:percentage|percent) " + _num + r" cgpa)", low)
    if cgpa47:
        _g = [x for x in cgpa47.groups() if x is not None]
        _v = float(_g[0])
        _to_pct = cgpa47.group(1) is not None \
            or cgpa47.group(2) is not None
        if 0 < _v <= (10 if _to_pct else 100):
            return {"command": "cgpa_calc", "value": _v,
                    "to_percent": _to_pct}
        return None
    pctchg47 = re.fullmatch(
        r"(?:what )?(?:percent|percentage) (increase|decrease|"
        r"change) from " + _amt45 + r" to " + _amt45, low)
    if pctchg47:
        _from = float(pctchg47.group(2).replace(",", ""))
        _to = float(pctchg47.group(3).replace(",", ""))
        if _from != 0 and abs(_from) <= 10**9 \
                and abs(_to) <= 10**9:
            return {"command": "pct_change", "start": _from,
                    "end": _to}
        return None
    born47 = re.fullmatch(
        r"born (?:on )?(\d{4}-\d{2}-\d{2}) age"
        r"(?: kitni(?: hai)?)?", low)
    if born47:
        return {"command": "age_born", "date": born47.group(1)}
    div47 = re.fullmatch(
        _amt45 + r"(?: rupees)? divided (by|among|between) "
        r"(\d{1,3})(?: people| persons| friends)?", low)
    if div47:
        _amt = float(div47.group(1).replace(",", ""))
        _n = int(div47.group(3))
        if 0 < _amt <= 10**9 and _n > 0:
            # P51B101-G: this branch shadowed the FIX39
            # divided-among branch below, so "1000 divided
            # among 4" answered a bare "(1000)/(4) = 250."
            # instead of the each-share wording. Plain
            # "divided by" stays a calculation.
            if div47.group(2) == "by":
                return {"command": "calculate",
                        "expression": f"({_amt:g})/({_n})"}
            return {"command": "divided_among",
                    "amount": _amt, "people": _n}
        return None
    # FIX44-B: bare "interest" is simple interest (school form).
    interest_calc = re.fullmatch(
        r"(?:(simple|compound) )?interest (?:on )?(?:principal )?"
        r"([\d,]+(?:\.\d+)?)(?: rupees)?"
        r"(?: at| rate)? " + _num + r"\s*(?:%|percent)?"
        r"(?: for| time)? " + _num + r"(?: years?)?", low)
    if interest_calc:
        principal = float(interest_calc.group(2).replace(",", ""))
        rate = float(interest_calc.group(3))
        years = float(interest_calc.group(4))
        if 0 < principal <= 10**9 and 0 <= rate <= 100 \
                and 0 < years <= 100:
            return {"command": "interest_calc",
                    "kind": interest_calc.group(1) or "simple",
                    "principal": principal, "rate": rate,
                    "years": years}
        return None
    prime_between = re.fullmatch(
        r"prime numbers between (\d{1,5}) and (\d{1,5})", low)
    if prime_between:
        lo_n, hi_n = (int(prime_between.group(1)),
                      int(prime_between.group(2)))
        if lo_n < hi_n <= 10000:
            return {"command": "prime_between",
                    "lo": lo_n, "hi": hi_n}
        return None
    sort_numbers = re.fullmatch(
        r"sort (?:numbers )?" + _list
        + r"(?: (ascending|descending))?", low)
    if sort_numbers:
        values = [float(v) for v in re.findall(
            r"-?\d+(?:\.\d+)?", sort_numbers.group(1))]
        if 2 <= len(values) <= 50:
            return {"command": "sort_numbers", "values": values,
                    "descending":
                        sort_numbers.group(2) == "descending"}
        return None
    simplify = re.fullmatch(
        r"simplify (fraction|ratio) (-?\d{1,9})[/:](-?\d{1,9})",
        low)
    if simplify and int(simplify.group(3)) != 0:
        return {"command": "simplify",
                "kind": simplify.group(1),
                "a": int(simplify.group(2)),
                "b": int(simplify.group(3))}
    consonants = re.fullmatch(
        r"(?:count consonants in|how many consonants in|"
        r"consonants in)[:\s]+([A-Za-z][A-Za-z'\-]{0,60})",
        raw, flags=re.IGNORECASE)
    if consonants:
        return {"command": "consonant_count",
                "text": consonants.group(1).strip()}
    letter_edge = re.fullmatch(
        r"(first|last) letter of ([A-Za-z][A-Za-z'\-]{0,60})",
        raw, flags=re.IGNORECASE)
    if letter_edge:
        return {"command": "letter_edge",
                "kind": letter_edge.group(1).lower(),
                "text": letter_edge.group(2).strip()}
    remove_spaces = re.fullmatch(
        r"remove spaces from[:\s]+(.{1,300})", raw,
        flags=re.IGNORECASE)
    if remove_spaces:
        return {"command": "remove_spaces",
                "text": remove_spaces.group(1).strip()}
    fraction_of = re.fullmatch(
        r"(one|two|three|four) "
        r"(half|halves|third|thirds|quarter|quarters|fourth|"
        r"fourths|fifth|fifths|tenth|tenths) of "
        r"([\d,]+(?:\.\d+)?)", low)
    if fraction_of:
        numerators = {"one": 1, "two": 2, "three": 3, "four": 4}
        denominators = {"half": 2, "halves": 2, "third": 3,
                        "thirds": 3, "quarter": 4, "quarters": 4,
                        "fourth": 4, "fourths": 4, "fifth": 5,
                        "fifths": 5, "tenth": 10, "tenths": 10}
        num_f = numerators[fraction_of.group(1)]
        den_f = denominators[fraction_of.group(2)]
        if num_f < den_f:
            amount = fraction_of.group(3).replace(",", "")
            return {"command": "calculate",
                    "expression": f"({num_f}/{den_f})*({amount})"}
        return None
    date_shift = re.fullmatch(
        r"(?:add (\d{1,4}) days? to|subtract (\d{1,4}) days? "
        r"from|(\d{1,4}) days? (after|before)) "
        r"(\d{4}-\d{2}-\d{2})", low)
    if date_shift:
        days = int(date_shift.group(1) or date_shift.group(2)
                   or date_shift.group(3))
        sign = -1 if (date_shift.group(2)
                      or date_shift.group(4) == "before") else 1
        if days <= 3660:
            return {"command": "date_shift",
                    "days": sign * days,
                    "date": date_shift.group(5)}
        return None
    bmi_w = re.fullmatch(
        r"bmi weight " + _num + r"\s*kg(?: and)? height " + _num
        + r"\s*(cm|m|metres?|meters?)", low)
    if bmi_w:
        weight = float(bmi_w.group(1))
        height = float(bmi_w.group(2))
        height_m = height / 100 if bmi_w.group(3) == "cm" \
            else height
        if 10 <= weight <= 500 and 0.5 <= height_m <= 2.5:
            return {"command": "bmi", "weight_kg": weight,
                    "height_m": height_m}
        return None

    # FIX38-E2E: next demo-day money/maths asks fell through —
    # GST, EMI, profit/loss, percentage change / what-percent,
    # even/odd between, labelled speed-distance-time,
    # hypotenuse/diagonal, variance/std-dev, n-choose-r,
    # age-from-birth-date, weekday-of, tomorrow/yesterday date.
    # Strict whole-message grammar; look-alikes ("gst in india
    # essay", "profit in my life story", "even numbers in my
    # class please plan") still fall through.
    _amt = r"([\d,]+(?:\.\d+)?)"
    gst = re.fullmatch(
        r"(?:gst " + _num + r"\s*(?:%|percent) on " + _amt
        + r"|add " + _num + r"\s*(?:%|percent) gst to " + _amt
        + r"|" + _num + r"\s*(?:%|percent) gst on " + _amt
        + r"|gst on " + _amt + r" at " + _num
        + r"\s*(?:%|percent)?)", low)
    if gst:
        g = [x for x in gst.groups() if x is not None]
        rate, amount = ((float(g[0]), float(g[1].replace(",", "")))
                        if gst.group(7) is None else
                        (float(g[1]), float(g[0].replace(",", ""))))
        if 0 <= rate <= 100 and 0 < amount <= 10**9:
            return {"command": "gst_calc", "rate": rate,
                    "amount": amount}
        return None
    emi = re.fullmatch(
        r"(?:monthly )?emi (?:for )?(?:loan )?" + _amt
        + r"(?: rupees)?(?: at| rate) " + _num
        + r"\s*(?:%|percent)?(?: for| time) " + _num
        + r"\s*(years?|months?)", low)
    if emi:
        principal = float(emi.group(1).replace(",", ""))
        rate, span = float(emi.group(2)), float(emi.group(3))
        months = span * 12 if emi.group(4).startswith("year") else span
        if 0 < principal <= 10**9 and 0 <= rate <= 100 \
                and 1 <= months <= 600 and months == int(months):
            return {"command": "emi_calc", "principal": principal,
                    "rate": rate, "months": int(months)}
        return None
    profit = re.fullmatch(
        r"(profit|loss)(?: percent| percentage)? "
        r"(?:cost price " + _amt + r" selling price " + _amt
        + r"|selling price " + _amt + r" cost price " + _amt + r")",
        low)
    if profit:
        vals = [float(x.replace(",", ""))
                for x in profit.groups()[1:] if x is not None]
        cost, selling = (vals if profit.group(2) is not None
                         else vals[::-1])
        if 0 < cost <= 10**9 and 0 <= selling <= 10**9:
            return {"command": "profit_calc",
                    "kind": profit.group(1), "cost": cost,
                    "selling": selling}
        return None
    pct_change = re.fullmatch(
        r"(?:percentage|percent) change from " + _amt
        + r" to " + _amt, low)
    if pct_change:
        start = float(pct_change.group(1).replace(",", ""))
        end = float(pct_change.group(2).replace(",", ""))
        if start != 0:
            return {"command": "pct_change", "start": start,
                    "end": end}
        return None
    what_pct = re.fullmatch(
        # P51B91-B: "50 is what % of 500" fell through.
        r"(?:what (?:percent|percentage|%) is " + _amt + r" of "
        + _amt + r"|" + _amt
        + r" is what (?:percent|percentage|%) of "
        + _amt + r")", low)
    if what_pct:
        vals = [float(x.replace(",", ""))
                for x in what_pct.groups() if x is not None]
        if vals[1] != 0:
            return {"command": "what_percent", "part": vals[0],
                    "whole": vals[1]}
        return None
    parity = re.fullmatch(
        r"(even|odd) numbers between (\d{1,5}) and (\d{1,5})", low)
    if parity:
        lo_n, hi_n = int(parity.group(2)), int(parity.group(3))
        if lo_n < hi_n <= 10000:
            return {"command": "parity_between",
                    "kind": parity.group(1), "lo": lo_n, "hi": hi_n}
        return None
    sdt = re.fullmatch(
        r"(?:speed distance " + _amt + r"\s*km time " + _amt
        + r"\s*hours?|distance speed " + _amt
        + r"\s*(?:kmph|km/h) time " + _amt + r"\s*hours?"
        + r"|time distance " + _amt + r"\s*km speed " + _amt
        + r"\s*(?:kmph|km/h))", low)
    if sdt:
        vals = [float(x.replace(",", ""))
                for x in sdt.groups() if x is not None]
        kind = ("speed" if sdt.group(1) else
                "distance" if sdt.group(3) else "time")
        if all(v > 0 for v in vals):
            return {"command": "sdt_calc", "kind": kind,
                    "a": vals[0], "b": vals[1]}
        return None
    hyp = re.fullmatch(
        r"(?:hypotenuse (?:base " + _amt + r" height " + _amt
        + r"|sides " + _amt + r" and " + _amt + r")"
        + r"|diagonal of rectangle length " + _amt
        + r" width " + _amt + r")", low)
    if hyp:
        vals = [float(x.replace(",", ""))
                for x in hyp.groups() if x is not None]
        if all(0 < v <= 10**6 for v in vals):
            return {"command": "geometry", "kind": "hypotenuse",
                    "a": vals[0], "b": vals[1]}
        return None
    spread = re.fullmatch(
        r"(standard deviation|variance) of " + _list, low)
    if spread:
        values = [float(v) for v in re.findall(
            r"-?\d+(?:\.\d+)?", spread.group(2))]
        if 2 <= len(values) <= 50:
            return {"command": "spread_list",
                    "kind": spread.group(1), "values": values}
        return None
    choose = re.fullmatch(
        r"(?:(\d{1,3}) choose (\d{1,3})"
        r"|combinations? (\d{1,3}) choose (\d{1,3})"
        r"|permutations? of (\d{1,3}) taken (\d{1,3}))", low)
    if choose:
        vals = [int(x) for x in choose.groups() if x is not None]
        if 0 <= vals[1] <= vals[0] <= 100:
            return {"command": "choose_calc",
                    "kind": ("permutation" if choose.group(5)
                             else "combination"),
                    "n": vals[0], "r": vals[1]}
        return None
    age_born = re.fullmatch(
        r"(?:age of (?:a )?person born on|how old is (?:a person|"
        r"someone) born on|age born on) (\d{4}-\d{2}-\d{2})", low)
    if age_born:
        return {"command": "age_born", "date": age_born.group(1)}
    weekday_of = re.fullmatch(
        r"weekday of (\d{4}-\d{2}-\d{2})", low)
    if weekday_of:
        return {"command": "weekday", "date": weekday_of.group(1)}
    if low in ("tomorrow date", "date tomorrow",
               "what is tomorrow's date", "whats tomorrow date"):
        return {"command": "relative_date", "days": 1}
    if low in ("yesterday date", "date yesterday",
               "what was yesterday's date"):
        return {"command": "relative_date", "days": -1}

    # FIX39-E2E: next demo-day spoken asks fell through to the
    # model — marks percentage, date offset from today, ratio,
    # annual/monthly salary, fuel cost, time difference,
    # divided-among, unit-less BMI (metres), fibonacci terms.
    # Strict whole-message grammar; look-alikes ("marks in my
    # life essay", "salary of my dreams essay", "date after my
    # exam plan") still fall through.
    marks_pct = re.fullmatch(
        r"(?:(?:percentage|percent) of marks " + _amt
        + r" out of " + _amt
        + r"|" + _amt + r" out of " + _amt
        + r" is what (?:percent|percentage)"
        + r"|what (?:percentage|percent) is " + _amt
        + r" out of " + _amt + r")", low)
    if marks_pct:
        vals = [float(x.replace(",", ""))
                for x in marks_pct.groups() if x is not None]
        if 0 <= vals[0] <= 10**6 and 0 < vals[1] <= 10**6:
            return {"command": "marks_percent",
                    "got": vals[0], "total": vals[1]}
        return None
    date_offset = re.fullmatch(
        r"(?:date after (\d{1,4}) (days?|weeks?)"
        r"|(\d{1,4}) (days?|weeks?) from (?:today|now)"
        r"|what date is (\d{1,4}) (days?|weeks?) from "
        r"(?:today|now)"
        r"|date (\d{1,4}) (days?|weeks?) ago"
        r"|(\d{1,4}) (days?|weeks?) ago date"
        r"|date (\d{1,4}) (days?|weeks?) before today)", low)
    if date_offset:
        groups = date_offset.groups()
        pairs = [(groups[i], groups[i + 1])
                 for i in range(0, 12, 2) if groups[i] is not None]
        count, unit = int(pairs[0][0]), pairs[0][1]
        days = count * (7 if unit.startswith("week") else 1)
        if groups[6] is not None or groups[8] is not None \
                or groups[10] is not None:
            days = -days
        if 1 <= abs(days) <= 3660:
            return {"command": "relative_date", "days": days}
        return None
    ratio = re.fullmatch(
        r"(?:ratio of (\d{1,9}) and (\d{1,9})"
        r"|(?:simplify )?ratio (\d{1,9}) to (\d{1,9}))", low)
    if ratio:
        vals = [int(x) for x in ratio.groups() if x is not None]
        if vals[0] > 0 and vals[1] > 0:
            return {"command": "ratio_calc",
                    "a": vals[0], "b": vals[1]}
        return None
    salary = re.fullmatch(
        r"(?:monthly salary from annual " + _amt
        + r"|annual salary from monthly " + _amt
        + r"|salary " + _amt + r" per year monthly"
        + r"|salary " + _amt + r" per month (?:yearly|annual))",
        low)
    if salary:
        vals = [float(x.replace(",", ""))
                for x in salary.groups() if x is not None]
        monthly = salary.group(1) is not None \
            or salary.group(3) is not None
        if 0 < vals[0] <= 10**9:
            return {"command": "salary_calc",
                    "amount": vals[0], "to_monthly": monthly}
        return None
    fuel = re.fullmatch(
        r"(?:fuel|petrol|diesel) cost (?:for )?"
        r"(?:distance )?" + _amt + r"\s*km mileage " + _amt
        + r"(?:\s*kmpl)? price " + _amt, low)
    if fuel:
        dist, mileage, price = (
            float(x.replace(",", "")) for x in fuel.groups())
        if 0 < dist <= 10**6 and 0 < mileage <= 200 \
                and 0 < price <= 10**5:
            return {"command": "fuel_calc", "distance": dist,
                    "mileage": mileage, "price": price}
        return None
    time_diff = re.fullmatch(
        r"time difference between (\d{1,2}):(\d{2}) and "
        r"(\d{1,2}):(\d{2})", low)
    if time_diff:
        h1, m1, h2, m2 = (int(x) for x in time_diff.groups())
        if h1 < 24 and h2 < 24 and m1 < 60 and m2 < 60:
            return {"command": "time_diff",
                    "start": h1 * 60 + m1, "end": h2 * 60 + m2}
        return None
    divided = re.fullmatch(
        _amt + r" divided among (\d{1,6})(?: people)?", low)
    if divided:
        amount = float(divided.group(1).replace(",", ""))
        people = int(divided.group(2))
        if 0 <= amount <= 10**9 and people > 0:
            return {"command": "divided_among",
                    "amount": amount, "people": people}
        return None
    bmi_plain = re.fullmatch(
        r"bmi weight " + _num + r"(?:\s*kg)?(?: and)? height "
        + _num + r"(?:\s*(cm|m|metres?|meters?))?", low)
    if bmi_plain:
        weight = float(bmi_plain.group(1))
        height = float(bmi_plain.group(2))
        unit = bmi_plain.group(3)
        height_m = height / 100 if unit == "cm" or (
            unit is None and height > 3) else height
        if 10 <= weight <= 500 and 0.5 <= height_m <= 2.5:
            return {"command": "bmi", "weight_kg": weight,
                    "height_m": height_m}
        return None
    fib_terms = re.fullmatch(
        r"fibonacci (\d{1,2}) (?:terms|numbers)", low)
    if fib_terms:
        count = int(fib_terms.group(1))
        if 1 <= count <= 50:
            return {"command": "fibonacci", "count": count}
        return None

    # FIX40-E2E: next demo-day inverse/labelled asks fell
    # through to the model — discount percent from MRP/price,
    # short-label profit/loss, selling/cost price from a
    # profit/loss percent, percentage increase/decrease from
    # X to Y, amount increased/decreased by a percent,
    # attendance percent, next/last weekday date, today-plus
    # days, days left in the year, even/odd numbers up to N,
    # bare "factorial N", split bill, electricity units x
    # rate, compound duration in minutes/hours, lakh/crore in
    # numbers, character count, CGPA <-> percentage (x9.5,
    # stated in the answer). Strict whole-message grammar;
    # look-alikes ("discount in my shop story", "next monday
    # meeting plan") still fall through.
    discount_pct = None
    for _pat, _rev in (
            (r"(?:discount (?:percent|percentage)|how much "
             r"discount) mrp " + _amt + r" (?:selling )?price "
             + _amt, False),
            (r"discount (?:selling )?price " + _amt
             + r" mrp " + _amt, True)):
        discount_pct = re.fullmatch(_pat, low)
        if discount_pct:
            _vals = [float(x.replace(",", ""))
                     for x in discount_pct.groups()]
            mrp_v, price_v = _vals[::-1] if _rev else _vals
            if 0 < mrp_v <= 10**9 and 0 <= price_v <= 10**9:
                return {"command": "discount_calc",
                        "mrp": mrp_v, "price": price_v}
            return None
    profit_short = re.fullmatch(
        r"(profit|loss)(?: percent| percentage)? (?:if )?cost "
        + _amt + r" selling " + _amt, low)
    if profit_short:
        cost_v = float(profit_short.group(2).replace(",", ""))
        selling_v = float(profit_short.group(3).replace(",", ""))
        if 0 < cost_v <= 10**9 and 0 <= selling_v <= 10**9:
            return {"command": "profit_calc",
                    "kind": profit_short.group(1),
                    "cost": cost_v, "selling": selling_v}
        return None
    price_inv = re.fullmatch(
        r"(selling|cost) price (?:cost|selling) " + _amt
        + r" (profit|loss) " + _num + r"\s*(?:%|percent)", low)
    if price_inv:
        base_v = float(price_inv.group(2).replace(",", ""))
        pct_v = float(price_inv.group(4))
        if 0 < base_v <= 10**9 and 0 <= pct_v <= 1000 and not (
                price_inv.group(1) == "cost"
                and price_inv.group(3) == "loss"
                and pct_v >= 100):
            return {"command": "price_inverse",
                    "want": price_inv.group(1), "base": base_v,
                    "kind": price_inv.group(3), "pct": pct_v}
        return None
    pct_dir = re.fullmatch(
        r"(?:(?:percentage|percent) (?:increase|decrease)|"
        r"growth) from " + _amt + r" to " + _amt
        + r"(?: percent)?", low)
    if pct_dir:
        start_v = float(pct_dir.group(1).replace(",", ""))
        end_v = float(pct_dir.group(2).replace(",", ""))
        if start_v != 0:
            return {"command": "pct_change", "start": start_v,
                    "end": end_v}
        return None
    pct_by = re.fullmatch(
        _amt + r" (increased|decreased) by " + _num
        + r"\s*(?:%|percent)", low)
    if pct_by:
        amount_v = float(pct_by.group(1).replace(",", ""))
        pct_v = float(pct_by.group(3))
        if 0 <= amount_v <= 10**9 and 0 <= pct_v <= 1000:
            return {"command": "pct_by", "amount": amount_v,
                    "kind": pct_by.group(2), "pct": pct_v}
        return None
    attendance = re.fullmatch(
        r"(?:attendance " + _amt + r" out of " + _amt
        + r"(?: percentage| percent)?|" + _amt
        + r" present out of " + _amt
        + r" attendance (?:percent|percentage))", low)
    if attendance:
        _vals = [float(x.replace(",", ""))
                 for x in attendance.groups() if x is not None]
        if 0 <= _vals[0] <= 10**6 and 0 < _vals[1] <= 10**6:
            return {"command": "attendance_pct",
                    "present": _vals[0], "total": _vals[1]}
        return None
    _weekdays = ("monday", "tuesday", "wednesday", "thursday",
                 "friday", "saturday", "sunday")
    weekday_rel = re.fullmatch(
        r"(?:(next|last) (" + "|".join(_weekdays)
        + r")(?: date)?|date of (next|last) ("
        + "|".join(_weekdays) + r"))", low)
    if weekday_rel:
        direction = weekday_rel.group(1) or weekday_rel.group(3)
        day_name = weekday_rel.group(2) or weekday_rel.group(4)
        return {"command": "weekday_relative",
                "direction": direction,
                "weekday": _weekdays.index(day_name)}
    today_plus = re.fullmatch(
        r"(?:today plus (\d{1,4}) days?|add (\d{1,4}) days? "
        r"to today|date (\d{1,4}) days? later)", low)
    if today_plus:
        count_v = int(next(g for g in today_plus.groups()
                           if g is not None))
        if 1 <= count_v <= 3660:
            return {"command": "relative_date", "days": count_v}
        return None
    days_left = re.fullmatch(
        r"days (?:left|remaining) in (?:this year|(\d{4}))",
        low)
    if days_left:
        return {"command": "days_left_year",
                "year": (int(days_left.group(1))
                         if days_left.group(1) else None)}
    parity_upto = re.fullmatch(
        r"(even|odd) numbers up to (\d{1,5})", low)
    if parity_upto:
        hi_v = int(parity_upto.group(2))
        if 1 <= hi_v <= 10000:
            return {"command": "parity_between",
                    "kind": parity_upto.group(1),
                    "lo": 1, "hi": hi_v, "upto": True}
        return None
    factorial_bare = re.fullmatch(r"factorial (\d{1,2})", low)
    if factorial_bare:
        n_v = int(factorial_bare.group(1))
        if 0 <= n_v <= 20:
            expr = "*".join(f"({i})" for i in range(1, n_v + 1))
            return {"command": "calculate",
                    "expression": expr or "(1)"}
        return None
    # FIX43-E2E: "split bill 1200 for 3" fell through.
    # FIX44-B: "split bill 1000 between 4" / "1000 split by 4"
    # fell through while among/for worked.
    split_bill = re.fullmatch(
        r"(?:split bill " + _amt
        + r" (?:among|for|between)|" + _amt
        + r" split (?:by|among|between)) (\d{1,6})"
        r"(?: people)?", low)
    if split_bill:
        amount_v = float((split_bill.group(1)
                          or split_bill.group(2)).replace(",", ""))
        people_v = int(split_bill.group(3))
        if 0 <= amount_v <= 10**9 and people_v > 0:
            return {"command": "divided_among",
                    "amount": amount_v, "people": people_v}
        return None
    electricity = re.fullmatch(
        r"electricity (?:bill|cost) units " + _amt
        + r" rate " + _amt + r"(?: per unit)?", low)
    if electricity:
        units_v = float(electricity.group(1).replace(",", ""))
        rate_v = float(electricity.group(2).replace(",", ""))
        if 0 <= units_v <= 10**7 and 0 <= rate_v <= 10**5:
            return {"command": "electricity_calc",
                    "units": units_v, "rate": rate_v}
        return None
    duration = re.fullmatch(
        r"(\d{1,4}) hours? (\d{1,3}) minutes? in "
        r"(minutes|hours)", low)
    if duration:
        hours_v, mins_v = (int(duration.group(1)),
                           int(duration.group(2)))
        if mins_v < 60:
            return {"command": "duration_calc",
                    "hours": hours_v, "minutes": mins_v,
                    "target": duration.group(3)}
        return None
    indian_scale = re.fullmatch(
        _num + r" (thousand|lakh|crore) in numbers", low)
    if indian_scale:
        scale_v = {"thousand": 10**3, "lakh": 10**5,
                   "crore": 10**7}[indian_scale.group(2)]
        value_v = float(indian_scale.group(1))
        if 0 <= value_v <= 10**6:
            return {"command": "indian_scale",
                    "value": value_v,
                    "word": indian_scale.group(2),
                    "scale": scale_v}
        return None
    char_count = re.fullmatch(
        r"(?:character count|count characters in|how many "
        r"characters in)[:\s]+(.{1,300})", raw,
        flags=re.IGNORECASE)
    if char_count:
        return {"command": "char_count",
                "text": char_count.group(1).strip()}
    cgpa = re.fullmatch(
        r"(?:cgpa to percentage " + _num
        + r"|percentage to cgpa " + _num + r")", low)
    if cgpa:
        to_pct = cgpa.group(1) is not None
        value_v = float(cgpa.group(1) or cgpa.group(2))
        if (0 <= value_v <= 10 if to_pct
                else 0 <= value_v <= 100):
            return {"command": "cgpa_calc", "value": value_v,
                    "to_percent": to_pct}
        return None
    # FIX41-E2E: next demo-day labelled asks fell through to
    # the model — bare unit spans, chained plus/minus, HCF
    # without "and", bare "7 table", rectangle sides without
    # labels, EMI "for loan ... rate ... N months" (only
    # "emi loan X at Y for Z" worked), time from distance/
    # speed without units, price-with-GST / GST-included
    # (reverse), tip-on-bill, monthly-salary-annual, petrol
    # litres x rate, mileage from distance/fuel, age from a
    # named/DD-MM-YYYY birth date, marks-percentage label
    # first, offer price, ratio/fraction simplify suffix,
    # fraction<->percent, decimal->percent, bare "2 power
    # 10", temperature "100 f to c", rupees<->paise, pick a
    # number, hello-sangam/your-name, pass-marks percent-of,
    # word number "five hundred in numbers". Strict whole-
    # message grammar; look-alikes ("emi in my life story",
    # "gst in india essay", "table for dinner") fall through.
    if low in ("hello sangam", "hi sangam", "hey sangam",
               "namaste sangam"):
        return {"command": "greeting", "kind": "hello"}
    if low in ("your name", "sangam name"):
        return {"command": "greeting", "kind": "identity"}
    unit_bare = re.fullmatch(
        r"(seconds?|minutes?|hours?|days?|weeks?|months?) in an? "
        r"(minute|hour|day|week|month|year)", low)
    if unit_bare:
        return {"command": "unit_span",
                "small": unit_bare.group(1).rstrip("s"),
                "big": unit_bare.group(2)}
    chain = re.fullmatch(
        r"-?[\d,]+(?:\.\d+)?(?: (?:plus|minus) "
        r"-?[\d,]+(?:\.\d+)?){2,9}", low)
    if chain:
        expr = re.sub(r"\s+(plus|minus)\s+",
                      lambda m: "+" if m.group(1) == "plus"
                      else "-", low).replace(",", "")
        return {"command": "calculate",
                "expression": re.sub(r"(\d+(?:\.\d+)?)",
                                     r"(\1)", expr)}
    hcf_bare = re.fullmatch(r"(gcd|hcf|lcm) of (\d{1,9}) (\d{1,9})",
                            low)
    if hcf_bare:
        return {"command": "gcd_lcm",
                "kind": "lcm" if hcf_bare.group(1) == "lcm"
                else "gcd",
                "a": int(hcf_bare.group(2)),
                "b": int(hcf_bare.group(3))}
    table_bare = re.fullmatch(r"(\d{1,3}) table|table (\d{1,3})",
                              low)
    if table_bare:
        return {"command": "times_table",
                "value": int(table_bare.group(1)
                             or table_bare.group(2))}
    rect_bare = re.fullmatch(
        r"(area|perimeter) of (?:a )?rectangle " + _num + r" "
        + _num, low)
    if rect_bare and all(
            0 < float(v) <= 10**6 for v in rect_bare.groups()[1:]):
        return {"command": "geometry",
                "kind": rect_bare.group(1) + "_rectangle",
                "a": float(rect_bare.group(2)),
                "b": float(rect_bare.group(3))}
    emi_loan = re.fullmatch(
        r"(?:monthly )?emi (?:for )?(?:a )?loan (?:of )?" + _amt
        + r"(?: rupees)? (?:at|rate) " + _num
        + r"\s*(?:%|percent)? (?:for )?" + _num
        + r"\s*(years?|months?)", low)
    if emi_loan:
        principal = float(emi_loan.group(1).replace(",", ""))
        rate, span = float(emi_loan.group(2)), float(emi_loan.group(3))
        months = span * 12 if emi_loan.group(4).startswith("year") \
            else span
        if 0 < principal <= 10**9 and 0 <= rate <= 100 \
                and 1 <= months <= 600 and months == int(months):
            return {"command": "emi_calc", "principal": principal,
                    "rate": rate, "months": int(months)}
        return None
    sdt_bare = re.fullmatch(
        r"(speed|distance|time) (?:distance|speed|time) " + _amt
        + r"(?:\s*(?:km|kmph|km/h|hours?))? "
        r"(?:distance|speed|time) " + _amt
        + r"(?:\s*(?:km|kmph|km/h|hours?))?", low)
    if sdt_bare:
        vals = [float(x.replace(",", ""))
                for x in sdt_bare.groups()[1:]]
        if all(v > 0 for v in vals):
            return {"command": "sdt_calc",
                    "kind": sdt_bare.group(1),
                    "a": vals[0], "b": vals[1]}
        return None
    gst_price = re.fullmatch(
        r"(?:price with gst " + _amt + r" " + _num
        + r"\s*(?:%|percent)|gst included " + _amt + r" at "
        + _num + r"\s*(?:%|percent))", low)
    if gst_price:
        included = gst_price.group(3) is not None
        vals = [x for x in gst_price.groups() if x is not None]
        amount = float(vals[0].replace(",", ""))
        rate = float(vals[1])
        if 0 <= rate <= 100 and 0 < amount <= 10**9:
            return {"command": "gst_reverse" if included
                    else "gst_calc",
                    "rate": rate, "amount": amount}
        return None
    tip_bill = re.fullmatch(
        _num + r"\s*(?:%|percent) tip on (?:bill )?" + _amt, low)
    if tip_bill:
        return {"command": "calculate",
                "expression": f"({tip_bill.group(1)}/100)*"
                              f"({tip_bill.group(2).replace(',', '')})"}
    salary_bare = re.fullmatch(
        r"(?:monthly salary " + _amt + r" (?:annual|yearly)"
        r"|" + _amt + r" monthly in (?:yearly|annual)"
        r"|annual salary " + _amt + r" monthly"
        r"|" + _amt + r" (?:yearly|annual) in monthly)", low)
    if salary_bare:
        groups = salary_bare.groups()
        vals = [float(x.replace(",", ""))
                for x in groups if x is not None]
        to_monthly = groups[2] is not None or groups[3] is not None
        if 0 < vals[0] <= 10**9:
            return {"command": "salary_calc", "amount": vals[0],
                    "to_monthly": to_monthly}
        return None
    petrol = re.fullmatch(
        r"(?:petrol|diesel|fuel) cost " + _amt
        + r"\s*(?:litres?|liters?|l) rate " + _amt
        + r"(?: per litre)?", low)
    if petrol:
        litres = float(petrol.group(1).replace(",", ""))
        rate = float(petrol.group(2).replace(",", ""))
        if 0 <= litres <= 10**6 and 0 <= rate <= 10**5:
            return {"command": "electricity_calc",
                    "units": litres, "rate": rate,
                    "fuel": True}
        return None
    mileage = re.fullmatch(
        r"(?:mileage distance " + _amt
        + r"(?:\s*km)? fuel " + _amt + r"\s*(?:litres?|liters?|l)"
        r"|fuel average " + _amt + r"\s*km " + _amt
        + r"\s*(?:litres?|liters?|l))", low)
    if mileage:
        vals = [float(x.replace(",", ""))
                for x in mileage.groups() if x is not None]
        if 0 < vals[0] <= 10**7 and 0 < vals[1] <= 10**6:
            return {"command": "mileage_calc",
                    "distance": vals[0], "fuel": vals[1]}
        return None
    _months41 = ("january", "february", "march", "april", "may",
                 "june", "july", "august", "september", "october",
                 "november", "december")
    age_named = re.fullmatch(
        r"(?:age from date of birth|date of birth|age born on) "
        r"(\d{1,2}) (" + "|".join(_months41) + r") (\d{4})", low)
    if age_named:
        month_v = _months41.index(age_named.group(2)) + 1
        return {"command": "age_born",
                "date": f"{age_named.group(3)}-{month_v:02d}-"
                        f"{int(age_named.group(1)):02d}"}
    age_dmy = re.fullmatch(
        r"(?:age calculator|age from date of birth|"
        r"date of birth) (\d{1,2})[/-](\d{1,2})[/-](\d{4})", low)
    if age_dmy:
        return {"command": "age_born",
                "date": f"{age_dmy.group(3)}-"
                        f"{int(age_dmy.group(2)):02d}-"
                        f"{int(age_dmy.group(1)):02d}"}
    marks_label = re.fullmatch(
        r"(?:marks (?:percentage|percent)|percentage marks) "
        + _amt + r" out of " + _amt, low)
    if marks_label:
        got = float(marks_label.group(1).replace(",", ""))
        total = float(marks_label.group(2).replace(",", ""))
        if 0 <= got <= 10**6 and 0 < total <= 10**6:
            return {"command": "marks_percent",
                    "got": got, "total": total}
        return None
    offer = re.fullmatch(
        r"offer price mrp " + _amt + r" discount " + _num
        + r"\s*(?:%|percent)", low)
    if offer:
        mrp_v = offer.group(1).replace(",", "")
        return {"command": "calculate",
                "expression": f"({mrp_v})-(({offer.group(2)}/100)"
                              f"*({mrp_v}))"}
    ratio_suffix = re.fullmatch(
        r"ratio (\d{1,9}) (\d{1,9}) simplify", low)
    if ratio_suffix:
        return {"command": "ratio_calc",
                "a": int(ratio_suffix.group(1)),
                "b": int(ratio_suffix.group(2))}
    frac_suffix = re.fullmatch(
        r"(\d{1,9})/(\d{1,9}) simplify", low)
    if frac_suffix and int(frac_suffix.group(2)) != 0:
        return {"command": "fraction_calc", "kind": "simplify",
                "a": int(frac_suffix.group(1)),
                "b": int(frac_suffix.group(2))}
    frac_pct = re.fullmatch(
        r"(?:fraction to (?:percent|percentage) (\d{1,9})/(\d{1,9})"
        r"|(\d{1,9})/(\d{1,9}) in (?:percent|percentage))", low)
    if frac_pct:
        vals = [int(x) for x in frac_pct.groups() if x is not None]
        if vals[1] != 0:
            return {"command": "fraction_calc", "kind": "percent",
                    "a": vals[0], "b": vals[1]}
        return None
    dec_pct = re.fullmatch(
        r"(\d+(?:\.\d+)?) in (?:percent|percentage)", low)
    if dec_pct and float(dec_pct.group(1)) <= 100:
        return {"command": "calculate",
                "expression": f"({dec_pct.group(1)})*100"}
    pct_frac = re.fullmatch(
        _num + r"\s*(?:%|percent) (?:in|to) fraction", low)
    if pct_frac and float(pct_frac.group(1)) <= 10000:
        return {"command": "fraction_calc", "kind": "from_percent",
                "a": float(pct_frac.group(1)), "b": 100}
    power_bare = re.fullmatch(
        r"(?:what is |calculate )?(\d+(?:\.\d+)?) power "
        r"(\d{1,3})", low)
    if power_bare and float(power_bare.group(1)) <= 10**6:
        return {"command": "calculate",
                "expression": f"({power_bare.group(1)})**"
                              f"({power_bare.group(2)})"}
    temp_short = re.fullmatch(
        r"temperature (-?\d+(?:\.\d+)?)\s*([fc]) to ([fc])", low)
    if temp_short and temp_short.group(2) != temp_short.group(3):
        return {"command": "convert",
                "text": f"{temp_short.group(1)} "
                        f"{temp_short.group(2)} in "
                        f"{temp_short.group(3)}",
                "explicit": True}
    # P51B12-B: Hindi/Hinglish paise twins ("500 rupaye me
    # kitne paise", "500 रुपये में कितने पैसे होते हैं", "500
    # paise me kitne rupaye") fell through to the model while
    # the English forms answered instantly.
    paise = re.fullmatch(
        r"(?:how many paise in " + _amt + r" rupees?"
        r"|" + _amt + r" rupees? in paise"
        r"|" + _amt + r" (?:rupees?|rupaye|rupaya|rupaiya|rupya|rupay|रुपये|रुपए)"
        r" (?:me|mein|में) (?:kitne|कितने) (?:paise|पैसे)"
        r"(?: (?:hote hain|hote hai|hain|hai|होते हैं|हैं|है))?"
        r"|" + _amt + r" (?:paise|पैसे)"
        r" (?:me|mein|में) (?:kitne|कितने)"
        r" (?:rupees?|rupaye|rupaya|rupaiya|rupya|rupay|रुपये|रुपए)"
        r"(?: (?:hote hain|hote hai|hain|hai|होते हैं|हैं|है))?"
        r"|" + _amt + r" paise in rupees?)", low)
    if paise:
        groups = paise.groups()
        vals = [float(x.replace(",", ""))
                for x in groups if x is not None]
        return {"command": "paise_calc", "amount": vals[0],
                "to_rupees": groups[3] is not None
                or groups[4] is not None}
    # P51B78-B: bare kitne paise ask without "mein" ("100
    # paise kitne rupaye", "ek rupaya kitne paise", "सौ पैसे
    # कितने रुपये") fell through while the mein twin answered.
    paise_kitne = re.fullmatch(
        r"(.+?) (paise|पैसे|rupees?|rupaye|rupaya|rupaiya|rupya|rupay|"
        r"रुपये|रुपए|रुपया) (?:kitne|कितने) (paise|पैसे|"
        r"rupees?|rupaye|rupaya|rupaiya|rupya|rupay|रुपये|रुपए|रुपया)"
        r"(?: (?:hote hain|hote hai|hain|hai|होते हैं|हैं|है))?",
        low)
    if paise_kitne and (paise_kitne.group(2) in ("paise", "पैसे")) \
            != (paise_kitne.group(3) in ("paise", "पैसे")):
        amount = _number_value(paise_kitne.group(1))
        if amount is None:
            hindi = _hindi_number_phrase(
                paise_kitne.group(1).split())
            amount = _fmt_num(hindi) if hindi is not None else None
        if amount is not None:
            return {"command": "paise_calc",
                    "amount": float(amount),
                    "to_rupees": paise_kitne.group(2)
                    in ("paise", "पैसे")}
    pick_num = re.fullmatch(
        r"pick a number (?:between )?(-?\d+) (?:to|and) (-?\d+)",
        low)
    if pick_num:
        lo_n, hi_n = int(pick_num.group(1)), int(pick_num.group(2))
        if lo_n > hi_n:
            lo_n, hi_n = hi_n, lo_n
        if hi_n - lo_n <= 10**9:
            return {"command": "random_number",
                    "lo": lo_n, "hi": hi_n}
        return None
    pass_marks = re.fullmatch(
        r"pass marks " + _num + r"\s*(?:%|percent) of " + _amt,
        low)
    if pass_marks:
        return {"command": "calculate",
                "expression": f"({pass_marks.group(1)}/100)*"
                              f"({pass_marks.group(2).replace(',', '')})"}
    words_num = re.fullmatch(r"([a-z][a-z -]{1,60}?) in numbers",
                             low)
    if words_num:
        tokens = words_num.group(1).replace("-", " ").split()
        parsed = _word_number(tokens, 0)
        if parsed and parsed[1] == len(tokens) \
                and parsed[0] <= 999_999_999:
            return {"command": "words_number", "value": parsed[0]}
    if low in ("what needs me", "what needs my attention",
               "anything need me", "does anything need me",
               "what happened", "status digest",
               # FIX14-E2E: the spoken forms with a time word fell
               # through to the model ('what needs me today').
               "what needs me today", "what needs me now",
               "what needs my attention today",
               "anything need me today", "briefing",
               "morning briefing", "give me my briefing",
               "what is due today", "what's due today",
               # FIX16-E2E: Hindi briefing ask, same class.
               "mujhe briefing do", "briefing do",
               "aaj ki briefing do", "aaj kya karna hai",
               "आज की ब्रीफिंग दो", "आज क्या करना है",
               # FIX22-E2E: "give me briefing" (no "my") and
               # "aaj ka briefing" fell through to the model.
               "give me briefing", "give me a briefing",
               "aaj ka briefing", "aaj ki briefing",
               # FIX30-E2E: "brief me" / "today's briefing" /
               # "daily briefing" / "anything for me" fell through
               # — the shortest spoken briefing asks there are.
               "brief me", "brief me please", "today's briefing",
               "today briefing", "daily briefing", "daily brief",
               "anything for me",
               # FIX31-E2E: "anything urgent" / "any updates" are
               # the same two-way telling ask.
               "anything urgent", "any updates", "updates",
               "anything new",
               # FIX32-E2E: pending/overdue/today's-work asks are
               # the same two-way telling question.
               "what is pending", "pending tasks", "what is overdue",
               "overdue tasks", "today's tasks", "todays tasks",
               "tasks today", "reminders today",
               "my reminders today", "what do i have today"):
        return {"command": "what_needs_me"}
    if re.fullmatch(
            r"(turn (the )?volume (up|down)|volume (up|down)|"
            r"mute( the)? (volume|sound|computer)|"
            r"(play|pause|stop) (the )?(music|media|song)|"
            r"next (song|track)|lock (the )?(computer|screen|pc)|"
            r"(raise|lower|set) (the )?brightness.*)", low):
        return {"command": "os_unavailable"}

    # Arithmetic: only a bare expression after calculate/what is,
    # validated again by the exact calculator before answering.
    # FIX8-CHAT: a leading minus ('calculate -5 + 3') and the spoken
    # times sign ('what is 2 x 3') are ordinary arithmetic.
    # FIX10-CHAT: a leading bracket ('calculate (2+3)*4') is the
    # same arithmetic; it fell to the model (or nothing offline).
    spoken_calc = _parse_spoken_arithmetic(low)
    if spoken_calc:
        return spoken_calc
    hindi_calc = _parse_hindi_arithmetic(low)
    if hindi_calc:
        return hindi_calc
    square_root = _parse_square_root(low)
    if square_root:
        return square_root
    root_parts = _parse_root_and_parts(low)
    if root_parts:
        return root_parts
    logarithm = _parse_logarithm(low)
    if logarithm:
        return logarithm
    fresh_twins = _parse_fresh_twins(low)
    if fresh_twins:
        return fresh_twins
    b100_twins = _parse_b100_twins(low)
    if b100_twins:
        return b100_twins
    b101_twins = _parse_b101_twins(low)
    if b101_twins:
        return b101_twins
    b104_twins = _parse_b104_twins(low)
    if b104_twins:
        return b104_twins
    b105_twins = _parse_b105_twins(low)
    if b105_twins:
        return b105_twins
    b106_twins = _parse_b106_twins(low)
    if b106_twins:
        return b106_twins
    b107_twins = _parse_b107_twins(low)
    if b107_twins:
        return b107_twins
    b108_twins = _parse_b108_twins(low)
    if b108_twins:
        return b108_twins
    b109_twins = _parse_b109_twins(low)
    if b109_twins:
        return b109_twins
    b110_twins = _parse_b110_twins(low)
    if b110_twins:
        return b110_twins
    b111_twins = _parse_b111_twins(low)
    if b111_twins:
        return b111_twins
    b112_twins = _parse_b112_twins(low)
    if b112_twins:
        return b112_twins
    b113_twins = _parse_b113_twins(low)
    if b113_twins:
        return b113_twins
    b114_twins = _parse_b114_twins(low)
    if b114_twins:
        return b114_twins
    b115_twins = _parse_b115_twins(low)
    if b115_twins:
        return b115_twins
    b116_twins = _parse_b116_twins(low)
    if b116_twins:
        return b116_twins
    b118_twins = _parse_b118_twins(low)
    if b118_twins:
        return b118_twins
    b120_twins = _parse_b120_twins(low)
    if b120_twins:
        return b120_twins
    b121_twins = _parse_b121_twins(low)
    if b121_twins:
        return b121_twins
    b123_twins = _parse_b123_twins(low)
    if b123_twins:
        return b123_twins
    b124_twins = _parse_b124_twins(low)
    if b124_twins:
        return b124_twins
    b125_twins = _parse_b125_twins(low)
    if b125_twins:
        return b125_twins
    b126_twins = _parse_b126_twins(low)
    if b126_twins:
        return b126_twins
    b127_twins = _parse_b127_twins(low)
    if b127_twins:
        return b127_twins
    convert = _parse_convert(low)
    if convert:
        return convert
    match = re.fullmatch(
        r"(?:calculate|compute|what is|what's)\s+"
        r"(-?(?:[0-9]|\()[0-9,.+*/() %x×\-]*)", low)
    if match and re.search(r"[+*/%x×\-]", match.group(1)[1:]):
        # FIX13-CHAT: "calculate 1,000 + 500" fell to the model;
        # the spoken-percent form already accepted comma amounts.
        expression = re.sub(r"(?<=\d),(?=\d)", "",
                            match.group(1).strip())
        expression = re.sub(r"(?<=\d)\s*/-(?![0-9.])", "",
                            expression)
        expression = re.sub(r"(?<=\d)\s*[x×]\s*(?=\d)", "*",
                            expression)
        return {"command": "calculate", "expression": expression}

    # FIX32-E2E: a bare sum typed alone ("2+2", "17 * 6",
    # "(2+3)*4") fell through to the model — the most basic
    # calculator ask there is. Digits/operators only, a real
    # operator required, ISO dates excluded whole.
    # P51B6-B: Hinglish sum tails/verbs fell through while the
    # bare sum worked ("2+2 kitna hota hai", "5 guna 4",
    # "100 ko 4 se bhaag do", "jod karo 2 aur 3"). Strict
    # whole-message shapes; division by literal zero refuses.
    hinglish_sum = re.fullmatch(
        # P51B8-B: "5 jama 3" fell through while "10 ghata 4"
        # worked — jama is the same spoken plus as jod.
        r"(\d+(?:\.\d+)?)\s+(guna|bhaag|jod|jama|ghata)\s+"
        r"(\d+(?:\.\d+)?)(?:\s+kitna(?: hota hai| hai)?)?", low)
    if hinglish_sum:
        op = {"guna": "*", "bhaag": "/", "jod": "+", "jama": "+",
              "ghata": "-"}[hinglish_sum.group(2)]
        if op == "/" and float(hinglish_sum.group(3)) == 0:
            return None
        return {"command": "calculate",
                "expression": f"{hinglish_sum.group(1)}{op}"
                              f"{hinglish_sum.group(3)}"}
    hinglish_div = re.fullmatch(
        r"(\d+(?:\.\d+)?)\s+ko\s+(\d+(?:\.\d+)?)\s+se\s+"
        r"(?:bhaag|divide)(?:\s+(?:do|karo|kar do))?", low)
    if hinglish_div:
        if float(hinglish_div.group(2)) == 0:
            return None
        return {"command": "calculate",
                "expression": f"{hinglish_div.group(1)}/"
                              f"{hinglish_div.group(2)}"}
    hinglish_verb = re.fullmatch(
        r"(jod|ghata|guna|bhaag)\s+(?:karo|kar do)\s+"
        r"(\d+(?:\.\d+)?)\s+(?:aur|and)\s+(\d+(?:\.\d+)?)", low)
    if hinglish_verb:
        op = {"guna": "*", "bhaag": "/", "jod": "+",
              "ghata": "-"}[hinglish_verb.group(1)]
        if op == "/" and float(hinglish_verb.group(3)) == 0:
            return None
        return {"command": "calculate",
                "expression": f"{hinglish_verb.group(2)}{op}"
                              f"{hinglish_verb.group(3)}"}
    din_offset = re.fullmatch(
        r"(?:aaj se\s+)?(\d{1,4})\s+din\s+(baad|pehle|pahle)"
        r"(?:\s+kya\s+(?:date|tareekh|tarikh)(?:\s+(?:hogi|thi|hai))?)?"
        r"|(\d{1,4})\s+din\s+(baad|pehle|pahle)\s+"
        r"(?:kya\s+)?(?:date|tareekh|tarikh)(?:\s+(?:hogi|thi|hai))?",
        low)
    if din_offset:
        count = int(din_offset.group(1) or din_offset.group(3))
        direction = din_offset.group(2) or din_offset.group(4)
        if 1 <= count <= 3660:
            return {"command": "relative_date",
                    "days": count if direction == "baad" else -count}
        return None
    # FIX33-E2E: the FIX32 bare-sum shape also hijacked
    # incomplete sums ("12 x", "12 +") and zero-denominator
    # fractions ("1/0 + 1/3") that FIX27 pins say must fall
    # through — a bare sum must end in a digit/bracket and
    # never divide by a literal zero.
    # P51B6-B: "2+2 kitna hota hai" / "2+2 calculate karo" /
    # "2+2=" are the same bare sum with a spoken tail.
    low_sum = re.sub(
        r"\s*(?:kitna(?: hota hai| hai| hoga)?|calculate karo|"
        r"calculate kar do|batao|=)$", "", low)
    low_sum = re.sub(r"(?<=\d)\s*/-(?![0-9.])", "", low_sum)
    if (re.fullmatch(r"-?\(?[0-9][0-9,.+*/() %x×\-]*", low_sum)
            and re.search(r"[+*/%x×]", low_sum)
            and re.search(r"[0-9)]$", low_sum)
            and not re.search(r"/\s*0(?![0-9.])", low_sum)) or (
            re.fullmatch(r"-?[0-9][0-9,. ()]*-[0-9][0-9,. ()]*", low_sum)
            and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", low_sum)):
        expression = re.sub(r"(?<=[0-9]),(?=[0-9])", "",
                            low_sum.strip().rstrip("="))
        expression = re.sub(r"(?<=[0-9])\s*[x×]\s*(?=[0-9])", "*",
                            expression)
        return {"command": "calculate", "expression": expression}

    # Note: keep the user's own words/case for the saved text.
    match = re.match(
        # FIX23-E2E: "add a note buy milk" fell through.
        # P51B6-B: "note likho: …" saved "likho: …" as the
        # note text; "नोट लिखो …" fell through entirely.
        # P51B8-B: "note banao …" saved "banao …" as the note
        # text and "नोट बनाओ …" fell through — banao/बनाओ is
        # the same make-a-note verb as likho/लिखो.
        r"(note likho|note karo|note kar do|note banao|"
        r"नोट लिखो|नोट करो|नोट बनाओ|"
        r"note|make a note|take a note|take note|create a note|"
        # FIX26-E2E: "add note …" / "create note …" (no "a") fell
        # through while "add task"/"add goal" worked bare.
        r"save a note|save note|add a note|add note|create note|"
        r"new note|"
        r"make note|note that|remember that|remember(?=\s+(?:my|i)\s))"
        r"(?:\s+saying|\s+that)?([:\s]+)(.+)$",
        raw, flags=re.IGNORECASE)
    if match and match.group(3).strip(" ."):
        text = match.group(3).strip()
        # FIX6-JARVIS: "create a note about cats" saved a note
        # whose text was "about cats". The filler goes, unless a
        # colon made the words verbatim ("note: about cats").
        if ":" not in match.group(2) and "note" in match.group(1).lower():
            # FIX8-CHAT: 'note down …' / 'make a note of …' saved
            # the filler as the note text ('down buy milk').
            # FIX11-CHAT: "note down that buy milk" / "make a note
            # saying that …" saved the conjunction as note text.
            compound = re.match(
                r"(?:down|of|saying)[:\s]+that[:\s]+(.+)$",
                text, flags=re.IGNORECASE)
            filler = re.match(
                # FIX9-JARVIS: "note down: buy milk" saved
                # "down: buy milk" (colon after the filler).
                r"(?:about|on|regarding|down|of)[:\s]+(.+)$",
                              text, flags=re.IGNORECASE)
            if compound:
                text = compound.group(1).strip()
            elif filler:
                text = filler.group(1).strip()
            elif re.search(r"\bsaying\s+that\b", raw, re.IGNORECASE) \
                    and text.lower().startswith("that "):
                text = text[5:].strip()
        # FIX10-CHAT: 'note that' / 'note down' / 'note saying'
        # saved the filler word itself as the note.
        # P51B110-B: "note wala note delete karo sangam"
        # saved a note titled with the management order —
        # deleting a note is not creating one; routes onward.
        # P51B111-B: "note wala note badal do sangam" still
        # saved a note (badal/do not in the guard).
        # P51B112-B: saaf/pura/rok/aage-badhao same hijack.
        # P51B113-B: theek/copy same hijack.
        # P51B114-B: sudharo/archive/pin/share/bhejo/
        # dikhao/khatam/complete/rename/print same.
        # P51B115-B: lock/unlock/duplicate/export/
        # download/tag/star/favourite/merge/backup same.
        # P51B116-B: restore/hide/move/sort/upload/
        # import/sync/unpin/unarchive/kholo same.
        # P51B118-B: convert/translate/summarize/
        # schedule/snooze/postpone/forward/highlight/
        # bold/format same.
        # P51B120-B: italic/underline/colour/checklist/
        # pdf/email/whatsapp/undo/redo/publish/repeat/
        # assign same.
        # P51B121-B: bookmark/flag/mute/attach/link/
        # comment/approve/reject/encrypt/compress same.
        # P51B123-B: decrypt/unzip/scan/sign/verify/
        # preview/clone/label/categorize/prioritize same.
        # P51B124-B: extract/watermark/redact/annotate/
        # transcribe/proofread/rotate/crop/resize/split/
        # reschedule/escalate/defer/activate/deactivate/
        # silence same.
        # P51B125-B: strikethrough/indent/outdent/
        # spellcheck/paraphrase/expand/shorten/justify/
        # align/capitalize/ring/vibrate/flash/popup/
        # notify/trigger same.
        # P51B126-B: superscript/subscript/footnote/
        # header/footer/bullet/numbering/spacing/
        # margins/columns/chime/buzz/beep/glow/wake/
        # ping same.
        # P51B127-B: kerning/leading/tabstop/gridlines/
        # pagenumber/wordcount/zoom/lineheight/paragraph/
        # table/tone/sound/banner/badge/alert/volume same.
        if re.fullmatch(
                r"wal[ai] .+ (?:delete|band|hatao|mitao|badal|badlo|edit|saaf|pura|rok|aage badhao|theek|copy|sudharo|archive|pin|share|bhejo|dikhao|khatam|complete|rename|print|lock|unlock|duplicate|export|download|tag|star|favourite|favorite|merge|backup|restore|hide|move|sort|upload|import|sync|unpin|unarchive|kholo|convert|translate|summarize|schedule|snooze|postpone|forward|highlight|bold|format|italic|underline|colour|color|checklist|pdf|email|whatsapp|undo|redo|publish|repeat|assign|bookmark|flag|mute|attach|link|comment|approve|reject|encrypt|compress|decrypt|unzip|scan|sign|verify|preview|clone|label|categorize|prioritize|extract|watermark|redact|annotate|transcribe|proofread|rotate|crop|resize|split|reschedule|escalate|defer|activate|deactivate|silence|strikethrough|indent|outdent|spellcheck|paraphrase|expand|shorten|justify|align|capitalize|ring|vibrate|flash|popup|notify|trigger|superscript|subscript|footnote|header|footer|bullet|numbering|spacing|margins|columns|chime|buzz|beep|glow|wake|ping|kerning|leading|tabstop|gridlines|pagenumber|wordcount|zoom|lineheight|paragraph|table|tone|sound|banner|badge|alert|volume)"
                r"(?: karo| do)?(?: sangam)?", text.lower()):
            return None
        if ":" not in match.group(2) and text.strip(" .:").lower() in (
                "that", "down", "saying", "about", "on", "regarding",
                # P51B8-B: bare "note banao" saved a note titled
                # "banao" — the verb alone is not note text.
                "of", "banao", "likho", "karo", "बनाओ", "लिखो",
                "करो"):
            return None
        return {"command": "note", "text": text[:2000]}

    # FIX24-E2E: "add task buy milk" / "create a task to buy
    # milk" fell through — a no-model user could note/remind but
    # not task, though tasks are a first-class surface.
    # FIX31-E2E: "new task buy milk" / "task: buy milk" fell
    # through while "add task" worked. Colon form only for the
    # bare noun, so "task forces are..." still falls through.
    # FIX44-B: "todo buy milk" / "add todo buy milk" fell
    # through while "add task" worked — todo is the same ask.
    match = re.match(
        r"(?:add|create|make|new)(?: a)? (?:task|todo)(?: to)?"
        r"[:\s]+(.+)$"
        r"|(?:task|todo):\s*(.+)$"
        r"|todo\s+(.+)$",
        raw, flags=re.IGNORECASE)
    _todo_title = (match.group(1) or match.group(2)
                   or match.group(3) or "") if match else ""
    if match and _todo_title.strip(" .") and not (
            match.group(3) and re.match(
                r"(?:list|app)\b",
                _todo_title.strip(" .").lower())):
        return {"command": "task",
                "title": (match.group(1) or match.group(2)
                          or match.group(3)).strip()[:200]}

    # FIX25-E2E: "add goal learn piano" fell through — goals are
    # a first-class surface like tasks (FIX24), same spoken floor.
    match = re.match(
        r"(?:add|create|make|set|new)(?: a)? goal(?: to)?[:\s]+(.+)$"
        r"|goal:\s*(.+)$",
        raw, flags=re.IGNORECASE)
    if match and (match.group(1) or match.group(2) or "").strip(" ."):
        return {"command": "goal",
                "title": (match.group(1) or match.group(2))
                .strip()[:200]}

    # FIX25-E2E: "set alarm for 7 am" / "wake me at 7" fell
    # through — an alarm is a reminder at a clock time, the most
    # ordinary voice ask there is. Bare hour means morning (the
    # reply states the exact due day/time, and undo removes it).
    # FIX43-B: "wake me up tomorrow at 7 am" / "set alarm
    # tomorrow at 7" / "wake me at 7 am tomorrow" fell through
    # while the same alarm without "tomorrow" worked.
    match = re.match(
        r"(?:set (?:an? )?alarm|alarm|wake me(?: up)?)"
        r"(?:\s+(tomorrow))?(?:\s+(?:for|at))?\s+"
        r"(\d{1,2})(?::(\d{2}))?\s*"
        r"(am|pm|a\.m\.|p\.m\.)?(?:\s+(tomorrow))?"
        r"(?:\s+to\s+(.+))?$",
        raw, flags=re.IGNORECASE)
    if match:
        hour = int(match.group(2))
        minute = int(match.group(3) or 0)
        meridiem = (match.group(4) or "").lower().replace(".", "")
        if minute > 59 or hour > 23 or (meridiem and not 1 <= hour <= 12):
            return None
        if meridiem == "pm" and hour != 12:
            hour += 12
        elif meridiem == "am" and hour == 12:
            hour = 0
        title = (match.group(6) or "").strip(" .") or (
            "Wake up" if low.startswith("wake") else "Alarm")
        due = ({"kind": "day_at", "day": "tomorrow",
                "hour": hour, "minute": minute}
               if match.group(1) or match.group(5)
               else {"kind": "next_at", "hour": hour,
                     "minute": minute})
        return {"command": "reminder", "title": title[:200],
                "due": due}

    # FIX25-E2E: "show my tasks" / "list my reminders" fell
    # through — Sangam telling the customer their own work back
    # is the two-way floor, no model needed.
    # FIX30-E2E: bare "my tasks" / "my reminders" fell through
    # while "show my tasks" worked — the possessive alone is the
    # whole ask. "my tasks are hard" still falls through.
    # FIX31-E2E: "open my tasks" / "open my goals" fell through
    # (no such surface id; reading the list back is the ask), and
    # "my calendar" / "what's on my calendar today" fell through
    # while "show my calendar" opened it and bare "my tasks"
    # worked (FIX30). Look-alikes still fall through.
    # FIX32-E2E: "my schedule" / "events today" / "my documents"
    # / "my workflows" / "my chats" fell through while "my
    # calendar"/"my tasks" worked — same possessive ask.
    if low in ("my schedule", "schedule today",
               "what is my schedule today",
               "what's my schedule today", "events today",
               "my events", "show my events", "calendar today",
               "what events today", "what events are today"):
        return {"command": "open_surface",
                "surface_id": "work.calendar"}
    _my_surface = re.fullmatch(
        r"(?:(?:show|list|open)(?: me)?(?: my)?|my)\s+"
        r"(documents|workflows|automations|chats)", low)
    if _my_surface:
        return {"command": "open_surface", "surface_id": {
            "documents": "create.documents",
            "workflows": "work.workflows",
            "automations": "work.automations",
            "chats": "chat"}[_my_surface.group(1)]}
    if low in ("my calendar", "what's on my calendar",
               "what is on my calendar",
               "what's on my calendar today",
               "what is on my calendar today",
               "what's on today", "what is on today"):
        return {"command": "open_surface",
                "surface_id": "work.calendar"}
    match = re.fullmatch(
        r"(?:(?:could you |can you )?(?:show|list|tell me|what are|open)(?: me)?(?: my)?|my)"
        r"\s+(tasks|reminders|goals|notes)", low)
    if match:
        return {"command": "list_mine", "kind": match.group(1)}

    # FIX31-E2E: "set a reminder for 5 pm to call home" fell
    # through while "remind me at 5 pm to call" worked — the
    # alarm/timer verb form applied to reminders.
    match = re.match(
        r"(?:set|create|add|make|new)(?: a)? reminder"
        r"(?: for)?[:\s]+(.+)$", raw, flags=re.IGNORECASE)
    if match and match.group(1).strip(" ."):
        rest = match.group(1).strip()
        clock = re.match(
            r"(\d{1,2}(?::\d{2})?\s*(?:am|pm))\s+to\s+(.+)$",
            rest, flags=re.IGNORECASE)
        if clock:
            rest = f"at {clock.group(1)} to {clock.group(2)}"
        elif rest.lower().startswith("to "):
            rest = rest[3:].strip()
        if rest.strip(" ."):
            return _parse_reminder(rest)
        return None

    # FIX32-E2E: "reminder: call home" / "reminder call home at
    # 5 pm" / "reminder at 5 pm call home" fell through while
    # "set a reminder…" worked — the bare noun form tasks/goals
    # already had (FIX31). Plural/chat forms still fall through.
    match = re.match(r"reminder[:\s]+(.+)$", raw,
                     flags=re.IGNORECASE)
    if match and match.group(1).strip(" ."):
        rest = match.group(1).strip()
        if rest.lower().split()[0] in ("app", "is", "are", "was"):
            return None
        # P51B108-B: "reminder kitne baje hai mera" created a
        # due-less reminder titled with the question — a
        # question about a reminder is not a create order;
        # it routes onward (which reminder is unstated).
        # P51B110-B: "reminder wala reminder band karo"
        # created a due-less reminder titled with the
        # management order; routes onward, creates nothing.
        if re.fullmatch(
                r"wal[ai] .+ (?:delete|band|hatao|mitao|badal|badlo|edit|saaf|pura|rok|aage badhao|theek|copy|sudharo|archive|pin|share|bhejo|dikhao|khatam|complete|rename|print|lock|unlock|duplicate|export|download|tag|star|favourite|favorite|merge|backup|restore|hide|move|sort|upload|import|sync|unpin|unarchive|kholo|convert|translate|summarize|schedule|snooze|postpone|forward|highlight|bold|format|italic|underline|colour|color|checklist|pdf|email|whatsapp|undo|redo|publish|repeat|assign|bookmark|flag|mute|attach|link|comment|approve|reject|encrypt|compress|decrypt|unzip|scan|sign|verify|preview|clone|label|categorize|prioritize|extract|watermark|redact|annotate|transcribe|proofread|rotate|crop|resize|split|reschedule|escalate|defer|activate|deactivate|silence|strikethrough|indent|outdent|spellcheck|paraphrase|expand|shorten|justify|align|capitalize|ring|vibrate|flash|popup|notify|trigger|superscript|subscript|footnote|header|footer|bullet|numbering|spacing|margins|columns|chime|buzz|beep|glow|wake|ping|kerning|leading|tabstop|gridlines|pagenumber|wordcount|zoom|lineheight|paragraph|table|tone|sound|banner|badge|alert|volume)"
                r"(?: karo| do)?(?: sangam)?", rest.lower()):
            return None
        if re.fullmatch(
                r"(?:kitne baje|kab|kya|kaun sa|konsa)"
                r"(?: hai| hoga)?(?: mera| meri)?"
                r"|mera(?: kitne baje| kab)(?: hai)?",
                rest.lower()):
            return None
        clock = re.match(
            r"at\s+(\d{1,2}(?::\d{2})?\s*(?:am|pm))\s+(.+)$",
            rest, flags=re.IGNORECASE)
        if clock and not clock.group(2).lower().startswith("to "):
            rest = f"at {clock.group(1)} to {clock.group(2)}"
        elif rest.lower().startswith("to "):
            # FIX43-B: "reminder to call home at 5 pm" saved
            # the title "to call home".
            rest = rest[3:].strip()
        # P51B10-B: "reminder lagao/banao kal subah 7 baje
        # dawai leni hai" saved a due-less reminder titled
        # "lagao kal subah 7 baje dawai leni hai" — the verb
        # is grammar, and the stated day/clock is the due
        # time, exactly as in the yaad-dilao forms below.
        verb = re.match(
            r"(?:lagao|laga\s+do|banao|set\s+karo)[:\s]+(.+)$",
            rest, flags=re.IGNORECASE)
        if verb:
            rest = verb.group(1).strip()
            hinglish = re.match(
                r"(?:(kal|aaj|parso)\s+)?"
                r"(?:(subah|shaam|sham|raat|dopahar)\s+)?"
                r"(\d{1,2})(?::(\d{2}))?\s+baje[:\s]+(.+)$",
                rest, flags=re.IGNORECASE)
            if hinglish and hinglish.group(5).strip(" ."):
                day_word = (hinglish.group(1) or "").lower()
                part = (hinglish.group(2) or "").lower()
                hour = int(hinglish.group(3))
                minute = hinglish.group(4)
                if 1 <= hour <= 12 and (
                        minute is None or int(minute) <= 59):
                    meridiem = "am" if part in ("", "subah") \
                        else "pm"
                    clock_text = f"{hour}:{minute} {meridiem}" \
                        if minute else f"{hour} {meridiem}"
                    title = hinglish.group(5).strip()
                    if day_word == "parso":
                        hour24 = hour % 12 + (
                            12 if meridiem == "pm" else 0)
                        return {"command": "reminder",
                                "title": title,
                                "due": {"kind": "in_days_at",
                                        "days": 2, "hour": hour24,
                                        "minute": int(minute or 0)}}
                    day = "tomorrow " if day_word == "kal" else ""
                    return _parse_reminder(
                        f"{title} {day}at {clock_text}")
                return None
            if not rest.strip(" ."):
                return None
        return _parse_reminder(rest)

    # P51B6-B: Hinglish reminder ("kal subah 7 baje yaad
    # dilana dawai leni hai") fell through while its English
    # twin worked. Translate the stated day/clock to the
    # canonical grammar; title stays the user's words.
    # P51B96-B: relative Hinglish reminders fell through —
    # "2 ghante baad yaad dilana paani peena hai", "yaad
    # dilao 10 minute baad call", "mujhe do ghante baad yaad
    # dilana dawai", "aadhe ghante baad yaad dilana dawai" —
    # and day-only "kal yaad dilana dawai", while the English
    # in-N / tomorrow twins answered. Stated span only.
    baad_rem = re.match(
        r"(?:mujhe\s+)?(.+?)\s+"
        r"(minute|minutes|min|ghante|ghanta|hours?|din|days?)"
        r"\s+(?:baad|mein|me)\s+(?:mujhe\s+)?yaad\s+"
        r"(?:dilana|dilao|dila\s+dena|dila\s+do)[:\s]+(.+)$",
        raw, flags=re.IGNORECASE) or re.match(
        r"(?:mujhe\s+)?yaad\s+"
        r"(?:dilana|dilao|dila\s+dena|dila\s+do)[:\s]+(.+?)\s+"
        r"(minute|minutes|min|ghante|ghanta|hours?|din|days?)"
        r"\s+(?:baad|mein|me)[:\s]+(.+)$", raw, flags=re.IGNORECASE)
    if baad_rem and baad_rem.group(3).strip(" ."):
        _span96 = baad_rem.group(1).strip().lower()
        _value96 = (0.5 if _span96 in ("aadha", "aadhe")
                    else None)
        if _value96 is None:
            _num96 = _number_value(_span96)
            if _num96 is None:
                _hindi96 = _hindi_number_phrase(_span96.split())
                _num96 = (_fmt_num(_hindi96)
                          if _hindi96 is not None else None)
            _value96 = float(_num96) if _num96 is not None \
                else None
        if _value96 is not None and 0 < _value96 <= 100000:
            _unit96 = baad_rem.group(2).lower()
            _mult96 = (1 if _unit96.startswith(("minute", "min"))
                       else 60 if _unit96.startswith(
                           ("ghant", "hour")) else 1440)
            _minutes96 = int(round(_value96 * _mult96))
            if _minutes96 > 0:
                return {"command": "reminder",
                        "title": baad_rem.group(3).strip(),
                        "due": {"kind": "in_minutes",
                                "minutes": _minutes96}}
        return None
    day_yaad96 = re.match(
        r"(?:mujhe\s+)?(kal|parso)\s+(?:mujhe\s+)?yaad\s+"
        r"(?:dilana|dilao|dila\s+dena|dila\s+do)[:\s]+(.+)$",
        raw, flags=re.IGNORECASE)
    if day_yaad96 and day_yaad96.group(2).strip(" ."):
        _title96 = day_yaad96.group(2).strip()
        if day_yaad96.group(1).lower() == "parso":
            return {"command": "reminder", "title": _title96,
                    "due": {"kind": "in_minutes",
                            "minutes": 2 * 1440}}
        return _parse_reminder(f"{_title96} tomorrow")
    # P51B101-B: bare day-part, no day ("subah yaad dilana
    # gym", b100 remainder) — next occurrence of that day
    # part, the same next_at rule "subah 7 baje yaad dilana"
    # already used with no day stated. Reply states the date.
    _bare_part101 = {"subah": 9, "dopahar": 15, "shaam": 18,
                     "sham": 18, "raat": 20}
    bare_daypart = re.match(
        r"(?:mujhe\s+)?(subah|shaam|sham|raat|dopahar)"
        r"(?:\s+ko)?\s+(?:mujhe\s+)?yaad\s+"
        r"(?:dilana|dilao|dila\s+dena|dila\s+do)[:\s]+(.+)$",
        raw, flags=re.IGNORECASE) or re.match(
        r"(?:mujhe\s+)?yaad\s+"
        r"(?:dilana|dilao|dila\s+dena|dila\s+do)[:\s]+"
        r"(subah|shaam|sham|raat|dopahar)(?:\s+ko)?[:\s]+"
        r"(.+)$", raw, flags=re.IGNORECASE) or re.match(
        r"(?:mujhe\s+)?(subah|shaam|sham|raat|dopahar)"
        r"(?:\s+ko)?\s+(.+?)\s+yaad\s+"
        r"(?:dilana|dilao|dila\s+dena|dila\s+do)$",
        raw, flags=re.IGNORECASE)
    if bare_daypart and bare_daypart.group(2).strip(" .") \
            and not re.match(r"\d{1,2}(?::\d{2})?\s+baje\b",
                             bare_daypart.group(2).strip()):
        return {"command": "reminder",
                "title": bare_daypart.group(2).strip(),
                "due": {"kind": "next_at",
                        "hour": _bare_part101[
                            bare_daypart.group(1).lower()],
                        "minute": 0}}
    # P51B100-B: day-part with no clock ("kal subah yaad
    # dilana dawai", b99 remainder) — the English twin already
    # maps a day part to its plain hour (morning 9, afternoon
    # 3, evening 6, night 8; _parse_reminder), so translate to
    # that same grammar instead of routing onward. The reply
    # states the hour; no new convention is invented.
    _part100 = {"subah": "morning", "dopahar": "afternoon",
                "shaam": "evening", "sham": "evening",
                "raat": "night"}
    _day100 = {"kal": "tomorrow", "aaj": "today",
               "parso": None}
    daypart_rem = re.match(
        r"(?:mujhe\s+)?(kal|aaj|parso)\s+"
        r"(subah|shaam|sham|raat|dopahar)(?:\s+ko)?\s+"
        r"(?:mujhe\s+)?yaad\s+"
        r"(?:dilana|dilao|dila\s+dena|dila\s+do)[:\s]+(.+)$",
        raw, flags=re.IGNORECASE) or re.match(
        r"(?:mujhe\s+)?yaad\s+"
        r"(?:dilana|dilao|dila\s+dena|dila\s+do)[:\s]+"
        r"(kal|aaj|parso)\s+"
        r"(subah|shaam|sham|raat|dopahar)(?:\s+ko)?[:\s]+(.+)$",
        raw, flags=re.IGNORECASE) or re.match(
        r"(?:mujhe\s+)?(kal|aaj|parso)\s+"
        r"(subah|shaam|sham|raat|dopahar)(?:\s+ko)?\s+"
        r"(.+?)\s+yaad\s+"
        r"(?:dilana|dilao|dila\s+dena|dila\s+do)$",
        raw, flags=re.IGNORECASE)
    if daypart_rem and daypart_rem.group(3).strip(" .") \
            and not re.match(r"\d{1,2}(?::\d{2})?\s+baje\b",
                             daypart_rem.group(3).strip()):
        _day_word = daypart_rem.group(1).lower()
        _part_word = _part100[daypart_rem.group(2).lower()]
        _title100 = daypart_rem.group(3).strip()
        # P51B112-B: "...dawai leni hai sangam" kept the
        # address word in the reminder title.
        # P51B113-B: "...leni hai please" kept the polite
        # filler in the title, same root as sangam above.
        if len(_title100.split()) > 1:
            _title100 = re.sub(
                r"(?:\s+(?:sangam|please|bhai|yaar|dost|bhaiya|didi|sir|madam|uncle|aunty|mama|mami|chacha|chachi|tau|tai|bua|phupha|nana|nani))+$", "",
                _title100, flags=re.IGNORECASE).strip()
        _hour100 = {"morning": 9, "afternoon": 15,
                    "evening": 18, "night": 20}[_part_word]
        if _day_word == "parso":
            return {"command": "reminder", "title": _title100,
                    "due": {"kind": "in_days_at", "days": 2,
                            "hour": _hour100, "minute": 0}}
        return _parse_reminder(
            f"{_title100} {_day100[_day_word]} {_part_word}")
    # P51B96-B: "mujhe kal 5 baje yaad dilana call karna
    # hai" and "kal 5 baje mujhe yaad dilana call" fell
    # through while the mujhe-less twin answered — mujhe is
    # grammar in either seat, as the Hindi-script twin has.
    hinglish_rem = re.match(
        r"(?:mujhe\s+)?(?:(kal|aaj|parso)\s+)?"
        r"(?:(subah|shaam|sham|raat|dopahar)\s+)?"
        r"(\d{1,2})(?::(\d{2}))?\s+baje\s+(?:mujhe\s+)?"
        r"(?:yaad\s+(?:dilana|dilao|dila\s+dena|dila\s+do)|"
        r"reminder\s+(?:lagao|laga\s+do|set\s+karo))[:\s]+(.+)$",
        raw, flags=re.IGNORECASE)
    if hinglish_rem and hinglish_rem.group(5).strip(" ."):
        day_word = (hinglish_rem.group(1) or "").lower()
        part = (hinglish_rem.group(2) or "").lower()
        hour = int(hinglish_rem.group(3))
        minute = hinglish_rem.group(4)
        if 1 <= hour <= 12:
            meridiem = "am" if part in ("", "subah") else "pm"
            clock = f"{hour}:{minute} {meridiem}" if minute \
                else f"{hour} {meridiem}"
            if day_word == "parso":
                hour24 = hour % 12 + (12 if meridiem == "pm" else 0)
                return {"command": "reminder",
                        "title": hinglish_rem.group(5).strip(),
                        "due": {"kind": "in_days_at", "days": 2,
                                "hour": hour24,
                                "minute": int(minute or 0)}}
            day = {"kal": "tomorrow ", "aaj": ""}.get(day_word, "")
            return _parse_reminder(
                f"{hinglish_rem.group(5).strip()} {day}at {clock}")
        return None

    # P51B8-B: Hindi-script twin of the Hinglish reminder above
    # ("मुझे कल सुबह 7 बजे याद दिलाओ पानी पीना है") fell through
    # while "kal subah 7 baje yaad dilana …" worked. Same
    # translation; title stays the user's words, Devanagari
    # digits fold.
    hindi_rem = re.match(
        r"(?:मुझे\s+)?(?:(कल|आज|परसों)\s+)?"
        r"(?:(सुबह|शाम|रात|दोपहर)\s+)?"
        r"([0-9\u0966-\u096f]{1,2})"
        r"(?::([0-9\u0966-\u096f]{2}))?\s+बजे\s+"
        r"(?:मुझे\s+)?याद\s+(?:दिलाओ|दिलाना|दिला\s+देना|"
        r"दिला\s+दो)[:\s]+(.+)$",
        raw)
    if hindi_rem and hindi_rem.group(5).strip(" ।."):
        _fold = {0x0966 + i: str(i) for i in range(10)}
        day_word = hindi_rem.group(1) or ""
        part = hindi_rem.group(2) or ""
        hour = int(hindi_rem.group(3).translate(_fold))
        minute = (hindi_rem.group(4).translate(_fold)
                  if hindi_rem.group(4) else None)
        if 1 <= hour <= 12 and (minute is None
                                or int(minute) <= 59):
            meridiem = "am" if part in ("", "सुबह") else "pm"
            clock = f"{hour}:{minute} {meridiem}" if minute \
                else f"{hour} {meridiem}"
            title = hindi_rem.group(5).strip()
            if day_word == "परसों":
                hour24 = hour % 12 + (12 if meridiem == "pm" else 0)
                return {"command": "reminder", "title": title,
                        "due": {"kind": "in_days_at", "days": 2,
                                "hour": hour24,
                                "minute": int(minute or 0)}}
            day = {"कल": "tomorrow ", "आज": ""}.get(day_word, "")
            return _parse_reminder(f"{title} {day}at {clock}")
        return None

    # P51B9-B: verb-first reminder twins fell through —
    # "yaad dilao kal subah 7 baje paani peena hai" and
    # "मुझे याद दिलाओ कल सुबह 7 बजे पानी पीना है" (the
    # day/clock-first forms above worked). Same translation;
    # title stays the user's words, title-less still refuses.
    verb_rem = re.match(
        r"(?:yaad\s+(?:dilao|dilana|dila\s+dena|dila\s+do)|"
        r"मुझे\s+याद\s+(?:दिलाओ|दिलाना|दिला\s+देना|दिला\s+दो)|"
        r"याद\s+(?:दिलाओ|दिलाना|दिला\s+देना|दिला\s+दो))[:\s]+"
        r"(?:(kal|aaj|parso|कल|आज|परसों)\s+)?"
        r"(?:(subah|shaam|sham|raat|dopahar|सुबह|शाम|रात|दोपहर)\s+)?"
        r"([0-9\u0966-\u096f]{1,2})"
        r"(?::([0-9\u0966-\u096f]{2}))?\s+(?:baje|बजे)[:\s]+(.+)$",
        raw, flags=re.IGNORECASE)
    if verb_rem and verb_rem.group(5).strip(" ।."):
        _fold = {0x0966 + i: str(i) for i in range(10)}
        day_word = (verb_rem.group(1) or "").lower()
        part = (verb_rem.group(2) or "").lower()
        hour = int(verb_rem.group(3).translate(_fold))
        minute = (verb_rem.group(4).translate(_fold)
                  if verb_rem.group(4) else None)
        if 1 <= hour <= 12 and (minute is None
                                or int(minute) <= 59):
            meridiem = "am" if part in ("", "subah", "सुबह") else "pm"
            clock = f"{hour}:{minute} {meridiem}" if minute \
                else f"{hour} {meridiem}"
            title = verb_rem.group(5).strip()
            # P51B112-B: "...dawai leni hai sangam" kept the
            # address word in the reminder title.
            if len(title.split()) > 1:
                title = re.sub(
                    r"(?:\s+(?:sangam|please|bhai|yaar|dost|bhaiya|didi|sir|madam|uncle|aunty|mama|mami|chacha|chachi|tau|tai|bua|phupha|nana|nani))+$", "",
                    title, flags=re.IGNORECASE).strip()
            if day_word in ("parso", "परसों"):
                hour24 = hour % 12 + (12 if meridiem == "pm" else 0)
                return {"command": "reminder", "title": title,
                        "due": {"kind": "in_days_at", "days": 2,
                                "hour": hour24,
                                "minute": int(minute or 0)}}
            day = {"kal": "tomorrow ", "कल": "tomorrow "}.get(
                day_word, "")
            return _parse_reminder(f"{title} {day}at {clock}")
        return None

    # P51B10-B: title-final and Hindi-noun twins fell through
    # — "kal subah 7 baje dawai yaad dilana" (title between
    # clock and verb) and "रिमाइंडर लगाओ कल सुबह 7 बजे दवाई".
    # Same translation; title-less still refuses.
    title_final = re.match(
        # P51B76-B: "मुझे कल 9 बजे दूध याद दिलाओ" / "mujhe kal
        # 9 baje doodh yaad dilao" fell through — the मुझे/mujhe
        # prefix was missing on the title-final form.
        r"(?:मुझे\s+|mujhe\s+)?"
        r"(?:(kal|aaj|parso|कल|आज|परसों)\s+)?"
        r"(?:(subah|shaam|sham|raat|dopahar|सुबह|शाम|रात|दोपहर)\s+)?"
        r"([0-9\u0966-\u096f]{1,2})"
        r"(?::([0-9\u0966-\u096f]{2}))?\s+(?:baje|बजे)\s+(.+?)\s+"
        r"(?:yaad\s+(?:dilana|dilao|dila\s+dena|dila\s+do)|"
        r"याद\s+(?:दिलाना|दिलाओ|दिला\s+देना|दिला\s+दो))$",
        raw, flags=re.IGNORECASE) or re.match(
        r"रिमाइंडर\s+(?:लगाओ|बनाओ)[:\s]+"
        r"(?:(कल|आज|परसों)\s+)?"
        r"(?:(सुबह|शाम|रात|दोपहर)\s+)?"
        r"([0-9\u0966-\u096f]{1,2})"
        r"(?::([0-9\u0966-\u096f]{2}))?\s+बजे[:\s]+(.+)$", raw)
    if title_final and title_final.group(5).strip(" ।."):
        _fold = {0x0966 + i: str(i) for i in range(10)}
        day_word = (title_final.group(1) or "").lower()
        part = (title_final.group(2) or "").lower()
        hour = int(title_final.group(3).translate(_fold))
        minute = (title_final.group(4).translate(_fold)
                  if title_final.group(4) else None)
        if 1 <= hour <= 12 and (minute is None
                                or int(minute) <= 59):
            meridiem = "am" if part in ("", "subah", "सुबह") \
                else "pm"
            clock_text = f"{hour}:{minute} {meridiem}" \
                if minute else f"{hour} {meridiem}"
            title = title_final.group(5).strip()
            if day_word in ("parso", "परसों"):
                hour24 = hour % 12 + (12 if meridiem == "pm"
                                       else 0)
                return {"command": "reminder", "title": title,
                        "due": {"kind": "in_days_at", "days": 2,
                                "hour": hour24,
                                "minute": int(minute or 0)}}
            day = "tomorrow " if day_word in ("kal", "कल") else ""
            return _parse_reminder(f"{title} {day}at {clock_text}")
        return None

    # FIX44-B: "remind me please to call home at 5 pm" saved
    # the title "please to call home".
    match = re.match(
        r"remind me (?:please\s+)?(?:to\s+)?(.+)$", raw,
        flags=re.IGNORECASE)
    # FIX7-JARVIS: "remind me to" saved a reminder titled "to".
    if match and match.group(1).strip(" .").lower() != "to" \
            and match.group(1).strip(" ."):
        _rest96 = match.group(1).strip()
        # P51B96-B: "remind me kal 5 baje call" / "remind me
        # kal 5 pm call" / "remind me tomorrow 5 baje call"
        # saved a due-less reminder titled with the stated
        # day/clock, and "remind me kal call karna" likewise.
        # The stated day/clock is the due time.
        _kal96 = re.match(
            r"(?:(kal|tomorrow|aaj|parso)\s+)?"
            r"(?:(subah|shaam|sham|raat|dopahar)\s+)?"
            r"(\d{1,2})(?::(\d{2}))?\s*(baje|am|pm)[:\s]+"
            r"(?:to\s+)?(.+)$", _rest96, flags=re.IGNORECASE)
        if _kal96 and _kal96.group(6).strip(" .") and (
                _kal96.group(1) or _kal96.group(5).lower()
                == "baje"):
            _day96 = (_kal96.group(1) or "").lower()
            _part96 = (_kal96.group(2) or "").lower()
            _hour96 = int(_kal96.group(3))
            _min96 = _kal96.group(4)
            _mer96 = _kal96.group(5).lower()
            if _mer96 == "baje":
                _mer96 = "am" if _part96 in ("", "subah") \
                    else "pm"
            if 1 <= _hour96 <= 12 and (
                    _min96 is None or int(_min96) <= 59):
                _clock96 = (f"{_hour96}:{_min96} {_mer96}"
                            if _min96 else f"{_hour96} {_mer96}")
                _title96 = _kal96.group(6).strip()
                if _day96 == "parso":
                    _h24 = _hour96 % 12 + (
                        12 if _mer96 == "pm" else 0)
                    return {"command": "reminder",
                            "title": _title96,
                            "due": {"kind": "in_days_at",
                                    "days": 2, "hour": _h24,
                                    "minute": int(_min96 or 0)}}
                _day_txt = ("tomorrow " if _day96 in (
                    "kal", "tomorrow") else "")
                return _parse_reminder(
                    f"{_title96} {_day_txt}at {_clock96}")
            return None
        # P51B101-B: "remind me in the morning gym" / "remind
        # me this evening call" / "remind me morning gym"
        # saved due-less titled with the day part; next
        # occurrence at the plain day-part hour, as above.
        _en_part101 = re.match(
            r"((?:in\s+the|this)\s+)?"
            r"(morning|afternoon|evening|night)[:\s]+"
            r"(to\s+)?(.+)$", _rest96, flags=re.IGNORECASE)
        if _en_part101 and _en_part101.group(4).strip(" .") \
                and not re.match(
                    r"(?:why|what|when|where|who|how|which)\b",
                    _en_part101.group(4), flags=re.IGNORECASE):
            # P51B124-G: explicit "this evening to call" is the
            # FIX34 day_at-today grammar (same resolution as
            # next_at, which also rolls forward when past); the
            # bare "this evening call" / "morning gym" forms keep
            # next_at. This intercept runs first, so it must not
            # swallow the "to" form as next_at.
            _hour101 = {"morning": 9, "afternoon": 15,
                        "evening": 18, "night": 20}[
                            _en_part101.group(2).lower()]
            _due101: dict[str, Any] = (
                {"kind": "day_at", "day": "today",
                 "hour": _hour101, "minute": 0}
                if (_en_part101.group(1) or "").strip().lower()
                == "this" and _en_part101.group(3)
                else {"kind": "next_at", "hour": _hour101,
                      "minute": 0})
            return {"command": "reminder",
                    "title": _en_part101.group(4).strip(),
                    "due": _due101}
        # P51B100-B: "remind me kal subah dawai" saved 09:00
        # titled "subah dawai" — the day part is grammar.
        _kal_part100 = re.match(
            r"(kal|aaj|parso)\s+"
            r"(subah|shaam|sham|raat|dopahar)(?:\s+ko)?"
            r"[:\s]+(?:to\s+)?(.+)$", _rest96,
            flags=re.IGNORECASE)
        if _kal_part100 and _kal_part100.group(3).strip(" ."):
            _part_en = {"subah": "morning",
                        "dopahar": "afternoon",
                        "shaam": "evening", "sham": "evening",
                        "raat": "night"}[
                            _kal_part100.group(2).lower()]
            _title_part = _kal_part100.group(3).strip()
            if _kal_part100.group(1).lower() == "parso":
                return {"command": "reminder",
                        "title": _title_part,
                        "due": {"kind": "in_days_at", "days": 2,
                                "hour": {"morning": 9,
                                         "afternoon": 15,
                                         "evening": 18,
                                         "night": 20}[_part_en],
                                "minute": 0}}
            _day_en = ("tomorrow" if _kal_part100.group(1)
                       .lower() == "kal" else "today")
            return _parse_reminder(
                f"{_title_part} {_day_en} {_part_en}")
        _kal_day96 = re.match(
            r"(kal|parso)\s+(?:to\s+)?(.+)$", _rest96,
            flags=re.IGNORECASE)
        if _kal_day96 and _kal_day96.group(2).strip(" ."):
            _title96 = _kal_day96.group(2).strip()
            if _kal_day96.group(1).lower() == "parso":
                return {"command": "reminder", "title": _title96,
                        "due": {"kind": "in_minutes",
                                "minutes": 2 * 1440}}
            return _parse_reminder(f"{_title96} tomorrow")
        return _parse_reminder(_rest96)

    # FIX49-E: customer count/currency/scale forms fell through
    # to the model (or "Connect a model first" with none):
    # "words count hello world", "count the words ...",
    # "how many words are in ...", "letters count hello",
    # "count characters hello", "characters in hello",
    # "2 crore kitna hota hai", "100 usd to inr". Strict
    # whole-message grammar; currency answers honestly that a
    # live rate is needed — never a made-up rate. Look-alikes
    # ("words count in my story essay" as a topic ask is still
    # a count of those words; "currency in india essay",
    # "crore story") fall through.
    words49 = re.fullmatch(
        r"(?:words count|count the words(?: in)?|how many words "
        r"are in)[:\s]+(.{1,500})", raw, flags=re.IGNORECASE)
    if words49:
        return {"command": "word_count",
                "text": words49.group(1).strip()}
    letters49 = re.fullmatch(
        r"letters count[:\s]+([A-Za-z][A-Za-z'\-]{0,60})",
        raw, flags=re.IGNORECASE)
    if letters49:
        return {"command": "letter_count",
                "text": letters49.group(1).strip()}
    chars49 = re.fullmatch(
        r"(?:count characters|characters in)[:\s]+(.{1,300})",
        raw, flags=re.IGNORECASE)
    if chars49:
        return {"command": "char_count",
                "text": chars49.group(1).strip()}
    # P51B10-B: fraction scale asks fell through — "dedh lakh
    # kitna hota hai", "sava lakh matlab kitna", "ढाई लाख कितना
    # होता है" — while "1.5 lakh kitna hota hai" worked. The
    # Hindi number phrase already values them exactly.
    # P51B11-B: the सौ/sau scale ("dedh sau kitna hota hai",
    # "डेढ़ सौ कितना होता है") fell through likewise.
    frac_scale = re.fullmatch(
        r"(.+?) (thousand|hazaar|hazar|lakh|crore|sau|हजार|हज़ार|"
        r"लाख|करोड़|सौ) "
        r"(?:kitna(?: hota hai| hai| hoga)?|matlab kitna|"
        r"कितना(?: होता है| है| होगा)?|in numbers|means how much)",
        low)
    if frac_scale:
        phrase = _hindi_number_phrase(
            f"{frac_scale.group(1)} {frac_scale.group(2)}".split())
        if phrase is None:
            # P51B13-B: "twenty five lakh kitna hota hai" fell
            # through while the Hindi twin worked.
            english = _word_number(
                f"{frac_scale.group(1)} {frac_scale.group(2)}"
                .replace("-", " ").split(), 0)
            if english is not None:
                phrase = float(english[0])
        scale_word = frac_scale.group(2)
        scale_v = {"thousand": 10**3, "hazaar": 10**3,
                   "hazar": 10**3, "हजार": 10**3, "हज़ार": 10**3,
                   "lakh": 10**5, "लाख": 10**5, "sau": 100,
                   "सौ": 100,
                   "crore": 10**7, "करोड़": 10**7}[scale_word]
        if phrase is not None and 0 <= phrase / scale_v <= 10**6:
            return {"command": "indian_scale",
                    "value": phrase / scale_v,
                    "word": {"हजार": "thousand", "हज़ार": "thousand",
                             "hazaar": "thousand",
                             "hazar": "thousand", "sau": "hundred",
                             "सौ": "hundred",
                             "लाख": "lakh",
                             "करोड़": "crore"}.get(scale_word,
                                                  scale_word),
                    "scale": scale_v}
        # Not a fraction phrase: fall through to the digit form.
    scale49 = re.fullmatch(
        r"([\d,]+(?:\.\d+)?) (thousand|lakh|crore) "
        r"(?:kitna(?: hota hai| hai| hoga)?|in numbers|"
        r"means how much)", low)
    if scale49:
        value49 = float(scale49.group(1).replace(",", ""))
        if 0 <= value49 <= 10**6:
            return {"command": "indian_scale", "value": value49,
                    "word": scale49.group(2),
                    "scale": {"thousand": 10**3, "lakh": 10**5,
                              "crore": 10**7}[scale49.group(2)]}
        return None
    currency49 = re.fullmatch(
        r"([\d,]+(?:\.\d+)?) "
        r"(usd|dollars?|eur|euros?|gbp|pounds?|inr|rupees?|"
        r"aed|dirhams?) (?:to|in|into) "
        r"(usd|dollars?|eur|euros?|gbp|pounds?|inr|rupees?|"
        r"aed|dirhams?)", low)
    if currency49:
        return {"command": "currency_live_rate",
                "amount": currency49.group(1),
                "from": currency49.group(2),
                "to": currency49.group(3)}

    # FIX50-B: Hinglish twins still fell through — vishleshan
    # (analyze), yog/antar/gunanphal/varg/ghan/shesh nikalo,
    # bahulak/parasar, pratishat, ausat karo, trailing
    # factorial nikalo, bade/chhote akshar + capital/small me
    # likho, ulta likh do / reverse likho, shabd ginna hai /
    # words gin do / akshar gin, tarikh/dinank/samaya forms,
    # parso, table sunao (bare), bill baant do, random batao
    # (bare range) and umr with a numeric date. Strict
    # whole-message grammar; look-alikes ("vishleshan karo is
    # kahani ka", "yog ke fayde", "bade akshar me essay
    # likho") still fall through to the model.
    if low in ("aaj ki tarikh batao", "tarikh batao",
               "aaj ka dinank batao", "aaj ka dinank",
               "dinank batao", "aaj ki tareekh batao"):
        return {"command": "date"}
    if low in ("kya samay hua hai", "abhi samay kya hai",
               "samay batao abhi", "abhi kya samay hai"):
        return {"command": "time"}
    if low in ("parso konsa din hoga", "parso konsa din hai",
               "parso ka din batao",
               # P51B6-B: date twins of the parso day forms.
               "parso kya date hai", "parso kya date hogi",
               # P51B11-B: "parso kaun sa din hai" fell
               # through while the hoga/konsa twins worked.
               "parso kaun sa din hai",
               "parso kaun sa din hoga"):
        return {"command": "relative_date", "days": 2}
    analyze50 = re.fullmatch(
        r"(?:vishleshan (?:karo|kar do|kar)[:\s]+"
        r"|(?:ankdon|data|numbers|marks) ka vishleshan"
        r"(?: karo| kar do)?[:\s]+)" + _nums47, low)
    if analyze50:
        _vals50 = [float(x.replace(",", ""))
                   for x in re.findall(
                       r"-?[\d,]+(?:\.\d+)?",
                       analyze50.group(1))]
        if 2 <= len(_vals50) <= 50:
            return {"command": "analyze_numbers",
                    "topic": None,
                    "pairs": [(None, v) for v in _vals50],
                    "out_of": None}
        return None
    stats50 = re.fullmatch(
        r"(bahulak|parasar) (?:nikalo|batao)[:\s]+" + _nums47,
        low)
    if stats50:
        _vals50 = [float(x.replace(",", ""))
                   for x in re.findall(
                       r"-?[\d,]+(?:\.\d+)?",
                       stats50.group(2))]
        if 2 <= len(_vals50) <= 50:
            return {"command": "stats_list",
                    "kind": "mode" if stats50.group(1) == "bahulak"
                    else "range",
                    "values": _vals50}
        return None
    arith50 = re.fullmatch(
        r"(?:yog (?:nikalo|karo)[:\s]+" + _nums47
        + r"|antar (?:nikalo|karo) " + _amt45 + r" " + _amt45
        + r"|gunanphal (?:nikalo|karo) " + _amt45 + r" " + _amt45
        + r"|shesh (?:nikalo|karo) " + _amt45 + r" " + _amt45
        + r"|ausat karo[:\s]+" + _nums47
        + r"|pratishat (?:nikalo|karo) " + _amt45 + r" " + _amt45
        + r")", low)
    if arith50:
        _g50 = arith50.groups()
        if _g50[0] or _g50[7]:
            _raw50 = _g50[0] or _g50[7]
            _vals50 = [x.replace(",", "") for x in re.findall(
                r"-?[\d,]+(?:\.\d+)?", _raw50)]
            if not 2 <= len(_vals50) <= 50:
                return None
            _expr50 = "+".join(f"({v})" for v in _vals50)
            if _g50[7]:
                _expr50 = f"({_expr50})/{len(_vals50)}"
            return {"command": "calculate",
                    "expression": _expr50}
        _pairs50 = [(_g50[1], _g50[2], "-"),
                    (_g50[3], _g50[4], "*"),
                    (_g50[5], _g50[6], "%")]
        for _a50, _b50, _op50 in _pairs50:
            if _a50 is not None:
                if float(_b50.replace(",", "")) == 0:
                    return None
                return {"command": "calculate",
                        "expression":
                            f"({_a50.replace(',', '')}){_op50}"
                            f"({_b50.replace(',', '')})"}
        if _g50[8] is not None:
            if float(_g50[9].replace(",", "")) == 0:
                return None
            return {"command": "calculate",
                    "expression":
                        f"({_g50[8].replace(',', '')}/"
                        f"{_g50[9].replace(',', '')})*100"}
    power50 = re.fullmatch(
        r"(varg|ghan) (?:nikalo|karo) " + _amt45, low)
    if power50:
        _v50 = power50.group(2).replace(",", "")
        return {"command": "calculate",
                "expression": f"({_v50})*({_v50})"
                + (f"*({_v50})"
                   if power50.group(1) == "ghan" else "")}
    fact50 = re.fullmatch(
        r"(\d{1,2}) ka factorial (?:nikalo|batao)", low)
    if fact50 and int(fact50.group(1)) <= 20:
        _n50 = int(fact50.group(1))
        return {"command": "calculate", "expression":
                "*".join(f"({i})" for i in range(1, _n50 + 1))
                or "(1)"}
    case50 = re.fullmatch(
        r"(bade akshar|chhote akshar|capital|small)"
        r"(?: me(?:in)?)? (?:likho|karo|kar do)[:\s]+(.{1,300})",
        raw, flags=re.IGNORECASE) or re.fullmatch(
        r"(bade akshar|chhote akshar) (?:karo|kar do)"
        r"[:\s]+(.{1,300})", raw, flags=re.IGNORECASE)
    if case50 and not re.search(
            r"\b(?:essay|story|kahani|nibandh|code|program|"
            r"letter|patra)\b", case50.group(2),
            flags=re.IGNORECASE):
        return {"command": "case_text",
                "kind": "uppercase" if case50.group(1).lower()
                in ("bade akshar", "capital") else "lowercase",
                "text": case50.group(2).strip()}
    reverse50 = re.fullmatch(
        r"(?:ulta likh do|reverse likho|ulta likho)"
        r"[:\s]+(.{1,300})", raw, flags=re.IGNORECASE)
    if reverse50 and not re.search(
            r"\b(?:story|essay|life|code|program|kahani)\b",
            reverse50.group(1), flags=re.IGNORECASE):
        # P51B108-B: "ulta likho namaste shabd ko" reversed
        # the filler too — shabd ko/ke/ka names the word.
        reversed_text = re.sub(
            r"\s+shabd\s+(?:ko|ke|ka)$", "",
            reverse50.group(1).strip(),
            flags=re.IGNORECASE).strip()
        return {"command": "reverse_text",
                "text": reversed_text
                or reverse50.group(1).strip()}
    word50 = re.fullmatch(
        r"(?:shabd ginna hai|words gin do|shabd gin do|"
        r"words gino)[:\s]+(.{1,500})",
        raw, flags=re.IGNORECASE)
    if word50:
        return {"command": "word_count",
                "text": word50.group(1).strip()}
    char50 = re.fullmatch(
        r"(?:akshar gin do|akshar gino|letters gin do)"
        r"[:\s]+(.{1,300})", raw, flags=re.IGNORECASE) \
        or re.fullmatch(
            r"(.{1,300}?) me(?:in)? kitne akshar hain",
            raw, flags=re.IGNORECASE)
    if char50:
        return {"command": "char_count",
                "text": char50.group(1).strip()}
    table50 = re.fullmatch(
        r"table (?:sunao|batao|likho) (\d{1,3})", low)
    if table50:
        return {"command": "times_table",
                "value": int(table50.group(1))}
    split50 = re.fullmatch(
        r"bill baant do " + _amt45 + r" (\d{1,3})"
        r"(?: logon| logo| log| people| persons?)?"
        r"(?: me(?:in)?)?", low)
    if split50 and int(split50.group(2)) > 0:
        return {"command": "divided_among",
                "amount": float(split50.group(1).replace(",", "")),
                "people": int(split50.group(2))}
    random50 = re.fullmatch(
        r"random number batao (-?\d{1,9}) (-?\d{1,9})", low)
    if random50 and int(random50.group(1)) < int(
            random50.group(2)):
        return {"command": "random_number",
                "lo": int(random50.group(1)),
                "hi": int(random50.group(2))}
    age50 = re.fullmatch(
        r"(?:meri umr nikalo|meri umar nikalo|umr nikalo|"
        r"umar nikalo|kitne saal ka hun|kitne saal ki hun|"
        r"meri umr kitni hai) (\d{1,2})[-/](\d{1,2})[-/](\d{4})",
        low)
    if age50:
        _d50, _m50, _y50 = (int(age50.group(1)),
                            int(age50.group(2)),
                            int(age50.group(3)))
        if 1 <= _d50 <= 31 and 1 <= _m50 <= 12:
            return {"command": "age_born",
                    "date": f"{_y50:04d}-{_m50:02d}-{_d50:02d}"}
        return None

    # Open surface: reuse the one manifest grammar; pure only —
    # a compound ask belongs to the model path (which opens first).
    from .capability_manifest import parse_open_intent  # noqa: PLC0415 — lazy: keep instant import light

    intent = parse_open_intent(raw)
    if intent and intent["pure"]:
        return {"command": "open_surface",
                "surface_id": intent["surface_id"]}
    return None


def _normalise_reminder_word_numbers(rest: str) -> str:
    """FIX22-E2E: spoken reminders spell numbers out ("in five
    minutes", "at five pm"); they fell through to the model, so a
    no-model user got no reminder at all. Rewrite a word number
    to digits only when a time unit or am/pm follows it — a title
    like "call five friends" is untouched, and "in two weeks"
    still reaches the unsupported-time refusal as "in 2 weeks"."""
    units = {"second", "seconds", "sec", "secs", "minute", "minutes",
             "min", "mins", "hour", "hours", "hr", "hrs", "day",
             "days", "week", "weeks", "month", "months", "am", "pm"}
    tokens = rest.split()
    lowered = [t.lower().strip(".,!?") for t in tokens]
    out, i = [], 0
    while i < len(tokens):
        # FIX38-BACKEND: "at five thirty pm" saved due-less
        # titled "at five 30 pm" (only the minute word, before
        # am/pm, was normalised) while "at five pm" and "at
        # half past five pm" worked. A word hour + word minute
        # before am/pm is the same stated clock; without am/pm
        # after "at" it is the same ambiguous clock as "at
        # 5:30" and refuses whole downstream. "call five
        # thirty friends" (no at/am-pm) stays a title.
        if lowered[i] in _ONES and 1 <= _ONES[lowered[i]] <= 12:
            minute = None
            end = i + 1
            if end + 1 < len(tokens) and lowered[end] in (
                    "oh", "zero") and lowered[end + 1] in _ONES \
                    and _ONES[lowered[end + 1]] <= 9:
                minute, end = _ONES[lowered[end + 1]], end + 2
            elif end < len(tokens) and (
                    lowered[end] in _TENS
                    or lowered[end] in _ONES
                    and 10 <= _ONES[lowered[end]] <= 19):
                parsed_min = _word_number(lowered, end)
                if parsed_min and 10 <= parsed_min[0] <= 59:
                    minute, end = parsed_min
            if minute is not None and (
                    end < len(tokens)
                    and lowered[end] in ("am", "pm")
                    or i > 0 and lowered[i - 1] == "at"
                    and (end == len(tokens)
                         or lowered[end] == "to")):
                out.append(f"{_ONES[lowered[i]]}:{minute:02d}")
                i = end
                continue
        if lowered[i] in _ONES or lowered[i] in _TENS:
            parsed = _word_number(lowered, i)
            if parsed and parsed[1] < len(tokens) \
                    and lowered[parsed[1]] in units:
                out.append(str(parsed[0]))
                i = parsed[1]
                continue
        out.append(tokens[i])
        i += 1
    return " ".join(out)


def _parse_reminder(rest: str) -> dict[str, Any] | None:
    """'call home in 2 hours' / 'pay rent tomorrow at 9 am'.

    Returns the plan with a relative due spec, or a plain
    no-time reminder. An unparseable time phrase is kept in the
    title and no due time is invented.
    """
    # FIX22-E2E: normalise first so the recurring/unsupported
    # guards below also see spelled-out times ("every five
    # minutes" must still refuse as recurring).
    # FIX39-BACKEND: "at five o'clock pm" / "at 5 o'clock pm"
    # saved due-less titled with the clock (or refused whole
    # in the leading form), "at five thirty in the evening"
    # refused whole, and "in three quarters of an hour" /
    # "in 1/2 hour" saved due-less titled with the span —
    # while "at five pm", "at five thirty pm" and "in quarter
    # hour" worked. Rewrite each stated clock/span to the
    # canonical form the grammar already honours; without
    # am/pm or a day part the o'clock clock stays ambiguous
    # and refuses whole downstream, and a title merely
    # mentioning the words (no "at"/"in") is untouched.
    rest = re.sub(
        r"\bat\s+(\d{1,2}|one|two|three|four|five|six|seven|"
        r"eight|nine|ten|eleven|twelve)\s+o'clock\s*(am|pm)\b",
        r"at \1 \2", rest, flags=re.IGNORECASE)
    # FIX40-BACKEND: "at 5 o clock pm" / "at five oclock pm"
    # (the apostrophe-less spellings STT produces) saved
    # due-less titled with the clock, "at 1730" / "at 0930" /
    # "at 730" (compact/military clock) and "at 17h30" /
    # "at 5h30pm" (h clock) did the same, while the
    # apostrophe/colon forms worked. Rewrite each stated
    # clock to the canonical form; an invalid compact clock
    # ("at 2460") and an o-clock with no am/pm refuse whole
    # downstream, and a title merely mentioning a number
    # ("call 1730 friends", no "at") is untouched.
    rest = re.sub(
        r"\bat\s+(\d{1,2}|one|two|three|four|five|six|seven|"
        r"eight|nine|ten|eleven|twelve)\s+o\s?clock\s*(am|pm)\b",
        r"at \1 \2", rest, flags=re.IGNORECASE)
    def _compact_clock(m: re.Match) -> str:
        digits = m.group(1)
        hour, minute = int(digits[:-2]), int(digits[-2:])
        if hour > 23 or minute > 59:
            return m.group(0)
        # Zero-padded is the grammar's 24-hour form
        # ("at 09:30" works, bare "at 9:30" is ambiguous);
        # compact noon is 12:30 pm in that form.
        if hour == 12:
            return f"at 12:{minute:02d} pm"
        return f"at {hour:02d}:{minute:02d}"
    rest = re.sub(r"\bat\s+(\d{3,4})\b(?!\s*(?:am|pm)\b)",
                  _compact_clock, rest, flags=re.IGNORECASE)
    rest = re.sub(
        r"\bat\s+(\d{1,2})h(\d{2})(?:\s*(am|pm))?\b",
        lambda m: f"at {int(m.group(1)):02d}:{m.group(2)}"
                  f"{m.group(3) or ''}"
                  if not m.group(3) else
                  f"at {m.group(1)}:{m.group(2)}{m.group(3)}",
        rest, flags=re.IGNORECASE)
    rest = re.sub(
        r"\bat\s+(\d{1,2}(?::\d{2})?|(?:one|two|three|four|five|"
        r"six|seven|eight|nine|ten|eleven|twelve)"
        r"(?:\s+(?:oh\s+\w+|ten|eleven|twelve|thirteen|fourteen|"
        r"fifteen|sixteen|seventeen|eighteen|nineteen|twenty|"
        r"thirty|forty|fifty)(?:[\s-](?:one|two|three|four|five|"
        r"six|seven|eight|nine))?)?)"
        r"\s+in the (morning|afternoon|evening|night)\b",
        lambda m: "at " + m.group(1) + " " + (
            "am" if m.group(2).lower() == "morning" else "pm"),
        rest, flags=re.IGNORECASE)
    rest = re.sub(
        r"\bin\s+three quarters?(?:\s+of\s+an?)?\s+hours?\b",
        "in 45 minutes",
        rest, flags=re.IGNORECASE)
    def _fraction_span(m: re.Match) -> str:
        num, den = int(m.group(1)), int(m.group(2))
        unit_minutes = 60 if m.group(3).lower().startswith(
            "hour") else 1
        if den == 0 or (num * unit_minutes) % den:
            return m.group(0)
        return "in %d minutes" % (num * unit_minutes // den)
    rest = re.sub(
        r"\bin\s+(\d+)\s*/\s*(\d+)\s+(hours?|minutes?)\b",
        _fraction_span, rest, flags=re.IGNORECASE)
    rest = _normalise_reminder_word_numbers(rest)
    # FIX35-BACKEND: "at 5p.m. to call" saved a due-less reminder
    # titled with the whole phrase — the dotted meridiem the
    # alarm grammar already takes. Digit-anchored, so a title
    # mentioning "p.m." as words is untouched.
    rest = re.sub(r"(\d)\s*([ap])\.m\.", r"\1\2m", rest,
                  flags=re.IGNORECASE)
    # FIX35-BACKEND: "at 5.30pm" (dot clock, ordinary spoken
    # form) fell through while "at 5:30pm" worked.
    rest = re.sub(r"\b(\d{1,2})\.(\d{2})\s*([ap]m)\b",
                  r"\1:\2\3", rest, flags=re.IGNORECASE)
    # FIX37-BACKEND: "in 1h30 to call" saved a due-less
    # reminder titled with the span ("in 1h 30m" worked) — the
    # bare-minutes abbreviated span is the same stated time.
    rest = re.sub(r"\bin\s+(\d+)h(\d{1,2})\b", r"in \1h \2m",
                  rest, flags=re.IGNORECASE)
    # FIX33-BACKEND: "remind me why the sky is blue" / "what time
    # the meeting is" / "how to cook rice" is a question for the
    # model, not a reminder to create — it saved a due-less
    # reminder titled with the question. A stated task starting
    # with a verb ("check what time…") is untouched.
    if re.match(r"(?:why|what|when|where|who|whom|whose|how|which)\b",
                rest.strip(), flags=re.IGNORECASE):
        return None
    # FIX33-BACKEND: "remind me about the meeting tomorrow" kept
    # "about" in the title, and "about tomorrow" saved a
    # reminder titled "about". The about is grammar, not task.
    about = re.match(r"(?:about|of)\s+(.+)$", rest.strip(),
                     flags=re.IGNORECASE)
    if about:
        # FIX43-B: "remind me of the meeting tomorrow" kept
        # "of" in the title — the about twin.
        rest = about.group(1).strip()
    # FIX43-B: "remind me tomorrow call home" / "add reminder
    # tomorrow call home" fell through while "tomorrow to
    # call" worked — the leading day needs no "to". A stated
    # clock/day-part after the day keeps its own grammar.
    _lead_day = re.match(
        r"(tomorrow|today|tonight)\s+(.+)$", rest.strip(),
        flags=re.IGNORECASE)
    # P51B87-B: a stated clock after the day ("tomorrow 5 pm
    # to call", "tomorrow 17:30 to call") keeps its own grammar
    # too — inserting "to" made the first refuse whole and the
    # second save 09:00 titled "17:30 to call" (FIX36 forms).
    if _lead_day and not re.match(
            r"(?:to|at|morning|afternoon|evening|night)\b|\d",
            _lead_day.group(2), flags=re.IGNORECASE):
        rest = (f"{_lead_day.group(1)} to "
                f"{_lead_day.group(2)}")
    # Same no-"to" twin after a day part / stated clock:
    # "tomorrow morning call home", "tomorrow at 5 pm call".
    # P51B89-A: not when a stated clock follows ("tomorrow
    # morning at 5 to call") — inserting "to" buried the clock
    # in the title and fired at the day-part hour instead.
    rest = re.sub(
        r"^((?:tomorrow|today)\s+(?:morning|afternoon|evening|"
        r"night))\s+(?!to\b|at\s+\d)(.+)$", r"\1 to \2",
        rest.strip(), flags=re.IGNORECASE)
    rest = re.sub(
        r"^((?:tomorrow|today)\s+at\s+\d{1,2}(?::\d{2})?\s*"
        r"(?:am|pm))\s+(?!to\b)(.+)$", r"\1 to \2", rest.strip(),
        flags=re.IGNORECASE)
    # FIX33-BACKEND: "after 5 minutes to call" / "call after 2
    # hours" saved a due-less reminder with the time buried in
    # the title — the "in N minutes" twin, honoured the same.
    # FIX44-E2E: "reminder after 10 minutes drink water" /
    # "reminder in 10 minutes drink water" (no "to") saved a
    # due-less reminder titled with the span, or refused —
    # the "after/in N minutes to ..." twin.
    after = re.match(
        r"(?:after|in)\s+(\d+)\s*(minutes?|mins?|hours?|hrs?)"
        r"\s+(?:to\s+)?(.+)$",
        rest.strip(), flags=re.IGNORECASE) or re.match(
        r"(.+?)\s+after\s+(\d+)\s*(minutes?|mins?|hours?|hrs?)$",
        rest.strip().rstrip("."), flags=re.IGNORECASE)
    # P51B87-B: a compound span ("in 2 minutes 30 seconds to
    # call", "in 2 hours 30 minutes to call") is not this simple
    # form — taking it here saved the wrong due titled with the
    # second half. Let the FIX35/FIX36 compound grammar below
    # honour it whole.
    if after and re.match(
            r"(?:and\s+)?\d+\s*(?:seconds?|secs?|minutes?|mins?|"
            r"hours?|hrs?|days?)\b",
            after.group(3) if after.re.pattern.startswith(
                ("(?:after", "after")) else "",
            flags=re.IGNORECASE):
        after = None
    if after:
        if after.re.pattern.startswith(("(?:after", "after")):
            amount, unit, task = (int(after.group(1)),
                                  after.group(2).lower(),
                                  after.group(3).strip())
        else:
            task, amount, unit = (after.group(1).strip(),
                                  int(after.group(2)),
                                  after.group(3).lower())
        if not task or amount <= 0:
            return None
        if _SECOND_TIME_RE.search(task):
            return None
        minutes = amount * 60 if unit.startswith(("hour", "hr")) \
            else amount
        return {"command": "reminder", "title": task[:200],
                "due": {"kind": "in_minutes", "minutes": minutes}}
    # FIX8-CHAT: a recurring reminder ('every day at 9 am',
    # 'take medicine daily') cannot be honoured by a one-shot
    # entry; saving one silently loses the recurrence.
    if _RECURRING_RE.search(rest):
        return None
    # FIX10-CHAT: 'remind me tomorrow' has a time but no task; it
    # saved a no-time reminder titled 'tomorrow'.
    if rest.strip(" .").lower() in ("tomorrow", "today"):
        return None
    # FIX30-E2E: "remind me in -5 minutes to call" saved a due-less
    # reminder titled "in -5 minutes to call" — a negative span is
    # not a time; refuse whole like the zero span already does.
    if re.search(r"\bin\s+-\d+\s*(?:seconds?|secs?|minutes?|mins?|"
                 r"hours?|hrs?|days?|weeks?)\b", rest,
                 flags=re.IGNORECASE):
        return None
    title = rest.rstrip(".").strip()
    # FIX7-JARVIS: "…in 30 minutes please" kept "please" in the
    # title and lost the time entirely.
    title = re.sub(r"\s+please$", "", title, flags=re.IGNORECASE)
    due: dict[str, Any] = {"kind": "none"}

    # FIX23-E2E: "in an hour to…", "in half an hour to…",
    # "tomorrow morning to…", "tonight to…" and "at half past
    # five pm to…" are ordinary spoken reminders; every one fell
    # through to the model (half past without am/pm was worse:
    # saved due-less with the time buried in the title — now in
    # _UNSUPPORTED_TIME_RE, refused whole). Day parts get the
    # plain hour a person means: morning 9, afternoon 3,
    # evening 6, night/tonight 8.
    _DAY_PART_HOUR = {"morning": 9, "afternoon": 15,
                      "evening": 18, "night": 20}
    # FIX24-E2E: "remind me next monday to pay" / "next week to
    # call" (and trailing twins) were refused whole as unsupported
    # — ordinary spoken reminders a no-model user lost. Next
    # <weekday> is that weekday in the coming week (never today);
    # next week is seven days on, same time. Optional stated
    # clock time honoured; a second time still refuses whole.
    _WEEKDAY = {"monday": 0, "tuesday": 1, "wednesday": 2,
                "thursday": 3, "friday": 4, "saturday": 5,
                "sunday": 6}
    lead = re.match(
        r"next\s+(monday|tuesday|wednesday|thursday|friday|"
        r"saturday|sunday|week)(?:\s+at\s+(\d{1,2})"
        r"(?::(\d{2}))?\s*(am|pm)?)?\s+to\s+(.+)$",
        title, flags=re.IGNORECASE)
    trail = None
    if not lead:
        trail = re.search(
            r"\s+next\s+(monday|tuesday|wednesday|thursday|"
            r"friday|saturday|sunday|week)(?:\s+at\s+(\d{1,2})"
            r"(?::(\d{2}))?\s*(am|pm)?)?$",
            title, flags=re.IGNORECASE)
    nxt = lead or trail
    if nxt:
        rest_title = (lead.group(5) if lead
                      else title[:trail.start()]).strip()
        hour = int(nxt.group(2)) if nxt.group(2) else 9
        minute = int(nxt.group(3) or 0)
        hour = _hour24(hour, nxt.group(4))
        if hour is None or minute >= 60 or not rest_title:
            return None
        # FIX36-BACKEND: "call at 5 pm next monday" — the clock
        # before the weekday is the stated time, not a second
        # time to refuse whole.
        if trail and not nxt.group(2):
            clock = re.search(
                r"\s+at\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?$",
                rest_title, flags=re.IGNORECASE)
            if clock:
                hour = _hour24(int(clock.group(1)), clock.group(3))
                minute = int(clock.group(2) or 0)
                rest_title = rest_title[:clock.start()].strip()
                if hour is None or minute >= 60 or not rest_title:
                    return None
        if _SECOND_TIME_RE.search(rest_title):
            return None
        if nxt.group(1).lower() == "week":
            due_next: dict[str, Any] = {
                "kind": "in_days_at", "days": 7,
                "hour": hour, "minute": minute}
        else:
            due_next = {"kind": "weekday_at",
                        "weekday": _WEEKDAY[nxt.group(1).lower()],
                        "hour": hour, "minute": minute}
        return {"command": "reminder", "title": rest_title[:200],
                "due": due_next}
    # FIX26-E2E: "remind me on friday to pay rent" / "pay rent on
    # friday" fell through (only "next friday" worked, FIX24).
    # On <weekday> is the coming occurrence — today itself when
    # the stated time is still ahead; the reply states the date.
    lead_on = re.match(
        r"on\s+(monday|tuesday|wednesday|thursday|friday|"
        r"saturday|sunday)(?:\s+at\s+(\d{1,2})(?::(\d{2}))?"
        r"\s*(am|pm)?)?\s+to\s+(.+)$",
        title, flags=re.IGNORECASE)
    trail_on = None
    if not lead_on:
        trail_on = re.search(
            r"\s+on\s+(monday|tuesday|wednesday|thursday|friday|"
            r"saturday|sunday)(?:\s+at\s+(\d{1,2})(?::(\d{2}))?"
            r"\s*(am|pm)?)?$",
            title, flags=re.IGNORECASE)
    on_day = lead_on or trail_on
    if on_day:
        rest_title = (lead_on.group(5) if lead_on
                      else title[:trail_on.start()]).strip()
        hour = int(on_day.group(2)) if on_day.group(2) else 9
        minute = int(on_day.group(3) or 0)
        hour = _hour24(hour, on_day.group(4))
        if hour is None or minute >= 60 or not rest_title:
            return None
        # FIX36-BACKEND: "call at 5 pm on monday" twin above.
        if trail_on and not on_day.group(2):
            clock = re.search(
                r"\s+at\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?$",
                rest_title, flags=re.IGNORECASE)
            if clock:
                hour = _hour24(int(clock.group(1)), clock.group(3))
                minute = int(clock.group(2) or 0)
                rest_title = rest_title[:clock.start()].strip()
                if hour is None or minute >= 60 or not rest_title:
                    return None
        if _SECOND_TIME_RE.search(rest_title):
            return None
        return {"command": "reminder", "title": rest_title[:200],
                "due": {"kind": "weekday_at",
                        "weekday": _WEEKDAY[on_day.group(1).lower()],
                        "hour": hour, "minute": minute,
                        "allow_today": True}}
    # FIX37-BACKEND: bare-weekday forms fell through or worse
    # saved due-less titled with the stated time — "monday to
    # call" / "monday 5 pm to call" / "call monday 5pm" saved
    # no-time, "on monday morning" / "next monday morning" /
    # "monday at 5 pm" refused whole, while "on monday at
    # 5 pm" and "tomorrow morning" worked. Same grammar: bare
    # or "on" weekday is the coming occurrence (allow_today,
    # the on-<weekday> rule), "next" is the coming week, a day
    # part or clock states the hour.
    _WD = (r"(monday|tuesday|wednesday|thursday|friday|"
           r"saturday|sunday)")
    _DP = r"(morning|afternoon|evening|night)"
    # P51B87-B: "by friday" / "this friday" are the same coming
    # weekday; without the prefix the bare-weekday match left
    # "by"/"this" stranded in the title.
    lead_wd = re.match(
        r"(next\s+|on\s+|by\s+|this\s+)?" + _WD +
        r"(?:\s+" + _DP +
        r"|(?:\s+at)?\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?)?"
        r"\s+to\s+(.+)$", title, flags=re.IGNORECASE)
    trail_wd = None
    if not lead_wd:
        trail_wd = re.search(
            r"\s+(next\s+|on\s+|by\s+|this\s+)?" + _WD +
            r"(?:\s+" + _DP +
            r"|(?:\s+at)?\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?)?$",
            title, flags=re.IGNORECASE)
    wd = lead_wd or trail_wd
    if wd:
        prefix = (wd.group(1) or "").strip().lower()
        rest_title = (wd.group(7) if lead_wd
                      else title[:trail_wd.start()]).strip()
        if wd.group(3):
            hour, minute = _DAY_PART_HOUR[wd.group(3).lower()], 0
        elif wd.group(4):
            hour = _hour24(int(wd.group(4)), wd.group(6))
            minute = int(wd.group(5) or 0)
        else:
            hour, minute = 9, 0
        if hour is None or minute >= 60 or not rest_title \
                or _SECOND_TIME_RE.search(rest_title):
            return None
        due_wd: dict[str, Any] = {
            "kind": "weekday_at",
            "weekday": _WEEKDAY[wd.group(2).lower()],
            "hour": hour, "minute": minute}
        if prefix != "next":
            due_wd["allow_today"] = True
        return {"command": "reminder", "title": rest_title[:200],
                "due": due_wd}
    lead = re.match(
        r"in\s+(half\s+an|half|quarter\s+of\s+an|quarter|"
        r"a\s+quarter|an?\s+half|an|a)\s+(hour|minute|day)"
        r"\s+to\s+(.+)$",
        title, flags=re.IGNORECASE)
    if lead:
        unit_minutes = {"hour": 60, "minute": 1, "day": 60 * 24}[
            lead.group(2).lower()]
        # FIX38-BACKEND: "in quarter hour to call" saved
        # due-less titled with the span ("in half hour" worked).
        span = lead.group(1).lower()
        minutes = (unit_minutes // 4 if "quarter" in span
                   else unit_minutes // 2 if "half" in span
                   else unit_minutes)
        if _SECOND_TIME_RE.search(lead.group(3)):
            return None
        return {"command": "reminder",
                "title": lead.group(3).strip()[:200],
                "due": {"kind": "in_minutes", "minutes": minutes}}
    # P51B89-A: "tomorrow morning at 5 am to call" — the stated
    # clock wins over the day-part hour; a bare hour ("at 5")
    # is ambiguous (FIX23-E2E) and refuses whole, never buried.
    lead = re.match(
        r"(tomorrow|today)\s+(?:morning|afternoon|evening|night)"
        r"\s+at\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s+to\s+(.+)$",
        title, flags=re.IGNORECASE)
    if lead:
        hour = _hour24(int(lead.group(2)), lead.group(4))
        minute = int(lead.group(3) or 0)
        if not lead.group(4) or hour is None or minute >= 60 \
                or _SECOND_TIME_RE.search(lead.group(5)):
            return None
        return {"command": "reminder",
                "title": lead.group(5).strip()[:200],
                "due": {"kind": "day_at",
                        "day": lead.group(1).lower(),
                        "hour": hour, "minute": minute}}
    lead = re.match(
        r"(tomorrow|today)\s+(morning|afternoon|evening|night)"
        r"\s+to\s+(.+)$", title, flags=re.IGNORECASE)
    if lead:
        if _SECOND_TIME_RE.search(lead.group(3)) or re.search(
                r"\bat\s+\d{1,2}(?::\d{2})?\s*$",
                lead.group(3), flags=re.IGNORECASE):
            return None
        return {"command": "reminder",
                "title": lead.group(3).strip()[:200],
                "due": {"kind": "day_at",
                        "day": lead.group(1).lower(),
                        "hour": _DAY_PART_HOUR[lead.group(2).lower()],
                        "minute": 0}}
    lead = re.match(r"tonight\s+to\s+(.+)$", title,
                    flags=re.IGNORECASE)
    if lead:
        if _SECOND_TIME_RE.search(lead.group(1)):
            return None
        return {"command": "reminder",
                "title": lead.group(1).strip()[:200],
                "due": {"kind": "day_at", "day": "today",
                        "hour": 20, "minute": 0}}
    # FIX34-BACKEND: noon/midnight, "this evening" and a
    # decimal/week span are ordinary spoken reminders; every
    # one fell through to the model (and "in a month" /
    # "at 12 noon" were worse: saved due-less with the time
    # buried in the title — now honoured or refused whole).
    lead = re.match(
        r"(?:(tomorrow|today)\s+)?at\s+(?:12\s+)?"
        r"(noon|midnight)(?:\s+(tomorrow|today))?\s+to\s+(.+)$",
        title, flags=re.IGNORECASE)
    if lead:
        if _SECOND_TIME_RE.search(lead.group(4)):
            return None
        hour = 12 if lead.group(2).lower() == "noon" else 0
        day = lead.group(1) or lead.group(3)
        due_noon: dict[str, Any] = (
            {"kind": "day_at", "day": day.lower(),
             "hour": hour, "minute": 0} if day else
            {"kind": "next_at", "hour": hour, "minute": 0})
        return {"command": "reminder",
                "title": lead.group(4).strip()[:200],
                "due": due_noon}
    lead = re.match(
        r"this\s+(morning|afternoon|evening|night)\s+to\s+(.+)$",
        title, flags=re.IGNORECASE)
    if lead:
        if _SECOND_TIME_RE.search(lead.group(2)):
            return None
        return {"command": "reminder",
                "title": lead.group(2).strip()[:200],
                "due": {"kind": "day_at", "day": "today",
                        "hour": _DAY_PART_HOUR[lead.group(1).lower()],
                        "minute": 0}}
    lead = re.match(
        r"in\s+(\d+)\s+weeks?\s+to\s+(.+)$", title,
        flags=re.IGNORECASE) or re.match(
        r"in\s+a\s+week\s+to\s+(.+)$", title, flags=re.IGNORECASE)
    if lead:
        weeks = int(lead.group(1)) if lead.lastindex == 2 else 1
        task = lead.group(lead.lastindex)
        if not 1 <= weeks <= 52 or _SECOND_TIME_RE.search(task):
            return None
        return {"command": "reminder", "title": task.strip()[:200],
                "due": {"kind": "in_minutes",
                        "minutes": weeks * 7 * 24 * 60}}
    lead = re.match(
        r"in\s+(\d+)\.(\d+)\s*(hours?|hrs?|minutes?|mins?)"
        r"\s+to\s+(.+)$", title, flags=re.IGNORECASE)
    if lead:
        value = float(f"{lead.group(1)}.{lead.group(2)}")
        minutes = value * (60 if lead.group(3).lower().startswith(
            ("hour", "hr")) else 1)
        if minutes != int(minutes) or not 1 <= minutes <= 60 * 24 * 366 \
                or _SECOND_TIME_RE.search(lead.group(4)):
            return None
        return {"command": "reminder",
                "title": lead.group(4).strip()[:200],
                "due": {"kind": "in_minutes", "minutes": int(minutes)}}
    lead = re.match(
        r"at\s+(half|quarter)\s+(past|to)\s+(\d{1,2})\s*(am|pm)"
        r"\s+to\s+(.+)$", title, flags=re.IGNORECASE)
    if lead:
        hour = _hour24(int(lead.group(3)), lead.group(4))
        if hour is None:
            return None
        minute = 30 if lead.group(1).lower() == "half" else 15
        if lead.group(2).lower() == "to":
            hour, minute = (hour - 1) % 24, 60 - minute
        if _SECOND_TIME_RE.search(lead.group(5)):
            return None
        return {"command": "reminder",
                "title": lead.group(5).strip()[:200],
                "due": {"kind": "next_at", "hour": hour,
                        "minute": minute}}

    # FIX35-BACKEND: compound spans ("in 1 hour 30 minutes",
    # "in an hour and a half", "in one and a half hours" — the
    # last saved due-less with the span in the title) and an
    # unambiguous 24-hour clock ("at 17:30"; "at 5:30" stays
    # refused as ambiguous, "tomorrow at 17:30" already worked)
    # fell through to the model.
    lead = re.match(
        r"in\s+(?:(\d+)\s*hours?\s+(?:and\s+)?(\d+)\s*minutes?"
        r"|an\s+hour\s+and\s+a\s+half"
        r"|one\s+and\s+a\s+half\s+hours?)\s+to\s+(.+)$",
        title, flags=re.IGNORECASE)
    if lead:
        minutes = (int(lead.group(1)) * 60 + int(lead.group(2))
                   if lead.group(1) else 90)
        task = lead.group(3).strip()
        if not 1 <= minutes <= 60 * 24 * 366 \
                or _SECOND_TIME_RE.search(task):
            return None
        return {"command": "reminder", "title": task[:200],
                "due": {"kind": "in_minutes", "minutes": minutes}}
    lead = re.match(
        r"at\s+(1[3-9]|2[0-3]|0\d):([0-5]\d)\s+to\s+(.+)$",
        title, flags=re.IGNORECASE)
    if lead:
        if _SECOND_TIME_RE.search(lead.group(3)):
            return None
        return {"command": "reminder",
                "title": lead.group(3).strip()[:200],
                "due": {"kind": "next_at",
                        "hour": int(lead.group(1)),
                        "minute": int(lead.group(2))}}

    # FIX36-BACKEND: clock-before-day leading forms ("at 5 pm
    # tomorrow to call", "at 5 pm on monday to call", "tomorrow
    # 5 pm to call") fell through while day-before-clock worked;
    # compound minute/second, day/hour and week/day spans and
    # abbreviated spans ("in 90m", "in 1h 30m") fell through or
    # worse saved a due-less reminder titled with the span.
    lead = re.match(
        r"at\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s+"
        r"(?:(tomorrow|today)|on\s+(monday|tuesday|wednesday|"
        r"thursday|friday|saturday|sunday)|next\s+(monday|"
        r"tuesday|wednesday|thursday|friday|saturday|sunday))"
        r"\s+to\s+(.+)$", title, flags=re.IGNORECASE) or re.match(
        r"(tomorrow|today)\s+(\d{1,2})(?::(\d{2}))\s*(am|pm)?"
        r"\s+to\s+(.+)$", title, flags=re.IGNORECASE) or re.match(
        r"(tomorrow|today)\s+(\d{1,2})\s*(am|pm)\s+to\s+(.+)$",
        title, flags=re.IGNORECASE)
    if lead:
        groups = lead.groups()
        if len(groups) == 7:  # at <clock> <day> to <task>
            hour = _hour24(int(groups[0]), groups[2])
            minute = int(groups[1] or 0)
            task = groups[6].strip()
            if hour is None or minute >= 60 or not task \
                    or _SECOND_TIME_RE.search(task):
                return None
            if groups[3]:
                due_lead36: dict[str, Any] = {
                    "kind": "day_at", "day": groups[3].lower(),
                    "hour": hour, "minute": minute}
            elif groups[4]:
                due_lead36 = {
                    "kind": "weekday_at",
                    "weekday": _WEEKDAY[groups[4].lower()],
                    "hour": hour, "minute": minute,
                    "allow_today": True}
            else:
                due_lead36 = {
                    "kind": "weekday_at",
                    "weekday": _WEEKDAY[groups[5].lower()],
                    "hour": hour, "minute": minute}
        else:  # <day> <clock> to <task>
            hour = _hour24(int(groups[1]),
                           groups[3] if len(groups) == 5 else groups[2])
            minute = int(groups[2] or 0) if len(groups) == 5 else 0
            task = groups[-1].strip()
            if hour is None or minute >= 60 or not task \
                    or _SECOND_TIME_RE.search(task):
                return None
            due_lead36 = {"kind": "day_at",
                          "day": groups[0].lower(),
                          "hour": hour, "minute": minute}
        return {"command": "reminder", "title": task[:200],
                "due": due_lead36}
    lead = re.match(
        r"in\s+(?:(\d+)\s*(?:minutes?|mins?)\s+(?:and\s+)?"
        r"(\d+)\s*(?:seconds?|secs?)"
        r"|(\d+)\s*days?\s+(?:and\s+)?(\d+)\s*(?:hours?|hrs?)"
        r"|(\d+)\s*weeks?\s+(?:and\s+)?(\d+)\s*days?"
        r"|(\d+)h(?:\s*(\d+)m)?|(\d+)(m|d|w))\s+to\s+(.+)$",
        title, flags=re.IGNORECASE)
    if lead:
        g = lead.groups()
        task = g[-1].strip()
        if g[0] is not None:
            seconds = int(g[0]) * 60 + int(g[1])
            due_lead36 = {"kind": "in_seconds", "seconds": seconds}
            valid = 1 <= seconds <= 60 * 60 * 24
        elif g[2] is not None:
            minutes = int(g[2]) * 60 * 24 + int(g[3]) * 60
            due_lead36 = {"kind": "in_minutes", "minutes": minutes}
            valid = 1 <= minutes <= 60 * 24 * 366
        elif g[4] is not None:
            minutes = (int(g[4]) * 7 + int(g[5])) * 60 * 24
            due_lead36 = {"kind": "in_minutes", "minutes": minutes}
            valid = 1 <= minutes <= 60 * 24 * 366
        elif g[6] is not None:
            minutes = int(g[6]) * 60 + int(g[7] or 0)
            due_lead36 = {"kind": "in_minutes", "minutes": minutes}
            valid = 1 <= minutes <= 60 * 24 * 366
        else:
            minutes = int(g[8]) * {"m": 1, "d": 60 * 24,
                                    "w": 7 * 60 * 24}[g[9].lower()]
            due_lead36 = {"kind": "in_minutes", "minutes": minutes}
            valid = 1 <= minutes <= 60 * 24 * 366
        if not valid or not task or _SECOND_TIME_RE.search(task):
            return None
        return {"command": "reminder", "title": task[:200],
                "due": due_lead36}

    # FIX6-JARVIS: leading time phrases ("remind me in 2 hours to
    # call", "remind me tomorrow to call") saved a no-time
    # reminder titled with the whole phrase. Same grammar, front.
    lead = re.match(
        r"in\s+(\d{1,3}(?:,\d{3})+|\d{1,4})\s*"
        # FIX22-E2E: "in 30 seconds to check the oven" is an
        # ordinary reminder (the timer grammar already took
        # seconds); it fell through to the model.
        r"(seconds?|secs?|minutes?|mins?|hours?|hrs?|days?)"
        r"\s+to\s+(.+)$", title, flags=re.IGNORECASE)
    if lead:
        amount = int(lead.group(1).replace(',', ''))
        unit = lead.group(2).lower()
        if unit.startswith("sec"):
            if not 1 <= amount <= 60 * 60 * 24:
                return None
            due_lead: dict[str, Any] = {"kind": "in_seconds",
                                        "seconds": amount}
        else:
            minutes = amount * (1 if unit.startswith("min") else
                                60 if unit.startswith(("hour", "hr"))
                                else 60 * 24)
            if not 1 <= minutes <= 60 * 24 * 366:
                return None
            due_lead = {"kind": "in_minutes", "minutes": minutes}
        if _SECOND_TIME_RE.search(lead.group(3)):
            return None  # FIX9-JARVIS compound stated times
        return {"command": "reminder",
                "title": lead.group(3).strip()[:200],
                "due": due_lead}
    lead = re.match(
        r"(tomorrow|today)(?:\s+at\s+(\d{1,2})(?::(\d{2}))?"
        r"\s*(am|pm)?)?\s+to\s+(.+)$", title, flags=re.IGNORECASE)
    if lead:
        hour = int(lead.group(2)) if lead.group(2) else 9
        minute = int(lead.group(3) or 0)
        hour = _hour24(hour, lead.group(4))
        if hour is None or minute >= 60:
            return None
        if _SECOND_TIME_RE.search(lead.group(5)):
            return None  # FIX9-JARVIS compound stated times
        return {"command": "reminder",
                "title": lead.group(5).strip()[:200],
                "due": {"kind": "day_at",
                        "day": lead.group(1).lower(),
                        "hour": hour, "minute": minute}}
    lead = re.match(
        r"at\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)\s+to\s+(.+)$",
        title, flags=re.IGNORECASE)
    if lead:
        hour = _hour24(int(lead.group(1)), lead.group(3))
        minute = int(lead.group(2) or 0)
        if hour is None or minute >= 60:
            return None
        if _SECOND_TIME_RE.search(lead.group(4)):
            return None  # FIX9-JARVIS compound stated times
        return {"command": "reminder",
                "title": lead.group(4).strip()[:200],
                "due": {"kind": "next_at", "hour": hour,
                        "minute": minute}}

    match = re.search(
        r"\s+in\s+(\d{1,3}(?:,\d{3})+|\d{1,4})\s*"
        r"(seconds?|secs?|minutes?|mins?|hours?|hrs?|days?)$",
        title, flags=re.IGNORECASE)
    if match:
        amount = int(match.group(1).replace(',', ''))
        unit = match.group(2).lower()
        if unit.startswith("sec"):
            valid = 1 <= amount <= 60 * 60 * 24
            due = {"kind": "in_seconds", "seconds": amount}
        else:
            minutes = amount * (1 if unit.startswith("min") else
                                60 if unit.startswith(("hour", "hr"))
                                else 60 * 24)
            valid = 1 <= minutes <= 60 * 24 * 366
            due = {"kind": "in_minutes", "minutes": minutes}
        if valid:
            title = title[:match.start()].strip()
        else:
            # FIX6-JARVIS: a stated-but-invalid time saved a
            # no-time reminder that would never announce.
            return None
    if due["kind"] == "none":
        # FIX34-BACKEND trailing twins of the leading forms
        # above, plus "call at 5pm tomorrow" (the day after
        # the clock time; "call tomorrow at 5pm" already
        # worked).
        match = re.search(
            r"\s+(?:(tomorrow|today)\s+)?at\s+(?:12\s+)?"
            r"(noon|midnight)(?:\s+(tomorrow|today))?$",
            title, flags=re.IGNORECASE)
        if match:
            hour = 12 if match.group(2).lower() == "noon" else 0
            day = match.group(1) or match.group(3)
            due = ({"kind": "day_at", "day": day.lower(),
                    "hour": hour, "minute": 0} if day else
                   {"kind": "next_at", "hour": hour, "minute": 0})
            title = title[:match.start()].strip()
    if due["kind"] == "none":
        # FIX36-BACKEND: trailing clock-before-day ("call at
        # 17:30 tomorrow" saved tomorrow 09:00 titled "call at
        # 17:30"; "call at 5 pm on monday" / "call tomorrow
        # 17:30" fell through / saved due-less). Same grammar
        # as the leading forms above.
        match = re.search(
            r"\s+at\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s+"
            r"(?:(tomorrow|today)|on\s+(monday|tuesday|wednesday|"
            r"thursday|friday|saturday|sunday)|next\s+(monday|"
            r"tuesday|wednesday|thursday|friday|saturday|sunday))$",
            title, flags=re.IGNORECASE) or re.search(
            r"\s+(tomorrow|today)\s+(\d{1,2})(?::(\d{2}))"
            r"\s*(am|pm)?$", title, flags=re.IGNORECASE) or re.search(
            r"\s+(tomorrow|today)\s+(\d{1,2})\s*(am|pm)$",
            title, flags=re.IGNORECASE)
        if match:
            groups = match.groups()
            if len(groups) == 6:
                hour = _hour24(int(groups[0]), groups[2])
                minute = int(groups[1] or 0)
                if hour is None or minute >= 60:
                    return None
                if groups[3]:
                    due = {"kind": "day_at",
                           "day": groups[3].lower(),
                           "hour": hour, "minute": minute}
                elif groups[4]:
                    due = {"kind": "weekday_at",
                           "weekday": _WEEKDAY[groups[4].lower()],
                           "hour": hour, "minute": minute,
                           "allow_today": True}
                else:
                    due = {"kind": "weekday_at",
                           "weekday": _WEEKDAY[groups[5].lower()],
                           "hour": hour, "minute": minute}
            else:
                hour = _hour24(
                    int(groups[1]),
                    groups[3] if len(groups) == 4 else groups[2])
                minute = (int(groups[2] or 0)
                          if len(groups) == 4 else 0)
                if hour is None or minute >= 60:
                    return None
                due = {"kind": "day_at", "day": groups[0].lower(),
                       "hour": hour, "minute": minute}
            title = title[:match.start()].strip()
    if due["kind"] == "none":
        # FIX36-BACKEND trailing twins of the compound/
        # abbreviated leading spans above.
        match = re.search(
            r"\s+in\s+(?:(\d+)\s*(?:minutes?|mins?)\s+"
            r"(?:and\s+)?(\d+)\s*(?:seconds?|secs?)"
            r"|(\d+)\s*days?\s+(?:and\s+)?(\d+)\s*(?:hours?|hrs?)"
            r"|(\d+)\s*weeks?\s+(?:and\s+)?(\d+)\s*days?"
            r"|(\d+)h(?:\s*(\d+)m)?|(\d+)(m|d|w))$",
            title, flags=re.IGNORECASE)
        if match:
            g = match.groups()
            if g[0] is not None:
                seconds = int(g[0]) * 60 + int(g[1])
                due = {"kind": "in_seconds", "seconds": seconds}
                valid = 1 <= seconds <= 60 * 60 * 24
            elif g[2] is not None:
                minutes = int(g[2]) * 60 * 24 + int(g[3]) * 60
                due = {"kind": "in_minutes", "minutes": minutes}
                valid = 1 <= minutes <= 60 * 24 * 366
            elif g[4] is not None:
                minutes = (int(g[4]) * 7 + int(g[5])) * 60 * 24
                due = {"kind": "in_minutes", "minutes": minutes}
                valid = 1 <= minutes <= 60 * 24 * 366
            elif g[6] is not None:
                minutes = int(g[6]) * 60 + int(g[7] or 0)
                due = {"kind": "in_minutes", "minutes": minutes}
                valid = 1 <= minutes <= 60 * 24 * 366
            else:
                minutes = int(g[8]) * {"m": 1, "d": 60 * 24,
                                        "w": 7 * 60 * 24}[g[9].lower()]
                due = {"kind": "in_minutes", "minutes": minutes}
                valid = 1 <= minutes <= 60 * 24 * 366
            if not valid:
                return None
            title = title[:match.start()].strip()
    if due["kind"] == "none":
        match = re.search(
            r"\s+at\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)"
            r"\s+(tomorrow|today)$", title, flags=re.IGNORECASE)
        if match:
            hour = _hour24(int(match.group(1)), match.group(3))
            minute = int(match.group(2) or 0)
            if hour is None or minute >= 60:
                return None
            due = {"kind": "day_at", "day": match.group(4).lower(),
                   "hour": hour, "minute": minute}
            title = title[:match.start()].strip()
    if due["kind"] == "none":
        match = re.search(
            r"\s+(?:by\s+)?(tomorrow|today)(?:\s+at\s+"
            r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?)?$",
            title, flags=re.IGNORECASE)
        if match:
            hour = int(match.group(2)) if match.group(2) else 9
            minute = int(match.group(3) or 0)
            hour = _hour24(hour, match.group(4))
            if hour is not None and minute < 60:
                due = {"kind": "day_at",
                       "day": match.group(1).lower(),
                       "hour": hour, "minute": minute}
                title = title[:match.start()].strip()
            elif match.group(2):
                return None  # stated time is invalid (FIX6-JARVIS)
    if due["kind"] == "none":
        match = re.search(
            r"\s+at\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)$",
            title, flags=re.IGNORECASE)
        if match:
            hour = _hour24(int(match.group(1)), match.group(3))
            minute = int(match.group(2) or 0)
            if hour is not None and minute < 60:
                due = {"kind": "next_at", "hour": hour,
                       "minute": minute}
                title = title[:match.start()].strip()
            else:
                return None  # stated time is invalid (FIX6-JARVIS)
    if due["kind"] == "none":
        # FIX35-BACKEND trailing twins of the compound-span and
        # 24-hour leading forms above.
        match = re.search(
            r"\s+in\s+(?:(\d+)\s*hours?\s+(?:and\s+)?(\d+)\s*minutes?"
            r"|an\s+hour\s+and\s+a\s+half"
            r"|one\s+and\s+a\s+half\s+hours?)$",
            title, flags=re.IGNORECASE)
        if match:
            minutes = (int(match.group(1)) * 60
                       + int(match.group(2))
                       if match.group(1) else 90)
            if not 1 <= minutes <= 60 * 24 * 366:
                return None
            due = {"kind": "in_minutes", "minutes": minutes}
            title = title[:match.start()].strip()
    if due["kind"] == "none":
        match = re.search(
            r"\s+at\s+(1[3-9]|2[0-3]|0\d):([0-5]\d)$",
            title, flags=re.IGNORECASE)
        if match:
            due = {"kind": "next_at", "hour": int(match.group(1)),
                   "minute": int(match.group(2))}
            title = title[:match.start()].strip()
    if due["kind"] == "none":
        # FIX23-E2E trailing twins of the leading forms above.
        match = re.search(
            r"\s+in\s+(half\s+an|half|quarter\s+of\s+an|"
            r"quarter|a\s+quarter|an?\s+half|an|a)\s+"
            r"(hour|minute|day)$",
            title, flags=re.IGNORECASE)
        if match:
            unit_minutes = {"hour": 60, "minute": 1,
                            "day": 60 * 24}[match.group(2).lower()]
            span = match.group(1).lower()
            minutes = (unit_minutes // 4 if "quarter" in span
                       else unit_minutes // 2 if "half" in span
                       else unit_minutes)
            due = {"kind": "in_minutes", "minutes": minutes}
            title = title[:match.start()].strip()
    if due["kind"] == "none":
        match = re.search(
            r"\s+(tomorrow|today)\s+"
            r"(morning|afternoon|evening|night)$",
            title, flags=re.IGNORECASE)
        if match:
            due = {"kind": "day_at", "day": match.group(1).lower(),
                   "hour": _DAY_PART_HOUR[match.group(2).lower()],
                   "minute": 0}
            title = title[:match.start()].strip()
    if due["kind"] == "none":
        match = re.search(r"\s+tonight$", title, flags=re.IGNORECASE)
        if match:
            due = {"kind": "day_at", "day": "today", "hour": 20,
                   "minute": 0}
            title = title[:match.start()].strip()
    if due["kind"] == "none":
        match = re.search(
            r"\s+at\s+(half|quarter)\s+(past|to)\s+(\d{1,2})"
            r"\s*(am|pm)$", title, flags=re.IGNORECASE)
        if match:
            hour = _hour24(int(match.group(3)), match.group(4))
            if hour is None:
                return None
            minute = 30 if match.group(1).lower() == "half" else 15
            if match.group(2).lower() == "to":
                hour, minute = (hour - 1) % 24, 60 - minute
            due = {"kind": "next_at", "hour": hour, "minute": minute}
            title = title[:match.start()].strip()
    if due["kind"] == "none":
        match = re.search(
            r"\s+this\s+(morning|afternoon|evening|night)$",
            title, flags=re.IGNORECASE)
        if match:
            due = {"kind": "day_at", "day": "today",
                   "hour": _DAY_PART_HOUR[match.group(1).lower()],
                   "minute": 0}
            title = title[:match.start()].strip()
    if due["kind"] == "none":
        match = re.search(r"\s+in\s+(\d+)\s+weeks?$", title,
                          flags=re.IGNORECASE) or re.search(
            r"\s+in\s+a\s+week$", title, flags=re.IGNORECASE)
        if match:
            weeks = int(match.group(1)) if match.lastindex else 1
            if not 1 <= weeks <= 52:
                return None
            due = {"kind": "in_minutes",
                   "minutes": weeks * 7 * 24 * 60}
            title = title[:match.start()].strip()
    if due["kind"] == "none":
        match = re.search(
            r"\s+in\s+(\d+)\.(\d+)\s*"
            r"(hours?|hrs?|minutes?|mins?)$", title,
            flags=re.IGNORECASE)
        if match:
            value = float(f"{match.group(1)}.{match.group(2)}")
            minutes = value * (60 if match.group(3).lower()
                               .startswith(("hour", "hr")) else 1)
            if minutes != int(minutes) or not 1 <= minutes <= 60 * 24 * 366:
                return None
            due = {"kind": "in_minutes", "minutes": int(minutes)}
            title = title[:match.start()].strip()
    if not title:
        return None
    # FIX9-JARVIS: two stated times ("call in 2 hours tomorrow",
    # "call tomorrow in 2 hours", "call at 5 pm in 2 hours") kept
    # one and buried the other in the title, so the reminder fired
    # at a time he did not ask for. Compound belongs to the model.
    if due["kind"] != "none" and _SECOND_TIME_RE.search(title):
        return None
    if due["kind"] == "none" and _UNSUPPORTED_TIME_RE.search(title):
        # FIX7-JARVIS: a stated time this grammar cannot honour
        # ("on Friday", "tonight", "in 2 weeks", "at 17:00",
        # "tomorrow morning") saved a no-time reminder that would
        # never announce, while the reply claimed no time was
        # given. Fall through to the model instead (FIX6 rule).
        return None
    return {"command": "reminder", "title": title[:200], "due": due}


# Time phrases a person plainly stated that the instant grammar
# does not parse. Weekday names only count with a time preposition
# or at the end, so "call Friday's client" stays a plain reminder.
_SECOND_TIME_RE = re.compile(
    r"(?:\b(?:tomorrow|today)(?!'s)\b"
    # FIX10-CHAT: \d+ not \d{1,4} — 'in 10000 days' slipped past
    # every time pattern and saved a no-time reminder.
    r"|\bin\s+\d+\s*(?:seconds?|secs?|minutes?|mins?|hours?|hrs?|days?)\b"
    r"|\bat\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)\b"
    # FIX11-CHAT: "by 5 pm tomorrow" / "at 5 in the evening
    # tomorrow" / "this evening at 5 pm" kept one time and buried
    # the other in the title, firing at an unasked time.
    r"|\b(?:by|before|around|about)\s+\d{1,2}(?::\d{2})?\s*"
    r"(?:am|pm)\b"
    r"|\bat\s+\d{1,2}\s+in\s+the\s+(?:morning|afternoon|evening)\b"
    r"|\b(?:this|next)\s+(?:morning|afternoon|evening|night)\b"
    r"|\bday\s+after\b"
    # FIX13-CHAT: a weekday / tonight / next-week / bare clock
    # time / "later today" beside a parsed time fired at the
    # parsed time with the stated one buried in the title.
    r"|\b(?:monday|tuesday|wednesday|thursday|friday|saturday|"
    r"sunday)(?!'s)\b|\btonight\b"
    r"|\bnext\s+(?:week|month|year)\b"
    r"|\b\d{1,2}(?::\d{2})?\s*(?:am|pm)\b"
    r"|\blater\s+(?:today|tonight)\b|\blater\s*$"
    r"|\b(?:half|quarter)\s+(?:past|to)\s+\d{1,2}\s*(?:am|pm)\b"
    # FIX34-BACKEND: noon/midnight, a week span or a decimal
    # span beside a parsed time is a second stated time.
    r"|\b(?:noon|midnight)\b|\bin\s+(?:\d+|a)\s+weeks?\b"
    r"|\bin\s+\d+\.\d+\s*(?:hours?|minutes?)\b"
    r"|\bin\s+the\s+(?:morning|afternoon|evening)\b)",
    re.IGNORECASE)

_RECURRING_RE = re.compile(
    r"(?:\bevery\s+(?:day|morning|afternoon|evening|night|week|"
    r"month|weekday|monday|tuesday|wednesday|thursday|friday|"
    r"saturday|sunday)\b|\b(?:daily|weekly|monthly)\s*$"
    r"|\b(?:daily|weekly|monthly)\s+at\b"
    # FIX35-BACKEND: a leading recurrence ("weekly to call",
    # "monthly to pay rent", "yearly to renew") saved a one-shot
    # due-less reminder titled with the recurrence; yearly/
    # annually trailing was not known at all. A task noun
    # ("send weekly report") is untouched: leading only.
    r"|^\s*(?:daily|weekly|monthly|yearly|annually)\b"
    r"|\b(?:yearly|annually)(?:\s*$|\s+at\b)"
    # FIX11-CHAT: each/every-N/twice-a-day recurrences saved a
    # one-shot no-time reminder, losing the recurrence silently.
    r"|\beach\s+(?:day|morning|afternoon|evening|night|week|month)\b"
    r"|\bevery\s+\d+\s+(?:days?|weeks?|months?|hours?)\b"
    r"|\b(?:once|twice|thrice|\d+\s+times)\s+a\s+"
    r"(?:day|week|month)\b|\bon\s+weekdays\b"
    # FIX13-CHAT: hourly / every-hour / every-N-minutes saved a
    # one-shot no-time reminder, losing the recurrence silently.
    r"|\bhourly\b|\bevery\s+(?:hour|minute)\b"
    r"|\bevery\s+\d+\s+(?:seconds?|secs?|minutes?|mins?)\b)",
    re.IGNORECASE)

_UNSUPPORTED_TIME_RE = re.compile(
    r"(?:\btonight\b|\bnext\s+(?:week|month|year)\b"
    r"|\bin\s+(?:a|an|one)\s+(?:minute|hour|day|week)\b"
    r"|\bin\s+\d+\s*(?:weeks?|months?|seconds?|secs?)\b"
    # FIX34-BACKEND: "in a month" / "in a fortnight" saved a
    # due-less reminder titled with the whole phrase (the
    # in-a-week sibling already refused).
    r"|\bin\s+(?:a|an|one)\s+(?:month|year|fortnight)\b"
    r"|\bin\s+\d+\s*(?:years?|fortnights?)\b"
    r"|\bat\s+\d{1,2}:\d{2}\b(?!\s*(?:am|pm)\b)"
    r"|\b(?:tomorrow|today)\s+(?:morning|afternoon|evening|night)\b"
    r"|\bon\s+(?:monday|tuesday|wednesday|thursday|friday|"
    r"saturday|sunday)\b"
    r"|\b(?:monday|tuesday|wednesday|thursday|friday|saturday|"
    r"sunday)\s+(?:morning|afternoon|evening|night)\b"
    # FIX8-CHAT: more stated times this grammar cannot honour —
    # 'at 5' (no am/pm), noon/midnight, next/this <day part>,
    # 'by Friday', a calendar date, 'before/around 5 pm',
    # 'in half an hour', 'after lunch'. Each used to save a
    # no-time reminder that would never announce.
    r"|\bat\s+(?:noon|midnight)\b"
    r"|\bat\s+\d{1,2}(?::\d{2})?\s*$"
    r"|^at\s+\d{1,2}(?::\d{2})?\s+to\b"
    # FIX37-BACKEND: "at five to call" / "call at five" saved
    # due-less titled with the time ("at 5 to call" refused,
    # "at five pm" parses) — a word hour with no am/pm is the
    # same ambiguous stated time.
    r"|\bat\s+(?:one|two|three|four|five|six|seven|eight|"
    r"nine|ten|eleven|twelve)(?:\s+to\b|\s*$)"
    r"|\bat\s+\d{1,2}\s+in\s+the\s+(?:morning|afternoon|evening)\b"
    r"|\bnext\s+(?:monday|tuesday|wednesday|thursday|friday|"
    r"saturday|sunday|weekend)\b"
    r"|\bthis\s+(?:morning|afternoon|evening|night|weekend)\b"
    r"|\bby\s+(?:monday|tuesday|wednesday|thursday|friday|"
    r"saturday|sunday|tomorrow|tonight)\b"
    r"|\bon\s+\d{1,2}(?:st|nd|rd|th)?\s+(?:jan|feb|mar|apr|may|"
    r"jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\b"
    r"|\b(?:before|around|about|by)\s+\d{1,2}(?::\d{2})?\s*"
    r"(?:am|pm)\b"
    r"|\bin\s+(?:half\s+an|a\s+few|a\s+couple(?:\s+of)?)\s+"
    r"(?:minutes?|hours?)\b"
    r"|\bin\s+\d+\.\d+\s*(?:minutes?|hours?)\b"
    r"|\bafter\s+(?:lunch|dinner|breakfast)\b"
    # FIX9-JARVIS: "on 5th" (ordinal date) and a stated time buried
    # mid-title ("call in 2 hours and email mom" — the time is not
    # at the end, so nothing was honoured) saved no-time reminders.
    r"|\bon\s+(?:the\s+)?\d{1,2}(?:st|nd|rd|th)\b"
    r"|\bin\s+\d+\s*(?:minutes?|mins?|hours?|hrs?|days?)\b"
    r"|\bat\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)\b"
    # FIX11-CHAT: spelled-out times ("in two hours", "at five
    # pm"), month-first dates ("on Dec 12"), an incomplete
    # "in 2", and "next day" / "day after tomorrow" all saved
    # no-time reminders that would never announce.
    r"|\bin\s+(?:two|three|four|five|six|seven|eight|nine|ten|"
    r"eleven|twelve|fifteen|twenty|thirty|forty|fifty|sixty)\s+"
    r"(?:minutes?|mins?|hours?|hrs?|days?|weeks?)\b"
    r"|\bat\s+(?:one|two|three|four|five|six|seven|eight|nine|"
    r"ten|eleven|twelve)(?::\d{2})?\s*(?:am|pm)\b"
    r"|\bon\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|"
    r"nov|dec)[a-z]*\s+\d{1,2}(?:st|nd|rd|th)?\b"
    r"|\bin\s+\d+\s*$|\bnext\s+day\b"
    r"|\bday\s+after\s+tomorrow\b"
    # FIX13-CHAT: dot times, bare/this weekday, in-the-morning,
    # after/around a clock time, years, numeric/ISO dates, a
    # leading tomorrow/today with no "to", "in half hour" and
    # "tomorrow 5 pm" all saved no-time reminders.
    r"|\bat\s+\d{1,2}\.\d{2}\s*(?:am|pm)\b"
    r"|\b(?:monday|tuesday|wednesday|thursday|friday|saturday|"
    r"sunday)(?!'s)\s*$"
    r"|\b(?:this|next)\s+(?:monday|tuesday|wednesday|thursday|"
    r"friday|saturday|sunday)\b"
    r"|\bin\s+the\s+(?:morning|afternoon|evening)\b"
    r"|\bafter\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)\b"
    r"|\b(?:around|about)\s+\d{1,2}(?::\d{2})?\s*$"
    r"|\bin\s+\d+\s*years?\b|\bin\s+(?:a|an|one)\s+year\b"
    r"|\bon\s+\d{1,2}/\d{1,2}(?:/\d{2,4})?\b"
    r"|\bon\s+\d{4}-\d{2}-\d{2}\b"
    r"|^(?:tomorrow|today)\s+(?!at\b|\d)"
    r"|\bin\s+half\s+(?:an\s+)?hour\b"
    # FIX23-E2E: "at half past five" (no am/pm) saved a due-less
    # reminder titled with the whole phrase.
    r"|\b(?:half|quarter)\s+(?:past|to)\s+(?:\d{1,2}|one|two|three|"
    r"four|five|six|seven|eight|nine|ten|eleven|twelve)\b"
    r"(?!\s*(?:am|pm)\b)"
    r"|\b(?:tomorrow|today)\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)\b"
    r"|\b\d{1,2}(?::\d{2})?\s*(?:am|pm)\s+(?:tomorrow|today)\b"
    # FIX35-BACKEND: "at 5 o'clock" / "call at five o'clock"
    # saved a due-less reminder titled with the stated time —
    # no am/pm, so ambiguous like bare "at 5": refuse whole.
    r"|\b(?:at\s+)?(?:\d{1,2}|one|two|three|four|five|six|"
    r"seven|eight|nine|ten|eleven|twelve)\s+o'clock\b"
    r"(?!\s*(?:am|pm)\b)"
    # FIX40-BACKEND: the apostrophe-less o-clock spellings
    # with no am/pm, and a compact clock that is not a time
    # ("at 2460" — valid ones were rewritten above), saved
    # due-less reminders titled with the stated time.
    r"|\b(?:at\s+)?(?:\d{1,2}|one|two|three|four|five|six|"
    r"seven|eight|nine|ten|eleven|twelve)\s+o\s?clock\b"
    r"(?!\s*(?:am|pm)\b)"
    r"|\bat\s+\d{3,4}\b"
    # FIX36-BACKEND: a unit-less span ("in 5 to call"), a vague
    # stated time ("later/soon to call", "call later", "in a
    # bit/while"), "before dinner" (after-dinner twin) and a
    # bare dot clock ("at 5.30", no am/pm) saved due-less
    # reminders titled with the stated time.
    r"|\bin\s+\d+\s+to\b"
    r"|^(?:later|soon)\s+to\b|\b(?:later|soon)\s*$"
    r"|\blater\s+(?:today|tonight)\b"
    r"|\bin\s+a\s+(?:bit|while)\b"
    r"|\bbefore\s+(?:lunch|dinner|breakfast)\b"
    r"|\bat\s+\d{1,2}\.\d{2}\b(?!\s*(?:am|pm)\b)"
    # P51B87-B: "tomorrow 5 to call" / "call tomorrow 5" — a
    # bare hour after the day is the same ambiguous clock as
    # "at 5"; it saved a due-less reminder titled whole.
    r"|^(?:tomorrow|today)\s+\d{1,2}(?::\d{2})?\s+to\b"
    r"|\b(?:tomorrow|today)\s+\d{1,2}\s*$)",
    re.IGNORECASE)


def _hour24(hour: int, meridiem: str | None) -> int | None:
    if meridiem:
        if not 1 <= hour <= 12:
            return None
        if meridiem.lower() == "pm" and hour != 12:
            return hour + 12
        if meridiem.lower() == "am" and hour == 12:
            return 0
        return hour
    return hour if 0 <= hour <= 23 else None


def _due_at(due: dict[str, Any],
            now_local: datetime) -> datetime | None:
    """Resolve a due spec to a naive-UTC instant (life_data shape).

    ``now_local`` is this computer's local time; the reminder is
    for the person at this computer, so 'at 5 pm' means 5 pm here.
    """
    kind = due.get("kind")
    if kind == "in_seconds":
        local = now_local + timedelta(seconds=int(due["seconds"]))
    elif kind == "in_minutes":
        local = now_local + timedelta(minutes=int(due["minutes"]))
    elif kind == "day_at":
        local = now_local.replace(hour=int(due["hour"]),
                                  minute=int(due["minute"]),
                                  second=0, microsecond=0)
        if due.get("day") == "tomorrow":
            local += timedelta(days=1)
        elif local <= now_local:
            # FIX5-JARVIS: "today at 9 am" said at noon created a
            # past-due reminder that told immediately; next_at
            # already rolled forward — day_at now does too.
            local += timedelta(days=1)
    elif kind == "weekday_at":
        # FIX24-E2E: next <weekday> — strictly future occurrence.
        local = now_local.replace(hour=int(due["hour"]),
                                  minute=int(due["minute"]),
                                  second=0, microsecond=0)
        ahead = (int(due["weekday"]) - now_local.weekday()) % 7
        # FIX26-E2E: "on friday" said on Friday before the time
        # means today; "next friday" stays strictly future.
        if ahead == 0 and due.get("allow_today") \
                and local > now_local:
            pass
        else:
            local += timedelta(days=ahead or 7)
            if local <= now_local:
                local += timedelta(days=7)
    elif kind == "in_days_at":
        local = (now_local + timedelta(days=int(due["days"]))).replace(
            hour=int(due["hour"]), minute=int(due["minute"]),
            second=0, microsecond=0)
    elif kind == "next_at":
        local = now_local.replace(hour=int(due["hour"]),
                                  minute=int(due["minute"]),
                                  second=0, microsecond=0)
        if local <= now_local:
            local += timedelta(days=1)
    else:
        return None
    return local.astimezone(UTC).replace(tzinfo=None)


def _spoken_result(exact: str) -> str:
    """FIX14-E2E: the calculator's exact fraction is right for a
    tool result, wrong read aloud — '5.5 + 1 = 13/2'. A terminating
    decimal is spoken as the decimal; a repeating one keeps the
    exact fraction with a plain approximation beside it."""
    from fractions import Fraction  # noqa: PLC0415 — lazy, rare path

    try:
        value = Fraction(exact)
    except (ValueError, ZeroDivisionError):
        return exact
    if value.denominator == 1:
        return str(value.numerator)
    rest = value.denominator
    for prime in (2, 5):
        while rest % prime == 0:
            rest //= prime
    if rest == 1:
        text = f"{float(value):.10f}".rstrip("0").rstrip(".")
        return text
    approx = f"{float(value):.4f}".rstrip("0").rstrip(".")
    return f"{approx} (exactly {exact})"


def _result(command: str, message: str, **extra: Any) -> dict:
    return {"handled": True, "command": command,
            "message": message, "model_used": False, **extra}


async def run_instant_command(  # noqa: PLR0911, PLR0912, PLR0915 — one branch per command
        db: Any, *, user_id: str, text: str,
        now_local: datetime | None = None) -> dict[str, Any]:
    """Execute one instant command, or ``{"handled": False}``.

    Owner-scoped; the caller commits. No model, no network.
    """
    plan = parse_instant_command(text)
    if plan is None:
        return {"handled": False, "model_used": False}
    command = plan["command"]
    moment = now_local or datetime.now().astimezone()

    if command == "help":
        return _result(command, _HELP)
    if command == "greeting":
        return _result(command, {
            "hello": "Namaste! I am Sangam, your all-in-one "
                     "workspace. Ask me anything, or say "
                     "\u201chelp\u201d to see what works "
                     "instantly, even without a model.",
            "identity": "I am Sangam — your all-in-one "
                        "workspace for chat, documents, tasks, "
                        "calendar, automations and more, on "
                        "this computer.",
            "status": "I am here and working. Say \u201chelp\u201d "
                      "for instant commands, or just ask.",
            "thanks": "You are welcome. I am here whenever "
                      "you need me.",
            "bye": "Goodbye for now. Your work stays saved "
                   "here in Sangam.",
            "night": "Good night. Your work stays saved "
                     "here in Sangam \u2014 see you tomorrow.",
        }[plan["kind"]])
    if command == "theme":
        value = plan["value"]
        return _result(
            command,
            "Dark mode is on (Ink theme)." if value == "dark"
            else "Light mode is on (Paper theme).",
            visible_action={"kind": "setting_changed",
                            "key": "theme", "value": value},
            undo_action={"kind": "setting", "key": "theme",
                         "value": "light" if value == "dark"
                         else "dark"})
    if command == "stop":
        return _result(
            command, "Stopped speaking.",
            visible_action={"kind": "stop_speaking"})
    if command == "undo":
        # FIX19-E2E: instant note/reminder creates are journaled
        # (below), so "undo" works after a reload, in another tab
        # or by voice — not only while the frontend still holds
        # its session handle. Undo the newest pending journal
        # entry; nothing pending stays an honest plain answer.
        if db is not None:
            from .undo_journal import (  # noqa: PLC0415 — lazy
                UndoError,
                list_entries,
                undo_entry,
            )

            # Scope stays instant actions only: a spoken "undo"
            # must not silently reverse an agent/manual journal
            # entry (those keep their card/API undo paths).
            entries = await list_entries(db, user_id, limit=50)
            instant = [e for e in entries
                       if e.get("actor") == "instant"]
            last_error = None
            for entry in instant:
                try:
                    result = await undo_entry(
                        db, user_id, entry["id"], via="instant")
                except UndoError as exc:
                    # e.g. already deleted by hand — try the next
                    # instant action instead of getting stuck.
                    last_error = exc
                    continue
                return _result(command,
                               f"Undone. {result['message']}")
            if last_error is not None:
                return _result(command, str(last_error))
        return _result(command, _UNDO_ANSWER)
    if command == "wake_word":
        return _result(command, _WAKE_ANSWER)
    if command == "listening_status":
        return _result(command, _LISTENING_ANSWER)
    if command == "os_unavailable":
        return _result(command, _OS_ANSWER)
    if command == "spoken_replies":
        value = bool(plan["value"])
        return _result(
            command,
            "Spoken replies are on. Sangam will read replies "
            "aloud by default; voice conversation always speaks."
            if value else
            "Spoken replies are off. Voice conversation still "
            "speaks while it is on.",
            visible_action={"kind": "setting_changed",
                            "key": "voiceAutoSpeak",
                            "value": value},
            undo_action={"kind": "setting",
                         "key": "voiceAutoSpeak",
                         "value": not value})
    if command == "time":
        return _result(command, (
            f"It is {moment:%I:%M %p} on this computer "
            f"({moment:%A, %d %B %Y}).").replace(" 0", " "))
    if command == "date":
        offset = int(plan.get("offset_days") or 0)
        day = moment + timedelta(days=offset)
        # P51B13-B: a general offset ("aaj se 10 din baad")
        # was labelled "Today is <that date>" — wrong day
        # named as today.
        label = ("Tomorrow is" if offset == 1 else
                 "Day after tomorrow is" if offset == 2
                 else "Yesterday was" if offset == -1
                 else f"{offset} days from today is" if offset > 0
                 else f"{-offset} days ago was" if offset < 0
                 else "Today is")
        return _result(command, (
            f"{label} {day:%A, %d %B %Y} on this computer."))
    if command == "constant":
        return _result(command, "Pi (π) is about 3.1415926536.")
    if command == "days_between":
        from datetime import date as _date  # noqa: PLC0415 — lazy

        try:
            first = _date.fromisoformat(plan["start"])
            last = _date.fromisoformat(plan["end"])
        except ValueError:
            return _result(
                command,
                "That date does not exist — please check the "
                "day and month and ask again.")
        span = abs((last - first).days)
        noun = "day" if span == 1 else "days"
        return _result(
            command,
            f"There are {span} {noun} between "
            f"{first:%d %B %Y} and {last:%d %B %Y}.")
    if command == "gcd_lcm":
        import math  # noqa: PLC0415 — lazy: rare path

        a, b = int(plan["a"]), int(plan["b"])
        if plan["kind"] == "lcm":
            return _result(command,
                           f"The LCM of {a} and {b} is {math.lcm(a, b)}.")
        return _result(command,
                       f"The GCD of {a} and {b} is {math.gcd(a, b)}.")
    if command == "prime_check":
        n = int(plan["value"])
        is_prime = n >= 2 and all(
            n % d for d in range(2, int(n ** 0.5) + 1))
        # P51B108-B: bhajya (composite) ask must answer the
        # question asked, not only "not prime" (1 is neither).
        if plan.get("kind") == "composite":
            if n > 1 and not is_prime:
                return _result(
                    command,
                    f"Yes, {n} is a composite (bhajya) number.")
            return _result(
                command,
                f"No, {n} is not a composite (bhajya) number"
                + (" — it is prime." if is_prime
                   else " — it is neither prime nor composite."))
        return _result(command, f"Yes, {n} is a prime number."
                       if is_prime else f"No, {n} is not a prime number.")
    if command == "parity_check":
        n = int(plan["value"])
        is_even = n % 2 == 0
        want_even = plan["kind"] == "even"
        word = "even (sam)" if is_even else "odd (visham)"
        return _result(
            command,
            f"{'Yes' if is_even == want_even else 'No'}, "
            f"{n} is {word}.")
    if command == "leap_year":
        import calendar  # noqa: PLC0415 — lazy: rare path

        year = int(plan["year"] or moment.year)
        return _result(command, f"Yes, {year} is a leap year."
                       if calendar.isleap(year)
                       else f"No, {year} is not a leap year.")
    if command == "days_until":
        from datetime import date as _date  # noqa: PLC0415 — lazy

        try:
            end = _date.fromisoformat(plan["end"])
        except ValueError:
            return _result(
                command,
                "That date does not exist — please check the "
                "day and month and ask again.")
        span = (end - moment.date()).days
        if span > 0:
            noun = "day" if span == 1 else "days"
            return _result(command, f"There are {span} {noun} until "
                                    f"{end:%d %B %Y}.")
        if span == 0:
            return _result(command, f"{end:%d %B %Y} is today.")
        noun = "day" if span == -1 else "days"
        return _result(command, f"{end:%d %B %Y} was {-span} {noun} ago.")
    if command == "roman":
        n = int(plan["value"])
        table = [(1000, "M"), (900, "CM"), (500, "D"), (400, "CD"),
                 (100, "C"), (90, "XC"), (50, "L"), (40, "XL"),
                 (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]
        out, rest = "", n
        for value, glyph in table:
            while rest >= value:
                out += glyph
                rest -= value
        return _result(command, f"{n} in Roman numerals is {out}.")
    if command == "base_convert":
        n = int(plan["value"])
        if plan["kind"] == "hex":
            return _result(command,
                           f"{n} in hexadecimal is {n:X}.")
        return _result(command, f"{n} in binary is {n:b}.")
    if command in ("coin_flip", "dice_roll"):
        import secrets  # noqa: PLC0415 — OS random, never stored

        if command == "coin_flip":
            side = "Heads" if secrets.randbelow(2) == 0 else "Tails"
            return _result(command, f"{side}.")
        return _result(command,
                       f"You rolled a {secrets.randbelow(6) + 1}.")
    # FIX29-E: execution for the everyday spoken forms above.
    if command == "weekday":
        from datetime import date as _date  # noqa: PLC0415 — lazy

        try:
            # P51B101-B: named day with no year ("15 august ko
            # kaun sa din hai") means this year; the reply
            # states the full date either way.
            day = (_date.fromisoformat(plan["date"])
                   if plan.get("date") else
                   _date(moment.year, plan["month"], plan["day"]))
        except ValueError:
            return _result(
                command,
                "That date does not exist — please check the "
                "day and month and ask again.")
        return _result(command, f"{day:%d %B %Y} is a {day:%A}.")
    if command == "emi":
        principal = float(plan["principal"])
        monthly_rate = float(plan["rate"]) / 1200
        months = int(plan["months"])
        if monthly_rate == 0:
            emi_value = principal / months
        else:
            factor = (1 + monthly_rate) ** months
            emi_value = principal * monthly_rate * factor / (factor - 1)
        return _result(
            command,
            f"The monthly EMI for ₹{principal:,.0f} at "
            f"{plan['rate']:g} percent for {months} months is "
            f"₹{emi_value:,.2f}.")
    if command == "number_words":
        return _result(
            command,
            f"{plan['value']:,} in words is "
            f"{_indian_number_words(int(plan['value']))}.")
    if command == "random_number":
        import secrets  # noqa: PLC0415 — OS random, never stored

        lo, hi = int(plan["lo"]), int(plan["hi"])
        return _result(
            command,
            f"Your random number between {lo} and {hi} is "
            f"{lo + secrets.randbelow(hi - lo + 1)}.")
    if command == "round_number":
        places = int(plan["places"])
        return _result(
            command,
            f"{plan['value']:g} rounded to {places} decimal "
            f"{'place' if places == 1 else 'places'} is "
            f"{round(float(plan['value']), places):.{places}f}.")
    if command == "absolute_value":
        value = float(plan["value"])
        return _result(
            command,
            f"The absolute value of {value:g} is {abs(value):g}.")
    if command == "reciprocal":
        value = float(plan["value"])
        return _result(
            command,
            f"The reciprocal of {value:g} is {1 / value:.6g}.")
    if command == "unit_span":
        small, big = plan["small"], plan["big"]
        # FIX32-E2E: months/weeks are calendar units, not fixed
        # seconds — answer plainly instead of fake precision.
        if (small, big) in (("month", "year"), ("week", "year"),
                            ("week", "month"), ("day", "month")):
            answer = {("month", "year"): "There are 12 months "
                      "in a year.",
                      ("week", "year"): "There are about 52 "
                      "weeks in a year (52 weeks and 1 day).",
                      ("week", "month"): "A month has about "
                      "4 weeks — 4 weeks and a few days, "
                      "depending on the month.",
                      ("day", "month"): "A month has 28 to 31 "
                      "days, depending on the month."}[(small, big)]
            return _result(command, answer)
        seconds = {"second": 1, "minute": 60, "hour": 3600,
                   "day": 86400, "week": 604800, "year": 31536000}
        count = seconds[big] / seconds[small]
        shown = f"{count:,.0f}" if count == int(count) else f"{count:g}"
        note = " (365 days)" if big == "year" else ""
        return _result(
            command,
            f"There are {shown} {small}s in a {big}{note}.")
    # FIX33-E2E execution for the everyday text/number tools.
    if command == "times_table":
        n = int(plan["value"])
        rows = ", ".join(f"{n} x {i} = {n * i}"
                         for i in range(1, 11))
        return _result(command, f"Table of {n}: {rows}.")
    if command == "prime_list":
        limit = int(plan["value"])
        sieve = [True] * (limit + 1)
        for d in range(2, int(limit ** 0.5) + 1):
            if sieve[d]:
                sieve[d * d::d] = [False] * len(sieve[d * d::d])
        found = [str(i) for i in range(2, limit + 1) if sieve[i]]
        return _result(
            command,
            f"Prime numbers up to {limit}: {', '.join(found)}.")
    if command == "spell_word":
        word = plan["word"]
        return _result(
            command,
            f"{word} is spelled {'-'.join(word)}.")
    if command == "reverse_text":
        text = plan["text"]
        return _result(
            command, f"{text} reversed is {text[::-1]}.")
    if command == "case_text":
        text = plan["text"]
        # FIX36-E2E: capitalise/title-case joins upper/lower.
        changed = (text.upper() if plan["kind"] == "uppercase"
                   else text.title()
                   if plan["kind"] == "capitalise"
                   else text.lower())
        return _result(command, changed)
    if command == "word_count":
        count = len(plan["text"].split())
        noun = "word" if count == 1 else "words"
        return _result(command, f"That is {count} {noun}.")
    if command == "month_days":
        import calendar as _calendar  # noqa: PLC0415 — lazy

        months = {name.lower(): i for i, name in
                  enumerate(_calendar.month_name) if name}
        month = months[plan["month"]]
        year = int(plan["year"] or moment.year)
        days = _calendar.monthrange(year, month)[1]
        return _result(
            command,
            f"{plan['month'].title()} {year} has {days} days.")
    if command == "morse_code":
        codes = {
            "a": ".-", "b": "-...", "c": "-.-.", "d": "-..",
            "e": ".", "f": "..-.", "g": "--.", "h": "....",
            "i": "..", "j": ".---", "k": "-.-", "l": ".-..",
            "m": "--", "n": "-.", "o": "---", "p": ".--.",
            "q": "--.-", "r": ".-.", "s": "...", "t": "-",
            "u": "..-", "v": "...-", "w": ".--", "x": "-..-",
            "y": "-.--", "z": "--..", "0": "-----",
            "1": ".----", "2": "..---", "3": "...--",
            "4": "....-", "5": ".....", "6": "-....",
            "7": "--...", "8": "---..", "9": "----.",
        }
        words = [" ".join(codes[ch] for ch in word)
                 for word in plan["text"].split()]
        return _result(
            command,
            f"{plan['text'].upper()} in Morse code is "
            f"{' / '.join(words)}.")
    if command == "bmi":
        weight = float(plan["weight_kg"])
        height_m = float(plan["height_m"])
        value = weight / (height_m * height_m)
        band = ("underweight (below 18.5)" if value < 18.5 else
                "in the healthy range (18.5-24.9)"
                if value < 25 else
                "in the overweight range (25-29.9)"
                if value < 30 else
                "in the obese range (30 or above)")
        return _result(
            command,
            f"Your BMI is {value:.1f} ({weight:g} kg, "
            f"{height_m * 100:g} cm) \\u2014 {band}. "
            "This is a plain calculation, not medical advice.")
    # FIX35-E2E execution for the demo-day tools above.
    if command == "geometry":
        import math  # noqa: PLC0415 — lazy: rare path

        a, b, kind = plan["a"], plan["b"], plan["kind"]
        if kind == "area_circle":
            label, value = (f"Area of a circle with radius {a:g}",
                            math.pi * a * a)
        elif kind == "circumference":
            label, value = (
                f"Circumference of a circle with radius {a:g}",
                2 * math.pi * a)
        elif kind == "area_square":
            label, value = (f"Area of a square with side {a:g}",
                            a * a)
        elif kind == "perimeter_square":
            label, value = (
                f"Perimeter of a square with side {a:g}", 4 * a)
        elif kind == "area_rectangle":
            label, value = (f"Area of a rectangle {a:g} by {b:g}",
                            a * b)
        elif kind == "perimeter_rectangle":
            label, value = (
                f"Perimeter of a rectangle {a:g} by {b:g}",
                2 * (a + b))
        elif kind == "volume_cube":
            label, value = (f"Volume of a cube with side {a:g}",
                            a ** 3)
        elif kind == "volume_sphere":
            label, value = (
                f"Volume of a sphere with radius {a:g}",
                4 / 3 * math.pi * a ** 3)
        elif kind == "surface_cube":
            label, value = (
                f"Surface area of a cube with side {a:g}",
                6 * a * a)
        elif kind == "surface_sphere":
            label, value = (
                f"Surface area of a sphere with radius {a:g}",
                4 * math.pi * a * a)
        elif kind == "volume_cylinder":
            label, value = (
                f"Volume of a cylinder with radius {a:g} and "
                f"height {b:g}", math.pi * a * a * b)
        elif kind == "volume_cuboid":
            c = plan["c"]
            label, value = (
                f"Volume of a cuboid {a:g} by {b:g} by {c:g}",
                a * b * c)
        elif kind == "hypotenuse":
            label, value = (
                f"Hypotenuse of a triangle with sides {a:g} "
                f"and {b:g}", math.hypot(a, b))
        else:
            label, value = (
                f"Area of a triangle with base {a:g} and "
                f"height {b:g}", a * b / 2)
        shown = (str(int(value)) if value == int(value)
                 else f"{value:.2f}".rstrip("0").rstrip("."))
        return _result(command, f"{label} is {shown}.")
    if command == "even_odd":
        value = int(plan["value"])
        kind = "even" if value % 2 == 0 else "odd"
        return _result(command, f"{value} is {kind}.")
    if command == "palindrome":
        text = plan["text"]
        squashed = "".join(ch for ch in text.lower()
                           if ch.isalnum())
        yes = bool(squashed) and squashed == squashed[::-1]
        return _result(
            command,
            f"Yes, {text} is a palindrome." if yes
            else f"No, {text} is not a palindrome.")
    if command == "multiples":
        step, limit = int(plan["step"]), int(plan["limit"])
        found = [str(n) for n in range(step, limit + 1, step)]
        return _result(
            command,
            f"Multiples of {step} up to {limit}: "
            f"{', '.join(found)}.")
    if command == "fibonacci":
        seq, x, y = [], 0, 1
        for _ in range(int(plan["count"])):
            seq.append(str(x))
            x, y = y, x + y
        return _result(
            command,
            f"First {plan['count']} Fibonacci numbers: "
            f"{', '.join(seq)}.")
    if command == "trig":
        import math  # noqa: PLC0415 — lazy: rare path

        fn = {"sin": math.sin, "cos": math.cos,
              "tan": math.tan}[plan["kind"]]
        value = fn(math.radians(float(plan["degrees"])))
        shown = f"{value:.4f}".rstrip("0").rstrip(".")
        if shown in ("-0", ""):
            shown = "0"
        return _result(
            command,
            f"{plan['kind']} {plan['degrees']:g} degrees "
            f"is {shown}.")
    # FIX36-E2E execution for the demo-day tools above.
    if command == "factors":
        value = int(plan["value"])
        found = [str(d) for d in range(1, int(value ** 0.5) + 1)
                 if value % d == 0]
        found += [str(value // int(d)) for d in reversed(found)
                  if int(d) * int(d) != value]
        return _result(
            command,
            f"Factors of {value}: {', '.join(found)}.")
    if command == "extreme":
        values = plan["values"]
        pick = (max(values) if plan["kind"] in (
            "largest", "biggest", "greatest", "highest",
            "maximum") else min(values))
        shown = str(int(pick)) if pick == int(pick) else f"{pick:g}"
        listed = ", ".join(
            str(int(v)) if v == int(v) else f"{v:g}"
            for v in values)
        return _result(
            command,
            f"The {plan['kind']} of {listed} is {shown}.")
    if command == "vowel_count":
        text = plan["text"]
        count = sum(1 for ch in text.lower() if ch in "aeiou")
        noun = "vowel" if count == 1 else "vowels"
        return _result(
            command, f"That has {count} {noun}.")
    if command == "letter_count":
        text = plan["text"]
        count = sum(1 for ch in text if ch.isalpha())
        noun = "letter" if count == 1 else "letters"
        return _result(
            command, f"That has {count} {noun}.")
    if command == "next_prime":
        candidate = int(plan["value"]) + 1
        while True:
            if candidate >= 2 and all(
                    candidate % d
                    for d in range(2, int(candidate ** 0.5) + 1)):
                break
            candidate += 1
        return _result(
            command,
            f"The next prime after {plan['value']} "
            f"is {candidate}.")
    # FIX37-E2E execution for the demo-day tools above.
    if command == "stats_list":
        values = sorted(plan["values"])
        listed = ", ".join(
            str(int(v)) if v == int(v) else f"{v:g}"
            for v in plan["values"])
        if plan["kind"] == "median":
            mid = len(values) // 2
            pick = values[mid] if len(values) % 2 else \
                (values[mid - 1] + values[mid]) / 2
            shown = str(int(pick)) if pick == int(pick) \
                else f"{pick:g}"
            return _result(
                command, f"The median of {listed} is {shown}.")
        if plan["kind"] == "range":
            pick = values[-1] - values[0]
            shown = str(int(pick)) if pick == int(pick) \
                else f"{pick:g}"
            return _result(
                command, f"The range of {listed} is {shown}.")
        counts = {v: plan["values"].count(v)
                  for v in set(plan["values"])}
        best = max(counts.values())
        if best == 1 and len(plan["values"]) > 1:
            return _result(
                command,
                f"No number repeats in {listed}, "
                "so there is no mode.")
        modes = sorted(v for v, c in counts.items() if c == best)
        shown = ", ".join(
            str(int(v)) if v == int(v) else f"{v:g}"
            for v in modes)
        noun = "mode" if len(modes) == 1 else "modes"
        return _result(
            command,
            f"The {noun} of {listed} is {shown} "
            f"(appears {best} time{'s' if best != 1 else ''}).")
    if command == "analyze_numbers":
        # FIX42-B: deterministic Analyze — shown calculation,
        # plain meaning, honest missing/unsure. No model used.
        pairs = plan["pairs"]
        values = [value for _label, value in pairs]
        ordered = sorted(values)
        total = sum(values)
        average = total / len(values)
        mid = len(ordered) // 2
        median = ordered[mid] if len(ordered) % 2 else \
            (ordered[mid - 1] + ordered[mid]) / 2
        low_pair = min(pairs, key=lambda pair: pair[1])
        high_pair = max(pairs, key=lambda pair: pair[1])

        def _shown(value: float) -> str:
            return str(int(value)) if value == int(value) \
                else f"{value:.2f}".rstrip("0").rstrip(".")

        def _named(pair: tuple) -> str:
            return (f"{pair[0]} ({_shown(pair[1])})"
                    if pair[0] else _shown(pair[1]))

        listed = ", ".join(_named(pair) for pair in pairs)
        topic = f" for {plan['topic']}" if plan.get("topic") \
            else ""
        if len(pairs) == 1:
            # RM-A: one number cannot show a total/average/change
            # worth the name — say what to give, with an example.
            return _result(
                command,
                f"One number{topic} is not enough to analyze: "
                f"{listed}. Give at least two numbers — for "
                "example: analyze 10, 20, 30. Then Sangam shows "
                "the total, average, middle value and change, "
                "with no model needed.")
        first, last = pairs[0], pairs[-1]
        change = last[1] - first[1]
        if change > 0:
            meaning = (f"It went up from {_named(first)} to "
                       f"{_named(last)} (+{_shown(change)}"
                       + (f", +{_shown(change / first[1] * 100)}%"
                          if first[1] > 0 else "") + ").")
        elif change < 0:
            meaning = (f"It went down from {_named(first)} to "
                       f"{_named(last)} ({_shown(change)}"
                       + (f", {_shown(change / first[1] * 100)}%"
                          if first[1] > 0 else "") + ").")
        else:
            meaning = (f"It starts and ends at the same value "
                       f"({_shown(first[1])}).")
        # FIX43-B: a stated "out of N" (marks/attendance) is
        # shown as percentages, not silently dropped.
        out_of = plan.get("out_of")
        if out_of:
            percents = ", ".join(
                f"{_named(pair)} = "
                f"{_shown(pair[1] / out_of * 100)}%"
                for pair in pairs)
            meaning += (f" Out of {_shown(out_of)}: "
                        f"{percents}; average "
                        f"{_shown(average / out_of * 100)}%.")
        return _result(
            command,
            f"What we know{topic}: {len(values)} numbers — "
            f"{listed}.\n"
            f"Calculation: total = {_shown(total)}; average = "
            f"{_shown(total)} / {len(values)} = "
            f"{_shown(average)}; middle (median) = "
            f"{_shown(median)}; smallest = {_named(low_pair)}; "
            f"largest = {_named(high_pair)}; range = "
            f"{_shown(high_pair[1] - low_pair[1])}.\n"
            f"What it means: {meaning}\n"
            "Missing or unsure: nothing missing for these "
            "numbers. What caused the change is not given.")
    if command == "interest_calc":
        principal, rate, years = (plan["principal"],
                                  plan["rate"], plan["years"])
        if plan["kind"] == "simple":
            interest = principal * rate * years / 100
        else:
            interest = principal * (
                (1 + rate / 100) ** years - 1)
        shown = (str(int(interest))
                 if interest == int(interest)
                 else f"{interest:.2f}".rstrip("0").rstrip("."))
        total = principal + interest
        shown_total = (str(int(total)) if total == int(total)
                       else f"{total:.2f}".rstrip("0").rstrip("."))
        return _result(
            command,
            f"{plan['kind'].title()} interest on "
            f"{principal:g} at {rate:g} percent for "
            f"{years:g} years is {shown}. "
            f"Total amount is {shown_total}.")
    if command == "prime_between":
        lo_n, hi_n = plan["lo"], plan["hi"]
        found = [str(n) for n in range(max(lo_n, 2), hi_n + 1)
                 if all(n % d for d in range(2, int(n ** 0.5) + 1))]
        return _result(
            command,
            f"Prime numbers between {lo_n} and {hi_n}: "
            f"{', '.join(found) if found else 'none'}.")
    if command == "sort_numbers":
        ordered = sorted(plan["values"],
                           reverse=plan["descending"])
        shown = ", ".join(
            str(int(v)) if v == int(v) else f"{v:g}"
            for v in ordered)
        direction = "descending" if plan["descending"] \
            else "ascending"
        return _result(
            command, f"Sorted {direction}: {shown}.")
    if command == "simplify":
        import math  # noqa: PLC0415 — lazy: rare path

        a, b = plan["a"], plan["b"]
        if b < 0:
            a, b = -a, -b
        divisor = math.gcd(abs(a), b) or 1
        sep = "/" if plan["kind"] == "fraction" else ":"
        return _result(
            command,
            f"{plan['a']}{sep}{plan['b']} simplified is "
            f"{a // divisor}{sep}{b // divisor}.")
    if command == "consonant_count":
        text = plan["text"]
        count = sum(1 for ch in text.lower()
                    if ch.isalpha() and ch not in "aeiou")
        noun = "consonant" if count == 1 else "consonants"
        return _result(
            command, f"That has {count} {noun}.")
    if command == "letter_edge":
        text = plan["text"]
        letter = text[0] if plan["kind"] == "first" else text[-1]
        return _result(
            command,
            f"The {plan['kind']} letter of {text} is {letter}.")
    if command == "remove_spaces":
        return _result(
            command, "".join(plan["text"].split()))
    if command == "date_shift":
        # FIX38-E2E: aliased — a bare local `timedelta` import
        # shadowed the module name for the whole runner and
        # crashed the plain date command (UnboundLocalError).
        from datetime import date as _date  # noqa: PLC0415
        from datetime import timedelta as _td  # noqa: PLC0415

        try:
            base = _date.fromisoformat(plan["date"])
        except ValueError:
            return _result(
                command,
                "That date does not exist — please check it.")
        shifted = base + _td(days=plan["days"])
        return _result(
            command,
            f"{abs(plan['days'])} days "
            f"{'after' if plan['days'] >= 0 else 'before'} "
            f"{base.strftime('%d %B %Y')} is "
            f"{shifted.strftime('%d %B %Y')}.")

    # FIX38-E2E execution for the demo-day tools above.
    if command in ("gst_calc", "emi_calc", "profit_calc",
                   "pct_change", "what_percent", "parity_between",
                   "sdt_calc", "spread_list", "choose_calc",
                   "age_born", "relative_date",
                   # FIX39-E2E execution for the tools above.
                   "marks_percent", "ratio_calc", "salary_calc",
                   "age_calc", "zeros_calc",
                   "fuel_calc", "time_diff", "divided_among",
                   # FIX40-E2E execution for the tools above.
                   "discount_calc", "price_inverse", "pct_by",
                   "attendance_pct", "weekday_relative",
                   "days_left_year", "electricity_calc",
                   "duration_calc", "indian_scale", "char_count",
                   "cgpa_calc", "gst_reverse", "mileage_calc", "currency_live_rate",
                   "fraction_calc", "paise_calc", "words_number",
                   "age_year", "born_year", "prime_first",
                   "ratio_share", "divisible_check",
                   "birthday_countdown",
                   "angle_kind", "year_days",
                   "month_days_current", "cycle_next",
                   "angle_def", "feet_inch",
                   # P51B108-B execution for the twins above.
                   "calendar_fact", "duration_split",
                   "roman_value"):
        def _money(v):
            return (str(int(v)) if v == int(v)
                    else f"{v:.2f}".rstrip("0").rstrip("."))
        if command == "gst_calc":
            tax = plan["amount"] * plan["rate"] / 100
            return _result(
                command,
                f"GST at {plan['rate']:g} percent on "
                f"{_money(plan['amount'])} is {_money(tax)}. "
                f"Total amount is {_money(plan['amount'] + tax)}.")
        if command == "emi_calc":
            monthly = plan["rate"] / 1200
            n = plan["months"]
            emi_v = (plan["principal"] / n if monthly == 0 else
                     plan["principal"] * monthly
                     * (1 + monthly) ** n
                     / ((1 + monthly) ** n - 1))
            return _result(
                command,
                f"Monthly EMI for a loan of "
                f"{_money(plan['principal'])} at {plan['rate']:g} "
                f"percent for {n} months is {_money(emi_v)}. "
                f"Total payable is {_money(emi_v * n)}.")
        if command == "profit_calc":
            diff = plan["selling"] - plan["cost"]
            if diff == 0:
                return _result(
                    command,
                    "Selling price equals cost price, so there "
                    "is no profit and no loss.")
            kind = "Profit" if diff > 0 else "Loss"
            pct = abs(diff) / plan["cost"] * 100
            return _result(
                command,
                f"{kind} is {_money(abs(diff))} "
                f"({_money(pct)} percent of cost price "
                f"{_money(plan['cost'])}).")
        if command == "pct_change":
            change = (plan["end"] - plan["start"]) \
                / abs(plan["start"]) * 100
            word = "increase" if change >= 0 else "decrease"
            return _result(
                command,
                f"From {_money(plan['start'])} to "
                f"{_money(plan['end'])} is a "
                f"{_money(abs(change))} percent {word}.")
        if command == "what_percent":
            pct = plan["part"] / plan["whole"] * 100
            return _result(
                command,
                f"{_money(plan['part'])} is {_money(pct)} "
                f"percent of {_money(plan['whole'])}.")
        if command == "parity_between":
            want = 0 if plan["kind"] == "even" else 1
            found = [str(n) for n in
                     range(plan["lo"], plan["hi"] + 1)
                     if n % 2 == want]
            if plan.get("upto"):
                return _result(
                    command,
                    f"{plan['kind'].title()} numbers up to "
                    f"{plan['hi']}: "
                    f"{', '.join(found) if found else 'none'}.")
            return _result(
                command,
                f"{plan['kind'].title()} numbers between "
                f"{plan['lo']} and {plan['hi']}: "
                f"{', '.join(found) if found else 'none'}.")
        if command == "sdt_calc":
            a, b = plan["a"], plan["b"]
            if plan["kind"] == "speed":
                return _result(
                    command,
                    f"Speed is {_money(a / b)} km per hour "
                    f"({_money(a)} km in {_money(b)} hours).")
            if plan["kind"] == "distance":
                return _result(
                    command,
                    f"Distance is {_money(a * b)} km "
                    f"({_money(a)} km per hour for "
                    f"{_money(b)} hours).")
            return _result(
                command,
                f"Time is {_money(a / b)} hours "
                f"({_money(a)} km at {_money(b)} km per hour).")
        if command == "spread_list":
            vals = plan["values"]
            mean_v = sum(vals) / len(vals)
            var_v = sum((v - mean_v) ** 2 for v in vals) / len(vals)
            value = var_v if plan["kind"] == "variance" \
                else var_v ** 0.5
            listed = ", ".join(_money(v) for v in vals)
            return _result(
                command,
                f"The {plan['kind']} of {listed} is "
                f"{_money(value)}.")
        if command == "choose_calc":
            import math  # noqa: PLC0415 — lazy: rare path

            n, r = plan["n"], plan["r"]
            value = (math.perm(n, r)
                     if plan["kind"] == "permutation"
                     else math.comb(n, r))
            return _result(
                command,
                f"{n} choose {r} is {value}."
                if plan["kind"] == "combination" else
                f"Permutations of {n} taken {r} at a time "
                f"is {value}.")
        if command == "age_born":
            from datetime import date as _date  # noqa: PLC0415

            try:
                born = _date.fromisoformat(plan["date"])
            except ValueError:
                return _result(
                    command,
                    "That date does not exist — please check it.")
            today = moment.date()
            if born > today:
                return _result(
                    command,
                    "That birth date is in the future — "
                    "please check it.")
            years = today.year - born.year - (
                (today.month, today.day) < (born.month, born.day))
            return _result(
                command,
                f"Born on {born.strftime('%d %B %Y')}, the age "
                f"today is {years} years.")
        if command == "marks_percent":
            pct = plan["got"] / plan["total"] * 100
            return _result(
                command,
                f"{_money(plan['got'])} out of "
                f"{_money(plan['total'])} is {_money(pct)} "
                "percent.")
        if command == "ratio_calc":
            import math  # noqa: PLC0415 — lazy: rare path

            divisor = math.gcd(plan["a"], plan["b"]) or 1
            return _result(
                command,
                f"The ratio of {plan['a']} and {plan['b']} "
                f"simplified is {plan['a'] // divisor}:"
                f"{plan['b'] // divisor}.")
        if command == "age_calc":
            age, span = plan["age"], plan["span"]
            if plan["past"] and span > age:
                return _result(
                    command,
                    f"Age {_money(age)} minus {_money(span)} "
                    "years goes before birth, so there is no "
                    "age then.")
            result_age = age - span if plan["past"] \
                else age + span
            when = (f"{_money(span)} years ago"
                    if plan["past"]
                    else f"in {_money(span)} years")
            return _result(
                command,
                f"Age {_money(age)} {when} "
                f"{'was' if plan['past'] else 'will be'} "
                f"{_money(result_age)} years.")
        if command == "zeros_calc":
            zeros = len(str(plan["value"])) - 1
            return _result(
                command,
                f"{plan['value']:,} has {zeros} zeros.")
        if command == "salary_calc":
            if plan["to_monthly"]:
                return _result(
                    command,
                    f"Annual salary {_money(plan['amount'])} is "
                    f"{_money(plan['amount'] / 12)} per month.")
            return _result(
                command,
                f"Monthly salary {_money(plan['amount'])} is "
                f"{_money(plan['amount'] * 12)} per year.")
        if command == "fuel_calc":
            litres = plan["distance"] / plan["mileage"]
            return _result(
                command,
                f"For {_money(plan['distance'])} km at mileage "
                f"{_money(plan['mileage'])} km per litre, fuel "
                f"needed is {_money(litres)} litres. Fuel cost "
                f"at {_money(plan['price'])} per litre is "
                f"{_money(litres * plan['price'])}.")
        if command == "time_diff":
            diff = plan["end"] - plan["start"]
            overnight = diff < 0
            if overnight:
                diff += 24 * 60
            hours, minutes = divmod(diff, 60)
            parts = []
            if hours:
                parts.append(f"{hours} hour"
                             f"{'s' if hours != 1 else ''}")
            if minutes or not parts:
                parts.append(f"{minutes} minute"
                             f"{'s' if minutes != 1 else ''}")
            return _result(
                command,
                f"The time difference is {' '.join(parts)}"
                f"{' (next day)' if overnight else ''}.")
        if command == "divided_among":
            share = plan["amount"] / plan["people"]
            return _result(
                command,
                f"{_money(plan['amount'])} divided among "
                f"{plan['people']} is {_money(share)} each.")
        if command == "discount_calc":
            diff = plan["mrp"] - plan["price"]
            if diff < 0:
                return _result(
                    command,
                    f"Price {_money(plan['price'])} is above "
                    f"MRP {_money(plan['mrp'])}, so there is "
                    "no discount.")
            pct = diff / plan["mrp"] * 100
            return _result(
                command,
                f"Discount is {_money(diff)} ({_money(pct)} "
                f"percent off MRP {_money(plan['mrp'])}; you "
                f"pay {_money(plan['price'])}).")
        if command == "price_inverse":
            factor = 1 + (plan["pct"] / 100
                          if plan["kind"] == "profit"
                          else -plan["pct"] / 100)
            if plan["want"] == "selling":
                result_v = plan["base"] * factor
                return _result(
                    command,
                    f"Selling price at {_money(plan['pct'])} "
                    f"percent {plan['kind']} on cost price "
                    f"{_money(plan['base'])} is "
                    f"{_money(result_v)}.")
            result_v = plan["base"] / factor
            return _result(
                command,
                f"Cost price for selling price "
                f"{_money(plan['base'])} at "
                f"{_money(plan['pct'])} percent "
                f"{plan['kind']} is {_money(result_v)}.")
        if command == "pct_by":
            factor = 1 + (plan["pct"] / 100
                          if plan["kind"] == "increased"
                          else -plan["pct"] / 100)
            return _result(
                command,
                f"{_money(plan['amount'])} {plan['kind']} by "
                f"{_money(plan['pct'])} percent is "
                f"{_money(plan['amount'] * factor)}.")
        if command == "attendance_pct":
            pct = plan["present"] / plan["total"] * 100
            return _result(
                command,
                f"Attendance {_money(plan['present'])} out "
                f"of {_money(plan['total'])} is "
                f"{_money(pct)} percent.")
        if command == "weekday_relative":
            today = moment.date()
            if plan["direction"] == "next":
                delta = (plan["weekday"] - today.weekday()) % 7
                delta = delta or 7
            else:
                delta = -((today.weekday()
                           - plan["weekday"]) % 7 or 7)
            shifted = today + timedelta(days=delta)
            return _result(
                command,
                f"{plan['direction'].title()} "
                f"{shifted.strftime('%A')} is "
                f"{shifted.strftime('%d %B %Y')}.")
        if command == "days_left_year":
            from datetime import date as _date  # noqa: PLC0415

            today = moment.date()
            year_v = plan["year"] or today.year
            left = (_date(year_v, 12, 31) - today).days
            if left < 0:
                return _result(
                    command, f"{year_v} has already ended.")
            return _result(
                command,
                f"There are {left} days left in {year_v} "
                f"after today ({today.strftime('%d %B %Y')}).")
        if command == "electricity_calc":
            if plan.get("fuel"):
                return _result(
                    command,
                    f"{_money(plan['units'])} litres at "
                    f"{_money(plan['rate'])} per litre is "
                    f"{_money(plan['units'] * plan['rate'])}.")
            return _result(
                command,
                f"{_money(plan['units'])} units at "
                f"{_money(plan['rate'])} per unit is "
                f"{_money(plan['units'] * plan['rate'])} "
                "(before any fixed charges or taxes).")
        if command == "duration_calc":
            total_mins = plan["hours"] * 60 + plan["minutes"]
            if plan["target"] == "minutes":
                return _result(
                    command,
                    f"{plan['hours']} hours {plan['minutes']} "
                    f"minutes is {total_mins} minutes.")
            return _result(
                command,
                f"{plan['hours']} hours {plan['minutes']} "
                f"minutes is {_money(total_mins / 60)} hours.")
        if command == "indian_scale":
            return _result(
                command,
                f"{_money(plan['value'])} {plan['word']} in "
                f"numbers is "
                f"{_money(plan['value'] * plan['scale'])}.")
        if command == "currency_live_rate":
            # P51B78-B (b77 remaining): "100 rupees in
            # rupees" answered live-rate-needed; same
            # currency is the plain identity, no rate needed.
            _alias = {"inr": "rupees", "rupee": "rupees",
                      "usd": "dollars", "dollar": "dollars",
                      "eur": "euros", "euro": "euros",
                      "gbp": "pounds", "pound": "pounds",
                      "aed": "dirhams", "dirham": "dirhams"}
            _from = _alias.get(plan["from"], plan["from"])
            _to = _alias.get(plan["to"], plan["to"])
            if _from == _to:
                return _result(
                    command,
                    f"{plan['amount']} {_from} is "
                    f"{plan['amount']} {_to} — same currency, "
                    "so no exchange rate is needed.")
            return _result(
                command,
                f"{plan['amount']} {plan['from']} to "
                f"{plan['to']} needs today's live exchange "
                "rate, which Sangam does not guess. Connect a "
                "model with web search, or check the rate and "
                "ask me to calculate with it — for example "
                f"'{plan['amount']} x 83'.")
        if command == "char_count":
            count_v = len(plan["text"])
            return _result(
                command,
                f"That is {count_v} character"
                f"{'s' if count_v != 1 else ''}.")
        if command == "cgpa_calc":
            if plan["to_percent"]:
                return _result(
                    command,
                    f"CGPA {_money(plan['value'])} is about "
                    f"{_money(plan['value'] * 9.5)} percent "
                    "(using the common x9.5 conversion).")
            return _result(
                command,
                f"{_money(plan['value'])} percent is about "
                f"CGPA {_money(plan['value'] / 9.5)} "
                "(using the common x9.5 conversion).")
        if command == "gst_reverse":
            base = plan["amount"] / (1 + plan["rate"] / 100)
            return _result(
                command,
                f"{_money(plan['amount'])} including GST at "
                f"{plan['rate']:g} percent is "
                f"{_money(base)} plus GST "
                f"{_money(plan['amount'] - base)}.")
        if command == "mileage_calc":
            return _result(
                command,
                f"Mileage is "
                f"{_money(plan['distance'] / plan['fuel'])} "
                f"km per litre ({_money(plan['distance'])} km "
                f"on {_money(plan['fuel'])} litres).")
        if command == "fraction_calc":
            import math  # noqa: PLC0415 — lazy: rare path

            if plan["kind"] == "percent":
                return _result(
                    command,
                    f"{plan['a']}/{plan['b']} is "
                    f"{_money(plan['a'] / plan['b'] * 100)} "
                    "percent.")
            if plan["kind"] == "from_percent":
                num_v = plan["a"]
                den_v = 100
                if num_v == int(num_v):
                    divisor = math.gcd(int(num_v), den_v) or 1
                    frac = f"{int(num_v) // divisor}/" \
                        f"{den_v // divisor}"
                else:
                    frac = f"{_money(num_v)}/100"
                return _result(
                    command,
                    f"{_money(plan['a'])} percent in fraction "
                    f"is {frac}.")
            divisor = math.gcd(plan["a"], plan["b"]) or 1
            return _result(
                command,
                f"{plan['a']}/{plan['b']} simplified is "
                f"{plan['a'] // divisor}/{plan['b'] // divisor}.")
        if command == "paise_calc":
            if plan["to_rupees"]:
                return _result(
                    command,
                    f"{_money(plan['amount'])} paise is "
                    f"{_money(plan['amount'] / 100)} rupees.")
            return _result(
                command,
                f"{_money(plan['amount'])} rupees is "
                f"{_money(plan['amount'] * 100)} paise.")
        if command == "age_year":
            year = int(plan["year"])
            if year > moment.year:
                return _result(
                    command,
                    f"Birth year {year} is in the future — "
                    "please check it.")
            if year == moment.year:
                return _result(
                    command,
                    f"Born in {year}, the age today is under "
                    "1 year (0 completed years).")
            return _result(
                command,
                f"Born in {year}, the age today is "
                f"{moment.year - year - 1} or "
                f"{moment.year - year} years — the exact age "
                "depends on whether this year's birthday has "
                "passed. Give the full birth date for an "
                "exact age.")
        if command == "born_year":
            age = int(plan["age"])
            return _result(
                command,
                f"Age {age} today means the birth year is "
                f"{moment.year - age - 1} or "
                f"{moment.year - age} — it depends on whether "
                "this year's birthday has passed.")
        if command == "prime_first":
            count = int(plan["count"])
            found, cand = [], 2
            while len(found) < count:
                if all(cand % d for d in range(
                        2, int(cand ** 0.5) + 1)):
                    found.append(str(cand))
                cand += 1
            return _result(
                command,
                f"First {count} prime numbers: "
                f"{', '.join(found)}.")
        if command == "ratio_share":
            total_parts = plan["a"] + plan["b"]
            first = plan["amount"] * plan["a"] / total_parts
            second = plan["amount"] * plan["b"] / total_parts
            return _result(
                command,
                f"{_money(plan['amount'])} in the ratio "
                f"{plan['a']}:{plan['b']} is {_money(first)} "
                f"and {_money(second)}.")
        if command == "divisible_check":
            rest = plan["value"] % plan["divisor"]
            if rest == 0:
                return _result(
                    command,
                    f"Yes — {plan['value']} divides exactly "
                    f"by {plan['divisor']} "
                    f"({plan['value'] // plan['divisor']} "
                    "times, nothing left).")
            return _result(
                command,
                f"No — {plan['value']} divided by "
                f"{plan['divisor']} leaves {rest} over.")
        if command == "birthday_countdown":
            from datetime import date as _date  # noqa: PLC0415

            today = moment.date()
            target = None
            for year in range(today.year, today.year + 5):
                try:
                    cand = _date(year, plan["month"],
                                 plan["day"])
                except ValueError:
                    continue
                if cand >= today:
                    target = cand
                    break
            if target is None:
                return _result(
                    command,
                    "That date does not exist — please check "
                    "the day and month and ask again.")
            span = (target - today).days
            if span == 0:
                return _result(
                    command,
                    f"Birthday is today, {target:%d %B %Y}.")
            noun = "day" if span == 1 else "days"
            return _result(
                command,
                f"There are {span} {noun} until the "
                f"birthday on {target:%d %B %Y}.")
        if command == "angle_kind":
            value = plan["value"]
            kind = ("an acute angle (less than 90 degrees)"
                    if value < 90 else
                    "a right angle (exactly 90 degrees)"
                    if value == 90 else
                    "an obtuse angle (more than 90, less "
                    "than 180 degrees)" if value < 180 else
                    "a straight angle (exactly 180 degrees)"
                    if value == 180 else
                    "a reflex angle (more than 180 degrees)"
                    if value < 360 else
                    "a full turn (exactly 360 degrees)")
            return _result(
                command,
                f"{value:g} degrees is {kind}.")
        if command == "year_days":
            import calendar as _cal  # noqa: PLC0415
            leap = _cal.isleap(moment.year)
            return _result(
                command,
                f"{moment.year} has {366 if leap else 365} "
                f"days ({'a leap year' if leap else 'not a leap year'}).")
        if command == "month_days_current":
            import calendar as _cal  # noqa: PLC0415
            days = _cal.monthrange(moment.year, moment.month)[1]
            return _result(
                command,
                f"{moment:%B %Y} has {days} days.")
        if command == "cycle_next":
            if plan["kind"] == "month":
                months = ("January", "February", "March",
                          "April", "May", "June", "July",
                          "August", "September", "October",
                          "November", "December")
                idx = [m.lower() for m in months].index(
                    plan["value"])
                step = int(plan.get("direction") or 1)
                nxt = months[(idx + step) % 12]
                word = "After" if step > 0 else "Before"
                return _result(
                    command,
                    f"{word} {months[idx]} comes {nxt}.")
            days = ("Monday", "Tuesday", "Wednesday",
                    "Thursday", "Friday", "Saturday", "Sunday")
            idx = days.index(plan["value"])
            step = int(plan.get("direction") or 1)
            word = "After" if step > 0 else "Before"
            return _result(
                command,
                f"{word} {days[idx]} comes "
                f"{days[(idx + step) % 7]}.")
        if command == "angle_def":
            return _result(
                command,
                "An acute angle (nyun kon) is more than 0 and "
                "less than 90 degrees."
                if plan["kind"] == "acute" else
                "An obtuse angle (adhik kon) is more than 90 "
                "and less than 180 degrees.")
        if command == "feet_inch":
            total_inches = plan["cm"] / 2.54
            feet = int(total_inches // 12)
            inches = total_inches - feet * 12
            shown = (str(int(inches)) if inches == int(inches)
                     else f"{inches:.1f}")
            return _result(
                command,
                f"{plan['cm']:g} cm is about {feet} feet "
                f"{shown} inches.")
        if command == "calendar_fact":
            return _result(command, {
                "week_days": "A week has 7 days.",
                "year_weeks": "A year has 52 weeks and 1 day "
                              "(2 days in a leap year).",
                "year_months": "A year has 12 months.",
                "hour_seconds": "An hour has 3600 seconds.",
                "day_hours": "A day has 24 hours.",
                "week_hours": "A week has 168 hours.",
                "year_days": "A year has 365 days "
                             "(366 in a leap year).",
                "hour_minutes": "An hour has 60 minutes.",
                "minute_seconds": "A minute has 60 seconds.",
                "months_31_days": "7 months in a year have "
                                  "31 days.",
            }[plan["kind"]])
        if command == "duration_split":
            big, small = divmod(int(plan["value"]), 60)
            if plan["kind"] == "minute":
                return _result(
                    command,
                    f"{plan['value']} minutes is {big} hour"
                    f"{'s' if big != 1 else ''} and {small} "
                    f"minute{'s' if small != 1 else ''}.")
            return _result(
                command,
                f"{plan['value']} seconds is {big} minute"
                f"{'s' if big != 1 else ''} and {small} "
                f"second{'s' if small != 1 else ''}.")
        if command == "roman_value":
            text = plan["text"]
            if not re.fullmatch(
                    r"M{0,3}(CM|CD|D?C{0,3})"
                    r"(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})", text) \
                    or not text:
                return _result(
                    command,
                    f"{text} is not a standard Roman numeral — "
                    "please check it.")
            values = {"I": 1, "V": 5, "X": 10, "L": 50,
                      "C": 100, "D": 500, "M": 1000}
            total = 0
            for i, ch in enumerate(text):
                nxt = values[text[i + 1]] if i + 1 < len(text) \
                    else 0
                total += -values[ch] if values[ch] < nxt \
                    else values[ch]
            return _result(
                command, f"{text} in numbers is {total}.")
        if command == "words_number":
            return _result(
                command,
                f"That is {plan['value']} in numbers.")
        shifted = moment.date() + timedelta(days=plan["days"])
        if plan["days"] == 1:
            word = "Tomorrow"
        elif plan["days"] == -1:
            word = "Yesterday"
        elif plan["days"] > 0:
            word = f"{plan['days']} days from today"
        else:
            word = f"{abs(plan['days'])} days ago"
        return _result(
            command,
            f"{word} is {shifted.strftime('%A, %d %B %Y')}.")
    if command == "calculate":
        from .tools.calculator import calculate_arithmetic  # noqa: PLC0415 — lazy: keep instant import light

        try:
            answer = calculate_arithmetic(plan["expression"])
        except ValueError as exc:
            return _result(command, f"I cannot calculate that: {exc}")
        return _result(
            command,
            f"{answer['expression']} = "
            f"{_spoken_result(answer['exact_result'])}.")
    if command == "square_root":
        import math  # noqa: PLC0415 — lazy: rare path

        value = float(plan["value"])
        if value < 0:
            return _result(
                command,
                "A negative number has no real square root, so "
                "there is no plain answer to speak.")
        root = math.sqrt(value)
        shown_value = plan["value"]
        if root == int(root):
            shown = str(int(root))
        else:
            shown = f"{root:.4f}".rstrip("0").rstrip(".")
        return _result(command,
                       f"The square root of {shown_value} is {shown}.")
    if command == "cube_root":
        import math  # noqa: PLC0415 — lazy: rare path

        value = float(plan["value"])
        root = math.cbrt(value)
        shown = (str(int(round(root)))
                 if abs(root - round(root)) < 1e-9
                 else f"{root:.4f}".rstrip("0").rstrip("."))
        return _result(
            command,
            f"The cube root of {plan['value']} is {shown}.")
    if command in ("logarithm", "antilog"):
        # P51B99-B: same safe math path as square/cube root;
        # the exact calculator still refuses log expressions.
        import math  # noqa: PLC0415 — lazy: rare path

        def _shown99(number: float) -> str:
            if abs(number - round(number)) < 1e-9:
                return str(int(round(number)))
            return f"{number:.4f}".rstrip("0").rstrip(".")

        if command == "antilog":
            exponent = (math.e if plan["value"] == "e"
                        else float(plan["value"]))
            if abs(exponent) > 300:
                return _result(
                    command,
                    "That antilog is too large to state "
                    "plainly.")
            return _result(
                command,
                f"Antilog of {plan['value']} (10 to the "
                f"power {plan['value']}) is "
                f"{_shown99(10 ** exponent)}.")
        value = (math.e if plan["value"] == "e"
                 else float(plan["value"]))
        base = (math.e if plan["base"] == "e"
                else float(plan["base"]))
        if value <= 0:
            return _result(
                command,
                "Zero and negative numbers have no real "
                "logarithm, so there is no plain answer "
                "to speak.")
        if base <= 0 or base == 1:
            return _result(
                command,
                "A logarithm base must be positive and "
                "not 1, so there is no plain answer "
                "to speak.")
        answer = math.log(value, base)
        if plan["base"] == "e":
            label = f"Natural log (ln) of {plan['value']}"
        else:
            label = (f"Log base {plan['base']} of "
                     f"{plan['value']}")
        return _result(command, f"{label} is {_shown99(answer)}.")
    if command == "convert":
        from .everyday import EverydayError, _units  # noqa: PLC0415 — lazy

        try:
            converted = _units(plan["text"])
        except EverydayError as exc:
            if plan.get("explicit"):
                return _result(command, f"I cannot convert that: {exc}")
            # Not an explicit convert ask — ordinary chat that
            # merely looked like one goes to the model.
            return {"handled": False, "model_used": False}
        note = converted.get("note") or ""
        return _result(
            command,
            f"{converted['output']}." + (f" {note}" if note else ""))
    if command == "open_surface":
        from .capability_manifest import SURFACES  # noqa: PLC0415 — lazy: keep instant import light

        surface_id = plan["surface_id"]
        title = SURFACES[surface_id]["title"]
        return _result(
            command, f"Opening {title} for you now.",
            visible_action={"kind": "open_surface",
                            "surface_id": surface_id,
                            "title": title,
                            "item_id": None, "focus": None})
    if command == "what_needs_me":
        from .telling import what_needs_me  # noqa: PLC0415 — lazy: keep instant import light

        payload = await what_needs_me(db, user_id=user_id)
        return _result(command, payload["summary"],
                       counts=payload["counts"],
                       held_count=payload["held_count"])
    if command == "note":
        from .quick_notes import QuickNote, note_out, validate_note  # noqa: PLC0415 — lazy: keep instant import light

        body = plan["text"]
        title = body.split("\n", 1)[0][:80]
        try:
            clean_title, clean_body = validate_note(title, body)
        except ValueError as exc:
            return _result(command, f"I could not save that note: {exc}")
        note = QuickNote(user_id=user_id, title=clean_title,
                         body=clean_body, pinned=False)
        db.add(note)
        await db.flush()
        # FIX19-E2E: journal the create in the same transaction —
        # the promised "say undo" used to live only in frontend
        # session memory, so after a reload it removed nothing.
        from .undo_journal import (  # noqa: PLC0415 — lazy
            journal_add,
            note_snapshot,
            state_fingerprint,
        )

        entry = await journal_add(
            db, user_id, action="instant_note_create",
            surface="work.notes",
            label=f"Created note '{clean_title}'",
            inverse_kind="note_delete",
            payload={"note_id": note.id,
                     "after_fingerprint":
                         state_fingerprint(note_snapshot(note))},
            actor="instant")
        return _result(
            command, f"Saved as a quick note: “{clean_title}”. "
                     "Say undo to remove it.",
            note=note_out(note),
            undo_action={"kind": "instant_note", "id": note.id,
                         "journal_id": entry.id if entry else None,
                         "label": clean_title})
    if command == "task":
        # FIX24-E2E: instant add-task (see parse). Goal-less task,
        # journaled so "say undo" removes it (task_delete inverse).
        from .goal_models import Task, _new_id, task_out

        title = plan["title"].strip()[:200]
        if not title:
            return _result(command, "I could not save that task: "
                                    "it had no title.")
        task = Task(id=_new_id("task"), user_id=user_id, title=title)
        db.add(task)
        await db.flush()
        from .undo_journal import (
            journal_add, state_fingerprint, task_snapshot)
        entry = await journal_add(
            db, user_id, action="instant_task_create",
            surface="work.tasks",
            label=f"Created task '{title}'",
            inverse_kind="task_delete",
            payload={"task_id": task.id,
                     "after_fingerprint":
                         state_fingerprint(task_snapshot(task))},
            actor="instant")
        return _result(
            command, f"Task saved: “{title}”. Say undo to remove it.",
            task=task_out(task),
            undo_action={"kind": "instant_task", "id": task.id,
                         "journal_id": entry.id if entry else None,
                         "label": title})
    if command == "goal":
        # FIX25-E2E: instant add-goal (see parse), journaled so
        # "say undo" removes it (goal_delete inverse exists).
        from .goal_models import Goal, _new_id, goal_out

        title = plan["title"].strip()[:200]
        if not title:
            return _result(command, "I could not save that goal: "
                                    "it had no title.")
        goal = Goal(id=_new_id("goal"), user_id=user_id, title=title)
        db.add(goal)
        await db.flush()
        from .undo_journal import (
            goal_snapshot, journal_add, state_fingerprint)
        entry = await journal_add(
            db, user_id, action="instant_goal_create",
            surface="work.goals",
            label=f"Created goal '{title}'",
            inverse_kind="goal_delete",
            payload={"goal_id": goal.id,
                     "after_fingerprint":
                         state_fingerprint(goal_snapshot(goal))},
            actor="instant")
        return _result(
            command, f"Goal saved: “{title}”. Say undo to remove it.",
            goal=goal_out(goal),
            undo_action={"kind": "instant_goal", "id": goal.id,
                         "journal_id": entry.id if entry else None,
                         "label": title})
    if command == "list_mine":
        # FIX25-E2E: read the customer's own work back, owner-
        # scoped, plain words; empty is said plainly too.
        from sqlalchemy import select  # noqa: PLC0415 — lazy

        kind = plan["kind"]
        if kind == "tasks":
            from .goal_models import Task

            rows = (await db.execute(
                select(Task).where(
                    Task.user_id == user_id,
                    Task.status != "done")
                .order_by(Task.created_at.desc()).limit(10)
            )).scalars().all()
            titles = [r.title for r in rows]
            noun, empty = "open tasks", "You have no open tasks."
        elif kind == "goals":
            from .goal_models import Goal

            rows = (await db.execute(
                select(Goal).where(Goal.user_id == user_id)
                .order_by(Goal.created_at.desc()).limit(10)
            )).scalars().all()
            titles = [r.title for r in rows]
            noun, empty = "goals", "You have no goals yet."
        elif kind == "reminders":
            from .life_models import LifeEntry

            rows = (await db.execute(
                select(LifeEntry).where(
                    LifeEntry.user_id == user_id,
                    LifeEntry.kind == "reminder",
                    LifeEntry.done.is_(False))
                .order_by(LifeEntry.created_at.desc()).limit(10)
            )).scalars().all()
            titles = [r.title for r in rows]
            noun, empty = "reminders", "You have no reminders set."
        else:
            from .quick_notes import QuickNote

            rows = (await db.execute(
                select(QuickNote).where(
                    QuickNote.user_id == user_id)
                .order_by(QuickNote.updated_at.desc()).limit(10)
            )).scalars().all()
            titles = [r.title for r in rows]
            noun, empty = "notes", "You have no notes yet."
        if not titles:
            return _result(command, empty, items=[])
        listed = "; ".join(f"“{t}”" for t in titles)
        return _result(
            command,
            f"Your {noun} ({len(titles)}): {listed}.",
            items=titles)
    if command == "reminder":
        from .life_data import LifeEntry, entry_out, validate_entry  # noqa: PLC0415 — lazy: keep instant import light

        try:
            kind, title, _amount, _currency = validate_entry(
                "reminder", plan["title"], None, "")
        except ValueError as exc:
            return _result(
                command, f"I could not save that reminder: {exc}")
        due_at = _due_at(plan["due"], moment)
        entry = LifeEntry(user_id=user_id, kind=kind, title=title,
                          note="", due_at=due_at)
        db.add(entry)
        await db.flush()
        # FIX19-E2E: journal like the note path — "say undo" must
        # survive a reload, not only frontend session memory.
        from .undo_journal import (  # noqa: PLC0415 — lazy
            journal_add,
            life_snapshot,
            state_fingerprint,
        )

        journal_entry = await journal_add(
            db, user_id, action="instant_reminder_create",
            surface="work.life",
            label=f"Created reminder '{title}'",
            inverse_kind="life_delete",
            payload={"entry_id": entry.id,
                     "after_fingerprint":
                         state_fingerprint(life_snapshot(entry))},
            actor="instant")
        journal_id = journal_entry.id if journal_entry else None
        if due_at is None:
            when = ("No time was given, so it is saved without a "
                    "due time and Sangam will not announce it. "
                    "Add a time like “in 2 hours” or “tomorrow "
                    "at 9 am” next time.")
        else:
            local_due = due_at.replace(tzinfo=UTC).astimezone(
                moment.tzinfo)
            when = (f"Due {local_due:%A %d %B at %I:%M %p} "
                    "on this computer.").replace(" 0", " ")
        if plan.get("timer_seconds"):
            secs = int(plan["timer_seconds"])
            # FIX8-CHAT: '5400 seconds' / '60 minutes' is not how a
            # person says a timer; use plain hours and minutes.
            hours, rem = divmod(secs, 3600)
            minutes, seconds = divmod(rem, 60)
            parts = []
            if hours:
                parts.append(f"{hours} hour" + ("s" if hours != 1 else ""))
            if minutes:
                parts.append(f"{minutes} minute"
                             + ("s" if minutes != 1 else ""))
            if seconds or not parts:
                parts.append(f"{seconds} second"
                             + ("s" if seconds != 1 else ""))
            label = " ".join(parts)
            return _result(
                command,
                f"Timer set for {label}. {when} Say undo to "
                "remove it.",
                reminder=entry_out(entry),
                undo_action={"kind": "instant_reminder",
                             "id": entry.id, "journal_id": journal_id,
                             "label": title})
        return _result(
            command,
            f"Reminder saved: “{title}”. {when} Say undo to "
            "remove it.",
            reminder=entry_out(entry),
            undo_action={"kind": "instant_reminder",
                         "id": entry.id, "journal_id": journal_id,
                         "label": title})
    return {"handled": False, "model_used": False}
