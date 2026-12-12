"""P8-MISC-1: local engines C19 + CLI/extension C22 + verify C28 +
LSP/ghost/next-edit. Fake servers/binaries only; real engines,
ComfyUI/A1111/Jupyter/subscription CLIs unexercised (absent here)."""
from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _api_client(tmp_path, monkeypatch):
    import backend.models  # noqa: F401
    import backend.rag as rag_mod
    from backend import memory as memory_mod
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p8misc1.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setenv("CHROMA_DB_PATH", str(tmp_path / "chroma"))
    rag_mod._client = None
    rag_mod._collection = None
    memory_mod.reset_memory_for_testing()
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="misc1"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


HW2 = {"ram_gb": 64.0, "vram_gb": 12.0, "total_vram_gb": 24.0,
       "gpu_count": 2, "gpus": [], "backends": ["cuda"],
       "vram_status": "cuda"}


# ------------------------------------------------------------------- C19
def test_docker_engine_and_multi_gpu_fit_mark():
    from backend import local_engines as le
    ids = [s["id"] for s in le.ENGINE_SPECS]
    assert "docker-model-runner" in ids and len(ids) == 11
    mark = le.fit_mark("llama-3.1-70b-q4_k_m.gguf", 20_000_000_000, HW2)
    assert mark["mark"] == "fits_multi_gpu"
    assert "split across 2 GPUs" in mark["notice"]


def test_whatif_quant_options_backend_and_licence():
    from backend.model_fit import recommend, simulated_hardware
    hw = simulated_hardware(ram_gb=32, gpus=[
        {"name": "A", "vram_gb": 12}, {"name": "B", "vram_gb": 12}])
    assert hw["simulated"] and hw["total_vram_gb"] == 24.0
    rows = recommend(hw, use_case="chat")
    row = next(r for r in rows if r["id"] == "llama-3.1-8b")
    assert row["license"] == "Llama Community License"
    quants = {o["quant"]: o for o in row["quant_options"]}
    assert {"Q4_K", "AWQ-4bit", "GPTQ-4bit", "EXL2-4bpw"} <= set(quants)
    assert quants["AWQ-4bit"]["backend_ok"] is True  # CUDA simulated
    assert row["recommended_quant"] and row["fastest_quant"]
    assert row["offload_plan"]["total_layers"] == 32
    # No GPU: CUDA-only quants shown non-runnable with reason.
    cpu_rows = recommend(simulated_hardware(ram_gb=32), use_case="chat")
    cpu_row = next(r for r in cpu_rows if r["id"] == "llama-3.1-8b")
    awq = next(o for o in cpu_row["quant_options"]
               if o["quant"] == "AWQ-4bit")
    assert awq["backend_ok"] is False and "non-runnable" in awq["backend_note"]
    assert awq["fits"] is False


def test_cluster_fit_and_storage_plan():
    from backend import local_engines as le
    from backend.model_fit import CATALOGUE, cluster_fit
    entry = next(e for e in CATALOGUE if e["id"] == "llama-3.1-70b")
    plan = cluster_fit(entry, "Q4_K", [
        {"name": "a", "vram_gb": 40}, {"name": "b", "vram_gb": 40}])
    assert plan["fits"] and plan["bottleneck_machine"] in ("a", "b")
    assert any("interconnect" in w.lower() for w in plan["warnings"])
    small = cluster_fit(entry, "Q4_K", [{"name": "a", "vram_gb": 8}])
    assert not small["fits"]
    engines = {"ollama": {"label": "Ollama", "reachable": True, "models": [
        {"id": "llama3.1:8b", "size_bytes": 5_000_000_000},
        {"id": "mystery", "size_bytes": None}]},
        "lm-studio": {"label": "LM Studio", "reachable": True, "models": [
            {"id": "Llama-3.1-8B-Instruct-Q4_K_M.gguf",
             "size_bytes": 5_100_000_000}]}}
    storage = le.storage_plan(engines, [{"filename": "x.gguf",
                                         "size_bytes": 100}],
                              free_bytes=999)
    assert storage["unknown_size_models"] == 1
    assert storage["duplicate_bytes"] == 5_100_000_000
    assert storage["free_disk_bytes"] == 999


def test_hf_licence_from_card():
    from backend import local_engines as le
    payload = {"cardData": {"license": "apache-2.0"}, "siblings": [
        {"rfilename": "model-Q4_K_M.gguf", "size": 5_000_000_000}]}
    files = le.parse_hf_files(payload, HW2)
    assert files and files[0]["quant"] == "Q4_K"


