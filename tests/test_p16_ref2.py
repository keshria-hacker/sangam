"""Phase 16 P16-REF2 — reference batch (10 repos, verified live).

Genuine gaps built: save-from-link via an external downloader binary
(never vendored), dictation cleanup + your-words, wider diagram
catalogue + lint, wider natural-rewrite pattern families, and a
local storyboard-to-video render. Voice cloning stays flagged and
is NOT built; counts stay 729/4/0.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest


@pytest.fixture(autouse=True)
def _use_real_pil(real_pil):
    yield

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


# ------------------------------------------------------------- fetch_url
def test_fetch_capabilities_degrade_without_binary(monkeypatch):
    from backend import media_fetch

    monkeypatch.setattr(shutil, "which", lambda _n: None)
    caps = media_fetch.capabilities()
    assert caps["available"] is False
    assert "not installed" in caps["note"]
    assert caps["bundled"] is False
    with pytest.raises(media_fetch.FetchError, match="not installed"):
        media_fetch.fetch_url("https://example.com/v", Path("/tmp"))


def test_fetch_rejects_private_and_bad_urls():
    from backend.media_fetch import FetchError, validate_fetch_url

    for bad in ("", "ftp://example.com/v", "https://127.0.0.1/v",
                "https://10.0.0.5/v", "https://user:pw@example.com/v",
                "not a url"):
        with pytest.raises(FetchError):
            validate_fetch_url(bad)


def test_fetch_command_is_bounded_and_no_playlist(monkeypatch, tmp_path):
    from backend import media_fetch

    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"] = cmd
        out = Path(cmd[cmd.index("-o") + 1].replace("%(ext)s", "mp4"))
        out.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"x" * 64)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(shutil, "which", lambda _n: "/usr/bin/yt-dlp")
    monkeypatch.setattr(media_fetch, "_resolve_public", lambda url: url)
    monkeypatch.setattr(subprocess, "run", fake_run)
    done = media_fetch.fetch_url("https://example.com/watch?v=1", tmp_path,
                                 mode="video", max_height=720)
    cmd = seen["cmd"]
    assert "--no-playlist" in cmd and "--max-filesize" in cmd
    assert "--no-warnings" in cmd
    assert not any("cookies" in c for c in cmd)  # never reads browser cookies
    assert done["filename"].endswith(".mp4")
    assert done["mime_type"] == "video/mp4"
    with pytest.raises(media_fetch.FetchError, match="mode"):
        media_fetch.fetch_url("https://example.com/v", tmp_path, mode="exe")


# ------------------------------------------------------------- dictation
def test_dictation_cleanup_spoken_punctuation_and_fillers():
    from backend.voice.dictation_cleanup import clean_dictation

    out = clean_dictation(
        "um hello world period new line uh this is sangam question mark")
    assert out["text"] == "Hello world.\nThis is sangam?"
    assert out["changed"] is True
    assert clean_dictation("Already clean.")["changed"] is False


def test_dictation_custom_words_win_and_are_bounded():
    from backend.voice.dictation_cleanup import clean_dictation, parse_custom_words

    words = parse_custom_words('{"sang hum": "Sangam", "abhishek": "Abhishek"}')
    out = clean_dictation("sang hum is for abhishek", custom_words=words)
    assert out["text"] == "Sangam is for Abhishek"
    with pytest.raises(ValueError):
        parse_custom_words('["not", "a", "dict"]')
    with pytest.raises(ValueError):
        parse_custom_words("{" + ",".join(f'"k{i}":"v"' for i in range(300)) + "}")


# ------------------------------------------------------------- diagrams
def test_diagram_catalogue_wider_and_lint_catches_shadow_and_emoji():
    from backend.diagrams import CATALOGUE, lint_mermaid

    ids = {c["id"] for c in CATALOGUE}
    assert len(CATALOGUE) >= 24
    for want in ("architecture", "deployment", "org-chart", "swimlane",
                 "layer-stack", "dependency", "kanban", "tree"):
        assert want in ids, want
    issues = lint_mermaid(
        "flowchart TD\n A[🚀 Launch] --> B[Done]\n"
        " style A filter:drop-shadow(2px 2px 2px #000)")
    rules = {i["rule"] for i in issues}
    assert "shadow-effect" in rules
    assert "emoji-label" in rules


# ------------------------------------------------------------- humanizer
def test_natural_rewrite_new_pattern_families():
    from backend.response_quality.humanizer import natural_rewrite
    from backend.response_quality.structure import detect_structure

    text = ("I hope this helps! The library serves as a hub. "
            "As of my last update, it stands as a testament to craft. "
            "From startups to enterprises, teams use it.")
    rewritten, changes = natural_rewrite(text)
    assert "I hope this helps" not in rewritten
    assert "serves as" not in rewritten
    assert "As of my last update" not in rewritten
    patterns = {c["pattern"] for c in changes}
    assert "chatbot-closing" in patterns
    hits = detect_structure(
        "It is fast, simple, and reliable. "
        "Experts say it may possibly perhaps help.")
    names = {h["pattern"] for h in hits}
    assert "rule-of-three" in names
    assert "excessive-hedging" in names


def test_humanize_route_shape_keeps_honest_note():
    # Unit-level: the route adds structure findings; note unchanged.
    from backend.response_quality.humanizer import HONEST_NOTE

    assert "does not evade" in HONEST_NOTE


# ------------------------------------------------------- storyboard video
def test_storyboard_validation_bounds():
    from backend.storyboard_video import StoryboardError, validate_scenes

    ok = validate_scenes([{"title": "One", "body": "Hello", "seconds": 2}])
    assert ok[0]["seconds"] == 2
    for bad in ([], [{"title": "", "body": "", "seconds": 2}],
                [{"title": "x", "seconds": 99}],
                [{"title": "x"}] * 31):
        with pytest.raises(StoryboardError):
            validate_scenes(bad)


@pytest.mark.skipif(shutil.which("ffmpeg") is None,
                    reason="ffmpeg not installed")
def test_storyboard_renders_real_mp4(tmp_path):
    from backend.storyboard_video import render_storyboard

    done = render_storyboard(
        [{"title": "First", "body": "A calm start.", "seconds": 1},
         {"title": "Second", "body": "The end.", "seconds": 1}],
        tmp_path, title="Demo")
    data = Path(done["path"]).read_bytes()
    assert data[4:8] == b"ftyp"
    assert done["scene_count"] == 2
    assert done["mime_type"] == "video/mp4"


def test_storyboard_degrades_without_ffmpeg(monkeypatch, tmp_path):
    from backend import storyboard_video

    monkeypatch.setattr(shutil, "which", lambda _n: None)
    assert storyboard_video.capabilities()["available"] is False
    with pytest.raises(storyboard_video.StoryboardError, match="not installed"):
        storyboard_video.render_storyboard([{"title": "x"}], tmp_path)


# ------------------------------------------------------------- job kinds
def test_media_job_kinds_include_new_and_exclude_cloning():
    from backend.api_routes.media_jobs_routes import JOB_KINDS

    assert {"fetch_url", "storyboard_video"} <= JOB_KINDS
    assert not ({"clone", "voice_clone", "faceswap"} & JOB_KINDS)
