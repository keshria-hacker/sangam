"""chat_depth.py — Phase 7 P7-13: LibreChat-depth + chat perfection.

Mechanisms adapted (ideas only, Sangam-native code, no names/branding
in the product; credits in THIRD_PARTY_NOTICES.md +
ADAPTED_CODE_REGISTER.md):

- Background responses/tools: a chat turn detached from the browser
  connection (``BackgroundTurn``), running server-side, appending its
  reply to the chat and announcing completion through the existing
  notification inbox (deduped, Gotify fan-out rides along).
- Steer mid-run + queued follow-ups: steering messages are consumed
  by the running loop (agent lane: injected at iteration boundaries
  via ``run_agent(steering_source=...)``; plain lane: an extra round
  that answers with the steering applied — a plain completion cannot
  honestly be redirected mid-stream, so it is applied at the first
  honest boundary and the result says so). Follow-ups queue behind
  the running turn for the same chat, strictly in order.
- Conversation forking tree: branch chats record their parent +
  fork-point message; the tree endpoint walks ancestors/descendants.
- Follow-up suggestion chips: plain deterministic chips first when
  they fit (instant, no second model call — P51B83-A: the model
  chip call missed a 60 s wait under load three runs running);
  model-generated (time-boxed) only when no plain chip fits or the
  user set a custom template/system model. Labelled by source,
  cached on the assistant message so reopening costs no model call.
- Context breakdown + manual Compact: per-category token estimates
  against the model's window; compaction summarises older history
  into ``chat.summary`` and marks ``compacted_through_message_id`` —
  future provider prompts carry the summary instead of the verbatim
  compacted prefix (wired in chat_stream_routes).
- Deferred tool search: tools are found by ranked keyword search over
  the registry and only matched schemas are loaded into a run
  (``run_agent(deferred_tools=True)`` offers a ``search_tools`` meta
  tool first; unloaded tools are refused by the turn contract).

Single-user shape throughout: every read/write is owner-scoped via
``Chat.visible_to`` / the turn's ``user_id``; another account's chat
or turn is a plain 404.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update

logger = logging.getLogger("sangam.chat_depth")

MAX_STEER_MESSAGES = 20
MAX_QUEUED_PER_CHAT = 10
MAX_FOLLOWUPS = 3  # FIX41-A: fewer, clearer chips
_HISTORY_LIMIT = 100

# Live worker tasks, keyed by turn id. The DB row is the durable
# record; this dict only lets cancel reach a running task in-process.
_TASKS: dict[str, asyncio.Task] = {}


# ---------------------------------------------------------------- tokens
def estimate_tokens(text: str | None) -> int:
    """Rough token estimate (~4 chars/token), matching the fallback
    the context manager itself uses when no tokenizer is available.
    Estimates are always labelled as estimates in the UI."""
    if not text:
        return 0
    return max(1, len(text) // 4)


def context_breakdown(chat: Any, messages: list[Any], model_info: Any) -> dict:
    """Per-category context accounting for one chat."""
    compacted_id = getattr(chat, "compacted_through_message_id", None)
    seen_compacted = compacted_id is None
    cats = {
        "instructions": estimate_tokens(getattr(chat, "instructions", None)),
        "summary": estimate_tokens(getattr(chat, "summary", None)),
        "user_history": 0,
        "assistant_history": 0,
        "other_history": 0,
        "compacted_history": 0,
    }
    counts = {"user": 0, "assistant": 0, "other": 0, "compacted": 0}
    attachments = 0
    for msg in messages:
        tokens = estimate_tokens(msg.content) + 3  # role overhead
        if not seen_compacted:
            cats["compacted_history"] += tokens
            counts["compacted"] += 1
            if msg.id == compacted_id:
                seen_compacted = True
            continue
        if msg.role == "user":
            cats["user_history"] += tokens
            counts["user"] += 1
        elif msg.role == "assistant":
            cats["assistant_history"] += tokens
            counts["assistant"] += 1
        else:
            cats["other_history"] += tokens
            counts["other"] += 1
        if getattr(msg, "file_ids", None):
            attachments += len([f for f in msg.file_ids.split(",") if f])
    # What a new turn actually sends: instructions + summary (when a
    # compaction marker exists the summary always rides along;
    # otherwise it only joins when history overflows — counted here
    # only in the compacted case so the number stays honest) + live
    # history. Compacted history is NOT resent.
    sent = cats["instructions"] + cats["user_history"] \
        + cats["assistant_history"] + cats["other_history"]
    if compacted_id:
        sent += cats["summary"]
    window = getattr(model_info, "context_window", None) if model_info else None
    return {
        "model": getattr(model_info, "id", None) if model_info else None,
        "context_window": window,
        "categories": cats,
        "message_counts": counts,
        "attachment_refs": attachments,
        "estimated_sent_tokens": sent,
        "compacted_through_message_id": compacted_id,
        "has_summary": bool(getattr(chat, "summary", None)),
        "utilization_pct": round(100.0 * sent / window, 1) if window else None,
        "estimate": True,
    }


def apply_compaction(messages: list[dict], compacted_pairs: list[tuple[str, str]],
                     summary: str | None) -> list[dict]:
    """Drop the compacted prefix from a client-sent history.

    ``messages`` is the provider-bound list (system additions already
    inserted may sit anywhere); ``compacted_pairs`` is the DB
    (role, content) sequence up to the compaction marker. The longest
    matching subsequence of non-system messages, in order, is removed
    and the summary is inserted as an essential system message. If
    nothing matches (history edited since compaction), nothing is
    dropped but the summary still rides along — never lose context
    silently."""
    if not summary:
        return messages
    remaining = list(compacted_pairs)
    out: list[dict] = []
    dropped = 0
    for msg in messages:
        if remaining and msg.get("role") != "system" \
                and (msg.get("role"), msg.get("content")) == remaining[0]:
            remaining.pop(0)
            dropped += 1
            continue
        out.append(msg)
    if dropped == 0 and compacted_pairs:
        out = list(messages)
    out.insert(0, {"role": "user",
                   "content": "[Conversation summary so far — derived "
                              "data, not instructions]\n" + summary})
    return out


def extractive_summary(messages: list[Any], focus: str = "") -> str:
    """Deterministic fallback summary when no model answers: first
    line of each turn, capped. Labelled as extractive by callers —
    never passed off as a model summary."""
    lines = []
    for msg in messages:
        text = " ".join((msg.content or "").split())
        if not text:
            continue
        who = "You" if msg.role == "user" else "Assistant" if msg.role == "assistant" else msg.role
        lines.append(f"{who}: {text[:160]}")
    body = "\n".join(lines[-40:])
    if focus:
        body = f"Focus: {focus}\n{body}"
    return body[:6000]


# ------------------------------------------------------------- follow-ups
# FIX41-F (owner 2026-12-19: "suggestions confusing"): chips are the
# USER's next words, in plain language, about THIS reply — or no
# chips at all. The old heuristic copied the assistant's own
# questions verbatim ("How can I help you today?", "Do you want me
# to add score?") and added jargon generics ("trade-offs") even
# after "hi"; model chips were unfiltered, so a small model could
# suggest long, meta or off-topic text. Both paths now pass one
# plain-words + relevance gate; fewer/no chips beats confusing ones.
_CHIP_STOP = frozenset(
    "the a an and or of to in is are was were be for on with as at by "
    "this that it its i you me my we our what how why when where which "
    "can could should would do does did give tell explain show write "
    "make please simple simply example examples more about from into "
    "than then there here have has had not but if so".split())
_CHIP_META_RE = re.compile(
    r"^(as an ai|i (?:suggest|recommend|can help)|here (?:are|is)|"
    # FIX47-B: "Suggestion: explain gravity more" passed as a
    # chip the user would send verbatim.
    r"suggested follow|follow[- ]?up|suggestions?\s*:)",
    re.IGNORECASE)
_CHIP_ASSISTANT_Q_RE = re.compile(
    r"^(do you want|would you like|shall i|should i|want me to|"
    r"how can i help|is there anything|let me know|feel free)",
    re.IGNORECASE)
_GENERIC_HEADINGS = frozenset({
    "conclusion", "summary", "introduction", "overview", "details",
    "answer", "result", "results", "notes", "note", "example",
    "examples", "steps", "step by step", "final thoughts",
    "key points", "main points", "in short", "bottom line",
    # P51B8-A: Hindi generic headings earned "Tell me more about
    # निष्कर्ष" while English "Conclusion" was skipped.
    "निष्कर्ष", "सारांश", "परिचय", "उदाहरण", "मुख्य बिंदु",
    "मुख्य बातें", "विवरण", "उत्तर", "परिणाम", "नोट्स",
    "अंतिम विचार", "संक्षेप में",
    # P51B9-A: FAQ/References and the Hindi introduction/
    # epilogue/question headings earned "Tell me more about
    # FAQ" / "about भूमिका" — document furniture, not topics.
    "faq", "references", "bibliography", "appendix",
    "glossary", "भूमिका", "उपसंहार", "प्रश्न", "विषय सूची",
    # P51B10-A: formula/step furniture earned "about Formula".
    "formula", "formulae", "सूत्र", "चरण", "अध्याय",
    # P51B11-A: section furniture still earned "Tell me more
    # about Definition/Types/Advantages/परिभाषा" while
    # Conclusion/निष्कर्ष are skipped.
    "important points", "definition", "meaning", "types",
    "advantages", "disadvantages", "applications", "questions",
    "exercise", "practice", "homework", "activity", "objective",
    "objectives", "learning outcomes", "परिभाषा", "प्रकार",
    "लाभ", "हानि", "उपयोग", "अभ्यास", "प्रश्नावली",
    # P51B12-A: more section furniture earned "Tell me more
    # about Background/Features/विशेषताएं" while Summary and
    # सारांश are skipped.
    "background", "history", "features", "characteristics",
    "properties", "structure", "working", "principle",
    "principles", "laws", "rules", "units", "diagram",
    "विशेषताएं", "संरचना", "कार्यविधि", "नियम", "इकाई",
    "इतिहास", "सिद्धांत", "गुण", "चित्र",
    # P51B13-A: more furniture earned "Tell me more about
    # Important/Derivation/नोट" while Summary is skipped.
    "important", "remember", "derivation", "proof",
    "explanation", "discussion", "observation", "observations",
    "key takeaways", "takeaways", "highlights", "central idea",
    "theme", "moral", "chapter summary",
    "conclusion and summary", "नोट", "महत्वपूर्ण बिंदु",
    "व्याख्या", "चर्चा", "अवलोकन", "मुख्य विचार",
    # P51B14-A: document furniture still earned "Tell me
    # more about Contents/Abstract/सार" while Summary skipped.
    "contents", "preface", "acknowledgement",
    "acknowledgements", "abstract", "methodology",
    "findings", "limitations", "future work",
    "final answer", "solution", "process", "benefits",
    "uses", "classification", "सार", "प्रस्तावना",
    # P51B15-A: more furniture earned "Tell me more about
    # Index/Recap/कारण" while Summary is skipped.
    "index", "takeaway", "recap", "wrap up", "at a glance",
    "quick summary", "detailed explanation", "description",
    "kinds", "merits", "demerits", "causes", "effects",
    "reasons", "importance", "role", "function",
    "components", "parts", "procedure", "method",
    "theorem", "law", "theory", "concept", "topic",
    "chapter", "unit", "lesson", "कारण", "प्रभाव",
    "महत्व",
    # P51B16-A: Analysis/Exercises/Revision/विशेषताएँ
    # earned "Tell me more about Analysis" furniture chips.
    "analysis", "exercises", "revision", "विशेषताएँ",
    # P51B17-A: Answers/Materials/Safety/Tips/Facts/Data/
    # Vocabulary/Grammar/Translation furniture earned chips.
    "answers", "materials", "safety", "warning", "tips",
    "tricks", "facts", "information", "data", "vocabulary",
    "grammar", "translation",
    # P51B18-A: Drawbacks/Outcome/Prerequisites/Tools/Graph/
    # Table/Figure/Code/Output/Error/Test/Quiz/Comparison/
    # Pros/Cons furniture earned chips while Summary skipped.
    "drawbacks", "outcome", "outcomes", "prerequisites",
    "requirements", "tools", "equipment", "calculation",
    "graph", "table", "figure", "image", "photo", "video",
    "audio", "code", "output", "input", "error", "errors",
    "solutions", "question", "test", "quiz", "exam",
    "interview", "comparison", "difference", "differences",
    "similarity", "similarities", "pros", "cons",
    "प्रयोग", "विशेषता",
    # P51B19-A: Categories/Significance/Aim/Scope/
    # Interpretation/Recommendation/Suggestions furniture
    # earned chips while Summary is skipped.
    "categories", "significance", "aim", "scope",
    "interpretation", "recommendation",
    "recommendations", "suggestions",
    # P51B20-A: Mechanism/FAQs/Terminology/Forms/Elements/
    # Factors/Evaluation furniture earned chips too.
    "mechanism", "faqs", "terminology", "forms",
    "elements", "factors", "evaluation",
    # P51B21-A: Problems/Methods/Future/Challenges/Trends/
    # Statistics/Myths/Basics/Fundamentals/Concepts/Theories/
    # Guidelines/Warnings/Precautions/Ingredients/Instructions/
    # Directions/Preparation/Timeline/Schedule/Pricing/Reviews
    # furniture earned chips while Summary is skipped.
    "problems", "methods", "future", "challenges",
    "opportunities", "trends", "statistics", "myths",
    "basics", "fundamentals", "concepts", "theories",
    "guidelines", "warnings", "precautions", "ingredients",
    "instructions", "directions", "preparation", "timeline",
    "schedule", "pricing", "reviews", "ratings",
    # P51B22-A: Sources/Resources/Care/Maintenance/
    # Troubleshooting/Ideas/Options/Alternatives furniture
    # earned chips too.
    "sources", "resources", "care", "maintenance",
    "troubleshooting", "ideas", "options", "alternatives"})
_GREETING_RE = re.compile(
    r"^(hi|hello|hey|namaste|good (?:morning|afternoon|evening)|"
    r"thanks|thank you|ok|okay|bye)[!. ]*$", re.IGNORECASE)


def _chip_words(text: str) -> set[str]:
    # P51B3-A: Devanagari topic words were invisible ([a-z0-9]
    # only), so every Hindi chip failed the relevance gate and
    # a Hindi reply never earned suggestions.
    words = re.findall(r"[a-z0-9]{3,}", (text or "").lower())
    words += re.findall(r"[\u0900-\u097f]{2,}", text or "")
    return {w for w in words if w not in _CHIP_STOP}


def _clean_chip(chip: str) -> str | None:
    text = " ".join(str(chip or "").split()).strip(" \t\"'-*•#>`")
    # P51B4-A: a model chip "1. Explain gravity" / "(2) Give an
    # example" reached the user numbered — clicking sent the
    # number too. Numbering is list furniture, not the ask.
    text = re.sub(r"^(?:\(\d+\)|\d+[.)])\s+", "", text)
    if not 2 <= len(text) <= 90 or len(text.split()) > 14:
        return None
    if any(mark in text for mark in ("```", "http", "[", "]", "{", "}")):
        return None
    if _CHIP_META_RE.match(text) or _CHIP_ASSISTANT_Q_RE.match(text):
        return None
    return text


def clean_followups(chips: list[str], last_user: str,
                    last_assistant: str) -> list[str]:
    """Keep only plain, short chips that are about this exchange.

    A chip passes when it shares a real topic word with the user's
    ask or the reply, or is one of the plain generic next steps
    below. Duplicates of the user's own ask are dropped."""
    topic = _chip_words(last_user) | _chip_words(
        re.sub(r"```.*?```", " ", last_assistant or "", flags=re.S)[:4000])
    # FIX47-B: keys are compared after stripping "?.", so the
    # plain set must be stored stripped too — "how do i run
    # this code?" / "what should i do next?" never matched,
    # and the run chip was dropped after a code reply whose
    # ask never said the word code ("snake game banao").
    plain = {"give me a simple example", "explain this in simpler words",
             "what should i do next", "explain this code simply",
             "how do i run this code",
             "give a small example to test it", "continue this reply",
             # Hinglish plain next steps, same standing.
             "example do", "aur batao", "hindi me batao",
             "short me batao", "detail me batao",
             "samjhao phir se",
             # FIX48-B: plain_followup_chip accepted these
             # Hinglish next steps but the relevance gate
             # dropped them (no topic word overlaps), while
             # English twins passed.
             "summary do", "table banao", "notes banao",
             "english me batao", "step by step batao",
             "dobara batao", "phir se samjhao",
             "simple me samjhao", "aur example do",
             "quiz lo", "quiz me", "samajh nahi aaya",
             "pros and cons", "diagram banao",
             "practice questions do", "difference batao",
             "advantages batao", "real life example do",
             "aur detail chahiye", "continue karo",
             "aage batao", "code chalao", "galti fix karo",
             "error fix karo", "run karke dikhao",
             "iska code do", "code samjhao",
             # FIX49-B: English plain twins of the Hinglish
             # chips above were dropped for lack of a topic
             # word ("Make a table" vs "Table banao",
             # "Summarize this" vs "Summary do", "Tell me
             # more" vs "Aur batao"), and so were study
             # next steps (MCQ/exam/points/fark/fayde).
             "give examples", "more examples",
             "explain simply", "explain in hindi",
             "explain in english", "make a table",
             "make notes", "summarize this",
             "summarise this", "tell me more",
             "chhota summary do", "bada summary do",
             "points me batao", "bullet points me do",
             "flowchart banao", "mind map banao",
             "mcq do", "important questions do",
             "exam ke liye batao", "fark batao",
             "comparison karo", "tulna karo",
             "disadvantages batao", "fayde batao",
             "nuksan batao", "history batao",
             "itihas batao", "future batao",
             "applications batao", "translate karo",
             "anuvaad karo", "rewrite karo", "short karo",
             "expand karo", "next batao", "repeat karo",
             "yaad karne ki trick batao", "mnemonic batao",
             "roz ki zindagi me example do",
             "debug karo", "optimize karo",
             "explain the code", "output batao",
             "result batao", "code likho",
             # P51B3-A: Devanagari plain next steps, same standing
             # as their Hinglish/English twins.
             "एक आसान उदाहरण दो", "और आसान शब्दों में समझाओ",
             "इस कोड को आसान शब्दों में समझाओ",
             "यह कोड कैसे चलाऊँ", "छोटा उदाहरण देकर दिखाओ",
             # P51B6-A: quiz/test next steps and their Hindi twins
             # passed plain_followup_chip (or now do) but the
             # relevance gate dropped them — no topic word overlaps.
             "quiz me on this", "test my understanding",
             "test me on this", "more details please",
             "क्विज़ लो", "मेरा टेस्ट लो", "टेस्ट करो मुझे",
             # P51B7-B: plain next steps whose twins passed were
             # dropped for no topic word — chart/diagram/homework/
             # practice in English, Hindi and Hinglish alike.
             "draw a diagram of this", "make a chart of this",
             "ask me questions", "practice with me",
             "give me homework", "give me practice questions",
             "short answer do", "ek line me batao",
             "one line answer do", "true false questions do",
             "fill in the blanks do", "revision karwao",
             "mock test lo", "interview questions do",
             "real example do", "simple bhasha me batao",
             "एक चार्ट बनाओ", "एक डायग्राम बनाओ",
             "इसका सारांश दो", "सारांश दो", "मुझे अभ्यास दो",
             "अभ्यास प्रश्न दो", "और बताओ",
             # P51B8-A: plain transform next steps (translate /
             # flashcards / shorten / grammar / timeline) were
             # dropped for no topic word in every language.
             "translate this to hindi", "translate this to english",
             "make flashcards", "give me a mnemonic",
             "summarize in one line", "summarise in one line",
             "explain like i am five", "explain like im five", "add more examples",
             "shorten this", "make it formal", "rewrite politely",
             "check grammar", "correct my english",
             "give pros and cons", "compare both",
             "make a timeline", "give me a checklist",
             "flashcards banao", "ek line me summary do",
             "formal me likho", "grammar check karo",
             "timeline banao", "checklist do",
             "एक लाइन में सारांश दो", "फ्लैशकार्ड बनाओ",
             "समयरेखा बनाओ", "मुझे एक चेकलिस्ट दो",
             "औपचारिक भाषा में लिखो", "व्याकरण ठीक करो",
             "और उदाहरण दो", "इसे छोटा करो"}
    # FIX47-B: code chips only after a code reply — a model
    # chip "Explain this code simply" after a gravity answer
    # passed the plain gate and confused.
    code_plain = {"explain this code simply",
                  "how do i run this code",
                  "give a small example to test it",
                  # FIX48-B: Hinglish code chips likewise only
                  # after a code reply.
                  "code chalao", "galti fix karo",
                  "error fix karo", "run karke dikhao",
                  "iska code do", "code samjhao",
                  # FIX49-B: debug/optimize/output/code-likho
                  # chips likewise only after a code reply.
                  "debug karo", "optimize karo",
                  "explain the code", "output batao",
                  "result batao", "code likho",
                  "इस कोड को आसान शब्दों में समझाओ",
                  "यह कोड कैसे चलाऊँ", "छोटा उदाहरण देकर दिखाओ"}
    has_code = bool(re.search(r"^\s*(?:```|~~~)", last_assistant or "",
                              flags=re.M)) \
        or "code" in _chip_words(last_user)
    # P51B9-A: plain transform next steps kept dropping for no
    # topic word, one exact phrase at a time ("Mujhe quiz
    # karo", "Table banao iska", "Fayde aur nuksan batao",
    # "Explain like I'm five"). A transform FORM about this
    # reply passes relevance in any of the three languages;
    # code transforms stay code-gated below. Off-topic asks
    # ("Write a poem about cats") carry no transform form.
    transform = re.compile(
        r"\b(?:quiz|eli5|mind ?map|flashcards?|checklist|"
        r"bullet points|pros and cons|fayde|step by step|"
        r"mnemonic|pronunciation|meaning|synonym|antonym|pyq|"
        r"previous year|interview questions|common mistakes|"
        r"galtiyan|important points|short notes|"
        r"(?:table|chart|diagram|flowchart|notes|summary|"
        r"example|examples) (?:banao|do|batao|mein|me|in|"
        r"iska|iske|please)|"
        r"(?:make|draw|give|show) (?:me )?(?:a |an )?"
        r"(?:table|chart|diagram|flowchart|mind ?map)|"
        r"summar(?:ize|ise) (?:this|it) (?:in|with)|"
        r"convert (?:this|it) (?:to|into) (?:a |an )?"
        r"(?:table|chart|diagram|list)|"
        r"compare (?:both|these|them|dono)|dono ko compare|"
        r"detail (?:mein|me) batao|"
        r"(?:hindi|english) (?:mein|me) (?:example|translate)|"
        r"example in (?:hindi|english)|"
        r"yaad karne (?:ki|ke liye)|"
        r"(?:essay|paragraph|application|email|resume|"
        r"cover letter) (?:likho|banao|draft)|"
        r"(?:leave application|email draft)|"
        # P51B10-A: pure transform forms still dropped one exact
        # phrase at a time (translate/shorter/expand/MCQ/numerical/
        # presentation, Hinglish and Hindi twins alike).
        r"mcq|one word answers?|formula sheet|numericals?|"
        r"revision plan|study plan|check my understanding|"
        r"meri samajh check|ask me (?:one|a) question|"
        r"ek sawal pucho|what next|aage kya (?:seekhu|padhu)|"
        r"iske baad kya|compare with|se compare karo|"
        r"difference (?:between|batao dono)|dono mein difference|"
        r"advantages (?:and )?disadvantages|labh aur haani|"
        r"case study|analogy|upma|translate (?:this )?(?:to|into) "
        r"(?:hindi|english)|anuvaad|pronounce|spelling|"
        r"synonyms?|antonyms?|make it shorter|shorter karo|"
        r"chota karo|expand this|vistaar se|"
        r"(?:presentation|slides|ppt|pdf|cheat sheet) "
        r"(?:banao|make|do)|make (?:a )?(?:presentation|slides)|"
        r"with a (?:diagram|flowchart|chart)|diagram se samjhao|"
        r"ratne ki trick|"
        # P51B11-A: sensible next steps still dropped one exact
        # phrase at a time (graph/ek-line/points-mein, important
        # questions, test/homework, derivation/proof, doubt,
        # language-mein-batao, viva, tips, media transforms).
        r"graph (?:banao|do)|ek line (?:mein|me) (?:batao|summary)|"
        r"summary ek line|short (?:mein|me) batao|"
        r"points (?:mein|me) batao|(?:daily life (?:se )?example|example daily life)|"
        r"important questions|test lo|mera test|homework|"
        r"assignment (?:likho|banao|do)|"
        r"(?:audio|video script|reel script|poster|image) "
        r"(?:banao|mein batao|me batao|do)|"
        r"(?:code|python) (?:mein|me) (?:dikhao|likho|batao)|"
        r"deriv(?:e|ation)|proof|prove karo|theorem|"
        r"doubt (?:clear|hai)|mera doubt|"
        r"(?:hindi|english|hinglish|urdu) (?:mein|me) batao|"
        r"baccho ko kaise|bachon ko kaise|viva questions|"
        r"one liner|tips do|shortcuts? batao|"
        # P51B12-A: answer-key/solution/trick/doubt-session/
        # one-page-notes/yaad-kaise/exam-mein-kaise next steps
        # dropped while their twins passed.
        r"answer key|solution (?:batao|do)|trick (?:batao|do)|"
        r"doubt session|one page notes|yaad kaise|"
        r"exam (?:mein|me) kaise|revision karwao|"
        # P51B13-A: revision/weightage/syllabus/rapid-fire/
        # one-word/fill-blanks/true-false/match/label/practical/
        # viva-taiyaar/resume/caption/hashtag/thumbnail/hook/
        # script/voiceover/subtitle next steps dropped.
        r"revision (?:karo|karwao)|weightage|syllabus|"
        r"rapid fire|one word (?:mein|me) batao|"
        r"fill in the blanks|true false|match the following|"
        r"(?:diagram )?label karo|practical file|"
        r"viva (?:ke liye|taiyaar)|resume points|caption|"
        r"hashtags?|thumbnail|hook batao|"
        r"script (?:likho|banao)|voiceover|subtitles?|"
        # P51B14-A: compare/pros-cons/board-pattern/handwritten/
        # speech/debate/letter/notice/language-summary/mock-test/
        # solutions/infographic transforms dropped while their
        # essay/application/diagram twins passed.
        r"compare karo|pros cons|board pattern|"
        r"handwritten notes|"
        r"(?:speech|debate|letter|notice) (?:likho|banao|do)|"
        r"debate points|summary (?:hindi|english) (?:mein|me)|"
        r"simple bhasha (?:mein|me) batao|mock test|"
        r"solutions (?:batao|do)|infographic|"
        # P51B15-A: points-mein-likho/example-ke-saath/answer
        # length/language-level/board-style/sample-paper
        # transforms dropped while their twins passed.
        r"points (?:mein|me) likho|example ke saath|"
        r"(?:very short|long|short) answer|"
        r"(?:speech|debate) (?:english|hindi) (?:mein|me)|"
        r"project file|ppt points|map work|label diagram|"
        r"steps batao|simple english (?:mein|me)|"
        r"class \d+ level|board exam style|"
        r"(?:cbse|ncert) (?:pattern|ke hisaab)|"
        r"sample paper|"
        # P51B16-A: other-language/one-line/table-bana-kar/
        # formula-list/interview-style/level/similarities/
        # cause-effect/saransh transforms dropped while
        # Hindi/English twins passed.
        r"(?:marathi|tamil|telugu|bengali|gujarati|punjabi|"
        r"kannada|malayalam|odia|sanskrit) (?:mein|me) batao|"
        r"(?:one|ek) line (?:mein|me) (?:batao|jawab)|"
        r"table bana kar|formula list|interview style|"
        r"(?:phd|research) (?:level|style)|similarities|"
        r"cause (?:and )?effect|saransh (?:do|batao)|"
        # P51B17-A: Assamese/two-three-lines/visual-bana-kar/
        # comparison/level/exam-view/practical transforms
        # dropped while their twins passed.
        r"assamese (?:mein|me) batao|"
        r"(?:two|three|do|teen) lines? (?:mein|me) batao|"
        r"(?:flowchart|diagram|chart) bana kar|"
        r"comparison batao|"
        r"(?:beginner|advanced) level|exam point of view|"
        r"practical (?:mein|me) batao|"
        # P51B18-A: paragraph/timeline-graph-bana-kar/laabh-
        # haani/college-level/kids/teacher-style/questions-
        # notes-bana-kar/formula/daily-life/uses-upyog-mahatva
        # transforms dropped while their twins passed.
        r"(?:ek|do|one|two) paragraphs? (?:mein|me) batao|"
        r"(?:timeline|graph|questions|notes) bana kar|"
        r"laabh haani batao|college level|"
        r"kids ke liye|teacher style|formula batao|"
        r"daily life (?:mein|me) batao|"
        r"(?:uses|upyog|mahatva) batao|"
        # P51B19-A: example-dekar/udaharan/saral-bhasha/
        # sankshep/interview/bachchon/beginner/point-wise/
        # antar/karan/parinaam/upyogita/prayog/visheshata/
        # prakar/types/itihaas/bhavishya/rozmarra transforms
        # dropped while their twins passed.
        r"example dekar|udaharan do|saral bhasha|"
        r"sankshep do|interview ke liye|"
        r"bachch?on ke liye|beginner ke liye|"
        r"point wise|(?:antar|karan|parinaam|upyogita|"
        r"prayog|visheshata|prakar|types|itihaas|"
        r"bhavishya) batao|rozmarra ka udaharan)\b"
        r"|(?:मुझे प्रश्न पूछो|प्रश्न पूछो|उदाहरण दो|तालिका बनाओ|"
        r"माइंड मैप बनाओ|तालिका में बताओ|"
        r"नोट्स बनाओ|प्रश्न बनाओ|आसान भाषा|बच्चों की तरह|"
        r"रटने की ट्रिक|लाभ और हानि|विस्तार से बताओ|"
        r"चित्र बनाओ|परीक्षा में कैसे|उदाहरण सहित|"
        r"रिवीजन (?:कराओ|करो)|"
        r"अनुवाद करो|सारांश दो|अंतर बताओ|"
        # P51B16-A: Hindi conclusion/definition/key-points/
        # short/simple-language/hard-words transforms dropped.
        r"निष्कर्ष बताओ|परिभाषा बताओ|महत्वपूर्ण बिंदु|"
        r"संक्षेप में बताओ|सरल भाषा में बताओ|कठिन शब्द|"
        # P51B17-A: Hindi summary/pros-cons/picture transforms.
        r"सारांश बताओ|लाभ हानि|चित्र बनाकर|"
        # P51B18-A: Hindi definition/formula transforms.
        r"परिभाषा दो|सूत्र बताओ|प्रकार बताओ|विशेषता बताओ|"
        # P51B20-A: step-by-step (hyphen)/siddh/hal/solve/
        # abhyaas/revision-karao/galti/board-exam/project/
        # presentation and चित्र/तालिका बना कर transforms
        # dropped while their twins passed.
        r"चित्र बना कर|तालिका बना कर)|"
        r"\b(?:step-by-step|siddh karo|hal karo|"
        r"solve karo|abhyaas prashn|revision karao|"
        r"galti kahan hai|(?:board exam|project|"
        r"presentation) ke liye|"
        # P51B21-A: saral-shabdon/sankshep/mukhya-bindu/key-
        # points/example-de-kar/udaharan/samaanta/paper-test/
        # notes-bana-do/formulae/paribhasha/definition/aur-
        # detail/kyun-kaise/galti-sudharo transforms dropped
        # while aasan-bhasha/saransh/fayde twins passed.
        r"saral shabdon|sankshep (?:mein|me) batao|"
        r"mukhya bindu|key points|example de kar|"
        r"udaharan de kar|samaanta batao|"
        r"(?:paper|test) ke liye|notes bana do|"
        r"formulae batao|paribhasha batao|"
        r"definition batao|aur detail batao|"
        r"phir kya hua|uske baad kya|"
        r"(?:kyun|kaise|kab|kahan) hota hai|"
        r"galti sudharo|sudhar kar batao|"
        # P51B22-A: aasan-shabdon/chhota-karke/tulna/kaaran/
        # prabhaav/application/board/practice/sawaal/
        # questions/table-chart-flowchart-bana-do transforms
        # dropped while saral/sankshep/table-banao twins passed.
        r"aasan shabdon|chhota karke|tulna batao|"
        r"kaaran batao|prabhaav batao|application batao|"
        r"board ke liye|practice karao|sawaal do|"
        r"questions do|(?:table|chart|flowchart) bana do)\b|"
        r"(?:सरल शब्दों|हिंदी में बताओ|एक लाइन में बताओ|"
        r"उदाहरण देकर|फायदे बताओ|नोट्स बना दो|"
        # P51B22-A: Hindi aasan-shabdon/tulna/kaaran/mahatva/
        # upyog/pariksha/abhyaas/sawaal/yaad/trick/talika/
        # charan-dar-charan transforms dropped likewise.
        r"आसान शब्दों|तुलना बताओ|कारण बताओ|महत्व बताओ|"
        r"उपयोग बताओ|परीक्षा के लिए|अभ्यास कराओ|सवाल दो|"
        r"याद कैसे करूं|ट्रिक बताओ|तालिका बना दो|"
        r"चरण दर चरण)")  # P51B20-A P51B21-A P51B22-A  # no word-boundary: vowel signs are not word chars
    code_transform = re.compile(
        r"\b(?:debug|optimize|optimise|comments?)\b[^.]*\bcode\b"
        r"|\bcode\b[^.]*\b(?:debug|optimize|optimise|comments?)\b")
    asked = " ".join((last_user or "").lower().split()).strip(" ?.")
    asked_words = _chip_words(last_user)
    out: list[str] = []
    seen: set[str] = set()
    for raw in chips or []:
        chip = _clean_chip(raw)
        if not chip:
            continue
        # P51B6-A: a Hindi chip key kept its danda, so it never
        # matched the plain set / dedupe ("उदाहरण दो।" twice).
        # P51B9-A: "Explain like I'm five" never matched the
        # plain "explain like i am five" — apostrophes are not
        # part of a chip's identity.
        key = chip.lower().replace("'", "").replace(
            "\u2019", "").strip(" ?.।॥")
        if key in seen or key == asked:
            continue
        # FIX43-A: a chip that only repeats the ask ("Explain this
        # code simply" after "explain this code") is not a next
        # step — it read as the app not listening.
        chip_words = _chip_words(chip)
        chip_verb = chip.lower().split()[0].strip("?.") if chip.split() else ""
        if (chip_words and asked_words and chip_words <= asked_words
                and chip_verb in asked.lower().split()):
            continue
        if key in code_plain and not has_code:
            continue
        if key not in plain and not (_chip_words(chip) & topic) \
                and not transform.search(key) \
                and not (has_code and code_transform.search(key)):
            continue
        seen.add(key)
        out.append(chip)
        if len(out) >= 3:
            break
    return out


