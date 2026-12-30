"""P51B124-C pins: welcome anywhere/Enter, corrected username, archive focus.

The welcome hint promises click/tap anywhere or Enter — including the
empty chalk scene outside the card and Enter with focus on <body>.
A username corrected on the forgot form carries back to sign-in.
Keyboard Archive/Restore lands focus beside the removed row, never
on <body> (a plain tap summons no keyboard).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WELCOME = (ROOT / "mainfiles/frontend/js/features/auth/welcome.js").read_text(encoding="utf-8")
AUTH = (ROOT / "mainfiles/frontend/js/features/auth/auth.js").read_text(encoding="utf-8")
SIDEBAR = (ROOT / "mainfiles/frontend/js/features/sidebar/sidebar.js").read_text(encoding="utf-8")


def test_welcome_anywhere_click_includes_outside_card():
    assert "overlay?.addEventListener('click'" in WELCOME
    assert "if (stage !== 'welcome') return;" in WELCOME
    # Language picker stays a picker, never a trap door.
    assert "e.target.closest('select, label, button, a, input, .auth-lang-picker')" in WELCOME


def test_welcome_enter_works_from_body():
    assert "document.addEventListener('keydown'" in WELCOME
    assert "overlay.classList.contains('hidden')" in WELCOME
    assert "e.target.closest?.('select, button, a, input, textarea, .auth-lang-picker')" in WELCOME


def test_corrected_forgot_username_carries_back():
    assert "if (elements.authUsername.value.trim() !== username) {" in AUTH
    assert "elements.authUsername.value = username;" in AUTH


def test_keyboard_archive_restore_keeps_focus():
    assert "async function archiveChat(chatId, archived, keyboard = false)" in SIDEBAR
    assert "archiveChat(chatId, archive, btn.matches(':focus-visible'))" in SIDEBAR
    assert "if (keyboard && document.activeElement === document.body) {" in SIDEBAR
    assert "next?.querySelector('.chat-item-menu-btn') || elements.searchChats" in SIDEBAR


def test_welcome_heart_and_sidebar_law_stand():
    assert "chalk: 'welcome-krishna-chalk'" in WELCOME
    assert "return 'motif';" in WELCOME
    assert "if (v && v in WELCOME_ART) return v;" in WELCOME
    assert "auth-overlay--welcome-scene" in WELCOME
