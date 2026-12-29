"""FIX17-CONTENT pins: label-in-name, repeated row buttons, announced
status text, pressed state, plain first-impression copy.

Before (static probe of index.html + js/**, HEAD 4538e10e): 51 buttons
whose aria-label did not contain their visible words (voice-control
users say what they see — WCAG 2.5.3 label-in-name), e.g. visible
"Work it out" announced as "Work out the money answer", visible
"Speak" as "Read aloud", visible "Run now" as "Run automation X now".
Repeated one-word row buttons announced identically (spreadsheet
Edit/Delete per rule, workflow-run Export/Cancel/Pause/Resume per run,
four different secret Copy buttons, three settings Save buttons, three
routing Save/Cancel forms, connector Search/Import rows, team-card
Stop/Retry, sidebar chat-menu Rename/Delete naming no chat). Status
containers carrying errors had no live role (email reader/editor/
connect, knowledge enrich, workflow history, settings search results,
device pairing note). The Corners segmented control never showed which
choice was current (Density beside it did). Poster picture/artwork
buttons announced only a filename/label, not that clicking adds it.
Copy: title/meta sold a "Universal AI Chat Platform" for "every LLM
provider"; the offline fallback said "the backend is unreachable.
Provider calls are paused" while the catalogue already said it plainly;
the file:// page said "serve it via HTTP" with 4.31:1 footer text;
welcome sub said "without losing context"; models empty state said
"Link a provider key"; email labels were bare IMAP/SMTP/Cc; watched
folders said "Files mirrored · kind · auto-poll"; a visible button said
"Instantiate team" and toasts said "Toggle failed"/"Fire failed"/
"Could not instantiate"; nine fallbacks said "Unknown error" with no
next step; empty states said "Nothing here."/"No results."; the network
error leaked the raw browser message "(Failed to fetch)" and other
errors leaked a bare "(error 418)".

After: every aria-label starts with (or equals) the visible words and
keeps its specific object after them; repeated buttons name their row;
status text is announced; Corners reports aria-pressed from the stored
radius tokens; poster buttons say what clicking does; first-impression
and error copy is plain English with the technical term kept one step
deeper where a beginner must still find the setting.
"""
import html
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"


def read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_label_in_name_everywhere():
    """Visible button words must appear in the accessible name."""
    files = [FE / "index.html"] + sorted(
        f for f in FE.glob("js/**/*.js") if "vendor" not in str(f))
    bad = []
    for path in files:
        text = path.read_text(encoding="utf-8")
        for m in re.finditer(r"<button\b([^>]*)>(.*?)</button>",
                             text, re.S | re.I):
            attrs, inner = m.group(1), m.group(2)
            aria = re.search(r'aria-label\s*=\s*"([^"]*)"', attrs)
            if not aria:
                continue
            visible = re.sub(r"<svg.*?</svg>", "", inner, flags=re.S | re.I)
            visible = re.sub(r"<[^>]+>", " ", visible)
            visible = " ".join(
                html.unescape(re.sub(r"\$\{[^}]*\}", " ", visible)).split())
            # Badge counts ("0" in a hidden badge span) ride in the
            # name dynamically (notifications/filters); the zoom
            # template fragment is not visible text.
            if not visible or visible in {"×", "+"} \
                    or visible.isdigit() or "=" in visible:
                continue
            def norm(s):
                return re.sub(r"[^a-z0-9 ]", "", s.lower()).strip()
            if norm(visible) and norm(visible) not in norm(
                    html.unescape(aria.group(1))):
                bad.append(f"{path.relative_to(FE).as_posix()}: visible={visible!r} "
                           f"aria={aria.group(1)!r}")
    assert bad == [], "\n".join(bad)