def test_image_engines_fake_servers(monkeypatch):
    import httpx
    from backend.config import settings
    from backend.image_gen.engines import (A1111Engine, ComfyUIEngine,
                                           PromptControls,
                                           UnsupportedImageControl)
    png = base64.b64encode(b"\x89PNGfake").decode()
    seen = {}

    def handler(request):
        seen[request.url.path] = json.loads(request.content or b"{}") \
            if request.content else {}
        if request.url.path == "/sdapi/v1/txt2img":
            return httpx.Response(200, json={"images": [png]})
        if request.url.path == "/object_info/CheckpointLoaderSimple":
            return httpx.Response(200, json={"CheckpointLoaderSimple": {
                "input": {"required": {"ckpt_name": [["model.safetensors"]]}}}})
        if request.url.path == "/prompt":
            return httpx.Response(200, json={"prompt_id": "p1"})
        if request.url.path == "/history/p1":
            return httpx.Response(200, json={"p1": {"outputs": {
                "7": {"images": [{"filename": "sangam_1.png",
                                  "subfolder": "", "type": "output"}]}}}})
        if request.url.path == "/view":
            return httpx.Response(200, content=b"\x89PNGfake")
        return httpx.Response(404, json={})

    transport = httpx.MockTransport(handler)
    real_post, real_client = httpx.post, httpx.Client
    def fake_post(url, **kw):
        with real_client(transport=transport) as client:
            return client.post(url, **kw)
    monkeypatch.setattr(httpx, "post", fake_post)
    monkeypatch.setattr(httpx, "Client",
                        lambda **kw: real_client(transport=transport, **kw))
    monkeypatch.setattr(settings, "IMAGE_A1111_URL", "http://a1111.test")
    monkeypatch.setattr(settings, "IMAGE_COMFYUI_URL", "http://comfy.test")
    monkeypatch.setattr(settings, "IMAGE_COMFYUI_CHECKPOINT", None)

    a1111 = A1111Engine()
    assert a1111.is_available()
    images = a1111.generate("a cat", size="512x512",
                            controls=PromptControls(steps=10, seed=3))
    assert images and seen["/sdapi/v1/txt2img"]["steps"] == 10
    try:
        a1111.generate("x", controls=PromptControls(sharpness=2.0))
        raise AssertionError("unsupported control accepted")
    except UnsupportedImageControl:
        pass

    comfy = ComfyUIEngine()
    images = comfy.generate("a dog", controls=PromptControls(steps=5))
    assert images
    graph = seen["/prompt"]["prompt"]
    assert graph["1"]["inputs"]["ckpt_name"] == "model.safetensors"
    assert graph["5"]["inputs"]["steps"] == 5


# ------------------------------------------------------------------- C28
def test_search_depth_helpers():
    from backend.search_depth import (frontmatter_matches, fuzzy_matches,
                                      fuzzy_score, linked_ids,
                                      parse_frontmatter)
    assert fuzzy_score("knowledge base", "knowledge") > 0.9
    assert fuzzy_matches("knowledge", "knwldg")
    assert not fuzzy_matches("zebra", "knowledge")
    fields, body = parse_frontmatter(
        "---\ntype: decision\ntags: [alpha, beta]\nsource: chat1\n---\nBody")
    assert fields["type"] == "decision" and fields["tags"] == ["alpha", "beta"]
    assert body == "Body"
    assert frontmatter_matches(fields, note_type="decision", tag="beta")
    assert not frontmatter_matches(fields, tag="gamma")
    graph = {"nodes": [{"id": "chat:c1"}, {"id": "doc:d1"}],
             "edges": [{"from": "doc:d1", "to": "chat:c1", "type": "mentions"}]}
    assert "d1" in linked_ids(graph, "c1")


