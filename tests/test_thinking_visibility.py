"""Run with a Playwright page on Sangam's origin, before sending chat."""
import pytest
from playwright.sync_api import Page

from tests.workspace_browser import mount, shell


@pytest.mark.parametrize("size", [(1280, 900), (390, 844)])
def test_thinking_visibility(size):
    with shell(*size) as page:
        mount(page)
        verify_thinking_visibility(page)


def verify_thinking_visibility(page: Page) -> None:
    """Settings must apply even if the provider never sends another token."""
    page.evaluate("""async () => {
        const view = await import('/js/features/chat/message_view.js');
        const state = await import('/js/core/state.js');
        const node = document.createElement('article');
        node.id = 'visibility-fixture';
        document.body.append(node);
        state.setThinkingDisplayPref('expand');
        view.addThinkingStatus(node, 'Reading file');
        view.showReasoningInNode(node, 'Sample text', { thinkingState: state });
        node.querySelector('details').open = true;
        await new Promise(requestAnimationFrame);
        view.setThinkingPhase(node, 'done', 1);
    }""")
    panel = page.locator('#visibility-fixture')
    body = panel.locator('.msg-reasoning-content')
    assert body.is_visible()
    for choice in ('hide', 'expand'):
        page.evaluate("""async value => {
            const state = await import('/js/core/state.js');
            state.setThinkingDisplayPref(value);
        }""", choice)
        assert body.is_visible() == (choice == 'expand')
        assert panel.get_by_text('Reading file', exact=True).first.is_visible()
