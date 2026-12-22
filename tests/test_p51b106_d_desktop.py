"""P51B106-D: last env-overridable user stores anchor in SangamData.

Probed before fixing: a relative override left over from web mode
(``SANGAM_MEMORY_NOTES_DIR=my-notes`` and friends) passed through
the frozen backend env untouched, so it resolved against the
frozen backend's working folder — the program folder. Memory
notes, learnings, self-build proposals and hive state written
there are lost when the folder is replaced on update and fail in
a read-only install. Their defaults follow WORKSPACE_ROOT and
were already safe; the fix keeps those exact defaults, anchors
relative overrides in SangamData keeping their name, honours
absolute overrides, and leaves the opt-in wake-model dir unset
when unset (honestly "not configured", never invented).
"""
from pathlib import Path

import pytest

from desktop import shell

STORES = {
    "SANGAM_MEMORY_NOTES_DIR": ("my-notes", ("workspace", "sangam-memory-notes")),
    "SANGAM_LEARNINGS_DIR": ("my-learnings", ("workspace", "sangam-learnings")),
    "SANGAM_SELFBUILD_PATH": (
        "sb/selfbuild.json",
        ("workspace", ".sangam-selfbuild", "selfbuild.json")),
    "SANGAM_HIVE_ROOT": ("my-hive", ("workspace", "hive")),
}


def _env(tmp_path, base_env):
    return shell.backend_env(
        tmp_path, host="127.0.0.1", port=8001,
        frozen=True, base_env=dict(base_env))


@pytest.mark.parametrize("key", sorted(STORES))
def test_relative_store_override_anchors_in_sangamdata(tmp_path, key):
    relative, _default = STORES[key]
    env = _env(tmp_path, {key: relative})
    assert Path(env[key]) == tmp_path / "SangamData" / relative


@pytest.mark.parametrize("key", sorted(STORES))
def test_fresh_default_is_the_module_workspace_default(tmp_path, key):
    _relative, default = STORES[key]
    env = _env(tmp_path, {})
    assert Path(env[key]) == tmp_path.joinpath("SangamData", *default)


@pytest.mark.parametrize("key", sorted(STORES))
def test_absolute_store_override_honoured(tmp_path, key):
    elsewhere = tmp_path / "elsewhere" / "store"
    env = _env(tmp_path, {key: str(elsewhere)})
    assert env[key] == str(elsewhere)


@pytest.mark.parametrize("key", sorted(STORES))
@pytest.mark.parametrize("bad", ["../escape", "~/notes", "%APPDATA%\\notes", "  "])
def test_climbing_or_unexpanded_override_falls_back(tmp_path, key, bad):
    _relative, default = STORES[key]
    env = _env(tmp_path, {key: bad})
    assert Path(env[key]) == tmp_path.joinpath("SangamData", *default)


def test_defaults_follow_a_custom_absolute_workspace(tmp_path):
    workspace = tmp_path / "my-workspace"
    env = _env(tmp_path, {"WORKSPACE_ROOT": str(workspace)})
    assert Path(env["SANGAM_MEMORY_NOTES_DIR"]) == \
        workspace / "sangam-memory-notes"
    assert Path(env["SANGAM_HIVE_ROOT"]) == workspace / "hive"


def test_wake_model_dir_unset_stays_unset(tmp_path):
    assert "SANGAM_WAKE_MODEL_DIR" not in _env(tmp_path, {})
    assert _env(tmp_path, {"SANGAM_WAKE_MODEL_DIR": "  "})[
        "SANGAM_WAKE_MODEL_DIR"] == "  "


def test_wake_model_dir_relative_anchors_absolute_honoured(tmp_path):
    env = _env(tmp_path, {"SANGAM_WAKE_MODEL_DIR": "wake-model"})
    assert Path(env["SANGAM_WAKE_MODEL_DIR"]) == \
        tmp_path / "SangamData" / "wake-model"
    elsewhere = tmp_path / "models" / "wake"
    env = _env(tmp_path, {"SANGAM_WAKE_MODEL_DIR": str(elsewhere)})
    assert env["SANGAM_WAKE_MODEL_DIR"] == str(elsewhere)
    env = _env(tmp_path, {"SANGAM_WAKE_MODEL_DIR": "../escape"})
    assert Path(env["SANGAM_WAKE_MODEL_DIR"]) == \
        tmp_path / "SangamData" / "wake-model"


def test_checkout_env_untouched(tmp_path):
    env = shell.backend_env(
        tmp_path, host="127.0.0.1", port=8001,
        frozen=False, base_env={"SANGAM_MEMORY_NOTES_DIR": "my-notes"})
    assert env["SANGAM_MEMORY_NOTES_DIR"] == "my-notes"
    assert "SANGAM_LEARNINGS_DIR" not in env