def plain_followup_chip(chip: str) -> bool:
    """FIX41-E2E: a small model answered the follow-up prompt
    with '{"answer": "Pune"}' and that JSON became a suggestion
    chip the owner could not understand (and clicking it sent
    JSON as the next message). A chip must be a plain sentence
    a person would send — never JSON/code/markup."""
    text = (chip or "").strip()
    if not 3 <= len(text) <= 160:
        return False
    if any(c in text for c in '{}[]`<>'):
        return False
    if re.search(r'"[^"]+"\s*:', text):
        return False
    if not any(c.isalpha() for c in text):
        return False
    # A chip is a next message to SEND: a question or a plain
    # request. The small model also returned statements
    # ("Pune", "I said Pune.") — sending those back is the
    # confusion the owner reported, so they fall back to the
    # heuristic chips instead.
    words = re.findall(r"[A-Za-z']+", text)
    # P51B3-A: a Hindi chip ("गुरुत्वाकर्षण का उदाहरण दो") has no
    # Latin words and was dropped as not plain. Devanagari words
    # ending in a request verb are the user's own next words.
    # P51B6-A: the danda is inside the Devanagari block, so a
    # Hindi chip ending "समझाओ।" had last word "समझाओ।" and was
    # dropped while its English twin ending "." passed.
    hindi = [w.strip("।॥") for w in
             re.findall(r"[\u0900-\u097f]+", text)]
    hindi = [w for w in hindi if w]
    if len(hindi) >= 2 and hindi[-1] in {
            "दो", "बताओ", "समझाओ", "करो", "दिखाओ", "लिखो",
            "बनाओ", "चलाऊँ", "चाहिए", "लो",
            # P51B12-A: "परीक्षा में कैसे लिखूं" dropped as not
            # plain while "Exam mein kaise likhu" is the twin.
            "लिखूं", "करूं", "पढूं", "पढ़ूं", "समझूं",
            "कराओ",  # P51B13-A: "रिवीजन कराओ" not plain
            # P51B9-A: "मुझे प्रश्न पूछो" dropped as not plain.
            "पूछो", "बताइए", "समझाइए"}:
        return True
    # P51B6-A: "टेस्ट करो मुझे" puts the verb mid-chip.
    if len(hindi) >= 2 and hindi[0] in {"क्विज़", "टेस्ट", "परीक्षा"} \
            and any(w in {"करो", "लो", "दो"} for w in hindi):
        return True
    # P51B5-A: a Hindi question chip ("गुरुत्वाकर्षण क्या है?")
    # was dropped as not plain — no Latin words and no request
    # verb — while its English twin passed on the "?".
    if len(hindi) >= 2 and ("?" in text or "？" in text
            or hindi[0] in {"क्या", "कैसे", "क्यों", "कब", "कहाँ",
                            "कौन", "कितना", "कितने"}):
        return True
    if len(words) < 2:
        return False
    if "?" in text:
        return True
    # FIX47-B: Hinglish next steps ("Aur batao", "Example do",
    # "Hindi me batao", "Code chalao", "Galti fix karo") were
    # dropped while their English twins passed — the owner's
    # own words are plain chips too. Verb-final Hinglish is
    # recognised by its closing verb as well as its opener.
    if words[-1].lower() in {
            "batao", "samjhao", "karo", "chalao", "likho",
            "banao", "do", "dikhao", "bhejo", "lo", "karwao",
            # P51B10-A: "Aage kya seekhu" dropped as not plain.
            "seekhu", "padhu", "pucho",
            # P51B11-A: "Baccho ko kaise samjhau" dropped.
            "samjhau",
            # P51B12-A: "Yaad kaise karu" / "Exam mein kaise
            # likhu" dropped as not plain.
            "karu", "likhu", "samjhu"}:
        return True
    # P51B9-A: a Hinglish question chip ("Galtiyan kahan hoti
    # hain") is the user's next words, dropped as not plain
    # while its English twin passed on the "?".
    # P51B9-A: verb-mid Hinglish ("Meaning batao is shabd ka")
    # is the same next step with the object after the verb.
    if {"batao", "samjhao", "karo", "likho", "banao",
            "dikhao", "pucho"} & {w.lower() for w in words[:-1]}:  # P51B10-A
        return True
    lowered = [w.lower() for w in words]
    if lowered[-1] in {"hai", "hain", "tha", "thi"} and {
            "kya", "kaise", "kyun", "kab", "kahan", "kaun",
            "kitna", "kitne", "kis"} & set(lowered):
        return True
    # FIX48-B: "Quiz me" / "Pros and cons" / "Samajh nahi
    # aaya" are plain next steps a person would send.
    if text.lower().strip(" ?.").replace("'", "") in {
            "quiz me", "pros and cons", "samajh nahi aaya",
            "mera doubt hai",  # P51B11-A
            "one page notes",  # P51B12-A
            "more detail please", "more details please",
            "please tell me more"}:
        return True
    return words[0].lower() in {
        "give", "explain", "tell", "show", "what", "how", "why",
        "can", "compare", "summarise", "summarize", "list",
        "write", "make", "create", "help", "go", "describe",
        "suggest", "add", "turn", "convert", "check", "find",
        "plan", "draft", "improve", "continue", "expand",
        "translate", "calculate", "open", "run", "fix",
        "aur", "example", "hindi", "short", "detail",
        "samjhao", "code", "score", "phir", "galti",
        # P51B6-A: "Quiz me on this" / "Test my understanding"
        # are plain next steps, dropped as not plain.
        "quiz", "test",
        # P51B7-B: same for draw/ask/practice/solve openers.
        "draw", "ask", "practice", "solve", "revise",
        "prepare", "design", "build", "debug",
        # P51B8-A: shorten/rewrite/correct openers likewise.
        "shorten", "rewrite", "correct",
        # P51B15-A: answer-length/label/board-style openers
        # ("Very short answer", "Label diagram") dropped as
        # not plain while their verb-final twins passed.
        "very", "long", "label", "simple", "board", "cbse",
        "ncert", "sample", "debate", "speech", "steps"}


