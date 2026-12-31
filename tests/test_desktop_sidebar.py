"""Desktop sidebar changes must leave every tab and its contents in place."""
from playwright.sync_api import expect

from tests.workspace_browser import shell


def test_sidebar_leaves_workspace_and_tabs_stationary():
    with shell(1440, 900) as page:
        page.evaluate("""async () => {
            document.querySelector('#authOverlay').remove();
            document.querySelector('.app-shell').inert = false;
            document.querySelector('#surfaceStyles').media = 'all';
            window.fetch = async () => Response.json({features:{}, items:[], results:[]});
            const tabs = await import('/js/features/tabs/tabs.js');
            tabs.initTabs();
            (await import('/js/features/sidebar/sidebar.js')).initSidebar();
            tabs.registerTabRenderer('work', (await import('/js/features/tabs/directory.js')).renderWorkPage);
            for (const id of ['work','work.tasks','create.design','work']) tabs.showTool(id);
            await document.fonts.ready;
            window.measure = () => {
                const nodes = document.querySelectorAll(
                    '#sidebarToggle, #tabStrip, #tabStrip [role=tab], #tabAdd, .main-panel, ' +
                    '#tabbody-tool-work .tool-directory, #tabbody-tool-work .directory-search, ' +
                    '#approvalStrip, #composer, #welcomeScreen h1');
                return [...nodes].map(el => {
                    const {x,y,width,height} = el.getBoundingClientRect();
                    return [x,y,width,height,el.scrollLeft];
                });
            };
            document.querySelector('#approvalStrip').hidden = false;
        }""")
        sidebar = page.locator('#sidebar')
        toggle = page.locator('#sidebarToggle')
        search = page.locator('#tabbody-tool-work input[type=search]')
        search.fill('project')
        expect(toggle).to_have_attribute('aria-expanded', 'false')
        for width, direction in [(1440, 'ltr'), (1100, 'rtl'), (1600, 'rtl'), (960, 'ltr')]:
            page.set_viewport_size({'width': width, 'height': 850})
            page.evaluate("""async dir => {
                document.documentElement.dir = dir;
                await new Promise(requestAnimationFrame);
                await new Promise(requestAnimationFrame);
            }""", direction)
            before = page.evaluate('measure()')
            frames = page.evaluate("""async () => {
                const frames = [];
                document.getElementById('sidebarToggle').click();
                const sidebar = document.getElementById('sidebar');
                do {
                    await new Promise(requestAnimationFrame);
                    frames.push(measure());
                } while (sidebar.getAnimations().some(a => a.playState === 'running'));
                return frames;
            }""")
            assert all(frame == before for frame in frames), (width, direction)
            expect(toggle).to_have_attribute('aria-expanded', 'true')
            expect(sidebar).not_to_have_attribute('inert', '')
            expect(page.locator('.main-panel')).not_to_have_attribute('inert', '')
            strip = page.locator('#tabStrip').bounding_box()
            assert abs(sidebar.bounding_box()['y'] - strip['y'] - strip['height']) < 1
            handle = page.locator('#sidebarResize')
            for key in ('End', 'Home', 'Enter'):
                handle.press(key)
                assert page.evaluate('measure()') == before
            handle.press('Escape')
            expect(toggle).to_be_focused()
            expect(sidebar).to_have_attribute('inert', '')
            assert page.evaluate('measure()') == before
            expect(search).to_have_value('project')
        toggle.click()
        page.locator('[data-tab-id="feat-create.design"]').click()
        expect(toggle).to_have_attribute('aria-expanded', 'false')
        brief = page.locator('#dsBrief')
        brief.fill('Keep this draft')
        toggle.click()
        brief.focus()
        expect(toggle).to_have_attribute('aria-expanded', 'false')
        expect(brief).to_have_value('Keep this draft')
        page.locator('#mainTab').click()
        page.locator('#messageInput').fill('Still drafting')
        page.evaluate("""async () => Promise.all(document.querySelector('#welcomeScreen')
            .getAnimations({subtree:true}).filter(a => a.effect.getTiming().iterations !== Infinity)
            .map(a => a.finished.catch(() => {})))""")
        before = page.evaluate('measure()')
        toggle.click()
        expect(sidebar).not_to_have_attribute('inert', '')
        assert page.evaluate('measure()') == before
        toggle.click()
        expect(page.locator('#messageInput')).to_have_value('Still drafting')


