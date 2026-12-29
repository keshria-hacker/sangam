"""P51B126-H usability: phone drawer closes after New chat, Settings
search named-section intent, composer hint announced. Measured in
probe_p51b126_h_usability.py."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"


def read(rel):
    return (FE / rel).read_text(encoding="utf-8")


class Usability126H(unittest.TestCase):
    def test_drawer_new_chat_closes_drawer(self):
        s = read("js/features/sidebar/sidebar.js")
        self.assertIn(
            "elements.newChatBtn?.addEventListener('click', async function() {\n"
            "    if (await newChatGuarded()) closeMobileSidebar();", s)
        self.assertNotIn(
            "newChatBtn?.addEventListener('click', function() "
            "{ void newChatGuarded(); })", s)

    def test_settings_search_named_section_not_suppressed(self):
        s = read("js/features/settings/settings_page.js")
        self.assertIn("const namedSection = (section) => {", s)
        self.assertIn("qwords.every((w) => words.includes(w))", s)
        self.assertIn(
            "(!controlSections.has(section.id) || (namedSection(section)", s)
        self.assertIn("s.id === section.id && control[0] === section.label", s)

    def test_composer_hint_is_aria_description(self):
        s = read("js/features/chat/chat.js")
        self.assertIn("input.setAttribute('aria-description', hint);", s)
        self.assertIn("Tap Send to send your message.", s)


if __name__ == "__main__":
    unittest.main()
