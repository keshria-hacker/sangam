"""P51B117-C pins: welcome/auth/sidebar perfect existing.

Second reset re-armed, wrong authentication code marks its own
field, copy label restores, profile popup survives resize/scroll
and closes truthfully across the sidebar breakpoint, Back focuses
the next field, no duplicate artwork/avatar names.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUTH = (ROOT / "mainfiles/frontend/js/features/auth/auth.js").read_text(encoding="utf-8")
WELCOME = (ROOT / "mainfiles/frontend/js/features/auth/welcome.js").read_text(encoding="utf-8")
SIDEBAR = (ROOT / "mainfiles/frontend/js/features/sidebar/sidebar.js").read_text(encoding="utf-8")
INDEX = (ROOT / "mainfiles/frontend/index.html").read_text(encoding="utf-8")


def test_second_reset_rearmed():
    assert "elements.authResetSubmit.classList.remove('hidden');" in AUTH
    assert "el.disabled = false;" in AUTH
    assert "elements.authResetSuccess.textContent = '';" in AUTH


def test_wrong_authentication_code_marks_code_field():
    assert "/authentication code|totp|recovery code/i" in AUTH
    assert "? [elements.authTotp]" in AUTH
    # Submit clears the code field's mark with the others.
    assert "elements.authConfirmPassword,\n     elements.authTotp]);" in AUTH


def test_copy_label_restores_fixed_original():
    assert "const copyLabel = elements.authCopyToken?.innerHTML;" in AUTH
    assert "clearTimeout(copyTimer);" in AUTH
    assert "const original = elements.authCopyToken.innerHTML;" not in AUTH


def test_profile_popup_survives_reposition_and_breakpoint():
    assert "const wasShown = popup.classList.contains('show');" in AUTH
    assert "if (!wasShown) popup.classList.remove('show');" in AUTH
    change = SIDEBAR.split("mobileSidebarLayout.addEventListener('change'")[1]
    assert change.index("closeProfilePopup();") < change.index("closeMobileSidebar();")


def test_back_focuses_next_field_and_clears_reset_marks():
    assert "if (!_resetDone && elements.authUsername.value.trim())" in AUTH
    assert "clearAuthError(elements.authResetError," in AUTH


def test_no_duplicate_artwork_or_avatar_names():
    assert "img.alt = '';" in WELCOME
    assert 'id="profileAvatar" aria-hidden="true"' in INDEX
    assert 'id="profilePopupAvatar" aria-hidden="true"' in INDEX
    # Sidebar law destinations stay New chat + Search + profile.
    for marker in ('id="newChatBtn"', 'id="searchChats"', 'id="profileSection"'):
        assert marker in INDEX
