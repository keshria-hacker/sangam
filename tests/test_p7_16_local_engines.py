"""P7-16 — local engines: expanded detection (10 locals), model
linking, hardware-fit marks + CPU-offload notice, HF fit-checked
quant download (inspect/recommend/refuse/resume/verify), llama.cpp
serve lifecycle (start/health/logs/stop, honest absent binary).

All engines/HF are local fake HTTP servers; the llama.cpp binary is a
fake script. No network, no bundled engine, no silent download.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

os.environ["TEST_MODE"] = "1"

from cryptography.fernet import Fernet  # noqa: E402

os.environ.setdefault("MASTER_KEY", Fernet.generate_key().decode())

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

PASSWORD = "StrongPass123!"
HW = {"cpu_count": 8, "cpu_model": "fake", "ram_gb": 32.0,
      "vram_status": "nvidia", "vram_gb": 8.0, "gpus": [], "backends": ["cuda"],
      "platform": "Linux", "machine": "x86_64"}


# ------------------------------------------------------------------- fakes

class _Fake:
    """routes: path -> (status, body) | callable(handler) -> (status, body, headers)
    body dict = JSON, bytes = raw."""

    def __init__(self, routes):
        self.routes = routes
        self.requests = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _handle(self):
                path = urlparse(self.path).path
                outer.requests.append((self.command, path, dict(self.headers)))
                route = outer.routes.get(path)
                if route is None:
                    status, body, headers = 404, {"error": "nope"}, {}
                elif callable(route):
                    status, body, headers = route(self)
                else:
                    status, body, headers = route[0], route[1], {}
                raw = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type",
                                 "application/octet-stream" if isinstance(body, bytes)
                                 else "application/json")
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                if raw:
                    self.wfile.write(raw)

            do_GET = _handle
            do_POST = _handle

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.server.shutdown()


def _openai_models(*ids):
    return {"data": [{"id": i} for i in ids]}


def _client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from backend.ratelimit_redis import reset_rate_limit_store_for_testing
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p716.db")
    reset_engine_for_testing()
    reset_rate_limit_store_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="p716_user"):
    r = client.post("/api/auth/register",
                    json={"username": username, "password": PASSWORD})
    assert r.status_code == 201, r.text
    data = r.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _setup(tmp_path, monkeypatch, hw=HW):
    """Client + auth + every engine pointed at a dead port + fixed HW."""
    from backend.api_routes import fit_routes
    from backend.config import settings

    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    for field in ("OLLAMA_BASE_URL", "LM_STUDIO_BASE_URL", "LLAMA_CPP_BASE_URL",
                  "VLLM_BASE_URL", "JAN_BASE_URL", "GPT4ALL_BASE_URL",
                  "KOBOLDCPP_BASE_URL", "TEXT_GEN_WEBUI_BASE_URL",
                  "LOCALAI_BASE_URL"):
        monkeypatch.setattr(settings, field, "http://127.0.0.1:9/v1")
    monkeypatch.setattr(settings, "OLLAMA_BASE_URL", "http://127.0.0.1:9")
    monkeypatch.setattr(settings, "MLX_BASE_URL", None)
    monkeypatch.setattr(settings, "LOCAL_MODELS_DIR", tmp_path / "models")
    monkeypatch.setattr(settings, "LLAMA_CPP_BINARY", str(tmp_path / "no-binary"))
    fit_routes._HW_CACHE.update(at=time.monotonic(), value=dict(hw))
    return client, h


# ---------------------------------------------------------------- pure logic

def test_normalize_and_link_same_model_across_engines():
    from backend import local_engines as le

    keys = {le.normalize_model_key(n) for n in (
        "llama3.1:8b", "meta-llama/Llama-3.1-8B-Instruct",
        "Llama-3.1-8B-Instruct-Q4_K_M.gguf", "llama-3.1-8b-instruct")}
    assert keys == {"llama318b"}
    assert le.normalize_model_key("qwen2.5-coder:7b") != le.normalize_model_key("qwen2.5:7b")

    engines = {
        "ollama": {"label": "Ollama", "models": [
            {"id": "llama3.1:8b", "size_bytes": 4_900_000_000, "quant": "Q4_K_M",
             "link_key": "llama318b", "fit": {"mark": "fits_gpu"}}]},
        "lm-studio": {"label": "LM Studio", "models": [
            {"id": "Llama-3.1-8B-Instruct-Q4_K_M.gguf", "size_bytes": 4_920_000_000,
             "quant": "Q4", "link_key": "llama318b", "fit": {"mark": "fits_gpu"}},
            {"id": "solo-1b", "size_bytes": None, "quant": None,
             "link_key": "solo1b", "fit": {"mark": "unknown"}}]},
    }
    linked = le.link_models(engines)
    assert len(linked) == 1
    assert linked[0]["engines"] == ["lm-studio", "ollama"]
    assert linked[0]["duplicate_bytes"] == 4_920_000_000  # beyond smallest copy


def test_fit_marks_gpu_offload_too_big_unknown_unified():
    from backend import local_engines as le

    fits = le.fit_mark("m-7b-q4_k_m.gguf", 4_000_000_000, HW)
    assert fits["mark"] == "fits_gpu"
    offload = le.fit_mark("m-14b-q4_k_m.gguf", 12_000_000_000, HW)
    assert offload["mark"] == "cpu_offload"
    assert "Runs partly on CPU" in offload["notice"]
    assert 30 < offload["cpu_offload_percent"] < 45
    big = le.fit_mark("m-70b.gguf", 45_000_000_000, HW)
    assert big["mark"] == "too_big"
    unknown = le.fit_mark("mystery-model", None, HW)
    assert unknown["mark"] == "unknown" and unknown["est_memory_gb"] is None
    unified = le.fit_mark("m-7b.gguf", 4_000_000_000,
                          {**HW, "vram_status": "unified", "vram_gb": 32.0})
    assert unified["mark"] == "fits_unified"
    no_vram = le.fit_mark("m-7b.gguf", 4_000_000_000,
                          {**HW, "vram_status": "unknown", "vram_gb": None})
    assert no_vram["mark"] == "fits_ram_cpu" and "CPU" in no_vram["notice"]


def test_hf_parse_recommend_and_validation():
    from backend import local_engines as le

    payload = {"siblings": [
        {"rfilename": "model-Q4_K_M.gguf", "size": 5_000_000_000,
         "lfs": {"oid": "a" * 64, "size": 5_000_000_000}},
        {"rfilename": "model-Q8_0.gguf", "size": 12_000_000_000},
        {"rfilename": "model-F16.gguf", "size": 45_000_000_000},
        {"rfilename": "README.md", "size": 10},
    ]}
    files = le.parse_hf_files(payload, HW)
    assert [f["quant"] for f in files] == ["Q4_K", "Q8_0", "F16"]
    assert files[0]["sha256"] == "a" * 64
    # Largest that fits GPU (8 GB VRAM): Q4; Q8 would offload.
    assert le.recommend_hf_file(files)["filename"] == "model-Q4_K_M.gguf"
    assert le.recommend_hf_file(files[2:]) is None  # nothing fits: honest None
    assert le.validate_repo("https://huggingface.co/owner/name") == "owner/name"
    for bad in ("../etc", "owner", "owner/name/extra/.."):
        try:
            le.validate_repo(bad)
            raise AssertionError(bad)
        except ValueError:
            pass
    for bad in ("../x.gguf", "x.bin", "/abs/x.gguf"):
        try:
            le.validate_filename(bad)
            raise AssertionError(bad)
        except ValueError:
            pass


# ---------------------------------------------------------------- detection

def test_detect_ten_engines_linking_fit_and_unidentified(tmp_path, monkeypatch):
    from backend.config import settings

    ollama = _Fake({"/api/tags": (200, {"models": [
        {"name": "llama3.1:8b", "size": 4_900_000_000,
         "details": {"parameter_size": "8.0B", "quantization_level": "Q4_K_M"}},
        {"name": "big:70b", "size": 40_000_000_000, "details": {}}]})})
    lmstudio = _Fake({"/v1/models": (200, _openai_models(
        "Llama-3.1-8B-Instruct-Q4_K_M.gguf"))})
    jan = _Fake({"/v1/models": (200, _openai_models("qwen2.5-7b-instruct")),
                 "/v1/chat/completions": (200, {"choices": [
                     {"message": {"content": "hello from jan"}}]})})
    llama = _Fake({"/v1/models": (200, _openai_models("local.gguf")),
                   "/props": (200, {"total_slots": 1, "model_path": "/m.gguf"})})
    localai = _Fake({"/v1/models": (200, _openai_models("localai-model")),
                     "/readyz": (200, {"status": "ok"})})
    # Something answers /v1/models but is NOT mlx (no /health status):
    impostor = _Fake({"/v1/models": (200, _openai_models("whoever"))})
    try:
        client, h = _setup(tmp_path, monkeypatch)
        monkeypatch.setattr(settings, "OLLAMA_BASE_URL", ollama.base)
        monkeypatch.setattr(settings, "LM_STUDIO_BASE_URL", f"{lmstudio.base}/v1")
        monkeypatch.setattr(settings, "JAN_BASE_URL", f"{jan.base}/v1")
        monkeypatch.setattr(settings, "LLAMA_CPP_BASE_URL", f"{llama.base}/v1")
        monkeypatch.setattr(settings, "LOCALAI_BASE_URL", f"{localai.base}/v1")
        monkeypatch.setattr(settings, "MLX_BASE_URL", f"{impostor.base}/v1")

        r = client.get("/api/models/local-engines", headers=h)
        assert r.status_code == 200, r.text
        data = r.json()
        engines = data["engines"]
        assert data["probed_count"] == 11  # P8-MISC-1: Docker Model Runner is the 11th engine
        assert set(engines) == {"ollama", "lm-studio", "llama-cpp", "vllm", "jan",
                                "gpt4all", "koboldcpp", "text-gen-webui",
                                "localai", "mlx", "docker-model-runner"}
        for eid in ("ollama", "lm-studio", "jan", "llama-cpp", "localai"):
            assert engines[eid]["reachable"] is True, engines[eid]
        for eid in ("vllm", "gpt4all", "koboldcpp", "text-gen-webui"):
            assert engines[eid]["reachable"] is False
            assert engines[eid]["status"] == "unreachable"
        assert engines["llama-cpp"]["fingerprint"] == "verified"
        assert engines["mlx"]["reachable"] is False
        assert engines["mlx"]["status"] == "unidentified"
        # Fit marks ride along; the 70B is too big, the 8B fits GPU.
        ollama_models = {m["id"]: m for m in engines["ollama"]["models"]}
        assert ollama_models["llama3.1:8b"]["fit"]["mark"] == "fits_gpu"
        assert ollama_models["big:70b"]["fit"]["mark"] == "too_big"
        # Same model in Ollama + LM Studio is linked.
        assert len(data["linked_models"]) == 1
        assert data["linked_models"][0]["engines"] == ["lm-studio", "ollama"]
        assert "bundles" in data["note"]

        # Serve & test now works for any OpenAI-compatible local.
        r = client.post("/api/models/jan/serve", headers=h, json={})
        assert r.status_code == 200 and r.json()["served"] is True
        assert "hello from jan" in r.json()["reply"]
        r = client.post("/api/models/gpt4all/serve", headers=h, json={})
        assert r.status_code == 503 and "not reachable" in r.json()["detail"]

        # MLX unconfigured off Apple Silicon: not_applicable, not probed.
        monkeypatch.setattr(settings, "MLX_BASE_URL", None)
        import platform as _pf
        if not (_pf.system() == "Darwin" and _pf.machine() == "arm64"):
            r = client.get("/api/models/local-engines", headers=h)
            assert r.json()["engines"]["mlx"]["status"] == "not_applicable"
    finally:
        for f in (ollama, lmstudio, jan, llama, localai, impostor):
            f.stop()


# ---------------------------------------------------------------- HF download

GGUF_BYTES = b"GGUF" + b"\x00" * 99996  # 100_000 bytes


def _hf_fake(files):
    """files: {filename: (size, sha)}; serves inspect + resolve w/ Range."""
    seen_ranges = []

    def resolve(handler):
        range_header = handler.headers.get("Range")
        seen_ranges.append(range_header)
        if range_header:
            start = int(range_header.removeprefix("bytes=").rstrip("-"))
            if start >= len(GGUF_BYTES):
                return 416, b"", {}
            return 206, GGUF_BYTES[start:], {"Content-Range": f"bytes {start}-99999/100000"}
        return 200, GGUF_BYTES, {}

    routes = {"/api/models/owner/repo": (200, {"siblings": [
        {"rfilename": name, "size": size,
         "lfs": {"oid": sha, "size": size} if sha else {}}
        for name, (size, sha) in files.items()]})}
    for name in files:
        routes[f"/owner/repo/resolve/main/{name}"] = resolve
    fake = _Fake(routes)
    fake.seen_ranges = seen_ranges
    return fake


def _wait_job(client, h, job_id):
    for _ in range(100):
        r = client.get(f"/api/models/hf/downloads/{job_id}", headers=h)
        assert r.status_code == 200, r.text
        if r.json()["status"] != "downloading":
            return r.json()
        time.sleep(0.05)
    raise AssertionError("download job never finished")


def test_hf_inspect_refusals_resume_verify_and_isolation(tmp_path, monkeypatch):
    from backend.config import settings

    sha = hashlib.sha256(GGUF_BYTES).hexdigest()
    fake = _hf_fake({
        "model-Q4_K_M.gguf": (len(GGUF_BYTES), sha),
        "model-Q8_0.gguf": (12_000_000_000, None),    # cpu_offload on HW
        "model-F16.gguf": (45_000_000_000, None),     # too_big on HW
    })
    try:
        client, h = _setup(tmp_path, monkeypatch)
        monkeypatch.setattr(settings, "HF_BASE_URL", fake.base)

        r = client.post("/api/models/hf/inspect", headers=h,
                        json={"repo": "owner/repo"})
        assert r.status_code == 200, r.text
        data = r.json()
        marks = {f["filename"]: f["fit"]["mark"] for f in data["files"]}
        assert marks == {"model-Q4_K_M.gguf": "fits_gpu",
                         "model-Q8_0.gguf": "cpu_offload",
                         "model-F16.gguf": "too_big"}
        assert data["recommended_filename"] == "model-Q4_K_M.gguf"
        assert fake.seen_ranges == []  # inspect downloaded nothing

        # No silent download.
        r = client.post("/api/models/hf/download", headers=h,
                        json={"repo": "owner/repo"})
        assert r.status_code == 422 and "never silent" in r.json()["detail"]
        # Too-big refused without force; offload refused without ack.
        r = client.post("/api/models/hf/download", headers=h, json={
            "repo": "owner/repo", "filename": "model-F16.gguf",
            "confirm_download": True})
        assert r.status_code == 422 and "Fit check refused" in r.json()["detail"]
        r = client.post("/api/models/hf/download", headers=h, json={
            "repo": "owner/repo", "filename": "model-Q8_0.gguf",
            "confirm_download": True})
        assert r.status_code == 422 and "partly on CPU" in r.json()["detail"]
        assert fake.seen_ranges == []

        # Resume: pre-seed half the file as .part.
        models_dir = tmp_path / "models"
        models_dir.mkdir(parents=True, exist_ok=True)
        (models_dir / "model-Q4_K_M.gguf.part").write_bytes(GGUF_BYTES[:50000])
        r = client.post("/api/models/hf/download", headers=h, json={
            "repo": "owner/repo", "confirm_download": True})
        assert r.status_code == 202, r.text
        job = _wait_job(client, h, r.json()["id"])
        assert job["status"] == "success", job
        assert job["resumed_from_bytes"] == 50000
        assert fake.seen_ranges == ["bytes=50000-"]
        assert (models_dir / "model-Q4_K_M.gguf").read_bytes() == GGUF_BYTES
        assert not (models_dir / "model-Q4_K_M.gguf.part").exists()

        # Local files listing carries fit marks.
        r = client.get("/api/models/local-files", headers=h)
        assert [f["filename"] for f in r.json()["files"]] == ["model-Q4_K_M.gguf"]
        assert r.json()["files"][0]["fit"]["mark"] == "fits_gpu"

        # Another account cannot poll the job (seeded directly:
        # registration is single-account).
        async def _seed_other():
            from datetime import UTC, datetime, timedelta

            from backend.auth import _hash_password, _hash_token
            from backend.database import AsyncSessionLocal
            from backend.models import AuthSession, User

            async with AsyncSessionLocal() as db:
                other = User(username="p716_other", password_salt="ab" * 16,
                             password_hash=_hash_password(PASSWORD, "ab" * 16))
                db.add(other)
                await db.flush()
                db.add(AuthSession(
                    user_id=other.id,
                    token_hash=_hash_token("p716-other-token"),
                    expires_at=datetime.now(UTC) + timedelta(days=1)))
                await db.commit()

        asyncio.run(_seed_other())
        client.cookies.clear()
        r = client.get(f"/api/models/hf/downloads/{job['id']}",
                       headers={"Authorization": "Bearer p716-other-token"})
        assert r.status_code == 404
    finally:
        fake.stop()


def test_hf_sha_mismatch_discards_and_cancel_keeps_part(tmp_path, monkeypatch):
    from backend import local_engines as le
    from backend.config import settings

    fake = _hf_fake({"model-Q4_K_M.gguf": (len(GGUF_BYTES), "b" * 64)})
    try:
        client, h = _setup(tmp_path, monkeypatch)
        monkeypatch.setattr(settings, "HF_BASE_URL", fake.base)
        r = client.post("/api/models/hf/download", headers=h, json={
            "repo": "owner/repo", "filename": "model-Q4_K_M.gguf",
            "confirm_download": True})
        job = _wait_job(client, h, r.json()["id"])
        assert job["status"] == "error" and "SHA-256 mismatch" in job["detail"]
        assert not (tmp_path / "models" / "model-Q4_K_M.gguf").exists()
        assert not (tmp_path / "models" / "model-Q4_K_M.gguf.part").exists()

        # Cancel keeps the partial for a later resume (direct worker call).
        monkeypatch.setattr(settings, "HF_BASE_URL", fake.base)
        try:
            le.download_hf_file("owner/repo", "model-Q4_K_M.gguf",
                                tmp_path / "models2", cancelled=lambda: True)
            raise AssertionError("should cancel")
        except le.DownloadCancelled:
            pass
        assert (tmp_path / "models2" / "model-Q4_K_M.gguf.part").exists()
    finally:
        fake.stop()


# ---------------------------------------------------------------- llama.cpp

FAKE_LLAMA = """#!/usr/bin/env python3
import json, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
port = int(sys.argv[sys.argv.index("--port") + 1])
print("fake llama-server loading model", flush=True)
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        body = {"/health": {"status": "ok"},
                "/v1/models": {"data": [{"id": "fake.gguf"}]},
                "/props": {"total_slots": 1}}.get(self.path)
        raw = json.dumps(body or {"error": "no"}).encode()
        self.send_response(200 if body else 404)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers(); self.wfile.write(raw)
