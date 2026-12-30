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


def test_saving_an_agent_refreshes_both_lists_before_the_initial_load_finishes():
    with shell(1280, 800) as page:
        page.evaluate("""async () => {
            document.querySelector('#authOverlay').remove();
            document.querySelector('.app-shell').inert = false;
            document.querySelector('#surfaceStyles').media = 'all';
            window.listReads = 0;
            window.fetch = async (url, options) => {
                if (!String(url).endsWith('/agents')) return Response.json([]);
                if (options?.method === 'POST') return Response.json({id: 'new'}, {status: 201});
                if (++window.listReads === 1) {
                    // Simulate a transport that still delivers a response after cancellation.
                    window.initialSignal = options.signal;
                    await new Promise(resolve => { window.finishInitialRead = resolve; });
                    return Response.json([]);
                }
                return Response.json([{id: 'new', name: 'Editor', tool_names: []}]);
            };
            const tabs = await import('/js/features/tabs/tabs.js');
            tabs.initTabs();
            tabs.showTool('work.agents');
        }""")
        page.wait_for_function('window.listReads === 1')
        page.locator('#hubNew').click()
        form = page.locator('#hubForm')
        form.get_by_role('textbox', name='Name', exact=True).fill('Editor')
        form.get_by_role('button', name='Create', exact=True).click()
        mine = page.locator('#hubMine')
        picker = page.locator('[data-delegate-agent]')
        expect(mine).to_contain_text('Editor')
        expect(picker).to_have_value('new')
        assert page.evaluate('window.initialSignal.aborted')
        page.evaluate('window.finishInitialRead()')
        expect(page.locator('[id="tabbody-feat-work.agents"]')).not_to_have_attribute('aria-busy', 'true')
        expect(mine).to_contain_text('Editor')
        expect(picker).to_have_value('new')
        assert page.evaluate('window.listReads') == 2
