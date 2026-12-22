"""Phase 31 P31-PERF-STRESS: lazy slice 7, devices/voice bounds.

Measured on base eff22c31 (docs/planning/phase31/P31-PERF-STRESS.md):

- 5 public-route modules (121 routes: 111 shared + 10 public)
  register lazily, 84 modules / 1,037 routes total; eager shared
  routes at import 344 -> 233, public 17 -> 7, tables 183 both
  ways. Their recorded eager reason was "public routes"; Q3's
  agents slice proved the middleware serves public routes
  identically when the prefix covers them.
- Pairing inputs were unbounded on the public phone front door and
  the PAIRINGS cache only ever grew (linear scan per presentation).
- Voice engines re-initialised their local model on every status
  probe (instance-attribute cache, fresh object per call), buffered
  engine-server responses whole, and built temp-file suffixes from
  caller filenames verbatim.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
import time
import types
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

os.environ.setdefault("TEST_MODE", "1")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

NEW_MODULES = {
    "distribution_routes", "polish_routes", "deferred_routes",
    "run_guardrails_routes", "workflows_routes",
}
PUBLIC_PATHS = {
    "distribution_routes": {"/public/page", "/public/embed.js",
                            "/public/embed/{widget_id}/chat"},
    "polish_routes": {"/opensearch.xml", "/opensearch-suggest"},
    "deferred_routes": {"/notes/shared/{token}"},
    "run_guardrails_routes": {"/run-triggers/{trigger_id}/webhook"},
    "workflows_routes": {"/workflows/{workflow_id}/webhook"},
}


# ---------------------------------------------------------------- lazy routes

def test_lazy_set_grew_and_prefixes_cover_new_routes(monkeypatch):
    from backend import lazy_routes

    names = [name for name, _ in lazy_routes.LAZY_ROUTE_MODULES]
    assert len(names) == 103  # SWARM-B +notifications  # P36-PERF +2 modules  # P35-PERF +2 modules  # P34-PERF +4 modules  # P33-PERF +4 modules  # P32-PERF +6 modules
    assert set(names) >= NEW_MODULES
    monkeypatch.setattr(lazy_routes, "_loaded", set())
    routes_dir = ROOT / "mainfiles" / "backend" / "api_routes"
    for module in sorted(NEW_MODULES):
        source = (routes_dir / f"{module}.py").read_text(
            encoding="utf-8")
        found = re.findall(
            r'@(router|public_router)\.(?:get|post|put|patch|delete'
            r'|options|websocket)\(\s*"([^"]+)"', source)
        assert found, module
        # Every public path is prefix-covered (the safety property
        # that makes a public-route module lazifiable at all).
        assert {path for kind, path in found
                if kind == "public_router"} == PUBLIC_PATHS[module]
        for _kind, path in found:
            concrete = re.sub(r"\{[^}]+\}", "sample", path)
            assert module in lazy_routes.modules_for_path(
                f"/api{concrete}"), (module, path)
            assert module in lazy_routes.modules_for_path(
                f"/api/v1{concrete}"), (module, path)


def test_core_traffic_triggers_no_new_lazy_loads(monkeypatch):
    from backend import lazy_routes

    monkeypatch.setattr(lazy_routes, "_loaded", set())
    for core in ("/api/chats", "/api/chats/sample",
                 "/api/approvals",  # P35: projects lazy
                                  "/api/user/settings"):  # P36: media-jobs lazy
        assert lazy_routes.modules_for_path(core) == [], core
    # New areas load only their owner (plus deliberate sharers).
    assert lazy_routes.modules_for_path("/api/workflows") == [
        "workflows_routes"]
    assert lazy_routes.modules_for_path("/api/workflow-runs") == [
        "workflows_routes"]
    assert lazy_routes.modules_for_path("/api/public/embed.js") == [
        "distribution_routes"]
    assert lazy_routes.modules_for_path("/api/opensearch.xml") == [
        "polish_routes"]
    assert lazy_routes.modules_for_path("/api/search") == [
        "polish_routes"]
    assert lazy_routes.modules_for_path("/api/quick-notes") == [
        "deferred_routes"]
    # telemetry/contract stays analytics; config is deferred's.
    assert lazy_routes.modules_for_path("/api/telemetry/contract") == [
        "analytics_routes"]
    assert "deferred_routes" in lazy_routes.modules_for_path(
        "/api/telemetry/config")
    # approvals/strip stays ambient; pending/decide are guardrails'.
    assert lazy_routes.modules_for_path("/api/approvals/strip") == [
        "ambient_routes"]
    assert lazy_routes.modules_for_path("/api/approvals/pending") == [
        "run_guardrails_routes"]
    assert lazy_routes.modules_for_path(
        "/api/runs/sample/tool-journal") == [
        # P34: runs pair co-loads on any /runs path.
        "run_guardrails_routes", "run_memory_routes", "runs_routes"]
    # Bare /notes is notebooks'; the shared-note public path also
    # loads deferred (notebooks is a harmless sharer there).
    assert lazy_routes.modules_for_path("/api/notes") == [
        "notebooks_routes"]
    assert "deferred_routes" in lazy_routes.modules_for_path(
        "/api/notes/shared/sample")
    # P31: a non-version second segment is not stripped, so
    # unrelated paths ending in a lazy segment load nothing extra.
    assert set(lazy_routes.modules_for_path("/api/tools/search")) == {
        "tools_routes", "chat_depth_routes"}
    assert lazy_routes.modules_for_path(
        "/api/projects/sample/workflows") == [
        "projects_routes"]  # P35: projects lazy, workflows not loaded
    assert lazy_routes.modules_for_path("/api/v1/workflows") == [
        "workflows_routes"]


def test_no_route_shadowed_in_any_lazy_order():
    """First-match proof on BOTH routers, list + reversed order."""
    from backend.api import public_router, router
    from backend.lazy_routes import (
        LAZY_ROUTE_MODULES,
        dependency_order,
        ensure_all,
    )

    ensure_all()
    assert len(router.routes) == 1284  # SWARM-B re-pin: actual on base 7e9753a6  # FIX5 seam: shared-agent card moved to public_router (1282+18)  # P48 re-base: +12 routes (undo 3 + night 7 + voice 2), tables +2 night (undo already in 186), eager 45->55
    assert len(public_router.routes) == 18  # FIX5-SEC shared-agent card
    lazy_names = [name for name, _ in LAZY_ROUTE_MODULES]

    def module_of(route):
        return route.endpoint.__module__.replace(
            "backend.api_routes.", "")

    for source_router, lazy_total, eager_total in (
            # Public: 7 routes at import, one without methods.
            (router, 1250, 33), (public_router, 17, 0)):  # P51B86-G re-pin eager->lazy; FIX5 seam shared-agent public
        routes = [r for r in source_router.routes
                  if getattr(r, "methods", None)]
        eager = [r for r in routes if module_of(r) not in lazy_names]
        by_module = {name: [r for r in routes
                            if module_of(r) == name]
                     for name in lazy_names}
        assert sum(len(v) for v in by_module.values()) == lazy_total
        assert len(eager) == eager_total
        if source_router is router:
            assert {name: len(by_module[name])
                    for name in NEW_MODULES} == {
                "distribution_routes": 22, "polish_routes": 20,
                "deferred_routes": 16, "run_guardrails_routes": 15,
                "workflows_routes": 38}
        for order in (dependency_order(lazy_names),
                      dependency_order(
                          list(reversed(lazy_names)))):  # P34-PERF dependency pairs
            served = eager + [r for name in order
                              for r in by_module[name]]
            for route in served:
                concrete = re.sub(r"\{[^}:]+:path\}", "a/b", route.path)
                concrete = re.sub(r"\{[^}]+\}", "sample", concrete)
                for method in sorted(route.methods
                                     - {"HEAD", "OPTIONS"}):
                    first = next(
                        (r for r in served
                         if method in r.methods
                         and r.path_regex.match(concrete)), None)
                    assert first is route, (
                        method, route.path,
                        getattr(first, "path", None))


def test_openapi_and_tables_unchanged():
    from backend.database import Base
    from backend.main import app

    spec = app.openapi()
    assert len(spec["paths"]) == 2376  # P51B86-G re-pin: eager 55->33 moved lazy, +2 paths; 0 dup/shadow probed
    for path in ("/api/workflows", "/api/public/embed.js",
                 "/api/opensearch.xml", "/api/quick-notes",
                 "/api/run-budgets", "/api/notes/shared/{token}",
                 "/api/workflows/{workflow_id}/webhook"):
        assert path in spec["paths"], path
    assert len(Base.metadata.tables) == 188  # P32: +run_idempotency_claims


def test_new_lazy_first_hit_reaches_handler():
    from backend.main import app
    from fastapi.testclient import TestClient

    client = TestClient(app, raise_server_exceptions=False)
    # Authenticated areas: 401, never 404, on both mounts.
    for path in ("/api/workflows", "/api/v1/workflows",
                 "/api/distribution/pages", "/api/podcasts",
                 "/api/group-chats", "/api/quick-notes",
                 "/api/caldav/accounts", "/api/run-budgets",
                 "/api/run-triggers", "/api/approvals/pending",
                 "/api/search", "/api/notify"):
        assert client.get(path).status_code == 401, path
    # Public areas answer without auth (the whole point of the
    # prefix coverage): OpenSearch + embed script are real 200s.
    assert client.get("/api/opensearch.xml").status_code == 200
    assert client.get("/api/public/embed.js").status_code == 200
    assert client.get(
        "/api/opensearch-suggest?q=ab").status_code == 200
    assert client.get("/api/definitely-not-a-route").status_code == 404


def test_lazy_reexports_and_fresh_import():
    """Fresh process: importing backend.api loads none of the five;
    touching a workflows re-export loads exactly its owner."""
    script = """
