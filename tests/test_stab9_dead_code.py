"""Stabilisation batch 9 (D-STAB9-1/D-STAB9-2/D-STAB9-3): dead-code removal guard.

Nineteen top-level definitions were deleted because two independent sweeps
(word-grep over backend + tests + frontend + docs, and a Repomix 1.19.0 pack
of backend + tests + frontend JS) found zero references outside each
definition's own line. These tests pin the deletions so a reintroduction —
or a stale import of a deleted name — fails loudly instead of silently
re-growing dead code:

- every deleted name is absent as a top-level def in its file,
- the orphaned helpers deleted with them are gone too,
- the live neighbours the deletions must not have touched are still there,
- the two approval Row models the survey flagged but batch 6 made live
  (D-STAB6-5) still exist,
- the reduced-motion CSS is exactly one merged block with the winning
  (.001ms) values, and the security.py comment states the correct
  Fernet construction.

Nineteen, not twenty: ``feature_flags.clear_override`` was deleted here
and deliberately re-added by P3-45 (setup presets need it — preset undo
must restore a flag's prior override state, including "no override";
see mainfiles/backend/feature_flags.py:145 and
tests/test_p3_45_setup_presets.py::test_clear_override_restores_env_default).
It is removed from DELETED below, not re-pinned as deleted — a live
caller (setup_presets_routes.py:313) proves it is not dead code.

Non-vacuity: on the stashed batch-8 baseline every test in this file fails
(the names exist there, the CSS has two blocks, the comment says GCM).
"""
from __future__ import annotations

import ast
import os
import re
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
_BACKEND = _ROOT / "mainfiles" / "backend"
_STYLE_CSS = _ROOT / "mainfiles" / "frontend" / "css" / "style.css"
_SECURITY_PY = _BACKEND / "security.py"

# file (relative to backend) -> deleted top-level def names (D-STAB9-1).
DELETED = {
    "ratelimit.py": ["get_rate_limit_middleware"],
    "concurrency.py": ["try_acquire_upload"],
    # P7-2b re-added mdns.stop_mdns (LAN pairing toggle stops the
    # advertiser; wired in devices/settings routes + lan_pairing);
    # deliberately live again, so it is NOT in this pin.
    "contracts.py": ["utcnow_iso"],
    "middleware/request_id.py": ["get_request_id"],
    "cassette.py": ["cassette_dir"],
    "diagrams.py": ["get_template"],
    "export_provenance.py": ["provenance_owner_matches"],
    # P3-45 re-added feature_flags.clear_override (setup-preset undo);
    # it was deleted here and is deliberately live again, so it is NOT
    # in this pin — see the module docstring.
    "gateway_config.py": ["get_config_summary"],
    "providers/fallback_chain.py": ["reset_fallback_chain"],
    "providers/inaccessible.py": ["filter_inaccessible", "get_inaccessible_count"],
    "qa/devqa.py": ["classify_test"],
    "response_events.py": ["model_capabilities_from_flags"],
    "skills/templates.py": ["list_templates"],
    "spec_chain.py": ["latest_package"],
    "writing_lint.py": ["wordlist_size"],
    "agent_runtime/loop.py": ["slow_tool_promotion"],
    "media_pipeline/audio.py": ["join_chunk_gaps"],
    "memory/graph.py": ["list_aliases"],
}

# Live neighbours that must survive the deletions (the deletion must not
# have taken a live sibling, class, or module with it).
LIVE = {
    "ratelimit.py": ["RateLimitMiddleware"],
    "concurrency.py": ["try_acquire_generation", "acquire_or_raise"],
    "mdns.py": ["start_mdns", "stop_mdns", "mdns_status"],
    "cassette.py": ["cassette_mode"],
    "diagrams.py": ["lint_mermaid"],
    "export_provenance.py": ["provenance_is_legacy", "chat_provenance"],
    "feature_flags.py": ["is_enabled"],
    "gateway_config.py": ["get_endpoint"],
    "providers/fallback_chain.py": ["get_fallback_chain"],
    "providers/inaccessible.py": ["track_inaccessible", "is_inaccessible", "clear_inaccessible"],
    "qa/devqa.py": ["suite_report"],
    "response_events.py": ["ModelCapabilities"],
    "skills/templates.py": ["resolve_template"],
    "writing_lint.py": ["_wordlist"],
    "memory/graph.py": ["upsert_entity"],
}


