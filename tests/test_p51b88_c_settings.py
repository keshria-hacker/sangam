"""P51B88-C: settings search dead ends + checkbox tap rows.

Search for logout/sign out/help/delete account returned nothing;
"about" matched description filler in schema rows and the Memories
control; plain checkbox rows in custom sections were ~20px tall
while schema switch rows are 40/44px. Sign out now also lives in
Profile & password (same confirm as the profile popup).
"""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
PAGE = (FE / "js/features/settings/settings_page.js").read_text(encoding="utf-8")
PROFILE = (FE / "js/features/settings/preferences_section.js").read_text(encoding="utf-8")
SCHEMA = (FE / "js/shared/settings_schema.js").read_text(encoding="utf-8")
STYLE = (FE / "css/style.css").read_text(encoding="utf-8")
SURFACES = (FE / "css/surfaces.css").read_text(encoding="utf-8")


def test_sign_out_lives_in_profile_and_search():
    assert 'data-profile-signout>Sign out</button>' in PROFILE
    assert "title: 'Sign out?'" in PROFILE
    assert "import('../auth/auth.js')" in PROFILE
    assert "'[data-profile-signout]', 'sign out logout log out login'" in PAGE


def test_help_and_delete_account_find_their_home():
    assert "support notices help" in PAGE
    assert "delete remove erase account" in PAGE


def test_about_is_not_description_noise():
    # Memories control is label/terms-only, not description-matched.
    assert "'memory memories saved conversations', true" in PAGE
    # Schema search drops filler words; "about" alone has no hit,
    # real queries still rank as before.
    out = subprocess.run(
        ["node", "--input-type=module", "-e",
         "import {searchSettings} from './mainfiles/frontend/js/shared/settings_schema.js';"
         "for (const q of ['about','how do i change theme','dark mode','wifi'])"
         " console.log(q, searchSettings(q).length, searchSettings(q)[0]?.key)"],
        cwd=ROOT, capture_output=True, text=True, timeout=60, check=False)
    assert out.returncode == 0, out.stderr
    assert "about 0 undefined" in out.stdout, out.stdout
    assert "dark mode" in out.stdout and "theme" in out.stdout
    assert "wifi" in out.stdout and "LAN_ENABLED" in out.stdout


def test_checkbox_rows_at_switch_height():
    assert ".settings-check{display:flex;gap:var(--space-3);align-items:center;" \
        "min-height:var(--space-20)" in SURFACES
    assert ".privacy-overview-grid label{display:flex;" in SURFACES
    assert "min-height:var(--space-20); margin-block:var(--space-1)" in SURFACES
    assert ".sp-check{display:flex; align-items:center; min-height:var(--space-20);" in SURFACES
    assert ".settings-check,.sp-check,.privacy-overview-grid label{min-height:44px;}" in STYLE
