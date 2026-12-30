"""FIX49-D hunt — speed/memory/first-load.

Groups fixed (bench before -> after, throttled VM; payloads exact):

1. Secret-ciphertext list haul: email accounts, calendar
   subscriptions, CalDAV accounts and watched folders loaded
   every row's ciphertext whole just to answer a boolean (or
   nothing at all) — 100 rows x 20 KB each: ~2.2-2.5 MB peak
   per list for 15-46 KB payloads. Light columns + the boolean
   computed in SQL; ciphertext never leaves SQLite on a list
   load. Payloads byte-identical; create/detail/sync unchanged.
2. Eval-dataset list hauled/parsed/shipped source_json whole
   (100 x 20 KB: 2,015,804 B payload, ~4.3 MB peak) for a
   screen reading only source.up/down. Those two are extracted
   in SQL (types preserved, corrupt/non-object degrades to {},
   missing keys stay missing); other source keys are omitted,
   not emptied. After: 14,604 B, ~235 KB peak. Detail/approve/
   create still return the whole source.
3. Habit list hauled every check-in day ever recorded
   (20 habits x 3,650 days: 73,000 rows, ~23 MB peak, 8.6 s)
   to compute total/last7/streak. Aggregates + a
   gaps-and-islands streak window in SQL: one row per habit
   leaves SQLite, ~277 KB peak, answers identical (future
   rows count in the total only, as before).
4. Memory-note list read a flat 262,144 chars per note for a
   300-char preview (100 x 200 KB: 20 MB read, ~104 ms, on
   the event loop). Chunked head read stops once frontmatter
   + preview are determined (first 8 KB chunk for an ordinary
   note; same cap/result for unclosed-frontmatter and
   whitespace-body notes), and the route runs off-loop.
   After: ~18 ms, payload identical.
5. Debate poll was unconditional: every 2 s tick re-downloaded
   the identical answer (90 B running, the whole transcript
   on a repeat done poll). ETag/304 now (studio/monitor
   precedent): unchanged tick is 0 B, the screen keeps
   polling, any change ships whole in the same response.
6. First load 454,449 -> 454,398 B gz (budget 455,000
   unchanged): dead eager code only — NON_CHAT_MARKERS (no
   importer), the backend-reachable signal (no reader/writer),
   and the provider-meta signal (setter never called, so
   getProviderInfo always fell through to the built-in
   label/state it still returns byte-identically).
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from tests.route_request import empty_request

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles/frontend"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
if str(_ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(_ROOT / "tests"))

from test_fix36_perf import _db, _user  # noqa: E402
from test_fix43_speed import _first_load  # noqa: E402


def test_first_load_dead_eager_trimmed():
    total, _names = _first_load()
    assert total <= 455_000, total  # budget unchanged, never raised
    # Exact/below-round-start pins retired P51B90-G: seam repins;
    # budget above is the durable invariant.
    constants = (_FE / "js/shared/constants.js").read_text(encoding="utf-8")
    state = (_FE / "js/core/state.js").read_text(encoding="utf-8")
    for dead in ("NON_CHAT_MARKERS",):
        assert dead not in constants, dead
    for dead in ("BackendReachable", "ProviderMeta"):
        assert dead not in state, dead
    # Live neighbours stay.
    assert "CHAT_BUCKETS" in constants
    assert "export function getProviderInfo" in state
    assert "'Mock'" in state


def test_ciphertext_lists_light_and_eval_source_extracted():
    Session = _db()

    async def run():
        async with Session() as db:
            u = _user(db)
            from backend.caldav_models import CalDavAccount
            from backend.calendar_models import CalendarSubscription
            from backend.distribution_models import EvalCase, EvalDataset
            from backend.email_models import EmailAccount
            from backend.kb_sync_models import WatchedFolder

            db.add(EmailAccount(
                id="e-set", user_id="u1", label="Set",
                email_address="a@x.io", username="a",
                password_encrypted=b"s" * 20_000, imap_host="imap.x",
                smtp_host="smtp.x"))
            db.add(EmailAccount(
                id="e-empty", user_id="u1", label="Empty",
                email_address="b@x.io", username="b",
                password_encrypted=b"", imap_host="imap.x"))
            db.add(EmailAccount(
                id="e-foreign", user_id="u2", label="Foreign",
                email_address="c@x.io", username="c",
                password_encrypted=b"s" * 20_000, imap_host="imap.x"))
            db.add(CalendarSubscription(
                id="c1", user_id="u1", name="Cal",
                url_encrypted=b"s" * 20_000, url_host="cal.x"))
            db.add(CalDavAccount(
                id="d-set", user_id="u1", name="Dav",
                collection_url="https://dav.x/", username="u",
                password_encrypted=b"s" * 20_000))
            db.add(CalDavAccount(
                id="d-empty", user_id="u1", name="Dav2",
                collection_url="https://dav.x/", username="u",
                password_encrypted=b""))
            db.add(WatchedFolder(
                id="w-set", user_id="u1", name="Repo", path="/tmp",
                token_encrypted=b"s" * 20_000))
            db.add(WatchedFolder(
                id="w-empty", user_id="u1", name="Plain", path="/tmp",
                token_encrypted=b""))
            db.add(EvalDataset(
                id="ds-big", user_id="u1", name="Big", approved=True,
                source_json=json.dumps(
                    {"up": 3, "down": 1, "blob": "x" * 20_000})))
            db.add(EvalDataset(
                id="ds-corrupt", user_id="u1", name="Corrupt",
                source_json="{not json"))
            db.add(EvalDataset(
                id="ds-types", user_id="u1", name="Types",
                source_json=json.dumps({"up": True, "down": None})))
            db.add(EvalDataset(
                id="ds-foreign", user_id="u2", name="Foreign",
                source_json=json.dumps({"up": 9, "down": 9})))
            db.add(EvalCase(
                id="case1", dataset_id="ds-big", user_id="u1",
                prompt="p", reference_reply="r",
                source_kind="annotation", source_id="a1"))
            await db.commit()

            from backend.api_routes.calendar_routes import list_subscriptions
            from backend.api_routes.deferred_routes import list_caldav
            from backend.api_routes.distribution_routes import (
                get_dataset,
                list_datasets,
            )
            from backend.api_routes.email_routes import list_email_accounts
            from backend.api_routes.knowledge_routes import (
                list_watched_folders,
            )

            accounts = (await list_email_accounts(empty_request(), db=db, user=u))["accounts"]
            assert [a["id"] for a in accounts] == ["e-set", "e-empty"] \
                or {a["id"] for a in accounts} == {"e-set", "e-empty"}
            by_id = {a["id"]: a for a in accounts}
            assert by_id["e-set"]["password_set"] is True
            assert by_id["e-set"]["smtp_configured"] is True
            assert by_id["e-empty"]["password_set"] is False
            assert by_id["e-empty"]["smtp_configured"] is False

            subs = (await list_subscriptions(empty_request(), db=db, user=u))["subscriptions"]
            assert len(subs) == 1 and subs[0]["url_host"] == "cal.x"
            assert "url_encrypted" not in json.dumps(subs)

            dav = {a["id"]: a for a in
                   (await list_caldav(db=db, user=u))["accounts"]}
            assert dav["d-set"]["password_set"] is True
            assert dav["d-empty"]["password_set"] is False

            folders = {f["id"]: f for f in
                       (await list_watched_folders(db=db, user=u))["sources"]}
            assert folders["w-set"]["has_token"] is True
            assert folders["w-empty"]["has_token"] is False

            datasets = {d["id"]: d for d in
                        (await list_datasets(db=db, user=u))["datasets"]}
            assert set(datasets) == {"ds-big", "ds-corrupt", "ds-types"}
            assert datasets["ds-big"]["source"] == {"up": 3, "down": 1}
            assert datasets["ds-big"]["case_count"] == 1
            assert datasets["ds-corrupt"]["source"] == {}
            assert datasets["ds-types"]["source"] == {
                "up": True, "down": None}
            # Detail still returns the whole source.
            detail = await get_dataset("ds-big", db=db, user=u)
            assert detail["dataset"]["source"]["blob"] == "x" * 20_000

    asyncio.run(run())


def test_habit_summaries_match_set_logic():
    Session = _db()
    today = datetime.now(UTC).date()

    async def run():
        async with Session() as db:
            u = _user(db)
            from backend.everyday import habit_out, streak_for
            from backend.habit_models import Habit, HabitCheckin

            cases = {
                # streak ending today, gap, older run, future row
                "h-today": [0, 1, 2, 4, 5, -3],
                # today pending: streak ends yesterday
                "h-pending": [1, 2, 3, 10],
                # neither today nor yesterday: no streak
                "h-cold": [5, 6, 7],
                "h-empty": [],
                # long streak past a year
                "h-long": list(range(800)),
            }
            habits = {}
            for hid, offsets in cases.items():
                habit = Habit(id=hid, user_id="u1", title=hid)
                habits[hid] = habit
                db.add(habit)
                for i, offset in enumerate(offsets):
                    db.add(HabitCheckin(
                        id=f"{hid}-{i}", habit_id=hid, user_id="u1",
                        day=today - timedelta(days=offset)))
            await db.commit()

            from backend.api_routes.everyday_routes import list_habits

            listed = {h["id"]: h for h in
                      (await list_habits(empty_request(), db=db, user=u))["habits"]}
            for hid, offsets in cases.items():
                days = {today - timedelta(days=o) for o in offsets}
                expected = habit_out(habits[hid], days, today)
                assert listed[hid] == expected, hid
                assert listed[hid]["streak"] == streak_for(days, today)

    asyncio.run(run())


def test_memory_note_head_read_and_debate_conditional(tmp_path, monkeypatch):
    monkeypatch.setenv("SANGAM_MEMORY_NOTES_DIR", str(tmp_path))
    (tmp_path / "2026-01-03-big.md").write_text(
        "---\ntype: note\ntitle: Big\ncreated: 2026-01-03\n"
        "source: s\nowner: u1\n---\n\n" + "x" * 200_000,
        encoding="utf-8")
    (tmp_path / "2026-01-02-foreign.md").write_text(
        "---\ntype: note\ntitle: Foreign\ncreated: 2026-01-02\n"
        "source: s\nowner: u2\n---\n\nsecret body",
        encoding="utf-8")
    (tmp_path / "2026-01-01-unclosed.md").write_text(
        "---\ntype: note\ntitle: Unclosed\n" + "y" * 5000,
        encoding="utf-8")
    (tmp_path / "2025-12-31-plain.md").write_text(
        "  \n\n" + "z" * 5000, encoding="utf-8")

    from backend.memory.markdown_notes import _read_note_head, list_memory_notes

    # Ordinary big note: first chunk decides it.
    head = _read_note_head(tmp_path / "2026-01-03-big.md")
    assert len(head) == 8192
    notes = {n["filename"]: n for n in list_memory_notes(owner_id="u1")}
    assert set(notes) == {
        "2026-01-03-big.md", "2026-01-01-unclosed.md",
        "2025-12-31-plain.md"}
    assert notes["2026-01-03-big.md"]["title"] == "Big"
    assert notes["2026-01-03-big.md"]["preview"] == "x" * 300
    # Unclosed frontmatter: fields {}, preview from the raw head.
    assert notes["2026-01-01-unclosed.md"]["preview"].startswith("---")
    assert notes["2025-12-31-plain.md"]["preview"] == "z" * 300

    routes = (_ROOT / "mainfiles/backend/api_routes"
              / "memory_research_routes.py").read_text(encoding="utf-8")
    assert "run_in_threadpool(list_memory_notes" in routes

    # Debate poll: first answer carries an ETag, unchanged
    # revalidation is 304/0 B, a status change ships whole.
    from backend.api_routes import deep_routes

    deep_routes._DEBATE_JOBS["deb-test"] = {
        "status": "running", "result": None, "error": None,
        "recipient": None, "user_id": "u1"}
    try:
        user = SimpleNamespace(id="u1")

        def _request(etag=None):
            headers = {"x-sangam-if-none-match": etag} if etag else {}
            return SimpleNamespace(headers=headers)

        first = asyncio.run(deep_routes.debate_job(
            "deb-test", request=_request(), user=user))
        assert first.status_code == 200
        etag = first.headers["etag"]
        again = asyncio.run(deep_routes.debate_job(
            "deb-test", request=_request(etag), user=user))
        assert again.status_code == 304 and not again.body
        deep_routes._DEBATE_JOBS["deb-test"].update(
            status="done", result={"synthesis": "s", "transcript": []})
        changed = asyncio.run(deep_routes.debate_job(
            "deb-test", request=_request(etag), user=user))
        assert changed.status_code == 200
        assert json.loads(changed.body)["status"] == "done"
        # Direct callers still get the plain dict.
        plain = asyncio.run(deep_routes.debate_job(
            "deb-test", request=None, user=user))
        assert plain["status"] == "done"
    finally:
        deep_routes._DEBATE_JOBS.pop("deb-test", None)

    teams = (_FE / "js/features/teams/teams.js").read_text(encoding="utf-8")
    assert "debateEtag" in teams
    assert "X-Sangam-If-None-Match': debateEtag" in teams
    assert "res.status === 304" in teams