import os, sys
os.environ.setdefault("TEST_MODE", "1")
sys.path.insert(0, "mainfiles")
from backend import api
from backend.api import public_router, router
from backend.database import Base
assert len(router.routes) == 34  # SWARM-B: notifications lazy (-22)  # P36-PERF  # P35-PERF  # P34-PERF, len(router.routes)  # P33-PERF
assert len(public_router.routes) == 0, len(public_router.routes)  # P35-PERF
assert len(Base.metadata.tables) == 188
for mod in ("distribution_routes", "polish_routes",
            "deferred_routes", "run_guardrails_routes",
            "workflows_routes"):
    assert f"backend.api_routes.{mod}" not in sys.modules, mod
assert "get_workflow" not in vars(api)
assert "get_workflow" in dir(api)
from backend.api import get_workflow
assert "backend.api_routes.workflows_routes" in sys.modules
assert "backend.api_routes.distribution_routes" not in sys.modules
from backend.api_routes import workflows_routes
assert get_workflow is workflows_routes.get_workflow
assert api.workflows_get_run is workflows_routes.get_run
assert api.webhook_run is workflows_routes.webhook_run
print("lazy-reexport-ok")
"""
    result = subprocess.run(
        [sys.executable, "-c", script], check=False, cwd=ROOT,
        capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stderr[-3000:]
    assert "lazy-reexport-ok" in result.stdout


def test_eager_kill_switch_registers_everything():
    script = """
