"""P9-FLOW — welcome -> click -> login/sign-up -> setup/home.

Static source pins (no browser): the first screen is pure welcome
(empty chalk scene, framed Krishna artwork, Namaste/shloka, language,
one gentle Begin, no form fields); click/tap/Enter shows sign-in with
the language carried through; back returns; greeting-off goes straight
to plain sign-in; a live session goes straight home (auth.js). The
Chromium probe in the batch evidence proves the behaviour end to end.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
JS = FE / "js"


def _read(rel):
    return (JS / rel).read_text(encoding="utf-8")


def test_first_screen_is_pure_welcome_no_fields():
    index = (FE / "index.html").read_text(encoding="utf-8")
    welcome = index[index.index('id="authWelcomeStage"'):
                    index.index('id="authSigninStage"')]
    for token in ('id="authWelcomeFrame"', 'id="authWelcomeGreeting"',
                  'id="authWelcomeShloka"', 'id="authWelcomeLang"',
                  'id="authBegin"', 'id="authWelcomeHint"'):
        assert token in welcome, token
    # No credential fields on the first screen.
    for token in ('id="authUsername"', 'id="authPassword"',
                  'id="authSubmit"'):
        assert token not in welcome, token
    signin = index[index.index('id="authSigninStage"'):]
    assert 'id="authBackToWelcome"' in signin  # back is always possible
    assert 'data-stage="welcome"' in index


def test_click_tap_enter_advance_and_back():
    welcome = _read("features/auth/welcome.js")
    assert "beginBtn?.addEventListener('click', advance)" in welcome
    assert "backBtn?.addEventListener('click', back)" in welcome
    # Tap anywhere sensible; the language picker stays a picker.
    assert "overlay?.addEventListener('click'" in welcome
    assert "closest('select, label, button, a, input, .auth-lang-picker')" in welcome
    # Keyboard Enter continues (except inside the language select).
    assert "e.key !== 'Enter'" in welcome
    # Focus follows the stage; hidden required fields cannot trap.
    assert "el.disabled = welcome" in welcome
    assert "authWelcomeGreeting" in welcome  # dialog named per stage
    auth = _read("features/auth/auth.js")
    # Enter on welcome means Begin, never a credential submit.
    assert "dataset.stage === 'welcome'" in auth
    assert "_welcomeFlow?.advance()" in auth
    # Forgot/reset returns to sign-in, not back to the ceremony.
    assert "_welcomeFlow?.showSignin()" in auth


def test_greeting_off_and_warnings_go_straight_to_signin():
    welcome = _read("features/auth/welcome.js")
    assert "greetingOn && !startAtSignin" in welcome
    assert "setStage('auth'" in welcome
    auth = _read("features/auth/auth.js")
    # A revoked/expired paired device warning is never hidden behind
    # the welcome step.
    assert "startAtSignin: Boolean(deviceDetail)" in auth
    css = (FE / "css" / "style.css").read_text(encoding="utf-8")
    assert ".auth-card--plain .auth-stage--welcome{display:none}" in css


def test_empty_chalk_scene_and_calm_transition():
    css = (FE / "css" / "style.css").read_text(encoding="utf-8")
    # Empty scene (lotus at dawn, no figures) behind welcome only.
    assert "auth-overlay--welcome-scene::before" in css
    assert "scene-lotus-dawn-768.webp" in css
    welcome = _read("features/auth/welcome.js")
    assert "welcome && greetingOn" in welcome  # plain never fetches it
    # Gentle fade/rise, stilled by both reduced-motion mechanisms.
    assert "@keyframes authStageEnter" in css
    # Global reduced-motion block stills flame + stage transition
    # (P9-FIX removed the redundant per-component rules).
    assert "@media(prefers-reduced-motion:reduce){*,*::before,*::after{" \
        in "".join(css.split())
    assert "body[data-reduce-motion] *,body[data-reduce-motion] *::before" in css
    assert "prefers-reduced-motion: reduce" in welcome  # JS agrees
    block = css[css.index(".auth-card--welcome"):css.index(".setup-personal")]
    assert "gradient" not in block and "glow" not in block


def test_flow_words_in_catalogue_full_packs():
    # P51-PERF-MOBILE lazy split: English eager + one module per pack.
    catalogue = _read("shared/i18n_catalogue.js")
    packs = {f.stem: f.read_text(encoding="utf-8")
             for f in (JS / "shared" / "i18n_packs").glob("*.js")}
    for key in ('"welcome_begin"', '"welcome_back"', '"welcome_tap_hint"'):
        # English in the catalogue (CATALOGUE_KEYS derives from EN
        # since FIX19-SPEED), 12 full packs.
        assert catalogue.count(key) == 1, (key, catalogue.count(key))
        assert sum(key in body for body in packs.values()) == 12, key
    assert '"welcome_begin": "Begin"' in catalogue
    assert '"welcome_begin": "शुरू करें"' in packs["hi"]
    welcome = _read("features/auth/welcome.js")
    for key in ("welcome_begin", "welcome_back", "welcome_tap_hint"):
        assert f"t('{key}')" in welcome