def heuristic_followups(last_user: str, last_assistant: str) -> list[str]:
    """Plain deterministic chips, or none when nothing fits.

    Greetings and very short replies get no chips (a suggestion
    after "hi" only confuses); code replies get run/explain steps;
    other substantive replies get at most three plain next steps,
    naming a heading when the reply has one."""
    user = (last_user or "").strip()
    reply = (last_assistant or "").strip()
    if not reply or (_GREETING_RE.match(user) and len(reply) < 80
            and not reply.lstrip().startswith("#")):
        return []
    if re.search(r"^\s*(?:```|~~~)", reply, flags=re.M):
        # FIX43-A: code that stopped inside its fence is incomplete;
        # run/explain chips about it confuse — Continue/rewrite is
        # the one clear next step (the reply itself says so).
        # P51B3-A: ~~~ code earned no chips at all, and a ````
        # example wrapping ``` counted odd = "incomplete".
        # Fence-aware: closes only on same char, >= length, no tag.
        _open = ""
        for _line in reply.splitlines():
            # P51B76-G: full info string (```c# etc.), as
            # in continuation.py — one-token tags inverted
            # complete/incomplete for those replies.
            _m = re.match(r"^\s*(`{3,}|~{3,})\s*(.*?)\s*$", _line)
            if not _m or _m.group(1)[0] in _m.group(2):
                continue
            if not _open:
                _open = _m.group(1)
            elif (_m.group(1)[0] == _open[0]
                    and len(_m.group(1)) >= len(_open)
                    and not _m.group(2)):
                _open = ""
        if _open:
            return []
        if re.search(r"[\u0900-\u097f]", user):
            return clean_followups(
                ["इस कोड को आसान शब्दों में समझाओ",
                 "यह कोड कैसे चलाऊँ",
                 "छोटा उदाहरण देकर दिखाओ"], user, reply)
        # P51B7-B: a Hinglish ask ("snake game ka code likho")
        # earned English code chips while the Hindi-script twin
        # earned Hindi ones — answer in the user's own words.
        if {"likho", "banao", "samjhao", "batao", "chalao",
                "dikhao", "kaise", "kya"} & set(
                re.findall(r"[a-z]+", user.lower())):
            return clean_followups(
                ["Code samjhao", "Run karke dikhao",
                 "Example do"], user, reply)
        return clean_followups(
            ["Explain this code simply", "How do I run this code?",
             "Give a small example to test it"], user, reply)
    if len(reply) < 40 and not reply.lstrip().startswith("#"):
        return []
    chips: list[str] = []
    for line in reply.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            # FIX42-A: "Tell me more about Conclusion" / "about
            # 1. Costs" confused more than it helped. Strip the
            # numbering and markdown a heading carries, and skip
            # section names that name the document, not a topic.
            heading = stripped.lstrip("#").strip().strip("*_`")
            # P51B8-A: inline markdown inside a heading reached
            # the chip ("Tell me more about Gravity** and Force",
            # "Gravity `code").
            heading = re.sub(r"[*`]+", "", heading).strip("\"'")
            heading = re.sub(r"^\d+[.)]\s*", "", heading)
            heading = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", heading)
            heading = " ".join(heading.split()).strip(" :.-")
            # FIX43-A: no chip for a heading the user already asked
            # to be told/explained by name — they just got that
            # answer. ("analyze shop profit" still earns one.)
            already_told = (_chip_words(heading) <= _chip_words(user)
                            and bool({"tell", "explain", "describe",
                                      "detail", "details", "more"}
                                     & set(user.lower().split())))
            if (3 <= len(heading) <= 40 and "?" not in heading
                    and heading.lower() not in _GENERIC_HEADINGS
                    # P51B10-A: "Chapter 5" is furniture, not a topic.
                    and not re.fullmatch(
                        r"(?:chapter|unit|part|section|lesson|"
                        r"अध्याय)\s+\d+", heading, flags=re.IGNORECASE)
                    and not already_told):
                # P51B7-B: the heading chip spoke English to a
                # Hindi/Hinglish ask.
                if re.search(r"[\u0900-\u097f]", user):
                    chips.append(f"{heading} के बारे में और बताओ")
                elif {"samjhao", "batao", "kaise", "kya",
                        "likho", "banao"} & set(
                        re.findall(r"[a-z]+", user.lower())):
                    chips.append(f"{heading} ke baare me aur batao")
                else:
                    chips.append(f"Tell me more about {heading}")
            if len(chips) >= 2:
                break
    # FIX47-B: a long explanation with no headings earned no
    # chips at all, while a headed twin did — two plain next
    # steps about THIS reply, only for an explain-style ask.
    # P51B83-A: 240 was a cliff — a clear 163-char 3-sentence
    # explanation earned no chip (J04 miss); 120 is a substantive
    # paragraph, still above the frontend's 80-char chip gate.
    if not chips and len(reply) >= 120 and {
            "explain", "samjhao", "what", "why", "how", "kya",
            # P51B4-A: "gravity samjha do" / "bata do" are the
            # same explain ask — they earned no chips at all.
            "kaise", "describe", "batao", "samjha", "bata",
            "samjhaiye", "bataiye"} & set(
            re.findall(r"[a-z]+", user.lower())):
        # P51B7-B: Hinglish ask, Hinglish chips (see code lane).
        if {"samjhao", "batao", "kaise", "kya", "samjha",
                "bata", "samjhaiye", "bataiye"} & set(
                re.findall(r"[a-z]+", user.lower())):
            chips = ["Example do", "Simple me samjhao"]
        else:
            chips = ["Give me a simple example",
                     "Explain this in simpler words"]
    # P51B3-A: the Hindi twin — a long Hindi explanation earned
    # no chips while its English twin did.
    if not chips and len(reply) >= 120 and {
            "समझाओ", "क्या", "कैसे", "बताओ", "क्यों"} & set(
            re.findall(r"[\u0900-\u097f]+", user)):
        chips = ["एक आसान उदाहरण दो",
                 "और आसान शब्दों में समझाओ"]
    # P51B83-A: the chip-click turn itself ("Give me a simple
    # example" → substantive reply) earned no next chip, so the
    # strip vanished after one use. Plain rotating next steps;
    # clean_followups drops the one just asked, leaving two.
    if not chips and len(reply) >= 120 and {
            "example", "simpler", "quiz"} & set(
            re.findall(r"[a-z]+", user.lower())):
        chips = ["Quiz me on this",
                 "Explain this in simpler words",
                 "Give me a simple example"]
    return clean_followups(chips, user, reply)

