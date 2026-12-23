"""P51B83-A: J04 suggestion-chip robustness under load.

B82-F: chip missed its 60 s wait in 3/3 journey runs under swarm
load. Causes: (1) chips waited on a second, unbounded model
completion before any plain fallback; (2) heuristic explain chips
had a 240-char cliff, so a clear 163-char explanation earned none.
Fix: plain chips first (instant), model path time-boxed, cliff 120.
"""
from __future__ import annotations

import asyncio
import os
import sys
import time
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
if str(_ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(_ROOT / "tests"))

SKY = ("Sunlight is scattered by tiny air molecules. Blue light "
       "scatters much more than other colours. That scattered blue "
       "light reaches your eyes, so the sky looks blue.")


def test_heuristic_explain_chip_no_240_cliff():
    from backend.chat_depth import heuristic_followups

    assert 120 <= len(SKY) < 240
    chips = heuristic_followups(
        "Explain why the sky is blue in 3 sentences", SKY)
    assert chips == ["Give me a simple example",
                     "Explain this in simpler words"]
    # Still no chips for a short reply or a greeting.
    assert heuristic_followups("Explain why", "Because it is so.") == []
    assert heuristic_followups("hi", "Hello! How can I help?") == []
    # The chip-click turn earns a next chip too (rotating, no repeat).
    assert heuristic_followups("Give me a simple example", SKY) == [
        "Quiz me on this", "Explain this in simpler words"]


def test_chip_endpoint_plain_first_no_model_call(tmp_path, monkeypatch):
    from backend.api_routes import chat_depth_routes as routes
    from test_p7_13_chat_depth import MOCK, _api_client, _auth, _seed_chat

    calls = []

    async def _boom(*a, **k):
        calls.append(1)
        raise AssertionError("model chip call must not run")

    monkeypatch.setattr(routes, "_collect_completion", _boom)
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client, "b83a_plain")
    chat_id, _uid, _ids = _seed_chat("b83a_plain", model=MOCK, messages=[
        ("user", "Explain why the sky is blue in 3 sentences"),
        ("assistant", SKY)])
    t0 = time.monotonic()
    r = client.post(f"/api/chats/{chat_id}/follow-up-suggestions",
                    headers=h, json={"model": MOCK})
    assert r.status_code == 200, r.text
    assert time.monotonic() - t0 < 5
    assert calls == []
    assert r.json()["source"] == "heuristic"
    assert r.json()["suggestions"] == [
        "Give me a simple example", "Explain this in simpler words"]


def test_chip_endpoint_slow_model_timeboxed(tmp_path, monkeypatch):
    from backend.api_routes import chat_depth_routes as routes
    from test_p7_13_chat_depth import MOCK, _api_client, _auth, _seed_chat

    async def _slow(*a, **k):
        await asyncio.sleep(60)
        return '["One more verse", "Make it shorter"]'

    monkeypatch.setattr(routes, "_collect_completion", _slow)
    monkeypatch.setattr(routes, "CHIP_MODEL_TIMEOUT_S", 0.3)
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client, "b83a_slow")
    # No plain chip fits a poem reply, so the model path runs —
    # and must give up fast instead of holding the chip for 60 s.
    chat_id, _uid, _ids = _seed_chat("b83a_slow", model=MOCK, messages=[
        ("user", "Write a poem about rain"),
        ("assistant", "Rain on the roof, soft and slow, " * 8)])
    t0 = time.monotonic()
    r = client.post(f"/api/chats/{chat_id}/follow-up-suggestions",
                    headers=h, json={"model": MOCK})
    assert r.status_code == 200, r.text
    assert time.monotonic() - t0 < 10
    assert r.json()["suggestions"] == []


def test_chip_endpoint_refresh_still_uses_model(tmp_path, monkeypatch):
    from backend.api_routes import chat_depth_routes as routes
    from test_p7_13_chat_depth import MOCK, _api_client, _auth, _seed_chat

    async def _fast(*a, **k):
        return '["Tell me more about blue light", "Give me a simple example"]'

    monkeypatch.setattr(routes, "_collect_completion", _fast)
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client, "b83a_refresh")
    chat_id, _uid, _ids = _seed_chat("b83a_refresh", model=MOCK, messages=[
        ("user", "Explain why the sky is blue in 3 sentences"),
        ("assistant", SKY)])
    r = client.post(f"/api/chats/{chat_id}/follow-up-suggestions",
                    headers=h, json={"model": MOCK, "refresh": True})
    assert r.status_code == 200, r.text
    assert r.json()["source"] == "model"
    assert len(r.json()["suggestions"]) >= 2