def test_deterministic_replay_and_cassette_freeze(tmp_path):
    import random
    from backend.cassette import Cassette, load_cassettes, save_cassette
    from backend.deterministic import (deterministic_replay,
                                       deterministic_sampling, is_frozen,
                                       now)
    with deterministic_replay("2026-01-02T03:04:05+00:00", seed=7) as clock:
        assert is_frozen()
        assert now().isoformat() == "2026-01-02T03:04:05+00:00"
        first = random.random()
    assert not is_frozen()
    with deterministic_replay("2026-01-02T03:04:05+00:00", seed=7):
        assert random.random() == first
    assert clock.frozen_at.year == 2026
    preset = deterministic_sampling(seed=42)
    assert preset["sampling"] == {"temperature": 0.0, "top_p": 1.0, "seed": 42}
    assert "anthropic" in preset["seed_ignored_by"]
    save_cassette(tmp_path, Cassette(
        name="x", request={"method": "GET", "url": "https://e.test/"},
        response={"status": 200, "body_text": "hi"},
        frozen_time="2026-01-02T03:04:05+00:00"))
    loaded = load_cassettes(tmp_path)
    assert loaded[0].frozen_time == "2026-01-02T03:04:05+00:00"


def test_telemetry_contract_conformance():
    from backend.contracts import (telemetry_json_schema,
                                   validate_telemetry_conformance)
    good = {"provider": "ollama", "model": "llama3.1", "latency_ms": 12.5,
            "input_tokens": 3, "output_tokens": 4}
    assert validate_telemetry_conformance(good)["conformant"]
    bad = validate_telemetry_conformance(
        {**good, "prompt": "secret text", "contract_version": "99"})
    assert not bad["conformant"]
    assert any("forbidden" in v for v in bad["violations"])
    assert telemetry_json_schema()["title"] == "TelemetryRecordV1"


def test_jupyter_message_shapes():
    from backend.jupyter_engine import collect_output, execute_request
    req = execute_request("print(1)", msg_id="m1")
    assert req["content"]["code"] == "print(1)"
    folded = collect_output([
        {"parent_header": {"msg_id": "m1"},
         "header": {"msg_type": "stream"}, "content": {"text": "1\n"}},
        {"parent_header": {"msg_id": "other"},
         "header": {"msg_type": "stream"}, "content": {"text": "no"}},
    ], "m1")
    assert folded["output"] == "1\n" and folded["error"] is None


# --------------------------------------------------------------- LSP/code
def test_lsp_lite(tmp_path):
    from backend import code_lsp
    (tmp_path / "a.py").write_text(
        '"""Mod."""\n\n\ndef greet(name, punct="!"):\n'
        '    """Say hi."""\n    return f"hi {name}{punct}"\n')
    (tmp_path / "b.py").write_text(
        "from a import greet\n\nprint(greet('Ada'))\n")
    (tmp_path / ".env").write_text("SECRET=<redacted>\n")
    defs = code_lsp.definitions(tmp_path, symbol="greet")
    assert defs["definitions"][0]["path"] == "a.py"
    refs = code_lsp.references(tmp_path, symbol="greet")
    assert len(refs["references"]) >= 3
    hover = code_lsp.hover(tmp_path, symbol="greet")
    assert "Say hi" in hover["hover"]["contents"]
    comp = code_lsp.completion(tmp_path, "b.py", prefix="gre")
    assert any(i["label"] == "greet" for i in comp["items"])
    syms = code_lsp.document_symbols(tmp_path, "a.py")
    assert syms["symbols"][0]["name"] == "greet"
    hints = code_lsp.inlay_hints(tmp_path, "b.py")
    assert hints["hints"] and hints["hints"][0]["label"] == "name:"
    diag = code_lsp.diagnostics(tmp_path, "a.py", text="def broken(:\n")
    assert diag["diagnostics"] and diag["diagnostics"][0]["severity"] == "error"
    try:
        code_lsp.document_symbols(tmp_path, ".env")
        raise AssertionError("secret read")
    except Exception:
        pass


def test_lsp_and_acp_stdio_shapes(tmp_path):
    (tmp_path / "a.py").write_text("def greet(name):\n    return name\n")
    sys.path.insert(0, str(_ROOT / "mainfiles"))
    from lsp_server import LspServer
    server = LspServer(tmp_path)
    init = server.handle({"jsonrpc": "2.0", "id": 1,
                          "method": "initialize", "params": {}})
    assert init["result"]["capabilities"]["definitionProvider"]
    uri = (tmp_path / "a.py").resolve().as_uri()
    defs = server.handle({"jsonrpc": "2.0", "id": 2,
                          "method": "textDocument/definition",
                          "params": {"textDocument": {"uri": uri},
                                     "position": {"line": 0,
                                                  "character": 5}}})
    assert defs["result"] and defs["result"][0]["uri"] == uri

    from acp_server import AcpServer
    emitted = []

    class FakeClient:
        def chat(self, prompt, messages=None):
            return {"text": f"echo:{prompt}", "model": "fake"}

    acp = AcpServer(FakeClient(), emitted.append)
    assert acp.handle({"id": 1, "method": "initialize"})["result"][
        "agentInfo"]["name"] == "sangam"
    session = acp.handle({"id": 2, "method": "session/new",
                          "params": {"cwd": str(tmp_path)}})["result"]
    done = acp.handle({"id": 3, "method": "session/prompt", "params": {
        "sessionId": session["sessionId"],
        "prompt": [{"type": "text", "text": "hello"}]}})
    assert done["result"]["stopReason"] == "end_turn"
    assert emitted[0]["method"] == "session/update"


