"""Refine lane C pins: Settings one place, provider/model clarity,
honest labels, mandatory *, save reliability (owner order 2026-12-26).

Reproduced at base: provider filter chips scrolled sideways with no
scrollbar (Ollama could hide off-edge); the workspace picker had no
provider choice; the catalogue was one capability-soup line with raw
provider ids and no way to select a model; saving a provider key
claimed "ready to use" without testing it; a failed key load showed
every provider "Not connected"; the Smart gateway duplicated in
Provider API keys (fallback) beside its Gateway home; Ollama was
absent from Keys; pinned models did not sort first in the main
picker and the note pointed at a pin button chat does not have; a
saved-but-unlisted default model silently showed "Last used"; a
settings change inside the 800ms save debounce was lost on close.
"""
import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, patch

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
MODELS = (FE / "js/features/models/models.js").read_text(encoding="utf-8")
CATALOG = (FE / "js/features/models/catalog.js").read_text(encoding="utf-8")
SECTIONS = (FE / "js/features/settings/sections.js").read_text(encoding="utf-8")
PAGE = (FE / "js/features/settings/settings_page.js").read_text(encoding="utf-8")
PREFS = (FE / "js/features/settings/preferences_section.js").read_text(
    encoding="utf-8")
STORE = (FE / "js/shared/settings_store.js").read_text(encoding="utf-8")
CSS = (FE / "css/style.css").read_text(encoding="utf-8")
INDEX = (FE / "index.html").read_text(encoding="utf-8")
ROUTES = (FE / "js/features/routing/routes.js").read_text(encoding="utf-8")


def test_provider_chips_wrap_instead_of_hiding_sideways():
    assert "flex-wrap:wrap" in SURFACES.split(".model-provider-filters{")[1][:200]
    assert "overflow-y:auto" in SURFACES.split(".model-provider-filters{")[1][:300]
    # The connect path sits below the list, never hidden by it.
    assert 'id="modelConnectProvider"' in INDEX
    assert "Missing a provider? Cloud needs a key; Ollama needs no key." in INDEX
    assert "showToolSection('settings', 'provider-keys')" in MODELS
    assert "'Ollama · on this computer'" in MODELS


def test_workspace_picker_has_provider_choice():
    assert "data-model-provider-select" in MODELS
    assert "providerFilter: providerSelect?.value || 'all'" in MODELS


def test_catalogue_plain_first_details_deeper_and_selectable():
    assert "Can: ${flags.join(', ')}." in CATALOG
    assert "Details: ${facts.join(' · ')}" in CATALOG
    assert "'see images'" in CATALOG and "'think step by step'" in CATALOG
    assert "Use this model" in CATALOG and "Selected for chat" in CATALOG
    assert "listed model" in CATALOG  # listed != proven available
    assert "not proven ready" in CATALOG
    # Provider select shows names, not raw ids.
    assert "getProviderInfo(id).label, id" in CATALOG


def test_provider_keys_honest_and_one_place():
    assert "is ready to use" not in SECTIONS
    assert "key saved — not tested yet" in SECTIONS
    # RL-B: ten optional alternatives must not look mandatory.
    assert "Could not check for a saved key" in SECTIONS
    assert "No key yet (optional)" in SECTIONS
    assert "Needs a key *" not in SECTIONS
    assert "No key needed — free models on this computer, when Ollama is running" in SECTIONS
    assert "Azure OpenAI also needs its endpoint" in SECTIONS
    # Gateway fallback duplicate gone; one provider is enough and
    # the rest can stay empty (RL-B), with a get-a-key link each.
    assert ".filter(([pid]) => pid !== 'gateway')" in SECTIONS
    assert "one provider is enough to start, and the rest can stay empty" in SECTIONS
    assert "https://console.groq.com/keys" in SECTIONS
    # Gateway: both-needed honesty, presets are address fillers.
    assert "* Both are needed before the gateway can answer" in SECTIONS
    assert "Fill in address:" in SECTIONS


def test_search_finds_one_place_for_model_terms():
    assert "Ollama — no key needed" in PAGE
    assert "Ollama and local models" in PAGE
    # 'api key' names the Provider API keys section itself.
    assert "namedSection(section) ? 1 : 0" in PAGE
    # Export/import your data no longer duplicate Export/Import settings.
    assert "'export your data download my data export chats export conversations export history download chats backup chats', true" in PAGE
    assert "'import your data restore my data import chats import conversations restore chats bring back chats chatgpt claude gemini migrate transfer another app', true" in PAGE
    # Security no longer floods gateway/openai searches.
    assert "your sangam key gateway base url openai" not in PAGE


def test_model_boxes_offer_connected_models():
    assert "['systemModel', 'defaultImageModel'].includes(def.key)" in PAGE
    assert "Leave empty to use the chat model — or pick one" in PAGE
    assert "document.createElement('datalist')" in PAGE


def test_default_and_pinned_models_truthful():
    assert "Unavailable: ${escapeHtml(savedDefault)}" in PREFS
    assert "Default model saved" not in PREFS
    assert "Pin from the model list in chat" not in PREFS
    assert "data-pin-search" in PREFS  # any model can be pinned
    # Pinned sort first in the main picker, as the note promises.
    assert "pinned.includes(b.id) ? 1 : 0" in MODELS


def test_mandatory_fields_carry_asterisk():
    for text in ("Keywords * (comma-separated)", "Combo name *",
                 "Alias * (e.g. fast)", "Task name *"):
        assert text in ROUTES


def test_settings_save_flushes_on_hide_and_close():
    assert "function flushSettingsSave()" in STORE
    assert "window.addEventListener('pagehide', flushSettingsSave)" in STORE
    assert "document.visibilityState === 'hidden'" in STORE
    assert "keepalive" in STORE
    # A mid-fetch edit must not adopt the server revision base.
    refresh = STORE[STORE.index("export async function refreshSettingsFromServer"):]
    assert refresh.index("revision !== savedRevision") < refresh.index(
        "settingsRevision = data.revision")


def test_azure_is_probed_like_every_key_provider():
    from backend import providers

    providers._ensure_initialized()

    async def run():
        with patch(
            "backend.providers.model_discovery._ollama_reachable",
            new_callable=AsyncMock, return_value=False,
        ), patch.object(
            providers, "_provider_reachable",
            new_callable=AsyncMock, return_value=True,
        ):
            return await providers._probe_provider_status(
                {"azure": "test-key"})

    result = asyncio.run(run())
    assert result == [
        {"id": "azure", "label": "Azure OpenAI", "state": "online"}]