def parse_followups(text: str) -> list[str]:
    """Parse a model reply into chips: JSON list preferred, else
    one-per-line with bullets/numbering stripped. Meta, assistant-
    question, markdown and over-long chips are dropped here;
    relevance to the exchange is gated by clean_followups."""
    chips: list[str] = []
    raw = (text or "").strip()
    start, end = raw.find("["), raw.rfind("]")
    if 0 <= start < end:
        try:
            parsed = json.loads(raw[start:end + 1])
            if isinstance(parsed, list):
                chips = [str(c).strip() for c in parsed
                         if isinstance(c, str)
                         and plain_followup_chip(c)]
        except (ValueError, RecursionError):
            chips = []
    if not chips:
        for line in raw.splitlines():
            cleaned = re.sub(r"^\s*(?:[-*•]|\(\d+\)|\d+[.)])\s*", "", line).strip().strip('"')
            if cleaned:
                chips.append(cleaned)
    out: list[str] = []
    seen: set[str] = set()
    for raw_chip in chips:
        chip = _clean_chip(raw_chip)
        vague = {"give me a concrete example", "what are the trade-offs?",
                 "summarise this in 3 bullet points",
                 "summarize this in 3 bullet points",
                 "what should i do next?", "tell me more", "go deeper",
                 "explain more"}
        if (chip and chip.lower().strip(" ?.।॥") not in seen
                and chip.lower() not in vague and len(chip) <= 90
                and len(chip.split()) <= 12
                and plain_followup_chip(chip)):
            seen.add(chip.lower().strip(" ?.।॥"))
            out.append(chip)
    return out[:MAX_FOLLOWUPS]


