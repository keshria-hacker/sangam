"""Phase 3 P3-44 — design-slop extensions + named review passes (#28 impeccable).

Covers: SLOP-06 radial/conic gradients (the linear case was already
covered; radial/conic had no test), SLOP-08 gradient text in JS,
SLOP-09 in the backend diagram renderer, the --report-unused-ignores
flag and the stale-waiver failure, the diagram density advisory
(+ the /diagrams/verify route field, which must not change `valid`),
and the three named review passes (harden / clarify / onboard) with
planted defects and clean inputs.

Non-vacuity: every rule/pass test asserts a planted violation fires
and the matching clean input stays silent — a checker that returned
nothing would fail the planted half, and one that flagged everything
would fail the clean half.
"""
from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

CHECKER = ROOT / "scripts/design-slop-check.py"
PASSES_SCRIPT = ROOT / "scripts/review_passes.py"


def _load_checker():
    spec = importlib.util.spec_from_file_location("design_slop_check", CHECKER)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["design_slop_check"] = mod  # dataclasses needs the module registered
    spec.loader.exec_module(mod)
    return mod


def _load_passes():
    spec = importlib.util.spec_from_file_location("review_passes", PASSES_SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["review_passes"] = mod
    spec.loader.exec_module(mod)
    return mod


CHECK = _load_checker()
PASSES = _load_passes()


def _css_findings(tmp_path, css):
    css_path = tmp_path / "style.css"
    css_path.write_text(css, encoding="utf-8")
    findings: list = []
    CHECK.check_css(css_path, findings)
    return [(f.rule, f.severity) for f in findings]


def _js_findings(tmp_path, js, name="x.js"):
    js_path = tmp_path / name
    js_path.write_text(js, encoding="utf-8")
    findings: list = []
    CHECK.check_js_file(js_path, findings)
    return [(f.rule, f.severity) for f in findings]


def _tree(tmp_path, css="", waivers=None):
    """Minimal repo tree for CHECK.run / main(): css + empty js dir +
    empty html + optional waivers file."""
    (tmp_path / "mainfiles/frontend/css").mkdir(parents=True, exist_ok=True)
    (tmp_path / "mainfiles/frontend/css/style.css").write_text(css, encoding="utf-8")
    # P51B87-C: surfaces.css is a required scanned sheet too; the
    # minimal tree must carry it (clean) or run() rightly errors
    # "unscannable target" before any waiver logic is exercised.
    (tmp_path / "mainfiles/frontend/css/surfaces.css").write_text(
        ".b{color:var(--text-primary);}\n", encoding="utf-8")
    (tmp_path / "mainfiles/frontend/js").mkdir(parents=True, exist_ok=True)
    (tmp_path / "mainfiles/frontend/index.html").write_text("<html></html>\n", encoding="utf-8")
    if waivers is not None:
        (tmp_path / "scripts").mkdir(parents=True, exist_ok=True)
        (tmp_path / "scripts/design-slop-waivers.json").write_text(
            json.dumps({"waivers": waivers}), encoding="utf-8")
    return tmp_path


def _nodes(n):
    return [{"id": f"n{i}", "x": (i % 5) * 120, "y": (i // 5) * 80,
             "w": 120, "h": 48, "label": f"Node {i}"} for i in range(n)]


# ---------------------------------------------------------------- SLOP-06

def test_slop06_flags_radial_purple_to_blue(tmp_path):
    flagged = _css_findings(
        tmp_path, ".x{background:radial-gradient(circle,#7c3aed,#2563eb);}\n")
    assert ("SLOP-06", "FAIL") in flagged


def test_slop06_flags_conic_purple_to_blue(tmp_path):
    flagged = _css_findings(
        tmp_path, ".x{background:conic-gradient(from 90deg,#a855f7,#3b82f6);}\n")
    assert ("SLOP-06", "FAIL") in flagged


def test_slop06_silent_on_single_hue_and_scrim(tmp_path):
    assert _css_findings(
        tmp_path, ".x{background:radial-gradient(circle,var(--accent),var(--accent-soft));}\n") == []
    assert _css_findings(
        tmp_path, ".x{background:linear-gradient(transparent,rgba(0,0,0,0.6));}\n") == []


def test_slop06_flags_radial_in_js(tmp_path):
    flagged = _js_findings(
        tmp_path, "el.style.background = 'radial-gradient(#7c3aed,#2563eb)';\n")
    assert ("SLOP-06", "FAIL") in flagged


# ---------------------------------------------------------------- SLOP-08/09

def test_slop08_flags_gradient_text_in_js(tmp_path):
    # JS sets gradient text via a style string carrying background-clip:text.
    flagged = _js_findings(
        tmp_path, "el.style.cssText = 'background:linear-gradient(red,blue);"
                  " background-clip:text;';\n")
    assert ("SLOP-08", "FAIL") in flagged


def test_slop08_silent_without_clip_text(tmp_path):
    assert _js_findings(tmp_path, "el.style.color = 'var(--accent)';\n") == []


def test_slop09_flags_gradient_in_backend_diagrams(tmp_path):
    orig = CHECK.DIAGRAM_FILES
    try:
        diag = tmp_path / "diagrams.py"
        diag.write_text("SVG = 'linear-gradient(90deg,#7c3aed,#2563eb)'\n", encoding="utf-8")
        findings: list = []
        CHECK.DIAGRAM_FILES = (diag,)
        CHECK.check_diagram_style(tmp_path, findings)
        assert any(f.rule == "SLOP-09" for f in findings)
        clean = tmp_path / "clean.py"
        clean.write_text("SVG = '<svg><rect fill=\"none\" /></svg>'\n", encoding="utf-8")
        findings = []
        CHECK.DIAGRAM_FILES = (clean,)
        CHECK.check_diagram_style(tmp_path, findings)
        assert findings == []
    finally:
        CHECK.DIAGRAM_FILES = orig


# ------------------------------------------------------- --report-unused-ignores

def test_report_unused_ignores_lists_planted_unused_waiver(tmp_path):
    _tree(tmp_path, ".a{color:#fff;}\n", waivers=[{
        "rule": "SLOP-03", "file": "style.css",
        "match": "border-radius:12345px", "reason": "matches nothing"}])
    proc = subprocess.run(
        [sys.executable, str(CHECKER), "--root", str(tmp_path),
         "--report-unused-ignores"],
        capture_output=True, text=True, timeout=60, check=False)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "border-radius:12345px" in proc.stdout + proc.stderr


def test_report_unused_ignores_json_on_clean_tree(tmp_path):
    _tree(tmp_path, ".a{color:var(--text-primary);}\n", waivers=[])
    proc = subprocess.run(
        [sys.executable, str(CHECKER), "--root", str(tmp_path),
         "--report-unused-ignores", "--json"],
        capture_output=True, text=True, timeout=60, check=False)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert json.loads(proc.stdout)["unused_waivers"] == []


def test_report_unused_ignores_clean_on_real_tree():
    proc = subprocess.run(
        [sys.executable, str(CHECKER), "--report-unused-ignores"],
        cwd=ROOT, capture_output=True, text=True, timeout=120, check=False)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "0 unused ignores" in proc.stdout


def test_stale_waiver_fails_default_run(tmp_path):
    _tree(tmp_path, ".a{color:var(--text-primary);}\n", waivers=[{
        "rule": "SLOP-03", "file": "style.css",
        "match": "border-radius:12345px", "reason": "matches nothing"}])
    fails, warns, stale, error = CHECK.run(tmp_path)
    assert error is None
    assert len(stale) == 1
    assert CHECK.main(["--root", str(tmp_path)]) == 1


def test_used_waiver_is_not_stale(tmp_path):
    # A waiver whose match hits a real finding is used, not stale.
    _tree(tmp_path, ".a{border-radius:12345px;}\n", waivers=[{
        "rule": "SLOP-03", "file": "style.css",
        "match": "border-radius:12345px", "reason": "planted, matches"}])
    fails, warns, stale, error = CHECK.run(tmp_path)
    assert error is None
    assert stale == []
    assert fails == []


def test_missing_surfaces_sheet_is_unscannable(tmp_path):
    # The fixture fix above must not weaken the checker: a tree
    # missing the required surfaces.css still errors, never passes
    # by silently scanning only style.css.
    _tree(tmp_path, ".a{color:var(--text-primary);}\n", waivers=[])
    (tmp_path / "mainfiles/frontend/css/surfaces.css").unlink()
    fails, warns, stale, error = CHECK.run(tmp_path)
    assert error is not None and "surfaces.css" in error
    assert fails == [] and stale == []


# ------------------------------------------------------------- diagram density

def test_diagram_density_silent_at_nine_nodes():
    from backend.diagram_ir import DENSITY_TARGET_NODES, diagram_density
    assert DENSITY_TARGET_NODES == 9
    assert diagram_density(_nodes(9)) is None
    assert diagram_density([]) is None


def test_diagram_density_advises_above_nine_nodes():
    from backend.diagram_ir import diagram_density
    adv = diagram_density(_nodes(10))
    assert adv is not None
    assert adv["code"] == "density"
    assert adv["count"] == 10 and adv["target"] == 9
    assert "Split" in adv["supportedFixes"]


def test_diagram_density_does_not_change_verify_layout_validity():
    from backend.diagram_ir import verify_layout
    # 12 clean nodes: no findings (still valid) even though density advises.
    assert verify_layout(_nodes(12)) == []


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from backend.ratelimit_redis import reset_rate_limit_store_for_testing
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/t.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    reset_engine_for_testing()
    reset_rate_limit_store_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client):
    creds = {"username": "p344_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


@pytest.fixture
def client(tmp_path, monkeypatch):
    return _api_client(tmp_path, monkeypatch)


def test_diagrams_verify_reports_density_without_changing_valid(client):
    h = _auth(client)
    r = client.post("/api/diagrams/verify", json={"nodes": _nodes(12)},
                    headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["valid"] is True
    assert body["findings"] == []
    assert body["density"] is not None
    assert body["density"]["count"] == 12
    r = client.post("/api/diagrams/verify", json={"nodes": _nodes(9)},
                    headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["density"] is None
    assert r.json()["valid"] is True


# ---------------------------------------------------------------- review passes

def _clean_snapshot(**over):
    snap = {"surface": "test", "theme": "dark", "width": 1280, "empty": False,
            "console_errors": [], "overflow": [], "clipped": [],
            "long_tokens": [],
            "text": "Library\nYour saved templates live here.",
            "controls": [{"tag": "button", "name": "New template",
                          "disabled": False, "title": "", "describedby": False}],
            "headings": [{"level": 1, "text": "Library"}],
            "empty_text": "", "empty_actions": []}
    snap.update(over)
    return snap


def test_harden_finds_console_error_overflow_and_long_token():
    snap = _clean_snapshot(
        console_errors=["TypeError: undefined is not a function"],
        overflow=[{"el": "DIV.banner", "detail": "sticks out at 390px"}],
        long_tokens=[{"el": "P", "token": "x" * 52, "length": 52}])
    codes = [f["code"] for f in PASSES.check_harden(snap)]
    assert codes == ["console-error", "overflow", "long-token"]
    assert PASSES.check_harden(_clean_snapshot()) == []


def test_harden_finds_clipped_text():
    snap = _clean_snapshot(
        clipped=[{"el": "SPAN.label",
                  "detail": "scrollWidth 120 > clientWidth 80"}])
    assert [f["code"] for f in PASSES.check_harden(snap)] == ["text-clipped"]


def test_clarify_finds_placeholder_copy_and_unnamed_control():
    snap = _clean_snapshot(
        text="Welcome lorem ipsum dolor sit amet. Coming soon!",
        controls=[{"tag": "button", "name": "", "disabled": False,
                   "title": "", "describedby": False}],
        headings=[{"level": 2, "text": ""}])
    codes = [f["code"] for f in PASSES.check_clarify(snap)]
    assert "placeholder-copy" in codes
    assert "unnamed-control" in codes
    assert "empty-heading" in codes
    assert PASSES.check_clarify(_clean_snapshot()) == []


def test_clarify_todo_only_fires_in_caps():
    # A "To-do" feature label is fine; a bare TODO in copy is a defect.
    assert PASSES.check_clarify(_clean_snapshot(
        text="Your To-do list is empty.")) == []
    assert any(f["code"] == "placeholder-copy" for f in PASSES.check_clarify(
        _clean_snapshot(text="TODO: write this copy later")))


def test_onboard_skips_non_empty_surfaces():
    assert PASSES.check_onboard(_clean_snapshot()) == []


def test_onboard_finds_missing_explanation_action_and_dead_control():
    snap = _clean_snapshot(
        empty=True, empty_text="",
        empty_actions=[{"name": "Create", "disabled": True,
                        "title": "", "describedby": False}],
        empty_state_actions=[{"name": "Create", "disabled": True,
                              "title": "", "describedby": False}])
    codes = [f["code"] for f in PASSES.check_onboard(snap)]
    assert "no-empty-explanation" in codes
    assert "no-primary-action" in codes
    assert "dead-control" in codes


def test_onboard_dead_control_is_scoped_to_the_empty_state():
    # A disabled working control elsewhere on the surface (gated on
    # picking a source file, explained by the surface's visible hint)
    # is not a dead control in the empty state.
    snap = _clean_snapshot(
        empty=True,
        empty_text="No images yet — generate one above.",
        empty_actions=[
            {"name": "Generate", "disabled": False,
             "title": "", "describedby": False},
            {"name": "Vary", "disabled": True,
             "title": "", "describedby": False}],
        empty_state_actions=[])
    assert PASSES.check_onboard(snap) == []


def test_onboard_passes_a_designed_empty_state():
    snap = _clean_snapshot(
        empty=True,
        empty_text="No templates yet. Create one to get started.",
        empty_actions=[
            {"name": "Create template", "disabled": False,
             "title": "", "describedby": False},
            {"name": "Import", "disabled": True, "title": "Import needs a file",
             "describedby": False}])
    assert PASSES.check_onboard(snap) == []


def test_review_passes_cli_exit_codes(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(_clean_snapshot(
        console_errors=["boom"], text="lorem ipsum")), encoding="utf-8")
    assert PASSES.main(["--pass", "harden", str(bad)]) == 2
    assert PASSES.main(["--pass", "clarify", str(bad)]) == 2
    good = tmp_path / "good.json"
    good.write_text(json.dumps(_clean_snapshot()), encoding="utf-8")
    assert PASSES.main([str(good)]) == 0
    assert PASSES.main(["--pass", "onboard", str(good)]) == 0


def test_review_passes_run_all_three_keys():
    results = PASSES.run_passes(_clean_snapshot())
    assert set(results) == {"harden", "clarify", "onboard"}
    assert all(v == [] for v in results.values())


def test_tinted_pass_exists_in_verify_responsive():
    text = (ROOT / "tests/e2e/verify_responsive.py").read_text(encoding="utf-8")
    assert "TINTED-CONTRAST" in text
    assert "tinted" in text
    assert "D-P344-2" in text


def test_gate_doc_names_the_three_passes():
    text = (ROOT / "docs/planning/UI_FINISH_GATE.md").read_text(encoding="utf-8")
    for phrase in ("Named pass `harden`", "Named pass `clarify`",
                   "Named pass `onboard`", "thirteen items",
                   "TINTED-CONTRAST"):
        assert phrase in text, f"gate doc is missing: {phrase}"