def test_subscription_cli_fake_binary(tmp_path, monkeypatch):
    from backend import subscription_clis as sc
    fake = tmp_path / "claude"
    fake.write_text("#!/bin/sh\necho \"fake answer: $2\"\n")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    detected = {c["id"]: c for c in sc.detect_subscription_clis()}
    assert detected["claude"]["available"]
    result = sc.ask_subscription_cli("claude", "hello", cwd=tmp_path)
    assert "fake answer: hello" in result["output"]
    try:
        sc.ask_subscription_cli("nope", "hi")
        raise AssertionError("unknown cli accepted")
    except sc.SubscriptionCliError:
        pass


def test_mcp_identity_forwarding_opt_in():
    from backend.mcp.bridge import config_from_dict
    from backend.mcp.client import MCPClient
    plain = MCPClient(url="http://127.0.0.1:9/mcp")
    assert "X-Sangam-Client" not in plain.headers
    labelled = MCPClient(url="http://127.0.0.1:9/mcp",
                         forward_identity="my-editor")
    assert labelled.headers["X-Sangam-Client"] == "my-editor"
    cfg = config_from_dict({"name": "x", "url": "http://127.0.0.1:9",
                            "forward_identity": "my-editor"})
    assert cfg.forward_identity == "my-editor"


# ------------------------------------------------------------------- CLI
def test_cli_client_and_rpc(monkeypatch, tmp_path):
    import cli as cli_mod
    import sangam_client as sc

    class FakeResp:
        def __init__(self, payload):
            self.payload = payload

        def read(self):
            return json.dumps(self.payload).encode()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(req, timeout=30):
        url = req.full_url
        if url.endswith("/v1/chat/completions"):
            return FakeResp({"model": "auto", "usage": {"total_tokens": 3},
                             "choices": [{"message": {"content": "hi there"}}]})
        if url.endswith("/v1/models"):
            return FakeResp({"data": [{"id": "auto"}]})
        if url.endswith("/api/notify"):
            return FakeResp({"ok": True, "id": "n1"})
        if url.endswith("/api/system/doctor"):
            return FakeResp({"status": "ok", "checks": []})
        if url.endswith("/health"):
            return FakeResp({"status": "ok"})
        raise AssertionError(url)

    monkeypatch.setattr(sc.urllib.request, "urlopen", fake_urlopen)
    client = sc.SangamClient(base_url="http://sangam.test", token="pat-x")
    assert client.chat("hello")["text"] == "hi there"
    assert client.models()[0]["id"] == "auto"
    assert client.notify("done")["ok"]
    assert client.gate(("health", "doctor", "models"))["ok"]

    session = tmp_path / "session.json"
    assert cli_mod.main(["chat", "hello", "--json",
                         "--save-session", "--session", str(session)]) == 0
    assert json.loads(session.read_text())["messages"][1]["content"] == "hi there"
    assert cli_mod.main(["gate", "--checks", "health,doctor"]) == 0
    assert cli_mod.main(["doctor", "--live", "--json"]) == 0

    monkeypatch.setattr(sys, "stdin", io.StringIO(
        '{"id": 1, "method": "chat", "params": {"prompt": "hi"}}\n'
        '{"id": 2, "method": "nope"}\n'))
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)
    assert cli_mod.main(["rpc"]) == 0
    lines = [json.loads(row) for row in out.getvalue().splitlines()]
    assert lines[0]["result"]["text"] == "hi there"
    assert "error" in lines[1]


