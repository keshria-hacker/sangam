"""Round AX lane D: create journeys — fresh variants beyond AW.

Defects reproduced before fixing:
- Guarded downloads / exports whole: a 200 error page in a
  shape other than HTML/JSON still saved under the file
  name — application/problem+json, application/problem+xml,
  application/xhtml+xml and plain XML (application/xml /
  text/xml, the shape storage/proxy errors take) — from the
  shared guarded/refused downloads, document format export,
  tracked-Word, research Word/PDF, diagram standalone, data
  report/CSV, poster, podcast render, studio generated
  media, design guide/index.html, and the gallery image
  download (which refused only an empty reply). RAW judge
  closed problem+json/xhtml in shared/downloads.js only.
  The document export also judged HTML/JSON together, so a
  JSON error page saved as the .html export (and an HTML
  error page as a .json one): cross-type, like RAW judge
  fixed in downloads.js. Its nameless fallback also kept
  the pick's own word, so a slides handout (a PDF) saved
  as ``name.handout``, which opens nowhere (RAW-D fallback).
- Keys never stored: a kept link address stripped compound
  secret spellings (RAW-D/judge) but kept one-time-code
  spellings — verification_code, reset_code, login_code,
  magic_code, pin_code, one_time_code, passcode,
  passphrase and a bare pin — and a fragment carrying
  #password= / #otp= / #bearer= / #jwt= / #pin= parts.
  A benign country_code part stays whole.
- Guards / stale naming: diagram paste/file import took
  its snapshot after the replace confirm, so words typed
  while deciding were replaced unnamed (open/template
  already refuse that); a file import overtaken by typing
  also returned in silence.

Rejected with reasons (checked, not defects):
- Writing-polish draft unstored: that panel promises
  nothing is stored; it warns on unload instead (re-checked).
- Design preview width reset: a saved setting, not a draft
  pick (RAW-D, re-checked).
- Text/plain error pages: plain text is the real file for
  the Markdown/text/CSV/subtitle picks beside these, so
  only the never-a-file shapes above are refused.
- SVG exports: the real file is image/svg+xml, never
  application/xml, so refusing plain XML there is safe;
  a genuine .xml/.svg original download keeps its file.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"

ERROR_TYPES = (
    "application/problem+json",
    "application/problem+xml",
    "application/xhtml+xml",
    "application/xml",
    "text/xml",
)


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_shared_downloads_refuse_xml_error_pages():
    downloads = _read("js/shared/downloads.js")
    # RAZ-D superseded: the guarded link and the shared
    # refuse helper are one judge now, called on both paths.
    for marker in ERROR_TYPES:
        assert downloads.count(marker) >= 1, marker
    assert "refuseErrorPage(blob, name)" in downloads
    # A genuine .xml/.svg original keeps its file.
    assert "ext !== 'xml'" in downloads
    assert "ext !== 'svg'" in downloads


def test_create_exports_refuse_xml_error_pages():
    surfaces = [
        ("js/features/create/diagrams.js",
         "async function exportStandalone", "download(exportedName"),
        ("js/features/create/data_analysis.js",
         "#daReportLink", "downloadBlob(blob, name)"),
        ("js/features/create/revision_diff.js",
         "[data-review-word]", "link.click()"),
        ("js/features/knowledge/research.js",
         "const makeButton", "downloadBlob(blob, name)"),
        ("js/features/design/poster-canvas.js",
         "async function download(kind)", "downloadBlob(blob, name)"),
        ("js/features/polish/polish.js",
         "[data-pod-render]", "createObjectURL"),
        ("js/features/media/studio.js",
         "fileRes.ok ? await fileRes.blob()", "createObjectURL"),
    ]
    for rel, start, landed in surfaces:
        part = _read(rel).split(start, 1)[1]
        for marker in ERROR_TYPES:
            assert marker in part, (rel, marker)
            assert part.index(marker) < part.index(landed), (
                rel, marker)


def test_design_downloads_refuse_xml_error_pages():
    design = _read("js/features/design/design-studio.js")
    guide = design.rsplit("guideExport.querySelectorAll", 1)[1].split(
        "const refreshBtn")[0]
    for marker in ERROR_TYPES:
        assert marker in guide, marker
        assert guide.index(marker) < guide.index("downloadBlob(blob")
    html = design.split("downloadBtn.addEventListener")[1].split(
        "function dispose")[0]
    for marker in ERROR_TYPES:
        assert marker in html, marker
        assert html.index(marker) < html.index("downloadBlob(html")


def test_image_download_never_saves_error_page():
    image = _read("js/features/image/image.js")
    part = image.split('[data-act="download"]')[1].split(
        "Recipe detail")[0]
    for marker in ("text/html", "application/json") + ERROR_TYPES:
        assert marker in part, marker
        assert part.index(marker) < part.index("createObjectURL"), marker


def test_document_export_cross_type_and_handout_name():
    hub = _read("js/features/create/hub.js")
    part = hub.split("exportMenu?.querySelectorAll('[data-export]')")[1]
    part = part.split("[data-doc-print]")[0]
    for marker in ERROR_TYPES:
        assert marker in part, marker
        assert part.index(marker) < part.index("link.click()"), marker
    # Cross-type: HTML only saves as the web-page pick, JSON
    # only as a JSON pick — never either under the other.
    assert "b.dataset.export !== 'html'" in part
    assert "b.dataset.export !== 'json'" in part
    # A nameless handout is a PDF, not a .handout file.
    assert "=== 'handout'" in part
    assert "'pdf' : b.dataset.export" in part
    assert "${fallbackBase}.${fallbackExt}" in part


def test_kept_link_drafts_strip_one_time_code_spellings():
    drafts = _read("js/shared/inline_editor_back.js")
    save = drafts.split("function saveFormDraft")[1].split(
        "function restoreFormDraft")[0]
    for marker in ("'passcode'", "'passphrase'",
                   "'verificationcode'", "'resetcode'",
                   "'logincode'", "'magiccode'", "'pincode'",
                   "'onetimecode'", "'verification'",
                   "'reset'", "'magic'", "'pin'"):
        assert marker in save, marker
    # Benign country_code stays: code strips only with a
    # one-time-code neighbour, never by itself as a part.
    assert "parts.includes('code')" in save
    # Fragment secrets beyond token/key/secret/auth/session.
    hash_part = save.split("url.hash")[0].rsplit("if (", 1)[1]
    for marker in ("password", "otp", "bearer", "jwt",
                   "private", "passcode"):
        assert marker in hash_part, marker


def test_diagram_import_words_while_deciding_kept():
    diagrams = _read("js/features/create/diagrams.js")
    paste = diagrams.split("[data-diag-import-paste]")[1].split(
        "importInput.addEventListener")[0]
    assert paste.index("const snapshot = editor.value") < paste.index(
        "confirmReplace()")
    assert "changed while you were deciding" in paste
    assert paste.index("changed while you were deciding") < paste.index(
        "importIr(format")
    file_part = diagrams.split("importInput.addEventListener")[1].split(
        "[data-diag-export-source]")[0]
    assert file_part.index("const before = editor.value") < (
        file_part.index("confirmReplace()"))
    assert "changed while you were deciding" in file_part
    assert file_part.index(
        "changed while you were deciding") < file_part.index(
        "await file.text()")
    # Typing during the import itself is named, not silent.
    assert "changed while importing" in file_part
