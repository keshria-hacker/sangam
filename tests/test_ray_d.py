"""Round AY lane D: stale/downloads/guards/drafts/keys/exports.

Fresh beyond AX (which closed XML/problem error pages on the
create/design/media surfaces and one-time-code draft keys):

- Downloads/exports never guarded at all: a 200 error page
  (ended sign-in behind a proxy) still saved as the calendar
  .ics, everyday PDF/photo, email attachment, proof bundle,
  project/package/my-data/workflow-run JSON, diagram PNG,
  usage CSV, and voice-studio audio (which even named the
  error page .wav). Several also saved an empty reply as a
  success. Genuine types stay: JSON exports keep
  application/json, an email .html/.json/.xml attachment
  keeps its file (cross-type, like shared/downloads.js),
  proof Markdown/JSON each keep their own.
- Keys never stored: a kept link still kept seed/mnemonic,
  client_assertion, webhook, authenticator/2fa/two-factor
  and device/user/access/invite/activation-code spellings,
  in query, fragment and the unparseable-link fallback.
  Benign country_code/author parts stay whole (parts rule).
- Guards/stale: diagram Open's second confirm (changes made
  while opening) discarded words typed while deciding that
  confirm unnamed — the AX import twin, one confirm later.

Rejected with reasons (checked, not defects):
- Text/plain error pages on CSV/Markdown picks: plain text
  is a real file there (AX-D), only never-a-file shapes go.
- Attachment-viewer/message media: already type-checked
  (image/audio) before use; lesson narration likewise.
- Knowledge table CSV / life export: built on the device
  from already-parsed data, no error page can enter.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"

FULL = ("text/html", "application/json", "application/problem+json",
        "application/problem+xml", "application/xhtml+xml",
        "application/xml", "text/xml")
# Genuine file is application/json: refuse every other shape.
JSON_GENUINE = ("text/html", "application/problem+json",
                "application/problem+xml", "application/xhtml+xml",
                "application/xml", "text/xml")


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def _seg(text, start, end):
    return text.split(start, 1)[1].split(end, 1)[0]


def test_calendar_and_budget_exports_refuse_error_pages():
    cal = _seg(_read("js/features/calendar/calendar.js"),
               "/calendar/export.ics", "Export failed")
    for marker in FULL:
        assert marker in cal, marker
    assert "blob.size === 0" in cal
    bud = _seg(_read("js/features/settings/budgets.js"),
               "/budgets/usage.csv", "Could not download usage CSV")
    for marker in FULL:
        assert marker in bud, marker
    assert "blob.size === 0" in bud


def test_everyday_pdf_photo_and_runs_png_refuse_error_pages():
    life = _read("js/features/calendar/life.js")
    pdf = _seg(life, "/everyday/pdf", "downloadBlob(blob, 'sangam-pdf.pdf')")
    for marker in FULL:
        assert marker in pdf, marker
    photo = _seg(life, "/everyday/image", "downloadBlob(blob, `sangam-photo.")
    # A photo is an image; an error page named .jpg is refused.
    assert "blob.type.startsWith('image/')" in photo
    runs = _seg(_read("js/features/runs/runs.js"),
                "/diagrams/export-png", "PNG export failed")
    for marker in FULL:
        assert marker in runs, marker
    assert "blob.size === 0" in runs


def test_email_attachment_cross_type_and_empty():
    seg = _seg(_read("js/features/email/email.js"),
               "data-email-att", "Could not download that attachment")
    for marker in FULL:
        assert marker in seg, marker
    # A genuine .html/.json/.xml/.svg attachment keeps its file.
    assert "ext !== 'html'" in seg
    assert "ext !== 'json'" in seg
    assert "ext !== 'xml'" in seg
    assert "blob.size === 0" in seg


def test_json_exports_refuse_error_pages_keep_json():
    cases = [
        ("js/features/knowledge/projects.js",
         "/export${includeText", "sangam-project-"),
        ("js/features/settings/distribution.js",
         "/distribution/packages/export", "link.download = 'sangam-package.json'"),
        ("js/features/settings/personalization_section.js",
         "/user/data-export", "a.download = 'sangam-my-data.json'"),
        ("js/features/workflows/workflows.js",
         "/export`,", "workflow-run-"),
    ]
    for rel, start, end in cases:
        seg = _seg(_read(rel), start, end)
        for marker in JSON_GENUINE:
            assert marker in seg, (rel, marker)
        # The genuine application/json file is not refused.
        assert "startsWith('application/json')" not in seg, rel
    # Empty replies are not successful exports either.
    for rel, start, end in (cases[0], cases[1], cases[3]):
        assert "blob.size === 0" in _seg(_read(rel), start, end), rel


def test_proof_bundle_and_voice_audio_refuse_error_pages():
    proof = _seg(_read("js/features/inspector/inspector.js"),
                 "data-proof-export", "proof-${message.id}")
    for marker in JSON_GENUINE:
        assert marker in proof, marker
    # JSON is genuine only for the JSON pick, never Markdown.
    assert "format !== 'json'" in proof
    voice = _seg(_read("js/features/voice/studio.js"),
                 "/voice/tts", "downloadAudio.download")
    assert "blob.type.startsWith('audio/')" in voice
    assert "blob.size === 0" in voice


def test_kept_link_strips_fresh_secret_spellings():
    src = _read("js/shared/inline_editor_back.js")
    seg = _seg(src, "const secretParts", "if (value !== formDraftDefault")
    for part in ("'seed'", "'mnemonic'", "'assertion'", "'webhook'",
                 "'authenticator'", "'2fa'"):
        assert part in seg, part
    for companion in ("'device'", "'user'", "'access'", "'invite'",
                      "'activation'"):
        assert companion in seg, companion
    for joined in ("'seedphrase'", "'devicecode'", "'usercode'",
                   "'accesscode'", "'invitecode'", "'activationcode'",
                   "'clientassertion'", "'twofactor'"):
        assert joined in seg, joined
    # Fragment and unparseable-link fallback judge the same names.
    assert "seed|mnemonic" in seg
    assert "device[-_]?code" in seg
    assert seg.count("authenticator") >= 3


def test_diagram_open_second_confirm_keeps_newer_words():
    seg = _seg(_read("js/features/create/diagrams.js"),
               "Discard the changes you just made?",
               "replaceSource(data.content")
    # Snapshot taken for that confirm; typing while deciding
    # is named and kept, never discarded unnamed.
    assert "decidingSnapshot" in seg
    assert "editor.value !== decidingSnapshot" in seg
    assert "kept" in seg