# ------------------------------------------------------------------ routes
def test_routes_whatif_batch_lsp_ghost_search_admin(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)

    whatif = client.post("/api/models/what-if", headers=headers, json={
        "ram_gb": 32, "gpus": [{"name": "A", "vram_gb": 24}]})
    assert whatif.status_code == 200, whatif.text
    assert whatif.json()["simulated"] is True
    assert whatif.json()["recommendations"][0]["license"]

    cluster = client.post("/api/models/cluster-fit", headers=headers, json={
        "model_id": "llama-3.1-8b", "quant": "Q4_K",
        "machines": [{"name": "a", "vram_gb": 24}]})
    assert cluster.status_code == 200 and cluster.json()["fits"]

    batch = client.post("/api/models/batch-inference", headers=headers, json={
        "model_id": "mock::smoke-test", "prompts": ["one", "two"],
        "allow_remote": True, "seed": 1})
    assert batch.status_code == 200, batch.text
    assert batch.json()["succeeded"] == 2
    assert len(batch.json()["jsonl"].splitlines()) == 2
    refused = client.post("/api/models/batch-inference", headers=headers,
                          json={"model_id": "mock::smoke-test",
                                "prompts": ["one"]})
    assert refused.status_code == 422  # remote needs explicit allow

    admin = client.get("/api/chat/code-execution/admin", headers=headers)
    assert admin.status_code == 200
    engines = {e["id"]: e for e in admin.json()["engines"]}
    assert engines["sandbox"]["available"]
    assert engines["pyodide"]["available"] is False
    run = client.post("/api/chat/code-run", headers=headers,
                      json={"code": "print(6 * 7)"})
    assert run.status_code == 200, run.text
    assert "42" in run.json()["output"] and run.json()["engine"] == "sandbox"
    jupyter = client.post("/api/chat/code-run", headers=headers,
                          json={"code": "print(1)", "engine": "jupyter"})
    assert jupyter.status_code == 503  # unconfigured, honest

    contract = client.get("/api/telemetry/contract", headers=headers)
    assert contract.status_code == 200
    assert contract.json()["contract_version"] == "1"
    conformance = client.post("/api/telemetry/conformance", headers=headers,
                              json={"payload": {"provider": "x",
                                                "latency_ms": 1,
                                                "prompt": "no"}})
    assert conformance.json()["conformant"] is False

    image_admin = client.get("/api/image/admin", headers=headers)
    assert image_admin.status_code == 200
    names = {e["name"] for e in image_admin.json()["engines"]}
    assert {"openai", "comfyui", "a1111"} <= names

    ghost = client.post("/api/code-agent/ghost-text", headers=headers, json={
        "path": "a.py", "prefix": "def greet(name):\n    return ",
        "model": "mock::smoke-test"})
    assert ghost.status_code == 200, ghost.text
    assert ghost.json()["insertion"]
    nxt = client.post("/api/code-agent/next-edit", headers=headers, json={
        "path": "a.py", "content": "x = 1\ny = 2\n",
        "model": "mock::smoke-test"})
    assert nxt.status_code == 200
    assert nxt.json()["suggestion"] is None  # mock gives no verifiable edit
    assert nxt.json()["abstain_reason"]

    grounded = client.post("/api/knowledge/grounded-answer", headers=headers,
                           json={"question": "What is in my sources?"})
    assert grounded.status_code == 200, grounded.text
    assert grounded.json()["abstained"] is True  # no sources indexed

    search = client.get("/api/knowledge/search",
                        params={"q": "knwldg", "fuzzy": "true"},
                        headers=headers)
    assert search.status_code == 200 and search.json()["fuzzy"] is True

    mcp = client.post("/mcp/analytics", headers=headers, json={
        "jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert mcp.status_code == 200, mcp.text
    tool_names = {t["name"] for t in mcp.json()["result"]["tools"]}
    assert tool_names == {"usage_summary", "budget_status",
                          "telemetry_totals"}
    call = client.post("/mcp/analytics", headers=headers, json={
        "jsonrpc": "2.0", "id": 2, "method": "tools/call",
        "params": {"name": "telemetry_totals", "arguments": {}}})
    assert call.json()["result"]["isError"] is False

    subs = client.get("/api/system/subscription-clis", headers=headers)
    assert subs.status_code == 200
    # P8-CODE-2 widened external CLI breadth.
    assert {c["id"] for c in subs.json()["clis"]} == {
        "claude", "codex", "gemini", "aider", "goose", "opencode",
        "qwen", "copilot"}
    unconfirmed = client.post(
        "/api/system/subscription-clis/claude/ask", headers=headers,
        json={"prompt": "hi"})
    assert unconfirmed.status_code == 422