def test_repeated_row_buttons_name_their_row():
    sheet = read("js/features/create/spreadsheet.js")
    for needle in ('aria-label="Edit highlight rule ${index + 1}"',
                   'aria-label="Delete highlight rule ${index + 1}"',
                   'aria-label="Edit checking rule ${index + 1} for ',
                   'aria-label="Delete named range ${index + 1}"'):
        assert needle in sheet, needle
    wf = read("js/features/workflows/workflows.js")
    for needle in ('aria-label="Export ${escapeHtml(runName)}"',
                   'aria-label="Cancel ${escapeHtml(runName)}"',
                   'aria-label="Pause ${escapeHtml(runName)}"',
                   'aria-label="Resume ${escapeHtml(runName)}"'):
        assert needle in wf, needle
    assert 'aria-label="Human input for blocked node"' not in wf
    assert 'aria-label="Redirect input JSON"' not in wf
    sec = read("js/features/settings/security.js")
    for needle in ('aria-label="Copy the new token"',
                   'aria-label="Copy the base URL"',
                   'aria-label="Copy your Sangam key"',
                   'aria-label="Copy the authenticator secret"'):
        assert needle in sec, needle
    sections = read("js/features/settings/sections.js")
    for needle in ('aria-label="Search ${escapeHtml(c.label)}"',
                   'aria-label="Import ${escapeHtml(r.title)} into Knowledge"',
                   'aria-label="Save smart gateway settings"',
                   'aria-label="Save Gotify push settings"'):
        assert needle in sections, needle
    routes = read("js/features/routing/routes.js")
    for needle in ('aria-label="Save routing rule"',
                   'aria-label="Save model combo"',
                   'aria-label="Save model alias"'):
        assert needle in routes, needle
    sidebar = read("js/features/sidebar/sidebar.js")
    assert 'aria-label="Delete chat: ${escapeHtml(chatTitle)}"' in sidebar
    assert 'aria-label="Rename chat: ${escapeHtml(chatTitle)}"' in sidebar
    teams = read("js/features/teams/teams.js")
    assert 'aria-label="Stop ${escapeHtml(role || agentId)}"' in teams
    assert 'aria-label="Retry ${escapeHtml(role || agentId)}"' in teams


def test_status_text_is_announced():
    email = read("js/features/email/email.js")
    for needle in ('data-email-reader-status role="status"',
                   'data-email-editor-status role="status"',
                   'data-email-connect-status role="status"'):
        assert needle in email, needle
    assert 'data-kn-enrich-status role="status"' in read(
        "js/features/knowledge/knowledge.js")
    assert 'data-wf-history-status role="status"' in read(
        "js/features/workflows/workflows.js")
    assert 'data-search-result-label role="status"' in read(
        "js/features/settings/sections.js")
    assert 'data-pair-live-note role="status"' in read(
        "js/features/settings/devices.js")
    notifications = read("js/features/notifications/notifications.js")
    assert "unread)`" in notifications
    assert "'50 or more'" in notifications


def test_corners_and_poster_state_and_action():
    theme = read("js/features/settings/theme_tokens.js")
    # P51B96-G: QUICK_CORNERS quick row replaced by the
    # DESIGN_GROUPS segmented control; pin its durable form:
    # corner options + pressed state bound to the live setting.
    assert "['cornerStyle', 'Corners', [['sharp', 'Sharp'], ['soft', 'Soft'], ['round', 'Round']]]" in theme
    assert 'aria-pressed="${getSetting(key) === v}"' in theme
    poster = read("js/features/design/poster-canvas.js")
    assert "— add this picture to the poster" in poster
    assert "— add this artwork to the poster" in poster


def test_plain_first_impression_copy():
    index = read("index.html")
    assert "<title>Sangam — your all-in-one AI workspace</title>" in index
    assert "Universal AI Chat Platform" not in index
    assert "every LLM provider" not in index
    assert "the backend is unreachable" not in index
    assert "Sangam cannot reach its server right now" in index
    assert "serve it via HTTP" not in index
    assert "Sangam needs to be started first" in index
    assert "color:#777" not in index
    assert "without losing context" not in index
    catalogue = read("js/shared/i18n_catalogue.js")
    assert "without losing context" not in catalogue
    assert "Switch models anytime without losing the conversation." in catalogue
    models = read("js/features/models/models.js")
    assert "Link a provider key" not in models
    assert "Open Settings to connect a model" in models
    email = read("js/features/email/email.js")
    assert "Incoming mail server (IMAP host)" in email
    assert "Outgoing mail server for sending (SMTP host, optional)" in email
    assert "Cc (send a copy to)" in email
    watched = read("js/features/knowledge/watched_folders.js")
    assert "Files mirrored" not in watched
    assert "auto-poll:" not in watched
    assert "checks for changes:" in watched


def test_plain_error_and_empty_copy():
    everything = "\n".join(
        f.read_text(encoding="utf-8")
        for f in FE.glob("js/**/*.js") if "vendor" not in str(f))
    for jargon in ("Instantiate team", "Could not instantiate",
                   "Toggle failed", "Fire failed",
                   "'Unknown error'", "'unknown error'"):
        assert jargon not in everything, jargon
    assert "Create this team" in read("js/features/teams/teams.js")
    assert "Nothing here." not in read("js/features/night/night.js")
    sections = read("js/features/settings/sections.js")
    assert "No results." not in sections
    assert "No results found." not in sections
    assert "Check the spelling, or try fewer words" in sections
    http_js = read("js/shared/http.js")
    assert "(${error.message})" not in http_js
    assert "(error ${response.status})" not in http_js
    assert "Check the connection, then try again" in http_js
