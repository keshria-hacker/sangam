"""Round AW lane D: create journeys — fresh variants beyond AV.

Defects reproduced before fixing:
- Double confirms: design example buttons and the design
  guide file pick each opened a second replace confirm on a
  double press (guide check/save also stayed live while
  deciding); switching podcast episode left the list live,
  so a second pick opened a second discard confirm, and
  script words typed while deciding were discarded unnamed.
  RAV-D guarded document/research confirms only.
- Guarded downloads: a 200 JSON error page still saved as
  tokens.css / DESIGN.md (RAV judge refused HTML there
  only; JSON is a real file only for the Colours pick) and
  as the design index.html.
- Keys never stored: a kept service/link address stripped
  whole-name spellings (RAV-D) but kept compound ones —
  secret_key, auth_token, access_key, x-api-key,
  session_token and an OAuth code= part.
- Stale naming / exports whole: a document format export
  whose reply carried no file name saved as bare
  "document" with no extension (a PDF that opens nowhere),
  and a malformed encoded name failed the whole export in
  Documents and Research instead of falling back; the
  generated video/music download was always
  generated-video.mp4 / generated-music.mp3, so two
  generations landed indistinguishable (poster/podcast/
  motion names already carry the person's words).

Rejected with reasons (checked, not defects):
- Use-reviewed-text double confirm: the review button is
  disabled before its confirm (re-checked).
- Design preview width reset: it is a saved setting, not a
  draft pick (re-checked).
- Media local-edit kept numbers capped at 40 characters:
  those fields are numbers only, never words.
- DESIGN.md / index.html / tokens.* names: conventional
  file names the person asked for by that pick; only the
  error-page body and the nameless export were wrong.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_design_example_and_guide_confirms_guarded():
    design = _read("js/features/design/design-studio.js")
    example = design.split("exampleBtns.forEach((btn)")[1].split(
        "briefEl.focus()")[0]
    assert "exampleConfirmOpen = true" in example
    assert example.index("exampleConfirmOpen = true") < example.index(
        "showConfirmDialog")
    guide = design.split("#dsGuideFile').addEventListener")[1].split(
        "guideExport.querySelectorAll")[0]
    assert "guideBusy = true" in guide
    assert guide.index("guideBusy = true") < guide.index(
        "showConfirmDialog")


def test_podcast_episode_switch_confirm_guarded():
    polish = _read("js/features/polish/polish.js")
    switch = polish.rsplit("list.addEventListener('change'", 1)[1].split(
        "[data-pod-create]")[0]
    assert "list.disabled = true" in switch
    assert switch.index("list.disabled = true") < switch.index(
        "confirmDiscardScript")
    assert "changed while you were deciding" in switch


def test_design_downloads_never_save_json_error_pages():
    design = _read("js/features/design/design-studio.js")
    guide = design.rsplit("guideExport.querySelectorAll", 1)[1].split(
        "const refreshBtn")[0]
    assert "application/json" in guide
    assert "format !== 'json'" in guide
    assert guide.index("application/json") < guide.index(
        "downloadBlob(blob")
    html = design.split("downloadBtn.addEventListener")[1].split(
        "function dispose")[0]
    assert "application/json" in html
    assert html.index("application/json") < html.index(
        "downloadBlob(html")


def test_kept_link_drafts_strip_compound_secret_spellings():
    drafts = _read("js/shared/inline_editor_back.js")
    save = drafts.split("function saveFormDraft")[1].split(
        "function restoreFormDraft")[0]
    # Compound names are judged by their parts, so
    # secret_key / auth_token / x-api-key strip while a
    # benign author/monkey part is kept whole.
    # RAZ-D superseded: dotted names split too (api.key).
    assert "split(/[-_.:" in save  # RBA-D wider separators
    for part in ("'secret'", "'token'", "'auth'", "'key'",
                 "'session'", "'code'"):
        assert part in save, part


def test_document_export_fallback_name_has_extension():
    hub = _read("js/features/create/hub.js")
    part = hub.split("exportMenu?.querySelectorAll('[data-export]')")[1]
    part = part.split("[data-doc-print]")[0]
    assert "exportedTitle" in part
    # RAX-D superseded: a nameless handout is a PDF, so the
    # fallback extension is mapped, not the pick's own word.
    assert "${fallbackBase}.${fallbackExt}" in part
    # A malformed encoded name falls back, never fails.
    assert "catch" in part.split("const disposition")[1].split(
        "const url")[0]


def test_research_export_malformed_name_falls_back():
    research = _read("js/features/knowledge/research.js")
    part = research.split("const makeButton")[1].split(
        "makeButton('Download report (Markdown)'")[0]
    name_part = part.split("const disposition")[1].split(
        "downloadBlob(blob, name)")[0]
    assert "catch" in name_part
    assert "slug" in name_part


def test_generated_media_download_named_from_prompt():
    studio = _read("js/features/media/studio.js")
    part = studio.split("select('#genCreate').addEventListener")[1]
    assert "generated-video.mp4" not in part
    assert "generated-music.mp3" not in part
    assert "submittedPrompt" in part
