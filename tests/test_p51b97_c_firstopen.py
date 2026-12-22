"""P51B97-C: first-open journey defects.

Measured at base 643df4018 (probe_p51b97_c_firstopen audit,
1280x900 + 390x844): pure welcome -> click -> create account ->
empty chat + first-run setup (no model) -> skip/banner/dismiss ->
onboarding card, mobile login, draft survival (reload, suggestion,
no-model send, aborted send), Thinking real steps/transparent
output/Speak all worked; overflow 0, unnamed 0, mobile targets
>=44, desktop auth/setup >=40.

Three defects: (1) picking Hindi on the welcome screen changed
nothing visible — the language pack loads on demand and the
welcome/auth words were painted before it landed, with no repaint
on arrival; (2) a failed sign-in error greeted the person again
after Back to welcome -> Begin; (3) dismissing the setup banner
dropped keyboard focus to <body>.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
WELCOME = (FE / "js/features/auth/welcome.js").read_text(encoding="utf-8")
SETUP = (FE / "js/features/setup/setup.js").read_text(encoding="utf-8")


def test_welcome_language_repaints_when_pack_arrives():
    assert "ensureLang" in WELCOME.split("from '../../shared/i18n.js'")[0]
    body = WELCOME.split("const repaintWhenPackArrives")[1].split(
        "langSelect.addEventListener")[0]
    # Repaint welcome words and re-tell auth.js (its title/submit).
    assert "render(code)" in body
    assert "sangam:welcome-lang" in body
    # A stale pack arrival never repaints over a newer choice.
    assert "code !== picked" in body
    # Both the stored first-open language and a fresh pick repaint.
    assert WELCOME.count("repaintWhenPackArrives(code)") == 2


def test_back_to_welcome_clears_stale_auth_error():
    body = WELCOME.split("function setStage")[1].split("const advance")[0]
    assert "if (welcome)" in body
    assert "errorEl.textContent = ''" in body
    assert "errorEl.classList.add('hidden')" in body
    # Invalid marks go too, standing descriptions stay.
    assert "field.removeAttribute('aria-invalid')" in body
    assert "id !== 'authError'" in body


def test_setup_banner_dismiss_lands_focus():
    body = SETUP.split("function dismissSetup()")[1].split("function showBanner")[0]
    assert "banner?.contains(document.activeElement)" in body
    assert "welcome.focus({ preventScroll: true })" in body
    assert "document.getElementById('messageInput')" in body
