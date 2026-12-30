"""Round BA lane D: create stale/downloads/double-confirm/
draft-secret/exports — fresh variants beyond AZ.

Defects reproduced before fixing:

- Downloads/exports whole: the shared judge refused only
  text/plain cross-type bodies, so a 200 text/csv,
  text/markdown, text/css, JavaScript or YAML error body
  still saved under a known binary/structured name
  (.pdf/.png/.zip/.json); fresh known names (woff/otf,
  rar/bz2/xz, msi/deb/rpm, jar/wasm, glb, heif/tif,
  mpg/m4v/opus/midi, sqlite3/feather) saved plain and
  type-less error bodies, while genuine plain-text names
  (.ics/.vcf/.eml/.rst/.sql/.diff/.ass/.m3u8 and code
  names) were refused as error pages. MIME parameters and
  case were judged raw. The same plain/type-less hole
  stood in the research Word/PDF, design-token (JSON pick
  plain; every pick type-less), inspector bundle, email
  attachment, project/package JSON, runs PNG and calendar
  .ics (type-less; plain is genuine there) exports.
- Double-confirm: the eager confirm shim queued a second
  ask behind the lazy dialog load instead of answering
  cancel at once, and the prompt-variables dialog had no
  one-at-a-time guard at all — a double press stacked two
  fill-in dialogs and could submit twice.
- Kept-draft secret stripping: joined compounds
  (sessiontoken, authtoken, webhooksecret, masterpassword,
  signingkey), bracket-inner names (user[password],
  data[api_key]), digit suffixes (token2, oauth2),
  colon/slash/pipe/space separators (api:key, api/key),
  matrix path parts (;token=, ;cfid=, ;cftoken=,
  ;ASP.NET_SessionId=), passkey/salt parts, and nested
  credentials without a scheme or query mark
  (?next=//user:pass@host, ?next=api_key=...) were all
  kept whole. Benign author/monkey/keyboard/tokenizer/
  secretary/country_code parts stay whole.
- Stale-earlier naming: poster Open snapshot the page but
  not the saved-poster pick, and its second discard
  confirm took no deciding snapshot, so a pick/page/title
  change while deciding or fetching was discarded unnamed
  when the earlier poster opened; project Export took its
  pick/contents snapshot before the confirm but never
  re-checked it, and the button stayed live while
  deciding, so a changed pick exported the earlier project
  unnamed.

Rejected with reasons (checked, not defects):
- ``application/octet-stream`` error bodies: also a genuine
  binary download type (AZ-D reject stands).
- Plain text on the calendar .ics, design Markdown/CSS and
  inspector Markdown picks: plain is the real file there;
  only type-less (and plain for the JSON picks) refuses.
- ``passwordless`` / ``tokenizer`` / ``secretary`` names:
  ordinary words, not secret carriers; the joined rule
  judges secret suffixes, never prefixes.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def _seg(text, start, end):
    return text.split(start, 1)[1].split(end, 1)[0]


def test_shared_downloads_cross_type_text_and_fresh_names():
    src = _read("js/shared/downloads.js")
    seg = _seg(src, "PLAIN_FILE_EXTS", "export function downloadText")
    # MIME judged without parameters or case.
    assert "split(';')[0]" in seg
    assert "toLowerCase()" in seg
    # Cross-type text bodies refuse under known names; the
    # matching text name keeps its genuine file.
    assert "TEXT_TYPE_EXTS" in seg
    for mime in ("'text/csv'", "'text/markdown'", "'text/css'",
                 "'text/javascript'", "'application/javascript'",
                 "'text/yaml'", "'text/calendar'"):
        assert mime in seg, mime
    assert "KNOWN_FILE_EXTS.has(ext)" in seg
    # Fresh known binary/structured names refuse plain and
    # type-less error bodies like the names before them.
    for ext in ("'woff'", "'otf'", "'rar'", "'bz2'", "'xz'",
                "'msi'", "'deb'", "'rpm'", "'jar'", "'wasm'",
                "'glb'", "'heif'", "'tif'", "'mpg'", "'m4v'",
                "'opus'", "'midi'", "'sqlite3'", "'feather'"):
        assert ext in seg, ext
    # Genuine plain-text names keep their file.
    for ext in ("'ics'", "'vcf'", "'eml'", "'rst'", "'sql'",
                "'diff'", "'patch'", "'ass'", "'m3u8'",
                "'vue'", "'svelte'", "'graphql'", "'proto'"):
        assert ext in seg, ext


def test_export_sites_plain_and_typeless_error_bodies():
    research = _seg(_read("js/features/knowledge/research.js"),
                    "const blob = await res.blob();",
                    "const disposition = res.headers")
    assert "text/plain" in research
    assert "blob.type === ''" in research
    design = _seg(_read("js/features/design/design-studio.js"),
                  "const blob = await res.blob();",
                  "downloadBlob(blob, format ===")
    # Plain genuine for Markdown/CSS, error for Colours JSON.
    assert "text/plain" in design
    assert "format === 'json'" in design
    assert "blob.type === ''" in design
    inspector = _seg(_read("js/features/inspector/inspector.js"),
                     "const blob = await response.blob();",
                     "const url = URL.createObjectURL(blob);")
    assert "text/plain" in inspector
    assert "format !== 'md'" in inspector
    assert "blob.type === ''" in inspector
    email = _seg(_read("js/features/email/email.js"),
                 "data-email-att", "const url = URL.createObjectURL(blob);")
    assert "text/plain" in email
    assert "!blob.type" in email
    projects = _seg(_read("js/features/knowledge/projects.js"),
                    "[data-export]", "const url = URL.createObjectURL(blob);")
    assert "text/plain" in projects
    assert "blob.type === ''" in projects
    package = _seg(_read("js/features/settings/distribution.js"),
                   "[data-pkg-export]", "rememberPackage")
    assert "text/plain" in package
    assert "blob.type === ''" in package
    runs = _seg(_read("js/features/runs/runs.js"),
                "export-png", "const url = URL.createObjectURL(blob);")
    assert "text/plain" in runs
    assert "blob.type === ''" in runs
    calendar = _seg(_read("js/features/calendar/calendar.js"),
                    "/calendar/export.ics",
                    "const a = document.createElement('a');")
    # Plain is genuine .ics text; a type-less body is not.
    assert "blob.type === ''" in calendar


def test_double_confirm_shim_and_prompt_variables_one_at_a_time():
    shim = _read("js/shared/confirm.js")
    # A second ask while one is pending (lazy load included)
    # answers cancel at once, never queues behind the first.
    assert "confirmPending" in shim
    assert "Promise.resolve(false)" in shim
    assert shim.index("confirmPending") < shim.index("import(")
    prompt = _read("js/shared/prompt_variables.js")
    assert "promptVariablesOpen" in prompt
    assert "Promise.resolve(null)" in prompt
    seg = _seg(prompt, "export function fillPromptVariables",
               "return new Promise")
    assert "promptVariablesOpen" in seg


def test_kept_draft_secret_fresh_spellings():
    src = _read("js/shared/inline_editor_back.js")
    seg = _seg(src, "a session id riding", "if (value !== formDraftDefault")
    # Bracket-inner names judged too (user[password]).
    assert "bracketParts" in seg
    assert "matchAll" in seg
    # Colon/slash/pipe/space separators split like -/_/./ .
    assert "split(/[-_.:" in seg
    # Digit suffixes judged by their name (token2, oauth2).
    assert "replace(/\\d+$/, '')" in seg
    # Joined compounds judged by secret suffix, never prefix
    # (sessiontoken/webhooksecret/masterpassword/signingkey;
    # benign tokenizer/secretary/author stay whole).
    assert "joinedSecret" in seg
    for suffix in ("'token'", "'secret'", "'password'",
                   "'signingkey'", "'passkey'"):
        assert suffix in seg, suffix
    # Fresh secret parts.
    for part in ("'passkey'", "'salt'"):
        assert part in seg, part
    # Matrix path parts beyond session ids.
    for part in ("cfid", "cftoken", "asp\\.net_sessionid"):
        assert part in seg, part
    assert "token|secret|password" in seg
    # Nested credential without scheme or query mark.
    assert "nestedCredential" in seg
    assert "\\\\/\\\\/" in seg or "\\/\\/" in seg
    assert "(?:^|[?&#;])" in seg


def test_stale_poster_open_pick_and_deciding_snapshot():
    poster = _seg(_read("js/features/design/poster-canvas.js"),
                  "$('[data-poster-open]').addEventListener",
                  "$('[data-poster-new]')")
    # Pick snapshot beside the page snapshot; a change while
    # deciding/fetching is named and kept, not opened over.
    assert "pickSnapshot" in poster
    assert "value !== pickSnapshot" in poster
    # Second discard confirm takes its own deciding snapshot.
    assert "decidingJson" in poster
    assert "decidingTitle" in poster
    assert "designJson() !== decidingJson" in poster
    assert "earlier" in poster


def test_stale_project_export_pick_and_guard_before_confirm():
    projects = _seg(_read("js/features/knowledge/projects.js"),
                    "[data-export]",
                    "P3-50 Pack project")
    # Guard before the confirm, like neighbouring exports.
    assert projects.index("button.disabled = true") < projects.index(
        "showConfirmDialog")
    # Pick/contents re-checked after deciding; a change is
    # named and nothing exports.
    assert "projects.value !== id" in projects
    assert "checked !== includeText" in projects
    assert "earlier" in projects
