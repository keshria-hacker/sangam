"""H1 first-open lane: welcome/login errors + phone pairing labels.

Reproduced in a real browser (1280x900 + 390x844, fresh backend):
(1) a username with a space or @ was answered only "Username is
not in the right format." and the form never stated the format;
(2) a short username / empty password got the browser's native
validation bubble, not the plain in-app error; (3) "An account
already exists. Please sign in." left the form in Create-account
mode with no forgot link; (4) Enter on the pair page did nothing
and its error was not the field's description; (5) revoke success
spoke of a "token". Contrast, overflow and 44px phone targets
measured fine and are not changed.
"""
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
AUTH = (FE / "js/features/auth/auth.js").read_text(encoding="utf-8")
PAIR = (FE / "js/features/auth/pair.js").read_text(encoding="utf-8")
DEVICES = (FE / "js/features/settings/devices.js").read_text(encoding="utf-8")
INDEX = (FE / "index.html").read_text(encoding="utf-8")

os.environ.setdefault("TEST_MODE", "1")
for _p in (str(ROOT), str(ROOT / "mainfiles")):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def test_username_format_is_stated_before_and_in_the_error():
    # Hint on the register form, tied to the field.
    assert 'id="authUsernameRules"' in INDEX
    assert "No spaces or @." in INDEX
    assert "authUsernameRules" in AUTH
    assert "'authUsernameRules'" in AUTH
    # Client check says the format, focuses the username.
    assert "/^[A-Za-z0-9_.-]{3,64}$/.test(username)" in AUTH
    assert "no spaces or @." in AUTH


def test_backend_username_error_names_the_format():
    from backend.schemas import AuthCredentialsIn
    from pydantic import ValidationError

    for bad in ("abhi shek", "abhi@example.com", "अभिषेक"):
        with pytest.raises(ValidationError) as caught:
            AuthCredentialsIn(username=bad, password="GoodPass123")
        assert "No spaces or @ signs." in str(caught.value)
    ok = AuthCredentialsIn(username="abhi.shek-1_x", password="GoodPass123")
    assert ok.username == "abhi.shek-1_x"


def test_short_or_empty_fields_get_the_plain_in_app_error():
    # novalidate: no native bubble; submitAuthForm checks instead.
    assert 'id="authForm" data-stage="welcome" novalidate' in INDEX
    assert "Please enter your password." in AUTH
    assert "password.length >= 10, 'at least 10 characters'" in AUTH


def test_duplicate_account_becomes_the_sign_in_form():
    body = AUTH.split("const duplicate =")[1].split("showAuthError")[0]
    assert "dataset.mode = 'login'" in body
    assert "authConfirmWrap.classList.add('hidden')" in body
    assert "authForgotLink.classList.remove('hidden')" in body
    assert "t('welcome_sign_in')" in body
    # Submit label follows the (possibly switched) mode, and the
    # password is the field to fix next.
    assert "dataset.mode === 'register'" in AUTH
    assert "duplicate ? [elements.authPassword]" in AUTH


def test_pair_page_enter_and_error_description():
    assert "e.key === 'Enter' && e.target.matches('input')" in PAIR
    assert "connectBtn.click()" in PAIR
    assert 'id="pairError"' in PAIR
    assert "setAttribute('aria-describedby', 'pairError')" in PAIR
    assert "removeAttribute('aria-describedby')" in PAIR


def test_revoke_wording_is_plain():
    assert "token stops working" not in DEVICES
    assert "signed out now and must pair again" in DEVICES
    assert "revoked — pair again to use this device" in DEVICES
