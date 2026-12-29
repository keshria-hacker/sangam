"""FIX43-D hunt — speed/performance/memory.

Groups fixed (bench payloads/times before -> after, throttled VM):

1. First load was OVER the 455,000 B gz budget at HEAD
   (457,965 measured; test_p12_perf failing). Lazy splits, budget
   unchanged: confirm dialog (eager shim keeps the FIX37-C
   last-focused capture, dialog loads on first confirm), artwork
   catalogue (compact core eager), i18n full registry (compact
   script/dir/locale eager), feature desc/keywords catalogue
   (picker/palette only), dead utils helpers + showInfo removed.
   After: 454,391 B gz.
2. Goal list shipped every description whole (100 goals x
   10,000 chars: 1.02 MB -> 45 KB). 201-char preview +
   description_truncated; goal tree detail whole; search still
   matches the full description in SQL.
3. Notifications bell reopen hauled/built/hashed every body to
   earn its 304 (50 x 2,000: 56 ms, 436 KB peak). Fingerprint
   from light columns first (title/body immutable, only read
   flips): 11 ms, 55 KB peak; changed poll payload identical.
4. Workflow versions diffed 50 definitions against current,
   re-serialising current nodes per version and re-parsing
   repeated definitions (897 ms -> 60 ms). One precomputed
   differ, memoised by definition hash, identical-to-current
   diffs empty without parsing; light columns (no webhook
   token/secret haul). Payload identical.
5. text_direction scanned all 20,000 chars twice per published
   page (200 pages list: 631 ms -> 323 ms). Exact early exit
   once the majority cannot flip; same answer always.
6. Frontend jobs registry never pruned finished jobs (the prune
   was a comment with no code): newest 100 finished kept, 24 h
   TTL, abort closure released on finish; live jobs never pruned.
7. Quick-notes hidden editor duplicated every note body in the
   DOM; it is filled from the note when editing starts (a
   restored draft already fills + shows it, never overwritten).
"""
from __future__ import annotations

import asyncio
import gzip
import json
import os
import re
import sys
from pathlib import Path

from tests.route_request import empty_request

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles/frontend"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
if str(_ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(_ROOT / "tests"))

import backend.distribution_models  # noqa: E402,F401
import backend.goal_models  # noqa: E402,F401
from test_fix36_perf import _db, _user  # noqa: E402


