"""FIX13-CHAT (fix-and-perfect round 13, worker B): chat/voice/Jarvis.

No new features. Hunted: instant reminder stated times that still
saved no-time/wrong-time reminders, candidate-vs-backend parity for
the FIX12 date/spoken-arithmetic forms, voice-approval sensitive
verb inflections/concatenations, clear spoken decisions, tool
selection -es/irregular stems, tiny-local intent words, speech
cleaning table pipes/emoji, telling ack-all unseen tellings and
what-needs-me section duplication.
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))
FE = ROOT / "mainfiles" / "frontend" / "js"


def _node(script):
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        check=False, capture_output=True, text=True, timeout=60, cwd=ROOT,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout.strip().splitlines()[-1])


STUBS = """
globalThis.localStorage = { getItem: () => null, setItem: () => {},
  removeItem: () => {} };
globalThis.window = { addEventListener() {}, location: { hostname: 'localhost', port: '8001' } };
globalThis.document = { dispatchEvent: () => {}, addEventListener: () => {},
  createElement: () => ({ set innerHTML(v) { this.value = v; }, value: '' }),
  getElementById: () => null, querySelector: () => null };
"""


# --- instant reminders ----------------------------------------------------

def test_instant_reminder_stated_times_never_buried_or_dropped():
    from backend.instant_commands import parse_instant_command as parse

    # Each states a time the one-shot grammar cannot honour as
    # parsed: it saved a no-time reminder (never announces) or
    # fired at a different time with the stated one in the title.
    for text in (
            # P51B87-B: dot-clock, weekday (on/bare/this),
            # leading-tomorrow, half-hour and tomorrow-5pm
            # forms are honoured exactly now (FIX34-43/
            # P51B87-B) — exact dues in test_p51b87_b_chat.py.
            "remind me to call home in the morning",
            "remind me to call home in the evening",
            "remind me to call home after 5 pm",
            "remind me to call home around 5",
            "remind me to call home in 2 years",
            "remind me to call home on 25/12",
            "remind me to call home on 2026-12-25",
            "remind me to call home hourly",
            "remind me to call home every hour",
            "remind me to call home every 30 minutes",
            "remind me to call home later today",
            "remind me to call home tonight at 9 pm",
            # FIX24-E2E: "next week at 9 am" is now honoured
            # exactly (in_days_at), no longer a refusal.
            "remind me to call home 5 pm tomorrow"):
        assert parse(text) is None, text
    # Ordinary forms still parse; comma amounts and "by tomorrow"
    # keep their stated time and a clean title.
    plan = parse("remind me to call home in 1,000 minutes")
    assert plan["title"] == "call home"
    assert plan["due"] == {"kind": "in_minutes", "minutes": 1000}
    plan = parse("remind me to call home by tomorrow")
    assert plan["title"] == "call home"
    assert plan["due"]["kind"] == "day_at"
    assert parse("remind me to call Friday's client tomorrow")["due"][
        "kind"] == "day_at"
    assert parse("remind me to call home")["due"] == {"kind": "none"}


def test_instant_candidate_matches_fix12_backend_forms():
    # FIX12 taught the backend spoken date/arithmetic forms, but
    # the frontend candidate check never sent them, so they fell
    # to the model (or nothing offline) in real chat.
    out = _node(STUBS + """
const m = await import('./mainfiles/frontend/js/features/chat/instant_commands.js');
console.log(JSON.stringify([
  'date', 'what day is today', 'which day is today', 'tell me the date',
  'what is 15 percent of 200', 'what is 7 times 8',
  'calculate 100 divided by 4', 'calculate 1,000 + 500',
  'explain gravity'].map((t) => m.isInstantCandidate(t))));
