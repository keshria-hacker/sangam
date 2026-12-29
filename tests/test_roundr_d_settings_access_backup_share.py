"""Round R lane D — settings accessibility/backup/share findability.

Real-Chromium evidence (isolated backend, desktop 1280 + phone
390, Asia/Kolkata), reproduced before fixing: Settings search
dead-ended at 0 matches for "screen reader", "screenreader",
"nvda", "voiceover", "talkback", "low vision",
"larger touch areas" (the control's own name — the
accessibilityMode editor had no search entry at all),
"keyboard only", "captions", "subtitles", "dyslexia",
"animations off", "erase everything", "bring back backup",
"undo restore" and "unpublish"; "make private" led with the
local speech engine URL (its "private network" description) and
"recover my data" led with Data overview, while "restore
backup" landed focus on "Back up now" instead of the restore
guide. After the fix every phrase above lands first on its one
clear place at both widths, focus centred and in view, no
horizontal overflow, no page errors; the screen-reader landing
is honest guidance in Design (Motion & comfort) — Sangam works
with the device's screen reader, there is no switch to turn on
and none was invented. Captions likewise: no captions switch,
dictated words and replies stay text, stated in Voice.
Verified in the same sweep: larger-touch and colour-vision
toggles persist, backup run completes restore-verified, the
restore guide opens on landing with its quarantine words,
settings export downloads sangam-settings.json, importing a
theme file refuses plainly, delete-account stays disabled with
its plain reason.

Safety floors untouched: email never auto-sends, automations
born off, delete/publish/spend/send approval never-Always,
typed prompt never lost, one-click restore still not built
and not faked, restore quarantine words kept.
"""
import gzip
import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_screen_reader_lands_on_honest_guidance_not_a_fake_switch():
    page = _read("js/features/settings/settings_page.js")
    design = _read("js/features/settings/theme_tokens.js")
    # One search place for the whole screen-reader family.
    assert "['Screen reader & accessibility'" in page
    assert "'[data-screen-reader-guide]'" in page
    assert ("'screen reader screenreader nvda jaws voiceover talkback "
            "blind hearing motor vision accessibility'") in page
    # The landing itself carries the guidance, beside the real
    # comfort controls, and invents no setting.
    assert "data-screen-reader-guide" in design
    assert "works with your device's screen reader" in design
    assert "NVDA, JAWS, VoiceOver or TalkBack" in design
    assert "no screen-reader switch to turn on in Sangam" in design
    assert "Larger touch areas and Reduce motion are here" in design
    # The larger-touch editor is searchable by its own name now.
    assert "['Larger touch areas'" in page
    assert "'[data-design-key=\"accessibilityMode\"]'" in page
    assert "'larger touch areas accessibility mode hit areas tap target targets big buttons'" in page


def test_accessibility_phrases_land_one_place():
    page = _read("js/features/settings/settings_page.js")
    # Low vision -> Text size; dyslexia -> Font family (spacing
    # beside it); animations off -> Reduce motion; keyboard
    # only -> Shortcuts.
    assert "small large print tiny easy read reading low vision" in page
    assert "fontfamily dyslexia dyslexic" in page
    assert "letter and line spacing beside it" in page
    assert "animation animations motion reduce less flashing seizure epilepsy calm accessibility off stop disable" in page
    assert "shortcuts keyboard keys rebind hotkeys only navigate" in page
    # Erase everything -> Delete account.
    assert "clear data wipe everything" in page


def test_captions_honest_no_switch():
    page = _read("js/features/settings/settings_page.js")
    sections = _read("js/features/settings/sections.js")
    assert "['Captions'" in page
    assert "'[data-captions-guide]'" in page
    assert "data-captions-guide" in sections
    assert "there is no captions switch" in sections
    assert "Dictated words land as text" in sections


def test_restore_phrases_land_on_the_guide_not_back_up_now():
    page = _read("js/features/settings/settings_page.js")
    sections = _read("js/features/settings/sections.js")
    assert "['Restore a backup by hand'" in page
    assert "'[data-backup-restore-guide] summary'" in page
    assert "'restore backup recover bring back data undo manual hand'" in page
    assert "Restoring is not a button yet" in page
    # Back up now keeps the backup phrases, drops restore.
    assert "'backup now run snapshot automatic scheduled daily day save copy'" in page
    # Honesty + quarantine words unchanged.
    assert "Restoring is not a button here yet" in sections
    assert "come back switched off until you review" in sections
    assert "Public links you published are revoked" in sections
    assert "public embed widgets come back switched off" in sections
    assert "paired phones and personal API tokens are revoked" in sections


def test_unpublish_and_make_private_land_on_revoke_places():
    page = _read("js/features/settings/settings_page.js")
    # Chat links and published pages/widgets are the two revoke
    # places; both are named, neither is the speech engine.
    assert "anyone chat chats unpublish private hide" in page
    assert "['Unpublish a page or widget'" in page
    assert "'[data-revoke-all]'" in page
    assert "'unpublish private revoke published page widget embed stop sharing'" in page


def test_phrase_matching_in_node():
    node = shutil.which("node")
    assert node, "node is required for the settings-search harness"
    script = r"""
const m = await import(process.argv[1]);
const check = (name, cond) => {
  if (!cond) throw new Error('FAIL ' + name);
  console.log('ok', name);
};
check('screen reader', m.matchesSettingsQuery('screen reader',
  ['Screen reader & accessibility', 'no switch to turn on',
   'screen reader screenreader nvda jaws voiceover talkback blind accessibility']));
check('nvda', m.matchesSettingsQuery('nvda',
  ['Screen reader & accessibility', '', 'screen reader nvda']));
check('larger touch areas', m.matchesSettingsQuery('larger touch areas',
  ['Larger touch areas', 'Bigger hit areas',
   'larger touch areas accessibility mode hit areas tap target targets big buttons']));
check('bring back backup', m.matchesSettingsQuery('bring back backup',
  ['Restore a backup by hand', '',
   'restore backup recover bring back data undo manual hand']));
check('gibberish still misses',
  !m.matchesSettingsQuery('zzzzqq', ['Screen reader & accessibility', '', 'nvda']));
"""
    result = subprocess.run(
        [node, "--input-type=module", "-e", script,
         str(FE / "js/shared/settings_schema.js")],
        capture_output=True, text=True, timeout=60, check=False)
    assert result.returncode == 0, result.stdout + result.stderr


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
        "assets/fontawesome/css-subset.min.css",
        "js/vendor/marked.min.js", "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    total = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                for p in files)
    # Settings files are lazy; this lane must not grow first load.
    assert total <= 455_000, total
