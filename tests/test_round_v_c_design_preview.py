"""Round V lane C: broken design previews fail plainly, never blank.

Reproduced in real Chromium (desktop 1280 + phone 390, disposable
snapshot): an empty design file, a script that throws before
drawing, a page that blanks itself and a binary file all left a
blank preview frame with no status words and Open/Download enabled
as if the preview had succeeded; a design with missing pictures/
styles and a late script error showed with no warning; a preview
check that never answered sat on "Checking preview…" with no
timeout or recovery named. The preview document now reports its
own health (kinds only) to the parent, which names the failure and
the recovery, restores the previous good preview when there is
one, and bounds both the check and the load with plain timeouts.
"""
from pathlib import Path

from backend import design_preview

ROOT = Path(__file__).resolve().parents[1]
STUDIO = (ROOT / "mainfiles/frontend/js/features/design/design-studio.js").read_text(
    encoding="utf-8")
ROUTE = (ROOT / "mainfiles/backend/api_routes/code_agent_routes.py").read_text(
    encoding="utf-8")


# --- backend reporter / classification -----------------------------------

def test_reporter_injected_after_doctype_not_before():
    source = "<!doctype html><h1>Hi</h1>"
    out = design_preview.inject_preview_reporter(source)
    assert out.startswith("<!doctype html><script>")
    assert "__sangam_design_preview" in out
    assert out.endswith("<h1>Hi</h1>")
    # No doctype: reporter first, design words preserved exactly.
    out = design_preview.inject_preview_reporter("<h1>Hi</h1>")
    assert out.endswith("<h1>Hi</h1>") and "__sangam_design_preview" in out


def test_classify_empty_whitespace_binary_and_valid(tmp_path):
    entry = tmp_path / "index.html"
    entry.write_bytes(b"")
    assert design_preview.classify_preview_entry(entry) == "empty"
    entry.write_bytes(b"  \n\t ")
    assert design_preview.classify_preview_entry(entry) == "empty"
    entry.write_bytes(b"\x89PNG\r\n\x1a\n\xff\xfe\x00\x01garbage")
    assert design_preview.classify_preview_entry(entry) == "invalid"
    entry.write_text("<h1>Café — naïve</h1>", encoding="utf-8")
    assert design_preview.classify_preview_entry(entry) == "ok"
    # Legacy text encoding (no NULs) is still a page, not binary.
    entry.write_bytes("<h1>Caf\xe9</h1>".encode("latin-1"))
    assert design_preview.classify_preview_entry(entry) == "ok"
    assert design_preview.classify_preview_entry(tmp_path / "gone.html") == "invalid"


def test_error_document_is_plain_words_and_reports_invalid():
    for reason, words in [("empty", "This design file is empty"),
                          ("invalid", "not a readable web page")]:
        doc = design_preview.preview_error_document(reason)
        assert words in doc
        assert "__sangam_design_preview:'invalid'" in doc
        assert f"reason:\"{reason}\"" in doc
        assert "Generate the design again" in doc


def test_streamed_preview_is_design_bytes_plus_reporter(tmp_path):
    entry = tmp_path / "index.html"
    body = b"<!doctype html><h1>Big</h1>" + b"x" * 200_000
    entry.write_bytes(body)
    out = b"".join(design_preview.stream_preview_with_reporter(entry))
    assert out.startswith(b"<!doctype html><script>")
    assert out.endswith(b"x" * 200_000)
    assert out.replace(design_preview.PREVIEW_REPORTER.encode(), b"", 1) == body


def test_route_reports_preview_but_download_stays_reporter_free():
    assert "classify_preview_entry" in ROUTE
    assert "preview_error_document(reason)" in ROUTE
    assert "inject_preview_reporter(rendered)" in ROUTE
    assert "stream_preview_with_reporter(target)" in ROUTE
    # The packed inline form doubles as the download: no reporter.
    inline_branch = ROUTE.split("if inline_assets:")[1].split("else:")[0]
    assert "reporter" not in inline_branch.replace(
        "reporter-free", "")


# --- frontend watch --------------------------------------------------------

def test_frontend_reporter_mirrors_backend_kinds():
    for kind in ("'ready'", "'content'", "'script'", "'resource'", "'blocked'"):
        assert kind in STUDIO
        assert kind.strip("'") in design_preview.PREVIEW_REPORTER
    assert "__sangam_design_preview" in STUDIO
    # Messages trusted only from the preview frame's own window.
    assert "event.source !== frame.contentWindow" in STUDIO


def test_inline_empty_and_binary_preview_as_plain_words():
    assert "if (!source.trim()) return previewErrorDocument('empty')" in STUDIO
    assert "source.includes('\\u0000')" in STUDIO
    assert "previewErrorDocument('invalid')" in STUDIO
    assert "This design file is empty" in STUDIO


def test_blank_slow_and_unchecked_previews_name_recovery():
    assert "This design preview is blank" in STUDIO
    assert "The preview took too long to load" in STUDIO
    assert "Checking the preview took too long" in STUDIO
    assert "Sangam could not check it for errors" in STUDIO
    assert "AbortSignal.timeout(20000)" in STUDIO
    assert "Use Refresh preview to try again" in STUDIO
    assert "download the HTML" in STUDIO


def test_partial_failure_warns_and_previous_good_is_restored():
    assert "Preview is showing, but" in STUDIO
    assert "some pictures or files this design needs could not be loaded" in STUDIO
    assert "lastGoodPreview" in STUDIO
    assert "The preview still shows the previous design" in STUDIO
    # A failed preview with nothing before it: plain words in the
    # empty state, Refresh/Download stay reachable, Open does not
    # pretend the broken page is openable.
    assert "openBtn.disabled = true" in STUDIO
    assert "downloadBtn.disabled = false" in STUDIO


def test_sandbox_safety_intact():
    assert 'sandbox="allow-scripts"' in STUDIO
    assert "allow-same-origin" not in STUDIO
    assert "allow-top-navigation" not in STUDIO
    assert "allow-popups" not in STUDIO
    # Inline preview CSP unchanged.
    assert "\"default-src 'none'\"" in STUDIO
