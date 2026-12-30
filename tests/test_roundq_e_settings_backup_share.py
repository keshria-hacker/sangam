"""Round Q lane E — settings/backup/share/speed/plain-errors sweep.

Real-Chromium evidence (isolated backend, desktop 1280 + phone
390, Asia/Kolkata), reproduced before fixing: natural phrase
queries dead-ended at 0 matches — "change colour", "change
language", "make it dark", "sign me out", "stop sharing",
"unshare", "remove public link", "who can see my chats",
"automatic backup", "backup every day", "bigger buttons",
"text too small", "easy to read", "notifications off",
"stop notifications", "reset everything", "factory reset",
"clear all data", "import from chatgpt" — and the empty state
gave no next step. Backup restore guidance was one long
paragraph collapsed behind a generic "Show details", so the
steps and the restore-quarantine words were invisible on
landing. Picking the my-data or theme file in Import settings
read as "No settings to change. Skipped 4 unknown values."

Verified already-good in the same sweep: accent/colour-blind/
delete-account search landings (focus centred, phone too),
backup create + relative-destination plain refusal, public-link
revoke landing opens its list, first-load 453,228/455,000 B gz.

Safety floors untouched: email never auto-sends, automations
born off, delete/publish/spend/send approval never-Always,
typed prompt never lost, restore quarantine words kept.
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


def test_phrase_filler_and_search_words_in_node():
    node = shutil.which("node")
    assert node, "node is required for the settings-search harness"
    script = r"""
const m = await import(process.argv[1]);
const check = (name, cond) => {
  if (!cond) throw new Error('FAIL ' + name);
  console.log('ok', name);
};
check('change colour', m.matchesSettingsQuery('change colour',
  ['Accent colour', 'The accent used for controls', 'color colour accent']));
check('make it dark', m.matchesSettingsQuery('make it dark',
  ['Theme (Paper or Ink)', 'Light Paper, dark Ink', 'dark mode light paper ink']));
check('sign me out', m.matchesSettingsQuery('sign me out',
  ['Sign out', 'Sign out of Sangam', 'sign out logout log out']));
check('text too small', m.matchesSettingsQuery('text too small',
  ['Text size', 'How large text is', 'font size text bigger smaller small']));
check('import from chatgpt terms', m.matchesSettingsQuery(
  'import from chatgpt',
  ['Import your data', 'import chats chatgpt migrate']));
check('search words drop filler',
  JSON.stringify(m.settingsSearchWords('change my colour')) === '["colour"]');
check('search words keep place words',
  JSON.stringify(m.settingsSearchWords('backup every day'))
    === '["backup","day"]');
check('change alone does not flood descriptions',
  !m.matchesSettingsQuery('change',
    ['Accent colour', 'Change the accent', 'accent']));
check('gibberish still misses',
  !m.matchesSettingsQuery('zzzzqq', ['Back up now', 'backup']));
"""
    result = subprocess.run(
        [node, "--input-type=module", "-e", script,
         str(FE / "js/shared/settings_schema.js")],
        capture_output=True, text=True, timeout=60, check=False)
    assert result.returncode == 0, result.stdout + result.stderr


def test_phrase_terms_land_one_clear_place():
    page = _read("js/features/settings/settings_page.js")
    # Stopping a share lands on the revoke place, not packages.
    assert "stop unshare remove delete who can see access anyone" in page
    # Automatic/daily backup lands on Backups.
    assert "automatic scheduled daily day save copy" in page
    # Notifications off/stop lands in the notifications group.
    assert "stop off disable silence notifications alerts" in page
    # Bigger buttons / easy to read land in Design.
    assert "buttons button touch target" in page
    assert "small large print tiny easy read reading" in page
    # Factory/reset-everything lands on Reset all settings (asks
    # first), clear-data on Delete account.
    assert "factory everything" in page
    assert "clear data wipe" in page
    # Ranking ignores filler, so "change colour" leads with
    # Accent colour, and a long label merely starting with the
    # word does not outrank the short exact name.
    assert "const scoreWords = settingsSearchWords(query);" in page
    assert "length <= 3 ? 0.5 : 0" in page
    # Empty state gives a plain next step.
    assert "Try fewer words" in page
    assert "choose a category on the left" in page


def test_backup_restore_guidance_is_named_steps():
    sections = _read("js/features/settings/sections.js")
    # Named expander, not the generic prose collapse.
    assert 'data-backup-restore-guide' in sections
    assert "How to restore a backup by hand" in sections
    assert "<ol" in sections
    for step in ("Close Sangam fully.",
                 "move it aside as your safety copy",
                 "do not leave old sangam.db-wal",
                 "Start Sangam again."):
        assert step in sections
    # Honest + quarantine words kept verbatim.
    assert "Restoring is not a button here yet" in sections
    assert "come back switched off until you review" in sections
    assert "Public links you published are revoked" in sections
    assert "paired phones and personal API tokens are revoked" in sections
    # The two fields explain themselves in plain words.
    assert "Leave Destination folder blank" in sections
    assert "how many backup copies to keep" in sections


def test_import_settings_refuses_wrong_sangam_files_plainly():
    portability = _read("js/features/settings/settings_portability.js")
    assert "That is your my-data file, not a settings file." in portability
    assert "Import your data" in portability
    assert "That is a theme file, not a settings file." in portability
    assert "Import theme" in portability
    assert "That file has no Sangam settings in it." in portability
    assert "sangam-settings.json file you exported from here" in portability
    # Every refusal says nothing changed.
    assert portability.count("Nothing was changed.") >= 4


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