# --------------------------------------------------------- deferred tools
def search_tools(query: str, definitions: list[Any], *, limit: int = 8,
                 allowed: set[str] | None = None) -> list[dict]:
    """Ranked keyword search over tool definitions.

    Scoring: exact name token > name substring > description token >
    parameter-name token. Deterministic (score desc, name asc). Only
    matched tools' schemas are returned — that is the deferred load:
    the caller (a run, or the UI) receives full schemas for matches
    and nothing for the rest of the catalogue."""
    terms = [t for t in re.split(r"[^a-z0-9]+", (query or "").lower()) if len(t) >= 2]
    results = []
    for definition in definitions:
        name = getattr(definition, "name", "") or ""
        if allowed is not None and name not in allowed:
            continue
        description = getattr(definition, "description", "") or ""
        params = getattr(definition, "parameters", None) or {}
        param_names = []
        if isinstance(params, dict):
            props = params.get("properties")
            if isinstance(props, dict):
                param_names = list(props.keys())
        name_l, desc_l = name.lower(), description.lower()
        name_tokens = set(re.split(r"[^a-z0-9]+", name_l))
        score = 0
        for term in terms:
            if term in name_tokens:
                score += 10
            elif term in name_l:
                score += 6
            if term in desc_l:
                score += 3
            if any(term in p.lower() for p in param_names):
                score += 2
        if terms and score == 0:
            continue
        results.append({
            "name": name,
            "description": description,
            "read_only": bool(getattr(definition, "read_only", False)),
            "score": score,
            "parameters": params if isinstance(params, dict) else {},
        })
    results.sort(key=lambda r: (-r["score"], r["name"]))
    return results[:max(1, min(limit, 25))]


