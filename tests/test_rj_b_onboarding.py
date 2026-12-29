"""Round J lane B: onboarding first 5 minutes, model-setup beginner
path, login focus typing loss. Measured in real Chromium (desktop +
390px) against a fresh no-model backend; these pins keep the fixes.

Defects reproduced before fixing:
- Back to welcome -> Begin focused the filled username, so password
  characters landed in the username.
- A failed sign-in focused the password without selecting it, so
  retyping appended to the wrong password (11 -> 22 chars).
- Register/reset only checked password length in the browser, then
  the server rejected missing uppercase/lowercase/digit one by one.
- The submit button disabled itself while signing in, dropping
  keyboard focus to <body>; typing in that window was lost.
- First-run setup waited behind chat/models/palette boot and two
  serial probes, appearing 12-21 s after sign-up on this machine.
- Setup Back threw away the chosen provider and pasted key.
- "Check Ollama" said "reachable but has no models" even with
  Ollama not running (empty list cannot tell the difference).
- "Connect a provider" / "Add a key or local model" landed on the
  model catalogue (with "No models match that search." and no
  search typed) instead of the keys a beginner needs.
"""
import asyncio
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "mainfiles" / "frontend" / "js"


def _read(rel):
    return (JS / rel).read_text(encoding="utf-8")


def test_welcome_return_restores_field_being_typed_in():
    welcome = _read("features/auth/welcome.js")
    assert "let lastAuthField = null;" in welcome
    assert "signinStage?.addEventListener('focusin'" in welcome
    assert "lastAuthField && !lastAuthField.disabled ? lastAuthField" in welcome
    # Caret back at the end of the restored field, not a selection
    # the next keystroke would replace.
    assert "setSelectionRange(target.value.length, target.value.length)" in welcome


def test_auth_error_selects_field_so_retyping_replaces():
    auth = _read("features/auth/auth.js")
    assert "target?.select?.()" in auth
    # Back from forgot-password: the failed password is selected too.
    assert "elements.authPassword.select()" in auth


def test_password_rules_checked_before_submit():
    auth = _read("features/auth/auth.js")
    assert "function passwordRuleError(password)" in auth
    for words in ("at least 10 characters", "at least one uppercase letter",
                  "at least one lowercase letter", "at least one digit"):
        assert words in auth, words
    # Both register and reset use it; sign-in does not (old passwords
    # must still be enterable).
    assert auth.count("passwordRuleError(password)") >= 3
    assert "registering && passwordRuleError(password)" in auth


def test_submit_never_disables_focused_button():
    auth = _read("features/auth/auth.js")
    assert "let _authSubmitting = false;" in auth
    assert "if (_authSubmitting) return;" in auth
    assert "elements.authSubmit.disabled" not in auth


def test_setup_starts_early_and_probes_in_parallel():
    app = _read("app.js")
    early = app.index("sangam:setup-done")
    late_boot = app.index("loadProvidersAndModels(), sidebarLoadChatList()")
    assert early < late_boot
    setup = _read("features/setup/setup.js")
    assert "Promise.all([" in setup
    assert "let _setupShowing = null;" in setup
    # Panel already up: no repeat probes.
    assert setup.index("document.getElementById('firstRunSetup')") < \
        setup.index("await providerReady()")


def test_setup_back_keeps_provider_and_key_in_memory_only():
    setup = _read("features/setup/setup.js")
    assert "const cloudDraft = { provider: '', key: '' };" in setup
    assert "keyInput.value = cloudDraft.key;" in setup
    assert "cloudDraft.provider = providerSelect.value;" in setup
    # The pasted key is never persisted.
    assert "localStorage.setItem" not in setup.split("cloudDraft")[1].split("renderStep2")[0]


def test_ollama_check_never_claims_reachable_without_proof():
    setup = _read("features/setup/setup.js")
    assert "x-sangam-ollama-reachable" in setup
    assert "Ollama is reachable" not in setup
    assert "Ollama is running but has no models yet" in setup


def test_connect_buttons_land_on_keys():
    setup = _read("features/setup/setup.js")
    assert "showToolSection('settings', 'provider-keys')" in setup
    home = _read("features/home/home.js")
    assert "showToolSection('settings', 'models')" not in home
    assert home.count("showToolSection('settings', 'provider-keys')") == 2


def test_no_models_match_only_when_searching():
    prefs = _read("features/settings/preferences_section.js")
    assert "models.length && q" in prefs


def test_setup_name_greeting_is_live_and_words_plain():
    setup = _read("features/setup/setup.js")
    handler = setup.split("nameInput.addEventListener('input',", 1)[1].split("});", 1)[0]
    assert "paintSetupWords();" in handler
    assert "Use a free model on this computer" in setup
    assert "Use an online provider" in setup


def test_ollama_route_reports_reachable_header(monkeypatch):
    from fastapi import Response

    from backend.api_routes import models_routes

    async def unreachable(incomplete=None):
        if incomplete is not None:
            incomplete.add("ollama")
        return []

    async def reachable_no_models(incomplete=None):
        return []

    user = SimpleNamespace(id="u1")
    monkeypatch.setattr(models_routes, "fetch_ollama_models", unreachable)
    response = Response()
    out = asyncio.run(models_routes.get_provider_models(
        "ollama", response=response, db=None, user=user))
    assert out == []
    assert response.headers["x-sangam-ollama-reachable"] == "0"

    monkeypatch.setattr(models_routes, "fetch_ollama_models",
                        reachable_no_models)
    response = Response()
    out = asyncio.run(models_routes.get_provider_models(
        "ollama", response=response, db=None, user=user))
    assert out == []
    assert response.headers["x-sangam-ollama-reachable"] == "1"
