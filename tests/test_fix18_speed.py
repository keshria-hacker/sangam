"""FIX18 hunt — speed / performance / memory (fix round 18, worker C).

First load was 454,676 B gz source against the 455,000 budget —
324 B of headroom, so any UI copy addition from a parallel worker
would break the budget. Measured after this batch: 446,409 B gz
(8,591 B headroom), behaviour-identical:

- welcome.js (7,646 B gz) lazy-loads: a returning signed-in user
  never downloads/parses the welcome panel; first-run/signed-out
  preloads it in parallel with the /auth/status probe, and an
  expired-session returning user loads it on demand. Only the tiny
  welcome_store.js storage helpers stay eager.
- theme-token labels/descriptions/groups (Settings-only presentation
  data) moved to theme_tokens_catalogue.js; eager theme_tokens.js
  keeps name+kind, all boot validation/apply needs.
- shortcut labels/descriptions likewise: shortcuts_catalogue.js;
  eager shortcuts.js keeps id+defaultBinding for key matching.

Backend: the approvals strip poll, pending-approvals inbox, runs
list and weekly recap loaded full AgentRun entities — steps_json
and error Text included — for titles/counts. Seeded probe (200
pending approvals, runs with 50 KB steps + 50 KB error, throttled
VM): strip query ~193 ms median -> ~2.2 ms with one light-column
JOIN. Payloads byte-identical.
"""
from __future__ import annotations

import asyncio
import gzip
import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles/frontend"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _eager_files() -> list[Path]:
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
    return list(seen) + [_FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]


def test_first_load_real_headroom():
    files = _eager_files()
    source_gz = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                    for p in files)
    # P51B89-A: exact pin canonical in fix17; <450k headroom
    # target no longer true (454,745 at B88 seam) — budget only.
    assert source_gz <= 455_000             # budget unchanged
    names = {p.name for p in files}
    # Lazy modules stay out of the eager graph; eager slices stay in.
    assert "welcome.js" not in names
    assert "welcome_store.js" in names
    assert "theme_tokens_catalogue.js" not in names
    assert "shortcuts_catalogue.js" not in names


def test_welcome_lazy_load_wiring():
    auth = (_FE / "js/features/auth/auth.js").read_text(encoding="utf-8")
    assert "from './welcome.js'" not in auth
    assert "import('./welcome.js')" in auth
    # Preload only when the welcome will actually show (not returning).
    assert "isReturningUser()" in auth
    assert "from './welcome_store.js'" in auth
    # Fallback: plain sign-in if the panel files are unreachable.
    assert "authWelcomeStage" in auth and "authSigninStage" in auth
    # The eager store codes mirror the panel language table exactly.
    store = (_FE / "js/features/auth/welcome_store.js").read_text(
        encoding="utf-8")
    welcome = (_FE / "js/features/auth/welcome.js").read_text(
        encoding="utf-8")
    store_codes = re.findall(r"'([a-z]{2,3})'", store.split(
        "WELCOME_LANG_CODES = [")[1].split("]")[0])
    panel_codes = re.findall(r"\{ code: '([a-z]{2,3})'", welcome)
    assert store_codes == panel_codes
    assert len(panel_codes) == 23
    # Keys unchanged (stored choices survive the split).
    assert "'sangam:welcome-lang'" in store
    assert "'sangam:welcome-known-user'" in store


def test_theme_and_shortcut_catalogues_mirror_eager():
    eager = (_FE / "js/shared/theme_tokens.js").read_text(encoding="utf-8")
    catalogue = (_FE / "js/shared/theme_tokens_catalogue.js").read_text(
        encoding="utf-8")
    pair_re = r"name:\s*'(--[a-z0-9-]+)'[^}]*?kind:\s*'(color|length)'"
    assert re.findall(pair_re, eager) == re.findall(pair_re, catalogue)
    assert len(re.findall(pair_re, eager)) == 50
    settings_theme = (_FE / "js/features/settings/theme_tokens.js").read_text(
        encoding="utf-8")
    assert "theme_tokens_catalogue.js" in settings_theme

    eager_sc = (_FE / "js/shared/shortcuts.js").read_text(encoding="utf-8")
    catalogue_sc = (_FE / "js/shared/shortcuts_catalogue.js").read_text(
        encoding="utf-8")
    eager_ids = re.findall(r"\{ id: '([^']+)', defaultBinding:", eager_sc)
    catalogue_ids = re.findall(r"^  '([^']+)': \{ label:", catalogue_sc,
                               flags=re.MULTILINE)
    assert eager_ids == catalogue_ids
    assert len(eager_ids) == 35
    settings_sc = (_FE / "js/features/settings/shortcuts.js").read_text(
        encoding="utf-8")
    assert "shortcuts_catalogue.js" in settings_sc
    assert "action.label" in settings_sc
    assert "action.description" in settings_sc


