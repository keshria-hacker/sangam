"""Phase 3 P3-19 (model advisor) tests.

Covers: GPU inventory detection (nvidia-smi name+VRAM, rocm-smi,
lspci names-only, honest unknown when no GPU tool answers); catalogue
matching for provider models (exact / size / none); provider-model
scoring — a fitting local model ranks above a non-fitting one, cloud
models are marked remote with no weighted score, unknown-size local
models get fits=None; measured benchmarks replace the estimate in
provider scoring; GET /models/recommend parity with POST; the
providers endpoint reports Ollama honestly unreachable on this
machine; benchmark 503s honestly with no model; advisory-only proof —
POST /routing/select output is identical before and after advisor
calls.
"""
from __future__ import annotations

import asyncio
import os
import shutil
import sys
from pathlib import Path
from unittest.mock import AsyncMock

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend import llm, model_fit  # noqa: E402
from backend.api_routes import fit_routes  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.ratelimit_redis import reset_rate_limit_store_for_testing  # noqa: E402
from backend.schemas import ModelInfo  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


def _api_client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/p319.db")
    reset_engine_for_testing()
    reset_rate_limit_store_for_testing()
    fit_routes._HW_CACHE["value"] = None

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


@pytest.fixture
def client(tmp_path, monkeypatch):
    return _api_client(tmp_path, monkeypatch)


