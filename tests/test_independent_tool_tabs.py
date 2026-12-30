"""Exercise the actual launchers, tab strip, and editors in a small-screen shell."""
from playwright.sync_api import expect

from tests.workspace_browser import shell


def test_create_switches_without_replacing_editors():
    with shell(390, 844) as page:
        page.evaluate("""async () => {
            document.querySelector('#authOverlay').remove();
            document.querySelector('.app-shell').inert = false;
            document.querySelector('#surfaceStyles').media = 'all';
            window.fetch = async () => Response.json({features: {}, items: [], results: []});
            const tabs = await import('/js/features/tabs/tabs.js');
            const directory = await import('/js/features/tabs/directory.js');
            tabs.initTabs();
            tabs.registerTabRenderer('create', directory.renderCreateHub);
            tabs.showTool('create');
        }""")
        launcher = page.locator('#tabbody-tool-create')
        expect(launcher.locator('[data-open-tool]')).to_have_count(11)
        expect(launcher.locator('[role="tablist"], #studioPrompt, #dsBrief')).to_have_count(0)
        launcher.locator('[data-open-tool="create.image"]').click()
        prompt = page.locator('#studioPrompt')
        prompt.fill("Street at night")
        image_tab = page.locator('[data-tab-id="feat-create.image"]')
        create_tab = page.locator('[data-tab-id="tool-create"]')
        image_tab.evaluate("el => window.originalImageTab = el")
        create_tab.click()
        expect(launcher.locator('[data-open-tool="create.image"]')).to_have_attribute('data-open', '')
        search = launcher.get_by_role("searchbox")
        # A heading may include a tool name. ArrowDown and Enter should still
        # lead to the matching tool, e.g. Data instead of Documents.
        for term, name in (("data", "data"), ("video", "media"), ("PowerPoint", "documents")):
            search.fill(term)
            search.press("ArrowDown")
            expect(launcher.locator(f'[data-open-tool="create.{name}"]')).to_be_focused()
        search.fill("Design")
        search.press("Enter")
        brief = page.locator('#dsBrief')
        brief.fill("A portfolio for an illustrator")
        image_tab.click()
        expect(prompt).to_have_value("Street at night")
        expect(brief).to_be_hidden()
        assert image_tab.evaluate("el => el === window.originalImageTab")
        create_tab.click()
        search.press("Enter")
        expect(brief).to_have_value("A portfolio for an illustrator")
        expect(page.locator('[data-tab-id="feat-create.design"]')).to_have_count(1)
        expect(page.locator('#toolTabList [role="tab"]')).to_have_count(3)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