def test_desktop_edges_and_guarded_previews():
    with shell(1280, 860) as page:
        page.evaluate("""async () => {
            document.querySelector('#authOverlay').remove();
            document.querySelector('.app-shell').inert = false;
            document.querySelector('#surfaceStyles').media = 'all';
            window.calls = [];
            const art = {id:'art-0123456789ab',title:'Example page',type:'html'};
            window.fetch = async url => {
                calls.push(url);
                if (url === '/api/artifacts/' + art.id) return Response.json({
                    ...art,content:`<h1>Saved page</h1><script>
                      try { window.parent.document.querySelector("h1"); }
                      catch { document.body.dataset.isolated="yes"; }
                    </script>`});
                return Response.json({artifacts:[art], items:[], features:{}});
            };
            (await import('/js/features/tabs/tabs.js')).initTabs();
            (await import('/js/features/sidebar/sidebar.js')).initSidebar();
            window.setHover = async on => (await import('/js/shared/settings_store.js')).setSetting('sidebarHover', on);
        }""")
        left = page.locator('#sidebarToggle')
        right = page.locator('#artifactsToggle')
        drawer = page.locator('#artifactsDrawer')
        chat = page.locator('#mainTab')
        box = chat.bounding_box()
        page.mouse.move(1, 220)
        expect(left).to_have_attribute('aria-expanded', 'true')
        page.mouse.move(620, 220)
        expect(left).to_have_attribute('aria-expanded', 'false')
        assert page.evaluate('calls.filter(url=>url.includes("/artifacts"))') == []
        page.mouse.move(1279, 240)
        expect(drawer.get_by_text('Example page')).to_be_visible()
        page.mouse.move(600, 400)
        expect(drawer).to_be_hidden()
        assert chat.bounding_box() == box
        page.evaluate('setHover(false)')
        page.mouse.move(1, 300)
        page.wait_for_timeout(260)
        expect(left).to_have_attribute('aria-expanded', 'false')
        left.click()
        expect(left).to_have_attribute('aria-expanded', 'true')
        left.click()
        page.mouse.move(1278, 450)
        page.wait_for_timeout(260)
        expect(drawer).to_be_hidden()
        right.press('Enter')
        demo = drawer.get_by_role('button', name='HTML demo')
        demo.click()
        frame = drawer.frame_locator('iframe')
        expect(drawer.locator('iframe')).to_have_attribute('sandbox', 'allow-scripts')
        frame.get_by_role('button', name='Add one').click()
        expect(frame.locator('output')).to_have_text('1')
        drawer.get_by_role('button', name='View source').click()
        expect(drawer.locator('pre')).to_contain_text('<output')
        expect(drawer.locator('iframe')).to_have_count(0)
        drawer.get_by_text('Example page').click()
        expect(frame.locator('h1')).to_have_text('Saved page')
        expect(frame.locator('body')).to_have_attribute('data-isolated', 'yes')
        expect(drawer.get_by_role('button', name='Open in tab')).to_be_visible()
        assert chat.bounding_box() == box
        drawer.get_by_role('button', name='View source').press('Escape')
        expect(drawer).to_be_hidden()
        expect(right).to_be_focused()
        expect(drawer.locator('iframe')).to_have_count(0)
        right.click()
        drawer.get_by_text('Example page').click()
        drawer.get_by_role('button', name='Open in tab').click()
        expect(drawer).to_be_hidden()
        editor = page.locator('#ceContent:visible')
        editor.fill('<h1>Unsent changes</h1>')
        right.click()
        drawer.get_by_role('button', name='Preview draft').click()
        expect(frame.locator('h1')).to_have_text('Unsent changes')
        right.click()
        expect(editor).to_have_value('<h1>Unsent changes</h1>')
        page.evaluate("document.documentElement.dir='rtl'; setHover(true)")
        page.mouse.move(1, 240)
        expect(drawer).to_be_visible()
        assert drawer.bounding_box()['x'] == 0
        right.click()
        page.mouse.move(1279, 250)
        expect(left).to_have_attribute('aria-expanded', 'true')


def test_chat_html_is_private_until_saved_and_editable_in_documents(tmp_path, monkeypatch):
    from tests.test_rao_e import _auth, _client

    client = _client(tmp_path, monkeypatch, "chat_html.db")
    headers = _auth(client)
    writes = []

    def artifacts(route):
        req = route.request
        path = req.url.removeprefix("http://localhost")
        payload = req.post_data_json if req.post_data else None
        result = client.request(req.method, path, headers=headers, json=payload)
        if req.method == "POST":
            writes.append((payload, result.status_code))
        route.fulfill(status=result.status_code, json=result.json())

    html = '<main><h1>Project outline</h1></main>'
    with shell(1440, 900) as page:
        page.route('**/api/artifacts**', artifacts)
        page.evaluate("""async content => {
            document.querySelector('#authOverlay').remove();
            document.querySelector('.app-shell').inert = false;
            document.querySelector('#surfaceStyles').media = 'all';
            const tabs = await import('/js/features/tabs/tabs.js');
            tabs.initTabs();
            (await import('/js/features/sidebar/sidebar.js')).initSidebar();
            const {createChatWorkspaceState} = await import('/js/core/state.js');
            const {createMessageRenderer} = await import('/js/features/chat/message_view.js');
            const state = createChatWorkspaceState();
            const noop = () => {};
            const render = createMessageRenderer({
              ...state, getSelectedModel: () => null, editMessage: noop, regenerate: noop,
              continueResponse: noop, branchMessage: noop, branchWithModel: noop,
              quoteMessage: noop, openMessageLabels: noop, copyMessageLink: noop,
              exportMessage: noop, resolveMessageModel: () => null, getProjectId: () => null
            });
            document.getElementById('welcomeScreen').classList.add('hidden');
            state.setMessages([{role:'assistant',id:'a1b2c3d4e5f6',content}]);
            document.getElementById('messages').replaceChildren(...state.getMessages().map(render));
        }""", f'```html\n{html}\n```\n\n```css\nh1 {{ color: green }}\n```')
        message = page.locator('#messageInput')
        message.fill('Keep this text')
        preview = page.get_by_role('button', name='Preview HTML', exact=True)
        expect(preview).to_have_count(1)
        source = page.locator('#messages pre > code').first.text_content()
        assert source == html + '\n'  # The rendered fence includes its final newline.
        preview.click()
        drawer = page.locator('#artifactsDrawer')
        expect(drawer.frame_locator('iframe').locator('h1')).to_have_text('Project outline')
        assert not writes
        save = drawer.get_by_role('button', name='Save and edit')
        save.evaluate('el => { el.click(); el.click(); }')
        expect(drawer).to_be_hidden(timeout=10000)
        expect(page.locator('#ceContent:visible')).to_have_value(source)
        assert len(writes) == 1 and writes[0][1] == 201
        assert writes[0][0]['type'] == 'html' and writes[0][0]['content'] == source
        page.locator('#mainTab').click()
        expect(message).to_have_value('Keep this text')
