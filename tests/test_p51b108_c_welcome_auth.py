"""P51B108-C: welcome/auth defects measured at base d3372a47f.

Probe tests/e2e/probe_p51b108_c_welcome_auth.py (1280x900 +
390x844 + variants/short heights). Forgot blanked the typed
username; Enter after a code was issued minted a new one and
burned the 3/hour limit; token buttons squeezed at 390px and the
copy fallback said Ctrl+C on a phone; a finished reset left the
old wrong password in the sign-in field; a weak-password error
marked the fine username aria-invalid; unknown-user wording was
bureaucratic; shloka-off left an empty reserved block; greeting
off downloaded the painting into a hidden stage; focused Begin
sat below the fold on short screens.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
AUTH = (FE / "js/features/auth/auth.js").read_text(encoding="utf-8")
WELCOME = (FE / "js/features/auth/welcome.js").read_text(encoding="utf-8")
CSS = (FE / "css/style.css").read_text(encoding="utf-8")


def test_forgot_carries_username_and_locks_after_code():
    assert "elements.authForgotUsername.value = elements.authUsername.value.trim()" in AUTH
    assert "elements.authForgotUsername.disabled = false" in AUTH
    # Locked once the code belongs to that username.
    assert "elements.authForgotUsername.disabled = true" in AUTH
    # Enter never re-clicks a hidden/disabled step button.
    assert "!submit.classList.contains('hidden')" in AUTH


def test_reset_done_clears_stale_signin_password():
    assert "_resetDone = true" in AUTH
    body = AUTH.split("function showLoginForm()")[1].split("export function initAuth")[0]
    assert "elements.authPassword.value = ''" in body
    assert "elements.authPassword.focus()" in body


def test_error_marks_only_named_field():
    assert "/username or password/i" in AUTH
    assert ": /password/i.test(msg) ? [elements.authPassword]" in AUTH
    assert ": /username/i.test(msg) ? [elements.authUsername]" in AUTH


def test_unknown_user_plain_words_and_copy_fallback():
    assert "No reset code was made for that username" in AUTH
    assert "long-press to copy" in AUTH
    assert "(pointer: coarse)" in AUTH


def test_shloka_off_and_greeting_off_do_no_wasted_work():
    assert "shlokaEl.classList.toggle('hidden', returning || !welcomeShlokaOn())" in WELCOME
    assert "const artSrc = greetingOn ? WELCOME_ART[storedWelcomeArt()] : ''" in WELCOME
    assert "greetingOn && frameEl" in WELCOME


def test_begin_focus_visible_on_short_screens():
    assert "beginOffscreen" in WELCOME
    assert "preventScroll: welcome && !beginOffscreen" in WELCOME


def test_token_actions_wrap_not_squeeze():
    assert ".auth-token-actions{gap:var(--space-5);align-items:stretch;flex-wrap:wrap;}" in CSS
    assert "flex:1.4 1 10rem" in CSS