import os, sys
os.environ.setdefault("TEST_MODE", "1")
os.environ["SANGAM_LAZY_ROUTES"] = "0"
sys.path.insert(0, "mainfiles")
from backend import api
from backend.api import public_router, router
from backend.database import Base
assert len(router.routes) == 1284  # SWARM-B re-pin: actual on base 7e9753a6  # FIX5 seam: shared-agent card moved to public_router (1282+18), len(router.routes)
assert len(public_router.routes) == 18  # FIX5-SEC shared-agent card, len(public_router.routes)
assert len(Base.metadata.tables) == 188  # P32: +run_idempotency_claims
assert "get_workflow" in vars(api)
print("eager-ok")
"""
    result = subprocess.run(
        [sys.executable, "-c", script], check=False, cwd=ROOT,
        capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stderr[-3000:]
    assert "eager-ok" in result.stdout


# ---------------------------------------------------------------- devices

def test_pairing_inputs_bounded_and_strict():
    from backend.api_routes.devices_routes import (
        PairingPresentIn,
        PairingStartIn,
    )
    from pydantic import ValidationError

    # Real shapes pass unchanged (frontend payloads).
    assert PairingStartIn(device_name="Phone").device_name == "Phone"
    ok = PairingPresentIn(pairing_id="pair-abc", secret="x" * 22,
                          device_name="Pixel")
    assert ok.secret == "x" * 22
    assert PairingPresentIn(code="123456").code == "123456"
    # Huge / unknown / wrong-typed are plain validation failures
    # before any hashing, DB query or persistence.
    for payload in (
            {"secret": "x" * 100_000},
            {"code": "1" * 100_000},
            {"pairing_id": "p" * 100_000},
            {"device_name": "n" * 100_000},
            {"secret": "ok", "bogus": 1},
            {"code": 123456},
    ):
        with pytest.raises(ValidationError):
            PairingPresentIn(**payload)
    with pytest.raises(ValidationError):
        PairingStartIn(device_name="n" * 201)
    with pytest.raises(ValidationError):
        PairingStartIn(bogus=1)


def test_pairing_cache_prunes_terminal_expired_only():
    from backend import lan_pairing
    from backend.lan_pairing import Pairing, prune_pairings

    saved = dict(lan_pairing.PAIRINGS)
    try:
        lan_pairing.PAIRINGS.clear()
        now = datetime.now(UTC)
        def add(pid, status, expires):
            pairing = Pairing("u1", "Phone", pairing_id=pid,
                              status=status,
                              created_at=now - timedelta(hours=1),
                              expires_at=expires)
            lan_pairing.PAIRINGS[pid] = pairing
            return pairing
        add("live", "pending", now + timedelta(minutes=5))
        add("denied-fresh", "denied", now + timedelta(minutes=5))
        add("claimed-fresh", "claimed", now + timedelta(minutes=5))
        add("denied-old", "denied", now - timedelta(minutes=1))
        add("claimed-old", "claimed", now - timedelta(minutes=1))
        add("expired-old", "expired", now - timedelta(minutes=1))
        assert prune_pairings() == 3
        assert set(lan_pairing.PAIRINGS) == {
            "live", "denied-fresh", "claimed-fresh"}
        # Presentation still finds the live pairing after pruning.
        live = lan_pairing.PAIRINGS["live"]
        assert lan_pairing.find_pairing_by_code(live.code) is live
        assert lan_pairing.find_pairing_by_secret(live.secret) is live
    finally:
        lan_pairing.PAIRINGS.clear()
        lan_pairing.PAIRINGS.update(saved)


def test_concurrent_pairing_creation_unique_codes():
    from backend import lan_pairing

    saved = dict(lan_pairing.PAIRINGS)
    try:
        lan_pairing.PAIRINGS.clear()
        made: list = []
        errors: list = []

        def make():
            try:
                made.append(
                    lan_pairing.create_pairing("u1", "Phone"))
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=make) for _ in range(40)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
        assert errors == []
        assert len({p.pairing_id for p in made}) == 40
        assert len({p.code for p in made}) == 40
        # Concurrent presentations + pruning never raise.
        def present():
            for pairing in made:
                lan_pairing.find_pairing_by_code(pairing.code)
                lan_pairing.prune_pairings()
        threads = [threading.Thread(target=present)
                   for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
    finally:
        lan_pairing.PAIRINGS.clear()
        lan_pairing.PAIRINGS.update(saved)


# ---------------------------------------------------------------- voice

@pytest.fixture()
def _reset_engine_caches():
    from backend.voice import engines

    def reset():
        engines.KokoroTTSEngine._pipeline = None
        engines.KokoroTTSEngine._load_error = ""
        engines.KokoroTTSEngine._load_failed_at = 0.0
        engines.FasterWhisperSTTEngine._model = None
        engines.FasterWhisperSTTEngine._load_error = ""
        engines.FasterWhisperSTTEngine._load_failed_at = 0.0
    reset()
    yield
    reset()


def test_kokoro_pipeline_loaded_once_across_instances(
        monkeypatch, _reset_engine_caches):
    from backend.voice.engines import KokoroTTSEngine

    calls = []
    fake = types.ModuleType("kokoro")

    class FakePipeline:
        def __init__(self, lang_code=None):
            calls.append(lang_code)
            time.sleep(0.05)  # widen the concurrent-load window

    fake.KPipeline = FakePipeline
    monkeypatch.setitem(sys.modules, "kokoro", fake)
    results = []
    threads = [threading.Thread(
        target=lambda: results.append(
            KokoroTTSEngine().is_available())) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert results == [True] * 8
    assert calls == ["a"]  # one init, not one per probe/thread
    # A later fresh instance (describe_engines) reuses it.
    assert KokoroTTSEngine().is_available() is True
    assert calls == ["a"]


def test_whisper_model_loaded_once_and_failure_throttled(
        monkeypatch, _reset_engine_caches):
    from backend.voice.engines import FasterWhisperSTTEngine

    calls = []
    fake = types.ModuleType("faster_whisper")

    def exploding_model(*args, **kwargs):
        calls.append(1)
        raise RuntimeError("no weights")

    fake.WhisperModel = exploding_model
    monkeypatch.setitem(sys.modules, "faster_whisper", fake)
    assert FasterWhisperSTTEngine().is_available() is False
    assert FasterWhisperSTTEngine().is_available() is False
    assert len(calls) == 1  # throttled, not retried per probe
    # After the throttle window a retry is allowed (package
    # installed mid-run recovers without a restart).
    FasterWhisperSTTEngine._load_failed_at -= 3600
    assert FasterWhisperSTTEngine().is_available() is False
    assert len(calls) == 2


def test_kokoro_synthesize_clips_and_clamps_speed(
        monkeypatch, _reset_engine_caches):
    import struct

    import numpy as np
    from backend.voice.engines import KokoroTTSEngine

    seen = {}

    class FakeAudio:
        def numpy(self):
            return np.array([2.0, -2.0, 0.5, 0.0], dtype="float32")

    def pipeline(text, voice=None, speed=None):
        seen["speed"] = speed
        yield None, None, FakeAudio()

    KokoroTTSEngine._pipeline = pipeline
    wav, mime = KokoroTTSEngine().synthesize("hello", speed=float("nan"))
    assert mime == "audio/wav"
    assert seen["speed"] == 1.0  # NaN never reaches the pipeline
    samples = struct.unpack("<4h", wav[-8:])
    # Clipped, not wrapped: 2.0 -> 32767 (wrap would be negative).
    assert samples == (32767, -32767, 16383, 0)
    KokoroTTSEngine().synthesize("hello", speed=100.0)
    assert seen["speed"] == 4.0


def test_kokoro_synthesize_bounded(monkeypatch, _reset_engine_caches):
    import numpy as np
    from backend.voice import engines
    from backend.voice.engines import KokoroTTSEngine

    class FakeAudio:
        def numpy(self):
            return np.zeros(100_000, dtype="float32")

    def pipeline(text, voice=None, speed=None):
        while True:
            yield None, None, FakeAudio()

    KokoroTTSEngine._pipeline = pipeline
    monkeypatch.setattr(engines, "MAX_AUDIO_BYTES", 10_000)
    with pytest.raises(RuntimeError, match="too large"):
        KokoroTTSEngine().synthesize("hello")


def test_safe_audio_suffix_windows_and_huge():
    from backend.voice.engines import (
        _safe_audio_suffix,
        _safe_upload_name,
    )

    assert _safe_audio_suffix("note.webm") == ".webm"
    assert _safe_audio_suffix("NOTE.WAV") == ".wav"
    assert _safe_audio_suffix("x.webm/../../evil") == ".webm"
    assert _safe_audio_suffix(r"C:\temp\evil.exe\..\x") == ".webm"
    assert _safe_audio_suffix("a." + "x" * 500) == ".webm"
    assert _safe_audio_suffix("noext") == ".webm"
    assert _safe_audio_suffix("") == ".webm"
    assert _safe_upload_name("../../etc/passwd") == ".._.._etc_passwd"
    assert _safe_upload_name('a"b.webm') == "a_b.webm"
    assert _safe_upload_name("") == "audio.webm"


class _FakeStream:
    def __init__(self, body: bytes, status_code: int = 200):
        self._body = body
        self.status_code = status_code
        self.captured: dict = {}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def iter_bytes(self):
        for index in range(0, len(self._body), 4096):
            yield self._body[index:index + 4096]


def _openai_engine(monkeypatch, fake_stream):
    import httpx
    from backend.config import settings
    from backend.voice.engines import OpenAIAudioEngine

    monkeypatch.setattr(settings, "VOICE_OPENAI_BASE_URL",
                        "http://engine.test")
    monkeypatch.setattr(settings, "VOICE_OPENAI_API_KEY", None)

    def stream(method, url, **kwargs):
        fake_stream.captured = {"method": method, "url": url, **kwargs}
        return fake_stream

    monkeypatch.setattr(httpx, "stream", stream)
    return OpenAIAudioEngine()


def test_openai_speech_response_capped(monkeypatch):
    from backend.voice import engines

    monkeypatch.setattr(engines, "MAX_AUDIO_BYTES", 10_000)
    engine = _openai_engine(monkeypatch, _FakeStream(b"x" * 50_000))
    with pytest.raises(RuntimeError, match="too large"):
        engine.synthesize("hello")
    engine = _openai_engine(monkeypatch, _FakeStream(b"wav-bytes"))
    assert engine.synthesize("hello") == (b"wav-bytes", "audio/wav")


def test_openai_wrong_shape_json_degrades_plainly(monkeypatch):
    # Voices: a list (not an object) and a non-list items field.
    engine = _openai_engine(monkeypatch, _FakeStream(b'["alloy"]'))
    assert engine.list_voices() == []
    engine = _openai_engine(
        monkeypatch, _FakeStream(b'{"voices": "alloy"}'))
    assert engine.list_voices() == []
    # Transcription: wrong shape is a plain engine error.
    engine = _openai_engine(monkeypatch, _FakeStream(b'["hello"]'))
    with pytest.raises(RuntimeError, match="unexpected transcription"):
        engine.transcribe(b"audio", filename="../../evil.webm")
    # Normal shape still works, language typed, and the multipart
    # filename is sanitised before sending.
    fake = _FakeStream(b'{"text": " hello ", "language": "english"}')
    engine = _openai_engine(monkeypatch, fake)
    text, language = engine.transcribe_with_language(
        b"audio", filename="../../evil.webm")
    assert (text, language) == ("hello", "english")
    assert fake.captured["files"]["file"][0] == ".._.._evil.webm"


def test_openai_voices_cache_returns_copy(monkeypatch):
    body = b'{"voices": [{"id": "alloy", "name": "Alloy"}]}'
    engine = _openai_engine(monkeypatch, _FakeStream(body))
    voices = engine.list_voices()
    assert [v.id for v in voices] == ["alloy"]
    voices.clear()  # caller mutation must not poison the cache
    assert [v.id for v in engine.list_voices()] == ["alloy"]
