"""P51B127-H usability: document export/Back focus return, pair-page
error focus. Measured in probe_p51b127_h_usability.py (46/56 before:
export and Back dropped focus to <body> at both widths; pair empty
code left focus on the button, wrong code dropped it to <body>)."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"


def read(rel):
    return (FE / rel).read_text(encoding="utf-8")


class Usability127H(unittest.TestCase):
    def test_document_export_restores_focus(self):
        s = read("js/features/create/hub.js")
        self.assertIn(
            "if (document.activeElement === document.body) exportBtn.focus();",
            s)

    def test_document_back_lands_on_new_blank(self):
        s = read("js/features/create/hub.js")
        self.assertIn("root.querySelector('#createNewBtn')?.focus();", s)

    def test_pair_error_focuses_field_or_button(self):
        s = read("js/features/auth/pair.js")
        self.assertIn("function showError(message, field = null)", s)
        self.assertIn("field.setAttribute('aria-invalid', 'true');", s)
        self.assertIn("connectBtn.focus();", s)
        # Empty and invalid codes blame the code field itself.
        self.assertEqual(s.count("overlay.querySelector('#pairCode'));"), 2)

    def test_pair_keyboard_lands_on_first_needed_field(self):
        s = read("js/features/auth/pair.js")
        self.assertIn("window.matchMedia?.('(pointer: fine)').matches", s)
        self.assertIn(
            "(overlay.querySelector('#pairCode') || nameInput).focus();", s)

    def test_automation_create_starts_off_wording(self):
        # The measured journey's guard: never auto-enable.
        s = read("js/features/automations/ui.js")
        self.assertIn("A new automation starts off.", s)
        self.assertIn(
            "<input type=\"checkbox\" name=\"enabled\"${auto?.enabled ? ' checked' : ''}>",
            s)


if __name__ == "__main__":
    unittest.main()
