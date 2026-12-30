"""Round W lane C: research/documents/design/media fresh sweep.

Reproduced in real Chromium (desktop 1280 + phone 390) and by
direct export probes before fixing:

- Documents: single-sheet exports (CSV/text/Markdown/HTML/Word)
  took sheet 1 while PDF/charts took the sheet being viewed, so
  viewing sheet 2 exported sheet 1 — a 0-byte CSV when sheet 1
  was empty; Word/PowerPoint/OpenDocument/PDF dropped the other
  sheets with no note; deck shape notes were overwritten by
  Excel/ODS/CSV notes. The poster Export menu offered eleven
  formats the backend always refuses.
- Design: poster Delete discarded its Undo journal id and the
  confirm claimed permanent removal; a binary file renamed .md
  loaded as gibberish with a success message; an over-long guide
  paste got a generic "too long".
- Media: a Done card with no result showed a blank body, a
  picture with no address showed a broken-image box, download
  links were indistinguishable, long errors were cut silently,
  "See the full text" dropped keyboard focus to the page top,
  and every local-edit number box carried min=0 (volume change
  -24..24 dB could not go below 0; out-of-range numbers were
  silently dropped for the server default).
- Studio: diagram/subtitle JSON errors showed raw browser
  wording, a missing subtitle format printed "undefined" while
  the hint promised a download, a finished generation with no
  file polled forever saying "Generating … done", and finished
  creations showed only raw stage JSON with identical buttons.
- Research: plan searches/notes over 500 characters were
  refused generically naming no field; source excerpts were cut
  mid-sentence silently; claim/cost/filter/mode/pixel lines
  showed scores and machine wording.
"""
import gzip
import json
import os
import re
import sys
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
sys.path.insert(0, str(ROOT / "tests"))
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def _sheet(active, sheets):
    return json.dumps({"sangam_sheet": 1, "active": active,
                       "sheets": sheets})


_TWO = _sheet(1, [
    {"name": "First", "cells": {"A1": {"v": "first-only"}}},
    {"name": "Second", "cells": {"A1": {"v": "second-only"}}}])


def test_single_sheet_exports_keep_the_viewed_sheet():
    from backend.document_export import export_document

    for fmt in ("csv", "txt", "md", "html"):
        result = export_document("T", _TWO, "sheet", fmt)
        assert b"second-only" in result.data, fmt
        assert b"first-only" not in result.data, fmt
        assert "only the sheet you were viewing ('Second')" in result.note
    for fmt in ("pdf", "docx", "pptx", "odt", "odp"):
        result = export_document("T", _TWO, "sheet", fmt)
        assert result.data
        assert "only the sheet you were viewing ('Second')" in result.note, fmt
        assert "Excel or ODS" in result.note


def test_empty_viewed_sheet_refused_not_blank_file():
    from backend.document_export import DocumentExportError, export_document

    content = _sheet(0, [
        {"name": "First", "cells": {}},
        {"name": "Second", "cells": {"A1": {"v": "second-only"}}}])
    for fmt in ("csv", "txt", "md", "html", "docx", "pdf"):
        with pytest.raises(DocumentExportError) as caught:
            export_document("T", content, "sheet", fmt)
        assert "sheet you are viewing ('First') is empty" in str(caught.value)
        assert "Excel or ODS" in str(caught.value)
    # Excel/ODS carry every sheet, so they still export.
    assert export_document("T", content, "sheet", "xlsx").data[:2] == b"PK"
    assert export_document("T", content, "sheet", "ods").data[:2] == b"PK"


def test_first_sheet_wording_kept_when_viewing_first():
    from backend.document_export import export_document

    content = _sheet(0, [
        {"name": "A", "cells": {"A1": {"v": "x"}}},
        {"name": "B", "cells": {"A1": {"v": "y"}}}])
    result = export_document("T", content, "sheet", "csv")
    assert result.data.strip() == b"x"
    assert "only the first sheet ('A')" in result.note


def test_poster_export_menu_offers_no_refused_formats():
    hub = _read("js/features/create/hub.js")
    assert "a.type === 'poster' ? '<p class=\"settings-hint\">PNG, JPG or SVG" in hub
    assert "open it in Create → Poster and use Download there" in hub


def test_poster_delete_offers_undo():
    poster = _read("js/features/design/poster-canvas.js")
    assert "will be permanently removed. The page on screen" not in poster
    assert "You can undo this straight after deleting" in poster
    assert "deleted.undo_journal_id" in poster
    assert "Undo brings it back with its versions" in poster


def test_design_guide_binary_and_overlong_plain():
    design = _read("js/features/design/design-studio.js")
    assert "does not look like a text guide" in design
    assert "Your typed guide is unchanged" in design
    assert "up to 262,144 characters" in design


def test_media_gallery_honest_and_named():
    media = _read("js/features/media/media.js")
    assert "Sangam has no result to show for it" in media
    assert "One picture could not be shown" in media
    assert 'src="${escapeHtml(im.url || \'\')}"' not in media
    assert "aria-label=\"Download picture ${index + 1}:" in media
    assert "the rest of this message was cut short here" in media
    assert "holder.focus({ preventScroll: true })" in media
    assert "completed work was kept" not in media.lower()


def test_local_edit_bounds_match_backend():
    media = _read("js/features/media/media.js")
    assert "'volume_db', 'Volume change (dB, −24 quieter to +24 louder)', 0, -24, 24" in media
    assert 'min="0"' not in media
    assert "must be between ${min} and ${max}. Nothing was started." in media
    assert "markInvalid(input)" in media


