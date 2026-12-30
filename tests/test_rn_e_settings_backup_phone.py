"""Round N lane E: settings search phrases, share-link findability,
phone hint wrap, backup restore guidance.

Real-Chromium evidence (isolated backend, desktop + 390/340px):
"how do i backup", "the backup", "my password", "change my
password", "make text bigger" and "turn on dark mode" all
dead-ended at 0 matches, while "the"/"a"/"i" flooded 38/84/61
prefix matches — filler words were dropped for schema rows but
not for section/control matching. Searching "share" found only
packages, "revoke" only paired devices and "public link" the
wrong section; the revoke place (Data overview > Review public
conversation links) was unsearchable and landed collapsed. The
colour-vision hint measured 611px wide at 390px, clipped off the
right edge (flex:none). Backup restore words never said where
the current sangam.db lives, omitted the proved -wal/-shm replay
hazard, and never said newer data is absent from a restored copy.
"""
import shutil
import subprocess
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_settings_search_phrases_and_filler_in_node():
    node = shutil.which("node")
    assert node, "node is required for the settings-search harness"
    script = r"""
const m = await import(process.argv[1]);
const check = (name, cond) => {
  if (!cond) throw new Error('FAIL ' + name);
  console.log('ok', name);
};
const backup = ['Back up now', 'Save a copy of your data now',
  'backup now run snapshot restore'];
check('how do i backup', m.matchesSettingsQuery('how do i backup', backup));
check('the backup', m.matchesSettingsQuery('the backup', backup));
check('my password', m.matchesSettingsQuery('my password',
  ['Change password', 'Change your password', 'password change']));
check('make text bigger', m.matchesSettingsQuery('make text bigger',
  ['Text size', 'How large text is', 'font size text larger bigger zoom']));
check('turn on dark mode', m.matchesSettingsQuery('turn on dark mode',
  ['Theme (Paper or Ink)', 'Light Paper dark Ink', 'theme dark mode']));
check('the does not flood descriptions',
  !m.matchesSettingsQuery('the',
    ['Design your Sangam', 'The one place for how Sangam looks', 'design']));
check('a does not flood',
  !m.matchesSettingsQuery('a', ['Accent colour', 'A colour', 'accent']));
check('about still finds About',
  m.matchesSettingsQuery('about', ['About Sangam', 'version credits']));
check('plain backup still matches',
  m.matchesSettingsQuery('backup', backup));
check('gibberish still misses',
  !m.matchesSettingsQuery('zzzzqq', backup));
"""
    result = subprocess.run(
        [node, "--input-type=module", "-e", script,
         str(FE / "js/shared/settings_schema.js")],
        capture_output=True, text=True, timeout=60, check=False)
    assert result.returncode == 0, result.stdout + result.stderr


def test_public_link_revoke_place_is_searchable_and_opens():
    page = _read("js/features/settings/settings_page.js")
    assert "'privacy-overview': [" in page
    assert "['Review public conversation links'" in page
    assert "'[data-chat-shares] summary'" in page
    assert "share shared sharing public link links revoke" in page
    # Landing on the summary opens the collapsed list.
    assert "if (details && field.tagName === 'SUMMARY') details.open = true;" in page


def test_colour_vision_hint_wraps_on_phone():
    css = _read("css/style.css")
    assert ".design-control .settings-hint{flex:0 1 auto;min-width:0;margin:0;}" in SURFACES
    assert ".design-control .settings-hint{flex:none" not in css


def test_backup_restore_guidance_names_place_and_hazards():
    sections = _read("js/features/settings/sections.js")
    # Honest: still not a button, quarantine words kept.
    assert "Restoring is not a button here yet" in sections
    assert "come back switched off until you review" in sections
    # Where the current file lives, the wal/shm hazard, and the
    # plain loss statement.
    assert "SangamData/history/sangam.db" in sections
    assert "sangam.db-wal" in sections and "sangam.db-shm" in sections
    assert "replay newer data over the restored copy" in sections
    assert "Anything created after the backup was taken will not be" in sections
