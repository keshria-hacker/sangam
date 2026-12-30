"""FIX19-CONTENT pins: deliberate confirms, plain toasts/errors,
honest composer menus, real plurals, visible busy state.

Before (HEAD e8478332): non-destructive confirms (Import, Download,
Restore, Share, Send, Use reviewed text) rendered a red danger
button because showConfirmDialog defaults danger=true; a toast
handed an Error object showed "ApiError: ..." and dismissed at once
(reading time was NaN); focus moving inside a toast re-armed its
dismissal; evicting the focused toast dropped focus to <body>;
busy aria-disabled buttons looked enabled and silently ignored
clicks outside two screens; slash commands for unavailable modes
vanished from the menu with no reason; trigger hint rows ("No
skills found", "#https://...") were selectable and inserted
nonsense text; 73 manual res.ok sites threw raw detail / "HTTP 500"
past the plain-wording map; ~45 beginner counts read "file(s)";
no <noscript> message; code line numbers sat below AA contrast.
"""
import gzip
import re
import subprocess
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"


def read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def js_files():
    return [p for p in (FE / "js").rglob("*.js") if "vendor" not in str(p)]


def test_non_destructive_confirms_are_not_red():
    # Executable audit: a confirm whose label is plainly not
    # destructive must opt out of the danger default.
    safe = {"Import", "Download", "Download anyway", "Restore",
            "Send now", "Use reviewed text", "Share by link"}
    offenders = []
    for path in js_files():
        text = path.read_text(encoding="utf-8", errors="ignore")
        for match in re.finditer(r"showConfirmDialog\(", text):
            depth, j = 0, match.end()
            while j < len(text):
                if text[j] == "{":
                    depth += 1
                elif text[j] == "}":
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            body = text[match.end():j]
            label = re.search(r"confirmLabel:\s*'([^']+)'", body)
            if label and label.group(1) in safe and "danger" not in body:
                offenders.append((path.name, label.group(1)))
    assert offenders == []


def test_toast_normalises_errors_and_keeps_focus():
    toast = read("js/shared/toast.js")
    assert "plainToastText" in toast
    assert "value instanceof Error" in toast
    assert "Number.isFinite(duration)" in toast
    # Focus moving inside the toast must not re-arm dismissal.
    assert "toast.contains(event.relatedTarget)" in toast
    # Evicting the focused toast returns focus.
    assert "_returnFocus" in toast
    # The one caller that handed over the Error object itself.
    chat = read("js/features/chat/chat.js")
    assert "showError(err," not in chat
    assert "Could not ingest" not in chat


def test_busy_buttons_look_busy_and_noscript():
    css = read("css/style.css")
    assert 'button[aria-disabled="true"]:not(.popover-option)' in css
    assert ".slash-item[aria-disabled=\"true\"]" in SURFACES
    # Code line numbers: tertiary text at 0.6 opacity was below AA.
    # FIX48-D: the dead .hljs-ln block is gone; the live gutter is
    # .code-line-number (secondary text, no opacity dimming).
    assert ".hljs-ln" not in css
    block = css.split(".code-block .code-line-number{", 1)[1].split("}", 1)[0]
    assert "opacity" not in block
    assert "color:var(--text-secondary)" in block
    assert "<noscript>" in read("index.html")
    assert "Sangam needs JavaScript" in read("index.html")


def test_slash_menu_explains_unavailable_modes():
    slash = read("js/features/composer/slash.js")
    # Unavailable commands stay in the menu with their reason.
    assert "items = commands.filter((c) => c.cmd.startsWith(query));" in slash
    assert "unavailable: () => modeUnavailableReason('think')" in slash
    assert "is not available yet" in slash
    assert 'aria-disabled="true"' in slash
    assert "Enter or Tab select" in slash
    # Lands on the first command that can actually run.
    assert "items.findIndex((c) => selectable(c) && !c.unavailable?.())" in slash


def test_trigger_hint_rows_do_not_insert_nonsense():
    triggers = read("js/features/composer/triggers.js")
    assert "item.disabled" in triggers
    assert "disabled: true" in triggers
    assert "ingest" not in triggers.lower().split("function run")[1]
    assert "Save this web page into Knowledge" in triggers
    assert "Enter or Tab select" in triggers


def test_manual_api_errors_speak_plainly():
    # No manual site may throw a bare status code past the map.
    offenders = []
    for path in js_files():
        text = path.read_text(encoding="utf-8", errors="ignore")
        if re.search(r"throw new Error\([^)]*(HTTP \$\{|failed \(\$\{)",
                     text):
            offenders.append(path.name)
        if "plainApiMessage(" in text and path.name != "http.js":
            # downloads.js lives in shared/ itself, so its
            # honest import is './http.js'; elsewhere the
            # shared/http.js path is required.
            assert re.search(
                r"import \{[^}]*plainApiMessage[^}]*\} "
                r"from '(?:[^']*shared/http\.js|\./http\.js)'",
                text), path
    assert offenders == []
    out = subprocess.run(
        ["node", "-e",
         "import('./mainfiles/frontend/js/shared/http.js').then(m=>"
         "console.log(m.plainApiMessage(500,'raw detail'),'|',"
         "m.plainApiMessage(422,'Name is required')))"],
        cwd=ROOT, capture_output=True, text=True, timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    assert "raw detail" not in out.stdout
    assert "Name is required" in out.stdout


def test_real_plurals_on_beginner_surfaces():
    out = subprocess.run(
        ["node", "-e",
         "import('./mainfiles/frontend/js/shared/utils.js').then(m=>"
         "console.log(m.plural(1,'file'),m.plural(3,'file'),"
         "m.plural(0,'device')))"],
        cwd=ROOT, capture_output=True, text=True, timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "1 file 3 files 0 devices"
    for rel in ("js/features/email/email.js",
                "js/features/create/fit.js",
                "js/features/knowledge/notebooks.js",
                "js/features/settings/devices.js",
                "js/features/voice/studio.js",
                "js/features/workflows/workflows.js",
                "js/features/create/spreadsheet.js"):
        assert not re.search(r"[A-Za-z]+\(s\)", read(rel)), rel


def test_search_overlay_plain_labels_and_empty_state():
    polish = read("js/features/polish/polish.js")
    assert "FOCUS_LABELS" in polish
    assert "provider ${data.provider}" not in polish
    assert "No web results for this search" in polish


def test_first_load_within_budget():
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [FE / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    files = list(seen) + [FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    source_gz = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                    for p in files)
    # Base e8478332 measured 446,367; budget 455,000 unchanged.
    assert source_gz <= 455_000, source_gz
