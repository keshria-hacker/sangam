"""Lane B shell pins: tabs/top bar, popup/toast, model/provider
selection, Settings clarity.

Every defect was reproduced in real Chromium (desktop 1280px and
phone 390px) against the base before fixing; these static pins keep
the fixes from regressing. Behaviour evidence is in the lane report.
"""
import gzip
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
JS = FE / "js"


def _read(rel):
    return (JS / rel).read_text(encoding="utf-8")


def test_toast_dedup_refresh_respects_hover_pause():
    # Measured: a dedup refresh re-armed dismissal while the pointer
    # hovered (CSS countdown paused, timer not), so the toast
    # dismissed itself under the pointer.
    toast = _read("shared/toast.js")
    reset = toast[toast.index("function resetToastTimer"):]
    assert "if (!toast._paused)" in reset
    assert "clearTimeout(toast._dismissTimer)" in reset


def test_toast_recreated_during_exit_animation_survives():
    # Measured: close + immediately show the same toast again and
    # the new one vanished — dedup refreshed the leaving toast.
    toast = _read("shared/toast.js")
    remove = toast[toast.index("const remove = () => {"):]
    assert "toast._leaving = true" in remove
    assert "VISIBLE_TOASTS.delete(dedupKey)" in remove
    # The map entry is dropped when leaving starts, not after the
    # exit animation (which would clobber a recreated toast).
    assert remove.index("VISIBLE_TOASTS.delete") < remove.index(
        "setTimeout(() => {")


def test_toast_failed_action_says_so():
    # Measured: a throwing Undo action was an unhandled rejection
    # and the toast vanished with no word to the user.
    toast = _read("shared/toast.js")
    assert "did not work" in toast
    assert "catch {" in toast


def test_tab_loading_label_stays_until_render_settles():
    # Measured: "Loading Settings…" was removed before the renderer
    # lazy-imported its module, so a slow first open was a blank tab.
    tabs = _read("features/tabs/tabs.js")
    render = tabs[tabs.index("async function renderTool"):]
    assert render.index("await render(container, options)") < \
        render.index("loading.remove()")
    # And the label is not clipped by .settings-hint's negative
    # top margin under the tab strip.
    surfaces = (FE / "css" / "surfaces.css").read_text(encoding="utf-8")
    assert '.tool-tab-body>.settings-hint[role="status"]' in surfaces


def test_tight_active_tab_title_is_readable():
    # Measured at 390px with six tabs: the active tab read "Se…"
    # (88px min-width, coarse-pointer close target eating the rest).
    style = (FE / "css" / "style.css").read_text(encoding="utf-8")
    match = re.search(r"\.td-tight \.tab-active\{min-width:(\d+)px\}", style)
    assert match and int(match.group(1)) >= 124


def test_settings_search_landing_centres_the_field():
    # Measured desktop + 390px: 'nearest' parked the field at the
    # list edge — Delete account landed on blank boxes (heading and
    # labels scrolled away), Colour vision at the bottom edge with
    # its options below the fold.
    page = _read("features/settings/settings_page.js")
    assert "field.scrollIntoView({ block: 'center' })" in page
    assert "field.scrollIntoView({ block: 'nearest' })" not in page


def test_mandatory_password_fields_carry_asterisk():
    # Provider keys already mark "*"; the change-password and
    # delete-account fields (all mandatory) did not.
    prefs = _read("features/settings/preferences_section.js")
    for label in ("Current password *", "New password *",
                  "New password again *", "Your password *",
                  "to confirm *"):
        assert label in prefs, label
    assert prefs.count('aria-required="true"') >= 5


def test_profile_jump_links_do_not_duplicate_action_names():
    # Jump buttons shared exact names with the action buttons below
    # ("Change password" x2, "Sign out" x2) — ambiguous for screen
    # reader and voice control users.
    prefs = _read("features/settings/preferences_section.js")
    for name in ("Go to Change password", "Go to Sign out",
                 "Go to Delete account"):
        assert f'aria-label="{name}"' in prefs, name


def test_first_load_budget():
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [JS / "app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append(
                (path.parent / (match.group(1) or match.group(2))).resolve())
    files = list(seen) + [FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    source_gz = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                    for p in files)
    assert source_gz <= 455_000, source_gz
