"""Lane A (welcome/login + chat) regression pins, 2026-12-26.

Two defects reproduced in real Chromium before fixing:
1. A Hindi welcome led to a half-English sign-in (the description was
   hard-coded English) and a fully English forgot/reset flow — the
   worst moment to lose a Hindi-first user. The auth screens now use
   catalogue keys, translated in every full pack.
2. The finished reply blinked faint: ``.msg:last-child`` replayed
   fadeUp whenever the reply node was rebuilt (finalise/history
   re-render). Only a genuinely new live message animates now.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
INDEX = (FE / "index.html").read_text(encoding="utf-8")
AUTH = (FE / "js/features/auth/auth.js").read_text(encoding="utf-8")
CHAT = (FE / "js/features/chat/chat.js").read_text(encoding="utf-8")
CSS = (FE / "css/style.css").read_text(encoding="utf-8")

AUTH_KEYS = [
    "create_account_desc", "back_to_sign_in", "forgot_desc",
    "show_reset_code", "reset_code_save", "copy_code",
    "saved_continue", "set_new_password", "reset_desc",
    "reset_code", "new_password", "password_rules",
]
FULL_PACKS = ["hi", "bn", "ta", "te", "mr", "gu", "kn", "ml", "pa",
              "or", "as", "ur"]


def _pack(code):
    if code == "en":
        src = (FE / "js/shared/i18n_catalogue.js").read_text(
            encoding="utf-8")
        body = re.search(r"export const EN = \{\n(.*?)\n\};", src,
                         re.S).group(1)
    else:
        body = (FE / f"js/shared/i18n_packs/{code}.js").read_text(
            encoding="utf-8")
    return {k: json.loads(v) for k, v in re.findall(
        r'^  "([^"]+)": ("(?:[^"\\]|\\.)*"),', body, re.M)}


def test_auth_keys_in_english_and_every_full_pack():
    en = _pack("en")
    for key in AUTH_KEYS:
        assert en[key].strip(), key
    for code in FULL_PACKS:
        pack = _pack(code)
        for key in AUTH_KEYS:
            assert pack[key].strip(), (code, key)
            # A real translation, not the English copied across.
            assert pack[key] != en[key], (code, key)


def test_forgot_reset_screens_are_localised():
    for key in ("back_to_sign_in", "reset_password", "forgot_desc",
                "username", "show_reset_code", "reset_code_save",
                "copy_code", "saved_continue", "set_new_password",
                "reset_desc", "reset_code", "new_password",
                "password_rules", "confirm_password", "sign_in_desc"):
        assert f'data-i18n="{key}"' in INDEX, key
    # Dynamic labels repaint in the chosen language too.
    assert "t('show_reset_code')" in AUTH
    assert "t('reset_password')" in AUTH
    assert "'Show my reset code'" not in AUTH
    assert "'Reset password'" not in AUTH


def test_signin_description_repaints_with_language():
    assert "'create_account_desc' : 'sign_in_desc'" in AUTH
    assert "Sign in to pick up your chats on this device." not in AUTH
    assert "protect your chats and settings" not in AUTH


def test_only_new_live_messages_animate():
    assert ".messages .msg.msg-enter{animation:fadeUp" in CSS
    assert ".messages .msg:last-child{animation" not in CSS
    # Live appends carry the class (user, streaming reply, instant,
    # council, temporary, clarify); rebuilt/final/history nodes are
    # built without it, so a reply being read never blinks faint.
    assert CHAT.count("classList.add('msg-enter')") == 6
    assert "'msg assistant msg-enter'" in CHAT
    assert "finalNode.classList.add('msg-enter')" not in CHAT
    assert "fresh.classList.add('msg-enter')" not in CHAT
