"""P51B91-C: settings search plain-word dead ends.

Measured at base (probe_p51b91_c_settings): "night", "night mode",
"vibration", "username", "incognito", "otp", "backup now",
"reset settings", "export settings" and "import settings" all
returned nothing, and "change name" led with the wrong section —
every one is an existing control. Header actions are searchable
now, but choosing a result only focuses the header button.
"""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
PAGE = (FE / "js/features/settings/settings_page.js").read_text(encoding="utf-8")


def test_schema_synonyms_vibration_incognito():
    out = subprocess.run(
        ["node", "--input-type=module", "-e",
         "import {searchSettings} from './mainfiles/frontend/js/shared/settings_schema.js';"
         "for (const q of ['vibration','buzz','incognito','dark mode','wifi'])"
         " console.log(q, searchSettings(q).map((s) => s.key).join(','))"],
        cwd=ROOT, capture_output=True, text=True, timeout=60, check=False)
    assert out.returncode == 0, out.stderr
    assert "vibration hapticFeedback" in out.stdout, out.stdout
    assert "buzz hapticFeedback" in out.stdout, out.stdout
    # Show Temporary button also matches; it is friendly-editor-only
    # and filtered from search rows, leaving Temporary chat itself.
    assert "temporaryChatByDefault" in out.stdout, out.stdout
    assert "dark mode theme" in out.stdout, out.stdout
    assert "wifi LAN_ENABLED" in out.stdout, out.stdout


def test_custom_section_plain_words():
    # Custom sections never see schema synonyms, so the words live
    # in the section/control terms themselves.
    assert "night night mode" in PAGE
    assert "username change name" in PAGE
    assert "otp one time code" in PAGE
    # RR-D: restore phrases land on the by-hand guide, backup
    # phrases on Back up now — one clear place each.
    assert "'[data-backup-run]', 'backup now run snapshot automatic" in PAGE
    assert "'[data-backup-restore-guide] summary', 'restore backup recover" in PAGE


def test_header_actions_searchable_but_focus_only():
    assert "const HEADER_ACTIONS = [" in PAGE
    for selector in ("#spExport", "#spImportBtn", "#spResetAll"):
        assert f"'{selector}'" in PAGE
    # A search click focuses the header button; it never presses it,
    # so Reset keeps its confirm and Export/Import stay user-started.
    header = PAGE.split("function headerResult")[1].split("function renderList")[0]
    assert "target?.focus({ preventScroll: true })" in header
    assert ".click()" not in header
    assert "...headerActions.map" in PAGE  # RN seam current shape
