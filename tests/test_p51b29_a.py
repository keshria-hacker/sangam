"""P51B29-A J13: journeys 13/14 in b28 — pool-terminate
Traceback in the main backend log despite b22 shielded close.

Reproduced deterministically: cancel a long query, then cancel
again while cleanup runs (disconnect + stop/reload). SQLAlchemy's
shielded graceful terminate close is cancelled, force-close then
raises NotImplementedError on aiosqlite 0.20 (no stop()) or
re-raises CancelledError on 0.22.1 — either way the pool logs an
ERROR Traceback. Pin bump alone does not fix J13 (proved with a
0.22.1 overlay: traceback remained, and stop() queued behind the
long query). Fix: aiosqlite==0.22.1 + terminate guard in
database.py (interrupt, force-close shim, never raise from
terminate) + automation heartbeat on the shielded session class.
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

_SCRIPT = """
import asyncio, logging
logging.basicConfig(level=logging.WARNING)
from sqlalchemy import text
from backend.database import AsyncSessionLocal, get_engine

async def main():
    eng = get_engine()
    assert eng.sync_engine.dialect._sangam_terminate_guard
    async def longq():
        async with AsyncSessionLocal() as s:
            await s.execute(text(
                "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL "
                "SELECT x+1 FROM c LIMIT 30000000) "
                "SELECT count(*) FROM c"))
    t = asyncio.create_task(longq())
    await asyncio.sleep(0.3)
    for _ in range(5):
        t.cancel()
        await asyncio.sleep(0.2)
    try:
        await t
    except asyncio.CancelledError:
        print("cancelled")
    await asyncio.sleep(0.5)
    async with AsyncSessionLocal() as s:
        print("after", (await s.execute(text("select 42"))).scalar())
    await eng.dispose()

asyncio.run(main())
"""


def test_double_cancel_long_query_no_pool_traceback(tmp_path):
    env = dict(os.environ)
    env["TEST_MODE"] = "1"
    env["DATABASE_URL"] = f"sqlite+aiosqlite:///{tmp_path}/j13.db"
    env["PYTHONPATH"] = str(ROOT / "mainfiles")
    proc = subprocess.run(
        [sys.executable, "-c", _SCRIPT], cwd=ROOT, env=env,
        capture_output=True, text=True, timeout=60, check=False)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, out
    assert "cancelled" in out and "after 42" in out, out
    assert "Traceback" not in out, out
    assert "Exception terminating connection" not in out, out


def test_aiosqlite_pin_and_heartbeat_shielded():
    req = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    assert "aiosqlite==0.22.1" in req
    auto = (ROOT / "mainfiles/backend/automations.py").read_text(encoding="utf-8")
    assert "_ShieldedAsyncSession(" in auto
    assert "AsyncSession(bind=bind" not in auto
    db = (ROOT / "mainfiles/backend/database.py").read_text(encoding="utf-8")
    assert "_install_terminate_guard(_engine)" in db