def _top_level_names(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {
        node.name
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    }


def _all_names(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {
        node.name
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    }


def test_deleted_defs_are_gone():
    for rel, names in DELETED.items():
        present = _top_level_names(_BACKEND / rel)
        for name in names:
            assert name not in present, f"{rel}: {name} still defined"


def test_deleted_names_have_no_other_reference_in_file():
    """No stale import, call, or comment reference to a deleted name survives
    in its own file (a leftover `from x import deleted` would fail here)."""
    for rel, names in DELETED.items():
        text = (_BACKEND / rel).read_text(encoding="utf-8")
        for name in names:
            assert not re.search(rf"\b{re.escape(name)}\b", text), (
                f"{rel}: {name} still referenced"
            )


def test_orphaned_helpers_deleted_with_them():
    # diagrams._CATALOGUE_BY_ID existed only for get_template; the separate
    # model_fit.py copy is a different module and must be untouched.
    assert "_CATALOGUE_BY_ID" not in (_BACKEND / "diagrams.py").read_text(encoding="utf-8")
    assert "_CATALOGUE_BY_ID" in (_BACKEND / "model_fit.py").read_text(encoding="utf-8")
    # cassette.ENV_DIR ("SANGAM_CASSETTE_DIR") was consumed only by cassette_dir.
    assert "ENV_DIR" not in (_BACKEND / "cassette.py").read_text(encoding="utf-8")
    assert "SANGAM_CASSETTE_DIR" not in (_BACKEND / "cassette.py").read_text(encoding="utf-8")
    assert "ENV_MODE" in (_BACKEND / "cassette.py").read_text(encoding="utf-8")
    # providers/inaccessible.py's `from typing import Any` was used only by
    # filter_inaccessible's signature.
    assert "from typing import Any" not in (
        _BACKEND / "providers" / "inaccessible.py"
    ).read_text(encoding="utf-8")


def test_live_neighbours_survive():
    for rel, names in LIVE.items():
        present = _all_names(_BACKEND / rel)
        for name in names:
            assert name in present, f"{rel}: live neighbour {name} missing after deletion"


def test_kept_approval_row_models_still_exist():
    """D-STAB9-1 correction: the survey flagged these as dead, but batch 6
    (D-STAB6-5) made them live — startup table registration + Alembic
    revision 668a2ccbe121 + test_stab6_robustness.py use them. They stay."""
    # P40-PERF: HookApprovalRow moved to the light hook_models module
    # (hook_monitor re-exports it; PhoneApprovalTokenRow likewise in
    # phone_approval_models); the kept-model pins follow them there.
    hook_names = _all_names(_BACKEND / "hook_models.py")
    phone_names = _all_names(_BACKEND / "phone_approval_models.py")
    assert "HookApprovalRow" in hook_names
    assert "PhoneApprovalTokenRow" in phone_names


def test_reduced_motion_is_one_merged_block():
    css = _STYLE_CSS.read_text(encoding="utf-8")
    blocks = re.findall(r"@media\s*\(\s*prefers-reduced-motion\s*:\s*reduce\s*\)", css)
    assert len(blocks) == 2  # Global motion policy and the toast countdown.
    assert "@media (prefers-reduced-motion:reduce){.toast-progress{display:none}}" in css
    block = css[css.index("@media (prefers-reduced-motion: reduce)"):]
    block = block[: block.index("/* High contrast mode support */")]
    assert "animation-duration: .001ms" in block
    assert "transition-duration: .001ms" in block
    assert "animation-iteration-count: 1" in block
    assert "scroll-behavior: auto" in block
    assert ".sidebar" in block and ".sidebar-scrim" in block
    assert "transition: none" in block
    # The third reduced-motion site — the JS-driven body[data-reduce-motion]
    # rule (appearance.js toggles the attribute from the reduceMotion
    # setting) — uses the same .001ms values, and no 0.01ms survives
    # anywhere in the file: one canonical "effectively zero" duration.
    assert "body[data-reduce-motion]" in css
    assert "0.01ms" not in css


def test_security_comment_states_correct_fernet_construction():
    text = _SECURITY_PY.read_text(encoding="utf-8")
    assert "Fernet (AES-128-CBC with HMAC-SHA256)" in text
    assert "AES-128-GCM" not in text
