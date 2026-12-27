"""P51B124-H usability round 3: setup step focus + real section
names, export title filename/plain failure/focus, notifications
focus in/out. Measured in probe_p51b124_h_usability.py."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"


def read(rel):
    return (FE / rel).read_text(encoding="utf-8")


class Usability124H(unittest.TestCase):
    def test_setup_step_change_focuses_first_control(self):
        s = read("js/features/setup/setup.js")
        self.assertIn("let stepped = false;", s)
        self.assertIn("if (!stepped) return;", s)
        self.assertIn("stepped = true; renderStep2(btn.dataset.path)", s)
        self.assertIn("stepped = true; renderStep1()", s)
        self.assertNotIn("panel.dataset.stepped", s)

    def test_setup_names_real_settings_sections(self):
        s = read("js/features/setup/setup.js")
        self.assertIn("Settings → Models for this computer", s)
        self.assertIn("Connection check checks the connection", s)
        # User-facing words only; the header comment may keep history.
        body = s.split("async function showFirstRunSetup")[1]
        self.assertNotIn("Model Fit", body)
        self.assertNotIn("in Doctor", body)

    def test_export_keeps_title_filename_and_plain_failure(self):
        s = read("js/shared/downloads.js")
        self.assertIn("if (!response.ok)", s)
        # RV-B: envelope plain sentence threaded too, so a raw
        # machine code in detail never reaches the person.
        self.assertIn("plainApiMessage(response.status, body.detail,", s)
        self.assertIn("body.error?.message", s)
        self.assertIn("filename\\*=UTF-8''", s)
        self.assertIn("decodeURIComponent(named)", s)

    def test_export_dialog_close_restores_focus(self):
        s = read("js/features/palette/palette.js")
        self.assertIn("input?.checkVisibility() ? input", s)
        self.assertIn("document.getElementById('mainTab'))?.focus()", s)

    def test_notifications_focus_in_and_out(self):
        s = read("js/features/notifications/notifications.js")
        self.assertIn(
            "panel.querySelector('[data-notifications-close]')?.focus()", s)
        self.assertIn("bells.find((b) => b.checkVisibility())", s)
        self.assertIn("document.getElementById('mainTab'))?.focus()", s)
        self.assertNotIn("|| bells[0]", s)


if __name__ == "__main__":
    unittest.main()
