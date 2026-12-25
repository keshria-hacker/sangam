"""P51B127-C: chat/composer final pass — measured clean, pins kept.

Probe (1280x900 + 390x844, real backend + Chromium, push SSE):
54/54. Send quiet/truthful empty, lit with words, Queue beside
Stop while generating and the queued message auto-sent; draft
survived reload and a network send failure (plain "could not
reach a model… Your message is kept below" + Retry); newline key
truth per width; Thinking real steps collapse/expand by keyboard;
Continue kept a typed draft; message actions/More menu/Edit/
Regenerate/Copy/Speak all keyboard-reachable with focus never on
<body>; phone targets 44px (composer, actions, More items, edit);
output transparent; overflow 0; no page errors. No defect found,
so no product code changed in this lane — these pins guard the
measured behaviour against regression.
"""
from pathlib import Path

import pytest

from tests.workspace_browser import mount, shell

ROOT = Path(__file__).resolve().parents[1]
CHAT = (ROOT / "mainfiles/frontend/js/features/chat/chat.js").read_text(
    encoding="utf-8")
MV = (ROOT / "mainfiles/frontend/js/features/chat/message_view.js").read_text(
    encoding="utf-8")
DESIGN = (ROOT / "DESIGN.md").read_text(encoding="utf-8")


def test_send_states_tell_the_truth():
    assert "'Queue message — sends after this reply'" in CHAT
    assert "'Send message — type something first'" in CHAT
    assert "btn.dataset.empty = String(empty);" in CHAT


def test_send_key_hint_is_spoken_and_matches_width():
    assert "input.setAttribute('aria-description', hint);" in CHAT
    assert "'Enter makes a new line. Tap Send to send your message.'" in CHAT
    assert "input.setAttribute('enterkeyhint'," in CHAT


def test_failure_keeps_message_and_says_so_plainly():
    assert "Your message is kept below." in CHAT
    assert "Check your internet connection" in CHAT


def test_message_actions_keyboard_walk_and_menu_escape():
    assert "'.msg-actions > button:not([disabled])" in MV
    assert "event.key === 'Escape' && !menu.classList.contains('hidden')" in MV
    assert "aria-expanded" in MV


@pytest.mark.parametrize("width,height", [(390, 844), (1280, 900)])
def test_chat_recovery_queue_and_keyboard(width, height):
    assert "Send names its state" in DESIGN
    assert "survives reload and failure, clears on success" in DESIGN
    with shell(width, height) as page:
        mount(page)
        prompt = page.locator('#messageInput')
        send = page.locator('#sendBtn')
        mic = page.locator('#micBtn')
        assert mic.is_visible()
        if width <= 640:
            for control in (mic, send):
                rect = control.bounding_box()
                assert min(rect['width'], rect['height']) >= 44
                assert rect['x'] + rect['width'] <= width
        prompt.fill('preserve these words')
        page.reload()
        mount(page)
        assert prompt.input_value() == 'preserve these words'

        stream = '**/api/chat/stream'
        page.route(stream, lambda route: route.abort())
        send.click()
        page.get_by_text('Your message is kept below.', exact=False).first.wait_for()
        assert prompt.input_value() == 'preserve these words'
        page.unroute(stream)

        # Hold the first stream open until the second prompt is queued.
        requests = []
        pending = []

        def reply(route):
            requests.append(route.request.post_data)
            if len(requests) == 1:
                pending.append(route)
            else:
                # Interrupt the second answer to expose Continue.
                route.fulfill(body='data: second answer\n\n', content_type='text/event-stream')

        page.route(stream, reply)
        with page.expect_request(stream):
            send.click()
        prompt.fill('queued words')
        send.click()
        pending[0].fulfill(body='data: first answer\n\ndata: [DONE]\n\n',
                           content_type='text/event-stream')
        resume = page.locator('.continue-reply-btn:visible').last
        resume.wait_for()
        assert len(requests) == 2 and 'queued words' in requests[1]
        prompt.fill('future draft')
        with page.expect_request(stream):
            resume.press('Enter')
        resume.wait_for()
        assert len(requests) == 3
        assert prompt.input_value() == 'future draft'
        more = page.locator('.msg-more-btn:visible').last
        more.press('Enter')
        assert more.get_attribute('aria-expanded') == 'true'
        page.keyboard.press('Escape')
        assert more.get_attribute('aria-expanded') == 'false'
        assert more.evaluate('(btn) => btn === document.activeElement')

        action = page.locator('.msg-actions > button:visible').last
        action.focus()
        page.keyboard.press('ArrowLeft')
        assert page.evaluate("!!document.activeElement.closest('.msg-actions')")
        assert not action.evaluate('(btn) => btn === document.activeElement')
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')


def test_instant_answer_never_credits_selected_model():
    with shell(390, 844) as page:
        mount(page)
        page.route('**/voice/instant-command', lambda route: route.fulfill(
            json={'handled': True, 'command': 'calculate', 'message': '220'}))
        page.locator('#messageInput').fill('increase 200 by 10 percent')
        page.locator('#sendBtn').click()
        answer = page.locator('#messages .msg.assistant').last
        answer.wait_for()
        assert '220' in answer.inner_text()
        assert 'no model used' in answer.inner_text()
        assert answer.locator('.msg-author').inner_text() == 'Sangam'
        assert 'Message from Sangam' in answer.get_attribute('aria-label')
        assert answer.locator('.msg-provider-tag').count() == 0
