"""P51B120-H usability fixes: plain wrong-password words + focus,
phone-doable send hint, Models category findable by browsing."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend/js"


class Usability120H(unittest.TestCase):
    def test_wrong_password_plain_and_focus_password(self):
        s = (FE / "features/auth/auth.js").read_text(encoding="utf-8")
        self.assertIn("That username or password is not right. "
                      "Check both and try again.", s)
        self.assertIn("[elements.authPassword, elements.authUsername]", s)

    def test_phone_hint_no_shift_enter(self):
        s = (FE / "features/chat/chat.js").read_text(encoding="utf-8")
        self.assertIn("Enter makes a new line. Tap Send to send your message.", s)
        self.assertNotIn("Shift+Enter to send", s)
        # Desktop truth unchanged.
        self.assertIn("Enter to send. Shift+Enter makes a new line.", s)

    def test_models_category_plain_label(self):
        for rel in ("shared/settings_schema.js", "shared/i18n_catalogue.js"):
            s = (FE / rel).read_text(encoding="utf-8")
            self.assertIn("Models & providers", s, rel)
            self.assertNotIn("Providers & routing", s, rel)


if __name__ == "__main__":
    unittest.main()