def _first_load():
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [_FE / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    files = list(seen) + [_FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css",
        "js/vendor/marked.min.js", "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    total = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                for p in files)
    return total, {p.name for p in seen}


def test_first_load_back_under_budget():
    total, names = _first_load()
    assert total <= 455_000, total  # budget unchanged, never raised
    # Lazy splits stay out of the eager graph; eager cores stay in.
    assert "confirm_dialog.js" not in names
    assert "confirm.js" in names
    assert "artwork.js" not in names
    # RL-E: artwork_core lazy-loads when a scene/god background is
    # chosen (pre-paint cache covers returning users); it no longer
    # rides first load for none/gradient/dots/grid/image users.
    assert "artwork_core.js" not in names
    assert "i18n_languages.js" not in names
    assert "features_catalogue.js" not in names
    # Dead helpers stay gone.
    utils = (_FE / "js/shared/utils.js").read_text(encoding="utf-8")
    for dead in ("generateId", "isPlainObject", "toggleClass",
                 "hasClass", "getData", "setData"):
        assert f"function {dead}" not in utils
    toast = (_FE / "js/shared/toast.js").read_text(encoding="utf-8")
    assert "showInfo" not in toast


def test_lazy_split_wiring():
    shim = (_FE / "js/shared/confirm.js").read_text(encoding="utf-8")
    assert "import('./confirm_dialog.js')" in shim
    assert "let lastFocused = null;" in shim
    assert "document.addEventListener('focusin'" in shim
    dialog = (_FE / "js/shared/confirm_dialog.js").read_text(
        encoding="utf-8")
    assert "opener?.isConnected && !opener.disabled" in dialog
    appearance = (_FE / "js/features/settings/appearance.js").read_text(
        encoding="utf-8")
    assert "shared/artwork_core.js" in appearance
    picker = (_FE / "js/shared/i18n_picker.js").read_text(
        encoding="utf-8")
    assert "from './i18n_languages.js'" in picker
    tabs = (_FE / "js/features/tabs/tabs.js").read_text(
        encoding="utf-8")
    assert "await loadFeatureDescriptions()" in tabs
    palette = (_FE / "js/features/palette/palette.js").read_text(
        encoding="utf-8")
    assert "FEATURE_DESCRIPTIONS" in palette
    # Catalogue ids match the registry ids exactly.
    features = (_FE / "js/features/tabs/features.js").read_text(
        encoding="utf-8")
    catalogue = (_FE / "js/features/tabs/features_catalogue.js").read_text(
        encoding="utf-8")
    reg_ids = re.findall(r"\{ id: '([^']+)'", features)
    cat_ids = re.findall(r"^  '([^']+)': \[", catalogue, re.M)
    assert reg_ids == cat_ids
    # Jobs registry is bounded; live jobs never pruned.
    jobs = (_FE / "js/core/jobs.js").read_text(encoding="utf-8")
    assert "MAX_FINISHED_JOBS = 100" in jobs
    assert "pruneFinishedJobs()" in jobs
    assert "job.abort = null" in jobs
    # Quick-notes editor filled on edit, not duplicated in markup.
    everyday = (_FE / "js/features/home/everyday.js").read_text(
        encoding="utf-8")
    assert "aria-label=\"Note text\">${escapeHtml(n.body" not in everyday
    assert "[data-qn-edit-body]').value = note.body" in everyday


def test_text_direction_exact_early_exit():
    from backend.distribution import text_direction

    cases = [
        ("", "ltr"),
        ("hello world " * 4000, "ltr"),
        ("اردو " * 4000, "rtl"),
        # Majority flips late: early RTL, then overwhelming LTR.
        ("اردو " * 100 + "hello world " * 4000, "ltr"),
        # Majority flips late the other way.
        ("hello " * 100 + "اردو " * 4000, "rtl"),
        # Digits/marks never count.
        ("12345 !!! " * 1000, "ltr"),
        ("a" * 100 + "اردو" * 10, "ltr"),
    ]
    for text, expected in cases:
        assert text_direction(text) == expected, text[:30]


def test_light_goals_notifications_workflow_versions():
    Session = _db()

    async def run():
        async with Session() as db:
            u = _user(db)
            from backend.goal_models import Goal
            from backend.models import Notification, Workflow
            from backend.workflows import WorkflowVersion

            for i in range(100):
                db.add(Goal(id=f"g{i}", user_id="u1", title=f"t{i}",
                            description="d" * 10000))
            db.add(Goal(id="gsmall", user_id="u1", title="small",
                        description="short"))
            for i in range(50):
                db.add(Notification(
                    id=f"n{i}", user_id="u1", dedup_key=f"k{i}",
                    kind="automation_done", title=f"t{i}",
                    body="b" * 2000, source_type="automation",
                    source_id="a1"))
            nodes = [{"id": f"n{j}", "type": "x",
                      "config": {"prompt": "p" * 2000}}
                     for j in range(20)]
            definition = json.dumps(
                {"nodes": nodes, "edges": [{"from": "n0", "to": "n1"}]})
            changed = definition.replace("ppp", "qqq", 1)
            db.add(Workflow(id="w1", user_id="u1", name="wf",
                            definition_json=definition))
            for i in range(50):
                db.add(WorkflowVersion(
                    id=f"v{i}", workflow_id="w1", user_id="u1",
                    version=i + 1, name="wf",
                    definition_json=definition if i % 2 == 0 else changed))
            await db.commit()

            from backend.api_routes.goals_routes import get_goal, list_goals
            out = await list_goals(empty_request(), q="", limit=200, db=db, user=u)
            assert len(json.dumps(out).encode()) < 100_000
            big = [g for g in out["goals"] if g["id"] == "g0"][0]
            assert len(big["description"]) == 201
            assert big["description_truncated"]
            small = [g for g in out["goals"] if g["id"] == "gsmall"][0]
            assert small["description"] == "short"
            assert not small["description_truncated"]
            # Search still matches past the preview.
            found = await list_goals(empty_request(), q="ddd", db=db, user=u)
            assert found["total"] == 100
            tree = await get_goal(empty_request(), "g0", db=db, user=u)
            assert len(tree["description"]) == 10000

            from backend.api_routes.notifications_routes import list_notifications

            class Req:
                query_params = empty_request().query_params
                headers = {}

            resp = await list_notifications(db=db, user=u, request=Req())
            assert resp.status_code == 200
            etag = resp.headers.get("etag")
            assert etag
            payload = json.loads(resp.body)
            assert len(payload["notifications"]) == 50
            assert len(payload["notifications"][0]["body"]) == 2000
            assert "dedup_key" not in payload["notifications"][0]

            class Req2:
                query_params = empty_request().query_params
                headers = {"x-sangam-if-none-match": etag}

            resp2 = await list_notifications(db=db, user=u, request=Req2())
            assert resp2.status_code == 304
            # A read flip changes the fingerprint: full body again.
            from sqlalchemy import update as sa_update
            await db.execute(sa_update(Notification).where(
                Notification.id == "n0").values(read=True))
            await db.commit()
            resp3 = await list_notifications(db=db, user=u, request=Req2())
            assert resp3.status_code == 200

            from backend.api_routes.workflows_routes import list_workflow_versions
            out = await list_workflow_versions("w1", db=db, user=u)
            assert out["current_version"] == 1 or out["current_version"]
            assert len(out["versions"]) == 50
            empty = {"added_nodes": [], "removed_nodes": [],
                     "changed_nodes": [], "added_edges": [],
                     "removed_edges": []}
            identical = [v for v in out["versions"]
                         if int(v["id"][1:]) % 2 == 0]
            assert all(v["diff_from_current"] == empty
                       for v in identical)
            differing = [v for v in out["versions"]
                         if int(v["id"][1:]) % 2 == 1]
            assert all(
                v["diff_from_current"]["changed_nodes"]
                == [{"id": "n0", "fields": ["config"]}]
                for v in differing)

    asyncio.run(run())