""")
    assert out == [True] * 8 + [False], out
    from backend.instant_commands import parse_instant_command as parse

    assert parse("calculate 1,000 + 500") == {
        "command": "calculate", "expression": "1000 + 500"}
    assert parse("date")["command"] == "date"


# --- voice approval ---------------------------------------------------------

def test_voice_sensitive_inflected_and_concatenated_verbs():
    from backend.voice.session import is_sensitive_tool

    # Inflected/concatenated spellings of sensitive verbs were
    # voice-approvable; a misheard yes must not delete/publish/
    # spend/run/book either.
    for name in ("deletes_file", "deleting_file", "file_deletion",
                 "publishing_post", "deletefile", "sendemail",
                 "filedelete", "paid_invoice", "dropped_table",
                 "notified_user", "run_script", "book_flight",
                 "order_food", "format_disk", "restart_service",
                 "lock_computer", "unlock_door", "post_tweet",
                 "reply_thread", "forward_mail"):
        assert is_sensitive_tool(name) is True, name
    # Ordinary creates/reads stay voice-approvable (FIX11 pin).
    for name in ("web_search", "create_note", "read_file", "write_file",
                 "cancel_delegation", "list_notes", "runtime_status"):
        assert is_sensitive_tool(name) is False, name


def test_spoken_decision_clear_forms():
    from backend.voice.session import parse_spoken_decision

    for text in ("yup", "okay do it", "please do it",
                 "yes go ahead please", "sure go ahead",
                 "yes approve it", "ok approve", "yes please thank you"):
        assert parse_spoken_decision(text) is True, text
    for text in ("do not do it", "no don't do it", "please don't",
                 "stop please", "deny please", "reject please",
                 "no stop", "never"):
        assert parse_spoken_decision(text) is False, text
    # Hedged/ambiguous forms still decide nothing.
    for text in ("sounds good", "fine", "not now", "yes but no",
                 "maybe"):
        assert parse_spoken_decision(text) is None, text


# --- tool selection / tiny local -------------------------------------------

def test_tool_selection_es_and_irregular_stems():
    from backend.agent_runtime.tool_selection import _name_token_bonus

    for query, name in (("watches videos", "watch_video"),
                        ("fixes bugs", "fix_bug"),
                        ("searches chats", "search_chat"),
                        ("classes today", "class_today"),
                        ("statuses check", "status_check"),
                        ("chose a model", "choose_model"),
                        ("drew a chart", "draw_chart"),
                        ("gave a note", "give_note"),
                        ("got the file", "get_file"),
                        ("saw the image", "see_image"),
                        ("spoke aloud", "speak_aloud"),
                        ("forgot the password", "forget_password"),
                        ("spent money", "spend_money"),
                        ("went home", "go_home"),
                        ("children notes", "child_note")):
        assert _name_token_bonus(query, name) >= 0.10 - 1e-9, (query, name)


def test_tiny_local_intent_words_keep_tools():
    from backend.providers.ollama import tiny_local_plain_chat

    # These stripped the tool/live-info loop, so the tiny model
    # answered action/live asks from memory.
    for prompt in ("message mom hello", "call mom", "buy milk",
                   "order food", "pay the bill", "transfer money",
                   "set a timer for 5 minutes", "set an alarm for 7",
                   "paint a picture of a cat", "transcribe this audio",
                   "merge these pdfs", "will it snow tomorrow",
                   "temperature outside", "traffic to the airport",
                   "reminders for today", "songs by Arijit",
                   "videos of cats", "record my voice", "lock my computer",
                   "text mom I am late"):
        assert tiny_local_plain_chat("qwen2.5:0.5b", prompt) is False, prompt
    # Plain chat stays direct (warm/speed path protected).
    assert tiny_local_plain_chat("qwen2.5:0.5b", "hi") is True
    assert tiny_local_plain_chat("qwen2.5:0.5b", "explain gravity") is True


# --- speech cleaning ---------------------------------------------------------

def test_speech_clean_table_pipes_and_emoji():
    from backend.voice.service import _clean_for_tts

    cases = [
        ("| Name | City |\n|---|---|\n| Ana | Pune |",
         "Name, City Ana, Pune"),
        ("| a || b |", "a, b"),
        ("Done 😀 great work 🎉", "Done great work"),
    ]
    for raw, expected in cases:
        assert _clean_for_tts(raw) == expected, raw
    out = _node(STUBS + """