print(f"fake llama-server listening on {port}", flush=True)
HTTPServer(("127.0.0.1", port), H).serve_forever()
"""


def test_llama_cpp_lifecycle_and_honest_absent(tmp_path, monkeypatch):
    from backend import local_engines as le
    from backend.config import settings

    client, h = _setup(tmp_path, monkeypatch)
    # Absent binary: honest status + 503, nothing downloaded/started.
    r = client.get("/api/models/llama-cpp/status", headers=h)
    assert r.json()["available"] is False and r.json()["running"] is False
    assert "does not bundle" in r.json()["binary_reason"] or \
        "not an executable" in r.json()["binary_reason"]
    model = tmp_path / "models" / "fake.gguf"
    model.parent.mkdir(parents=True, exist_ok=True)
    model.write_bytes(GGUF_BYTES)
    r = client.post("/api/models/llama-cpp/start", headers=h,
                    json={"filename": "fake.gguf", "port": 18099})
    assert r.status_code == 503, r.text

    import socket as _sock
    with _sock.socket() as _s:
        _s.bind(("127.0.0.1", 0))
        port = _s.getsockname()[1]
    binary = tmp_path / "llama-server"
    binary.write_text(FAKE_LLAMA, encoding="utf-8")
    binary.chmod(0o755)
    monkeypatch.setattr(settings, "LLAMA_CPP_BINARY", str(binary))
    try:
        r = client.post("/api/models/llama-cpp/start", headers=h, json={
            "filename": "fake.gguf", "port": port, "wait_seconds": 10})
        assert r.status_code == 200, r.text
        assert r.json()["running"] is True and r.json()["health"] == "ok"
        assert r.json()["base_url"] == f"http://127.0.0.1:{port}/v1"

        # Detection now sees it as llama.cpp (fingerprint verified).
        monkeypatch.setattr(settings, "LLAMA_CPP_BASE_URL",
                            f"http://127.0.0.1:{port}/v1")
        r = client.get("/api/models/local-engines", headers=h)
        assert r.json()["engines"]["llama-cpp"]["reachable"] is True

        # Starting a different model while running is a 409, not a kill.
        other = tmp_path / "models" / "other.gguf"
        other.write_bytes(GGUF_BYTES)
        r = client.post("/api/models/llama-cpp/start", headers=h, json={
            "filename": "other.gguf", "port": port + 1})
        assert r.status_code == 409

        r = client.get("/api/models/llama-cpp/logs", headers=h)
        assert any("listening" in line for line in r.json()["logs"])

        r = client.post("/api/models/llama-cpp/stop", headers=h, json={})
        assert r.json()["stopped"] is True and r.json()["running"] is False
        r = client.post("/api/models/llama-cpp/stop", headers=h, json={})
        assert r.json()["stopped"] is False
    finally:
        le.LLAMA_SERVER.stop()
