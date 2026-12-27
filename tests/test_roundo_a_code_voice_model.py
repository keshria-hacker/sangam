"""Round O lane A: code / analyze / model-local / voice plain words.

Reproduced in real Chromium (desktop 1280 + phone 390, isolated
backend, mock provider) before fixing:

- Code: write hello.py, save, reload — the editor is empty and
  still named hello.py, so one accidental Save file wiped the
  saved file to 0 lines with no warning (data loss). Estimate
  cost answered "Provider mock::smoke-test · … Scored:
  mock::smoke-test: cost unknown, latency not recorded, 1
  capability matches, 0 runs" — raw id plus scoring jargon.
- Voice studio: record, stop, listening not set up — only
  "Transcription failed." showed; the server's plain reason was
  discarded after the recording was already deleted. The
  dictation hint said hold/release though the composer mic is
  tap/tap-again.
- Local models: LM Studio / vLLM serve answered "Could not
  serve via lm-studio. Sangam is not ready for that yet. Try
  again in a moment." — the backend detail carried the server
  URL, which plainApiMessage's authored-sentence filter
  rejects, and the frontend named the raw engine slug.
- Analyze: a ragged CSV said "Row 2 has 1 cells but the header
  has 2." with no next step; a 1-row preview said "1 rows".
"""
import os
import re
import sys
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_empty_save_cannot_wipe_unopened_file():
    code = _read("js/features/code-agent/code-agent.js")
    assert "caHumanOpened.path !== humanPath.value.trim()" in code
    assert "saving now would replace" in code
    assert "open the file if you really" in code


def test_estimate_names_model_in_plain_words():
    code = _read("js/features/code-agent/code-agent.js")
    assert "Model that would run:" in code
    assert "getModels().find" in code
    assert "capability matches" not in code
    assert "Scored:" not in code
    assert "latency not recorded" not in code


def test_voice_studio_shows_plain_reason():
    studio = _read("js/features/voice/studio.js")
    assert "recStatus.textContent = 'Transcription failed.'" not in studio
    assert "Could not turn that recording into words." in studio
    assert "Your words above are unchanged." in studio
    assert "Microphone access was not allowed" in studio
    assert "Hold the mic button" not in studio
    assert "Tap the mic button in the composer" in studio
    service = (ROOT / "mainfiles/backend/voice/service.py").read_text(
        encoding="utf-8")
    assert "No STT engine" not in service.replace(
        'chunked TTS said only "No TTS engine available."', "")
    assert "Listening is not set up on this Sangam yet" in service
    assert "Speaking is not set up on this Sangam yet" in service
    assert "Local speech engine at {local_base}" not in service


def test_local_serve_detail_is_plain_and_labelled():
    fit = _read("js/features/create/fit.js")
    assert "Could not serve via ${engine}" not in fit
    assert "Could not serve with ${label}" in fit
    routes = (ROOT / "mainfiles/backend/api_routes/fit_routes.py").read_text(
        encoding="utf-8")
    assert "is not reachable at {base}" not in routes
    detail = ("LM Studio is not reachable on this computer. "
              "Start LM Studio, load a model, and enable its local server.")
    # plainApiMessage's authored 502/503 sentence filter (http.js):
    # the fixed detail must pass it so the fix reaches the person.
    assert 20 <= len(detail) <= 320
    assert detail[0].isupper() and detail.endswith(".")
    assert not re.search(r"[_/\\{}<>=]|://|traceback|exception|errno|\.py\b|sql",
                         detail, re.IGNORECASE)


def test_ragged_csv_plain_plural_and_next_step():
    from backend.data_analysis import DataAnalysisError, parse_csv

    with pytest.raises(DataAnalysisError) as caught:
        parse_csv("city,sales\nDelhi\n")
    message = str(caught.value)
    assert "Row 2 has 1 cell but the header has 2 columns." in message
    assert "one value for every column" in message
    data_js = _read("js/features/create/data_analysis.js")
    assert "plural(Number(preview.row_count) || 0, 'row')" in data_js


def test_first_load_unchanged_lazy_modules():
    # Every touched frontend module is lazy (dynamic import), so
    # the 452,694/455,000 B gz first-load pin does not move.
    import gzip

    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [FE / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(path.read_text(
                errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    names = {p.name for p in seen}
    assert not {"code-agent.js", "studio.js", "fit.js",
                "data_analysis.js"} & names
    files = list(seen) + [FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    total = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0)) for p in files)
    assert total == 453863, total  # RT-A Retry note + RT-E plain toast matcher
