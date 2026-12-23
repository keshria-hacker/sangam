"""Packet0 first-open verification fixes (Lane L, freeze 84258f4a).

Reproduced live in Chromium against a fresh isolated data dir:

- FO-1: the first-run setup panel's suggested-prompt button measured
  509px wide on a 390px phone viewport (right edge 540) and was
  clipped by the panel, because ``.btn-secondary`` is
  ``flex: 0 0 auto`` inside the wrapping ``.setup-personal`` row.
- FO-2: missing optional voice components printed raw module
  warnings ("No module named 'kokoro'") into the startup window on
  every start, although the UI already explains the state plainly.
- FO-3: a legacy ``localStorage 'sangam-settings'`` blob was left in
  place forever whenever server settings already existed (migration
  only runs when the server has none), re-read on every load.
"""
from __future__ import annotations

import logging
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_CSS = (_ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
_STORE = (_ROOT / "mainfiles/frontend/js/shared/settings_store.js").read_text(
    encoding="utf-8")


def test_setup_first_prompt_button_wraps_full_width():
    assert ".setup-personal #setupFirstPrompt{" in _CSS
    rule = _CSS.split(".setup-personal #setupFirstPrompt{", 1)[1].split("}", 1)[0]
    assert "flex:1 1 100%" in rule
    assert "min-width:0" in rule
    assert "white-space:normal" in rule


def test_legacy_settings_blob_removed_when_server_settings_exist():
    assert "Object.keys(serverSettings).length > 0" in _STORE
    branch = _STORE.split("Object.keys(serverSettings).length > 0", 1)[1]
    assert "localStorage.removeItem('sangam-settings')" in branch.split("}", 2)[0] \
        or "localStorage.removeItem('sangam-settings')" in branch[:600]


def test_missing_optional_voice_engines_do_not_warn(caplog):
    from backend.voice import engines

    for cls in (engines.KokoroTTSEngine, engines.FasterWhisperSTTEngine):
        # Reset the class-level load cache so the import is retried.
        cls._pipeline = None if hasattr(cls, "_pipeline") else None
        if hasattr(cls, "_model"):
            cls._model = None
        cls._load_error = ""
        cls._load_failed_at = 0.0
    with caplog.at_level(logging.DEBUG, logger="backend.voice.engines"):
        engines.KokoroTTSEngine().is_available()
        engines.FasterWhisperSTTEngine().is_available()
    warnings = [r for r in caplog.records if r.levelno >= logging.WARNING]
    assert warnings == [], [r.getMessage() for r in warnings]
