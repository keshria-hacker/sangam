"""Round AZ lane D: create journeys — fresh variants beyond AY.

Defects reproduced before fixing:

- Exports whole / guarded downloads refuse error bodies: the
  RAX-judge ``+xml`` suffix guard also matches the genuine
  ``image/svg+xml`` file, so the standalone diagram SVG and
  the poster SVG always came back "error page" and never
  downloaded (a stored gallery SVG likewise). The other side
  of the same guard: a 200 ``text/plain`` (or type-less)
  error body still saved under binary/known names — document
  PDF/Word/Excel/slides/HTML exports (plain is real only for
  the Markdown/Text/CSV picks), diagram/poster PNG/JPG/SVG,
  tracked Word, the data report/CSV (type-less; plain is the
  real file there), the gallery picture, and every guarded
  media/original/conversation download whose name is a known
  binary or structured file. Plain stays whole for genuine
  text names (txt/md/csv/log/subtitles/code).
- Double-confirm: confirms guarded per caller only, so a
  second path (Back, tab, another button) stacked a second
  modal over the first; and the Ollama model Delete confirm
  took no guard at all, so a double-click opened two and
  could delete twice. One confirm at a time, centrally, plus
  the model-delete guard before its confirm.
- Kept-draft secret stripping: plural spellings
  (api_keys, access_tokens, client_secrets, backup_codes),
  acronym-joined names (APIToken, JWTToken, SAMLResponse),
  dotted/bracket names (api.key, token[]), dsn/hmac and
  connection-string spellings, a ``;jsessionid=`` path part,
  and a nested credential inside a benign-named value
  (?next=https://user:pass@host) were all kept whole.
  Benign author/monkey/country_code/postal_code/keyboard
  parts stay whole (parts rule, singularised).
- Stale-earlier naming: diagram Open snapshot only the
  editor, so a name typed (or a different saved pick made)
  while deciding/fetching was discarded unnamed when the
  earlier pick opened; creating a document while typing
  more said a plain "created" with no word that it was not
  opened and where it lives; the model Delete confirm
  deleted the earlier name after the box changed unnamed.

Rejected with reasons (checked, not defects):
- ``application/octet-stream`` error bodies: that is also a
  genuine binary download type, so it cannot be refused by
  type alone; plain/type-less bodies are the refused shapes.
- Text/plain on the data report/CSV and Markdown/Text/CSV
  document picks: plain text is the real file there.
- A type-less body under an unknown/no extension in the
  guarded downloads: no known file shape to judge against.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def _seg(text, start, end):
    return text.split(start, 1)[1].split(end, 1)[0]


def test_genuine_svg_exports_land_whole():
    diag = _seg(_read("js/features/create/diagrams.js"),
                "async function exportStandalone", "download(exportedName")
    # image/svg+xml is the genuine standalone SVG, not an
    # error page; the +xml guard must exempt the SVG pick.
    assert "image/svg+xml" in diag
    assert "kind !== 'svg'" in diag
    poster = _seg(_read("js/features/design/poster-canvas.js"),
                  "async function download(kind)", "downloadBlob(blob, name)")
    assert "image/svg+xml" in poster
    assert "kind !== 'svg'" in poster
    image = _seg(_read("js/features/image/image.js"),
                 "data-act=\"download\"", "a.download = img.filename")
    assert "svg" in image
    assert "image/svg+xml" in image


def test_plain_and_typeless_error_bodies_refused_create_exports():
    hub = _seg(_read("js/features/create/hub.js"),
               "const blob = await res.blob();",
               "const disposition = res.headers")
    # Plain is genuine only for Markdown/Text/CSV picks.
    assert "text/plain" in hub
    for fmt in ("'md'", "'txt'", "'csv'"):
        assert fmt in hub, fmt
    assert "blob.type === ''" in hub
    diag = _seg(_read("js/features/create/diagrams.js"),
                "async function exportStandalone", "download(exportedName")
    assert "text/plain" in diag
    assert "blob.type === ''" in diag
    poster = _seg(_read("js/features/design/poster-canvas.js"),
                  "async function download(kind)", "downloadBlob(blob, name)")
    assert "text/plain" in poster
    assert "blob.type === ''" in poster
    word = _seg(_read("js/features/create/revision_diff.js"),
                "data-review-word", "const disposition")
    assert "text/plain" in word
    assert "blob.type === ''" in word
    data = _seg(_read("js/features/create/data_analysis.js"),
                "#daReportLink", "const base = String(runDatasetName")
    # Report/CSV: plain is the real file, type-less is not.
    assert "blob.type === ''" in data
    image = _seg(_read("js/features/image/image.js"),
                 "data-act=\"download\"", "a.download = img.filename")
    assert "text/plain" in image
    assert "blob.type === ''" in image


def test_guarded_downloads_plain_and_typeless_cross_type():
    src = _read("js/shared/downloads.js")
    # One shared judge for guarded links and named exports.
    assert src.count("refuseErrorPage(blob,") >= 3
    seg = _seg(src, "PLAIN_FILE_EXTS", "export function downloadText")
    assert "text/plain" in seg
    for ext in ("'txt'", "'md'", "'csv'", "'log'", "'srt'", "'vtt'"):
        assert ext in seg, ext
    # Type-less bodies refuse only under known binary names.
    assert "!mime" in seg  # RBA-D normalised MIME
    for ext in ("'mp4'", "'png'", "'pdf'", "'zip'", "'json'"):
        assert ext in seg, ext
    # Genuine SVG/XML names keep their file.
    assert "ext !== 'svg'" in seg


def test_double_confirm_one_at_a_time_and_model_delete_guard():
    shim = _read("js/shared/confirm_dialog.js")
    # A second confirm while one is open never stacks: it
    # answers cancel, so the first decision stands alone.
    assert "confirmOpen" in shim
    assert "Promise.resolve(false)" in shim
    fit = _seg(_read("js/features/create/fit.js"),
               "async function changeLocalModel",
               "Deleting ${model}")
    # Guard before the confirm, like every neighbouring one.
    assert "modelAction = { model }" in fit
    assert fit.index("modelAction = { model }") < fit.index(
        "showConfirmDialog")
    # A name changed while deciding is named and kept.
    assert "ollamaModel.value.trim() !== model" in fit
    assert "earlier" in fit


def test_kept_draft_secret_fresh_spellings():
    src = _read("js/shared/inline_editor_back.js")
    seg = _seg(src, "bracket array names", "if (value !== formDraftDefault")
    # Acronym-joined names judged by parts (APIToken etc.).
    assert "([A-Z]+)([A-Z][a-z])" in seg
    # Dotted names split like hyphen/underscore ones.
    assert "split(/[-_.:" in seg  # RBA-D wider separators
    # Plural parts singularised (api_keys, backup_codes).
    assert "singular" in seg
    # Fresh secret spellings.
    for part in ("'dsn'", "'hmac'"):
        assert part in seg, part
    for joined in ("'connectionstring'", "'databaseurl'",
                   "'sentrydsn'"):
        assert joined in seg, joined
    # Bracket array names (token[]) judged by their name.
    assert "replace(/\\[.*\\]$/, '')" in seg
    # A session id riding in the path is stripped too.
    assert "jsessionid" in seg
    # A credential nested in a benign-named value goes too.
    assert "nestedCredential" in seg
    # Fragment and unparseable-link fallback judge dsn/hmac.
    assert seg.count("dsn") >= 3
    assert seg.count("hmac") >= 3


def test_stale_earlier_naming_diagram_open_and_create():
    diag = _seg(_read("js/features/create/diagrams.js"),
                "querySelector('[data-diag-open]')",
                "querySelector('[data-diag-copy]')")
    # Name and pick snapshot beside the editor snapshot; a
    # change while deciding/fetching is named and kept.
    assert "nameSnapshot" in diag
    assert "pickSnapshot" in diag
    assert "nameInput.value !== nameSnapshot" in diag
    assert "savedSel.value !== pickSnapshot" in diag
    hub = _seg(_read("js/features/create/hub.js"),
               "async function createArtifact",
               "// ---------------------------------------------------------------- editor")
    # Created while typing more: named, and where it lives.
    assert "Saved outputs" in hub
    assert "earlier" in hub