def _auth_headers(client):
    creds = {"username": "p319_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


class _FakeRun:
    def __init__(self, stdout):
        self.stdout = stdout


def _which_map(mapping):
    def _which(name):
        return mapping.get(name)
    return _which


# ------------------------------------------------------- GPU detection

def test_nvidia_gpus_report_names_and_vram(monkeypatch):
    monkeypatch.setattr(shutil, "which", _which_map({"nvidia-smi": "/usr/bin/nvidia-smi"}))

    def runner(*_a, **_k):
        return _FakeRun("NVIDIA GeForce RTX 4090, 24576\nNVIDIA GeForce RTX 3090, 24576\n")

    gpus = model_fit._nvidia_gpus(runner=runner)
    assert len(gpus) == 2
    assert gpus[0] == {"name": "NVIDIA GeForce RTX 4090", "vram_gb": 24.0, "backend": "cuda"}
    status, gb = model_fit._vram_gb(runner=runner)
    assert (status, gb) == ("nvidia", 24.0)


def test_nvidia_bare_number_output_still_works(monkeypatch):
    """Batch 7 shape (memory-only query) is not broken by the rename."""
    monkeypatch.setattr(shutil, "which", _which_map({"nvidia-smi": "/usr/bin/nvidia-smi"}))
    status, gb = model_fit._vram_gb(runner=lambda *_a, **_k: _FakeRun("24576\n"))
    assert (status, gb) == ("nvidia", 24.0)


def test_rocm_gpus_report_vram_and_card_model(monkeypatch):
    monkeypatch.setattr(shutil, "which", _which_map({"rocm-smi": "/usr/bin/rocm-smi"}))

    def runner(args, **_k):
        if "--showproductname" in args:
            return _FakeRun("Card model: AMD Radeon RX 7900 XTX\n")
        return _FakeRun("GPU[0]: VRAM Total Memory (B): 25769803776\n")

    gpus = model_fit._rocm_gpus(runner=runner)
    assert len(gpus) == 1
    assert gpus[0]["name"] == "AMD Radeon RX 7900 XTX"
    assert gpus[0]["vram_gb"] == pytest.approx(25.77, abs=0.01)
    assert gpus[0]["backend"] == "rocm"


def test_rocm_without_vram_figure_reports_no_gpu(monkeypatch):
    monkeypatch.setattr(shutil, "which", _which_map({"rocm-smi": "/usr/bin/rocm-smi"}))
    gpus = model_fit._rocm_gpus(runner=lambda *_a, **_k: _FakeRun("no memory info here\n"))
    assert gpus == []


def test_lspci_names_only_fallback(monkeypatch):
    monkeypatch.setattr(shutil, "which", _which_map({"lspci": "/usr/bin/lspci"}))
    out = ("00:02.0 VGA compatible controller: Intel Corporation UHD Graphics 630\n"
           "01:00.0 Audio device: Intel Corporation Cannon Lake PCH cAVS\n")
    gpus = model_fit._detect_gpus(runner=lambda *_a, **_k: _FakeRun(out))
    assert len(gpus) == 1
    assert gpus[0]["name"] == "Intel Corporation UHD Graphics 630"
    assert gpus[0]["vram_gb"] is None  # names only — no VRAM invented


def test_hardware_honest_unknown_on_this_machine(monkeypatch):
    """This container has no GPU tool: gpus/backends are empty lists
    and VRAM stays unknown — the honest answer, not a guess."""
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    hw = model_fit.detect_hardware()
    assert hw["vram_gb"] is None
    assert hw["vram_status"] == "unknown"
    assert hw["gpus"] == []
    assert hw["backends"] == []
    assert isinstance(hw["cpu_count"], int) and hw["cpu_count"] >= 1
    assert hw["ram_gb"] is None or hw["ram_gb"] > 0


def test_hardware_carries_gpu_inventory(monkeypatch):
    monkeypatch.setattr(shutil, "which", _which_map({"nvidia-smi": "/usr/bin/nvidia-smi"}))
    hw = model_fit.detect_hardware(
        runner=lambda *_a, **_k: _FakeRun("NVIDIA GeForce RTX 4090, 24576\n"))
    assert hw["gpus"][0]["name"] == "NVIDIA GeForce RTX 4090"
    assert hw["gpus"][0]["vram_gb"] == 24.0
    assert hw["backends"] == ["cuda"]
    assert hw["vram_gb"] == 24.0


# --------------------------------------------------- catalogue matching

def test_match_exact_normalises_provider_prefix_and_tag():
    entry, kind = model_fit.match_catalogue_entry("ollama::ollama/llama3.1:8b")
    assert kind == "exact" and entry["id"] == "llama-3.1-8b"


def test_match_size_falls_back_to_parameter_count():
    entry, kind = model_fit.match_catalogue_entry("ollama::ollama/some-custom-model:70b")
    assert kind == "size" and entry["id"] == "llama-3.1-70b"


def test_match_none_for_cloud_model_names():
    entry, kind = model_fit.match_catalogue_entry("gpt-4o")
    assert (entry, kind) == (None, "none")


# ---------------------------------------------------- provider scoring

_HW_16GB = {"ram_gb": 16.0, "vram_gb": None}


def _provider_models():
    return [
        {"id": "ollama::ollama/llama3.2:1b", "name": "llama3.2:1b", "provider": "ollama",
         "provider_label": "Ollama", "context_window": 131072,
         "input_price_per_token_usd": None, "output_price_per_token_usd": None},
        {"id": "ollama::ollama/llama3.1:70b", "name": "llama3.1:70b", "provider": "ollama",
         "provider_label": "Ollama", "context_window": 131072,
         "input_price_per_token_usd": None, "output_price_per_token_usd": None},
        {"id": "openai::gpt-4o", "name": "gpt-4o", "provider": "openai",
         "provider_label": "OpenAI", "context_window": 128000,
         "input_price_per_token_usd": 0.0000025, "output_price_per_token_usd": 0.00001},
        {"id": "ollama::ollama/mystery-xyz", "name": "mystery-xyz", "provider": "ollama",
         "provider_label": "Ollama", "context_window": None,
         "input_price_per_token_usd": None, "output_price_per_token_usd": None},
    ]


def test_provider_scoring_fitting_above_non_fitting_remote_unscored():
    rows = model_fit.score_provider_models(_HW_16GB, _provider_models())
    by_id = {r["id"]: r for r in rows}
    small = by_id["ollama::ollama/llama3.2:1b"]
    big = by_id["ollama::ollama/llama3.1:70b"]
    cloud = by_id["openai::gpt-4o"]
    unknown = by_id["ollama::ollama/mystery-xyz"]
    # Non-vacuity: the model that does NOT fit ranks below one that does.
    assert small["fits"] is True and big["fits"] is False
    assert rows.index(small) < rows.index(big)
    assert small["weighted_score"] > big["weighted_score"]
    assert small["match_type"] == "exact" and small["catalogue_id"] == "llama-3.2-1b"
    assert set(small["dimensions"]) == {"quality", "speed", "fit", "context"}
    # Cloud: remote, no local fit verdict, no invented weighted score.
    assert cloud["fits"] == "remote"
    assert cloud["weighted_score"] is None and cloud["dimensions"] is None
    assert cloud["fits_label"].startswith("Runs on OpenAI hardware")
    assert cloud["input_price_per_token_usd"] == 0.0000025
    # Unknown-size local: honest fits=None, never a guessed verdict.
    assert unknown["fits"] is None and unknown["match_type"] == "none"
    assert "cannot be estimated" in unknown["fits_label"]
    # Remote rows sort after local rows.
    assert rows.index(cloud) > rows.index(big)


def test_provider_scoring_measured_benchmark_replaces_estimate():
    rows = model_fit.score_provider_models(
        _HW_16GB, _provider_models(), benchmarks={"llama-3.2-1b": 42.0})
    small = next(r for r in rows if r["id"] == "ollama::ollama/llama3.2:1b")
    assert small["speed_source"] == "measured"
    assert small["measured_tok_s"] == 42.0


def test_provider_scoring_implausible_measurement_ignored():
    rows = model_fit.score_provider_models(
        _HW_16GB, _provider_models(), benchmarks={"llama-3.2-1b": 99999.0})
    small = next(r for r in rows if r["id"] == "ollama::ollama/llama3.2:1b")
    assert small["speed_source"] == "estimated"
    assert small["measured_tok_s"] is None


# ------------------------------------------------------------ API routes

@pytest.mark.parametrize("gpus,status,vram", [
    ([], "unknown", None),
    ([{"name": "Display adapter", "backend": "unknown", "vram_gb": None}], "unknown", None),
    ([{"name": "Discrete GPU", "backend": "cuda", "vram_gb": 12.0}], "nvidia", 12.0),
])
def test_hardware_api_carries_gpu_inventory(client, monkeypatch, gpus, status, vram):
    # GitHub runners can expose a display adapter even without a VRAM probe.
    # Control discovery while exercising the real hardware summary and route.
    monkeypatch.setattr(model_fit.platform, "system", lambda: "Linux")
    monkeypatch.setattr(model_fit, "_detect_gpus", lambda runner: gpus)
    monkeypatch.setattr(fit_routes, "_HW_CACHE", {"value": None, "at": 0})
    h = _auth_headers(client)
    r = client.get("/api/models/hardware", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["gpus"] == gpus
    assert body["backends"] == sorted({gpu["backend"] for gpu in gpus})
    assert body["vram_status"] == status
    assert body["vram_gb"] == vram


def test_get_recommend_matches_post(client):
    h = _auth_headers(client)
    post = client.post("/api/models/recommend", json={"use_case": "chat"}, headers=h)
    get = client.get("/api/models/recommend?use_case=chat", headers=h)
    assert post.status_code == 200 and get.status_code == 200, (post.text, get.text)
    assert get.json()["recommendations"] == post.json()["recommendations"]
    assert get.json()["measured_from_benchmarks"] == post.json()["measured_from_benchmarks"]


def _model_info(**kw):
    base = {"id": "x", "name": "x", "provider": "openai", "litellm_id": "x",
            "provider_label": None, "context_window": None,
            "input_price_per_token_usd": None, "output_price_per_token_usd": None,
            "capabilities": None}
    base.update(kw)
    return ModelInfo(**base)


def test_advisor_providers_scores_live_models(client, monkeypatch):
    h = _auth_headers(client)
    fake_models = [
        _model_info(id="ollama::ollama/llama3.2:1b", name="llama3.2:1b",
                    provider="ollama", provider_label="Ollama", litellm_id="ollama/llama3.2:1b",
                    context_window=131072),
        _model_info(id="ollama::ollama/llama3.1:70b", name="llama3.1:70b",
                    provider="ollama", provider_label="Ollama", litellm_id="ollama/llama3.1:70b",
                    context_window=131072),
        _model_info(id="openai::gpt-4o", name="gpt-4o", provider="openai",
                    provider_label="OpenAI", litellm_id="gpt-4o", context_window=128000,
                    input_price_per_token_usd=0.0000025, output_price_per_token_usd=0.00001),
        _model_info(id="ollama::ollama/mystery-xyz", name="mystery-xyz",
                    provider="ollama", provider_label="Ollama", litellm_id="ollama/mystery-xyz"),
    ]
    monkeypatch.setattr(llm, "list_models", AsyncMock(return_value=fake_models))
    r = client.get("/api/models/advisor/providers", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    rows = body["models"]
    assert len(rows) == 4
    by_id = {row["id"]: row for row in rows}
    # On this ~7 GB machine the 1B fits and the 70B does not.
    assert by_id["ollama::ollama/llama3.2:1b"]["fits"] is True
    assert by_id["ollama::ollama/llama3.1:70b"]["fits"] is False
    assert rows.index(by_id["ollama::ollama/llama3.2:1b"]) < rows.index(by_id["ollama::ollama/llama3.1:70b"])
    assert by_id["openai::gpt-4o"]["fits"] == "remote"
    assert by_id["openai::gpt-4o"]["weighted_score"] is None
    assert by_id["ollama::ollama/mystery-xyz"]["fits"] is None
    # Ollama is not running on this machine: honestly unreachable.
    assert body["local_providers"]["ollama"]["reachable"] is False


def test_advisor_providers_empty_when_nothing_linked(client):
    h = _auth_headers(client)
    r = client.get("/api/models/advisor/providers", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["models"] == []
    assert body["local_providers"]["ollama"]["reachable"] is False


def test_benchmark_honestly_unavailable_with_no_model(client, monkeypatch):
    h = _auth_headers(client)

    async def _no_model(db):
        return None

    monkeypatch.setattr(fit_routes.llm, "default_model_id", _no_model)
    r = client.post("/api/models/benchmark", json={}, headers=h)
    assert r.status_code == 503, r.text
    assert "No model is configured" in r.json()["detail"]


def test_advisor_is_advisory_only_routing_unchanged(client):
    """POST /routing/select returns byte-identical output before and
    after advisor calls — the advisor never changes routing."""
    h = _auth_headers(client)
    candidates = [
        {"id": "a-model", "litellm_id": "fixture::a",
         "input_price_per_token_usd": 0.000001, "output_price_per_token_usd": 0.000002,
         "context_window": 64000, "capabilities": {"chat_image_input": False}},
        {"id": "b-model", "litellm_id": "fixture::b",
         "input_price_per_token_usd": 0.000001, "output_price_per_token_usd": 0.000002,
         "context_window": 64000, "capabilities": {"chat_image_input": True}},
    ]
    payload = {"candidates": candidates, "required_capabilities": ["chat_image_input"]}
    before = client.post("/api/routing/select", json=payload, headers=h)
    assert before.status_code == 200, before.text
    # Exercise the whole advisor surface.
    assert client.get("/api/models/hardware", headers=h).status_code == 200
    assert client.post("/api/models/recommend", json={"use_case": "chat"}, headers=h).status_code == 200
    assert client.get("/api/models/recommend?use_case=chat", headers=h).status_code == 200
    assert client.get("/api/models/advisor/providers", headers=h).status_code == 200
    after = client.post("/api/routing/select", json=payload, headers=h)
    assert after.status_code == 200, after.text
    assert after.json() == before.json()
