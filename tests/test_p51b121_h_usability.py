"""P51B121-H usability round 2: palette exact-name ranking + focus,
automation draft starts off, delete Undo on the toast, plain
side-panel close. Measured in probe_p51b121_h_usability.py."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"


def read(rel):
    return (FE / rel).read_text(encoding="utf-8")


class Usability121H(unittest.TestCase):
    def test_palette_exact_name_ranks_first(self):
        s = read("js/features/palette/palette.js")
        self.assertIn("function labelRank(action, query)", s)
        self.assertIn("label === `open ${q}`", s)
        self.assertIn("a.rank - b.rank || a.index - b.index", s)

    def test_palette_run_never_leaves_focus_on_body(self):
        s = read("js/features/palette/palette.js")
        self.assertIn("document.activeElement === document.body", s)
        self.assertIn("'#tabStrip .tab-active'", s)

    def test_new_automation_starts_switched_off(self):
        s = read("js/features/automations/ui.js")
        self.assertNotIn("auto?.enabled ?? true", s)
        self.assertIn("${auto?.enabled ? ' checked' : ''}", s)
        self.assertIn("<strong>Switched on</strong>", s)
        self.assertIn("saved but not running", s)
        self.assertIn("It is switched off, so it will not run.", s)

    def test_delete_chat_toast_carries_undo(self):
        s = read("js/features/sidebar/sidebar.js")
        self.assertIn("Undo straight after deleting", s)
        self.assertIn("from the undo list in Notifications", s)
        self.assertIn("action: { label: 'Undo'", s)
        self.assertIn("`Deleted chat '${chatTitle}'`", s)
        self.assertIn("Chat is back.", s)

    def test_toast_action_is_plain_and_never_deduped_stale(self):
        s = read("js/shared/toast.js")
        self.assertIn("toast-action", s)
        self.assertIn("if (!hasAction && VISIBLE_TOASTS.has(dedupKey))", s)
        css = read("css/style.css")
        self.assertIn(".toast .toast-close,.toast .toast-action{pointer-events:auto;}", css)

    def test_side_panel_close_plain_words(self):
        s = read("index.html")
        self.assertIn(">Close side panel</button>", s)
        self.assertNotIn(">Close split</button>", s)


if __name__ == "__main__":
    unittest.main()