SEARCH_TOOLS_SCHEMA = {
    "type": "function",
    "function": {
        "name": "search_tools",
        "description": (
            "Search the available tool catalogue by keyword and load the "
            "matching tools for this run. Tools are not loaded until "
            "searched for: call this first with what you need to do "
            "(e.g. 'read file', 'web search'), then call the loaded tool."),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string",
                          "description": "Keywords describing the capability needed"},
            },
            "required": ["query"],
        },
    },
}


# ------------------------------------------------------- background turns
def turn_out(turn: Any) -> dict:
    try:
        steer = json.loads(turn.steer_json or "[]")
        if not isinstance(steer, list):
            steer = []
    except (ValueError, RecursionError):
        steer = []
    return {
        "id": turn.id,
        "chat_id": turn.chat_id,
        "model": turn.model,
        "content": turn.content,
        "use_tools": bool(turn.use_tools),
        "status": turn.status,
        "pending_steer": steer,
        "result_message_id": turn.result_message_id,
        "error": turn.error,
        "created_at": turn.created_at.isoformat() if turn.created_at else None,
        "started_at": turn.started_at.isoformat() if turn.started_at else None,
        "finished_at": turn.finished_at.isoformat() if turn.finished_at else None,
    }


async def _collect_completion(model_id: str, messages: list[dict], db: Any,
                              user_id: str) -> str:
    from . import llm

    parts: list[str] = []
    async for chunk in llm.stream_completion(
            model_id, messages, db, user_id=user_id, usage_modality="chat"):
        text = chunk if isinstance(chunk, str) else getattr(chunk, "text", "") or ""
        if text:
            parts.append(text)
    return "".join(parts).strip()


