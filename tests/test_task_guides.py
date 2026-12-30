"""Local task guides and catalogue search in a real, isolated workspace."""
from playwright.sync_api import expect

from tests.workspace_browser import shell


def _open(page, destination):
    page.evaluate("""async dest => {
        document.querySelector('#authOverlay').remove();
        document.querySelector('.app-shell').inert = false;
        document.querySelector('#surfaceStyles').media = 'all';
        window.writes = [];
        window.fetch = async (url, options) => {
            if (options?.method && options.method !== 'GET') writes.push(String(url));
            return Response.json({features:{}, items:[], results:[]});
        };
        const tabs = await import('/js/features/tabs/tabs.js');
        const directory = await import('/js/features/tabs/directory.js');
        tabs.initTabs();
        tabs.registerTabRenderer('create', directory.renderCreateHub);
        tabs.registerTabRenderer('work', directory.renderWorkPage);
        tabs.showTool(dest);
    }""", destination)
    host = page.locator('#tabbody-tool-' + destination)
    expect(host.get_by_role('searchbox')).to_be_visible()
    return host


def test_guides_are_lazy_and_open_existing_tabs_without_losing_progress():
    with shell(390, 844) as page:
        scripts = []
        page.on('request', lambda request: scripts.append(request.url))
        host = _open(page, 'create')
        assert not any(url.endswith('/guides.js') for url in scripts)
        toggle = host.get_by_role('button', name='Task guides')
        toggle.press('Enter')
        selector = host.get_by_role('combobox', name='Choose a task')
        expect(selector).to_be_focused()
        selector.select_option(label='Design a landing page')
        guide = host.locator('.directory-guides')
        guide.get_by_role('checkbox').first.check()
        selector.select_option(label='Create a poster')
        expect(guide.get_by_role('status')).to_have_text('0 of 3 complete')
        selector.select_option(label='Design a landing page')
        expect(guide.get_by_role('status')).to_have_text('1 of 3 complete')
        assert page.evaluate('writes') == []
        open_design = guide.get_by_role('button', name='Open Design for step 2')
        open_design.click()
        brief = page.locator('#dsBrief')
        brief.fill('Keep this draft')
        create = page.locator('[data-tab-id="tool-create"]')
        create.click()
        expect(guide.get_by_role('status')).to_have_text('1 of 3 complete')
        open_design.click()
        expect(brief).to_have_value('Keep this draft')
        expect(page.locator('[data-tab-id="feat-create.design"]')).to_have_count(1)
        create.click()
        selector.press('Escape')
        expect(toggle).to_be_focused()
        expect(guide).to_be_hidden()


def test_all_guide_steps_reach_registered_tools_and_fit_the_screen():
    with shell(320, 800) as page:
        host = _open(page, 'work')
        host.locator('[data-guides]').click()
        guide = host.locator('.directory-guides')
        expect(guide.locator('select')).to_be_visible()
        result = page.evaluate("""async () => {
            const { guides } = await import('/js/features/tabs/guides.js');
            const { FEATURES } = await import('/js/features/tabs/features.js');
            const { mountTaskGuides } = await import('/js/shared/task_guides.js');
            const titles = new Map(FEATURES.map(f => [f.id, f.title]));
            const launched = new Set();
            for (const group of Object.values(guides)) {
                const root = document.createElement('div');
                mountTaskGuides(root, group, id => titles.get(id), id => launched.add(id));
                const select = root.querySelector('select');
                group.forEach(([title, ...steps], i) => {
                    select.selectedIndex = i;
                    select.dispatchEvent(new Event('change'));
                    const buttons = root.querySelectorAll('button');
                    if (buttons.length !== steps.length || select.selectedOptions[0].text !== title)
                        throw Error(title);
                    buttons.forEach((button, j) => {
                        if (button.textContent !== titles.get(steps[j][0])) throw Error(title);
                        button.click();
                    });
                });
            }
            return {used:[...launched].sort(), registered:[...titles.keys()].sort()};
        }""")
        assert result['used'] == result['registered']
        for width in (320, 390, 768, 1440):
            page.set_viewport_size({'width': width, 'height': 800})
            assert guide.evaluate('el => el.scrollWidth <= el.clientWidth')
            assert guide.locator('button').first.bounding_box()['height'] >= 44
        query = host.get_by_role('searchbox')
        query.fill('scheduled backup')
        expect(guide).to_be_hidden()
        query.press('ArrowDown')
        expect(host.locator('[data-open-tool="work.automations"]')).to_be_focused()
        page.keyboard.press('Escape')
        expect(query).to_be_focused()
        query.fill('pull request')
        query.press('ArrowUp')
        expect(host.locator('[data-open-tool="work.code"]')).to_be_focused()
        query.fill('')
        query.press('ArrowDown')
        page.keyboard.press('ArrowDown')
        expect(host.locator('[data-open-tool="work.calendar"]')).to_be_focused()
        page.keyboard.press('Home')
        expect(host.locator('[data-open-tool="work.tasks"]')).to_be_focused()


def test_model_search_indexes_names_ids_and_supported_capabilities_on_refresh():
    with shell(768, 900) as page:
        page.evaluate("""async () => {
            const {renderModelsWorkspace} = await import('/js/features/models/catalog.js');
            let count = 0;
            window.fetch = async url => Response.json(!String(url).endsWith('/models') ? [] : [
                {id:'local::one',name:'Canvas 4.1',provider:'local',capabilities:{vision:++count === 1}},
                {id:'local::two',name:'Canvas 41',provider:'local',capabilities:{vision:true}}
            ]);
            const host = document.createElement('main');
            document.body.replaceChildren(host);
            await renderModelsWorkspace(host);
        }""")
        search = page.get_by_role('searchbox')
        search.fill('VISION  ４.１')
        result = page.get_by_role('list', name='Available models')
        expect(result.locator('li')).to_have_count(1)
        expect(result).to_contain_text('Canvas 4.1')
        page.get_by_role('button', name='Refresh models').click()
        expect(result.locator('li')).to_have_count(0)
        search.fill('two see images')
        expect(result).to_contain_text('Canvas 41')


def test_tab_picker_and_directories_agree_on_everyday_searches():
    queries = {
        'create': {'presentation': 'documents', 'text to speech': 'voice',
                   'landing page': 'design', 'photo editor': 'image', 'CSV chart': 'data'},
        'work': {'to-do': 'tasks', 'pull request': 'code', 'permission review': 'approvals',
                 'scheduled backup': 'automations', 'unit tests': 'devqa'},
    }
    with shell(390, 844) as page:
        _open(page, 'create')
        page.locator('#tabAdd').click()
        picker = page.locator('[data-picker-search-input]')
        first = page.locator('[data-picker-results] button').first
        for dest, terms in queries.items():
            for text, tool in terms.items():
                picker.fill(text)
                expect(first).to_have_attribute('data-tab-tool', f'{dest}.{tool}')
        picker.press('Escape')
        for dest, terms in queries.items():
            page.evaluate("async id => (await import('/js/features/tabs/tabs.js')).showTool(id)", dest)
            directory = page.locator('#tabbody-tool-' + dest)
            for text, tool in terms.items():
                directory.get_by_role('searchbox').fill(text)
                result = directory.locator('[data-open-tool]:visible').first
                expect(result).to_have_attribute('data-open-tool', f'{dest}.{tool}')