def test_studio_plain_json_subtitles_and_result():
    studio = _read("js/features/media/studio.js")
    assert studio.count("That is not readable as JSON yet") == 2
    assert "`SRT:\\n${data.srt}" not in studio
    assert "No subtitle format was produced" in studio
    assert "finished, but Sangam has no file to show" in studio
    assert "aria-label=\"Delete ${name} from the gallery\"" in studio
    assert "Download result: ${name}" in studio
    assert "completed work was kept" not in studio.lower()


def test_research_plain_labels_and_plan_limit():
    research = _read("js/features/knowledge/research.js")
    assert "Context filter:" not in research
    assert "planner: template" not in research
    assert "entry.band.toUpperCase()" not in research
    assert "How well each claim is backed" in research
    assert "excerpt cut short" in research
    assert "vision model" not in research
    assert "each search and note can be up to 500 characters" in research
    assert "Search ${tooLong + 1} is too long" in research


def test_first_load_unchanged_lazy_modules():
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
    assert not {"media.js", "studio.js", "research.js",
                "design-studio.js", "poster-canvas.js",
                "hub.js"} & names
    files = list(seen) + [FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    total = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0)) for p in files)
    assert total == 421_300, total  # Web layout, budget 455000


@pytest.mark.parametrize("width,height", [(1280, 900), (390, 844)])
def test_chromium_media_studio_research_journeys(width, height):
    from playwright.sync_api import expect
    from workspace_browser import shell

    jobs = {"jobs": [
        {"id": "mj-blank", "kind": "image", "status": "succeeded",
         "title": "blank result", "result": {}},
        {"id": "mj-img", "kind": "image", "status": "succeeded",
         "title": "pics", "result": {"images": [{"url": ""},
                                                {"url": "/x.png"}]}},
        {"id": "mj-long", "kind": "transcribe", "status": "succeeded",
         "title": "long", "result": {"text": "x" * 400,
                                     "text_truncated": True,
                                     "text_length": 400}},
    ], "total": 3}
    staged = {"jobs": [{"id": "mj-stage", "kind": "image",
                        "status": "succeeded", "title": "staged pic",
                        "result": {"pipeline_state": {"stages": []},
                                   "images": [{"url": "/y.png"}]}}],
              "total": 1}
    with shell(width, height) as page:
        def api(route):  # noqa: PLR0911 - one response per test endpoint
            url = route.request.url
            if "staged_only" in url:
                return route.fulfill(json=staged)
            if "/api/media-jobs/mj-long" in url:
                return route.fulfill(json={
                    "id": "mj-long", "status": "succeeded",
                    "result": {"text": "y" * 400}})
            if "/api/media-jobs" in url:
                return route.fulfill(json=jobs)
            if "/api/media-edit/capabilities" in url:
                return route.fulfill(json={
                    "available": True,
                    "operations": [{"id": "audio_volume_fade",
                                    "label": "Volume / fade",
                                    "note": ""}]})
            if "/api/research/search-provider" in url:
                return route.fulfill(json={"provider": "duckduckgo",
                                           "enabled": True})
            if "/api/research/jobs" in url:
                return route.fulfill(json={"jobs": [], "total": 0,
                                           "has_more": False})
            return route.fulfill(json={})

        page.route("**/api/**", api)
        page.evaluate("""async () => {
          document.querySelector('#authOverlay').style.display = 'none';
          const host = document.createElement('div');
          host.id = 'probe'; document.body.append(host);
          const media = await import('/js/features/media/media.js');
          await media.renderMediaTab(host);
        }""")
        # Action buttons repeat the job id. Scope each assertion to the
        # loaded result card and wait for the actual text and focus.
        blank = page.locator('#probe article[data-job-id="mj-blank"] .sg-card-body')
        expect(blank).to_be_visible()
        expect(blank).to_contain_text("no result to show")
        images = page.locator('#probe article[data-job-id="mj-img"] img')
        expect(images).to_have_count(1)
        expect(images).to_have_attribute("src", "/x.png")
        expect(page.locator('[data-le-field="volume_db"]')).to_have_attribute("min", "-24")
        page.click('.mj-full-text-btn')
        transcript = page.locator('article[data-job-id="mj-long"] p[data-mj-result-text]')
        expect(transcript).to_have_text("y" * 400)
        expect(transcript).to_be_focused()
        page.evaluate("""async () => {
          document.body.innerHTML = '<div id="host"></div>';
          const st = await import('/js/features/media/studio.js');
          await st.renderStudioSection(document.querySelector('#host'));
        }""")
        page.wait_for_selector('#host .sg-card')
        assert "Download picture" in page.inner_text('#host .sg-card')
        page.evaluate(
            "document.querySelectorAll('#host details')"
            ".forEach(d => d.open = true)")
        page.fill('#studioDiagram', '{not json')
        page.click('#studioValidate')
        validation = page.locator('#studioValidateOut')
        expect(validation).to_contain_text("not readable as JSON")
        expect(validation).not_to_contain_text("Unexpected token")
        page.evaluate("""async () => {
          document.body.innerHTML = '<div id="host"></div>';
          const r = await import('/js/features/knowledge/research.js');
          await r.renderResearchWorkspace(document.querySelector('#host'));
        }""")
        page.wait_for_selector('#host [data-research-form]')
        assert page.evaluate(
            'document.documentElement.scrollWidth - innerWidth') <= 0
