"""Refine lane G: mobile/phone + voice/mic polish.

Reproduced before fixing (2026-12-26, Chromium 390x844, touch):
- composer meta (usage pills + token warning) was flex:0 0 auto
  on phones, so with two provider pills and a token warning the
  mic sat at x=542 and Send at x=630 — completely off a 390px
  screen; even one pill clipped Send to x=395;
- the workspace-tab composer mic sat in the left cluster
  (x=65, Send x=331), not beside Send, and its Mode select was
  a 36px touch target;
- the QR pairing finished states (expired / denied / too many
  codes / linking off) were a dead end: text only, no way back
  to type a fresh code without editing the address by hand.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
CSS = (FE / "css/style.css").read_text(encoding="utf-8")
PAIR = (FE / "js/features/auth/pair.js").read_text(encoding="utf-8")
HTML = (FE / "index.html").read_text(encoding="utf-8")


def test_phone_composer_meta_shrinks_never_pushes_send_off():
    assert ".composer-controls .composer-meta{margin-left:0;flex:0 1 auto;" \
        in CSS
    assert ".composer-controls .composer-meta{margin-left:0;flex:0 0 auto;}" \
        not in CSS
    # Usage pills hide on phones (provider name already did); a
    # token warning stays but truncates inside the meta slot.
    assert ".composer-meta .composer-usage{display:none;}" in CSS
    assert ".composer-meta .token-counter{max-width:100%;overflow:hidden;" \
        in CSS


def test_workspace_phone_mic_beside_send_and_select_touch_floor():
    assert '[data-chat-field="micBtn"]{margin-inline-start:auto;}' in CSS
    assert '.composer-row [data-chat-field="sendBtn"]' \
        "{margin-inline-start:0;}" in CSS
    assert ".composer-controls select{min-height:44px;}" in CSS


def test_pair_finished_state_offers_manual_code_path():
    finished = PAIR[PAIR.index("function showPairingFinished"):]
    finished = finished[:finished.index("\n  }")]
    assert 'href="/pair">Type a new code instead</a>' in finished
    assert "pair-again-link" in finished  # existing 52px target style


def test_sidebar_law_and_mic_visible_pins():
    # Sidebar destinations stay New chat + Search + profile only.
    sidebar = HTML[HTML.index('id="sidebar"'):HTML.index("</aside>")]
    assert 'id="newChatBtn"' in sidebar
    assert 'id="searchChats"' in sidebar
    assert 'id="profileSection"' in sidebar
    # Mic always visible beside Send in the main composer.
    assert HTML.index('id="micBtn"') < HTML.index('id="sendBtn"')


def test_browser_390_send_and_mic_on_screen_with_meta():
    from tests.workspace_browser import mount, shell
    with shell(390, 844) as page:
        mount(page)
        page.wait_for_timeout(400)
        result = page.evaluate("""() => {
          const pill = document.querySelector('[data-plan-pill]');
          pill.hidden = false;
          pill.innerHTML = '<span class="plan-pill">groq 12/100</span>'
            + '<span class="plan-pill">openrouter 3/50</span>';
          const tok = document.querySelector('#tokenCounter');
          tok.hidden = false; tok.classList.add('warning');
          tok.textContent = '~12k tokens';
          const mic = document.querySelector('#micBtn')
            .getBoundingClientRect();
          const send = document.querySelector('#sendBtn')
            .getBoundingClientRect();
          return {micR: mic.right, sendR: send.right, micW: mic.width,
                  sendW: send.width,
                  docSW: document.documentElement.scrollWidth};
        }""")
        assert result["docSW"] <= 390
        assert result["micR"] <= 390 and result["sendR"] <= 390
        assert result["micW"] >= 44 and result["sendW"] >= 44
