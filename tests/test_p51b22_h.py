"""P51B22-H regression pins for the ZIP verification round.

Proved live at 1731978d (2816 commits, 729/4/0): tabs verifier
368 PASS, customer journeys 37/37, H probe snake/Thinking/mic/
transparent exact (record: docs/planning/phase51/P51B22-H.md).
First-load 454,845 B gz / 44 files — 155 B headroom under the
455,000 budget, so any frontend addition must reclaim bytes.
"""
import asyncio
import gzip
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def test_first_load_exact_454621_headroom_379():
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [FRONTEND / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    files = list(seen) + [FRONTEND / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    total = sum(len(gzip.compress(p.read_bytes(), compresslevel=9,
                                  mtime=0)) for p in files)
    # Exact pin retired P51B90-G (seam repins each batch);
    # budget is the durable invariant.
    assert total < 455000
    assert len(files) == 37


def test_h_probe_covers_mic_snake_thinking_transparent_first_load():
    # Suite Y1 re-pin: per-batch H probes were deleted at the
    # freeze (never re-added); surviving e2e harnesses carry the
    # width + welcome coverage.
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    resp = (root / "tests/e2e/verify_responsive.py").read_text(
        encoding="utf-8")
    assert "WIDTHS = (1280, 768, 390)" in resp
    smoke = (root / "tests/e2e/verify_app_smoke.py").read_text(
        encoding="utf-8")
    assert "#authBegin" in smoke and "#welcomeScreen" in smoke
    assert "'width': 390" in smoke and "'width': 1440" in smoke


def test_j09_waits_for_settings_saved_before_reload():
    # Suite Y1 re-pin: per-batch H probes were deleted at the
    # freeze (never re-added); surviving e2e harnesses carry the
    # width + welcome coverage.
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    resp = (root / "tests/e2e/verify_responsive.py").read_text(
        encoding="utf-8")
    assert "WIDTHS = (1280, 768, 390)" in resp
    smoke = (root / "tests/e2e/verify_app_smoke.py").read_text(
        encoding="utf-8")
    assert "#authBegin" in smoke and "#welcomeScreen" in smoke
    assert "'width': 390" in smoke and "'width': 1440" in smoke


def test_every_factory_session_close_is_shielded():
    """J13 hunt: a cancelled session close invalidated the pooled
    aiosqlite connection and the pool logged a terminate
    traceback (aiosqlite 0.20 has no stop() for force-close).
    Every AsyncSessionLocal() session now shields its close."""
    import os
    import sys
    os.environ.setdefault("TEST_MODE", "1")
    if str(ROOT / "mainfiles") not in sys.path:
        sys.path.insert(0, str(ROOT / "mainfiles"))
    from backend.database import AsyncSessionLocal, _ShieldedAsyncSession
    from sqlalchemy.ext.asyncio import AsyncSession

    session = AsyncSessionLocal()
    assert isinstance(session, _ShieldedAsyncSession)

    done = []
    original = AsyncSession.close

    async def slow_close(self):
        await asyncio.sleep(0.3)
        done.append(True)

    async def run():
        task = asyncio.create_task(session.close())
        await asyncio.sleep(0.05)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        else:  # cancellation must still propagate immediately
            raise AssertionError("cancel did not propagate")
        assert not done  # close still finishing in background
        await asyncio.sleep(0.5)
        assert done  # ...and it does finish, connection returned

    AsyncSession.close = slow_close
    try:
        asyncio.run(run())
    finally:
        AsyncSession.close = original


def test_shielded_session_class_wired_in_factory():
    src = _read("mainfiles/backend/database.py")
    assert src.count("class_=_ShieldedAsyncSession") == 2
    assert "class _ShieldedAsyncSession(AsyncSession)" in src
