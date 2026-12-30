"""Compare real Chat shell screenshots with reviewed platform baselines."""

import sys
from pathlib import Path

from PIL import Image, ImageChops
from playwright.sync_api import expect

BASELINES = Path(__file__).resolve().parent / 'visual-baselines' / sys.platform
VIEWPORTS = {
    'desktop': {'width': 1280, 'height': 800},
    'tablet': {'width': 820, 'height': 900},
    'mobile': {'width': 390, 'height': 844},
}
PIXEL_TOLERANCE = 30
MAX_CHANGED_FRACTION = 0.004


def compare_screenshot(actual: Path, reference: Path) -> float:
    """Return the fraction whose largest RGB channel difference crosses tolerance."""
    if not reference.is_file():
        raise AssertionError(
            f'Missing visual baseline {reference}. Run verify_app_smoke.py --update-visual-baselines.'
        )
    with Image.open(actual) as current, Image.open(reference) as baseline:
        if current.size != baseline.size:
            raise AssertionError(f'{actual.name} measured {current.size}, expected {baseline.size}')
        difference = ImageChops.difference(current.convert('RGB'), baseline.convert('RGB'))
        red, green, blue = difference.split()
        peak = ImageChops.lighter(ImageChops.lighter(red, green), blue)
        changed = sum(peak.histogram()[PIXEL_TOLERANCE + 1:])
        fraction = changed / (current.width * current.height)
        if fraction > MAX_CHANGED_FRACTION:
            difference.point(lambda value: min(255, value * 3)).save(actual.with_suffix('.diff.png'))
        return fraction


def verify_chat_visuals(page, artifacts: Path, *, update: bool) -> None:
    saved_chat = page.evaluate('''async () => {
        const {apiPost} = await import('/js/shared/http.js');
        const {loadChatList} = await import('/js/features/sidebar/sidebar.js');
        const chat = await (await apiPost('/chats', {
            title: 'Archive summary', model: 'mock::smoke-test',
        })).json();
        await apiPost(`/chats/${chat.id}/messages`, {messages: [
            {role: 'user', content: 'Summarize the archive in three steps.'},
            {role: 'assistant', content: 'Start with the index. Review the key records. Then write a short summary.'},
        ]});
        await loadChatList();
        return chat.id;
    }''')
    page.locator(f'#chatHistory [data-chat-id="{saved_chat}"]').click()
    composer = page.locator('#messageInput')
    expect(page.locator('#messages [data-test-id="msg-assistant"] [data-test-id="assistant-response"]')).to_have_text(
        'Start with the index. Review the key records. Then write a short summary.', timeout=30000,
    )
    expect(page.locator('#chatHistory [data-test-id="chat-item"]')).to_have_count(1)
    page.get_by_role('button', name='Dismiss notification').evaluate_all('(buttons) => buttons.forEach((button) => button.click())')
    expect(page.locator('#toastContainer [data-test-id="toast"]')).to_have_count(0)
    # Retain the geometry of elapsed time and timestamps while hiding changing digits.
    page.add_style_tag(content='.msg-time, .msg-response-time { visibility: hidden; }')
    composer.fill('Which step should I start with?')
    page.evaluate('document.activeElement.blur()')
    artifacts.mkdir(parents=True, exist_ok=True)
    captures = []
    failures = []
    for theme in ('dark', 'light', 'contrast'):
        page.evaluate('''async (theme) => {
            const {setSetting} = await import('/js/shared/settings_store.js');
            setSetting('theme', theme);
        }''', theme)
        expect(page.locator('html')).to_have_attribute('data-theme', 'light' if theme == 'light' else 'dark')
        assert page.locator('html').evaluate("(html) => html.hasAttribute('data-high-contrast')") == (theme == 'contrast')
        for device, viewport in VIEWPORTS.items():
            page.set_viewport_size(viewport)
            expect(composer).to_be_in_viewport(ratio=1)
            expect(page.locator('#sendBtn')).to_be_in_viewport(ratio=1)
            page.wait_for_function('''() => {
                const input = document.getElementById('messageInput');
                return input.scrollHeight <= input.clientHeight + 1;
            }''')
            name = f'chat-{theme}-{device}.png'
            actual = artifacts / name
            reference = BASELINES / name
            page.screenshot(path=actual, animations='disabled', caret='hide', scale='css')
            if update:
                captures.append((actual, reference))
            else:
                fraction = compare_screenshot(actual, reference)
                if fraction > MAX_CHANGED_FRACTION:
                    failures.append(f'{name} changed by {fraction:.2%}')
                else:
                    print(f'PASS: visual comparison {name} ({fraction:.2%} changed)', flush=True)
    assert not failures, f'Visual differences exceed {MAX_CHANGED_FRACTION:.2%}: {", ".join(failures)}. See {artifacts}.'
    if update:
        BASELINES.mkdir(parents=True, exist_ok=True)
        for actual, reference in captures:
            reference.write_bytes(actual.read_bytes())
            print(f'CAPTURE: {reference.name}', flush=True)
