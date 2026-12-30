"""P51B83-D desktop/frozen: shape/clock debris first-open hunt.

Probed on 63fd6ed5e: a file where a SangamData folder belongs
(or a folder where .env / the instance lock / a log / window /
prefs file belongs) blocked or misled every launch forever,
and a future-dated corrupt lock / started_at (clock moved
back, copied SangamData) refused attaching forever. Debris is
moved aside preserved, never deleted; a regular file is never
touched by the shape clearing.
"""

import json
import os
import time
from pathlib import Path

from desktop import shell


def _aside(parent: Path, name: str) -> list[Path]:
    return sorted(parent.glob(f"{name}.file-*"))


def test_data_subfolder_file_preserved_aside(tmp_path):
    data = tmp_path / "SangamData"
    data.mkdir()
    for sub in ("history", "uploads", "models", "workspace", "logs"):
        (data / sub).write_text(f"user {sub}", encoding="utf-8")
    out = shell.ensure_data_dirs(tmp_path)
    assert out == data
    for sub in ("history", "uploads", "models", "workspace", "logs"):
        assert (data / sub).is_dir()
        aside = _aside(data, sub)
        assert len(aside) == 1
        assert aside[0].read_text(encoding="utf-8") == f"user {sub}"
    # Idempotent: a healthy layout is left exactly as it is.
    assert shell.ensure_data_dirs(tmp_path) == data
    assert len(_aside(data, "history")) == 1


def test_sangamdata_itself_a_file_preserved_aside(tmp_path):
    (tmp_path / "SangamData").write_text("not a folder", encoding="utf-8")
    data = shell.ensure_data_dirs(tmp_path)
    assert (data / "history").is_dir()
    aside = _aside(tmp_path, "SangamData")
    assert len(aside) == 1
    assert aside[0].read_text(encoding="utf-8") == "not a folder"


def test_symlinked_data_dir_is_honoured(tmp_path):
    real = tmp_path / "elsewhere"
    real.mkdir()
    (tmp_path / "SangamData").symlink_to(real, target_is_directory=True)
    data = shell.ensure_data_dirs(tmp_path)
    assert (real / "history").is_dir()
    assert data == tmp_path / "SangamData"
    assert _aside(tmp_path, "SangamData") == []


def test_broken_symlink_subfolder_preserved_aside(tmp_path):
    data = tmp_path / "SangamData"
    data.mkdir()
    (data / "history").symlink_to(tmp_path / "gone")
    shell.ensure_data_dirs(tmp_path)
    assert (data / "history").is_dir()
    assert len(_aside(data, "history")) == 1


def test_env_folder_debris_gets_fresh_key_dir_preserved(tmp_path, monkeypatch):
    monkeypatch.delenv("MASTER_KEY", raising=False)  # P51B95-D env key wins
    (tmp_path / ".env").mkdir()
    (tmp_path / ".env" / "keep.txt").write_text("keep", encoding="utf-8")
    env_file = shell.ensure_master_key(tmp_path, frozen=True)
    assert env_file.is_file()
    assert "MASTER_KEY=" in env_file.read_text(encoding="utf-8")
    aside = _aside(tmp_path, ".env")
    assert len(aside) == 1
    assert (aside[0] / "keep.txt").read_text(encoding="utf-8") == "keep"


def test_env_regular_file_never_shape_cleared(tmp_path):
    (tmp_path / ".env").write_text("MASTER_KEY=real-key\n", encoding="utf-8")
    shell.ensure_master_key(tmp_path, frozen=True)
    assert (tmp_path / ".env").read_text(encoding="utf-8") == \
        "MASTER_KEY=real-key\n"
    assert _aside(tmp_path, ".env") == []


def test_lock_folder_debris_claims(tmp_path):
    (tmp_path / "desktop-instance.json").mkdir()
    lock = shell.InstanceLock(tmp_path)
    assert lock.claim(18011) is True
    assert lock.record()["port"] == 18011
    assert len(_aside(tmp_path, "desktop-instance.json")) == 1
    lock.release()


def test_future_corrupt_lock_reclaimed_not_refused(tmp_path):
    path = tmp_path / "desktop-instance.json"
    path.write_text("{torn", encoding="utf-8")
    future = time.time() + 7200
    os.utime(path, (future, future))
    lock = shell.InstanceLock(tmp_path)
    started = time.time()
    assert lock.claim(18012) is True
    assert time.time() - started < 1.5  # no 2s fresh-lock wait
    lock.release()


def test_fresh_corrupt_lock_still_refused(tmp_path):
    # A launch in progress (O_EXCL file, payload not yet
    # written) must never be stolen — B83 future rule or not.
    path = tmp_path / "desktop-instance.json"
    path.write_text("", encoding="utf-8")
    lock = shell.InstanceLock(tmp_path)
    assert lock.claim(18013) is False
    assert path.read_text(encoding="utf-8") == ""


def test_future_started_at_is_too_long_unless_backend_alive(tmp_path):
    path = tmp_path / "desktop-instance.json"
    path.write_text(json.dumps({
        "pid": 999999, "port": 18014, "backend_pid": 999998,
        "started_at": time.time() + 7200,
    }), encoding="utf-8")
    lock = shell.InstanceLock(tmp_path)
    assert lock.starting_too_long(pid_alive=lambda _p: False) is True
    # A live recorded backend always means keep waiting.
    assert lock.starting_too_long(
        pid_alive=lambda pid: pid == 999998) is False


def test_startup_log_folder_debris_and_cap(tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "desktop-startup.log").mkdir()
    shell._startup_log(tmp_path, "shell start")
    log = logs / "desktop-startup.log"
    assert log.is_file()
    assert "shell start" in log.read_text(encoding="utf-8")
    assert len(_aside(logs, "desktop-startup.log")) == 1
    log.write_bytes(b"x" * 6_000_000)
    shell._startup_log(tmp_path, "shell start again")
    assert log.stat().st_size < 1000
    assert "shell start again" in log.read_text(encoding="utf-8")


def test_logs_folder_file_debris_startup_log(tmp_path):
    (tmp_path / "logs").write_text("user file", encoding="utf-8")
    shell._startup_log(tmp_path, "shell start")
    assert (tmp_path / "logs" / "desktop-startup.log").is_file()
    aside = _aside(tmp_path, "logs")
    assert aside[0].read_text(encoding="utf-8") == "user file"


def test_window_and_prefs_folder_debris_now_persist(tmp_path):
    (tmp_path / "desktop-window.json").mkdir()
    (tmp_path / "desktop-prefs.json").mkdir()
    shell.save_window_state(tmp_path, {
        "width": 1000, "height": 700, "x": 1, "y": 2,
        "maximized": False})
    assert shell.load_window_state(tmp_path)["width"] == 1000
    shell.save_desktop_prefs(tmp_path, {"always_on_top": True})
    assert shell.load_desktop_prefs(tmp_path)["always_on_top"] is True
    assert len(_aside(tmp_path, "desktop-window.json")) == 1
    assert len(_aside(tmp_path, "desktop-prefs.json")) == 1


def test_check_and_readme_name_debris_behaviour(capsys):
    assert shell.main(["--check"]) == 0
    out = capsys.readouterr().out
    assert "moved" in out and "never deleted" in out
    readme = (Path(shell.__file__).parent / "README.md").read_text(
        encoding="utf-8")
    assert "moves that" in readme and "never deleted" in readme
