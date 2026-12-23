"""FIX18-CONTENT pins: stale identity, complete shortcuts help,
keyboard-reachable file pickers, stable switch names, plain errors
on the streaming path, announced status, deliberate confirm labels.

Before (HEAD 8ba9f8bb): the PWA manifest still sold a "Universal AI
Chat Platform" for "every LLM provider" with a near-black splash
(#121315) against the Paper-light default; the shortcuts dialog
omitted 6 of 35 rebindable actions (search-everything, the help
itself, Alt+2..5 collapsed into the Alt+1 row so rebinding them
never showed) and claimed only Ctrl+Enter sends; forgot/reset
password steps were not forms, so Enter in a field did nothing, and
the auth dialog kept the sign-in name on those steps; the loading
sub-line claimed a "secure connection" even on plain http; streaming
chat errors bypassed the plain-wording map, so a raw 5xx detail or
"Internal Server Error" could reach the reader; 8 import labels
wrapped a hidden file input, unreachable by keyboard; switch
checkboxes flipped Enable/Disable in their name while also reporting
checked; automations said "New connection" then "New integration",
"Last fired"; distribution Revoke confirms had a "Delete" button;
avatar/voice-engine status lines updated silently; setup showed
Ink-dark as the current theme on a Paper-light install, lowercase
provider ids when the list failed to load, and Enter in the API-key
field did nothing; beginner copy used file(s)/note(s)/KiB/MiB; a
long error toast vanished in the same 4.2s as "Saved"; the
knowledge-sources count was title-only; the prose Show/Hide toggle
kept a "Show details" name while open.
"""
import gzip
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"


def read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_manifest_matches_paper_identity():
    manifest = json.loads(read("manifest.json"))
    assert manifest["name"] == "Sangam — your all-in-one AI workspace"
    assert "LLM" not in manifest["description"]
    assert manifest["theme_color"] == manifest["background_color"] == "#F3EDE0"
    assert "Universal AI Chat Platform" not in read("index.html")
    assert "Universal AI Chat Platform" not in read("js/app.js")
    assert "Universal AI Chat Platform" not in read("css/style.css")


def test_shortcuts_dialog_lists_every_rebindable_action():
    index = read("index.html")
    rows = re.findall(r'data-shortcut-action="([^"]+)"', index)
    actions = re.findall(r"\{ id: '([^']+)'", read("js/shared/shortcuts.js"))
    assert sorted(rows) == sorted(actions), (rows, actions)
    assert "Enter also sends on wide screens, by default" in index


def test_auth_steps_keyboard_and_dialog_name():
    index, auth = read("index.html"), read("js/features/auth/auth.js")
    assert "Establishing secure connection" not in index
    assert 'id="authForgotTitle"' in index and 'id="authResetTitle"' in index
    assert "aria-labelledby', 'authForgotTitle'" in auth
    assert "aria-labelledby', 'authResetTitle'" in auth
    assert "e.key === 'Enter' && e.target.matches('input')" in auth
    assert "Your providers and conversations" not in auth
    assert "Click or tap anywhere, or press Enter, to continue" in index
    assert "Click or tap anywhere, or press Enter, to continue" in \
        read("js/shared/i18n_catalogue.js")


def test_streaming_errors_speak_plainly():
    http = read("js/shared/http.js")
    assert http.count("plainApiMessage(") == 3  # definition + both paths
    stream = http.split("streamChatCompletion", 1)[1]
    assert "plainApiMessage(response.status, detail" in stream
    assert "String(detail)" not in stream


def test_file_picker_labels_are_keyboard_reachable():
    bad = []
    for path in sorted(FE.glob("js/**/*.js")):
        if "vendor" in str(path):
            continue
        text = path.read_text(encoding="utf-8")
        for m in re.finditer(
                r'<label class="btn[^>]*>.*?<input type="file"[^>]*>',
                text, re.S):
            tag = m.group(0)
            if " hidden" in tag or 'class="hidden"' in tag:
                bad.append(f"{path.name}: {tag[-90:]}")
            assert "sr-only" in tag, tag
    assert not bad, bad
    css = read("css/style.css")
    assert 'label:has(>input.sr-only[type="file"]):focus-within' in css
    assert ".switch{min-height:44px;align-items:center;}" in css


def test_switch_names_are_stable_subjects():
    for rel in ("js/features/automations/ui.js",
                "js/features/library/library.js",
                "js/features/library/tools.js",
                "js/features/routing/routes.js"):
        text = read(rel)
        assert "aria-label=\"${" not in text or "Disable' : 'Enable'" not in \
            text.split("aria-label=")[1][:120], rel
    auto = read("js/features/automations/ui.js")
    for label in ("Trigger ${escapeHtml(t.name)} on",
                  "Automation ${escapeHtml(a.name)} on",
                  "Connection ${escapeHtml(it.name)} on",
                  "Delete connection ${escapeHtml(it.name)}"):
        assert label in auto, label
    assert "New integration" not in auto and "Last fired" not in auto
    assert "Next fire" not in auto and "(unnamed" not in auto


def test_distribution_confirms_and_plain_copy():
    dist = read("js/features/settings/distribution.js")
    for label in ("Revoke link", "Revoke everything", "Revoke widget",
                  "Delete dataset"):
        assert f"confirmLabel: '{label}'" in dist, label
    assert "Annotation evals" not in dist
    assert "Test sets from your ratings" in dist
    assert "page(s)" not in dist and "widget(s)" not in dist


def test_status_lines_announce():
    assert 'data-avatar-status role="status"' in \
        read("js/features/settings/preferences_section.js")
    assert 'data-voice-engine-status role="status"' in \
        read("js/features/voice/voice.js")
    surface = read("js/shared/surface.js")
    assert "${open ? 'Hide' : 'Show'} details:" in surface
    assert "field.type === 'number'" in surface


def test_setup_shows_real_theme_and_named_providers():
    setup = read("js/features/setup/setup.js")
    assert '<option value="contrast">High contrast</option>' in setup
    assert "includes(getSetting('theme')) ? getSetting('theme') : 'light'" in setup
    assert "label: pid" not in setup and "'OpenAI'" in setup
    assert "private AI workspace" not in setup
    assert "under two minutes" not in setup
    assert "keyInput.addEventListener('keydown'" in setup
    assert "local model(s)" not in setup


def test_tables_scope_headers():
    teams = read("js/features/teams/teams.js")
    assert '<th scope="col">Agent</th>' in teams
    assert '<span class="sr-only">Actions</span>' in teams
    hub = read("js/features/create/hub.js")
    assert '<th scope="col">Rule</th>' in hub
    assert '<th scope="row">${escapeHtml(rule)}</th>' in hub


def test_beginner_plurals_units_and_sources_name():
    chat = read("js/features/chat/chat.js")
    for stale in ("note(s)", "folder(s)", "source(s)", "file(s)",
                  "KiB", "MiB", "PCM WAV"):
        assert stale not in chat, stale
    assert "btn.setAttribute('aria-label', btn.title)" in chat
    life = read("js/features/calendar/life.js")
    assert "notification(s)" not in life and "page(s)" not in life
    panels = read("js/features/chat/chat_panels.js")
    assert "version(s)" not in panels and "citation(s)" not in panels


def test_toast_reading_time_scales():
    toast = read("js/shared/toast.js")
    assert "duration ??=" in toast and "12000" in toast


def test_first_load_does_not_grow():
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
    assert source_gz <= 455_000, source_gz  # first-load budget, never raised  # fix17 seam pin; must not grow