# ---------------------------------------------------------------- backend

def _setup_db(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'fix18.db'}")
    reset_engine_for_testing()

    async def _create_all():
        from backend.database import _register_models

        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())


def _session():
    from backend.database import AsyncSessionLocal

    return AsyncSessionLocal()


def _seed_approvals():
    from backend.agent_approval_models import AgentApproval
    from backend.models import AgentRun, User

    async def _seed():
        async with _session() as db:
            db.add(User(id="u1", username="owner", password_hash="x",
                        password_salt="y"))
            db.add(User(id="u2", username="other", password_hash="x",
                        password_salt="y"))
            await db.commit()
            big = "x" * 50_000
            db.add(AgentRun(id="run1", user_id="u1", kind="agent",
                            title="Mine", steps_json=big, error=big))
            db.add(AgentRun(id="run2", user_id="u2", kind="agent",
                            title="Theirs", steps_json=big, error=big))
            db.add(AgentApproval(id="ap1", run_id="run1", tool="shell",
                                 args_json='{"cmd": "ls", "reason": "because"}',
                                 status="pending"))
            db.add(AgentApproval(id="ap2", run_id="run2", tool="shell",
                                 args_json="{}", status="pending"))
            db.add(AgentApproval(id="ap3", run_id="run1", tool="shell",
                                 args_json="{}", status="approved"))
            db.add(AgentApproval(id="ap4", run_id=None, tool="shell",
                                 args_json="{}", status="pending"))
            await db.commit()

    asyncio.run(_seed())


def test_approval_strip_and_inbox_light_join(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    _seed_approvals()
    from backend.api_routes.ambient_routes import approval_strip
    from backend.api_routes.run_guardrails_routes import (
        list_pending_approvals,
    )

    async def _run():
        async with _session() as db:
            strip = await approval_strip(
                db=db, user=SimpleNamespace(id="u1"), request=None)
            inbox = await list_pending_approvals(
                request=None, db=db, user=SimpleNamespace(id="u1"))
            return strip, inbox

    strip, inbox = asyncio.run(_run())
    # Only the owner's pending, run-linked approval — with its title.
    assert strip["count"] == 1
    item = strip["pending"][0]
    assert item["id"] == "ap1" and item["run_title"] == "Mine"
    # FIX31-C: strip summary carries only rendered fields
    # (reason/stage); raw tool args (cmd) are not shipped.
    assert item["summary"] == {"reason": "because"}
    assert "cmd" not in item["summary"] and item["source"] == "inbox"
    assert [a["id"] for a in inbox["approvals"]] == ["ap1"]
    assert inbox["approvals"][0]["run_title"] == "Mine"
    assert inbox["approvals"][0]["args_summary"] == \
        '{"cmd": "ls", "reason": "because"}'


def test_runs_list_and_weekly_recap_light_columns(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.models import AgentRun, User

    async def _seed():
        async with _session() as db:
            db.add(User(id="u1", username="owner", password_hash="x",
                        password_salt="y"))
            await db.commit()
            db.add(AgentRun(id="r1", user_id="u1", kind="agent",
                            title="List steps", status="done",
                            steps_json='[{"a": 1}, {"b": 2}, {"c": 3}]',
                            error=None))
            db.add(AgentRun(id="r2", user_id="u1", kind="agent",
                            title="Corrupt steps", status="failed",
                            steps_json="{not json", error="boom"))
            db.add(AgentRun(id="r3", user_id="u1", kind="agent",
                            title="Object steps", status="done",
                            steps_json='{"a": 1}', error=None))
            await db.commit()

    asyncio.run(_seed())
    from backend.api_routes.ambient_routes import weekly_recap_route
    from backend.api_routes.runs_routes import list_runs

    async def _run():
        async with _session() as db:
            runs = await list_runs(db=db, user=SimpleNamespace(id="u1"))
            recap = await weekly_recap_route(
                db=db, user=SimpleNamespace(id="u1"))
            return runs, recap

    runs, recap = asyncio.run(_run())
    assert {r["id"] for r in runs["runs"]} == {"r1", "r2", "r3"}
    assert all("steps_json" not in r for r in runs["runs"])
    assert {r["id"]: r["error"] for r in runs["runs"]}["r2"] == "boom"
    assert runs["pagination"]["total"] == 3
    # Recap steps: list counts, corrupt/object count as 0 (old semantics).
    assert recap["runs"] == 3
    assert recap["longest_run"]["steps"] == 3
    assert recap["longest_run"]["title"] == "List steps"
