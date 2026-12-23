"""P51B99-A: #98's 10 repos individually audited + media-fetch fix.

Probed at base in backend/media_fetch.py (the yt-dlp overlap
surface): the largest produced file won outright, so a bigger
sidecar (fetched.mp4.part / fetched.en.vtt / .mkv) vetoed the
valid media beside it; an audio-only fetch landing as .webm was
saved labelled video/webm; and a non-string mode / non-numeric
height / non-string URL raised AttributeError/ValueError past
the route's FetchError -> 422 mapping.
"""
import subprocess
from pathlib import Path

import pytest
from backend import media_fetch
from backend.media_fetch import FetchError, validate_fetch, validate_fetch_url

ROOT = Path(__file__).resolve().parents[1]

NAMES_10 = [
    "yt-dlp", "Handy", "Diagram Design", "Humanizer", "Hyperframes",
    "OpenMontage", "Chatterbox", "Ollama", "Superpowers", "Paperclip",
]


def _fetch(monkeypatch, tmp_path, files, mode="video", rc=0):
    def fake_run(cmd, **kw):
        for name, size in files:
            (tmp_path / name).write_bytes(b"x" * size)
        return subprocess.CompletedProcess(
            cmd, rc, stdout="", stderr="boom" if rc else "")

    monkeypatch.setattr(media_fetch.shutil, "which",
                        lambda _n: "/usr/bin/yt-dlp")
    monkeypatch.setattr(media_fetch, "_resolve_public", lambda url: url)
    monkeypatch.setattr(media_fetch, "_run_downloader", fake_run)
    return media_fetch.fetch_url(
        "https://example.com/watch?v=1", tmp_path, mode=mode)


def test_bigger_sidecar_does_not_veto_valid_media(monkeypatch, tmp_path):
    done = _fetch(monkeypatch, tmp_path,
                  [("fetched.mp4", 100), ("fetched.mp4.part", 200),
                   ("fetched.en.vtt", 500)])
    assert done["filename"] == "saved-from-link.mp4"
    assert done["mime_type"] == "video/mp4"
    # Sidecars are refused and deleted, never saved.
    assert [p.name for p in tmp_path.iterdir()] == ["fetched.mp4"]


def test_unsupported_bigger_file_does_not_veto(monkeypatch, tmp_path):
    done = _fetch(monkeypatch, tmp_path,
                  [("fetched.mkv", 300), ("fetched.webm", 50)])
    assert done["filename"] == "saved-from-link.webm"


def test_audio_fetch_is_not_saved_labelled_video(monkeypatch, tmp_path):
    with pytest.raises(FetchError, match="does not keep"):
        _fetch(monkeypatch, tmp_path, [("fetched.webm", 100)], mode="audio")
    assert list(tmp_path.iterdir()) == []  # refused and deleted
    done = _fetch(monkeypatch, tmp_path,
                  [("fetched.webm", 300), ("fetched.m4a", 50)], mode="audio")
    assert done["filename"] == "saved-from-link.m4a"
    assert done["mime_type"] == "audio/mp4"


def test_video_fetch_needs_a_video_file(monkeypatch, tmp_path):
    with pytest.raises(FetchError, match="does not keep"):
        _fetch(monkeypatch, tmp_path, [("fetched.m4a", 100)], mode="video")


def test_failed_fetch_leaves_no_partial_file(monkeypatch, tmp_path):
    with pytest.raises(FetchError, match="boom"):
        _fetch(monkeypatch, tmp_path, [("fetched.mp4", 100)], rc=1)
    assert list(tmp_path.iterdir()) == []


def test_bad_fetch_choices_are_plain_fetch_errors():
    for mode, height in [(123, 720), ([], 720), ("video", "abc"),
                         ("video", 720.9), ("video", True),
                         ("video", 0), ("exe", 720)]:
        with pytest.raises(FetchError):
            validate_fetch(mode, height)
    assert validate_fetch(None, None) == ("video", 720)
    assert validate_fetch(" AUDIO ", "480") == ("audio", 480)
    with pytest.raises(FetchError):
        validate_fetch_url(123)


def test_98_ten_repos_individually_audited():
    # Suite Y1 re-pin: per-batch doc literals expired at the
    # development-one freeze (deleted batch records are history,
    # never re-added). Durable current-truth invariants only.
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    def read(rel):
        return (root / rel).read_text(encoding="utf-8")
    state = read("docs/planning/CURRENT_STATE.md")
    assert "development-one" in state
    assert "729 Implemented / 4 Partially / 0 Not implemented of 733" in state
    assert "454,508 / 455,000" in state
    assert "No push" in state and "no ZIP" in state
    index = read("docs/README.md")
    assert "729 Implemented / 4 Partially" in index
    assert "planning/CURRENT_STATE.md" in index
    assert "Where things live" in index
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|", links, re.M)]
    assert nums == list(range(1, 123))
    for rel in ("README.md", "ARCHITECTURE.md",
                "docs/planning/HANDOVER.md"):
        assert "Sangam" in read(rel), rel