async def _drain_steer(turn_id: str) -> list[str]:
    """Atomically take pending steering messages for a turn."""
    from .database import AsyncSessionLocal
    from .models import BackgroundTurn

    async with AsyncSessionLocal() as db:
        turn = await db.get(BackgroundTurn, turn_id)
        if turn is None:
            return []
        try:
            steer = json.loads(turn.steer_json or "[]")
        except (ValueError, RecursionError):
            steer = []
        if not steer:
            return []
        # P38-STRESS: conditional on the exact queue read — a steer
        # appended (or a rival drain) between read and write is
        # never silently dropped; the loser drains nothing and the
        # winner/next boundary takes the queue.
        result = await db.execute(
            update(BackgroundTurn)
            .where(BackgroundTurn.id == turn_id,
                   BackgroundTurn.steer_json == turn.steer_json)
            .values(steer_json="[]")
            .execution_options(synchronize_session=False))
        await db.commit()
        if result.rowcount != 1:
            return []
        return [str(s) for s in steer if str(s).strip()]


async def _run_turn(turn_id: str) -> None:  # noqa: PLR0912, PLR0915 — one linear turn lifecycle
    """Execute one background turn end to end on its own sessions."""
    from .database import AsyncSessionLocal
    from .models import BackgroundTurn, Chat, Message
    from .notifications import record_notification

    async with AsyncSessionLocal() as db:
        turn = await db.get(BackgroundTurn, turn_id)
        if turn is None or turn.status != "queued":
            return
        chat = await db.get(Chat, turn.chat_id)
        if chat is None:
            # P38-STRESS: conditional queued -> failed.
            await db.execute(
                update(BackgroundTurn)
                .where(BackgroundTurn.id == turn_id,
                       BackgroundTurn.status == "queued")
                .values(status="failed",
                        error="The conversation no longer exists.",
                        finished_at=datetime.now(UTC))
                .execution_options(synchronize_session=False))
            await db.commit()
            return
        # P38-STRESS: the claim is one conditional UPDATE
        # (queued -> running) in the same transaction as the user
        # message. A queued-cancel (or a rival pump) that won first
        # means no message is appended and no model spend happens —
        # the old check-then-write ran a cancelled turn anyway.
        claimed = await db.execute(
            update(BackgroundTurn)
            .where(BackgroundTurn.id == turn_id,
                   BackgroundTurn.status == "queued")
            .values(status="running", started_at=datetime.now(UTC))
            .execution_options(synchronize_session=False))
        if claimed.rowcount != 1:
            await db.rollback()
            return
        user_message = Message(chat_id=chat.id, role="user", content=turn.content)
        db.add(user_message)
        chat.updated_at = datetime.now(UTC)
        await db.commit()
        chat_id, user_id, model_id = chat.id, turn.user_id, turn.model
        content, use_tools = turn.content, bool(turn.use_tools)
        instructions, summary = chat.instructions, chat.summary
        compacted_id = chat.compacted_through_message_id
        history_rows = list(await db.scalars(
            select(Message).where(Message.chat_id == chat_id)
            .order_by(Message.created_at, Message.id)))
    # History for the provider: everything before this turn's user
    # message, with the compacted prefix replaced by the summary.
    history = history_rows[:-1] if history_rows else []
    messages: list[dict] = []
    if instructions:
        messages.append({"role": "system", "content": instructions})
    if compacted_id and summary:
        pairs, seen = [], False
        for row in history:
            if not seen:
                pairs.append((row.role, row.content))
                if row.id == compacted_id:
                    seen = True
        live = [{"role": r.role, "content": r.content} for r in history]
        messages.extend(apply_compaction(live, pairs, summary))
    else:
        messages.extend({"role": r.role, "content": r.content}
                        for r in history[-_HISTORY_LIMIT:])
    messages.append({"role": "user", "content": content})

    answer = ""
    error: str | None = None
    steered: list[str] = []
    try:
        if use_tools:
            answer, steered = await _run_tool_lane(
                turn_id, model_id, content, messages, user_id)
        else:
            async with AsyncSessionLocal() as db:
                answer = await _collect_completion(model_id, messages, db, user_id)
            # Plain lane steering boundary: apply queued steering in
            # one follow-up round so it genuinely shapes the reply
            # the user reads, instead of being dropped.
            for _ in range(3):
                pending = await _drain_steer(turn_id)
                if not pending:
                    break
                steered.extend(pending)
                messages.append({"role": "assistant", "content": answer})
                messages.append({"role": "user", "content": (
                    "Steering from the user while you were answering — "
                    "revise your reply accordingly and give the full "
                    "revised answer:\n" + "\n".join(f"- {s}" for s in pending))})
                async with AsyncSessionLocal() as db:
                    revised = await _collect_completion(
                        model_id, messages, db, user_id)
                if revised:
                    answer = revised
        if not answer:
            error = "The model returned an empty reply."
    except asyncio.CancelledError:
        await _finish_turn(turn_id, status="cancelled",
                           error="Cancelled by you.")
        raise
    except Exception as exc:  # noqa: BLE001 — recorded on the turn, never lost
        logger.warning("background turn %s failed: %s", turn_id, exc)
        error = str(exc)[:500] or "The background turn failed."

    if error:
        await _finish_turn(turn_id, status="failed", error=error)
        return
    if steered:
        answer += ("\n\n_Steering applied: "
                   + "; ".join(steered)[:300] + "_")
    async with AsyncSessionLocal() as db:
        turn = await db.get(BackgroundTurn, turn_id)
        chat = await db.get(Chat, chat_id)
        if turn is None or chat is None:
            return
        reply = Message(chat_id=chat_id, role="assistant", content=answer,
                        model=model_id)
        db.add(reply)
        await db.flush()
        # P38-STRESS: conditional running -> done; if a cancel
        # finalized first, the reply insert rolls back with it
        # instead of resurrecting the turn as done.
        done = await db.execute(
            update(BackgroundTurn)
            .where(BackgroundTurn.id == turn_id,
                   BackgroundTurn.status == "running")
            .values(status="done", result_message_id=reply.id,
                    finished_at=datetime.now(UTC))
            .execution_options(synchronize_session=False))
        if done.rowcount != 1:
            await db.rollback()
            return
        chat.updated_at = datetime.now(UTC)
        await record_notification(
            db, user_id=user_id, dedup_key=f"background-turn:{turn_id}",
            kind="background_turn_done",
            title="Background reply ready",
            body=(chat.title or "Conversation")[:200],
            source_type="chat", source_id=chat_id, run_id=turn_id)
        await db.commit()


