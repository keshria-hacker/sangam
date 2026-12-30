"""Round AM judge — fresh variants against merged D/E/F.

Breaks reproduced before fixing:
- D: design Download started first, then a generate/refine run
  started while it fetched — RAM-D only refused the reverse
  order, so the file could be half-written/earlier yet said
  "HTML downloaded." Research double-check finishing (or
  re-running) while a Word/PDF export fetched left the file
  holding the earlier/no verdicts with no word said. Email
  draft save silently dropped a file picked while saving and
  reverted an attachment removed while saving. Poster download
  size changed while rendering was not named (title/design
  were). Diagram brand pick changed while applying was not
  named.
- E: calendar search + empty start/end refused as if dates
  were sent; a negative page blamed the 1-50 limit; window
  paging ties (same start + title) had no id tie-break.
  Habits ``?today=`` silently used the UTC day (wrong IST day
  after midnight); the habits screen hid the >100 cut the API
  now states. Goals/tasks ``parent_id: ""`` (no parent, as
  email account "" already reads) died on a misleading 404,
  spaces-only likewise; empty task-list filters silently
  emptied the list.
- F: settings plain words beside RAM-F controls dead-ended
  ("newline", "line break", "press enter", "return key",
  "zoom out", "notification/alert tone"). The enabled chat
  toolbar buttons sat at 3.66:1 in light (tertiary text at
  .75 opacity). Colour-vision status colours never reached a
  flipped code block (dark app + light code, or light app +
  dark code): its own --success/--danger redefinitions beat
  the inherited palette, so Copied/Failed stayed red/green.

Rejected after probing: studio ranges already re-floored in
surfaces.css; calendar weekdays / email snippet / link-host
dimming is primary/accent-text and keeps AA; "calculator"
class words are not settings.
"""
from __future__ import annotations

import asyncio
import gzip
import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


def _client(tmp_path, monkeypatch, name="ramj.db"):
    import backend.calendar_events  # noqa: F401
    import backend.models  # noqa: F401
    import backend.rag as rag_mod
    from backend import memory as memory_mod
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{name}")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setenv("CHROMA_DB_PATH", str(tmp_path / "chroma"))
    rag_mod._client = None
    rag_mod._collection = None
    memory_mod.reset_memory_for_testing()
    reset_engine_for_testing()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    return TestClient(create_app(), raise_server_exceptions=False)


