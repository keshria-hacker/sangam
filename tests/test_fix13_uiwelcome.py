"""FIX13-UIWELCOME — welcome/login/account placement + premium pass.

Static pins for the measured repairs (geometry proven by
tests/e2e/probe_fix13_uiwelcome.py, before/after in
docs/planning/fix13/FIX13-UIWELCOME.md): one card width/edge for
sign-in/forgot/reset, field groups (label 6px above its input, not
16px floating between fields), header row on every step, real type
hierarchy, token actions one row/one height, account rows >=40px,
Tab trapped inside the aria-modal overlay, plain auth errors, and
focus landing on the field that must change.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
CSS = (FE / "css" / "style.css").read_text(encoding="utf-8")
HTML = (FE / "index.html").read_text(encoding="utf-8")
AUTH = (FE / "js/features/auth/auth.js").read_text(encoding="utf-8")
WELCOME = (FE / "js/features/auth/welcome.js").read_text(encoding="utf-8")
BLOCK = CSS[CSS.index("FIX13-UIWELCOME"):]


def test_one_card_edge_every_step():
    assert ".auth-card,.auth-alt-form{width:min(100%,440px)" in BLOCK
    assert '.auth-card--welcome[data-stage="auth"],.auth-card--plain{width:min(100%,440px)' in BLOCK
    # Header row: back start edge, logo end edge, every step.
    assert HTML.count('class="auth-headrow"') == 3
    assert ".auth-headrow{display:flex;align-items:center;justify-content:space-between" in BLOCK
    # The duplicate kicker above the sign-in title is gone.
    signin = HTML[HTML.index('id="authSigninStage"'):HTML.index('id="authForgotForm"')]
    assert "auth-kicker" not in signin


def test_field_groups_and_type_hierarchy():
    # Label belongs to its input: grouped, 6px apart.
    assert HTML.count('class="auth-field') >= 7
    assert ".auth-field{display:flex;flex-direction:column;gap:var(--space-3)" in BLOCK
    assert ".auth-card input,.auth-alt-form input{margin:0;min-height:48px" in BLOCK
    # Submit text is a chosen size, not the 13.33px browser default.
    assert ".auth-submit{margin-top:var(--space-12);min-height:48px" in BLOCK
    assert "font-size:var(--text-base);font-weight:600" in BLOCK
    # Shloka/om escape the .auth-card p 13px flattening.
    assert ".auth-card .auth-welcome-shloka-dev{font-size:var(--text-heading)" in BLOCK
    assert ".auth-welcome-namaste{font-size:var(--text-hero)" in BLOCK
    # English does not greet twice ("Namaste · Hello").
    assert "code !== 'en'" in WELCOME


def test_token_row_and_account_rows():
    # P51B108-C: token row wraps at 390px instead of squeezing.
    assert ".auth-token-actions .auth-submit{margin-top:0;flex:1.4 1 10rem" in BLOCK
    assert "flex-wrap:wrap" in BLOCK
    assert ".auth-copy-btn{min-height:48px" in BLOCK
    # FIX14 reconciled the UITABS/UIWELCOME conflict (260px column
    # width, 36px menu rows; the seam brace accident had silently
    # picked UITABS on desktop and UIWELCOME on phones).
    assert ".profile-popup-item{min-height:36px;}" in BLOCK
    assert "@media (pointer:coarse){.profile-popup-item{min-height:44px;}}" in BLOCK
    # Popup shares the profile row's start edge, clamped both sides.
    # Merged truth (FIX13-UITABS clamp formula won the seam).
    assert "let left = Math.max(viewportPad, Math.min(rect.left," in AUTH
    assert "window.innerWidth - popup.offsetWidth - viewportPad" in AUTH


def test_focus_trap_and_token_focus():
    assert "elements.authOverlay?.addEventListener('keydown'" in AUTH
    assert "e.key !== 'Tab'" in AUTH
    # Token landing moves focus to Continue (was: <body>).
    assert "elements.authContinueReset?.focus()" in AUTH


def test_plain_errors_and_focus_field():
    assert "function plainAuthMessage" in AUTH
    assert "Can't reach Sangam. Make sure it is still running" in AUTH
    # Safe JSON: a non-JSON 502 no longer throws a parser message.
    assert "try { data = await response.json(); } catch { data = {}; }" in AUTH
    # Weak/invalid password focuses (and marks) only the password
    # field; "Invalid username or password" marks both (P51B108-C).
    assert "/username or password/i.test(msg)" in AUTH
    assert ": /password/i.test(msg) ? [elements.authPassword]" in AUTH
    # aria-describedby keeps the password rules beside the error.
    assert "described.push(errorEl.id)" in AUTH
    assert "setAttribute('aria-describedby', 'authPasswordRules')" in AUTH


def test_input_semantics():
    # Recovery codes contain letters: no numeric-only keyboard.
    totp = HTML[HTML.index('id="authTotp"'):HTML.index('id="authError"')]
    assert "inputmode" not in totp
    assert 'autocapitalize="none"' in totp
    # Usernames are not capitalised/corrected by phone keyboards.
    assert HTML.count('autocapitalize="none" autocorrect="off" spellcheck="false"') >= 3
    # Language select is named by its visible label alone.
    assert 'id="authWelcomeLang" name="welcome_language"></select>' in HTML
