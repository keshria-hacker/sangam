"""Round L lane B: model + voice honesty.

Reproduced in real Chromium (desktop + 390px, fresh beginner,
no model / mock model, Ollama absent) before fixing:

1. Auto picker rows claimed "Can: reasoning, tool calling,
   structured output, documents, citations" with only a test
   model connected — capability claims were hard-coded.
2. Serve & test with Ollama absent said "Sangam is not ready for
   that yet. Try again in a moment." — retrying could never fix
   a missing install/model. Download guidance assumed Ollama
   was already installed (`ollama serve`).
3. Keys settings marked all ten providers "Needs a key *" with
   aria-required, though one provider is enough, and offered no
   way to get a key.
4. Connection check printed "Sangam v?", "Ollama: Not checked
   here" and a Disk-space "Not checked" row, and doctor fixes
   pointed at a non-existent "Settings > Providers".
5. Browser voice typing/read-aloud switches showed OFF while
   dictation and read-aloud worked anyway; wake-word help said
   "release to send" though dictation lands editable.
6. A local model marked "does not fit" downloaded on one click
   with no warning.
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "mainfiles/frontend/js"


def read(rel: str) -> str:
    return (JS / rel).read_text(encoding="utf-8")


def _cand(model_id, provider="ollama", **caps):
    return {"id": model_id, "provider_id": provider,
            "capabilities": caps}


def test_auto_claims_follow_connected_models():
    from backend.auto_routing import auto_model_entries

    small = [_cand("ollama::tiny", tools=True)]
    for entry in auto_model_entries(small):
        caps = entry["capabilities"]
        assert caps["tools"] is True
        # Nothing connected can do these — never claim them.
        assert caps["reasoning"] is False
        assert caps["documents"] is False
        assert caps["citations"] is False
        assert caps["structured_output"] is False
        assert caps["reasoning_efforts"] == []
    # No candidates: no claims at all.
    for entry in auto_model_entries():
        assert not any(entry["capabilities"][f] for f in
                       ("tools", "reasoning", "documents", "citations",
                        "structured_output", "chat_image_input"))
    strong = small + [_cand(
        "prov::big", provider="openai", reasoning=True,
        reasoning_efforts=["low", "high"], documents=True,
        citations=True, structured_output=True)]
    by_id = {e["id"]: e["capabilities"]
             for e in auto_model_entries(strong)}
    assert by_id["auto"]["reasoning"] is True
    assert by_id["auto"]["reasoning_efforts"] == ["low", "high"]
    assert by_id["auto"]["documents"] is True
    # Thrifty is free/local only: the paid model's abilities must
    # not decorate it.
    assert by_id["auto/thrifty"]["reasoning"] is False
    assert by_id["auto/thrifty"]["documents"] is False
    assert by_id["auto/thrifty"]["tools"] is True


def test_combo_and_alias_claims_follow_their_models():
    from backend.auto_routing import virtual_model_entries

    candidates = [
        _cand("ollama::tiny", tools=True),
        _cand("prov::big", provider="openai", tools=True,
              reasoning=True, reasoning_efforts=["medium"]),
    ]
    combos = [{"name": "mixed", "strategy": "priority",
               "steps": ["ollama::tiny", "prov::big"]},
              {"name": "strong", "strategy": "priority",
               "steps": ["prov::big"]}]
    aliases = {"small": "ollama::tiny", "big": "prov::big"}
    entries = {e["id"]: e["capabilities"] for e in
               virtual_model_entries(combos, aliases, candidates)}
    # A combo may land on the tiny step: no reasoning promise.
    assert entries["combo:mixed"]["reasoning"] is False
    assert entries["combo:mixed"]["tools"] is True
    assert entries["combo:strong"]["reasoning"] is True
    assert entries["combo:strong"]["reasoning_efforts"] == ["medium"]
    assert entries["small"]["reasoning"] is False
    assert entries["big"]["reasoning"] is True


def test_ollama_absent_guidance_names_the_free_install():
    from backend.api_routes.fit_routes import OLLAMA_UNREACHABLE

    assert "ollama.com/download" in OLLAMA_UNREACHABLE
    assert "ollama serve" in OLLAMA_UNREACHABLE
    # Short enough for the authored-503 plain-message path.
    assert len(OLLAMA_UNREACHABLE) <= 320
    setup = read("features/setup/setup.js")
    assert "ollama.com/download" in setup
    assert "free starter key" in setup
    fit = read("features/create/fit.js")
    assert "ollama.com/download" in fit


def test_serve_and_test_verdicts_are_plain():
    src = (ROOT / "mainfiles/backend/api_routes/fit_routes.py").read_text(
        encoding="utf-8")
    assert "That model is not downloaded in Ollama yet" in src
    assert "detail=OLLAMA_UNREACHABLE" in src


def test_doctor_fixes_point_at_real_settings_places():
    src = (ROOT / "mainfiles/backend/doctor.py").read_text(encoding="utf-8")
    assert "Settings > Providers" not in src
    assert "Models and providers" in src
    assert "tts+stt engine" not in src
    assert '"Speaking and listening"' in src


def test_keys_are_optional_with_get_a_key_links():
    sections = read("features/settings/sections.js")
    assert "No key yet (optional)" in sections
    assert "Needs a key *" not in sections
    assert "one provider is enough to start, and the rest can stay empty" \
        in sections
    assert "https://console.groq.com/keys" in sections
    assert "Get ${" in sections and "key</a>" in sections


def test_connection_check_checks_what_it_claims():
    home = read("features/home/home.js")
    assert "health.version || '?'" not in home
    assert "apiFetch('/version')" in home
    assert "Not checked here" not in home
    assert "ollama.com/download" in home
    assert "Add a key or local model" in home


def test_browser_voice_switches_tell_the_truth():
    schema = read("shared/settings_schema.js")
    assert "browserVoiceInput" in schema and "default: true" in schema
    core = read("shared/settings_core.js")
    assert '["browserVoiceInput","boolean",true,[]]' in core
    assert '["browserVoiceOutput","boolean",true,[]]' in core
    voice = read("features/voice/voice.js")
    assert "getSetting('browserVoiceInput') !== false" in voice
    assert "getSetting('browserVoiceOutput') !== false" in voice
    # Dictation lands editable; help must not promise sending.
    assert "release to send" not in voice
    assert "editable, and nothing sends until you press Send" in voice
    assert "Text-to-speech:" not in voice
    assert "VOICE_OPENAI_BASE_URL" not in voice
    controller = read("features/voice/controller.js")
    assert "Browser voice typing is off" in controller
    assert "Browser read-aloud is off" in controller


def test_does_not_fit_download_asks_first():
    fit = read("features/create/fit.js")
    assert "does not fit this computer" in fit
    assert "Download anyway" in fit
    assert "data-cookbook-fits" in fit