def _auth(client, username="ramj_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


# ---------------------------------------------------------------- D

def test_design_run_starting_mid_download_refuses_the_file():
    design = _read("js/features/design/design-studio.js")
    download = design.split("downloadBtn.addEventListener('click'")[1]
    # The run count at press time is captured before the fetch
    # and compared after it: a run starting meanwhile (the
    # reverse of RAM-D's order) must not land as a finished
    # download.
    assert "designRunSeq" in download.split("apiFetch")[0]
    assert "designRunSeq" in download.split("apiFetch")[1]
    assert "started changing" in download
    assert "Nothing was downloaded" in download
    # Starting a run is what moves the count.
    run = design.split("async function runAgent")[1].split(
        "genBtn.addEventListener")[0]
    assert "designRunSeq += 1" in run or "designRunSeq++" in run


def test_research_export_names_double_check_that_changed():
    research = _read("js/features/knowledge/research.js")
    row = research.split("const row = document.createElement('div');")[1]
    # The verdicts the file holds are captured at press time and
    # compared when the export lands.
    assert "exportedCheck" in row.split("format === 'md'")[0]
    assert "doubleCheckLines !== exportedCheck" in row
    assert "double-check" in row
    assert "checkNote" in row.split("Downloaded ${name}")[1][:600]


def test_email_draft_save_keeps_mid_save_file_and_removal():
    email = _read("js/features/email/email.js")
    submit = email.split(
        "editor.querySelector('[data-email-draft-form]')")[1].split(
        "editor.scrollIntoView")[0]
    # Removals made while saving are remembered against the
    # submitted set, not cleared with it.
    assert "submittedRemoved" in submit
    assert "editorRemovedAttachments = new Set(mapped" in submit \
        or "new Set(extraRemoved" in submit
    # The picker is cleared only when it still holds the files
    # that were just stored; a file picked meanwhile stays.
    assert "submittedFileSig" in submit
    picker = submit.split("const picker")[1][:500]
    assert "submittedFileSig" in picker
    assert "still here, unsaved" in submit


def test_poster_download_names_size_changed_while_rendering():
    poster = _read("js/features/design/poster-canvas.js")
    download = poster.split("async function download(kind)")[1].split(
        "$('[data-poster-png]')")[0]
    assert "requestedScale" in download.split("apiPost")[0]
    assert "requestedScale" in download.split("downloadBlob")[1]
    assert "earlier size" in download


def test_diagram_apply_brand_names_pick_changed_meanwhile():
    diag = _read("js/features/create/diagrams.js")
    apply_brand = diag.split(
        "querySelector('[data-diag-apply-brand]')")[1].split(
        "[data-diag-lint]")[0]
    assert "pickedBrand" in apply_brand.split("post('/diagrams")[0]
    assert "pickedBrand" in apply_brand.split("Brand applied")[0] \
        .split("post('/diagrams")[1]
    assert "picked first" in apply_brand


# ---------------------------------------------------------------- E

def test_calendar_empty_dates_search_and_paging_ties(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    made = client.post("/api/calendar/events", headers=h, json={
        "title": "Dentist", "starts_at": "2027-01-01T09:00:00",
        "ends_at": "2027-01-01T10:00:00",
        "timezone": "Asia/Kolkata"})
    assert made.status_code == 201, made.text
    assert made.json()["starts_at"] == "2027-01-01T03:30:00Z"
    # Empty start/end is no date, not a date to refuse search
    # over; a real unreadable date still refuses (RAM-E).
    found = client.get("/api/calendar/events?q=Dentist&start=&end=",
                       headers=h)
    assert found.status_code == 200, found.text
    assert found.json()["total"] == 1
    both = client.get("/api/calendar/events?q=Dentist&start=garbage",
                      headers=h)
    assert both.status_code == 422, both.text
    # A negative page names the page, not the 1-50 limit.
    page = client.get("/api/calendar/events?limit=50&offset=-1",
                      headers=h)
    assert page.status_code == 422, page.text
    assert "page" in page.json()["detail"].lower()
    assert "between 1 and 50" not in page.json()["detail"]
    zero = client.get("/api/calendar/events?limit=0", headers=h)
    assert zero.status_code == 422, zero.text
    assert "between 1 and 50" in zero.json()["detail"]
    # Same start + same title: paging order is deterministic
    # (id tie-break, like search), no repeats or skips.
    ids = []
    for i in range(8):
        made = client.post("/api/calendar/events", headers=h, json={
            "title": "Standup", "location": f"Room {i}",
            "starts_at": "2027-02-01T09:00:00",
            "ends_at": "2027-02-01T09:30:00",
            "timezone": "Asia/Kolkata"})
        assert made.status_code == 201, made.text
        ids.append(made.json()["id"])
    window = ("start=2027-02-01T00:00:00Z"
              "&end=2027-02-02T00:00:00Z")
    seen = []
    for offset in (0, 3, 6):
        chunk = client.get(
            f"/api/calendar/events?{window}&limit=3&offset={offset}",
            headers=h)
        assert chunk.status_code == 200, chunk.text
        assert chunk.json()["total"] == 8
        seen += [e["event_id"] for e in chunk.json()["events"]]
    assert seen == sorted(ids), seen
    # Ordinary window read still works, IST time intact.
    whole = client.get(f"/api/calendar/events?{window}", headers=h)
    assert whole.json()["events"][0]["occurrence_start"] == \
        "2027-02-01T03:30:00Z"


def test_habits_empty_today_refuses_and_screen_names_cut(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    made = client.post("/api/everyday/habits", headers=h,
                       json={"title": "Walk"})
    assert made.status_code == 201, made.text
    # ?today= is a sent detail, not "use UTC": after IST
    # midnight the UTC day is yesterday, so streaks lied.
    empty = client.get("/api/everyday/habits?today=", headers=h)
    assert empty.status_code == 422, empty.text
    assert "date" in empty.text.lower()
    today = datetime.now(UTC).date().isoformat()
    ok = client.get(f"/api/everyday/habits?today={today}", headers=h)
    assert ok.status_code == 200, ok.text
    assert ok.json()["total"] == 1
    # The screen names the 100-row cut the API states.
    life = _read("js/features/calendar/life.js")
    habits = life.split("async function loadHabits")[1].split(
        "wireFormDraft")[0]
    assert "has_more" in habits
    assert "of ${data.total} habits" in habits


def test_goals_tasks_empty_parent_and_empty_filters(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    # "" means no larger goal (the email account "" reading),
    # not a deleted goal; spaces-only refuses plainly.
    made = client.post("/api/goals", headers=h, json={
        "title": "Learn piano", "parent_id": ""})
    assert made.status_code == 201, made.text
    assert made.json()["parent_id"] is None
    goal_id = made.json()["id"]
    spaces = client.post("/api/goals", headers=h, json={
        "title": "Other", "parent_id": "   "})
    assert spaces.status_code == 422, spaces.text
    assert "larger goal" in spaces.text
    assert client.get("/api/goals", headers=h).json()["total"] == 1
    task = client.post(f"/api/goals/{goal_id}/tasks", headers=h,
                       json={"title": "Scales", "parent_id": ""})
    assert task.status_code == 201, task.text
    assert task.json()["parent_id"] is None
    task_spaces = client.post(
        f"/api/goals/{goal_id}/tasks", headers=h,
        json={"title": "More", "parent_id": "  "})
    assert task_spaces.status_code == 422, task_spaces.text
    assert "larger task" in task_spaces.text
    # Empty list filters are "all", not a silently empty list.
    listed = client.get(
        "/api/tasks?goal_id=&project_id=&status=&open_only=false",
        headers=h)
    assert listed.status_code == 200, listed.text
    assert listed.json()["total"] == 1
    # Ordinary scoped read still works.
    scoped = client.get(f"/api/tasks?goal_id={goal_id}", headers=h)
    assert scoped.json()["total"] == 1


# ---------------------------------------------------------------- F

def test_settings_search_fresh_plain_words_beside_ram_f():
    queries = {
        "newline": "Send message with",
        "line break": "Send message with",
        "press enter": "Send message with",
        "return key": "Send message with",
        "enter key": "Send message with",
        "zoom out": "Font size",
        "notification tone": "Notification sound",
        "alert tone": "Notification sound",
    }
    script = (
        "import {searchSettings} from "
        "'./mainfiles/frontend/js/shared/settings_schema.js';"
        f"const qs={json.dumps(list(queries))};"
        "for(const q of qs) console.log(JSON.stringify("
        "[q,searchSettings(q).slice(0,3).map(s=>s.label)]));")
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=60, check=False)
    assert proc.returncode == 0, proc.stderr
    for line in proc.stdout.splitlines():
        query, labels = json.loads(line)
        assert queries[query] in labels, (query, labels)
    # "out" as filler must not strand sign-out/log-out: the
    # profile section terms still name them via sign/login.
    page = _read("js/features/settings/settings_page.js")
    profile = page.split("id: 'profile'")[1][:500]
    assert "sign out" in profile and "login" in profile


def _lum(rgb):
    c = [x / 255 for x in rgb]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4
         for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def _ratio(fg, bg):
    x, y = _lum(fg), _lum(bg)
    return (max(x, y) + 0.05) / (min(x, y) + 0.05)


def _hex(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def test_chat_toolbar_enabled_text_keeps_aa():
    style = _read("css/style.css")
    match = re.search(r"\.chat-tool-btn\{[^}]*opacity:([0-9.]+)",
                      style)
    assert match
    opacity = float(match.group(1))
    # Tertiary text on the page ground, light and dark.
    for text, ground in (("#5C5344", "#F3EDE0"),
                         ("#B0A58F", "#1C1A17")):
        blend = tuple(opacity * a + (1 - opacity) * b
                      for a, b in zip(_hex(text), _hex(ground), strict=True))
        assert _ratio(blend, _hex(ground)) >= 4.5, \
            (text, ground, opacity)


_PALETTES = {
    "deuteranopia": {
        "light": ["#0B3D91", "#5C6200", "#A43450", "#7B2D8B",
                  "#00695F"],
        "dark": ["#4DA3FF", "#FFD166", "#FF8A5C", "#C9A8E0",
                 "#5FD4C4"],
    },
    "protanopia": {
        "light": ["#004D5E", "#5C6200", "#A43450", "#6A3FA0",
                  "#0B3D91"],
        "dark": ["#5FD4C4", "#FFE066", "#FF8A5C", "#D0A2F7",
                 "#4DA3FF"],
    },
    "tritanopia": {
        "light": ["#176324", "#78563C", "#7F1D1D", "#923A90",
                  "#5B3A8E"],
        "dark": ["#35BE5C", "#FFB26B", "#FF7D5A", "#E879C6",
                 "#C9A8E0"],
    },
}


def test_colour_vision_reaches_flipped_code_block():
    style = _read("css/style.css")
    names = ["success", "warning", "danger", "info", "reasoning"]
    for mode, grounds in _PALETTES.items():
        # Light code ground takes the light palette, dark code
        # ground the dark palette, whichever app theme flipped
        # it there — the block's own status redefinitions must
        # not keep red/green under a colour-vision mode.
        for code_theme, ground in (("github", "light"),
                                   ("github-dark", "dark")):
            match = re.search(
                r':root\[data-colour-vision="' + mode + r'"\]'
                r' body\[data-code-theme="' + code_theme + r'"\]'
                r' \.code-block\{([^}]*)\}', style)
            assert match, (mode, code_theme)
            for name, colour in zip(names, grounds[ground], strict=True):
                assert f"--{name}:{colour}!important" \
                    in match.group(1), (mode, code_theme, name)


def _first_load_gz() -> int:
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
    return sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
               for p in files)


def test_first_load_pins_truthful():
    total = _first_load_gz()
    assert total <= 455_000, total  # budget unchanged
    headroom = 455_000 - total
    agents = (_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert f"{total:,} B gz" in agents, total
    assert f"{headroom:,} B headroom" in agents, headroom
    stale = []
    for path in sorted((_ROOT / "tests").glob("test_*.py")):
        if path.name == Path(__file__).name:
            continue
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(r"== (42\d_\d+)", text):
            if int(match.group(1).replace("_", "")) != total:
                stale.append((path.name, match.group(1)))
    assert stale == [], stale