const m = await import('./mainfiles/frontend/js/features/voice/controller.js');
console.log(JSON.stringify([
  '| Name | City |\\n|---|---|\\n| Ana | Pune |',
  '| a || b |', 'Done 😀 great work 🎉'].map((t) => m.cleanForSpeech(t))));
""")
    assert out == [expected for _raw, expected in cases], out


# --- telling -----------------------------------------------------------------

def test_telling_ack_all_never_acks_unseen():
    from backend import telling

    # FIX27-B: the fake predated the FIX26 conditional update (no
    # id, no rowcount) and had been failing since; ids + a
    # RETURNING-shaped update result restore the pin.
    events = [
        SimpleNamespace(id="e1", user_id="u", status="pending",
                        importance="info", source="job",
                        acknowledged_at=None, ack_via=None,
                        updated_at=None),
        SimpleNamespace(id="e2", user_id="u", status="pending",
                        importance="info", source="reminder",
                        acknowledged_at=None, ack_via=None,
                        updated_at=None),
    ]

    class FakeResult:
        def __init__(self, rows):
            self._rows = rows

        def scalars(self):
            return SimpleNamespace(all=lambda: self._rows)

        def all(self):  # FIX30-C column-select shape
            return self._rows

    updates = []

    class FakeDB:
        async def execute(self, stmt):
            if str(stmt).lstrip().upper().startswith("UPDATE"):
                updates.append(stmt)
                return FakeResult(["e1"])
            return FakeResult(events)

        async def flush(self):
            pass

    async def fake_prefs(_db, _user):
        # FIX22-E2E: pin quiet hours off — with defaults this
        # test failed every night (22:00-07:00 held both events).
        prefs = telling.validate_prefs(
            {"sources": {"reminder": False},
             "quiet_start": None, "quiet_end": None})
        return prefs, {}

    original = telling.load_prefs
    telling.load_prefs = fake_prefs
    try:
        count = asyncio.run(telling.acknowledge_all(FakeDB(), user_id="u"))
    finally:
        telling.load_prefs = original
    # The reminder telling is source-off (invisible in the digest):
    # ack-all must not dismiss it unseen (FIX4 principle).
    assert count == 1
    # P51B87-B: ack is one conditional UPDATE (FIX26/27), not
    # per-row mutation — only the visible e1 is in its params,
    # the source-off e2 is never named.
    params = [v for stmt in updates
              for v in stmt.compile().params.values()]
    flat = [x for v in params
            for x in (v if isinstance(v, (list, tuple)) else [v])]
    assert "e1" in flat and "e2" not in flat


def test_what_needs_me_sections_never_duplicate():
    from backend import telling

    def event(source, importance, title):
        return SimpleNamespace(
            id=title, source=source, importance=importance, title=title,
            body="", surface="", status="pending", repeat_count=1,
            escalated_at=None, spoken=False, deliver_after=None,
            created_at=None, acknowledged_at=None, ack_via=None)

    events = [event("reminder", "info", "Water plants"),
              event("calendar", "info", "Dentist"),
              event("job", "info", "Backup done")]

    async def fake_prefs(_db, _user):
        # FIX22-E2E: quiet hours off, else the summary is the
        # held line at night and titles never appear.
        return telling.validate_prefs(
            {"quiet_start": None, "quiet_end": None}), {}

    async def fake_collect(_db, **_kw):
        return {}

    async def fake_pending(_db, _user):
        return events

    saved = (telling.load_prefs, telling.collect_sources,
             telling.pending_events)
    telling.load_prefs, telling.collect_sources, telling.pending_events = (
        fake_prefs, fake_collect, fake_pending)
    try:
        payload = asyncio.run(telling.what_needs_me(object(), user_id="u"))
    finally:
        (telling.load_prefs, telling.collect_sources,
         telling.pending_events) = saved
    # An info reminder/calendar listed in its own section AND in
    # Updates, double-counted in the spoken summary.
    for title in ("Water plants", "Dentist", "Backup done"):
        assert payload["summary"].count(title) == 1, payload["summary"]
    assert sum(payload["counts"].values()) == 3, payload["counts"]