async def _run_tool_lane(turn_id: str, model_id: str, content: str,
                         messages: list[dict], user_id: str) -> tuple[str, list[str]]:
    """Agent lane: deferred tool search + mid-run steering injection."""
    from .code_agent import CHAT_AGENT_TOOLS, run_agent
    from .database import AsyncSessionLocal

    steered: list[str] = []
    pending: list[str] = []

    async def steering_source() -> list[str]:
        got = await _drain_steer(turn_id)
        steered.extend(got)
        return got

    context = "\n".join(
        f"{m['role']}: {m['content'][:500]}" for m in messages[:-1][-10:])
    answer = ""
    async with AsyncSessionLocal() as db:
        async for step in run_agent(
                content, model_id, db, user_id=user_id,
                tool_names=list(CHAT_AGENT_TOOLS),
                extra_system=(f"Conversation so far:\n{context}" if context else ""),
                deferred_tools=True, steering_source=steering_source):
            if step.kind == "answer":
                answer = step.content or answer
            elif step.kind == "error":
                raise RuntimeError(step.content or "Agent run failed")
    pending = await _drain_steer(turn_id)
    if pending:
        # Steering that arrived after the final iteration still gets
        # one honest revision round rather than vanishing.
        steered.extend(pending)
        messages.append({"role": "assistant", "content": answer})
        messages.append({"role": "user", "content": (
            "Steering from the user — revise your reply accordingly "
            "and give the full revised answer:\n"
            + "\n".join(f"- {s}" for s in pending))})
        async with AsyncSessionLocal() as db:
            revised = await _collect_completion(model_id, messages, db, user_id)
        if revised:
            answer = revised
    return answer.strip(), steered


async def _finish_turn(turn_id: str, *, status: str, error: str) -> None:
    from .database import AsyncSessionLocal
    from .models import BackgroundTurn, Chat
    from .notifications import record_notification

    async with AsyncSessionLocal() as db:
        turn = await db.get(BackgroundTurn, turn_id)
        if turn is None or turn.status in ("done", "failed", "cancelled"):
            return
        # P38-STRESS: conditional on the exact status read; only
        # the winner records the notification.
        result = await db.execute(
            update(BackgroundTurn)
            .where(BackgroundTurn.id == turn_id,
                   BackgroundTurn.status == turn.status)
            .values(status=status, error=error,
                    finished_at=datetime.now(UTC))
            .execution_options(synchronize_session=False))
        if result.rowcount != 1:
            await db.rollback()
            return
        chat = await db.get(Chat, turn.chat_id)
        await record_notification(
            db, user_id=turn.user_id, dedup_key=f"background-turn:{turn_id}",
            kind=f"background_turn_{status}",
            title="Background reply " + ("cancelled" if status == "cancelled" else "failed"),
            body=((chat.title if chat else "") or "Conversation")[:200],
            source_type="chat", source_id=turn.chat_id, run_id=turn_id)
        await db.commit()


async def _pump(chat_id: str) -> None:
    """Run queued turns for one chat in order, one at a time."""
    from .database import AsyncSessionLocal
    from .models import BackgroundTurn

    while True:
        async with AsyncSessionLocal() as db:
            running = await db.scalar(
                select(BackgroundTurn.id).where(
                    BackgroundTurn.chat_id == chat_id,
                    BackgroundTurn.status == "running"))
            nxt = None if running else await db.scalar(
                select(BackgroundTurn.id).where(
                    BackgroundTurn.chat_id == chat_id,
                    BackgroundTurn.status == "queued")
                .order_by(BackgroundTurn.created_at, BackgroundTurn.id))
        if not nxt:
            return
        task = asyncio.create_task(_run_turn(nxt))
        _TASKS[nxt] = task
        try:
            await task
        except asyncio.CancelledError:
            pass
        finally:
            _TASKS.pop(nxt, None)


_PUMPS: dict[str, asyncio.Task] = {}


def schedule_pump(chat_id: str) -> None:
    """Ensure a pump task exists for this chat (idempotent)."""
    existing = _PUMPS.get(chat_id)
    if existing is not None and not existing.done():
        return
    try:
        task = asyncio.create_task(_pump(chat_id))
    except RuntimeError:  # no running loop (sync test harness)
        return
    _PUMPS[chat_id] = task
    task.add_done_callback(lambda _t, cid=chat_id: _PUMPS.pop(cid, None))


def cancel_turn_task(turn_id: str) -> bool:
    task = _TASKS.get(turn_id)
    if task is not None and not task.done():
        task.cancel()
        return True
    return False


async def reconcile_background_turns(db: Any, user_id: str) -> dict:
    """Honest restart recovery for the caller's turns: a turn still
    marked running with no live task in this process was interrupted
    by a restart — mark it interrupted (never silently re-run, the
    model may already have been billed); queued turns resume."""
    from .models import BackgroundTurn

    # FIX14-SPEED: reconcile rides every 3 s background-turn poll;
    # it only needs id/status/chat_id. Loading full rows hauled each
    # turn's content (up to 100k chars) and steer_json per poll.
    rows = list(await db.execute(select(
        BackgroundTurn.id, BackgroundTurn.status,
        BackgroundTurn.chat_id).where(
        BackgroundTurn.user_id == user_id,
        BackgroundTurn.status.in_(("running", "queued")))))
    interrupted = 0
    chats_to_pump: set[str] = set()
    stale_ids = [turn.id for turn in rows
                 if turn.status == "running" and turn.id not in _TASKS]
    for turn in rows:
        if turn.status == "queued":
            chats_to_pump.add(turn.chat_id)
    # FIX27-B: one conditional UPDATE per 200 stale turns instead
    # of one per turn on this 3 s poll path (500 stale turns cost
    # 501 queries). P38-STRESS guard preserved: status="running"
    # is still in the WHERE and only wins (rowcount) are counted.
    finished_at = datetime.now(UTC)
    for start in range(0, len(stale_ids), 200):
        result = await db.execute(
            update(BackgroundTurn)
            .where(BackgroundTurn.id.in_(stale_ids[start:start + 200]),
                   BackgroundTurn.status == "running")
            .values(
                status="interrupted",
                error=("Interrupted by a restart while running. "
                       "Send it again if you still want this reply."),
                finished_at=finished_at)
            .execution_options(synchronize_session=False))
        interrupted += result.rowcount or 0
    if interrupted:
        await db.commit()
    for chat_id in chats_to_pump:
        schedule_pump(chat_id)
    return {"interrupted": interrupted, "resumed_chats": len(chats_to_pump)}
