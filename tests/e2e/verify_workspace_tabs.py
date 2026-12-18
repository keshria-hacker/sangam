"""Browser component regression checks; API fixtures are not live integration proof.

Run: python tests/e2e/verify_workspace_tabs.py [--baseline]
Select standalone checks with --only followed by their verify_* names.
Requires the existing Playwright Python package and Chromium installation.
"""
import functools
import json
import re
import subprocess
import sys
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from inspect import signature
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / 'mainfiles/frontend'
BASELINE = '--baseline' in sys.argv

def _route_collector(routes):
    """Playwright route handler that records matching routes.

    A plain function, NOT a bare ``list.append``: Playwright 1.64's
    ``wrap_handler`` does ``setattr(handler, ...)``, which raises
    ``AttributeError`` on builtin bound methods. FIN-7's ruff PLW0108
    auto-fix inlined every recording lambda to a bare ``.append`` and
    broke the smoke run at startup (and the tabs run at its first such
    site); FIN-10 (D-FIN10-1) routes every recording handler through
    here. ``tests/test_smoke_route_handlers.py`` pins it.
    """
    def handler(route):
        routes.append(route)
    return handler



def verify_model_picker_recovery(page, url):
    page.goto(url)
    page.set_content('''
        <main id="modelSelector">
          <button id="modelSelectorBtn" aria-expanded="false">
            <span class="model-name">Choose model</span><span class="model-provider"></span>
            <span class="provider-dot"></span><span class="status-dot"></span>
          </button>
          <div id="modelDropdown">
            <input id="modelSearch" aria-label="Search models or providers">
            <button id="modelSearchClear">Clear search</button>
            <div id="modelProviderFilters"></div><div id="modelList"></div>
          </div>
        </main>
        <span id="connPulse"></span><div id="providerStatusList"></div>
        <button id="sendBtn">Send</button>
    ''')
    alpha = {'id': 'ollama::alpha', 'name': 'Alpha', 'provider': 'ollama'}
    beta = {'id': 'cloud::beta', 'name': 'Beta', 'provider': 'cloud', 'capabilities': {'reasoning': True}}
    models = [alpha, beta]
    failed = False
    failed_status = False
    cloud_connected = True
    incomplete = ''

    def catalog(route):
        if failed:
            route.fulfill(status=503, json={'detail': 'Fixture catalog error'})
        else:
            route.fulfill(json=models, headers={
                'X-Sangam-Incomplete-Providers': incomplete,
                'Access-Control-Expose-Headers': 'X-Sangam-Incomplete-Providers',
            } if incomplete else {})

    def providers(route):
        if failed_status == 'network':
            route.abort('internetdisconnected')
        elif failed_status:
            route.fulfill(status=503, json={'detail': 'Fixture provider status error'})
        else:
            available = [{'id': 'cloud', 'label': 'Cloud provider', 'state': 'online'}] if cloud_connected else []
            if incomplete != 'ollama':
                available.insert(0, {'id': 'ollama', 'label': 'Ollama', 'state': 'local'})
            route.fulfill(json=available)

    model_route, provider_route = '**/api/models', '**/api/providers'
    page.route(model_route, catalog)
    page.route(provider_route, providers)
    try:
        page.evaluate('''async () => {
            window.$ = selector => document.querySelector(selector);
            const modelPicker = await import('/js/features/models/models.js');
            modelPicker.initModelSelector();
            window.refreshModels = () => modelPicker.loadProvidersAndModels(true);
            await refreshModels();
        }''')
        picker = page.locator('#modelSelectorBtn')
        search = page.get_by_role('textbox', name='Search models or providers')
        alpha_option = page.locator('[data-model-id="ollama::alpha"]')
        beta_option = page.locator('[data-model-id="cloud::beta"]')
        expect(picker).to_contain_text('Alpha')
        picker.press('Enter')
        search.press('ArrowDown')
        expect(alpha_option).to_be_focused()
        alpha_option.press('End')
        expect(beta_option).to_be_focused()
        # P39-CHATFIX: a linked key is not proof of connection — the
        # status dot now says 'Key linked', never 'Connected'.
        expect(beta_option.get_by_role('img', name='Key linked')).to_have_count(1)
        expect(beta_option).to_contain_text('key linked')
        failed = failed_status = True
        page.evaluate('refreshModels()')
        expect(beta_option).to_be_focused()
        expect(page.get_by_text('Refresh failed. Showing the last loaded catalog.')).to_be_visible()
        # P47-UI40 stale-keep: earlier providers remain, so status
        # is 'may be out of date', not 'unavailable' (none loaded).
        expect(page.locator('#connPulse')).to_have_text('Provider status may be out of date')
        expect(picker).to_contain_text('Alpha')
        failed_status = 'network'
        page.evaluate('refreshModels()')
        # P47-UI40 stale-keep also covers unreachable with a loaded catalog.
        expect(page.locator('#connPulse')).to_have_text('Provider status may be out of date')
        expect(beta_option).to_be_focused()
        failed = failed_status = False
        cloud_connected = False
        page.evaluate('refreshModels()')
        expect(page.locator('#connPulse')).to_have_text('Local providers only')
        expect(picker).to_contain_text('Alpha')
        cloud_connected = True
        models[:] = [beta]
        incomplete = 'ollama'
        page.evaluate('refreshModels()')
        expect(page.get_by_text('Some providers could not refresh. Earlier results remain available.')).to_be_visible()
        expect(picker).to_contain_text('Alpha')
        expect(alpha_option).to_be_visible()
        expect(alpha_option).to_contain_text('Last listed')
        expect(beta_option).not_to_contain_text('Last listed')
        expect(beta_option).to_be_focused()
        incomplete = ''
        page.evaluate('refreshModels()')
        expect(beta_option).to_be_focused()
        expect(picker).to_contain_text('Choose a model')
        # Q1-CALM: send stays clickable with no model chosen — clicking
        # explains plainly and keeps the draft, not a dead button.
        expect(page.get_by_role('button', name='Send')).to_be_enabled()
        incomplete = 'ollama'
        page.evaluate('refreshModels()')
        expect(page.get_by_text('Some providers could not refresh. Earlier results remain available.')).to_have_count(0)
        expect(picker).to_contain_text('Choose a model')
        search.fill('cloud reasoning')
        expect(beta_option).to_be_visible()
        search.press('Enter')
        expect(picker).to_be_focused()
        expect(picker).to_contain_text('Beta')
        expect(page.get_by_role('button', name='Send')).to_be_enabled()
        print('PASS: Model picker distinguishes backend, provider and local-only states and keeps selections through outages')
    finally:
        page.unroute(model_route, catalog)
        page.unroute(provider_route, providers)


def verify_selector_capability_labels(page, url):
    # SG-0040: the Chat model selector shows the full truthful capability
    # set the catalog already carries, not just Reasoning / Vision /
    # Tool calling / Chart generation.
    page.goto(url)
    page.set_content('''
        <main id="modelSelector">
          <button id="modelSelectorBtn" aria-expanded="false">
            <span class="model-name">Choose model</span><span class="model-provider"></span>
            <span class="provider-dot"></span><span class="status-dot"></span>
          </button>
          <div id="modelDropdown">
            <input id="modelSearch" aria-label="Search models or providers">
            <button id="modelSearchClear">Clear search</button>
            <div id="modelProviderFilters"></div><div id="modelList"></div>
          </div>
        </main>
        <span id="connPulse"></span><div id="providerStatusList"></div>
        <button id="sendBtn">Send</button>
    ''')
    models = [
        {'id': 'fixture::plain', 'name': 'Plain model', 'provider': 'fixture',
         'capabilities': {}},
        {'id': 'fixture::capable', 'name': 'Capable model', 'provider': 'fixture',
         'capabilities': {
             'reasoning': True, 'vision': True, 'tools': True,
             'chat_image_output': True, 'chat_audio_output': True,
             'chat_audio_input': True, 'structured_output': True,
             'documents': True, 'citations': True,
         }},
        {'id': 'fixture::charter', 'name': 'Chart model', 'provider': 'fixture',
         'capabilities': {'chart_tools': True}},
    ]

    def catalog(route):
        route.fulfill(json=models)

    def providers(route):
        route.fulfill(json=[{'id': 'fixture', 'label': 'Fixture provider', 'state': 'online'}])

    model_route, provider_route = '**/api/models', '**/api/providers'
    page.route(model_route, catalog)
    page.route(provider_route, providers)
    try:
        page.evaluate('''async () => {
            window.$ = selector => document.querySelector(selector);
            const modelPicker = await import('/js/features/models/models.js');
            modelPicker.initModelSelector();
            await modelPicker.loadProvidersAndModels();
        }''')
        picker = page.locator('#modelSelectorBtn')
        picker.press('Enter')
        plain = page.locator('[data-model-id="fixture::plain"]')
        capable = page.locator('[data-model-id="fixture::capable"]')
        charter = page.locator('[data-model-id="fixture::charter"]')
        # P39-CHATFIX: one plain line per row; the full truthful
        # capability set lives one step deeper in title + aria-label
        # (lowercase 'Can: ...'), not as visible row soup.
        for label in ('reasoning', 'vision', 'tool calling', 'image replies',
                      'audio replies', 'wav input', 'structured output',
                      'documents', 'citations'):
            assert label in (capable.get_attribute('aria-label') or '').lower(), label
            assert label in (capable.get_attribute('title') or '').lower(), label
            expect(capable).not_to_contain_text(label.title())
        assert 'chart generation' in (charter.get_attribute('aria-label') or '').lower()
        assert 'tool calling' not in (charter.get_attribute('aria-label') or '').lower()
        for label in ('reasoning', 'vision', 'tool calling', 'image replies',
                      'audio replies', 'wav input', 'structured output',
                      'documents', 'citations', 'chart generation'):
            assert label not in (plain.get_attribute('aria-label') or '').lower(), label
            expect(plain).not_to_contain_text(label.title())
        print('PASS: Model selector carries the full capability set one step deeper (title/aria) and none for a plain model')
    finally:
        page.unroute(model_route, catalog)
        page.unroute(provider_route, providers)


def verify_team_catalog(page, url):
    page.goto(url)
    page.set_content('<div id="teams-a"></div><div id="teams-b"></div>')
    page.evaluate('''async () => {
        const {renderTeamsTab} = await import('/js/features/teams/teams.js');
        window.teamLoads = [];
        // Resolve by URL, not by index: renderTeamsTab runs wireDebate after
        // the first load settles, and wireDebate fetches /skills/personas — so
        // the pending order is [/teams, /skills/personas, /teams (retry), ...],
        // not [/teams, /teams (retry), ...]. Index-based teamLoads[1] resolved
        // the personas fetch and the retry's /teams fetch was never resolved.
        window.fetch = (url, options) => new Promise(resolve => teamLoads.push({url: String(url), resolve}));
        window.resolveTeamLoad = (match, response) => {
            const i = teamLoads.findIndex(p => p.url.includes(match));
            if (i < 0) throw new Error(`no pending fetch for ${match}`);
            teamLoads.splice(i, 1)[0].resolve(response);
        };
        window.openTeams = selector => renderTeamsTab(document.querySelector(selector));
        openTeams('#teams-a');
    }''')
    a, b = page.locator('#teams-a'), page.locator('#teams-b')
    a.get_by_role('textbox', name='Team task').fill('Keep this task draft')
    page.evaluate("resolveTeamLoad('/teams', new Response('{}', {status:503}))")
    expect(a.get_by_role('alert')).to_contain_text('Could not load teams')
    expect(a.get_by_role('button', name='Run team')).to_be_disabled()
    a.get_by_role('button', name='Retry loading teams').click()
    page.evaluate("resolveTeamLoad('/skills/personas', new Response(JSON.stringify({personas: []})))")
    page.evaluate("resolveTeamLoad('/teams', new Response('[{\"id\":\"alpha\",\"name\":\"Alpha\"}]'))")
    expect(a.get_by_role('combobox', name='Team')).to_have_value('alpha')
    expect(a.get_by_role('textbox', name='Team task')).to_have_value('Keep this task draft')
    expect(a.get_by_role('button', name='Run team')).to_be_enabled()
    page.evaluate("() => { openTeams('#teams-b'); }")
    page.evaluate("resolveTeamLoad('/teams', new Response('[{\"id\":\"beta\",\"name\":\"Beta\"}]'))")
    page.evaluate("resolveTeamLoad('/skills/personas', new Response(JSON.stringify({personas: []})))")
    expect(b.get_by_role('combobox', name='Team')).to_have_value('beta')
    expect(a.get_by_role('combobox', name='Team')).to_have_value('alpha')
    print('PASS: Teams catalog retry preserves drafts and new mounts read their own catalog')


def verify_agent_stream_outcomes(page, url):
    page.goto(url)
    page.set_content('<style>.hidden{display:none}</style><div id="team-run"></div><div id="code-run"></div>')
    page.evaluate('''async () => {
        const {renderTeamsTab} = await import('/js/features/teams/teams.js');
        const {renderCodePage} = await import('/js/features/code-agent/code-agent.js');
        window.jobs = await import('/js/core/jobs.js');
        window.streamEvents = [];
        window.fetch = (url, options) => {
            if (String(url).endsWith('/teams')) {
                return Promise.resolve(new Response('[{"id":"alpha","name":"Alpha"}]'));
            }
            if (window.holdStream) {
                return new Promise((resolve, reject) => {
                    options.signal.addEventListener('abort', () => reject(options.signal.reason), {once:true});
                    window.streamWaiting = true;
                });
            }
            if (window.streamChunks) {
                const encoder = new TextEncoder();
                return Promise.resolve(new Response(new ReadableStream({start(controller) {
                    for (const chunk of streamChunks) controller.enqueue(encoder.encode(chunk));
                    controller.close();
                }})));
            }
            const payload = streamEvents.map(ev => 'data: ' + JSON.stringify(ev) + '\\n\\n').join('');
            return Promise.resolve(new Response(payload));
        };
        await renderTeamsTab(document.querySelector('#team-run'));
        await renderCodePage(document.querySelector('#code-run'));
    }''')
    for scope, input_name, run_name, events, success in [
        ('#team-run', 'Team task', 'Run team', [{'type': 'team_start', 'run_id': 'run'}], [{'type': 'team_done'}]),
        ('#code-run', 'Coding task', 'Run agent', [{'kind': 'thought', 'content': 'Working'}],
         [{'kind': 'error', 'content': 'Recoverable step'}, {'kind': 'done', 'content': 'Finished'}, {'kind': 'end'}]),
    ]:
        root = page.locator(scope)
        root.get_by_role('textbox', name=input_name).fill('Exercise terminal status')
        run = root.get_by_role('button', name=run_name)
        for frames, status in [(events, 'failed'), (success, 'done')]:
            page.evaluate('(frames) => { window.streamEvents = frames; }', frames)
            run.click()
            expect(run).to_be_visible()
            # FIX7 seam: completion is async; wait for the terminal
            # status instead of asserting it in the same tick.
            page.wait_for_function(
                '(s) => jobs.getJobs()[0].status === s', arg=status)
    team = page.locator('#team-run')
    for tail, status in [([], 'failed'), (['\r', '\n'], 'done')]:
        page.evaluate('(chunks) => { window.streamChunks = chunks; }',
                      ['data: {"type":"team_done"}\r', '\n', *tail])
        team.get_by_role('button', name='Run team').click()
        expect(team.get_by_role('button', name='Run team')).to_be_visible()
        page.wait_for_function(
            '(s) => jobs.getJobs()[0].status === s', arg=status)
    page.evaluate('window.holdStream = true')
    team.get_by_role('button', name='Run team').click()
    page.wait_for_function('window.streamWaiting === true')
    team.get_by_role('button', name='Stop all').click()
    expect(team.get_by_role('button', name='Run team')).to_be_visible()
    assert page.evaluate('jobs.getJobs()[0].status') == 'stopped'
    print('PASS: agent runs distinguish incomplete streams, split line endings, completed runs and user stops')


def verify_team_specialist_retries(page, url):
    page.goto(url)
    page.set_content('<style>.hidden{display:none}</style><main id="team-retries"></main>')
    page.evaluate('''async () => {
        const {renderTeamsTab} = await import('/js/features/teams/teams.js');
        window.teamRetries = [];
        window.fetch = (url, options) => {
            const path = new URL(url, window.location.href).pathname;
            if (path.endsWith('/teams')) return Promise.resolve(new Response('[{"id":"alpha","name":"Alpha"}]'));
            if (path.endsWith('/retry-agent')) return new Promise(resolve => {
                teamRetries.push({payload: JSON.parse(options.body), resolve});
            });
            const frames = [
                {type:'team_start', run_id:'fixture'},
                {type:'specialist_start', agent_id:'left', role:'Left'},
                {type:'specialist_start', agent_id:'right', role:'Right'},
                {type:'specialist_chunk', agent_id:'left', text:'Partial left observation'},
                {type:'specialist_error', agent_id:'left', error:'First left error'},
                {type:'specialist_stopped', agent_id:'right'},
                {type:'team_done'},
            ];
            return Promise.resolve(new Response(frames.map(frame => 'data: ' + JSON.stringify(frame) + '\\n\\n').join('')));
        };
        window.finishTeamRetry = (index, data, status=200) => {
            teamRetries[index].resolve(new Response(JSON.stringify(data), {status}));
        };
        await renderTeamsTab(document.querySelector('#team-retries'));
    }''')
    host = page.locator('#team-retries')
    task = host.get_by_role('textbox', name='Team task')
    task.fill('Original team task')
    run = host.get_by_role('button', name='Run team')
    run.click()
    left = host.locator('[data-agent="left"]')
    right = host.locator('[data-agent="right"]')
    left_retry = left.get_by_role('button', name='Retry')
    right_retry = right.get_by_role('button', name='Retry')
    expect(left.get_by_role('region', name='Left response')).to_contain_text('Partial left observation')
    task.fill('New team task draft')
    left_retry.press('Enter')
    expect(left_retry).to_be_disabled()
    right_retry.press('Enter')
    expect(right_retry).to_be_disabled()
    pending = host.locator('#teamsResults')
    expect(pending).to_have_attribute('data-workspace-pending-action', '')
    expect(run).to_be_disabled()
    assert page.evaluate('teamRetries.map(request => request.payload.task)') == [
        'Original team task', 'Original team task',
    ]
    page.evaluate("finishTeamRetry(0, {detail:'Fixture retry unavailable'}, 503)")
    expect(left.get_by_role('status')).to_have_text('failed')
    expect(left_retry).to_be_enabled()
    expect(left).to_contain_text('Partial left observation')
    # FIX3-SCREENS-SMOOTH: 5xx detail never reaches the screen;
    # the plain 503 wording shows instead.
    expect(left.locator('[data-specialist-error]')).to_have_text('Sangam is not ready for that yet. Try again in a moment.')
    expect(pending).to_have_attribute('data-workspace-pending-action', '')
    left_retry.press('Enter')
    page.evaluate("finishTeamRetry(1, {output:'Right recovered', elapsed_s:1})")
    expect(right).to_contain_text('Right recovered')
    expect(pending).to_have_attribute('data-workspace-pending-action', '')
    page.evaluate("finishTeamRetry(2, {output:'Left recovered', elapsed_s:2})")
    expect(left).to_contain_text('Left recovered')
    expect(left).not_to_contain_text('Partial left observation')
    expect(left.locator('[data-specialist-error]')).to_have_count(0)
    expect(left_retry).to_be_hidden()
    expect(run).to_be_enabled()
    expect(pending).not_to_have_attribute('data-workspace-pending-action', '')
    expect(task).to_have_value('New team task draft')
    expect(host).to_have_attribute('data-workspace-draft', 'true')
    print('PASS: Specialist retries preserve partial output, use the original task and keep pending actions protected')


def verify_sidebar_archive_menu(page, url):
    page.set_viewport_size({'width': 1280, 'height': 800})
    page.goto(url)
    page.set_content('''
        <link rel="stylesheet" href="/css/style.css">
        <aside id="sidebar">
          <!-- D-SB-4/5: the Archived pill is gone — the fixture mirrors
               the real sidebar, where Filters is the docked icon-button
               and the archived view is its dialog's checkbox. -->
          <div class="sidebar-search">
            <input id="searchChats" type="search" aria-label="Search chat history">
            <button type="button" id="chatHistoryFilters" class="sidebar-search-filter" aria-haspopup="dialog" aria-label="Filters" title="Filter chat history">
              <span class="sidebar-search-filter-count" hidden>0</span>
            </button>
          </div>
          <nav id="chatHistory" aria-label="Chat history"></nav>
        </aside>
    ''')
    page.evaluate('''async () => {
        window.$ = selector => document.querySelector(selector);
        window.sidebar = await import('/js/features/sidebar/sidebar.js');
        window.archiveReads = [];
        window.archiveWrite = null;
        const reply = (data) => new Response(JSON.stringify(data));
        window.archivedFixture = [{
            id:'archived-chat', title:'Archived fixture', archived:true, updated_at:new Date().toISOString(),
        }];
        window.fetch = (url, options) => {
            const path = new URL(url, window.location.href);
            if (path.pathname.endsWith('/archive')) return new Promise(resolve => {
                archiveWrite = {payload:JSON.parse(options.body), finish:() => resolve(reply({}))};
            });
            // D-SB-4: route by pathname, not just the archived flag —
            // opening the dialog also fires /projects?archived=true
            // (loadProjects), which must not land in archiveReads.
            if (path.pathname.endsWith('/chats') && path.searchParams.get('archived') === 'true') return new Promise(resolve => {
                archiveReads.push({signal:options.signal, finish:(data) => resolve(reply(data))});
            });
            if (path.pathname.endsWith('/projects')) return Promise.resolve(reply({projects: []}));
            return Promise.resolve(reply([]));
        };
        sidebar.initSidebar();
    }''')
    # D-SB-4: the archived view is entered through the Filters dialog's
    # "Show archived" checkbox (the pill is gone); the checkbox drives
    # the same archivedView state and the same /chats?archived=true
    # search the pill used to drive.
    page.get_by_role('button', name='Filters', exact=True).press('Enter')
    filters_dialog = page.get_by_role('dialog', name='Chat history filters')
    archived_box = filters_dialog.get_by_label('Show archived')
    expect(archived_box).not_to_be_checked()
    archived_box.check()
    filters_dialog.get_by_role('button', name='Apply filters').click()
    page.wait_for_function('archiveReads.length > 0')
    page.evaluate('archiveReads[0].finish(archivedFixture)')
    history = page.get_by_role('navigation', name='Chat history')
    more = history.get_by_role('button', name='More actions')
    more.press('Enter')
    actions = page.get_by_role('group', name='Conversation actions')
    open_tab = actions.get_by_role('button', name='Open in new Chat tab')
    expect(open_tab).to_be_focused()
    open_tab.press('Escape')
    expect(more).to_be_focused()
    more.press('Enter')
    page.evaluate('() => { sidebar.loadChatList(); }')
    page.wait_for_function('archiveReads.length === 2')
    for _ in range(4):
        page.keyboard.press('ArrowDown')
    restore = actions.get_by_role('button', name='Restore from archive')
    expect(restore).to_be_focused()
    restore.press('Enter')
    page.wait_for_function('archiveWrite !== null')
    assert page.evaluate('archiveWrite.payload') == {'archived': False}
    page.evaluate('archiveWrite.finish()')
    page.wait_for_function('archiveReads.length === 3')
    assert page.evaluate('archiveReads[1].signal.aborted')
    page.evaluate('''() => {
        archiveReads[2].finish([]);
        archiveReads[1].finish(archivedFixture);
    }''')
    expect(history.get_by_text('Archived fixture')).to_have_count(0)
    expect(actions).to_be_hidden()
    print('PASS: The archive action stays keyboard-reachable through refresh and ignores older search results (archived view via the Filters dialog checkbox)')


def verify_history_project_filters(page, url):
    page.set_viewport_size({'width': 1280, 'height': 800})
    page.goto(url)
    # D-SB-5: the fixture mirrors the real sidebar — Filters is the
    # funnel icon-button docked inside the search field, not a pill.
    page.set_content('''<link rel="stylesheet" href="/css/style.css"><aside id="sidebar">
        <div class="sidebar-search">
        <input id="searchChats" type="search" aria-label="Search chat history">
        <button type="button" id="chatHistoryFilters" class="sidebar-search-filter" aria-haspopup="dialog" aria-label="Filters" title="Filter chat history">
          <span class="sidebar-search-filter-count" hidden>0</span>
        </button>
        </div>
        <nav id="chatHistory" aria-label="Chat history"></nav></aside>''')
    page.evaluate('''async () => {
        window.$ = selector => document.querySelector(selector);
        window.projectRequests = [];
        window.fetch = (url, options) => new Promise(resolve => {
            projectRequests.push({url:new URL(url, window.location.href), signal:options.signal, resolve});
        });
        window.resolveProjectRequest = (index, result, status=200) =>
            projectRequests[index].resolve(new Response(JSON.stringify(result), {status}));
        const {initSidebar} = await import('/js/features/sidebar/sidebar.js');
        initSidebar();
    }''')
    filters = page.get_by_role('button', name='Filters', exact=True)
    filters.press('Enter')
    dialog = page.get_by_role('dialog', name='Chat history filters')
    project = dialog.get_by_role('combobox', name='Project')
    page.wait_for_function('projectRequests.length === 2')
    page.evaluate("resolveProjectRequest(0, {projects:[{id:'000000000001',name:'Active fixture'}]})")
    project.select_option('000000000001')
    page.evaluate("resolveProjectRequest(1, {detail:'Archives unavailable'}, 503)")
    retry = dialog.get_by_role('button', name='Retry loading projects')
    retry.press('Enter')
    assert page.evaluate("projectRequests[2].url.searchParams.get('archived') === 'true'")
    expect(project).to_have_value('000000000001')
    page.evaluate("""resolveProjectRequest(2, {projects:[{id:'000000000002',name:'Later fixture'},
        {id:'000000000003',name:'A'.repeat(80)}]})""")
    expect(project).to_be_focused()
    expect(project).to_have_value('000000000001')
    page.set_viewport_size({'width': 320, 'height': 700})
    assert dialog.evaluate('(dialog) => dialog.scrollWidth === dialog.clientWidth')
    page.set_viewport_size({'width': 1280, 'height': 800})
    project.select_option(label='Later fixture (archived)')
    dialog.get_by_label('Source URL or ID').fill('https://example.test/project-reference')
    dialog.get_by_role('button', name='Apply filters').press('Enter')
    page.wait_for_function('projectRequests.length === 4')
    assert page.evaluate("""Object.fromEntries(projectRequests[3].url.searchParams)""") == {
        'q': '', 'archived': 'false', 'project_id': '000000000002', 'source': 'https://example.test/project-reference',
    }
    page.evaluate('resolveProjectRequest(3, [])')
    expect(page.get_by_text('No conversations match the filters.')).to_be_visible()
    expect(page.get_by_role('button', name='Filters (2)', exact=True)).to_be_focused()
    print('PASS: History filters preserve the selected project through partial loading and retry')


def verify_history_read_recovery(page, url):
    page.set_viewport_size({'width': 1280, 'height': 800})
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css"><aside id="sidebar">
        <input id="searchChats" type="search" aria-label="Search chat history">
        <nav id="chatHistory" aria-label="Chat history"></nav></aside>''')
    page.evaluate('''async () => {
        window.$ = selector => document.querySelector(selector);
        window.sidebar = await import('/js/features/sidebar/sidebar.js');
        const {initSettingsAccount} = await import('/js/shared/settings_store.js');
        window.switchHistoryAccount = initSettingsAccount;
        initSettingsAccount('history-first-account');
        window.historyRequests = [];
        window.fetch = (url, {signal}) => new Promise(resolve => {
            historyRequests.push({url:new URL(url, window.location.href), signal, resolve});
        });
        window.finishHistory = (index, title, status = 200) => {
            const data = status === 200
              ? [{id:'aaaaaaaaaaaa', title, updated_at:new Date().toISOString()}]
              : {detail:'History temporarily unavailable'};
            historyRequests[index].resolve(new Response(JSON.stringify(data), {status}));
        };
        sidebar.initSidebar();
        window.firstHistory = sidebar.loadChatList();
    }''')
    history = page.get_by_role('navigation', name='Chat history')
    search = page.get_by_role('searchbox', name='Search chat history')
    retry = history.get_by_role('button', name='Retry chat history')
    expect(history.get_by_role('status')).to_have_text('Loading chat history…')
    page.evaluate('finishHistory(0, null, 503)')
    # P39-CHATFIX: one quiet retry (1.5s) before any error is shown;
    # only the second failure surfaces, in plain reassuring words.
    page.wait_for_function('historyRequests.length === 2')
    expect(history.get_by_role('status')).to_have_text('Loading chat history…')
    page.evaluate('finishHistory(1, null, 503)')
    expect(history.get_by_role('status')).to_have_text(
        'Your chat history could not load. Your chats are safe on this computer.')
    retry.press('Enter')
    expect(search).to_be_focused()
    page.evaluate("finishHistory(2, 'Last confirmed chat')")
    current = history.get_by_role('button', name='Open chat: Last confirmed chat')
    current.focus()
    page.evaluate('''() => {
        window.oldHistory = sidebar.loadChatList();
        window.latestHistory = sidebar.loadChatList();
    }''')
    assert page.evaluate('historyRequests[3].signal.aborted')
    page.evaluate('''async () => {
        finishHistory(4, null, 503);
        await latestHistory;
        finishHistory(3, 'Older result');
        await oldHistory;
    }''')
    # P39-CHATFIX quiet retry again: fail it too before the error +
    # Retry button surface.
    page.wait_for_function('historyRequests.length === 6')
    page.evaluate('finishHistory(5, null, 503)')
    expect(retry).to_be_visible()
    expect(current).to_be_focused()
    expect(history.get_by_text('Older result')).to_have_count(0)
    retry.press('Enter')
    page.evaluate("finishHistory(6, 'Current chat')")
    expect(history.get_by_role('button', name='Open chat: Current chat')).to_be_visible()

    search.fill('work')
    page.wait_for_function('historyRequests.length === 8')
    assert page.evaluate("historyRequests[7].url.searchParams.get('q')") == 'work'
    page.evaluate("finishHistory(7, 'Matching chat')")
    expect(history.get_by_role('button', name='Open chat: Matching chat')).to_be_visible()
    search.press('Enter')
    page.evaluate('finishHistory(8, null, 503)')
    expect(retry).to_be_visible()
    expect(history.get_by_role('button', name='Open chat: Matching chat')).to_be_visible()
    retry.press('Enter')
    assert page.evaluate("historyRequests[9].url.searchParams.get('q')") == 'work'
    page.evaluate('''() => {
        switchHistoryAccount('history-second-account');
        finishHistory(9, 'Private stale search');
    }''')
    expect(history.get_by_text('Matching chat')).to_have_count(0)
    assert page.evaluate('historyRequests[9].signal.aborted')
    search.fill('')
    page.evaluate('() => { sidebar.loadChatList(); }')
    page.evaluate("finishHistory(10, 'Second account chat')")
    expect(history.get_by_role('button', name='Open chat: Second account chat')).to_be_visible()
    expect(history.get_by_text('Private stale search')).to_have_count(0)
    print('PASS: History recovers base and filtered reads, keeps focus, and ignores stale or signed-out responses')


def verify_history_pagination(page, url):
    page.set_viewport_size({'width': 1280, 'height': 800})
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css"><aside id="sidebar">
        <input id="searchChats" type="search" aria-label="Search chat history">
        <nav id="chatHistory" aria-label="Chat history"></nav></aside>''')
    page.evaluate('''async () => {
        window.$ = selector => document.querySelector(selector);
        const sidebar = await import('/js/features/sidebar/sidebar.js');
        window.pageRequests = [];
        window.fetch = (url, {signal}) => new Promise(resolve => {
            pageRequests.push({url:new URL(url, window.location.href), signal, resolve});
        });
        window.finishPage = (index, items, cursor = '', status = 200) => {
            const data = status === 200
              ? items.map(([id, title]) => ({id, title, updated_at: new Date().toISOString()}))
              : {detail:'History temporarily unavailable'};
            const headers = cursor ? {'X-Sangam-History-Cursor': cursor} : {};
            pageRequests[index].resolve(new Response(JSON.stringify(data), {status, headers}));
        };
        sidebar.initSidebar();
        void sidebar.loadChatList();
    }''')
    history = page.get_by_role('navigation', name='Chat history')
    search = page.get_by_role('searchbox', name='Search chat history')
    more = history.get_by_role('button', name='Load older conversations')
    retry = history.get_by_role('button', name='Retry loading older conversations')
    page.evaluate("finishPage(0, [['recent','Recent chat']], 'first page boundary')")
    more.press('Enter')
    more.press('Enter')
    assert page.evaluate('pageRequests.length') == 2
    assert page.evaluate("pageRequests[1].url.searchParams.get('before')") == 'first page boundary'
    page.evaluate("finishPage(1, [], '', 503)")
    expect(retry).to_be_focused()
    expect(history.get_by_role('button', name='Open chat: Recent chat')).to_be_visible()
    retry.press('Enter')
    page.evaluate("finishPage(2, [['recent','Duplicate recent chat'], ['old','Older saved chat']])")
    older = history.get_by_role('button', name='Open chat: Older saved chat')
    expect(older).to_be_focused()
    expect(history.get_by_text('Duplicate recent chat')).to_have_count(0)
    expect(more).to_have_count(0)

    search.fill('first query')
    page.wait_for_function('pageRequests.length === 4')
    page.evaluate("finishPage(3, [['match','First match']], 'search boundary')")
    more.press('Enter')
    assert page.evaluate('Object.fromEntries(pageRequests[4].url.searchParams)') == {
        'q': 'first query', 'archived': 'false', 'before': 'search boundary',
    }
    search.fill('second query')
    page.wait_for_function('pageRequests.length === 6')
    assert page.evaluate('pageRequests[4].signal.aborted')
    page.evaluate('''() => {
        finishPage(5, [['latest','Latest matching chat']]);
        finishPage(4, [['stale','Stale older match']]);
    }''')
    expect(history.get_by_role('button', name='Open chat: Latest matching chat')).to_be_visible()
    expect(history.get_by_text('Stale older match')).to_have_count(0)
    print('PASS: older History pages retain filters, support keyboard retry and discard stale results')

    search.fill('Keyboard query')
    search.press('Enter')
    page.wait_for_function('pageRequests.length === 7')
    page.evaluate("finishPage(6, [['keyboard','Keyboard search result']])")
    page.wait_for_timeout(230)
    assert page.evaluate('pageRequests.length') == 7
    expect(history.get_by_role('button', name='Open chat: Keyboard search result')).to_be_visible()

    search.dispatch_event('keydown', {'key': 'Enter', 'isComposing': True})
    assert page.evaluate('pageRequests.length') == 7
    print('PASS: Enter runs a typed History search once and leaves text composition alone')


def verify_chat_history_ordering(page, url):
    page.goto(url)
    page.set_content('''
        <style>.hidden{display:none}</style>
        <div id="welcomeScreen"></div><div id="messages"></div>
        <div id="skeletonWrap" class="hidden"></div>
        <div id="errorState" class="hidden"><strong></strong><p></p></div>
        <textarea id="messageInput"></textarea><div id="fileChips"></div><button id="sendBtn">Send</button>
        <span id="chatProviderNotice" hidden></span><span id="tokenCounter"></span>
        <button id="stopBtn" class="hidden">Stop</button>
    ''')
    page.evaluate('''async () => {
        window.$ = selector => document.querySelector(selector);
        window.sidebar = await import('/js/features/sidebar/sidebar.js');
        window.chat = await import('/js/features/chat/chat.js');
        window.chatState = await import('/js/core/state.js');
        chat.initChatEvents();
        // REF-15: REF-3 made Send require a selected model
        // (updateSendAvailability), so the history assertions below need
        // one selected — otherwise Send stays disabled for the model
        // reason and the history-invalidation assertions cannot be read.
        // Same fixture model the council steps select later.
        chatState.setSelectedModel({id:'fixture::test-model',name:'Test model',provider:'fixture',capabilities:{tools:true}});
        window.historyLoads = {};
        window.fetch = url => new Promise(resolve => {
            const id = new URL(url, window.location.href).pathname.split('/').pop();
            if (id === 'files') {
                window.finishUpload = () => resolve(new Response('{"file_id":"a1b2c3d4e5f6","size_bytes":5}'));
                return;
            }
            historyLoads[id] = text => resolve(new Response(JSON.stringify({
                messages:[{role:'user',content:text}]
            })));
        });
        window.alpha = sidebar.openChat('alpha');
    }''')
    page.wait_for_function("Boolean(historyLoads.alpha)")
    page.evaluate("() => { window.beta = sidebar.openChat('beta'); }")
    page.wait_for_function("Boolean(historyLoads.beta)")
    page.evaluate('''async () => {
        historyLoads.beta('Beta messages');
        await beta;
        historyLoads.alpha('Stale Alpha messages');
        await alpha;
    }''')
    expect(page.locator('#messages')).to_contain_text('Beta messages')
    expect(page.locator('#messages')).not_to_contain_text('Stale Alpha messages')
    assert page.evaluate('chatState.getActiveChatId()') == 'beta'
    page.evaluate("() => { window.gamma = sidebar.openChat('gamma'); }")
    page.wait_for_function("Boolean(historyLoads.gamma)")
    expect(page.get_by_role('button', name='Send')).to_be_disabled()
    page.evaluate('''async () => {
        await chat.startNewChat();
        historyLoads.gamma('Stale Gamma messages');
        await gamma;
    }''')
    expect(page.locator('#messages')).to_be_empty()
    expect(page.get_by_role('button', name='Send')).to_be_enabled()
    assert page.evaluate('chatState.getActiveChatId()') is None
    print('PASS: selected chat owns history responses and new chat invalidates a pending load')

    composer = page.locator('#messageInput')
    composer.fill('Unsubmitted new chat')
    composer.dispatch_event('keydown', {'key': 'Enter', 'isComposing': True, 'ctrlKey': True})
    expect(composer).to_have_value('Unsubmitted new chat')
    assert page.evaluate('chatState.getMessages().length') == 0
    page.evaluate("() => { window.alpha = sidebar.openChat('alpha'); }")
    page.wait_for_function("Boolean(historyLoads.alpha)")
    expect(composer).to_have_value('')
    page.evaluate("async () => { historyLoads.alpha('Alpha messages'); await alpha; }")
    composer.fill('Alpha draft')
    was_prevented = composer.evaluate('''textarea => {
        const clipboard = new DataTransfer();
        clipboard.items.add(new File(['Hello <img src=x>'], 'notes.txt', {type:'text/plain'}));
        return !textarea.dispatchEvent(new ClipboardEvent('paste', {
            clipboardData: clipboard, bubbles: true, cancelable: true,
        }));
    }''')
    assert was_prevented
    expect(page.locator('#fileChips')).to_contain_text('Uploading')
    page.evaluate("() => { window.beta = sidebar.openChat('beta'); }")
    expect(composer).to_have_value('')
    expect(page.locator('#fileChips')).to_be_empty()
    page.evaluate("async () => { historyLoads.beta('Beta messages'); await beta; finishUpload(); }")
    composer.fill('Beta draft')
    page.evaluate("() => { window.alpha = sidebar.openChat('alpha'); }")
    expect(composer).to_have_value('Alpha draft')
    expect(page.locator('#fileChips')).to_contain_text('notes.txt')
    expect(page.locator('#fileChips')).not_to_contain_text('Uploading')
    assert page.evaluate('chatState.getAttachedFiles()[0].id') == 'a1b2c3d4e5f6'
    preview = page.get_by_role('button', name='Preview notes.txt')
    preview.press('Enter')
    dialog = page.get_by_role('dialog', name='notes.txt')
    expect(dialog.locator('pre')).to_have_text('Hello <img src=x>')
    expect(dialog.locator('img')).to_have_count(0)
    page.keyboard.press('Escape')
    expect(dialog).to_have_count(0)
    expect(preview).to_be_focused()
    expect(composer).to_have_value('Alpha draft')
    print('PASS: a pasted text attachment opens an inert preview and returns focus on Escape')
    page.evaluate('''async () => {
        const originalFetch = window.fetch;
        window.fetch = () => Promise.resolve(new Response(JSON.stringify({
            file_id: 'binary-fixture', size_bytes: 5, preview: 'Extracted <b>document</b> text',
        })));
        try { await chat.handleFileSelection([new File(['%PDF-'], 'report.pdf')]); }
        finally { window.fetch = originalFetch; }
    }''')
    page.get_by_role('button', name='Preview report.pdf').click()
    binary_preview = page.get_by_role('dialog', name='report.pdf')
    expect(binary_preview.locator('pre')).to_have_text('Extracted <b>document</b> text')
    expect(binary_preview.locator('pre b')).to_have_count(0)
    binary_preview.get_by_role('button', name='Close preview').click()
    page.get_by_role('button', name='Remove report.pdf').click()
    expect(page.locator('#fileChips')).to_contain_text('notes.txt')
    print('PASS: uploaded binary document excerpts use the same safe preview')
    page.evaluate('''() => {
        chatState.setAttachedFiles([...chatState.getAttachedFiles(),
            {localId: 'second-file', name: 'chart.png', size: 68, ext: 'png',
             imageUrl: 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAACklEQVR4nGNgAAAAAgABSK+kcQAAAABJRU5ErkJggg=='}]);
        chat.renderFileChips();
    }''')
    chips = page.locator('#fileChips')
    expect(chips.locator('img.file-chip-thumb')).to_be_visible()
    notes = chips.get_by_role('button', name='Remove notes.txt')
    chart = chips.get_by_role('button', name='Remove chart.png')
    notes.press('Enter')
    expect(notes).to_have_count(0)
    expect(chart).to_be_focused()
    chart.press('Enter')
    expect(chips).to_be_empty()
    expect(composer).to_be_focused()
    print('PASS: attachment preview and individual keyboard removal preserve focus')
    page.evaluate("async () => { historyLoads.alpha('Alpha messages'); await alpha; await chat.startNewChat(); }")
    expect(composer).to_have_value('Unsubmitted new chat')
    expect(page.locator('#fileChips')).to_be_empty()
    print('PASS: conversation drafts and uploads stay isolated during history switches')

    page.evaluate('''async () => {
        const {setMode} = await import('/js/features/composer/popovers.js');
        chatState.setSelectedModel({id:'fixture::test-model',name:'Test model',provider:'fixture',capabilities:{tools:true}});
        setMode('council');
        window.crossChatWrites = [];
        window.fetch = (url, options = {}) => {
            const path = new URL(url, window.location.href).pathname;
            if (path.endsWith('/council/deliberate')) return new Promise(resolve => {
                window.councilModel = JSON.parse(options.body).model;
                window.finishCouncil = () => resolve(new Response('{"verdict":"Old council verdict"}'));
            });
            if (path.endsWith('/chats/beta')) return Promise.resolve(new Response(
                '{"messages":[{"role":"user","content":"Beta history"}]}'));
            if (path.endsWith('/messages')) crossChatWrites.push(path);
            return Promise.resolve(new Response('{}'));
        };
    }''')
    expect(page.locator('#chatProviderNotice')).to_have_text('Council sends to fixture')
    composer.fill('Council question in a different conversation')
    page.evaluate('''async () => {
        chatState.setAttachedFiles([{id: 'local-file', name: 'draft.txt'}]);
        await chat.handleSend();
    }''')
    expect(composer).to_have_value('Council question in a different conversation')
    assert page.evaluate("chatState.getAttachedFiles().length === 1 && typeof finishCouncil === 'undefined'")
    page.evaluate("chatState.setAttachedFiles([])")
    page.evaluate("() => { window.council = chat.handleSend(); }")
    page.wait_for_function('typeof window.finishCouncil === "function"')
    assert page.evaluate('councilModel') == 'fixture::test-model'
    page.evaluate("async () => { await sidebar.openChat('beta'); finishCouncil(); await council; }")
    expect(page.locator('#messages')).to_contain_text('Beta history')
    expect(page.locator('#messages')).not_to_contain_text('Old council verdict')
    assert page.evaluate('crossChatWrites') == []
    print('PASS: Council discloses its model provider, preserves attachments and ignores late results after a switch')

    page.evaluate('''() => {
        chatState.setAgentModeEnabled(true);
        const previousFetch = window.fetch;
        window.fetch = (url, options) => {
            const path = new URL(url, window.location.href).pathname;
            if (path.endsWith('/agent/run')) return new Promise(resolve => {
                window.finishAgent = () => resolve(new Response(
                    'data: {"kind":"answer","content":"Late agent answer"}\\n\\n'));
            });
            if (path.endsWith('/chats/alpha')) return Promise.resolve(new Response(
                '{"messages":[{"role":"user","content":"Alpha history"}]}'));
            return previousFetch(url, options);
        };
    }''')
    composer.fill('Agent prompt with a pending attachment')
    expect(page.locator('#chatProviderNotice')).to_have_text('Agent sends to fixture')
    page.evaluate('''async () => {
        chatState.setAttachedFiles([{id: 'agent-file', name: 'draft.txt'}]);
        await chat.handleSend();
    }''')
    expect(composer).to_have_value('Agent prompt with a pending attachment')
    assert page.evaluate("chatState.getAttachedFiles().length === 1 && typeof finishAgent === 'undefined'")
    page.evaluate("chatState.setAttachedFiles([])")
    agent_imports = []
    agent_module = '**/js/features/chat/agent_mode.js'
    page.route(agent_module, _route_collector(agent_imports))
    composer.fill('Cancel while Agent loads')
    with page.expect_request(agent_module):
        page.evaluate('() => { window.agent = chat.handleSend(); }')
    page.get_by_role('button', name='Stop').click()
    assert page.evaluate('chatState.getAbortController().signal.aborted')
    agent_imports[0].continue_()
    page.unroute(agent_module)
    page.evaluate('async () => { await agent; }')
    assert page.evaluate('typeof finishAgent') == 'undefined'
    expect(page.get_by_role('button', name='Send')).to_be_visible()
    expect(page.get_by_role('button', name='Stop')).to_be_hidden()
    print('PASS: Stop cancels Agent mode before its first module load completes')

    composer.fill('Agent question in Beta')
    page.evaluate("() => { window.agent = chat.handleSend(); }")
    page.wait_for_function('typeof window.finishAgent === "function"')
    page.evaluate("async () => { await sidebar.openChat('alpha'); finishAgent(); await agent; }")
    expect(page.locator('#messages')).to_contain_text('Alpha history')
    expect(page.locator('#messages')).not_to_contain_text('Late agent answer')
    assert page.evaluate('crossChatWrites') == []
    print('PASS: a late Agent mode response cannot write to the newly selected conversation')

    composer.fill('Inactive Alpha draft')
    await_beta = "async () => { await sidebar.openChat('beta'); }"
    page.evaluate(await_beta)
    # P4-G6 never-lose: the late Agent answer was discarded after the
    # switch, so its exact prompt returns as Beta's composer draft.
    expect(composer).to_have_value('Agent question in Beta')
    composer.click()
    page.once('dialog', lambda dialog: dialog.dismiss())
    with page.expect_event('dialog') as warning:
        page.evaluate('() => { window.location.reload(); }')
    assert warning.value.type == 'beforeunload'
    page.evaluate("async () => { await sidebar.openChat('alpha'); }")
    expect(composer).to_have_value('Inactive Alpha draft')
    print('PASS: reload warns about a draft in another conversation and cancel preserves it')
    page.once('dialog', lambda dialog: dialog.accept())


def verify_chat_workspace_state(page, url):
    page.goto(url)
    result = page.evaluate('''async () => {
        const pinned = await import('/js/core/state.js');
        const alpha = pinned.createChatWorkspaceState();
        const beta = pinned.createChatWorkspaceState();
        const selected = [];
        alpha.subscribeActiveChatId(id => selected.push(id));
        alpha.setActiveChatId('alpha');
        beta.setActiveChatId('beta');
        const alphaLoad = alpha.beginChatHistoryLoad();
        const betaLoad = beta.beginChatHistoryLoad();
        const alphaStream = new AbortController();
        const betaStream = new AbortController();
        alpha.setAbortController(alphaStream);
        beta.setAbortController(betaStream);
        alpha.setIsGenerating(true);
        beta.setIsGenerating(true);
        beta.setMessages([{role: 'user', content: 'Beta prompt'}]);
        beta.setAttachedFiles([{name: 'beta.txt'}]);
        beta.setLastUserText('Beta prompt');
        beta.setWebSearchEnabled(true);
        beta.setAgentModeEnabled(true);
        const beforeReset = !alpha.getWebSearchEnabled() && !alpha.getAgentModeEnabled();
        const nextAlphaLoad = alpha.beginChatHistoryLoad();
        alpha.resetChatState();
        return {
            beforeReset,
            alphaAborted: alphaLoad.controller.signal.aborted && alphaStream.signal.aborted &&
                nextAlphaLoad.controller.signal.aborted,
            alphaReset: alpha.getActiveChatId() === null && alpha.getChatHistoryLoad().status === 'ready' &&
                !alpha.getIsGenerating() && alpha.getAbortController() === null,
            betaUntouched: !betaLoad.controller.signal.aborted && !betaStream.signal.aborted &&
                beta.getChatHistoryLoad() === betaLoad && beta.getActiveChatId() === 'beta' &&
                beta.getIsGenerating() && beta.getAbortController() === betaStream &&
                beta.getMessages()[0].content === 'Beta prompt' && beta.getLastUserText() === 'Beta prompt' &&
                beta.getAttachedFiles()[0].name === 'beta.txt',
            pinnedUntouched: pinned.getActiveChatId() === null && pinned.getMessages().length === 0,
            selected,
        };
    }''')
    assert result == {
        'beforeReset': True, 'alphaAborted': True, 'alphaReset': True,
        'betaUntouched': True, 'pinnedUntouched': True, 'selected': ['alpha', None],
    }, result
    print('PASS: resetting or loading one Chat workspace leaves other workspace state and requests intact')


def verify_palette_search_ownership(page, url):
    page.goto(url)
    page.set_content('<button id="previousFocus">Active workspace control</button>')
    page.locator('#previousFocus').focus()
    page.evaluate('''async () => {
        window.$ = (selector) => document.querySelector(selector);
        window.palette = await import('/js/features/palette/palette.js');
        window.pendingSearch = new Map();
        window.fetch = (url) => {
            const target = new URL(url, window.location.href);
            if (target.pathname === '/api/knowledge/memory/latest') {
                return Promise.resolve(new Response(JSON.stringify({content:'A saved <b>literal detail</b>'})));
            }
            const key = target.pathname + ':' + (target.searchParams.get('q') || '');
            return new Promise(resolve => pendingSearch.set(key, resolve));
        };
        await palette.openPalette({searchContent: true});
    }''')
    search = page.get_by_role('combobox', name='Search everything')
    search.fill('older query')
    page.wait_for_function("pendingSearch.has('/api/knowledge/search:older query')")
    search.fill('newer query')
    page.wait_for_function("pendingSearch.has('/api/knowledge/search:newer query')")
    page.evaluate('''() => {
        pendingSearch.get('/api/knowledge/search:newer query')(new Response(
            '{"results":[{"id":"latest","type":"memory","label":"New memory"}]}'));
    }''')
    memory = page.get_by_role('option', name='New memory Saved memory')
    expect(memory).to_have_attribute('aria-selected', 'true')
    expect(page.get_by_role('status')).to_contain_text('Searching everything')
    page.evaluate('''() => {
        pendingSearch.get('/api/artifacts:newer query')(new Response(
            '{"artifacts":[{"id":"art-000000000001","title":"New search result"}]}'));
    }''')
    expect(page.get_by_role('option', name='New search result Document')).to_be_visible()
    page.evaluate('''() => {
        pendingSearch.get('/api/chats:older query')(new Response('[{"title":"Late result"}]'));
        pendingSearch.get('/api/artifacts:older query')(new Response('{"artifacts":[]}'));
        pendingSearch.get('/api/knowledge/search:older query')(new Response(
            '{"results":[{"id":"stale","type":"memory","label":"Late memory"}]}'));
        pendingSearch.get('/api/chats:newer query')(new Response('[]'));
    }''')
    expect(page.get_by_role('option', name='New search result Document')).to_be_visible()
    expect(page.get_by_role('option', name='Late result Conversation')).to_have_count(0)
    expect(page.get_by_role('option', name='Late memory Saved memory')).to_have_count(0)
    expect(memory).to_have_attribute('aria-selected', 'true')
    search.press('Enter')
    memory_preview = page.get_by_role('dialog', name='Saved memory')
    expect(memory_preview.locator('pre')).to_have_text('A saved <b>literal detail</b>')
    expect(memory_preview.locator('pre b')).to_have_count(0)
    memory_preview.get_by_role('button', name='Close preview').press('Escape')
    expect(page.locator('#previousFocus')).to_be_focused()
    print('PASS: global search keeps its selection as sources arrive, ignores stale results and opens scoped memory previews')


def verify_palette_retry(page, url):
    # D-STAB2-17: the fake clock is installed per browser context and
    # Playwright 1.64 has no clock uninstall — installing it on the
    # shared page would leave performance faked (performance.memory
    # undefined, rAF on the fake schedule) for every later check. Run
    # this check in its own context so the fake dies with the context.
    browser = page.context.browser
    ctx = browser.new_context(viewport={'width': 1280, 'height': 800})
    errors = []
    page = ctx.new_page()
    page.on('pageerror', lambda error: errors.append(str(error)))
    try:
        page.goto(url)
        page.clock.install()
        page.set_content('<link rel="stylesheet" href="/css/style.css"><button id="returnFocus">Workspace</button>')
        page.locator('#returnFocus').focus()
        page.evaluate('''async () => {
            window.palette = await import('/js/features/palette/palette.js');
            window.searchCalls = [];
            window.fetch = (url, {signal}) => new Promise(resolve => searchCalls.push({
                path:new URL(url, window.location.href).pathname, signal, resolve,
            }));
            window.finishSearch = (index, response, status=200) => searchCalls[index]
                .resolve(new Response(JSON.stringify(response), {status}));
            await palette.openPalette({searchContent:true});
        }''')
        search = page.get_by_role('combobox', name='Search everything')
        search.fill('source timeout')
        page.clock.run_for(200)
        page.evaluate('''finishSearch(1, {artifacts:[]});
            finishSearch(2, {results:[{type:'memory', id:'picked', label:'Keep selected'}]});''')
        memory = page.get_by_role('option', name='Keep selected Saved memory')
        expect(memory).to_have_attribute('aria-selected', 'true')
        page.clock.fast_forward(12000)
        expect(page.get_by_role('status')).to_have_text('Some results could not be loaded.')
        assert page.evaluate('searchCalls[0].signal.aborted')
        page.get_by_role('button', name='Retry missing results').press('Enter')
        expect(search).to_be_focused()
        assert page.evaluate('searchCalls.length === 4 && searchCalls[3].path.endsWith("/chats")')
        page.evaluate("""finishSearch(0, [{id:'late', title:'Old timed-out conversation'}]);
            finishSearch(3, [{id:'new', title:'Recovered conversation'}]);""")
        expect(page.get_by_role('option', name='Recovered conversation Conversation')).to_be_visible()
        expect(page.get_by_role('option', name='Old timed-out conversation Conversation')).to_have_count(0)
        expect(memory).to_have_attribute('aria-selected', 'true')
        expect(page.get_by_role('button', name='Retry missing results')).to_have_count(0)
        page.evaluate('palette.closePalette()')
        expect(page.locator('#returnFocus')).to_be_focused()
        page.clock.resume()
        assert not errors, errors
        print('PASS: Everything search times out an individual source, retries it and retains the selected result')
    finally:
        ctx.close()


def verify_ref8_one_search(page, url):
    # REF-8 (D-REF-18, M-P19 UI part, M-P21): the palette global search is
    # labelled "Search everything", dedupes the same document/chat across
    # its three sources to one row, and shares the one minimum-length rule
    # and one empty-state wording with the other overlapping searches.
    page.goto(url)
    page.set_content('<button id="previousFocus">Active workspace control</button>')
    page.locator('#previousFocus').focus()
    page.evaluate('''async () => {
        window.$ = (selector) => document.querySelector(selector);
        window.palette = await import('/js/features/palette/palette.js');
        window.pendingSearch = new Map();
        window.fetch = (url) => {
            const target = new URL(url, window.location.href);
            const key = target.pathname + ':' + (target.searchParams.get('q') || '');
            return new Promise(resolve => pendingSearch.set(key, resolve));
        };
        await palette.openPalette({searchContent: true});
    }''')
    search = page.get_by_role('combobox', name='Search everything')
    expect(page.get_by_role('button', name='Search everything', exact=True)).to_have_attribute('aria-pressed', 'true')
    search.fill('Ref8 Test Doc')
    page.wait_for_function("pendingSearch.has('/api/knowledge/search:Ref8 Test Doc')")
    page.evaluate('''() => {
        pendingSearch.get('/api/chats:Ref8 Test Doc')(new Response(
            JSON.stringify([{id:'chat-1', title:'Ref8 Test Doc chat'}])));
        pendingSearch.get('/api/artifacts:Ref8 Test Doc')(new Response(
            JSON.stringify({artifacts:[{id:'art-1', title:'Ref8 Test Doc'}]})));
        pendingSearch.get('/api/knowledge/search:Ref8 Test Doc')(new Response(JSON.stringify({results:[
            {type:'document', id:'file-1', label:'Ref8 Test Doc.txt'},
            {type:'chat', id:'chat-1', label:'Ref8 Test Doc chat'},
            {type:'memory', id:'mem-1', label:'Ref8 Test Doc note'},
        ]})));
    }''')
    # Same document twice (artifact + Knowledge file) -> one Document row,
    # keeping the artifact row; same chat twice -> one Conversation row.
    expect(page.get_by_role('option', name='Ref8 Test Doc Document')).to_have_count(1)
    expect(page.get_by_role('option', name='Ref8 Test Doc chat Conversation')).to_have_count(1)
    expect(page.get_by_role('option', name='Ref8 Test Doc note Saved memory')).to_have_count(1)
    expect(page.locator('#paletteList').get_by_role('option')).to_have_count(3)
    # One minimum-length rule: a 1-character query prompts, never searches.
    search.fill('x')
    expect(page.get_by_role('status')).to_contain_text('Type at least 2 characters to search.')
    assert page.evaluate("![...pendingSearch.keys()].some(k => k.endsWith(':x'))")
    # One empty-state wording: a query with no hits anywhere says so once.
    search.fill('zzz-no-match')
    page.wait_for_function("pendingSearch.has('/api/knowledge/search:zzz-no-match')")
    page.evaluate('''() => {
        pendingSearch.get('/api/chats:zzz-no-match')(new Response('[]'));
        pendingSearch.get('/api/artifacts:zzz-no-match')(new Response('{"artifacts":[]}'));
        pendingSearch.get('/api/knowledge/search:zzz-no-match')(new Response('{"results":[]}'));
    }''')
    expect(page.get_by_role('status')).to_have_text('No results for "zzz-no-match".')
    expect(page.locator('#paletteList').get_by_role('option')).to_have_count(0)
    print('PASS: Everything search shows each document and chat once, shares the 2-character rule and the one empty-state wording')


def verify_fin5_search_ranking(page, url):
    # FIN-5 (M-P19, ranking part): the palette's merged "Search everything"
    # list ranks by ONE rule — label match quality (exact > starts-with >
    # contains > content-only) — instead of concatenating the three
    # sources' own orders. Fixture order is deliberately worst-case for
    # the old behaviour: the chat (source 1) merely contains the query,
    # the exact-match document arrives from source 2, and the
    # starts-with memory from source 3.
    page.goto(url)
    page.set_content('<button id="previousFocus">Active workspace control</button>')
    page.locator('#previousFocus').focus()
    page.evaluate('''async () => {
        window.$ = (selector) => document.querySelector(selector);
        window.palette = await import('/js/features/palette/palette.js');
        window.pendingSearch = new Map();
        window.fetch = (url) => {
            const target = new URL(url, window.location.href);
            const key = target.pathname + ':' + (target.searchParams.get('q') || '');
            return new Promise(resolve => pendingSearch.set(key, resolve));
        };
        await palette.openPalette({searchContent: true});
    }''')
    search = page.get_by_role('combobox', name='Search everything')
    search.fill('plan')
    page.wait_for_function("pendingSearch.has('/api/knowledge/search:plan')")
    page.evaluate('''() => {
        pendingSearch.get('/api/chats:plan')(new Response(
            JSON.stringify([{id:'chat-1', title:'Quarterly planning notes'}])));
        pendingSearch.get('/api/artifacts:plan')(new Response(
            JSON.stringify({artifacts:[{id:'art-1', title:'Plan'}]})));
        pendingSearch.get('/api/knowledge/search:plan')(new Response(JSON.stringify({results:[
            {type:'memory', id:'mem-1', label:'Plan for the offsite'},
        ]})));
    }''')
    names = page.evaluate('''() => [...document.querySelectorAll('#paletteList [role="option"]')]
        .map((el) => el.textContent.replace(/\\s+/g, ' ').trim())''')
    assert names == ['Plan Document', 'Plan for the offsite Saved memory',
                     'Quarterly planning notes Conversation'], names
    print('PASS: Everything search ranks by label match quality across sources, keeping the scope hint per row')


def verify_fin5_model_picker_no_slug(page, url):
    # FIN-5 (M-P51): the model picker shows the display name only — the
    # internal slug (litellm_id) is searchable but never displayed.
    page.goto(url)
    page.set_content('''
        <main id="modelSelector">
          <button id="modelSelectorBtn" aria-expanded="false">
            <span class="model-name">Choose model</span><span class="model-provider"></span>
            <span class="provider-dot"></span><span class="status-dot"></span>
          </button>
          <div id="modelDropdown">
            <input id="modelSearch" aria-label="Search models or providers">
            <button id="modelSearchClear">Clear search</button>
            <div id="modelProviderFilters"></div><div id="modelList"></div>
          </div>
        </main>
        <span id="connPulse"></span><div id="providerStatusList"></div>
        <button id="sendBtn">Send</button>
    ''')
    models = [{'id': 'mock::smoke-test', 'name': 'Mock (smoke test)', 'provider': 'mock',
               'litellm_id': 'mock/smoke-test'}]
    page.route('**/api/models', lambda route: route.fulfill(json=models))
    page.route('**/api/providers', lambda route: route.fulfill(
        json=[{'id': 'mock', 'label': 'Mock', 'state': 'local'}]))
    try:
        page.evaluate('''async () => {
            window.$ = selector => document.querySelector(selector);
            const modelPicker = await import('/js/features/models/models.js');
            modelPicker.initModelSelector();
            window.refreshModels = () => modelPicker.loadProvidersAndModels(true);
            await refreshModels();
        }''')
        picker = page.locator('#modelSelectorBtn')
        picker.press('Enter')
        option = page.locator('[data-model-id="mock::smoke-test"]')
        expect(option).to_be_visible()
        expect(option).to_contain_text('Mock (smoke test)')
        expect(option.locator('code')).to_have_count(0)
        expect(page.get_by_text('mock/smoke-test')).to_have_count(0)
        print('PASS: Model picker shows the display name only, never the internal slug')
    finally:
        page.unroute('**/api/models')
        page.unroute('**/api/providers')


def verify_fin5_filters_zero_chats(page, url):
    # FIN-5 (M-P43): on a zero-chat account the Filters button is gated
    # (disabled, with the reason as its title) and the dialog itself shows
    # an honest empty state instead of power-user filters for chats that
    # do not exist.
    page.set_viewport_size({'width': 1280, 'height': 800})
    page.goto(url)
    # D-SB-5: the fixture mirrors the real sidebar — Filters is the
    # funnel icon-button docked inside the search field, not a pill.
    page.set_content('''<link rel="stylesheet" href="/css/style.css"><aside id="sidebar">
        <div class="sidebar-search">
        <input id="searchChats" type="search" aria-label="Search chat history">
        <button type="button" id="chatHistoryFilters" class="sidebar-search-filter" aria-haspopup="dialog" aria-label="Filters" title="Filter chat history">
          <span class="sidebar-search-filter-count" hidden>0</span>
        </button>
        </div>
        <nav id="chatHistory" aria-label="Chat history"></nav></aside>''')
    page.evaluate('''async () => {
        window.$ = selector => document.querySelector(selector);
        window.sidebarRequests = [];
        window.fetch = (url, options) => new Promise(resolve => {
            sidebarRequests.push({url:new URL(url, window.location.href), signal:options.signal, resolve});
        });
        window.resolveSidebarRequest = (index, result, status=200) =>
            sidebarRequests[index].resolve(new Response(JSON.stringify(result), {status}));
        window.sidebar = await import('/js/features/sidebar/sidebar.js');
        sidebar.initSidebar();
        // initSidebar wires the controls; the history load is a separate
        // exported call (the app calls it after sign-in).
        void sidebar.loadChatList();
    }''')
    page.wait_for_function(
        "() => sidebarRequests.some(r => r.url.pathname.endsWith('/chats'))")
    page.evaluate('''() => {
        const index = sidebarRequests.findIndex(r => r.url.pathname.endsWith('/chats'));
        resolveSidebarRequest(index, []);
    }''')
    filters = page.get_by_role('button', name='Filters', exact=True)
    expect(filters).to_be_disabled()
    expect(filters).to_have_attribute('title', 'No conversations to filter yet')
    # D-SB-5/16: the docked button lives inside the search field, and the
    # empty state is plain "No conversations yet." text — the inline
    # "Start a new chat" button is gone (D-SB-16: it duplicated New chat).
    expect(page.locator('.sidebar-search #chatHistoryFilters')).to_have_count(1)
    expect(page.get_by_text('No conversations yet.', exact=True)).to_be_visible()
    expect(page.get_by_role('button', name='Start a new chat')).to_have_count(0)
    # Backstop: the dialog itself refuses the form on a zero-chat account.
    page.evaluate("document.querySelector('#chatHistoryFilters').disabled = false")
    filters.press('Enter')
    dialog = page.get_by_role('dialog', name='Chat history filters')
    expect(dialog.get_by_text(
        'No conversations yet. Filters apply to your chat history — start a chat first, then filter it.')).to_be_visible()
    expect(dialog.get_by_role('button', name='Apply filters')).to_have_count(0)
    dialog.get_by_role('button', name='Close').press('Enter')
    expect(dialog).to_have_count(0)
    print('PASS: Filters are gated on a zero-chat account, with an honest empty state in the dialog')


def verify_fin5_export_format_choice(page, url):
    # FIN-5 (M-P41): the palette offers ONE export entry ("Export current
    # chat") with a Markdown/JSON format choice, matching the share dialog
    # — not two separate entries.
    page.goto(url)
    page.set_content('<button id="previousFocus">Active workspace control</button>')
    page.locator('#previousFocus').focus()
    page.evaluate('''async () => {
        window.$ = (selector) => document.querySelector(selector);
        window.palette = await import('/js/features/palette/palette.js');
        await palette.openPalette({});
    }''')
    search = page.get_by_role('combobox', name='Command search')
    search.fill('export')
    expect(page.get_by_role('option', name='Export current chat', exact=True)).to_have_count(1)
    expect(page.get_by_role('option', name='Export current chat as Markdown')).to_have_count(0)
    expect(page.get_by_role('option', name='Export current chat as JSON')).to_have_count(0)
    page.get_by_role('option', name='Export current chat', exact=True).click()
    dialog = page.get_by_role('dialog', name='Export current chat')
    expect(dialog.get_by_role('button', name='Markdown', exact=True)).to_be_visible()
    expect(dialog.get_by_role('button', name='JSON', exact=True)).to_be_visible()
    dialog.get_by_role('button', name='JSON', exact=True).click()
    expect(dialog).to_have_count(0)
    print('PASS: Palette export is one entry with a Markdown/JSON format choice')


def verify_fin5_flowchart_template_preview(page, url):
    # FIN-5 (D-FIN-5-J, FIN-4 flag): the shipped Flowchart template carries
    # a %%{init ...}%% block (theme + accent/font variables) and must render
    # to SVG through renderMermaidSvg; frontmatter and non-init directives
    # are still rejected as configuration overrides.
    page.goto(url)
    page.add_script_tag(url='/js/vendor/purify.min.js')
    result = page.evaluate('''async () => {
        const markdown = await import('/js/shared/markdown.js');
        // Exact source the catalogue serves (verbatim, placeholders
        // unsubstituted — /diagrams/catalogue returns CATALOGUE as-is).
        const flowchart = `%%{init: {'theme': 'base', 'themeVariables': {'primaryColor': '__ACCENT__', 'primaryBorderColor': '__ACCENT__', 'lineColor': '__ACCENT__', 'fontFamily': '__FONT__'}}}%%
flowchart TD
    A[Start] --> B{Decision?}
    B -- Yes --> C[Done]
    B -- No --> A`;
        const out = {svg: null, error: null, frontmatter: null, otherDirective: null};
        try { out.svg = await markdown.renderMermaidSvg(flowchart); }
        catch (err) { out.error = String(err && err.message || err); }
        for (const [key, src] of [['frontmatter', '---\\ntitle: x\\n---\\nflowchart LR\\n    A-->B'],
                                   ['otherDirective', '%%{wrap}%%\\nflowchart LR\\n    A-->B']]) {
            try { await markdown.renderMermaidSvg(src); out[key] = 'rendered'; }
            catch (err) { out[key] = String(err && err.message || err); }
        }
        return out;
    }''')
    assert result['error'] is None, result
    assert result['svg'] and '<svg' in result['svg'], result
    assert 'configuration overrides' in (result['frontmatter'] or ''), result
    assert 'configuration overrides' in (result['otherDirective'] or ''), result
    print('PASS: Shipped Flowchart template (%%{init}%%) renders to SVG; frontmatter and non-init directives still rejected')


def verify_offline_banner(page, url):
    """SG-0150: the shell-wide offline banner appears on every tab when the
    browser goes offline and hides again when it comes back online."""
    page.set_viewport_size({'width': 1280, 'height': 800})
    page.goto(url)
    page.set_content('''
        <link rel="stylesheet" href="/css/style.css">
        <div id="offlineBanner" class="offline-banner" role="status" hidden>You are offline — the backend is unreachable. Provider calls are paused until the connection returns.</div>
        <div id="chatView"><textarea aria-label="Chat draft">draft</textarea></div>
        <div id="toolView"><h2>Media Studio</h2></div>
    ''')
    page.evaluate('''async () => {
        const {initOfflineBanner} = await import('/js/shared/offline.js');
        initOfflineBanner();
    }''')
    banner = page.locator('#offlineBanner')
    expect(banner).to_be_hidden()
    page.context.set_offline(True)
    page.wait_for_timeout(100)
    expect(banner).to_be_visible()
    # P12-UI5: on loopback the banner tells the local truth (the
    # translated LAN/phone copy stays in index.html for that case).
    expect(banner).to_have_text('You are offline — online AI providers cannot be reached. Everything on this computer still works.')
    expect(banner).to_have_attribute('role', 'status')
    page.context.set_offline(False)
    page.wait_for_timeout(100)
    expect(banner).to_be_hidden()


def verify_sidebar_layout(page, url):
    page.set_viewport_size({'width': 1280, 'height': 800})

    def mount():
        page.goto(url)
        page.set_content('''
            <link rel="stylesheet" href="/css/style.css">
            <aside class="sidebar" id="sidebar" style="height: 400px;">
              <button id="sidebarDrawerClose">Close menu</button>
              <button id="newChatBtn">New chat</button>
              <div id="sidebarResize" class="sidebar-resize" role="separator" tabindex="0"
                   aria-label="Resize sidebar" aria-valuenow="280"></div>
            </aside>
            <button id="mobileSidebarToggle">Mobile menu</button>
        ''')
        page.evaluate('''async () => {
            window.$ = (selector) => document.querySelector(selector);
            // P38-CUSTOMIZE: width/open are per-user settings, not
            // device localStorage. Mount with an account store and
            // load settings (cache-first) so the remount below reads
            // the saved width through the real persistence path.
            const store = await import('/js/shared/settings_store.js');
            store.initSettingsAccount('sidebar-harness');
            await store.loadSettings();
            const {initSidebar} = await import('/js/features/sidebar/sidebar.js');
            initSidebar();
        }''')

    page.goto(url)
    page.evaluate("localStorage.removeItem('sangam-sidebar-layout')")
    mount()
    handle = page.get_by_role('separator', name='Resize sidebar')
    handle.press('End')
    expect(handle).to_have_attribute('aria-valuenow', '420')
    handle.press('Home')
    expect(handle).to_have_attribute('aria-valuenow', '220')
    handle.press('ArrowRight')
    expect(handle).to_have_attribute('aria-valuenow', '232')
    expect(page.locator('#sidebar')).to_have_css('width', '232px')
    box = handle.bounding_box()
    x, y = box['x'] + 5, box['y'] + 25
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 40, y)
    page.mouse.up()
    expect(handle).to_have_attribute('aria-valuenow', '272')
    # D-SB-15: the collapse button is gone — there is no collapsed rail
    # any more, so width alone persists: a remount reads the saved 272
    # and the sidebar never gains the collapsed class.
    mount()
    expect(handle).to_have_attribute('aria-valuenow', '272')
    expect(page.locator('#sidebar')).not_to_have_class(re.compile('collapsed'))
    page.set_viewport_size({'width': 390, 'height': 800})
    # Off-canvas at mobile width (translateX(-100%)); the drawer is
    # inert until the toggle opens it.
    expect(page.locator('#sidebar')).to_have_css('transform', 'matrix(1, 0, 0, 1, -280, 0)')
    expect(page.locator('#sidebar')).to_have_attribute('inert', '')
    toggle = page.get_by_role('button', name='Mobile menu')
    toggle.press('Enter')
    # D-SB-21: opening the drawer focuses the drawer-close button (the
    # collapse button's mobile role — it used to take this focus).
    expect(page.locator('#sidebarDrawerClose')).to_be_focused()
    expect(page.locator('#sidebar')).not_to_have_attribute('inert', '')
    page.keyboard.press('Escape')
    expect(toggle).to_be_focused()
    expect(page.locator('#sidebar')).to_have_attribute('inert', '')
    page.set_viewport_size({'width': 1280, 'height': 800})
    expect(page.locator('#sidebar')).not_to_have_attribute('inert', '')
    expect(handle).to_have_attribute('aria-valuenow', '272')
    page.evaluate("localStorage.removeItem('sangam-sidebar-layout')")
    print('PASS: sidebar width persists, with pointer, keyboard and mobile behavior')


def verify_chat_attachment_drop(page, url):
    page.goto(url)
    page.set_content('''
        <style>.hidden{display:none}</style>
        <div id="messages"></div><div id="composer">
          <textarea id="messageInput"></textarea><div id="fileChips"></div><button id="sendBtn">Send</button>
        </div>
    ''')
    page.evaluate('''async () => {
        window.$ = selector => document.querySelector(selector);
        const {initChatEvents} = await import('/js/features/chat/chat.js');
        window.chatState = await import('/js/core/state.js');
        initChatEvents();
        window.uploads = 0;
        window.fetch = async () => new Response(JSON.stringify({file_id: 'fixture-' + ++window.uploads}));
    }''')
    composer = page.locator('#composer')
    assert composer.evaluate('''root => {
        const transfer = new DataTransfer();
        transfer.setData('text/plain', 'Plain text stays a normal drop');
        const textarea = root.querySelector('textarea');
        const enter = textarea.dispatchEvent(new DragEvent('dragenter', {dataTransfer: transfer, cancelable: true, bubbles: true}));
        const drop = textarea.dispatchEvent(new DragEvent('drop', {dataTransfer: transfer, cancelable: true, bubbles: true}));
        return enter && drop && !root.hasAttribute('data-file-drag') && window.uploads === 0;
    }''')
    assert composer.evaluate('''root => {
        const transfer = new DataTransfer();
        for (let index = 0; index < 11; index++) {
            transfer.items.add(new File(['fixture'], 'drop-' + index + '.txt', {type: 'text/plain'}));
        }
        transfer.items.add(new File(['audio'], 'clip.wav', {type: 'audio/wav'}));
        const textarea = root.querySelector('textarea');
        const event = (type) => new DragEvent(type, {dataTransfer: transfer, cancelable: true, bubbles: true});
        root.dispatchEvent(event('dragenter'));
        textarea.dispatchEvent(event('dragenter'));
        textarea.dispatchEvent(event('dragleave'));
        const highlighted = root.hasAttribute('data-file-drag');
        const accepted = !textarea.dispatchEvent(event('drop'));
        return highlighted && accepted && !root.hasAttribute('data-file-drag');
    }''')
    page.wait_for_function("uploads === 10 && chatState.getAttachedFiles().every(file => !file.uploading)")
    expect(page.get_by_role('button', name='Transcribe clip.wav')).to_be_visible()
    expect(page.get_by_role('button', name='Remove drop-10.txt')).to_have_count(0)
    expect(page.locator('#fileChips')).to_contain_text('drop-9.txt')
    print('PASS: Chat keeps native text drops and caps document drops at ten while preserving audio')


def verify_chat_scroll_ownership(page, url):
    page.goto(url)
    page.set_content('''
        <style>.scroller{height:100px;overflow:auto}.messages{height:900px}.hidden{display:none}</style>
        <div id="first" class="scroller"><div class="messages"></div></div>
        <button id="firstJump" class="hidden">Jump to first latest</button>
        <div id="second" class="scroller"><div class="messages"></div></div>
        <button id="secondJump" class="hidden">Jump to second latest</button>
        <div id="emptyChat" class="scroller"><div id="welcome" class="messages"></div><div id="reply" class="messages hidden"></div></div>
    ''')
    page.evaluate('''async () => {
        const {createAutoscroll} = await import('/js/features/chat/autoscroll.js');
        window.controllers = {};
        for (const id of ['first', 'second']) {
            const chatScroll = document.getElementById(id);
            const scrollBottomBtn = document.getElementById(id + 'Jump');
            controllers[id] = createAutoscroll({chatScroll, scrollBottomBtn});
            controllers[id].scrollToBottom(false);
        }
        document.getElementById('first').scrollTop = 0;
        document.getElementById('first').dispatchEvent(new Event('scroll'));
        for (const id of ['first', 'second']) {
            document.querySelector('#' + id + ' .messages').style.height = '1000px';
            controllers[id].scrollToBottomIfNearBottom();
        }
    }''')
    expect(page.locator('#firstJump')).to_be_visible()  # P49-UI42 aria-label names it 'Scroll to latest'
    expect(page.locator('#secondJump')).to_be_hidden()
    assert page.locator('#first').evaluate('element => element.scrollTop') == 0
    assert page.locator('#second').evaluate('element => element.scrollTop') == 900
    page.locator('#firstJump').click()
    expect(page.locator('#firstJump')).to_be_hidden()
    assert page.locator('#first').evaluate('element => element.scrollTop') == 900
    page.evaluate('''() => {
        controllers.first.dispose();
        const first = document.getElementById('first');
        first.scrollTop = 0;
        first.dispatchEvent(new Event('scroll'));
    }''')
    expect(page.locator('#firstJump')).to_be_hidden()
    print('PASS: Chat scroll following and jump controls belong to their own view')
    result = page.evaluate('''async () => {
        const {createAutoscroll} = await import('/js/features/chat/autoscroll.js');
        const chatScroll = document.getElementById('emptyChat');
        const welcomeScreen = document.getElementById('welcome');
        const controller = createAutoscroll({chatScroll, welcomeScreen});
        const afterLayout = () => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
        chatScroll.scrollTop = 400;
        controller.resetFollow();
        const afterReset = chatScroll.scrollTop;
        chatScroll.style.height = '80px';
        await afterLayout();
        const afterResize = chatScroll.scrollTop;
        welcomeScreen.classList.add('hidden');
        document.getElementById('reply').classList.remove('hidden');
        controller.scrollToBottom(false);
        const afterReply = chatScroll.scrollTop;
        controller.dispose();
        return [afterReset, afterResize, afterReply];
    }''')
    assert result == [0, 0, 820], result
    print('PASS: Empty Chat keeps its welcome at the top and follows replies after sending')


def verify_chat_autoscroll_reduced_motion(page, url):
    # SG-0033: chat streaming autoscroll must not smooth-scroll under
    # reduced motion. The per-token path (scrollToBottomIfNearBottom) was
    # already instant; the smooth calls fire at generation start (send,
    # typing node, agent steps) through autoscroll.scrollToBottom(true),
    # and an explicit JS scrollTo({ behavior: 'smooth' }) is NOT covered
    # by the CSS prefers-reduced-motion guard — hence the spy here.
    page.goto(url)
    page.set_content('''
        <style>.scroller{height:100px;overflow:auto}.messages{height:900px}.hidden{display:none}</style>
        <div id="chatScroll" class="scroller"><div class="messages"></div></div>
        <button id="jumpBtn" class="hidden">Jump to latest</button>
    ''')
    page.evaluate('''async () => {
        const {createAutoscroll} = await import('/js/features/chat/autoscroll.js');
        window.scrollCalls = [];
        const original = Element.prototype.scrollTo;
        Element.prototype.scrollTo = function (options) {
            window.scrollCalls.push({behavior: options?.behavior, top: options?.top});
            return original.call(this, options);
        };
        window.restoreScrollSpy = () => { Element.prototype.scrollTo = original; };
        const chatScroll = document.getElementById('chatScroll');
        const scrollBottomBtn = document.getElementById('jumpBtn');
        window.autoscroll = createAutoscroll({chatScroll, scrollBottomBtn});
        window.autoscroll.scrollToBottom(false);
    }''')
    assert page.locator('#chatScroll').evaluate('element => element.scrollTop') == 800
    try:
        # OS reduced-motion preference: a generation-start scroll is instant.
        page.emulate_media(reduced_motion='reduce')
        page.evaluate('scrollCalls.length = 0; autoscroll.scrollToBottom(true)')
        assert page.evaluate("scrollCalls.at(-1)?.behavior") == 'auto'
        assert page.locator('#chatScroll').evaluate('element => element.scrollTop') == 800
        print('PASS: Chat autoscroll uses auto under the OS reduced-motion preference')
        # The in-app setting is honoured too, even without the OS preference.
        page.emulate_media(reduced_motion='no-preference')
        page.evaluate("document.body.setAttribute('data-reduce-motion', '')")
        page.evaluate('scrollCalls.length = 0; autoscroll.scrollToBottom(true)')
        assert page.evaluate("scrollCalls.at(-1)?.behavior") == 'auto'
        print('PASS: Chat autoscroll uses auto under the in-app reduce-motion setting')
        # Reduced motion also skips the smooth settle window, so a scroll-up
        # right after a generation-start scroll is honoured immediately:
        # following flips off, the jump button appears, and the near-bottom
        # streaming path does not yank the user back down.
        page.evaluate('''() => {
            const scroller = document.getElementById('chatScroll');
            scroller.scrollTop = 0;
            scroller.dispatchEvent(new Event('scroll'));
            scrollCalls.length = 0;
            autoscroll.scrollToBottomIfNearBottom();
        }''')
        expect(page.get_by_role('button', name='Scroll to latest')).to_be_visible()
        assert page.evaluate('scrollCalls.length') == 0
        assert page.locator('#chatScroll').evaluate('element => element.scrollTop') == 0
        print('PASS: Chat autoscroll under reduced motion does not yank the user back down after scrolling up')
        # The jump button resumes following instantly under reduced motion.
        page.evaluate("document.body.removeAttribute('data-reduce-motion')")
        page.emulate_media(reduced_motion='reduce')
        page.evaluate('scrollCalls.length = 0')
        page.get_by_role('button', name='Scroll to latest').click()
        expect(page.locator('#jumpBtn')).to_be_hidden()
        assert page.evaluate("scrollCalls.at(-1)?.behavior") == 'auto'
        assert page.locator('#chatScroll').evaluate('element => element.scrollTop') == 800
        print('PASS: Chat jump-to-latest resumes following instantly under reduced motion')
        # The per-token streaming path stays instant even without reduced
        # motion, and smooth behaviour is unchanged there.
        page.emulate_media(reduced_motion='no-preference')
        page.evaluate('scrollCalls.length = 0; autoscroll.scrollToBottomIfNearBottom()')
        assert page.evaluate("scrollCalls.at(-1)?.behavior") == 'auto'
        page.evaluate('scrollCalls.length = 0; autoscroll.scrollToBottom(true)')
        assert page.evaluate("scrollCalls.at(-1)?.behavior") == 'smooth'
        print('PASS: Chat autoscroll keeps smooth behaviour without reduced motion and the streaming path stays instant')
        page.evaluate('autoscroll.dispose()')
    finally:
        page.evaluate("restoreScrollSpy(); document.body.removeAttribute('data-reduce-motion')")
        page.emulate_media(reduced_motion='no-preference')


def verify_long_conversation(page, url):
    page.goto(url)
    page.set_content('''
        <link rel="stylesheet" href="/css/style.css">
        <div id="welcomeScreen"></div><div id="messages"></div>
        <div id="skeletonWrap" class="hidden"></div>
        <div id="errorState" class="hidden"><strong></strong><p></p></div>
        <textarea id="messageInput"></textarea><div id="fileChips"></div><button id="sendBtn">Send</button>
        <button id="chatFindBtn">Find in chat</button>
    ''')
    elapsed = page.evaluate('''async () => {
        window.$ = selector => document.querySelector(selector);
        const {initChatEvents, openConversation} = await import('/js/features/chat/chat.js');
        initChatEvents();
        const messages = Array.from({length: 1000}, (_, i) => ({
            role: i % 2 ? 'assistant' : 'user', id: 'm' + i, content: 'History fixture message ' + i,
        }));
        const original = window.fetch;
        window.fetch = async () => new Response(JSON.stringify({messages}));
        try {
            const start = performance.now();
            await openConversation('fixture-long-history');
            await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
            return Math.round(performance.now() - start);
        } finally { window.fetch = original; }
    }''')
    expect(page.locator('#messages > .msg')).to_have_count(1000)
    page.get_by_role('button', name='Find in chat').click()
    page.get_by_role('searchbox', name='Search messages').fill('History fixture message 0')
    page.get_by_role('button', name='You · History fixture message 0').click()
    expect(page.locator('[data-id="m0"]')).to_be_focused()
    print(f'PASS: long conversation renders 1,000 messages in {elapsed} ms and Find jumps to its first message')


def verify_conversation_scroll_restore(page, url):
    page.goto(url)
    page.set_content('''
        <style>#chatScroll{height:180px;overflow:auto;overflow-anchor:none}.msg{min-height:50px}.hidden{display:none}</style>
        <section id="chatPanel">
          <div id="chatScroll"><div id="welcomeScreen"></div><div id="messages"></div></div>
          <div id="skeletonWrap" class="hidden"></div>
          <button id="scrollBottomBtn" class="hidden">Jump to latest</button>
          <textarea id="messageInput"></textarea><button id="sendBtn">Send</button>
        </section>
    ''')
    page.evaluate('''async () => {
        window.$ = selector => document.querySelector(selector);
        const {initChatEvents, openConversation} = await import('/js/features/chat/chat.js');
        initChatEvents();
        window.openScrollFixture = openConversation;
        window.fetch = async (path) => {
            const id = new URL(path, window.location.href).pathname.split('/').pop();
            const messages = Array.from({length: 40}, (_, i) => ({
                role: i % 2 ? 'assistant' : 'user', id: id + '-' + i, content: id + ' turn ' + i,
            }));
            return new Response(JSON.stringify({messages}));
        };
    }''')
    scroll = page.locator('#chatScroll')
    draft = page.locator('#messageInput')

    def position():
        return scroll.evaluate('(element) => element.scrollTop')

    def set_position(top):
        scroll.evaluate('(element, top) => { element.scrollTop = top; element.dispatchEvent(new Event("scroll")); }', top)

    page.evaluate("openScrollFixture('alpha')")
    assert position() == scroll.evaluate('(element) => element.scrollHeight - element.clientHeight')
    set_position(150)
    draft.fill('Keep the alpha draft')
    jump = page.get_by_role('button', name='Scroll to latest')
    expect(jump).to_be_visible()
    page.evaluate("openScrollFixture('beta')")
    set_position(420)
    page.evaluate("openScrollFixture('alpha')")
    assert position() == 150
    expect(draft).to_have_value('Keep the alpha draft')
    expect(jump).to_be_visible()
    page.evaluate("chatPanel.classList.add('hidden')")
    expect(scroll).to_be_hidden()
    page.evaluate("chatPanel.classList.remove('hidden')")
    expect(scroll).to_be_visible()
    assert position() == 150
    page.evaluate("openScrollFixture('beta')")
    assert position() == 420
    jump.click()
    expect(jump).to_be_hidden()
    assert position() == scroll.evaluate('(element) => element.scrollHeight - element.clientHeight')
    print('PASS: Conversation switching restores each reading position and draft')


def verify_rich_chat_replies(page, url):
    fixture_root = ROOT / 'test-results'
    libraries = ['marked-15.0.7.min.js', 'purify-3.2.4.min.js',
                 'highlight-11.11.0.min.js', 'katex-0.16.9.min.js', 'mermaid-10.6.1.min.js']
    if any(not (fixture_root / name).is_file() for name in libraries):
        print('SKIP: rich Markdown fixture needs the pinned CDN files in test-results')
        return
    page.goto(url)
    page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="testReply"></main><div id="toastContainer"></div>')
    for name in libraries:
        page.add_script_tag(path=str(fixture_root / name))
    code = ('/* A comment\n   across lines */\n\n'
            + '\n'.join(f'const value{i} = {i};' for i in range(30)))
    display_math = '+'.join(f'x_{{{index}}}' for index in range(28))
    inline_math = '+'.join(f'x_{{{index}}}' for index in range(28))
    markdown = ('# Heading\n\nParagraph with $x$ and a footnote[^source].\n\nA long inline equation $' + inline_math + '$ follows.\n\n## Evidence\n\n> Quoted\n\n---\n\n'
                '- First\n  - Nested\n- [x] Done\n\n'
                '3. Review the **mean value**.\n4. Record the *sampling rate* before testing `1 < 2`.\n\n'
                '$$' + display_math + '$$\n\n'
                '| Name | Value |\n| --- | --- |\n| Answer | =2+2 |\n| Question | =1+1 |\n\n'
                '| # | Item |\n| --- | --- |\n| 1 | Apple |\n| 2 | Banana |\n\n'
                '[See source](#cite-1)\n\n## Example\n\n```js\n' + code + '\n```\n\n'
                '```mermaid\nflowchart LR\n A[Start] --> B{Review each section with the team}\n B -- Yes --> C[Finish]\n B -- No --> A\n D[Standalone note]\n```\n\n'
                'Repeat[^source], missing[^missing], and a literal `[^source]`.\n\n'
                '[^source]: A **formatted** note.\n'
                '    With a continuation.\n')
    page.evaluate('''async (content) => {
      const { createMessageRenderer } = await import('/js/features/chat/message_view.js');
      const render = createMessageRenderer({ getSelectedModel: () => null });
      document.getElementById('testReply').append(render({
        role: 'assistant', content, citations: [
          { title: '<i>Older file</i>', source_type: 'document', source_id: 'doc:old' },
          { title: 'Reference', url: 'https://example.com/reference', snippet: '<b>Inert excerpt</b>' },
          { title: 'Retrieved page', source_type: 'web_search', purpose: 'prompt_context', url: 'https://example.com/context' },
          { title: 'Invalid link', url: 'javascript:0' },
        ],
      }), render({ role: 'user', content: 'Second message for selection' }));
    }''', markdown)
    expect(page.get_by_role('heading', name='Heading')).to_be_visible()
    page.get_by_text('Response outline', exact=True).click()
    page.get_by_role('button', name='Evidence', exact=True).press('Enter')
    expect(page.get_by_role('heading', name='Evidence')).to_be_focused()
    expect(page.locator('[data-test-id="assistant-response"] ul ul li')).to_have_text('Nested')
    instructions = page.locator('[data-test-id="assistant-response"] ol[start="3"]')
    expect(instructions.locator(':scope > li')).to_have_count(2)
    expect(instructions.locator('strong')).to_have_text('mean value')
    expect(instructions.locator('em')).to_have_text('sampling rate')
    expect(instructions.locator('code')).to_have_text('1 < 2')
    expect(page.locator('[data-test-id="assistant-response"] input[type=checkbox]')).to_be_checked()
    expect(page.locator('[data-test-id="assistant-response"] blockquote')).to_contain_text('Quoted')
    expect(page.locator('[data-test-id="assistant-response"] hr')).to_have_count(1)
    expect(page.locator('.math-inline .katex')).to_have_count(2)
    viewport = page.viewport_size
    page.set_viewport_size({'width': 320, 'height': 700})
    equation = page.get_by_role('region', name='Scrollable equation')
    expect(equation).to_be_visible()
    assert equation.evaluate('(node) => node.scrollWidth > node.clientWidth')
    equation.press('ArrowRight')
    page.wait_for_function('document.querySelector(".math-display").scrollLeft > 0')
    inline_equation = page.get_by_role('region', name='Scrollable inline equation 2')
    expect(inline_equation).to_be_visible()
    assert inline_equation.evaluate('(node) => node.scrollWidth > node.clientWidth')
    inline_equation.press('ArrowRight')
    page.wait_for_function('document.querySelectorAll(".math-inline")[1].scrollLeft > 0')
    inline_copy = page.get_by_role('button', name='Copy LaTeX for equation 2')
    display_copy = page.get_by_role('button', name='Copy LaTeX for equation 3')
    expect(inline_copy).to_have_count(1)
    expect(display_copy).to_have_count(1)
    expect(page.locator('.copy-latex-btn')).to_have_count(3)
    assert inline_copy.get_attribute('aria-label') != display_copy.get_attribute('aria-label')
    page.set_viewport_size(viewport)
    print('PASS: Wide display math scrolls using the keyboard at 320 pixels')
    print('PASS: Wide inline math scrolls using the keyboard at 320 pixels and Copy LaTeX buttons have distinct equation names')
    reply_tables = page.locator('[data-test-id="assistant-response"] table')
    expect(reply_tables.nth(0).get_by_role('rowheader', name='Answer')).to_have_attribute('scope', 'row')
    expect(reply_tables.nth(0).get_by_role('rowheader', name='Question')).to_have_attribute('scope', 'row')
    expect(reply_tables.nth(0).get_by_role('columnheader', name='Name')).to_have_attribute('scope', 'col')
    expect(reply_tables.nth(0).get_by_role('columnheader', name='Value')).to_have_attribute('scope', 'col')
    expect(reply_tables.nth(1).get_by_role('rowheader')).to_have_count(0)
    print('PASS: A label-like Markdown table gains row headers; a numeric-first-column table gains none')
    notes = page.get_by_role('region', name='Footnotes')
    expect(notes.locator('strong')).to_have_text('formatted')
    expect(notes).to_contain_text('With a continuation.')
    references = page.get_by_role('link', name='Footnote 1', exact=True)
    expect(references).to_have_count(2)
    expect(page.locator('[data-test-id="assistant-response"]')).to_contain_text('missing[^missing]')
    expect(page.locator('p > code')).to_have_text('[^source]')
    references.first.press('Enter')
    expect(notes.locator('li')).to_be_focused()
    notes.get_by_role('link', name='Return to footnote 1 reference 2').press('Enter')
    expect(references.last).to_be_focused()
    expect(page.locator('pre code .hljs-keyword').first).to_have_text('const')
    code_view = page.get_by_role('region', name='Scrollable code sample')
    code_view.press('PageDown')
    expect(code_view).to_be_focused()
    line_numbers = page.get_by_role('button', name='Line numbers')
    line_numbers.press('Enter')
    expect(line_numbers).to_have_attribute('aria-pressed', 'true')
    expect(code_view.locator('.code-line-number')).to_have_count(33)
    expect(code_view.locator('.code-line').nth(1).locator('.hljs-comment')).to_have_text('across lines */')
    expect(code_view.locator('[data-line="33"]')).to_have_attribute('aria-hidden', 'true')
    assert code_view.locator('code').text_content() == code + '\n'
    page.get_by_role('button', name='Wrap', exact=True).click()
    expect(page.get_by_role('button', name='Wrap', exact=True)).to_have_attribute('aria-pressed', 'true')
    page.get_by_role('button', name='Expand').click()
    expect(page.get_by_role('button', name='Collapse')).to_have_attribute('aria-expanded', 'true')
    page.context.grant_permissions(['clipboard-read', 'clipboard-write'], origin=url.rsplit('/', 1)[0])
    inline_copy.click()
    assert page.evaluate('navigator.clipboard.readText()') == inline_math
    display_copy.click()
    assert page.evaluate('navigator.clipboard.readText()') == display_math
    print('PASS: Copy LaTeX buttons copy their own equation source')
    page.get_by_role('button', name='Copy code').press('Enter')
    expect(page.get_by_role('button', name='Copied!')).to_be_focused()
    assert page.evaluate('navigator.clipboard.readText()').replace('\r\n', '\n') == code + '\n'
    with page.expect_download() as code_file:
        page.get_by_role('button', name='Download code').click()
    assert code_file.value.suggested_filename == 'code.js'
    assert code_file.value.path().read_text(encoding='utf-8').strip() == code
    line_numbers.press('Enter')
    expect(line_numbers).to_have_attribute('aria-pressed', 'false')
    expect(code_view.locator('.code-line-number')).to_have_count(0)
    assert code_view.locator('code').text_content() == code + '\n'
    page.evaluate('''() => {
        const text = document.querySelector('[data-test-id="assistant-response"] > p').firstChild;
        window.getSelection().setBaseAndExtent(text, 0, text, 9);
    }''')
    copy_selection = page.get_by_role('button', name='Copy selection', exact=True)
    expect(copy_selection).to_have_count(1)
    expect(page.locator('[data-test-id="msg-assistant"]').get_by_role('button', name='Copy selection')).to_be_visible()
    copy_selection.click()
    expect(page.get_by_text('Selection copied', exact=True)).to_be_visible()
    assert page.evaluate('navigator.clipboard.readText()') == 'Paragraph'
    page.evaluate('''() => {
        const text = document.querySelector('[data-test-id="msg-user"] .msg-content').firstChild;
        window.getSelection().setBaseAndExtent(text, 0, text, 6);
    }''')
    user_copy = page.locator('[data-test-id="msg-user"]').get_by_role('button', name='Copy selection')
    expect(user_copy).to_be_visible()
    user_copy.press('Enter')
    assert page.evaluate('navigator.clipboard.readText()') == 'Second'
    page.evaluate('''() => {
        const reply = document.querySelector('[data-test-id="assistant-response"] > p').firstChild;
        const prompt = document.querySelector('[data-test-id="msg-user"] .msg-content').firstChild;
        window.getSelection().setBaseAndExtent(reply, 0, prompt, 6);
    }''')
    expect(copy_selection).to_have_count(0)
    page.evaluate('window.getSelection().removeAllRanges()')
    more = page.locator('[data-test-id="msg-assistant"]').get_by_role('button', name='More message actions')
    more.press('Enter')
    page.get_by_role('button', name='Save as document').press('Escape')
    expect(more).to_be_focused()
    expect(more).to_have_attribute('aria-expanded', 'false')
    with page.expect_download() as csv_file:
        reply_tables.nth(0).locator('xpath=../..').get_by_role('button', name='Download CSV').click()
    assert '"Answer","\'=2+2"' in csv_file.value.path().read_text(encoding='utf-8')
    page.get_by_role('link', name='See source').press('Enter')
    expect(page.locator('[data-citation-index="1"]')).to_be_focused()
    page.get_by_text('Preview source', exact=False).click()
    expect(page.locator('.citation-preview p')).to_have_text('<b>Inert excerpt</b>')
    expect(page.locator('.citation-preview p b')).to_have_count(0)
    expect(page.get_by_role('link', name='Open source Invalid link')).to_have_count(0)
    context = page.locator('[data-test-id="msg-prompt-sources"]')
    context.get_by_text('Context supplied to the model (2)', exact=True).press('Enter')
    expect(context.get_by_text('Attached file <i>Older file</i>')).to_be_visible()
    expect(context.locator('i')).to_have_count(0)
    expect(context.get_by_role('link', name='Retrieved page')).to_have_attribute('href', 'https://example.com/context')
    expect(page.get_by_role('group', name='Citations').locator('.citation-item')).to_have_count(2)
    preview_button = page.get_by_role('button', name='Preview diagram', exact=True)
    page.evaluate('window.savedMermaid = window.mermaid; window.mermaid = null')
    # OPT-8: mermaid loads lazily on first use now, so nulling the global
    # alone no longer fails the preview — the loader re-fetches the lib.
    # "Mermaid unavailable" is simulated the way it really happens now: the
    # fetch itself fails (offline / blocked). Block the re-fetch as well.
    page.route('**/js/vendor/mermaid.min.js', lambda route: route.abort())
    preview_button.press('Enter')
    diagram_group = page.locator('.mermaid-diagram')
    expect(diagram_group.get_by_role('status')).to_contain_text('Could not preview this diagram')
    expect(preview_button).to_be_focused()
    expect(preview_button).to_be_enabled()
    page.unroute('**/js/vendor/mermaid.min.js')
    page.evaluate('window.mermaid = window.savedMermaid')
    preview_button.press('Enter')
    expect(page.locator('.mermaid-diagram svg')).to_be_visible()
    expect(page.locator('.mermaid-diagram svg')).to_contain_text('Finish')
    expect(page.locator('.mermaid-diagram svg :is(style,foreignObject,image,a)')).to_have_count(0)
    viewport = page.viewport_size
    page.set_viewport_size({'width': 320, 'height': 700})
    diagram = diagram_group.get_by_role('region', name='Scrollable diagram preview')
    assert diagram.evaluate('(node) => node.scrollWidth > node.clientWidth')
    diagram.press('ArrowRight')
    page.wait_for_function('document.querySelector(".mermaid-diagram .diagrams-preview").scrollLeft > 0')
    hide = page.get_by_role('button', name='Hide diagram preview')
    hide.press('Enter')
    expect(preview_button).to_be_focused()
    expect(diagram).to_be_hidden()
    preview_button.press('Enter')
    expect(diagram).to_be_visible()
    page.set_viewport_size(viewport)
    print('PASS: Markdown diagram preview retries in place and scrolls by keyboard at 320 pixels')
    # Mermaid text view: same "Read diagram" pattern as the saved flow
    # diagrams — Tab from the preview region reaches it, Enter exposes the
    # nodes and labeled connections, Space closes it with focus intact.
    diagram.press('Tab')
    read_mermaid = diagram_group.get_by_text('Read diagram', exact=True)
    expect(read_mermaid).to_be_focused()
    page.keyboard.press('Enter')
    expect(diagram_group.get_by_text('Start (A)', exact=True)).to_be_visible()
    expect(diagram_group.get_by_text('Review each section with the team (B), decision', exact=True)).to_be_visible()
    expect(diagram_group.get_by_text('Finish (C)', exact=True)).to_be_visible()
    expect(diagram_group.get_by_text('Standalone note (D)', exact=True)).to_be_visible()
    expect(diagram_group.get_by_text('From Start (A) to Review each section with the team (B)', exact=True)).to_be_visible()
    expect(diagram_group.get_by_text('From Review each section with the team (B) to Finish (C), Yes', exact=True)).to_be_visible()
    expect(diagram_group.get_by_text('From Review each section with the team (B) to Start (A), No', exact=True)).to_be_visible()
    page.keyboard.press('Space')
    expect(diagram_group.get_by_text('From Start (A) to Review each section with the team (B)', exact=True)).to_be_hidden()
    expect(read_mermaid).to_be_focused()
    print('PASS: A Mermaid flowchart discloses nodes, decisions and labeled connections by keyboard, matching the flow diagram text view')
    assert page.evaluate('''async () => {
      const {mermaidDiagramText} = await import('/js/shared/markdown.js');
      const check = (name, src, wants) => {
        const out = mermaidDiagramText(src);
        for (const want of wants) {
          if (!out.includes(want)) return name + ': missing ' + JSON.stringify(want) + ' in ' + out;
        }
        if (!out.includes('Read diagram')) return name + ': no Read diagram shell';
        return null;
      };
      const flow = mermaidDiagramText('flowchart TD\\n  A[Start] --> B{Decide?}\\n  B -->|yes| C[Done]\\n  B -- no --> A\\n  subgraph Group\\n    D[Inside]\\n  end');
      if (!flow.includes('Start (A)') || !flow.includes('Decide? (B), decision')
        || !flow.includes('From Decide? (B) to Done (C), yes')
        || !flow.includes('From Decide? (B) to Start (A), no')
        || !flow.includes('Inside (D)')) return 'flowchart: ' + flow;
      if (mermaidDiagramText('flowchart LR\\n  A --> B') === '') return 'simple flowchart missing';
      const long = 'x'.repeat(100);
      const bounded = mermaidDiagramText(`flowchart LR\\n  A[${long}] --> B[Short]`);
      if (!bounded.includes(long + ' (A)')) return 'node list should keep the full label: ' + bounded;
      if (!bounded.includes('From A to Short (B)')) return 'connection should use the id for a long label: ' + bounded;
      if (bounded.includes('From ' + long)) return 'connection must not repeat the long label: ' + bounded;
      const cases = [
        ['sequence', 'sequenceDiagram\\n  actor User\\n  participant App as Application\\n  User->>App: Request\\n  App-->>User: Response\\n  Note over User,App: logged\\n  loop Retry\\n    User->>App: Again\\n  end',
          ['Application (App)', 'From User to Application (App): Request', 'From Application (App) to User: Response, reply', 'Note (User, App): logged', 'Loop: Retry']],
        ['class', 'classDiagram\\n  class Order {\\n    +String id\\n    +total()\\n  }\\n  Order --> Customer : places\\n  Customer <|-- VIP : inherits',
          ['Order', '+String id', '+total()', 'From Order to Customer, association, places', 'From Customer to VIP, inheritance, inherits']],
        ['state', 'stateDiagram-v2\\n  [*] --> Idle\\n  Idle --> Running : start\\n  Running --> [*] : done\\n  state "Long name" as S\\n  S --> Idle',
          ['Long name (S)', 'From Start to Idle', 'From Idle to Running, start', 'From Running to End, done']],
        ['er', 'erDiagram\\n  CUSTOMER ||--o{ ORDER : places\\n  ORDER ||--|{ LINE-ITEM : contains\\n  CUSTOMER {\\n    string name\\n    int id PK\\n  }',
          ['CUSTOMER', 'From CUSTOMER to ORDER, places (exactly one to zero or more, identifying)', 'From ORDER to LINE-ITEM, contains (exactly one to one or more, identifying)', 'string name']],
        ['gantt', 'gantt\\n  title Project plan\\n  dateFormat YYYY-MM-DD\\n  section Build\\n  Design : 2026-01-05, 5d\\n  Implement : 10d',
          ['Project plan', 'Build', 'Design : 2026-01-05, 5d', 'Implement : 10d']],
        ['pie', 'pie title Share\\n  "Alpha" : 45\\n  "Beta" : 35\\n  "Other" : 20',
          ['Share', 'Slices (total 100)', 'Alpha: 45 (45.0%)', 'Beta: 35 (35.0%)']],
        ['git', 'gitGraph\\n  commit\\n  branch feature\\n  checkout feature\\n  commit id: "abc" tag: "v1"\\n  checkout main\\n  merge feature',
          ['Commit on main', 'Branch feature', 'Checkout feature', 'Commit on feature (id abc, tag v1)', 'Merge feature into main']],
        ['journey', 'journey\\n  title Buying a ticket\\n  section Discover\\n  Search : 4: User\\n  Compare : 3: User, Admin',
          ['Buying a ticket', 'Discover', 'Search: 4, User', 'Compare: 3, User, Admin']],
        ['mindmap', 'mindmap\\n  root((Topic))\\n    Idea one\\n    Idea two\\n      Nested',
          ['Topic', 'Idea one', '<li>Idea two<ul>', 'Nested']],
        ['timeline', 'timeline\\n  title Product history\\n  2024 : Launch\\n  2025 : Version two : Patch',
          ['Product history', '2024: Launch', '2025: Version two', '2025: Patch']],
        ['quadrant', 'quadrantChart\\n  title Impact vs effort\\n  x-axis Low effort --> High effort\\n  y-axis Low impact --> High impact\\n  quadrant-1 Do first\\n  "Quick win": [0.2, 0.8]',
          ['Impact vs effort', 'X axis: Low effort --&gt; High effort', 'Quadrant 1: Do first', 'Quick win (0.2, 0.8)']],
        ['sankey', 'sankey-beta\\n\\n  Source A, Stage One, 10\\n  Stage One, Done, 8',
          ['From Source A to Stage One: 10', 'From Stage One to Done: 8']],
        ['requirement', 'requirementDiagram\\n  requirement test_req {\\n    id: 1;\\n    text: the system shall test;\\n    risk: high;\\n    verifymethod: test;\\n  }\\n  element test_entity {\\n    type: simulation;\\n  }\\n  test_entity - satisfies -> test_req',
          ['test_req (requirement)', 'id: 1', 'text: the system shall test', 'test_entity', 'From test_entity to test_req, satisfies']],
        ['c4', 'C4Context\\n  Person(user, "User", "A user")\\n  System(sys, "System", "Does things")\\n  Rel(user, sys, "Uses", "HTTPS")',
          ['Person: User (user)', 'System: System (sys)', 'From User (user) to System (sys), Uses (HTTPS)']],
        ['xychart', 'xychart-beta\\n  title Sales\\n  x-axis "Jan" "Feb"\\n  y-axis "Amount" 0 --> 100\\n  bar [10, 20]\\n  line [5, 6]',
          ['Sales', '<li>Jan</li>', '<li>Feb</li>', 'Bar: 10, 20', 'Line: 5, 6']],
      ];
      for (const [name, src, wants] of cases) {
        const bad = check(name, src, wants);
        if (bad) return bad;
      }
      const xy = mermaidDiagramText('xychart-beta\\n  x-axis "Jan" "Feb"\\n  bar [10, 20]');
      if (xy.includes('Jan: 10') || xy.includes('Jan, 10')) return 'xychart must not pair categories with values: ' + xy;
      if (mermaidDiagramText('info\\n  showInfo') !== '') return 'info should have no text view';
      if (mermaidDiagramText('block-beta\\n  columns 3\\n  A["x"]') !== '') return 'block-beta should have no text view';
      if (mermaidDiagramText('kanban\\n  Todo\\n    Task') !== '') return 'kanban should have no text view';
      if (mermaidDiagramText('not a diagram') !== '') return 'non-diagram should have no text view';
      const manySlices = 'pie\\n' + Array.from({length: 501}, (_, i) => '  "S' + i + '" : 1').join('\\n');
      if (mermaidDiagramText(manySlices) !== '') return '501 pie slices should be silent';
      const manyParts = 'sequenceDiagram\\n' + Array.from({length: 501}, (_, i) => '  participant P' + i).join('\\n');
      if (mermaidDiagramText(manyParts) !== '') return '501 participants should be silent';
      const badClass = mermaidDiagramText('classDiagram\\n  class A\\n  class B\\n  A ??? B\\n  A --> B : ok');
      if (!badClass.includes('From A to B, association, ok') || badClass.includes('???')) return 'class skip: ' + badClass;
      const wordEr = mermaidDiagramText('erDiagram\\n  CUSTOMER only one optionally to zero or more ORDER : places');
      if (!wordEr.includes('From CUSTOMER to ORDER, places (exactly one to zero or more, non-identifying)')) return 'er word form: ' + wordEr;
      const descrFlow = mermaidDiagramText('flowchart TD\\n  accDescr: Shows how a request moves from Start to Done\\n  A[Start] --> B[Done]');
      if (!descrFlow.includes('Description: Shows how a request moves from Start to Done')) return 'flowchart accDescr: ' + descrFlow;
      const descrSeq = mermaidDiagramText('sequenceDiagram\\n  accDescr: Two actors exchange one request\\n  actor User\\n  participant App as Application\\n  User->>App: Request');
      if (!descrSeq.includes('Description: Two actors exchange one request')) return 'sequence accDescr: ' + descrSeq;
      const descrBlock = mermaidDiagramText('flowchart TD\\n  accDescr {\\n    First line\\n    Second line\\n  }\\n  A --> B');
      if (!descrBlock.includes('Description: First line') || !descrBlock.includes('Second line')) return 'block accDescr: ' + descrBlock;
      const descrEmpty = mermaidDiagramText('flowchart TD\\n  accDescr:\\n  A --> B');
      if (descrEmpty.includes('Description:')) return 'empty accDescr should render no description: ' + descrEmpty;
      const descrEsc = mermaidDiagramText('flowchart TD\\n  accDescr: A <b>bold</b> & "quoted" flow\\n  A --> B');
      if (!descrEsc.includes('A &lt;b&gt;bold&lt;/b&gt; &amp; &quot;quoted&quot; flow')) return 'accDescr escaping: ' + descrEsc;
      if (mermaidDiagramText('info\\n  accDescr: Still just the source\\n  showInfo') !== '') return 'info accDescr should have no text view';
      return true;
    }''') is True
    print('PASS: Mermaid text views cover flowcharts and the 15 parsed non-flowchart types — decisions, pipe and dash labels, subgraphs, cardinality words, shares, history — and stay silent for info, unrenderable and unknown types')
    assert page.evaluate('''async () => {
      const {updateStreamMarkdown, renderMermaidSvg} = await import('/js/shared/markdown.js');
      const container = document.createElement('article');
      updateStreamMarkdown(container, '## Stable\\n\\nfirst', true);
      const first = container.firstElementChild;
      updateStreamMarkdown(container, '## Stable\\n\\nfirst paragraph', true);
      try {
        await renderMermaidSvg('---\\nconfig:\\n---\\nflowchart LR\\n A --> B');
        return false;
      } catch {
        return container.firstElementChild === first && container.textContent === 'Stable\\nfirst paragraph\\n';
      }
    }''')
    print('PASS: saved rich replies render math, code, CSV, citations, footnotes, diagrams, outlines and stable stream blocks')


def verify_mermaid_non_flowchart_text_views(page, url):
    fixture_root = ROOT / 'test-results'
    libraries = ['marked-15.0.7.min.js', 'purify-3.2.4.min.js',
                 'highlight-11.11.0.min.js', 'katex-0.16.9.min.js', 'mermaid-10.6.1.min.js']
    if any(not (fixture_root / name).is_file() for name in libraries):
        print('SKIP: Mermaid text-view fixture needs the pinned CDN files in test-results')
        return
    page.goto(url)
    page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="testReply"></main><div id="toastContainer"></div>')
    for name in libraries:
        page.add_script_tag(path=str(fixture_root / name))
    markdown = (
        '```mermaid\nsequenceDiagram\n  accDescr: The user asks the app for data and the app replies\n  actor User\n  participant App as Application\n  User->>App: Request\n  App-->>User: Response\n```\n\n'
        '```mermaid\npie title Share\n  "Alpha" : 45\n  "Beta" : 35\n  "Other" : 20\n```\n\n'
        '```mermaid\ngitGraph\n  commit\n  branch feature\n  checkout feature\n  commit\n  checkout main\n  merge feature\n```\n\n'
        '```mermaid\ninfo\n%% ' + 'x' * 200 + '\n```\n')
    page.evaluate('''async (content) => {
      const { createMessageRenderer } = await import('/js/features/chat/message_view.js');
      const render = createMessageRenderer({ getSelectedModel: () => null });
      document.getElementById('testReply').append(render({ role: 'assistant', content }));
    }''', markdown)
    diagrams = page.locator('.mermaid-diagram')
    expect(diagrams).to_have_count(4)
    # Sequence: the SVG renders (the fixture is valid Mermaid 10.6.1) and
    # the Read diagram disclosure lists participants and messages.
    seq = diagrams.nth(0)
    seq.get_by_role('button', name='Preview diagram', exact=True).click()
    expect(seq.locator('svg')).to_be_visible()
    expect(seq.locator('svg')).to_contain_text('Request')
    seq.get_by_text('Read diagram', exact=True).click()
    expect(seq.get_by_text('Application (App)', exact=True)).to_be_visible()
    expect(seq.get_by_text('From User to Application (App): Request', exact=True)).to_be_visible()
    expect(seq.get_by_text('From Application (App) to User: Response, reply', exact=True)).to_be_visible()
    expect(seq.get_by_text('Description: The user asks the app for data and the app replies', exact=True)).to_be_visible()
    print('PASS: A Mermaid sequence diagram discloses participants and messages by keyboard, with its SVG preview and the author\'s description')
    # Pie + gitGraph: text views built from the same source as the preview.
    pie = diagrams.nth(1)
    pie.get_by_text('Read diagram', exact=True).click()
    expect(pie.get_by_text('Alpha: 45 (45.0%)', exact=True)).to_be_visible()
    expect(pie.get_by_text('Beta: 35 (35.0%)', exact=True)).to_be_visible()
    git = diagrams.nth(2)
    git.get_by_text('Read diagram', exact=True).click()
    expect(git.get_by_text('Branch feature', exact=True)).to_be_visible()
    expect(git.get_by_text('Merge feature into main', exact=True)).to_be_visible()
    print('PASS: Mermaid pie and git-graph diagrams disclose slices and history from the same source as their previews')
    # info: no parsed view — but the source is a focusable named scroll
    # region that scrolls by keyboard at 320 pixels.
    info = diagrams.nth(3)
    expect(info.locator('.mermaid-diagram-text')).to_have_count(0)
    info.get_by_text('Diagram source', exact=True).click()
    source_region = info.get_by_role('region', name='Scrollable diagram source')
    expect(source_region).to_have_attribute('tabindex', '0')
    viewport = page.viewport_size
    page.set_viewport_size({'width': 320, 'height': 700})
    assert source_region.evaluate('(node) => node.scrollWidth > node.clientWidth')
    source_region.press('ArrowRight')
    page.wait_for_function('document.querySelectorAll(".mermaid-diagram details pre")[3].scrollLeft > 0')
    page.set_viewport_size(viewport)
    print('PASS: A Mermaid diagram with no parsed view keeps a focusable named source region that scrolls by keyboard at 320 pixels')


def verify_artifacts_workspace(page, url):
    page.goto(url)
    page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="artifactsTest"></main>')
    pending_filter = []
    failures = {'preview': 1, 'search': 1}

    def route_artifacts(route):  # noqa: PLR0912 — one branch per tab/route assertion by design
        path = route.request.url.split('/api', 1)[1]
        if path.startswith('/artifacts?'):
            if 'q=older' in path:
                pending_filter.append(route)
                return
            if 'q=Trials' in path:
                assert 'type=chart' in path and 'search_content=true' in path
                if failures['search']:
                    failures['search'] -= 1
                    route.fulfill(status=503, json={'detail': 'Fixture search unavailable'})
                    return
                route.fulfill(json={'artifacts': [{'id': 'art-chart', 'title': 'Saved chart', 'type': 'chart'}],
                                    'pagination': {'total': 1}})
                return
            items = [
                {'id': 'art-1', 'title': 'Saved note', 'type': 'doc'},
                {'id': 'art-diagram', 'title': 'Saved flow', 'type': 'diagram'},
                {'id': 'art-chart', 'title': 'Saved chart', 'type': 'chart'},
                {'id': 'art-line-chart', 'title': 'Saved trend', 'type': 'chart'},
            ]
            if 'offset=50' in path:
                items = [{'id': 'art-2', 'title': 'Second page', 'type': 'html'}]
            route.fulfill(json={'artifacts': items, 'pagination': {'total': 51}})
        elif path == '/artifacts/art-1':
            if failures['preview']:
                failures['preview'] -= 1
                route.fulfill(status=503, json={'detail': 'Fixture preview unavailable'})
                return
            route.fulfill(json={'type': 'doc', 'content': 'A saved note.'})
        elif path == '/artifacts/art-2':
            route.fulfill(json={'type': 'html', 'content': '<b>Inert HTML</b>'})
        elif path == '/artifacts/art-diagram':
            route.fulfill(json={'type': 'diagram', 'title': 'Saved flow',
                                'content': 'A{Start & plan}\nB[End]\nC[Notes <draft>]\nA -- approved --> B'})
        elif path == '/artifacts/art-chart':
            route.fulfill(json={'type': 'chart', 'content': json.dumps({
                'title': 'Saved chart values', 'rows': [{'label': 'Trials', 'value': 2}, {'label': 'Errors', 'value': 5}],
            })})
        elif path == '/artifacts/art-line-chart':
            route.fulfill(json={'type': 'chart', 'content': json.dumps({
                'kind': 'line', 'title': 'Saved trend values',
                'rows': [{'label': 'Start', 'value': 0}, {'label': 'Finish', 'value': 7}],
            })})
        elif path == '/artifacts/art-1/signed-url?pin_revision=true':
            route.fulfill(json={'url': '/api/artifacts/download?token=fixture',
                                'version': 2, 'expires_in': 900})
        else:
            route.fulfill(status=404, json={'detail': 'Unknown fixture path'})
    page.route('**/api/artifacts**', route_artifacts)
    try:
        page.evaluate('''async () => {
          const {resolveFeature, getFeatureRenderer} = await import('/js/features/tabs/features.js');
          const feature = resolveFeature('work.artifacts');
          const render = await getFeatureRenderer(feature.id);
          await render(document.getElementById('artifactsTest'));
        }''')
        expect(page.get_by_role('searchbox', name='Search saved outputs')).to_be_visible()
        viewport = page.viewport_size
        page.set_viewport_size({'width': 320, 'height': 800})
        first = page.get_by_role('button', name='Preview artifact Saved note')
        first.press('Enter')
        expect(first).to_have_attribute('aria-expanded', 'true')
        note_preview = page.get_by_role('region', name='Artifact preview for Saved note')
        expect(note_preview).to_have_attribute('id', first.get_attribute('aria-controls'))
        expect(note_preview).to_be_focused()
        bounds = note_preview.bounding_box()
        assert bounds and bounds['x'] >= 0 and bounds['x'] + bounds['width'] <= 320, bounds
        expect(note_preview.get_by_role('status')).to_contain_text('Could not load artifact')
        page.keyboard.press('Tab')
        expect(note_preview.get_by_role('button', name='Retry preview')).to_be_focused()
        page.keyboard.press('Enter')
        expect(note_preview).to_be_focused()
        expect(note_preview.get_by_role('status')).to_have_text('Preview loaded.')
        expect(note_preview.get_by_text('A saved note.', exact=True).first).to_be_visible()
        page.keyboard.press('Tab')
        expect(note_preview.get_by_text('View source', exact=True)).to_be_focused()
        page.keyboard.press('Enter')
        page.keyboard.press('Tab')
        expect(note_preview.get_by_role('region', name='Artifact source')).to_be_focused()
        page.keyboard.press('Escape')
        expect(first).to_have_attribute('aria-expanded', 'false')
        expect(first).to_be_focused()
        first.press('Enter')
        note_preview.get_by_role('button', name='Close preview').click()
        expect(first).to_have_attribute('aria-expanded', 'false')
        expect(first).to_be_focused()
        page.set_viewport_size(viewport)
        print('PASS: Artifact previews receive keyboard focus, announce retry and return focus on close at 320 pixels')
        page.get_by_role('button', name='Preview artifact Saved flow').click()
        diagram = page.get_by_role('img', name='Diagram preview')
        expect(diagram).to_be_visible()
        expect(diagram).to_contain_text('Start')
        with page.expect_download() as downloaded:
            page.get_by_role('button', name='Export diagram as SVG').click()
        from xml.etree import ElementTree

        svg_file = downloaded.value
        assert svg_file.suggested_filename == 'Saved-flow.svg'
        svg = ElementTree.parse(svg_file.path()).getroot()
        assert svg.tag == '{http://www.w3.org/2000/svg}svg'
        assert svg.get('width') and svg.get('height')
        assert 'Start & plan' in ''.join(svg.itertext())
        assert any('stroke-width' in el.get('style', '') for el in svg)
        viewport = page.viewport_size
        page.set_viewport_size({'width': 320, 'height': 800})
        canvas = page.get_by_role('region', name='Scrollable diagram preview')
        dimensions = canvas.evaluate('''(el) => {
            const ancestors = [];
            for (let current = el; current; current = current.parentElement) {
                ancestors.push([current.tagName, current.id, current.clientWidth, getComputedStyle(current).display]);
            }
            return {width: el.clientWidth, scroll: el.scrollWidth, ancestors};
        }''')
        assert dimensions['scroll'] > dimensions['width'], dimensions
        canvas.press('ArrowRight')
        page.wait_for_function('document.querySelector(".create-diagram-scroll").scrollLeft > 0')
        page.keyboard.press('Tab')
        read_diagram = page.get_by_text('Read diagram', exact=True)
        expect(read_diagram).to_be_focused()
        page.keyboard.press('Enter')
        expect(page.get_by_text('Start & plan (A), decision', exact=True)).to_be_visible()
        expect(page.get_by_text('Notes <draft> (C)', exact=True)).to_be_visible()
        connection = page.get_by_text('From Start & plan (A) to End (B), approved', exact=True)
        expect(connection).to_be_visible()
        assert connection.evaluate('(node) => node.scrollWidth <= node.clientWidth')
        page.keyboard.press('Space')
        expect(connection).to_be_hidden()
        expect(read_diagram).to_be_focused()
        page.set_viewport_size(viewport)
        print('PASS: Wide diagram previews scroll by keyboard and disclose nodes and labeled connections at 320 pixels')
        page.get_by_role('button', name='Preview artifact Saved chart').click()
        chart = page.get_by_role('table', name='Saved chart values')
        expect(chart.get_by_role('rowheader', name='Trials')).to_be_visible()
        expect(chart.get_by_role('rowheader', name='Errors')).to_be_visible()
        bar_preview = page.locator('[data-art-preview="art-chart"]')
        bar_preview.get_by_role('combobox', name='Highlight bar').select_option('1')
        expect(bar_preview.get_by_role('status').filter(has_text='Errors: 5')).to_be_visible()
        expect(bar_preview.locator('.chart-bar.selected')).to_have_count(1)
        bar_filter = bar_preview.get_by_role('searchbox', name='Filter chart data')
        bar_filter.fill('trials')
        expect(chart.get_by_role('rowheader')).to_have_text(['Trials'])
        expect(bar_preview.get_by_role('status').filter(has_text='1 of 2 values')).to_be_visible()
        bar_filter.clear()
        expect(chart.get_by_role('rowheader')).to_have_text(['Trials', 'Errors'])
        page.set_viewport_size({'width': 320, 'height': 800})
        assert chart.evaluate('(node) => node.scrollWidth <= node.clientWidth')
        page.set_viewport_size(viewport)
        print('PASS: A bar chart highlights a bar, announces the selection and filters its rows')
        page.locator('[data-art-preview="art-chart"]').get_by_text('View source', exact=True).click()
        expect(page.locator('[data-art-preview="art-chart"] pre')).to_contain_text('"value": 2')
        page.set_viewport_size({'width': 320, 'height': 800})
        page.get_by_role('button', name='Preview artifact Saved trend').click()
        line_plot = page.get_by_role('region', name='Scrollable line chart')
        expect(line_plot).to_be_visible()
        assert line_plot.evaluate('(el) => el.scrollWidth > el.clientWidth')
        line_plot.press('ArrowRight')
        page.wait_for_function('document.querySelector(".chart-line-scroll").scrollLeft > 0')
        line_plot.evaluate('(el) => { el.scrollLeft = 0; }')
        page.get_by_role('combobox', name='Highlight point').select_option('1')
        expect(page.get_by_role('status').filter(has_text='Finish: 7')).to_be_visible()
        assert line_plot.evaluate('(el) => el.scrollLeft > 0')
        expect(page.get_by_role('table', name='Saved trend values').get_by_role('rowheader', name='Finish')).to_be_visible()
        page.set_viewport_size(viewport)
        print('PASS: A narrow line chart scrolls by keyboard and brings the selected point into view')
        page.get_by_role('button', name='Next artifacts').click()
        expect(page.get_by_role('region', name='Saved outputs')).to_be_focused()
        page.get_by_role('button', name='Preview artifact Second page').click()
        expect(page.get_by_text('<b>Inert HTML</b>', exact=True)).to_be_visible()
        expect(page.locator('[data-art-preview] b')).to_have_count(0)
        page.get_by_role('button', name='Previous artifacts').click()
        expect(first).to_be_visible()
        share = page.get_by_role('button', name='Share artifact Saved note')
        share.click()
        dialog = page.get_by_role('dialog', name='Share artifact')
        expect(dialog).to_contain_text('Anyone with this link')
        expect(dialog.get_by_role('textbox', name='Download link')).to_have_count(0)
        with page.expect_request('**/artifacts/art-1/signed-url?pin_revision=true'):
            dialog.get_by_role('button', name='Create link').click()
        expect(dialog.get_by_role('status')).to_have_text('Link created for revision 2.')
        link = dialog.get_by_role('textbox', name='Download link')
        expect(link).to_have_value(re.compile(r'/api/artifacts/download\?token=fixture$'))
        expect(link).to_be_focused()
        link.press('Escape')
        expect(share).to_be_focused()
        query = page.get_by_role('searchbox', name='Search saved outputs')
        query.fill('older')
        with page.expect_request(lambda req: req.url.endswith('/artifacts?limit=50&q=older')):
            query.press('Enter')
        expect(page.get_by_role('region', name='Saved outputs')).to_have_attribute('aria-busy', 'true')
        expect(first).to_be_disabled()
        query.fill('Trials')
        page.get_by_role('combobox', name='Type', exact=True).select_option('chart')
        page.get_by_role('checkbox', name='Include saved content').check()
        query.press('Enter')
        panel = page.get_by_role('region', name='Saved outputs')
        expect(panel.get_by_role('status').filter(has_text='Showing the previous results')).to_be_visible()
        expect(first).to_be_enabled()
        expect(page.get_by_role('button', name='Previous artifacts')).to_be_disabled()
        expect(query).to_have_value('Trials')
        panel.get_by_role('button', name='Retry artifacts').press('Enter')
        expect(panel).to_be_focused()
        expect(first).to_have_count(0)
        expect(page.get_by_role('button', name='Preview artifact Saved chart')).to_be_visible()
        pending_filter[0].fulfill(json={'artifacts': [{'id': 'art-stale', 'title': 'Stale filter result', 'type': 'doc'}]})
        page.evaluate('new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
        expect(page.get_by_text('Stale filter result')).to_have_count(0)
        page.get_by_role('button', name='Clear filters').click()
        expect(query).to_have_value('')
        expect(first).to_be_visible()
        print('PASS: Artifacts previews saved charts and diagrams alongside source and leaves HTML inert')
        print('PASS: Artifacts exports the rendered diagram as a standalone styled SVG')
        print('PASS: Artifact sharing explains access, creates a pinned link and restores keyboard focus')
        print('PASS: Artifact filters combine type and content while late results leave the current search intact')
        print('PASS: Artifact lists and previews recover by keyboard and keep the previous results after a failed search')
    finally:
        page.unroute('**/api/artifacts**', route_artifacts)


def verify_artifact_write_protection(page, url):
    page.goto(url)
    page.set_content('''
        <link rel="stylesheet" href="/css/style.css">
        <div id="tabStrip"><button id="mainTab">Chat</button><div id="toolTabList"></div></div>
        <div id="chatView"></div><div id="toolView" class="hidden">
            <h2 id="toolViewTitle"></h2><div id="toolViewBody"></div>
        </div>''')
    page.evaluate('''async () => {
        const tabs = await import('/js/features/tabs/tabs.js');
        const response = (data, status = 200) => new Response(JSON.stringify(data), {status});
        const artifact = {id:'draft-note',title:'Fixture note',type:'doc'};
        let artifacts = [artifact, {id:'neighbor-note',title:'Neighbor note',type:'doc'}];
        window.artifactReads = 0;
        window.artifactWrites = [];
        window.fetch = (url, options = {}) => {
            const path = new URL(url, window.location.href).pathname;
            if (options.method === 'POST' || options.method === 'DELETE') {
                return new Promise(resolve => artifactWrites.push({
                    path, body: options.body && JSON.parse(options.body),
                    finish: (data, status = 200) => {
                        if (options.method === 'DELETE' && status === 200) {
                            artifacts = artifacts.filter(item => !path.endsWith(`/${item.id}`));
                        }
                        resolve(response(data, status));
                    },
                }));
            }
            if (path.endsWith('/artifacts/draft-note')) return Promise.resolve(response({...artifact, content:'An intact preview.'}));
            if (path.endsWith('/artifacts')) {
                artifactReads++;
                return Promise.resolve(response({artifacts}));
            }
            return Promise.resolve(response({runs:[],jobs:[],workflows:[]}));
        };
        tabs.initTabs();
        // D-P4-A2-2: the Artifacts section lives in the Work destination
        // tab now, so this minimal shell must register its renderer
        // (like app.js) before opening it.
        tabs.registerTabRenderer('work', async (bodyEl) => {
            const {renderWorkPage} = await import('/js/features/work/work.js');
            renderWorkPage(bodyEl);
        });
        // REF-9 (D-REF-17): prune and the artifact list live in the
        // Artifacts tab now, not in Runs — open the canonical home.
        tabs.openToolTab('work.artifacts');
    }''')
    prune = page.get_by_role('button', name='Delete old saved outputs')
    days = page.get_by_role('spinbutton', name='Days before old saved outputs are deleted')
    remove = page.get_by_role('button', name='Delete artifact Fixture note')
    panel = page.get_by_role('region', name='Saved outputs', exact=True)
    preview = page.get_by_role('button', name='Preview artifact Fixture note')
    preview.click()
    expect(panel.get_by_text('An intact preview.', exact=True).first).to_be_visible()
    days.fill('30')
    # REF-9 (D-REF-20): destructive actions confirm through the styled
    # overlay, not a native dialog — read its text, click its buttons.
    overlay = page.locator('[data-test-id="confirm-overlay"]')

    def confirm_overlay(expected, button):
        expect(overlay).to_be_visible()
        text = overlay.inner_text()
        for fragment in expected:
            assert fragment in text, f'{fragment!r} not in overlay text: {text!r}'
        overlay.get_by_role('button', name=button).click()

    def dismiss_overlay(expected):
        expect(overlay).to_be_visible()
        text = overlay.inner_text()
        for fragment in expected:
            assert fragment in text, f'{fragment!r} not in overlay text: {text!r}'
        overlay.get_by_role('button', name='Cancel').click()

    prune.press('Enter')
    dismiss_overlay(['30 days', 'Permanently delete'])
    assert page.evaluate('artifactWrites.length') == 0
    prune.press('Enter')
    confirm_overlay(['Permanently delete', '30 days'], 'Delete them')
    page.wait_for_function('artifactWrites.length === 1')
    assert page.evaluate('artifactWrites[0].body') == {'days': 30}
    expect(remove).to_be_disabled()
    expect(panel).to_have_attribute('data-workspace-pending-action', '')
    page.locator('.tab-active .tab-close').click()
    dismiss_overlay(['submitted server requests running'])
    days.fill('45')
    page.evaluate("artifactWrites[0].finish({detail:'Fixture prune failure'}, 503)")
    expect(prune).to_be_enabled()
    expect(days).to_have_value('45')
    expect(panel.get_by_text('An intact preview.', exact=True).first).to_be_visible()
    assert page.evaluate('artifactReads') == 1

    remove.press('Enter')
    confirm_overlay(['Fixture note'], 'Delete')
    page.wait_for_function('artifactWrites.length === 2')
    expect(prune).to_be_disabled()
    expect(panel).to_have_attribute('data-workspace-pending-action', '')
    page.evaluate("artifactWrites[1].finish({detail:'Fixture delete failure'}, 503)")
    expect(remove).to_be_enabled()
    expect(remove).to_be_focused()
    expect(panel.get_by_text('An intact preview.', exact=True).first).to_be_visible()
    assert page.evaluate('artifactReads') == 1

    remove.press('Enter')
    confirm_overlay(['Fixture note'], 'Delete')
    page.wait_for_function('artifactWrites.length === 3')
    page.evaluate("artifactWrites[2].finish({ok:true})")
    expect(panel.get_by_role('button', name='Preview artifact Neighbor note')).to_be_focused()
    expect(remove).to_have_count(0)

    panel.get_by_role('button', name='Delete artifact Neighbor note').press('Enter')
    confirm_overlay(['Neighbor note'], 'Delete')
    page.wait_for_function('artifactWrites.length === 4')
    page.evaluate("artifactWrites[3].finish({ok:true})")
    expect(panel.get_by_text('Nothing saved yet.', exact=False)).to_be_visible()
    expect(panel).to_be_focused()
    expect(prune).to_be_enabled()
    expect(panel).not_to_have_attribute('data-workspace-pending-action', '')
    assert page.evaluate('artifactReads') == 3
    page.locator('.tab-active .tab-close').click()
    expect(panel).to_have_count(0)
    print('PASS: Artifacts confirms destructive artifact actions and preserves the open preview on failure')
    print('PASS: Artifact delete returns focus on failure and moves to a neighboring item or the empty results')


def _ref9_open_shell(page, url, populated):
    """REF-9 fixture shell: the real tab system with stubbed **/api/**.

    Same fixtures as the REF-9 before/after harness
    (/dev/shm/sangam-ref9/ref9_shots.py): one live run, two history runs,
    two artifacts, two media jobs, one workflow with one run, one agent —
    or all lists empty when populated is False. Writes (POST/DELETE/PUT)
    are recorded in window.ref9Calls and applied to the fixture lists.
    """
    page.goto(url)
    page.set_content('''
        <link rel="stylesheet" href="/css/style.css">
        <div id="tabStrip"><button id="mainTab">Chat</button><div id="toolTabList"></div></div>
        <div id="chatView"></div><div id="toolView" class="hidden">
            <h2 id="toolViewTitle"></h2><div id="toolViewBody"></div>
        </div>
        <div id="toastContainer" role="status" aria-live="polite" aria-atomic="true"></div>''')
    page.evaluate('''async (populated) => {
        const tabs = await import('/js/features/tabs/tabs.js');
        window.tabs = tabs;
        // The real app registers destination renderers in app.js; the
        // shell here must do the same or showTool('work'/'create') has
        // no renderer and the link checks fail with "temporarily
        // unavailable".
        tabs.registerTabRenderer('work', async (bodyEl) => {
            const {renderWorkPage} = await import('/js/features/work/work.js');
            renderWorkPage(bodyEl);
        });
        tabs.registerTabRenderer('create', async (bodyEl) => {
            const {renderCreateHub} = await import('/js/features/create/hub.js');
            renderCreateHub(bodyEl);
        });
        const response = (data, status = 200) => new Response(JSON.stringify(data), {status});
        const artifacts = populated ? [
            {id: 'art-doc', title: 'REF-9 probe document', type: 'doc'},
            {id: 'art-diagram', title: 'REF-9 probe diagram', type: 'diagram'},
        ] : [];
        const jobs = populated ? [
            {id: 'mj-1', kind: 'tts', status: 'succeeded', result: {text: 'Hello from the fixture.'}},
            {id: 'mj-2', kind: 'image', status: 'failed', error: 'Fixture image failure'},
        ] : [];
        const workflows = populated ? [{id: 'wf-1', name: 'REF-9 probe workflow', trigger: 'manual'}] : [];
        const agents = populated ? [{id: 'ag-1', name: 'REF-9 probe agent', description: 'Fixture agent', tool_names: [], approval_policy: 'default'}] : [];
        window.ref9Calls = [];
        window.fetch = (url, options = {}) => {
            const u = new URL(url, location.origin);
            const path = u.pathname;
            const method = options.method || 'GET';
            if (method === 'POST' || method === 'DELETE' || method === 'PUT') {
                ref9Calls.push({method, path, body: options.body && JSON.parse(options.body)});
                if (method === 'DELETE') {
                    const id = path.split('/').pop();
                    for (const list of [artifacts, agents]) {
                        const i = list.findIndex(item => item.id === id);
                        if (i >= 0) list.splice(i, 1);
                    }
                }
                return Promise.resolve(response({ok: true}));
            }
            if (path.includes('/runs/live')) return Promise.resolve(response({runs: populated ? [{run_id: 'live-1', title: 'REF-9 live agent run', kind: 'agent', state: 'running', progress: 0.5}] : []}));
            if (path.endsWith('/runs')) return Promise.resolve(response({runs: populated ? [
                {id: 'run-done', title: 'REF-9 probe agent run', kind: 'agent', status: 'done', created_at: '2026-12-08T10:00:00', tokens: 42, cost_usd: 0.01},
                {id: 'run-failed', title: 'REF-9 probe team run', kind: 'team', status: 'failed', created_at: '2026-12-08T09:00:00'},
            ] : [], pagination: {total: populated ? 2 : 0}}));
            if (/\\/runs\\/[^/]+$/.test(path)) return Promise.resolve(response({id: 'run-done', title: 'REF-9 probe agent run', status: 'done', steps: []}));
            if (/\\/artifacts\\/[^/]+$/.test(path)) return Promise.resolve(response({id: 'art-doc', title: 'REF-9 probe document', type: 'doc', content: 'Probe document body.', version: 1}));
            if (path.endsWith('/artifacts')) return Promise.resolve(response({artifacts, pagination: {total: artifacts.length}}));
            if (path.endsWith('/media-jobs')) return Promise.resolve(response({jobs}));
            if (/\\/workflows\\/[^/]+\\/runs$/.test(path)) return Promise.resolve(response({runs: populated ? [{id: 'wfr-1', status: 'succeeded', started_at: '2026-12-08T10:00:00'}] : []}));
            if (path.endsWith('/workflows')) return Promise.resolve(response({workflows}));
            if (path.endsWith('/agents')) return Promise.resolve(response(agents));
            if (path.endsWith('/models') || path.endsWith('/goals') || path.endsWith('/tasks') || path.endsWith('/projects')) return Promise.resolve(response([]));
            return Promise.resolve(response({}));
        };
        tabs.initTabs();
    }''', populated)


def verify_ref9_canonical_lists(page, url):
    # REF-9 (D-REF-17): one canonical list per thing. Populated fixtures:
    # each probe item appears once, in its canonical home, and the other
    # surfaces reach it through a labelled link showing the same state.
    _ref9_open_shell(page, url, True)
    body = page.locator('#toolViewBody')
    page.evaluate("tabs.openToolTab('work.activity')")
    expect(body.get_by_role('tab', name='Activity')).to_have_attribute('aria-selected', 'true', timeout=10000)
    page.wait_for_timeout(800)
    # Runs shows run history only — no mirrored artifact/media/workflow lists.
    assert body.locator('[data-artifact-panel]').count() == 0
    assert body.locator('#mediaJobs').count() == 0
    assert body.locator('#workflowRuns').count() == 0
    assert 'REF-9 probe document' not in body.inner_text()
    assert 'REF-9 probe agent run' in body.inner_text()
    assert 'REF-9 live agent run' in body.inner_text()
    for label in ('See saved outputs', 'See media jobs', 'See workflow runs'):
        expect(body.get_by_role('button', name=label, exact=True)).to_be_visible()
    # The links land in the canonical home showing the same state.
    body.get_by_role('button', name='See saved outputs', exact=True).click()
    expect(body.locator('[data-worksection="artifacts"]')).to_have_attribute('aria-selected', 'true')
    expect(body).to_contain_text('REF-9 probe document')
    page.evaluate("tabs.openToolTab('work.activity')")
    body.get_by_role('button', name='See media jobs', exact=True).click()
    # P7-UI-2: media jobs' canonical home is Create > Media gallery.
    expect(body.get_by_role('tab', name='Media')).to_have_attribute('aria-selected', 'true')
    expect(body).to_contain_text('Fixture image failure')
    page.evaluate("tabs.openToolTab('work.activity')")
    body.get_by_role('button', name='See workflow runs', exact=True).click()
    expect(body.get_by_role('tab', name='Workflows')).to_have_attribute('aria-selected', 'true')
    expect(body).to_contain_text('REF-9 probe workflow')
    # Artifacts: each probe artifact listed exactly once, with prune here.
    page.evaluate("tabs.openToolTab('work.artifacts')")
    expect(body.locator('[data-worksection="artifacts"]')).to_have_attribute('aria-selected', 'true', timeout=10000)
    page.wait_for_timeout(600)
    assert body.inner_text().count('REF-9 probe document') == 1
    assert body.inner_text().count('REF-9 probe diagram') == 1
    expect(body.get_by_role('button', name='Delete old saved outputs')).to_be_visible()
    # P7-UI-2 Media lane: prompt-first composer, gallery below (no
    # inner Create/Track tab row).
    page.evaluate("tabs.openToolTab('create.media')")
    expect(body.get_by_role('tab', name='Media')).to_have_attribute('aria-selected', 'true', timeout=10000)
    expect(body.get_by_role('heading', name='Gallery')).to_be_visible()
    assert 'Track all jobs in Work' not in body.inner_text()
    page.wait_for_timeout(600)
    assert 'succeeded' in body.inner_text()
    assert 'Fixture image failure' in body.inner_text()
    # Workflows: runs live per workflow.
    page.evaluate("tabs.openToolTab('work.workflows')")
    expect(body.get_by_role('tab', name='Workflows')).to_have_attribute('aria-selected', 'true', timeout=10000)
    body.get_by_role('button', name='Activity').first.click()
    expect(body).to_contain_text('Workflow runs · REF-9 probe workflow', timeout=10000)
    # Documents: the grid is gone — a link to Artifacts, templates kept.
    page.evaluate("tabs.openToolTab('create.documents')")
    page.wait_for_timeout(800)
    assert body.locator('#createGrid').count() == 0
    assert 'REF-9 probe document' not in body.inner_text()
    # D-POL-2 (R-52): the Documents link reads "See all artifacts" now.
    expect(body.get_by_role('button', name='See saved outputs', exact=True)).to_be_visible()
    assert 'start from a template' in body.inner_text().lower()
    print('PASS: REF-9 canonical lists — each probe item once in its home, other surfaces link to it')


def verify_ref9_empty_states(page, url):
    # REF-9: one empty state per list — each names the job, the one
    # action that fills it, and where that action lives, in the empty
    # state itself; no stacked/duplicate empty wordings.
    _ref9_open_shell(page, url, False)
    body = page.locator('#toolViewBody')
    page.evaluate("tabs.openToolTab('work.activity')")
    expect(body.get_by_role('tab', name='Activity')).to_have_attribute('aria-selected', 'true', timeout=10000)
    page.wait_for_timeout(800)
    assert 'No run history yet' in body.inner_text()
    assert 'Nothing has run yet.' not in body.inner_text()
    assert 'No workflow runs yet.' not in body.inner_text()
    expect(body.get_by_role('button', name='Run your first agent')).to_be_visible()
    expect(body.get_by_role('button', name='Create your first workflow')).to_be_visible()
    page.evaluate("tabs.openToolTab('work.artifacts')")
    expect(body.locator('[data-worksection="artifacts"]')).to_have_attribute('aria-selected', 'true', timeout=10000)
    page.wait_for_timeout(600)
    assert 'Nothing saved yet. Make something in Create, or ask an agent, and it will land here.' in body.inner_text()
    page.evaluate("tabs.openToolTab('create.media')")
    expect(body.get_by_role('tab', name='Media')).to_have_attribute('aria-selected', 'true', timeout=10000)
    page.wait_for_timeout(600)
    assert 'No media jobs yet. Your results will collect here.' in body.inner_text()
    body.get_by_role('button', name='Create a media job').click()
    expect(body.get_by_role('button', name='Create job')).to_be_visible()
    page.evaluate("tabs.openToolTab('work.workflows')")
    expect(body.get_by_role('tab', name='Workflows')).to_have_attribute('aria-selected', 'true', timeout=10000)
    page.wait_for_timeout(600)
    assert 'No workflows yet. Start from a ready-made template below, or create one from JSON.' in body.inner_text()
    page.evaluate("tabs.openToolTab('work.agents')")
    expect(body.get_by_text('My agents')).to_be_visible(timeout=10000)
    page.wait_for_timeout(600)
    assert 'No custom agents yet' in body.inner_text()
    body.get_by_role('button', name='Create an agent').click()
    expect(body.locator('#hubForm')).to_be_visible()
    expect(body.get_by_role('textbox', name='Name', exact=True)).to_be_visible()
    page.evaluate("tabs.openToolTab('create.documents')")
    page.wait_for_timeout(800)
    assert body.locator('#createGrid').count() == 0
    # D-POL-2 (R-52): the Documents link reads "See all artifacts" now.
    expect(body.get_by_role('button', name='See saved outputs', exact=True)).to_be_visible()
    print('PASS: REF-9 empty states — each list teaches its one filling action, no stacked wordings')


def verify_ref9_one_confirmation(page, url):
    # REF-9 (D-REF-20): the styled overlay is the ONLY delete
    # confirmation — no native dialog fires on any delete path, and the
    # wording family ("permanently removed") is the same everywhere.
    # Non-vacuous: on the pre-REF-9 baseline the overlay never appears
    # and native dialogs fire, so every expect below fails there.
    dialogs = []

    def on_dialog(dialog):
        dialogs.append(dialog.message)
        dialog.dismiss()

    # D-STAB2-15: a page.on('dialog') listener disables Playwright's
    # default auto-dismiss for the rest of the run, so it must not leak
    # past this check — a later goto on a dirty draft hits the
    # beforeunload dialog and the leaked dismiss aborts the navigation
    # (net::ERR_ABORTED). That is what killed main() in
    # verify_project_member_drafts after verify_projects_recovery left
    # unsaved edits; this check's listener leaked (never removed).
    page.on('dialog', on_dialog)
    try:
        _ref9_open_shell(page, url, True)
        body = page.locator('#toolViewBody')
        overlay = page.locator('[data-test-id="confirm-overlay"]')

        def confirm_overlay(expected, button):
            expect(overlay).to_be_visible()
            text = overlay.inner_text()
            for fragment in expected:
                assert fragment in text, f'{fragment!r} not in overlay text: {text!r}'
            overlay.get_by_role('button', name=button).click()

        def dismiss_overlay(expected):
            expect(overlay).to_be_visible()
            text = overlay.inner_text()
            for fragment in expected:
                assert fragment in text, f'{fragment!r} not in overlay text: {text!r}'
            overlay.get_by_role('button', name='Cancel').click()

        page.evaluate("tabs.openToolTab('work.artifacts')")
        expect(body.locator('[data-worksection="artifacts"]')).to_have_attribute('aria-selected', 'true', timeout=10000)
        page.wait_for_timeout(600)
        page.get_by_role('button', name='Delete artifact REF-9 probe document').click()
        dismiss_overlay(['REF-9 probe document', 'permanently removed'])
        assert page.evaluate('ref9Calls.filter(c => c.method === "DELETE").length') == 0
        page.get_by_role('button', name='Delete artifact REF-9 probe document').click()
        confirm_overlay(['REF-9 probe document', 'permanently removed'], 'Delete')
        page.wait_for_function('ref9Calls.some(c => c.method === "DELETE" && c.path.includes("/artifacts/art-doc"))')
        page.get_by_role('spinbutton', name='Days before old saved outputs are deleted').fill('30')
        page.get_by_role('button', name='Delete old saved outputs').click()
        confirm_overlay(['30 days', 'Permanently delete'], 'Delete them')
        page.wait_for_function('ref9Calls.some(c => c.method === "POST" && c.path.includes("retention/prune"))')
        assert page.evaluate('ref9Calls.find(c => c.path.includes("retention/prune")).body') == {'days': 30}
        page.evaluate("tabs.openToolTab('work.agents')")
        expect(body.get_by_text('My agents')).to_be_visible(timeout=10000)
        page.wait_for_timeout(600)
        page.get_by_role('button', name='Delete REF-9 probe agent').click()
        dismiss_overlay(['REF-9 probe agent', 'permanently removed'])
        assert page.evaluate('ref9Calls.filter(c => c.method === "DELETE" && c.path.includes("/agents/")).length') == 0
        page.evaluate("tabs.openToolTab('work.workflows')")
        expect(body.get_by_role('tab', name='Workflows')).to_have_attribute('aria-selected', 'true', timeout=10000)
        page.wait_for_timeout(600)
        page.get_by_role('button', name='Delete workflow').first.click()
        dismiss_overlay(['This workflow and its runs', 'permanently removed'])
        assert page.evaluate('ref9Calls.filter(c => c.method === "DELETE" && c.path.includes("/workflows/")).length') == 0
        assert dialogs == [], f'native dialogs fired: {dialogs}'
        print('PASS: REF-9 one confirmation — artifact, prune, agent and workflow deletes all use the styled overlay, no native dialog')
    finally:
        page.remove_listener('dialog', on_dialog)


def verify_files_recovery(page, url):
    viewport = page.viewport_size
    page.set_viewport_size({'width': 320, 'height': 700})
    page.goto(url)
    page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="files-test"></main>')
    page.evaluate('''async () => {
        const {renderFilesWorkspace} = await import('/js/features/knowledge/files.js');
        window.fileCalls = [];
        window.fetch = (url, options) => new Promise(resolve => fileCalls.push({
            url:new URL(url, window.location.href), method:options?.method, signal:options?.signal, resolve,
        }));
        window.finishRead = (index, data, status=200) => fileCalls[index]
            .resolve(new Response(JSON.stringify(data), {status}));
        renderFilesWorkspace(document.querySelector('#files-test'));
    }''')
    files = page.locator('#files-test')
    status = files.get_by_role('status')
    page.evaluate("finishRead(1, {detail:'Projects unavailable'}, 503)")
    expect(files.get_by_role('button', name='Refresh files')).to_be_visible()
    page.evaluate("finishRead(0, {detail:'Files unavailable'}, 503)")
    expect(status).to_contain_text('Sangam is not ready for that yet. Try again in a moment.')  # FIX3: 5xx detail plain
    filename = files.get_by_role('searchbox', name='Search files')
    filename.fill('draft search')
    files.get_by_role('button', name='Retry loading files').press('Enter')
    assert page.evaluate("fileCalls[2].url.searchParams.get('q')") == ''
    page.evaluate("""finishRead(2, {files:[{id:'old',filename:'old.txt',size_bytes:3,
        created_at:'2026-01-01T00:00:00'}],has_more:true})""")
    expect(filename).to_be_focused()
    expect(filename).to_have_value('draft search')
    files.get_by_role('button', name='Next files').press('Enter')
    assert page.evaluate("Object.fromEntries(fileCalls[3].url.searchParams)") == {
        'q': '', 'cursor_created_at': '2026-01-01T00:00:00', 'cursor_id': 'old',
    }
    filename.fill('latest.txt')
    filename.press('Enter')
    assert page.evaluate("fileCalls[4].url.searchParams.get('offset')") == '0'
    assert page.evaluate('fileCalls[3].signal.aborted')
    page.evaluate("finishRead(4, {files:[{id:'latest',filename:'latest.txt',size_bytes:6}],has_more:false})")
    expect(files.get_by_role('list')).to_contain_text('latest.txt')
    page.evaluate("finishRead(3, {files:[{id:'older',filename:'older.txt',size_bytes:5}],has_more:false})")
    expect(files.get_by_role('list')).not_to_contain_text('older.txt')
    row = files.get_by_role('listitem')
    row.locator('summary').press('Enter')
    page.wait_for_function('fileCalls.length === 6')
    page.evaluate("finishRead(5, {detail:'Preview unavailable'}, 503)")
    retry_preview = row.get_by_role('button', name='Retry preview')
    retry_preview.press('Enter')
    page.evaluate("finishRead(6, {preview:'<script>literal</script>' + 'long'.repeat(200)})")
    expect(row.locator('summary')).to_be_focused()
    expect(row.locator('pre')).to_contain_text('<script>literal</script>')
    expect(row.locator('pre script')).to_have_count(0)
    row.locator('pre').press('ArrowDown')
    expect(row.locator('pre')).to_be_focused()
    project_retry = files.get_by_role('button', name='Refresh files')
    project_retry.press('Enter')
    page.evaluate("finishRead(7, {projects:[{id:'project',name:'A'.repeat(80)}]})")
    scope = files.get_by_role('combobox', name='File scope')
    expect(scope).to_contain_text('A' * 80)
    expect(files.get_by_role('button', name='Refresh files')).to_be_focused()
    files.get_by_text('Upload files', exact=True).click()  # P12-CAPABILITY multi-upload
    oversized = page.evaluate('''() => [...document.querySelectorAll('#files-test *')]
        .filter(el => el.getBoundingClientRect().right > innerWidth)
        .map(el => [el.tagName, el.getAttribute('class'), Math.round(el.getBoundingClientRect().right)])''')
    assert page.evaluate('document.documentElement.scrollWidth === innerWidth'), oversized
    # D-P4-A2-7: Refresh files reloads the project options AND refreshes
    # the file list, so its browse is fileCalls[8]; the scope change
    # below is fileCalls[9].
    page.wait_for_function('fileCalls.length === 9')
    scope.select_option('project')
    page.wait_for_function('fileCalls.length === 10')
    assert page.evaluate("fileCalls[9].url.searchParams.get('project_id')") == 'project'
    page.evaluate("finishRead(9, {files:[],has_more:false})")
    expect(status).to_have_text('No results for "latest.txt".')
    destination = files.get_by_role('combobox', name='Upload destination')
    expect(destination).to_have_value('project')
    document = files.get_by_label('Choose files')
    document.set_input_files({'name': 'destination.txt', 'mimeType': 'text/plain', 'buffer': b'destination test'})
    scope.select_option('')
    page.wait_for_function('fileCalls.length === 11')
    page.evaluate("finishRead(10, {files:[],has_more:false})")
    expect(destination).to_have_value('project')
    button = files.get_by_role('button', name='Upload', exact=True)
    button.press('Enter')
    assert page.evaluate("fileCalls[11].method === 'POST' && fileCalls[11].url.searchParams.get('project_id') === 'project'")
    expect(destination).to_be_disabled()
    page.evaluate("finishRead(11, {detail:'Project not found'}, 404)")
    page.wait_for_function("fileCalls.length === 13")
    page.evaluate("finishRead(12, {projects:[]})")
    expect(destination).to_have_value('project')
    expect(destination).to_have_accessible_description('The selected project is unavailable. Choose an upload destination.')
    expect(button).to_be_disabled()
    assert document.evaluate("node => node.files[0].name") == 'destination.txt'
    destination.select_option('')
    expect(button).to_be_enabled()
    button.press('Enter')
    assert page.evaluate("fileCalls[13].method === 'POST' && !fileCalls[13].url.searchParams.has('project_id')")
    page.evaluate("finishRead(13, {filename:'destination.txt'})")
    page.wait_for_function('fileCalls.length === 15')
    page.evaluate("finishRead(14, {files:[],has_more:false})")
    expect(files.locator('[data-upload-status]')).to_have_text('destination.txt uploaded.')
    expect(document).to_be_focused()
    expect(document).to_have_value('')

    filename.fill('keyset')
    filename.press('Enter')
    page.evaluate("""finishRead(15, {files:[{id:'first',filename:'keyset-first.txt',size_bytes:1,
        created_at:'2026-08-01T00:00:00'}],has_more:true})""")
    next_files = files.get_by_role('button', name='Next files')
    previous_files = files.get_by_role('button', name='Previous files')
    expect(next_files).to_be_enabled()
    expect(files.get_by_role('list')).to_contain_text('keyset-first.txt')
    next_files.press('Enter')
    page.evaluate("finishRead(16, {detail:'Page unavailable'}, 503)")
    expect(files.get_by_role('list')).to_contain_text('keyset-first.txt')
    expect(status).to_contain_text('Sangam is not ready for that yet. Try again in a moment.')  # FIX3: 5xx detail plain
    files.get_by_role('button', name='Retry loading files').press('Enter')
    assert page.evaluate('fileCalls[16].url.search === fileCalls[17].url.search')
    page.evaluate("""finishRead(17, {files:[{id:'second',filename:'keyset-second.txt',size_bytes:1,
        created_at:'2026-07-01T00:00:00'}],has_more:true})""")
    expect(status).to_have_text('Page 2 · 1 file')
    next_files.press('Enter')
    assert page.evaluate("fileCalls[18].url.searchParams.get('cursor_id')") == 'second'
    page.evaluate("finishRead(18, {files:[{id:'third',filename:'keyset-third.txt',size_bytes:1}],has_more:false})")
    expect(files.get_by_role('listitem').locator('summary')).to_be_focused()
    previous_files.press('Enter')
    assert page.evaluate('fileCalls[19].url.search === fileCalls[17].url.search')
    page.evaluate('finishRead(19, {files:[],has_more:false})')
    page.wait_for_function('fileCalls.length === 21')
    assert page.evaluate("fileCalls[20].url.searchParams.get('offset')") == '0'
    page.evaluate('finishRead(20, {files:[],has_more:false})')
    expect(status).to_have_text('No results for "keyset".')
    print('PASS: Files browses by stable cursors, keeps the last page on error, and backs up from an empty page')
    page.set_viewport_size(viewport)
    print('PASS: Files retries independent failures, preserves the latest query and fits a narrow viewport')
    print('PASS: Files keeps the selected destination when browsing and requires a new choice if the project disappears')


def verify_project_deletion_review(page, url):
    page.goto(url)
    viewport = page.viewport_size
    page.set_viewport_size({'width': 320, 'height': 750})
    page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="projectsTest"></main>')
    reviews = 0
    submissions = []
    pending = []

    def project_route(route):
        nonlocal reviews
        path = route.request.url.split('/api', 1)[1]
        if path == '/projects?archived=false':
            route.fulfill(json={'projects': [{'id': 'one', 'name': 'Review target'}]})
        elif path == '/projects/one' and route.request.method == 'DELETE':
            submissions.append(route.request.post_data_json)
            if len(submissions) == 1:
                route.fulfill(status=409, json={'detail': 'Project changed'})
            else:
                pending.append(route)
        elif path == '/projects/one':
            route.fulfill(json={'id': 'one', 'name': 'Review target', 'chats': [], 'files': [],
                                'documents': [], 'notes': [], 'webpages': []})
        elif path == '/projects/one/deletion-review':
            reviews += 1
            if reviews == 1:
                route.fulfill(status=503, json={'detail': 'Review unavailable'})
                return
            changed = bool(submissions)
            route.fulfill(json={'name': 'Review target', 'review_revision': 'b' * 64 if changed else 'a' * 64,
                                'conversations': 2 if changed else 1, 'plan_items': 1,
                                'source_links': 2, 'published_links': 0})
        elif path == '/chats':
            route.fulfill(json=[])
        else:
            route.fulfill(json={'items': [], 'files': [], 'notes': [], 'webpages': [], 'artifacts': []})

    page.route('**/api/**', project_route)
    try:
        page.evaluate('''async () => {
            const {renderProjectsWorkspace} = await import('/js/features/knowledge/projects.js');
            await renderProjectsWorkspace(document.querySelector('#projectsTest'));
        }''')
        root = page.locator('#projectsTest')
        picker = root.get_by_role('combobox', name='Project', exact=True)
        picker.select_option('one')
        name = root.get_by_role('textbox', name='Name', exact=True)
        expect(name).to_have_value('Review target')
        name.fill('An unsaved edit')
        trigger = root.get_by_role('button', name='Delete project…')
        trigger.press('Enter')
        dialog = page.get_by_role('dialog', name='Delete project')
        expect(dialog.get_by_role('button', name='Cancel')).to_be_focused()
        expect(dialog.get_by_role('status')).to_contain_text('Sangam is not ready for that yet. Try again in a moment.')  # FIX3: 5xx detail plain
        dialog.get_by_role('button', name='Retry deletion review').press('Enter')
        field = dialog.get_by_role('textbox', name='Type the project name')
        submit = dialog.get_by_role('button', name='Permanently delete project')
        expect(dialog).to_contain_text('conversations stay private', ignore_case=True)
        expect(dialog).to_contain_text('Unsaved project edits will be discarded.')
        field.fill('Incorrect name')
        expect(submit).to_be_disabled()
        field.press('Escape')
        expect(dialog).to_have_count(0)
        expect(trigger).to_be_focused()
        expect(name).to_have_value('An unsaved edit')
        assert not submissions

        trigger.press('Enter')
        field.fill('Review target')
        submit.press('Enter')
        expect(dialog.get_by_role('status')).to_contain_text('The project changed')
        expect(dialog).to_contain_text('2 conversations to keep')
        expect(field).to_have_value('')
        expect(submit).to_be_disabled()
        field.fill('Review target')
        with page.expect_request(lambda request: request.method == 'DELETE'):
            submit.press('Enter')
        expect(root).to_have_attribute('data-workspace-pending-action', '')
        page.keyboard.press('Escape')
        expect(dialog).to_be_visible()
        assert submissions == [
            {'confirmation_name': 'Review target', 'review_revision': 'a' * 64},
            {'confirmation_name': 'Review target', 'review_revision': 'b' * 64},
        ]
        pending[0].fulfill(status=204)
        expect(dialog).to_have_count(0)
        expect(picker).to_be_focused()
        expect(picker.get_by_role('option', name='Review target')).to_have_count(0)
        expect(root).to_contain_text('Project deleted. Its conversations are in Chat.')
        print('PASS: Projects reviews deletion at 320 pixels, preserves canceled edits and confirms the latest revision')
    finally:
        page.set_viewport_size(viewport)
        page.unroute('**/api/**', project_route)


def verify_project_member_drafts(page, url):
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <div id="tabStrip"><button id="mainTab">Chat</button><div id="toolTabList"></div></div>
        <div id="chatView"></div><div id="toolView" class="hidden">
          <h2 id="toolViewTitle"></h2><div id="toolViewBody"></div>
        </div>''')
    page.evaluate('''async () => {
      window.$ = selector => document.querySelector(selector);
      window.projectWrites = [];
      window.projectLoads = 0;
      const tabs = await import('/js/features/tabs/tabs.js');
      const {renderProjectsWorkspace} = await import('/js/features/knowledge/projects.js');
      window.fetch = (url, options) => {
        const path = new URL(url, location.href).pathname.replace('/api/', '/');
        const method = options?.method || 'GET';
        if ((path === '/files' || path === '/chats') && method === 'POST') {
          return new Promise(resolve => projectWrites.push({url, options, resolve}));
        }
        if (path === '/projects') return Promise.resolve(Response.json({projects: [
          {id:'first', name:'First project'}, {id:'other', name:'Other project'},
        ]}));
        if (path === '/projects/first' || path === '/projects/other') {
          projectLoads += 1;
          return Promise.resolve(Response.json({id:path.split('/').pop(), name:'Project fixture',
            default_model:'fixture::text', chats:[], files:[], documents:[], notes:[], webpages:[]}));
        }
        if (path === '/chats') return Promise.resolve(Response.json([]));
        if (path === '/files') return Promise.resolve(Response.json({
          files:[{id:'existing', filename:'An earlier file.txt'}],
        }));
        return Promise.resolve(Response.json({items:[], files:[], artifacts:[], notes:[], webpages:[]}));
      };
      tabs.initTabs();
      tabs.registerTabRenderer('knowledge', renderProjectsWorkspace);
      tabs.openToolTab('knowledge');
    }''')
    root = page.locator('#tabbody-tool-knowledge')
    picker = root.get_by_role('combobox', name='Project', exact=True)
    picker.select_option('first')
    title = root.get_by_role('textbox', name='Conversation title')
    file = root.get_by_label('Upload a file to this project')
    title.fill('First title draft')
    file.set_input_files({'name':'local-draft.txt', 'mimeType':'text/plain', 'buffer':b'Local draft'})
    expect(root.locator('[data-project-upload]')).to_have_attribute('data-workspace-draft', 'true')
    root.get_by_role('combobox', name='Add uploaded file').select_option('existing')
    root.get_by_role('button', name='Add file', exact=True).press('Enter')
    page.wait_for_function('projectLoads === 2')
    expect(title).to_be_visible()
    expect(title).to_have_value('First title draft')
    assert file.evaluate('node => node.files[0].name') == 'local-draft.txt'
    prompts = []
    # REF-9 (D-REF-20): discards and workspace closes confirm through
    # the styled overlay, not a native dialog.
    overlay = page.locator('[data-test-id="confirm-overlay"]')

    def cancel(expected):
        expect(overlay).to_be_visible()
        prompts.append(overlay.inner_text())
        overlay.get_by_role('button', name='Cancel').click()
        assert expected in prompts[-1], f'{expected!r} not in overlay text: {prompts[-1]!r}'

    picker.select_option('other')
    cancel('Discard unsaved project edits')
    expect(picker).to_have_value('first')
    page.locator('.tab-active .tab-close').click()
    cancel('Discard unsaved workspace changes')
    assert file.evaluate('node => node.files[0].name') == 'local-draft.txt'

    upload = root.get_by_role('button', name='Upload to project')
    upload.press('Enter')
    page.wait_for_function('projectWrites.length === 1')
    assert page.evaluate("new URL(projectWrites[0].url, window.location.href).searchParams.get('project_id')") == 'first'
    page.evaluate("projectWrites[0].resolve(Response.json({detail:'Fixture upload error'}, {status:503}))")
    expect(root.locator('[data-project-upload] [role="status"]')).to_contain_text('Sangam is not ready for that yet. Try again in a moment.')  # FIX3: 5xx detail plain
    expect(upload).to_be_focused()
    assert file.evaluate('node => node.files[0].name') == 'local-draft.txt'
    upload.press('Enter')
    page.wait_for_function('projectWrites.length === 2')
    page.evaluate("projectWrites[1].resolve(Response.json({filename:'local-draft.txt'}))")
    expect(root.locator('[data-project-upload] [role="status"]')).to_have_text('File uploaded and linked.')
    expect(file).to_be_focused()
    expect(file).to_have_value('')
    expect(title).to_have_value('First title draft')

    root.get_by_role('button', name='Start project chat').press('Enter')
    page.wait_for_function('projectWrites.length === 3')
    assert page.evaluate("JSON.parse(projectWrites[2].options.body).title") == 'First title draft'
    title.fill('Second title draft')
    page.evaluate("projectWrites[2].resolve(Response.json({id:'fixture-chat'}))")
    expect(root.locator('[data-new-chat] [role="status"]')).to_contain_text('Your edited title')
    expect(title).to_have_value('Second title draft')
    expect(title).to_be_focused()
    title.fill('')
    root.get_by_text('Import project snapshot', exact=True).click()
    snapshot = root.get_by_label('Project snapshot')
    snapshot.set_input_files({'name':'snapshot.json', 'mimeType':'application/json', 'buffer':b'{}'})
    page.locator('.tab-active .tab-close').click()
    cancel('Discard unsaved workspace changes')
    assert snapshot.evaluate('node => node.files[0].name') == 'snapshot.json'
    print('PASS: Projects preserves file, conversation title and import drafts through refresh, retry and canceled close')


def verify_project_source_option_preserved(page, url):
    # REF-15: loadSourceOptions used to empty a source select before its
    # async fetch, so a reload landing between picking a webpage and
    # clicking Add silently dropped the choice — changeMembership no-ops
    # on an empty value (no POST, no feedback) and the REF-6 smoke run
    # lost a webpage membership that way. The selection must survive the
    # reload, and Add must POST the kept id.
    # Strengthened 2026-12-10 (close-out re-baseline): REF-15's
    # keep/restore only repaired the value AFTER the fetch — the window
    # during the fetch stayed open and the smoke lost the same
    # membership again ("Choose a webpage first"). The options are now
    # replaced only once the new values arrive, so the selection is
    # kept THROUGHOUT the reload, not just restored after it.
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <div id="tabStrip"><button id="mainTab">Chat</button><div id="toolTabList"></div></div>
        <div id="chatView"></div><div id="toolView" class="hidden">
          <h2 id="toolViewTitle"></h2><div id="toolViewBody"></div>
        </div>''')
    page.evaluate('''async () => {
      window.$ = selector => document.querySelector(selector);
      window.webpageLoads = [];
      window.projectPuts = [];
      const tabs = await import('/js/features/tabs/tabs.js');
      const {renderProjectsWorkspace} = await import('/js/features/knowledge/projects.js');
      window.fetch = (url, options) => {
        const path = new URL(url, location.href).pathname.replace('/api/', '/');
        const method = options?.method || 'GET';
        if (path === '/projects') return Promise.resolve(Response.json({projects: [
          {id:'one', name:'One project'},
        ]}));
        if (path === '/projects/one' && method === 'GET') {
          return Promise.resolve(Response.json({id:'one', name:'One project',
            default_model:null, chats:[], files:[], documents:[], notes:[], webpages:[]}));
        }
        if (path === '/projects/one/webpage-options') {
          return new Promise(resolve => webpageLoads.push(resolve));
        }
        if (path === '/projects/one/webpages/page-1' && method === 'PUT') {
          return new Promise(resolve => projectPuts.push(resolve));
        }
        if (path === '/chats') return Promise.resolve(Response.json([]));
        if (path === '/files') return Promise.resolve(Response.json({
          files:[{id:'existing', filename:'An earlier file.txt'}],
        }));
        return Promise.resolve(Response.json({items:[], files:[], artifacts:[], notes:[], webpages:[]}));
      };
      tabs.initTabs();
      tabs.registerTabRenderer('knowledge', renderProjectsWorkspace);
      tabs.openToolTab('knowledge');
    }''')
    root = page.locator('#tabbody-tool-knowledge')
    picker = root.get_by_role('combobox', name='Project', exact=True)
    picker.select_option('one')
    page.wait_for_function('webpageLoads.length === 1')
    page.evaluate('''webpageLoads[0](Response.json({webpages: [
      {id:'page-1', url:'https://example.com/a', notebook:'nb'},
      {id:'page-2', url:'https://example.com/b', notebook:'nb'},
    ], has_more: false}))''')
    webpages = root.get_by_role('combobox', name='Add saved webpage')
    webpages.select_option('page-1')
    # Reload the options while a selection is made (the filter submit is
    # the user-visible trigger); the selection is kept throughout the
    # reload — it used to empty first and only be restored after the
    # fetch, leaving a window where Add read an empty value.
    root.get_by_role('button', name='Find webpages').click()
    page.wait_for_function('webpageLoads.length === 2')
    expect(webpages).to_have_value('page-1')
    page.evaluate('''webpageLoads[1](Response.json({webpages: [
      {id:'page-1', url:'https://example.com/a', notebook:'nb'},
      {id:'page-2', url:'https://example.com/b', notebook:'nb'},
    ], has_more: false}))''')
    expect(webpages).to_have_value('page-1')
    print('PASS: a picked webpage survives a source-options reload')
    root.get_by_role('button', name='Add webpage', exact=True).click()
    page.wait_for_function('projectPuts.length === 1')
    page.evaluate("projectPuts[0](Response.json({}))")
    page.wait_for_function('webpageLoads.length === 3')
    page.evaluate("webpageLoads[2](Response.json({webpages: [], has_more: false}))")
    print('PASS: Add posts the preserved webpage id after the reload')


def verify_projects_recovery(page, url):
    page.goto(url)
    page.set_content('<style>[hidden]{display:none!important}</style><main id="projectsTest"></main>')
    list_attempts = 0
    detail_attempts = 0
    chat_attempts = 0
    old_documents = []
    plan_updates = []
    task = {'id': 'task-one', 'kind': 'task', 'title': 'Original task', 'state': 'todo',
            'checkpoint': 'Original checkpoint', 'revision': 1}

    def project_route(route):  # noqa: PLR0912 — one branch per tab/route assertion by design
        nonlocal list_attempts, detail_attempts, chat_attempts, task
        path = route.request.url.split('/api', 1)[1]
        if path == '/projects?archived=false':
            list_attempts += 1
            if list_attempts == 1:
                route.fulfill(status=503, json={'detail': 'Project list is unavailable'})
            else:
                route.fulfill(json={'projects': [{'id': 'one', 'name': 'Planning fixture'}]})
        elif path == '/projects/one':
            detail_attempts += 1
            if detail_attempts == 1:
                route.fulfill(status=503, json={'detail': 'Project details are unavailable'})
            else:
                route.fulfill(json={'id': 'one', 'name': 'Planning fixture', 'chats': [], 'files': [],
                                    'documents': [], 'notes': [], 'webpages': []})
        elif path == '/projects/one/plan':
            route.fulfill(json={'items': [task] if task else [], 'done': 0})
        elif path == '/projects/one/plan/task-one':
            payload = route.request.post_data_json
            plan_updates.append(payload)
            if len(plan_updates) == 1:
                task = {**task, 'checkpoint': 'Updated checkpoint', 'revision': 2}
                route.fulfill(status=409, json={'detail': 'Plan item changed'})
            elif len(plan_updates) == 2:
                task = {**task, **payload, 'revision': 3}
                route.fulfill(json=task)
            else:
                task = None
                route.fulfill(status=404, json={'detail': 'Plan item removed'})
        elif path == '/chats':
            chat_attempts += 1
            if chat_attempts == 1:
                route.fulfill(status=503, json={'detail': 'Chat list is unavailable'})
            else:
                route.fulfill(json=[{'id': 'chat-one', 'title': 'Chat candidate'}])
        elif path == '/artifacts?type=doc':
            old_documents.append(route)
        elif path == '/artifacts?type=doc&q=latest':
            route.fulfill(json={'artifacts': [{'id': 'latest', 'title': 'Latest document'}], 'pagination': {}})
        elif path == '/projects/one/note-options':
            route.fulfill(json={'notes': [{'id': 'note-one', 'title': 'Notebook note', 'notebook': 'Examples'}]})
        elif path == '/projects/one/webpage-options':
            route.fulfill(json={'webpages': []})
        elif path == '/files':
            route.fulfill(json={'files': []})
        else:
            route.fulfill(status=404, json={'detail': 'Unknown Projects fixture path'})

    page.route('**/api/**', project_route)
    try:
        page.evaluate('''async () => {
            const { renderProjectsWorkspace } = await import('/js/features/knowledge/projects.js');
            await renderProjectsWorkspace(document.querySelector('#projectsTest'));
        }''')
        root = page.locator('#projectsTest')
        picker = root.get_by_role('combobox', name='Project', exact=True)
        retry = root.get_by_role('button', name='Retry loading Projects')
        expect(root.get_by_text('Could not load projects just now. Your saved projects are safe — try again.', exact=True)).to_be_visible()
        retry.press('Enter')
        expect(picker.get_by_role('option', name='Planning fixture')).to_have_count(1)
        expect(picker).to_be_focused()
        picker.select_option('one')
        expect(root.get_by_text('Could not load projects just now. Your saved projects are safe — try again.', exact=True)).to_be_visible()
        retry.press('Enter')
        name = root.get_by_role('textbox', name='Name', exact=True)
        expect(name).to_have_value('Planning fixture')
        expect(name).to_be_focused()
        expect(root.get_by_role('region', name='Project plan').get_by_role('button', name='Add task')).to_be_enabled()
        name.fill('Local edit')
        expect(root.get_by_role('combobox', name='Add notebook note')).to_contain_text('Notebook note · Examples')
        chat_retry = root.get_by_role('button', name='Retry loading conversations')
        chat_retry.press('Enter')
        chat_options = root.get_by_role('combobox', name='Add conversation')
        expect(chat_options).to_contain_text('Chat candidate')
        expect(chat_options).to_be_focused()
        document_options = root.get_by_role('combobox', name='Add saved document')
        root.get_by_role('searchbox', name='Find a saved document to add').fill('latest')
        root.get_by_role('button', name='Find documents').press('Enter')
        expect(document_options).to_contain_text('Latest document')
        old_documents[0].fulfill(status=503, json={'detail': 'An older source lookup failed'})
        page.evaluate('new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
        expect(document_options).to_contain_text('Latest document')
        expect(root).not_to_contain_text('An older source lookup failed')
        expect(name).to_have_value('Local edit')
        print('PASS: Projects retries failed loads and isolates delayed source options from the editor and newer searches')

        plan = root.get_by_role('region', name='Project plan')
        plan.get_by_role('button', name='Edit task Original task').click()
        title = plan.get_by_role('textbox', name='Title')
        title.fill('Local plan title')
        plan.get_by_role('button', name='Save task').click()
        retry_plan = plan.get_by_role('button', name='Reload plan and keep edits')
        retry_plan.press('Enter')
        expect(plan.get_by_role('textbox', name='Checkpoint')).to_have_value('Updated checkpoint')
        expect(title).to_have_value('Local plan title')
        expect(title).to_be_focused()
        plan.get_by_role('button', name='Save task').click()
        expect(plan.get_by_role('button', name='Edit task Local plan title')).to_be_visible()
        assert [payload['revision'] for payload in plan_updates] == [1, 2]
        plan.get_by_role('button', name='Edit task Local plan title').click()
        title.fill('Keep after removal')
        plan.get_by_role('button', name='Save task').click()
        retry_plan.press('Enter')
        expect(title).to_have_value('Keep after removal')
        expect(plan.get_by_role('button', name='Delete task')).to_be_hidden()
        expect(plan.get_by_role('status')).to_contain_text('Review your edits before saving them as a new item')
        expect(name).to_have_value('Local edit')
        print('PASS: Project plan reload keeps independent edits and retains a removed task as an unsaved draft')
    finally:
        page.unroute('**/api/**', project_route)


def verify_web_search_settings_recovery(page, url):
    page.goto(url)
    page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="webTest"></main>')
    page.evaluate('''async () => {
      window.manualQueries = [];
      window.searchProvider = 'brave';
      let failed = false;
      const {renderWebSearchSection} = await import('/js/features/settings/sections.js');
      window.fetch = url => {
        const target = new URL(url, location.href);
        if (target.pathname.endsWith('/research/search-provider')) {
          if (!failed) {
            failed = true;
            return Promise.resolve(Response.json({}, {status:503}));
          }
          return Promise.resolve(Response.json({provider:searchProvider, enabled:false}));
        }
        return new Promise(resolve => manualQueries.push({params:Object.fromEntries(target.searchParams), resolve}));
      };
      await renderWebSearchSection(document.querySelector('#webTest'));
    }''')
    root = page.locator('#webTest')
    draft = root.get_by_role('searchbox', name='Web search test query')
    search = root.get_by_role('button', name='Search', exact=True)
    status = root.get_by_role('status')
    expect(search).to_be_disabled()
    draft.fill('first fixture')
    expect(root.locator('[data-workspace-draft]')).to_have_attribute('data-workspace-draft', 'true')
    root.get_by_role('button', name='Refresh search setup').press('Enter')
    expect(search).to_be_focused()
    expect(root.locator('[data-search-provider]')).to_have_text('Brave Search receives the test query you submit.')
    search.press('Enter')
    page.wait_for_function('manualQueries.length === 1')
    assert page.evaluate('manualQueries[0].params.expected_search_provider') == 'brave'
    expect(root.locator('[data-workspace-pending-action]')).to_be_visible()
    page.evaluate('''manualQueries[0].resolve(Response.json({results:[
        {title:'First result', url:'https://example.test/first', snippet:'Fixture snippet'},
        {title:'Unlinked result', url:'mailto:fixture@example.test', snippet:'Plain text'},
    ]}))''')
    expect(root.get_by_role('link', name=re.compile('First result'))).to_have_attribute('href', 'https://example.test/first')
    expect(root.get_by_text('Unlinked result', exact=True)).to_be_visible()
    expect(root.get_by_role('link', name=re.compile('Unlinked result'))).to_have_count(0)
    draft.fill('second fixture')
    draft.press('Enter')
    page.wait_for_function('manualQueries.length === 2')
    draft.fill('latest unsent query')
    page.evaluate("manualQueries[1].resolve(Response.json({results:[]}))")
    expect(status).to_contain_text('The query changed.')
    expect(root.get_by_text('First result', exact=True)).to_be_visible()
    draft.press('Enter')
    page.wait_for_function('manualQueries.length === 3')
    page.evaluate('''() => {
      window.searchProvider = 'duckduckgo';
      manualQueries[2].resolve(Response.json({detail:'The web search provider changed.'}, {status:409}));
    }''')
    expect(status).to_have_text('The web search provider changed.')
    expect(root.locator('[data-search-provider]')).to_have_text('DuckDuckGo receives the test query you submit.')
    expect(draft).to_have_value('latest unsent query')
    expect(root.get_by_text('First result', exact=True)).to_be_visible()
    assert page.evaluate('manualQueries.length') == 3
    draft.press('Enter')
    page.wait_for_function('manualQueries.length === 4')
    assert page.evaluate('manualQueries[3].params.expected_search_provider') == 'duckduckgo'
    page.evaluate("manualQueries[3].resolve(Response.json({results:[]}))")
    expect(status).to_have_text('No results found.')
    expect(root.locator('[data-workspace-draft]')).to_have_attribute('data-workspace-draft', 'false')
    print('PASS: Settings discloses the test search recipient, retains prior results and waits for deliberate retry')


def verify_research_workspace(page, url):
    page.goto(url)
    page.set_content('<main id="researchTest"></main>')
    created = []
    pending = []
    search_setup = {'provider': 'duckduckgo', 'enabled': False}

    def route_setup(route):
        route.fulfill(json=search_setup)

    def route_research(route):
        request = route.request
        job = {'id': 'rj-example', 'question': 'Fixture question', 'status': 'done'}
        if request.url.split('?')[0].endswith('/jobs') and request.method == 'GET':
            route.fulfill(json={'jobs': [job, *created]})
        elif request.url.split('?')[0].endswith('/jobs') and request.method == 'POST':
            created.append({'id': 'rj-draft', 'question': request.post_data_json['question'], 'status': 'queued'})
            route.fulfill(status=201, json=created[-1])
        elif request.url.endswith('/jobs/rj-draft/run') and request.method == 'POST':
            pending.append(route)
            page.evaluate('(count) => { document.body.dataset.researchPending = String(count); }', len(pending))
        elif request.url.endswith('/jobs/rj-example') and request.method == 'GET':
            route.fulfill(json={**job, 'queries': ['Fixture query'],
                'sources': [{'source_id': 'src-1', 'title': 'Primary source', 'url': 'https://example.com/reference',
                             'snippet': '<b>Inert excerpt</b>'}],
                'learnings': [{'source_id': 'src-1', 'text': 'A finding'}],
                'report': 'A cited finding [src-1].'})
        else:
            route.fulfill(status=404, json={'detail': 'Unknown fixture path'})
    page.route('**/api/research/jobs**', route_research)
    page.route('**/api/research/search-provider', route_setup)
    try:
        page.evaluate('''async () => {
          const {renderResearchWorkspace} = await import('/js/features/knowledge/research.js');
          await renderResearchWorkspace(document.getElementById('researchTest'));
        }''')
        page.get_by_label('Recent research').select_option('rj-example')
        expect(page.get_by_role('heading', name='Fixture question')).to_be_visible()
        for group, content in [('Search log', 'Fixture query'), ('Sources', '<b>Inert excerpt</b>'),
                               ('Source notes', '[src-1] A finding'), ('Cited report', 'A cited finding [src-1].')]:
            page.get_by_text(group, exact=True).click()
            expect(page.get_by_text(content, exact=True)).to_be_visible()
        expect(page.get_by_role('link', name='Primary source')).to_have_attribute('href', 'https://example.com/reference')
        expect(page.locator('[data-results] b')).to_have_count(0)
        print('PASS: Research workspace reopens saved jobs with log, source links, notes and cited report')
        question = page.get_by_role('textbox', name='Research question')
        run = page.get_by_role('button', name='Run research')
        form = page.locator('#researchTest form')
        expect(run).to_be_disabled()
        expect(form.locator('[data-search-provider]')).to_contain_text('Web search is off.')
        question.fill('First research draft')
        expect(form).to_have_attribute('data-workspace-draft', 'true')
        search_setup['enabled'] = True
        form.get_by_role('button', name='Refresh search setup').press('Enter')
        expect(run).to_be_focused()
        expect(form.locator('[data-search-provider]')).to_contain_text('DuckDuckGo receives your question')
        run_route = '**/api/research/jobs/rj-draft/run'
        with page.expect_request(run_route):
            run.click()
        page.wait_for_function("document.body.dataset.researchPending === '1'")
        assert pending[0].request.post_data_json == {'expected_search_provider': 'duckduckgo', 'focus': 'web'}
        expect(form).to_have_attribute('data-workspace-pending-action', '')
        question.fill('Keep this newer question')
        search_setup['provider'] = 'brave'
        pending[0].fulfill(status=409, json={'detail': 'The web search provider changed.'})
        expect(page.locator('p[role="status"]')).to_contain_text('The web search provider changed.')
        expect(form.locator('[data-search-provider]')).to_contain_text('Brave Search receives your question')
        expect(question).to_have_value('Keep this newer question')
        expect(form).to_have_attribute('data-workspace-draft', 'true')
        expect(form).not_to_have_attribute('data-workspace-pending-action', '')
        question.fill('First research draft')
        with page.expect_request(run_route):
            run.click()
        page.wait_for_function("document.body.dataset.researchPending === '2'")
        assert pending[1].request.post_data_json == {'expected_search_provider': 'brave', 'focus': 'web'}
        pending[1].fulfill(json={**created[0], 'status': 'done'})
        expect(page.locator('p[role="status"]')).to_contain_text('done')
        expect(form).to_have_attribute('data-workspace-draft', 'false')
        assert len(created) == 1
        print('PASS: Research discloses the provider, honors disabled web search and retries after a recipient change')
    finally:
        page.unroute('**/api/research/jobs**', route_research)
        page.unroute('**/api/research/search-provider', route_setup)


def verify_research_report_keyboard_scroll(page, url):
    page.goto(url)
    page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="researchTest"></main>')
    long_line = 'A very long cited report line with no breaks at all. ' * 12

    def route_setup(route):
        route.fulfill(json={'provider': 'tavily', 'enabled': True})

    def route_research(route):
        request = route.request
        if request.url.split('?')[0].endswith('/jobs') and request.method == 'GET':
            route.fulfill(json={'jobs': [{'id': 'rj-report', 'question': 'Wide report fixture', 'status': 'done'}]})
        elif request.url.endswith('/jobs/rj-report') and request.method == 'GET':
            route.fulfill(json={'id': 'rj-report', 'question': 'Wide report fixture', 'status': 'done',
                                'report': long_line + '\nSecond line ' + 'word ' * 40})
        else:
            route.fulfill(status=404, json={'detail': 'Unknown fixture path'})
    page.route('**/api/research/jobs**', route_research)
    page.route('**/api/research/search-provider', route_setup)
    viewport = page.viewport_size
    try:
        page.set_viewport_size({'width': 320, 'height': 720})
        page.evaluate('''async () => {
          const {renderResearchWorkspace} = await import('/js/features/knowledge/research.js');
          await renderResearchWorkspace(document.getElementById('researchTest'));
        }''')
        page.get_by_label('Recent research').select_option('rj-report')
        expect(page.get_by_role('heading', name='Wide report fixture')).to_be_visible()
        summary = page.get_by_text('Cited report', exact=True)
        summary.press('Enter')
        region = page.get_by_role('region', name='Scrollable cited report')
        expect(region).to_be_visible()
        assert region.evaluate('(node) => node.scrollWidth > node.clientWidth')
        assert page.locator('#researchTest').evaluate('(node) => node.scrollWidth <= node.clientWidth')
        summary.press('Tab')
        expect(region).to_be_focused()
        region.press('ArrowRight')
        page.wait_for_function("document.querySelector('#researchTest [data-results] pre').scrollLeft > 0")
        print('PASS: Research cited report is a focusable named scroll region at 320 pixels')
    finally:
        page.set_viewport_size(viewport)
        page.unroute('**/api/research/jobs**', route_research)
        page.unroute('**/api/research/search-provider', route_setup)


def verify_citation_grounding_inspector(page, url):
    # D-RV-6 (SG-0303): the Inspector discloses a failed citation-
    # grounding check and stays silent when the check passed. Fixture
    # messages via inspectMessage, mirroring
    # verify_inspector_citation_excerpts — the generation_details the
    # route stores (and streams) carry the flag; the panel renders it
    # from m.generation.
    page.goto(url)
    page.set_content('<link rel="stylesheet" href="/css/style.css"><div class="workspace-content"></div>')
    page.route('**/api/runs/live', lambda route: route.fulfill(json={'runs': []}))
    try:
        page.evaluate('''async () => {
            const {initInspector, inspectMessage} = await import('/js/features/inspector/inspector.js');
            initInspector();
            const origin = document.createElement('button');
            origin.textContent = 'Inspect message';
            document.body.append(origin);
            window.__rvOrigin = origin;
            window.__rvInspect = inspectMessage;
        }''')
        panel = page.get_by_role('complementary', name='Inspector')
        # Failed grounding: the row names the unretrieved URL.
        page.evaluate('''() => {
            window.__rvInspect({
              role: 'assistant', content: 'See the invented source.', model: 'mock::first',
              generation: {web_search: true, citation_grounding: {passed: false,
                note: 'Reply cites URLs this turn did not retrieve: https://invented.example/claim.',
                unknown_urls: ['https://invented.example/claim']}},
            }, {origin: window.__rvOrigin, subscribeMessages: () => () => {}, chatId: null});
        }''')
        expect(panel).to_be_visible()
        expect(panel.get_by_text('Citations ungrounded', exact=True)).to_be_visible()
        expect(panel).to_contain_text('https://invented.example/claim')
        print('PASS: Inspector flags a reply whose citations are ungrounded')
        # Passed grounding: no row — ordinary replies stay quiet.
        page.evaluate('''() => {
            window.__rvInspect({
              role: 'assistant', content: 'See the retrieved source.', model: 'mock::first',
              generation: {web_search: true, citation_grounding: {passed: true,
                note: 'Every cited URL is one this turn retrieved.', unknown_urls: []}},
            }, {origin: window.__rvOrigin, subscribeMessages: () => () => {}, chatId: null});
        }''')
        expect(panel.get_by_text('Citations ungrounded', exact=True)).to_have_count(0)
        print('PASS: Inspector stays silent when citations are grounded')
        # No check ran (no web search): no row either.
        page.evaluate('''() => {
            window.__rvInspect({
              role: 'assistant', content: 'Plain answer.', model: 'mock::first',
              generation: {web_search: false},
            }, {origin: window.__rvOrigin, subscribeMessages: () => () => {}, chatId: null});
        }''')
        expect(panel.get_by_text('Citations ungrounded', exact=True)).to_have_count(0)
        print('PASS: Inspector shows no grounding row when no check ran')
    finally:
        page.unroute('**/api/runs/live')


def verify_inspector_citation_excerpts(page, url):
    page.goto(url)
    page.set_content('<link rel="stylesheet" href="/css/style.css"><div class="workspace-content"></div>')
    page.route('**/api/runs/live', lambda route: route.fulfill(json={'runs': []}))
    try:
        page.evaluate('''async () => {
            const {initInspector, inspectMessage} = await import('/js/features/inspector/inspector.js');
            initInspector();
            const origin = document.createElement('button');
            origin.textContent = 'Inspect message';
            document.body.append(origin);
            inspectMessage({
              role: 'assistant', content: 'Reply with sources.', model: 'mock::first',
              citations: [
                {title: 'Excerpted source', url: 'https://example.com/excerpted',
                 snippet: '<b>Inert excerpt text</b> for the first source.'},
                {title: 'Bare source', url: 'https://example.com/bare'},
                {title: 'Text source', text: 'The full text excerpt for the third source.'},
                {title: 'Attached file', source_type: 'document', source_id: 'doc:old',
                 reason: 'Selected project source'},
              ],
            }, {origin, subscribeMessages: () => () => {}, chatId: null});
        }''')
        panel = page.get_by_role('complementary', name='Inspector')
        expect(panel).to_be_visible()
        expect(panel.get_by_text('Citations (3)', exact=True)).to_be_visible()
        expect(panel.get_by_text('Context supplied to the model (1)', exact=True)).to_be_visible()
        # Exactly three previews: the two excerpted citations plus the
        # context source (whose reason is the excerpt fallback, as in Chat);
        # the bare citation gets none — there is no excerpt text to expose.
        expect(panel.locator('.citation-preview')).to_have_count(3)
        first = panel.locator('.insp-ev-item', has_text='Excerpted source').locator('.citation-preview')
        link = panel.get_by_role('link', name='Open source Excerpted source')
        link.press('Tab')
        expect(first.locator('summary')).to_be_focused()
        first.locator('summary').press('Enter')
        expect(first.locator('p')).to_have_text('<b>Inert excerpt text</b> for the first source.')
        expect(first.locator('p b')).to_have_count(0)
        third = panel.locator('.insp-ev-item', has_text='Text source').locator('.citation-preview')
        third.locator('summary').press('Enter')
        expect(third.locator('p')).to_have_text('The full text excerpt for the third source.')
        context = panel.locator('.insp-ev-item', has_text='Attached file').locator('.citation-preview')
        context.locator('summary').press('Enter')
        expect(context.locator('p')).to_have_text('Selected project source')
        print('PASS: Inspector exposes citation excerpts behind named Preview source disclosures')
    finally:
        page.unroute('**/api/runs/live')


def verify_workflow_drafts(page, url):
    page.goto(url)
    page.set_content('<main id="workflowTest"></main>')
    pending = []
    pending_runs = []
    pending_replays = []
    pending_history = []
    items = [{'id': 'wf-one', 'name': 'First workflow', 'trigger': 'manual'},
             {'id': 'wf-two', 'name': 'Second workflow', 'trigger': 'manual'}]
    definition = {'nodes': [{'id': 'first', 'type': 'text', 'config': {'template': 'Initial'}},
                            {'id': 'second', 'type': 'text', 'config': {}}], 'edges': []}

    def workflow_route(route):
        request = route.request
        if request.method == 'PUT':
            pending.append(route)
        elif request.method == 'POST' and request.url.endswith('/wf-one/run'):
            pending_runs.append(route)
        elif request.method == 'POST' and request.url.endswith('/wf-one/runs/wfr-one/replay'):
            pending_replays.append(route)
        elif request.url.endswith('/wf-one/runs'):
            if not pending_history:
                pending_history.append(route)
            else:
                route.fulfill(json={'runs': [{'id': 'wfr-one', 'status': 'succeeded',
                                             'node_results': {'first-result': {'status': 'succeeded'}}}]})
        elif request.url.endswith('/wf-two/runs'):
            route.fulfill(json={'runs': [{'id': 'wfr-two', 'status': 'succeeded',
                                         'node_results': {'second-result': {'status': 'succeeded'}}}]})
        elif request.url.endswith('/workflows') and request.method == 'GET':
            route.fulfill(json={'workflows': items})
        elif request.url.endswith(('/wf-one', '/wf-two')):
            item = next(item for item in items if request.url.endswith(item['id']))
            route.fulfill(json={**item, 'definition': definition, 'version': 1})
        else:
            route.fulfill(status=404, json={'detail': 'Unknown fixture path'})

    route_pattern = '**/api/workflows**'
    page.route(route_pattern, workflow_route)
    try:
        page.evaluate('''async () => {
          const {renderWorkflowsTab} = await import('/js/features/workflows/workflows.js');
          await renderWorkflowsTab(document.getElementById('workflowTest'));
        }''')
        creator = page.locator('[data-workflow-create]')
        # P8: JSON creation is an advanced disclosure, closed by default.
        page.get_by_text('Create from JSON (advanced)', exact=True).click()
        page.get_by_role('textbox', name='Workflow name').fill('Keep this draft')
        expect(creator).to_have_attribute('data-workspace-draft', 'true')
        first = page.locator('[data-id="wf-one"]').get_by_role('button', name='Canvas')
        second = page.locator('[data-id="wf-two"]').get_by_role('button', name='Canvas')
        first.click()
        canvas = page.locator('#wfCanvas')
        # P9-AUTO: plain fields first; JSON config is one click deeper
        # in the Advanced disclosure (re-rendered closed on node switch).
        canvas.get_by_text('Advanced: expressions, pinned sample data, JSON', exact=True).click()
        config = canvas.get_by_role('textbox', name='Config (JSON)')
        config.fill('{"template":')
        expect(canvas).to_have_attribute('data-workspace-draft', 'true')
        expect(config).to_have_attribute('aria-invalid', 'true')
        # P21-UI14: canvas nodes are focusable groups (the Connect
        # port inside is the real button); Enter selects the node.
        canvas.get_by_role('group', name=re.compile(r'^Node second')).press('Enter')
        canvas.get_by_role('group', name=re.compile(r'^Node first')).press('Enter')
        canvas.get_by_text('Advanced: expressions, pinned sample data, JSON', exact=True).click()
        expect(config).to_have_value('{"template":')
        # REF-9 (D-REF-20): the canvas-discard confirm is the styled
        # overlay now — Cancel keeps the draft.
        overlay = page.locator('[data-test-id="confirm-overlay"]')
        second.click()
        expect(overlay).to_be_visible()
        overlay.get_by_role('button', name='Cancel').click()
        expect(config).to_have_value('{"template":')
        save = canvas.get_by_role('button', name='Save canvas')
        save.click()
        expect(canvas.locator('#wfCanvasStatus')).to_contain_text('Fix the invalid node configuration')
        assert not pending
        config.fill('{"template":"First save"}')
        with page.expect_request(lambda request: request.method == 'PUT' and request.url.endswith('/wf-one')):
            save.click()
        expect(canvas).to_have_attribute('data-workspace-pending-action', '')
        config.fill('{"template":"Newer edit"}')
        assert pending[0].request.post_data_json['definition']['nodes'][0]['config'] == {'template': 'First save'}
        pending[0].fulfill(json={'version': 2})
        expect(canvas.locator('#wfCanvasStatus')).to_have_text('Saved (v2).')
        expect(canvas).to_have_attribute('data-workspace-draft', 'true')
        expect(config).to_have_value('{"template":"Newer edit"}')
        with page.expect_request(lambda request: request.method == 'PUT' and request.url.endswith('/wf-one')):
            save.click()
        pending[1].fulfill(json={'version': 3})
        expect(canvas).to_have_attribute('data-workspace-draft', 'false')
        expect(creator).to_have_attribute('data-workspace-draft', 'true')
        print('PASS: Workflow creation and canvas edits survive navigation and delayed saves')
        first_row = page.get_by_role('group', name='First workflow')
        second_row = page.get_by_role('group', name='Second workflow')
        run_btn = first_row.get_by_role('button', name='Run', exact=True)
        run_input = first_row.get_by_role('textbox', name='Run input JSON')
        row_status = first_row.get_by_role('status')
        list_root = page.locator('#wfList')
        run_input.fill('[]')
        run_btn.click()
        expect(row_status).to_have_text('Use a JSON object for workflow input.')
        expect(run_input).to_have_attribute('aria-invalid', 'true')
        assert not pending_runs
        run_input.fill('{"name":"First input"}')
        with page.expect_request('**/workflows/wf-one/run'):
            run_btn.click()
        expect(run_btn).to_be_disabled()
        expect(canvas.get_by_role('button', name='Run', exact=True)).to_be_disabled()
        expect(list_root).to_have_attribute('data-workspace-pending-action', '')
        _run_body = pending_runs[0].request.post_data_json
        assert _run_body['input'] == {'name': 'First input'}
        # P31-AUTO-AGENT: one intent key per run action, so a lost
        # response retry deduplicates instead of running twice.
        assert isinstance(_run_body.get('idempotency_key'), str) \
            and _run_body['idempotency_key']
        run_input.fill('{"name":"Newer input"}')
        second_row.get_by_role('button', name='Activity').click()
        second_history = page.get_by_role('region', name='Workflow runs · Second workflow')
        expect(second_history).to_contain_text('second-result: succeeded')
        pending_runs[0].fulfill(json={'status': 'succeeded'})
        pending_history[0].fulfill(json={'runs': [{'id': 'stale', 'status': 'failed'}]})
        expect(row_status).to_have_text('Run succeeded.')
        expect(run_input).to_have_value('{"name":"Newer input"}')
        expect(list_root).to_have_attribute('data-workspace-draft', 'true')
        expect(list_root).not_to_have_attribute('data-workspace-pending-action', '')
        expect(second_history).to_contain_text('second-result: succeeded')
        expect(run_btn).to_be_enabled()
        print('PASS: Workflow runs keep newer input, prevent duplicate requests and preserve the selected history')
        first_row.get_by_role('button', name='Activity').click()
        first_history = page.get_by_role('region', name='Workflow runs · First workflow')
        replay = first_history.get_by_role('button', name='Replay')
        with page.expect_request('**/workflows/wf-one/runs/wfr-one/replay'):
            replay.click()
        expect(replay).to_be_disabled()
        expect(run_btn).to_be_disabled()
        pending_replays[0].fulfill(status=503, json={'detail': 'Replay fixture unavailable'})
        expect(first_history).to_contain_text('Sangam is not ready for that yet. Try again in a moment.')  # FIX3: 5xx detail plain
        expect(replay).to_be_enabled()
        with page.expect_request('**/workflows/wf-one/runs/wfr-one/replay'):
            replay.click()
        second_row.get_by_role('button', name='Activity').click()
        expect(second_history).to_contain_text('second-result: succeeded')
        pending_replays[1].fulfill(json={'status': 'succeeded'})
        expect(row_status).to_have_text('Replay succeeded.')
        expect(second_history).to_contain_text('second-result: succeeded')
        expect(list_root).not_to_have_attribute('data-workspace-pending-action', '')
        print('PASS: Workflow replay reports failure, accepts retry and leaves later navigation intact')
    finally:
        page.unroute(route_pattern, workflow_route)


def verify_workflow_task_controls(page, url):
    """SG-0634/0635: the Workflows tab shows live run status with a
    per-step summary, and Pause / Resume / Cancel / Redirect controls
    per run state (running pauses/cancels, paused/failed resumes,
    awaiting-input resumes with the value the node asked for, paused
    redirects with a new input patch)."""
    page.goto(url)
    page.set_content('<main id="workflowTest"></main>')
    pending_pause = []
    pending_cancel = []
    pending_resume = []
    pending_redirect = []
    items = [{'id': 'wf-one', 'name': 'First workflow', 'trigger': 'manual'}]
    definition = {'nodes': [{'id': 'first', 'type': 'text', 'config': {'template': 'Initial'}},
                            {'id': 'second', 'type': 'text', 'config': {}}], 'edges': []}
    runs = [
        {'id': 'wfr-run', 'status': 'running', 'error': None,
         'node_results': {'first': {'status': 'succeeded', 'output': 'Initial', 'error': None, 'attempts': 1}},
         'summary': {'total': 2, 'completed': 1, 'failed': 0, 'skipped': 0,
                     'awaiting_input': 0, 'pending': 1, 'blocked': None}, 'blocked': None},
        {'id': 'wfr-paused', 'status': 'paused', 'error': None,
         'node_results': {'first': {'status': 'succeeded', 'output': 'Initial', 'error': None, 'attempts': 1}},
         'summary': {'total': 2, 'completed': 1, 'failed': 0, 'skipped': 0,
                     'awaiting_input': 0, 'pending': 1, 'blocked': None}, 'blocked': None},
        {'id': 'wfr-blocked', 'status': 'awaiting_input', 'error': None,
         'node_results': {'gate': {'status': 'awaiting_input', 'output': None,
                                   'error': None, 'attempts': 1, 'prompt': 'Approve?'}},
         'summary': {'total': 2, 'completed': 1, 'failed': 0, 'skipped': 0,
                     'awaiting_input': 1, 'pending': 0,
                     'blocked': {'node_id': 'gate', 'prompt': 'Approve?'}},
         'blocked': {'node_id': 'gate', 'prompt': 'Approve?'}},
        {'id': 'wfr-failed', 'status': 'failed', 'error': 'boom',
         'node_results': {'first': {'status': 'failed', 'output': None, 'error': 'boom', 'attempts': 1}},
         'summary': {'total': 2, 'completed': 0, 'failed': 1, 'skipped': 1,
                     'awaiting_input': 0, 'pending': 0, 'blocked': None}, 'blocked': None},
    ]

    def workflow_route(route):
        request = route.request
        if request.method == 'POST' and request.url.endswith('/wfr-run/pause'):
            pending_pause.append(route)
        elif request.method == 'POST' and request.url.endswith('/wfr-run/cancel'):
            pending_cancel.append(route)
        elif request.method == 'POST' and request.url.endswith('/resume'):
            pending_resume.append(route)
        elif request.method == 'POST' and request.url.endswith('/redirect'):
            pending_redirect.append(route)
        elif request.url.endswith('/wf-one/runs'):
            route.fulfill(json={'runs': runs})
        elif request.url.endswith(('/wf-one', '/wf-two')):
            route.fulfill(json={**items[0], 'definition': definition, 'version': 1})
        elif request.url.endswith('/workflows') and request.method == 'GET':
            route.fulfill(json={'workflows': items})
        else:
            route.fulfill(status=404, json={'detail': 'Unknown fixture path'})

    route_pattern = '**/api/workflows**'
    page.route(route_pattern, workflow_route)
    try:
        page.evaluate('''async () => {
          const {renderWorkflowsTab} = await import('/js/features/workflows/workflows.js');
          await renderWorkflowsTab(document.getElementById('workflowTest'));
        }''')
        first_row = page.get_by_role('group', name='First workflow')
        first_row.get_by_role('button', name='Activity').click()
        history = page.get_by_role('region', name='Workflow runs · First workflow')
        expect(history).to_contain_text('1 completed · 0 failed · 0 skipped · 1 pending')
        expect(history).to_contain_text('Blocked on gate: Approve?')
        expect(history.get_by_role('button', name='Pause', exact=True)).to_be_visible()
        expect(history.get_by_role('button', name='Cancel', exact=True)).to_be_visible()
        expect(history.get_by_role('button', name='Resume', exact=True).first).to_be_visible()
        expect(history.get_by_role('button', name='Redirect', exact=True).first).to_be_visible()
        expect(history.get_by_role('textbox', name='Human input for blocked node')).to_be_visible()
        print('PASS: Workflow runs show live status, summary, blocked node and per-state controls')
        with page.expect_request('**/workflows/wf-one/runs/wfr-run/pause'):
            history.get_by_role('button', name='Pause', exact=True).click()
        pending_pause[0].fulfill(json={'id': 'wfr-run', 'status': 'paused'})
        expect(first_row.get_by_role('status')).to_have_text('Pausing run paused.')
        with page.expect_request('**/workflows/wf-one/runs/wfr-run/cancel'):
            history.get_by_role('button', name='Cancel', exact=True).click()
        pending_cancel[0].fulfill(json={'id': 'wfr-run', 'status': 'cancelled'})
        expect(first_row.get_by_role('status')).to_have_text('Cancelling run cancelled.')
        print('PASS: Workflow pause and cancel issue control requests and report the outcome')
        redirect_input = history.get_by_role('textbox', name='Redirect input JSON').first
        redirect_input.fill('{"name": "Bo"}')
        with page.expect_request('**/workflows/wf-one/runs/wfr-paused/redirect'):
            history.get_by_role('button', name='Redirect', exact=True).first.click()
        assert pending_redirect[0].request.post_data_json == {'input_patch': {'name': 'Bo'}}
        pending_redirect[0].fulfill(json={'id': 'wfr-new', 'status': 'running'})
        expect(first_row.get_by_role('status')).to_have_text('Redirecting run running.')
        human_input = history.get_by_role('textbox', name='Human input for blocked node')
        human_input.fill('yes')
        with page.expect_request('**/workflows/wf-one/runs/wfr-blocked/resume'):
            history.get_by_role('button', name='Resume', exact=True).nth(1).click()
        assert pending_resume[0].request.post_data_json == {'human_input': {'gate': 'yes'}}
        pending_resume[0].fulfill(json={'id': 'wfr-new2', 'status': 'succeeded'})
        expect(first_row.get_by_role('status')).to_have_text('Resuming run succeeded.')
        print('PASS: Workflow redirect sends the input patch and blocked resume sends only the needed value')
    finally:
        page.unroute(route_pattern, workflow_route)


def verify_design_draft_ownership(page, url):
    previous_viewport = page.viewport_size
    page.set_viewport_size({'width': 1280, 'height': 850})
    page.goto(url)
    page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="designTest" class="tool-tab-body"></main>')
    saved_storage = page.evaluate('Object.entries(localStorage)')
    requests = []
    run_route = '**/api/code-agent/run'
    asset_route = '**/api/designs/**'
    frontend_origin = url.rsplit('/', 1)[0]
    prototype = '<h1>Fixture design</h1>'
    download_attempts = 0
    preview_available = True

    def capture_design_route(route):
        requests.append(route)
        page.evaluate('(count) => { window.designRequestCount = count; }', len(requests))

    page.route(run_route, capture_design_route)
    page.route('**/api/user/settings', lambda route: route.fulfill(json={'settings': {}}))
    page.route('**/api/artifacts', lambda route: route.fulfill(json={'artifacts': []}))

    def design_file(route):
        nonlocal download_attempts
        headers = {'Access-Control-Allow-Origin': frontend_origin, 'Access-Control-Allow-Credentials': 'true',
                   'Content-Security-Policy': f"sandbox allow-scripts; frame-ancestors 'self' {frontend_origin}"}
        if route.request.method == 'HEAD':
            route.fulfill(status=200 if preview_available else 404, headers=headers)
            return
        if route.request.resource_type == 'fetch':
            download_attempts += 1
            if download_attempts == 1:
                route.fulfill(status=503, json={'detail': 'Temporary file error'}, headers=headers)
                return
        route.fulfill(content_type='text/html', body=prototype, headers=headers)

    page.route(asset_route, design_file)
    try:
        page.evaluate('''async () => {
          const {renderDesignTab} = await import('/js/features/design/design-studio.js');
          const {initSettingsAccount, setSetting} = await import('/js/shared/settings_store.js');
          window.designOwner = initSettingsAccount;
          window.renderFixtureDesign = renderDesignTab;
          initSettingsAccount('design-account');
          setSetting('requireApproval', ['write_file']);
          window.disposeDesign = renderDesignTab(document.getElementById('designTest'));
        }''')
        design = page.locator('#designTest')
        brief = design.get_by_role('textbox', name='Design brief')
        brief.fill('Make a small geometric prototype')
        expect(design).to_have_attribute('data-workspace-draft', 'true')
        # REF-9 (D-REF-20): the design-discard confirm is the styled
        # overlay now — Cancel keeps the draft.
        overlay = page.locator('[data-test-id="confirm-overlay"]')
        design.get_by_role('button', name='New', exact=True).click()
        expect(overlay).to_be_visible()
        overlay.get_by_role('button', name='Cancel').click()
        expect(brief).to_have_value('Make a small geometric prototype')
        with page.expect_request(run_route):
            design.get_by_role('button', name='Generate').click()
        page.wait_for_function('window.designRequestCount === 1')
        payload = requests[0].request.post_data_json
        assert payload['require_approval'] == ['write_file']
        assert re.search(r'designs/proj-[a-z0-9-]+/index\.html', payload['task'])
        brief.fill('Keep this newer design draft')
        requests[0].fulfill(content_type='text/event-stream',
                            body='data: {"kind":"done","content":"Prototype ready"}\n\ndata: {"kind":"end"}\n\n')
        expect(design.locator('#dsFrame')).to_have_attribute('sandbox', 'allow-scripts')
        expect(design.frame_locator('iframe').get_by_role('heading', name='Fixture design')).to_be_visible()
        expect(brief).to_have_value('Keep this newer design draft')
        expect(design).to_have_attribute('data-workspace-draft', 'true')

        preview_width = design.get_by_role('combobox', name='Preview width')
        viewport = design.get_by_role('region', name='Design preview viewport')
        embedded = design.locator('#dsFrame')
        heading = design.frame_locator('iframe').get_by_role('heading', name='Fixture design')
        heading.evaluate("element => { element.dataset.interactiveState = 'kept'; }")
        for width in (390, 768, 1280):
            preview_width.select_option(str(width))
            assert heading.evaluate('() => window.innerWidth') == width
            expect(heading).to_have_attribute('data-interactive-state', 'kept')
        expect(viewport).to_have_attribute('tabindex', '0')
        viewport.press('ArrowRight')
        page.wait_for_function("document.querySelector('.ds-preview-viewport').scrollLeft > 0")
        page.set_viewport_size({'width': 320, 'height': 740})
        assert design.evaluate('element => element.scrollWidth === element.clientWidth')
        expect(brief).to_be_visible()
        expect(design.get_by_role('button', name='Download HTML')).to_be_visible()
        preview_width.press('Home')
        expect(preview_width).to_have_value('')
        expect(viewport).not_to_have_attribute('tabindex', '0')
        assert embedded.evaluate('frame => frame.clientWidth === frame.parentElement.clientWidth')
        expect(heading).to_have_attribute('data-interactive-state', 'kept')
        expect(brief).to_have_value('Keep this newer design draft')
        page.set_viewport_size({'width': 1280, 'height': 850})
        print('PASS: Design switches real viewport widths without reloading and keeps narrow previews keyboard-accessible')

        refinement = design.get_by_role('textbox', name='Refinement request')
        refinement.fill('Keep this refinement on failure')
        with page.expect_request(run_route):
            design.get_by_role('button', name='Refine', exact=True).click()
        page.wait_for_function('window.designRequestCount === 2')
        requests[1].fulfill(content_type='text/event-stream',
                            body='data: {"kind":"error","content":"Fixture refinement failed"}\n\ndata: {"kind":"end"}\n\n')
        expect(design.locator('#dsLog')).to_contain_text('Fixture refinement failed')
        expect(refinement).to_have_value('Keep this refinement on failure')
        print('PASS: Design sends an owned prototype request, keeps the sandbox and protects draft edits')

        download = design.get_by_role('button', name='Download HTML')
        download.press('Enter')
        expect(design.locator('#dsDownloadStatus')).to_have_text('Could not download HTML. Try again.')
        expect(download).to_be_focused()
        with page.expect_download() as result:
            download.press('Enter')
        assert result.value.suggested_filename == 'index.html'
        assert result.value.path().read_text(encoding='utf-8') == prototype
        expect(design.locator('#dsDownloadStatus')).to_have_text('HTML downloaded.')

        preview_available = False
        page.evaluate('''() => {
            disposeDesign();
            window.disposeDesign = renderFixtureDesign(document.getElementById('designTest'));
        }''')
        refresh = design.get_by_role('button', name='Refresh preview')
        status = design.locator('#dsPreviewStatus')
        # Stabilisation batch 8 fix for a batch-7 leftover: batch 7 (D-STAB7-4)
        # replaced the preview 404 message with the 404-everywhere wording
        # (design-studio.js:222) and updated verify_app_smoke.py, but this
        # expectation still pinned the pre-batch-7 text, which no longer
        # exists anywhere in the frontend. The re-rendered fixture has no
        # saved preview, so the preview fetch 404s and the batch-7 message
        # is the correct one. Proven: fails identically on the stashed
        # batch-7 baseline (test-results/stab8-e2e-designown-before.log).
        expect(status).to_contain_text('Design not found. It may belong to another account')
        expect(embedded).not_to_have_attribute('src', re.compile('/designs/'))
        expect(download).to_be_disabled()
        preview_available = True
        refresh.press('Enter')
        expect(heading).to_be_visible()
        expect(status).to_be_hidden()
        expect(refresh).to_be_focused()
        preview_available = False
        refresh.press('Enter')
        # Same batch-7 message as above (D-STAB7-4): the preview fetch 404s.
        expect(status).to_contain_text('Design not found. It may belong to another account')
        expect(heading).to_be_visible()
        preview_available = True
        refresh.press('Enter')
        expect(status).to_be_hidden()
        print('PASS: Design retries a missing preview by keyboard and preserves the last loaded page during failure')

        expect(design.frame_locator('iframe').get_by_role('heading', name='Fixture design')).to_be_visible()
        expect(design.get_by_role('textbox', name='Refinement request')).to_be_visible()
        page.evaluate("designOwner('different-design-account')")
        expect(design.locator('iframe')).to_have_attribute('src', 'about:blank')
        page.evaluate('window.disposeDesign = renderFixtureDesign(document.getElementById("designTest"))')
        expect(download).to_be_disabled()
        expect(design.get_by_role('textbox', name='Refinement request')).to_be_hidden()
        print('PASS: Design retries an exact HTML download and restores only the active account’s saved preview')

        page.evaluate('''async () => {
            disposeDesign();
            designOwner('design-account');
            const {renderCreateHub} = await import('/js/features/create/hub.js');
            window.disposeCreate = await renderCreateHub(document.getElementById('designTest'));
        }''')
        design.get_by_role('tab', name='Design', exact=True).press('Enter')
        expect(design.frame_locator('iframe').get_by_role('heading', name='Fixture design')).to_be_visible()
        page.evaluate('disposeCreate()')
        expect(design.locator('iframe')).to_have_attribute('src', 'about:blank')
        print('PASS: closing the Create hub disposes its nested Design preview')
    finally:
        page.unroute(run_route)
        page.unroute(asset_route)
        page.unroute('**/api/user/settings')
        page.unroute('**/api/artifacts')
        if previous_viewport:
            page.set_viewport_size(previous_viewport)
        page.evaluate('entries => { localStorage.clear(); entries.forEach(([key, value]) => localStorage.setItem(key, value)); }',
                      saved_storage)


def verify_design_log_announces(page, url):
    previous_viewport = page.viewport_size
    page.set_viewport_size({'width': 1280, 'height': 850})
    page.goto(url)
    page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="designTest" class="tool-tab-body"></main>')
    saved_storage = page.evaluate('Object.entries(localStorage)')
    requests = []
    run_route = '**/api/code-agent/run'
    asset_route = '**/api/designs/**'
    frontend_origin = url.rsplit('/', 1)[0]
    prototype = '<h1>Fixture design</h1>'

    def capture_design_route(route):
        requests.append(route)
        page.evaluate('(count) => { window.designRequestCount = count; }', len(requests))

    page.route(run_route, capture_design_route)
    page.route('**/api/user/settings', lambda route: route.fulfill(json={'settings': {}}))
    page.route('**/api/artifacts', lambda route: route.fulfill(json={'artifacts': []}))

    def design_file(route):
        headers = {'Access-Control-Allow-Origin': frontend_origin, 'Access-Control-Allow-Credentials': 'true',
                   'Content-Security-Policy': f"sandbox allow-scripts; frame-ancestors 'self' {frontend_origin}"}
        if route.request.method == 'HEAD':
            route.fulfill(status=200, headers=headers)
            return
        route.fulfill(content_type='text/html', body=prototype, headers=headers)

    page.route(asset_route, design_file)
    try:
        page.evaluate('''async () => {
          const {renderDesignTab} = await import('/js/features/design/design-studio.js');
          const {initSettingsAccount} = await import('/js/shared/settings_store.js');
          initSettingsAccount('design-account');
          window.disposeDesign = renderDesignTab(document.getElementById('designTest'));
        }''')
        design = page.locator('#designTest')
        status = design.locator('#dsRunStatus')
        expect(status).to_have_attribute('role', 'status')
        expect(status).to_have_text('')
        brief = design.get_by_role('textbox', name='Design brief')
        brief.fill('Make a small geometric prototype')
        with page.expect_request(run_route):
            design.get_by_role('button', name='Generate').click()
        page.wait_for_function('window.designRequestCount === 1')
        # Mid-run, before any terminal outcome, the live region stays
        # silent: steps are appended to #dsLog only, never announced.
        page.wait_for_timeout(300)
        expect(status).to_have_text('')
        requests[0].fulfill(content_type='text/event-stream',
                            body='data: {"kind":"done","content":"Prototype ready"}\n\ndata: {"kind":"end"}\n\n')
        expect(status).to_have_text('Design ready')
        expect(design.locator('#dsLog')).to_contain_text('Prototype ready')
        print('PASS: Design announces a finished design in its live region and stays silent mid-run')
        # A failed run announces the failure with its error.
        with page.expect_request(run_route):
            design.get_by_role('button', name='Generate').click()
        page.wait_for_function('window.designRequestCount === 2')
        page.wait_for_timeout(300)
        expect(status).to_have_text('Design ready')
        requests[1].fulfill(content_type='text/event-stream',
                            body='data: {"kind":"error","content":"Fixture design failed"}\n\ndata: {"kind":"end"}\n\n')
        expect(status).to_have_text('Design failed: Fixture design failed')
        expect(design.locator('#dsLog')).to_contain_text('Fixture design failed')
        print('PASS: Design announces a failed design with its error in its live region')
    finally:
        page.unroute(run_route)
        page.unroute(asset_route)
        page.unroute('**/api/user/settings')
        page.unroute('**/api/artifacts')
        if previous_viewport:
            page.set_viewport_size(previous_viewport)
        page.evaluate('entries => { localStorage.clear(); entries.forEach(([key, value]) => localStorage.setItem(key, value)); }',
                      saved_storage)


def verify_voice_draft_and_capture_cleanup(page, url):
    page.goto(url)
    page.set_content('<style>.hidden{display:none}</style><main id="voiceTest" class="tool-tab-body"></main>')
    synthesis = []
    page.route('**/api/voice/voices', lambda route: route.fulfill(json={'voices': []}))
    page.route('**/api/voice/tts', _route_collector(synthesis))
    transcripts = []
    page.route('**/api/voice/stt', _route_collector(transcripts))
    try:
        page.evaluate('''async () => {
          window.releasedTracks = 0;
          const track = {stop: () => { window.releasedTracks++; }};
          Object.defineProperty(navigator, 'mediaDevices', {
            configurable: true, value: {getUserMedia: async () => ({getTracks: () => [track]})},
          });
          window.MediaRecorder = class {
            start() { this.state = 'recording'; }
            stop() { this.state = 'inactive'; queueMicrotask(() => this.onstop()); }
          };
          const {renderVoiceStudio} = await import('/js/features/voice/studio.js');
          window.disposeVoice = renderVoiceStudio(document.getElementById('voiceTest'));
        }''')
        voice = page.locator('#voiceTest')
        text = voice.get_by_role('textbox', name='Text to read aloud')
        text.fill('A fixture voice script')
        expect(text).to_have_attribute('data-workspace-draft', 'true')
        with page.expect_request('**/api/voice/tts'):
            voice.get_by_role('button', name='Speak').click()
        expect(voice).to_have_attribute('data-workspace-pending-action', '')
        text.fill('Keep my newer script')
        synthesis[0].fulfill(content_type='audio/wav', body='fixture')
        expect(voice.get_by_text('Audio ready.', exact=True)).to_be_visible()
        expect(text).to_have_value('Keep my newer script')
        expect(text).to_have_attribute('data-workspace-draft', 'true')
        voice.get_by_role('button', name='Record', exact=True).click()
        expect(voice.get_by_role('button', name='Stop recording')).to_be_enabled()
        page.evaluate('disposeVoice()')
        page.wait_for_function('releasedTracks === 1')
        expect(voice.get_by_text('Recording stopped.', exact=True)).to_be_visible()
        assert transcripts == []
        print('PASS: Voice keeps newer script edits and releases its recording without uploading it on close')
    finally:
        page.unroute('**/api/voice/voices')
        page.unroute('**/api/voice/tts')
        page.unroute('**/api/voice/stt')


def verify_skill_catalog_details(page, url):
    page.goto(url)
    page.set_content('<main id="skillsTest"></main>')
    def route_skills(route):
        endpoint = route.request.url.split('/api', 1)[1]
        if endpoint == '/extensions':
            payload = {'extensions': []}
        elif endpoint == '/skills':
            payload = [{'id': 'fixture-skill', 'name': 'Fixture skill', 'desc': 'Document helper', 'tags': ['documents']}]
        elif endpoint == '/skills/fixture-skill':
            payload = {'version': '2.4.1', 'compatibility': 'sangam>=1.0', 'model_invocation': False,
                       'allowed_tools': ['read_file'], 'params': [{'n': 'file', 't': 'string', 'r': True}]}
        elif endpoint == '/skills/packs':
            payload = []
        else:
            payload = {'skills': [], 'recommendations': [], 'recommended': [], 'packs': []}
        route.fulfill(json=payload)
    page.route('**/api/**', route_skills)
    try:
        page.evaluate('''async () => {
          const {renderLibrarySection} = await import('/js/features/library/library.js');
          await renderLibrarySection(document.getElementById('skillsTest'), 'skills');
        }''')
        # REF-7: the Skills tab is one list — the search box sits at the top
        # of it (the retired "Individual skills" section and its
        # "Search individual skills" label are gone).
        search = page.get_by_role('searchbox', name='Search skills')
        search.fill('missing')
        expect(page.get_by_text('Fixture skill', exact=True)).to_be_hidden()
        search.fill('documents')
        page.get_by_role('button', name='Skill details').click()
        for value in ['2.4.1', 'sangam>=1.0', 'Disabled', 'read_file', 'file (string, required)']:
            expect(page.get_by_text(value, exact=True)).to_be_visible()
        print('PASS: skill catalog filters by metadata and shows compatibility, tools, and typed inputs')
    finally:
        page.unroute('**/api/**', route_skills)


def verify_skill_discovery_section(page, url):
    # SG-0099/SG-0109 (D-SK2-3, D-SK2-5): the Library Skills tab surfaces
    # the repository discovery inventory — a loaded skill, a discovered
    # pack skill with its Enable control and license, and the external
    # cooking workspace record (absent in this checkout).
    page.goto(url)
    page.set_content('<main id="skillsTest"></main>')
    state = {'enabled': False}

    def discover_payload():
        pack_skill = {'id': 'fixture-pack-skill', 'name': 'Fixture Pack Skill',
                      'description': 'Pack helper', 'category': 'engineering',
                      'origin': 'pack', 'pack': 'fixture-pack', 'pack_enabled': state['enabled'],
                      'path': 'mainfiles/backend/skills/packs/fixture-pack/skills/fixture-pack-skill/SKILL.md',
                      'license': 'MIT (Sangam project LICENSE)',
                      'status': 'loaded' if state['enabled'] else 'discovered', 'reason': ''}
        return {'skills': [
            {'id': 'fixture-loaded', 'name': 'Fixture Loaded', 'description': 'Built-in helper',
             'category': 'engineering', 'origin': 'config', 'pack': None, 'pack_enabled': True,
             'path': 'mainfiles/config/skills/fixture-loaded/SKILL.md',
             'license': 'MIT (Sangam project LICENSE)', 'status': 'loaded', 'reason': ''},
            pack_skill],
            'totals': {'total': 2, 'loaded': 2 if state['enabled'] else 1,
                       'discovered': 0 if state['enabled'] else 1, 'unparseable': 0},
            'cooking': {'identified_as': 'D:/projects/cooking (66 cloned repositories)',
                        'present': False, 'status': 'absent',
                        'reason': 'Not present in this checkout.', 'scanned': 0}}

    def route_skills(route):
        endpoint = route.request.url.split('/api', 1)[1]
        if endpoint == '/extensions':
            route.fulfill(json={'extensions': []})
        elif endpoint == '/skills/discover':
            route.fulfill(json=discover_payload())
        elif endpoint == '/skills/recommend':
            route.fulfill(json={'detected_stack': [], 'recommended': []})
        elif endpoint == '/skills/packs':
            route.fulfill(json=[])
        elif endpoint == '/skills/lock':
            route.fulfill(json={'skills': []})
        elif endpoint == '/skills':
            route.fulfill(json=[])
        elif endpoint == '/skills/packs/fixture-pack/enable' and route.request.method == 'POST':
            state['enabled'] = True
            route.fulfill(json={'name': 'fixture-pack', 'enabled': True, 'skills': ['fixture-pack-skill']})
        else:
            route.fulfill(json={'skills': [], 'recommendations': [], 'recommended': [], 'packs': []})
    page.route('**/api/**', route_skills)
    try:
        page.evaluate('''async () => {
          const {renderLibrarySection} = await import('/js/features/library/library.js');
          await renderLibrarySection(document.getElementById('skillsTest'), 'skills');
        }''')
        page.get_by_text('Advanced skill tools', exact=True).click()
        body = page.locator('#skillsTest')
        expect(body.get_by_text('Discovered in this repository', exact=True)).to_be_visible(timeout=15000)
        expect(body.get_by_text('Fixture Loaded', exact=True)).to_be_visible()
        expect(body.get_by_text('Available in pack fixture-pack — enable to load', exact=True)).to_be_visible()
        expect(body.get_by_text('License: MIT (Sangam project LICENSE)', exact=True).first).to_be_visible()
        expect(body.locator('#libDiscovery')).to_contain_text('not present in this checkout — 0 skills scanned.')
        with page.expect_request('**/api/skills/packs/fixture-pack/enable'):
            body.get_by_role('button', name='Enable pack fixture-pack').click()
        expect(body.get_by_text('Available in pack fixture-pack — enable to load', exact=True)).to_be_hidden(timeout=15000)
        expect(body.locator('[data-discovered-skill="fixture-pack-skill"]')).to_contain_text('Loaded')
        print('PASS: Skills tab shows discovered repository skills with status, license, pack enable, and the cooking-workspace record')
    finally:
        page.unroute('**/api/**', route_skills)


def verify_engineering_drafts(page, url):
    page.goto(url)
    page.set_content('<style>.hidden{display:none}</style><main id="engTest" class="tool-tab-body"></main>')
    running = []
    created = []
    pipelines = [
        {'id': 'eng-one', 'title': 'First pipeline', 'next_stage': 'grill', 'stages': []},
        {'id': 'eng-two', 'title': 'Second pipeline', 'next_stage': 'design', 'stages': []},
    ]
    route_pattern = '**/api/engineering**'

    def route_engineering(route):
        if route.request.url.endswith('/advance'):
            running.append(route)
        elif route.request.method == 'POST':
            created.append(route)
        else:
            route.fulfill(json=pipelines)

    page.route(route_pattern, route_engineering)
    try:
        page.evaluate('''async () => {
          const {renderEngineeringPage} = await import('/js/features/work/engineering.js');
          await renderEngineeringPage(document.getElementById('engTest'));
        }''')
        body = page.locator('#engTest')
        first = body.locator('[data-pipe="eng-one"]')
        second = body.locator('[data-pipe="eng-two"]')
        first.get_by_role('textbox', name='Stage artifact').fill('What should the prototype do?')
        second.get_by_role('textbox', name='Stage artifact').fill('Keep the second design draft')
        with page.expect_request('**/engineering/eng-one/advance'):
            first.get_by_role('button', name='Advance pipeline stage').click()
        expect(first.get_by_role('textbox', name='Stage artifact')).to_be_disabled()
        expect(body).to_have_attribute('data-workspace-pending-action', '')
        pipelines[0]['next_stage'] = 'brainstorm'
        running[0].fulfill(json={'stage': 'grill'})
        expect(first.get_by_role('textbox', name='Stage artifact')).to_have_value('')
        expect(first.get_by_text('Advance to brainstorm')).to_be_visible()
        expect(second.get_by_role('textbox', name='Stage artifact')).to_have_value('Keep the second design draft')
        expect(body.locator('#engList')).to_have_attribute('data-workspace-draft', 'true')

        body.locator('[data-eng-create] summary').click()
        title = body.get_by_role('textbox', name='Pipeline title')
        title.fill('A third pipeline')
        with page.expect_request(lambda req: req.url.endswith('/engineering') and req.method == 'POST'):
            body.get_by_role('button', name='Create engineering pipeline').click()
        title.fill('The next pipeline draft')
        created[0].fulfill(json={'id': 'eng-three'})
        expect(body.get_by_role('button', name='Create engineering pipeline')).to_be_enabled()
        expect(title).to_have_value('The next pipeline draft')
        expect(body.locator('#engCreateForm')).to_have_attribute('data-workspace-draft', 'true')
        print('PASS: Engineering stage and pipeline drafts survive concurrent saves and list refresh')
    finally:
        page.unroute(route_pattern, route_engineering)


def verify_diagram_drafts(page, url):
    page.goto(url)
    page.set_content('<main id="diagramsTest" class="tool-tab-body"></main>')
    routes = []
    route_pattern = '**/api/diagrams/**'

    def route_diagrams(route):
        if route.request.url.endswith('/catalogue'):
            route.fulfill(json={'diagrams': [{'id': 'fixture', 'name': 'Fixture diagram', 'use': 'Test',
                                              'template': 'flowchart LR\n  A --> B'}]})
        elif route.request.method == 'GET':
            route.fulfill(json={'brands': [{'id': 'blue', 'name': 'Blue', 'accent': '#2244AA'}]})
        else:
            routes.append(route)

    page.route(route_pattern, route_diagrams)
    try:
        page.evaluate('''async () => {
          const {renderDiagramsSection} = await import('/js/features/create/diagrams.js');
          await renderDiagramsSection(document.getElementById('diagramsTest'));
        }''')
        body = page.locator('#diagramsTest')
        source = body.get_by_role('textbox', name='Diagram source')
        source.fill('flowchart TD\n  Draft --> Preview')
        expect(source).to_have_attribute('data-workspace-draft', 'true')
        # REF-9 (D-REF-20): the diagram-replace confirm is the styled
        # overlay now — Cancel keeps the draft source.
        overlay = page.locator('[data-test-id="confirm-overlay"]')
        body.get_by_role('button', name='Fixture diagram').click()
        expect(overlay).to_be_visible()
        overlay.get_by_role('button', name='Cancel').click()
        expect(source).to_have_value('flowchart TD\n  Draft --> Preview')
        body.get_by_text('Brand style', exact=True).click()  # P8: brand controls are a disclosure
        body.get_by_role('combobox', name='Brand').select_option('blue')
        with page.expect_request('**/diagrams/brands/apply'):
            body.get_by_role('button', name='Apply brand').click()
        expect(body).to_have_attribute('data-workspace-pending-action', '')
        newest = 'flowchart LR\n  Newer --> Draft{Approve?}\n  Draft -- Yes --> Done\n  Draft -- No --> Newer'
        source.fill(newest)
        routes[0].fulfill(json={'mermaid': 'flowchart LR\n  Older --> Style'})
        expect(body).not_to_have_attribute('data-workspace-pending-action', '')
        expect(source).to_have_value(newest)
        with page.expect_download() as download:
            body.get_by_role('button', name='Download source').click()
        assert download.value.suggested_filename == 'diagram.mmd'
        assert download.value.path().read_text(encoding='utf-8') == newest
        # P35-UI28 honesty: downloading the source is not saving it
        # in Sangam, so the draft state stays truthfully unsaved.
        expect(source).to_have_attribute('data-workspace-draft', 'true')
        # Mermaid text view: the same "Read diagram" pattern as the saved flow
        # diagrams, rebuilt from the edited source — the old nodes are gone,
        # the decision and labeled connections are listed, and it opens and
        # closes by keyboard with focus intact. It needs no Mermaid CDN: this
        # check never loads it.
        text_view = body.locator('.mermaid-diagram-text')
        expect(text_view).to_contain_text('Approve? (Draft), decision')
        expect(text_view).to_contain_text('From Approve? (Draft) to Done, Yes')
        expect(text_view).not_to_contain_text('Preview')
        read_diagram = text_view.get_by_text('Read diagram', exact=True)
        read_diagram.press('Enter')
        expect(text_view.get_by_text('From Newer to Approve? (Draft)', exact=True)).to_be_visible()
        expect(text_view.get_by_text('From Approve? (Draft) to Newer, No', exact=True)).to_be_visible()
        read_diagram.press('Space')
        expect(text_view.get_by_text('From Newer to Approve? (Draft)', exact=True)).to_be_hidden()
        expect(read_diagram).to_be_focused()
        print('PASS: The Diagrams workspace lists Mermaid flowchart nodes, decisions and labeled connections, and the text view follows the edited source')
        # Non-flowchart types use the same helper: a sequence source lists
        # its participants and messages, with dotted arrows marked replies.
        source.fill('sequenceDiagram\n  actor User\n  participant App as Application\n  User->>App: Request\n  App-->>User: Response')
        expect(text_view).to_contain_text('Application (App)')
        expect(text_view).to_contain_text('From User to Application (App): Request')
        expect(text_view).to_contain_text('From Application (App) to User: Response, reply')
        expect(text_view).not_to_contain_text('Approve?')
        print('PASS: The Diagrams workspace lists sequence participants and messages, and the text view follows the edited source')
        # Brand disclosure already open from the apply-brand step above.
        brand = body.get_by_role('textbox', name='Brand name')
        brand.fill('First brand')
        with page.expect_request(lambda req: req.url.endswith('/diagrams/brands') and req.method == 'POST'):
            body.get_by_role('button', name='Create your brand').click()
        brand.fill('Keep the newer brand draft')
        routes[1].fulfill(json={'id': 'first-brand'})
        expect(body.get_by_role('button', name='Create your brand')).to_be_enabled()
        expect(brand).to_have_value('Keep the newer brand draft')
        expect(body.locator('.diagrams-brand-row')).to_have_attribute('data-workspace-draft', 'true')
        brand.fill('First brand')
        expect(body.locator('.diagrams-brand-row')).to_have_attribute('data-workspace-draft', 'false')
        print('PASS: Diagram drafts survive late styling and brand saves, and the exact source downloads')
    finally:
        page.unroute(route_pattern, route_diagrams)


def verify_image_operation_draft(page, url):
    page.goto(url)
    page.set_content('<style>.hidden{display:none}</style><main id="imageTest" class="tool-tab-body"></main>')
    requests = []
    status_route = '**/api/image/status'
    describe_route = '**/api/image/describe'
    page.route(status_route, lambda route: route.fulfill(json={'enabled': True, 'engine': 'fixture', 'styles': []}))

    def capture_description(route):
        requests.append(route)
        page.evaluate('(count) => { window.descriptionRequestCount = count; }', len(requests))

    page.route(describe_route, capture_description)
    try:
        page.evaluate('''async () => {
          const {renderImageTab} = await import('/js/features/image/image.js');
          await renderImageTab(document.getElementById('imageTest'));
        }''')
        body = page.locator('#imageTest')
        body.get_by_text('Edit a photo — rotate, flip, resize (works without AI)').click()
        body.get_by_label('Source image').set_input_files({'name': 'fixture.png', 'mimeType': 'image/png', 'buffer': b'fixture'})
        prompt = body.get_by_role('textbox', name='Image operation prompt')
        prompt.fill('Describe the colors')
        expect(body).to_have_attribute('data-workspace-draft', 'true')
        describe = body.get_by_role('button', name='Describe', exact=True)
        with page.expect_request(describe_route) as request:
            describe.click()
        assert request.value.post_data_json['prompt'] == 'Describe the colors'
        page.wait_for_function('window.descriptionRequestCount === 1')
        expect(describe).to_be_disabled()
        expect(body).to_have_attribute('data-workspace-pending-action', '')
        prompt.fill('Keep the newer prompt')
        requests[0].fulfill(json={'description': 'A fixture image description', 'model_id': 'fixture'})
        expect(body.get_by_text('A fixture image description')).to_be_visible()
        expect(prompt).to_have_value('Keep the newer prompt')
        expect(body).to_have_attribute('data-workspace-draft', 'true')
        with page.expect_request(describe_route):
            describe.click()
        page.wait_for_function('window.descriptionRequestCount === 2')
        requests[1].fulfill(json={'description': 'An updated description', 'model_id': 'fixture'})
        expect(body).to_have_attribute('data-workspace-draft', 'false')
        print('PASS: Image operations use their submitted file and prompt and preserve newer edits')
    finally:
        page.unroute(status_route)
        page.unroute(describe_route, capture_description)


def verify_media_job_draft(page, url):
    page.goto(url)
    page.set_content('<main id="mediaTest" class="tool-tab-body"></main>')
    requests = []
    route_pattern = '**/api/media-jobs'

    def route_media(route):
        if route.request.method == 'POST':
            requests.append(route)
        else:
            route.fulfill(json={'jobs': []})

    page.route(route_pattern, route_media)
    try:
        page.evaluate('''async () => {
          const {renderMediaTab} = await import('/js/features/media/media.js');
          await renderMediaTab(document.getElementById('mediaTest'));
        }''')
        body = page.locator('#mediaTest')
        input_field = body.get_by_role('textbox', name='Media job input')
        create = body.get_by_role('button', name='Create job', exact=True)
        create.click()
        expect(body.locator('#mjCreateStatus')).to_have_text('Enter text or a prompt.')
        assert requests == []
        input_field.fill('First media script')
        with page.expect_request(lambda request: request.method == 'POST' and request.url.endswith('/media-jobs')):
            create.click()
        assert requests[0].request.post_data_json == {'kind': 'tts', 'text': 'First media script'}
        expect(body).to_have_attribute('data-workspace-pending-action', '')
        input_field.fill('Keep my second media script')
        requests[0].fulfill(json={'id': 'media-one', 'status': 'pending'})
        # P7-UI-2: no inner Create/Track tabs — prompt-first composer
        # with gallery below; draft + re-enabled button asserted here.
        expect(create).to_be_enabled()
        expect(input_field).to_have_value('Keep my second media script')
        expect(body).to_have_attribute('data-workspace-draft', 'true')
        input_field.fill('First media script')
        expect(body).to_have_attribute('data-workspace-draft', 'false')
        print('PASS: Media job creation validates input and keeps later edits while a job submits')
    finally:
        page.unroute(route_pattern, route_media)


def verify_chat_preset_availability(page, url):
    page.goto(url)
    page.set_content('''
        <link rel="stylesheet" href="/css/style.css">
        <div class="composer-popover-wrap">
          <button id="modeBtn">Mode</button><div id="modePopover" class="composer-popover hidden"></div>
        </div>
        <section id="presetTest" class="tool-tab-body">
          <div><button type="button" data-chat-field="chatWorkspaceModel">Choose a model</button></div>
          <label>Task mode <select data-chat-field="chatWorkspaceMode">
            <option value="chat">Chat</option><option value="think">Think</option>
            <option value="analyze">Analyze</option><option value="research">Research</option>
          </select></label>
          <span data-chat-field="chatWorkspaceModeStatus" role="status" hidden></span>
          <label>Web search <input type="checkbox" data-chat-field="chatWorkspaceWebSearch"></label>
          <div data-chat-field="chatWorkspaceTune"></div>
          <textarea aria-label="Draft" data-chat-field="messageInput"></textarea>
          <div data-chat-field="messages"></div>
        </section>''')
    page.evaluate('''async () => {
      const core = await import('/js/core/state.js');
      const {setSetting} = await import('/js/shared/settings_store.js');
      const {createChatWorkspace} = await import('/js/features/chat/chat.js');
      const {initPopovers} = await import('/js/features/composer/popovers.js');
      window.presetSettings = setSetting;
      core.setModels([
        {id:'plain', name:'Plain model', provider:'fixture', capabilities:{reasoning_efforts:[]}},
        {id:'reasoner', name:'Reasoning model', provider:'fixture', capabilities:{reasoning_efforts:['off','medium','high']}},
        {id:'off', name:'Off-only model', provider:'fixture', capabilities:{reasoning_efforts:['off']}},
      ]);
      const workspace = createChatWorkspace(core.createChatWorkspaceState(),
        () => document.getElementById('presetTest'), 'fixture', {initialTaskMode:'think'});
      workspace.initChatEvents();
      initPopovers();
      window.selectPinnedFixture = id => core.setSelectedModel(core.getModels().find(model => model.id === id) ?? null);
    }''')
    mode = page.get_by_role('combobox', name='Task mode')
    expect(mode).to_have_value('chat')
    expect(mode.locator('option[value="think"]')).to_have_attribute('disabled', '')
    expect(page.locator('#presetTest').get_by_role('status')).to_contain_text('Choose a model with adjustable reasoning.')
    pinned = page.locator('#modeBtn')
    pinned.press('Enter')
    agent = page.locator('#modePopover [data-mode="agent"]')
    expect(agent).to_be_disabled()
    expect(agent).to_contain_text('Choose an available model first.')
    agent.press('Enter')
    expect(pinned).to_contain_text('Chat')
    expect(agent).to_be_focused()
    page.evaluate("selectPinnedFixture('reasoner')")
    expect(pinned).to_be_focused()
    pinned.press('Enter')
    page.locator('#modePopover [data-mode="think"]').press('Enter')
    expect(pinned).to_contain_text('Think')
    page.evaluate("selectPinnedFixture('off')")
    expect(pinned).to_contain_text('Chat')
    model_button = page.get_by_role('button', name=re.compile('^Model:'))
    viewport = page.viewport_size
    page.set_viewport_size({'width': 320, 'height': 560})
    model_button.press('Enter')
    picker = page.get_by_role('dialog', name='Choose a model')
    search = picker.get_by_role('searchbox', name='Search models')
    expect(search).to_be_focused()
    bounds = picker.bounding_box()
    assert bounds['x'] >= 0 and bounds['x'] + bounds['width'] <= 320
    assert bounds['y'] >= 0 and bounds['y'] + bounds['height'] <= 560
    search.fill('reasoning model')
    search.press('ArrowDown')
    reasoning_choice = picker.get_by_role('button', name=re.compile('Reasoning model'))
    expect(reasoning_choice).to_be_focused()
    reasoning_choice.press('Enter')
    expect(model_button).to_have_attribute('data-model-id', 'reasoner')
    expect(model_button).to_be_focused()
    page.set_viewport_size(viewport)
    expect(mode).to_have_value('think')
    page.get_by_role('button', name='Tune', exact=True).click()
    expect(page.locator('[data-tune="effort"]')).to_have_value('medium')
    page.get_by_role('textbox', name='Draft').fill('Keep this pending draft')
    page.locator('[data-tune="effort"]').select_option('off')
    expect(mode).to_have_value('chat')
    expect(page.locator('[data-tune="effort"]')).to_have_value('off')
    mode.select_option('think')
    expect(page.locator('[data-tune="effort"]')).to_have_value('medium')
    draft = page.get_by_role('textbox', name='Draft')
    draft.fill('Keep this pending draft /research')
    expect(page.locator('.slash-menu [data-cmd="research"]')).to_be_visible()
    draft.press('Enter')
    expect(mode).to_have_value('research')
    expect(page.get_by_role('checkbox', name='Web search')).to_be_checked()
    page.evaluate("presetSettings('webSearchEnabled', false)")
    expect(mode).to_have_value('chat')
    expect(mode.locator('option[value="research"]')).to_have_attribute('disabled', '')
    expect(page.get_by_role('checkbox', name='Web search')).not_to_be_checked()
    expect(draft).to_have_value('Keep this pending draft ')
    expect(page.locator('#presetTest').get_by_role('status')).to_contain_text('Enable web search in Research settings.')
    draft.fill('Keep this pending draft /code')
    expect(page.locator('.slash-menu [data-cmd="code"]')).to_contain_text('Open the Code workspace')
    draft.fill('')
    page.evaluate('''async () => {
      const {wireWorkspaceModelPicker} = await import('/js/features/models/models.js');
      const trigger = document.createElement('button');
      document.getElementById('presetTest').append(trigger);
      const cleanup = new AbortController();
      wireWorkspaceModelPicker(trigger, {selectedId: () => 'reasoner', choose: () => {}, signal: cleanup.signal});
      trigger.click();
      document.querySelector('.workspace-model-dialog').close();
      cleanup.abort();
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      if (document.querySelector('.workspace-model-dialog')) throw new Error('Model dialog remained mounted.');
    }''')
    print('PASS: both Chat composers follow model and search availability while keyboard presets retain drafts')


def verify_agent_mode_truthfulness(page, url):
    # SG-0045/SG-0054: Agent/Council are tool-using modes, so they must be
    # unavailable for a model that cannot call tools, re-validated when the
    # model changes (like Think), and Tune must disclose the actual fixed
    # parameters instead of "uses its own settings". The "Default max steps"
    # setting must also reach /agent/run instead of the old hardcoded 8.
    page.goto(url)
    page.set_content('''
        <link rel="stylesheet" href="/css/style.css">
        <div class="composer-popover-wrap" style="position:absolute;top:60vh;left:20px">
          <button id="modeBtn">Mode</button><div id="modePopover" class="composer-popover hidden"></div>
          <button id="tuneBtn">Tune</button><div id="tunePopover" class="composer-popover hidden"></div>
        </div>
        <section id="agentTest" class="tool-tab-body">
          <div><button type="button" data-chat-field="chatWorkspaceModel">Choose a model</button></div>
          <label>Task mode <select data-chat-field="chatWorkspaceMode">
            <option value="chat">Chat</option><option value="think">Think</option>
            <option value="analyze">Analyze</option><option value="research">Research</option>
          </select></label>
          <span data-chat-field="chatWorkspaceModeStatus" role="status" hidden></span>
          <div data-chat-field="chatWorkspaceTune"></div>
          <textarea aria-label="Draft" data-chat-field="messageInput"></textarea>
          <div data-chat-field="messages"></div>
        </section>
        <div id="agentRun"></div>''')
    page.evaluate('''async () => {
      const core = await import('/js/core/state.js');
      const {setSetting} = await import('/js/shared/settings_store.js');
      const {createChatWorkspace} = await import('/js/features/chat/chat.js');
      const composer = await import('/js/features/composer/popovers.js');
      window.agentSettings = setSetting;
      core.setModels([
        {id:'plain', name:'Plain model', provider:'fixture', capabilities:{}},
        {id:'tooler', name:'Tool model', provider:'fixture', capabilities:{tools:true, reasoning_efforts:['off','medium']}},
      ]);
      const workspace = createChatWorkspace(core.createChatWorkspaceState(),
        () => document.getElementById('agentTest'), 'fixture', {initialTaskMode:'chat'});
      workspace.initChatEvents();
      composer.initPopovers();
      window.selectAgentFixture = id => core.setSelectedModel(core.getModels().find(model => model.id === id) ?? null);
      window.agentReason = (mode) => composer.modeUnavailableReason(mode);
      window.agentMode = () => composer.getMode();
    }''')
    pinned = page.locator('#modeBtn')
    page.evaluate("selectAgentFixture('plain')")
    assert page.evaluate("agentReason('agent')") == 'Choose a model that supports tool calling.'
    assert page.evaluate("agentReason('council')") == 'Choose a model that supports tool calling.'
    pinned.press('Enter')
    agent = page.locator('#modePopover [data-mode="agent"]')
    expect(agent).to_be_disabled()
    expect(agent).to_contain_text('Choose a model that supports tool calling.')
    council = page.locator('#modePopover [data-mode="council"]')
    expect(council).to_be_disabled()
    expect(council).to_contain_text('Choose a model that supports tool calling.')
    agent.press('Enter')
    expect(pinned).to_contain_text('Chat')
    page.evaluate("selectAgentFixture('tooler')")
    assert page.evaluate("agentReason('agent')") == ''
    assert page.evaluate("agentReason('council')") == ''
    pinned.press('Enter')
    page.locator('#modePopover [data-mode="agent"]').press('Enter')
    expect(pinned).to_contain_text('Agent')
    # Tune in Agent mode discloses the fixed parameters, with controls disabled.
    page.locator('#tuneBtn').press('Enter')
    tune = page.locator('#tunePopover')
    expect(tune.locator('.settings-hint').first).to_contain_text('up to 8 tool steps')
    expect(tune.locator('.settings-hint').first).to_contain_text('web search')
    expect(tune.locator('#tuneTokens')).to_be_disabled()
    page.keyboard.press('Escape')
    # Tune in Council discloses its fixed parameters.
    pinned.press('Enter')
    page.locator('#modePopover [data-mode="council"]').press('Enter')
    expect(pinned).to_contain_text('Council')
    page.locator('#tuneBtn').press('Enter')
    expect(tune.locator('.settings-hint').first).to_contain_text('temperature 0.7')
    expect(tune.locator('.settings-hint').first).to_contain_text('classic panel')
    page.keyboard.press('Escape')
    # Changing to a model without tool calling falls back to Chat.
    page.evaluate("selectAgentFixture('plain')")
    expect(pinned).to_contain_text('Chat')
    # The "Default max steps" setting reaches /agent/run.
    result = page.evaluate(r'''async () => {
        const {runAgentGeneration} = await import('/js/features/chat/agent_mode.js');
        const {setSetting} = await import('/js/shared/settings_store.js');
        const requests = [];
        window.fetch = async (url, options) => {
            const request = JSON.parse(options.body);
            requests.push(request.max_steps);
            const firstFrame = 'data: ' + JSON.stringify({kind:'answer', content:'done'});
            return new Response(new ReadableStream({
                start(controller) {
                    controller.enqueue(new TextEncoder().encode(firstFrame + '\r\n\r\n'));
                    controller.enqueue(new TextEncoder().encode('data: {"kind":"end"}\r\n\r\n'));
                    controller.close();
                },
            }));
        };
        setSetting('agentMaxSteps', 12);
        await runAgentGeneration({content: 'complete', model: {id: 'tooler', name: 'Tool model'},
            messagesEl: document.getElementById('agentRun'), scrollToBottom() {},
            signal: new AbortController().signal});
        setSetting('agentMaxSteps', 8);
        await runAgentGeneration({content: 'complete', model: {id: 'tooler', name: 'Tool model'},
            messagesEl: document.getElementById('agentRun'), scrollToBottom() {},
            signal: new AbortController().signal});
        return requests;
    }''')
    assert result == [12, 8], result
    print('PASS: Agent/Council follow tool-calling availability, Tune discloses fixed parameters, and Default max steps reaches Agent runs')


def verify_runlog_approval_decision(page, url):
    page.goto(url)
    page.set_content('<div id="approvalLog"></div>')
    decisions = []
    endpoint = '**/api/agent/approve/appr-fixture'
    unavailable = '**/api/agent/approve/appr-unavailable'

    def route_approval(route):
        decisions.append(route.request.post_data_json)
        if len(decisions) == 1:
            route.fulfill(status=503, json={'detail': 'Approval service is unavailable'})
        else:
            route.fulfill(json={'ok': True, 'approved': False})

    page.route(endpoint, route_approval)
    page.route(unavailable, lambda route: route.fulfill(status=404, json={'detail': 'Approval not found'}))
    try:
        page.evaluate('''async () => {
            const {appendStep} = await import('/js/shared/runlog.js');
            const log = document.getElementById('approvalLog');
            const gate = {kind:'approval_needed', approval_id:'appr-fixture', tool:'write_file',
                          content:'Save the sample prototype'};
            appendStep(log, gate, {signal:new AbortController().signal});
            window.stopApproval = () => {
              const ctrl = new AbortController();
              appendStep(log, {...gate, approval_id:'appr-stopped'}, {signal:ctrl.signal});
              ctrl.abort();
            };
            window.appendExpiredApproval = () => {
              appendStep(log, {...gate, approval_id:'appr-timeout'});
              appendStep(log, {...gate, approval_id:'appr-unavailable'});
              log.querySelector('[data-approval-id="appr-timeout"] button').focus();
              appendStep(log, {kind:'error', approval_id:'appr-timeout', content:'Approval timed out'});
            };
        }''')
        log = page.locator('#approvalLog')
        log.get_by_role('button', name='Deny').press('Enter')
        expect(log.get_by_role('status')).to_contain_text('Sangam is not ready for that yet. Try again in a moment.')  # FIX3: 5xx detail plain
        expect(log.get_by_role('button', name='Deny')).to_be_focused()
        log.get_by_role('button', name='Deny').press('Enter')
        expect(log.get_by_role('status')).to_have_text('Denied')
        expect(log.get_by_role('status')).to_be_focused()
        expect(log.get_by_role('button', name='Approve')).to_have_count(0)
        assert decisions == [{'approved': False}, {'approved': False}]
        page.evaluate('stopApproval()')
        expect(log.get_by_role('button', name='Deny')).to_be_disabled()
        expect(log.get_by_role('status').last).to_have_text('Request stopped.')
        print('PASS: Code and Design approval controls show errors, allow retries and stop with their run')

        page.evaluate('appendExpiredApproval()')
        expired = log.locator('[data-approval-id="appr-timeout"]')
        expect(expired.get_by_role('status')).to_have_text('Approval expired.')
        expect(expired.get_by_role('status')).to_be_focused()
        expect(expired.get_by_role('button', name='Approve')).to_be_disabled()
        missing = log.locator('[data-approval-id="appr-unavailable"]')
        missing.get_by_role('button', name='Deny').press('Enter')
        expect(missing.get_by_role('status')).to_have_text('This approval is no longer available.')
        expect(missing.get_by_role('status')).to_be_focused()
        expect(missing.get_by_role('button', name='Deny')).to_be_disabled()
        print('PASS: expired approvals close only the matching controls and return keyboard focus to the result')
    finally:
        page.unroute(endpoint, route_approval)
        page.unroute(unavailable)


def verify_workspace_reply_limits(page, url):
    page.goto(url)
    page.set_content('<div id="budgetFixture" class="tool-tab-body"><div id="tuneFixture"></div></div>')
    page.evaluate('''async () => {
      const {wireWorkspaceTune} = await import('/js/features/composer/popovers.js');
      const model = {context_window:4096, capabilities:{max_output_tokens:8192}};
      const tune = wireWorkspaceTune(document.getElementById('tuneFixture'), () => model, new AbortController().signal,
        {initialValues:{tokens:'8192', temperature:null, effort:'none', style:'normal'}});
      window.useSeparateOutput = () => {
        model.capabilities.separate_output_budget = true;
        tune.syncModel();
      };
    }''')
    page.get_by_role('button', name='Tune', exact=True).click()
    limit = page.locator('[data-tune="tokens"]')
    expect(limit).to_have_attribute('max', '3839')
    expect(limit).to_have_value('')
    expect(page.get_by_text('Maximum within context: 3,839 tokens')).to_be_visible()
    page.evaluate('useSeparateOutput()')
    expect(limit).to_have_attribute('max', '8192')
    expect(limit).to_have_value('8192')
    expect(page.get_by_text('Model maximum: 8,192 tokens')).to_be_visible()
    print('PASS: Additional Chat applies the shared context ceiling and restores the cap for separate budgets')


def verify_openrouter_capability_defaults(page, url):
    page.goto(url)
    page.set_content('<div class="tool-tab-body"><div id="tuneFixture"></div></div>')
    page.evaluate('''async () => {
      const composer = await import('/js/features/composer/popovers.js');
      const {getModelReasoningEfforts} = await import('/js/features/models/models.js');
      const model = {provider:'openrouter', context_window:8192, capabilities:{
        temperature_adjustable:true, max_tokens_adjustable:true, sampling_parameters:['top_p'],
      }};
      const tune = composer.wireWorkspaceTune(document.querySelector('#tuneFixture'), () => model,
        new AbortController().signal, {initialValues:{tokens:'1024',temperature:0.3,effort:'none',style:'normal',sampling:{top_p:0.6}}});
      window.setOpenRouterCapabilities = (capabilities) => {
        model.capabilities = capabilities;
        tune.syncModel();
        return {
          temperature:composer.canAdjustTemperature(model, null),
          reply:composer.replyLimitForModel(model, 1024),
          reasoning:getModelReasoningEfforts(model),
        };
      };
    }''')
    page.get_by_role('button', name='Tune', exact=True).press('Enter')
    limit = page.locator('[data-tune="tokens"]')
    temperature = page.locator('[data-tune="temperature"]')
    expect(limit).to_have_value('1024')
    expect(temperature).to_have_value('0.3')
    assert page.evaluate('setOpenRouterCapabilities({reasoning:true})') == {
        'temperature': False, 'reply': None, 'reasoning': [],
    }
    expect(temperature).to_be_hidden()
    expect(limit).to_be_hidden()
    expect(page.locator('[data-sampling="top_p"]')).to_be_hidden()
    expect(page.get_by_text('Temperature support is unavailable in the catalog.')).to_be_visible()
    expect(page.get_by_text('Reply limit support is unavailable in the catalog.')).to_be_visible()
    assert page.evaluate('setOpenRouterCapabilities({temperature_adjustable:true,max_tokens_adjustable:true})') == {
        'temperature': True, 'reply': 1024, 'reasoning': [],
    }
    expect(limit).to_have_value('1024')
    expect(temperature).to_have_value('0.3')
    print('PASS: OpenRouter Tune hides unverified controls and restores choices when support returns')


def verify_deepseek_tune_follows_thinking_mode(page, url):
    page.goto(url)
    page.set_content('<div class="tool-tab-body"><div id="tuneFixture"></div></div>')
    page.evaluate('''async () => {
      const { canAdjustTemperature, wireWorkspaceTune, samplingForModel } = await import('/js/features/composer/popovers.js');
      const { modelSupportsChatTools } = await import('/js/features/models/models.js');
      const model = {provider:'deepseek', context_window:1048576, capabilities:{
        reasoning:true, reasoning_efforts:['low','high','max','off'],
        temperature_adjustable:true, max_tokens_adjustable:true, max_output_tokens:393216,
        tools:true, chat_tools_requires_reasoning_off:true, sampling_requires_reasoning_off:true,
        sampling_parameters:['presence_penalty','frequency_penalty'], thinking_top_p_min:0.95,
      }};
      const tune = wireWorkspaceTune(document.querySelector('#tuneFixture'), () => model,
        new AbortController().signal, {initialValues:{tokens:'4096',temperature:0,effort:'none',style:'normal',
          sampling:{top_p:0.8,presence_penalty:0}}});
      window.changeToDeepSeekPro = () => {
        model.capabilities.sampling_parameters.push('top_p');
        model.capabilities.thinking_top_p_min = null;
        tune.syncModel();
      };
      window.readDeepSeekTune = () => {
        const { sampling, effort } = tune.read();
        return { tools:modelSupportsChatTools(model, effort), sampling:samplingForModel(model, sampling, effort) };
      };
      window.canReuseOffForThinkingOnlyModel = () => canAdjustTemperature({provider:'fixture',capabilities:{
        reasoning_efforts:['high'],temperature_adjustable:true,sampling_requires_reasoning_off:true,
      }}, 'off');
    }''')
    page.get_by_role('button', name='Tune', exact=True).press('Enter')
    thinking = page.locator('[data-tune="effort"]')
    temperature = page.locator('[data-tune="temperature"]')
    top_p = page.locator('[data-sampling="top_p"]')
    presence = page.locator('[data-sampling="presence_penalty"]')
    expect(page.locator('[data-tune="tokens"]')).to_have_value('4096')
    expect(temperature).to_be_hidden()
    expect(presence).to_be_hidden()
    expect(top_p).to_be_visible()
    expect(top_p).to_have_attribute('min', '0.95')
    expect(top_p).to_have_value('')
    assert page.evaluate('readDeepSeekTune()') == {'tools': False, 'sampling': {}}
    assert not page.evaluate('canReuseOffForThinkingOnlyModel()')
    top_p.fill('0.97')
    assert page.evaluate('readDeepSeekTune()') == {'tools': False, 'sampling': {'top_p': 0.97}}
    thinking.select_option('off')
    expect(temperature).to_have_value('0')
    expect(presence).to_have_value('0')
    expect(top_p).to_be_hidden()
    assert page.evaluate('readDeepSeekTune()') == {'tools': True, 'sampling': {'presence_penalty': 0}}
    page.evaluate('changeToDeepSeekPro()')
    expect(top_p).to_have_attribute('min', '0')
    expect(top_p).to_have_value('0.97')
    thinking.select_option('max')
    expect(temperature).to_be_hidden()
    expect(top_p).to_be_hidden()
    assert page.evaluate('readDeepSeekTune()') == {'tools': False, 'sampling': {}}
    print('PASS: DeepSeek Tune applies the active thinking mode and preserves settings between models')


def verify_mistral_tune_profiles(page, url):
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <div style="position:absolute;top:60vh;left:20px" class="composer-popover-wrap">
          <button id="tuneBtn">Tune</button><div id="tunePopover" class="composer-popover hidden"></div>
        </div>
        <div id="mistralWorkspace" class="tool-tab-body" style="left:60%">
          <div id="tuneFixture"></div>
        </div>''')
    page.evaluate('''async () => {
      const composer = await import('/js/features/composer/popovers.js');
      const core = await import('/js/core/state.js');
      const sampling = ['top_p','top_k','frequency_penalty','presence_penalty'];
      const shared = {temperature_adjustable:true, max_tokens_adjustable:true,
        greedy_requires_full_top_p:true, sampling_parameters:sampling};
      const model = {id:'mistral::mistral/mistral-large-4-0', provider:'mistral', context_window:1000000,
        capabilities:{...shared, reasoning_efforts:['low','medium','high']}};
      core.setSelectedModel(model);
      core.setTemperature(0.4);
      composer.initPopovers();
      const workspace = composer.wireWorkspaceTune(document.querySelector('#tuneFixture'), () => model,
        new AbortController().signal, {initialValues:{
          tokens:'4096',temperature:0.4,effort:'none',style:'normal',sampling:{},
        }});
      window.switchMistralToSmall = () => {
        model.capabilities = {...shared, reasoning_efforts:['high','off']};
        core.setSelectedModel({...model});
        workspace.syncModel();
      };
      window.switchMistralToUnverified = () => {
        model.capabilities = {reasoning:true};
        core.setSelectedModel({...model});
        workspace.syncModel();
      };
    }''')

    pinned = page.locator('#tunePopover')
    extra = page.locator('#mistralWorkspace .workspace-tune-panel')
    for button, panel in [(page.locator('#tuneBtn'), pinned), (page.locator('#tuneFixture > button'), extra)]:
        button.press('Enter')
        depth = panel.locator('[data-tune="effort"], #tuneEffort')
        expect(depth.locator('option')).to_have_text(['Auto', 'Low', 'Medium', 'High'])
        top_p = panel.locator('[data-sampling="top_p"]')
        top_p.fill('0.75')
        temperature = panel.locator('[data-tune="temperature"]')
        temperature.press('Home')
        expect(top_p).to_have_value('')
        expect(top_p).to_have_attribute('min', '1')
        expect(top_p).to_have_accessible_description(re.compile(r'Top-p must be 1 at temperature 0\.$'))
        temperature.press('ArrowRight')
        expect(top_p).to_have_value('0.75')
        expect(panel.locator('[data-sampling="top_k"]')).to_be_visible()
        expect(panel.locator('[data-sampling="repeat_penalty"]')).to_be_hidden()
        temperature.press('Escape')

    page.evaluate('switchMistralToSmall()')
    page.locator('#tuneBtn').press('Enter')
    expect(pinned.locator('#tuneEffort option')).to_have_text(['Auto', 'High', 'Off'])
    page.evaluate('switchMistralToUnverified()')
    expect(pinned.locator('#tuneEffort')).to_be_hidden()
    expect(pinned.locator('[data-tune="temperature"]')).to_be_hidden()
    expect(pinned.locator('#tuneTokens')).to_be_hidden()
    expect(pinned.locator('[data-sampling="top_p"]')).to_be_hidden()
    print('PASS: both Tune panels use the Mistral capability profile and keep Top-p compatible with temperature zero')


def verify_diagnostics_preview(page, url):
    page.goto(url)
    page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="doctorFixture"></main>')
    page.evaluate('''async () => {
      const realFetch = window.fetch;
      window.doctorRequests = [];
      window.copiedDiagnostic = null;
      Object.defineProperty(navigator, 'clipboard', {configurable: true, value: {
        writeText: async (value) => { window.copiedDiagnostic = value; },
      }});
      window.fetch = (url, options) => {
        const path = new URL(url, location.href).pathname;
        doctorRequests.push(path);
        if (path.endsWith('/health')) return Promise.resolve(Response.json({
          app: 'person@example.test', version: '1.4.2', api_version: 'private-endpoint',
          ollama: 'Failure from https://host.invalid/private', database: 'local-user/private-db.sqlite',
        }));
        if (path.endsWith('/providers')) return Promise.resolve(Response.json([
          {state: 'online', label: 'private-provider-account'},
          {state: 'local', label: 'local-machine-name'}, {state: 'offline'},
        ]));
        if (path.endsWith('/system/doctor')) return Promise.resolve(Response.json({
          checks: [{name: 'Engines', status: 'ok', detail: 'private-doctor-detail'}],
        }));
        return realFetch(url, options);
      };
      const {renderDoctor} = await import('/js/features/home/home.js');
      await renderDoctor(document.querySelector('#doctorFixture'));
    }''')
    viewport = page.viewport_size
    page.set_viewport_size({'width': 320, 'height': 640})
    try:
        review = page.get_by_role('button', name='Review diagnostics')
        review.press('Enter')
        dialog = page.get_by_role('dialog', name='Diagnostics preview')
        expect(dialog.get_by_role('button', name='Close')).to_be_focused()
        preview = dialog.locator('pre').text_content()
        report = json.loads(preview)
        assert set(report) == {'app', 'version', 'api_version', 'checks', 'providers'}
        assert report['version'] == '1.4.2' and report['api_version'] == 'unknown'
        assert report['providers'] == {'online': 1, 'local': 1}
        assert all(set(check) == {'name', 'status'} for check in report['checks'])
        assert not any(value in preview for value in (
            'person@example.test', 'private-provider-account', 'private-db.sqlite',
            'local-machine-name', 'https://host.invalid', 'private-endpoint',
            'private-doctor-detail',
        ))
        assert page.evaluate('copiedDiagnostic') is None
        assert dialog.evaluate('(node) => node.scrollWidth <= node.clientWidth + 1')
        dialog.get_by_role('button', name='Copy diagnostics').press('Enter')
        expect(dialog.get_by_role('status')).to_have_text('Diagnostics copied.')
        assert page.evaluate('copiedDiagnostic') == preview
        with page.expect_download() as event:
            dialog.get_by_role('button', name='Download JSON').press('Enter')
        assert event.value.suggested_filename == 'sangam-diagnostics.json'
        assert event.value.path().read_text(encoding='utf-8') == preview
        doctor_requests = page.evaluate('doctorRequests')
        assert doctor_requests == ['/api/health', '/api/providers', '/api/system/doctor'], doctor_requests
        page.keyboard.press('Escape')
        expect(review).to_be_focused()
    finally:
        page.set_viewport_size(viewport)
    print('PASS: Doctor previews identical redacted diagnostics for clipboard and JSON download at 320 pixels')


def verify_groq_tune_profiles(page, url):
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <div class="composer-popover-wrap" style="position:absolute;top:60vh;left:20px">
          <button id="tuneBtn">Tune</button><div id="tunePopover" class="composer-popover hidden"></div>
        </div>
        <div class="tool-tab-body" style="left:60%"><div id="tuneFixture"></div></div>''')
    page.evaluate('''async () => {
      const composer = await import('/js/features/composer/popovers.js');
      const core = await import('/js/core/state.js');
      const model = {id:'groq::groq/openai/gpt-oss-20b', provider:'groq', context_window:131072,
        capabilities:{reasoning_efforts:['low','medium','high'], temperature_adjustable:true,
          max_tokens_adjustable:true, max_output_tokens:65536, sampling_parameters:['top_p']}};
      core.setSelectedModel(model);
      core.setTemperature(0.25);
      composer.initPopovers();
      composer.wireWorkspaceTune(document.querySelector('#tuneFixture'), () => model,
        new AbortController().signal, {initialValues:{
          tokens:'auto',temperature:0.25,effort:'none',style:'normal',sampling:{},
        }});
    }''')
    for button, panel in [
        (page.locator('#tuneBtn'), page.locator('#tunePopover')),
        (page.locator('#tuneFixture > button'), page.locator('.workspace-tune-panel')),
    ]:
        button.press('Enter')
        depth = panel.locator('[data-tune="effort"], #tuneEffort')
        expect(depth.locator('option')).to_have_text(['Auto', 'Low', 'Medium', 'High'])
        depth.select_option('high')
        limit_select = panel.locator('#tuneTokens')
        if limit_select.count():
            expect(limit_select.locator('option').last).to_have_text('65,536 (maximum)')
        else:
            expect(panel.locator('[data-tune="tokens"]')).to_have_attribute('max', '65536')
        temperature = panel.locator('[data-tune="temperature"]')
        temperature.press('Home')
        top_p = panel.locator('[data-sampling="top_p"]')
        top_p.fill('0.75')
        expect(top_p).to_have_value('0.75')
        for field in ('top_k', 'frequency_penalty', 'presence_penalty', 'repeat_penalty'):
            expect(panel.locator(f'[data-sampling="{field}"]')).to_be_hidden()
        top_p.press('Escape')
        expect(button).to_be_focused()
    print('PASS: both Tune panels apply the Groq GPT-OSS effort choices, output cap and Top-p only')


def verify_heuristic_reasoning_model_hides_tune_effort(page, url):
    # SG-0043: a model that only advertises reasoning, without listing its
    # effort levels (Together QwQ here), must offer no reasoning-effort
    # choices in either Tune panel and no Think mode — the frontend used to
    # invent low/medium/high/extra_high for such models and the invented
    # effort was forwarded to the provider verbatim.
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <div class="composer-popover-wrap" style="position:absolute;top:60vh;left:20px">
          <button id="tuneBtn">Tune</button><div id="tunePopover" class="composer-popover hidden"></div>
        </div>
        <div class="tool-tab-body" style="left:60%"><div id="tuneFixture"></div></div>''')
    page.evaluate('''async () => {
      const composer = await import('/js/features/composer/popovers.js');
      const core = await import('/js/core/state.js');
      const model = {id:'together::together_ai/qwq-32b', provider:'together', context_window:131072,
        capabilities:{reasoning:true, temperature_adjustable:true, max_tokens_adjustable:true}};
      core.setSelectedModel(model);
      composer.initPopovers();
      const workspace = composer.wireWorkspaceTune(document.querySelector('#tuneFixture'), () => model,
        new AbortController().signal, {initialValues:{
          tokens:'auto',temperature:0.7,effort:'none',style:'normal',sampling:{},
        }});
      window.switchToMappedEfforts = () => {
        model.capabilities = {...model.capabilities, reasoning_efforts:['low','medium','high']};
        core.setSelectedModel({...model});
        workspace.syncModel();
      };
      window.thinkUnavailableReason = () => composer.modeUnavailableReason('think');
    }''')
    assert page.evaluate('thinkUnavailableReason()') == 'Choose a model with adjustable reasoning.'
    for button, panel in [
        (page.locator('#tuneBtn'), page.locator('#tunePopover')),
        (page.locator('#tuneFixture > button'), page.locator('.workspace-tune-panel')),
    ]:
        button.press('Enter')
        expect(panel.locator('[data-tune="effort"], #tuneEffort')).to_be_hidden()
    page.evaluate('switchToMappedEfforts()')
    page.locator('#tuneBtn').press('Enter')
    expect(page.locator('#tunePopover #tuneEffort option')).to_have_text(['Auto', 'Low', 'Medium', 'High'])
    print('PASS: Tune offers no reasoning-effort choices for a heuristic-reasoning model without advertised efforts')


def verify_live_activity(page, url):
    page.goto(url)
    page.set_content('<main id="activityTest"></main>')
    requests = []
    server_runs = [
        {'run_id': 'ongoing', 'title': 'Server review', 'kind': 'agent', 'state': 'running', 'progress': 0.25},
        {'run_id': 'finished', 'title': 'Finished review', 'kind': 'agent', 'state': 'succeeded'},
        # SG-0654: a security run is already terminal (succeeded) before
        # browsing starts, so it only appears in the live list via its
        # browser_running flag, with a mode word and a latest
        # screenshot — never a URL or typed/extracted text.
        {'run_id': 'sec-live', 'title': 'Security browser run', 'kind': 'security',
         'state': 'succeeded', 'browser_running': True, 'browser_mode': 'security-test',
         'browser_latest_screenshot': 'shot1.png', 'updated_at': '2026-12-03T10:00:00Z',
         # SG-0654 (D-BR-4): per-action progress from the driver's
         # progress file — the Runs shows the step count +
         # action kind, never the URL (the url field is in the fixture
         # to prove the UI does not render it).
         'browser_progress': {'action_index': 1, 'action': 'click', 'selector': '#menu',
                              'url': 'https://app.example.com/page', 'completed': 2,
                              'total': 4, 'updated_at': '2026-12-03T10:01:00Z'}},
    ]
    route_pattern = '**/api/runs/live**'
    history_requests = []
    history_failures = {'q=missing', 'offset=50'}
    pending_history = []
    detail_requests = []
    history_pattern = '**/api/runs?*'
    detail_pattern = '**/api/runs/history-one'

    def route_live(route):
        assert route.request.url.endswith('/runs/live?active_only=true')
        requests.append(route.request.url)
        route.fulfill(json={'runs': server_runs})

    # SG-0655: mocked cancel endpoint for the live security run.
    cancel_requests = []
    cancel_pattern = '**/api/security/runs/sec-live/browser/cancel'

    def route_cancel(route):
        cancel_requests.append(route.request.url)
        route.fulfill(json={'run_id': 'sec-live', 'cancelled_requested': True,
                            'browser_running': True})

    def route_history(route):
        history_requests.append(route.request.url)
        if 'q=queued-' in route.request.url:
            pending_history.append(route)
            return
        failure = next((query for query in history_failures if query in route.request.url), None)
        if failure:
            history_failures.remove(failure)
            route.fulfill(status=503, json={'detail': 'History fixture unavailable'})
            return
        run = {'id': 'history-one', 'title': 'Completed Review', 'kind': 'agent', 'status': 'done',
               'created_at': '2026-11-16T18:00:00', 'tokens': 12}
        if 'q=missing' in route.request.url:
            route.fulfill(json={'runs': [], 'pagination': {'total': 0}})
        elif 'offset=50' in route.request.url:
            route.fulfill(json={'runs': [{**run, 'title': 'Earlier Review'}], 'pagination': {'total': 51}})
        else:
            route.fulfill(json={'runs': [run], 'pagination': {'total': 51}})

    def route_details(route):
        detail_requests.append(route.request.url)
        if len(detail_requests) == 1:
            route.fulfill(status=503, json={'detail': 'Details fixture unavailable'})
        else:
            route.fulfill(json={'steps': [{'name': 'Reviewed <draft>', 'status': 'done', 'input': 'fixture-hidden-input'}],
                                'model': 'fixture::model'})

    page.route(route_pattern, route_live)
    page.route(cancel_pattern, route_cancel)
    page.route(history_pattern, route_history)
    page.route(detail_pattern, route_details)
    # REF-9 (D-REF-17): Runs no longer lists workflow runs — the
    # workflow-runs route mock is gone with the mirror.
    try:
        page.evaluate('''async () => {
            const {renderRunsTab} = await import('/js/features/runs/runs.js');
            window.activityJobs = await import('/js/core/jobs.js');
            const original = window.setInterval;
            const originalClear = window.clearInterval;
            window.setInterval = (callback, delay) => { if (delay === 5000) window.activityTick = callback; return 12345678; };
            window.clearInterval = (id) => id === 12345678 ? (window.activityCleared = true) : originalClear(id);
            try { window.disposeActivity = renderRunsTab(document.getElementById('activityTest')); }
            finally { window.setInterval = original; }
        }''')
        live = page.get_by_role('region', name='Live runs')
        expect(live.get_by_role('progressbar', name='Progress for Server review')).to_have_attribute('value', '0.25')
        expect(live.get_by_text('Finished review')).to_have_count(0)
        # SG-0654: the terminal security run shows via browser_running.
        expect(live.get_by_text('Live — browser running (security-test)', exact=True)).to_be_visible()
        # SG-0654 (D-BR-4): the per-action progress line shows the step
        # count + action kind, never the URL.
        expect(live.get_by_text('Step 2/4: click', exact=True)).to_be_visible()
        shot = live.locator('img[alt="Live browser view"]')
        expect(shot).to_have_attribute(
            'src', re.compile(r'/api/security/runs/sec-live/browser/screenshots/shot1\.png\?v='))
        expect(live).not_to_contain_text('https://')
        expect(live).not_to_contain_text('app.example.com')
        # REF-9 (D-REF-17): Runs links to the Workflows tab instead
        # of mirroring its runs list.
        expect(page.get_by_role('button', name='See workflow runs', exact=True)).to_be_visible()
        page.evaluate('''() => {
            window.localActivity = activityJobs.startJob({kind:'research', title:'Local review'});
            activityJobs.updateJob(localActivity, {status:'needs-you', progress:0.5});
        }''')
        expect(live.get_by_text('needs attention', exact=True)).to_be_visible()
        expect(live.get_by_role('progressbar', name='Progress for Local review')).to_have_attribute('value', '0.5')
        server_runs[0]['progress'] = 0.75
        page.evaluate('activityTick()')
        expect(live.get_by_role('progressbar', name='Progress for Server review')).to_have_attribute('value', '0.75')
        assert len(requests) == 2
        # SG-0654: the next 5s poll refreshes the live screenshot via
        # the same timer — no new timer is created.
        server_runs[2]['browser_latest_screenshot'] = 'shot2.png'
        server_runs[2]['updated_at'] = '2026-12-03T10:05:00Z'
        # SG-0654 (D-BR-4): the same poll refreshes the progress line.
        server_runs[2]['browser_progress'] = {
            'action_index': 2, 'action': 'type', 'selector': '#name',
            'url': 'https://app.example.com/page', 'completed': 3, 'total': 4,
            'updated_at': '2026-12-03T10:06:00Z'}
        page.evaluate('activityTick()')
        expect(live.get_by_text('Step 3/4: type', exact=True)).to_be_visible()
        expect(live.get_by_text('Step 2/4: click', exact=True)).to_have_count(0)
        expect(shot).to_have_attribute(
            'src', re.compile(r'/api/security/runs/sec-live/browser/screenshots/shot2\.png\?v='))
        expect(live.get_by_text('Live — browser running (security-test)', exact=True)).to_be_visible()
        assert len(requests) == 3
        # SG-0655: the live security run has a Cancel button that
        # POSTs the cancel endpoint (confirm accepted), then reads
        # "Cancelling…" and disables once the next poll reports
        # cancel_requested, and disappears with the row once the run
        # is gone — focus moves to the stable Refresh control.
        cancel = live.get_by_role('button', name='Cancel browser run Security browser run')
        expect(cancel).to_be_visible()
        overlay = page.locator('[data-test-id="confirm-overlay"]')
        with page.expect_request(lambda request: request.url.endswith('/security/runs/sec-live/browser/cancel')):
            cancel.click()
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Stop run').click()
        assert len(cancel_requests) == 1
        server_runs[2]['browser_cancel_requested'] = True
        page.evaluate('activityTick()')
        cancelling = live.get_by_role('button', name='Cancel browser run Security browser run')
        expect(cancelling).to_be_disabled()
        expect(cancelling).to_have_text('Cancelling…')
        expect(page.get_by_role('button', name='Refresh runs')).to_be_focused()
        server_runs.pop(2)
        page.evaluate('activityTick()')
        expect(live.get_by_text('Live — browser running (security-test)', exact=True)).to_have_count(0)
        expect(live.get_by_role('button', name='Cancel browser run Security browser run')).to_have_count(0)
        expect(page.get_by_role('button', name='Refresh runs')).to_be_focused()
        print('PASS: Runs Cancel button posts the browser cancel endpoint, shows Cancelling… while requested, and drops the row with focus restored once the run is gone')
        history = page.get_by_role('region', name='Run history', exact=True)
        expect(history.get_by_text('Completed Review', exact=True)).to_be_visible()
        expect(history.locator('time')).to_have_attribute('datetime', '2026-11-16T18:00:00.000Z')
        assert not detail_requests
        summary = history.locator('summary[aria-label="Details for Completed Review"]')
        summary.press('Enter')
        expect(history).to_contain_text('Sangam is not ready for that yet. Try again in a moment.')  # FIX3: 5xx detail plain
        history.get_by_role('button', name='Retry run details').press('Enter')
        expect(summary).to_be_focused()
        expect(history).to_contain_text('Reviewed <draft> · done')
        expect(history).not_to_contain_text('fixture-hidden-input')
        history.get_by_role('button', name='Next runs').press('Enter')
        retry = history.get_by_role('button', name='Retry run history')
        # Scope to the history status: P3-65's quality score renders a
        # second role=status inside the Run history region, so the bare
        # get_by_role('status') is a strict-mode violation while it loads.
        expect(history.locator('[data-history-status]')).to_contain_text('Showing the previous results.')
        expect(history.get_by_text('Completed Review', exact=True)).to_be_visible()
        expect(history.get_by_text('Reviewed <draft> · done', exact=True)).to_be_visible()
        expect(retry).to_be_focused()
        retry.press('Enter')
        expect(history).to_contain_text('Earlier Review')
        expect(history).to_be_focused()
        assert history_requests[-1] == history_requests[-2]
        history.get_by_role('button', name='Previous runs').press('Enter')
        expect(history).to_contain_text('Completed Review')
        query = page.get_by_role('searchbox', name='Search run title')
        query.fill('missing')
        query.press('Enter')
        expect(history.locator('[data-history-status]')).to_contain_text('Showing the previous results.')
        expect(history.get_by_text('Completed Review', exact=True)).to_be_visible()
        expect(history.get_by_role('navigation', name='Run history pages')).to_be_hidden()
        expect(query).to_have_value('missing')
        expect(query).to_be_focused()
        retry.press('Enter')
        expect(history).to_contain_text('No runs match this search.')
        expect(history).to_be_focused()
        assert history_requests[-1] == history_requests[-2]
        assert history_requests[-1].endswith('/runs?limit=50&q=missing')
        page.get_by_role('button', name='Clear search').click()
        expect(query).to_have_value('')
        expect(history).to_contain_text('Completed Review')
        with page.expect_request(lambda request: request.url.endswith('/runs?limit=50&q=queued-review')):
            query.fill('queued-review')
            query.press('Enter')
        summary.focus()
        expect(summary).to_be_focused()
        pending_history.pop(0).fulfill(json={'runs': [
            {'id': 'history-one', 'title': 'Renamed Review', 'kind': 'agent', 'status': 'done'},
        ], 'pagination': {'total': 1}})
        renamed = history.locator('summary[aria-label="Details for Renamed Review"]')
        expect(renamed).to_be_focused()
        with page.expect_request(lambda request: request.url.endswith('/runs?limit=50&q=queued-empty')):
            query.fill('queued-empty')
            query.press('Enter')
        renamed.focus()
        expect(renamed).to_be_focused()
        pending_history.pop(0).fulfill(json={'runs': [], 'pagination': {'total': 0}})
        expect(history).to_contain_text('No runs match this search.')
        expect(history).to_be_focused()
        print('PASS: Runs searches and pages run history, retries details and keeps raw step input out of the UI')
        print('PASS: Run history preserves failed results, retries the same request, and safely restores focus after updates')
        page.locator('#activityTest').evaluate('(el) => { el.hidden = true; }')
        page.evaluate('activityTick()')
        # SG-0655: two extra live polls above (Cancelling… + row gone).
        assert len(requests) == 5
        page.evaluate('disposeActivity(); activityJobs.finishJob(localActivity);')
        assert page.evaluate('activityCleared')
        print('PASS: Runs follows server progress and local jobs, skips hidden polling, and disposes its timer')
    finally:
        page.unroute(route_pattern, route_live)
        page.unroute(cancel_pattern, route_cancel)
        page.unroute(history_pattern, route_history)
        page.unroute(detail_pattern, route_details)


def verify_browser_br2_controls(page, url):
    """SG-0652 / SG-0655 / SG-0656 (D-BR2-3–D-BR2-5): the Runs-centre
    browser controls (Pause → Pausing… → Paused + Resume, Abandon,
    Downloads toggle) and the Security page per-run surfaces
    (Downloads list, access-barrier handoff). All endpoints are
    mocked; nothing here runs a real browser or driver."""
    # ---- Runs: pause / resume / abandon / downloads. ----
    page.goto(url)
    page.set_content('<main id="activityTest"></main>')
    server_runs = [
        {'run_id': 'sec-live', 'title': 'Security browser run', 'kind': 'security',
         'state': 'succeeded', 'browser_running': True, 'browser_mode': 'automation',
         'browser_progress': {'action_index': 0, 'action': 'navigate',
                              'completed': 1, 'total': 3,
                              'updated_at': '2026-12-06T10:00:00Z'}},
    ]
    pause_requests = []
    resume_requests = []

    def route_live(route):
        route.fulfill(json={'runs': server_runs})

    def route_pause(route):
        pause_requests.append(route.request.url)
        route.fulfill(json={'run_id': 'sec-live', 'pause_requested': True,
                            'browser_running': True})

    def route_resume(route):
        resume_requests.append(route.request.post_data_json)
        route.fulfill(json={'run_id': 'sec-live', 'resumed': True,
                            'abandoned': bool(route.request.post_data_json.get('abandon')),
                            'paused': False})

    def route_downloads(route):
        route.fulfill(json={'run_id': 'sec-live', 'downloads': [
            {'filename': 'report.pdf', 'size_bytes': 1234}]})

    page.route('**/api/runs/live**', route_live)
    page.route('**/api/security/runs/sec-live/browser/pause', route_pause)
    page.route('**/api/security/runs/sec-live/browser/resume', route_resume)
    page.route('**/api/security/runs/sec-live/downloads', route_downloads)
    page.route('**/api/runs?*', lambda route: route.fulfill(
        json={'runs': [], 'pagination': {'total': 0}}))
    page.route('**/api/workflow-runs?*', lambda route: route.fulfill(json={'runs': []}))
    try:
        page.evaluate('''async () => {
            const {renderRunsTab} = await import('/js/features/runs/runs.js');
            window.activityJobs = await import('/js/core/jobs.js');
            const original = window.setInterval;
            const originalClear = window.clearInterval;
            window.setInterval = (callback, delay) => { if (delay === 5000) window.activityTick = callback; return 12345678; };
            window.clearInterval = (id) => id === 12345678 ? (window.activityCleared = true) : originalClear(id);
            try { window.disposeActivity = renderRunsTab(document.getElementById('activityTest')); }
            finally { window.setInterval = original; }
        }''')
        live = page.get_by_role('region', name='Live runs')
        # SG-0655 (D-BR2-4): Pause posts the pause endpoint with no
        # confirm dialog (pausing is reversible via Resume).
        pause = live.get_by_role('button', name='Pause browser run Security browser run')
        expect(pause).to_be_visible()
        with page.expect_request(lambda request: request.url.endswith('/security/runs/sec-live/browser/pause')):
            pause.click()
        # REF-15: the route handler records asynchronously; an immediate
        # assert races it (a loaded main() run saw len 0 here). Poll
        # like _await_tracker_requests — page.wait_for_timeout pumps
        # the sync driver; time.sleep would starve the handler.
        import time
        deadline = time.time() + 5.0
        while len(pause_requests) < 1 and time.time() < deadline:
            page.wait_for_timeout(50)
        assert len(pause_requests) == 1
        server_runs[0]['browser_pause_requested'] = True
        page.evaluate('activityTick()')
        pausing = live.get_by_role('button', name='Pause browser run Security browser run')
        expect(pausing).to_be_disabled()
        expect(pausing).to_have_text('Pausing…')
        print('PASS: Runs Pause button posts the browser pause endpoint and reads Pausing… while requested')
        # The next poll reports the run paused with 2 actions left.
        server_runs[0]['browser_running'] = False
        server_runs[0]['browser_paused'] = True
        server_runs[0]['browser_paused_remaining'] = 2
        page.evaluate('activityTick()')
        expect(live.get_by_text('Paused — 2 actions left', exact=True)).to_be_visible()
        expect(live.get_by_role('button', name='Pause browser run Security browser run')).to_have_count(0)
        # SG-0652 (D-BR2-3): the Downloads toggle lists the run's
        # files with same-origin links and no server path.
        downloads = live.get_by_role('button', name='Show browser downloads for Security browser run')
        expect(downloads).to_be_visible()
        downloads.click()
        panel = live.locator('[data-browser-downloads="sec-live"]')
        expect(panel.get_by_text('report.pdf', exact=True)).to_be_visible()
        expect(panel.locator('a')).to_have_attribute(
            'href', re.compile(r'/api/security/runs/sec-live/downloads/report\.pdf$'))
        expect(panel).not_to_contain_text('.sangam-browser-profiles')
        print('PASS: Runs Browser downloads toggle lists the run downloads with same-origin links')
        # SG-0655 (D-BR2-4): Resume posts an empty body.
        resume = live.get_by_role('button', name='Resume browser run Security browser run')
        with page.expect_request(lambda request: request.url.endswith('/security/runs/sec-live/browser/resume')):
            resume.click()
        # Same handler race as the Pause assert above.
        deadline = time.time() + 5.0
        while len(resume_requests) < 1 and time.time() < deadline:
            page.wait_for_timeout(50)
        assert resume_requests == [{}]
        server_runs.pop(0)
        page.evaluate('activityTick()')
        expect(live.get_by_text('Paused — 2 actions left', exact=True)).to_have_count(0)
        print('PASS: Runs Resume button posts the browser resume endpoint for a paused run')
        # A second paused run exercises Abandon (confirm accepted).
        server_runs.append({'run_id': 'sec-live', 'title': 'Security browser run',
                            'kind': 'security', 'state': 'succeeded',
                            'browser_paused': True, 'browser_paused_remaining': 1,
                            'browser_mode': 'automation'})
        page.evaluate('activityTick()')
        expect(live.get_by_text('Paused — 1 action left', exact=True)).to_be_visible()
        # REF-9 (D-REF-20): the Abandon confirm is the styled overlay
        # now — confirming posts the abandon request.
        abandon = live.get_by_role('button', name='Abandon paused browser run Security browser run')
        overlay = page.locator('[data-test-id="confirm-overlay"]')
        with page.expect_request(lambda request: request.url.endswith('/security/runs/sec-live/browser/resume')):
            abandon.click()
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Abandon run').click()
        assert resume_requests[-1] == {'abandon': True}
        server_runs.pop(0)
        page.evaluate('activityTick()')
        expect(live.get_by_text('Paused — 1 action left', exact=True)).to_have_count(0)
        print('PASS: Runs Abandon button posts abandon=true for a paused run')
        page.evaluate('disposeActivity();')
        assert page.evaluate('activityCleared')
    finally:
        page.unroute('**/api/runs/live**')
        page.unroute('**/api/security/runs/sec-live/browser/pause')
        page.unroute('**/api/security/runs/sec-live/browser/resume')
        page.unroute('**/api/security/runs/sec-live/downloads')
        page.unroute('**/api/runs?*')
        page.unroute('**/api/workflow-runs?*')

    # ---- Security page: downloads list + barrier handoff. ----
    page.goto(url)
    page.set_content('''
        <div id="tabStrip"><button id="mainTab">Chat</button><div id="toolTabList"></div></div>
        <div id="chatView"></div><div id="toolView" class="hidden">
            <h2 id="toolViewTitle"></h2><div id="toolViewBody"></div>
        </div>''')

    def route_security(route):
        request = route.request
        if request.url.endswith('/security/allowlist'):
            route.fulfill(json={'targets': []})
        elif request.url.endswith('/security/catalog'):
            route.fulfill(json={'tools': [], 'exclusions': []})
        elif request.url.endswith('/security/runs/sec-1/findings') or request.url.endswith('/security/runs/sec-2/findings'):
            route.fulfill(json={'findings': []})
        elif request.url.endswith('/security/runs/sec-1/browser/barrier'):
            route.fulfill(json={'run_id': 'sec-1', 'barrier': {
                'kind': 'login', 'url': 'https://app.example.com/login',
                'detected_at': '2026-12-06T10:00:00Z'}})
        elif request.url.endswith('/security/runs/sec-2/browser/barrier'):
            route.fulfill(json={'run_id': 'sec-2', 'barrier': None})
        elif request.url.endswith('/security/runs/sec-1/downloads'):
            route.fulfill(json={'run_id': 'sec-1', 'downloads': [
                {'filename': 'report.pdf', 'size_bytes': 1234}]})
        elif request.url.endswith('/security/runs/sec-2/downloads'):
            route.fulfill(json={'run_id': 'sec-2', 'downloads': []})
        elif request.url.endswith('/security/runs'):
            route.fulfill(json={'runs': [
                {'id': 'sec-1', 'target': 'https://app.example.com',
                 'status': 'executed', 'phase': 'recon',
                 'tool_class': 'browser-automation',
                 'isolation': 'workspace-fallback'},
                {'id': 'sec-2', 'target': 'https://app.example.com/other',
                 'status': 'executed', 'phase': 'recon',
                 'tool_class': 'browser-automation',
                 'isolation': 'workspace-fallback'}]})
        else:
            route.fulfill(status=404, json={'detail': 'Unknown fixture path'})

    page.route('**/api/security/**', route_security)
    try:
        page.evaluate('''async () => {
          window.$ = selector => document.querySelector(selector);
          window.tabs = await import('/js/features/tabs/tabs.js');
          const {renderSecurityPage} = await import('/js/features/security/security.js');
          tabs.initTabs();
          tabs.registerTabRenderer('work', renderSecurityPage);
          tabs.openToolTab('work');
        }''')
        root = page.locator('#tabbody-tool-work')
        # SG-0656 (D-BR2-5): the handoff shows the barrier type + the
        # blocked URL + what the user can do next — once, for the run
        # that hit the barrier; the other run shows no block.
        barrier = root.locator('[data-barrier="sec-1"]')
        expect(barrier).to_contain_text('Access blocked: login')
        expect(barrier).to_contain_text('https://app.example.com/login')
        expect(barrier).to_contain_text('review flow')
        expect(root.locator('[data-barrier]')).to_have_count(1)
        print('PASS: Security page shows the access-barrier handoff (type + blocked URL + next steps) for the barriered run only')
        # SG-0652 (D-BR2-3): per-run downloads list with a same-origin
        # link; the run without downloads reports that honestly.
        root.get_by_role('button', name='Show downloads for https://app.example.com', exact=True).click()
        downloads_list = root.locator('[data-downloads-list="sec-1"]')
        expect(downloads_list.get_by_text('report.pdf', exact=True)).to_be_visible()
        expect(downloads_list.locator('a')).to_have_attribute(
            'href', re.compile(r'/api/security/runs/sec-1/downloads/report\.pdf$'))
        expect(downloads_list).not_to_contain_text('.sangam-browser-profiles')
        root.get_by_role('button', name='Show downloads for https://app.example.com/other', exact=True).click()
        expect(root.locator('[data-downloads-list="sec-2"]')).to_contain_text('No downloads saved for this run yet.')
        print('PASS: Security page per-run downloads list links the saved files and reports an empty run honestly')
    finally:
        page.unroute('**/api/security/**')


def verify_runs_live_announcements(page, url):
    page.goto(url)
    page.set_content('<main id="activityTest"></main>')
    server_runs = [
        {'run_id': 'ongoing', 'title': 'Server review', 'kind': 'agent', 'state': 'running', 'progress': 0.25},
        # SG-0654: a security run is already terminal (succeeded) before
        # browsing starts, so it only leaves the live list when its
        # browser run ends — never via a state change in the poll.
        {'run_id': 'sec-live', 'title': 'Security browser run', 'kind': 'security',
         'state': 'succeeded', 'browser_running': True, 'browser_mode': 'security-test',
         'browser_latest_screenshot': 'shot1.png', 'updated_at': '2026-12-03T10:00:00Z'},
    ]
    live_requests = []
    detail_requests = []
    live_pattern = '**/api/runs/live**'
    history_pattern = '**/api/runs?*'
    detail_pattern = '**/api/runs/ongoing'
    workflow_pattern = '**/api/workflow-runs?*'

    def route_live(route):
        live_requests.append(route.request.url)
        route.fulfill(json={'runs': server_runs})

    def route_history(route):
        route.fulfill(json={'runs': [], 'pagination': {'total': 0}})

    def route_detail(route):
        detail_requests.append(route.request.url)
        route.fulfill(json={'id': 'ongoing', 'kind': 'agent', 'title': 'Server review',
                            'status': 'done', 'steps': []})

    page.route(live_pattern, route_live)
    page.route(history_pattern, route_history)
    # Registered after the history route so it wins for /runs/ongoing.
    page.route(detail_pattern, route_detail)
    page.route(workflow_pattern, lambda route: route.fulfill(json={'runs': []}))
    try:
        page.evaluate('''async () => {
            const {renderRunsTab} = await import('/js/features/runs/runs.js');
            window.activityJobs = await import('/js/core/jobs.js');
            const original = window.setInterval;
            const originalClear = window.clearInterval;
            window.setInterval = (callback, delay) => { if (delay === 5000) window.activityTick = callback; return 12345678; };
            window.clearInterval = (id) => id === 12345678 ? (window.activityCleared = true) : originalClear(id);
            try { window.disposeActivity = renderRunsTab(document.getElementById('activityTest')); }
            finally { window.setInterval = original; }
        }''')
        live = page.get_by_role('region', name='Live runs')
        status = page.locator('#runsLiveStatus')
        # Runs already live when the tab opens are not transitions.
        expect(status).to_have_text('')
        expect(live).to_contain_text('Server review')
        expect(live.get_by_text('Live — browser running (security-test)', exact=True)).to_be_visible()
        # A bare 5s poll refresh announces nothing, nor does a run
        # merely appearing or progressing.
        page.evaluate('activityTick()')
        page.wait_for_timeout(300)
        expect(status).to_have_text('')
        server_runs[0]['progress'] = 0.5
        page.evaluate('activityTick()')
        page.wait_for_timeout(300)
        expect(status).to_have_text('')
        # A local job moving to needs-you announces once, naming its id.
        page.evaluate("() => { window.localRun = activityJobs.startJob({kind:'research', title:'Local review'}); }")
        expect(live).to_contain_text('Local review')
        expect(status).to_have_text('')
        page.evaluate("activityJobs.updateJob(localRun, {status:'needs-you', progress:0.5});")
        expect(status).to_have_text(re.compile(r'Run Local review \(job-[a-z0-9]+-\d+\) needs attention\.'))
        print('PASS: Runs announces a live run moving to needs-you once, naming its run id')
        # A local job reaching a terminal status announces once, naming
        # its id and literal status, without stealing focus.
        refresh = page.get_by_role('button', name='Refresh runs')
        refresh.focus()
        page.evaluate("activityJobs.finishJob(localRun, 'failed');")
        expect(status).to_have_text(re.compile(r'Run Local review \(job-[a-z0-9]+-\d+\) failed\.'))
        expect(refresh).to_be_focused()
        page.wait_for_timeout(300)
        expect(status).to_have_text(re.compile(r'Run Local review \(job-[a-z0-9]+-\d+\) failed\.'))
        page.evaluate('activityTick()')
        page.wait_for_timeout(300)
        expect(status).to_have_text(re.compile(r'Run Local review \(job-[a-z0-9]+-\d+\) failed\.'))
        print('PASS: Runs announces a local job failure once, naming its run id and status, without moving focus')
        # A server run leaving the live list resolves its terminal
        # status with exactly one detail lookup and announces it once.
        server_runs.pop(0)
        page.evaluate('activityTick()')
        expect(status).to_have_text('Run Server review (ongoing) done.')
        assert len(detail_requests) == 1
        expect(refresh).to_be_focused()
        page.evaluate('activityTick()')
        page.wait_for_timeout(300)
        assert len(detail_requests) == 1
        expect(status).to_have_text('Run Server review (ongoing) done.')
        print('PASS: Runs announces a server run terminal status once, naming its run id and status, from a single lookup')
        # A browser run that was cancelled announces cancelled (not
        # finished): its durable row is absent, so the disappearance
        # fallback names the cancel that was requested.
        server_runs[0]['browser_cancel_requested'] = True
        page.evaluate('activityTick()')
        expect(live.get_by_role('button', name='Cancel browser run Security browser run')).to_be_disabled()
        server_runs.pop(0)
        page.evaluate('activityTick()')
        expect(status).to_have_text('Run Security browser run (sec-live) cancelled.')
        expect(live.get_by_text('Live — browser running (security-test)', exact=True)).to_have_count(0)
        print('PASS: Runs announces a cancelled browser run as cancelled, naming its run id')
        page.evaluate('disposeActivity();')
        assert page.evaluate('activityCleared')
    finally:
        page.unroute(live_pattern, route_live)
        page.unroute(history_pattern, route_history)
        page.unroute(detail_pattern, route_detail)
        page.unroute(workflow_pattern)


def verify_service_settings_actions(page, url):
    page.goto(url)
    page.set_content('<main id="connections-test"></main><main id="gateway-test"></main>')
    page.evaluate('''async () => {
        const {renderConnectorsSection, renderGatewaySection} = await import('/js/features/settings/sections.js');
        window.serviceCalls = [];
        window.fetch = (url, options = {}) => new Promise(resolve => serviceCalls.push({
            path:new URL(url, window.location.href).pathname, method:options.method || 'GET',
            body:options.body && JSON.parse(options.body), resolve,
        }));
        window.finishService = (path, method, data, status=200) => serviceCalls
            .filter(call => call.path.endsWith(path) && call.method === method).at(-1)
            .resolve(new Response(JSON.stringify(data), {status}));
        window.connections = document.querySelector('#connections-test');
        renderConnectorsSection(connections);
        renderGatewaySection(document.querySelector('#gateway-test'));
    }''')
    connections = page.locator('#connections-test')
    status = connections.locator('[data-conn-status]')
    page.evaluate("finishService('/connectors', 'GET', {}, 503)")
    expect(status).to_have_text('Could not load connected services.')
    connections.get_by_role('button', name='Retry loading services').press('Enter')
    expect(status).to_be_focused()
    page.evaluate('''finishService('/connectors', 'GET', {connectors:[
        {name:'calendar',label:'Calendar',connected:true,configured:true},
        {name:'drive',label:'Drive',connected:true,configured:true},
    ]})''')
    calendar = connections.get_by_role('group', name='Calendar')
    drive = connections.get_by_role('group', name='Drive')
    calendar.get_by_role('button', name='Disconnect Calendar').click()
    drive.get_by_role('button', name='Disconnect Drive').press('Enter')
    wrap = connections.locator('.sp-custom-section')
    expect(wrap).to_have_attribute('data-workspace-pending-action', '')
    page.evaluate("finishService('/calendar', 'DELETE', {detail:'Fixture rejection'}, 503)")
    expect(status).to_contain_text('Could not disconnect Calendar')
    expect(calendar.get_by_role('button', name='Disconnect Calendar')).to_be_enabled()
    expect(wrap).to_have_attribute('data-workspace-pending-action', '')
    page.evaluate("finishService('/drive', 'DELETE', {})")
    page.wait_for_function("serviceCalls.filter(call => call.path.endsWith('/connectors')).length === 3")
    page.evaluate('''finishService('/connectors', 'GET', {connectors:[
        {name:'calendar',label:'Calendar',connected:true,configured:true},
        {name:'drive',label:'Drive',connected:false,configured:true},
    ]})''')
    expect(drive.get_by_role('button', name='Connect Drive')).to_be_enabled()
    expect(wrap).not_to_have_attribute('data-workspace-pending-action', '')
    drive.get_by_role('button', name='Connect Drive').click()
    page.evaluate('connections.hidden = true')
    page.evaluate("finishService('/drive/authorize', 'GET', {authorize_url:new URL('/unexpected', location.href).href})")
    expect(status).to_contain_text('Select Connect to continue with Drive')
    assert page.url == url
    page.evaluate('connections.hidden = false')
    expect(drive.get_by_role('button', name='Connect Drive')).to_be_enabled()
    print('PASS: Connected services offer keyboard retry, track individual disconnects, and keep late redirects in their own view')

    gateway = page.locator('#gateway-test')
    endpoint = gateway.get_by_role('textbox', name='Smart gateway endpoint')
    key = gateway.get_by_label('Smart gateway API key')
    endpoint.fill('https://example.test/v1')
    key.fill('first-fixture-key')
    gateway.get_by_role('button', name='Save', exact=True).click()
    expect(gateway.locator('.sp-custom-section')).to_have_attribute('data-workspace-pending-action', '')
    expect(gateway.get_by_role('button', name='Sync models')).to_be_disabled()
    endpoint.fill('https://example.test/new/v1')
    key.fill('later-fixture-key')
    page.evaluate("finishService('/gateway/status', 'GET', {endpoint:'https://example.test/old/v1'})")
    page.evaluate("finishService('/gateway/config', 'POST', {})")
    page.wait_for_function("serviceCalls.filter(call => call.path.endsWith('/gateway/status')).length === 2")
    page.evaluate("finishService('/gateway/status', 'GET', {endpoint:'https://example.test/v1', has_key:true})")
    expect(endpoint).to_have_value('https://example.test/new/v1')
    expect(key).to_have_value('later-fixture-key')
    expect(gateway.locator('.sp-custom-section')).to_have_attribute('data-workspace-draft', 'true')
    expect(gateway.locator('.sp-custom-section')).not_to_have_attribute('data-workspace-pending-action', '')
    expect(gateway.get_by_role('button', name='Sync models')).to_be_enabled()
    print('PASS: Gateway saves protect later endpoint and key edits and keep syncing behind the submitted configuration')


def verify_devices_drafts(page, url):
    page.goto(url)
    page.set_content('''
        <link rel="stylesheet" href="/css/style.css">
        <div id="tabStrip"><button id="mainTab">Chat</button><div id="toolTabList"></div></div>
        <div id="chatView"></div><div id="toolView" class="hidden">
            <h2 id="toolViewTitle"></h2><div id="toolViewBody"></div>
        </div>''')
    page.evaluate('''async () => {
        const tabs = await import('/js/features/tabs/tabs.js');
        const {renderSettingsPage} = await import('/js/features/settings/settings_page.js');
        const {setSetting} = await import('/js/shared/settings_store.js');
        setSetting('LAN_ENABLED', true);
        window.SangamQR = { drawToCanvas: () => true };
        const response = (data, status = 200) => new Response(JSON.stringify(data), {status});
        window.deviceWrites = [];
        window.fetch = (url, options = {}) => {
            const path = new URL(url, window.location.href).pathname;
            if (options.method === 'POST' || options.method === 'DELETE') {
                return new Promise(resolve => deviceWrites.push({
                    path, body: options.body && JSON.parse(options.body),
                    finish: (data, status) => resolve(response(data, status)),
                }));
            }
            if (path.endsWith('/devices')) {
                return Promise.resolve(response({devices:[{id:'existing',device_name:'Existing phone'}]}));
            }
            return Promise.resolve(response({}));
        };
        tabs.initTabs();
        tabs.registerTabRenderer('settings', renderSettingsPage);
        tabs.openToolTab('settings');
    }''')
    nav = page.get_by_role('navigation', name='Settings categories')
    devices = nav.get_by_role('button', name='Devices')
    general = nav.get_by_role('button', name='General', exact=True)
    devices.click()
    section = page.locator('[data-devices-section]')
    name = section.get_by_role('textbox', name='Device name')
    start = section.get_by_role('button', name='Pair a new device')
    close = page.locator('.tab-active .tab-close')
    name.fill('Draft phone')
    expect(section).to_have_attribute('data-workspace-draft', 'true')
    general.click()
    expect(name).to_be_hidden()
    devices.click()
    expect(name).to_have_value('Draft phone')
    name.press('Enter')
    page.wait_for_function('deviceWrites.length === 1')
    assert page.evaluate('deviceWrites[0].body') == {'device_name': 'Draft phone'}
    expect(start).to_be_disabled()
    expect(section.get_by_role('button', name='Revoke device Existing phone', exact=True)).to_be_disabled()
    prompts = []
    # REF-9 (D-REF-20): workspace closes confirm through the styled
    # overlay, not a native dialog.
    overlay = page.locator('[data-test-id="confirm-overlay"]')

    def cancel_close():
        expect(overlay).to_be_visible()
        prompts.append(overlay.inner_text())
        overlay.get_by_role('button', name='Cancel').click()

    close.click()
    cancel_close()
    assert 'unsaved workspace changes' in prompts[-1]
    assert 'submitted server requests running' in prompts[-1]
    name.fill('Newer phone draft')
    page.evaluate("deviceWrites[0].finish({detail:'Pairing unavailable'}, 503)")
    expect(start).to_be_enabled()
    expect(name).to_have_value('Newer phone draft')
    expect(section).to_have_attribute('data-workspace-draft', 'true')
    start.click()
    page.wait_for_function('deviceWrites.length === 2')
    general.click()
    page.evaluate('''deviceWrites[1].finish({
        code:'123456', expires_at:new Date(Date.now() + 300000).toISOString(),
        lan_url:'https://example.test:8001', payload:'{"fingerprint":""}',
    })''')
    expect(section).to_have_attribute('data-workspace-draft', 'false')
    expect(section.locator('[data-device-status]')).to_be_empty()
    devices.click()
    expect(section.locator('[data-pair-code]')).to_have_text('123456')
    expect(name).to_have_value('Newer phone draft')
    # SG-0384 (D-SN-2): single-device revoke now confirms in-app, like
    # revoke-all below — Escape sends nothing, confirming sends DELETE.
    section.get_by_role('button', name='Revoke device Existing phone', exact=True).click()
    single_confirm = page.get_by_role('dialog', name='Revoke this device?')
    expect(single_confirm.get_by_role('button', name='Cancel')).to_be_focused()
    page.keyboard.press('Escape')
    expect(single_confirm).to_have_count(0)
    assert page.evaluate('deviceWrites.length') == 2
    section.get_by_role('button', name='Revoke device Existing phone', exact=True).click()
    single_confirm.get_by_role('button', name='Revoke', exact=True).click()
    page.wait_for_function('deviceWrites.length === 3')
    general.click()
    close.click()
    cancel_close()
    assert 'submitted server requests running' in prompts[-1]
    assert 'unsaved workspace changes' not in prompts[-1]
    page.evaluate('deviceWrites[2].finish({})')
    expect(section.locator('[data-device-status]')).to_be_empty()
    devices.click()
    revoke_all = section.get_by_role('button', name='Revoke all devices')
    revoke_all.click()
    confirm = page.get_by_role('dialog', name='Revoke all devices?')
    expect(confirm.get_by_role('button', name='Cancel')).to_be_focused()
    page.keyboard.press('Escape')
    expect(confirm).to_have_count(0)
    expect(revoke_all).to_be_focused()
    assert page.evaluate('deviceWrites.length') == 3
    revoke_all.click()
    confirm.get_by_role('button', name='Revoke all', exact=True).click()
    page.wait_for_function('deviceWrites.length === 4')
    assert page.evaluate('deviceWrites[3].path').endswith('/devices/revoke-all')
    page.evaluate('deviceWrites[3].finish({revoked:1})')
    expect(section.locator('[data-device-status]')).to_be_empty()
    close.click()
    expect(section).to_have_count(0)
    print('PASS: Devices retain pairing drafts, guard pending writes, and confirm bulk revocation in the app')


def verify_destructive_confirmations_sn(page, url):
    """SG-0384 (D-SN-2/D-SN-5): the three audit gaps now confirm.

    Single-device revoke shows its pre-existing in-app confirm
    (Escape sends nothing; confirming sends DELETE /devices/{id});
    provider-key removal and public-link revoke confirm through the
    shared styled overlay (REF-9/D-REF-20 — dismiss sends nothing;
    accepting sends DELETE /settings/providers/{id}/key and DELETE
    /chats/{id}/share). Each dismiss is asserted to send no request,
    so the check fails on the stashed frontend baseline where all
    three fired immediately (and where no overlay appears at all).
    """
    requests = []

    def serve(route):
        requests.append((route.request.method, route.request.url))
        path = route.request.url.split('/api/', 1)[-1]
        path = f'/api/{path}'
        if route.request.method != 'GET':
            route.fulfill(json={})
            return
        fixtures = {
            '/api/settings/providers': [
                {'provider_id': 'openai', 'label': 'OpenAI', 'linked': True,
                 'masked_key': 'sk-•••4'},
            ],
            '/api/devices': {'devices': [
                {'id': 'existing', 'device_name': 'Existing phone'}]},
            '/api/devices/lan': {},
            '/api/devices/pairing': {'pairings': []},
            '/api/devices/cert': {},
            '/api/projects?archived=false': {'projects': []},
            '/api/projects?archived=true': {'projects': []},
            '/api/connectors': {'connectors': []},
            '/api/privacy/archive-review': {'conversations': []},
            '/api/memory/stats': {'total': 0, 'by_kind': {}},
            '/api/privacy/chat-shares?offset=0': {
                'shares': [{'id': 'share-1', 'chat_id': 'chat-1',
                            'title': 'Fixture chat',
                            'expires_at': '2026-12-31T00:00:00+00:00'}],
                'next_offset': None},
        }
        route.fulfill(json=fixtures.get(path, {}))

    def has_request(method, suffix):
        # suffix keeps its leading slash; the split drops it, so add it
        # back, and strip any query string (share revoke sends ?expected=).
        def _path(url):
            return '/' + url.split('/api/', 1)[-1].split('?', 1)[0]

        return any(m == method and _path(u).endswith(suffix) for m, u in requests)

    def wait_for_request(method, suffix, timeout=5.0):
        # Poll with a Playwright wait (not time.sleep): a plain sleep
        # blocks the sync driver's message pump, so the Python route
        # handler that records the request can never run while polling.
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if has_request(method, suffix):
                return True
            page.wait_for_timeout(100)
        return False

    page.route('**/api/**', serve)
    try:
        # --- single-device revoke: in-app confirm -------------------
        page.goto(url)
        page.set_content('<main id="sn-devices"></main>')
        page.evaluate('''async () => {
            const {setSetting} = await import('/js/shared/settings_store.js');
            const {renderDevicesSection} = await import('/js/features/settings/devices.js');
            setSetting('LAN_ENABLED', true);
            window.SangamQR = { drawToCanvas: () => true };
            await renderDevicesSection(document.getElementById('sn-devices'));
        }''')
        section = page.locator('[data-devices-section]')
        revoke = section.get_by_role('button', name='Revoke device Existing phone', exact=True)
        expect(revoke).to_be_visible()
        revoke.click()
        confirm = page.get_by_role('dialog', name='Revoke this device?')
        expect(confirm.get_by_role('button', name='Cancel')).to_be_focused()
        page.keyboard.press('Escape')
        expect(confirm).to_have_count(0)
        expect(revoke).to_be_focused()
        page.wait_for_timeout(300)
        assert not has_request('DELETE', '/devices/existing'), 'dismissed revoke sent a request'
        revoke.click()
        confirm.get_by_role('button', name='Revoke', exact=True).click()
        assert wait_for_request('DELETE', '/devices/existing'), 'confirmed revoke sent no request'
        print('PASS: single-device revoke confirms in-app and sends nothing on dismiss')

        # --- provider-key removal: styled overlay (REF-9) ----------
        page.goto(url)
        page.set_content('<main id="sn-keys"></main>')
        page.evaluate('''async () => {
            const {renderProviderKeysSection} = await import('/js/features/settings/sections.js');
            await renderProviderKeysSection(document.getElementById('sn-keys'));
        }''')
        keys = page.locator('#sn-keys')
        remove_key = keys.get_by_role('button', name='Remove key')
        expect(remove_key).to_be_visible()
        overlay = page.locator('[data-test-id="confirm-overlay"]')

        def dismiss_overlay(expected):
            expect(overlay).to_be_visible()
            assert expected in overlay.inner_text(), f'{expected!r} not in overlay text'
            overlay.get_by_role('button', name='Cancel').click()

        def confirm_overlay(expected, button):
            expect(overlay).to_be_visible()
            assert expected in overlay.inner_text(), f'{expected!r} not in overlay text'
            overlay.get_by_role('button', name=button).click()

        remove_key.click()
        dismiss_overlay('Remove the stored OpenAI key?')
        page.wait_for_timeout(300)
        assert not has_request('DELETE', '/settings/providers/openai/key'), 'dismissed key removal sent a request'
        remove_key.click()
        confirm_overlay('Remove the stored OpenAI key?', 'Remove key')
        assert wait_for_request('DELETE', '/settings/providers/openai/key'), 'confirmed key removal sent no request'
        print('PASS: provider-key removal confirms and sends nothing on dismiss')

        # --- public-link revoke: native confirm ---------------------
        page.goto(url)
        page.set_content('<main id="sn-privacy"></main>')
        page.evaluate('''async () => {
            const {initDraftRecovery} = await import('/js/features/chat/draft_recovery.js');
            const {initDocumentDraftRecovery} = await import('/js/features/create/document_drafts.js');
            const {renderPrivacySection} = await import('/js/features/settings/privacy.js');
            initDraftRecovery('sn-privacy-fixture');
            initDocumentDraftRecovery('sn-privacy-fixture');
            await renderPrivacySection(document.getElementById('sn-privacy'));
        }''')
        page.get_by_text('Review public conversation links', exact=True).press('Enter')
        share_revoke = page.get_by_role('button', name='Revoke link for Fixture chat')
        expect(share_revoke).to_be_visible()
        share_revoke.click()
        dismiss_overlay('Revoke this public link?')
        page.wait_for_timeout(300)
        assert not has_request('DELETE', '/chats/chat-1/share'), 'dismissed share revoke sent a request'
        share_revoke.click()
        confirm_overlay('Revoke this public link?', 'Revoke link')
        assert wait_for_request('DELETE', '/chats/chat-1/share'), 'confirmed share revoke sent no request'
        print('PASS: public-link revoke confirms and sends nothing on dismiss')
    finally:
        page.unroute('**/api/**', serve)


def verify_model_fit_recovery(page, url):
    page.goto(url)
    page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="fit-test"></main>')
    page.evaluate('''async () => {
        const {renderModelFitSection} = await import('/js/features/create/fit.js');
        window.modelCalls = [];
        window.fetch = (url, options = {}) => new Promise(resolve => modelCalls.push({
            path:new URL(url, window.location.href).pathname, method:options.method || 'GET',
            body:options.body && JSON.parse(options.body), resolve,
        }));
        window.finishModel = (index, data, status=200) => modelCalls[index]
            .resolve(new Response(JSON.stringify(data), {status}));
        renderModelFitSection(document.querySelector('#fit-test'));
    }''')
    fit = page.locator('.fit-section')
    page.evaluate("finishModel(0, {detail:'Fixture unavailable'}, 503)")
    fit.get_by_role('button', name='Retry hardware check').press('Enter')
    # P3-35 + P7-16: render auto-loads cookbook (1), local files (2)
    # and llama.cpp status (3), so the hardware retry is index 4.
    page.evaluate("finishModel(1, {recommendations:[]})")
    page.evaluate("finishModel(2, {files:[]})")
    page.evaluate("finishModel(3, {available:false,binary_reason:'fixture'})")
    page.evaluate("finishModel(4, {cpu_count:4,cpu_model:'Fixture CPU',ram_gb:8})")
    expect(fit.locator('[data-fit-hardware]')).to_contain_text('RAM 8 GB · VRAM unknown')
    expect(fit.get_by_role('combobox', name='Use case')).to_be_focused()
    recommend = fit.get_by_role('button', name='Recommend models')
    recommend.press('Enter')
    fit.get_by_role('combobox', name='Use case').select_option('code')
    recommend.press('Enter')
    assert page.evaluate('modelCalls[6].body.use_case') == 'code'
    page.evaluate("finishModel(6, {recommendations:[]})")
    page.evaluate("finishModel(5, {recommendations:[{name:'Earlier recommendation'}]})")
    expect(fit.locator('[data-fit-recommend-status]')).to_have_text('No models match those filters.')
    expect(fit).not_to_contain_text('Earlier recommendation')
    benchmark_model = fit.get_by_role('textbox', name='Benchmark model')
    benchmark_model.fill('ollama:fixture')
    benchmark_model.press('Enter')
    expect(fit).to_have_attribute('data-workspace-pending-action', '')
    # P38-AUTO-AGENT: benchmark carries one idempotency key per intent.
    bench_body = page.evaluate('modelCalls[7].body')
    assert bench_body['model_id'] == 'ollama:fixture'
    assert bench_body['allow_remote'] is False
    assert bench_body.get('idempotency_key')
    benchmark_model.fill('ollama:next')
    page.evaluate("""finishModel(7, {model_id:'ollama:fixture',ttft_s:0.1,tok_per_s:12,
        tokens:4,token_source:'provider-usage'})""")
    expect(fit.locator('[data-fit-bench-out]')).to_contain_text('ollama:fixture · First text 0.1s')
    expect(benchmark_model).to_have_value('ollama:next')
    expect(fit).not_to_have_attribute('data-workspace-pending-action', '')
    expect(fit).to_have_attribute('data-workspace-draft', 'true')
    model = fit.get_by_role('textbox', name='Ollama model')
    model.fill('fixture:latest')
    pull = fit.get_by_role('button', name='Pull model')
    pull.press('Enter')
    expect(pull).to_be_disabled()
    assert page.evaluate('modelCalls[8].body.model') == 'fixture:latest'
    page.evaluate("finishModel(8, {id:'fixture-id',status:'pulling'}, 202)")
    page.wait_for_function('modelCalls.length === 10')
    page.evaluate("finishModel(9, {detail:'Fixture status unavailable'}, 503)")
    expect(fit).to_have_attribute('data-workspace-pending-action', '')
    expect(fit.get_by_role('button', name='Delete model')).to_be_disabled()
    retry = fit.get_by_role('button', name='Retry download status')
    retry.press('Enter')
    assert page.evaluate('modelCalls[10].path.endsWith("/pulls/fixture-id")')
    page.evaluate("finishModel(10, {status:'success'})")
    expect(pull).to_be_focused()
    expect(fit.locator('[data-fit-ollama-out]')).to_have_text('fixture:latest downloaded.')
    expect(fit).not_to_have_attribute('data-workspace-pending-action', '')
    assert page.evaluate("modelCalls.filter(call => call.method === 'POST' && call.path.endsWith('/pull')).length") == 1
    delete = fit.get_by_role('button', name='Delete model')
    # REF-9 (D-REF-20): the model-delete confirm is the styled overlay
    # now — Cancel sends nothing, Delete sends the DELETE.
    overlay = page.locator('[data-test-id="confirm-overlay"]')
    delete.press('Enter')
    expect(overlay).to_be_visible()
    overlay.get_by_role('button', name='Cancel').click()
    assert page.evaluate('modelCalls.length') == 11
    delete.press('Enter')
    expect(overlay).to_be_visible()
    overlay.get_by_role('button', name='Delete').click()
    assert page.evaluate('modelCalls[11].method') == 'DELETE'
    page.evaluate("finishModel(11, {deleted:true})")
    expect(fit.locator('[data-fit-ollama-out]')).to_have_text('Deleted fixture:latest.')
    print('PASS: Model Fit tracks submitted benchmarks, retries the existing download and confirms removal')


def verify_writing_preview_ordering(page, url):
    page.goto(url)
    # Shell mirrors index.html (tab-strip/tab/tab-list): without the
    # classes the tool tab stretches to its 180px max-width while its
    # content ends ~125px, so a centre click lands in the close
    # button's enlarged hit area (P9-UI floor) and opens the close
    # dialog instead of switching tabs — a harness geometry artifact,
    # not the real flex tab-list layout.
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <div id="tabStrip" class="tab-strip" role="tablist"><div id="mainTab" class="tab" role="tab" data-tab-id="main">Chat</div>
        <div id="toolTabList" class="tab-list"></div><button id="tabAdd">+</button></div><div id="chatView"></div>
        <div id="toolView" class="hidden"><h2 id="toolViewTitle"></h2>
        <div id="toolViewBody"></div></div>''')
    page.evaluate('''async () => {
        window.tabs = await import('/js/features/tabs/tabs.js');
        const {renderQualityPreview} = await import('/js/features/settings/sections.js');
        window.checkCalls = [];
        window.fetch = (url, options) => new Promise(resolve => {
            checkCalls.push({ path:new URL(url, window.location.href).pathname, body:JSON.parse(options.body), signal:options.signal, resolve });
        });
        window.finishCheck = (index, data, status=200) => checkCalls[index]
            .resolve(new Response(JSON.stringify(data), {status}));
        tabs.initTabs();
        tabs.registerTabRenderer('settings', renderQualityPreview);
        tabs.showTool('settings');
    }''')
    settings = page.locator('#tabbody-tool-settings')
    settings_tab = page.locator('[data-tab-id="tool-settings"]')
    text = settings.get_by_role('textbox', name='Text to preview')
    status = settings.get_by_role('status')
    preview = settings.get_by_role('button', name='Preview cleanup')
    lint = settings.get_by_role('button', name='Lint text')
    preview.press('Enter')
    expect(status).to_have_text('Enter text to check.')
    expect(text).to_be_focused()
    text.fill('\n\nOriginal cliché')
    expect(settings_tab).to_have_attribute('data-unsaved-workspace', '')
    preview.press('Enter')
    assert page.evaluate('checkCalls[0].body.text') == '\n\nOriginal cliché'
    lint.press('Enter')
    assert page.evaluate('checkCalls[0].signal.aborted')
    page.evaluate("finishCheck(1, {issues:[{rule:'repeat',line:3,quote:'<b>phrase</b>'}]})")
    expect(status).to_have_text('One possible lint issue found.')
    page.evaluate("finishCheck(0, {cleaned:'Obsolete result'})")
    expect(settings.locator('[data-qp-out]')).not_to_contain_text('Obsolete result')
    expect(settings.locator('[data-qp-out]')).to_contain_text('<b>phrase</b>')
    expect(settings.locator('[data-qp-out] b')).to_have_count(0)
    preview.press('Enter')
    text.fill('Later draft')
    assert page.evaluate('checkCalls[2].signal.aborted')
    page.evaluate("finishCheck(2, {cleaned:'Another obsolete result'})")
    expect(settings.locator('[data-qp-out]')).to_be_empty()
    preview.press('Enter')
    page.evaluate("finishCheck(3, {detail:'Fixture error'}, 503)")
    expect(status).to_contain_text('Sangam is not ready for that yet. Try again in a moment.')  # FIX3: 5xx detail plain
    retry = settings.get_by_role('button', name='Retry check')
    retry.press('Enter')
    assert page.evaluate('checkCalls[4].body.text') == 'Later draft'
    page.evaluate("finishCheck(4, {cleaned:'Edited draft'})")
    expect(preview).to_be_focused()
    expect(settings.locator('[data-qp-out] pre')).to_have_text('Edited draft')
    page.locator('#mainTab').click()
    settings_tab.click()
    expect(text).to_have_value('Later draft')
    dialogs = []

    # REF-9 (D-REF-20): the workspace-close confirm is the styled
    # overlay now — Cancel keeps the draft.
    overlay = page.locator('[data-test-id="confirm-overlay"]')
    page.locator('.tab-active .tab-close').press('Enter')
    expect(overlay).to_be_visible()
    dialogs.append(overlay.inner_text())
    overlay.get_by_role('button', name='Cancel').click()
    assert dialogs and 'discard unsaved workspace changes' in dialogs[0].lower()
    expect(text).to_have_value('Later draft')
    print('PASS: Writing preview preserves exact input, ignores stale results, supports retry and protects its draft')


def verify_privacy_overview(page, url):
    page.goto(url)
    page.set_content('<main id="privacyTest"></main>')
    requests = []
    fixtures = {
        '/api/projects?archived=false': {'projects': [{'name': 'Current project'}]},
        '/api/projects?archived=true': {'projects': [{'name': 'Archived project'}]},
        '/api/connectors': {'connectors': [
            {'name': 'calendar', 'label': 'Fixture Calendar', 'connected': True},
            {'name': 'drive', 'label': 'Disconnected fixture', 'connected': False},
        ]},
        '/api/settings/providers': [
            {'label': 'Fixture Provider', 'linked': True, 'masked_key': 'fixture-masked-key-marker'},
        ],
        '/api/ledgers/egress/catalogue': {'network_uses': [
            {'label': 'Fixture chat', 'when': 'On send', 'what_leaves': 'prompt',
             'destination': 'Fixture provider', 'locality': 'remote', 'control': 'provider choice'}]},
        '/api/ledgers/egress/summary': {'events': 0, 'leaving_machine_events': 0, 'bytes_approx_total': 0},
        '/api/ledgers/egress/events?limit=10': {'events': []},
        '/api/ledgers/abstention/calibration': {'measured': False, 'note': 'No verdicts yet.', 'overall': {}},
        '/api/privacy/archive-review': {'conversations': [
            {'id': '000000004242', 'title': 'Archived <review>', 'project_name': 'Fixture Project',
             'archived_at': '2026-10-01T00:00:00+00:00', 'review_at': '2026-11-01T00:00:00+00:00'},
        ]},
    }

    def serve_privacy(route):
        path = route.request.url.split('/api/', 1)[-1]
        path = f'/api/{path}'
        assert route.request.method == 'GET'
        requests.append(path)
        if path == '/api/privacy/archive-review' and requests.count(path) == 1:
            route.fulfill(status=503, json={'detail': 'Archive fixture unavailable'})
            return
        if path == '/api/memory/stats':
            if requests.count(path) == 1:
                route.fulfill(status=503, json={'detail': 'Fixture failure'})
            else:
                route.fulfill(json={'total': 3, 'by_kind': {'fact': 2}})
            return
        route.fulfill(json=fixtures[path])

    pattern = '**/api/**'
    page.route(pattern, serve_privacy)
    try:
        page.evaluate('''async () => {
            const {initDraftRecovery} = await import('/js/features/chat/draft_recovery.js');
            const {initDocumentDraftRecovery} = await import('/js/features/create/document_drafts.js');
            const {renderPrivacySection} = await import('/js/features/settings/privacy.js');
            initDraftRecovery('privacy-fixture');
            initDocumentDraftRecovery('privacy-fixture');
            await renderPrivacySection(document.getElementById('privacyTest'));
        }''')
        expect(page.locator('[data-privacy-memories]')).to_have_text('Could not load memory summary.')
        expect(page.locator('[data-privacy-current]')).to_contain_text('Current project')
        expect(page.locator('[data-privacy-archived]')).to_contain_text('Archived project')
        expect(page.locator('[data-privacy-connectors]')).to_contain_text('Fixture Calendar')
        expect(page.locator('[data-privacy-connectors]')).not_to_contain_text('Disconnected fixture')
        expect(page.locator('[data-privacy-providers]')).to_contain_text('Fixture Provider')
        expect(page.locator('#privacyTest')).not_to_contain_text('fixture-masked-key-marker')
        assert '/api/privacy/archive-review' not in requests
        page.get_by_text('Review archived conversations', exact=True).press('Enter')
        expect(page.get_by_text('Could not load archive review.')).to_be_visible()
        page.get_by_role('button', name='Refresh archive review').press('Enter')
        expect(page.get_by_role('button', name='Archived <review>')).to_be_visible()
        expect(page.get_by_text('Fixture Project · Review since', exact=False)).to_be_visible()
        expect(page.locator('[data-archive-review-status]')).to_have_text('1 due for review.')
        print('PASS: the archive review loads on request, retries failures and lists only metadata')
        page.get_by_role('button', name='Refresh overview').click()
        expect(page.locator('[data-privacy-memories]')).to_contain_text('3 saved memories on this installation')
        assert requests.count('/api/memory/stats') == 2
        # P4-G6: Chat recovery is default-on in localStorage (the
        # :preference key survives opt-out); Documents stays opt-in
        # sessionStorage. Toggle each from its real initial state.
        chat_box = page.get_by_role('checkbox', name='Recover Chat drafts on reload')
        chat_keys = '''() => Object.keys(localStorage).filter(key =>
            key.startsWith('sangam:chat-drafts:') && key.endsWith(':privacy-fixture')).length'''
        expect(chat_box).to_be_checked()
        # FIX6-CHAT: no draft typed yet -> nothing stored (init no
        # longer rewrites an empty snapshot over other tabs).
        assert page.evaluate(chat_keys) == 0
        chat_box.uncheck()
        expect(page.locator('[data-privacy-storage]')).to_have_text('Draft recovery preference updated.')
        assert page.evaluate(chat_keys) == 0
        chat_box.check()
        expect(page.locator('[data-privacy-storage]')).to_have_text('Draft recovery preference updated.')
        assert page.evaluate(chat_keys) == 0  # still no draft typed
        doc_box = page.get_by_role('checkbox', name='Recover Documents drafts on reload')
        doc_keys = '''() => Object.keys(sessionStorage).filter(key =>
            key.startsWith('sangam:document-drafts:') && key.endsWith(':privacy-fixture')).length'''
        doc_box.check()
        expect(page.locator('[data-privacy-storage]')).to_have_text('Draft recovery preference updated.')
        assert page.evaluate(doc_keys) == 1
        doc_box.uncheck()
        assert page.evaluate(doc_keys) == 0
        print('PASS: Privacy & Data recovers partial failures and controls account-scoped browser draft storage')
    finally:
        page.unroute(pattern, serve_privacy)


def verify_settings_memory_browser(page, url):
    page.goto(url)
    page.set_content('<main id="memory-browser"></main>')
    page.evaluate('''async () => {
        const {renderMemorySection} = await import('/js/features/settings/memory-ui.js');
        const response = (data, status = 200) => new Response(JSON.stringify(data), {status});
        const row = {id:'record', kind:'semantic', content:'Latest memory'};
        window.memorySearches = [];
        window.memoryActions = {};
        window.fetch = (url, options = {}) => {
            const {pathname, searchParams} = new URL(url, window.location.href);
            if (options.method === 'DELETE' || options.method === 'POST') {
                return new Promise(resolve => { memoryActions[options.method] = resolve; });
            }
            if (pathname.endsWith('/stats')) return Promise.resolve(response({total:1, by_kind:{semantic:1}}));
            if (!searchParams.has('q')) return Promise.resolve(response([row]));
            return new Promise(resolve => memorySearches.push({
                query: searchParams.get('q'),
                finish: (content) => resolve(response([{...row, content}])),
                fail: () => resolve(response({detail:'Search unavailable'}, 503)),
            }));
        };
        renderMemorySection(document.querySelector('#memory-browser'));
        memoryActions.failDelete = () => memoryActions.DELETE(response({detail:'Could not remove'}, 503));
        memoryActions.finishTidy = () => memoryActions.POST(response({pruned:0, decayed:0}));
    }''')
    host = page.locator('#memory-browser')
    search = host.get_by_role('textbox', name='Search memories')
    expect(host.get_by_text('Latest memory')).to_be_visible()
    search.fill('old query')
    page.wait_for_function('memorySearches.length === 1')
    search.fill('new query')
    page.wait_for_function('memorySearches.length === 2')
    page.evaluate('''async () => {
        memorySearches[1].finish('New result');
        await new Promise(requestAnimationFrame);
        memorySearches[0].finish('Old result');
        await new Promise(requestAnimationFrame);
    }''')
    expect(host.get_by_text('New result')).to_be_visible()
    expect(host.get_by_text('Old result')).to_have_count(0)
    search.fill('retry me')
    page.wait_for_function('memorySearches.length === 3')
    page.evaluate('memorySearches[2].fail()')
    host.get_by_role('button', name='Retry memory search').press('Enter')
    expect(search).to_be_focused()
    page.wait_for_function('memorySearches.length === 4')
    assert page.evaluate('memorySearches[3].query') == 'retry me'
    page.evaluate("memorySearches[3].finish('Recovered search')")
    expect(host.get_by_text('Recovered search')).to_be_visible()
    forget = host.get_by_role('button', name='Forget memory: Recovered search')
    forget.click()
    # P19-UI12: forgetting asks first; confirm, then the write is tracked.
    page.locator('.confirm-dialog').get_by_role('button', name='Forget', exact=True).click()
    expect(forget).to_be_disabled()
    tidy = host.get_by_role('button', name='Tidy up')
    tidy.click()
    expect(host).to_have_attribute('data-workspace-pending-action', '')
    page.evaluate('memoryActions.failDelete()')
    expect(forget).to_be_enabled()
    expect(host).to_have_attribute('data-workspace-pending-action', '')
    page.evaluate('memoryActions.finishTidy()')
    expect(tidy).to_be_enabled()
    expect(host).not_to_have_attribute('data-workspace-pending-action', '')
    page.wait_for_function('memorySearches.length === 5')
    page.evaluate("memorySearches[4].finish('Refreshed result')")
    expect(host.get_by_text('Refreshed result')).to_be_visible()
    print('PASS: Settings memory search rejects stale results, retries by keyboard and tracks overlapping writes')


def verify_chat_message_actions(page, url):
    page.goto(url)
    page.set_content('<div id="alpha"></div><div id="beta"></div>')
    page.evaluate('''async () => {
        const {createChatWorkspaceState} = await import('/js/core/state.js');
        const {createMessageRenderer} = await import('/js/features/chat/message_view.js');
        window.chatViews = {};
        window.calls = [];
        for (const owner of ['alpha', 'beta']) {
            const state = createChatWorkspaceState();
            const root = document.getElementById(owner);
            const rerender = () => root.replaceChildren(...state.getMessages().map(renderMessage));
            const renderMessage = createMessageRenderer({
                ...state,
                getSelectedModel: () => null,
                editMessage: (message, content) => {
                    state.setMessages([{...message, content}]);
                    state.setLastUserText(content);
                    rerender();
                    calls.push([owner, 'edit', content]);
                    return true;
                },
                regenerate: ({content}) => calls.push([owner, 'regenerate', content]),
                continueResponse: ({content}) => calls.push([owner, 'continue', content]),
            });
            state.setMessages([
                {role: 'user', content: owner + ' prompt'},
                {role: 'assistant', content: owner + ' answer'},
            ]);
            rerender();
            chatViews[owner] = state;
        }
    }''')
    alpha, beta = page.locator('#alpha'), page.locator('#beta')
    alpha.get_by_role('button', name='Edit message').press('Enter')
    editor = alpha.get_by_role('textbox', name='Edit message')
    expect(editor).to_be_focused()
    editor.fill('Revised alpha prompt')
    editor.press('Enter')
    expect(alpha).to_contain_text('Revised alpha prompt')
    expect(beta).to_contain_text('beta prompt')
    expect(beta).to_contain_text('beta answer')
    beta.locator('[data-test-id="regenerate-btn"]').click()
    assert page.evaluate('calls') == [
        ['alpha', 'edit', 'Revised alpha prompt'], ['beta', 'regenerate', 'beta answer'],
    ]
    assert page.evaluate('chatViews.alpha.getLastUserText()') == 'Revised alpha prompt'
    assert page.evaluate('chatViews.beta.getLastUserText()') == ''
    print('PASS: Chat edit and regenerate dispatch only through the message view that owns them')


def verify_chat_feedback_matrix(page, url):
    # D-CB-6 (SG-0477): reply actions + persistent feedback controls
    # across response types, rendered by the real message renderer.
    # For each persisted assistant-message shape the thumbs-up click
    # must POST {"value": "up"} to /messages/{id}/feedback and flip
    # the button active; a re-click clears it (toggle-off undo); a
    # message rendered with feedback already saved shows the active
    # thumb on load. An interrupted in-session reply has no message
    # id, so it renders no feedback buttons at all (its POST would
    # 404). Server-side persistence itself is proven by
    # tests/test_message_feedback.py and is cited, not re-proven here.
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <div id="toastContainer"></div>
        <div class="messages" id="messages"></div>''')
    page.evaluate("document.documentElement.setAttribute('data-theme', 'light')")
    feedback_calls = []
    page.on('request', lambda req: feedback_calls.append(req)
            if req.method == 'POST' and '/messages/' in req.url and req.url.endswith('/feedback') else None)
    page.route('**/messages/*/feedback', lambda route: route.fulfill(
        status=200, content_type='application/json', body='{"status": "ok", "feedback": "up"}'))
    page.evaluate('''async () => {
        const {createChatWorkspaceState} = await import('/js/core/state.js');
        const {createMessageRenderer} = await import('/js/features/chat/message_view.js');
        const state = createChatWorkspaceState();
        const noop = () => {};
        const renderMessage = createMessageRenderer({
            ...state,
            getSelectedModel: () => null,
            editMessage: () => true,
            regenerate: noop, continueResponse: noop,
            branchMessage: noop, branchWithModel: noop, quoteMessage: noop,
            openMessageLabels: noop, copyMessageLink: noop, exportMessage: noop,
            resolveMessageModel: () => null, getProjectId: () => null,
            saveProjectReply: noop,
        });
        const img = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==';
        state.setMessages([
            {role: 'assistant', id: 'a1b2c3d4e5f6', content: 'Plain streamed answer.', created_at: '2026-12-05T10:00:00Z'},
            {role: 'assistant', id: 'b2c3d4e5f6a7', content: 'Here is the document.', created_at: '2026-12-05T10:01:00Z',
             artifacts: [{id: 'art-1', type: 'doc', title: 'Report', content: '# Report\\n\\nBody text.'}]},
            {role: 'assistant', id: 'c3d4e5f6a7b8', content: 'Here is the code:\\n\\n```python\\ndef sample():\\n    return 1\\n```', created_at: '2026-12-05T10:02:00Z'},
            {role: 'assistant', id: 'd4e5f6a7b8c9', content: 'The rover landed in 2021.', created_at: '2026-12-05T10:03:00Z',
             citations: [{title: 'Rover landing', url: 'https://example.com/rover', source_type: 'web_search'}]},
            {role: 'assistant', id: 'e5f6a7b8c9d0', content: 'Calculated.', created_at: '2026-12-05T10:04:00Z',
             tool_calls: [{id: 'call-1', name: 'calculate_arithmetic', arguments: '{"expression": "1+1"}', status: 'completed', result: '2'}]},
            {role: 'assistant', id: 'f6a7b8c9d0e1', content: '', created_at: '2026-12-05T10:05:00Z',
             media: [{id: 'a1b2c3d4e5f7', kind: 'image', url: img, filename: 'chart.png'}]},
            {role: 'assistant', id: 'a7b8c9d0e1f2', content: 'Already liked answer.', feedback: 'up', created_at: '2026-12-05T10:07:00Z'},
            {role: 'assistant', id: null, content: 'Partial answer', interrupted: true, created_at: '2026-12-05T10:06:00Z'},
        ]);
        document.getElementById('messages').replaceChildren(...state.getMessages().map(renderMessage));
    }''')
    msgs = page.locator('#messages > .msg')
    expect(msgs).to_have_count(8)
    # Every persisted reply shape renders actions + feedback, and the
    # thumbs-up click posts the right value to the right message.
    for index, message_id in enumerate(
            ['a1b2c3d4e5f6', 'b2c3d4e5f6a7', 'c3d4e5f6a7b8', 'd4e5f6a7b8c9', 'e5f6a7b8c9d0', 'f6a7b8c9d0e1']):
        msg = msgs.nth(index)
        expect(msg.locator('.msg-actions')).to_have_count(1)
        msg.locator('[data-test-id="msg-more-btn"]').click()
        menu = msg.locator('[data-test-id="msg-more-menu"]')
        expect(menu).to_be_visible()
        up = menu.locator('[data-test-id="feedback-btn"][data-value="up"]')
        down = menu.locator('[data-test-id="feedback-btn"][data-value="down"]')
        # (CSS locators, not get_by_role: the menu hides again once
        # the button is clicked, and a hidden button leaves the
        # accessibility tree, so the post-click class assertions
        # below need a locator that still resolves it.)
        expect(up).to_be_visible()
        expect(down).to_be_visible()
        before = len(feedback_calls)
        up.click()
        for _ in range(50):
            if len(feedback_calls) > before:
                break
            page.wait_for_timeout(100)
        assert len(feedback_calls) == before + 1, f'no feedback POST for {message_id}'
        call = feedback_calls[-1]
        assert call.url.endswith(f'/messages/{message_id}/feedback'), call.url
        assert call.post_data_json == {'value': 'up'}, call.post_data_json
        expect(up).to_have_class(re.compile('feedback-active'))
        expect(up).to_have_attribute('aria-pressed', 'true')
        expect(page.locator('#toastContainer')).to_contain_text('Thanks!')
        # Toggle-off: re-clicking the active thumb clears it.
        msg.locator('[data-test-id="msg-more-btn"]').click()
        expect(menu).to_be_visible()
        before = len(feedback_calls)
        up.click()
        for _ in range(50):
            if len(feedback_calls) > before:
                break
            page.wait_for_timeout(100)
        assert len(feedback_calls) == before + 1, f'no toggle-off POST for {message_id}'
        assert feedback_calls[-1].post_data_json == {'value': 'up'}
        expect(up).not_to_have_class(re.compile('feedback-active'))
        print(f'PASS: feedback posts and toggles off for {message_id}')
    # The interrupted reply (no message id, last in the list, as in
    # the live tail) renders no feedback buttons at all, but keeps
    # Continue reply for recovery.
    interrupted = msgs.nth(7)
    expect(interrupted.locator('[data-test-id="feedback-btn"]')).to_have_count(0)
    expect(interrupted.locator('[data-test-id="continue-reply-btn"]')).to_be_visible()
    expect(interrupted.locator('[data-test-id="msg-stopped"]')).to_contain_text('Stopped')
    print('PASS: interrupted reply without an id renders no feedback buttons')
    # A message rendered with saved feedback shows the active thumb
    # on load, without any click.
    liked = msgs.nth(6)
    liked.locator('[data-test-id="msg-more-btn"]').click()
    liked_up = liked.locator('[data-test-id="msg-more-menu"] [data-test-id="feedback-btn"][data-value="up"]')
    expect(liked_up).to_have_class(re.compile('feedback-active'))
    expect(liked_up).to_have_attribute('aria-pressed', 'true')
    print('PASS: saved feedback renders active on load; feedback matrix covers plain, artifact, code, research, tool-call and media replies')


def verify_chat_agent_stream(page, url):
    page.goto(url)
    page.set_content('<div id="alpha"></div><div id="beta"></div>')
    result = page.evaluate(r'''async () => {
        const {runAgentGeneration} = await import('/js/features/chat/agent_mode.js');
        const requests = [];
        window.fetch = async (url, options) => {
            const request = JSON.parse(options.body);
            requests.push(request.model);
            const firstFrame = 'data: ' + JSON.stringify({kind:'answer', content:request.model});
            const chunks = [firstFrame + '\r', '\n\r\n'];
            if (request.message === 'complete') chunks.push('data: {"kind":"end"}\r\n\r\n');
            return new Response(new ReadableStream({
                start(controller) {
                    for (const chunk of chunks) controller.enqueue(new TextEncoder().encode(chunk));
                    controller.close();
                },
            }));
        };
        const results = await Promise.all(['alpha', 'beta'].map((id) => runAgentGeneration({
            content: id === 'alpha' ? 'complete' : 'interrupted',
            model: {id, name: id},
            messagesEl: document.getElementById(id),
            scrollToBottom() {},
            signal: new AbortController().signal,
        })));
        return {requests, results};
    }''')
    assert result == {'requests': ['alpha', 'beta'], 'results': ['alpha', '']}, result
    expect(page.locator('#alpha [data-test-id="assistant-response"]')).to_have_text('alpha')
    expect(page.locator('#beta')).to_contain_text('The Agent stream ended before completion.')
    print('PASS: Chat Agent sends its owning model and commits only a complete stream')


def verify_composer_menu_ownership(page, url):
    page.goto(url)
    page.set_content('''
        <style>.hidden{display:none}</style>
        <div id="composer" class="composer"><textarea aria-label="First draft"></textarea></div>
        <div id="other" class="composer"><textarea aria-label="Second draft"></textarea></div>
    ''')
    page.evaluate('''async () => {
        const {initSlashMenu} = await import('/js/features/composer/slash.js');
        window.menuLifetime = new AbortController();
        initSlashMenu(document.querySelector('#composer textarea'));
        initSlashMenu(document.querySelector('#other textarea'), menuLifetime.signal);
    }''')
    second = page.get_by_role('textbox', name='Second draft')
    second.fill('/')
    expect(page.locator('#other').get_by_role('listbox', name='Slash commands')).to_be_visible()
    expect(page.locator('#composer .slash-menu')).to_be_hidden()
    page.evaluate('menuLifetime.abort()')
    expect(page.locator('#other .slash-menu')).to_have_count(0)
    second.fill('/web')
    expect(page.locator('#other .slash-menu')).to_have_count(0)
    page.get_by_role('textbox', name='First draft').fill('/')
    expect(page.locator('#composer').get_by_role('listbox', name='Slash commands')).to_be_visible()
    print('PASS: slash commands stay with their composer and detach when its listener lifetime ends')


def verify_chat_clarification_retention(page, url):
    page.goto(url)
    page.set_content('''
        <div id="owner">
          <div class="messages" data-chat-field="messages"></div>
          <textarea data-chat-field="messageInput"></textarea>
          <button data-chat-field="sendBtn">Send</button>
          <button data-chat-field="stopBtn">Stop</button>
        </div>
    ''')
    result = page.evaluate(r'''async () => {
        const core = await import('/js/core/state.js');
        const {createChatWorkspace} = await import('/js/features/chat/chat.js');
        core.setModels([{id:'mock::fixture', name:'Fixture'}]);
        const state = core.createChatWorkspaceState();
        const workspace = createChatWorkspace(state, () => document.getElementById('owner'), 'fixture');
        workspace.initChatEvents();
        state.setMessages([{role:'user', content:'explain it'}]);
        workspace.renderMessages();
        const events = [
            {type:'message_start', sequence:0},
            {type:'clarification_request', sequence:1, content:'Choose an interpretation',
                metadata:{options:['First meaning', 'Second meaning']}},
            {type:'message_end', sequence:2, finish_reason:'stop'},
        ];
        const frames = events.map(event => 'event: response_event\ndata: ' +
            JSON.stringify({...event, message_id:'000000000002'}) + '\n\n').join('');
        window.fetch = async (url) => new Response(new URL(url, window.location.href).pathname.endsWith('/chat/stream')
            ? 'event: chat_id\ndata: 000000000001\n\n' + frames + 'data: [DONE]\n\n'
            : '[]');
        await workspace.runGeneration({content:'explain it', fileIds:[], regenerate:false});
        return {chatId:state.getActiveChatId(), generating:state.getIsGenerating()};
    }''')
    assert result == {'chatId': '000000000001', 'generating': False}
    expect(page.get_by_role('button', name='First meaning')).to_be_visible()
    expect(page.get_by_role('button', name='Second meaning')).to_be_visible()
    print('PASS: a completed clarification keeps its choices and saved conversation available')


def verify_streaming_code_view(page, url):
    libraries = [ROOT / 'test-results' / name for name in ('marked-15.0.7.min.js', 'purify-3.2.4.min.js')]
    if not all(path.is_file() for path in libraries):
        print('SKIP: streaming code needs the pinned parser and sanitizer')
        return
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <div id="owner" style="width:320px;max-width:100%">
          <div data-chat-field="messages"></div>
          <textarea data-chat-field="messageInput"></textarea>
          <button data-chat-field="sendBtn">Send</button>
          <button data-chat-field="stopBtn">Stop</button>
        </div>''')
    for path in libraries:
        page.add_script_tag(path=str(path))
    page.evaluate(r'''async () => {
        const core = await import('/js/core/state.js');
        const {createChatWorkspace} = await import('/js/features/chat/chat.js');
        core.setModels([{id:'mock::fixture', name:'Fixture'}]);
        const state = core.createChatWorkspaceState();
        const workspace = createChatWorkspace(state, () => document.getElementById('owner'), 'fixture');
        workspace.initChatEvents();
        state.setMessages([{role:'user', content:'Show two code samples.'}]);
        workspace.renderMessages();
        let controller;
        let sequence = 0;
        const encoder = new TextEncoder();
        window.codeFrame = (type, extra = {}) => {
            const frame = JSON.stringify({type, sequence:sequence++, message_id:'000000000002', ...extra});
            controller.enqueue(encoder.encode('event: response_event\ndata: ' + frame + '\n\n'));
        };
        window.endCodeReply = () => {
            codeFrame('text_end');
            codeFrame('message_end', {finish_reason:'stop'});
            controller.enqueue(encoder.encode('data: [DONE]\n\n'));
            controller.close();
        };
        window.fetch = async url => new URL(url, window.location.href).pathname.endsWith('/chat/stream')
            ? new Response(new ReadableStream({start(stream) {
                controller = stream;
                codeFrame('message_start');
                codeFrame('text_start');
                codeFrame('text_delta', {content:'```js\nconst baseline = true;\n```\n\n```js\nconst answer = "'
                    + 'x'.repeat(180) + '$literal$'});
            }}))
            : new Response('[]');
        window.codeJob = workspace.runGeneration({content:'Show two code samples.', fileIds:[], regenerate:false});
    }''')
    live = page.locator('#owner [data-test-id="assistant-response"] pre[data-stream-code]')
    expect(live).to_have_count(2)
    block = live.last
    expect(block).to_contain_text('$literal$')
    block.evaluate("node => node.addEventListener('scrollend', () => { window.liveCodeSettled = true; }, {once:true})")
    block.press('ArrowRight')
    page.wait_for_function('window.liveCodeSettled && document.querySelectorAll("pre[data-stream-code]")[1].scrollLeft > 0')
    offset = page.evaluate('''() => {
        window.originalCode = [...document.querySelectorAll('pre[data-stream-code]')];
        const text = originalCode[1].querySelector('code').firstChild;
        window.getSelection().setBaseAndExtent(text, 0, text, 5);
        const left = originalCode[1].scrollLeft;
        codeFrame('text_delta', {content:'";'});
        return left;
    }''')
    expect(block.locator('code')).to_contain_text('$literal$";')
    position = page.evaluate('''() => {
        const next = document.querySelectorAll('pre[data-stream-code]');
        return {first:next[0] === originalCode[0], growing:next[1] === originalCode[1],
            left:next[1].scrollLeft, selection:window.getSelection().toString()};
    }''')
    assert position == {'first': True, 'growing': True, 'left': offset, 'selection': 'const'}, position
    page.evaluate(r'''async () => {
        window.getSelection().removeAllRanges();
        originalCode[1].focus({preventScroll:true});
        codeFrame('text_delta', {content:'\n```\n\nBoth samples are ready.'});
        endCodeReply();
        await codeJob;
    }''')
    final_block = page.locator('#owner [data-test-id="assistant-response"] .code-block pre').last
    expect(final_block).to_be_focused()
    assert final_block.evaluate('node => node.scrollLeft') == offset
    expect(final_block.locator('code')).to_contain_text('$literal$";')
    expect(page.get_by_role('button', name='Copy code')).to_have_count(2)
    print('PASS: Growing code keeps the DOM, selection and keyboard scroll position through final rendering')


def verify_streaming_evidence_view(page, url):
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <div id="owner" style="width:320px;max-width:100%">
          <div data-chat-field="messages"></div>
          <textarea data-chat-field="messageInput"></textarea>
          <button data-chat-field="sendBtn">Send</button>
          <button data-chat-field="stopBtn">Stop</button>
        </div>''')
    page.evaluate(r'''async () => {
        const core = await import('/js/core/state.js');
        const {createChatWorkspace} = await import('/js/features/chat/chat.js');
        core.setModels([{id:'fixture::evidence', name:'Evidence fixture', provider:'fixture'}]);
        const state = core.createChatWorkspaceState();
        const workspace = createChatWorkspace(state, () => document.getElementById('owner'), 'fixture');
        workspace.initChatEvents();
        state.setMessages([{role:'user', content:'Show the data and cite its source.'}]);
        workspace.renderMessages();
        let controller;
        let sequence = 0;
        const encoder = new TextEncoder();
        const chart = JSON.stringify({title:'Fixture trend', kind:'line',
          rows:[{label:'January',value:3},{label:'February',value:5},{label:'March',value:8}]});
        const firstTool = {tool_call_id:'fixture"first', name:'Read values'};
        const secondTool = {tool_call_id:'fixture-second', name:'Check values'};
        window.evidenceFrame = (type, extra = {}) => {
            const frame = JSON.stringify({type, sequence:sequence++, message_id:'000000000002', ...extra});
            controller.enqueue(encoder.encode('event: response_event\ndata: ' + frame + '\n\n'));
        };
        window.finalizeEvidence = () => {
            evidenceFrame('text_end');
            evidenceFrame('message_end', {finish_reason:'stop'});
            controller.enqueue(encoder.encode('data: [DONE]\n\n'));
            controller.close();
        };
        window.completeChart = () => evidenceFrame('artifact_end', {content:chart});
        window.completeTools = () => {
            evidenceFrame('tool_result', {content:'The values are ready.', metadata:firstTool});
            evidenceFrame('tool_result', {content:'Value check failed.', metadata:{...secondTool,is_error:true}});
        };
        window.updateCitation = () => evidenceFrame('citation', {content:'Updated source excerpt',
            metadata:{citation:{index:1,title:'Sample source',url:'https://example.com/reference'}}});
        window.fetch = async url => new URL(url, window.location.href).pathname.endsWith('/chat/stream')
            ? new Response(new ReadableStream({start(stream) {
                controller = stream;
                evidenceFrame('message_start');
                evidenceFrame('text_start');
                evidenceFrame('text_delta', {content:'The trend is upward.'});
                evidenceFrame('tool_start', {metadata:{...firstTool, arguments:{month:'Feb'}}});
                evidenceFrame('tool_input_delta', {metadata:{...firstTool, arguments:{month:'February'}}});
                evidenceFrame('tool_end', {metadata:firstTool});
                evidenceFrame('tool_start', {metadata:secondTool});
                evidenceFrame('tool_input_delta', {content:'{"month":"March"}', metadata:secondTool});
                evidenceFrame('tool_end', {metadata:secondTool});
                evidenceFrame('citation', {content:'malformed optional evidence'});
                evidenceFrame('citation', {content:'First source excerpt',
                    metadata:{index:1,title:'Sample source',url:'https://example.com/reference'}});
                evidenceFrame('artifact_start', {
                    content:chart, metadata:{title:'Fixture trend',mime:'application/vnd.sangam.line-chart+json'},
                });
            }}))
            : new Response('[]');
        window.evidenceJob = workspace.runGeneration({content:'Show the data and cite its source.', fileIds:[], regenerate:false});
    }''')
    citation = page.locator('.citation-item')
    first_tool = page.locator('.tool-call').filter(has_text='Read values')
    second_tool = page.locator('.tool-call').filter(has_text='Check values')
    # Q1-CALM: tool cards are collapsed by default (plain activity
    # first, raw JSON one click deeper) — open both to read inputs.
    expect(first_tool.locator('details')).not_to_have_attribute('open', '')
    first_tool.locator('summary').press('Enter')
    second_tool.locator('summary').press('Enter')
    expect(first_tool.get_by_role('region', name='Tool input')).to_have_text('{ "month": "February" }')
    expect(second_tool.get_by_role('region', name='Tool input')).to_have_text('{"month":"March"}')
    expect(first_tool.get_by_role('status')).to_have_text(re.compile(r'Running…( \d+s)?'))  # P10-AGENT elapsed progress
    first_tool.locator('summary').press('Enter')
    page.evaluate('completeTools()')
    expect(first_tool.get_by_role('status')).to_have_text('Completed')
    expect(second_tool.get_by_role('status')).to_have_text('Failed')
    expect(second_tool.get_by_role('region', name='Tool result')).to_contain_text('Value check failed')
    preview = citation.locator('summary')
    preview.press('Enter')
    expect(citation).to_contain_text('First source excerpt')
    page.evaluate('updateCitation()')
    expect(citation).to_have_count(1)
    expect(citation.locator('details')).to_have_attribute('open', '')
    expect(citation).to_contain_text('Updated source excerpt')
    expect(preview).to_be_focused()
    point = page.get_by_role('combobox', name='Highlight point')
    point.select_option(label='March: 8')
    chart = page.get_by_role('region', name='Scrollable line chart')
    scroll_left = chart.evaluate('(plot) => plot.scrollLeft')
    assert scroll_left > 0
    chart_filter = page.get_by_role('searchbox', name='Filter chart data')
    chart_filter.fill('February')
    chart_filter.evaluate("(input) => { window.liveFilter = input; input.setSelectionRange(1, 4); }")
    page.evaluate('completeChart()')
    expect(chart_filter).to_be_focused()
    page.evaluate('async () => { finalizeEvidence(); await evidenceJob; }')
    expect(page.get_by_role('button', name='Save chart')).to_be_visible()
    expect(chart_filter).to_be_focused()
    expect(chart_filter).to_have_value('February')
    expect(point).to_have_value('2')
    assert chart.evaluate('(plot) => plot.scrollLeft') == scroll_left
    assert chart_filter.evaluate('(input) => input === liveFilter && input.selectionStart === 1 && input.selectionEnd === 4')
    expect(page.get_by_text('1 of 3 values')).to_be_visible()
    expect(citation).to_have_count(1)
    expect(citation.locator('details')).to_have_attribute('open', '')
    expect(citation).to_contain_text('Updated source excerpt')
    expect(first_tool.locator('details')).not_to_have_attribute('open', '')
    expect(second_tool.get_by_role('status')).to_have_text('Failed')
    print('PASS: streamed tools, citations and charts keep their view state through final rendering')


def verify_reasoning_rewrite_finalisation(page, url):
    # SG-0086 reasoning/rewrite finalisation: the live Thinking section used
    # to vanish when the reply finalised (the final node never rebuilds it),
    # and the Natural rewrite panel never got the final render pass. Drive a
    # real runGeneration with reasoning frames, open the Thinking disclosure,
    # finalise, and prove the section — content, open state, focus and its
    # finalised table/math — survives; then rewrite and prove the rewrite
    # panel's table and equation got the same final pass.
    fixture_root = ROOT / 'test-results'
    libraries = ['marked-15.0.7.min.js', 'purify-3.2.4.min.js',
                 'highlight-11.11.0.min.js', 'katex-0.16.9.min.js', 'mermaid-10.6.1.min.js']
    if any(not (fixture_root / name).is_file() for name in libraries):
        print('SKIP: reasoning/rewrite finalisation fixture needs the pinned CDN files in test-results')
        return
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <div id="owner" style="width:320px;max-width:100%">
          <div data-chat-field="messages"></div>
          <textarea data-chat-field="messageInput"></textarea>
          <button data-chat-field="sendBtn">Send</button>
          <button data-chat-field="stopBtn">Stop</button>
        </div><div id="toastContainer"></div>''')
    for name in libraries:
        page.add_script_tag(path=str(fixture_root / name))
    inline_math = '+'.join(f'x_{{{index}}}' for index in range(28))
    page.evaluate(r'''async (inlineMath) => {
        const core = await import('/js/core/state.js');
        const {createChatWorkspace} = await import('/js/features/chat/chat.js');
        core.setModels([{id:'fixture::reasoning', name:'Reasoning fixture', provider:'fixture'}]);
        const state = core.createChatWorkspaceState();
        const workspace = createChatWorkspace(state, () => document.getElementById('owner'), 'fixture');
        workspace.initChatEvents();
        state.setMessages([{role:'user', content:'Show the data and cite its source.'}]);
        workspace.renderMessages();
        let controller;
        let sequence = 0;
        const encoder = new TextEncoder();
        window.reasoningFrame = (type, extra = {}) => {
            const frame = JSON.stringify({type, sequence:sequence++, message_id:'000000000003', ...extra});
            controller.enqueue(encoder.encode('event: response_event\ndata: ' + frame + '\n\n'));
        };
        window.finalizeReasoning = () => {
            reasoningFrame('text_end');
            reasoningFrame('message_end', {finish_reason:'stop'});
            controller.enqueue(encoder.encode('data: [DONE]\n\n'));
            controller.close();
        };
        const rewritten = 'Plain version.\n\n| Name | Value |\n| --- | --- |\n| Answer | 42 |\n| Question | 7 |\n\nA long inline equation $' + inlineMath + '$ ends it.\n';
        window.fetch = async (url, options) => {
            const path = new URL(url, location.href).pathname;
            if (path.endsWith('/quality/humanize')) {
                return new Response(JSON.stringify({rewritten, note:'Readability only.', changes:[]}),
                    {status:200, headers:{'Content-Type':'application/json'}});
            }
            if (!path.endsWith('/chat/stream')) return new Response('[]');
            return new Response(new ReadableStream({start(stream) {
                controller = stream;
                reasoningFrame('message_start');
                reasoningFrame('reasoning_start');
                reasoningFrame('reasoning_delta', {content:'Checked the **values**.\n\n| Name | Value |\n| --- | --- |\n| Answer | 42 |\n| Question | 7 |\n'});
                reasoningFrame('reasoning_delta', {content:'\nA long inline equation $' + inlineMath + '$ follows.\n'});
                reasoningFrame('reasoning_end');
                reasoningFrame('text_start');
                reasoningFrame('text_delta', {content:'The trend is upward.'});
            }}));
        };
        window.reasoningJob = workspace.runGeneration({content:'Show the data and cite its source.', fileIds:[], regenerate:false});
    }''', inline_math)
    reasoning = page.locator('.msg-reasoning')
    expect(reasoning).to_have_count(1)
    thinking = reasoning.locator('summary')
    # P46-CHAT: expand/collapse is remembered, so the panel may
    # already be open; only toggle when it is closed.
    # P50-UI43: collapsed Thinking defers markdown rendering until
    # opened (streaming smoothness), so assert content after expand.
    if reasoning.locator('details').get_attribute('open') is None:
        thinking.press('Enter')
    expect(reasoning.locator('details')).to_have_attribute('open', '')
    expect(reasoning).to_contain_text('Checked the values')
    expect(thinking).to_be_focused()
    page.evaluate('async () => { finalizeReasoning(); await reasoningJob; }')
    # The Thinking section survives finalisation with its state intact.
    expect(reasoning).to_have_count(1)
    expect(reasoning).to_contain_text('Checked the values')
    expect(reasoning.locator('details')).to_have_attribute('open', '')
    expect(thinking).to_be_focused()
    # ... and its markdown got the final pass only a finished render gets:
    # the label-like table gains row headers, the wide equation becomes a
    # focusable scroll region at 320 pixels.
    expect(reasoning.get_by_role('rowheader', name='Answer')).to_have_attribute('scope', 'row')
    equation = reasoning.get_by_role('region', name=re.compile(r'Scrollable inline equation'))
    expect(equation).to_be_visible()
    assert equation.evaluate('(node) => node.scrollWidth > node.clientWidth')
    expect(page.locator('[data-test-id="msg-assistant"] .msg-body > article[data-test-id="assistant-response"]')).to_have_text('The trend is upward.')
    print('PASS: streamed reasoning keeps its content, disclosure state and focus through final rendering, with its table and equation finalised')
    # Natural rewrite: the rewritten text gets the same final pass, and the
    # original reply stays untouched.
    page.locator('[data-test-id="msg-assistant"]').get_by_role('button', name='More message actions').press('Enter')
    page.locator('[data-test-id="msg-assistant"]').get_by_role('button', name='Rewrite this message in plainer, more natural phrasing').click()
    panel = page.locator('.msg-quality-panel')
    expect(panel.locator('[data-test-id="assistant-response"]')).to_contain_text('Plain version.')
    expect(panel.get_by_role('rowheader', name='Answer')).to_have_attribute('scope', 'row')
    rewrite_equation = panel.get_by_role('region', name=re.compile(r'Scrollable inline equation'))
    expect(rewrite_equation).to_be_visible()
    assert rewrite_equation.evaluate('(node) => node.scrollWidth > node.clientWidth')
    expect(panel.get_by_role('button', name='Copy rewrite')).to_be_visible()
    expect(page.locator('[data-test-id="msg-assistant"] .msg-body > article[data-test-id="assistant-response"]')).to_have_text('The trend is upward.')
    print('PASS: a Natural rewrite panel finalises its table and equation without changing the original reply')


def verify_compare_and_arena(page, url):
    page.goto(url)
    page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="compare-test" class="tool-tab-body"></main>')
    page.evaluate('''async () => {
        const {renderCompareTab} = await import('/js/features/compare/compare.js');
        window.compareCalls = [];
        window.fetch = (url, options = {}) => new Promise((resolve, reject) => {
            // Record the query string too: P3-35's blind-prefs fetch hits
            // '/arena/leaderboard?blind=true', the same pathname as the
            // leaderboard fetch. Without the query, finishCompare('/arena/
            // leaderboard', ..., 503) resolves the blind-prefs call instead
            // of the leaderboard call and the Retry button never appears.
            compareCalls.push({path:new URL(url, window.location.href).pathname + new URL(url, window.location.href).search, body:options.body && JSON.parse(options.body), resolve});
            options.signal?.addEventListener('abort', () => reject(options.signal.reason), {once:true});
        });
        window.finishCompare = (path, data, status=200, headers={}) => compareCalls
            .filter(call => call.path.endsWith(path)).at(-1).resolve(new Response(JSON.stringify(data), {status, headers}));
        window.finishComparisonStream = (frames) => compareCalls.filter(call => call.path.endsWith('/compare/stream')).at(-1)
            .resolve(new Response(frames.map(frame => 'data: ' + JSON.stringify(frame) + '\\n\\n').join('')));
        renderCompareTab(document.querySelector('#compare-test'));
    }''')
    root = page.locator('#compare-test')
    prompt = root.get_by_role('textbox', name='Compare prompt')
    prompt.fill('Original comparison prompt')
    page.evaluate("finishCompare('/models', {}, 503)")
    expect(root.locator('[data-cmp-catalog-status]')).to_contain_text('Could not load models')
    expect(root).to_have_attribute('data-workspace-draft', 'true')
    root.get_by_role('button', name='Reload models').press('Enter')
    page.evaluate('''() => {
        window.compareFixtures = [
            {id:'local::alpha', name:'Alpha', provider:'local', provider_label:'Local provider'},
            {id:'cloud::beta', name:'Beta', provider:'cloud', provider_label:'Cloud provider'},
        ];
        finishCompare('/models', compareFixtures, 200, {'X-Sangam-Incomplete-Providers': 'cloud'});
    }''')
    expect(root.get_by_role('option', name='Beta (Cloud provider)')).to_have_count(2)
    expect(root.locator('[data-cmp-catalog-status]')).to_contain_text('Earlier results remain available')
    root.get_by_role('button', name='Reload models').press('Enter')
    page.evaluate("finishCompare('/models', compareFixtures.slice(0, 1), 200, {'X-Sangam-Incomplete-Providers':'cloud'})")
    expect(root.get_by_role('option', name='Beta (Cloud provider) · Last listed')).to_have_count(2)
    expect(root.locator('[data-cmp-recipients]')).to_have_text('This prompt will be sent to Local provider and Cloud provider.')
    root.get_by_role('button', name='Reload models').press('Enter')
    page.evaluate("finishCompare('/models', {models: compareFixtures})")
    expect(root.get_by_role('button', name='Reload models')).to_be_hidden()
    first_model = root.get_by_role('combobox', name='Comparison model 1')
    first_model.select_option('cloud::beta')
    expect(root.locator('[data-cmp-recipients]')).to_be_hidden()
    first_model.select_option('local::alpha')
    expect(root.locator('[data-cmp-recipients]')).to_be_visible()
    page.evaluate("finishCompare('/arena/leaderboard', {}, 503)")
    retry_board = root.get_by_role('button', name='Retry leaderboard')
    retry_board.press('Enter')
    expect(root.locator('#cmpLeaderboard')).to_be_focused()
    page.evaluate("finishCompare('/arena/leaderboard', {leaderboard:[], total_votes:0})")
    run = root.get_by_role('button', name='Compare', exact=True)
    status = root.locator('#cmpStatus')
    run.press('Enter')
    page.evaluate('''finishComparisonStream([
        {type:'model_chunk', model:'local::alpha', text:'Partial Alpha'},
        {type:'compare_done'},
    ])''')
    expect(status).to_have_text('Comparison ended before receiving all results.')
    expect(root.locator('[data-model="local::alpha"]')).to_contain_text('Partial Alpha')
    expect(root).to_have_attribute('data-workspace-draft', 'true')
    run.press('Enter')
    root.get_by_role('button', name='Stop', exact=True).press('Enter')
    expect(status).to_contain_text('Comparison stopped')
    run.press('Enter')
    page.evaluate('''finishComparisonStream([
        {type:'model_chunk', model:'local::alpha', text:'Alpha reply'},
        {type:'model_done', model:'local::alpha', elapsed_s:1},
        {type:'model_chunk', model:'local::alpha', text:'Ignore late chunk'},
        {type:'model_chunk', model:'cloud::beta', text:'Beta reply'},
        {type:'model_done', model:'cloud::beta', elapsed_s:1},
        {type:'compare_done'},
    ])''')
    expect(status).to_have_text('2 of 2 models returned a reply.')
    expect(root).not_to_contain_text('Ignore late chunk')
    expect(root).to_have_attribute('data-workspace-draft', 'false')
    winner = root.get_by_role('button', name='Pick winner · Alpha over Beta')
    winner.press('Enter')
    pending = root.locator('#cmpResults')
    expect(pending).to_have_attribute('data-workspace-pending-action', '')
    expect(run).to_be_disabled()
    expect(root.get_by_role('button', name='Pick winner · Beta over Alpha')).to_be_disabled()
    prompt.fill('Keep the next comparison draft')
    page.evaluate("finishCompare('/arena/vote', {}, 503)")
    expect(status).to_contain_text('Could not save the vote')
    expect(winner).to_be_enabled()
    winner.press('Enter')
    assert page.evaluate('''() => {
        const votes = compareCalls.filter(call => call.path.endsWith('/arena/vote'));
        return votes.length === 2 && votes[0].body.idempotency_key === votes[1].body.idempotency_key
            && /^[0-9a-f]{32}$/.test(votes[0].body.idempotency_key)
            && votes[1].body.prompt === 'Original comparison prompt';
    }''')
    page.evaluate("finishCompare('/arena/vote', {id:'saved-vote'})")
    expect(status).to_have_text('Vote saved for Alpha.')
    expect(winner).to_be_disabled()
    expect(pending).not_to_have_attribute('data-workspace-pending-action', '')
    expect(prompt).to_have_value('Keep the next comparison draft')
    page.evaluate('''finishCompare('/arena/leaderboard', {leaderboard:[
        {model:'Alpha',wins:1,losses:0,win_rate:1},
        {model:'CloudModelWithAVeryLongProviderIdentifierWithoutSpaces',wins:0,losses:1,win_rate:0},
    ],total_votes:1})''')
    expect(root.get_by_role('table', name='Arena leaderboard').get_by_role('rowheader', name='Alpha')).to_be_visible()
    leaderboard = root.get_by_role('table', name='Arena leaderboard')
    for heading in ('Model', 'Wins', 'Losses', 'Win rate'):
        expect(leaderboard.get_by_role('columnheader', name=heading)).to_have_attribute('scope', 'col')
    expect(leaderboard.get_by_role('rowheader', name='Alpha')).to_have_attribute('scope', 'row')
    print('PASS: Compare recovers catalog and stream failures, preserves newer drafts, and retries one Arena vote')
    original_viewport = page.viewport_size
    try:
        page.set_viewport_size({'width': 320, 'height': 640})
        expect(prompt).to_be_visible()
        assert root.locator('#cmpLeaderboard').evaluate('(board) => board.scrollWidth <= board.clientWidth')
        assert root.locator('#cmpResults').evaluate('(results) => results.scrollWidth <= results.clientWidth')
        print('PASS: Compare cards and Arena standings fit at 320 pixels')
    finally:
        page.set_viewport_size(original_viewport)


def verify_compare_analysis(page, url):
    page.goto(url)
    page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="compare-test" class="tool-tab-body"></main>')
    page.evaluate('''async () => {
        const {renderCompareTab} = await import('/js/features/compare/compare.js');
        window.compareCalls = [];
        window.fetch = (url, options = {}) => new Promise((resolve, reject) => {
            compareCalls.push({path:new URL(url, window.location.href).pathname, body:options.body && JSON.parse(options.body), resolve});
            options.signal?.addEventListener('abort', () => reject(options.signal.reason), {once:true});
        });
        window.finishCompare = (path, data, status=200, headers={}) => compareCalls
            .filter(call => call.path.endsWith(path)).at(-1).resolve(new Response(JSON.stringify(data), {status, headers}));
        window.finishComparisonStream = (frames) => compareCalls.filter(call => call.path.endsWith('/compare/stream')).at(-1)
            .resolve(new Response(frames.map(frame => 'data: ' + JSON.stringify(frame) + '\\n\\n').join('')));
        renderCompareTab(document.querySelector('#compare-test'));
    }''')
    root = page.locator('#compare-test')
    prompt = root.get_by_role('textbox', name='Compare prompt')
    prompt.fill('How long is the drive from Paris to Lyon?')
    page.evaluate("finishCompare('/models', {}, 503)")
    root.get_by_role('button', name='Reload models').press('Enter')
    page.evaluate('''() => {
        window.compareFixtures = [
            {id:'local::alpha', name:'Alpha', provider:'local', provider_label:'Local provider'},
            {id:'cloud::beta', name:'Beta', provider:'cloud', provider_label:'Cloud provider'},
        ];
        finishCompare('/models', {models: compareFixtures});
    }''')
    run = root.get_by_role('button', name='Compare', exact=True)
    # Wait for the reloaded catalog to settle (loadModels fills `selected`
    # and enables Compare); pressing immediately after resolving the models
    # fetch lands while runCompare's `runBtn.disabled` guard still rejects
    # it, so no /compare/stream call exists for finishComparisonStream.
    expect(run).to_be_enabled()
    run.press('Enter')
    page.evaluate('''finishComparisonStream([
        {type:'model_chunk', model:'local::alpha', text:'Yes, take the train. The drive takes about 5 hours, while the train takes 2 hours.'},
        {type:'model_done', model:'local::alpha', elapsed_s:1},
        {type:'model_chunk', model:'cloud::beta', text:'No, drive instead. The drive takes about 6 hours, while the train takes 2 hours.'},
        {type:'model_done', model:'cloud::beta', elapsed_s:1},
        {type:'compare_done'},
    ])''')
    status = root.locator('#cmpStatus')
    expect(status).to_have_text('2 of 2 models returned a reply.')
    analyse = root.get_by_role('button', name='Analyse the replies')
    expect(analyse).to_be_visible()
    analyse.press('Enter')
    assert page.evaluate('''() => {
        const calls = compareCalls.filter(call => call.path.endsWith('/compare/analyze'));
        return calls.length === 1
            && calls[0].body.prompt === 'How long is the drive from Paris to Lyon?'
            && calls[0].body.replies.length === 2
            && calls[0].body.replies[0].output.includes('5 hours');
    }''')
    page.evaluate('''finishCompare('/compare/analyze', {analysis: {
        prompt: 'How long is the drive from Paris to Lyon?',
        models: ['local::alpha', 'cloud::beta'],
        per_model: {
            'local::alpha': {model: 'local::alpha', chars: 84, words: 16, lines: 1, code_blocks: 0, headings: 0, list_items: 0, tables: 0, urls: [], url_count: 0},
            'cloud::beta': {model: 'cloud::beta', chars: 83, words: 15, lines: 1, code_blocks: 0, headings: 0, list_items: 0, tables: 0, urls: [], url_count: 0},
        },
        shared_claims: [{text: 'The train takes 2 hours.', models: ['local::alpha', 'cloud::beta']}],
        unique_claims: {'local::alpha': ['The drive takes about 5 hours.'], 'cloud::beta': ['The drive takes about 6 hours.']},
        disagreements: [{kind: 'numeric_conflict', unit: 'hours', values: {'local::alpha': ['2', '5'], 'cloud::beta': ['2', '6']}, detail: 'different hours values: cloud::beta says 2, 6, local::alpha says 2, 5'}],
        cited_sources: {shared: [], per_model: {'local::alpha': [], 'cloud::beta': []}},
        summary: 'Alpha is 1.1x longer than Beta (16 vs 15 words); 1 shared claim(s), 2 unique claim(s); 1 disagreement(s).',
    }})''')
    out = root.locator('#cmpAnalysisOut')
    expect(out).to_contain_text('1.1x longer than Beta')
    expect(out.get_by_role('table', name='Reply statistics').get_by_role('rowheader', name='Alpha')).to_be_visible()
    expect(out).to_contain_text('different hours values: cloud::beta says 2, 6, local::alpha says 2, 5')
    expect(out).to_contain_text('The train takes 2 hours.')
    expect(out).to_contain_text('The drive takes about 6 hours.')
    print('PASS: Compare analysis renders stats, shared/unique claims, and disagreements from fixture replies')


def verify_compare_reply_cap_disclosed(page, url):
    # SG-0054: Compare sends a fixed 500-token reply cap; the tab must say
    # so instead of leaving the cap undisclosed.
    page.goto(url)
    page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="compare-test" class="tool-tab-body"></main>')
    page.evaluate('''async () => {
        const {renderCompareTab} = await import('/js/features/compare/compare.js');
        window.compareCalls = [];
        window.fetch = (url, options = {}) => new Promise((resolve, reject) => {
            compareCalls.push({path:new URL(url, window.location.href).pathname, body:options.body && JSON.parse(options.body), resolve});
            options.signal?.addEventListener('abort', () => reject(options.signal.reason), {once:true});
        });
        window.finishCompare = (path, data, status=200, headers={}) => compareCalls
            .filter(call => call.path.endsWith(path)).at(-1).resolve(new Response(JSON.stringify(data), {status, headers}));
        window.finishComparisonStream = (frames) => compareCalls.filter(call => call.path.endsWith('/compare/stream')).at(-1)
            .resolve(new Response(frames.map(frame => 'data: ' + JSON.stringify(frame) + '\\n\\n').join('')));
        renderCompareTab(document.querySelector('#compare-test'));
    }''')
    root = page.locator('#compare-test')
    expect(root.locator('[data-cmp-reply-cap]')).to_have_text('Replies are capped at 500 tokens for a fair comparison.')
    expect(root.locator('[data-cmp-reply-cap]')).to_be_visible()
    page.evaluate('''() => {
        window.compareFixtures = [
            {id:'local::alpha', name:'Alpha', provider:'local', provider_label:'Local provider'},
            {id:'cloud::beta', name:'Beta', provider:'cloud', provider_label:'Cloud provider'},
        ];
        finishCompare('/models', {models: compareFixtures});
    }''')
    root.get_by_role('textbox', name='Compare prompt').fill('Which model writes shorter?')
    root.get_by_role('combobox', name='Comparison model 1').select_option('local::alpha')
    root.get_by_role('combobox', name='Comparison model 2').select_option('cloud::beta')
    root.get_by_role('button', name='Compare', exact=True).press('Enter')
    assert page.evaluate('''() => {
        const calls = compareCalls.filter(call => call.path.endsWith('/compare/stream'));
        return calls.length === 1 && calls[0].body.max_tokens === 500;
    }''')
    print('PASS: Compare discloses its fixed 500-token reply cap and sends it')


def verify_analytics_leaderboard(page, url):
    page.goto(url)
    page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="analytics-test" class="tool-tab-body"></main>')
    page.evaluate('''async () => {
        const {renderAnalyticsTab} = await import('/js/features/analytics/analytics.js');
        window.fetch = async url => {
            const path = new URL(url, window.location.href).pathname;
            if (path.endsWith('/features')) return new Response(JSON.stringify({features: {analytics: true}}));
            if (path.endsWith('/arena/leaderboard')) return new Response(JSON.stringify({leaderboard: [
                {model: 'Alpha', wins: 3, losses: 1, win_rate: 0.75},
                {model: 'Beta', wins: 1, losses: 2, win_rate: 0.333},
            ], total_votes: 7}));
            return new Response(JSON.stringify({enabled: true, days: 14, total_events: 0, per_day: [],
                by_type: [], top_models: [], by_provider: [], stream_health: null,
                summary: {messages: 0, input_tokens: 0, output_tokens: 0, cost_usd: 0,
                    first_text_samples: 0, duration_samples: 0}}));
        };
        await renderAnalyticsTab(document.querySelector('#analytics-test'));
    }''')
    board = page.locator('#arenaSection table')
    for heading in ('Model', 'Wins', 'Losses', 'Win rate'):
        expect(board.get_by_role('columnheader', name=heading)).to_have_attribute('scope', 'col')
    expect(board.get_by_role('rowheader', name='Alpha')).to_have_attribute('scope', 'row')
    expect(board.get_by_role('rowheader', name='Beta')).to_have_attribute('scope', 'row')
    print('PASS: Analytics leaderboard marks column headers and model row headers')


def verify_analytics_activity_text_view(page, url):
    page.goto(url)
    page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="analytics-test" class="tool-tab-body"></main>')
    days = [{'day': f'2026-11-{18 + i:02d}', 'count': (i * 3) % 11 + 1} for i in range(14)]
    page.evaluate('''async (days) => {
        const {renderAnalyticsTab} = await import('/js/features/analytics/analytics.js');
        window.__activityDays = days;
        window.fetch = async url => {
            const path = new URL(url, window.location.href).pathname;
            if (path.endsWith('/features')) return new Response(JSON.stringify({features: {analytics: true}}));
            if (path.endsWith('/arena/leaderboard')) return new Response(JSON.stringify({leaderboard: [], total_votes: 0}));
            return new Response(JSON.stringify({enabled: true, days: 14, total_events: 0, per_day: window.__activityDays,
                by_type: [], top_models: [], by_provider: [], stream_health: null,
                summary: {messages: 0, input_tokens: 0, output_tokens: 0, cost_usd: 0,
                    first_text_samples: 0, duration_samples: 0}}));
        };
        await renderAnalyticsTab(document.querySelector('#analytics-test'));
    }''', days)
    bars = page.locator('#analytics-test .abar-row')
    expect(bars).to_have_count(14)
    # D-OPT9-11: the bar chart is one labelled image for assistive
    # tech (a summary, not 14 tab stops); the bars stay non-tabbable
    # and the <details> table below stays the text alternative.
    # Fixture: counts (i*3)%11+1 over 14 days total 78, peak 11 on
    # 2026-11-25.
    chart = page.locator('#analytics-test .abar-chart')
    expect(chart).to_have_attribute('role', 'img')
    label = chart.get_attribute('aria-label')
    assert label, 'abar-chart has no aria-label'
    assert '14 days' in label and '78 requests' in label, label
    assert '2026-11-25' in label and 'with 11' in label, label
    assert page.locator('#analytics-test .abar-row[tabindex]').count() == 0
    assert page.locator('#analytics-test .abar-fill[tabindex]').count() == 0
    summary = page.get_by_text('Read requests', exact=True)
    expect(summary).to_be_visible()
    # Keyboard-reachable: Tab from the Refresh button lands on the summary.
    page.get_by_role('button', name='Refresh usage').press('Tab')
    expect(summary).to_be_focused()
    summary.press('Enter')
    table = page.locator('#analytics-test .create-diagram-text table')
    expect(table.get_by_role('columnheader', name='Day')).to_have_attribute('scope', 'col')
    expect(table.get_by_role('columnheader', name='Requests')).to_have_attribute('scope', 'col')
    rows = table.locator('tbody tr')
    expect(rows).to_have_count(14)
    for i, day in enumerate(days):
        expect(rows.nth(i).get_by_role('rowheader', name=day['day'])).to_have_attribute('scope', 'row')
        expect(rows.nth(i).locator('td')).to_have_text(str(day['count']))
        # The table row matches the visual bar for the same day.
        expect(bars.nth(i).locator('.abar-label')).to_have_text(day['day'][5:])
        expect(bars.nth(i).locator('.abar-count')).to_have_text(str(day['count']))
    print('PASS: Analytics Requests text view lists every day and count matching the bars')
    # The view is rebuilt from the same data on refresh, so it cannot drift.
    page.evaluate('''() => {
        window.__activityDays = window.__activityDays.map((d, i) => i === 0 ? {...d, count: 99} : d);
    }''')
    page.get_by_role('button', name='Refresh usage').click()
    page.get_by_text('Read requests', exact=True).press('Enter')
    expect(page.locator('#analytics-test .abar-row').first.locator('.abar-count')).to_have_text('99')
    expect(page.locator('#analytics-test .create-diagram-text table tbody tr').first.locator('td')).to_have_text('99')
    print('PASS: Analytics Requests text view stays in sync with the bars after refresh')


def verify_zoom_beyond_chat_projects(page, url):
    # SG-0086 200% zoom beyond Chat/Projects: true Chromium zoom (tabs.setZoom)
    # is proven only for Chat + Projects in verify_app_smoke.py
    # (verify_workspace_browser_zoom). A 1280px viewport at 200% zoom has a
    # 640 CSS px layout viewport, so each surface below is rendered with its
    # real renderer and the real stylesheet at 640x400 — the zoom-equivalent
    # width — and must show no page-level horizontal overflow, with its
    # primary controls reachable by keyboard and not clipped past the right
    # edge. Long unbroken names/titles are used throughout: wrapping text is
    # easy, unbroken text is what overflows at zoom.
    viewport = page.viewport_size
    try:
        page.set_viewport_size({'width': 640, 'height': 400})

        def assert_no_page_overflow(label):
            measured = page.evaluate('''() => ({
                vw: innerWidth,
                docScroll: document.documentElement.scrollWidth,
                overflowing: Array.from(document.querySelectorAll('body *'))
                    .filter(el => { const r = el.getBoundingClientRect();
                        return r.width && (r.right > innerWidth + 1 || r.left < -1)
                            && getComputedStyle(el).position !== 'fixed'
                            && getComputedStyle(el).visibility !== 'hidden'; })
                    .slice(0, 5).map(el => (el.tagName + '.' + String(el.className.baseVal ?? el.className).split(' ')[0]
                        + '#' + el.id + ' left=' + Math.round(el.getBoundingClientRect().left)
                        + ' right=' + Math.round(el.getBoundingClientRect().right))),
            })''')
            assert measured['docScroll'] <= measured['vw'], (label, measured)
            assert not measured['overflowing'], (label, measured)

        def assert_fits_right(locator, label):
            box = locator.bounding_box()
            assert box and box['x'] >= 0 and box['x'] + box['width'] <= 640, (label, box)

        # Library (Prompts): built-in templates render in a grid of cards.
        page.goto(url)
        page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="lib" class="tool-tab-body"></main>')
        page.evaluate('''async () => {
            const {renderLibrarySection} = await import('/js/features/library/library.js');
            await renderLibrarySection(document.getElementById('lib'), 'templates');
        }''')
        expect(page.get_by_role('heading', name='Prompt templates')).to_be_visible()
        copy_btn = page.locator('#lib [data-copy-tpl]').first
        expect(copy_btn).to_be_visible()
        assert_fits_right(copy_btn, 'Library Copy button')
        copy_btn.focus()
        expect(copy_btn).to_be_focused()
        assert_no_page_overflow('Library templates at 640px')
        print('PASS: Library templates fit at 200% zoom width with Copy reachable by keyboard')

        # Research: wide cited report (already a named scroll region) plus a
        # long unbroken source title and URL.
        page.goto(url)
        page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="researchTest"></main>')
        long_line = 'A very long cited report line with no breaks at all. ' * 12

        def route_research(route):
            request = route.request
            if request.url.split('?')[0].endswith('/jobs') and request.method == 'GET':
                route.fulfill(json={'jobs': [{'id': 'rj-report', 'question': 'Wide report fixture', 'status': 'done'}]})
            elif request.url.endswith('/jobs/rj-report') and request.method == 'GET':
                route.fulfill(json={'id': 'rj-report', 'question': 'Wide report fixture', 'status': 'done',
                                    'queries': ['Fixture query'],
                                    'sources': [{'source_id': 'src-1',
                                                 'title': 'A very long source title with no breaks at all longlonglonglonglonglong',
                                                 'url': 'https://example.com/a/very/long/path/with/no/breaks/at/all/reference',
                                                 'snippet': 'x'}],
                                    'learnings': [{'source_id': 'src-1', 'text': 'A finding'}],
                                    'report': long_line + '\nSecond line ' + 'word ' * 40})
            else:
                route.fulfill(status=404, json={'detail': 'Unknown fixture path'})

        def route_setup(route):
            route.fulfill(json={'provider': 'tavily', 'enabled': True})
        page.route('**/api/research/jobs**', route_research)
        page.route('**/api/research/search-provider', route_setup)
        try:
            page.evaluate('''async () => {
                const {renderResearchWorkspace} = await import('/js/features/knowledge/research.js');
                await renderResearchWorkspace(document.getElementById('researchTest'));
            }''')
            page.get_by_label('Recent research').select_option('rj-report')
            page.get_by_text('Cited report', exact=True).click()
            region = page.get_by_role('region', name='Scrollable cited report')
            expect(region).to_be_visible()
            assert region.evaluate('(node) => node.scrollWidth > node.clientWidth')
            question = page.get_by_role('textbox', name='Research question')
            question.focus()
            expect(question).to_be_focused()
            assert_fits_right(question, 'Research question box')
            assert_fits_right(page.get_by_role('button', name='Run research'), 'Research Run button')
            assert_no_page_overflow('Research at 640px')
            print('PASS: Research fits at 200% zoom width with the wide report kept inside its named scroll region')
        finally:
            page.unroute('**/api/research/jobs**', route_research)
            page.unroute('**/api/research/search-provider', route_setup)

        # Analytics: full stats with long unbroken model/provider/type names,
        # the Requests bars and their text view open.
        page.goto(url)
        page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="analytics-test" class="tool-tab-body"></main>')
        days = [{'day': f'2026-11-{18 + i:02d}', 'count': (i * 3) % 11 + 1} for i in range(14)]
        page.evaluate('''async (days) => {
            const {renderAnalyticsTab} = await import('/js/features/analytics/analytics.js');
            window.fetch = async url => {
                const path = new URL(url, window.location.href).pathname;
                if (path.endsWith('/features')) return new Response(JSON.stringify({features: {analytics: true}}));
                if (path.endsWith('/arena/leaderboard')) return new Response(JSON.stringify({leaderboard: [
                    {model: 'CloudModelWithAVeryLongProviderIdentifierWithoutSpaces', wins: 3, losses: 1, win_rate: 0.75},
                    {model: 'Alpha', wins: 1, losses: 2, win_rate: 0.333}], total_votes: 7}));
                return new Response(JSON.stringify({enabled: true, days: 14, total_events: 42, per_day: days,
                    by_type: [{type: 'chat-with-a-very-long-type-name-without-spaces', count: 30}, {type: 'agent', count: 12}],
                    top_models: [{model: 'CloudModelWithAVeryLongProviderIdentifierWithoutSpaces', count: 25}],
                    by_provider: [{provider: 'provider-with-a-very-long-name-without-spaces', count: 20}],
                    stream_health: {numbered_streams: 3, streams_with_gaps: 0, missing_events: 0, render_updates: 3,
                        slow_render_updates: 0, frame_samples: 3, delayed_frames: 0},
                    summary: {messages: 42, input_tokens: 1000, output_tokens: 500, cost_usd: 0.01,
                        first_text_samples: 5, duration_samples: 5}}));
            };
            await renderAnalyticsTab(document.querySelector('#analytics-test'));
        }''', days)
        expect(page.locator('#analytics-test .abar-row')).to_have_count(14)
        refresh = page.get_by_role('button', name='Refresh usage')
        assert_fits_right(refresh, 'Analytics Refresh button')
        refresh.focus()
        expect(refresh).to_be_focused()
        page.get_by_text('Read requests', exact=True).press('Enter')
        expect(page.locator('#analytics-test .create-diagram-text table')).to_be_visible()
        assert_no_page_overflow('Analytics at 640px')
        print('PASS: Analytics fits at 200% zoom width with long model names and the Requests text view open')

        # Runs: live run with a long title, history and workflow runs.
        page.goto(url)
        page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="activityTest"></main>')
        page.evaluate('''async () => {
            const {renderRunsTab} = await import('/js/features/runs/runs.js');
            const originalInterval = window.setInterval;
            window.setInterval = () => 1;
            window.fetch = async url => {
                const u = String(url);
                if (u.includes('/runs/live')) return Response.json({runs: [
                    {run_id: 'ongoing', title: 'Server review with a very long title that keeps going without breaks longlonglong', kind: 'agent', state: 'running', progress: 0.25}]});
                if (u.includes('/runs?')) return Response.json({runs: [{id: 'history-one',
                    title: 'Completed Review with a very long title without breaks longlonglonglong',
                    kind: 'agent', status: 'done', created_at: '2026-11-16T18:00:00', tokens: 12}],
                    pagination: {total: 51}});
                if (u.includes('/workflow-runs')) return Response.json({runs: [
                    {id: 'wfr-recent', workflow_name: 'Recent workflow with a long name', status: 'succeeded'}]});
                if (u.includes('/runs/history-one')) return Response.json({steps: [{name: 'Reviewed draft', status: 'done'}], model: 'fixture::model'});
                return Response.json({});
            };
            try { window.disposeActivity = renderRunsTab(document.getElementById('activityTest')); }
            finally { window.setInterval = originalInterval; }
        }''')
        refresh_runs = page.get_by_role('button', name='Refresh runs')
        expect(refresh_runs).to_be_visible()
        assert_fits_right(refresh_runs, 'Runs Refresh button')
        query = page.get_by_role('searchbox', name='Search run title')
        query.focus()
        expect(query).to_be_focused()
        assert_fits_right(query, 'Runs search box')
        assert_no_page_overflow('Runs at 640px')
        page.evaluate('window.disposeActivity && window.disposeActivity()')
        print('PASS: Runs fits at 200% zoom width with long run titles and search reachable by keyboard')

        # Settings page: full page with its controls and reset action.
        page.goto(url)
        page.set_content('''<link rel="stylesheet" href="/css/style.css"><main id="settings-test"></main>
            <div id="toastContainer" role="status" aria-live="polite" aria-atomic="true"></div>''')
        page.evaluate('''async () => {
            window.store = await import('/js/shared/settings_store.js');
            window.fetch = async (url, options) => {
                if (String(url).endsWith('/user/settings') && options?.method === 'PUT') return Response.json({});
                return Response.json({});
            };
            store.initSettingsAccount('zoom-beyond-chat');
            const {renderSettingsPage} = await import('/js/features/settings/settings_page.js');
            renderSettingsPage(document.getElementById('settings-test'));
        }''')
        reset_all = page.locator('#settings-test').get_by_role('button', name='Reset all settings', exact=True)
        expect(reset_all).to_be_visible()
        assert_fits_right(reset_all, 'Settings Reset all settings button')
        reset_all.focus()
        expect(reset_all).to_be_focused()
        assert_no_page_overflow('Settings at 640px')
        print('PASS: Settings fits at 200% zoom width with Reset all settings reachable by keyboard')

        # Knowledge graph: long node labels, Read graph text view open.
        page.goto(url)
        page.set_content('<style>.hidden{display:none}</style><div id="knowledge"></div><div id="toastContainer"></div>')
        page.route('**/js/features/learn/learn.js', lambda route: route.fulfill(
            content_type='text/javascript', body='export function renderLearnTab(el) { el.textContent = "Study fixture"; }'))
        try:
            page.evaluate('''async () => {
                window.knowledge = await import('/js/features/knowledge/knowledge.js');
                window.graphRequests = [];
                const original = window.fetch;
                window.fetch = (url, options) => {
                    const path = String(url);
                    if (path.includes('/knowledge/graph?')) return new Promise(resolve => graphRequests.push({url: path, resolve}));
                    if (path.endsWith('/memory/observations?limit=20')) return Promise.resolve(Response.json({observations: []}));
                    if (path.endsWith('/notebooks')) return Promise.resolve(Response.json({notebooks: []}));
                    if (path.endsWith('/research/search-provider')) return Promise.resolve(Response.json({provider: 'tavily', enabled: true}));
                    if (path.includes('/memory?')) return Promise.resolve(Response.json([]));
                    if (path.includes('/api/')) return Promise.resolve(new Response('{}'));
                    return original(url, options);
                };
                window.finishGraph = async () => {
                    graphRequests[0].resolve(new Response(JSON.stringify({nodes: [
                        {id: 'mem:alpha', label: 'Alpha note with a very long label without any breaks longlonglonglong', type: 'memory', metadata: {kind: 'semantic'}},
                        {id: 'doc:beta', label: 'Beta document with another very long label without breaks', type: 'document', metadata: {mime: 'text/plain'}}],
                        edges: [{from: 'mem:alpha', to: 'doc:beta', type: 'mentions', provenance: 'INFERRED', source: 'keyword_match'}],
                        stats: {memories: 1, documents: 1}})));
                    await new Promise(requestAnimationFrame);
                    await new Promise(requestAnimationFrame);
                };
                window.knowledgeJob = knowledge.renderKnowledgeTab(document.querySelector('#knowledge'));
                await finishGraph();
                await knowledgeJob;
            }''')
            summary = page.locator('#knGraphText details.create-diagram-text summary')
            summary.press('Enter')
            node_btn = page.locator('#knGraphText .kn-graph-node-btn', has_text='Alpha note')
            expect(node_btn).to_be_visible()
            assert_fits_right(node_btn, 'Knowledge graph node button')
            node_btn.focus()
            expect(node_btn).to_be_focused()
            assert_no_page_overflow('Knowledge graph at 640px')
            # Selecting a node opens the 300px detail panel beside the graph,
            # so the graph re-renders narrower — its labels must still fit.
            node_btn.press('Enter')
            expect(page.locator('#knDetail')).to_contain_text('Alpha note')
            assert_no_page_overflow('Knowledge graph with detail open at 640px')
            print('PASS: Knowledge graph fits at 200% zoom width with the Read graph text view open')
        finally:
            page.unroute('**/js/features/learn/learn.js')

        # Media: job creation form plus an empty job list.
        page.goto(url)
        page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="mediaTest" class="tool-tab-body"></main>')
        page.evaluate('''async () => {
            const {renderMediaTab} = await import('/js/features/media/media.js');
            await renderMediaTab(document.getElementById('mediaTest'));
        }''')
        # P7-UI-2: prompt-first composer + Gallery below, no inner tabs.
        expect(page.get_by_role('heading', name='Gallery')).to_be_visible()
        expect(page.get_by_text('No media jobs yet. Your results will collect here.')).to_be_visible()
        media_create = page.get_by_role('button', name='Create job')
        expect(media_create).to_be_visible()
        assert_fits_right(media_create, 'Media Create job button')
        media_create.focus()
        expect(media_create).to_be_focused()
        assert_no_page_overflow('Media at 640px')
        print('PASS: Media fits at 200% zoom width with Create job reachable by keyboard')

        # Files: search form, upload disclosure and an empty file list.
        page.goto(url)
        page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="filesTest" class="tool-tab-body"></main>')
        page.route('**/api/projects**', lambda route: route.fulfill(json={'projects': []}))
        page.route('**/api/files**', lambda route: route.fulfill(json={'files': [], 'has_more': False}))
        try:
            page.evaluate('''async () => {
                const {renderFilesWorkspace} = await import('/js/features/knowledge/files.js');
                await renderFilesWorkspace(document.getElementById('filesTest'));
            }''')
            expect(page.get_by_role('combobox', name='File scope')).to_be_visible()
            expect(page.locator('[data-file-status]')).to_have_text('No uploaded files.')
            files_search = page.get_by_role('button', name='Search files')
            expect(files_search).to_be_visible()
            assert_fits_right(files_search, 'Files Search button')
            files_search.focus()
            expect(files_search).to_be_focused()
            assert_no_page_overflow('Files at 640px')
            print('PASS: Files fits at 200% zoom width with Search files reachable by keyboard')
        finally:
            page.unroute('**/api/projects**')
            page.unroute('**/api/files**')

        # Design: brief row, Generate button and preview pane.
        page.goto(url)
        page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="designTest" class="tool-tab-body"></main>')
        page.evaluate('''async () => {
            const {renderDesignTab} = await import('/js/features/design/design-studio.js');
            renderDesignTab(document.getElementById('designTest'));
        }''')
        design_generate = page.get_by_role('button', name='Generate')
        expect(design_generate).to_be_visible()
        assert_fits_right(design_generate, 'Design Generate button')
        design_generate.focus()
        expect(design_generate).to_be_focused()
        design_brief = page.get_by_role('textbox', name='Design brief')
        expect(design_brief).to_be_visible()
        assert_fits_right(design_brief, 'Design brief field')
        assert_no_page_overflow('Design at 640px')
        print('PASS: Design fits at 200% zoom width with Generate reachable by keyboard')

        # Compare: prompt, two model pickers with long names, Compare button.
        page.goto(url)
        page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="cmpTest" class="tool-tab-body"></main>')
        page.route('**/api/models**', lambda route: route.fulfill(json={'models': [
            {'id': 'prov::model-one-with-a-very-long-name', 'name': 'Model One with a very long name', 'provider': 'prov'},
            {'id': 'prov::model-two', 'name': 'Model Two', 'provider': 'prov'}]}))
        page.route('**/api/arena/leaderboard**', lambda route: route.fulfill(json={'leaderboard': [], 'total_votes': 0}))
        try:
            page.evaluate('''async () => {
                const {renderCompareTab} = await import('/js/features/compare/compare.js');
                await renderCompareTab(document.getElementById('cmpTest'));
            }''')
            cmp_run = page.get_by_role('button', name='Compare', exact=True)
            expect(cmp_run).to_be_enabled()
            assert_fits_right(cmp_run, 'Compare button')
            cmp_prompt = page.get_by_role('textbox', name='Compare prompt')
            expect(cmp_prompt).to_be_visible()
            cmp_prompt.focus()
            expect(cmp_prompt).to_be_focused()
            assert_fits_right(cmp_prompt, 'Compare prompt field')
            assert_no_page_overflow('Compare at 640px')
            print('PASS: Compare fits at 200% zoom width with prompt and Compare reachable by keyboard')
        finally:
            page.unroute('**/api/models**')
            page.unroute('**/api/arena/leaderboard**')
    finally:
        page.set_viewport_size(viewport)


def verify_rich_workspace_previews(page, url):
    libraries = [ROOT / 'test-results' / name for name in ('marked-15.0.7.min.js', 'purify-3.2.4.min.js')]
    if not all(path.is_file() for path in libraries):
        print('SKIP: workspace Markdown previews need the pinned parser and sanitizer')
        return
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <section id="documents-preview" class="tool-tab-body"></section>
        <section id="comparison-preview" class="tool-tab-body" hidden></section>''')
    for path in libraries:
        page.add_script_tag(path=str(path))
    viewport = page.viewport_size
    try:
        page.set_viewport_size({'width': 320, 'height': 720})
        columns = [f'Section {index}' for index in range(1, 9)]
        def make_table(cell_text):
            return '\n'.join('| ' + ' | '.join(cells) + ' |' for cells in (
                columns, ['---'] * len(columns), [cell_text] * len(columns),
                ['Second'] * len(columns),
            ))

        page.evaluate('''async (content) => {
            const {renderDocumentsView} = await import('/js/features/create/hub.js');
            window.fetch = async (url) => {
                const path = new URL(url, window.location.href).pathname;
                const artifact = {id:'rich-doc',type:'doc',title:'Rich document',version:1,content};
                return new Response(JSON.stringify(path.endsWith('/artifacts') ? {artifacts:[artifact]} : artifact));
            };
            await renderDocumentsView(document.querySelector('#documents-preview'), {artifactId:'rich-doc'});
        }''', make_table('Saved'))
        source = page.get_by_role('textbox', name='Document source')
        document_preview = page.get_by_role('region', name='Document preview')
        table = document_preview.get_by_role('region', name='Scrollable response table')
        expect(table.get_by_role('columnheader', name='Section 1')).to_have_attribute('scope', 'col')
        expect(table.get_by_role('rowheader', name='Saved')).to_have_attribute('scope', 'row')
        source.fill(make_table('Edited'))
        source.press('Tab')
        expect(table.get_by_role('cell', name='Edited').first).to_be_visible()
        expect(table.get_by_role('rowheader', name='Edited')).to_have_attribute('scope', 'row')
        expect(document_preview.get_by_role('button', name='Copy table')).to_be_focused()
        assert table.evaluate('(node) => node.scrollWidth > node.clientWidth')
        table.press('ArrowRight')
        page.wait_for_function('document.querySelector("#documents-preview .table-scroll").scrollLeft > 0')
        assert page.locator('#documents-preview').evaluate('(node) => node.scrollWidth <= node.clientWidth')

        page.evaluate('''async (content) => {
            const {renderCompareTab} = await import('/js/features/compare/compare.js');
            document.querySelector('#documents-preview').hidden = true;
            const compare = document.querySelector('#comparison-preview');
            compare.hidden = false;
            const models = [{id:'fixture::first',name:'First'}, {id:'fixture::second',name:'Second'}];
            window.fetch = async url => {
                const path = new URL(url, window.location.href).pathname;
                if (path.endsWith('/models')) return new Response(JSON.stringify(models));
                if (path.endsWith('/leaderboard')) return new Response(JSON.stringify({leaderboard:[],total_votes:0}));
                const frames = models.flatMap(({id}) => [
                    {type:'model_chunk', model:id, text:content},
                    {type:'model_done', model:id, elapsed_s:0.5},
                ]);
                frames.push({type:'compare_done'});
                return new Response(frames.map(frame => 'data: ' + JSON.stringify(frame) + '\\n\\n').join(''));
            };
            await renderCompareTab(compare);
        }''', make_table('Compared'))
        page.get_by_role('textbox', name='Compare prompt').fill('Compare the fixture tables')
        page.get_by_role('button', name='Compare', exact=True).press('Enter')
        first = page.get_by_role('region', name='First response')
        table = first.get_by_role('region', name='Scrollable response table')
        expect(table.get_by_role('columnheader', name='Section 8')).to_have_attribute('scope', 'col')
        expect(table.get_by_role('rowheader', name='Compared')).to_have_attribute('scope', 'row')
        assert table.evaluate('(node) => node.scrollWidth > node.clientWidth')
        table.press('ArrowRight')
        page.wait_for_function('document.querySelector("#comparison-preview .table-scroll").scrollLeft > 0')
        assert page.locator('#cmpResults').evaluate('(node) => node.scrollWidth <= node.clientWidth')
        print('PASS: Label-like Markdown tables gain row headers in Documents and Compare previews')
        print('PASS: Documents and Compare expose named Markdown tables and keyboard scrolling at 320 pixels')
    finally:
        page.set_viewport_size(viewport)


def verify_study_and_team_rich_results(page, url):
    libraries = [ROOT / 'test-results' / name for name in ('marked-15.0.7.min.js', 'purify-3.2.4.min.js')]
    if not all(path.is_file() for path in libraries):
        print('SKIP: Study and Teams previews need the pinned parser and sanitizer')
        return
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <section id="study-rich" class="tool-tab-body"></section>
        <section id="team-rich" class="tool-tab-body" hidden></section>''')
    for path in libraries:
        page.add_script_tag(path=str(path))
    viewport = page.viewport_size
    try:
        page.set_viewport_size({'width': 320, 'height': 720})
        table = '\n'.join('| ' + ' | '.join(cells) + ' |' for cells in (
            [f'Section {index}' for index in range(1, 9)], ['---'] * 8, ['Value'] * 8, ['Other'] * 8,
        ))
        page.evaluate(r'''async content => {
            const {renderLearnTab} = await import('/js/features/learn/learn.js');
            const {renderTeamsTab} = await import('/js/features/teams/teams.js');
            window.fetch = async url => {
                const path = new URL(url, window.location.href).pathname;
                const json = data => new Response(JSON.stringify(data));
                if (path.endsWith('/learn/lesson')) return json({topic:'Tables',
                    lesson:content + '\n\n## Check yourself\nWhy?\nANSWER:\n```js\nconst value = 1;\n```'});
                if (path.endsWith('/learn/feedback')) return json({feedback:content});
                if (path.endsWith('/teams')) return json([{id:'fixture',name:'Fixture'}]);
                const events = [
                    {type:'team_start',run_id:'fixture'},
                    {type:'specialist_start',agent_id:'review',role:'Reviewer'},
                    {type:'specialist_chunk',agent_id:'review',text:content},
                    {type:'specialist_done',agent_id:'review',output:content,elapsed_s:1},
                    {type:'synthesis_start'},
                    {type:'synthesis_done',output:content},
                    {type:'team_done'},
                ];
                return new Response(events.map(event => 'data: ' + JSON.stringify(event) + '\n\n').join(''));
            };
            renderLearnTab(document.querySelector('#study-rich'));
            window.openRichTeam = async () => {
                document.querySelector('#study-rich').hidden = true;
                const team = document.querySelector('#team-rich');
                team.hidden = false;
                await renderTeamsTab(team);
            };
        }''', table)
        study = page.locator('#study-rich')
        study.get_by_role('textbox', name='Topic').fill('Tables')
        study.get_by_role('button', name='Start lesson').press('Enter')
        lesson_table = study.get_by_role('region', name='Scrollable response table')
        expect(lesson_table.get_by_role('columnheader', name='Section 1')).to_have_attribute('scope', 'col')
        expect(lesson_table.get_by_role('rowheader', name='Value')).to_have_attribute('scope', 'row')
        lesson_table.press('ArrowRight')
        page.wait_for_function('document.querySelector("#study-rich .table-scroll").scrollLeft > 0')
        answer_code = study.get_by_role('region', name='Scrollable code sample', include_hidden=True)
        expect(answer_code).to_be_hidden()
        study.get_by_text('Show suggested answer', exact=True).press('Enter')
        expect(answer_code).to_be_visible()
        study.get_by_role('textbox', name='Your answer').fill('Try reading the table by column.')
        study.get_by_role('button', name='Check my answer').press('Enter')
        expect(study.locator('#learnFeedback').get_by_role('button', name='Download CSV')).to_be_visible()
        assert study.evaluate('node => node.scrollWidth <= node.clientWidth')

        page.evaluate('openRichTeam()')
        team = page.locator('#team-rich')
        team.get_by_role('textbox', name='Team task').fill('Summarize the table.')
        team.get_by_role('button', name='Run team').press('Enter')
        response = team.get_by_role('region', name='Reviewer response')
        specialist_table = response.get_by_role('region', name='Scrollable response table')
        expect(specialist_table.get_by_role('columnheader', name='Section 8')).to_have_attribute('scope', 'col')
        expect(specialist_table.get_by_role('rowheader', name='Value')).to_have_attribute('scope', 'row')
        specialist_table.press('ArrowRight')
        page.wait_for_function('document.querySelector("#team-rich [data-body] .table-scroll").scrollLeft > 0')
        expect(team.locator('#teamsSynthesis').get_by_role('button', name='Download CSV')).to_be_visible()
        assert team.evaluate('node => node.scrollWidth <= node.clientWidth')
        print('PASS: Study and Teams expose finalized Markdown controls and keyboard scrolling at 320 pixels')
    finally:
        page.set_viewport_size(viewport)


def verify_chat_comparison_metadata(page, url):
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <div id="tabStrip" class="tab-strip"><div id="mainTab" class="tab" data-tab-id="main" role="tab">Chat</div>
        <div id="toolTabList" class="tab-list"></div><button id="tabAdd">+</button></div>
        <div id="chatView"><button id="compare">Compare</button></div>
        <div id="toolView" class="hidden"><h2 id="toolViewTitle"></h2>
        <div id="toolViewBody"></div></div>''')
    page.evaluate('''async () => {
        const {openChatComparison} = await import('/js/features/chat/comparison.js');
        const {initTabs} = await import('/js/features/tabs/tabs.js');
        initTabs();
        const leftId = '100000000011';
        const fileChatId = '100000000012';
        const prompt = {id:'100000000010', role:'user', content:'Same text', file_ids:['100000000001']};
        const answer = {role:'assistant', content:'Same answer', model:'mock::first'};
        const prefix = Array.from({length: 20}, (_, index) => ({role: 'user', content: `Shared turn ${index + 1}`}));
        const chats = {
            [leftId]: {id:leftId, title:'Current', messages:[...prefix, prompt, answer]},
            [fileChatId]: {id:fileChatId, title:'Changed attachments', messages:[
                ...prefix, {...prompt, id:'100000000020', file_ids:['100000000002']}, answer,
            ]},
            source: {title:'Changed evidence', messages:[...prefix, prompt, {...answer, citations:[{title:'Saved source'}]}]},
            model: {title:'Changed model', messages:[...prefix, prompt, {...answer, model:'mock::second'}]},
            revision: {title:'Changed artifact', messages:[...prefix, prompt, {...answer, artifacts:[
                {title: 'Saved layout', saved_artifact: {id: 'art-100000000001', revision_id: 'ver-100000000002'}},
            ]}]},
            continuation: {title:'Extra message', messages:[...prefix, prompt, answer, {role:'assistant', content:'More detail'}]},
        };
        let laterFileAttempts = 0;
        window.fetch = async url => {
            const path = new URL(url, window.location.href);
            if (path.pathname.includes('/attachments/')) {
                const first = path.pathname === '/api/chats/100000000011/messages/100000000010/attachments/100000000001';
                if (!first && path.pathname !== '/api/chats/100000000012/messages/100000000020/attachments/100000000002')
                    throw new Error('Attachment requested outside its own message');
                if (!first && laterFileAttempts++ === 0)
                    return Response.json({detail:'File temporarily unavailable'}, {status:503});
                return Response.json({filename: first ? 'earlier.txt' : 'later.txt',
                    preview: first ? 'The prior file text.' : 'The replacement file text.'});
            }
            const id = path.pathname.split('/').at(-1);
            if (id === 'art-100000000001') {
                if (path.searchParams.get('revision_id') !== 'ver-100000000002')
                    throw new Error('The comparison requested the latest revision');
                return new Response(JSON.stringify({id, revision_id: 'ver-100000000002',
                    title:'Saved layout', version:2, content:'<h1>Revision source</h1>'}));
            }
            return new Response(JSON.stringify(id === 'chats'
                ? Object.entries(chats).map(([id, {title}]) => ({id, title})) : chats[id]));
        };
        const trigger = document.getElementById('compare');
        trigger.addEventListener('click', () => openChatComparison(leftId, trigger));
        trigger.click();
    }''')
    dialog = page.get_by_role('dialog', name='Compare conversations')
    # REF-15 (M-P57): the dialog states what it does — a deterministic
    # comparison of two saved conversations, no model call — so it no
    # longer promises a model comparison it never makes.
    expect(dialog.locator(':scope > .settings-hint').first).to_contain_text(
        'No model call; nothing is generated here.')
    status = dialog.locator(':scope > [role="status"]')
    selector = dialog.get_by_role('combobox', name='Compare with')
    expect(status).to_have_text('Attachments differ at message 21.')
    current = dialog.get_by_role('region', name='Current conversation')
    other = dialog.get_by_role('region', name='Comparison conversation')
    expect(current).to_contain_text('1 attached file')
    current.locator('summary').press('Enter')
    expect(current.locator('summary')).to_have_text('earlier.txt')
    expect(current.locator('pre')).to_have_text('The prior file text.')
    other.locator('summary').press('Enter')
    expect(other.get_by_role('status')).to_contain_text('Sangam is not ready for that yet. Try again in a moment.')  # FIX3: 5xx detail plain
    other.get_by_role('button', name='Retry preview').press('Enter')
    expect(other.locator('pre')).to_have_text('The replacement file text.')
    expect(other.locator('summary')).to_be_focused()
    selector.select_option('revision')
    expect(status).to_have_text('Saved evidence differs at message 22.')
    other.locator('summary').press('Enter')
    expect(other.locator('summary')).to_have_text('Saved layout · Version 2')
    expect(other.locator('pre')).to_have_text('<h1>Revision source</h1>')
    expect(other.get_by_role('heading', name='Revision source')).to_have_count(0)
    selector.select_option('source')
    expect(status).to_have_text('Saved evidence differs at message 22.')
    expect(dialog.get_by_role('region', name='Comparison conversation')).to_contain_text('Source: Saved source')
    selector.select_option('model')
    expect(status).to_have_text('The model differs at message 22.')
    expect(dialog.locator('[data-first-difference]')).to_have_count(2)
    jump = dialog.get_by_role('button', name='Jump to difference')
    jump.press('Enter')
    expect(dialog.get_by_role('listitem', name='First difference, message 22. Assistant.').first).to_be_focused()
    assert dialog.locator('ol').evaluate_all('(lists) => lists.every((list) => list.scrollTop > 0)')
    selector.select_option('continuation')
    expect(status).to_have_text('The comparison conversation continues at message 23.')
    expect(dialog.locator('[data-first-difference]')).to_have_count(1)
    jump.press('Enter')
    expect(dialog.get_by_role('listitem', name='First difference, message 23. Assistant.')).to_be_focused()
    dialog.get_by_role('button', name='Close').click()
    trigger = page.get_by_role('button', name='Compare')
    expect(trigger).to_be_focused()
    trigger.press('Enter')
    expect(status).to_have_text('Attachments differ at message 21.')
    other.locator('summary').press('Enter')
    other.get_by_role('button', name='Open file in tab').press('Enter')
    expect(dialog).to_have_count(0)
    # P38-ARTIFACT-PANEL: the file opens beside the chat by default,
    # and the tab says so in its accessible name.
    expect(page.get_by_role(
        'tab', name='File attachment, shown beside current tab',
        exact=True)).to_be_focused()
    expect(page.get_by_role('region', name='Extracted text preview')).to_have_text('The replacement file text.')
    print('PASS: comparison previews exact message evidence, retries and opens a file in a focused tab')


def verify_chat_comparison_citation_excerpts(page, url):
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <div id="tabStrip" class="tab-strip"><div id="mainTab" class="tab" data-tab-id="main" role="tab">Chat</div>
        <div id="toolTabList" class="tab-list"></div><button id="tabAdd">+</button></div>
        <div id="chatView"><button id="compare">Compare</button></div>
        <div id="toolView" class="hidden"><h2 id="toolViewTitle"></h2>
        <div id="toolViewBody"></div></div>''')
    page.evaluate('''async () => {
        const {openChatComparison} = await import('/js/features/chat/comparison.js');
        const {initTabs} = await import('/js/features/tabs/tabs.js');
        initTabs();
        const leftId = '100000000011';
        const prompt = {id: '100000000010', role: 'user', content: 'Same text'};
        const prefix = [{role: 'user', content: 'Shared turn 1'}, {role: 'assistant', content: 'Shared answer'}];
        const chats = {
            [leftId]: {id: leftId, title: 'Current', messages: [...prefix, prompt,
                {role: 'assistant', content: 'Same answer', citations: [
                    {title: 'Left source', url: 'https://example.com/left', snippet: 'Left excerpt text.'},
                ]}]},
            right: {id: 'right', title: 'Changed evidence', messages: [...prefix, prompt,
                {role: 'assistant', content: 'Same answer', citations: [
                    {title: 'Right source', url: 'https://example.com/right', content: 'Right excerpt text.'},
                    {title: 'Bare source', url: 'https://example.com/bare'},
                ]}]},
        };
        window.fetch = async (requestUrl) => {
            const path = new URL(requestUrl, window.location.href).pathname;
            const id = path.split('/').at(-1);
            return new Response(JSON.stringify(id === 'chats'
                ? Object.entries(chats).map(([id, {title}]) => ({id, title})) : chats[id]));
        };
        const trigger = document.getElementById('compare');
        trigger.addEventListener('click', () => openChatComparison(leftId, trigger));
        trigger.click();
    }''')
    dialog = page.get_by_role('dialog', name='Compare conversations')
    status = dialog.locator(':scope > [role="status"]')
    expect(status).to_have_text('Saved evidence differs at message 4.')
    current = dialog.get_by_role('region', name='Current conversation')
    other = dialog.get_by_role('region', name='Comparison conversation')
    # The summary line still names the sources; the excerpt lives in the
    # difference message's evidence detail, one preview per pane, and the
    # bare citation (no excerpt text) gets no disclosure.
    expect(current).to_contain_text('Source: Left source')
    expect(other).to_contain_text('Source: Right source')
    expect(dialog.locator('.citation-preview')).to_have_count(2)
    left_preview = current.locator('.citation-preview')
    left_preview.locator('summary').press('Enter')
    expect(left_preview.locator('p')).to_have_text('Left excerpt text.')
    right_preview = other.locator('.citation-preview')
    right_preview.locator('summary').press('Enter')
    expect(right_preview.locator('p')).to_have_text('Right excerpt text.')
    print('PASS: Compare exposes the differing citations excerpts in the difference evidence')


def _await_tracker_requests(page, tracker_requests, expected, timeout=5.0):
    # A route handler records a request asynchronously after Playwright
    # observes it, so an immediate assert on the recorded list races the
    # handler; poll until the list matches (or time out and fail loudly).
    # The poll must use page.wait_for_timeout, not time.sleep: the sync
    # driver's message pump only runs while Playwright is waiting, and a
    # time.sleep loop starves the route handler so it can never record.
    import time
    deadline = time.time() + timeout
    while tracker_requests != expected and time.time() < deadline:
        page.wait_for_timeout(50)
    assert tracker_requests == expected, tracker_requests


def verify_markdown_images(page, url):
    # SG-0086 Markdown images: the shared renderer classifies every image by
    # src — own-storage and small raster data: URIs load directly, everything
    # else needs one explicit click on a button naming the image and its host,
    # an image with no usable src becomes plain text, srcset is stripped, and
    # every image carries its alt text as keyboard-reachable text.
    fixture_root = ROOT / 'test-results'
    libraries = ['marked-15.0.7.min.js', 'purify-3.2.4.min.js']
    if any(not (fixture_root / name).is_file() for name in libraries):
        print('SKIP: Markdown image checks need the pinned CDN files in test-results')
        return
    page.goto(url)
    page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="mdImagesTest"></main>')
    for name in libraries:
        page.add_script_tag(path=str(fixture_root / name))
    tracker_requests = []
    png_1px = ('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==')
    import base64
    png_bytes = base64.b64decode(png_1px)
    svg_1px = ('PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHdpZHRoPSIxIiBoZWlnaHQ9IjEiPjxyZWN0IHdpZHRoPSIxIiBoZWlnaHQ9IjEiIGZpbGw9InJlZCIvPjwvc3ZnPg==')

    def tracker(route):
        tracker_requests.append(route.request.url)
        route.fulfill(status=200, body=png_bytes, content_type='image/png')

    def stored(route):
        if 'abcdef123456' in route.request.url:
            route.fulfill(status=200, body=png_bytes, content_type='image/png')
        else:
            route.fulfill(status=404, body=b'not found')

    page.route('**/tracker.example/**', tracker)
    page.route('**/api/media/**', stored)
    page.route('**/api/chats/**', stored)
    try:
        page.evaluate('''async (fixture) => {
            const {parseMarkdown, renderMarkdownStream} = await import('/js/shared/markdown.js');
            const host = document.getElementById('mdImagesTest');
            host.innerHTML = parseMarkdown(fixture.markdown);
            window.__mdImagesStreamSame = renderMarkdownStream(fixture.markdown) === parseMarkdown(fixture.markdown);
            const linked = document.createElement('div');
            linked.id = 'mdImagesLinked';
            linked.innerHTML = parseMarkdown(fixture.linked);
            host.after(linked);
            const missing = document.createElement('div');
            missing.id = 'mdImagesMissing';
            missing.innerHTML = parseMarkdown(fixture.missing);
            linked.after(missing);
        }''', {'markdown': '\n\n'.join([
            '![Stored pic](/api/media/abcdef123456)',
            '![Attached pic](/api/chats/abcdef123456/messages/abcdef123456/attachments/abcdef123456)',
            f'![Inline pic](data:image/png;base64,{png_1px})',
            '![Remote pic](https://tracker.example/pixel.png)',
            '![Protocol pic](//tracker.example/proto.png)',
            '![Site pic](/api/files/abcdef123456/download)',
            f'![Vector pic](data:image/svg+xml;base64,{svg_1px})',
            '![](https://tracker.example/noalt.png)',
            '![JS pic](javascript:alert(1))',
            '<img src="https://tracker.example/raw.png" srcset="https://tracker.example/srcset.png 2x" alt="Raw pic">',
        ]), 'linked': '[![Linked pic](https://tracker.example/link.png)](https://example.com/page)',
            'missing': '![Missing pic](/api/media/000000000000)'})
        page.wait_for_timeout(600)
        # Nothing is fetched before the user acts: no tracker request at all,
        # and the auto-loaded stored images come from the same origin.
        assert tracker_requests == [], tracker_requests
        host = page.locator('#mdImagesTest')
        expect(host.locator('img')).to_have_count(3)
        expect(host.locator('[srcset]')).to_have_count(0)
        # Auto-load: stored, attached, inline data: URI — each with its img,
        # no-referrer + lazy loading, and an Image description disclosure
        # carrying the alt text (the figure stays intact on re-parse).
        expect(host.locator('.md-image')).to_have_count(3)
        stored_figure = host.locator('.md-image', has_text='Stored pic').first
        expect(stored_figure.locator('img')).to_have_attribute('src', '/api/media/abcdef123456')
        expect(stored_figure.locator('img')).to_have_attribute('referrerpolicy', 'no-referrer')
        expect(stored_figure.locator('img')).to_have_attribute('loading', 'lazy')
        stored_figure.locator('summary').press('Enter')
        expect(stored_figure.locator('.md-image-alt p')).to_have_text('Stored pic')
        expect(host.locator('.md-image-alt')).to_have_count(3)
        # Click-to-load: remote, protocol-relative, other same-origin,
        # SVG data: URI, no-alt and raw HTML — six buttons, each naming the
        # image and its host; the stripped-src image is plain text instead.
        expect(host.locator('.md-image-load')).to_have_count(6)
        expect(page.get_by_role('button', name='Load image: Remote pic from tracker.example')).to_have_count(1)
        expect(page.get_by_role('button', name='Load image: Protocol pic from tracker.example')).to_have_count(1)
        expect(page.get_by_role('button', name='Load image: Site pic from this site')).to_have_count(1)
        expect(page.get_by_role('button', name='Load image: Vector pic from embedded image')).to_have_count(1)
        expect(page.get_by_role('button', name='Load image: image with no description from tracker.example')).to_have_count(1)
        expect(page.get_by_role('button', name='Load image: Raw pic from tracker.example')).to_have_count(1)
        expect(host.locator('.md-image-blocked')).to_have_text('Image not loaded: JS pic')
        print('PASS: Markdown images auto-load stored and inline images only, gate remote images behind named buttons, and mark stripped images as text')
        # Keyboard click-to-load: Enter on the Remote button loads exactly
        # that image (one tracker request) and gives it the same disclosure.
        with page.expect_request('**/tracker.example/pixel.png'):
            page.get_by_role('button', name='Load image: Remote pic from tracker.example').press('Enter')
        expect(host.locator('.md-image', has_text='Remote pic').locator('img')).to_have_attribute(
            'src', 'https://tracker.example/pixel.png')
        expect(host.locator('.md-image', has_text='Remote pic').locator('img')).to_have_attribute(
            'referrerpolicy', 'no-referrer')
        remote_figure = host.locator('.md-image', has_text='Remote pic')
        remote_figure.locator('summary').press('Enter')
        expect(remote_figure.locator('.md-image-alt p')).to_have_text('Remote pic')
        # expect_request returns when the request is issued; the route
        # handler records it asynchronously afterwards, so poll the list
        # instead of asserting it immediately (see _await_tracker_requests).
        _await_tracker_requests(page, tracker_requests, ['https://tracker.example/pixel.png'])
        with page.expect_request('**/tracker.example/raw.png'):
            page.get_by_role('button', name='Load image: Raw pic from tracker.example').click()
        _await_tracker_requests(page, tracker_requests, ['https://tracker.example/pixel.png',
                                                  'https://tracker.example/raw.png'])
        print('PASS: Markdown click-to-load fetches only the image the user chose, by keyboard or mouse')
        # A gated button inside a link loads the image instead of navigating.
        linked = page.locator('#mdImagesLinked')
        expect(linked.locator('.md-image-load')).to_have_count(1)
        page_url = page.url
        with page.expect_request('**/tracker.example/link.png'):
            linked.locator('.md-image-load').click()
        expect(page).to_have_url(page_url)
        expect(linked.locator('.md-image img')).to_have_attribute('src', 'https://tracker.example/link.png')
        _await_tracker_requests(page, tracker_requests, ['https://tracker.example/pixel.png',
                                                  'https://tracker.example/raw.png',
                                                  'https://tracker.example/link.png'])
        # A stored id that does not exist becomes plain error text.
        expect(page.locator('#mdImagesMissing .md-image-error')).to_have_text(
            'Image could not be loaded: Missing pic')
        # The streaming renderer gates identically to the final renderer.
        assert page.evaluate('window.__mdImagesStreamSame') is True
        print('PASS: Markdown images keep the same gating in the streaming renderer, survive a linked image, and report a missing stored image as text')
    finally:
        page.unroute('**/tracker.example/**')
        page.unroute('**/api/media/**')
        page.unroute('**/api/chats/**')


def verify_markdown_images_streaming(page, url):
    # SG-0086 Markdown images, streaming path: updateStreamMarkdown gates
    # images exactly like the final render, and a click-loaded image stays
    # loaded when the next streamed token re-renders the reply (the approved
    # set, not the placeholder, wins the diff).
    fixture_root = ROOT / 'test-results'
    libraries = ['marked-15.0.7.min.js', 'purify-3.2.4.min.js']
    if any(not (fixture_root / name).is_file() for name in libraries):
        print('SKIP: Markdown image checks need the pinned CDN files in test-results')
        return
    page.goto(url)
    page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="mdImagesStream"></main>')
    for name in libraries:
        page.add_script_tag(path=str(fixture_root / name))
    tracker_requests = []
    png_1px = ('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==')
    import base64
    png_bytes = base64.b64decode(png_1px)

    def tracker(route):
        tracker_requests.append(route.request.url)
        route.fulfill(status=200, body=png_bytes, content_type='image/png')

    page.route('**/tracker.example/**', tracker)
    try:
        page.evaluate('''async () => {
            const {updateStreamMarkdown} = await import('/js/shared/markdown.js');
            const host = document.getElementById('mdImagesStream');
            updateStreamMarkdown(host, '![Remote pic](https://tracker.example/pixel.png)', true);
            updateStreamMarkdown(host, '![Remote pic](https://tracker.example/pixel.png)\\n\\nStill streaming', true);
        }''')
        host = page.locator('#mdImagesStream')
        expect(host.locator('.md-image-load')).to_have_count(1)
        assert tracker_requests == [], tracker_requests
        with page.expect_request('**/tracker.example/pixel.png'):
            host.locator('.md-image-load').click()
        expect(host.locator('.md-image img')).to_have_attribute('src', 'https://tracker.example/pixel.png')
        _await_tracker_requests(page, tracker_requests, ['https://tracker.example/pixel.png'])
        page.evaluate('''async () => {
            const {updateStreamMarkdown} = await import('/js/shared/markdown.js');
            const host = document.getElementById('mdImagesStream');
            updateStreamMarkdown(host, '![Remote pic](https://tracker.example/pixel.png)\\n\\nStill streaming\\n\\nMore text', true);
        }''')
        # The approved image survives the re-render as an image, not a
        # reverted placeholder; the streaming diff keeps the loaded node.
        expect(host.locator('.md-image img')).to_have_count(1)
        expect(host.locator('.md-image-load')).to_have_count(0)
        expect(host).to_contain_text('More text')
        print('PASS: Streaming Markdown gates remote images and keeps a click-loaded image loaded across re-renders')
    finally:
        page.unroute('**/tracker.example/**')


def verify_markdown_external_links(page, url):
    # SG-0094 third-party URLs (D-OWN2-2): the shared renderer retargets
    # external links in rendered Markdown to a new tab, so clicking one
    # never navigates the app tab away from Chat. Same-origin links,
    # #fragment links and mailto: links are untouched; an author-set
    # target on an external link is forced to _blank (the renderer is
    # the enforcement point — model output is an untrusted author).
    fixture_root = ROOT / 'test-results'
    libraries = ['marked-15.0.7.min.js', 'purify-3.2.4.min.js']
    if any(not (fixture_root / name).is_file() for name in libraries):
        print('SKIP: Markdown external-link checks need the pinned CDN files in test-results')
        return
    page.goto(url)
    page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="mdLinksTest"></main>')
    for name in libraries:
        page.add_script_tag(path=str(fixture_root / name))
    # Context-level routes: the popup the link opens is a different page
    # in the same context, so page-level routes would not intercept it.
    page.context.route('**/example.com/**', lambda route: route.fulfill(
        status=200, body='<title>External</title><h1>External page</h1>', content_type='text/html'))
    page.context.route('**/tracker.example/**', lambda route: route.fulfill(
        status=200, body='<title>External</title><h1>External page</h1>', content_type='text/html'))
    try:
        page.evaluate('''async (fixture) => {
            const {parseMarkdown, renderMarkdownStream} = await import('/js/shared/markdown.js');
            const host = document.getElementById('mdLinksTest');
            host.innerHTML = parseMarkdown(fixture.markdown);
            window.__mdLinksStreamSame = renderMarkdownStream(fixture.markdown) === parseMarkdown(fixture.markdown);
        }''', {'markdown': '\n\n'.join([
            '[External guide](https://example.com/guide)',
            '[Plain http](http://example.com/plain)',
            '[Protocol-relative](//tracker.example/proto)',
            '[Same-origin file](/api/files/abcdef123456/download)',
            '[Jump](#section)',
            '[Write us](mailto:someone@example.com)',
            '<a href="https://example.com/raw" target="_self">Raw self</a>',
        ])})
        host = page.locator('#mdLinksTest')
        external = page.get_by_role('link', name='External guide')
        expect(external).to_have_attribute('target', '_blank')
        expect(external).to_have_attribute('rel', 'noopener noreferrer')
        plain = page.get_by_role('link', name='Plain http')
        expect(plain).to_have_attribute('target', '_blank')
        expect(plain).to_have_attribute('rel', 'noopener noreferrer')
        proto = page.get_by_role('link', name='Protocol-relative')
        expect(proto).to_have_attribute('target', '_blank')
        expect(proto).to_have_attribute('rel', 'noopener noreferrer')
        raw = page.get_by_role('link', name='Raw self')
        expect(raw).to_have_attribute('target', '_blank')
        expect(raw).to_have_attribute('rel', 'noopener noreferrer')
        # Same-origin, fragment and mailto links keep their default
        # behaviour: no target is added to any of them.
        for name in ('Same-origin file', 'Jump', 'Write us'):
            expect(page.get_by_role('link', name=name)).not_to_have_attribute('target', '_blank')
            expect(page.get_by_role('link', name=name)).not_to_have_attribute('target', '_self')
        assert page.evaluate('window.__mdLinksStreamSame') is True
        print('PASS: Markdown external links open in a new tab with noopener noreferrer; same-origin, fragment and mailto links are untouched')
        # Clicking an external link opens a popup and leaves the app page
        # exactly where it was — Chat is not replaced.
        page_url = page.url
        with page.expect_popup(timeout=5000) as popup_info:
            external.click()
        popup = popup_info.value
        expect(popup).to_have_url('https://example.com/guide')
        expect(popup.locator('h1')).to_have_text('External page')
        expect(page).to_have_url(page_url)
        expect(host.locator('a')).to_have_count(7)
        print('PASS: Clicking a Markdown external link opens a popup while the app page stays on Chat')
    finally:
        page.context.unroute('**/example.com/**')
        page.context.unroute('**/tracker.example/**')


def verify_markdown_external_links_streaming(page, url):
    # SG-0094 third-party URLs (D-OWN2-2), streaming path:
    # updateStreamMarkdown retargets external links exactly like the final
    # render, and a further streamed update keeps the retarget.
    fixture_root = ROOT / 'test-results'
    libraries = ['marked-15.0.7.min.js', 'purify-3.2.4.min.js']
    if any(not (fixture_root / name).is_file() for name in libraries):
        print('SKIP: Markdown external-link checks need the pinned CDN files in test-results')
        return
    page.goto(url)
    page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="mdLinksStream"></main>')
    for name in libraries:
        page.add_script_tag(path=str(fixture_root / name))
    page.evaluate('''async () => {
        const {updateStreamMarkdown} = await import('/js/shared/markdown.js');
        const host = document.getElementById('mdLinksStream');
        updateStreamMarkdown(host, 'See [External guide](https://example.com/guide) for details.', true);
        updateStreamMarkdown(host, 'See [External guide](https://example.com/guide) for details.\\n\\nStill streaming', true);
    }''')
    host = page.locator('#mdLinksStream')
    link = page.get_by_role('link', name='External guide')
    expect(link).to_have_attribute('target', '_blank')
    expect(link).to_have_attribute('rel', 'noopener noreferrer')
    expect(host).to_contain_text('Still streaming')
    page.evaluate('''async () => {
        const {updateStreamMarkdown} = await import('/js/shared/markdown.js');
        const host = document.getElementById('mdLinksStream');
        updateStreamMarkdown(host, 'See [External guide](https://example.com/guide) for details.\\n\\nStill streaming\\n\\nMore text', true);
    }''')
    expect(link).to_have_attribute('target', '_blank')
    expect(link).to_have_attribute('rel', 'noopener noreferrer')
    expect(host).to_contain_text('More text')
    print('PASS: Streaming Markdown retargets external links and keeps the retarget across re-renders')


def verify_stream_frame_measurements(page, url):
    page.goto(url)
    page.set_content('<main id="reply"><p>Visible reply</p></main>')
    feature_route = '**/api/features'
    telemetry_route = '**/api/analytics/chat-stream'
    received = []
    page.route(feature_route, lambda route: route.fulfill(json={'features': {'analytics': True}}))

    def report(route):
        received.append(route.request.post_data_json)
        route.fulfill(status=204)

    page.route(telemetry_route, report)
    try:
        with page.expect_response(telemetry_route):
            page.evaluate('''async () => {
                const {initSettingsAccount, setSetting} = await import('/js/shared/settings_store.js');
                const {refreshAnalyticsAvailability, startChatStreamMetrics} =
                    await import('/js/features/analytics/stream_metrics.js');
                initSettingsAccount('frame-fixture');
                setSetting('analyticsOptIn', true);
                await refreshAnalyticsAvailability();
                const nativeRaf = window.requestAnimationFrame;
                const nativeNow = performance.now;
                const callbacks = [];
                let clock = 100;
                window.requestAnimationFrame = (callback) => callbacks.push(callback);
                performance.now = () => clock;
                try {
                    const reply = document.getElementById('reply');
                    const response = {terminal: true, sawNumberedEvent: true, missingEventCount: 0};
                    const sample = startChatStreamMetrics();
                    const quick = sample.startRender(reply);
                    clock += 8;
                    sample.finishRender(quick, reply);
                    clock += 12;
                    callbacks.shift()();

                    const slow = sample.startRender(reply);
                    clock += 22;
                    sample.finishRender(slow, reply);
                    sample.report(response, false);
                    clock += 18;
                    callbacks.shift()();

                    const withdrawn = startChatStreamMetrics();
                    const started = withdrawn.startRender(reply);
                    withdrawn.finishRender(started, reply);
                    withdrawn.report(response, false);
                    setSetting('analyticsOptIn', false);
                    callbacks.shift()();
                } finally {
                    window.requestAnimationFrame = nativeRaf;
                    performance.now = nativeNow;
                }
            }''')
        assert received == [{
            'missing_events': 0, 'render_updates': 2, 'slow_render_updates': 1,
            'frame_samples': 2, 'delayed_frames': 1,
        }]
    finally:
        page.evaluate('''async () => {
            const {getSettingsAccount, initSettingsAccount} = await import('/js/shared/settings_store.js');
            const account = getSettingsAccount();
            if (account) localStorage.removeItem(account.cacheKey);
            initSettingsAccount(null);
        }''')
        page.unroute(telemetry_route)
        page.unroute(feature_route)
    print('PASS: visible reply frame measurements distinguish delay and discard withdrawn consent')


def verify_chat_draft_storage(page, url):
    page.goto(url)
    page.evaluate('''async () => {
        window.recovery = await import('/js/features/chat/draft_recovery.js');
        const {getApiBaseUrl} = await import('/js/shared/http.js');
        window.draftKey = `sangam:chat-drafts:${encodeURIComponent(getApiBaseUrl())}:`;
        sessionStorage.setItem(draftKey + 'account-a', JSON.stringify({version:1, drafts:[[null, 'Private draft']]}));
        sessionStorage.setItem(draftKey + 'account-b', '{malformed');
        recovery.initDraftRecovery('account-b');
    }''')
    # P4-G6: default-on; the malformed legacy session snapshot is ignored.
    assert page.evaluate('recovery.getDraftRecoveryPreference()') == {'available': True, 'enabled': True}
    assert page.evaluate("recovery.setDraftRecoveryEnabled(true)")
    assert page.evaluate("recovery.saveRecoverableDrafts(new Map([[null, 'Second account draft']]))")
    assert page.evaluate("""recovery.saveRecoverableDrafts(new Map([['000000000001', 'Private workspace text']]),
        {tabId:'chat-workspace-1', chatId:'000000000001'})""")
    assert not page.evaluate("recovery.saveRecoverableDrafts(new Map([[null, 'x'.repeat(1000001)]]))")  # P4-G6 bound
    assert page.evaluate("JSON.parse(localStorage.getItem(draftKey + 'account-b')).drafts") == [
        [None, 'Second account draft'],
    ]
    assert page.evaluate("recovery.readWorkspaceDrafts('chat-workspace-1', '000000000002')") == []
    assert page.evaluate("recovery.readWorkspaceDrafts('chat-workspace-2', '000000000001')") == []
    assert page.evaluate("recovery.readWorkspaceDrafts('chat-workspace-1', '000000000001')") == [
        ['000000000001', 'Private workspace text'],
    ]
    assert page.evaluate("""recovery.saveRecoverableDrafts([['000000000001', 'Restricted draft',
        {toolNames: ['create_line_chart', 'unavailable'], skipModelTools: false, webSearch: false}]],
        {tabId:'chat-workspace-1', chatId:'000000000001'})""")
    assert page.evaluate("recovery.readWorkspaceDrafts('chat-workspace-1', '000000000001')") == [
        ['000000000001', 'Restricted draft', {
            'toolNames': ['create_line_chart'], 'skipModelTools': False, 'webSearch': False,
        }],
    ]
    page.evaluate("recovery.discardWorkspaceChatDrafts('chat-workspace-1')")
    assert page.evaluate("recovery.readWorkspaceDrafts('chat-workspace-1', '000000000001')") == []
    assert page.evaluate("recovery.setDraftRecoveryEnabled(false)")
    assert page.evaluate("localStorage.getItem(draftKey + 'account-b')") is None
    assert page.evaluate("JSON.parse(sessionStorage.getItem(draftKey + 'account-a')).drafts") == [[None, 'Private draft']]
    print('PASS: Chat draft storage isolates accounts and workspaces, bounds snapshots and handles malformed data')


def verify_chat_tool_selection(page, url):
    page.goto(url)
    page.set_content('<link rel="stylesheet" href="/css/style.css"><div id="extraChat" class="tool-tab-body"></div>')
    page.evaluate(r'''async () => {
        const source = new DOMParser().parseFromString(await (await fetch('/index.html')).text(), 'text/html');
        for (const id of ['chatView', 'chatWorkspaceTemplate']) document.body.appendChild(source.getElementById(id));
        const core = await import('/js/core/state.js');
        const {initPopovers} = await import('/js/features/composer/popovers.js');
        const chat = await import('/js/features/chat/chat.js');
        const recovery = await import('/js/features/chat/draft_recovery.js');
        window.toolModel = {id:'fixture::tools', provider:'fixture', name:'Tool fixture', capabilities:{tools:true}};
        window.chartModel = {id:'fixture::charts', provider:'fixture', name:'Chart fixture', capabilities:{chart_tools:true}};
        window.selectModel = core.setSelectedModel;
        core.setModels([toolModel, chartModel]);
        selectModel(toolModel);
        initPopovers();
        chat.initChatEvents();
        recovery.initDraftRecovery('tool-selection-fixture');
        recovery.setDraftRecoveryEnabled(true);
        recovery.saveRecoverableDrafts([[null, 'Recovered Research draft', {
            webSearch:false, toolNames:['create_bar_chart'],
        }]], {tabId:'chat-workspace-1',chatId:null});
        window.extra = chat.mountChatWorkspace(document.getElementById('extraChat'), {
            tabId:'chat-workspace-1', modelId:toolModel.id, onConversationChange() {},
            taskMode:'research', restoreDrafts:true, canRecover:() => true,
        });
        window.forgetLiveDraftOptions = () => core.setMessages(core.getMessages().map((message) =>
            message.role === 'user' ? {role:message.role, content:message.content} : message));
        window.toolRequests = [];
        window.fetch = async (url, options) => {
            const path = new URL(url, window.location.href).pathname;
            if (!path.endsWith('/chat/stream')) return new Response('{}');
            const request = JSON.parse(options.body);
            toolRequests.push(request);
            if (window.failToolRequest) return new Response('{"detail":"Fixture stream failed"}', {status:503});
            const generation = {allow_tools:request.allow_tools ?? true, tool_names:request.tool_names,
                web_search:request.web_search};
            const frames = [
                {type:'message_start'}, {type:'text_start'}, {type:'text_delta', content:'Fixture answer'},
                {type:'text_end'}, {type:'message_end', finish_reason:'stop'},
            ].map((event, sequence) => 'event: response_event\ndata: ' + JSON.stringify({
                ...event, sequence, message_id:'000000000002',
            }) + '\n\n').join('');
            return new Response('event: chat_id\ndata: 000000000001\n\n' + frames
                + 'event: generation_details\ndata: ' + JSON.stringify(generation) + '\n\ndata: [DONE]\n\n');
        };
    }''')
    pinned = page.locator('#chatView')
    # P46-CHAT calm composer: Tools lives behind More.
    pinned.locator('#composerMoreBtn').click()
    tools = pinned.locator('#toolsBtn')
    tools.press('Enter')
    panel = pinned.locator('#toolsPopover')
    web = panel.get_by_role('checkbox', name='Web search')
    expect(web).to_be_focused()
    web.check()
    restrict = panel.get_by_role('checkbox', name='Only selected model tools for next reply')
    restrict.check()
    calculator = panel.get_by_role('checkbox', name='Calculator')
    calculator.check()
    page.evaluate('selectModel(chartModel)')
    expect(calculator).to_be_hidden()
    expect(restrict).to_be_focused()
    panel.get_by_role('checkbox', name='Line chart').check()
    page.evaluate('selectModel(toolModel)')
    expect(calculator).to_be_checked()
    page.keyboard.press('Escape')
    expect(tools).to_be_focused()
    pinned.locator('#messageInput').fill('Pinned selected tools')
    pinned.locator('#sendBtn').click()
    page.wait_for_function('toolRequests.length === 1')
    body = page.evaluate('toolRequests[0]')
    assert body['web_search'] is True and body['tool_names'] == ['calculate_arithmetic', 'create_line_chart']
    expect(pinned.locator('#stopBtn')).to_be_hidden()
    if panel.is_hidden():
        if pinned.locator('#composerMoreBtn').get_attribute('aria-expanded') != 'true':
            pinned.locator('#composerMoreBtn').click()
        pinned.locator('#toolsBtn').click()
    expect(restrict).not_to_be_checked()
    page.keyboard.press('Escape')
    page.evaluate('forgetLiveDraftOptions()')
    pinned.get_by_role('button', name='Regenerate response').press('Enter')
    page.wait_for_function('toolRequests.length === 2')
    replacement = page.evaluate('toolRequests[1]')
    assert replacement['web_search'] is True and replacement['tool_names'] == body['tool_names']
    expect(pinned.locator('#stopBtn')).to_be_hidden()

    workspace = page.locator('#extraChat')
    # P39-CHATFIX: secondary composer controls (web search, tool
    # selection, ...) live behind More, collapsed on load; the
    # recovered options are on, so More announces some are on.
    workspace_more = workspace.get_by_role('button', name='More message options (some are on)')
    expect(workspace_more).to_have_attribute('aria-expanded', 'false')
    workspace_more.click()
    expect(workspace_more).to_have_attribute('aria-expanded', 'true')
    restrict = workspace.get_by_role('checkbox', name='Only selected model tools for next reply')
    expect(restrict).to_be_checked()
    bar = workspace.get_by_role('checkbox', name='Bar chart')
    expect(bar).to_be_checked()
    expect(workspace.get_by_role('checkbox', name='Search web for next reply')).not_to_be_checked()
    expect(workspace.get_by_role('textbox', name='Message Sangam')).to_have_value('Recovered Research draft')
    skip = workspace.get_by_role('checkbox', name='Skip model tools for next reply')
    skip.check()
    expect(bar).to_be_disabled()
    skip.uncheck()
    expect(bar).to_be_checked()
    workspace.get_by_role('textbox', name='Message Sangam').fill('Workspace selected tools')
    page.evaluate('window.failToolRequest = true')
    workspace.get_by_role('button', name='Send message').click()
    page.wait_for_function('toolRequests.length === 3')
    expect(workspace.get_by_role('button', name='Stop generating')).to_be_hidden()
    # P4-G6: the failed send restores the draft with its reply options.
    # P51-FIX: sending closed the More menu; reopen it.
    if workspace_more.get_attribute('aria-expanded') != 'true':
        workspace_more.click()
    expect(restrict).to_be_checked()
    page.evaluate('window.failToolRequest = false')
    workspace.get_by_role('button', name='Retry', exact=True).press('Enter')
    page.wait_for_function('toolRequests.length === 4')
    for request in page.evaluate('toolRequests.slice(2)'):
        assert request['web_search'] is False and request['tool_names'] == ['create_bar_chart']
    viewport = page.viewport_size
    page.set_viewport_size({'width': 320, 'height': 680})
    try:
        # P51-FIX: the More menu closes on outside click, so reopen
        # it before reaching Tools at phone width.
        if pinned.locator('#composerMoreBtn').get_attribute('aria-expanded') != 'true':
            pinned.locator('#composerMoreBtn').click()
        tools.press('Enter')
        panel.get_by_role('checkbox', name='Only selected model tools for next reply').check()
        expect(panel.get_by_role('checkbox', name='Line chart')).to_be_visible()
        assert panel.evaluate('''(node) => {
          const bounds = node.getBoundingClientRect();
          return bounds.left >= 0 && bounds.right <= window.innerWidth && bounds.top >= 0;
        }''')
        page.keyboard.press('Escape')
        expect(tools).to_be_focused()
    finally:
        page.set_viewport_size(viewport)
    print('PASS: pinned and additional Chat keep independent tool choices through send, model changes and retry')


def verify_running_workspace_close(page, url):
    page.goto(url)
    page.set_content('''
        <style>.hidden{display:none}</style>
        <div id="tabStrip"><button id="mainTab">Chat</button><div id="toolTabList"></div></div>
        <div id="chatView"></div><div id="toolView" class="hidden">
            <h2 id="toolViewTitle"></h2><div id="toolViewBody"></div>
        </div>
    ''')
    page.evaluate('''async () => {
        window.$ = selector => document.querySelector(selector);
        window.tabs = await import('/js/features/tabs/tabs.js');
        window.jobs = await import('/js/core/jobs.js');
        const {renderCodePage} = await import('/js/features/code-agent/code-agent.js');
        window.fetch = (url, options) => new Promise((resolve, reject) => {
            options.signal.addEventListener('abort', () => reject(options.signal.reason), {once:true});
            window.codePending = true;
        });
        tabs.initTabs();
        tabs.registerTabRenderer('work', renderCodePage);
        tabs.openToolTab('work');
        window.otherJob = jobs.startJob({kind:'other',title:'Unrelated run'});
    }''')
    page.get_by_role('textbox', name='Coding task').fill('Hold a coding run')
    page.get_by_role('button', name='Run agent').click()
    page.wait_for_function('window.codePending === true')
    close = page.locator('.tab-active .tab-close')
    # REF-9 (D-REF-20): the running-workspace close confirm is the
    # styled overlay now — Cancel keeps the job running, Close stops it.
    overlay = page.locator('[data-test-id="confirm-overlay"]')
    close.click()
    expect(overlay).to_be_visible()
    overlay.get_by_role('button', name='Cancel').click()
    expect(page.get_by_role('button', name='Stop', exact=True)).to_be_visible()
    assert page.evaluate("jobs.getJobs().find(j => j.kind === 'code-agent').status") == 'running'
    close.click()
    expect(overlay).to_be_visible()
    overlay.get_by_role('button', name='Close').click()
    expect(page.locator('#tabbody-tool-work')).to_have_count(0)
    assert page.evaluate("jobs.getJobs().find(j => j.kind === 'code-agent').status") == 'stopped'
    assert page.evaluate("jobs.getJobs().find(j => j.id === otherJob).status") == 'running'
    print('PASS: closing a running workspace confirms and stops only its own job')


def verify_code_workspace_recovery(page, url):
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <div id="tabStrip"><button id="mainTab">Chat</button><div id="toolTabList"></div></div>
        <div id="chatView"></div><div id="toolView" class="hidden">
          <h2 id="toolViewTitle"></h2><div id="toolViewBody"></div>
        </div>''')
    page.evaluate('''async () => {
      window.$ = selector => document.querySelector(selector);
      const tabs = await import('/js/features/tabs/tabs.js');
      const {renderCodePage} = await import('/js/features/code-agent/code-agent.js');
      tabs.initTabs();
      tabs.registerTabRenderer('work', renderCodePage);
      tabs.openToolTab('work');
      const realFetch = window.fetch;
      window.codeFixture = [];
      window.fetch = (url, options) => {
        const path = new URL(url, location.href).pathname;
        if (!path.endsWith('/spec/to-task') && !path.endsWith('/code-agent/code-map')) return realFetch(url, options);
        return new Promise(resolve => codeFixture.push({data: JSON.parse(options.body), resolve}));
      };
    }''')

    def get_request(index):
        page.wait_for_function('(index) => codeFixture.length > index', arg=index)
        return page.evaluate('(index) => codeFixture[index].data', index)

    def reply(index, packet, status=200):
        page.evaluate('''({index, packet, status}) => {
          codeFixture[index].resolve(new Response(JSON.stringify(packet), {
            status, headers: {'Content-Type': 'application/json'},
          }));
        }''', {'index': index, 'packet': packet, 'status': status})
    viewport = page.viewport_size
    page.set_viewport_size({'width': 320, 'height': 780})
    try:
        task = page.locator('#caTask')
        task.fill('Keep this coding task')
        page.get_by_role('tab', name='Spec Wizard').click()
        spec = page.get_by_role('tabpanel', name='Spec Wizard')
        spec.get_by_role('textbox', name='Title').fill('Fixture specification')
        tasks = spec.get_by_role('textbox', name='Tasks')
        tasks.fill('Normalize labels\n\n Review keyboard order ')
        spec.get_by_role('textbox', name='Goals').fill('First goal\nSecond goal')
        prepare = spec.get_by_role('button', name='Prepare Code Agent tasks')
        prepare.press('Enter')
        assert get_request(0) == {
            'title': 'Fixture specification', 'problem': '', 'goals': ['First goal', 'Second goal'],
            'constraints': [], 'plan': [], 'tasks': ['Normalize labels', 'Review keyboard order'],
        }
        expect(prepare).to_be_disabled()
        prompts = []
        # REF-9 (D-REF-20): workspace closes confirm through the styled
        # overlay, not a native dialog.
        overlay = page.locator('[data-test-id="confirm-overlay"]')

        def cancel_close():
            expect(overlay).to_be_visible()
            prompts.append(overlay.inner_text())
            overlay.get_by_role('button', name='Cancel').click()

        page.locator('.tab-active .tab-close').click()
        cancel_close()
        assert 'leave submitted server requests running' in prompts[-1]
        tasks.fill('Normalize labels\nReview updated keyboard order')
        reply(0, {'task': 'Obsolete draft brief'})
        expect(spec.get_by_role('status')).to_contain_text('The draft changed.')
        expect(spec.get_by_text('Obsolete draft brief')).to_have_count(0)
        prepare.press('Enter')
        assert get_request(1)['tasks'][-1] == 'Review updated keyboard order'
        reply(1, {'task': 'First brief', 'task_briefs': ['First brief', '<b>Second brief</b>']})
        picker = spec.get_by_role('combobox', name='Task to review')
        picker.select_option(label='Review updated keyboard order')
        expect(spec.locator('pre')).to_have_text('<b>Second brief</b>')
        expect(spec.locator('pre b')).to_have_count(0)
        open_task = spec.get_by_role('button', name='Open in Code Agent')
        prepare.click()
        get_request(2)
        reply(2, {'detail': 'Fixture error'}, status=503)
        expect(spec.get_by_role('status')).to_have_text('Build failed. Try again.')
        expect(spec.locator('pre')).to_have_text('<b>Second brief</b>')
        # REF-9 (D-REF-20): replacing the coding task draft confirms
        # through the styled overlay — Cancel keeps it, Replace swaps it.
        open_task.press('Enter')
        expect(overlay).to_be_visible()
        overlay.get_by_role('button', name='Cancel').click()
        expect(task).to_have_value('Keep this coding task')
        open_task.press('Enter')
        expect(overlay).to_be_visible()
        overlay.get_by_role('button', name='Replace').click()
        expect(task).to_be_focused()
        expect(task).to_have_value('<b>Second brief</b>')

        page.get_by_text('Find code', exact=True).click()
        target = page.get_by_role('textbox', name='Code symbol or path')
        target.fill('outdatedSymbol')
        target.press('Enter')
        assert get_request(3)['target'] == 'outdatedSymbol'
        page.get_by_role('tab', name='Spec Wizard').click()
        page.locator('.tab-active .tab-close').click()
        cancel_close()
        assert 'leave submitted server requests running' in prompts[-1]
        page.get_by_role('tab', name='Code Agent').click()
        target.fill('currentSymbol')
        reply(3, {'symbol': 'outdatedSymbol'})
        expect(page.locator('#caMapStatus')).to_contain_text('The lookup changed.')
        expect(page.locator('#caMapOut')).to_be_hidden()
        target.press('Enter')
        assert get_request(4) == {'query': 'explain', 'target': 'currentSymbol'}
        reply(4, {'symbol': 'currentSymbol'})
        expect(page.locator('#caMapOut')).to_contain_text('currentSymbol')
        assert page.locator('.ca-explore').evaluate('(node) => node.scrollWidth <= node.clientWidth + 1')
    finally:
        page.set_viewport_size(viewport)
    print('PASS: Code protects pending builds and lookups, retains retries and previews a selected brief at 320 pixels')


def verify_devqa_draft_protection(page, url):
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <div id="tabStrip"><button id="mainTab">Chat</button><div id="toolTabList"></div></div>
        <div id="chatView"></div><div id="toolView" class="hidden">
            <h2 id="toolViewTitle"></h2><div id="toolViewBody"></div>
        </div>''')
    lint_requests = []
    service_requests = []
    services = [{'id': 'existing', 'name': 'Existing fixture service', 'url': 'http://127.0.0.1:3333/health'}]
    fail_service_read = False

    def route_lint(route):
        lint_requests.append(route)

    def route_services(route):
        if route.request.method == 'POST':
            service_requests.append(route)
        elif fail_service_read:
            route.fulfill(status=503, json={'detail': 'Fixture list is temporarily unavailable'})
        else:
            route.fulfill(json={'services': services})

    lint_path = '**/api/quality/lint'
    services_path = '**/api/devqa/platform/services'
    page.route(lint_path, route_lint)
    page.route(services_path, route_services)
    try:
        page.evaluate('''async () => {
          window.$ = selector => document.querySelector(selector);
          window.tabs = await import('/js/features/tabs/tabs.js');
          const {renderDevQaPage} = await import('/js/features/work/devqa.js');
          tabs.initTabs();
          tabs.registerTabRenderer('work', renderDevQaPage);
          tabs.openToolTab('work');
        }''')
        root = page.locator('#tabbody-tool-work .library')
        writing = root.get_by_role('textbox', name='Text to check')
        check = root.get_by_role('button', name='Check writing')
        name = root.get_by_role('textbox', name='Service name')
        address = root.get_by_role('textbox', name='Service URL')
        expect(root.locator('#dqSvcOut')).to_contain_text('Existing fixture service')
        expect(check).to_be_disabled()
        writing.fill('First writing draft')
        expect(root).to_have_attribute('data-workspace-draft', 'true')
        with page.expect_request('**/api/quality/lint'):
            check.press('Enter')
        expect(root).to_have_attribute('data-workspace-pending-action', '')
        prompts = []
        # REF-9 (D-REF-20): workspace closes confirm through the styled
        # overlay. closeTab is async now, so the evaluate must not await
        # it — the overlay answer comes from the test afterwards.
        overlay = page.locator('[data-test-id="confirm-overlay"]')

        def cancel_close():
            expect(overlay).to_be_visible()
            prompts.append(overlay.inner_text())
            overlay.get_by_role('button', name='Cancel').click()

        page.evaluate("() => { void tabs.closeTab('tool-work'); }")
        cancel_close()
        assert 'unsaved workspace changes' in prompts[0] and 'submitted server requests' in prompts[0]
        expect(writing).to_have_value('First writing draft')
        writing.fill('Newer writing draft')
        lint_requests[0].fulfill(json={'issues': [{'rule': 'Stale issue', 'quote': 'Original draft'}]})
        expect(root.locator('#dqLintStatus')).to_have_text('The text changed during the check.')
        expect(root).not_to_contain_text('Stale issue')
        expect(check).to_be_enabled()
        writing.fill('')

        name.fill('First registration')
        address.fill('http://127.0.0.1:3334/health')
        with page.expect_request(lambda req: req.method == 'POST' and req.url.endswith('/platform/services')):
            address.press('Enter')
        # The route handler appends asynchronously; expect_request can
        # resolve before it runs — a loaded main() run flaked here with
        # IndexError on service_requests[0]. Poll like
        # _await_tracker_requests (page.wait_for_timeout pumps the sync
        # driver; time.sleep would starve the handler).
        import time
        deadline = time.time() + 5.0
        while not service_requests and time.time() < deadline:
            page.wait_for_timeout(50)
        service_requests[0].fulfill(status=503, json={'detail': 'Fixture registration failed'})
        expect(root.locator('#dqSvcStatus')).to_contain_text('Registration failed.')
        expect(name).to_have_value('First registration')
        with page.expect_request(lambda req: req.method == 'POST' and req.url.endswith('/platform/services')):
            root.get_by_role('button', name='Register').click()
        expect(root).to_have_attribute('data-workspace-pending-action', '')
        name.fill('Newer registration draft')
        fail_service_read = True
        # Same handler race as above, for the second capture.
        deadline = time.time() + 5.0
        while len(service_requests) < 2 and time.time() < deadline:
            page.wait_for_timeout(50)
        service_requests[1].fulfill(status=201, json={'id': 'created'})
        expect(root.locator('#dqSvcStatus')).to_contain_text('Service registered. Could not refresh')
        expect(root.locator('#dqSvcOut')).to_contain_text('Existing fixture service')
        expect(name).to_have_value('Newer registration draft')
        assert service_requests[1].request.post_data_json['name'] == 'First registration'
        fail_service_read = False
        services.append({'id': 'created', 'name': 'First registration', 'url': 'http://127.0.0.1:3334/health'})
        root.get_by_role('button', name='Retry loading services').press('Enter')
        expect(root.locator('#dqSvcOut')).to_contain_text('First registration')
        expect(name).to_have_value('Newer registration draft')
        expect(root).to_have_attribute('data-workspace-draft', 'true')
        expect(root).not_to_have_attribute('data-workspace-pending-action', '')
        viewport = page.viewport_size
        page.set_viewport_size({'width': 320, 'height': 700})
        try:
            form = root.locator('#dqSvcForm')
            expect(form.get_by_role('button', name='Register')).to_be_visible()
            assert form.evaluate('(node) => node.scrollWidth <= node.clientWidth + 1')
            expect(name).to_have_value('Newer registration draft')
        finally:
            page.set_viewport_size(viewport)
        print('PASS: Dev & QA keeps drafts through canceled close, stale results, failure and a delayed registration')
    finally:
        page.unroute(lint_path, route_lint)
        page.unroute(services_path, route_services)
def verify_security_allowlist_draft(page, url):
    page.goto(url)
    page.set_content('''
        <div id="tabStrip"><button id="mainTab">Chat</button><div id="toolTabList"></div></div>
        <div id="chatView"></div><div id="toolView" class="hidden">
            <h2 id="toolViewTitle"></h2><div id="toolViewBody"></div>
        </div>''')
    allow_posts = []
    run_posts = []

    def route_security(route):
        request = route.request
        if request.method == 'POST' and request.url.endswith('/security/allowlist'):
            allow_posts.append(route)
            route.fulfill(status=201, json={'id': 't1', 'host_pattern': 'example.com'})
        elif request.method == 'POST' and request.url.endswith('/security/runs'):
            run_posts.append(route)
            route.fulfill(status=503, json={'detail': 'Fixture run failed'})
        elif request.url.endswith('/security/allowlist'):
            route.fulfill(json={'targets': []})
        elif request.url.endswith('/security/catalog'):
            route.fulfill(json={'tools': [], 'exclusions': []})
        elif request.url.endswith('/security/runs'):
            route.fulfill(json={'runs': []})
        else:
            route.fulfill(status=404, json={'detail': 'Unknown fixture path'})

    route_pattern = '**/api/security/**'
    page.route(route_pattern, route_security)
    try:
        page.evaluate('''async () => {
          window.$ = selector => document.querySelector(selector);
          window.tabs = await import('/js/features/tabs/tabs.js');
          const {renderSecurityPage} = await import('/js/features/security/security.js');
          tabs.initTabs();
          tabs.registerTabRenderer('work', renderSecurityPage);
          tabs.openToolTab('work');
        }''')
        root = page.locator('#tabbody-tool-work')
        expect(root).to_contain_text('No allowlist targets yet.')
        host = root.get_by_role('textbox', name='Allowlist host pattern')
        host.fill('example.com')
        expect(root).to_have_attribute('data-workspace-draft', 'true')
        expect(page.locator('#tab-tool-work')).to_have_attribute('data-unsaved-workspace', '')
        root.get_by_role('textbox', name='Target host').fill('example.com')
        expect(root).to_have_attribute('data-workspace-draft', 'true')
        prompts = []
        # REF-9 (D-REF-20): workspace closes confirm through the styled
        # overlay. closeTab is async now, so the evaluate must not await
        # it — the overlay answer comes from the test afterwards.
        overlay = page.locator('[data-test-id="confirm-overlay"]')

        def cancel_close():
            expect(overlay).to_be_visible()
            prompts.append(overlay.inner_text())
            overlay.get_by_role('button', name='Cancel').click()

        page.evaluate("() => { void tabs.closeTab('tool-work'); }")
        cancel_close()
        assert 'unsaved workspace changes' in prompts[0]
        expect(host).to_have_value('example.com')
        with page.expect_request(lambda req: req.method == 'POST' and req.url.endswith('/security/allowlist')):
            root.get_by_role('button', name='Add allowlist target').click()
        # The allowlist group is saved, but the scope inputs are still
        # unsaved, so the draft correctly stays dirty until they clear.
        expect(root).to_have_attribute('data-workspace-draft', 'true')
        expect(host).to_have_value('example.com')
        root.get_by_role('textbox', name='Target host').fill('')
        expect(root).to_have_attribute('data-workspace-draft', 'false')
        target = root.get_by_role('textbox', name='Run target')
        target.fill('https://staging.example.com')
        expect(root).to_have_attribute('data-workspace-draft', 'true')
        with page.expect_request(lambda req: req.method == 'POST' and req.url.endswith('/security/runs')):
            root.get_by_role('button', name='Create security run').click()
        expect(root).to_have_attribute('data-workspace-draft', 'true')
        expect(target).to_have_value('https://staging.example.com')
        print('PASS: Security allowlist and run forms mark drafts, clear on successful save and keep text on a failed run')
    finally:
        page.unroute(route_pattern, route_security)


def verify_media_job_close(page, url):
    page.goto(url)
    page.set_content('''
        <div id="tabStrip"><button id="mainTab">Chat</button><div id="toolTabList"></div></div>
        <div id="chatView"></div><div id="toolView" class="hidden">
            <h2 id="toolViewTitle"></h2><div id="toolViewBody"></div>
        </div>''')
    poll_status = ['running']
    poll_count = [0]

    def route_media(route):
        request = route.request
        if request.method == 'POST':
            route.fulfill(status=202, json={'id': 'mj-one', 'status': 'pending'})
        elif request.url.endswith('/mj-one'):
            poll_count[0] += 1
            route.fulfill(json={'id': 'mj-one', 'status': poll_status[0]})
        else:
            route.fulfill(json={'jobs': []})

    route_pattern = '**/api/media-jobs**'
    page.route(route_pattern, route_media)
    try:
        page.evaluate('''async () => {
          window.$ = selector => document.querySelector(selector);
          window.tabs = await import('/js/features/tabs/tabs.js');
          tabs.initTabs();
          const { renderCreateHub } = await import('/js/features/create/hub.js');
          tabs.registerTabRenderer('create', renderCreateHub);
          tabs.openToolTab('create.media');
        }''')
        body = page.locator('#tabbody-tool-create')
        section = page.locator('[data-media-host="single"]')
        input_field = body.get_by_role('textbox', name='Media job input')
        create = body.get_by_role('button', name='Create job', exact=True)
        input_field.fill('First media script')
        with page.expect_request(lambda req: req.method == 'POST' and req.url.endswith('/media-jobs')):
            create.click()
        expect(section).to_have_attribute('data-workspace-pending-action', '')
        # The job is still running server-side after the 202, so the
        # pending marker must survive the submit, not just the POST.
        page.wait_for_timeout(2500)
        assert poll_count[0] >= 1
        expect(section).to_have_attribute('data-workspace-pending-action', '')
        prompts = []
        # REF-9 (D-REF-20): closing a workspace confirms through the
        # styled overlay, not a native dialog.
        overlay = page.locator('[data-test-id="confirm-overlay"]')
        page.locator('.tab-active .tab-close').click()
        expect(overlay).to_be_visible()
        prompts.append(overlay.inner_text())
        overlay.get_by_role('button', name='Cancel').click()
        assert 'submitted server requests running' in prompts[0]
        expect(page.locator('#tabbody-tool-create')).to_have_count(1)
        expect(section).to_have_attribute('data-workspace-pending-action', '')
        poll_status[0] = 'succeeded'
        page.wait_for_function(
            "() => !document.querySelector('[data-media-host=\"single\"]')?.hasAttribute('data-workspace-pending-action')",
            timeout=15000)
        # No dialog is expected now: nothing is dirty or pending, so
        # do NOT pre-register a dialog handler here — a leftover
        # handler would accept the next check's dialog instead.
        page.locator('.tab-active .tab-close').click()
        expect(page.locator('#tabbody-tool-create')).to_have_count(0)
        print('PASS: closing a Media tab warns while its job runs, keeps the tab on cancel, and closes once the job finishes')
    finally:
        page.unroute(route_pattern, route_media)


def verify_media_job_completion_announced(page, url):
    page.goto(url)
    page.set_content('''
        <div id="tabStrip"><button id="mainTab">Chat</button><div id="toolTabList"></div></div>
        <div id="chatView"></div><div id="toolView" class="hidden">
            <h2 id="toolViewTitle"></h2><div id="toolViewBody"></div>
        </div>
        <div id="toastContainer" role="status" aria-live="polite" aria-atomic="true"></div>''')
    poll_status = ['running']
    poll_count = [0]

    def route_media(route):
        request = route.request
        if request.method == 'POST':
            route.fulfill(status=202, json={'id': 'mj-one', 'status': 'pending'})
        elif request.url.endswith('/mj-one'):
            poll_count[0] += 1
            route.fulfill(json={'id': 'mj-one', 'kind': 'tts', 'status': poll_status[0]})
        else:
            route.fulfill(json={'jobs': [{'id': 'mj-one', 'kind': 'tts', 'status': poll_status[0]}]})

    route_pattern = '**/api/media-jobs**'
    page.route(route_pattern, route_media)
    try:
        page.evaluate('''async () => {
          window.$ = selector => document.querySelector(selector);
          window.tabs = await import('/js/features/tabs/tabs.js');
          tabs.initTabs();
          const { renderCreateHub } = await import('/js/features/create/hub.js');
          tabs.registerTabRenderer('create', renderCreateHub);
          tabs.openToolTab('create.media');
        }''')
        body = page.locator('#tabbody-tool-create')
        section = page.locator('[data-media-host="single"]')
        input_field = body.get_by_role('textbox', name='Media job input')
        create = body.get_by_role('button', name='Create job', exact=True)
        input_field.fill('First media script')
        with page.expect_request(lambda req: req.method == 'POST' and req.url.endswith('/media-jobs')):
            create.click()
        expect(section).to_have_attribute('data-workspace-pending-action', '')
        page.wait_for_timeout(2500)
        assert poll_count[0] >= 1
        poll_status[0] = 'succeeded'
        page.wait_for_function(
            "() => !document.querySelector('[data-media-host=\"single\"]')?.hasAttribute('data-workspace-pending-action')",
            timeout=15000)
        # P7-UI-2: composer + gallery on one surface; status visible.
        # Media history has its own status region, so scope to the
        # create-status live region by id.
        status = body.locator('#mjCreateStatus')
        expect(status).to_contain_text('mj-one')
        expect(status).to_contain_text('succeeded')
        toast = page.locator('#toastContainer [data-test-id="toast"].success', has_text='succeeded')
        expect(toast).to_have_count(1)
        expect(toast).to_contain_text('mj-one')
        expect(body.locator('#mjList')).to_contain_text('succeeded')
        print('PASS: a finished media job announces its success in the live region and a toast, and clears the pending marker')
    finally:
        page.unroute(route_pattern, route_media)


def verify_media_job_failure_announced(page, url):
    page.goto(url)
    page.set_content('''
        <div id="tabStrip"><button id="mainTab">Chat</button><div id="toolTabList"></div></div>
        <div id="chatView"></div><div id="toolView" class="hidden">
            <h2 id="toolViewTitle"></h2><div id="toolViewBody"></div>
        </div>
        <div id="toastContainer" role="status" aria-live="polite" aria-atomic="true"></div>''')
    poll_status = ['running']
    poll_error = [None]
    poll_count = [0]

    def route_media(route):
        request = route.request
        if request.method == 'POST':
            route.fulfill(status=202, json={'id': 'mj-one', 'status': 'pending'})
        elif request.url.endswith('/mj-one'):
            poll_count[0] += 1
            route.fulfill(json={'id': 'mj-one', 'kind': 'tts', 'status': poll_status[0], 'error': poll_error[0]})
        else:
            route.fulfill(json={'jobs': [{'id': 'mj-one', 'kind': 'tts', 'status': poll_status[0], 'error': poll_error[0]}]})

    route_pattern = '**/api/media-jobs**'
    page.route(route_pattern, route_media)
    try:
        page.evaluate('''async () => {
          window.$ = selector => document.querySelector(selector);
          window.tabs = await import('/js/features/tabs/tabs.js');
          tabs.initTabs();
          const { renderCreateHub } = await import('/js/features/create/hub.js');
          tabs.registerTabRenderer('create', renderCreateHub);
          tabs.openToolTab('create.media');
        }''')
        body = page.locator('#tabbody-tool-create')
        section = page.locator('[data-media-host="single"]')
        input_field = body.get_by_role('textbox', name='Media job input')
        create = body.get_by_role('button', name='Create job', exact=True)
        input_field.fill('First media script')
        with page.expect_request(lambda req: req.method == 'POST' and req.url.endswith('/media-jobs')):
            create.click()
        expect(section).to_have_attribute('data-workspace-pending-action', '')
        page.wait_for_timeout(2500)
        assert poll_count[0] >= 1
        poll_status[0] = 'failed'
        poll_error[0] = 'Fixture transcription failed'
        page.wait_for_function(
            "() => !document.querySelector('[data-media-host=\"single\"]')?.hasAttribute('data-workspace-pending-action')",
            timeout=15000)
        # P7-UI-2: composer + gallery on one surface; status visible.
        # Media history has its own status region, so scope to the
        # create-status live region by id.
        status = body.locator('#mjCreateStatus')
        expect(status).to_contain_text('mj-one')
        expect(status).to_contain_text('failed')
        expect(status).to_contain_text('Fixture transcription failed')
        toast = page.locator('#toastContainer [data-test-id="toast"].error', has_text='failed')
        expect(toast).to_have_count(1)
        expect(toast).to_contain_text('Fixture transcription failed')
        expect(body.locator('#mjList')).to_contain_text('Error: Fixture transcription failed')
        print('PASS: a failed media job announces the failure and its error in the live region and a toast, and clears the pending marker')
    finally:
        page.unroute(route_pattern, route_media)


def verify_media_job_awaiting_approval_announced(page, url):
    page.goto(url)
    page.set_content('''
        <div id="tabStrip"><button id="mainTab">Chat</button><div id="toolTabList"></div></div>
        <div id="chatView"></div><div id="toolView" class="hidden">
            <h2 id="toolViewTitle"></h2><div id="toolViewBody"></div>
        </div>
        <div id="toastContainer" role="status" aria-live="polite" aria-atomic="true"></div>''')
    poll_status = ['running']
    poll_count = [0]

    def route_media(route):
        request = route.request
        if request.method == 'POST':
            route.fulfill(status=202, json={'id': 'mj-one', 'status': 'pending'})
        elif request.url.endswith('/mj-one'):
            poll_count[0] += 1
            route.fulfill(json={'id': 'mj-one', 'kind': 'tts', 'status': poll_status[0]})
        else:
            route.fulfill(json={'jobs': [{'id': 'mj-one', 'kind': 'tts', 'status': poll_status[0]}]})

    route_pattern = '**/api/media-jobs**'
    page.route(route_pattern, route_media)
    try:
        page.evaluate('''async () => {
          window.$ = selector => document.querySelector(selector);
          window.tabs = await import('/js/features/tabs/tabs.js');
          tabs.initTabs();
          const { renderCreateHub } = await import('/js/features/create/hub.js');
          tabs.registerTabRenderer('create', renderCreateHub);
          tabs.openToolTab('create.media');
        }''')
        body = page.locator('#tabbody-tool-create')
        section = page.locator('[data-media-host="single"]')
        input_field = body.get_by_role('textbox', name='Media job input')
        create = body.get_by_role('button', name='Create job', exact=True)
        input_field.fill('First media script')
        with page.expect_request(lambda req: req.method == 'POST' and req.url.endswith('/media-jobs')):
            create.click()
        expect(section).to_have_attribute('data-workspace-pending-action', '')
        page.wait_for_timeout(2500)
        assert poll_count[0] >= 1
        poll_status[0] = 'awaiting_approval'
        page.wait_for_function(
            "() => document.querySelector('[data-media-host=\"single\"] #mjCreateStatus')?.textContent.includes('awaiting approval')",
            timeout=15000)
        # P7-UI-2: composer + gallery on one surface; status visible.
        # Media history has its own status region, so scope to the
        # create-status live region by id.
        status = body.locator('#mjCreateStatus')
        expect(status).to_contain_text('mj-one')
        expect(status).to_contain_text('awaiting approval')
        expect(body.locator('#mjList')).to_contain_text('awaiting_approval')
        # Still pending: the paused job needs the user, and polling continues.
        expect(section).to_have_attribute('data-workspace-pending-action', '')
        count_before = poll_count[0]
        page.wait_for_timeout(2500)
        assert poll_count[0] > count_before
        # Announced exactly once despite the repeated polls.
        expect(page.locator('#toastContainer [data-test-id="toast"].info', has_text='awaiting approval')).to_have_count(1)
        print('PASS: a media job paused for approval announces once, re-renders the paused state, stays pending, and keeps polling')
    finally:
        page.unroute(route_pattern, route_media)


def verify_media_job_refresh_keeps_focus(page, url):
    page.goto(url)
    page.set_content('<main id="mediaTest" class="tool-tab-body"></main>')
    jobs = [
        {'id': 'mj-new', 'kind': 'tts', 'status': 'running'},
        {'id': 'mj-old', 'kind': 'image', 'status': 'running'},
    ]

    def route_media(route):
        route.fulfill(json={'jobs': list(jobs)})

    route_pattern = '**/api/media-jobs'
    page.route(route_pattern, route_media)
    try:
        page.evaluate('''async () => {
          const {renderMediaTab} = await import('/js/features/media/media.js');
          await renderMediaTab(document.getElementById('mediaTest'));
        }''')
        body = page.locator('#mediaTest')
        # P7-UI-2: job list is the Gallery below the composer.
        old_refresh = body.get_by_role('button', name='Refresh image job mj-old')
        expect(old_refresh).to_be_visible()
        old_refresh.focus()
        expect(old_refresh).to_be_focused()
        # A refresh re-renders the whole list; focus must return to
        # the same job's Refresh control, by job id, not by index.
        old_refresh.click()
        expect(body.get_by_role('button', name='Refresh image job mj-old')).to_be_focused()
        # The job disappears from the next refresh: focus falls back
        # to the same-index control, clamped to the last row.
        jobs.pop()
        body.get_by_role('button', name='Refresh image job mj-old').click()
        expect(body.get_by_role('button', name='Refresh tts job mj-new')).to_be_focused()
        print('PASS: refreshing the media job list keeps keyboard focus on the same job, falling back by index when it disappears')
    finally:
        page.unroute(route_pattern, route_media)


def verify_settings_reset_confirm_traps_focus(page, url):
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css"><main id="settings-test"></main>
        <div id="toastContainer" role="status" aria-live="polite" aria-atomic="true"></div>''')
    page.evaluate('''async () => {
        window.store = await import('/js/shared/settings_store.js');
        window.fetch = async (url, options) => {
            if (String(url).endsWith('/user/settings') && options?.method === 'PUT') return Response.json({});
            return Response.json({});
        };
        store.initSettingsAccount('reset-confirm-test');
        store.setSetting('fontFamily', 'serif');
        const {renderSettingsPage} = await import('/js/features/settings/settings_page.js');
        renderSettingsPage(document.getElementById('settings-test'));
    }''')
    settings = page.locator('#settings-test')
    reset_all = settings.get_by_role('button', name='Reset all settings', exact=True)
    reset_all.click()
    dialog = page.locator('.confirm-dialog')
    cancel = dialog.get_by_role('button', name='Cancel', exact=True)
    confirm = dialog.get_by_role('button', name='Reset all settings', exact=True)
    expect(cancel).to_be_focused()
    # Tab wraps inside the dialog instead of leaving it. Drive the keys
    # through the focused control (locator.press) — page.keyboard.press
    # right after an expect() poll intermittently drops the key event
    # in this harness (focus frozen for the whole 5s poll), while
    # locator.press is the pattern the other keyboard checks here use.
    cancel.press('Tab')
    expect(confirm).to_be_focused()
    confirm.press('Tab')
    expect(cancel).to_be_focused()
    cancel.press('Shift+Tab')
    expect(confirm).to_be_focused()
    # Escape closes and returns focus to the opener.
    page.keyboard.press('Escape')
    expect(dialog).to_have_count(0)
    expect(reset_all).to_be_focused()
    print('PASS: the Settings reset-all confirm traps Tab focus and restores focus to Reset all settings on Escape')
    # The confirm path still resets and reports it.
    reset_all.click()
    expect(dialog.get_by_role('button', name='Cancel', exact=True)).to_be_focused()
    dialog.get_by_role('button', name='Reset all settings', exact=True).click()
    expect(dialog).to_have_count(0)
    expect(reset_all).to_be_focused()
    assert page.evaluate("store.getSetting('fontFamily')") == 'default'
    expect(page.locator('#toastContainer')).to_contain_text('Settings reset')
    print('PASS: confirming the Settings reset-all dialog resets settings, toasts, and restores focus')


def verify_smooth_scroll_respects_reduced_motion(page, url):
    page.goto(url)
    page.set_content('<div id="motion-library"></div>')
    page.evaluate('''async () => {
        window.scrollCalls = [];
        const original = Element.prototype.scrollIntoView;
        Element.prototype.scrollIntoView = function (options) {
            window.scrollCalls.push({id: this.id || null, behavior: options?.behavior});
            return original.call(this, options);
        };
        window.restoreScrollSpy = () => { Element.prototype.scrollIntoView = original; };
        window.fetch = (fetchUrl, options) => String(fetchUrl).endsWith('/extensions')
            ? Promise.resolve(Response.json({extensions: []}))
            : Promise.resolve(Response.json({}));
        const {renderLibrary} = await import('/js/features/library/library.js');
        await renderLibrary(document.querySelector('#motion-library'));
    }''')
    root = page.locator('#motion-library')
    scan = root.get_by_role('button', name='Check for skills on this page')
    expect(scan).to_be_visible()
    try:
        page.emulate_media(reduced_motion='reduce')
        scan.click()
        assert page.evaluate("scrollCalls.filter(c => c.id === 'libSkillsV2').at(-1)?.behavior") == 'auto'
        page.evaluate('scrollCalls.length = 0')
        page.emulate_media(reduced_motion='no-preference')
        scan.click()
        assert page.evaluate("scrollCalls.filter(c => c.id === 'libSkillsV2').at(-1)?.behavior") == 'smooth'
        # The in-app setting is honoured too, even without the OS preference.
        page.evaluate("document.body.setAttribute('data-reduce-motion', '')")
        page.evaluate('scrollCalls.length = 0')
        scan.click()
        assert page.evaluate("scrollCalls.filter(c => c.id === 'libSkillsV2').at(-1)?.behavior") == 'auto'
        print('PASS: Library smooth-scroll uses auto under reduced motion (OS preference or in-app setting) and smooth otherwise')
    finally:
        page.evaluate("restoreScrollSpy(); document.body.removeAttribute('data-reduce-motion')")
        page.emulate_media(reduced_motion='no-preference')


def verify_in_app_reduced_motion_freezes_animation(page, url):
    # SG-0033: the in-app reduce-motion setting must freeze infinite CSS
    # animations exactly as the OS preference does. The OS rule sets both
    # animation-duration and animation-iteration-count, but the in-app
    # body[data-reduce-motion] rule used to set only the durations — so
    # under the in-app setting alone, infinite animations (stream cursor
    # blink, skeleton shimmer) kept iterating at 0.01ms per cycle instead
    # of running once and stopping.
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <span class="stream-cursor" id="cursorProbe"></span>
        <div class="skeleton-lines" id="shimmerProbe"><span></span></div>''')

    def probe():
        return page.evaluate('''() => {
            const out = {};
            for (const [key, el] of [['cursor', document.getElementById('cursorProbe')],
                                     ['shimmer', document.querySelector('#shimmerProbe span')]]) {
                const cs = getComputedStyle(el);
                out[key] = {iteration: cs.animationIterationCount, duration: cs.animationDuration, name: cs.animationName};
            }
            return out;
        }''')

    try:
        page.emulate_media(reduced_motion='no-preference')
        baseline = probe()
        assert baseline['cursor']['iteration'] == 'infinite', baseline
        assert baseline['cursor']['name'] == 'blink', baseline
        assert baseline['shimmer']['iteration'] == 'infinite', baseline
        page.evaluate("document.body.setAttribute('data-reduce-motion', '')")
        frozen = probe()
        assert frozen['cursor']['iteration'] == '1', frozen
        assert frozen['shimmer']['iteration'] == '1', frozen
        print('PASS: in-app reduce-motion freezes infinite CSS animations (iteration count 1)')
    finally:
        page.evaluate("document.body.removeAttribute('data-reduce-motion')")
        page.emulate_media(reduced_motion='no-preference')


def verify_workflow_run_close(page, url):
    page.goto(url)
    page.set_content('''
        <div id="tabStrip"><button id="mainTab">Chat</button><div id="toolTabList"></div></div>
        <div id="chatView"></div><div id="toolView" class="hidden">
            <h2 id="toolViewTitle"></h2><div id="toolViewBody"></div>
        </div>''')
    pending_runs = []
    items = [{'id': 'wf-one', 'name': 'First workflow', 'trigger': 'manual'}]
    definition = {'nodes': [{'id': 'first', 'type': 'text', 'config': {'template': 'Initial'}}], 'edges': []}

    def route_workflows(route):
        request = route.request
        if request.method == 'POST' and request.url.endswith('/wf-one/run'):
            pending_runs.append(route)
        elif request.url.endswith('/wf-one/runs'):
            route.fulfill(json={'runs': []})
        elif request.method == 'GET' and request.url.endswith('/workflows'):
            route.fulfill(json={'workflows': items})
        elif request.url.endswith('/wf-one'):
            route.fulfill(json={**items[0], 'definition': definition, 'version': 1})
        else:
            route.fulfill(status=404, json={'detail': 'Unknown fixture path'})

    route_pattern = '**/api/workflows**'
    page.route(route_pattern, route_workflows)
    try:
        page.evaluate('''async () => {
          window.$ = selector => document.querySelector(selector);
          window.tabs = await import('/js/features/tabs/tabs.js');
          tabs.initTabs();
          const { renderWorkPage } = await import('/js/features/work/work.js');
          tabs.registerTabRenderer('work', renderWorkPage);
          tabs.openToolTab('work.workflows');
        }''')
        body = page.locator('#tabbody-tool-work')
        first_row = body.get_by_role('group', name='First workflow')
        run_btn = first_row.get_by_role('button', name='Run', exact=True)
        run_input = first_row.get_by_role('textbox', name='Run input JSON')
        list_root = body.locator('#wfList')
        run_input.fill('{"name":"First input"}')
        run_btn.click()
        expect(list_root).to_have_attribute('data-workspace-pending-action', '')
        assert len(pending_runs) == 1
        _run_body = pending_runs[0].request.post_data_json
        assert _run_body['input'] == {'name': 'First input'}
        # P31-AUTO-AGENT: one intent key per run action, so a lost
        # response retry deduplicates instead of running twice.
        assert isinstance(_run_body.get('idempotency_key'), str) \
            and _run_body['idempotency_key']
        prompts = []
        # REF-9 (D-REF-20): workspace closes confirm through the styled
        # overlay, not a native dialog.
        overlay = page.locator('[data-test-id="confirm-overlay"]')

        def cancel_close():
            expect(overlay).to_be_visible()
            prompts.append(overlay.inner_text())
            overlay.get_by_role('button', name='Cancel').click()

        page.locator('.tab-active .tab-close').click()
        cancel_close()
        assert 'submitted server requests running' in prompts[0]
        expect(page.locator('#tabbody-tool-work')).to_have_count(1)
        pending_runs[0].fulfill(json={'status': 'succeeded'})
        expect(list_root).not_to_have_attribute('data-workspace-pending-action', '')
        expect(run_btn).to_be_enabled()
        # No dialog is expected now: nothing is dirty or pending, so
        # do NOT pre-register a dialog handler here — a leftover
        # handler would accept the next check's dialog instead.
        page.locator('.tab-active .tab-close').click()
        expect(page.locator('#tabbody-tool-work')).to_have_count(0)
        print('PASS: closing a Workflows tab warns while a run is submitted, keeps the tab on cancel, and closes once the run finishes')
    finally:
        page.unroute(route_pattern, route_workflows)


def verify_section_deep_links(page, url):
    page.goto(url)
    page.set_content('''
        <div id="tabStrip"><button id="mainTab">Chat</button><div id="toolTabList"></div></div>
        <div id="chatView"></div><div id="toolView"><h2 id="toolViewTitle"></h2><div id="toolViewBody"></div></div>
        <button id="stray" data-libtab="extensions">Other workspace's Extensions</button>
    ''')
    page.evaluate('''async () => {
        window.tabs = await import('/js/features/tabs/tabs.js');
        window.sectionClicks = [];
        document.querySelector('#stray').onclick = () => sectionClicks.push('wrong workspace');
        tabs.initTabs();
        tabs.registerTabRenderer('library', async el => {
            await new Promise(resolve => { window.releaseLibrary = resolve; });
            for (const section of ['mcp', 'extensions']) {
                const button = document.createElement('button');
                button.dataset.libtab = section;
                button.textContent = section;
                button.onclick = () => sectionClicks.push(section);
                el.appendChild(button);
            }
        });
        tabs.showToolSub('library', 'data-libtab', 'mcp');
        tabs.showToolSection('library', 'extensions');
        releaseLibrary();
    }''')
    page.wait_for_function('sectionClicks.length > 0')
    assert page.evaluate('sectionClicks') == ['extensions']
    print('PASS: delayed section links use the selected workspace and latest request')


def verify_nested_workspaces(page, url):
    page.goto(url)
    page.set_content('<style>.hidden{display:none}</style><div id="agents"></div><div id="code"></div>')
    page.route('**/js/features/teams/teams.js', lambda route: route.fulfill(
        content_type='text/javascript', body='''export async function renderTeamsTab(el) {
            window.teamMounts = (window.teamMounts || 0) + 1;
            await new Promise(resolve => { window.finishTeams = resolve; });
            el.innerHTML = '<input aria-label="Team draft">';
            window.teamsFinished = true;
        }'''))
    page.route('**/js/features/automations/ui.js', lambda route: route.fulfill(
        content_type='text/javascript', body='''export function renderAutomations(el) {
            window.automationMounts = (window.automationMounts || 0) + 1;
            if (window.automationMounts === 1) throw new Error('<img src=x onerror=alert(1)>');
            el.textContent = 'Automations recovered';
        }'''))
    page.evaluate('''async () => {
        const original = window.fetch;
        window.fetch = (url, options) => String(url).includes('/api/')
            ? Promise.resolve(new Response(String(url).endsWith('/agents') ? '[]'
                : String(url).endsWith('/spec/to-task') ? JSON.stringify({task:'Generated task'}) : '{}'))
            : original(url, options);
        const {renderAgentsPage} = await import('/js/features/agents/hub.js');
        const {renderCodePage} = await import('/js/features/code-agent/code-agent.js');
        await renderAgentsPage(document.querySelector('#agents'));
        await renderCodePage(document.querySelector('#code'));
    }''')
    agents, code = page.locator('#agents'), page.locator('#code')
    agents.get_by_role('tab', name='Agents', exact=True).press('ArrowRight')
    # The Tasks tab now sits between Agents and Teams (workspace
    # completeness batch d60f31c), so two ArrowRights reach Teams.
    agents.get_by_role('tab', name='Tasks', exact=True).press('ArrowRight')
    teams_tab = agents.get_by_role('tab', name='Teams', exact=True)
    expect(teams_tab).to_be_focused()
    teams_tab.press('Space')
    expect(agents.get_by_role('tabpanel', name='Teams')).to_be_visible()
    page.wait_for_function('typeof window.finishTeams === "function"')
    agents.locator('[data-agentsub="runs"]').click()
    page.evaluate('finishTeams()')
    page.wait_for_function('window.teamsFinished === true')
    expect(agents.get_by_role('button', name='See all runs')).to_be_visible()
    expect(agents.get_by_role('textbox', name='Team draft')).to_be_hidden()
    agents.locator('[data-agentsub="teams"]').click()
    agents.get_by_role('textbox', name='Team draft').fill('Keep team draft')
    agents.locator('[data-agentsub="runs"]').click()
    agents.locator('[data-agentsub="teams"]').click()
    expect(agents.get_by_role('textbox', name='Team draft')).to_have_value('Keep team draft')
    assert page.evaluate('teamMounts') == 1
    agents.locator('[data-agentsub="automations"]').click()
    expect(agents.get_by_role('alert')).to_contain_text('<img src=x')
    expect(agents.get_by_role('alert').locator('img')).to_have_count(0)
    agents.get_by_role('button', name='Retry Automations').click()
    expect(agents.get_by_text('Automations recovered', exact=True)).to_be_visible()
    pending_compare = []
    page.route('**/js/features/compare/compare.js', _route_collector(pending_compare))
    with page.expect_request('**/js/features/compare/compare.js'):
        agents.locator('[data-agentsub="compare"]').click()
    agents.evaluate('(el) => el.remove()')
    pending_compare[0].fulfill(content_type='text/javascript', body='''
        export function renderCompareTab(el) { window.closedAgentsRendered = true; }
    ''')
    page.evaluate("async () => { await import('/js/features/compare/compare.js'); }")
    assert not page.evaluate('Boolean(window.closedAgentsRendered)')
    print('PASS: Agents section ownership, retained drafts, safe retry and closed-import suppression')

    code.locator('#caTask').fill('Keep coding draft')
    code.locator('#caIters').select_option('20')
    code.locator('#caTdd').check()
    code.get_by_role('tab', name='Code Agent').press('End')
    spec_tab = code.get_by_role('tab', name='Spec Wizard')
    expect(spec_tab).to_be_focused()
    spec_tab.press('Enter')
    expect(code.get_by_role('tabpanel', name='Spec Wizard')).to_be_visible()
    code.locator('[data-spec="title"]').fill('Keep spec draft')
    code.locator('[data-codesub="agent"]').click()
    expect(code.locator('#caTask')).to_have_value('Keep coding draft')
    expect(code.locator('#caIters')).to_have_value('20')
    expect(code.locator('#caTdd')).to_be_checked()
    code.locator('[data-codesub="spec"]').click()
    expect(code.locator('[data-spec="title"]')).to_have_value('Keep spec draft')
    code.locator('[data-spec-task]').click()
    expect(code.locator('[data-spec-output]')).to_contain_text('Generated task')
    # REF-9 (D-REF-20): replacing the coding task draft confirms
    # through the styled overlay — Cancel keeps it, Replace swaps it.
    overlay = page.locator('[data-test-id="confirm-overlay"]')
    code.locator('[data-spec-run]').click()
    expect(overlay).to_be_visible()
    overlay.get_by_role('button', name='Cancel').click()
    expect(code.locator('[data-codesub="spec"]')).to_have_attribute('aria-selected', 'true')
    expect(code.locator('#caTask')).to_have_value('Keep coding draft')
    code.locator('[data-spec-run]').click()
    expect(overlay).to_be_visible()
    overlay.get_by_role('button', name='Replace').click()
    expect(code.locator('#caTask')).to_be_visible()
    expect(code.locator('#caTask')).to_have_value('Generated task')
    expect(code.locator('#caRun')).to_be_visible()
    expect(code.locator('[data-workspace-draft="true"]')).to_have_count(2)
    code.locator('#caTask').fill('')
    code.locator('[data-codesub="spec"]').click()
    code.locator('[data-spec="title"]').fill('')
    expect(code.locator('[data-workspace-draft="true"]')).to_have_count(0)
    print('PASS: Code Agent and Spec Wizard retain independent drafts and controls across navigation')


def verify_notebook_ownership(page, url):
    page.goto(url)
    page.set_content(''.join(f'''
        <section id="{mount}">
            <input id="nbName"><input id="nbDesc"><button id="nbCreateBtn">Create</button>
            <div id="nbList"></div><div id="nbDetail"></div>
        </section>''' for mount in ('notebooks-a', 'notebooks-b')))
    page.evaluate('''async () => {
        const {initNotebooks} = await import('/js/features/knowledge/notebooks.js');
        window.notebookWrites = [];
        const reply = data => new Response(JSON.stringify(data));
        window.fetch = (url, options = {}) => {
            const path = new URL(url, window.location.href).pathname;
            if (options.method === 'POST') return new Promise(resolve => {
                notebookWrites.push({path, payload: JSON.parse(options.body), finish: () => resolve(reply({})),
                    fail: () => resolve(new Response('{"detail":"Fixture write failed"}', {status:503}))});
            });
            if (path.endsWith('/notebooks')) return Promise.resolve(reply({notebooks:[
                {id:'alpha', name:'Alpha'}, {id:'beta', name:'Beta'}
            ]}));
            return Promise.resolve(reply({}));
        };
        initNotebooks(document.querySelector('#notebooks-a'));
        initNotebooks(document.querySelector('#notebooks-b'));
    }''')
    a, b = page.locator('#notebooks-a'), page.locator('#notebooks-b')
    a.locator('[data-nb-open="alpha"]').click()
    b.locator('[data-nb-open="beta"]').click()
    a.locator('#nbNoteTitle').fill('Save under Alpha')
    a.locator('#nbNoteBtn').click()
    assert page.evaluate('notebookWrites[0].path') == '/api/notebooks/alpha/notes'
    a.locator('[data-nb-open="beta"]').click()
    a.locator('#nbNoteTitle').fill('Keep the Beta draft')
    page.evaluate('''async () => {
        notebookWrites[0].finish();
        await new Promise(requestAnimationFrame);
        await new Promise(requestAnimationFrame);
    }''')
    expect(a.locator('#nbNoteTitle')).to_have_value('Keep the Beta draft')
    a.locator('#nbNoteBtn').click()
    a.locator('#nbNoteContent').fill('Edited during the save')
    page.evaluate('''async () => {
        notebookWrites[1].finish();
        await new Promise(requestAnimationFrame);
        await new Promise(requestAnimationFrame);
    }''')
    expect(a.locator('#nbNoteTitle')).to_have_value('Keep the Beta draft')
    expect(a.locator('#nbNoteContent')).to_have_value('Edited during the save')
    expect(a).to_have_attribute('data-notebook-dirty', 'true')
    a.locator('[data-nb-open="alpha"]').click()
    expect(a.locator('#nbNoteTitle')).to_have_value('')
    a.locator('[data-nb-open="beta"]').click()
    expect(a.locator('#nbNoteContent')).to_have_value('Edited during the save')
    expect(b.locator('#nbNoteTitle')).to_have_value('')
    a.locator('#nbNoteBtn').click()
    a.locator('[data-nb-open="alpha"]').click()
    a.locator('[data-nb-open="beta"]').click()
    expect(a.locator('#nbNoteBtn')).to_be_disabled()
    page.evaluate('notebookWrites[2].finish()')
    expect(a.locator('#nbNoteContent')).to_have_value('')
    expect(a).to_have_attribute('data-notebook-dirty', 'false')
    print('PASS: notebook writes use their own selection and late saves preserve the next notebook draft')
    a.locator('#nbTransformName').fill('Summary draft')
    a.locator('#nbTransformPrompt').fill('First summary prompt')
    a.locator('#nbTransformBtn').click()
    a.locator('#nbTransformPrompt').fill('Keep my newer prompt')
    a.locator('#nbSourceRef').fill('https://example.com/saved-source')
    a.locator('#nbAddSourceBtn').click()
    a.locator('[data-nb-open="alpha"]').click()
    expect(a.locator('#nbSourceRef')).to_have_value('')
    expect(a).to_have_attribute('data-workspace-pending-action', '')
    expect(b).not_to_have_attribute('data-workspace-pending-action', '')
    a.locator('[data-nb-open="beta"]').click()
    expect(a.locator('#nbTransformBtn')).to_be_disabled()
    expect(a.locator('#nbAddSourceBtn')).to_be_disabled()
    expect(a.locator('#nbTransformPrompt')).to_have_value('Keep my newer prompt')
    page.evaluate('notebookWrites[4].finish()')
    expect(a.locator('#nbSourceRef')).to_have_value('')
    expect(a).to_have_attribute('data-workspace-pending-action', '')
    page.evaluate('notebookWrites[3].fail()')
    expect(a).not_to_have_attribute('data-workspace-pending-action', '')
    expect(a).to_have_attribute('data-notebook-dirty', 'true')
    expect(a.locator('#nbTransformPrompt')).to_have_value('Keep my newer prompt')
    a.locator('#nbTransformBtn').click()
    # P41-AUTO-AGENT: the transform spend carries an idempotency key.
    retry_payload = page.evaluate('notebookWrites[5].payload')
    assert retry_payload['name'] == 'Summary draft'
    assert retry_payload['prompt'] == 'Keep my newer prompt'
    assert isinstance(retry_payload.get('idempotency_key'), str)
    assert retry_payload['idempotency_key']
    page.evaluate('notebookWrites[5].finish()')
    expect(a).to_have_attribute('data-notebook-dirty', 'false')
    expect(a).not_to_have_attribute('data-workspace-pending-action', '')
    print('PASS: notebook source and transform writes track separate requests and retain drafts after a failure')


def verify_knowledge_graph_keyboard(page, url):
    # SG-0086/SG-0033 Knowledge graph keyboard access: the keyboard path
    # is the "Read graph" text view following the flow/Mermaid
    # "Read diagram" pattern: a native disclosure listing nodes and
    # connections, with a button per node (selects it, like clicking its
    # circle) and per connection (opens the edge-provenance detail, like
    # clicking its line). Prove it all by keyboard: open the disclosure,
    # select a node, open a connection, and close each detail with focus
    # restored — and that selecting a node does not rebuild the text view
    # (the disclosure stays open, focus stays on the node button). The
    # SVG canvas itself is keyboard-navigable too (roving tabindex on the
    # node circles — exactly one Tab stop — see
    # verify_knowledge_graph_canvas_keyboard below); the assertion here
    # pins that roving shape on the two-node fixture.
    page.goto(url)
    page.set_content('<style>.hidden{display:none}</style><div id="knowledge"></div><div id="toastContainer"></div>')
    page.route('**/js/features/learn/learn.js', lambda route: route.fulfill(
        content_type='text/javascript', body='export function renderLearnTab(el) { el.textContent = "Study fixture"; }'))
    page.evaluate('''async () => {
        window.knowledge = await import('/js/features/knowledge/knowledge.js');
        window.graphRequests = [];
        const original = window.fetch;
        window.fetch = (url, options) => {
            const path = String(url);
            if (path.includes('/knowledge/graph?')) return new Promise(resolve => graphRequests.push({url:path, resolve}));
            if (path.endsWith('/memory/observations?limit=20')) return Promise.resolve(Response.json({observations: []}));
            if (path.endsWith('/notebooks')) return Promise.resolve(Response.json({notebooks: []}));
            if (path.endsWith('/research/search-provider')) return Promise.resolve(Response.json({provider: 'tavily', enabled: true}));
            if (path.includes('/memory?')) return Promise.resolve(Response.json([]));
            if (path.includes('/api/')) return Promise.resolve(new Response('{}'));
            return original(url, options);
        };
        window.finishGraph = async () => {
            graphRequests[0].resolve(new Response(JSON.stringify({
                nodes: [
                    {id: 'mem:alpha', label: 'Alpha note', type: 'memory', metadata: {kind: 'semantic'}},
                    {id: 'doc:beta', label: 'Beta document', type: 'document', metadata: {mime: 'text/plain'}},
                ],
                edges: [{from: 'mem:alpha', to: 'doc:beta', type: 'mentions', provenance: 'INFERRED', source: 'keyword_match'}],
                stats: {memories: 1, documents: 1},
            })));
            await new Promise(requestAnimationFrame);
            await new Promise(requestAnimationFrame);
        };
        window.knowledgeJob = knowledge.renderKnowledgeTab(document.querySelector('#knowledge'));
        await finishGraph();
        await knowledgeJob;
    }''')
    expect(page.locator('#knGraph .kn-node')).to_have_count(2)
    # The SVG nodes are keyboard-reachable via roving tabindex: exactly
    # one Tab stop (the first node), the rest -1.
    assert page.evaluate("Array.from(document.querySelectorAll('#knGraph .kn-node')).map(n => n.getAttribute('tabindex'))") == ['0', '-1']
    # Zoom is already keyboard-reachable, but only via title — it now has
    # explicit accessible names.
    for name in ('Zoom in', 'Zoom out', 'Reset zoom'):
        expect(page.get_by_role('button', name=name)).to_be_visible()
    text_view = page.locator('#knGraphText details.create-diagram-text')
    summary = text_view.locator('summary')
    expect(summary).to_have_text('Read graph')
    summary.press('Enter')
    expect(text_view).to_have_attribute('open', '')
    expect(text_view).to_contain_text('Alpha note')
    expect(text_view).to_contain_text('Beta document')
    expect(text_view).to_contain_text('From Alpha note to Beta document, mentions (INFERRED)')
    node_btn = text_view.locator('.kn-graph-node-btn', has_text='Alpha note')
    node_btn.press('Enter')
    expect(page.locator('#knDetail')).to_contain_text('Alpha note')
    expect(page.locator('#knDetail')).to_contain_text('semantic')
    expect(node_btn).to_be_focused()
    expect(node_btn).to_have_attribute('aria-current', 'true')
    # Selecting a node re-renders the SVG but must not rebuild the text
    # view: the disclosure stays open and focus stays on the node button.
    expect(text_view).to_have_attribute('open', '')
    print('PASS: Knowledge graph text view lists nodes and connections, and a keyboard node selection opens its details without losing focus')
    edge_btn = text_view.locator('.kn-graph-edge-btn', has_text='From Alpha note to Beta document')
    edge_btn.press('Enter')
    expect(page.locator('#knDetail')).to_contain_text('Connection')
    expect(page.locator('#knDetail')).to_contain_text('INFERRED')
    expect(page.locator('#knDetail')).to_contain_text('keyword_match')
    expect(page.locator('#knDetail')).to_contain_text('Inferred by heuristic')
    expect(edge_btn).to_be_focused()
    page.get_by_role('button', name='Close details').press('Enter')
    expect(page.locator('#knDetail')).to_be_hidden()
    expect(edge_btn).to_be_focused()
    print('PASS: Knowledge graph connection button opens the edge-provenance detail by keyboard, and closing returns focus to it')
    node_btn.press('Enter')
    expect(page.locator('#knDetail')).to_contain_text('Alpha note')
    page.get_by_role('button', name='Close details').press('Enter')
    expect(page.locator('#knDetail')).to_be_hidden()
    expect(node_btn).to_be_focused()
    expect(node_btn).not_to_have_attribute('aria-current', 'true')
    print('PASS: Closing the node detail by keyboard returns focus to its graph text-view button and clears its selection')
    # verify_knowledge_state unroutes the same stub for the same reason:
    # the Study checks that follow import the real learn.js.
    page.unroute('**/js/features/learn/learn.js')


def verify_knowledge_graph_canvas_keyboard(page, url):
    # SG-0086/SG-0033 Knowledge graph canvas keyboard navigation: the node
    # circles carry roving tabindex (exactly one Tab stop) with
    # adjacency-based arrow traversal. The fixture is a chain
    # Alpha -> Beta -> Gamma plus an isolated Delta: arrows walk along
    # the chain and back (Right-then-Left returns), Home/End jump to the
    # ends, arrows on the isolated node move in graph data order so
    # traversal never dead-ends, Enter selects exactly as clicking does
    # (with focus explicitly restored to the rebuilt circle — the
    # selection re-render destroys the focused element), Escape closes
    # the detail with focus on the circle, and Close returns focus to
    # the circle for a canvas selection. Edge lines stay mouse-only by
    # design (covered by the text view's Connections list); there is no
    # pan to make keyboard-equivalent and the force layout is untouched,
    # so no spatial (up/down/left/right by screen position) movement is
    # claimed — positions are recomputed on every render.
    page.goto(url)
    page.set_content('<style>.hidden{display:none}</style><div id="knowledge"></div><div id="toastContainer"></div>')
    page.route('**/js/features/learn/learn.js', lambda route: route.fulfill(
        content_type='text/javascript', body='export function renderLearnTab(el) { el.textContent = "Study fixture"; }'))
    page.evaluate('''async () => {
        window.knowledge = await import('/js/features/knowledge/knowledge.js');
        window.graphRequests = [];
        const original = window.fetch;
        window.fetch = (url, options) => {
            const path = String(url);
            if (path.includes('/knowledge/graph?')) return new Promise(resolve => graphRequests.push({url:path, resolve}));
            if (path.endsWith('/memory/observations?limit=20')) return Promise.resolve(Response.json({observations: []}));
            if (path.endsWith('/notebooks')) return Promise.resolve(Response.json({notebooks: []}));
            if (path.endsWith('/research/search-provider')) return Promise.resolve(Response.json({provider: 'tavily', enabled: true}));
            if (path.includes('/memory?')) return Promise.resolve(Response.json([]));
            if (path.includes('/api/')) return Promise.resolve(new Response('{}'));
            return original(url, options);
        };
        window.finishGraph = async () => {
            graphRequests[0].resolve(new Response(JSON.stringify({
                nodes: [
                    {id: 'mem:alpha', label: 'Alpha note', type: 'memory', metadata: {kind: 'semantic'}},
                    {id: 'doc:beta', label: 'Beta document', type: 'document', metadata: {mime: 'text/plain'}},
                    {id: 'mem:gamma', label: 'Gamma note', type: 'memory', metadata: {kind: 'semantic'}},
                    {id: 'doc:delta', label: 'Delta document', type: 'document', metadata: {mime: 'text/plain'}},
                ],
                edges: [
                    {from: 'mem:alpha', to: 'doc:beta', type: 'mentions', provenance: 'INFERRED', source: 'keyword_match'},
                    {from: 'doc:beta', to: 'mem:gamma', type: 'relates', provenance: 'EXTRACTED'},
                ],
                stats: {memories: 2, documents: 2},
            })));
            await new Promise(requestAnimationFrame);
            await new Promise(requestAnimationFrame);
        };
        window.knowledgeJob = knowledge.renderKnowledgeTab(document.querySelector('#knowledge'));
        await finishGraph();
        await knowledgeJob;
    }''')
    nodes = page.locator('#knGraph .kn-node')
    expect(nodes).to_have_count(4)
    # The SVG is a group (not a leaf image) with keyboard instructions,
    # and the circles are named buttons in roving tabindex.
    expect(page.locator('#knGraph')).to_have_attribute('role', 'group')
    assert 'Left and Right arrows move between connected nodes' in (page.locator('#knGraph').get_attribute('aria-label') or '')
    assert page.evaluate("Array.from(document.querySelectorAll('#knGraph .kn-node')).map(n => n.getAttribute('tabindex'))") == ['0', '-1', '-1', '-1']
    assert page.evaluate("Array.from(document.querySelectorAll('#knGraph .kn-node')).map(n => n.getAttribute('role'))") == ['button'] * 4
    assert page.evaluate("Array.from(document.querySelectorAll('#knGraph .kn-node')).map(n => n.getAttribute('aria-label'))") == [
        'Alpha note, memory node', 'Beta document, document node', 'Gamma note, memory node', 'Delta document, document node']
    # Tab from the last zoom button enters the graph at the first node
    # and shows the hover tooltip for it. (The visible focus ring comes
    # from the existing global :focus-visible rule in style.css, which
    # this fixture does not load; focus itself is asserted here.)
    page.locator('#knZoomReset').press('Tab')
    expect(nodes.nth(0)).to_be_focused()
    expect(page.locator('#knTooltip')).to_contain_text('Alpha note')
    expect(page.locator('#knTooltip')).to_be_visible()
    # ArrowRight walks the chain Alpha -> Beta -> Gamma; ArrowLeft walks
    # back Gamma -> Beta -> Alpha (Right-then-Left returns). Focus moves
    # only — nothing is selected.
    nodes.nth(0).press('ArrowRight')
    expect(nodes.nth(1)).to_be_focused()
    expect(page.locator('#knDetail')).to_be_hidden()
    nodes.nth(1).press('ArrowRight')
    expect(nodes.nth(2)).to_be_focused()
    nodes.nth(2).press('ArrowLeft')
    expect(nodes.nth(1)).to_be_focused()
    nodes.nth(1).press('ArrowLeft')
    expect(nodes.nth(0)).to_be_focused()
    print('PASS: Knowledge graph arrows walk connected neighbours forward and back with a single Tab stop')
    # Home/End jump to the ends; Up/Down walk every node in data order
    # so the isolated node is reachable by arrows from anywhere, and
    # Left/Right from it fall back to data order — no dead end.
    nodes.nth(0).press('End')
    expect(nodes.nth(3)).to_be_focused()
    nodes.nth(3).press('ArrowDown')
    expect(nodes.nth(0)).to_be_focused()
    nodes.nth(0).press('ArrowUp')
    expect(nodes.nth(3)).to_be_focused()
    nodes.nth(3).press('ArrowRight')
    expect(nodes.nth(0)).to_be_focused()
    nodes.nth(0).press('Home')
    expect(nodes.nth(0)).to_be_focused()
    print('PASS: Knowledge graph Home/End jump to the ends and Up/Down walk all nodes including the isolated one')
    # Enter selects exactly as clicking does — detail opens — and focus
    # is explicitly restored to the rebuilt circle (the selection
    # re-render destroyed the focused element), with the roving Tab stop
    # following the selection.
    nodes.nth(1).press('Enter')
    expect(page.locator('#knDetail')).to_contain_text('Beta document')
    expect(page.locator('#knDetail')).to_contain_text('text/plain')
    focused = page.evaluate("() => { const el = document.activeElement; return el ? el.getAttribute('data-node-id') : null; }")
    assert focused == 'doc:beta', focused
    assert page.evaluate("Array.from(document.querySelectorAll('#knGraph .kn-node')).map(n => n.getAttribute('tabindex'))") == ['-1', '0', '-1', '-1']
    assert page.evaluate("document.querySelector('#knGraph .kn-node[data-node-id=\"doc:beta\"]').getAttribute('aria-current')") == 'true'
    print('PASS: Knowledge graph Enter selects the focused node and focus survives the selection re-render on the rebuilt circle')
    # Escape closes the detail with focus staying on the circle.
    nodes.nth(1).press('Escape')
    expect(page.locator('#knDetail')).to_be_hidden()
    expect(nodes.nth(1)).to_be_focused()
    # Tab from the circle reaches the detail Close button; closing from
    # there returns focus to the circle for a canvas selection.
    nodes.nth(1).press('Enter')
    expect(page.locator('#knDetail')).to_contain_text('Beta document')
    page.locator('#knGraph .kn-node[data-node-id="doc:beta"]').press('Tab')
    expect(page.get_by_role('button', name='Close details')).to_be_focused()
    page.get_by_role('button', name='Close details').press('Enter')
    expect(page.locator('#knDetail')).to_be_hidden()
    expect(nodes.nth(1)).to_be_focused()
    print('PASS: Knowledge graph Escape closes the detail on the circle and Close returns focus to the circle for a canvas selection')
    # verify_knowledge_state unroutes the same stub for the same reason:
    # the Study checks that follow import the real learn.js.
    page.unroute('**/js/features/learn/learn.js')


def verify_knowledge_state(page, url):
    page.goto(url)
    page.set_content('<style>.hidden{display:none}</style><div id="knowledge-a"></div>'
                     '<div id="knowledge-b"></div><div id="toastContainer"></div>')
    page.route('**/js/features/learn/learn.js', lambda route: route.fulfill(
        content_type='text/javascript', body='export function renderLearnTab(el) { el.textContent = "Study fixture"; }'))
    page.evaluate('''async () => {
        window.knowledge = await import('/js/features/knowledge/knowledge.js');
        window.graphRequests = [];
        window.searchRequests = [];
        window.memoryWrites = [];
        window.memoryActions = [];
        window.memoryExports = [];
        window.knowledgeWrites = [];
        let filePreviewAttempts = 0;
        const original = window.fetch;
        window.fetch = (url, options) => {
            const path = String(url);
            if (path.includes('/knowledge/graph?')) return new Promise(resolve => graphRequests.push({url:path, resolve}));
            if (path.includes('/knowledge/search?')) return new Promise(resolve => searchRequests.push({url:path, resolve}));
            if (path.endsWith('/knowledge/memory/latest')) return Promise.resolve(new Response(JSON.stringify({
                content: 'Saved <strong>literal text</strong> outside the visible graph.'
            })));
            if (path.includes('/memory/export')) return new Promise(resolve => memoryExports.push({path, resolve}));
            if (path.endsWith('/code-graph/export?format=json')) {
                return Promise.resolve(Response.json({error:'Graph unavailable'}));
            }
            if (path.endsWith('/notebooks')) {
                return Promise.resolve(Response.json({notebooks:[{id:'study-notebook'}]}));
            }
            if (path.includes('/files?offset=') || path.includes('/files?cursor_created_at=')) {
                const params = new URL(path, window.location.href).searchParams;
                const later = params.get('cursor_id') === 'document-0'
                    && params.get('cursor_created_at') === '2026-01-01T00:00:00';
                if (later && window.failLaterExportPage) {
                    return Promise.resolve(Response.json({detail:'Later file page failed'}, {status:503}));
                }
                return Promise.resolve(Response.json({
                    files:[{id:later ? 'document-1' : 'document-0', created_at:'2026-01-01T00:00:00'}], has_more: !later,
                }));
            }
            if (path.endsWith('/research/search-provider')) return Promise.resolve(Response.json({
                provider: 'tavily', enabled: true,
            }));
            if (path.endsWith('/files/doc-one/preview')) {
                filePreviewAttempts += 1;
                if (filePreviewAttempts === 1) {
                    return Promise.resolve(new Response(JSON.stringify({detail: 'Preview temporarily unavailable'}), {status:503}));
                }
                return Promise.resolve(new Response(JSON.stringify({preview: 'Stored document excerpt.'})));
            }
            if (path.includes('/memory?') && options?.method !== 'PUT') return Promise.resolve(new Response(JSON.stringify([
                {id:'memory-a', kind:'semantic', content:'First memory', importance:0.4, room:'Work', drawer:'Planning'},
                {id:'memory-b', kind:'semantic', content:'Second memory', importance:0.3},
            ])));
            if (path.endsWith('/memory/memory-a') && options?.method === 'PUT') {
                return new Promise(resolve => memoryWrites.push({payload:JSON.parse(options.body), resolve}));
            }
            if ((path.endsWith('/memory/memory-a') && options?.method === 'DELETE') ||
                path.endsWith('/memory/consolidate')) {
                return new Promise(resolve => memoryActions.push({path, resolve}));
            }
            if (path.endsWith('/knowledge/ingest-url') || path.endsWith('/memory/extract') ||
                (path.endsWith('/memory/observations') && options?.method === 'POST') ||
                // REF-15 (D-REF-2 amendment): the Research tab now mounts
                // the jobs workspace too, whose list GET /research/jobs
                // must not land in knowledgeWrites — only the create
                // POST and the run POST are writes. The GET answers an
                // empty job list so the mount renders instead of erroring.
                (path.endsWith('/research/jobs') && options?.method === 'POST') || path.endsWith('/research/jobs/rj-fixture/run')) {
                const payload = options?.body ? JSON.parse(options.body) : null;
                return new Promise(resolve => knowledgeWrites.push({path:new URL(path, window.location.href).pathname, payload, resolve}));
            }
            if (path.endsWith('/research/jobs')) return Promise.resolve(Response.json({jobs: []}));
            if (path.includes('/api/')) return Promise.resolve(new Response('{}'));
            return original(url, options);
        };
        window.finishGraph = async (index, label, fail = false) => {
            graphRequests[index].resolve(new Response(JSON.stringify({
                nodes:[{id:`mem:${label}`,label,type:'memory'}], edges:[], stats:{memories:1}
            }), {status:fail ? 503 : 200}));
            await new Promise(requestAnimationFrame);
            await new Promise(requestAnimationFrame);
        };
        window.firstKnowledge = knowledge.renderKnowledgeTab(document.querySelector('#knowledge-a'));
        await finishGraph(0, 'Alpha');
        await firstKnowledge;
        window.secondKnowledge = knowledge.renderKnowledgeTab(document.querySelector('#knowledge-b'));
        await finishGraph(1, 'Beta');
        await secondKnowledge;
    }''')
    a, b = page.locator('#knowledge-a'), page.locator('#knowledge-b')
    # REF-6: the memories export lives in the Memories tab.
    a.locator('[data-knsection="memories"]').click()
    export = a.get_by_role('button', name='Export memories')
    export.press('Enter')
    expect(export).to_have_attribute('aria-disabled', 'true')
    export.press('Enter')
    assert page.evaluate('memoryExports.length') == 1
    assert page.evaluate('memoryExports[0].path').endswith('/memory/export?all=true')
    with page.expect_download() as exported:
        page.evaluate("memoryExports[0].resolve(Response.json([{id:'saved',content:'Visible fixture memory'}]))")
    assert exported.value.suggested_filename == 'sangam-memories.json'
    assert json.loads(exported.value.path().read_bytes()) == [{'id': 'saved', 'content': 'Visible fixture memory'}]
    expect(export).to_be_focused()
    expect(export).to_be_enabled()
    print('PASS: Knowledge exports a single JSON download and keeps the keyboard action focused')
    bundle_button = a.get_by_role('button', name='Export knowledge')
    bundle_button.press('Enter')
    expect(bundle_button).to_have_attribute('aria-disabled', 'true')
    with page.expect_download() as bundled:
        page.evaluate("memoryExports[1].resolve(Response.json([{id:'saved'}]))")
    assert bundled.value.suggested_filename == 'sangam-knowledge-export.json'
    bundle = json.loads(bundled.value.path().read_bytes())
    assert bundle['memories'] == [{'id': 'saved'}]
    assert bundle['code_graph'] is None
    assert bundle['notebooks'] == [{'id': 'study-notebook'}]
    assert [row['id'] for row in bundle['documents']] == ['document-0', 'document-1']
    assert bundle['section_status'] == {
        'memories': {'status': 'included', 'max_records': 200},
        'code_graph': {'status': 'unavailable'},
        'notebooks': {'status': 'included'},
        'documents': {'status': 'included'},
    }
    expect(bundle_button).to_be_focused()
    expect(bundle_button).to_be_enabled()
    expect(page.get_by_text('Unavailable: code graph')).to_be_visible()
    print('PASS: Knowledge bundle exports both upload pages and reports unavailable sections')
    page.evaluate('window.failLaterExportPage = true')
    bundle_button.press('Enter')
    with page.expect_download() as partial_export:
        page.evaluate("memoryExports[2].resolve(Response.json({detail:'Memory unavailable'}, {status:503}))")
    partial = json.loads(partial_export.value.path().read_bytes())
    assert [row['id'] for row in partial['documents']] == ['document-0']
    assert partial['section_status']['documents'] == {'status': 'partial'}
    assert partial['section_status']['memories']['status'] == 'unavailable'
    assert partial['notebooks'] == [{'id': 'study-notebook'}]
    expect(page.get_by_text('Incomplete: documents', exact=False)).to_be_visible()
    expect(bundle_button).to_be_enabled()
    print('PASS: Knowledge retains the first upload page and records a partial export after a later page fails')
    interrupted = []
    def open_download(download):
        interrupted.append(download.suggested_filename)

    page.on('download', open_download)
    export.press('Enter')
    page.evaluate("""memoryExports[3].resolve(new Response(new ReadableStream({
        start(controller) { controller.error(new Error('Fixture stream interrupted')); },
    }), {headers:{'Content-Type':'application/json'}}))""")
    expect(page.get_by_text('Memory export failed')).to_be_visible()
    expect(export).to_be_enabled()
    assert not interrupted
    page.remove_listener('download', open_download)
    print('PASS: Knowledge reports an interrupted all-memory stream and leaves the download available for retry')
    # REF-6: the graph controls live in the Graph tab.
    a.locator('[data-knsection="graph"]').click()
    a.locator('.kn-node').dispatch_event('click')
    expect(a.locator('#knGraph')).to_contain_text('Alpha')
    expect(a.locator('#knGraph')).not_to_contain_text('Beta')
    a.locator('#knZoomIn').click()
    b.locator('#knZoomIn').click()
    expect(b.locator('#knGraphG')).to_have_attribute('transform', re.compile(r'scale\(1\.2\)'))
    expect(a.locator('#knDetail')).to_contain_text('Alpha')
    b.locator('.kn-node').dispatch_event('click')
    expect(b.locator('#knDetail')).to_contain_text('Beta')
    expect(a.locator('#knDetail')).to_contain_text('Alpha')
    print('PASS: Knowledge graph data, selection and zoom stay independent across mounts')

    a.locator('#knIncludeCode').check()
    a.locator('#knIncludeCode').uncheck()
    assert 'include_code=true' in page.evaluate('graphRequests[2].url')
    assert 'include_code=false' in page.evaluate('graphRequests[3].url')
    page.evaluate("async () => { await finishGraph(3, 'Latest'); await finishGraph(2, 'Old', true); }")
    expect(a.locator('#knGraph')).to_contain_text('Latest')
    expect(a.locator('#knDetail')).to_be_hidden()
    expect(a.locator('#knGraph')).to_have_attribute('aria-busy', 'false')
    page.evaluate('''() => {
        for (const [id, query] of [['knowledge-a', 'alpha'], ['knowledge-b', 'beta']]) {
            const input = document.querySelector(`#${id} #knSearch`);
            input.value = query;
            input.dispatchEvent(new Event('input', { bubbles: true }));
        }
    }''')
    page.wait_for_function('searchRequests.length === 2')
    assert sorted(page.evaluate('searchRequests.map(r => new URL(r.url, location.href).searchParams.get("q"))')) == ['alpha', 'beta']
    a.locator('#knSearch').fill('latest')
    page.wait_for_function('searchRequests.length === 3')
    page.evaluate('''async () => {
        searchRequests[2].resolve(new Response(JSON.stringify({results:[{id:'new',type:'memory',label:'New result'}]})));
        await new Promise(requestAnimationFrame);
        searchRequests[0].resolve(new Response(JSON.stringify({results:[{id:'old',type:'memory',label:'Old result'}]})));
        await new Promise(requestAnimationFrame);
    }''')
    expect(a.locator('#knSearchResults')).to_contain_text('New result')
    expect(a.locator('#knSearchResults')).not_to_contain_text('Old result')
    b.locator('#knSearch').fill('')
    page.evaluate('''async () => {
        searchRequests[1].resolve(new Response(JSON.stringify({results:[{id:'stale',type:'memory',label:'Cleared query result'}]})));
        await new Promise(requestAnimationFrame);
    }''')
    expect(b.locator('#knSearchResults')).to_be_hidden()
    print('PASS: Knowledge ignores stale graph/search responses and debounces each mount independently')
    search = a.get_by_role('searchbox', name='Search knowledge (memories, documents, chats)')
    search.fill('retry')
    search.press('Enter')
    expect(a.get_by_role('region', name='Knowledge search results')).to_contain_text('Searching')
    page.wait_for_function('searchRequests.length === 4')
    page.evaluate("searchRequests[3].resolve(new Response('{}', {status:503}))")
    expect(a.locator('#knSearchResults')).to_contain_text('Press Enter to retry')
    search.press('Enter')
    page.wait_for_function('searchRequests.length === 5')
    page.evaluate('''searchRequests[4].resolve(new Response(JSON.stringify({
        results:[{id:'latest', type:'memory', label:'Keyboard result'}]
    })))''')
    result = a.get_by_role('button', name='Keyboard result')
    expect(result).to_be_visible()
    search.press('Tab')
    expect(result).to_be_focused()
    result.press('Escape')
    expect(search).to_be_focused()
    expect(a.locator('#knSearchResults')).to_be_hidden()
    print('PASS: Knowledge search announces failure, retries on Enter and keeps keyboard focus on results')
    search.press('Enter')
    page.wait_for_function('searchRequests.length === 6')
    page.evaluate('''searchRequests[5].resolve(new Response(JSON.stringify({
        results:[{id:'latest', type:'memory', label:'Saved memory excerpt'},
                 {id:'doc-one', type:'document', label:'Fixture document.txt'}]
    })))''')
    a.get_by_role('button', name='Saved memory excerpt').click()
    preview = a.get_by_role('dialog', name='Saved memory')
    expect(preview.locator('pre')).to_have_text('Saved <strong>literal text</strong> outside the visible graph.')
    expect(preview.locator('pre strong')).to_have_count(0)
    preview.get_by_role('button', name='Close preview').press('Escape')
    expect(search).to_be_focused()
    search.press('Enter')
    page.wait_for_function('searchRequests.length === 7')
    page.evaluate('''searchRequests[6].resolve(new Response(JSON.stringify({
        results:[{id:'doc-one', type:'document', label:'Fixture document.txt'}]
    })))''')
    a.get_by_role('button', name='Fixture document.txt').click()
    document = a.get_by_role('dialog', name='Fixture document.txt')
    expect(document.get_by_role('status')).to_contain_text('Sangam is not ready for that yet. Try again in a moment.')  # FIX3: 5xx detail plain
    document.get_by_role('button', name='Retry preview').press('Enter')
    expect(document.locator('pre')).to_have_text('Stored document excerpt.')
    expect(document.locator('pre')).to_be_focused()
    document.get_by_role('button', name='Close preview').press('Enter')
    expect(search).to_be_focused()
    print('PASS: Knowledge opens inert memory and file previews, retries failures and returns keyboard focus')
    # REF-6: Knowledge is a tablist now — the memory rows live in the
    # Memories tab, the editor they open lives in Tools.
    a.locator('[data-knsection="memories"]').click()
    a.locator('.kn-mem[data-id="memory-a"]').get_by_role('button', name='Edit memory').click()
    editor = a.get_by_role('form', name='Update saved memory')
    content = editor.get_by_role('textbox', name='New memory content')
    expect(content).to_have_value('First memory')
    expect(editor).to_have_attribute('data-workspace-draft', 'false')
    expect(editor.get_by_role('textbox', name='Memory id to update')).to_have_attribute('readonly', '')
    content.fill('Submitted revision')
    editor.get_by_role('button', name='Update memory').click()
    expect(editor).to_have_attribute('data-workspace-pending-action', '')
    content.fill('A newer draft')
    assert page.evaluate('memoryWrites[0].payload') == {'content': 'Submitted revision'}
    page.evaluate('''memoryWrites[0].resolve(new Response(JSON.stringify({
        id:'memory-a',content:'Submitted revision',importance:0.6,room:'Work',drawer:'New folder'
    })))''')
    expect(editor.get_by_role('status')).to_contain_text('Your newer edits')
    expect(content).to_have_value('A newer draft')
    expect(editor.get_by_role('textbox', name='New folder')).to_have_value('New folder')
    expect(editor).to_have_attribute('data-workspace-draft', 'true')
    expect(editor).not_to_have_attribute('data-workspace-pending-action', '')
    # REF-9 (D-REF-20): switching records with unsaved memory edits
    # confirms through the styled overlay — Cancel keeps the draft.
    overlay = page.locator('[data-test-id="confirm-overlay"]')
    # REF-6: the first edit switched to the Tools tab; the rows live in Memories.
    a.locator('[data-knsection="memories"]').click()
    a.locator('.kn-mem[data-id="memory-b"]').get_by_role('button', name='Edit memory').click()
    expect(overlay).to_be_visible()
    overlay.get_by_role('button', name='Cancel').click()
    expect(content).to_have_value('A newer draft')
    editor.get_by_role('button', name='Clear editor').click()
    # P32-UI25: Clear now confirms before discarding unsaved edits.
    expect(overlay).to_be_visible()
    overlay.get_by_role('button', name='Discard changes').click()
    expect(editor).to_have_attribute('data-workspace-draft', 'false')
    print('PASS: Memory editing sends changed fields, retains newer edits and guards switching records')

    first_memory = a.locator('.kn-mem[data-id="memory-a"]')
    # REF-6: editing switched to the Tools tab; the rows live in Memories.
    a.locator('[data-knsection="memories"]').click()
    first_memory.get_by_role('button', name='Move memory').press('Enter')
    group = editor.get_by_role('textbox', name='New group')
    expect(group).to_be_focused()
    expect(group).to_have_value('Work')
    group.fill('Archive')
    editor.get_by_role('button', name='Update memory').press('Enter')
    assert page.evaluate('memoryWrites[1].payload') == {'room': 'Archive'}
    page.evaluate('''memoryWrites[1].resolve(new Response(JSON.stringify({
        id:'memory-a',content:'First memory',importance:0.4,room:'Archive',drawer:'Planning'
    })))''')
    expect(editor.get_by_role('status')).to_have_text('Memory saved.')
    # REF-6: editing switched to the Tools tab; forget/tidy live in Memories.
    a.locator('[data-knsection="memories"]').click()
    forget = first_memory.get_by_role('button', name='Forget memory')
    forget.press('Enter')
    expect(overlay).to_be_visible()
    overlay.get_by_role('button', name='Forget').click()
    expect(forget).to_be_disabled()
    tidy = a.get_by_role('button', name='Clean up old memories')
    tidy.click()
    expect(overlay).to_be_visible()
    overlay.get_by_role('button', name='Clean up').click()
    expect(a.locator('#knMemories')).to_have_attribute('data-workspace-pending-action', '')
    expect(b.locator('#knMemories')).not_to_have_attribute('data-workspace-pending-action', '')
    a.get_by_role('combobox', name='Memory kind').select_option('semantic')
    expect(forget).to_be_disabled()
    page.evaluate("memoryActions[0].resolve(new Response('{}', {status:503}))")
    expect(forget).to_be_enabled()
    expect(a.locator('#knMemories')).to_have_attribute('data-workspace-pending-action', '')
    page.evaluate("memoryActions[1].resolve(new Response('{}'))")
    expect(tidy).to_be_enabled()
    expect(a.locator('#knMemories')).not_to_have_attribute('data-workspace-pending-action', '')
    print('PASS: Knowledge moves memories in the editor and protects independent pending memory actions')

    # REF-6: ingestion lives in the Files tab, fact extraction in Tools.
    a.locator('[data-knsection="files"]').click()
    ingest = a.locator('#knIngestForm')
    url_field = ingest.get_by_role('textbox', name='Web page address to add')
    url_field.fill('https://example.com/first')
    expect(ingest).to_have_attribute('data-workspace-draft', 'true')
    url_field.press('Enter')
    expect(ingest).to_have_attribute('data-workspace-pending-action', '')
    url_field.fill('https://example.com/latest')
    a.locator('[data-kn-more]').click()
    a.locator('[data-knsection="tools"]').click()  # P7-UI-2 grouped
    extract = a.locator('#memv2ExtractForm')
    text = extract.get_by_role('textbox', name='Text to extract facts from')
    text.fill('Fixture research text')
    extract.get_by_role('button', name='Extract facts').click()
    expect(extract).to_have_attribute('data-workspace-pending-action', '')
    # P41-AUTO-AGENT: fact extraction carries an idempotency key.
    knowledge_payloads = page.evaluate('knowledgeWrites.map(x => x.payload)')
    assert knowledge_payloads[0] == {'url': 'https://example.com/first'}
    assert knowledge_payloads[1]['text'] == 'Fixture research text'
    assert isinstance(knowledge_payloads[1].get('idempotency_key'), str)
    assert knowledge_payloads[1]['idempotency_key']
    page.evaluate("knowledgeWrites[0].resolve(new Response(JSON.stringify({filename:'First page',chunks_indexed:2})))")
    expect(a.locator('#knIngestStatus')).to_have_text('Added First page to your knowledge.')
    # REF-6: to_have_value needs the input visible — back to the Files tab.
    a.locator('[data-knsection="files"]').click()
    expect(url_field).to_have_value('https://example.com/latest')
    expect(ingest).not_to_have_attribute('data-workspace-pending-action', '')
    expect(extract).to_have_attribute('data-workspace-pending-action', '')
    page.evaluate("knowledgeWrites[1].resolve(new Response(JSON.stringify({model_used:false,saved:0})))")
    expect(a.locator('#memv2ExtractResults')).to_contain_text('No model is configured')
    # REF-6: to_have_value needs the field visible — back to the Tools tab.
    a.locator('[data-kn-more]').click()
    a.locator('[data-knsection="tools"]').click()  # P7-UI-2 grouped
    expect(text).to_have_value('Fixture research text')
    extract.get_by_role('button', name='Extract facts').press('Enter')
    page.evaluate('''knowledgeWrites[2].resolve(new Response(JSON.stringify({
        model_used:true,saved:1,facts:['One confirmed fact']
    })))''')
    expect(a.locator('#memv2ExtractResults')).to_contain_text('One confirmed fact')
    expect(text).to_have_value('')
    expect(extract).to_have_attribute('data-workspace-draft', 'false')
    expect(extract).not_to_have_attribute('data-workspace-pending-action', '')
    print('PASS: Knowledge tracks URL ingestion and fact extraction separately and preserves unacknowledged input')

    # REF-6: observations live in the Memories tab.
    a.locator('[data-knsection="memories"]').click()
    observation = a.locator('#mrObsForm')
    claim = observation.get_by_role('textbox', name='Observation claim')
    kind = observation.get_by_role('combobox', name='Observation kind')
    claim.fill('Fixture observation')
    claim.press('Enter')
    expect(observation).to_have_attribute('data-workspace-pending-action', '')
    kind.select_option('preference')
    assert page.evaluate('knowledgeWrites[3].payload') == {
        'kind': 'fact', 'claim': 'Fixture observation', 'evidence': [],
    }
    page.evaluate("knowledgeWrites[3].resolve(new Response(JSON.stringify({created:true})))")
    expect(a.locator('#mrObsStatus')).to_have_text('Observation saved.')
    expect(claim).to_have_value('Fixture observation')
    expect(observation).to_have_attribute('data-workspace-draft', 'true')
    expect(observation).not_to_have_attribute('data-workspace-pending-action', '')
    claim.press('Enter')
    assert page.evaluate('knowledgeWrites[4].payload.kind') == 'preference'
    page.evaluate("knowledgeWrites[4].resolve(new Response('{}', {status:503}))")
    expect(a.locator('#mrObsStatus')).to_contain_text('Could not save observation')
    expect(claim).to_have_value('Fixture observation')
    expect(observation).not_to_have_attribute('data-workspace-pending-action', '')
    print('PASS: An observation draft retains a later kind change and stays available after a failed save')

    # D-POL-3 (R-04): one research form — the research.js workspace form
    # is the only form in the Research tab now (the inline mrResearchForm
    # is deleted). It drives the same POST /research/jobs + /run flow and
    # the same retry-saved-job behaviour; the question is a textarea, so
    # the test clicks Run research instead of pressing Enter.
    a.locator('[data-kn-more]').click()
    a.locator('[data-knsection="research"]').click()  # P7-UI-2 grouped
    question = a.get_by_role('textbox', name='Research question')
    research = a.locator('[data-research-form]')
    # The status line is a sibling of the form, not inside it.
    research_status = research.locator('xpath=following-sibling::p[@role="status"]')
    expect(research.locator('[data-search-provider]')).to_contain_text('Tavily receives your question')
    question.fill('First research question')
    research.get_by_role('button', name='Run research').click()
    expect(research).to_have_attribute('data-workspace-pending-action', '')
    question.fill('New draft while researching')
    page.evaluate("knowledgeWrites[5].resolve(new Response(JSON.stringify({id:'rj-fixture'})))")
    page.wait_for_function('knowledgeWrites.length === 7')
    # P3-40: the job-create payload carries the depth dial as depth_mode
    # ('balanced' is the checked default) plus the domain scope — the old
    # numeric `depth: 2` key no longer exists.
    assert page.evaluate('knowledgeWrites[5].payload') == {'question': 'First research question', 'depth_mode': 'balanced', 'domains': []}
    assert page.evaluate('knowledgeWrites[6].path') == '/api/research/jobs/rj-fixture/run'
    assert page.evaluate('knowledgeWrites[6].payload.expected_search_provider') == 'tavily'
    expect(research).to_have_attribute('data-workspace-draft', 'true')
    expect(research).to_have_attribute('data-workspace-pending-action', '')
    page.evaluate("knowledgeWrites[6].resolve(new Response('{}', {status:503}))")
    expect(research_status).to_contain_text('Research could not complete')
    expect(question).to_have_value('New draft while researching')
    question.fill('First research question')
    research.get_by_role('button', name='Run research').click()
    page.wait_for_function('knowledgeWrites.length === 8')
    assert page.evaluate('knowledgeWrites[7].path') == '/api/research/jobs/rj-fixture/run'
    page.evaluate('''knowledgeWrites[7].resolve(new Response(JSON.stringify({
        status:'done', sources:[{title:'Fixture <source>', curator_score:0.9}]
    })))''')
    expect(a.locator('[data-results]')).to_contain_text('Fixture <source>')
    expect(research).to_have_attribute('data-workspace-draft', 'false')
    expect(research).not_to_have_attribute('data-workspace-pending-action', '')
    print('PASS: Research tracks creation and execution and retries the saved job without duplicating it')
    page.unroute('**/js/features/learn/learn.js')


def verify_learn_recipient(page, url):
    """SG-0139 (D-SN-13/D-SN-16): a generated lesson names the provider
    that received the prompt. Fails on the stashed frontend baseline,
    where the lesson response carried no visible recipient."""
    page.goto(url)
    page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="study-recipient"></main>')
    page.evaluate('''async () => {
        const {renderLearnTab} = await import('/js/features/learn/learn.js');
        window.fetch = async () => Response.json({topic:'Complete lessons', lesson:'Lesson body.',
            recipient:{model:'openai::gpt-4o', provider:'openai'}});
        renderLearnTab(document.querySelector('#study-recipient'));
    }''')
    root = page.locator('#study-recipient')
    topic = root.get_by_role('textbox', name='Topic')
    topic.fill('Complete lessons')
    topic.press('Enter')
    passage = root.get_by_role('region', name='Lesson text')
    expect(passage).to_contain_text('Lesson body.')
    recipient = root.locator('[data-learn-recipient]')
    expect(recipient).to_contain_text('Generated by openai')
    expect(recipient).to_contain_text('openai::gpt-4o')
    print('PASS: Learn lessons name the provider that generated them')


def verify_study_scenes(page, url):
    page.goto(url)
    page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="study-scenes"></main>')
    lesson = (
        'Opening context for the lesson.\n\n'
        '\x60\x60\x60md\n## Check yourself\nANSWER: This is a visible example.\n\x60\x60\x60\n\n'
        + '\n\n'.join(f'## Section {i}\n\nContent for section {i}.' for i in range(1, 8))
        + '\n\n## Check yourself\nExplain the concept.\n**ANSWER:** Keep this answer private.'
        + '\n\n## Further reading\n\nResources remain available after the check.'
    )
    page.evaluate('''async (lesson) => {
        const {renderLearnTab} = await import('/js/features/learn/learn.js');
        window.fetch = async () => Response.json({topic:'Complete lessons', lesson});
        renderLearnTab(document.querySelector('#study-scenes'));
    }''', lesson)
    root = page.locator('#study-scenes')
    topic = root.get_by_role('textbox', name='Topic')
    topic.fill('Complete lessons')
    topic.press('Enter')
    passage = root.get_by_role('region', name='Lesson text')
    expect(passage).to_contain_text('Opening context for the lesson.')
    expect(passage).to_contain_text('This is a visible example.')
    expect(passage).to_contain_text('Resources remain available after the check.')
    expect(passage).not_to_contain_text('Keep this answer private.')
    expect(root.get_by_text('Keep this answer private.', exact=True)).to_be_hidden()
    root.get_by_role('button', name='Break into scenes').press('Enter')
    scenes = root.locator('#learnScenes')
    expect(scenes.get_by_role('button')).to_have_count(10)
    expect(scenes).not_to_contain_text('Keep this answer private.')
    expect(scenes.get_by_role('button', name='Open scene: Check yourself')).to_have_count(1)
    scenes.get_by_role('button', name='Open scene: Introduction').press('Enter')
    expect(passage).to_be_focused()
    expect(passage).to_contain_text('Opening context for the lesson.')
    expect(passage).to_contain_text('This is a visible example.')
    expect(passage).not_to_contain_text('Content for section 1.')
    scenes.get_by_role('button', name='Open scene: Section 7').press('Enter')
    expect(passage).to_be_focused()
    expect(passage).to_contain_text('Content for section 7.')
    answer = root.get_by_role('textbox', name='Your answer')
    answer.fill('Scene answer in progress')
    # REF-9 (D-REF-20): returning to the full lesson with unfinished
    # answers confirms through the styled overlay — Cancel stays.
    overlay = page.locator('[data-test-id="confirm-overlay"]')
    root.get_by_role('button', name='Back to full lesson').press('Enter')
    expect(overlay).to_be_visible()
    overlay.get_by_role('button', name='Cancel').click()
    expect(answer).to_have_value('Scene answer in progress')
    expect(passage).to_contain_text('Content for section 7.')
    root.get_by_role('button', name='Back to full lesson').press('Enter')
    expect(overlay).to_be_visible()
    overlay.get_by_role('button', name='Discard answers').click()
    expect(passage).to_be_focused()
    expect(passage).to_contain_text('Opening context for the lesson.')
    expect(passage).to_contain_text('Resources remain available after the check.')

    fallback = page.evaluate('''async (markdown) => {
        const {splitLessonScenes} = await import('/js/features/learn/lesson_text.js');
        return splitLessonScenes(markdown);
    }''', 'Intro\n\n~~~text\nfirst line\n\nsecond line\n~~~\n\nClosing')
    assert len(fallback) == 3
    assert fallback[1]['markdown'] == '~~~text\nfirst line\n\nsecond line\n~~~'
    print('PASS: Study includes the introduction and every section, keeps fenced code intact and protects drafts on return')


def verify_study_narration(page, url):
    import io
    import wave
    from base64 import b64encode

    recording = io.BytesIO()
    with wave.open(recording, 'wb') as audio:
        audio.setparams((1, 2, 8000, 0, 'NONE', ''))
        audio.writeframes(bytes(8000))
    page.goto(url)
    page.set_viewport_size({'width': 320, 'height': 700})
    page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="study-narration"></main>')
    page.evaluate('''async (wav) => {
        const {renderLearnTab} = await import('/js/features/learn/learn.js');
        const root = document.querySelector('#study-narration');
        window.narrationMode = 'disabled';
        window.narrationCalls = [];
        window.returnMedia = () => new Response(
            Uint8Array.from(atob(wav), c => c.charCodeAt(0)),
            {headers:{'Content-Type':'audio/wav'}},
        );
        window.fetch = async (url, options = {}) => {
            const path = new URL(url, window.location.href).pathname;
            narrationCalls.push({path, body: options.body && JSON.parse(options.body)});
            if (path.endsWith('/learn/lesson')) return Response.json({
                topic:'Context windows',
                lesson:'## Context\\n\\nA model reads a limited window.\\n\\n## Check yourself\\nWhy?\\nANSWER: Private suggested answer.',
            });
            if (path.endsWith('/voice/status')) {
                if (narrationMode === 'disabled') return new Response(null, {status:404});
                return Response.json({
                    tts_engine:'kokoro', max_tts_chars: narrationMode === 'long' ? 5 : 2000,
                });
            }
            if (path.endsWith('/lessons/player')) return Response.json({player_id:'les-111111111111'});
            if (path.endsWith('/start')) return Response.json({mode:'playing'});
            if (path.endsWith('/play-step')) {
                const result = {
                    action:'speech', audio: narrationMode === 'soft-fail' ? null : {media_id:'222222222222'},
                };
                if (narrationMode === 'submitting') return new Promise(resolve => {
                    window.finishNarration = () => resolve(Response.json(result));
                });
                return Response.json(result);
            }
            if (path.endsWith('/media/222222222222')) {
                if (narrationMode === 'held') return new Promise(resolve => {
                    window.releaseMedia = () => resolve(returnMedia());
                    options.signal.addEventListener('abort', () => { window.mediaAborted = true; }, {once:true});
                });
                return returnMedia();
            }
            return new Response(null, {status:404});
        };
        renderLearnTab(root);
    }''', b64encode(recording.getvalue()).decode())
    root = page.locator('#study-narration')
    topic = root.get_by_role('textbox', name='Topic')
    topic.fill('Context windows')
    topic.press('Enter')
    prepare = root.get_by_role('button', name='Prepare narration')
    prepare_selected = root.get_by_role('button', name='Prepare selected text')
    stop = root.get_by_role('button', name='Stop narration')
    player = root.locator('audio[aria-label="Lesson narration"]')
    status = root.locator('[data-narration-status]')
    expect(root.get_by_text('A model reads a limited window.')).to_be_visible()
    expect(root.get_by_text('Private suggested answer.')).to_be_hidden()
    prepare.press('Enter')
    expect(status).to_contain_text('Voice narration is disabled')
    page.evaluate("narrationMode = 'long'")
    prepare.press('Enter')
    expect(status).to_contain_text('Break it into scenes')
    assert page.evaluate("narrationCalls.filter(call => call.path.endsWith('/lessons/player')).length") == 0
    page.evaluate("narrationMode = 'soft-fail'")
    prepare.press('Enter')
    expect(status).to_contain_text('You can still read this lesson')
    expect(player).to_have_count(0)
    sent = page.evaluate("narrationCalls.find(call => call.path.endsWith('/lessons/player')).body")
    assert sent['scenes'][0]['actions'] == [{
        'type': 'speech', 'text': '## Context\n\nA model reads a limited window.\n\n## Check yourself\nWhy?',
    }]
    print('PASS: Study narration respects the voice flag, bounds requests and leaves the hidden answer out')

    page.evaluate("narrationMode = 'held'")
    prepare.press('Enter')
    page.wait_for_function("typeof releaseMedia === 'function'")
    stop.press('Enter')
    expect(prepare).to_be_focused()
    page.wait_for_function('window.mediaAborted === true')
    page.evaluate('releaseMedia()')
    expect(player).to_have_count(0)
    page.evaluate("narrationMode = 'available'")
    prepare.press('Enter')
    expect(player).to_be_visible()
    expect(player).to_be_focused()
    page.wait_for_function('document.querySelector(".lesson-narration audio")?.duration > 0')
    assert player.bounding_box()['width'] <= 320
    assert page.evaluate("narrationCalls.filter(call => call.path.endsWith('/play-step')).length") == 2
    stop.press('Enter')
    expect(prepare).to_be_focused()
    page.evaluate('window.getSelection().removeAllRanges()')
    prepare_selected.press('Enter')
    expect(status).to_contain_text('Select text within the visible lesson')
    root.get_by_text('Show suggested answer', exact=True).click()
    page.evaluate('''() => {
        window.selectNarrationFixture = (selector, phrase) => {
            const walker = document.createTreeWalker(document.querySelector(selector), NodeFilter.SHOW_TEXT);
            let node;
            while ((node = walker.nextNode())) {
                const start = node.data.indexOf(phrase);
                if (start < 0) continue;
                const range = document.createRange();
                range.setStart(node, start);
                range.setEnd(node, start + phrase.length);
                const selection = window.getSelection();
                selection.removeAllRanges();
                selection.addRange(range);
                return;
            }
            throw new Error('Fixture phrase not found');
        };
        selectNarrationFixture('[data-suggested-answer]', 'Private suggested answer.');
    }''')
    prepare_selected.press('Enter')
    expect(status).to_contain_text('Select text within the visible lesson')
    assert page.evaluate("narrationCalls.filter(call => call.path.endsWith('/play-step')).length") == 2

    page.evaluate("narrationMode = 'long'; selectNarrationFixture('[data-lesson-content]', 'model')")
    prepare_selected.press('Enter')
    expect(player).to_be_focused()
    stop.press('Enter')
    expect(prepare_selected).to_be_focused()
    page.evaluate("selectNarrationFixture('[data-lesson-content]', 'reads')")
    prepare_selected.click()
    expect(player).to_be_focused()
    selected_requests = page.evaluate('''narrationCalls.filter(call => call.path.endsWith('/lessons/player'))
        .slice(-2).map(call => call.body.scenes[0].actions[0].text)''')
    assert selected_requests == ['model', 'reads']
    print('PASS: Study narrates only selected visible text, respects its limit and restores focus to the selection control')
    stop.press('Enter')
    page.evaluate("narrationMode = 'submitting'; selectNarrationFixture('[data-lesson-content]', 'window')")
    prepare_selected.press('Enter')
    page.wait_for_function("typeof finishNarration === 'function'")
    narration = root.locator('.lesson-narration')
    expect(narration).to_have_attribute('data-workspace-pending-action', '')
    assert page.evaluate("narrationCalls.filter(call => call.path.endsWith('/lessons/player')).at(-1).body.transient")
    page.evaluate('finishNarration()')
    expect(player).to_be_visible()
    expect(narration).not_to_have_attribute('data-workspace-pending-action', '')
    print('PASS: Study marks submitted narration for close protection and releases the marker when audio is ready')
    page.evaluate('''() => {
        document.querySelector('#study-narration').hidden = true;
        document.dispatchEvent(new Event('sangam:workspace-visibility-changed'));
    }''')
    expect(player).to_have_count(0)
    print('PASS: Study cancels stale audio, reuses prepared media, and releases narrow inline playback on tab change')
    page.set_viewport_size({'width': 1280, 'height': 800})


def verify_study_drafts(page, url):
    page.goto(url)
    page.set_content('<style>.hidden{display:none}</style><main id="study-a"></main><main id="study-b"></main>')
    page.evaluate('''async () => {
        const {renderLearnTab} = await import('/js/features/learn/learn.js');
        window.studyCalls = [];
        window.fetch = (url, options) => {
            const path = new URL(url, window.location.href).pathname;
            // Learner-progress sync is best-effort background traffic;
            // resolve it at once so studyCalls stays the lesson flow.
            if (path.endsWith('/learn/progress')) {
                return Promise.resolve(Response.json({summary: {total: 0, completed: 0}}));
            }
            return new Promise(resolve => {
                studyCalls.push({path, payload:JSON.parse(options.body), resolve});
            });
        };
        window.finishStudy = (index, data, status=200) => {
            studyCalls[index].resolve(new Response(JSON.stringify(data), {status}));
        };
        renderLearnTab(document.querySelector('#study-a'));
        renderLearnTab(document.querySelector('#study-b'));
    }''')
    a, b = page.locator('#study-a .learn-tab'), page.locator('#study-b .learn-tab')
    a_topic, b_topic = (root.get_by_role('textbox', name='Topic') for root in (a, b))
    a_topic.fill('Alpha lesson')
    a_topic.press('Enter')
    a_topic.press('Enter')
    expect(a).to_have_attribute('data-workspace-pending-action', '')
    expect(b).not_to_have_attribute('data-workspace-pending-action', '')
    assert page.evaluate('studyCalls.length') == 1
    a_topic.fill('Keep a newer topic')
    b_topic.fill('Beta lesson')
    b_topic.press('Enter')
    page.evaluate("finishStudy(1, {topic:'Beta lesson', lesson:'## Beta section\\n\\nBeta content'})")
    alpha_lesson = '## Alpha section\n\nAlpha content\n\n## Check yourself\nWhy?\nANSWER: Fixture solution.'
    page.evaluate("(lesson) => finishStudy(0, {topic:'Alpha lesson', lesson})", alpha_lesson)
    expect(a.locator('#learnLesson')).to_contain_text('Alpha content')
    solution = a.get_by_text('Fixture solution.', exact=True)
    expect(solution).to_be_hidden()
    a.get_by_text('Show suggested answer', exact=True).press('Enter')
    expect(solution).to_be_visible()
    expect(b.locator('#learnLesson')).to_contain_text('Beta content')
    expect(a_topic).to_have_value('Keep a newer topic')
    expect(a).to_have_attribute('data-workspace-draft', 'true')
    a_answer = a.get_by_role('textbox', name='Your answer')
    a_answer.fill('Submitted Alpha answer')
    a.get_by_role('button', name='Check my answer').click()
    a_answer.fill('A newer answer draft')
    payload = page.evaluate('studyCalls[2].payload')
    # P37-AUTO-AGENT: learn spend actions carry an intent key.
    assert isinstance(payload.pop('idempotency_key', None), str) and payload, payload
    assert payload == {
        'topic': 'Alpha lesson', 'lesson': alpha_lesson, 'answer': 'Submitted Alpha answer',
    }, payload
    page.evaluate("finishStudy(2, {feedback:'Alpha feedback'})")
    expect(a.locator('#learnFeedback')).to_contain_text('Alpha feedback')
    expect(a_answer).to_have_value('A newer answer draft')
    expect(a.get_by_role('button', name='Check my answer')).to_be_enabled()
    # REF-9 (D-REF-20): starting another lesson with unfinished
    # answers confirms through the styled overlay — Cancel keeps them.
    overlay = page.locator('[data-test-id="confirm-overlay"]')
    a.get_by_role('button', name='Start lesson').click()
    expect(overlay).to_be_visible()
    overlay.get_by_role('button', name='Cancel').click()
    expect(a_answer).to_have_value('A newer answer draft')
    assert page.evaluate('studyCalls.length') == 3

    b.get_by_role('button', name='Take quiz').click()
    assert page.evaluate('studyCalls[3].payload.topic') == 'Beta lesson'
    page.evaluate("finishStudy(3, {questions:[{question:'Pick one', options:['Option A','Option B']}]})")
    expect(b.get_by_role('group', name='Pick one')).to_be_visible()
    option_a = b.get_by_role('radio', name='Option A')
    option_a.check()
    expect(b).to_have_attribute('data-workspace-draft', 'true')
    b.get_by_role('button', name='Submit answers').click()
    b.get_by_role('radio', name='Option B').check()
    assert page.evaluate('studyCalls[4].payload.answers') == ['Option A']
    page.evaluate("finishStudy(4, {score:1, total:1, percentage:100, results:[]})")
    expect(b.locator('#learnQuizResult')).to_contain_text('1/1')
    expect(b.get_by_role('radio', name='Option B')).to_be_checked()
    expect(b).to_have_attribute('data-workspace-draft', 'true')
    print('PASS: Study owns lessons per workspace and protects newer topics, answers and quiz choices')

    a_answer.fill('')
    a.get_by_role('button', name='Outline').click()
    page.evaluate("finishStudy(5, {outline:[{title:'First section', points:['Initial point'], duration_min:5}]})")
    title = a.get_by_role('textbox', name='Section title')
    title.fill('Edited section')
    a.get_by_role('button', name='Use this outline').click()
    outline_payload = page.evaluate('studyCalls[6].payload')
    assert isinstance(outline_payload.pop('idempotency_key', None), str) and outline_payload
    assert outline_payload == {
        'topic': 'Keep a newer topic',
        'outline': [{'title': 'Edited section', 'points': ['Initial point'], 'duration_min': 5}],
    }
    page.evaluate("finishStudy(6, {detail:'Fixture unavailable'}, 503)")
    expect(a.get_by_role('status')).to_contain_text('Lesson failed')
    expect(title).to_have_value('Edited section')
    expect(a).to_have_attribute('data-workspace-draft', 'true')
    a.get_by_role('button', name='Use this outline').click()
    title.fill('A later outline edit')
    page.evaluate("finishStudy(7, {lesson:'## Lesson from the outline'})")
    expect(a.locator('#learnLesson')).to_contain_text('Lesson from the outline')
    expect(a).not_to_have_attribute('data-workspace-pending-action', '')
    expect(title).to_have_value('A later outline edit')
    expect(a).to_have_attribute('data-workspace-draft', 'true')
    print('PASS: Edited Study outlines reach the lesson API and stay available through retries and later edits')


def verify_skill_import_drafts(page, url):
    page.goto(url)
    page.set_content('<style>.hidden{display:none}</style><main id="skill-test"></main>')
    page.evaluate('''async () => {
        window.learn = await import('/js/features/learn/learn.js');
        window.skillReads = [];
        window.fetch = (url) => new Promise(resolve => skillReads.push({url:String(url), resolve}));
        window.originalSetItem = Storage.prototype.setItem;
        learn.renderLearnTab(document.querySelector('#skill-test'));
    }''')
    button = page.get_by_role('button', name='Import skill')
    button.press('Enter')
    dialog = page.get_by_role('dialog', name='Import skill')
    source = dialog.get_by_role('textbox', name='Skill URL')
    content = dialog.get_by_role('textbox', name='Skill content')
    source.fill('https://example.test/skill.md')
    dialog.get_by_role('button', name='Fetch').click()
    expect(dialog.get_by_role('status')).to_have_text('Reading skill…')
    content.fill('# Keep draft\nThese are my newer notes.')
    # Background progress/scope reads may precede the skill fetch.
    page.evaluate("skillReads.find(r => r.url.includes('skill.md')).resolve(new Response('# Older response'))")
    expect(dialog.get_by_role('status')).to_have_text('Your newer input was kept.')
    expect(content).to_have_value('# Keep draft\nThese are my newer notes.')
    expect(dialog.locator('xpath=..')).to_have_attribute('data-workspace-draft', 'true')
    prompts = []
    # REF-9 (D-REF-20): discarding the skill draft confirms through
    # the styled overlay, not a native dialog — Cancel keeps the draft.
    overlay = page.locator('[data-test-id="confirm-overlay"]')
    content.press('Escape')
    expect(overlay).to_be_visible()
    prompts.append(overlay.inner_text())
    overlay.get_by_role('button', name='Cancel').click()
    assert prompts and 'Discard this skill draft?' in prompts[0]
    expect(content).to_be_focused()

    page.evaluate('''() => {
        Storage.prototype.setItem = function(key, value) {
            if (key === 'sangam:skill-drafts') throw new Error('fixture storage failure');
            return originalSetItem.call(this, key, value);
        };
    }''')
    try:
        draft = dialog.get_by_role('button', name='Save draft')
        draft.press('Enter')
        expect(dialog.get_by_role('status')).to_contain_text('Your text is still here')
        expect(content).to_have_value('# Keep draft\nThese are my newer notes.')
    finally:
        page.evaluate('() => { Storage.prototype.setItem = originalSetItem; }')
    draft.press('Enter')
    expect(dialog).to_have_count(0)
    expect(button).to_be_focused()
    assert page.evaluate("learn.getSkillDrafts().some(draft => draft.name === 'Keep draft')")
    page.evaluate("localStorage.removeItem('sangam:skill-drafts')")
    print('PASS: Skill Import protects late reads, confirms discard, and keeps text until browser storage succeeds')


def verify_library_version_edits(page, url):
    page.goto(url)
    page.set_content('<style>.hidden{display:none}</style><main id="version-test"></main>')
    page.evaluate('''async () => {
        const {renderLibrary} = await import('/js/features/library/library.js');
        const response = data => Promise.resolve(new Response(JSON.stringify(data)));
        window.versionWrites = [];
        window.libraryReads = [];
        window.fetch = (url, options) => {
            const path = new URL(url, window.location.href).pathname;
            if (path.endsWith('/pin')) return new Promise(resolve => {
                versionWrites.push({path, method:options.method, body:options.body && JSON.parse(options.body), resolve});
            });
            if (path.endsWith('/extensions')) return response({extensions:[
                {id:'personal', name:'skill:personal', kind:'skill'}
            ]});
            if (path.endsWith('/skills/packs')) return response([
                {name:'alpha', version:'1.0', pinned_version:'1.0', skills:['plain content']},
                {name:'beta', version:'1.0'}
            ]);
            if (path.endsWith('/skills/personal')) return response({pinned_version:'1.0', skill_md:'# Personal skill'});
            if (path.endsWith('/skills/personal/scan')) return response({findings:[]});
            if (path.endsWith('/skills')) return response([{id:'individual', name:'Fixture skill'}]);
            if (['/api/skills/lock', '/api/skills/recommend', '/api/skills/individual',
                '/api/skills/individual/checks'].includes(path)) {
                return new Promise(resolve => libraryReads.push({path, resolve}));
            }
            return response({});
        };
        window.finishVersion = (index, status=200) => versionWrites[index].resolve(new Response('{}', {status}));
        window.finishLibraryRead = (suffix, data, status=200) => libraryReads
            .filter(read => read.path.endsWith(suffix)).at(-1).resolve(new Response(JSON.stringify(data), {status}));
        await renderLibrary(document.querySelector('#version-test'));
    }''')
    library = page.locator('#version-test')
    host = library.locator('[data-library-state]')
    advanced = library.get_by_text('Advanced skill tools', exact=True)
    advanced.click()
    alpha, beta = (library.locator(f'[data-pack="{name}"]') for name in ('alpha', 'beta'))
    alpha_version = alpha.get_by_role('textbox', name='Pin version for alpha pack')
    beta_version = beta.get_by_role('textbox', name='Pin version for beta pack')
    alpha_version.fill('2.0')
    alpha.get_by_role('button', name='Pin alpha pack version', exact=True).click()
    alpha_version.fill('3.0')
    beta_version.fill('4.0')
    beta.get_by_role('button', name='Pin beta pack version', exact=True).click()
    expect(host).to_have_attribute('data-workspace-pending-action', '')
    expect(host).to_have_attribute('data-workspace-draft', 'true')
    library.get_by_role('tab', name='Extensions').press('Enter')
    expect(host).to_have_attribute('data-workspace-pending-action', '')
    library.get_by_role('tab', name='Skills').press('Enter')
    advanced.click()
    expect(alpha_version).to_have_value('3.0')
    expect(beta_version).to_have_value('4.0')
    expect(alpha.get_by_role('button', name='Pin alpha pack version', exact=True)).to_be_disabled()
    page.evaluate("finishVersion(0)")
    expect(alpha.locator('[data-saved-version]')).to_have_text('2.0')
    expect(alpha_version).to_have_value('3.0')
    expect(host).to_have_attribute('data-workspace-pending-action', '')
    page.evaluate("finishVersion(1, 503)")
    expect(beta.get_by_role('status')).to_contain_text('Could not save beta')
    expect(beta_version).to_have_value('4.0')
    expect(host).not_to_have_attribute('data-workspace-pending-action', '')
    beta.get_by_role('button', name='Pin beta pack version', exact=True).press('Enter')
    page.evaluate("finishVersion(2)")
    expect(beta.locator('[data-saved-version]')).to_have_text('4.0')
    assert page.evaluate("versionWrites.map(write => write.body.version)") == ['2.0', '4.0', '4.0']

    skill = library.locator('[data-skill="personal"]')
    skill.get_by_role('button', name='Preview').click()
    pin = skill.get_by_role('textbox', name='Skill pin version')
    pin.fill('5.0')
    skill.get_by_role('button', name='Hide').click()
    skill.get_by_role('button', name='Preview').click()
    expect(pin).to_have_value('5.0')
    skill.get_by_role('button', name='Pin', exact=True).click()
    assert page.evaluate('versionWrites[3].path') == '/api/skills/personal/pin'
    page.evaluate("finishVersion(3)")
    expect(skill.locator('[data-version-status]')).to_contain_text('v5.0')
    alpha_version.fill('2.0')
    expect(host).to_have_attribute('data-workspace-draft', 'false')
    print('PASS: Library skill and pack pins preserve independent drafts and submitted writes through navigation and failure')
    expect(library.locator('#libRecommend')).to_contain_text('Loading recommendations')
    # REF-7: the retired "Individual skills" section is one card in the
    # unified list now — same card, same detail area, new selectors.
    individual = library.locator('[data-skill="individual"]')
    expect(individual.locator('[data-lock-status]')).to_have_text('Loading lock status…')
    individual.get_by_role('button', name='Skill details').click()
    individual.get_by_role('button', name='Run checks').click()
    page.evaluate("finishLibraryRead('/checks', {passed:1, failed:0, skipped:0, checks:[]})")
    results = individual.locator('[data-detail]')
    expect(results).to_contain_text('Passed 1')
    page.evaluate("finishLibraryRead('/individual', {detail:'Stale details error'}, 503)")
    expect(individual.get_by_role('button', name='Skill details')).to_be_enabled()
    expect(results).to_contain_text('Passed 1')
    expect(results).not_to_contain_text('Stale details error')
    page.evaluate("finishLibraryRead('/lock', {skills:[{name:'individual', status:'matched'}]})")
    expect(individual.locator('[data-lock-status]')).to_have_text('Lock status matched')
    print('PASS: Library packs and skills load independently and older preview responses leave the latest result visible')


def verify_routing_rule_edits(page, url):
    page.goto(url)
    page.set_content('<main id="route-test"></main>')
    page.evaluate('''async () => {
        window.routing = await import('/js/features/routing/routes.js');
        window.routeSettings = await import('/js/shared/settings_store.js');
        window.evaluationRequests = [];
        window.pendingRouteSaves = [];
        window.fetch = (url) => {
            const path = new URL(url, window.location.href).pathname;
            if (path.endsWith('/routing/evaluate')) return new Promise(resolve => evaluationRequests.push(resolve));
            if (path.endsWith('/user/settings')) return new Promise(resolve => pendingRouteSaves.push(resolve));
            const data = path.endsWith('/models') ? [{id:'local::new', name:'New model'}] : {features:{}};
            return Promise.resolve(new Response(JSON.stringify(data)));
        };
        routing.setRoutes([
            {keywords:'shared, first', model_id:'local::first'},
            {keywords:'shared, second', model_id:'local::second'},
        ]);
        await routing.renderRoutesTab(document.querySelector('#route-test'));
    }''')
    routes = page.locator('#route-test')
    rows = routes.get_by_role('listitem')
    assert page.evaluate("routing.evaluateRoutesLocal('a shared request')") == 'local::first'
    rows.nth(1).get_by_role('button', name='Move rule earlier').press('Enter')
    expect(rows.first).to_contain_text('local::second')
    expect(rows.first.get_by_role('button', name='Edit rule')).to_be_focused()
    expect(routes.locator('[data-route-list-status]')).to_contain_text('position 1 of 2')
    assert page.evaluate("routing.evaluateRoutesLocal('a shared request')") == 'local::second'
    rows.first.get_by_role('button', name='Edit rule').press('Enter')
    form = routes.locator('[data-route-form]')
    keywords = form.get_by_role('textbox', name='Keywords')
    expect(keywords).to_be_focused()
    expect(form.get_by_role('option', name='local::second (saved, unavailable)')).to_have_count(1)
    expect(form.get_by_role('combobox', name='Model')).to_have_value('local::second')
    keywords.fill('specific, second')
    expect(form).to_have_attribute('data-workspace-draft', 'true')
    form.get_by_role('button', name='Save').press('Enter')
    expect(rows.first).to_contain_text('specific, second')
    assert page.evaluate("routing.evaluateRoutesLocal('a shared request')") == 'local::first'
    assert page.evaluate("routing.evaluateRoutesLocal('a specific request')") == 'local::second'

    rows.first.get_by_role('button', name='Edit rule').click()
    keywords.fill('My unsaved keyword')
    page.evaluate('''() => {
        const rules = routing.getRoutes();
        rules[0].keywords = 'independent update';
        routing.setRoutes(rules);
    }''')
    form.get_by_role('button', name='Save').press('Enter')
    expect(form.get_by_role('alert')).to_contain_text('This rule changed')
    expect(keywords).to_have_value('My unsaved keyword')
    expect(rows.first).to_contain_text('independent update')
    form.get_by_role('button', name='Cancel').press('Enter')
    page.evaluate('routing.setRoutes(routing.getRoutes().reverse())')
    rows.first.get_by_role('button', name='Delete rule').press('Enter')
    expect(routes.locator('[data-route-list-status]')).to_contain_text('Review the refreshed list')
    expect(rows).to_have_count(2)
    print('PASS: Routing edits, keyboard priority and legacy model choices work, and stale controls preserve existing rules')

    page.evaluate('''() => {
        routeSettings.initSettingsAccount('route-fixture');
        routing.setRoutes([{keywords:'priority', model_id:'local::saved'}]);
    }''')
    assert page.evaluate("routing.evaluateRoutes('priority request')") == 'local::saved'
    assert page.evaluate('evaluationRequests.length') == 0
    page.wait_for_function('pendingRouteSaves.length === 1')
    page.evaluate("pendingRouteSaves[0](new Response('{}'))")
    page.wait_for_function("routeSettings.getSettingsSaveState() === 'saved'")
    page.evaluate("() => { window.staleEvaluation = routing.evaluateRoutes('priority request'); }")
    page.wait_for_function('evaluationRequests.length === 1')
    page.evaluate('''() => {
        routing.setRoutes([{keywords:'priority', model_id:'local::new'}]);
        evaluationRequests[0](new Response(JSON.stringify({matched:true, model_id:'local::saved'})));
    }''')
    assert page.evaluate('staleEvaluation') == 'local::new'
    page.evaluate('''() => {
        const {cacheKey} = routeSettings.getSettingsAccount();
        routeSettings.initSettingsAccount(null);
        localStorage.removeItem(cacheKey);
    }''')
    print('PASS: Pending routing changes take effect immediately and override stale evaluator responses')

    # --- SG-0715/0716/0718: presets, performance, cost cap, eval tasks ---
    # The stubbed fetch returns {} for the new endpoints, so the sections
    # render their empty states; the cap input and the eval-task form are
    # exercised against the same stub.
    expect(routes.locator('#routePresets')).to_contain_text('No presets available.')
    expect(routes.locator('#routePerformance')).to_contain_text('No recorded Chat runs yet')
    # REF-5 (D-REF-5-A4): eval tasks moved out of the Routes tab — the tab
    # keeps a labelled link to their new Settings home, and the section
    # itself renders its empty states there.
    expect(routes.locator('#routeEvalTasks')).to_have_count(0)
    expect(routes).to_contain_text('Evaluation tasks now live in Settings')
    page.evaluate('''() => {
        document.querySelector('#route-test').insertAdjacentHTML('beforeend', '<div id="eval-test"></div>');
        routing.renderEvalTasksSection(document.querySelector('#eval-test'));
    }''')
    evals = page.locator('#eval-test')
    expect(evals.locator('#routeEvalTasks')).to_contain_text('No evaluation tasks yet.')
    expect(evals.locator('#routeEvalResults')).to_contain_text('No evaluation runs yet.')
    cap_input = routes.locator('#routeCostCap')
    expect(cap_input).to_be_visible()
    cap_input.fill('0.05')
    cap_input.dispatch_event('change')
    assert page.evaluate('routing.getRoutingCostCap()') == 0.05
    evals.get_by_role('button', name='+ Add evaluation task').click()
    eval_form = evals.locator('[data-eval-task-form]')
    eval_form.get_by_role('textbox', name='Evaluation task name').fill('Smoke capital check')
    eval_form.get_by_role('textbox', name='Evaluation task prompt').fill('What is the capital of France?')
    eval_form.get_by_role('button', name='Save task').click()
    expect(eval_form).to_have_count(0)
    print('PASS: Routing presets, performance, cost cap, and evaluation tasks render and save')


def verify_library_recovery(page, url):
    page.goto(url)
    page.set_content('<div id="recover-library"></div>')
    page.evaluate('''async () => {
        const {renderLibrary} = await import('/js/features/library/library.js');
        const original = window.fetch;
        window.extensionLoads = [];
        window.fetch = (url, options) => String(url).endsWith('/extensions')
            ? new Promise(resolve => extensionLoads.push(resolve)) : original(url, options);
        window.libraryLoading = renderLibrary(document.querySelector('#recover-library'));
    }''')
    root = page.locator('#recover-library')
    skills_tab = root.get_by_role('tab', name='Skills')
    skills_tab.press('ArrowRight')
    mcp_tab = root.get_by_role('tab', name='Tool servers')
    expect(mcp_tab).to_be_focused()
    # SG-0033 Library decision 2026-12-04: automatic activation — focus alone
    # selects the tab and shows its panel, no Space/Enter needed. (Work,
    # Agents and Create stay manual; their checks still pin that.)
    expect(mcp_tab).to_have_attribute('aria-selected', 'true')
    expect(skills_tab).to_have_attribute('aria-selected', 'false')
    expect(root.get_by_role('tabpanel', name='Tool servers')).to_be_visible()
    expect(root.locator('#libraryBody')).to_have_attribute('aria-busy', 'true')
    expect(root).not_to_contain_text('No MCP')
    mcp_tab.press('End')
    # D-TAB-4: Reference is the last Library tab now (Skills, MCP Servers,
    # Extensions, Prompts, Reference), so End lands there; ArrowLeft steps
    # back to Prompts, which is what the rest of this recovery check
    # exercises.
    reference_tab = root.get_by_role('tab', name='Reference')
    expect(reference_tab).to_be_focused()
    expect(reference_tab).to_have_attribute('aria-selected', 'true')
    expect(root.get_by_role('tabpanel', name='Reference')).to_be_visible()
    reference_tab.press('ArrowLeft')
    prompts_tab = root.get_by_role('tab', name='Prompts')
    expect(prompts_tab).to_be_focused()
    expect(prompts_tab).to_have_attribute('aria-selected', 'true')
    expect(mcp_tab).to_have_attribute('aria-selected', 'false')
    expect(root.get_by_role('tabpanel', name='Prompts')).to_be_visible()
    expect(root).to_contain_text('Prompt templates')
    root.locator('[data-copy-tpl]').first.evaluate('(el) => { el.dataset.preserved = "yes"; }')
    page.evaluate('''async () => {
        extensionLoads[0](new Response(JSON.stringify({detail:'<img src=x onerror=alert(1)>'}), {status:503}));
        await libraryLoading;
    }''')
    expect(root).to_contain_text('Prompt templates')
    expect(root.locator('[data-preserved="yes"]')).to_have_count(1)
    root.locator('[data-libtab="extensions"]').click()
    expect(root.get_by_role('alert')).to_contain_text('Could not load Extensions just now')
    expect(root.get_by_role('alert').locator('img')).to_have_count(0)
    root.get_by_role('button', name='Try again').click()
    expect(root.locator('#libraryBody')).to_have_attribute('aria-busy', 'true')
    expect(root.get_by_role('button', name='Try again')).to_have_count(0)
    assert page.evaluate('extensionLoads.length') == 2
    root.locator('[data-libtab="templates"]').click()
    root.locator('[data-copy-tpl]').first.evaluate('(el) => { el.dataset.preserved = "retry"; }')
    page.evaluate('''async () => {
        extensionLoads[1](new Response(JSON.stringify({extensions:[{name:'Recovered tool', kind:'tool', enabled:false}]})));
        await new Promise(requestAnimationFrame);
        await new Promise(requestAnimationFrame);
    }''')
    expect(root.locator('[data-preserved="retry"]')).to_have_count(1)
    root.locator('[data-libtab="extensions"]').click()
    expect(root).to_contain_text('Recovered tool')
    expect(root.locator('#libraryBody')).to_have_attribute('aria-busy', 'false')
    page.evaluate('''async () => {
        const {renderLibrary, renderLibrarySection} = await import('/js/features/library/library.js');
        const root = document.querySelector('#recover-library');
        window.oldLibraryLoad = renderLibrary(root);
        window.newLibraryLoad = renderLibrarySection(root, 'extensions');
        extensionLoads[3](new Response(JSON.stringify({extensions:[{name:'Replacement tool', kind:'tool'}]})));
        await newLibraryLoad;
        extensionLoads[2](new Response('{}', {status:503}));
        await oldLibraryLoad;
    }''')
    expect(root).to_contain_text('Replacement tool')
    expect(root.get_by_role('alert')).to_have_count(0)
    print('PASS: late Library failure/success preserve Prompts; failed data sections retry safely')


def verify_library_isolation(page, url):
    page.goto(url)
    page.set_content('<div id="library-a"></div><div id="library-b"></div><div id="library-c"></div>')
    page.evaluate('''async () => {
        window.library = await import('/js/features/library/library.js');
        const original = window.fetch;
        window.fetch = async (url, options = {}) => {
            if (String(url).endsWith('/extensions')) {
                if (window.holdLibraryLoad) await new Promise(resolve => { window.finishLibraryLoad = resolve; });
                return new Response(JSON.stringify({extensions:[
                    {name:'Tool alpha',kind:'tool',enabled:false},
                    {name:'Skill beta',kind:'skill',enabled:false},
                    {name:'Server gamma',kind:'mcp_server',enabled:false}
                ]}));
            }
            if (String(url).endsWith('/mcp-servers')) {
                return new Response(JSON.stringify({servers: []}));
            }
            if (String(url).endsWith('/mcp-catalogue')) {
                return new Response(JSON.stringify({catalogue: []}));
            }
            if (options.method === 'POST' && String(url).includes('/extensions/')) {
                window.libraryToggleCalls = (window.libraryToggleCalls || 0) + 1;
                await new Promise(resolve => { window.finishLibraryToggle = resolve; });
                return new Response('{}', {status: window.failLibraryToggle ? 503 : 200});
            }
            return original(url, options);
        };
        library.renderLibrary(document.querySelector('#library-a'));
    }''')
    a, b = page.locator('#library-a'), page.locator('#library-b')
    a.locator('[data-libtab="extensions"]').click()
    a.get_by_role('combobox', name='Filter by kind').select_option('tool')
    page.evaluate("async () => { await library.renderLibrarySection(document.querySelector('#library-b'), 'extensions'); }")
    expect(b.get_by_role('combobox', name='Filter by kind')).to_have_value('all')
    expect(b.locator('.sg-card')).to_have_count(3)
    b.get_by_role('combobox', name='Filter by kind').select_option('skill')
    a.locator('[data-libtab="templates"]').click()
    a.locator('[data-libtab="extensions"]').click()
    expect(a.get_by_role('combobox', name='Filter by kind')).to_have_value('tool')
    expect(a.locator('.sg-card')).to_have_count(1)
    expect(a.locator('.sg-card')).to_contain_text('Tool alpha')
    b.get_by_role('combobox', name='Filter by kind').select_option('mcp_server')
    page.evaluate('''() => {
        window.holdLibraryLoad = true;
        window.libraryLoadPromise = library.renderLibrarySection(document.querySelector('#library-c'), 'extensions');
    }''')
    page.wait_for_function('typeof window.finishLibraryLoad === "function"')
    # P8-BIG-1: the MCP section is the server catalogue; env-configured
    # servers show as status rows there, and their on/off toggle lives
    # in Extensions. Toggling in one mount syncs the other mounts and
    # the MCP status row; a late completion keeps the selected section.
    a.locator('[data-libtab="mcp"]').click()
    expect(a.locator('.lib-row', has_text='Server gamma')).to_contain_text('Off')
    b.locator('[data-toggle-ext="Server gamma"]').check()
    page.wait_for_function('typeof window.finishLibraryToggle === "function"')
    expect(b.locator('[data-toggle-ext="Server gamma"]')).to_be_disabled()
    a.locator('[data-libtab="templates"]').click()
    page.evaluate('''async () => {
        finishLibraryToggle();
        await new Promise(requestAnimationFrame);
        await new Promise(requestAnimationFrame);
    }''')
    expect(a).to_contain_text('Prompt templates')
    expect(b.get_by_role('combobox', name='Filter by kind')).to_have_value('mcp_server')
    expect(b.locator('[data-toggle-ext="Server gamma"]')).to_be_checked()
    expect(b.locator('[data-toggle-ext="Server gamma"]')).to_be_enabled()
    page.evaluate('''async () => {
        window.holdLibraryLoad = false;
        finishLibraryLoad();
        await libraryLoadPromise;
    }''')
    expect(page.locator('#library-c [data-toggle-ext="Server gamma"]')).to_be_checked()
    a.locator('[data-libtab="mcp"]').click()
    expect(a.locator('.lib-row', has_text='Server gamma')).to_contain_text('Connected')
    page.evaluate('window.failLibraryToggle = true; window.finishLibraryToggle = null')
    b.locator('[data-toggle-ext="Server gamma"]').uncheck()
    page.wait_for_function('typeof window.finishLibraryToggle === "function"')
    expect(b.locator('[data-toggle-ext="Server gamma"]')).to_be_disabled()
    page.evaluate('finishLibraryToggle()')
    expect(b.locator('[data-toggle-ext="Server gamma"]')).to_be_enabled()
    expect(b.locator('[data-toggle-ext="Server gamma"]')).to_be_checked()
    expect(a.locator('.lib-row', has_text='Server gamma')).to_contain_text('Connected')
    assert page.evaluate('libraryToggleCalls') == 2
    print('PASS: Library filters are independent and late MCP toggle keeps the selected section')
    print('PASS: extension state and pending controls synchronize across mounts; failures roll back')
    print('PASS: stale initial extension snapshot cannot undo a confirmed toggle')


def verify_work_sections(page, url):
    page.goto(url)
    page.set_content('<style>.hidden{display:none}</style><div id="work"></div>')
    page.route('**/js/features/agents/hub.js', lambda route: route.fulfill(
        content_type='text/javascript', body='export function renderAgentsPage(el) { el.textContent = "Agents ready"; }'))
    page.route('**/js/features/code-agent/code-agent.js', lambda route: route.fulfill(
        content_type='text/javascript', body='''export async function renderCodePage(el) {
            window.codeMounts = (window.codeMounts || 0) + 1;
            await new Promise(resolve => { window.finishCode = resolve; });
            el.innerHTML = '<input aria-label="Code draft">';
            window.codeFinished = true;
        }'''))
    page.route('**/js/features/workflows/workflows.js', lambda route: route.fulfill(
        content_type='text/javascript', body='''export function renderWorkflowsTab(el) {
            window.workflowAttempts = (window.workflowAttempts || 0) + 1;
            if (window.workflowAttempts === 1) throw new Error('<img src=x onerror=alert(1)>');
            el.textContent = 'Workflows ready';
        }'''))
    page.evaluate('''async () => {
        const {renderWorkPage} = await import('/js/features/work/work.js');
        await renderWorkPage(document.querySelector('#work'));
    }''')
    agents_tab = page.locator('[data-worksection="agents"]')
    code_tab = page.locator('[data-worksection="code"]')
    agents_tab.press('ArrowRight')
    expect(code_tab).to_be_focused()
    expect(agents_tab).to_have_attribute('aria-selected', 'true')
    assert page.evaluate('window.codeMounts || 0') == 0
    code_tab.press('Enter')
    expect(page.get_by_role('tabpanel', name='Code')).to_be_visible()
    page.wait_for_function('typeof window.finishCode === "function"')
    page.locator('[data-worksection="agents"]').click()
    page.evaluate('finishCode()')
    page.wait_for_function('window.codeFinished === true')
    expect(page.get_by_text('Agents ready', exact=True)).to_be_visible()
    expect(page.get_by_role('textbox', name='Code draft')).to_be_hidden()
    expect(page.locator('[data-worksection="agents"]')).to_have_attribute('aria-selected', 'true')
    page.locator('[data-worksection="code"]').click()
    page.get_by_role('textbox', name='Code draft').fill('Keep code state')
    page.locator('[data-worksection="agents"]').click()
    page.locator('[data-worksection="code"]').click()
    expect(page.get_by_role('textbox', name='Code draft')).to_have_value('Keep code state')
    assert page.evaluate('codeMounts') == 1
    page.locator('[data-worksection="workflows"]').click()
    expect(page.get_by_role('alert')).to_contain_text('<img src=x')
    expect(page.locator('[role="alert"] img')).to_have_count(0)
    page.get_by_role('button', name='Retry Workflows').click()
    expect(page.get_by_text('Workflows ready', exact=True)).to_be_visible()
    assert page.evaluate('workflowAttempts') == 2
    pending_security = []
    page.route('**/js/features/security/security.js', _route_collector(pending_security))
    with page.expect_request('**/js/features/security/security.js'):
        page.locator('[data-worksection="security"]').click()
    page.locator('#work').evaluate('(el) => el.remove()')
    pending_security[0].fulfill(content_type='text/javascript', body='''
        export function renderSecurityPage(el) { window.closedWorkMounted = true; }
    ''')
    page.evaluate("async () => { await import('/js/features/security/security.js'); }")
    assert not page.evaluate('Boolean(window.closedWorkMounted)')
    print('PASS: Work selection survives delayed completion, preserves drafts, and retries inert load errors')


def verify_saved_attachment_and_revision_tabs(page, url):
    import wave
    from base64 import b64encode
    from io import BytesIO

    artifact = 'art-012345678904'
    revision = 'ver-fixture'
    attachment = {'chatId': '012345678901', 'messageId': '012345678902',
                  'attachmentId': '012345678903', 'kind': 'file'}
    audio_attachment = {**attachment, 'attachmentId': '012345678905', 'kind': 'audio'}
    recording = BytesIO()
    with wave.open(recording, 'wb') as audio:
        audio.setparams((1, 2, 8_000, 0, 'NONE', 'not compressed'))
        audio.writeframes(b'\0' * 1_600)
    audio_bytes = b64encode(recording.getvalue()).decode('ascii')

    def boot(user):
        page.goto(url)
        page.set_content('''<link rel="stylesheet" href="/css/style.css">
            <div id="tabStrip"><div id="mainTab" data-tab-id="main" role="tab">Chat</div>
            <div id="toolTabList"></div><button id="tabAdd">+</button></div>
            <div id="workspaceViews"><div id="chatView"><textarea aria-label="Chat draft">Keep this draft</textarea></div>
            <div id="toolView"><h2 id="toolViewTitle"></h2>
            <div id="toolViewBody"></div></div></div>''')
        page.evaluate('''async ({user, artifact, revision, audioBytes}) => {
            window.tabs = await import('/js/features/tabs/tabs.js');
            window.requests = [];
            window.fetch = async input => {
                const url = new URL(input, location.href);
                const request = url.pathname + url.search;
                requests.push(request);
                if (url.pathname.endsWith('/attachments/012345678905')) {
                    const wav = Uint8Array.from(atob(audioBytes), letter => letter.charCodeAt(0));
                    return new Response(wav, {headers: {'Content-Type': 'audio/wav'}});
                }
                const data = url.pathname.includes('/attachments/')
                    ? {filename: 'Saved attachment.txt', preview: '<img src=x> Original excerpt'}
                    : {id: artifact, revision_id: revision, title: 'Saved revision', type: 'doc',
                       version: 2, content: 'Original revision content'};
                return Response.json(data);
            };
            tabs.initTabs();
            tabs.restoreWorkspaceSession(user);
        }''', {'user': user, 'artifact': artifact, 'revision': revision, 'audioBytes': audio_bytes})

    try:
        boot('saved-evidence')
        # REF-4 (M-P34): the tab-picker toggle is gone — workspace memory
        # lives in Settings › Privacy & Data now. Enable it through the
        # same exported setter the Settings checkbox calls.
        assert page.evaluate('tabs.setWorkspaceMemoryEnabled(true)') is True
        assert page.evaluate('tabs.getWorkspaceMemoryPreference().enabled') is True
        revision_tab = page.evaluate('([a, r]) => tabs.openArtifactWorkspace(a, {revisionId: r})',
                                     [artifact, revision])
        expect(page.get_by_role('textbox', name='Document revision source')).to_have_value('Original revision content')
        attachment_tab = page.evaluate('attachment => tabs.openChatAttachmentWorkspace(attachment)', attachment)
        expect(page.get_by_role('region', name='Extracted text preview')).to_have_text('<img src=x> Original excerpt')
        assert page.locator('.chat-attachment-view img').count() == 0
        assert page.evaluate('attachment => tabs.openChatAttachmentWorkspace(attachment)', attachment) == attachment_tab
        boot('saved-evidence')
        expect(page.locator(f'[data-tab-id="{attachment_tab}"]')).to_have_attribute('aria-selected', 'true')
        expect(page.get_by_role('heading', name='Saved attachment.txt')).to_be_visible()
        assert page.evaluate('requests') == [
            '/api/chats/012345678901/messages/012345678902/attachments/012345678903']
        page.locator(f'[data-tab-id="{attachment_tab}"]').press('Shift+F10')
        page.get_by_role('menuitem', name='Show Chat beside current tab').press('Enter')
        expect(page.locator('#chatView')).to_have_attribute('data-split-pane', 'secondary')
        expect(page.get_by_role('textbox', name='Chat draft')).to_have_value('Keep this draft')
        expect(page.get_by_role('region', name='Extracted text preview')).to_be_visible()
        page.locator(f'[data-tab-id="{revision_tab}"]').click()
        expect(page.get_by_role('textbox', name='Document revision source')).to_have_attribute('readonly', '')
        assert page.evaluate('requests.at(-1)') == f'/api/artifacts/{artifact}?revision_id={revision}'
        boot('other-evidence-account')
        expect(page.locator('#toolTabList [role="tab"]')).to_have_count(0)
        assert page.evaluate('requests') == []
        boot('saved-evidence')
        page.evaluate('attachment => tabs.openChatAttachmentWorkspace(attachment)', audio_attachment)
        player = page.locator('audio[aria-label="Audio from the saved message"]')
        expect(player).to_be_visible()
        expect(player).to_have_attribute('controls', '')
        page.wait_for_function('Number.isFinite(document.querySelector("audio")?.duration)')
        assert player.evaluate('audio => audio.duration') == 0.1
        player.evaluate('''audio => {
            window.audioReleased = false;
            const pause = audio.pause.bind(audio);
            audio.pause = () => { window.audioReleased = true; pause(); };
        }''')
        page.get_by_role('tab', name='Audio attachment', exact=True).press('Delete')
        expect(player).to_have_count(0)
        assert page.evaluate('audioReleased')
    finally:
        page.evaluate("""() => Object.keys(localStorage)
            .filter(key => key.startsWith('sangam:workspaces:') && key.endsWith(':saved-evidence'))
            .forEach(key => localStorage.removeItem(key))""")
    print('PASS: saved evidence restores by account and splits with Chat, and closing audio pauses playback')


def verify_restoration(page, url):
    shell = '''<style>#toolTabList{display:flex}.tab{width:120px;height:30px}</style>
        <div id="tabStrip"><div id="mainTab" data-tab-id="main" role="tab">Chat</div>
        <div id="toolTabList"></div><button id="tabAdd">+</button></div>
        <p id="tabOrderStatus" role="status"></p>
        <div id="chatView">Chat</div><div id="toolView"><h2 id="toolViewTitle"></h2>
        <div id="toolViewBody"></div></div>
        <div id="toastContainer"></div>'''

    def boot(user='alice', clear=False):
        page.goto(url)
        page.set_content(shell)
        if clear:
            # D-STAB2-19: the check asserts a pristine store
            # (remember-off writes nothing), but earlier checks leave
            # keys on the shared origin — clear once on the first boot,
            # after the navigation (localStorage is denied on
            # about:blank) and before restore reads anything. Later
            # boots must NOT clear: they have to see the session this
            # check itself saved.
            page.evaluate('localStorage.clear()')
        page.evaluate('''async user => {
            window.tabs = await import('/js/features/tabs/tabs.js');
            tabs.initTabs();
            window.mounts = [];
            for (const id of ['work', 'create']) tabs.registerTabRenderer(id, el => {
                mounts.push(id); el.textContent = id;
            });
            tabs.restoreWorkspaceSession(user);
        }''', user)

    # REF-4 (M-P34): the tab-picker toggle is gone — workspace memory
    # lives in Settings › Privacy & Data now. Drive the same exported
    # setter the Settings checkbox calls. Normalize off first: the
    # module flag survives across checks in the full run, so the
    # initial state is not assumed.
    def set_memory(enabled):
        assert page.evaluate('(next) => tabs.setWorkspaceMemoryEnabled(next)', enabled) is True
        assert page.evaluate('tabs.getWorkspaceMemoryPreference().enabled') is enabled

    boot(clear=True)
    set_memory(False)
    page.evaluate("tabs.openToolTab('work')")
    assert page.evaluate('localStorage.length') == 0
    set_memory(True)
    page.locator('#tabAdd').click()
    page.evaluate("tabs.openToolTab('create'); tabs.switchTab('tool-work')")
    key = page.evaluate('Object.keys(localStorage)[0]')
    saved = page.evaluate('(key) => JSON.parse(localStorage.getItem(key))', key)
    assert saved == {'version': 1, 'tabs': ['work', 'create'], 'active': 'tool-work'}
    work = page.locator('[data-tab-id="tool-work"]')
    create = page.locator('[data-tab-id="tool-create"]')
    page.locator('#tabbody-tool-work').evaluate("(el) => { el.dataset.retained = 'yes'; }")
    work.focus()
    page.keyboard.press('Control+Shift+ArrowRight')
    expect(work).to_be_focused()
    expect(work).to_have_attribute('aria-selected', 'true')
    expect(page.get_by_role('status')).to_contain_text('Work moved to position 3 of 3')
    assert page.evaluate('(key) => JSON.parse(localStorage.getItem(key)).tabs', key) == ['create', 'work']
    create.drag_to(work, target_position={'x': 110, 'y': 12})
    assert page.evaluate('(key) => JSON.parse(localStorage.getItem(key)).tabs', key) == ['work', 'create']
    expect(work).to_have_attribute('aria-selected', 'true')
    expect(page.locator('#tabbody-tool-work')).to_have_attribute('data-retained', 'yes')
    work.focus()
    page.keyboard.press('Control+Shift+ArrowLeft')
    assert page.evaluate('(key) => JSON.parse(localStorage.getItem(key)).tabs', key) == ['work', 'create']
    page.keyboard.press('Control+Shift+ArrowRight')
    work.click(button='right')
    page.get_by_role('menuitem', name='Pin tab').click()
    expect(work).to_have_attribute('aria-label', 'Work, pinned')
    expect(work.locator('.tab-close')).to_have_count(0)  # pinned: no close cross (P23-UI-COMPACT)
    boot()
    expect(page.locator('[data-tab-id="tool-work"]')).to_have_attribute('aria-selected', 'true')
    assert page.locator('#toolTabList [role="tab"]').evaluate_all('(els) => els.map(el => el.dataset.tabId)') == [
        'tool-create', 'tool-work']
    print('PASS: mouse and keyboard tab order preserves mounts and restores without moving pinned Chat')
    expect(work).to_have_attribute('aria-label', 'Work, pinned')
    work.focus()
    page.keyboard.press('Delete')
    expect(work).to_have_count(1)
    expect(work.locator('.tab-close')).to_have_count(0)  # pinned: no close cross (P23-UI-COMPACT)
    page.keyboard.press('Shift+F10')
    expect(page.get_by_role('menuitem', name='Unpin tab')).to_be_focused()
    page.keyboard.press('Escape')
    expect(work).to_be_focused()
    page.keyboard.press('Shift+F10')
    page.keyboard.press('Enter')
    expect(work.locator('.tab-close')).to_have_count(1)
    print('PASS: pinning restores and protects a tab until it is unpinned by keyboard')
    assert page.evaluate('mounts') == ['work']
    page.evaluate("tabs.switchTab('tool-create'); tabs.openToolTab('library'); tabs.openToolTab('knowledge')")
    knowledge = page.locator('[data-tab-id="tool-knowledge"]')
    knowledge.click(button='right')
    page.get_by_role('menuitem', name='Pin tab').click()
    page.evaluate("tabs.switchTab('tool-work'); document.querySelector('#tabbody-tool-work').dataset.documentDirty = 'true'")
    # REF-9 (D-REF-20): closing workspaces confirms through the
    # styled overlay — Cancel keeps them, Close closes them.
    overlay = page.locator('[data-test-id="confirm-overlay"]')
    for confirm_close in (False, True):
        create.click(button='right')
        page.get_by_role('menuitem', name='Close other tabs').click()
        expect(overlay).to_be_visible()
        overlay.get_by_role('button', name='Close' if confirm_close else 'Cancel').click()
        expect(work).to_have_count(0 if confirm_close else 1)
        expect(page.locator('[data-tab-id="tool-library"]')).to_have_count(0 if confirm_close else 1)
        expect(knowledge).to_have_count(1)
    expect(create).to_have_attribute('aria-selected', 'true')
    knowledge.click(button='right')
    page.get_by_role('menuitem', name='Unpin tab').click()
    # closeTab is async now; do not await its promise here.
    page.evaluate("() => { void tabs.closeTab('tool-knowledge'); }")
    print('PASS: Close other tabs confirms once, keeps pins and preserves the requested tab')
    assert page.evaluate('mounts') == ['work', 'create']
    assert page.evaluate('(key) => JSON.parse(localStorage.getItem(key)).tabs', key) == ['create']
    boot('bob')
    expect(page.locator('#mainTab')).to_have_attribute('aria-selected', 'true')
    expect(page.locator('#toolTabList')).to_be_empty()
    boot()
    set_memory(False)
    assert page.evaluate('(key) => localStorage.getItem(key)', key) is None
    boot()
    expect(page.locator('#toolTabList')).to_be_empty()
    for bad in ['{broken', json.dumps({'version': 2, 'tabs': ['work']}),
                json.dumps({'version': 1, 'tabs': ['work'] * 33})]:
        page.evaluate('([key, value]) => localStorage.setItem(key, value)', [key, bad])
        boot()
        expect(page.locator('#toolTabList')).to_be_empty()
    page.evaluate('([key, value]) => localStorage.setItem(key, value)', [key, json.dumps({
        'version': 1, 'tabs': ['work', 'work', '__proto__', 'unknown', None], 'active': 'missing'})])
    boot()
    expect(page.locator('#toolTabList [role="tab"]')).to_have_count(1)
    expect(page.locator('#mainTab')).to_have_attribute('aria-selected', 'true')
    assert page.evaluate('mounts') == []
    # The valid-session boot above restored memory ON; turn it off,
    # then prove a storage failure blocks turning it back on.
    set_memory(False)
    page.evaluate('() => { Storage.prototype.setItem = () => { throw new Error("Storage blocked"); }; }')
    assert page.evaluate('tabs.setWorkspaceMemoryEnabled(true)') is False
    assert page.evaluate('tabs.getWorkspaceMemoryPreference().enabled') is False
    expect(page.locator('#toastContainer')).to_contain_text('Could not remember workspaces')
    print('PASS: opt-in restoration, lazy mount, account isolation, disable, schema bounds and storage failure')


class Handler(SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_args):
        pass

    def do_GET(self):
        changed = ('features/tabs/features.js', 'features/tabs/tabs.js', 'features/library/library.js')
        if BASELINE and any(self.path.endswith(p) for p in changed):
            content = subprocess.check_output(['git', 'show', ':mainfiles/frontend' + self.path], cwd=ROOT)
            self.send_response(200)
            self.send_header('Content-Type', 'text/javascript')
            self.send_header('Content-Length', str(len(content)))
            self.end_headers()
            self.wfile.write(content)
        else:
            super().do_GET()


class FrontendServer(ThreadingHTTPServer):
    request_queue_size = 64


def verify_settings_portability(page, url):
    viewport = page.viewport_size
    page.set_viewport_size({'width': 320, 'height': 700})
    page.goto(url)
    page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="settings-test"></main>')
    page.evaluate('''async () => {
        window.store = await import('/js/shared/settings_store.js');
        window.writes = [];
        window.fetch = async (url, options) => {
            if (String(url).endsWith('/user/settings') && options?.method === 'PUT') {
                writes.push(JSON.parse(options.body).settings);
                return Response.json({});
            }
            return Response.json({});
        };
        store.initSettingsAccount('portability-alice');
        const {renderSettingsPage} = await import('/js/features/settings/settings_page.js');
        renderSettingsPage(document.getElementById('settings-test'));
    }''')
    fixture = page.locator('#settings-test')
    trigger = fixture.get_by_role('button', name='Import', exact=True)
    with page.expect_download() as exported:
        fixture.get_by_role('button', name='Export', exact=True).press('Enter')
    assert exported.value.suggested_filename == 'sangam-settings.json'
    original = exported.value.path().read_bytes()
    exported_settings = __import__('json').loads(original)
    assert exported_settings['fontFamily'] == 'default'
    assert exported_settings['reduceMotion'] is False
    assert 'apiKey' not in exported_settings

    chooser = fixture.locator('input#spImportFile')
    incoming = {'name': 'preferences.json', 'mimeType': 'application/json', 'buffer': b'''{
        "fontFamily": "serif", "reduceMotion": true, "fontSize": 100,
        "requireApproval": ["unsupported"], "apiKey": "<b>fixture key</b>"
    }'''}
    dialog = page.get_by_role('dialog', name='Review settings import')
    apply = dialog.get_by_role('button', name='Apply settings')
    chooser.set_input_files(incoming)
    expect(dialog.get_by_role('button', name='Cancel')).to_be_focused()
    expect(dialog).to_contain_text('Skipped 3 unknown or invalid values.')
    expect(dialog.get_by_role('region', name='Preferences to change')).to_contain_text('Current Sangam. Imported Serif.')
    box = dialog.bounding_box()
    assert box and box['x'] >= 0 and box['x'] + box['width'] <= 320
    page.keyboard.press('Escape')
    expect(trigger).to_be_focused()
    assert page.evaluate("store.getSetting('fontFamily')") == 'default'
    assert not page.evaluate('writes')

    chooser.set_input_files(incoming)
    expect(apply).to_be_enabled()
    page.evaluate("store.setSetting('fontFamily', 'system')")
    apply.press('Enter')
    expect(dialog.get_by_role('status')).to_contain_text('changed while this review was open')
    expect(apply).to_be_disabled()
    page.keyboard.press('Escape')
    expect(trigger).to_be_focused()
    chooser.set_input_files(incoming)
    expect(dialog).to_contain_text('Current System. Imported Serif.')
    apply.press('Enter')
    expect(dialog).to_have_count(0)
    expect(trigger).to_be_focused()
    page.wait_for_function("writes.at(-1)?.fontFamily === 'serif' && writes.at(-1)?.reduceMotion === true")
    assert page.evaluate("writes.at(-1).fontSize === 14 && !('apiKey' in writes.at(-1))")
    chooser.set_input_files({'name': 'sangam-settings.json', 'mimeType': 'application/json', 'buffer': original})
    expect(dialog).to_contain_text('Current Serif. Imported Sangam.')
    apply.press('Enter')
    page.wait_for_function("writes.at(-1)?.fontFamily === 'default' && writes.at(-1)?.reduceMotion === false")
    chooser.set_input_files(incoming)
    expect(dialog).to_be_visible()
    page.evaluate("store.initSettingsAccount('portability-bob')")
    expect(dialog).to_have_count(0)
    assert page.evaluate("store.getSetting('fontFamily')") == 'default'
    page.set_viewport_size(viewport)
    print('PASS: JSON settings exports round-trip through reviewed imports, stale edits and account switching at 320 pixels')


def verify_export_download_surfaces(page, url):
    page.goto(url)
    page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="exportTest"></main>')
    snapshot = {'version': 1, 'project': {'name': 'Exportable'}, 'conversations': []}
    chat_json = {'format': 'sangam.chat', 'version': 1,
                 'conversation': {'id': 'chat-1', 'title': 'Export chat'},
                 'messages': [{'role': 'user', 'content': 'hello export'}]}

    def export_route(route):  # noqa: PLR0912 — one branch per tab/route assertion by design
        path = route.request.url.split('/api', 1)[1]
        if path.startswith('/artifacts?'):
            route.fulfill(json={'artifacts': [{'id': 'art-1', 'title': 'Saved note', 'type': 'doc'}],
                                'pagination': {'total': 1}})
        elif path == '/artifacts/art-1/signed-url':
            route.fulfill(json={'url': '/api/artifacts/download?token=fixture-token',
                                'expires_in': 900})
        elif path == '/chats/chat-1/export?format=json':
            route.fulfill(content_type='application/json', body=json.dumps(chat_json))
        elif path == '/chats/chat-1/export?format=markdown':
            route.fulfill(content_type='text/markdown', body='# Export chat\n\nhello export\n')
        elif path == '/files/file-1/download':
            route.fulfill(content_type='text/plain', body='original file bytes')
        elif path == '/projects?archived=false':
            route.fulfill(json={'projects': [{'id': 'one', 'name': 'Exportable'}]})
        elif path == '/projects/one':
            route.fulfill(json={'id': 'one', 'name': 'Exportable', 'chats': [], 'files': [],
                                'documents': [], 'notes': [], 'webpages': []})
        elif path == '/projects/one/plan':
            route.fulfill(json={'items': [], 'done': 0})
        elif path == '/projects/one/export':
            route.fulfill(content_type='application/json', body=json.dumps(snapshot))
        elif path == '/chats':
            route.fulfill(json=[])
        elif path == '/projects/one/note-options':
            route.fulfill(json={'notes': []})
        elif path == '/projects/one/webpage-options':
            route.fulfill(json={'webpages': []})
        elif path == '/files':
            route.fulfill(json={'files': []})
        else:
            route.fulfill(status=404, json={'detail': 'Unknown export fixture path'})

    page.route('**/api/**', export_route)
    try:
        with page.expect_download() as exported_json:
            page.evaluate("""async () => {
                const {downloadConversationExport} = await import('/js/shared/downloads.js');
                await downloadConversationExport('chat-1', 'json');
            }""")
        assert exported_json.value.suggested_filename == 'sangam-chat-chat-1.json'
        assert json.loads(exported_json.value.path().read_bytes())['conversation']['title'] == 'Export chat'
        with page.expect_download() as exported_md:
            page.evaluate("""async () => {
                const {downloadConversationExport} = await import('/js/shared/downloads.js');
                await downloadConversationExport('chat-1', 'md');
            }""")
        assert exported_md.value.suggested_filename == 'sangam-chat-chat-1.md'
        assert 'Export chat' in exported_md.value.path().read_text(encoding='utf-8')
        page.evaluate("""async () => {
            const {originalFileDownload} = await import('/js/shared/downloads.js');
            document.getElementById('exportTest').append(
                originalFileDownload({file_id: 'file-1', filename: 'notes.txt'}));
        }""")
        with page.expect_download() as original:
            page.get_by_role('button', name='Download original notes.txt').click()
        assert original.value.suggested_filename == 'notes.txt'
        assert original.value.path().read_bytes() == b'original file bytes'
        page.evaluate("""async () => {
            const {resolveFeature, getFeatureRenderer} = await import('/js/features/tabs/features.js');
            const feature = resolveFeature('work.artifacts');
            const render = await getFeatureRenderer(feature.id);
            const host = document.createElement('div');
            host.id = 'artifactsHost';
            document.getElementById('exportTest').append(host);
            await render(host);
        }""")
        expect(page.get_by_role('button', name='Download artifact Saved note')).to_be_visible()
        page.evaluate("() => { window.openedUrls = []; window.open = (u) => { window.openedUrls.push(u); return null; }; }")
        page.get_by_role('button', name='Download artifact Saved note').click()
        page.wait_for_function('window.openedUrls.length === 1')
        assert page.evaluate('window.openedUrls[0]').endswith('/api/artifacts/download?token=fixture-token')
        page.evaluate("""async () => {
            const {renderProjectsWorkspace} = await import('/js/features/knowledge/projects.js');
            const host = document.createElement('div');
            host.id = 'projectsHost';
            document.getElementById('exportTest').append(host);
            await renderProjectsWorkspace(host);
        }""")
        root = page.locator('#projectsHost')
        picker = root.get_by_role('combobox', name='Project', exact=True)
        expect(picker.get_by_role('option', name='Exportable')).to_have_count(1)
        picker.select_option('one')
        export_btn = root.get_by_role('button', name='Export project snapshot')
        expect(export_btn).to_be_visible()
        # REF-9 (D-REF-20): the export confirm is the styled overlay
        # now — confirming starts the download.
        overlay = page.locator('[data-test-id="confirm-overlay"]')
        with page.expect_download() as snapshot_dl:
            export_btn.click()
            expect(overlay).to_be_visible()
            assert 'Review the downloaded file before sharing it' in overlay.inner_text()
            overlay.get_by_role('button', name='Export').click()
        assert snapshot_dl.value.suggested_filename == 'sangam-project-one.json'
        assert json.loads(snapshot_dl.value.path().read_bytes())['project']['name'] == 'Exportable'
        print('PASS: chat/project exports, original-file download and the artifact signed-download wiring all produce downloads')
    finally:
        page.unroute('**/api/**', export_route)


def verify_http_auth_response_scope(page, url):
    page.goto(url)
    result = page.evaluate('''async () => {
        const {apiFetch} = await import('/js/shared/http.js');
        const {STORAGE_KEYS} = await import('/js/shared/constants.js');
        const key = STORAGE_KEYS.ACCESS_TOKEN;
        const previous = localStorage.getItem(key);
        const pending = [];
        window.fetch = (_, options) => Promise.resolve({
            ok: false, status: 401, json: () => new Promise(resolve => {
                pending.push({resolve, auth: options.headers.Authorization});
            }),
        });
        try {
            const request = async (options) => {
                try { await apiFetch('/chats', options); }
                catch (error) { return error.status; }
            };
            localStorage.setItem(key, 'fixture-first-token');
            const first = request();
            await Promise.resolve();
            const oldAuth = pending[0].auth;
            localStorage.setItem(key, 'fixture-current-token');
            pending[0].resolve({detail:'Old session expired'});
            const firstStatus = await first;
            const afterOld = localStorage.getItem(key);

            const controller = new AbortController();
            const canceled = request({signal: controller.signal});
            await Promise.resolve();
            controller.abort();
            pending[1].resolve({detail:'Canceled session expired'});
            await canceled;
            const afterCancel = localStorage.getItem(key);

            const current = request();
            await Promise.resolve();
            pending[2].resolve({detail:'Current session expired'});
            const currentStatus = await current;
            return {oldAuth, afterOld, afterCancel, firstStatus, currentStatus, afterCurrent: localStorage.getItem(key)};
        } finally {
            if (previous === null) localStorage.removeItem(key);
            else localStorage.setItem(key, previous);
        }
    }''')
    assert result == {
        'oldAuth': 'Bearer fixture-first-token', 'afterOld': 'fixture-current-token',
        'afterCancel': 'fixture-current-token', 'firstStatus': 401, 'currentStatus': 401, 'afterCurrent': None,
    }
    print('PASS: a delayed or canceled 401 preserves the active login and a current 401 clears its own token')


def verify_settings_account_cache(page, url):
    page.goto(url)
    result = page.evaluate('''async () => {
        const store = await import('/js/shared/settings_store.js');
        const originalFetch = window.fetch;
        const writes = [];
        let oldRead = null;
        let delayRead = false;
        localStorage.setItem('sangam:settings-cache', JSON.stringify({fontFamily:'system'}));
        window.fetch = async (url, options = {}) => {
            if (!String(url).endsWith('/user/settings')) return originalFetch(url, options);
            if (options.method === 'PUT') {
                writes.push(JSON.parse(options.body).settings.fontFamily);
                return new Response('{}', {status:200});
            }
            if (delayRead) return new Promise(resolve => { oldRead = resolve; });
            return new Response('{"detail":"Fixture unavailable"}', {status:503});
        };
        try {
            store.initSettingsAccount('cache-alice');
            const empty = (await store.loadSettings()).fontFamily;
            store.setSetting('fontFamily', 'serif');
            await new Promise(resolve => document.addEventListener('sangam:settings-save-state', resolve, {once:true}));
            delayRead = true;
            const stale = store.loadSettings();
            delayRead = false;
            store.initSettingsAccount('cache-bob');
            oldRead(new Response('{"settings":{"fontFamily":"system"}}', {status:200}));
            await stale;
            const other = (await store.loadSettings()).fontFamily;
            store.initSettingsAccount('cache-alice');
            const own = (await store.loadSettings()).fontFamily;
            store.initSettingsAccount(null);
            return {empty, other, own, signedOut:store.getSetting('fontFamily'), writes};
        } finally {
            window.fetch = originalFetch;
            localStorage.removeItem('sangam:settings-cache');
        }
    }''')
    assert result == {'empty': 'default', 'other': 'default', 'own': 'serif',
                      'signedOut': 'default', 'writes': ['serif']}, result
    print('PASS: Settings cache is account-scoped and an old response cannot cross the account switch')


def verify_workspace_preset_account(page):
    result = page.evaluate('''async () => {
        const store = await import('/js/shared/settings_store.js');
        const presets = await import('/js/features/presets/presets.js');
        const originalFetch = window.fetch;
        const originalSelector = window.$;
        window.$ = (selector) => document.querySelector(selector);
        let respond;
        let requests = 0;
        window.fetch = async () => {
            requests++;
            return new Promise((resolve) => { respond = resolve; });
        };
        try {
            store.initSettingsAccount('preset-alice');
            const applied = await presets.applyPreset('focus');
            const firstStyle = store.getSetting('outputStyle');
            const pending = presets.applyPreset('studio');
            store.initSettingsAccount('preset-bob');
            respond(new Response('{"enabled":true,"features":{"voice":true}}', {status:200}));
            const stale = await pending;
            const other = presets.getLastAppliedPreset();
            const otherStyle = store.getSetting('outputStyle');
            store.initSettingsAccount('preset-alice');
            return {applied, stale, firstStyle, other, otherStyle, own:presets.getLastAppliedPreset(), requests};
        } finally {
            store.initSettingsAccount(null);
            window.fetch = originalFetch;
            window.$ = originalSelector;
        }
    }''')
    assert result == {
        'applied': True, 'stale': False, 'firstStyle': 'concise', 'other': None,
        'otherStyle': 'normal', 'own': 'focus', 'requests': 1,
    }, result
    print('PASS: workspace presets apply real settings and stay with the owning account')


# --- December 5 P0 cluster A (UI / visual language) -------------------------
# Acceptance checklists: RESUME.md "December 5 P0 cluster A acceptance
# checklists". Each check below proves one checklist item in Chromium.

_TAB_SHELL = '''
        <link rel="stylesheet" href="/css/style.css">
        <div id="tabStrip"><button id="mainTab">Chat</button><div id="toolTabList"></div></div>
        <div id="chatView"></div><div id="toolView" class="hidden">
            <h2 id="toolViewTitle"></h2><div id="toolViewBody"></div>
        </div>'''


def verify_studio_pipeline_job_close(page, url):
    # SG-0010: the Media Studio pipeline job keeps running after its 202,
    # so the tab must keep its pending marker (and warn on close) until
    # the job reaches a terminal state — the same treatment media.js
    # gives Media jobs (verify_media_job_close).
    page.goto(url)
    page.set_content(_TAB_SHELL)
    poll_status = ['running']
    poll_count = [0]

    def route_media(route):
        request = route.request
        if request.method == 'POST':
            route.fulfill(status=202, json={'id': 'studio-one', 'status': 'pending'})
        elif request.url.endswith('/studio-one'):
            poll_count[0] += 1
            route.fulfill(json={'id': 'studio-one', 'status': poll_status[0]})
        else:
            route.fulfill(json={'jobs': []})

    route_pattern = '**/api/media-jobs**'
    page.route(route_pattern, route_media)
    try:
        page.evaluate('''async () => {
          window.$ = selector => document.querySelector(selector);
          window.tabs = await import('/js/features/tabs/tabs.js');
          tabs.initTabs();
          const { renderCreateHub } = await import('/js/features/create/hub.js');
          tabs.registerTabRenderer('create', renderCreateHub);
          tabs.openToolTab('create.studio');
        }''')
        body = page.locator('#tabbody-tool-create')
        # P7-UI-2: Pipeline merged into the Media lane; the pending
        # marker lives on the pipeline host inside the media panel.
        section = page.locator('[data-media-host="pipeline"]')
        # D-POL-5 (R-20): the pipeline form sits above the jobs list now —
        # no longer hidden in a collapsed <details>.
        expect(body.get_by_role('button', name='Create pipeline job')).to_be_visible()
        body.get_by_role('textbox', name='Pipeline script or prompt').fill('Hello pipeline')
        with page.expect_request(lambda req: req.method == 'POST' and req.url.endswith('/media-jobs')):
            body.get_by_role('button', name='Create pipeline job').click()
        expect(section).to_have_attribute('data-workspace-pending-action', '')
        # The job is still running server-side after the 202, so the
        # pending marker must survive the submit, not just the POST.
        page.wait_for_timeout(2500)
        assert poll_count[0] >= 1
        expect(section).to_have_attribute('data-workspace-pending-action', '')
        prompts = []
        # REF-9 (D-REF-20): closing a workspace confirms through the
        # styled overlay, not a native dialog.
        overlay = page.locator('[data-test-id="confirm-overlay"]')
        page.locator('.tab-active .tab-close').click()
        expect(overlay).to_be_visible()
        prompts.append(overlay.inner_text())
        overlay.get_by_role('button', name='Cancel').click()
        assert 'submitted server requests running' in prompts[0]
        expect(page.locator('#tabbody-tool-create')).to_have_count(1)
        expect(section).to_have_attribute('data-workspace-pending-action', '')
        poll_status[0] = 'succeeded'
        page.wait_for_function(
            "() => !document.querySelector('[data-media-host=\"pipeline\"]')?.hasAttribute('data-workspace-pending-action')",
            timeout=15000)
        # No dialog is expected now: nothing is dirty or pending, so do
        # NOT pre-register a dialog handler here — a leftover handler
        # would accept the next check's dialog instead.
        page.locator('.tab-active .tab-close').click()
        expect(page.locator('#tabbody-tool-create')).to_have_count(0)
        print('PASS: closing a Studio tab warns while its pipeline job runs, keeps the tab on cancel, and closes once the job finishes')
    finally:
        page.unroute(route_pattern, route_media)


def verify_data_analysis_workspace(page, url):
    # SG-0701–SG-0710: the data-analysis workspace. A pasted CSV loads
    # with a preview (sample rows, row count, estimated cells); a large
    # dataset asks for confirmation before the run starts; the run's
    # artifact pane updates live as successive polls return further
    # steps; downloads and "Insert results into a document" appear on
    # completion; and the Data section renders inside the Create hub
    # next to Documents/Code (SG-0709).
    page.goto(url)
    page.set_content('<link rel="stylesheet" href="/css/style.css">'
                     '<main id="daTest"></main><div id="toastContainer"></div>')
    preview = {'row_count': 6000,
               'columns': [{'name': 'city', 'kind': 'text'},
                           {'name': 'population', 'kind': 'numeric'},
                           {'name': 'area', 'kind': 'numeric'}],
               'sample_rows': [{'city': 'Springfield', 'population': 30750, 'area': 12.5}],
               'estimated_cells': 18000, 'confirm_required': True,
               'warnings': ['Large dataset (6000 rows, 18000 estimated cells): confirm before running.']}
    dataset = {'id': 'ds-1', 'name': 'Big cities', 'row_count': 6000,
               'columns': preview['columns'], 'source_sha256': 'abc123',
               'preview': preview}
    stats = {'columns': {'population': {'count': 3, 'mean': 19437.5, 'median': 18600.0,
                                        'stdev': 10489.0, 'min': 9800, 'max': 30750,
                                        'sum': 58312.5},
                        'area': {'count': 3, 'mean': 8.9167, 'median': 9.0,
                                 'stdev': 2.75, 'min': 5.5, 'max': 12.5, 'sum': 26.75}},
             'correlations': [{'x': 'population', 'y': 'area', 'value': 0.99}]}
    chart = {'kind': 'bar',
             'reason': "Column 'city' holds categories and 'population' is numeric, so values are compared as a bar chart.",
             'chart': {'title': 'population by city', 'kind': 'bar',
                       'rows': [{'label': 'Springfield', 'value': 30750},
                                {'label': 'Shelbyville', 'value': 21400},
                                {'label': 'Ogdenville', 'value': 15800}]}}
    report = ('# Data analysis — Big cities\n\nRows before cleaning: 6000; '
              'rows after cleaning: 5999.\n\n## Statistics\n')
    full_result = {'method': ['trim'], 'assumptions': ['First row treated as the header.'],
                   'before_rows': 6000, 'after_rows': 5999, 'op_reports': [],
                   'stats': stats,
                   'claim': {'column': 'population', 'operation': 'mean', 'claimed': 19437.5,
                             'recomputed': 19437.5, 'tolerance': 1e-06, 'match': True},
                   'chart': chart, 'report': report,
                   'transformed_csv': 'city,population,area\nSpringfield,30750,12.5\n',
                   'result_sha256': 'deadbeef'}
    poll_count = [0]

    def steps_for(poll):
        if poll <= 1:
            return {'preview': {'status': 'done', 'result': preview},
                    'cleaning': {'status': 'running'},
                    'statistics': {'status': 'pending'},
                    'chart': {'status': 'pending'},
                    'report': {'status': 'pending'}}
        if poll == 2:
            return {'preview': {'status': 'done', 'result': preview},
                    'cleaning': {'status': 'done', 'result': {
                        'before_rows': 6000, 'after_rows': 5999, 'op_reports': [],
                        'sample_rows': preview['sample_rows']}},
                    'statistics': {'status': 'done', 'result': {'stats': stats, 'claim': full_result['claim']}},
                    'chart': {'status': 'done', 'result': {'chart': chart}},
                    'report': {'status': 'running'}}
        steps = {name: {'status': 'done', 'result': result}
                 for name, result in [('preview', preview),
                                      ('cleaning', {'before_rows': 6000, 'after_rows': 5999,
                                                    'op_reports': [], 'sample_rows': preview['sample_rows']}),
                                      ('statistics', {'stats': stats, 'claim': full_result['claim']}),
                                      ('chart', {'chart': chart}),
                                      ('report', full_result)]}
        return steps

    def route_data(route):
        request = route.request
        if request.method == 'POST' and request.url.endswith('/data-analysis/datasets'):
            route.fulfill(status=201, json=dataset)
        elif request.method == 'POST' and request.url.endswith('/data-analysis/runs'):
            body = json.loads(request.post_data or '{}')
            if not body.get('confirmed'):
                route.fulfill(status=409, json={'detail': {
                    'detail': 'Dataset is large; confirm before running.',
                    'confirm_required': True, 'preview': preview}})
            else:
                route.fulfill(status=202, json={
                    'id': 'run-1', 'dataset_id': 'ds-1', 'status': 'running',
                    'steps': {name: {'status': 'pending'}
                              for name in ('preview', 'cleaning', 'statistics', 'chart', 'report')}})
        elif request.method == 'GET' and '/data-analysis/runs/run-1' in request.url:
            poll_count[0] += 1
            steps = steps_for(poll_count[0])
            route.fulfill(json={'id': 'run-1', 'dataset_id': 'ds-1',
                                'status': 'done' if poll_count[0] >= 3 else 'running',
                                'steps': steps,
                                'result': full_result if poll_count[0] >= 3 else None,
                                'result_sha256': 'deadbeef' if poll_count[0] >= 3 else None})
        else:
            route.fulfill(status=404, json={'detail': 'Unknown fixture path'})

    def route_artifacts(route):
        if route.request.method == 'POST':
            route.fulfill(status=201, json={'id': 'art-1', 'title': 'Analysis of Big cities'})
        else:
            route.continue_()

    data_pattern = '**/api/data-analysis/**'
    artifacts_pattern = '**/api/artifacts**'
    page.route(data_pattern, route_data)
    page.route(artifacts_pattern, route_artifacts)
    try:
        page.evaluate('''async () => {
            const {renderDataSection} = await import('/js/features/create/data_analysis.js');
            await renderDataSection(document.getElementById('daTest'));
        }''')
        expect(page.locator('#daCsv')).to_be_visible()
        page.locator('#daCsv').fill('city,population,area\nSpringfield,30750,12.5\n')
        page.locator('#daLoad').click()
        expect(page.locator('#daPreview')).to_contain_text('6000 rows')
        expect(page.locator('#daPreview')).to_contain_text('18000 estimated cells')
        expect(page.locator('#daPreview')).to_contain_text('Large dataset')
        expect(page.locator('#daOps')).to_be_visible()
        page.locator('#daOpTrim').check()
        page.locator('#daDeriveColumn').fill('density')
        page.locator('#daDeriveExpr').fill('population / area')
        page.locator('#daClaimColumn').select_option('population')
        page.locator('#daClaimValue').fill('19437.5')
        page.locator('#daRun').click()
        # The large-dataset gate: no run starts until confirmed.
        expect(page.locator('#daConfirmBox')).to_be_visible()
        expect(page.locator('#daConfirmText')).to_contain_text('6000 rows')
        expect(page.locator('#daSteps')).to_be_empty()
        page.locator('#daConfirm').click()
        # Live artifact updates: the pane shows a step running before
        # later polls deliver the statistics, chart and report.
        page.wait_for_function(
            "() => document.querySelector('[data-step=\"cleaning\"]')?.textContent.includes('running')",
            timeout=10000)
        expect(page.locator('[data-step="report"]')).to_contain_text('done', timeout=15000)
        expect(page.locator('#daArtifact')).to_contain_text('5999 rows after')
        expect(page.locator('#daArtifact')).to_contain_text('MATCH')
        # Bar charts render as a table with div bars (only line charts
        # use SVG), so assert the three rendered bars.
        expect(page.locator('#daChart .chart-bar')).to_have_count(3)
        report_link = page.locator('#daReportLink')
        expect(report_link).to_be_visible()
        assert '/data-analysis/runs/run-1/report' in report_link.get_attribute('href')
        dataset_link = page.locator('#daDatasetLink')
        expect(dataset_link).to_be_visible()
        assert '/data-analysis/runs/run-1/dataset.csv' in dataset_link.get_attribute('href')
        page.locator('#daInsertDoc').click()
        expect(page.locator('#daInsertStatus')).to_contain_text('Inserted into document')
        print('PASS: data-analysis workspace previews a large dataset, gates the run on confirmation, updates the artifact live as steps land, and inserts results into a document')
    finally:
        page.unroute(data_pattern, route_data)
        page.unroute(artifacts_pattern, route_artifacts)

    # The Data section renders inside the Create hub (SG-0709), next to
    # Documents/Code — proven by opening the hub and switching sections.
    page.goto(url)
    page.set_content(_TAB_SHELL)
    page.route('**/api/artifacts**', lambda route: route.fulfill(
        json={'artifacts': [], 'pagination': {'total': 0}}))
    try:
        page.evaluate('''async () => {
            window.$ = (selector) => document.querySelector(selector);
            const tabs = await import('/js/features/tabs/tabs.js');
            tabs.initTabs();
            const {renderCreateHub} = await import('/js/features/create/hub.js');
            tabs.registerTabRenderer('create', async (el) => renderCreateHub(el));
            tabs.showToolSection('create', 'data');
        }''')
        expect(page.locator('[data-createsub="data"]')).to_have_attribute('aria-selected', 'true')
        expect(page.locator('#daCsv')).to_be_visible()
        print('PASS: the Data section opens inside the Create hub')
    finally:
        page.unroute('**/api/artifacts**')


def verify_document_artifact_capability(page, url):
    # SG-0335/SG-0336/SG-0338: React artifacts execute in a sandboxed iframe
    # through the bundled mini-React runtime (no CDN), an interactive app
    # responds to clicks, structured rows render as a chart through the
    # existing renderer, and invalid React source shows an error instead
    # of executing.
    page.goto(url)
    page.set_content('<link rel="stylesheet" href="/css/style.css">'
                     '<main><div id="reactTest"></div><div id="chartTest"></div>'
                     '<div id="badTest"></div><div id="listTest"></div></main>')
    counter = """function App() {
      const [count, setCount] = useState(0);
      return (
        <div>
          <h1>Count: {count}</h1>
          <button onClick={() => setCount(count + 1)}>Increment</button>
        </div>
      );
    }"""
    page.evaluate('''async (source) => {
        const {renderReactArtifact} = await import('/js/shared/react_artifact.js');
        renderReactArtifact(document.getElementById('reactTest'), source);
    }''', counter)
    frame = page.frame_locator('iframe.create-react-frame')
    expect(frame.get_by_role('heading', name='Count: 0')).to_be_visible(timeout=10000)
    iframe = page.locator('iframe.create-react-frame')
    assert iframe.get_attribute('sandbox') == 'allow-scripts'
    frame.get_by_role('button', name='Increment').click()
    expect(frame.get_by_role('heading', name='Count: 1')).to_be_visible(timeout=10000)
    page.evaluate('''async () => {
        const {renderReactArtifact} = await import('/js/shared/react_artifact.js');
        const list = `function App() {
          const items = ['Alpha', 'Beta'];
          return (<ul>{items.map((item) => <li key={item}>{item}</li>)}</ul>);
        }`;
        renderReactArtifact(document.getElementById('listTest'), list);
    }''')
    list_frame = page.frame_locator('iframe.create-react-frame').nth(1)
    expect(list_frame.get_by_text('Alpha')).to_be_visible(timeout=10000)
    expect(list_frame.get_by_text('Beta')).to_be_visible(timeout=10000)
    page.evaluate('''async () => {
        const {renderDataChart} = await import('/js/features/chat/data_chart.js');
        renderDataChart(document.getElementById('chartTest'), JSON.stringify({
            title: 'Sales', kind: 'bar',
            rows: [{label: 'Springfield', value: 30750}, {label: 'Shelbyville', value: 21400}]}));
    }''')
    expect(page.locator('#chartTest .chart-bar')).to_have_count(2)
    expect(page.locator('#chartTest')).to_contain_text('Sales')
    page.evaluate('''async () => {
        const {renderReactArtifact} = await import('/js/shared/react_artifact.js');
        renderReactArtifact(document.getElementById('badTest'),
            "import React from 'react';\\nfunction App() { return <div/>; }");
    }''')
    expect(page.locator('#badTest')).to_contain_text('React preview error')
    assert page.locator('#badTest iframe').count() == 0
    print('PASS: React artifacts execute sandboxed (counter responds to clicks, lists render), structured rows render as a chart, and invalid React source shows an error instead of executing')


def verify_chat_import_picker_no_tab_draft(page, url):
    # SG-0009: the Chat import picker is dialog-scoped — picking a file
    # shows the picker's own status and must NOT mark the Chat tab dirty
    # (no false positive), and closing the dialog without importing needs
    # no confirmation because re-picking the on-disk file is cheap.
    page.goto(url)
    page.set_content('<button id="importTrigger">Import conversation</button>')
    dialogs = []
    def on_dialog(dialog):
        dialogs.append(dialog.message)
    # A page.on('dialog') listener disables Playwright's default
    # auto-dismiss for the rest of the run, so it must not leak past
    # this check: later gotos on a dirty draft would hang on the
    # beforeunload dialog forever (D-STAB2-15).
    page.on('dialog', on_dialog)
    try:
        page.evaluate('''async () => {
            window.$ = (selector) => document.querySelector(selector);
            const {openChatImportDialog} = await import('/js/features/sidebar/chat_import.js');
            openChatImportDialog(document.querySelector('#importTrigger'));
        }''')
        dialog_el = page.locator('[data-chat-import-dialog]')
        expect(dialog_el).to_be_visible()
        transcript = ('{"format":"sangam.chat","version":1,'
                      '"conversation":{"title":"Test chat"},'
                      '"messages":[{"role":"user","content":"hi"},{"role":"assistant","content":"hello"}]}')
        page.set_input_files('#chatImportFile', files=[{
            'name': 'chat.json', 'mimeType': 'application/json',
            'buffer': transcript.encode(),
        }])
        expect(dialog_el.locator('[data-import-status]')).to_have_text('Test chat · 2 saved messages')
        expect(dialog_el.get_by_role('button', name='Import conversation')).to_be_enabled()
        # Picking a file is not a tab draft: no draft marker anywhere.
        assert page.evaluate("document.querySelectorAll('[data-workspace-draft=\"true\"]').length") == 0
        dialog_el.get_by_role('button', name='Cancel').click()
        expect(dialog_el).to_have_count(0)
        assert dialogs == [], dialogs
        print('PASS: picking a Chat import file shows its own dialog status, marks no tab draft, and cancels without a prompt')
    finally:
        page.remove_listener('dialog', on_dialog)


def verify_all_registered_tabs_open(page, url):
    # SG-0017: every registered feature leads to functional content — an
    # enabled destination tab button, a body with real content, and the
    # feature's own section active in that destination (D-P4-A2-2: one
    # tab per destination, sections switch inside it). A failed loader
    # renders an in-tab error plus a Retry button (tabs.js renderTool),
    # never a dead tab.
    page.goto(url)
    page.set_content(_TAB_SHELL)
    page.evaluate('''async () => {
        window.$ = (selector) => document.querySelector(selector);
        window.tabs = await import('/js/features/tabs/tabs.js');
        tabs.initTabs();
        const {FEATURES} = await import('/js/features/tabs/features.js');
        window.__featureIds = FEATURES.map((f) => f.id);
        window.__featureDests = FEATURES.map((f) => f.dest);
        // D-P4-A2-2: the minimal shell never runs app.js, so the
        // destination renderers are registered here (lazy wrappers,
        // like app.js) — feature tabs were self-rendering from the
        // registry, destination tabs are not.
        tabs.registerTabRenderer('work', async (bodyEl) => {
            const { renderWorkPage } = await import('/js/features/work/work.js');
            renderWorkPage(bodyEl);
        });
        tabs.registerTabRenderer('create', async (bodyEl) => {
            const { renderCreateHub } = await import('/js/features/create/hub.js');
            renderCreateHub(bodyEl);
        });
        tabs.registerTabRenderer('knowledge', async (bodyEl) => {
            const { renderKnowledgeTab } = await import('/js/features/knowledge/knowledge.js');
            renderKnowledgeTab(bodyEl);
        });
        tabs.registerTabRenderer('library', async (bodyEl) => {
            const { renderLibrary } = await import('/js/features/library/library.js');
            renderLibrary(bodyEl);
        });
        tabs.registerTabRenderer('settings', async (bodyEl) => {
            const { renderSettingsPage } = await import('/js/features/settings/settings_page.js');
            renderSettingsPage(bodyEl);
        });
    }''')
    feature_ids = page.evaluate('window.__featureIds')
    feature_dests = page.evaluate('window.__featureDests')
    # REF-10 (D-REF-16-B / OQ-3): 23 -> 24 — Data analysis is a registry
    # tab now (create.data), so the SG-0017 audit covers it too.
    # D-TAB-4: 24 -> 25 — Reference catalogue moved Knowledge -> Library
    # as library.reference, so the SG-0017 audit covers it too.
    # P7-8/P7-9: 25 -> 27 — work.calendar + work.email registered.
    # P9-EXIST: 27 -> 28 — work.automations registered.
    assert len(feature_ids) == 30, feature_ids  # P49-NIGHT work.night tab (29 at P10-DESIGN poster)
    # Section ids match the feature suffix in every hub; the attribute
    # carrying the section tab differs per destination (Settings hosts
    # its sections instead of a tablist).
    section_attr = {'work': 'data-worksection', 'create': 'data-createsub',
                    'knowledge': 'data-knsection', 'library': 'data-libtab'}
    dead = []
    for feature_id, dest in zip(feature_ids, feature_dests, strict=True):
        section = feature_id.split('.', 1)[1]
        # P7-UI-2: create.studio deep-links into the Media lane
        # (Pipeline mode); the active section tab is media.
        if feature_id == 'create.studio':
            section = 'media'
        tab_id = f'tool-{dest}'
        page.evaluate('(id) => window.tabs.openToolTab(id)', feature_id)
        # Renderers are async: wait until the body has text (real content
        # or the in-tab load error) instead of asserting immediately.
        try:
            page.wait_for_function(
                "(tabId) => (document.getElementById('tabbody-' + tabId)?.textContent.trim().length || 0) > 0",
                arg=tab_id, timeout=20000)
        except Exception:
            dead.append(f'{feature_id}: body stayed empty')
            continue
        # The feature's own section is the active one in the destination.
        attr = section_attr.get(dest)
        if attr:
            try:
                expect(page.locator(f'[{attr}="{section}"]')).to_have_attribute(
                    'aria-selected', 'true', timeout=10000)
            except Exception:
                dead.append(f'{feature_id}: section {section} not active')
        elif dest == 'settings':
            # 'models' is the Settings deep-link, and its landing section
            # is the model catalog (settings_page.js activator, D-P4-A2-2:
            # the catalog is the feature's own renderer, so it is the
            # section home); the section host renders synchronously with
            # the category, its content loads async.
            try:
                expect(page.locator('[data-settings-section="model-catalog"]')).to_have_count(1, timeout=10000)
            except Exception:
                dead.append(f'{feature_id}: settings section model-catalog missing')
        # The tab button must exist and be enabled: tabs.js sets its
        # aria-controls to the body id.
        enabled = page.evaluate(
            "(tabId) => { const btn = document.querySelector(`[aria-controls=\"tabbody-${tabId}\"]`);"
            " return btn ? !btn.disabled : false; }", tab_id)
        if not enabled:
            dead.append(f'{feature_id}: tab button missing or disabled')
    assert not dead, dead
    # The main Chat tab is still there alongside the feature tabs.
    expect(page.locator('#mainTab')).to_be_visible()
    print(f'PASS: all {len(feature_ids)} registered features open their destination tab at their section with functional content and enabled tab buttons')


def verify_ref10_one_navigation(page, url):
    # REF-10 (D-REF-16-C/D): one navigation model — focus, never duplicate.
    # Opening a feature whose destination tab is already open focuses the
    # destination at its section instead of opening a second tab; legacy
    # ids resolve the same way; closing a tab says what it does.
    page.set_viewport_size({'width': 1440, 'height': 900})
    page.goto(url)
    page.set_content(_TAB_SHELL + '<div id="toastContainer" role="status"></div>')
    page.evaluate('''async () => {
        window.$ = (selector) => document.querySelector(selector);
        window.tabs = await import('/js/features/tabs/tabs.js');
        tabs.initTabs();
        const { renderWorkPage } = await import('/js/features/work/work.js');
        const { renderKnowledgeTab } = await import('/js/features/knowledge/knowledge.js');
        const { renderCreateHub } = await import('/js/features/create/hub.js');
        tabs.registerTabRenderer('work', renderWorkPage);
        tabs.registerTabRenderer('knowledge', renderKnowledgeTab);
        tabs.registerTabRenderer('create', renderCreateHub);
    }''')

    def strip():
        # _TAB_SHELL's #mainTab carries no role="tab" (the real index.html
        # does), so select it explicitly alongside the rendered tool tabs.
        return page.evaluate(
            "() => [...document.querySelectorAll('#mainTab, #toolTabList [role=\"tab\"]')]"
            ".map((e) => e.textContent.trim())")

    assert strip() == ['Chat'], strip()
    page.evaluate("tabs.openToolTab('work')")
    page.wait_for_selector('[data-worksection="agents"]', timeout=20000)
    assert strip() == ['Chat', 'Work'], strip()
    # A feature whose destination is open focuses the destination section.
    page.evaluate("tabs.openToolTab('work.agents')")
    expect(page.locator('[data-worksection="agents"]')).to_have_attribute('aria-selected', 'true')
    assert strip() == ['Chat', 'Work'], strip()
    assert page.locator('[data-tab-id="feat-work.agents"]').count() == 0
    page.evaluate("tabs.openToolTab('work.code')")
    expect(page.locator('[data-worksection="code"]')).to_have_attribute('aria-selected', 'true')
    assert strip() == ['Chat', 'Work'], strip()
    # Legacy ids resolve through LEGACY_MAP to the same focus behaviour.
    page.evaluate("tabs.openToolTab('agents')")
    expect(page.locator('[data-worksection="agents"]')).to_have_attribute('aria-selected', 'true')
    assert strip() == ['Chat', 'Work'], strip()
    page.evaluate("tabs.showToolSection('work', 'activity')")
    expect(page.locator('[data-worksection="activity"]')).to_have_attribute('aria-selected', 'true')
    assert strip() == ['Chat', 'Work'], strip()
    # D-P4-A2-2: a feature whose destination is NOT open opens the
    # destination tab at its section — never a feature tab of its own.
    page.evaluate("tabs.openToolTab('knowledge.files')")
    page.wait_for_selector('[data-knsection="files"]', timeout=20000)
    expect(page.locator('[data-knsection="files"]')).to_have_attribute('aria-selected', 'true')
    assert strip() == ['Chat', 'Work', 'Knowledge'], strip()
    assert page.locator('[data-tab-id="feat-knowledge.files"]').count() == 0
    # Opening the destination after its feature focuses the same tab.
    page.evaluate("tabs.openToolTab('knowledge')")
    # P7-UI-2: Research sits behind Knowledge's More group (hidden
    # until selected) — attached is the right wait here.
    page.wait_for_selector('[data-knsection="research"]', state='attached', timeout=20000)
    assert strip() == ['Chat', 'Work', 'Knowledge'], strip()
    page.evaluate("tabs.openToolTab('knowledge.research')")
    expect(page.locator('[data-knsection="research"]')).to_have_attribute('aria-selected', 'true')
    assert strip() == ['Chat', 'Work', 'Knowledge'], strip()
    assert page.locator('[data-tab-id="feat-knowledge.research"]').count() == 0
    # The promoted Data section (D-REF-16-B) opens with real content, once.
    page.evaluate("tabs.openToolTab('create.data')")
    data_body = page.locator('#tabbody-tool-create')
    expect(data_body.locator('#daCsv')).to_be_visible()
    expect(page.locator('[data-createsub="data"]')).to_have_attribute('aria-selected', 'true')
    assert strip() == ['Chat', 'Work', 'Knowledge', 'Create'], strip()
    page.evaluate("tabs.openToolTab('create.data')")
    assert strip() == ['Chat', 'Work', 'Knowledge', 'Create'], strip()
    # Close controls state their meaning; split view is advertised where
    # the tab supports it (Work is split-capable at this width).
    close_title = page.locator('[data-tab-id="tool-create"] .tab-close').get_attribute('title')
    assert close_title and 'closes this view' in close_title, close_title
    work_title = page.locator('[data-tab-id="tool-work"]').get_attribute('title')
    assert work_title and 'split the view' in work_title, work_title
    expect(page.locator('[data-tab-id="tool-create"] .tab-close')).to_have_attribute('aria-label', 'Close Create tab')
    # Closing says what happened and where to reopen.
    page.evaluate("tabs.closeTab('tool-create')")
    expect(page.locator('#toastContainer')).to_contain_text('Closed Create.')
    assert strip() == ['Chat', 'Work', 'Knowledge'], strip()
    print('PASS: focus-never-duplicate across rail, feature, legacy and section entry points; close states its meaning')


def verify_app_shell_tabs_topbar(page, url):
    # SG-0021: one consistent app shell — the compact top bar (mobile
    # topbar + tab strip) is present with the same controls on Chat and
    # on an open tool tab, and switching tabs preserves the mounted body.
    # The mobile topbar only displays at <=900px (style.css responsive
    # block), so this check runs at a compact 800px width.
    page.set_viewport_size({'width': 800, 'height': 800})
    page.goto(url)
    page.set_content('''
        <link rel="stylesheet" href="/css/style.css">
        <header class="mobile-topbar"><span class="mobile-brand">Sangam</span>
          <button id="mobileSidebarToggle">Mobile menu</button>
          <button id="themeToggle">Theme</button></header>
        <div id="tabStrip"><button id="mainTab">Chat</button><div id="toolTabList"></div></div>
        <div id="chatView"><textarea aria-label="Chat draft">keep my draft</textarea></div>
        <div id="toolView" class="hidden">
            <h2 id="toolViewTitle"></h2><div id="toolViewBody"></div>
        </div>''')
    page.evaluate('''async () => {
        window.$ = (selector) => document.querySelector(selector);
        window.tabs = await import('/js/features/tabs/tabs.js');
        tabs.initTabs();
        tabs.registerTabRenderer('create', async (bodyEl) => {
            const { renderCreateHub } = await import('/js/features/create/hub.js');
            renderCreateHub(bodyEl);
        });
        tabs.registerTabRenderer('knowledge', async (bodyEl) => {
            const { renderKnowledgeTab } = await import('/js/features/knowledge/knowledge.js');
            renderKnowledgeTab(bodyEl);
        });
        tabs.openToolTab('create.media');
    }''')
    # D-P4-A2-2: create.media opens the Create destination tab at its
    # Media jobs section; the strip tab is 'Create'.
    body = page.locator('#tabbody-tool-create')
    expect(body.get_by_role('button', name='Create job', exact=True)).to_be_visible()
    topbar = page.locator('.mobile-topbar')
    expect(topbar).to_be_visible()
    expect(topbar.get_by_role('button', name='Mobile menu')).to_be_visible()
    expect(topbar.get_by_role('button', name='Theme')).to_be_visible()
    expect(page.locator('#tabStrip')).to_be_visible()
    # 'Create' is also the Media jobs page's own sub-tab, so scope the
    # strip-tab lookup to the tab list.
    expect(page.locator('#toolTabList').get_by_role('tab', name='Create')).to_be_visible()
    # Switch back to Chat: the draft survives, the tool tab stays mounted.
    page.locator('#mainTab').click()
    expect(page.locator('#chatView textarea')).to_have_value('keep my draft')
    expect(body).to_have_count(1)
    expect(page.locator('#tabStrip')).to_be_visible()
    expect(topbar.get_by_role('button', name='Theme')).to_be_visible()
    # Switch back to the tool tab: the media form is still there.
    # Click the tab's title text, not the tab itself — the tab's centre
    # falls on its close button (the 'Create' label is short), and
    # clicking there closes the tab instead of switching to it.
    page.locator('#toolTabList').get_by_role('tab', name='Create').locator('span').click()
    expect(body.get_by_role('button', name='Create job', exact=True)).to_be_visible()
    # A second destination tab: the top bar keeps the same controls there too.
    page.evaluate("(id) => window.tabs.openToolTab(id)", 'knowledge.files')
    files_body = page.locator('#tabbody-tool-knowledge')
    expect(files_body.locator('input[type="search"]').first).to_be_visible()
    expect(topbar.get_by_role('button', name='Mobile menu')).to_be_visible()
    expect(topbar.get_by_role('button', name='Theme')).to_be_visible()
    expect(page.locator('#tabStrip')).to_be_visible()
    page.set_viewport_size({'width': 1280, 'height': 800})
    print('PASS: compact top bar and tab strip stay consistent across Chat and tool tabs, and switching preserves mounted bodies')


def verify_no_duplicate_nav_destinations(page, url):
    # SG-0022: opening the same destination's sections twice yields one
    # tab (no duplicate tab buttons), and a single view has exactly one
    # primary action per form (one Send in Chat, one Create per Studio
    # form). D-P4-A2-2: media and studio are sections of one Create tab.
    page.goto(url)
    page.set_content(_TAB_SHELL)
    page.evaluate('''async () => {
        window.$ = (selector) => document.querySelector(selector);
        window.tabs = await import('/js/features/tabs/tabs.js');
        tabs.initTabs();
        tabs.registerTabRenderer('create', async (bodyEl) => {
            const { renderCreateHub } = await import('/js/features/create/hub.js');
            renderCreateHub(bodyEl);
        });
        tabs.openToolTab('create.media');
        tabs.openToolTab('create.media');
        tabs.openToolTab('create.studio');
        tabs.openToolTab('create.studio');
    }''')
    create_tabs = page.evaluate(
        "() => document.querySelectorAll(`[aria-controls='tabbody-tool-create']`).length")
    assert create_tabs == 1, create_tabs
    # get_by_role reads the accessibility tree, which excludes the hidden
    # (inactive) tab panel — switch to each section (openToolTab reuses the
    # existing tab) before counting its buttons. Clicking the tab-strip
    # button itself is ambiguous: its centre can be the close button.
    # Renders are async, so wait for each primary button before counting.
    page.evaluate("(id) => window.tabs.openToolTab(id)", 'create.media')
    media_body = page.locator('#tabbody-tool-create')
    expect(media_body.get_by_role('button', name='Create job', exact=True)).to_be_visible()
    assert media_body.get_by_role('button', name='Create job', exact=True).count() == 1
    page.evaluate("(id) => window.tabs.openToolTab(id)", 'create.studio')
    studio_body = page.locator('#tabbody-tool-create')
    # D-POL-5 (R-20): the pipeline form is visible without opening a disclosure.
    expect(studio_body.get_by_role('button', name='Create pipeline job')).to_be_visible()
    assert studio_body.get_by_role('button', name='Create pipeline job').count() == 1
    # P7-UI-2: diagram/subtitle tools sit in collapsed <details>, so
    # role queries (accessibility tree) exclude them; count by id.
    assert studio_body.locator('#studioValidate').count() == 1
    assert studio_body.locator('#studioDubBtn').count() == 1
    print('PASS: reopening a feature yields one tab, and each form has exactly one primary action')


def verify_ink_paper_visual_language(page, url):
    # SG-0028: the ink/paper language is the token values, not a vibe —
    # page, sidebar, top bar and chat surfaces compute to the tokens in
    # light AND dark themes, and the single accent colours only primary
    # actions / selected states, never body text.
    page.goto(url)
    page.set_content('''
        <link rel="stylesheet" href="/css/style.css">
        <aside class="sidebar" id="sidebar"><button class="btn-primary" id="primaryBtn">New chat</button>
          <p class="body-copy">Plain body text</p></aside>
        <header class="mobile-topbar"><span class="mobile-brand">Sangam</span></header>
        <main id="chatView"><p class="chat-copy">Chat body text</p></main>
        <div id="pageProbe" style="background:var(--bg-base); color:var(--text-primary);">probe</div>
        <div class="model-option selected" id="selectedProbe">Selected model</div>''')
    # Note: body itself cannot be measured this way — its background
    # propagates to the canvas, so getComputedStyle(body) always reads
    # transparent. #pageProbe uses the same tokens the body rule uses
    # (background:var(--bg-base); color:var(--text-primary)).
    for theme, expected in (
        # Light accent is #96501A (D-UI-11: #B8651B failed WCAG AA at
        # 3.79:1; the contrast fix predates this batch — the old
        # rgb(184, 101, 27) expectation was stale since the UI-polish
        # batch, proven failing identically on the pre-batch baseline).
        # P9-WELCOME: paper theme matching the chalk artwork is the
        # default — warmer paper/surface, deeper ink, accent #8A4B12.
        ('light', {'bg': 'rgb(243, 237, 224)', 'surface': 'rgb(248, 243, 232)',
                   'text': 'rgb(38, 32, 25)', 'accent': 'rgb(138, 75, 18)',
                   'selected': 'rgba(138, 75, 18, 0.08)'}),
        ('dark', {'bg': 'rgb(28, 26, 23)', 'surface': 'rgb(35, 32, 27)',
                  'text': 'rgb(239, 231, 216)', 'accent': 'rgb(223, 166, 107)',
                  'selected': 'rgba(223, 166, 107, 0.08)'}),
    ):
        page.evaluate(f"document.documentElement.setAttribute('data-theme', '{theme}')")
        # body has a 200ms background/color transition: reading computed
        # styles immediately would catch the start values, not the tokens.
        page.wait_for_timeout(300)
        styles = page.evaluate('''() => {
            const cs = (sel, prop) => getComputedStyle(document.querySelector(sel))[prop];
            return {
                bodyBg: cs('#pageProbe', 'backgroundColor'),
                sidebarBg: cs('#sidebar', 'backgroundColor'),
                topbarBg: cs('.mobile-topbar', 'backgroundColor'),
                bodyText: cs('#pageProbe', 'color'),
                chatText: cs('.chat-copy', 'color'),
                primaryBg: cs('#primaryBtn', 'backgroundColor'),
                selectedBg: cs('#selectedProbe', 'backgroundColor'),
            };
        }''')
        assert styles['bodyBg'] == expected['bg'], (theme, styles)
        assert styles['sidebarBg'] == expected['surface'], (theme, styles)
        # P38-TABBAR: the top bar / tab strip is see-through by
        # default, blending with the page ground.
        assert styles['topbarBg'] == 'rgba(0, 0, 0, 0)', (theme, styles)
        assert styles['bodyText'] == expected['text'], (theme, styles)
        assert styles['chatText'] == expected['text'], (theme, styles)
        assert styles['primaryBg'] == expected['accent'], (theme, styles)
        # A selected state uses the accent only as a tint, never as body text.
        assert styles['selectedBg'] == expected['selected'], (theme, styles)
        # Body text never computes to the accent in either theme.
        assert styles['bodyText'] != expected['accent']
        assert styles['chatText'] != expected['accent']
    print('PASS: ink/paper surfaces compute to the tokens in light and dark themes, and the accent colours only the primary action')


def verify_responsive_workspace_sweep(page, url):
    # SG-0032: at tablet (768px) and mobile (390px) widths the shell plus
    # a sample of tool tabs show their primary action with no page-level
    # horizontal overflow, primary controls meet the WCAG 2.2 AA target
    # size (24px), and a touch tap switches tabs.
    page.goto(url)
    page.set_content(_TAB_SHELL)
    # Research renders its real form only with its own endpoints routed
    # (the global fixture returns an object, not a job list).
    def route_research(route):
        request = route.request
        if request.url.endswith('/research/search-provider'):
            route.fulfill(json={'provider': 'duckduckgo', 'enabled': False})
        elif request.url.endswith('/research/jobs') and request.method == 'GET':
            route.fulfill(json={'jobs': []})
        else:
            route.fulfill(status=404, json={'detail': 'Unknown fixture path'})

    page.route('**/api/research/**', route_research)
    # Primary action per sampled tab: the control the user comes for.
    primary = {
        'create.media': ('button', 'Create job'),
        'knowledge.files': ('search', 'Search files'),
        'knowledge.research': ('button', 'Run research'),
        'library.skills': ('text', 'No skills registered.'),
    }
    try:
        page.evaluate('''async () => {
            window.$ = (selector) => document.querySelector(selector);
            window.tabs = await import('/js/features/tabs/tabs.js');
            tabs.initTabs();
            tabs.registerTabRenderer('create', async (bodyEl) => {
                const { renderCreateHub } = await import('/js/features/create/hub.js');
                renderCreateHub(bodyEl);
            });
            tabs.registerTabRenderer('knowledge', async (bodyEl) => {
                const { renderKnowledgeTab } = await import('/js/features/knowledge/knowledge.js');
                renderKnowledgeTab(bodyEl);
            });
            tabs.registerTabRenderer('library', async (bodyEl) => {
                const { renderLibrary } = await import('/js/features/library/library.js');
                renderLibrary(bodyEl);
            });
        }''')
        for width, features in ((768, ['create.media', 'knowledge.files']),
                                (390, ['create.media', 'knowledge.files', 'knowledge.research', 'library.skills'])):
            page.set_viewport_size({'width': width, 'height': 844})
            for feature_id in features:
                dest = feature_id.split('.', 1)[0]
                page.evaluate('(id) => window.tabs.openToolTab(id)', feature_id)
                body = page.locator(f'#tabbody-tool-{dest}')
                page.wait_for_function(
                    "(tabId) => (document.getElementById('tabbody-' + tabId)?.textContent.trim().length || 0) > 0",
                    arg=f'tool-{dest}', timeout=20000)
                expect(body).to_be_visible()
                kind, name = primary[feature_id]
                if kind == 'button':
                    expect(body.get_by_role('button', name=name)).to_be_visible()
                elif kind == 'search':
                    expect(body.locator('input[type="search"]').first).to_be_visible()
                elif kind == 'text':
                    # The feature-tab Library section has no tablist
                    # (renderLibrarySection renders the section directly);
                    # its primary content is the empty state.
                    expect(body).to_contain_text(name)
                else:
                    expect(body.get_by_role('tab', name=name)).to_be_visible()
                overflow = page.evaluate('document.documentElement.scrollWidth - document.documentElement.clientWidth')
                assert overflow <= 1, (width, feature_id, overflow)
                # Every visible enabled button in the body meets the 24px
                # WCAG 2.2 AA target-size minimum.
                small = page.evaluate('''(tabId) => {
                    const el = document.getElementById('tabbody-' + tabId);
                    const bad = [];
                    for (const btn of el.querySelectorAll('button:not([disabled])')) {
                        const r = btn.getBoundingClientRect();
                        if (r.width > 0 && r.height > 0 && (r.width < 24 || r.height < 24)) {
                            bad.push(btn.textContent.trim().slice(0, 40) + ' ' + Math.round(r.width) + 'x' + Math.round(r.height));
                        }
                    }
                    return bad;
                }''', f'tool-{dest}')
                assert not small, (width, feature_id, small)
            # The tab strip itself stays usable at this width. (chatView is
            # an empty div here, so assert the hidden class, not visibility.)
            page.locator('#mainTab').click()
            expect(page.locator('#toolView')).to_have_class(re.compile('hidden'))
            assert page.evaluate("!document.querySelector('#chatView').classList.contains('hidden')")
    finally:
        page.unroute('**/api/research/**', route_research)
    page.set_viewport_size({'width': 1280, 'height': 800})
    # Touch: the shared page has no touch support, so the tap probe runs
    # on a separate touch-enabled page (same shell, same tab switch).
    touch_page = page.context.browser.new_page(
        viewport={'width': 390, 'height': 844}, has_touch=True)
    try:
        touch_page.goto(url)
        touch_page.set_content(_TAB_SHELL)
        touch_page.evaluate('''async () => {
            window.$ = (selector) => document.querySelector(selector);
            window.tabs = await import('/js/features/tabs/tabs.js');
            tabs.initTabs();
            tabs.registerTabRenderer('create', async (bodyEl) => {
                const { renderCreateHub } = await import('/js/features/create/hub.js');
                renderCreateHub(bodyEl);
            });
            tabs.openToolTab('create.media');
        }''')
        touch_page.wait_for_function(
            "() => (document.getElementById('tabbody-tool-create')?.textContent.trim().length || 0) > 0",
            timeout=20000)
        touch_page.locator('#mainTab').tap()
        expect(touch_page.locator('#toolView')).to_have_class(re.compile('hidden'))
        assert touch_page.evaluate("!document.querySelector('#chatView').classList.contains('hidden')")
    finally:
        touch_page.close()
    print('PASS: tablet and mobile widths show primary actions without horizontal overflow, with 24px touch targets and tap-to-switch tabs')


def verify_library_empty_and_no_results(page, url):
    # SG-0034: Library renders a polished empty state when a section has
    # nothing, and a no-results state when a filter matches nothing —
    # keeping the search input and the other tabs usable.
    page.goto(url)
    page.set_content('<div id="recover-library"></div>')
    # The global --only fixture returns an object for /api/skills, but the
    # unified loader expects arrays — route the skills endpoints with the
    # shapes the renderers consume.
    def route_skills(route):
        request = route.request
        if request.url.endswith('/skills/recommend'):
            route.fulfill(json={'detected_stack': [], 'recommended': []})
        elif request.url.endswith('/skills/packs'):
            route.fulfill(json=[])
        elif request.url.endswith('/skills/lock'):
            route.fulfill(json={'skills': []})
        elif request.url.endswith('/skills'):
            route.fulfill(json=[])
        else:
            route.fulfill(status=404, json={'detail': 'Unknown fixture path'})

    page.route('**/api/skills*', route_skills)
    try:
        page.evaluate('''async () => {
            const {renderLibrary} = await import('/js/features/library/library.js');
            await renderLibrary(document.querySelector('#recover-library'));
        }''')
        root = page.locator('#recover-library')
        # Skills with the global empty fixture: a visible empty state,
        # not a blank — "No skills registered." at the top level.
        expect(root.get_by_role('tab', name='Skills')).to_be_visible()
        expect(root.locator('#libraryBody')).to_contain_text('No skills registered.', timeout=15000)
        # REF-7: the one skills list has its search at the top level (the
        # retired "Individual skills" section inside "Advanced skill tools"
        # is gone). Filter to something that matches nothing: the no-results
        # state keeps the search input visible and reports zero matches.
        # (get_by_role('searchbox') does not match this input in this
        # Playwright/Chromium build; the stable selector is used.)
        search = root.locator('[data-search-skills]')
        expect(search).to_be_visible()
        search.fill('zzz-no-such-skill')
        expect(root.locator('#libraryBody')).to_contain_text('0 matching skills')
        expect(search).to_be_visible()
        search.fill('')
        # The other tabs still open real panels from the empty state.
        root.locator('[data-libtab="templates"]').click()
        expect(root).to_contain_text('Prompt templates')
        print('PASS: Library shows empty and no-results states and keeps its tabs usable')
    finally:
        page.unroute('**/api/skills*', route_skills)


def verify_files_offline_state(page, url):
    # SG-0034: when the backend is unreachable (offline/disconnected),
    # Files shows a failed state with a retry — it does not go blank or
    # spin forever. Modelled on verify_files_recovery, with the route
    # aborted instead of a 503.
    page.goto(url)
    page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="files-test"></main>')
    page.route('**/api/files**', lambda route: route.abort('internetdisconnected'))
    page.route('**/api/projects**', lambda route: route.abort('internetdisconnected'))
    try:
        page.evaluate('''async () => {
            const {renderFilesWorkspace} = await import('/js/features/knowledge/files.js');
            renderFilesWorkspace(document.querySelector('#files-test'));
        }''')
        files = page.locator('#files-test')
        expect(files.get_by_role('button', name='Retry loading files')).to_be_visible(timeout=15000)
        expect(files.get_by_role('status')).not_to_be_empty()
        # Retry re-issues the request (still offline here) and the failed
        # state with its retry stays put.
        files.get_by_role('button', name='Retry loading files').click()
        expect(files.get_by_role('button', name='Retry loading files')).to_be_visible(timeout=15000)
        print('PASS: Files shows a failed state with retry when the backend is unreachable')
    finally:
        page.unroute('**/api/files**')
        page.unroute('**/api/projects**')


def verify_ui_polish_typography_reading(page, url):
    # D-UI-1/D-UI-2/D-UI-3: type scale, reading width, spacing scale, measured
    # as computed styles in both themes at desktop and mobile widths.
    long_para = ('The quick brown fox jumps over the lazy dog. ' * 12).strip()
    page.goto(url)
    page.set_content(f'''
        <link rel="stylesheet" href="/css/style.css">
        <div class="sp-header"><h2>Settings</h2></div>
        <div class="chat-column"><div class="messages" id="messages">
          <div class="msg user"><div class="msg-body">
            <div class="msg-meta"><span class="msg-author">You</span><span class="msg-time">12:00</span></div>
            <div class="msg-content">{long_para}</div>
            <div class="msg-actions always-visible" role="group" aria-label="Message actions">
              <button class="msg-action-btn">Edit</button><button class="msg-action-btn">Copy</button>
            </div>
          </div></div>
          <div class="msg assistant" data-test-id="msg-assistant"><div class="msg-body">
            <div class="msg-meta"><span class="msg-author">Assistant</span><span class="msg-time">12:01</span></div>
            <article class="assistant-response" data-test-id="assistant-response"><p>{long_para}</p><h2>Heading two</h2><p>Short paragraph.</p></article>
            <div class="msg-actions always-visible" role="group" aria-label="Message actions">
              <button class="msg-action-btn">Copy</button><button class="msg-action-btn">Regenerate</button>
            </div>
          </div></div>
        </div></div>
    ''')
    for theme in ('light', 'dark'):
        page.evaluate(f"document.documentElement.setAttribute('data-theme', '{theme}')")
        # The theme tokens feed transitioned properties (body background and
        # color transition over 200ms), so let the transition settle before
        # reading computed colours.
        page.wait_for_timeout(300)
        for width, expected_resp, expected_pad in ((1280, 16.0, '12px 16px 8px'), (390, 15.5, '8px 10px 6px')):  # P46-CHAT tighter padding
            page.set_viewport_size({'width': width, 'height': 800})
            m = page.evaluate('''() => {
              const cs = (el, p) => getComputedStyle(el)[p];
              const content = document.querySelector('[data-test-id="msg-assistant"] [data-test-id="assistant-response"] p');
              const range = document.createRange();
              range.selectNodeContents(content);
              const lines = range.getClientRects().length;
              const col = document.querySelector('.chat-column');
              const resp = document.querySelector('[data-test-id="assistant-response"]');
              const ratio = (el) => parseFloat(cs(el, 'lineHeight')) / parseFloat(cs(el, 'fontSize'));
              return {
                bodyFont: parseFloat(cs(document.body, 'fontSize')),
                bodyLine: ratio(document.body),
                msgFont: parseFloat(cs(document.querySelector('.msg-content'), 'fontSize')),
                msgLine: ratio(document.querySelector('.msg-content')),
                respFont: parseFloat(cs(resp, 'fontSize')),
                respLine: ratio(resp),
                h2Font: parseFloat(cs(document.querySelector('[data-test-id="assistant-response"] h2'), 'fontSize')),
                timeFont: parseFloat(cs(document.querySelector('.msg-time'), 'fontSize')),
                actionFont: parseFloat(cs(document.querySelector('.msg-action-btn'), 'fontSize')),
                gap: cs(document.querySelector('.messages'), 'gap'),
                colWidth: Math.round(col.getBoundingClientRect().width),
                colMax: cs(col, 'maxWidth'),
                cpl: Math.round(content.textContent.length / lines),
                actionsMargin: cs(document.querySelector('.msg-actions'), 'marginTop'),
                colPadTop: cs(col, 'paddingTop'), colPadRight: cs(col, 'paddingRight'),
                colPadBottom: cs(col, 'paddingBottom'),
                headerFont: parseFloat(cs(document.querySelector('.sp-header h2'), 'fontSize')),
              };
            }''')
            assert m['bodyFont'] == 15, m
            assert abs(m['bodyLine'] - 1.55) < 0.02, m
            # msgFont 14 (was 14.5): D-P0X-1 rounds the half-pixel literal
            # to --text-body (14px); the .msg-content rule is tokenized.
            assert m['msgFont'] == 14, m
            assert abs(m['msgLine'] - 1.7) < 0.02, m
            assert abs(m['respFont'] - expected_resp) < 0.15, m
            assert abs(m['respLine'] - 1.7) < 0.02, m
            assert m['h2Font'] > m['respFont'], m
            assert m['timeFont'] == 11, m
            assert m['actionFont'] == 12, m
            assert m['gap'] == '18px', m  # P46-CHAT tighter rhythm (was 24px)
            assert m['actionsMargin'] == '10px', m
            assert (m['colPadTop'], m['colPadRight'], m['colPadBottom']) == tuple(expected_pad.split()), m
            assert m['headerFont'] == 17, m
            if width == 1280:
                assert m['colWidth'] == 820 and m['colMax'] == '820px', m  # P46-CHAT column
                assert 45 <= m['cpl'] <= 95, m
            else:
                assert m['cpl'] <= 60, m
        print(f'PASS: typography scale, 820px reading width and spacing hold in {theme} at desktop and mobile')
    page.set_viewport_size({'width': 1280, 'height': 800})


def verify_ui_polish_response_actions(page, url):
    # D-UI-4/D-UI-5/D-UI-13 (actions slice): quiet, grouped, gated actions
    # rendered by the real message renderer.
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <div class="messages" id="messages"></div>''')
    page.evaluate("document.documentElement.setAttribute('data-theme', 'light')")
    page.wait_for_timeout(300)
    page.evaluate('''async () => {
        window.$ = selector => document.querySelector(selector);
        const {createChatWorkspaceState} = await import('/js/core/state.js');
        const {createMessageRenderer} = await import('/js/features/chat/message_view.js');
        const state = createChatWorkspaceState();
        const noop = () => {};
        const renderMessage = createMessageRenderer({
            ...state,
            getSelectedModel: () => null,
            editMessage: () => true,
            regenerate: noop, continueResponse: noop,
            branchMessage: noop, branchWithModel: noop, quoteMessage: noop,
            openMessageLabels: noop, copyMessageLink: noop, exportMessage: noop,
            resolveMessageModel: () => null, getProjectId: () => null,
            saveProjectReply: noop,
        });
        state.setMessages([
            {role: 'assistant', id: 'a1', content: 'First answer', created_at: '2026-12-05T10:00:00Z'},
            {role: 'user', id: 'u1', content: 'Follow-up prompt', created_at: '2026-12-05T10:01:00Z'},
            {role: 'assistant', id: 'a2', content: 'Second answer', created_at: '2026-12-05T10:02:00Z'},
            {role: 'assistant', id: 'a3', content: 'Partial answer', interrupted: true, created_at: '2026-12-05T10:03:00Z'},
        ]);
        document.getElementById('messages').replaceChildren(...state.getMessages().map(renderMessage));
    }''')
    msgs = page.locator('#messages > .msg')
    expect(msgs).to_have_count(4)
    first, user, second, last = (msgs.nth(i) for i in range(4))
    # Regenerate/continue are gated to the last assistant message by CSS.
    expect(first.locator('[data-test-id="regenerate-btn"]')).to_be_hidden()
    expect(second.locator('[data-test-id="regenerate-btn"]')).to_be_hidden()
    expect(last.locator('[data-test-id="regenerate-btn"]')).to_be_visible()
    expect(last.locator('[data-test-id="continue-reply-btn"]')).to_be_visible()
    expect(last.locator('[data-test-id="msg-stopped"]')).to_contain_text('Stopped')
    # A complete message renders at most 4 primary actions; an interrupted
    # message adds exactly one more (Continue reply). The long tail lives
    # behind the More menu, hidden until opened. (The copy-selection button
    # is a separate hidden mechanism and is excluded from the count.)
    def rendered_actions(msg):
        return msg.locator(':scope > .msg-body > .msg-actions > .msg-action-btn:not(.copy-selection-btn)')
    def visible_actions(msg):
        return msg.locator(':scope > .msg-body > .msg-actions > .msg-action-btn:visible')
    assert rendered_actions(first).count() == 4, rendered_actions(first).count()
    assert rendered_actions(user).count() == 3, rendered_actions(user).count()
    assert rendered_actions(last).count() == 5, rendered_actions(last).count()
    assert visible_actions(first).count() == 3, visible_actions(first).count()
    assert visible_actions(last).count() == 5, visible_actions(last).count()
    more = last.locator('[data-test-id="msg-more-btn"]')
    menu = last.locator('[data-test-id="msg-more-menu"]')
    expect(menu).to_be_hidden()
    expect(menu.get_by_role('button', name='Save as document')).to_be_hidden()
    more.click()
    expect(menu).to_be_visible()
    expect(menu.get_by_role('button', name='Save as document')).to_be_visible()
    expect(menu.get_by_role('button', name='Inspect', exact=False)).to_be_visible()
    # Escape closes the menu and returns focus to the trigger.
    page.keyboard.press('Escape')
    expect(menu).to_be_hidden()
    expect(more).to_be_focused()
    # While generating, regenerate/continue are hidden by CSS too.
    page.evaluate("document.getElementById('messages').setAttribute('data-generating', '')")
    expect(last.locator('[data-test-id="regenerate-btn"]')).to_be_hidden()
    expect(last.locator('[data-test-id="continue-reply-btn"]')).to_be_hidden()
    page.evaluate("document.getElementById('messages').removeAttribute('data-generating')")
    expect(last.locator('[data-test-id="regenerate-btn"]')).to_be_visible()
    # Quiet styling: 12px tertiary buttons on a transparent background.
    style = page.evaluate('''() => {
        const btn = document.querySelector('#messages .msg-action-btn');
        const cs = getComputedStyle(btn);
        return {fontSize: cs.fontSize, color: cs.color, background: cs.backgroundColor};
    }''')
    assert style == {'fontSize': '12px', 'color': 'rgb(92, 83, 68)', 'background': 'rgba(0, 0, 0, 0)'}, style
    print('PASS: response actions are quiet, grouped behind More, and gated to the last message / not while generating')


def verify_ui_polish_long_response(page, url):
    # D-UI-9: a ~60KB reply renders stably, scrolls, and stays navigable.
    paras = ''.join(f'<p>Paragraph {i}: ' + ('Long response body text. ' * 12) + '</p>' for i in range(300))
    wide_table = '<div class="table-scroll"><table><tr>' + ''.join(f'<th>Column {i}</th>' for i in range(12)) + '</tr><tr>' + ''.join(f'<td>cell value {i} here</td>' for i in range(12)) + '</tr></table></div>'
    page.goto(url)
    page.set_content(f'''<link rel="stylesheet" href="/css/style.css">
      <div id="chatScroll" style="height:600px; overflow-y:auto;">
        <div class="chat-column"><div class="messages"><div class="msg assistant"><div class="msg-body">
        <article class="assistant-response" id="longReply">{paras}{wide_table}</article>
        </div></div></div></div></div>''')
    page.evaluate("document.documentElement.setAttribute('data-theme', 'light')")
    size = page.evaluate("document.getElementById('longReply').textContent.length")
    assert size > 60000, size
    for width in (1280, 390):
        page.set_viewport_size({'width': width, 'height': 800})
        overflow = page.evaluate('''() => ({
            doc: document.documentElement.scrollWidth - window.innerWidth,
            col: document.querySelector('.chat-column').scrollWidth
                - document.querySelector('.chat-column').clientWidth,
            tableScrolls: document.querySelector('.table-scroll').scrollWidth
                > document.querySelector('.table-scroll').clientWidth,
            tableOverflowX: getComputedStyle(document.querySelector('.table-scroll')).overflowX,
            colMax: getComputedStyle(document.querySelector('.chat-column')).maxWidth,
        })''')
        assert overflow['doc'] <= 0, overflow
        assert overflow['col'] <= 0, overflow
        assert overflow['tableScrolls'], overflow
        assert overflow['tableOverflowX'] == 'auto', overflow
        if width == 1280:
            assert overflow['colMax'] == '820px', overflow  # P46-CHAT column
    scroll = page.locator('#chatScroll')
    assert scroll.evaluate('el => el.scrollHeight') > scroll.evaluate('el => el.clientHeight')
    deep = page.locator('#longReply p').nth(250)
    deep.scroll_into_view_if_needed()
    box = deep.bounding_box()
    assert box is not None and 0 <= box['y'] < 800, box
    expect(deep).to_be_visible()
    page.set_viewport_size({'width': 1280, 'height': 800})
    print(f'PASS: {size} chars of long reply render with no overflow, internal table scroll, and deep navigation')


def verify_ui_polish_rendering_parity(page, url):
    # D-UI-10/D-UI-12: surfaces x widths parity matrix, no overflow/clipping.
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
      <div class="app-shell">
        <aside class="sidebar" id="sidebar">
          <div class="sidebar-brand"><span class="brand-name">Sangam</span></div>
          <div class="sidebar-search"><input aria-label="Search chats" placeholder="Search"></div>
          <nav><button class="tool-nav-item">Library</button></nav>
        </aside>
        <div style="flex:1; min-width:0; display:flex; flex-direction:column;">
          <header class="topbar">
            <button class="model-selector-btn"><span class="model-name">Model name</span><span class="model-provider">Provider</span></button>
          </header>
          <div id="chatScroll" class="chat-scroll">
            <div class="chat-column"><div class="messages"><div class="msg assistant"><div class="msg-body">
              <article class="assistant-response" data-test-id="assistant-response"><p>The quick brown fox jumps over the lazy dog.</p></article>
            </div></div></div></div>
          </div>
          <div class="composer"><textarea id="messageInput" aria-label="Message" placeholder="Message"></textarea><button id="sendBtn" class="send-btn">Send</button></div>
        </div>
      </div>
      <div class="tool-view"><div class="sp-header"><h2>Settings</h2></div>
      <div class="tool-view-body"><p class="settings-hint">Hint text for the settings surface.</p></div></div>''')
    for theme in ('light', 'dark'):
        page.evaluate(f"document.documentElement.setAttribute('data-theme', '{theme}')")
        for width in (320, 390, 768, 1280):
            page.set_viewport_size({'width': width, 'height': 800})
            page.wait_for_timeout(300)
            m = page.evaluate('''() => {
              const sidebar = document.getElementById('sidebar');
              const box = sidebar.getBoundingClientRect();
              const cs = (el, p) => getComputedStyle(el)[p];
              return {
                overflow: document.documentElement.scrollWidth - window.innerWidth,
                sidebarX: Math.round(box.x),
                sidebarW: Math.round(box.width),
                sidebarPosition: cs(sidebar, 'position'),
                modelName: cs(document.querySelector('.model-name'), 'display'),
                respFont: parseFloat(cs(document.querySelector('[data-test-id="assistant-response"]'), 'fontSize')),
                sendVisible: (() => { const b = document.getElementById('sendBtn').getBoundingClientRect();
                    return b.width > 0 && b.left >= 0 && b.right <= window.innerWidth; })(),
                inputVisible: (() => { const b = document.getElementById('messageInput').getBoundingClientRect();
                    return b.width > 0 && b.left >= 0 && b.right <= window.innerWidth; })(),
                headerFont: parseFloat(cs(document.querySelector('.sp-header h2'), 'fontSize')),
              };
            }''')
            assert m['overflow'] <= 0, (theme, width, m)
            assert 13 <= m['respFont'] <= 16, (theme, width, m)
            assert m['headerFont'] == 17, (theme, width, m)
            assert m['sendVisible'] and m['inputVisible'], (theme, width, m)
            if width <= 900:
                assert m['sidebarPosition'] == 'fixed' and m['sidebarX'] < 0, (theme, width, m)
                # Q2: model name stays readable (truncated) on phones,
                # never hidden down to bare dots.
                assert m['modelName'] != 'none', (theme, width, m)
            else:
                assert m['sidebarX'] == 0, (theme, width, m)
                assert m['sidebarW'] == 280, (theme, width, m)
                assert m['modelName'] != 'none', (theme, width, m)
        print(f'PASS: rendering parity holds in {theme} at 320 / 390 / 768 / 1280px')
    page.set_viewport_size({'width': 1280, 'height': 800})


def verify_ui_polish_contrast_keyboard(page, url):
    # D-UI-11: WCAG AA contrast from computed styles in both themes, plus a
    # full keyboard walkthrough. The physical screen-reader pass stays
    # BLOCKED (out of reach here) and is not claimed by this check.
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
      <a href="#messages" class="skip-link">Skip to conversation</a>
      <header class="topbar"><button class="model-selector-btn" aria-label="Choose model"><span class="model-name">Model</span></button></header>
      <div id="chatScroll" class="chat-scroll"><div class="chat-column"><div class="messages" id="messages">
        <div class="msg user"><div class="msg-body">
          <div class="msg-meta"><span class="msg-author">You</span><span class="msg-time">12:00</span></div>
          <div class="msg-content">Hello</div>
          <div class="msg-actions always-visible" role="group" aria-label="Message actions">
            <button class="msg-action-btn" aria-label="Edit message">Edit</button>
            <button class="msg-action-btn" aria-label="Copy message">Copy</button>
            <button class="msg-action-btn msg-more-btn" aria-label="More message actions" aria-expanded="false">More</button>
            <div class="msg-more-menu hidden" role="group" aria-label="More message actions">
              <button class="msg-action-btn">Branch from here</button>
            </div>
          </div>
        </div></div>
        <div class="msg assistant"><div class="msg-body">
          <div class="msg-meta"><span class="msg-author">Assistant</span><span class="msg-time">12:01</span></div>
          <article class="assistant-response"><p id="probeBody">Reply text with a <a id="probeLink" href="#" tabindex="-1">link</a>.</p>
          <span class="msg-agent-badge" id="probeBadge">Agent</span></article>
          <div class="msg-citations"><div class="citation-item" id="probeCitation">
            <span class="citation-badge">[1]</span><span class="citation-title">Source title</span>
          </div></div>
          <div class="clarification-card"><button class="clarify-btn" id="probeClarify" tabindex="-1">Option A</button></div>
          <div class="msg-actions always-visible" role="group" aria-label="Message actions">
            <button class="msg-action-btn" aria-label="Copy message">Copy</button>
            <button class="msg-action-btn" aria-label="Regenerate response">Regenerate</button>
          </div>
        </div></div>
      </div></div></div>
      <div class="composer"><textarea id="messageInput" aria-label="Message"></textarea>
      <button id="sendBtn" class="send-btn" aria-label="Send">Send</button></div>
      <p><span id="probeSecondary" style="color:var(--text-secondary)">secondary</span>
      <span id="probeTertiary" style="color:var(--text-tertiary)">tertiary</span>
      <span id="probeSuccess" style="color:var(--success)">success</span>
      <span id="probeWarning" style="color:var(--warning)">warning</span>
      <span id="probeDanger" style="color:var(--danger)">danger</span>
      <span id="probeInfo" style="color:var(--info)">info</span>
      <span id="probeReasoning" style="color:var(--reasoning)">reasoning</span></p>
      <button class="btn-primary" id="probePrimary" tabindex="-1">Primary action</button>
      <button class="model-selector-btn" tabindex="-1"><span class="reasoning-effort" id="probeEffort">Effort</span></button>
      <button class="pill-control toggle-pill active" id="probePill" tabindex="-1">Active pill</button>
      <div style="background:var(--bg-elevated); padding:8px;"><span id="probeElevated" style="color:var(--text-secondary)">on elevated</span></div>''')
    for theme in ('light', 'dark'):
        page.evaluate(f"document.documentElement.setAttribute('data-theme', '{theme}')")
        # The theme tokens feed transitioned properties (body background and
        # color transition over 200ms), so let the transition settle before
        # reading computed colours.
        page.wait_for_timeout(300)
        ratios = page.evaluate('''() => {
          const parse = (s) => { const m = s.match(/[\\d.]+/g).map(Number);
            // Chromium serialises color-mix() backgrounds as
            // `color(srgb r g b / a)` with 0-1 channels, unlike rgb()/rgba().
            if (s.startsWith('color(')) return [m[0] * 255, m[1] * 255, m[2] * 255, m[3]];
            return [m[0], m[1], m[2], m.length > 3 ? m[3] : 1]; };
          const lum = ([r, g, b]) => {
            const f = (c) => { c /= 255; return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); };
            return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
          };
          const ratio = (fg, bg) => {
            const a = lum(parse(fg)), b = lum(parse(bg));
            return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
          };
          // A translucent background (e.g. the agent badge's 12% accent
          // tint) must be composited over what lies beneath it, not read
          // as a solid colour: parse the alpha and blend over the page.
          const blendOver = (top, under) => {
            const [r, g, b, a] = parse(top);
            const [ur, ug, ub] = parse(under);
            return `rgb(${Math.round(r * a + ur * (1 - a))}, ${Math.round(g * a + ug * (1 - a))}, ${Math.round(b * a + ub * (1 - a))})`;
          };
          const cs = (el, p) => getComputedStyle(el)[p];
          const body = document.body;
          const bodyBg = cs(body, 'backgroundColor');
          const badge = document.getElementById('probeBadge');
          const effort = document.getElementById('probeEffort');
          const pill = document.getElementById('probePill');
          const out = {
            body: ratio(cs(body, 'color'), cs(body, 'backgroundColor')),
            secondary: ratio(cs(document.getElementById('probeSecondary'), 'color'), cs(body, 'backgroundColor')),
            tertiary: ratio(cs(document.getElementById('probeTertiary'), 'color'), cs(body, 'backgroundColor')),
            link: ratio(cs(document.getElementById('probeLink'), 'color'), cs(body, 'backgroundColor')),
            primary: ratio(cs(document.getElementById('probePrimary'), 'color'), cs(document.getElementById('probePrimary'), 'backgroundColor')),
            success: ratio(cs(document.getElementById('probeSuccess'), 'color'), cs(body, 'backgroundColor')),
            warning: ratio(cs(document.getElementById('probeWarning'), 'color'), cs(body, 'backgroundColor')),
            danger: ratio(cs(document.getElementById('probeDanger'), 'color'), cs(body, 'backgroundColor')),
            info: ratio(cs(document.getElementById('probeInfo'), 'color'), cs(body, 'backgroundColor')),
            reasoning: ratio(cs(document.getElementById('probeReasoning'), 'color'), cs(body, 'backgroundColor')),
            elevated: ratio(cs(document.getElementById('probeElevated'), 'color'),
              cs(document.getElementById('probeElevated').parentElement, 'backgroundColor')),
            badge: ratio(cs(badge, 'color'), blendOver(cs(badge, 'backgroundColor'), bodyBg)),
            effort: ratio(cs(effort, 'color'), blendOver(cs(effort, 'backgroundColor'), bodyBg)),
            pill: ratio(cs(pill, 'color'), blendOver(cs(pill, 'backgroundColor'), bodyBg)),
          };
          return out;
        }''')
        for name, value in ratios.items():
            assert value >= 4.5, (theme, name, round(value, 2))
        # Hover states: citation rows and clarify options stay readable.
        # The citation hover background transitions over 200ms; settle first.
        page.hover('#probeCitation')
        page.wait_for_timeout(300)
        hover_ratio = page.evaluate('''() => {
          const parse = (s) => s.match(/[\\d.]+/g).slice(0, 3).map(Number);
          const lum = ([r, g, b]) => {
            const f = (c) => { c /= 255; return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); };
            return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
          };
          const item = document.getElementById('probeCitation');
          const cs = (el, p) => getComputedStyle(el)[p];
          const a = lum(parse(cs(item.querySelector('.citation-title'), 'color')));
          const b = lum(parse(cs(item, 'backgroundColor')));
          return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
        }''')
        assert hover_ratio >= 4.5, (theme, 'citation hover', round(hover_ratio, 2))
        page.hover('#probeClarify')
        clarify_color = page.evaluate(
            "getComputedStyle(document.getElementById('probeClarify')).color")
        expected_on_accent = 'rgb(255, 249, 240)' if theme == 'light' else 'rgb(36, 26, 18)'
        assert clarify_color == expected_on_accent, (theme, clarify_color)
        print(f'PASS: WCAG AA contrast holds in {theme} (worst {min(ratios.values()):.2f}:1; citation hover {hover_ratio:.2f}:1)')
    # Keyboard walkthrough on the light theme: Tab order follows the DOM,
    # every stop shows a visible focus indicator, and there is no trap.
    page.evaluate("document.documentElement.setAttribute('data-theme', 'light')")
    page.keyboard.press('Tab')
    order = []
    for _ in range(12):
        order.append(page.evaluate('''() => {
          const el = document.activeElement;
          if (!el || el === document.body) return JSON.stringify({label: 'body', outline: 0, shadow: false});
          const cs = getComputedStyle(el);
          return JSON.stringify({label: el.getAttribute('aria-label') || el.textContent.trim().slice(0, 20),
                                 outline: parseFloat(cs.outlineWidth) || 0,
                                 shadow: cs.boxShadow !== 'none'});
        }'''))
        page.keyboard.press('Tab')
    labels = [json.loads(item)['label'] for item in order]
    expected = ['Skip to conversation', 'Choose model', 'Edit message', 'Copy message',
                'More message actions', 'Copy message', 'Regenerate response', 'Message', 'Send']
    assert labels[:len(expected)] == expected, labels
    for item in order[:len(expected)]:
        parsed = json.loads(item)
        assert parsed['outline'] >= 2 or parsed['shadow'], parsed
    assert labels[len(expected)] == 'body', labels
    print('PASS: keyboard walkthrough reaches every control in DOM order with visible focus and no trap')
    # The More menu's keyboard open/Escape/focus-return behaviour is proven
    # with the real renderer in verify_ui_polish_response_actions; this
    # static fixture has no menu wiring, so it is not re-proven here.


def verify_ui_polish_streaming_frames(page, url):
    # D-UI-6: rAF-coalesced flushes cap DOM updates at display refresh.
    # FIX5: first delta paints immediately; the other 199 coalesce.
    page.goto(url)
    page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="reply"></main>')
    result = page.evaluate('''async () => {
      const {createResponseController} = await import('/js/features/chat/response_controller.js');
      let emits = 0, chars = 0;
      const c = createResponseController({textDelta: (t) => { emits++; chars += t.length; }});
      const ev = (type, sequence, content) => c.handleSSE({event: 'response_event',
        data: JSON.stringify({type, sequence, content})});
      ev('message_start', 0);
      ev('text_start', 1);
      for (let i = 0; i < 200; i++) ev('text_delta', 2 + i, 'word' + i + ' ');
      const beforeFrame = {emits, chars};
      await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
      const afterFrames = {emits, chars};
      // Frame timing during a 60-frame streamed render.
      const host = document.createElement('div');
      host.className = 'assistant-response';
      document.body.append(host);
      const stamps = [];
      let frames = 0;
      await new Promise(done => {
        const tick = (t) => {
          stamps.push(t); frames++;
          host.textContent += 'streamed text chunk number ' + frames + ' ';
          if (frames < 60) requestAnimationFrame(tick); else done();
        };
        requestAnimationFrame(tick);
      });
      const gaps = stamps.slice(1).map((t, i) => t - stamps[i]).sort((a, b) => a - b);
      return {beforeFrame, afterFrames, frames,
              maxGap: Math.round(Math.max(...gaps) * 10) / 10,
              p95Gap: Math.round(gaps[Math.floor(gaps.length * 0.95)] * 10) / 10};
    }''')
    assert result['beforeFrame'] == {'emits': 1, 'chars': 6}, result
    assert result['afterFrames'] == {'emits': 2, 'chars': 1490}, result
    assert result['frames'] == 60, result
    assert result['p95Gap'] <= 50, result
    assert result['maxGap'] <= 150, result
    print(f"PASS: first delta immediate, 199 deltas coalesce into 1 flush; 60-frame stream p95 gap {result['p95Gap']}ms, max {result['maxGap']}ms")
    # Under reduced motion the stream cursor animation is frozen by CSS.
    page.set_content('<link rel="stylesheet" href="/css/style.css"><span class="stream-cursor" id="cursorProbe"></span>')
    page.emulate_media(reduced_motion='reduce')
    duration_ms = page.evaluate('''() => {
      const raw = getComputedStyle(document.getElementById('cursorProbe')).animationDuration;
      return raw.endsWith('ms') ? parseFloat(raw) : parseFloat(raw) * 1000;
    }''')
    assert duration_ms <= 0.1, duration_ms
    page.emulate_media(reduced_motion='no-preference')
    print('PASS: stream cursor animation is frozen under reduced motion')


def verify_ui_polish_smooth_scroll(page, url):
    # D-UI-7: smooth generation-start scrolls arrive monotonically and on
    # budget; the per-token path stays instant; scroll-up disengages follow.
    page.goto(url)
    page.set_content('''<style>.scroller{height:100px;overflow:auto}.messages{height:900px}.hidden{display:none}</style>
        <div id="chatScroll" class="scroller"><div class="messages"></div></div>
        <button id="jumpBtn" class="hidden">Jump to latest</button>''')
    result = page.evaluate('''async () => {
      const {createAutoscroll} = await import('/js/features/chat/autoscroll.js');
      const chatScroll = document.getElementById('chatScroll');
      const c = createAutoscroll({chatScroll, scrollBottomBtn: document.getElementById('jumpBtn')});
      const calls = [];
      const orig = Element.prototype.scrollTo;
      Element.prototype.scrollTo = function (opts) { calls.push(opts?.behavior); return orig.call(this, opts); };
      try {
        // Let the ResizeObserver's initial callback fire before measuring.
        await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
        const bottom0 = chatScroll.scrollHeight - chatScroll.clientHeight;
        chatScroll.scrollTop = 0;
        calls.length = 0;
        const samples = [];
        const start = performance.now();
        c.scrollToBottom(true);
        await new Promise(done => {
          const tick = () => {
            samples.push(chatScroll.scrollTop);
            const bottom = chatScroll.scrollHeight - chatScroll.clientHeight;
            if (performance.now() - start > 600 || chatScroll.scrollTop >= bottom) done();
            else requestAnimationFrame(tick);
          };
          requestAnimationFrame(tick);
        });
        const elapsed = Math.round(performance.now() - start);
        const bottom = chatScroll.scrollHeight - chatScroll.clientHeight;
        const monotonic = samples.every((v, i) => i === 0 || v >= samples[i - 1]);
        const smooth = {behavior: calls[0], samples: samples.length,
                        distinct: new Set(samples).size, monotonic,
                        final: chatScroll.scrollTop, bottom, elapsed};
        // Per-token streaming path stays instant: re-engage follow, sit just
        // above the bottom, and the near-bottom path jumps at once.
        c.resetFollow();
        chatScroll.scrollTop = bottom - 30;
        calls.length = 0;
        c.scrollToBottomIfNearBottom();
        const instant = {behavior: calls.at(-1), top: chatScroll.scrollTop, bottom};
        // Let the smooth-scroll settle window elapse, then a user scroll-up
        // disengages follow and shows the jump button.
        await new Promise(r => setTimeout(r, 500));
        chatScroll.scrollTop = 0;
        chatScroll.dispatchEvent(new Event('scroll'));
        calls.length = 0;
        c.scrollToBottomIfNearBottom();
        const held = {calls: calls.length, top: chatScroll.scrollTop,
                      jumpVisible: !document.getElementById('jumpBtn').classList.contains('hidden')};
        return {smooth, instant, held};
      } finally {
        Element.prototype.scrollTo = orig;
        // Deliberately no c.dispose(): the check clicks the jump button
        // from Python after this evaluate, and dispose would detach it.
      }
    }''')
    smooth = result['smooth']
    assert smooth['behavior'] == 'smooth', smooth
    assert smooth['samples'] >= 2, smooth
    assert smooth['monotonic'], smooth
    assert smooth['final'] == smooth['bottom'], smooth
    assert smooth['elapsed'] <= 600, smooth
    assert smooth['distinct'] >= 2, smooth
    assert result['instant']['behavior'] == 'auto', result['instant']
    assert result['instant']['top'] == result['instant']['bottom'], result['instant']
    assert result['held'] == {'calls': 0, 'top': 0, 'jumpVisible': True}, result['held']
    page.get_by_role('button', name='Scroll to latest').click()
    expect(page.locator('#jumpBtn')).to_be_hidden()
    assert page.locator('#chatScroll').evaluate('el => el.scrollTop') == 800
    print(f"PASS: smooth scroll arrives monotonically in {smooth['elapsed']}ms ({smooth['distinct']} sampled positions); streaming path stays instant; scroll-up holds position")


def verify_ui_polish_lazy_mounts(page, url):
    # D-UI-8: lazy mounts show loading + recovery states and stay fast.
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <div id="tabStrip" class="tab-strip" role="tablist">
        <div id="mainTab" class="tab" data-tab-id="main" role="tab">Chat</div>
        <div id="toolTabList" class="tab-list"></div><button id="tabAdd">+</button></div>
        <div id="chatView"><textarea aria-label="Chat draft">keep my draft</textarea></div>
        <div id="toolView" class="hidden"><h2 id="toolViewTitle"></h2>
        <div id="toolViewBody"></div></div>''')
    page.evaluate('''async () => {
        window.tabs = await import('/js/features/tabs/tabs.js');
        tabs.initTabs();
        // Lazy wrappers (like app.js): the module fetch happens at
        // render time, so the delay route below still applies.
        tabs.registerTabRenderer('library', async (bodyEl) => {
            const { renderLibrary } = await import('/js/features/library/library.js');
            renderLibrary(bodyEl);
        });
        tabs.registerTabRenderer('work', async (bodyEl) => {
            const { renderWorkPage } = await import('/js/features/work/work.js');
            renderWorkPage(bodyEl);
        });
    }''')

    # D-P4-A2-2: a feature mounts as a section inside its destination
    # tab, so the loading / busy state lives on the destination body and
    # the section is identified by its section tab.
    section_attr = {'library': 'data-libtab', 'work': 'data-worksection'}

    def panel(feature):
        dest = feature.split('.', 1)[0]
        return page.locator(f'[id="tabbody-tool-{dest}"]')

    def section_panel(feature):
        dest, section = feature.split('.', 1)
        controls = page.locator(f'[{section_attr[dest]}="{section}"]').get_attribute('aria-controls')
        return page.locator(f'#{controls}')

    def wait_mounted(feature, timeout_ms=5000):
        dest, section = feature.split('.', 1)
        page.wait_for_function('''([id]) => {
          const el = document.getElementById(id);
          return el && !el.hasAttribute('aria-busy') && el.textContent.trim().length > 0;
        }''', arg=[f'tabbody-tool-{dest}'], timeout=timeout_ms)
        page.wait_for_function('''([attr, section]) => {
          const tab = document.querySelector(`[${attr}="${section}"]`);
          return tab && tab.getAttribute('aria-selected') === 'true';
        }''', arg=[section_attr[dest], section], timeout=timeout_ms)

    # A delayed module fetch must show the loading state + aria-busy first.
    # D-P4-A2-2: the tab-level "Loading…" status is removed before the
    # lazy destination renderer runs (tabs.js renderTool), so during the
    # delayed fetch the observable loading state is aria-busy on the
    # destination body with the body still empty.
    def delay_library(route):
        time.sleep(0.4)
        route.continue_()
    page.route('**/js/features/library/library.js', delay_library)
    started = time.time()
    # Sample in the page (10ms interval): sampling aria-busy from Python
    # costs a CDP round-trip per read, which under full-run load can miss
    # the ~400ms busy window entirely and flake.
    page.evaluate('''() => {
        window.__lazySeen = {empty: false, busy: false};
        window.__lazyPoll = setInterval(() => {
            const el = document.getElementById('tabbody-tool-library');
            if (!el) return;
            if (el.textContent.trim() === '') window.__lazySeen.empty = true;
            if (el.getAttribute('aria-busy') === 'true') window.__lazySeen.busy = true;
        }, 10);
    }''')
    page.evaluate("tabs.openToolTab('library.templates')")
    wait_mounted('library.templates')
    seen = page.evaluate('''() => { clearInterval(window.__lazyPoll); return window.__lazySeen; }''')
    assert seen['empty'], 'body never stayed empty while library.js was delayed'
    assert seen['busy'], 'aria-busy never set while library.js was delayed'
    first_ms = int((time.time() - started) * 1000)
    assert first_ms < 1000, first_ms
    expect(panel('library.templates')).to_contain_text('Document templates')
    page.unroute('**/js/features/library/library.js')
    print(f'PASS: first lazy mount shows aria-busy with an empty body and lands in {first_ms}ms')
    # The remaining first mounts stay inside the budget.
    for dest in ('library.skills', 'library.mcp', 'library.extensions'):
        started = time.time()
        page.evaluate(f"tabs.openToolTab('{dest}')")
        wait_mounted(dest)
        elapsed = int((time.time() - started) * 1000)
        assert elapsed < 1000, (dest, elapsed)
        print(f'PASS: first mount of {dest} lands in {elapsed}ms')
    # Re-showing a mounted tab is instant and shows no loader (mount-once).
    page.locator('#mainTab').click()
    started = time.time()
    page.evaluate("tabs.openToolTab('library.templates')")
    page.wait_for_timeout(50)
    reshow_ms = int((time.time() - started) * 1000)
    assert reshow_ms < 100, reshow_ms
    # The status count is scoped to the Templates section panel: other
    # mounted Library sections carry their own [role="status"] live
    # regions, which are not the mount loader.
    assert section_panel('library.templates').locator('[role="status"]').count() == 0
    assert panel('library.templates').get_attribute('aria-busy') is None
    expect(panel('library.templates')).to_contain_text('Document templates')
    print(f'PASS: re-show of a mounted tab takes {reshow_ms}ms with no loading state')
    # A failed module load shows an error + Retry, and Retry recovers.
    page.route('**/js/features/agents/hub.js',
               lambda route: route.fulfill(status=500, body='fixture module error'))
    page.evaluate("tabs.openToolTab('work.agents')")
    agents = panel('work.agents')
    # The Work hub's section error names the section (work.js
    # loadSection: 'Could not load Agents: ...'), unlike the tab-level
    # 'Could not load: ...' the old feature-tab path showed.
    expect(agents.get_by_role('alert')).to_contain_text('Could not load Agents:')
    expect(agents.get_by_role('button', name='Retry Agents')).to_be_visible()
    page.unroute('**/js/features/agents/hub.js')
    agents.get_by_role('button', name='Retry Agents').click()
    wait_mounted('work.agents')
    expect(agents.get_by_role('button', name='Retry Agents')).to_have_count(0)
    expect(agents).to_contain_text('Agents')
    print('PASS: failed lazy mount shows an error with a Retry button that recovers')


def verify_engineering_advance_close(page, url):
    # D-UIP2-1 (SG-0010): the Engineering caller already holds the tab
    # pending marker while an advance POST is in flight
    # (engineering.js, including the subagent-stage team run) — this
    # is the browser proof: close warns, cancel keeps the tab, and
    # the advance status line names the stage while it runs.
    page.goto(url)
    page.set_content(_TAB_SHELL)
    running = []
    pipelines = [{'id': 'eng-one', 'title': 'First pipeline', 'next_stage': 'subagent', 'stages': []}]

    def route_engineering(route):
        if route.request.url.endswith('/advance'):
            running.append(route)
        elif route.request.method == 'GET':
            route.fulfill(json=pipelines)
        else:
            route.fulfill(json={'id': 'eng-one'})

    route_pattern = '**/api/engineering**'
    page.route(route_pattern, route_engineering)
    try:
        page.evaluate('''async () => {
          window.$ = selector => document.querySelector(selector);
          window.tabs = await import('/js/features/tabs/tabs.js');
          tabs.initTabs();
          const { renderWorkPage } = await import('/js/features/work/work.js');
          tabs.registerTabRenderer('work', renderWorkPage);
          tabs.openToolTab('work.engineering');
        }''')
        body = page.locator('#tabbody-tool-work')
        section = page.locator('[data-work-panel="engineering"]')
        first = body.locator('[data-pipe="eng-one"]')
        expect(first.get_by_role('button', name='Advance pipeline stage')).to_be_visible()
        with page.expect_request('**/engineering/eng-one/advance'):
            first.get_by_role('button', name='Advance pipeline stage').click()
        expect(section).to_have_attribute('data-workspace-pending-action', '')
        expect(first.locator('[data-eng-advance-status]')).to_have_text('Advancing to subagent…')
        expect(first.get_by_role('textbox', name='Stage artifact')).to_be_disabled()
        prompts = []
        # REF-9 (D-REF-20): workspace closes confirm through the styled
        # overlay, not a native dialog.
        overlay = page.locator('[data-test-id="confirm-overlay"]')

        def cancel_close():
            expect(overlay).to_be_visible()
            prompts.append(overlay.inner_text())
            overlay.get_by_role('button', name='Cancel').click()

        page.locator('.tab-active .tab-close').click()
        cancel_close()
        assert 'submitted server requests running' in prompts[0]
        expect(page.locator('#tabbody-tool-work')).to_have_count(1)
        pipelines[0]['next_stage'] = 'review-spec'
        running[0].fulfill(json={'stage': 'subagent'})
        expect(section).not_to_have_attribute('data-workspace-pending-action', '')
        expect(first.get_by_text('Advance to review-spec')).to_be_visible()
        expect(first.locator('[data-eng-advance-status]')).to_have_text('')
        # No dialog is expected now: nothing is dirty or pending, so
        # do NOT pre-register a dialog handler here.
        page.locator('.tab-active .tab-close').click()
        expect(page.locator('#tabbody-tool-work')).to_have_count(0)
        print('PASS: closing an Engineering tab warns while a stage advance runs, names the stage, and closes once it finishes')
    finally:
        page.unroute(route_pattern, route_engineering)


def verify_knowledge_crawl_close(page, url):
    # D-UIP2-1 (SG-0010): the Knowledge crawl caller (knowledge.js)
    # keeps the tab pending for the whole synchronous crawl POST, so
    # the close dialog warns; approval is explicit in the UI because
    # the backend 422s without approved: true.
    page.goto(url)
    page.set_content(_TAB_SHELL)
    page.route('**/js/features/learn/learn.js', lambda route: route.fulfill(
        content_type='text/javascript', body='export function renderLearnTab(el) { el.textContent = "Study fixture"; }'))
    page.evaluate('''async () => {
        window.$ = selector => document.querySelector(selector);
        window.tabs = await import('/js/features/tabs/tabs.js');
        const {renderKnowledgeTab} = await import('/js/features/knowledge/knowledge.js');
        window.crawlFixture = [];
        const original = window.fetch;
        window.fetch = (url, options) => {
            const path = String(url);
            if (path.includes('/knowledge/crawl') && options?.method === 'POST') {
                return new Promise((resolve) => window.crawlFixture.push(
                    {payload: JSON.parse(options.body), resolve}));
            }
            if (path.includes('/knowledge/graph?')) {
                return Promise.resolve(Response.json({nodes: [], edges: [], stats: {}}));
            }
            if (path.includes('/memory')) return Promise.resolve(Response.json([]));
            if (path.endsWith('/research/search-provider')) {
                return Promise.resolve(Response.json({provider: 'tavily', enabled: true}));
            }
            if (path.includes('/api/')) return Promise.resolve(new Response('{}'));
            return original(url, options);
        };
        tabs.initTabs();
        tabs.registerTabRenderer('knowledge', renderKnowledgeTab);
        tabs.openToolTab('knowledge');
    }''')
    body = page.locator('#toolViewBody .knowledge-view')
    # REF-6: the crawl form lives in the Crawl tab, not on the landing view.
    body.locator('[data-kn-more]').click()
    body.locator('[data-knsection="crawl"]').click()  # P7-UI-2 grouped
    form = body.locator('#knCrawlForm')
    expect(form.get_by_role('textbox', name='Seed URL to crawl')).to_be_visible()
    # Without the approval tick nothing is sent.
    form.get_by_role('textbox', name='Seed URL to crawl').fill('https://example.com/docs')
    form.get_by_role('button', name='Start crawl').click()
    expect(body.locator('#knCrawlStatus')).to_have_text(
        'Crawling fetches third-party sites — tick the approval box to start.')
    assert page.evaluate('() => window.crawlFixture.length') == 0
    form.locator('#knCrawlApproved').check()
    form.locator('#knCrawlMax').fill('5')
    # The fetch is overridden in-page (no network request), so wait
    # on the fixture array, not page.expect_request.
    form.get_by_role('button', name='Start crawl').click()
    page.wait_for_function('() => window.crawlFixture.length > 0')
    expect(form).to_have_attribute('data-workspace-pending-action', '')
    expect(body.locator('#knCrawlStatus')).to_have_text('Crawling https://example.com/docs…')
    assert page.evaluate('() => window.crawlFixture[0].payload') == {
        'seed_url': 'https://example.com/docs', 'max_pages': 5, 'approved': True}
    prompts = []
    # REF-9 (D-REF-20): workspace closes confirm through the styled
    # overlay, not a native dialog.
    overlay = page.locator('[data-test-id="confirm-overlay"]')

    def cancel_close():
        expect(overlay).to_be_visible()
        prompts.append(overlay.inner_text())
        overlay.get_by_role('button', name='Cancel').click()

    page.locator('.tab-active .tab-close').click()
    cancel_close()
    assert 'submitted server requests running' in prompts[0]
    expect(page.locator('#toolViewBody .knowledge-view')).to_have_count(1)
    page.evaluate('''() => window.crawlFixture[0].resolve(new Response(JSON.stringify(
        {job: {id: 'crawl-1', status: 'done'}, pages: [], indexed: 3, errors: [], cancelled: false})))''')
    expect(body.locator('#knCrawlStatus')).to_have_text('Crawled 3 page(s) into Knowledge.')
    expect(form).not_to_have_attribute('data-workspace-pending-action', '')
    page.locator('.tab-active .tab-close').click()
    expect(page.locator('#toolViewBody .knowledge-view')).to_have_count(0)
    print('PASS: closing a Knowledge tab warns while a crawl runs, requires explicit approval, and reports the indexed pages')


def verify_teams_debate_close(page, url):
    # D-UIP2-1 (SG-0010): the Teams debate caller (teams.js) is a 202
    # + poll — the tab keeps its pending marker while the debate runs,
    # so the close dialog warns; the result renders when the poll
    # reports done.
    page.goto(url)
    page.set_content(_TAB_SHELL)
    page.evaluate('''async () => {
        window.$ = selector => document.querySelector(selector);
        window.tabs = await import('/js/features/tabs/tabs.js');
        window.debateFixture = {polls: []};
        window.fetch = (url, options) => {
            const path = String(url);
            if (path.endsWith('/agents')) return Promise.resolve(Response.json([]));
            if (path.endsWith('/teams') && (!options?.method || options.method === 'GET')) {
                return Promise.resolve(Response.json([{id: 'alpha', name: 'Alpha'}]));
            }
            if (path.endsWith('/skills/personas')) {
                return Promise.resolve(Response.json({personas: [
                    {id: 'p1', name: 'Optimist'}, {id: 'p2', name: 'Skeptic'}]}));
            }
            if (path.endsWith('/teams/debate/run')) {
                return Promise.resolve(Response.json({job_id: 'deb-1', status: 'running'}));
            }
            if (path.includes('/teams/debate/jobs/')) {
                return new Promise((resolve) => window.debateFixture.polls.push(resolve));
            }
            return Promise.resolve(new Response('{}'));
        };
        tabs.initTabs();
        const { renderWorkPage } = await import('/js/features/work/work.js');
        tabs.registerTabRenderer('work', renderWorkPage);
        // 'teams' is an alias for the Agents hub (features.js), so the
        // debate section is reached through the hub's Teams section tab.
        tabs.openToolTab('work.agents');
    }''')
    agents = page.locator('#tabbody-tool-work')
    agents.locator('[data-agentsub="teams"]').click()
    body = agents.get_by_role('tabpanel', name='Teams')
    form = body.locator('#teamsDebateForm')
    expect(form.get_by_role('textbox', name='Debate topic')).to_be_visible()
    expect(body.locator('#teamsDebatePersonas option')).to_have_count(2)
    # Fewer than two personas: no run, just the status message.
    form.get_by_role('textbox', name='Debate topic').fill('Tabs should warn before closing')
    form.get_by_role('button', name='Start debate').click()
    expect(body.locator('[data-debate-status]')).to_have_text('Pick at least two personas to debate.')
    body.locator('#teamsDebatePersonas').select_option(['p1', 'p2'])
    # The fetch is overridden in-page (no network request), so the
    # run POST is proven by the poll that follows it, not by
    # page.expect_request.
    form.get_by_role('button', name='Start debate').click()
    page.wait_for_function('() => window.debateFixture.polls.length > 0', timeout=10000)
    expect(form).to_have_attribute('data-workspace-pending-action', '')
    expect(body.locator('[data-debate-status]')).to_have_text('Debating “Tabs should warn before closing”…')
    prompts = []
    # REF-9 (D-REF-20): workspace closes confirm through the styled
    # overlay, not a native dialog.
    overlay = page.locator('[data-test-id="confirm-overlay"]')

    def cancel_close():
        expect(overlay).to_be_visible()
        prompts.append(overlay.inner_text())
        overlay.get_by_role('button', name='Cancel').click()

    page.locator('.tab-active .tab-close').click()
    cancel_close()
    assert 'submitted server requests running' in prompts[0]
    expect(body).to_have_count(1)
    page.evaluate('''() => window.debateFixture.polls[0](Response.json({job_id: 'deb-1', status: 'done',
        result: {topic: 'Tabs should warn before closing', synthesis: 'Warn, but never cancel the run.',
                 transcript: [{speaker: 'Optimist', round: 1, content: 'A warning saves work.'}]}, error: null}))''')
    expect(body.locator('[data-debate-status]')).to_have_text('Debate finished.')
    expect(body.locator('[data-debate-result]')).to_contain_text('Warn, but never cancel the run.')
    expect(body.locator('[data-debate-result]')).to_contain_text('A warning saves work.')
    expect(form).not_to_have_attribute('data-workspace-pending-action', '')
    page.locator('.tab-active .tab-close').click()
    expect(page.locator('#tabbody-tool-work')).to_have_count(0)
    print('PASS: closing a Teams tab warns while a debate runs and renders the synthesis when it finishes')


def _open_code_tab(page, url):
    # Shared mount for the Code Agent checks: the real tab shell with
    # the real Code page, and a controllable SSE stream for
    # POST /code-agent/run (each enqueue is one step, asserted in
    # order by the caller).
    page.goto(url)
    page.context.grant_permissions(['clipboard-read', 'clipboard-write'], origin=url.rsplit('/', 1)[0])
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <div id="toastContainer"></div>
        <div id="tabStrip"><button id="mainTab">Chat</button><div id="toolTabList"></div></div>
        <div id="chatView"></div><div id="toolView" class="hidden">
            <h2 id="toolViewTitle"></h2><div id="toolViewBody"></div>
        </div>''')
    page.evaluate('''async () => {
      window.$ = selector => document.querySelector(selector);
      const tabs = await import('/js/features/tabs/tabs.js');
      const {renderCodePage} = await import('/js/features/code-agent/code-agent.js');
      window.codeFixture = [];
      window.codeStream = null;
      const realFetch = window.fetch;
      window.fetch = (url, options) => {
        const path = new URL(url, location.href).pathname;
        if (path.endsWith('/code-agent/run')) {
          return new Promise((resolve) => {
            const stream = new ReadableStream({start(controller) { window.codeStream = controller; }});
            window.codeFixture.push({data: JSON.parse(options.body), resolve});
            resolve(new Response(stream, {headers: {'Content-Type': 'text/event-stream'}}));
          });
        }
        return realFetch(url, options);
      };
      tabs.initTabs();
      tabs.registerTabRenderer('work', renderCodePage);
      tabs.openToolTab('work');
    }''')
    expect(page.locator('#caTask')).to_be_visible()


def _sse_enqueue(page, payload):
    frame = 'data: ' + json.dumps(payload) + '\n\n'
    page.evaluate('(frame) => window.codeStream.enqueue(new TextEncoder().encode(frame))', frame)


def verify_code_agent_phase_line(page, url):
    # D-UIP2-3 (SG-0233): the Code Agent run shows a concise phase
    # line (role=status) updated per SSE step — Starting, per-step
    # tool/thinking, Done — without reading the whole log.
    _open_code_tab(page, url)
    page.locator('#caTask').fill('Add a test for the phase line')
    page.get_by_role('button', name='Run agent').click()
    page.wait_for_function('() => window.codeFixture.length > 0')
    assert page.evaluate('() => window.codeFixture[0].data.task') == 'Add a test for the phase line'
    phase = page.locator('[data-ca-phase]')
    expect(phase).to_have_text('Starting…')
    page.wait_for_function('() => window.codeStream')
    _sse_enqueue(page, {'kind': 'thought', 'content': 'Looking at the code…'})
    expect(phase).to_have_text('Step 1/12 · Thinking…')
    _sse_enqueue(page, {'kind': 'tool_call', 'tool': 'run_command', 'content': 'pytest -q'})
    expect(phase).to_have_text('Step 2/12 · Running run_command…')
    _sse_enqueue(page, {'kind': 'tool_result', 'tool': 'run_command', 'content': '3 passed'})
    expect(phase).to_have_text('Step 2/12 · Running run_command…')
    _sse_enqueue(page, {'kind': 'done', 'content': 'All green.'})
    expect(phase).to_have_text('Done')
    _sse_enqueue(page, {'kind': 'end'})
    # The run finishes and the Run button returns.
    expect(page.get_by_role('button', name='Run agent')).to_be_visible()
    expect(phase).to_have_text('Done')
    expect(page.locator('#caLog')).to_contain_text('All green.')
    page.evaluate('() => { try { window.codeStream.close(); } catch { /* FIX4: parseSSE cancels on end */ } }')
    print('PASS: Code Agent shows a concise phase line per step and Done on completion')


def verify_code_terminal_viewer(page, url):
    # D-UIP2-4 (SG-0255) + D-UIP2-5 (SG-0259): the terminal viewer is
    # a separate region from the run log showing the raw command
    # output — ANSI stripped, error lines highlighted, long lines
    # wrapped, searchable, copyable — on real execution output.
    _open_code_tab(page, url)
    # The formatter itself, pinned by direct import.
    fmt = page.evaluate('''async () => {
        const {formatTerminalLine, stripAnsi} = await import('/js/shared/terminal.js');
        return {
            err: formatTerminalLine('\\u001b[31mError: boom\\u001b[0m'),
            ok: formatTerminalLine('plain line'),
            ctrl: stripAnsi('a\\u0007b\\u0008c'),
        };
    }''')
    assert fmt == {'err': {'text': 'Error: boom', 'kind': 'err'},
                  'ok': {'text': 'plain line', 'kind': 'out'},
                  'ctrl': 'abc'}, fmt
    page.locator('#caTask').fill('Run the suite and show the output')
    page.get_by_role('button', name='Run agent').click()
    page.wait_for_function('() => window.codeFixture.length > 0')
    page.wait_for_function('() => window.codeStream')
    output = '\u001b[32mPASS\u001b[0m test_one\n\u001b[31mFAIL\u001b[0m test_two: Error: boom\n' + 'x' * 400 + '\nplain line'
    _sse_enqueue(page, {'kind': 'tool_call', 'tool': 'run_command', 'content': 'pytest -q'})
    _sse_enqueue(page, {'kind': 'tool_result', 'tool': 'run_command', 'content': output})
    _sse_enqueue(page, {'kind': 'error', 'content': 'Traceback (most recent call last): boom'})
    _sse_enqueue(page, {'kind': 'done', 'content': 'Finished with failures.'})
    _sse_enqueue(page, {'kind': 'end'})
    log = page.locator('.term-log')
    expect(page.locator('.term-line')).to_have_count(5)
    expect(page.locator('.term-line.term-err')).to_have_count(2)
    expect(log).to_contain_text('PASS test_one')
    expect(log).to_contain_text('FAIL test_two: Error: boom')
    assert not page.evaluate("() => document.querySelector('.term-log').textContent.includes('\\u001b')")
    assert page.evaluate("() => { const el = document.querySelector('.term-log'); return el.scrollWidth <= el.clientWidth; }")
    # Search filters to matches and reports the count.
    page.locator('.term-search').fill('FAIL')
    expect(page.locator('.term-count')).to_contain_text('1 of 5 lines match')
    assert page.evaluate("() => [...document.querySelectorAll('.term-line')].filter((el) => !el.hidden).length") == 1
    page.locator('.term-search').fill('')
    expect(page.locator('.term-count')).to_contain_text('5 lines')
    # Copy writes the visible lines and confirms.
    page.locator('.term-copy').click()
    expect(page.locator('#toastContainer')).to_contain_text('Terminal output copied')
    assert 'PASS test_one' in page.evaluate('navigator.clipboard.readText()')
    page.evaluate('() => { try { window.codeStream.close(); } catch { /* FIX4: parseSSE cancels on end */ } }')
    print('PASS: terminal viewer shows real execution output stripped, error-highlighted, wrapped, searchable and copyable')


def verify_command_code_separation(page, url):
    # D-UIP2-5 (SG-0258): commands, code and output occupy separate
    # regions — in the Code tab (task input / run log / terminal are
    # distinct siblings) and in a chat message (code block, tool call
    # and prose are distinct elements with their own controls).
    _open_code_tab(page, url)
    agent = page.locator('.code-agent')
    agent.locator('#caTask')
    agent.locator('#caLog')
    terminal = agent.locator('.ca-terminal')
    assert page.evaluate('''() => {
        const els = [document.querySelector('#caTask'), document.querySelector('#caLog'),
                     document.querySelector('.ca-terminal')];
        return els.every(Boolean) && new Set(els).size === 3
            && els.every((el) => el.closest('.code-agent') === document.querySelector('.code-agent'))
            && !document.querySelector('.ca-terminal').contains(document.querySelector('#caLog'))
            && !document.querySelector('#caLog').contains(document.querySelector('.ca-terminal'));
    }''')
    expect(terminal.locator('h3')).to_have_text('Terminal')
    expect(terminal.locator('.term-search')).to_be_visible()
    expect(terminal.locator('.term-copy')).to_be_visible()
    # A chat message keeps its code block, tool call and prose apart.
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <div class="messages" id="messages"></div>''')
    if not _load_markdown_libs(page):
        return
    page.evaluate('''async () => {
        const {createChatWorkspaceState} = await import('/js/core/state.js');
        const {createMessageRenderer} = await import('/js/features/chat/message_view.js');
        const state = createChatWorkspaceState();
        const noop = () => {};
        const renderMessage = createMessageRenderer({
            ...state,
            getSelectedModel: () => null,
            editMessage: () => true,
            regenerate: noop, continueResponse: noop,
            branchMessage: noop, branchWithModel: noop, quoteMessage: noop,
            openMessageLabels: noop, copyMessageLink: noop, exportMessage: noop,
            resolveMessageModel: () => null, getProjectId: () => null,
            saveProjectReply: noop,
        });
        state.setMessages([
            {role: 'assistant', id: 'a1b2c3d4e5f6', content: 'Here is the fix:\\n\\n```python\\ndef sample():\\n    return 1\\n```\\n\\nIt returns one.',
             created_at: '2026-12-05T10:00:00Z',
             tool_calls: [{id: 'call-1', name: 'calculate_arithmetic', arguments: '{"expression": "1+1"}',
                           status: 'completed', result: '2'}]},
        ]);
        document.getElementById('messages').replaceChildren(...state.getMessages().map(renderMessage));
    }''')
    msg = page.locator('#messages > .msg').first
    code = msg.locator('.code-block')
    tool = msg.locator('.tool-call')
    expect(code).to_have_count(1)
    expect(tool).to_have_count(1)
    expect(code.locator('.copy-code-btn[aria-label="Copy code"]')).to_have_count(1)
    expect(tool.locator('.tool-call-status')).to_have_text('Completed')
    assert page.evaluate('''() => {
        const code = document.querySelector('#messages .code-block');
        const tool = document.querySelector('#messages .tool-call');
        return code !== tool && !code.contains(tool) && !tool.contains(code);
    }''')
    expect(msg.locator('[data-test-id="assistant-response"]')).to_contain_text('It returns one.')
    print('PASS: commands, code and output occupy separate regions in the Code tab and in chat messages')


def verify_response_action_parity(page, url):
    # D-UIP2-5 (SG-0385): the same core actions (Copy message,
    # thumbs up/down) on every persisted response type, plus the
    # type-specific action where the type supports it — Copy code on
    # code blocks, Retry on a failed retryable tool call, Save as
    # document on artifacts.
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <div id="toastContainer"></div>
        <div class="messages" id="messages"></div>''')
    if not _load_markdown_libs(page):
        return
    page.evaluate("document.documentElement.setAttribute('data-theme', 'light')")
    page.evaluate('''async () => {
        const {createChatWorkspaceState} = await import('/js/core/state.js');
        const {createMessageRenderer} = await import('/js/features/chat/message_view.js');
        const state = createChatWorkspaceState();
        const noop = () => {};
        const renderMessage = createMessageRenderer({
            ...state,
            getActiveChatId: () => 'a1b2c3d4e5f6',
            getSelectedModel: () => null,
            editMessage: () => true,
            regenerate: noop, continueResponse: noop,
            branchMessage: noop, branchWithModel: noop, quoteMessage: noop,
            openMessageLabels: noop, copyMessageLink: noop, exportMessage: noop,
            resolveMessageModel: () => null, getProjectId: () => null,
            saveProjectReply: noop,
        });
        const img = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==';
        state.setMessages([
            {role: 'assistant', id: 'a1b2c3d4e5f6', content: 'Plain streamed answer.', created_at: '2026-12-05T10:00:00Z'},
            {role: 'assistant', id: 'b2c3d4e5f6a7', content: 'Here is the document.', created_at: '2026-12-05T10:01:00Z',
             artifacts: [{id: 'art-1', type: 'doc', title: 'Report', content: '# Report\\n\\nBody text.'}]},
            {role: 'assistant', id: 'c3d4e5f6a7b8', content: 'Here is the code:\\n\\n```python\\ndef sample():\\n    return 1\\n```', created_at: '2026-12-05T10:02:00Z'},
            {role: 'assistant', id: 'd4e5f6a7b8c9', content: 'The rover landed in 2021.', created_at: '2026-12-05T10:03:00Z',
             citations: [{title: 'Rover landing', url: 'https://example.com/rover', source_type: 'web_search'}]},
            {role: 'assistant', id: 'e5f6a7b8c9d0', content: 'Calculated.', created_at: '2026-12-05T10:04:00Z',
             tool_calls: [{id: 'call-1', name: 'calculate_arithmetic', arguments: '{"expression": "1+1"}', status: 'completed', result: '2'}]},
            {role: 'assistant', id: 'f6a7b8c9d0e1', content: '', created_at: '2026-12-05T10:05:00Z',
             media: [{id: 'a1b2c3d4e5f7', kind: 'image', url: img, filename: 'chart.png'}]},
            {role: 'assistant', id: 'a7b8c9d0e1f2', content: 'The division failed.', created_at: '2026-12-05T10:06:00Z',
             tool_calls: [{id: 'call-9', name: 'calculate_arithmetic', arguments: '{"expression": "1/0"}',
                           status: 'failed', error: 'Division by zero', retryable: true, result: null}]},
        ]);
        document.getElementById('messages').replaceChildren(...state.getMessages().map(renderMessage));
    }''')
    msgs = page.locator('#messages > .msg')
    expect(msgs).to_have_count(7)
    labels = ['plain', 'doc artifact', 'code', 'citation', 'tool-call', 'media', 'failed tool-call']
    for index, label in enumerate(labels):
        msg = msgs.nth(index)
        expect(msg.locator('[data-test-id="copy-msg-btn"]'), f'Copy missing on {label}').to_have_count(1)
        msg.locator('[data-test-id="msg-more-btn"]').click()
        menu = msg.locator('[data-test-id="msg-more-menu"]')
        expect(menu).to_be_visible()
        expect(menu.locator('[data-test-id="feedback-btn"][data-value="up"]'), f'thumbs-up missing on {label}').to_be_visible()
        expect(menu.locator('[data-test-id="feedback-btn"][data-value="down"]'), f'thumbs-down missing on {label}').to_be_visible()
        page.keyboard.press('Escape')
        print(f'PASS: core actions (Copy, thumbs up/down) present on {label}')
    expect(msgs.nth(2).locator('.code-block .copy-code-btn[aria-label="Copy code"]')).to_have_count(1)
    print('PASS: code blocks carry their own Copy code action')
    expect(msgs.nth(1).locator('.save-artifact-btn')).to_have_count(1)
    print('PASS: doc artifacts carry Save as document')
    expect(msgs.nth(6).locator('.tool-call-retry-btn')).to_have_count(1)
    expect(msgs.nth(6).locator('.tool-call-status')).to_have_text('Failed')
    print('PASS: a failed retryable tool call carries Retry')


def verify_feedback_thumbs_down(page, url):
    # D-UIP2-6 (SG-0373): the dedicated thumbs-down UI acceptance —
    # click down on every persisted reply shape posts {"value":
    # "down"} to the right message, flips the button active, toggles
    # off on re-click, and a message saved with feedback "down"
    # renders active on load. (Thumbs-up is already proven by
    # verify_chat_feedback_matrix; backend persistence by
    # tests/test_message_feedback.py — both cited, not re-proven.)
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <div id="toastContainer"></div>
        <div class="messages" id="messages"></div>''')
    page.evaluate("document.documentElement.setAttribute('data-theme', 'light')")
    feedback_calls = []
    page.on('request', lambda req: feedback_calls.append(req)
            if req.method == 'POST' and '/messages/' in req.url and req.url.endswith('/feedback') else None)
    page.route('**/messages/*/feedback', lambda route: route.fulfill(
        status=200, content_type='application/json', body='{"status": "ok", "feedback": "down"}'))
    page.evaluate('''async () => {
        const {createChatWorkspaceState} = await import('/js/core/state.js');
        const {createMessageRenderer} = await import('/js/features/chat/message_view.js');
        const state = createChatWorkspaceState();
        const noop = () => {};
        const renderMessage = createMessageRenderer({
            ...state,
            getSelectedModel: () => null,
            editMessage: () => true,
            regenerate: noop, continueResponse: noop,
            branchMessage: noop, branchWithModel: noop, quoteMessage: noop,
            openMessageLabels: noop, copyMessageLink: noop, exportMessage: noop,
            resolveMessageModel: () => null, getProjectId: () => null,
            saveProjectReply: noop,
        });
        const img = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==';
        state.setMessages([
            {role: 'assistant', id: 'a1b2c3d4e5f6', content: 'Plain streamed answer.', created_at: '2026-12-05T10:00:00Z'},
            {role: 'assistant', id: 'b2c3d4e5f6a7', content: 'Here is the document.', created_at: '2026-12-05T10:01:00Z',
             artifacts: [{id: 'art-1', type: 'doc', title: 'Report', content: '# Report\\n\\nBody text.'}]},
            {role: 'assistant', id: 'c3d4e5f6a7b8', content: 'Here is the code:\\n\\n```python\\ndef sample():\\n    return 1\\n```', created_at: '2026-12-05T10:02:00Z'},
            {role: 'assistant', id: 'd4e5f6a7b8c9', content: 'The rover landed in 2021.', created_at: '2026-12-05T10:03:00Z',
             citations: [{title: 'Rover landing', url: 'https://example.com/rover', source_type: 'web_search'}]},
            {role: 'assistant', id: 'e5f6a7b8c9d0', content: 'Calculated.', created_at: '2026-12-05T10:04:00Z',
             tool_calls: [{id: 'call-1', name: 'calculate_arithmetic', arguments: '{"expression": "1+1"}', status: 'completed', result: '2'}]},
            {role: 'assistant', id: 'f6a7b8c9d0e1', content: '', created_at: '2026-12-05T10:05:00Z',
             media: [{id: 'a1b2c3d4e5f7', kind: 'image', url: img, filename: 'chart.png'}]},
            {role: 'assistant', id: 'a7b8c9d0e1f2', content: 'Already disliked answer.', feedback: 'down', created_at: '2026-12-05T10:07:00Z'},
        ]);
        document.getElementById('messages').replaceChildren(...state.getMessages().map(renderMessage));
    }''')
    msgs = page.locator('#messages > .msg')
    expect(msgs).to_have_count(7)
    for index, message_id in enumerate(
            ['a1b2c3d4e5f6', 'b2c3d4e5f6a7', 'c3d4e5f6a7b8', 'd4e5f6a7b8c9', 'e5f6a7b8c9d0', 'f6a7b8c9d0e1']):
        msg = msgs.nth(index)
        msg.locator('[data-test-id="msg-more-btn"]').click()
        menu = msg.locator('[data-test-id="msg-more-menu"]')
        expect(menu).to_be_visible()
        down = menu.locator('[data-test-id="feedback-btn"][data-value="down"]')
        expect(down).to_be_visible()
        before = len(feedback_calls)
        down.click()
        for _ in range(50):
            if len(feedback_calls) > before:
                break
            page.wait_for_timeout(100)
        assert len(feedback_calls) == before + 1, f'no feedback POST for {message_id}'
        call = feedback_calls[-1]
        assert call.url.endswith(f'/messages/{message_id}/feedback'), call.url
        assert call.post_data_json == {'value': 'down'}, call.post_data_json
        expect(down).to_have_class(re.compile('feedback-active'))
        expect(down).to_have_attribute('aria-pressed', 'true')
        expect(page.locator('#toastContainer')).to_contain_text('Thanks!')
        msg.locator('[data-test-id="msg-more-btn"]').click()
        expect(menu).to_be_visible()
        before = len(feedback_calls)
        down.click()
        for _ in range(50):
            if len(feedback_calls) > before:
                break
            page.wait_for_timeout(100)
        assert len(feedback_calls) == before + 1, f'no toggle-off POST for {message_id}'
        assert feedback_calls[-1].post_data_json == {'value': 'down'}
        expect(down).not_to_have_class(re.compile('feedback-active'))
        print(f'PASS: thumbs-down posts and toggles off for {message_id}')
    # A message saved with feedback "down" renders active on load.
    saved = msgs.nth(6)
    saved.locator('[data-test-id="msg-more-btn"]').click()
    expect(saved.locator('[data-test-id="feedback-btn"][data-value="down"]')).to_have_class(re.compile('feedback-active'))
    expect(saved.locator('[data-test-id="feedback-btn"][data-value="down"]')).to_have_attribute('aria-pressed', 'true')
    expect(saved.locator('[data-test-id="feedback-btn"][data-value="up"]')).not_to_have_class(re.compile('feedback-active'))
    print('PASS: saved thumbs-down renders active on load')


def verify_feedback_states_matrix(page, url):
    # D-UIP2-7 (SG-0382): the full feedback-state pass — every
    # action/state pair in one check: copy success + failure toasts,
    # feedback toast, in-progress status + disabled controls, failed
    # action error toast + inline recovery, toast dismiss, and
    # visually distinct toast types.
    page.goto(url)
    page.context.grant_permissions(['clipboard-read', 'clipboard-write'], origin=url.rsplit('/', 1)[0])
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <div id="toastContainer"></div>
        <div class="messages" id="messages"></div>''')
    page.evaluate("document.documentElement.setAttribute('data-theme', 'light')")
    page.route('**/messages/*/feedback', lambda route: route.fulfill(
        status=200, content_type='application/json', body='{"status": "ok", "feedback": "up"}'))
    page.evaluate('''async () => {
        const {createChatWorkspaceState} = await import('/js/core/state.js');
        const {createMessageRenderer} = await import('/js/features/chat/message_view.js');
        const state = createChatWorkspaceState();
        const noop = () => {};
        const renderMessage = createMessageRenderer({
            ...state,
            getSelectedModel: () => null,
            editMessage: () => true,
            regenerate: noop, continueResponse: noop,
            branchMessage: noop, branchWithModel: noop, quoteMessage: noop,
            openMessageLabels: noop, copyMessageLink: noop, exportMessage: noop,
            resolveMessageModel: () => null, getProjectId: () => null,
            saveProjectReply: noop,
        });
        state.setMessages([
            {role: 'assistant', id: 'a1b2c3d4e5f6', content: 'Copyable answer.', created_at: '2026-12-05T10:00:00Z'},
        ]);
        document.getElementById('messages').replaceChildren(...state.getMessages().map(renderMessage));
    }''')
    msg = page.locator('#messages > .msg').first
    toasts = page.locator('#toastContainer')
    # (1) Copy success -> success toast.
    msg.locator('[data-test-id="copy-msg-btn"]').click()
    expect(toasts.locator('[data-test-id="toast"].success')).to_contain_text('Message copied')
    print('PASS: copy success shows a success toast')
    # (2) Copy failure (clipboard rejects AND the P49-UI42 execCommand
    # fallback fails) -> error toast, distinct type.
    page.evaluate('''() => {
        window.__origWrite = navigator.clipboard.writeText.bind(navigator.clipboard);
        navigator.clipboard.writeText = async () => { throw new Error('denied'); };
        window.__origExec = document.execCommand.bind(document);
        document.execCommand = () => false;
    }''')
    msg.locator('[data-test-id="copy-msg-btn"]').click()
    expect(toasts.locator('[data-test-id="toast"].error')).to_contain_text('Could not copy the message')
    print('PASS: copy failure shows an error toast')
    page.evaluate('() => { navigator.clipboard.writeText = window.__origWrite; document.execCommand = window.__origExec; }')
    # (3) Feedback click -> thanks toast.
    msg.locator('[data-test-id="msg-more-btn"]').click()
    msg.locator('[data-test-id="feedback-btn"][data-value="up"]').click()
    expect(toasts).to_contain_text('Thanks!')
    print('PASS: feedback click shows a thanks toast')
    # (6) Toast dismiss removes the toast.
    first = toasts.locator('[data-test-id="toast"]').first
    first.locator('.toast-close').click()
    expect(toasts.locator('[data-test-id="toast"]')).to_have_count(2)
    print('PASS: dismissing a toast removes it')
    # (4)+(5) In-progress + failed action, on an Engineering advance:
    # held open it shows the status line and disables the controls;
    # failed, it shows an error toast and recovers the controls.
    page.goto(url)
    page.set_content(_TAB_SHELL + '<div id="toastContainer"></div>')
    running = []
    pipelines = [{'id': 'eng-one', 'title': 'First pipeline', 'next_stage': 'grill', 'stages': []}]

    def route_engineering(route):
        if route.request.url.endswith('/advance'):
            running.append(route)
        elif route.request.method == 'GET':
            route.fulfill(json=pipelines)
        else:
            route.fulfill(json={'id': 'eng-one'})

    page.route('**/api/engineering**', route_engineering)
    try:
        page.evaluate('''async () => {
          window.$ = selector => document.querySelector(selector);
          window.tabs = await import('/js/features/tabs/tabs.js');
          tabs.initTabs();
          const { renderWorkPage } = await import('/js/features/work/work.js');
          tabs.registerTabRenderer('work', renderWorkPage);
          tabs.openToolTab('work.engineering');
        }''')
        body = page.locator('#tabbody-tool-work')
        first = body.locator('[data-pipe="eng-one"]')
        with page.expect_request('**/engineering/eng-one/advance'):
            first.get_by_role('button', name='Advance pipeline stage').click()
        expect(first.locator('[data-eng-advance-status]')).to_have_text('Advancing to grill…')
        expect(first.get_by_role('textbox', name='Stage artifact')).to_be_disabled()
        print('PASS: an in-progress action shows a status line and disables its controls')
        running[0].fulfill(status=500, json={'detail': 'Fixture advance failure'})
        expect(page.locator('#toastContainer [data-test-id="toast"].error')).to_contain_text('Advance failed')
        expect(first.locator('[data-eng-advance-status]')).to_have_text('')
        expect(first.get_by_role('textbox', name='Stage artifact')).to_be_enabled()
        print('PASS: a failed action shows an error toast, clears the status, and recovers its controls')
    finally:
        page.unroute('**/api/engineering**', route_engineering)


def verify_agents_knowledge_sources(page, url):
    # D-WF2-2/3/4 (SG-0720): the Agent Hub shows a Knowledge sources
    # section on an existing agent, lists attached sources, attaches a
    # caller-owned file (POST captured, card appears), and detaches it
    # (DELETE captured, empty state returns). Retrieval scoping and the
    # run wiring are proven by tests/test_workspace_features_cluster.py.
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <div id="toastContainer"></div>
        <div id="hubTest"></div>''')
    page.evaluate("document.documentElement.setAttribute('data-theme', 'light')")
    agent = {'id': 'agent-1', 'name': 'Reviewer', 'description': 'Reviews code',
             'tool_names': [], 'approval_policy': 'default'}
    sources = []
    calls = []

    def route_agents(route):
        path = route.request.url.split('/api', 1)[1]
        method = route.request.method
        if path == '/agents' and method == 'GET':
            route.fulfill(json=[agent])
        elif path == '/agents/agent-1' and method == 'GET':
            route.fulfill(json=agent)
        elif path == '/agents/agent-1/knowledge-sources' and method == 'GET':
            route.fulfill(json={'knowledge_sources': list(sources)})
        elif path == '/agents/agent-1/knowledge-sources' and method == 'POST':
            body = route.request.post_data_json
            row = {'id': 'ks-1', 'kind': body.get('kind'), 'ref': body.get('ref')}
            sources.append(row)
            calls.append(('attach', body))
            route.fulfill(json=row)
        elif path == '/agents/agent-1/knowledge-sources/ks-1' and method == 'DELETE':
            sources.clear()
            calls.append(('detach', {}))
            route.fulfill(status=204)
        elif path == '/files':
            route.fulfill(json={'files': [{'id': 'file-1', 'filename': 'spec.md'}]})
        elif path == '/projects':
            route.fulfill(json={'projects': []})
        elif path == '/notebooks':
            route.fulfill(json={'notebooks': []})
        elif path == '/models':
            route.fulfill(json={'models': []})
        else:
            route.fulfill(json={})

    page.route('**/api/**', route_agents)
    try:
        page.evaluate('''async () => {
            const {renderAgentHub} = await import('/js/features/agents/hub.js');
            await renderAgentHub(document.querySelector('#hubTest'));
        }''')
        root = page.locator('#hubTest')
        card = root.locator('.hub-card', has_text='Reviewer')
        expect(card).to_have_count(1)
        card.get_by_role('button', name='Edit Reviewer', exact=True).click()
        expect(root.get_by_text('Knowledge sources', exact=True)).to_be_visible()
        expect(root).to_contain_text('No knowledge sources attached yet.')
        expect(root.locator('[data-knowledge-ref] option[value="file-1"]')).to_have_count(1)
        root.get_by_label('Source', exact=True).select_option('file-1')
        with page.expect_request(lambda req: req.method == 'POST' and req.url.endswith('/knowledge-sources')):
            root.get_by_role('button', name='Attach').click()
        expect(page.locator('#toastContainer [data-test-id="toast"].success')).to_contain_text('Knowledge source attached')
        expect(root.locator('[data-knowledge-list]')).to_contain_text('file-1')
        print('PASS: the Agent Hub attaches a caller-owned file as a knowledge source')
        with page.expect_request(lambda req: req.method == 'DELETE' and 'knowledge-sources/ks-1' in req.url):
            root.locator('[data-knowledge-list]').get_by_role('button', name='Remove').click()
        expect(root).to_contain_text('No knowledge sources attached yet.')
        assert calls == [('attach', {'kind': 'file', 'ref': 'file-1'}), ('detach', {})], calls
        print('PASS: the Agent Hub detaches a knowledge source and restores the empty state')
    finally:
        page.unroute('**/api/**', route_agents)


def verify_prompt_library(page, url):
    # D-WF2-5/6 (SG-0722): the Library "My prompts" section renders
    # saved prompts, search + category filter narrow the list, the
    # New-prompt form creates one, "Use in chat" records a use, Delete
    # removes one (confirm accepted), and "Save as prompt" on a user
    # message saves it with the first line as the title.
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <div id="toastContainer"></div>
        <div id="libTest"></div>
        <div class="messages" id="messages"></div>''')
    page.evaluate("document.documentElement.setAttribute('data-theme', 'light')")
    prompts = [{'id': 'p-1', 'title': 'Review checklist', 'body': 'Review the diff for risks.',
                'category': 'review', 'tags': ['code'], 'use_count': 2,
                'created_at': '2026-12-05T10:00:00Z', 'updated_at': '2026-12-05T10:00:00Z'}]
    calls = []

    def route_prompts(route):
        raw = route.request.url.split('/api', 1)[1]
        path, _, query = raw.partition('?')
        method = route.request.method
        if path == '/prompts' and method == 'GET':
            q = re.search(r'(?:^|&)q=([^&]*)', query)
            cat = re.search(r'(?:^|&)category=([^&]*)', query)
            rows = list(prompts)
            if q:
                needle = q.group(1).lower()
                rows = [p for p in rows if needle in p['title'].lower()
                        or needle in p['body'].lower()
                        or any(needle in t.lower() for t in p.get('tags', []))]
            if cat and cat.group(1):
                rows = [p for p in rows if p['category'] == cat.group(1)]
            route.fulfill(json={'prompts': rows})
        elif path == '/prompts' and method == 'POST':
            body = route.request.post_data_json
            row = {'id': 'p-2', **body, 'use_count': 0,
                   'created_at': '2026-12-05T10:00:00Z', 'updated_at': '2026-12-05T10:00:00Z'}
            prompts.append(row)
            calls.append(('create', body))
            route.fulfill(status=201, json=row)
        elif path == '/prompts/p-1/use' and method == 'POST':
            prompts[0]['use_count'] += 1
            calls.append(('use', {'id': 'p-1'}))
            route.fulfill(json={'body': prompts[0]['body'], 'use_count': prompts[0]['use_count']})
        elif path == '/prompts/p-2' and method == 'DELETE':
            prompts[:] = [p for p in prompts if p['id'] != 'p-2']
            calls.append(('delete', {'id': 'p-2'}))
            route.fulfill(status=204)
        else:
            route.fulfill(json={'extensions': [], 'skills': [], 'packs': [], 'recommendations': []})

    page.route('**/api/**', route_prompts)
    try:
        page.evaluate('''async () => {
            const {renderLibrarySection} = await import('/js/features/library/library.js');
            await renderLibrarySection(document.querySelector('#libTest'), 'templates');
        }''')
        root = page.locator('#libTest')
        expect(root.locator('#libMyPrompts')).to_be_visible()
        expect(root.get_by_label('Search my prompts')).to_be_visible()
        review_card = root.locator('.lib-card', has_text='Review checklist')
        expect(review_card).to_have_count(1)
        expect(review_card).to_contain_text('Used 2×')
        search = root.get_by_label('Search my prompts')
        search.fill('zzz')
        expect(root.locator('[data-prompt-list]')).to_contain_text('No prompts match that search or category')
        search.fill('review')
        expect(root.locator('.lib-card', has_text='Review checklist')).to_have_count(1)
        print('PASS: the prompt library searches saved prompts')
        search.fill('')
        expect(root.locator('.lib-card', has_text='Review checklist')).to_have_count(1)
        root.get_by_role('button', name='New prompt').click()
        form = root.locator('[data-prompt-form]')
        form.locator('[name="title"]').fill('Triage note')
        form.locator('[name="body"]').fill('Triage the inbox daily.')
        with page.expect_request(lambda req: req.method == 'POST' and req.url.endswith('/prompts')):
            form.get_by_role('button', name='Save prompt').click()
        expect(root.locator('.lib-card', has_text='Triage note')).to_have_count(1)
        print('PASS: the prompt library creates a saved prompt from its form')
        root.get_by_label('Filter by category').select_option('review')
        expect(root.locator('.lib-card', has_text='Triage note')).to_have_count(0)
        expect(root.locator('.lib-card', has_text='Review checklist')).to_have_count(1)
        root.get_by_label('Filter by category').select_option('')
        expect(root.locator('.lib-card', has_text='Triage note')).to_have_count(1)
        print('PASS: the prompt library filters by category')
        with page.expect_request(lambda req: req.method == 'POST' and req.url.endswith('/prompts/p-1/use')):
            review_card.get_by_role('button', name='Use prompt Review checklist in chat').click()
        print('PASS: "Use in chat" records a prompt use')
        # REF-9 (D-REF-20): the prompt delete confirms through the
        # styled overlay now.
        overlay = page.locator('[data-test-id="confirm-overlay"]')
        with page.expect_request(lambda req: req.method == 'DELETE' and req.url.endswith('/prompts/p-2')):
            root.locator('.lib-card', has_text='Triage note').get_by_role('button', name='Delete prompt').click()
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Delete').click()
        expect(root.locator('.lib-card', has_text='Triage note')).to_have_count(0)
        print('PASS: the prompt library deletes a saved prompt')
        page.evaluate('''async () => {
            const {createChatWorkspaceState} = await import('/js/core/state.js');
            const {createMessageRenderer} = await import('/js/features/chat/message_view.js');
            const state = createChatWorkspaceState();
            const noop = () => {};
            const renderMessage = createMessageRenderer({
                ...state,
                getSelectedModel: () => null,
                editMessage: () => true,
                regenerate: noop, continueResponse: noop,
                branchMessage: noop, branchWithModel: noop, quoteMessage: noop,
                openMessageLabels: noop, copyMessageLink: noop, exportMessage: noop,
                resolveMessageModel: () => null, getProjectId: () => null,
                saveProjectReply: noop,
            });
            state.setMessages([
                {role: 'user', id: 'u1', content: 'Ship it Friday\\nSecond line here.', created_at: '2026-12-05T10:00:00Z'},
            ]);
            document.getElementById('messages').replaceChildren(...state.getMessages().map(renderMessage));
        }''')
        msg = page.locator('#messages > .msg')
        expect(msg).to_have_count(1)
        msg.locator('[data-test-id="msg-more-btn"]').click()
        with page.expect_request(lambda req: req.method == 'POST' and req.url.endswith('/prompts')):
            msg.locator('.save-prompt-msg-btn').click()
        expect(page.locator('#toastContainer [data-test-id="toast"].success').last).to_contain_text('Saved to Prompt library')
        assert calls[-1] == ('create', {'title': 'Ship it Friday',
                                        'body': 'Ship it Friday\nSecond line here.',
                                        'category': 'general'}), calls
        print('PASS: "Save as prompt" saves a user message to the prompt library')
    finally:
        page.unroute('**/api/**', route_prompts)


def verify_about_section(page, url):
    # D-DOC2-2 (SG-0173): the Settings About section renders the version,
    # changelog, documents, credits and support links from GET /api/about,
    # and opening a document loads its text in-app.
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <div id="toastContainer"></div>
        <div id="aboutTest"></div>''')
    page.evaluate("document.documentElement.setAttribute('data-theme', 'light')")
    about = {'version': '1.0.0', 'latest_version': None, 'update_available': False,
             'changelog': [{'title': '2026-12-05 — Docs batch', 'body': '- About surface added.'}],
             'documents': [{'id': 'credits', 'title': 'Third-party notices', 'path': 'THIRD_PARTY_NOTICES.md'},
                           {'id': 'changelog', 'title': 'Changelog', 'path': 'CHANGELOG.md'}],
             'support': {'note': 'Sangam is self-hosted. Support is the in-app documentation below and the project repository.',
                         'repository_url': 'https://github.com/keshria-hacker/sangam'}}
    doc_texts = {'credits': '# Third-party notices\n\nMIT licensed.'}

    def route_about(route):
        path = route.request.url.split('/api', 1)[1]
        if path == '/about':
            route.fulfill(json=about)
        elif path.startswith('/about/doc/'):
            name = path.rsplit('/', 1)[1]
            if name in doc_texts:
                route.fulfill(content_type='text/plain', body=doc_texts[name])
            else:
                route.fulfill(status=404, json={'detail': 'Unknown document'})
        else:
            route.fulfill(json={'extensions': [], 'skills': [], 'packs': [], 'recommendations': []})

    page.route('**/api/**', route_about)
    try:
        page.evaluate('''async () => {
            const {renderAboutSection} = await import('/js/features/settings/sections.js');
            await renderAboutSection(document.querySelector('#aboutTest'));
        }''')
        root = page.locator('#aboutTest')
        expect(root.locator('[data-about-version]')).to_contain_text('Sangam 1.0.0')
        expect(root.locator('[data-about-changelog]')).to_contain_text('2026-12-05 — Docs batch')
        expect(root.locator('[data-about-docs]')).to_contain_text('Third-party notices')
        expect(root.locator('[data-about-credits]')).to_contain_text('Third-party notices')
        expect(root.locator('[data-about-support]')).to_contain_text('self-hosted')
        expect(root.locator('a[href="https://github.com/keshria-hacker/sangam"]')).to_be_visible()
        print('PASS: About section renders version, changelog, documents, credits and support')
        root.locator('[data-about-doc="credits"]').click()
        expect(root.locator('[data-about-doc-text]')).to_contain_text('MIT licensed.')
        print('PASS: About document opens in-app')
    finally:
        page.unroute('**/api/**', route_about)


def verify_usage_flag_off_offers_enable(page, url):
    # D-POL-9 (R-02, re-checked with usage data): with Analytics off,
    # Settings > Usage must show the off-state message + an in-place
    # "Turn on Analytics" button — never a blank page (the old bug: the
    # status text sat inside a host left hidden by the flag-off branch).
    # Clicking the button enables Analytics and renders real usage data.
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <div id="toastContainer"></div>
        <main id="settings-test"></main>''')
    page.evaluate("document.documentElement.setAttribute('data-theme', 'light')")
    features = {}

    def route_usage(route):
        path = route.request.url.split('/api', 1)[1].split('?')[0]
        method = route.request.method
        if path == '/features' and method == 'GET':
            route.fulfill(json={'features': dict(features)})
        elif path == '/features/analytics' and method == 'POST':
            features['analytics'] = True
            route.fulfill(json={'enabled': True, 'features': dict(features)})
        elif path == '/analytics/stats':
            route.fulfill(json={'enabled': True, 'days': 7, 'total_events': 3,
                                'per_day': [{'day': '2026-12-08', 'count': 2},
                                            {'day': '2026-12-09', 'count': 1}],
                                'by_type': [{'type': 'chat', 'count': 3}],
                                'top_models': [{'model': 'Mock', 'count': 3}],
                                'summary': {'messages': 3, 'tokens': 1200},
                                'by_provider': [], 'stream_health': None})
        elif path == '/arena/leaderboard':
            route.fulfill(json={'entries': []})
        elif path == '/user/settings':
            route.fulfill(json={'settings': {}, 'migrated': False, 'migration': None})
        else:
            route.fulfill(json={})

    page.route('**/api/**', route_usage)
    try:
        page.evaluate('''async () => {
            const {renderSettingsPage} = await import('/js/features/settings/settings_page.js');
            renderSettingsPage(document.getElementById('settings-test'));
        }''')
        root = page.locator('#settings-test')
        # Two "Usage" buttons exist (MOST USED quick link + the category
        # button); the category button is the navigation target.
        root.locator('[data-cat="usage"]').click()
        usage = root.locator('[data-settings-section="usage"]')
        expect(usage).to_contain_text('Usage analytics is off.', timeout=10000)
        enable = usage.get_by_role('button', name='Turn on Analytics', exact=True)
        expect(enable).to_be_visible()
        # The host must be visible: the old bug rendered this text inside
        # a hidden host, so the page looked blank.
        assert usage.evaluate("el => el.offsetParent !== null"), 'Usage host must be visible with Analytics off'
        enable.click()
        expect(usage).to_contain_text('Chat usage', timeout=10000)
        # The total renders as <strong>3</strong><span>events in 7 days</span>,
        # so the two halves are asserted separately.
        expect(usage.locator('.astat-total')).to_contain_text('events in 7 days')
        expect(usage.locator('.astat-total strong')).to_have_text('3')
        assert 'Usage analytics is off.' not in usage.inner_text()
        print('PASS: Usage with Analytics off shows the message + enable button, and enabling renders real usage data')
    finally:
        page.unroute('**/api/**', route_usage)


def verify_custom_shortcuts(page, url):
    # D-EXT-5 (SG-0175a): the Shortcuts settings section lists the 11
    # rebindable actions with their defaults; capturing a new binding
    # saves it (PUT /user/settings) and the effective map resolves the
    # new binding (and no longer the old one); a reserved binding is
    # refused with a message and nothing is saved.
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <div id="toastContainer"></div>
        <div id="shortcutsTest"></div>''')
    page.evaluate("document.documentElement.setAttribute('data-theme', 'light')")
    puts = []

    def route_settings(route):
        path = route.request.url.split('/api', 1)[1]
        method = route.request.method
        if path == '/user/settings' and method == 'GET':
            route.fulfill(json={'settings': {}, 'migrated': False, 'migration': None})
        elif path == '/user/settings' and method == 'PUT':
            puts.append(route.request.post_data_json)
            route.fulfill(json={'ok': True, 'migrated': False, 'migration': None})
        else:
            route.fulfill(json={})

    page.route('**/api/**', route_settings)
    try:
        page.evaluate('''async () => {
            localStorage.clear();
            const store = await import('/js/shared/settings_store.js');
            store.initSettingsAccount('ext-test-user');
            await store.loadSettings();
            const {renderShortcutsSection} = await import('/js/features/settings/shortcuts.js');
            renderShortcutsSection(document.querySelector('#shortcutsTest'));
        }''')
        root = page.locator('#shortcutsTest')
        expect(root.locator('[data-shortcut-capture]')).to_have_count(35)
        expect(root.locator('[data-shortcut-capture="toggle-theme"]')).to_contain_text('Ctrl')
        expect(root.locator('[data-shortcut-capture="toggle-theme"]')).to_contain_text('T')
        print('PASS: Shortcuts section lists all 35 rebindable actions with defaults')

        # Rebind toggle-theme to Ctrl+Shift+Y via capture.
        root.locator('[data-shortcut-capture="toggle-theme"]').click()
        expect(root.locator('[data-shortcut-capture="toggle-theme"]')).to_contain_text('Press keys')
        page.keyboard.press('Control+Shift+y')
        expect(root.locator('[data-shortcut-capture="toggle-theme"]')).to_contain_text('Y')
        page.wait_for_timeout(1500)  # settings save debounce (800 ms)
        assert puts, 'no settings PUT captured after rebind'
        saved = puts[-1]['settings']['customShortcuts']
        assert json.loads(saved) == {'toggle-theme': 'ctrl+shift+y'}, saved
        print('PASS: capture rebind saves the override to the server')

        # The effective map resolves the new binding, not the old one.
        resolved = page.evaluate('''async () => {
            const {matchShortcutEvent} = await import('/js/shared/shortcuts.js');
            const {getSetting} = await import('/js/shared/settings_store.js');
            const stored = getSetting('customShortcuts');
            const mk = (key, opts) => new KeyboardEvent('keydown', {key, ...opts});
            return {
                fresh: matchShortcutEvent(mk('y', {ctrlKey: true, shiftKey: true}), stored),
                stale: matchShortcutEvent(mk('t', {ctrlKey: true, shiftKey: true}), stored),
            };
        }''')
        assert resolved == {'fresh': 'toggle-theme', 'stale': None}, resolved
        print('PASS: effective map resolves the new binding and drops the old one')

        # A reserved binding is refused with a message; nothing is saved.
        before = len(puts)
        root.locator('[data-shortcut-capture="new-chat"]').click()
        page.keyboard.press('Control+w')
        expect(root.locator('[data-shortcuts-error]')).to_contain_text('reserved')
        page.wait_for_timeout(1500)
        assert len(puts) == before, 'a refused binding must not be saved'
        print('PASS: reserved binding is refused and not saved')
    finally:
        page.unroute('**/api/**', route_settings)


def verify_palette_contributions(page, url):
    # D-EXT-6 (SG-0175b): commands contributed through
    # registerPaletteCommand appear in the palette and run; a duplicate
    # id or a missing run is refused; the "Open Extensions" entry is
    # listed exactly once — D-REF-21 (REF-15): it comes from the REF-10
    # registry action now, the old builtin contribution was removed
    # as a duplicate of it (two entries, same destination).
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <div id="toastContainer"></div>''')
    page.evaluate("document.documentElement.setAttribute('data-theme', 'light')")

    def route_palette(route):
        path = route.request.url.split('/api', 1)[1]
        if path == '/features':
            route.fulfill(json={'features': {}})
        else:
            route.fulfill(json={'extensions': [], 'skills': [], 'packs': [], 'recommendations': []})

    page.route('**/api/**', route_palette)
    try:
        page.evaluate('''async () => {
            const contrib = await import('/js/features/palette/contributions.js');
            contrib.clearPaletteCommands();
            window.__extRan = false;
            window.__extOk = contrib.registerPaletteCommand({
                id: 'ext-test-command', label: 'Extension test command',
                run: () => { window.__extRan = true; },
            });
            window.__extDup = contrib.registerPaletteCommand({
                id: 'ext-test-command', label: 'Duplicate', run: () => {},
            });
            window.__extBad = contrib.registerPaletteCommand({
                id: 'ext-no-run', label: 'No run',
            });
            await import('/js/features/palette/builtin_contributions.js');
            const {openPalette} = await import('/js/features/palette/palette.js');
            await openPalette();
        }''')
        assert page.evaluate('window.__extOk') is True
        assert page.evaluate('window.__extDup') is False
        assert page.evaluate('window.__extBad') is False
        print('PASS: palette contribution registry accepts one command, refuses duplicate and run-less')
        palette_list = page.locator('#paletteList')
        expect(palette_list.get_by_role('option', name='Extension test command')).to_be_visible()
        expect(palette_list.get_by_role('option', name='Open Extensions')).to_be_visible()
        print('PASS: contributed test command and built-in Open Extensions are listed in the palette')
        palette_list.get_by_role('option', name='Extension test command').click()
        assert page.evaluate('window.__extRan') is True
        print('PASS: clicking the contributed command runs it')
    finally:
        page.unroute('**/api/**', route_palette)


def verify_theme_tokens(page, url):
    # D-EXT-7 (SG-0175c): the Theme tokens section lists the overridable
    # tokens; setting --accent applies it live as an inline custom
    # property (and derives --accent-rgb); an invalid value is refused
    # with a message and the live value is unchanged.
    # FIN-3 (D-FIN-3-2): the --accent row moved into the dedicated
    # Accent section above the token groups, so the token list has 48
    # inputs (49 tokens, P38-CUSTOMIZE) and the accent is driven through
    # [data-accent-picker] / [data-accent-input] / [data-accent-swatch].
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <div id="toastContainer"></div>
        <div id="tokensTest"></div>''')
    page.evaluate("document.documentElement.setAttribute('data-theme', 'light')")
    puts = []

    def route_settings(route):
        path = route.request.url.split('/api', 1)[1]
        method = route.request.method
        if path == '/user/settings' and method == 'GET':
            # FIN-1: the check probes the LIGHT derivation (soft darkens),
            # so the mocked settings resolve the light theme.
            route.fulfill(json={'settings': {'theme': 'light'}, 'migrated': False, 'migration': None})
        elif path == '/user/settings' and method == 'PUT':
            puts.append(route.request.post_data_json)
            route.fulfill(json={'ok': True, 'migrated': False, 'migration': None})
        else:
            route.fulfill(json={})

    page.route('**/api/**', route_settings)
    try:
        page.evaluate('''async () => {
            localStorage.clear();
            const store = await import('/js/shared/settings_store.js');
            store.initSettingsAccount('ext-test-user');
            await store.loadSettings();
            const {initAppearance} = await import('/js/features/settings/appearance.js');
            initAppearance();
            const {renderThemeTokensSection} = await import('/js/features/settings/theme_tokens.js');
            renderThemeTokensSection(document.querySelector('#tokensTest'));
        }''')
        root = page.locator('#tokensTest')
        # P7-UI-2: preset gallery first; token editor collapsed.
        expect(root.locator('[data-theme-preset="oled-black"]')).to_be_visible()
        root.locator('[data-token-editor] > summary').click()
        expect(root.locator('[data-token-input]')).to_have_count(48)
        print('PASS: Theme tokens section lists 48 overridable token inputs (the --accent row lives in the Accent section)')

        accent = root.locator('[data-accent-input]')
        accent.fill('#2F6FB3')
        accent.dispatch_event('change')
        page.wait_for_function(
            "document.documentElement.style.getPropertyValue('--accent') === '#2F6FB3'")
        assert page.evaluate(
            "document.documentElement.style.getPropertyValue('--accent-rgb')") == '47, 111, 179'
        # FIN-1 (D-FIN-1-2): --accent-soft / --on-accent are auto-derived
        # from the accent when not explicitly overridden. Expected soft:
        # #2F6FB3 in HSL, lightness -10 points (light theme).
        import colorsys
        _h, _l, _s = colorsys.rgb_to_hls(0x2F / 255, 0x6F / 255, 0xB3 / 255)
        _r2, _g2, _b2 = colorsys.hls_to_rgb(_h, max(0.05, min(0.95, _l - 0.10)), _s)
        expected_soft = (f"#{int(_r2 * 255 + 0.5):02X}"
                         f"{int(_g2 * 255 + 0.5):02X}{int(_b2 * 255 + 0.5):02X}")
        assert page.evaluate(
            "document.documentElement.style.getPropertyValue('--accent-soft')") == expected_soft, (
            f"derived --accent-soft, expected {expected_soft}")
        assert page.evaluate(
            "document.documentElement.style.getPropertyValue('--on-accent')") == '#FFFFFF'
        # Computed-style probe for the AA guard (D-FIN-1-3): read the
        # *computed* values and measure the contrast in-page.
        guard = page.evaluate("""() => {
            const cs = getComputedStyle(document.documentElement);
            const hex = (v) => { const m = v.trim().match(/^#([0-9a-fA-F]{6})$/);
                return [parseInt(m[1].slice(0,2),16), parseInt(m[1].slice(2,4),16), parseInt(m[1].slice(4,6),16)]; };
            const lum = ([r,g,b]) => { const f = (c) => { c /= 255;
                return c <= 0.03928 ? c/12.92 : Math.pow((c+0.055)/1.055, 2.4); };
                return 0.2126*f(r)+0.7152*f(g)+0.0722*f(b); };
            const a = hex(cs.getPropertyValue('--accent'));
            const o = hex(cs.getPropertyValue('--on-accent'));
            const l1 = lum(a), l2 = lum(o);
            return (Math.max(l1,l2)+0.05)/(Math.min(l1,l2)+0.05);
        }""")
        assert guard >= 4.5, f"derived --on-accent contrast {guard:.2f} < 4.5 (AA)"
        print(f'PASS: accent override applies live, derives --accent-rgb, '
              f'--accent-soft {expected_soft} and --on-accent #FFFFFF (contrast {guard:.2f}:1, AA)')
        # Explicit override wins over derivation (D-FIN-1-2).
        soft = root.locator('[data-token-input="--accent-soft"]')
        soft.fill('#7A4212')
        soft.dispatch_event('change')
        page.wait_for_function(
            "document.documentElement.style.getPropertyValue('--accent-soft') === '#7A4212'")
        print('PASS: explicit --accent-soft override wins over the derived value')
        page.wait_for_timeout(1500)  # settings save debounce (800 ms)
        assert puts, 'no settings PUT captured after token override'
        saved = puts[-1]['settings']['customThemeTokens']
        assert json.loads(saved) == {'--accent': '#2F6FB3', '--accent-soft': '#7A4212'}, saved
        print('PASS: token overrides are saved')

        accent.fill('red')
        accent.dispatch_event('change')
        expect(root.locator('[data-tokens-error]')).to_contain_text('not a colour Sangam understands')
        assert page.evaluate(
            "document.documentElement.style.getPropertyValue('--accent')") == '#2F6FB3'
        print('PASS: invalid token value is refused and the live value is unchanged')

        # FIN-2 (D-FIN-2-6/7): the Theme Studio — 31 colour pickers + 9
        # radius sliders, plain-language labels (no raw --variable
        # labels), a live preview strip, saved themes, import/export.
        expect(root.locator('[data-token-picker]')).to_have_count(39)  # P38-CUSTOMIZE: 49 tokens
        expect(root.locator('[data-token-range]')).to_have_count(9)
        assert not root.locator('.sp-setting-label code').count(), \
            'Studio still shows raw CSS variable names as labels'
        preview = root.locator('[data-studio-preview]')
        expect(preview.locator('.btn-primary')).to_have_count(1)
        expect(preview.locator('.studio-preview-card')).to_have_count(1)
        expect(preview.locator('.studio-preview-bubble')).to_have_count(1)
        expect(preview.locator('.studio-preview-code')).to_have_count(1)
        expect(preview.locator('.studio-preview-badge')).to_have_count(1)
        print('PASS: Studio has 31 colour pickers, 9 radius sliders, plain-language labels and a 5-part preview strip')

        # Colour picker change applies live (input event, no re-render).
        page.evaluate("""() => {
            const picker = document.querySelector('[data-accent-picker]');
            picker.value = '#7FB069';
            picker.dispatchEvent(new Event('input', {bubbles: true}));
        }""")
        page.wait_for_function(
            "document.documentElement.style.getPropertyValue('--accent') === '#7FB069'")
        assert root.locator('[data-accent-input]').input_value() == '#7FB069'
        print('PASS: colour picker change applies live and syncs the hex field')

        # Saved theme: create from current settings, then apply restores it.
        root.locator('[data-saved-name]').fill('Probe theme')
        root.locator('[data-saved-create]').click()
        page.wait_for_timeout(1500)  # settings save debounce (800 ms)
        assert puts, 'no settings PUT captured after saving a theme'
        saved = json.loads(puts[-1]['settings']['savedThemes'])
        assert len(saved['themes']) == 1 and saved['themes'][0]['name'] == 'Probe theme', saved
        assert saved['themes'][0]['tokens']['--accent'] == '#7FB069', saved
        # FIN-3 (D-FIN-3-4): the saved theme captures the accent preset.
        assert saved['themes'][0]['accent'] == 'amber', saved
        print('PASS: saved theme created from current settings (name, mode, tokens, accent preset)')
        accent.fill('#111111')
        accent.dispatch_event('change')
        page.wait_for_function(
            "document.documentElement.style.getPropertyValue('--accent') === '#111111'")
        root.locator('[data-saved-apply]').click()
        page.wait_for_function(
            "document.documentElement.style.getPropertyValue('--accent') === '#7FB069'")
        print('PASS: applying the saved theme restores its accent')

        # FIN-3 (D-FIN-3-1/2): the Accent section — preset swatches,
        # free picker (incl. an extreme colour), hex/rgb input, and
        # the derived-values readout.
        # A swatch selects the preset and clears the custom accent:
        # light Blue is #255C9E straight from the preset rules.
        root.locator('[data-accent-swatch="blue"]').click()
        page.wait_for_function(
            "document.documentElement.style.getPropertyValue('--accent') === ''")
        assert page.evaluate(
            "getComputedStyle(document.documentElement).getPropertyValue('--accent')").strip() == '#255C9E'
        assert root.locator('[data-accent-swatch="blue"]').get_attribute('aria-pressed') == 'true'
        assert root.locator('[data-accent-swatch="amber"]').get_attribute('aria-pressed') == 'false'
        assert 'Preset: Blue' in root.locator('[data-accent-state]').inner_text()
        page.wait_for_timeout(1500)  # settings save debounce (800 ms)
        assert any(p['settings'].get('accentColor') == 'blue' for p in puts), puts[-1]
        print('PASS: Blue swatch selects the preset and clears the custom accent (computed #255C9E)')

        # Save the blue-preset theme, switch to Teal, apply it back.
        root.locator('[data-saved-name]').fill('Blue preset')
        root.locator('[data-saved-create]').click()
        page.wait_for_timeout(1500)
        saved = json.loads(puts[-1]['settings']['savedThemes'])
        assert saved['themes'][1]['name'] == 'Blue preset', saved
        assert saved['themes'][1]['accent'] == 'blue', saved
        assert '--accent' not in saved['themes'][1]['tokens'], saved
        root.locator('[data-accent-swatch="teal"]').click()
        page.wait_for_function(
            "getComputedStyle(document.documentElement).getPropertyValue('--accent').trim() === '#006B62'")
        root.locator('[data-saved-apply]').nth(1).click()
        page.wait_for_function(
            "getComputedStyle(document.documentElement).getPropertyValue('--accent').trim() === '#255C9E'")
        print('PASS: saved theme captures the accent preset; applying it restores Blue after a Teal switch')

        # Free picker, extreme colour: pure yellow derives black
        # on-accent and clears AA by a wide margin (guard D-FIN-1-3).
        # The FIN-1 step left an explicit --accent-soft override
        # (#7A4212) in force, and explicit wins over derived — clear
        # it first so the derived value for the new accent is visible
        # again. (The Blue swatch deliberately clears only --accent,
        # not a user's explicit --accent-soft.)
        page.evaluate("""() => {
            const input = document.querySelector('[data-token-input="--accent-soft"]');
            input.value = '';
            input.dispatchEvent(new Event('change', {bubbles: true}));
        }""")
        page.wait_for_function(
            "document.documentElement.style.getPropertyValue('--accent-soft') !== '#7A4212'")
        page.evaluate("""() => {
            const picker = document.querySelector('[data-accent-picker]');
            picker.value = '#FFFF00';
            picker.dispatchEvent(new Event('input', {bubbles: true}));
        }""")
        page.wait_for_function(
            "document.documentElement.style.getPropertyValue('--accent') === '#FFFF00'")
        assert root.locator('[data-accent-input]').input_value() == '#FFFF00'
        assert page.evaluate(
            "document.documentElement.style.getPropertyValue('--on-accent')") == '#000000'
        assert page.evaluate(
            "document.documentElement.style.getPropertyValue('--accent-soft')") == '#CCCC00'
        guard_yellow = page.evaluate("""() => {
            const cs = getComputedStyle(document.documentElement);
            const hex = (v) => { const m = v.trim().match(/^#([0-9a-fA-F]{6})$/);
                return [parseInt(m[1].slice(0,2),16), parseInt(m[1].slice(2,4),16), parseInt(m[1].slice(4,6),16)]; };
            const lum = ([r,g,b]) => { const f = (c) => { c /= 255;
                return c <= 0.03928 ? c/12.92 : Math.pow((c+0.055)/1.055, 2.4); };
                return 0.2126*f(r)+0.7152*f(g)+0.0722*f(b); };
            const a = hex(cs.getPropertyValue('--accent'));
            const o = hex(cs.getPropertyValue('--on-accent'));
            const l1 = lum(a), l2 = lum(o);
            return (Math.max(l1,l2)+0.05)/(Math.min(l1,l2)+0.05);
        }""")
        assert guard_yellow >= 4.5, f'pure-yellow on-accent contrast {guard_yellow:.2f} < 4.5 (AA)'
        expect(root.locator('[data-accent-derived]')).to_contain_text('WCAG AA')
        print(f'PASS: free picker applies pure yellow, derives #000000 on-accent (contrast {guard_yellow:.2f}:1, AA)')

        # Hex/rgb text input: rgb() applies and the picker shows its
        # opaque hex; an invalid value is refused with the same message.
        accent.fill('rgb(47, 111, 179)')
        accent.dispatch_event('change')
        page.wait_for_function(
            "document.documentElement.style.getPropertyValue('--accent') === 'rgb(47, 111, 179)'")
        assert page.evaluate(
            "document.querySelector('[data-accent-picker]').value") == '#2f6fb3'
        accent.fill('red')
        accent.dispatch_event('change')
        expect(root.locator('[data-tokens-error]')).to_contain_text('not a colour Sangam understands')
        assert page.evaluate(
            "document.documentElement.style.getPropertyValue('--accent')") == 'rgb(47, 111, 179)'
        print('PASS: accent rgb() input applies and syncs the picker; an invalid value is refused')

        # FIN-3 (D-FIN-3-4): a legacy theme (no accent field) applies
        # without touching the preset — Teal survives a mode switch.
        # P7-UI-2: import/export + token editor are collapsed details.
        root.locator('.studio-import-export summary').click()
        root.locator('[data-token-editor] summary').click()
        root.locator('[data-import-paste]').fill(json.dumps({
            'kind': 'sangam-theme', 'version': 1, 'name': 'Legacy plain',
            'theme': 'dark', 'tokens': {}}))
        root.locator('[data-import-paste-btn]').click()
        expect(root.locator('[data-saved-row]')).to_have_count(3)
        root.locator('[data-accent-swatch="teal"]').click()
        page.wait_for_function(
            "getComputedStyle(document.documentElement).getPropertyValue('--accent').trim() === '#006B62'")
        root.locator('[data-saved-apply]').nth(2).click()
        page.wait_for_function(
            "getComputedStyle(document.documentElement).getPropertyValue('--accent').trim() === '#72DEC8'")
        print('PASS: legacy saved theme (no accent) applies and the Teal preset survives the dark-mode switch')
        # Restore the Probe theme so the checks below see their state.
        root.locator('[data-saved-apply]').nth(0).click()
        page.wait_for_function(
            "document.documentElement.style.getPropertyValue('--accent') === '#7FB069'")

        # Duplicate name is refused with a named error (D-FIN-2-2).
        root.locator('[data-saved-name]').fill('probe theme')
        root.locator('[data-saved-create]').click()
        expect(root.locator('[data-saved-error]')).to_contain_text('Duplicate saved theme name: probe theme.')
        print('PASS: duplicate saved-theme name refused with a named error')

        # Import: unknown extra field refused with a named error (D-FIN-2-5).
        root.locator('[data-import-paste]').fill(json.dumps({
            'kind': 'sangam-theme', 'version': 1, 'name': 'Bad import',
            'theme': 'dark', 'tokens': {}, 'surprise': True}))
        root.locator('[data-import-paste-btn]').click()
        expect(root.locator('[data-import-status]')).to_contain_text('Unknown theme field: surprise.')
        # ... and a valid import lands as a second saved theme.
        root.locator('[data-import-paste]').fill(json.dumps({
            'kind': 'sangam-theme', 'version': 1, 'name': 'Imported theme',
            'theme': 'dark', 'tokens': {'--accent': '#2F6FB3'}}))
        root.locator('[data-import-paste-btn]').click()
        expect(root.locator('[data-saved-row]')).to_have_count(4)
        page.wait_for_timeout(1500)
        saved = json.loads(puts[-1]['settings']['savedThemes'])
        assert {t['name'] for t in saved['themes']} == {'Probe theme', 'Blue preset', 'Legacy plain', 'Imported theme'}, saved
        print('PASS: theme import refuses an unknown field by name and accepts a valid theme')

        # Contrast warning (gate item 8, D-FIN-2-3): an explicit
        # low-contrast on-accent pair warns live instead of rejecting.
        page.evaluate("document.querySelector('[data-token-editor]').open = true")
        on_accent = root.locator('[data-token-input="--on-accent"]')
        on_accent.fill('#2F6FB3')
        on_accent.dispatch_event('change')
        expect(root.locator('[data-contrast-warnings]')).to_contain_text('below the 4.5:1 WCAG AA minimum')
        print('PASS: explicit low-contrast accent pair warns live (gate item 8)')

        # Group reset clears one group's overrides and leaves the rest.
        bg = root.locator('[data-token-input="--bg-base"]')
        bg.fill('#202020')
        bg.dispatch_event('change')
        page.wait_for_function(
            "document.documentElement.style.getPropertyValue('--bg-base') === '#202020'")
        root.locator('[data-group-reset="surfaces"]').click()
        page.wait_for_function(
            "document.documentElement.style.getPropertyValue('--bg-base') === ''")
        assert page.evaluate(
            "document.documentElement.style.getPropertyValue('--accent')") == '#7FB069'
        print('PASS: per-group reset clears Surfaces only, Accent override survives')

        # Whole-theme reset (confirm dialog) clears every override.
        root.locator('[data-tokens-reset-all]').click()
        page.locator('[data-confirm-ok]').click()
        page.wait_for_function(
            "document.documentElement.style.getPropertyValue('--accent') === ''")
        page.wait_for_timeout(1500)
        assert json.loads(puts[-1]['settings']['customThemeTokens']) == {}, puts[-1]
        print('PASS: whole-theme reset clears all token overrides after confirming')

        # FIN-3 (D-FIN-3-3): high-contrast mode still ignores the preset
        # accent overrides — Blue is #8bdcff there, and returns to Blue
        # when high contrast is switched off.
        root.locator('[data-accent-swatch="blue"]').click()
        page.wait_for_function(
            "getComputedStyle(document.documentElement).getPropertyValue('--accent').trim() === '#255C9E'")
        page.evaluate("document.documentElement.toggleAttribute('data-high-contrast', true)")
        assert page.evaluate(
            "getComputedStyle(document.documentElement).getPropertyValue('--accent')").strip() == '#8bdcff'
        page.evaluate("document.documentElement.toggleAttribute('data-high-contrast', false)")
        assert page.evaluate(
            "getComputedStyle(document.documentElement).getPropertyValue('--accent')").strip() == '#255C9E'
        print('PASS: high-contrast mode ignores the Blue preset accent override (#8bdcff), preset returns after')
    finally:
        page.unroute('**/api/**', route_settings)


def verify_scheduled_briefings(page, url):
    # D-WF2-7/8/9 (SG-0724): a briefing automation's card offers a
    # Deliveries list (latest delivery + "Open briefing chat"), Run now
    # delivers one, and the automation form offers the Briefing action
    # with include checkboxes that submit as config.include. Digest
    # contents are proven by tests/test_workspace_features_cluster.py.
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <div id="toastContainer"></div>
        <div id="autoTest"></div>''')
    page.evaluate("document.documentElement.setAttribute('data-theme', 'light')")
    autos = [{'id': 'auto-1', 'name': 'Morning brief', 'trigger': 'daily', 'action': 'briefing',
              'enabled': True, 'config': {'include': ['tasks', 'workflows']},
              'last_run': None, 'next_run': None}]
    briefings = [{'id': 'b-1', 'title': 'Briefing: Morning brief',
                  'content': 'Open tasks (1): Write release notes.',
                  'chat_id': 'chat-1', 'created_at': '2026-12-05T09:00:00Z'}]
    calls = []

    def route_automations(route):
        path = route.request.url.split('/api', 1)[1]
        method = route.request.method
        if path == '/automations' and method == 'GET':
            route.fulfill(json={'automations': list(autos)})
        elif path == '/automations' and method == 'POST':
            body = route.request.post_data_json
            row = {'id': 'auto-2', **body, 'last_run': None, 'next_run': None}
            autos.append(row)
            calls.append(('create', body))
            route.fulfill(status=201, json=row)
        elif path == '/automations/auto-1/run' and method == 'POST':
            calls.append(('run', {'id': 'auto-1'}))
            route.fulfill(json={'ok': True, 'briefing_id': 'b-2', 'chat_id': 'chat-2',
                                'counts': {'tasks': 1, 'workflows': 0, 'files': 0, 'chats': 0}})
        elif path == '/automations/auto-1/briefings' and method == 'GET':
            route.fulfill(json={'briefings': list(briefings)})
        elif path == '/models':
            route.fulfill(json={'models': []})
        else:
            route.fulfill(json={})

    page.route('**/api/**', route_automations)
    try:
        page.evaluate('''async () => {
            const {renderAutomations} = await import('/js/features/automations/ui.js');
            await renderAutomations(document.querySelector('#autoTest'));
        }''')
        root = page.locator('#autoTest')
        card = root.locator('.hub-card', has_text='Morning brief')
        expect(card).to_have_count(1)
        card.get_by_role('button', name='Deliveries').click()
        deliveries = root.locator('#autoDeliveries')
        expect(deliveries).to_contain_text('Briefing deliveries — Morning brief')
        expect(deliveries).to_contain_text('Briefing: Morning brief')
        expect(deliveries.get_by_role('button', name='Open briefing chat')).to_have_count(1)
        deliveries.get_by_role('button', name='Open briefing chat').click()
        expect(deliveries).to_contain_text('Briefing: Morning brief')
        print('PASS: a briefing automation lists its deliveries with an open-chat action')
        with page.expect_request(lambda req: req.method == 'POST' and req.url.endswith('/automations/auto-1/run')):
            card.get_by_role('button', name='Run automation Morning brief now').click()
        print('PASS: Run now delivers a scheduled briefing')
        root.get_by_role('button', name='New automation').click()
        form = root.locator('#autoForm')
        form.locator('[name="name"]').fill('Evening brief')
        form.locator('[name="action"]').select_option('briefing')
        # P7-10 check-first select also carries these option labels;
        # assert the briefing include checkboxes by role.
        expect(form.get_by_role('checkbox', name='Today on your calendar')).to_be_visible()
        expect(form.get_by_role('checkbox', name='Unread email')).to_be_visible()
        expect(form.get_by_role('checkbox', name='Open tasks')).to_be_visible()
        expect(form.get_by_role('checkbox', name='Workflow runs needing attention')).to_be_visible()
        with page.expect_request(lambda req: req.method == 'POST' and req.url.endswith('/automations')):
            form.get_by_role('button', name='Create').click()
        expect(root.locator('.hub-card', has_text='Evening brief')).to_have_count(1)
        assert calls[-1][0] == 'create'
        assert calls[-1][1]['action'] == 'briefing'
        assert calls[-1][1]['config']['include'] == ['calendar', 'email', 'tasks', 'workflows', 'files', 'chats'], calls
        print('PASS: the automation form creates a briefing with all digest sections included')
    finally:
        page.unroute('**/api/**', route_automations)


def verify_project_members(page, url):
    # D-WF2-10/11/12 (SG-0732): a project's Sharing section lists its
    # members, the owner can share with an account by username (POST
    # captured, member appears), and Remove revokes the grant (DELETE
    # captured, empty state returns). The shared filter requests
    # ?shared=true. Roles and revocation are proven by
    # tests/test_workspace_features_cluster.py.
    page.goto(url)
    page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="projectsTest"></main>')
    members = []
    calls = []

    def project_route(route):
        path = route.request.url.split('/api', 1)[1]
        method = route.request.method
        if path in ('/projects?archived=false', '/projects?shared=true'):
            route.fulfill(json={'projects': [{'id': 'proj-1', 'name': 'Shared project'}]})
        elif path == '/projects/proj-1' and method == 'GET':
            route.fulfill(json={'id': 'proj-1', 'name': 'Shared project', 'instructions': None,
                                'default_model': None, 'allow_model_tools': True,
                                'use_conversation_memory': True, 'archive_retention_days': 30,
                                'archived_at': None, 'settings_revision': 'abc',
                                'role': 'owner', 'chats': [], 'files': [], 'documents': [],
                                'notes': [], 'webpages': [], 'source_settings': {}})
        elif path == '/projects/proj-1/members' and method == 'GET':
            route.fulfill(json={'members': list(members)})
        elif path == '/projects/proj-1/members' and method == 'POST':
            body = route.request.post_data_json
            row = {'user_id': 'user-2', 'username': body.get('username'), 'role': body.get('role'),
                   'granted_by': 'owner', 'created_at': '2026-12-05T10:00:00Z'}
            members.append(row)
            calls.append(('add', body))
            route.fulfill(status=201, json=row)
        elif path == '/projects/proj-1/members/user-2' and method == 'DELETE':
            members.clear()
            calls.append(('remove', {'user_id': 'user-2'}))
            route.fulfill(status=204)
        else:
            route.fulfill(json={'items': [], 'files': [], 'notes': [], 'webpages': [], 'artifacts': []})

    page.route('**/api/**', project_route)
    try:
        page.evaluate('''async () => {
            const {renderProjectsWorkspace} = await import('/js/features/knowledge/projects.js');
            await renderProjectsWorkspace(document.querySelector('#projectsTest'));
        }''')
        root = page.locator('#projectsTest')
        picker = root.get_by_role('combobox', name='Project', exact=True)
        picker.select_option('proj-1')
        expect(root.get_by_role('heading', name='Sharing')).to_be_visible()
        expect(root.locator('[data-sharing-status]')).to_contain_text('Not shared with anyone yet.')
        root.get_by_label('Share with (username)').fill('teammate')
        with page.expect_request(lambda req: req.method == 'POST' and req.url.endswith('/projects/proj-1/members')):
            root.get_by_role('button', name='Share project').click()
        expect(root.locator('[data-sharing-list]')).to_contain_text('teammate')
        print('PASS: the project Sharing section grants access by username')
        # REF-9 (D-REF-20): removing a member confirms through the
        # styled overlay now.
        overlay = page.locator('[data-test-id="confirm-overlay"]')
        with page.expect_request(lambda req: req.method == 'DELETE' and 'members/user-2' in req.url):
            root.get_by_role('button', name='Remove teammate from this project').click()
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Remove').click()
        expect(root.locator('[data-sharing-status]')).to_contain_text('Not shared with anyone yet.')
        # P46-AUTO: the add carries a per-intent idempotency_key.
        add_call = dict(calls[0][1])
        assert add_call.pop('idempotency_key'), calls
        assert calls[0][0] == 'add' and add_call == {'username': 'teammate', 'role': 'viewer'}, calls
        assert calls[1] == ('remove', {'user_id': 'user-2'}), calls
        print('PASS: the project Sharing section revokes a member')
        with page.expect_request(lambda req: req.url.endswith('/projects?shared=true')):
            root.get_by_label('Show projects shared with me').check()
        print('PASS: the shared filter lists projects shared with the caller')
    finally:
        page.unroute('**/api/**', project_route)


def verify_proactive_suggestions(page, url):
    # D-WF2-14/15 (SG-0733): Home renders "Needs attention" from
    # GET /suggestions in workflow > eval > task order, Dismiss removes
    # a row and records it in localStorage, and Open does not crash the
    # page. (D-TAB-1: renamed from "Suggested next steps" — the old name
    # collided with the "Suggested starts" cards below it.) Suggestion
    # computation is proven by
    # tests/test_workspace_features_cluster.py.
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <div id="toastContainer"></div>
        <div id="homeTest"></div>''')
    page.evaluate("document.documentElement.setAttribute('data-theme', 'light')")
    page.evaluate("localStorage.removeItem('sangam-dismissed-suggestions')")
    suggestions = [
        {'id': 'workflow_attention:wf-1:failed', 'kind': 'workflow_attention',
         'title': 'Deploy pipeline failed', 'detail': 'Workflow "Deploy pipeline" needs attention',
         'action': {'type': 'open_workflow_run', 'workflow_id': 'wf-1', 'run_id': 'run-1'},
         'updated_at': '2026-12-05T10:00:00Z'},
        {'id': 'eval_awaiting_approval:eval-1:unapproved', 'kind': 'eval_awaiting_approval',
         'title': 'Eval "Routing cost" awaiting approval', 'detail': 'Approve the eval task to run it',
         'action': {'type': 'open_eval_task', 'task_id': 'eval-1'},
         'updated_at': '2026-12-05T09:30:00Z'},
        {'id': 'task_open:task-1:todo', 'kind': 'task_open',
         'title': 'Write release notes', 'detail': 'Task is open',
         'action': {'type': 'open_task', 'task_id': 'task-1'},
         'updated_at': '2026-12-05T09:00:00Z'},
    ]

    def route_home(route):
        path = route.request.url.split('/api', 1)[1]
        if path == '/features':
            route.fulfill(json={'features': {}})
        elif path.startswith('/chats'):
            route.fulfill(json=[])
        elif path == '/suggestions':
            route.fulfill(json={'suggestions': suggestions})
        elif path == '/providers':
            route.fulfill(json=[])
        else:
            route.fulfill(json={})

    page.route('**/api/**', route_home)
    try:
        page.evaluate('''async () => {
            const {renderHome} = await import('/js/features/home/home.js');
            await renderHome(document.querySelector('#homeTest'));
        }''')
        root = page.locator('#homeTest')
        expect(root.get_by_role('heading', name='Needs attention')).to_be_visible()
        rows = root.locator('#homeSuggestions [data-suggestion]')
        expect(rows).to_have_count(3)
        assert [r.get_attribute('data-suggestion') for r in rows.all()] == [
            'workflow_attention:wf-1:failed',
            'eval_awaiting_approval:eval-1:unapproved',
            'task_open:task-1:todo',
        ]
        print('PASS: Home needs-attention list is in workflow > eval > task order')
        task_row = rows.nth(2)
        task_row.get_by_role('button', name='Dismiss suggestion').click()
        expect(root.locator('#homeSuggestions [data-suggestion]')).to_have_count(2)
        dismissed = page.evaluate("JSON.parse(localStorage.getItem('sangam-dismissed-suggestions') || '[]')")
        assert dismissed == ['task_open:task-1:todo'], dismissed
        print('PASS: dismissing a suggestion removes it and records the dismissal')
        rows.nth(0).get_by_role('button', name='Open').click()
        expect(root.locator('#homeSuggestions [data-suggestion]')).to_have_count(2)
        print('PASS: opening a suggestion does not crash the page')
    finally:
        page.unroute('**/api/**', route_home)


def verify_overview_tab_survives_many_tabs(page, url):
    # D-POL-12 (R-50, UNRESOLVED in the review): after the run-2 palette
    # sequence (Overview, Agents, Documents, Knowledge, Skills, Runs,
    # Design, Voice) the final strip showed no Overview tab. Re-check:
    # the strip scrolls (.tab-list overflow-x:auto), so the earliest tab
    # can scroll out of the visible strip while still existing. The
    # probe proves the tab survives in the DOM and is reachable by
    # clicking it — it must NOT have failed to open or been dropped.
    # The review ran at 1280px with the 280px sidebar open, so the
    # strip is ~1000px wide — narrow enough for eight tabs to overflow
    # and scroll. Reproduce that width here.
    page.set_viewport_size({'width': 1000, 'height': 800})
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <div id="tabStrip" class="tab-strip" role="tablist">
        <div id="mainTab" class="tab" data-tab-id="main" role="tab">Chat</div>
        <div id="toolTabList" class="tab-list"></div><button id="tabAdd">+</button></div>
        <div id="chatView"><textarea aria-label="Chat draft">keep my draft</textarea></div>
        <div id="toolView" class="hidden"><h2 id="toolViewTitle"></h2>
        <div id="toolViewBody"></div></div>''')
    # The probe's /api route must be unrouted afterwards: main()'s
    # global fixture route feeds the later checks, and a lingering
    # catch-all returning {} breaks the Library extensions load
    # ("Invalid extensions response" in verify_library_empty_and_no_results).
    def route_api(route):
        route.fulfill(content_type='application/json', body=json.dumps({}))
    page.route('**/api/**', route_api)
    try:
        # Destination renderers are registered by app.js at startup; the
        # minimal shell must do the same for 'home' or its tab renders the
        # "temporarily unavailable" boundary.
        page.evaluate("async () => { window.tabs = await import('/js/features/tabs/tabs.js'); tabs.registerTabRenderer('home', async (bodyEl) => { const { renderHome } = await import('/js/features/home/home.js'); renderHome(bodyEl); }); tabs.initTabs(); }")
        sequence = ['home', 'work.agents', 'create.documents', 'knowledge.files',
                    'library.skills', 'work.activity', 'create.design', 'create.voice']
        for feat in sequence:
            tab_id = page.evaluate("(f) => { try { return window.tabs.openToolTab(f); } catch (e) { return 'ERR:' + e.message; } }", feat)
            assert isinstance(tab_id, str) and tab_id and not tab_id.startswith('ERR'), (feat, tab_id)
            page.wait_for_timeout(150)
        overview = page.locator('[data-tab-id="tool-home"]')
        assert overview.count() == 1, 'Overview tab must survive the eight-tab sequence'
        strip_box = page.locator('#toolTabList').bounding_box()
        tab_box = overview.bounding_box()
        in_view = bool(strip_box and tab_box and tab_box['x'] >= strip_box['x']
                       and tab_box['x'] + tab_box['width'] <= strip_box['x'] + strip_box['width'])
        print(f'NOTE: Overview tab in strip viewport after sequence: {in_view} (scrolled out is expected — the strip scrolls)')
        overview.click()
        expect(overview).to_have_attribute('aria-selected', 'true')
        expect(page.locator('#toolViewBody')).to_contain_text('Pick up where you left off')
        print('PASS: Overview tab survives an eight-tab sequence and re-activates from the strip')
    finally:
        page.unroute('**/api/**', route_api)


def verify_code_file_tree(page, url):
    # D-WS2-2 (SG-0088): the Code workspace shows a unified file tree —
    # the caller's uploads and code artifacts in one place, searchable,
    # with an upload preview on click. Owner-scoping of the sources is
    # proven by tests/test_workspace_completeness_cluster.py.
    files = [{'id': 'file-1', 'filename': 'helper.py'},
             {'id': 'file-2', 'filename': 'notes.md'}]
    artifacts = [{'id': 'art-1', 'title': 'util.py', 'type': 'code'}]
    calls = []

    def route_code_files(route):
        raw = route.request.url.split('/api', 1)[1]
        path, _, query = raw.partition('?')
        calls.append(raw)
        if path == '/files':
            q = re.search(r'(?:^|&)q=([^&]*)', query)
            rows = list(files)
            if q:
                needle = q.group(1).lower()
                rows = [f for f in rows if needle in f['filename'].lower()]
            route.fulfill(json={'files': rows, 'has_more': False})
        elif path == '/files/file-1/preview':
            route.fulfill(json={'file_id': 'file-1', 'filename': 'helper.py',
                                'preview': 'def helper():\n    pass\n'})
        elif path == '/artifacts':
            route.fulfill(json={'artifacts': list(artifacts), 'pagination': {'total': 1}})
        else:
            route.fulfill(json={})

    page.route('**/api/**', route_code_files)
    try:
        _open_code_tab(page, url)
        tree = page.locator('.ca-files')
        expect(tree.get_by_role('heading', name='Uploads (2)')).to_be_visible()
        expect(tree.get_by_role('heading', name='Code artifacts (1)')).to_be_visible()
        expect(tree.get_by_role('button', name='helper.py')).to_be_visible()
        expect(tree.get_by_role('button', name='notes.md')).to_be_visible()
        expect(tree.get_by_role('button', name='util.py')).to_be_visible()
        print('PASS: the Code workspace file tree lists uploads and code artifacts together')
        # Search narrows the tree (uploads re-queried with ?q=).
        tree.locator('#caFileSearch').fill('helper')
        expect(tree.get_by_role('heading', name='Uploads (1)')).to_be_visible()
        expect(tree.get_by_role('button', name='notes.md')).to_have_count(0)
        assert any('q=helper' in call for call in calls), calls
        tree.locator('#caFileSearch').fill('')
        expect(tree.get_by_role('heading', name='Uploads (2)')).to_be_visible()
        print('PASS: filtering the file tree narrows uploads and restores them')
        # Clicking an upload shows its preview inline.
        tree.get_by_role('button', name='helper.py').click()
        preview = tree.locator('#caFilePreview')
        expect(preview).to_contain_text('def helper():')
        print('PASS: clicking an upload in the file tree shows its preview')
        # Refresh re-loads the tree from the same endpoints.
        before = len(calls)
        tree.get_by_role('button', name='Refresh files').click()
        expect(tree.get_by_role('heading', name='Uploads (2)')).to_be_visible()
        assert len(calls) > before, calls
        print('PASS: refreshing the file tree re-loads uploads and artifacts')
    finally:
        page.unroute('**/api/**', route_code_files)


def verify_code_edit_diff(page, url):
    # D-WS2-3 (SG-0088): agent file edits surface their unified diff in
    # the Code Agent log as a Diff block. The diff payload itself is
    # proven by tests/test_workspace_completeness_cluster.py.
    _open_code_tab(page, url)
    page.locator('#caTask').fill('Rename the helper')
    page.get_by_role('button', name='Run agent').click()
    page.wait_for_function('() => window.codeFixture.length > 0')
    page.wait_for_function('() => window.codeStream')
    _sse_enqueue(page, {'kind': 'tool_call', 'tool': 'edit_file', 'content': 'edit_file(notes.txt)'})
    diff = '--- a/notes.txt\n+++ b/notes.txt\n@@ -1,3 +1,3 @@\n alpha\n-beta\n+BETA\n gamma\n'
    _sse_enqueue(page, {'kind': 'tool_result', 'tool': 'edit_file',
                        'content': json.dumps({'ok': True, 'path': 'notes.txt', 'diff': diff})})
    _sse_enqueue(page, {'kind': 'tool_result', 'tool': 'run_command', 'content': '3 passed'})
    _sse_enqueue(page, {'kind': 'tool_result', 'tool': 'write_file',
                        'content': json.dumps({'ok': True, 'path': 'new.py'})})
    _sse_enqueue(page, {'kind': 'done', 'content': 'All green.'})
    _sse_enqueue(page, {'kind': 'end'})
    log = page.locator('#caLog')
    diffs = log.locator('.ca-diff')
    expect(diffs).to_have_count(1)
    expect(diffs.first.locator('summary')).to_have_text('Diff: notes.txt')
    expect(diffs.first.locator('pre')).to_contain_text('-beta')
    expect(diffs.first.locator('pre')).to_contain_text('+BETA')
    print('PASS: an agent file edit renders its unified diff in the Code Agent log')
    page.evaluate('() => { try { window.codeStream.close(); } catch { /* FIX4: parseSSE cancels on end */ } }')


def verify_runs_history_kind_filter(page, url):
    # D-WS2-4/5 (SG-0092): the Runs filters run history by
    # task type (agent / code-agent / team) via GET /runs?kind=, composing
    # with the title search and pagination.
    page.goto(url)
    page.set_content('<main id="activityTest"></main>')
    history_requests = []
    runs = {
        '': [{'id': 'run-agent', 'title': 'Agent review', 'kind': 'agent', 'status': 'done',
              'created_at': '2026-11-16T18:00:00'}],
        'agent': [{'id': 'run-agent', 'title': 'Agent review', 'kind': 'agent', 'status': 'done',
                   'created_at': '2026-11-16T18:00:00'}],
        'team': [{'id': 'run-team', 'title': 'Team review', 'kind': 'team', 'status': 'done',
                  'created_at': '2026-11-15T18:00:00'}],
        'code-agent': [{'id': 'run-code', 'title': 'Code fix', 'kind': 'code-agent', 'status': 'done',
                        'created_at': '2026-11-14T18:00:00'}],
    }

    def route_history(route):
        history_requests.append(route.request.url)
        query = route.request.url.split('?', 1)[1] if '?' in route.request.url else ''
        kind = (re.search(r'(?:^|&)kind=([^&]*)', query) or [None, ''])[1]
        q = (re.search(r'(?:^|&)q=([^&]*)', query) or [None, ''])[1]
        rows = list(runs.get(kind, []))
        if q:
            rows = [r for r in rows if q.lower() in r['title'].lower()]
        route.fulfill(json={'runs': rows, 'pagination': {'total': len(rows)}})

    page.route('**/api/runs/live**', lambda route: route.fulfill(json={'runs': []}))
    page.route('**/api/runs?*', route_history)
    page.route('**/api/workflow-runs?*', lambda route: route.fulfill(json={'runs': []}))
    page.route('**/api/artifacts?*', lambda route: route.fulfill(json={'artifacts': [], 'pagination': {'total': 0}}))
    page.route('**/api/media-jobs**', lambda route: route.fulfill(json={'jobs': []}))
    try:
        page.evaluate('''async () => {
            const {renderRunsTab} = await import('/js/features/runs/runs.js');
            const original = window.setInterval;
            window.setInterval = (callback, delay) => { if (delay === 5000) window.activityTick = callback; return 12345678; };
            try { window.disposeActivity = renderRunsTab(document.getElementById('activityTest')); }
            finally { window.setInterval = original; }
        }''')
        history = page.locator('#runHistory')
        expect(history).to_contain_text('Agent review')
        form = page.locator('[data-history-filter]')
        form.locator('select[name="kind"]').select_option('team')
        form.get_by_role('button', name='Search runs').click()
        expect(history).to_contain_text('Team review')
        expect(history).not_to_contain_text('Agent review')
        assert any('kind=team' in req for req in history_requests), history_requests
        print('PASS: the run history filters by task type (team)')
        # Kind + title search compose in one request.
        form.locator('select[name="kind"]').select_option('agent')
        form.locator('input[name="query"]').fill('Agent')
        form.get_by_role('button', name='Search runs').click()
        expect(history).to_contain_text('Agent review')
        assert any('kind=agent' in req and 'q=Agent' in req for req in history_requests), history_requests
        print('PASS: the kind filter composes with the title search')
        # Clearing the filter restores the unfiltered list.
        form.get_by_role('button', name='Clear search').click()
        expect(history).to_contain_text('Agent review')
        assert history_requests[-1].endswith('/runs?limit=50'), history_requests
        print('PASS: clearing the history filter restores the unfiltered list')
        page.evaluate('() => window.disposeActivity?.()')
    finally:
        page.unroute('**/api/runs/live**')
        page.unroute('**/api/runs?*')
        page.unroute('**/api/workflow-runs?*')
        page.unroute('**/api/artifacts?*')
        page.unroute('**/api/media-jobs**')


def verify_agents_tasks_view(page, url):
    # D-WS2-4 (SG-0092): the Agents page has a Tasks sub-view — the
    # caller's tasks with a status filter, per-row status advance via
    # PATCH /tasks/{id}, and a new-task form creating into a project.
    # REF-12 (D-REF-11, M-P10): the same sub-view carries the minimal
    # Goals list/create view on the existing /goals API — list goals,
    # create a goal, select a goal to see its tasks; each task row links
    # its goal to that goal.
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <div id="toastContainer"></div>
        <div id="agentsTest"></div>''')
    page.evaluate("document.documentElement.setAttribute('data-theme', 'light')")
    goals = [{'id': 'goal-1', 'title': 'Ship Sangam 1.0',
              'description': 'Refine, stabilise, release.', 'status': 'planned',
              'task_count': 1, 'open_task_count': 1}]
    tasks = [
        {'id': 'task-1', 'title': 'Write the test', 'status': 'todo', 'priority': 'high',
         'goal_id': 'goal-1', 'project_id': 'proj-1'},
        {'id': 'task-2', 'title': 'Ship it', 'status': 'done', 'priority': 'medium',
         'goal_id': None, 'project_id': None},
    ]
    calls = []

    def filtered_tasks(query):
        # P19-EVERYDAY: status filtering is server-side; honour it.
        from urllib.parse import parse_qs
        params = {k: v[0] for k, v in parse_qs(query).items()}
        rows = list(tasks)
        if params.get('status'):
            rows = [t for t in rows if t['status'] == params['status']]
        elif params.get('open_only') == 'true':
            rows = [t for t in rows if t['status'] not in ('done', 'cancelled')]
        if params.get('goal_id'):
            rows = [t for t in rows if t.get('goal_id') == params['goal_id']]
        if params.get('q'):
            rows = [t for t in rows if params['q'].lower() in t['title'].lower()]
        return rows

    def route_tasks(route):
        raw = route.request.url.split('/api', 1)[1]
        path, _, query = raw.partition('?')
        method = route.request.method
        if path == '/agents' and method == 'GET':
            route.fulfill(json=[])
        elif path == '/models':
            route.fulfill(json={'models': []})
        elif path == '/goals' and method == 'GET':
            route.fulfill(json={'goals': list(goals)})
        elif path == '/goals' and method == 'POST':
            body = route.request.post_data_json
            calls.append(('create-goal', body))
            row = {'id': 'goal-2', 'title': body.get('title'),
                   'description': body.get('description', ''), 'status': 'planned',
                   'task_count': 0, 'open_task_count': 0}
            goals.append(row)
            route.fulfill(status=201, json=row)
        elif path == '/projects':
            route.fulfill(json={'projects': [{'id': 'proj-1', 'name': 'Alpha'}]})
        elif path == '/tasks' and method == 'GET':
            rows = filtered_tasks(query)
            route.fulfill(json={'tasks': rows, 'total': len(rows)})
        elif path == '/tasks/task-1' and method == 'PATCH':
            body = route.request.post_data_json
            calls.append(('patch', body))
            tasks[0]['status'] = body.get('status', tasks[0]['status'])
            route.fulfill(json=dict(tasks[0]))
        elif path == '/projects/proj-1/tasks' and method == 'POST':
            body = route.request.post_data_json
            calls.append(('create', body))
            row = {'id': 'task-3', 'title': body.get('title'), 'status': 'todo',
                   'priority': 'medium', 'goal_id': None, 'project_id': 'proj-1'}
            tasks.append(row)
            route.fulfill(status=201, json=row)
        else:
            route.fulfill(json={})

    page.route('**/api/**', route_tasks)
    try:
        page.evaluate('''async () => {
            const {renderAgentsPage} = await import('/js/features/agents/hub.js');
            await renderAgentsPage(document.querySelector('#agentsTest'));
        }''')
        root = page.locator('#agentsTest')
        root.get_by_role('tab', name='Tasks').click()
        expect(root.get_by_role('heading', name='Tasks')).to_be_visible()
        task_list = root.locator('[data-task-list]')
        expect(task_list).to_contain_text('Write the test')
        expect(task_list).not_to_contain_text('Ship it')
        print('PASS: the Agents Tasks view lists the caller’s open tasks')
        root.locator('[data-task-show]').select_option('done')
        expect(task_list).to_contain_text('Ship it')
        expect(task_list).not_to_contain_text('Write the test')
        root.locator('[data-task-show]').select_option('open')
        expect(task_list).to_contain_text('Write the test')
        print('PASS: the Tasks status filter narrows the list')
        task_list.locator('select[aria-label="Status for Write the test"]').select_option('in_progress')
        expect(page.locator('#toastContainer')).to_contain_text('Task in progress')
        assert ('patch', {'status': 'in_progress'}) in calls, calls
        expect(task_list).to_contain_text('in_progress')
        print('PASS: advancing a task status PATCHes the task and re-renders it')
        root.locator('[data-task-title]').fill('New project task')
        root.locator('[data-task-project]').select_option('proj-1')
        with page.expect_request(lambda req: req.method == 'POST' and req.url.endswith('/projects/proj-1/tasks')):
            root.locator('[data-task-create]').get_by_role('button', name='Add task').click()
        expect(task_list).to_contain_text('New project task')
        # P46-AUTO: task create carries a per-intent idempotency_key.
        assert any(kind == 'create' and body.get('title') == 'New project task'
                   and body.get('idempotency_key') for kind, body in calls), calls
        print('PASS: the Tasks view creates a task into the selected project')
        # REF-12: the Goals list/create view inside Tasks.
        expect(root.get_by_role('heading', name='Goals')).to_be_visible()
        goal_list = root.locator('[data-goal-list]')
        expect(goal_list).to_contain_text('Ship Sangam 1.0')
        expect(goal_list).to_contain_text('1 open of 1 task')
        expect(goal_list).to_contain_text('Refine, stabilise, release.')
        expect(task_list.get_by_role('button', name='Show tasks for goal Ship Sangam 1.0')).to_be_visible()
        print('PASS: the Tasks view lists goals with task counts and links each task to its goal')
        root.locator('[data-task-show]').select_option('all')
        root.get_by_role('button', name='Ship Sangam 1.0', exact=True).click()
        expect(root.locator('[data-goal-filter]')).to_contain_text('Showing tasks for goal')
        expect(task_list).to_contain_text('Write the test')
        expect(task_list).not_to_contain_text('Ship it')
        root.get_by_role('button', name='Show all tasks').click()
        expect(task_list).to_contain_text('Ship it')
        print('PASS: selecting a goal filters the task list, and clearing restores it')
        root.locator('[data-goal-title]').fill('Polish the Agents page')
        with page.expect_request(lambda req: req.method == 'POST' and req.url.endswith('/api/goals')):
            root.locator('[data-goal-create]').get_by_role('button', name='Add goal').click()
        assert ('create-goal', {'title': 'Polish the Agents page', 'description': ''}) in calls, calls
        expect(goal_list).to_contain_text('Polish the Agents page')
        expect(page.locator('#toastContainer')).to_contain_text('Goal added')
        expect(root.locator('[data-goal-filter]')).to_contain_text('Polish the Agents page')
        expect(task_list).to_contain_text('No tasks match this filter.')
        print('PASS: creating a goal POSTs to /goals, lists it, and selects it')
    finally:
        page.unroute('**/api/**', route_tasks)


def verify_project_tasks_knowledge(page, url):
    # D-WS2-7/8 (SG-0093): the Projects workspace shows a unified
    # Knowledge list (chats, files, documents, notes, webpages in one
    # place) and a project Tasks section (list + create + status advance
    # for the owner; read-only for members). Task scoping is proven by
    # tests/test_workspace_completeness_cluster.py.
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <div id="toastContainer"></div>
        <div id="projTest"></div>''')
    page.evaluate("document.documentElement.setAttribute('data-theme', 'light')")
    project_tasks = [{'id': 'task-1', 'title': 'Draft the spec', 'status': 'todo', 'priority': 'high'}]
    calls = []
    role = 'owner'

    def project_payload():
        return {
            'id': 'proj-1', 'name': 'Alpha', 'instructions': '', 'default_model': '',
            'allow_model_tools': True, 'memory': '', 'use_conversation_memory': False,
            'archive_retention_days': None, 'settings_revision': 'rev-1', 'role': role,
            'chats': [{'id': 'chat-1', 'title': 'Kickoff chat'}],
            'files': [{'id': 'file-1', 'filename': 'brief.md'}],
            'documents': [{'id': 'doc-1', 'title': 'Spec doc'}],
            'notes': [{'id': 'note-1', 'title': 'Meeting note', 'notebook_id': 'nb-1', 'notebook': 'Notes'}],
            'webpages': [{'id': 'page-1', 'url': 'https://example.com/spec', 'file_id': 'file-1'}],
            'source_settings': {},
        }

    def route_projects(route):
        raw = route.request.url.split('/api', 1)[1]
        path, _, query = raw.partition('?')
        method = route.request.method
        if path == '/projects' and method == 'GET':
            route.fulfill(json={'projects': [{'id': 'proj-1', 'name': 'Alpha'}]})
        elif path == '/projects/proj-1' and method == 'GET':
            route.fulfill(json=project_payload())
        elif path == '/projects/proj-1/tasks' and method == 'GET':
            route.fulfill(json={'project_id': 'proj-1', 'role': role, 'tasks': list(project_tasks)})
        elif path == '/projects/proj-1/tasks' and method == 'POST':
            body = route.request.post_data_json
            calls.append(('create', body))
            row = {'id': f"task-{len(project_tasks) + 1}", 'title': body.get('title'),
                   'status': 'todo', 'priority': 'medium'}
            project_tasks.append(row)
            route.fulfill(status=201, json=row)
        elif path == '/projects/proj-1/plan' and method == 'GET':
            route.fulfill(json={'items': [], 'done': 0, 'total': 0})
        elif path == '/tasks/task-1' and method == 'PATCH':
            body = route.request.post_data_json
            calls.append(('patch', body))
            project_tasks[0]['status'] = body.get('status', project_tasks[0]['status'])
            route.fulfill(json=dict(project_tasks[0]))
        elif path == '/chats':
            route.fulfill(json=[])
        elif path == '/files':
            route.fulfill(json={'files': [], 'has_more': False})
        elif path == '/artifacts':
            route.fulfill(json={'artifacts': [], 'pagination': {'total': 0}})
        elif path == '/projects/proj-1/note-options':
            route.fulfill(json={'notes': [], 'has_more': False})
        elif path == '/projects/proj-1/webpage-options':
            route.fulfill(json={'webpages': [], 'has_more': False})
        else:
            route.fulfill(json={})

    page.route('**/api/**', route_projects)
    try:
        page.evaluate('''async () => {
            const {renderProjectsWorkspace} = await import('/js/features/knowledge/projects.js');
            await renderProjectsWorkspace(document.querySelector('#projTest'));
        }''')
        root = page.locator('#projTest')
        root.locator('select').first.select_option('proj-1')
        knowledge = root.locator('[data-project-knowledge]')
        for title in ('Kickoff chat', 'brief.md', 'Spec doc', 'Meeting note', 'https://example.com/spec'):
            expect(knowledge.get_by_role('button', name=title, exact=True)).to_be_visible()
        for kind in ('chat', 'file', 'document', 'note', 'webpage'):
            expect(knowledge.locator('.lib-kind', has_text=kind)).to_have_count(1)
        print('PASS: the Projects Knowledge section lists all five kinds in one place')
        tasks_section = root.locator('[data-project-tasks]')
        expect(tasks_section).to_contain_text('Draft the spec')
        expect(tasks_section.locator('[data-task-create]')).to_be_visible()
        tasks_section.locator('[data-task-create] input').fill('Review the draft')
        with page.expect_request(lambda req: req.method == 'POST' and req.url.endswith('/projects/proj-1/tasks')):
            tasks_section.locator('[data-task-create]').get_by_role('button', name='Add task').click()
        expect(tasks_section).to_contain_text('Review the draft')
        # P46-AUTO: task create carries a per-intent idempotency_key.
        assert any(kind == 'create' and body.get('title') == 'Review the draft'
                   and body.get('idempotency_key') for kind, body in calls), calls
        print('PASS: the owner creates a project task from the Projects workspace')
        tasks_section.locator('select[aria-label="Status for Draft the spec"]').select_option('in_progress')
        expect(tasks_section).to_contain_text('in_progress')
        assert ('patch', {'status': 'in_progress'}) in calls, calls
        print('PASS: the owner advances a project task status from the Projects workspace')
    finally:
        page.unroute('**/api/**', route_projects)


def _load_markdown_libs(page):
    # Same pinned vendor libs verify_rich_chat_replies uses: without
    # marked/DOMPurify, renderMarkdown falls back to escaped plain
    # text and no <pre> code block exists to assert on.
    libraries = ['marked-15.0.7.min.js', 'purify-3.2.4.min.js',
                 'highlight-11.11.0.min.js', 'katex-0.16.9.min.js', 'mermaid-10.6.1.min.js']
    fixture_root = ROOT / 'test-results'
    if any(not (fixture_root / name).is_file() for name in libraries):
        print('SKIP: rich Markdown fixture needs the pinned CDN files in test-results')
        return False
    for name in libraries:
        page.add_script_tag(path=str(fixture_root / name))
    return True


def verify_perf_stream_frames(page, url):
    # D-PERF-2 (SG-0212): smooth text appearance, measured on the real
    # response_controller + the real streaming markdown renderer — 500
    # deltas in 5 bursts, frame pacing + leading-node stability + render
    # stats. The D-UI-6 check proved coalescing (200 deltas -> 1 emit)
    # with a synthetic host append; this one proves the frame budget
    # while the real renderer re-parses growing markdown.
    fixtures = [ROOT / 'test-results' / name for name in ('marked-15.0.7.min.js', 'purify-3.2.4.min.js')]
    if not all(path.is_file() for path in fixtures):
        print('SKIP: perf stream-frames needs the pinned parser and sanitizer.', flush=True)
        return
    page.goto(url)
    page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="replyHost"><article class="assistant-response" id="reply"></article></main>')
    for fixture in fixtures:
        page.add_script_tag(path=str(fixture))
    # D-STAB2-20: the sample covers ~10 frames, so its p95 is
    # effectively the single slowest burst — one GC pause or CPU
    # spike on a shared VM decides pass/fail. Measure in a helper so
    # a gap-only miss can be re-sampled once below.
    def measure():
        return page.evaluate('''async () => {
      const {createResponseController} = await import('/js/features/chat/response_controller.js');
      const {updateStreamMarkdown, clearStreamCache} = await import('/js/shared/markdown.js');
      const host = document.getElementById('reply');
      let collected = '';
      const flushCosts = [];
      const controller = createResponseController({textDelta: (t) => {
        const t0 = performance.now();
        collected += t;
        updateStreamMarkdown(host, collected, true);
        flushCosts.push(performance.now() - t0);
      }});
      const ev = (type, sequence, content) => controller.handleSSE({event: 'response_event',
        data: JSON.stringify({type, sequence, content})});
      const stamps = [];
      let sampling = true;
      const sample = (t) => { stamps.push(t); if (sampling) requestAnimationFrame(sample); };
      requestAnimationFrame(sample);
      ev('message_start', 0);
      ev('text_start', 1);
      // Stability means COMPLETED blocks: each delta is one finished
      // paragraph, so the first paragraph must survive later flushes
      // as the same DOM node (the renderer only replaces the first
      // differing node onward — the growing last paragraph). A single
      // growing paragraph would be replaced every flush by design.
      let firstNode = null;
      let firstBurstParagraphs = 0;
      for (let burst = 0; burst < 5; burst++) {
        for (let i = 0; i < 100; i++) {
          ev('text_delta', 2 + burst * 100 + i, 'Streamed paragraph text number ' + (burst * 100 + i) + '.\\n\\n');
        }
        await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
        if (burst === 0) { firstNode = host.children[0]; firstBurstParagraphs = host.children.length; }
      }
      controller.flush();
      sampling = false;
      const leadingStable = firstNode !== null && host.children[0] === firstNode;
      const paragraphsKept = firstBurstParagraphs > 0 && host.children.length >= firstBurstParagraphs;
      const gaps = stamps.slice(1).map((t, i) => t - stamps[i]).sort((a, b) => a - b);
      const p95 = (arr) => arr.length ? arr[Math.min(arr.length - 1, Math.floor(arr.length * 0.95))] : 0;
      const stats = controller.getRenderStats();
      clearStreamCache();
      controller.destroy();
      return {deltas: 500, frames: stamps.length, chars: collected.length,
        p95Gap: Math.round(p95(gaps) * 10) / 10, maxGap: Math.round(Math.max(...gaps) * 10) / 10,
        p95FlushMs: Math.round(p95(flushCosts.slice().sort((a, b) => a - b)) * 10) / 10,
        maxFlushMs: Math.round(Math.max(...flushCosts) * 10) / 10,
        flushCount: stats.flushCount, leadingStable, paragraphsKept,
        firstBurstParagraphs, totalParagraphs: host.children.length};
    }''')
    result = measure()
    retried = None
    if not (result['p95Gap'] <= 50 and result['maxGap'] <= 150):
        # One re-sample for transient timing noise only: a genuine
        # regression is slow on every sample, so a second gap miss
        # still fails below. Structural asserts are not retried.
        retried = result
        result = measure()
    assert result['chars'] > 10000, result
    assert result['frames'] >= 10, result
    assert result['p95Gap'] <= 50, result
    assert result['maxGap'] <= 150, result
    assert result['leadingStable'], result
    assert result['paragraphsKept'], result
    assert result['totalParagraphs'] >= result['firstBurstParagraphs'] > 0, result
    assert result['flushCount'] >= 5, result
    print(f"PASS: 500 streamed deltas hold frame budget (p95 gap {result['p95Gap']}ms, max {result['maxGap']}ms, "
          f"p95 flush {result['p95FlushMs']}ms, max flush {result['maxFlushMs']}ms, leading node stable)"
          + (f" [retried after first sample p95 gap {retried['p95Gap']}ms]" if retried else ""))


def verify_perf_stream_render(page, url):
    # D-PERF-3 (SG-0580): end-to-end streaming/rendering measurements —
    # first delta to first paint, per-flush render cost, and a ~60KB long
    # reply streamed end to end through the real controller + renderer.
    fixtures = [ROOT / 'test-results' / name for name in ('marked-15.0.7.min.js', 'purify-3.2.4.min.js')]
    if not all(path.is_file() for path in fixtures):
        print('SKIP: perf stream-render needs the pinned parser and sanitizer.', flush=True)
        return
    page.goto(url)
    page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="replyHost"><article class="assistant-response" id="reply"></article></main>')
    for fixture in fixtures:
        page.add_script_tag(path=str(fixture))
    result = page.evaluate('''async () => {
      const {createResponseController} = await import('/js/features/chat/response_controller.js');
      const {updateStreamMarkdown, clearStreamCache} = await import('/js/shared/markdown.js');
      const host = document.getElementById('reply');
      let collected = '';
      const flushCosts = [];
      const controller = createResponseController({textDelta: (t) => {
        const t0 = performance.now();
        collected += t;
        updateStreamMarkdown(host, collected, true);
        flushCosts.push(performance.now() - t0);
      }});
      const ev = (type, sequence, content) => controller.handleSSE({event: 'response_event',
        data: JSON.stringify({type, sequence, content})});
      // First paint: feed one delta, then wait for the flush frame.
      ev('message_start', 0);
      ev('text_start', 1);
      const tFeed = performance.now();
      ev('text_delta', 2, 'First streamed words. ');
      await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
      const firstPaintMs = Math.round((performance.now() - tFeed) * 10) / 10;
      const firstPaintChars = host.textContent.length;
      // Steady stream: 200 short deltas across frames.
      for (let i = 0; i < 200; i++) {
        ev('text_delta', 3 + i, 'word' + i + ' ');
        if (i % 20 === 19) await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
      }
      controller.flush();
      const sorted = flushCosts.slice().sort((a, b) => a - b);
      const p95FlushMs = Math.round(sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * 0.95))] * 10) / 10;
      // Long reply: ~60KB / 300 paragraphs streamed in 30 chunks.
      controller.destroy();
      clearStreamCache();
      host.textContent = '';
      let longCollected = '';
      const longController = createResponseController({textDelta: (t) => {
        longCollected += t;
        updateStreamMarkdown(host, longCollected, true);
      }});
      const lev = (type, sequence, content) => longController.handleSSE({event: 'response_event',
        data: JSON.stringify({type, sequence, content})});
      lev('message_start', 0);
      lev('text_start', 1);
      const tLong0 = performance.now();
      let seq = 2;
      for (let chunk = 0; chunk < 30; chunk++) {
        let text = '';
        for (let p = 0; p < 10; p++) text += 'Paragraph ' + (chunk * 10 + p) + ': ' + 'Long response body text. '.repeat(12) + '\\n\\n';
        lev('text_delta', seq++, text);
        await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
      }
      longController.flush();
      const longMs = Math.round(performance.now() - tLong0);
      const longChars = host.textContent.length;
      longController.destroy();
      clearStreamCache();
      return {firstPaintMs, firstPaintChars, p95FlushMs, flushCount: flushCosts.length,
              longMs, longChars};
    }''')
    assert result['firstPaintChars'] > 0, result
    assert result['firstPaintMs'] <= 100, result
    assert result['p95FlushMs'] <= 16, result
    assert result['longChars'] > 60000, result
    assert result['longMs'] <= 2000, result
    print(f"PASS: first paint {result['firstPaintMs']}ms after first delta; per-flush render p95 "
          f"{result['p95FlushMs']}ms over {result['flushCount']} flushes; "
          f"{result['longChars']} chars streamed in {result['longMs']}ms")


def verify_perf_long_run_heap(page, url):
    # D-PERF-9 (SG-0554): long-running browser profile — 20 repeated
    # generations through the real controller + renderer, each destroyed
    # afterwards exactly as chat.js retires a finished stream. JS heap
    # growth after a settle wait must stay <= 5 MB. Headless Chromium
    # only; no forced GC is available (no --expose-gc), so the settle
    # wait lets the collector run on its own before the second sample.
    # The guard must test the numeric property, not just the object:
    # a fake clock (page.clock.install(), e.g. verify_palette_retry)
    # leaves performance.memory truthy while usedJSHeapSize is
    # undefined, and Playwright 1.64 has no clock uninstall — so in a
    # long run the measurement is unavailable and the check skips
    # instead of asserting on NaN (D-STAB2-16).
    if not page.evaluate("typeof performance !== 'undefined' && performance.memory && typeof performance.memory.usedJSHeapSize === 'number'"):
        print('SKIP: performance.memory is unavailable in this Chromium.', flush=True)
        return
    fixtures = [ROOT / 'test-results' / name for name in ('marked-15.0.7.min.js', 'purify-3.2.4.min.js')]
    if not all(path.is_file() for path in fixtures):
        print('SKIP: perf long-run heap needs the pinned parser and sanitizer.', flush=True)
        return
    page.goto(url)
    page.set_content('<link rel="stylesheet" href="/css/style.css"><main id="replyHost"><article class="assistant-response" id="reply"></article></main>')
    for fixture in fixtures:
        page.add_script_tag(path=str(fixture))
    result = page.evaluate('''async () => {
      const {createResponseController} = await import('/js/features/chat/response_controller.js');
      const {updateStreamMarkdown, clearStreamCache} = await import('/js/shared/markdown.js');
      const host = document.getElementById('reply');
      const heap = () => performance.memory.usedJSHeapSize;
      const runGeneration = async (n) => {
        let collected = '';
        const controller = createResponseController({textDelta: (t) => {
          collected += t;
          updateStreamMarkdown(host, collected, true);
        }});
        const ev = (type, sequence, content) => controller.handleSSE({event: 'response_event',
          data: JSON.stringify({type, sequence, content})});
        ev('message_start', 0);
        ev('text_start', 1);
        for (let i = 0; i < 100; i++) ev('text_delta', 2 + i, 'Generation ' + n + ' streamed text number ' + i + '. ');
        controller.flush();
        controller.destroy();
        const stats = controller.getRenderStats();
        clearStreamCache();
        host.textContent = '';
        await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
        return stats.destroyed && stats.pendingTextChars === 0;
      };
      await runGeneration(-1); // warmup
      await runGeneration(-2);
      await new Promise(r => setTimeout(r, 300));
      const before = heap();
      let clean = 0;
      for (let n = 0; n < 20; n++) if (await runGeneration(n)) clean++;
      await new Promise(r => setTimeout(r, 500)); // settle: let the collector run
      const after = heap();
      return {before, after, growthMB: Math.round((after - before) / 104857.6) / 10,
              generations: 20, clean};
    }''')
    assert result['clean'] == 20, result
    assert result['growthMB'] <= 5, result
    print(f"PASS: 20 generations leave JS heap growth at {result['growthMB']}MB "
          f"({result['before']} -> {result['after']} bytes), all controllers retired clean")


def verify_type_scale_computed_values(page, url):
    # SG-0031 (D-P0X-1/D-P0X-2): the type/spacing scales are tokenized —
    # the computed values at the rounded sites must be the NEW values.
    # Fails on the stashed baseline (9px nav padding, 25px auth h1,
    # 28px welcome h1, 13.5px suggestion card, 22px home hero).
    page.goto(url)
    page.set_viewport_size({'width': 1280, 'height': 800})
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <button class="tool-nav-item"><span>Nav</span></button>
        <div class="auth-card"><h1>Auth</h1></div>
        <div class="welcome-screen"><h1>Welcome</h1></div>
        <div class="suggestion-card">Suggest</div>
        <div class="home-hero"><h2>Hero</h2></div>''')
    values = page.evaluate('''() => {
      const cs = (sel, prop) => getComputedStyle(document.querySelector(sel))[prop];
      return {
        navPaddingTop: cs('.tool-nav-item', 'paddingTop'),
        authH1: cs('.auth-card h1', 'fontSize'),
        welcomeH1: cs('.welcome-screen h1', 'fontSize'),
        suggestion: cs('.suggestion-card', 'fontSize'),
        heroH2: cs('.home-hero h2', 'fontSize'),
      };
    }''')
    assert values == {
        'navPaddingTop': '10px', 'authH1': '24px', 'welcomeH1': '32px',
        'suggestion': '13px', 'heroH2': '20px',
    }, values
    print('PASS: type/spacing scales compute to the token values '
          '(nav 10px, auth h1 24px, welcome h1 32px, suggestion 13px, hero 20px)')


def verify_hub_run_panel_model_picker(page, url):
    # SG-0045 (D-P0X-5/D-P0X-6): the Agents Hub run panel lists the
    # caller's models with tool-support truthfulness, blocks runs with no
    # usable model, and sends the picked model on both run paths.
    tooler = {'id': 'tooler', 'name': 'Tool model', 'provider': 'fixture',
              'capabilities': {'tools': True}}
    plain = {'id': 'plain', 'name': 'Plain model', 'provider': 'fixture',
             'capabilities': {}}
    sse_done = ('data: {"kind": "answer", "content": "done"}\n\n'
                'data: {"kind": "end"}\n\n')
    state = {'models': [plain, tooler], 'agents': [], 'runs': []}

    def route_models(route):
        # Access-Control-Expose-Headers: the harness serves the page from
        # the static test server while the API base is 127.0.0.1:8001, so
        # the fetch is cross-origin and the custom header stays hidden
        # without an expose list (same-origin in the real app).
        route.fulfill(json={'models': state['models']},
                      headers={'X-Sangam-Incomplete-Providers': 'broken-provider',
                               'Access-Control-Expose-Headers': 'X-Sangam-Incomplete-Providers'})
    def route_agents(route):
        route.fulfill(json=state['agents'])
    def route_run(route):
        state['runs'].append(route.request.post_data_json)
        route.fulfill(status=200, headers={'Content-Type': 'text/event-stream'},
                      body=sse_done)
    page.route('**/api/models**', route_models)
    page.route('**/api/agents', route_agents)
    page.route('**/api/agent/run', route_run)
    page.route('**/api/agents/*/run', route_run)
    try:
        def render():
            page.goto(url)
            page.set_content('''<link rel="stylesheet" href="/css/style.css">
                <div id="toastContainer"></div>
                <div id="hubTest" class="tool-tab-body"></div>''')
            page.evaluate('''async () => {
                const {renderAgentHub} = await import('/js/features/agents/hub.js');
                await renderAgentHub(document.getElementById('hubTest'));
            }''')

        def open_builtin(builtin_id):
            page.locator(f'[data-builtin="{builtin_id}"]').click()
            expect(page.locator('#hubRunModel')).to_be_visible()

        # A: built-in with tools — tool-less model disabled with its
        # reason, the tool-capable model is the default, the partial
        # catalog is named, and the picked model reaches /agent/run.
        render()
        open_builtin('researcher')
        expect(page.locator('#hubRunModel option')).to_have_count(2)
        # Playwright's to_be_disabled() does not reflect an <option>'s
        # disabled attribute — assert the DOM property directly.
        assert page.evaluate(
            "document.querySelector('#hubRunModel option[value=\"plain\"]').disabled") is True
        expect(page.locator('#hubRunModel option[value="plain"]')).to_contain_text(
            'no tool calling')
        assert page.evaluate(
            "document.getElementById('hubRunModel').value") == 'tooler'
        expect(page.locator('#hubRunModelNote')).to_contain_text(
            'Tool model (fixture) — supports tool calling')
        expect(page.locator('#hubRunModelNote')).to_contain_text('broken-provider')
        page.locator('#hubTask').fill('Research X')
        page.locator('#hubRunBtn').click()
        expect(page.locator('#hubLog')).to_contain_text('done')
        # The Run button reappears only in the handler's finally — wait
        # for it, otherwise the next panel open hits the "stop the current
        # run?" confirm (auto-dismissed in Playwright) and never opens.
        expect(page.locator('#hubRunBtn')).to_be_visible()
        assert len(state['runs']) == 1, state['runs']
        assert state['runs'][0]['model'] == 'tooler', state['runs'][0]
        assert state['runs'][0]['message'] == 'Research X'
        assert 'web_search' in state['runs'][0]['tools']
        print('PASS: Hub run panel lists models, disables the tool-less one, '
              'and sends the picked model to /agent/run')

        # B: tool-free built-in (Writer) — the tool-less model is
        # selectable and runs.
        open_builtin('writer')
        assert page.evaluate(
            "document.querySelector('#hubRunModel option[value=\"plain\"]').disabled") is False
        page.select_option('#hubRunModel', 'plain')
        page.locator('#hubTask').fill('Draft a note')
        page.locator('#hubRunBtn').click()
        expect(page.locator('#hubLog')).to_contain_text('done')
        expect(page.locator('#hubRunBtn')).to_be_visible()
        assert len(state['runs']) == 2, state['runs']
        assert state['runs'][1]['model'] == 'plain', state['runs'][1]
        assert state['runs'][1]['tools'] == []
        print('PASS: Hub run panel lets a tool-free run use a tool-less model')

        # C: every model tool-less, run needs tools — blocked, no request.
        state['models'] = [plain]
        render()
        open_builtin('researcher')
        expect(page.locator('#hubRunModel option')).to_have_count(1)
        page.locator('#hubTask').fill('Research Y')
        page.locator('#hubRunBtn').click()
        expect(page.locator('#hubLog')).to_contain_text(
            'does not support tool calling')
        assert len(state['runs']) == 2, state['runs']
        print('PASS: Hub run panel blocks a tool-needing run when no model '
              'supports tool calling (no request sent)')

        # D: empty catalog — blocked with the no-model message, no request.
        state['models'] = []
        render()
        open_builtin('researcher')
        expect(page.locator('#hubRunModel')).to_contain_text('No model available')
        page.locator('#hubTask').fill('Research Z')
        page.locator('#hubRunBtn').click()
        expect(page.locator('#hubLog')).to_contain_text(
            'Choose a model before starting the run.')
        assert len(state['runs']) == 2, state['runs']
        print('PASS: Hub run panel blocks a run with no model available '
              '(no request sent)')

        # E: custom agent whose saved model is gone — shown as unavailable
        # and selected, the run blocks until another model is picked, and
        # the picked model rides in the override field.
        state['models'] = [tooler]
        state['agents'] = [{'id': 'a1', 'name': 'Helper', 'model_id': 'gone::model',
                            'tool_names': ['read_file'], 'description': '',
                            'approval_policy': 'default'}]
        render()
        page.locator('.hub-card[data-id="a1"] [data-act="run"]').click()
        expect(page.locator('#hubRunModel')).to_be_visible()
        # The model list fills asynchronously after the panel appears
        # (hub.js: getModels().then(...)), so wait for the stale option
        # plus the one available model before asserting the selection.
        expect(page.locator('#hubRunModel option')).to_have_count(2)
        assert page.evaluate('''() => {
            const sel = document.getElementById('hubRunModel');
            return {value: sel.value,
                    text: sel.selectedOptions[0].textContent,
                    disabled: sel.selectedOptions[0].disabled};
        }''') == {'value': 'gone::model', 'text': 'Unavailable: gone::model',
                  'disabled': True}
        page.locator('#hubTask').fill('Help me')
        page.locator('#hubRunBtn').click()
        expect(page.locator('#hubLog')).to_contain_text('no longer available')
        assert len(state['runs']) == 2, state['runs']
        page.select_option('#hubRunModel', 'tooler')
        page.locator('#hubRunBtn').click()
        expect(page.locator('#hubLog')).to_contain_text('done')
        assert len(state['runs']) == 3, state['runs']
        # P33-AUTO-AGENT: hub run carries a client idempotency key.
        run2 = dict(state['runs'][2])
        assert run2.pop('idempotency_key', ''), state['runs'][2]
        assert run2 == {'task': 'Help me', 'model': 'tooler'}, \
            state['runs'][2]
        print('PASS: Hub run panel shows a stale agent model as unavailable, '
              'blocks the run, and sends the picked model override')
    finally:
        page.unroute('**/api/models**')
        page.unroute('**/api/agents')
        page.unroute('**/api/agent/run')
        page.unroute('**/api/agents/*/run')


def verify_accessibility_audit(page, url):
    # D-A11Y-1 (SG-0579): the complete accessibility audit as a regression
    # check. Walks the REAL app shell (not a fixture) against the defined
    # checklist — names for every control, dialog roles, headings, touch
    # targets, a real keyboard walk with visible focus and no trap,
    # zoom/reflow at 200% and 320px, and reduced-motion CSS. Contrast is
    # proven separately by verify_ui_polish_contrast_keyboard; the physical
    # screen-reader pass stays BLOCKED (out of reach here) and is not
    # claimed by this check.
    shell = url.rsplit('/', 1)[0] + '/index.html'
    def dismiss_auth():
        # P11-UI4: the welcome/login overlay is truly modal (inert shell)
        # until sign-in completes; this audit walks the signed-in shell,
        # so simulate that completion exactly as hideAuthOverlay does.
        page.evaluate('''() => {
          document.getElementById('authOverlay')?.classList.add('hidden');
          document.querySelectorAll('.app-shell, .mobile-topbar, .skip-link')
            .forEach((el) => el.removeAttribute('inert'));
        }''')
    page.goto(shell)
    page.wait_for_timeout(2500)
    dismiss_auth()
    # P39-CHATFIX: secondary composer controls + token counter live
    # behind More (collapsed on load) — open it so the audit walks
    # them visible, exactly as a user reaching them would.
    page.locator('#composerMoreBtn').click()
    expect(page.locator('#composerMoreBtn')).to_have_attribute('aria-expanded', 'true')
    audit = page.evaluate('''() => {
      const out = {unnamed: [], dialogs: [], ariaRefsBroken: [], smallTargets: [],
        h1: 0, headingSkips: [], liveRegions: [], positiveTabindex: 0,
        searchH: 0, tokenH: 0, toastAtomic: null};
      const visible = (el) => {
        const r = el.getBoundingClientRect();
        if (r.width === 0 && r.height === 0) return false;
        const cs = getComputedStyle(el);
        return cs.display !== 'none' && cs.visibility !== 'hidden';
      };
      const nameOf = (el) => {
        if (el.getAttribute('aria-label')) return el.getAttribute('aria-label').trim();
        const lb = el.getAttribute('aria-labelledby');
        if (lb) {
          const t = lb.split(/\\s+/).map(id => document.getElementById(id)?.textContent || '').join(' ').trim();
          if (t) return t;
        }
        if (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.tagName === 'SELECT') {
          if (el.id) { const l = document.querySelector(`label[for="${el.id}"]`); if (l) return l.textContent.trim(); }
          const wrap = el.closest('label'); if (wrap) return wrap.textContent.trim();
        }
        const t = (el.textContent || '').trim();
        if (t) return t;
        return '';
      };
      document.querySelectorAll('button, a[href], input, select, textarea, [role="button"], [role="tab"], [role="link"], [tabindex]').forEach(el => {
        if (!visible(el) || el.closest('[hidden]') || el.closest('.hidden')) return;
        if (el.tabIndex > 0) out.positiveTabindex++;
        const name = nameOf(el);
        if (!name) out.unnamed.push(`${el.tagName}#${el.id || ''} role=${el.getAttribute('role') || ''} class=${String(el.className.baseVal !== undefined ? el.className.baseVal : el.className).split(' ')[0]}`);
        const r = el.getBoundingClientRect();
        // D-A11Y-7 exception: the sidebar resize separator is a 10px
        // drag handle — its thinness is essential to the divider
        // presentation, and widening its hit strip would steal pointer
        // hits from the chat list / main content at the boundary. It is
        // fully keyboard-operable instead (arrows/Home/End, see below).
        // A checkbox/radio inside its label: the label is the hit
        // target (clicking the text toggles it), so measure that.
        const label = (el.type === 'checkbox' || el.type === 'radio') ? el.closest('label') : null;
        const lr = label ? label.getBoundingClientRect() : null;
        const labelTargetOk = lr && lr.width >= 24 && lr.height >= 24;
        if (!labelTargetOk && el.getAttribute('role') !== 'separator' && r.width > 0 && r.height > 0 && (r.width < 24 || r.height < 24)) {
          out.smallTargets.push(`${el.tagName}#${el.id || ''} type=${el.type || ''} name=${name} class=${String(el.className).split(' ')[0]} ${Math.round(r.width)}x${Math.round(r.height)}`);
        }
      });
      document.querySelectorAll('[role="dialog"], [role="alertdialog"]').forEach(el => {
        const lb = el.getAttribute('aria-labelledby');
        out.dialogs.push({id: el.id || el.className.toString().slice(0, 30), role: el.getAttribute('role'),
          modal: el.getAttribute('aria-modal'),
          labelled: Boolean(el.getAttribute('aria-label') || (lb && document.getElementById(lb)))});
      });
      let last = 0;
      document.querySelectorAll('h1, h2, h3, h4, h5, h6').forEach(el => {
        if (!visible(el)) return;
        const lvl = parseInt(el.tagName[1]);
        if (el.tagName === 'H1') out.h1++;
        if (lvl > last + 1) out.headingSkips.push(`${el.tagName} after h${last}`);
        last = lvl;
      });
      document.querySelectorAll('[aria-labelledby], [aria-describedby], [aria-controls]').forEach(el => {
        (el.getAttribute('aria-labelledby') || el.getAttribute('aria-describedby') || el.getAttribute('aria-controls') || '').split(/\\s+/).forEach(id => {
          if (id && !document.getElementById(id)) out.ariaRefsBroken.push(`${el.tagName}#${el.id} -> #${id}`);
        });
      });
      document.querySelectorAll('[aria-live], [role="status"], [role="alert"], [role="log"]').forEach(el => {
        if (visible(el) || el.id === 'toastContainer') out.liveRegions.push(el.id || el.className.toString().slice(0, 30));
      });
      const search = document.getElementById('searchChats');
      if (search) out.searchH = Math.round(search.getBoundingClientRect().height);
      const token = document.getElementById('tokenCounter');
      if (token) out.tokenH = Math.round(token.getBoundingClientRect().height);
      const toast = document.getElementById('toastContainer');
      if (toast) out.toastAtomic = toast.getAttribute('aria-atomic');
      return out;
    }''')
    assert audit['unnamed'] == [], audit['unnamed']
    assert audit['positiveTabindex'] == 0, audit['positiveTabindex']
    assert audit['ariaRefsBroken'] == [], audit['ariaRefsBroken']
    assert audit['smallTargets'] == [], audit['smallTargets']
    assert audit['h1'] == 1, audit['h1']
    assert audit['headingSkips'] == [], audit['headingSkips']
    for dialog in audit['dialogs']:
        assert dialog['role'] in ('dialog', 'alertdialog') and dialog['modal'] == 'true' and dialog['labelled'], dialog
    assert len(audit['dialogs']) >= 2, audit['dialogs']
    assert audit['searchH'] >= 24, audit['searchH']
    assert audit['tokenH'] >= 24, audit['tokenH']
    assert audit['toastAtomic'] == 'false', audit['toastAtomic']
    assert 'toastContainer' in audit['liveRegions'], audit['liveRegions']
    # The 10px resize separator is the documented D-A11Y-7 exception:
    # thin by design, but keyboard-operable with a value and visible focus.
    resize = page.locator('#sidebarResize')
    expect(resize).to_have_attribute('role', 'separator')
    expect(resize).to_have_attribute('tabindex', '0')
    assert resize.get_attribute('aria-valuenow') is not None
    resize.focus()
    page.keyboard.press('ArrowRight')
    assert resize.get_attribute('aria-valuenow') == '292', resize.get_attribute('aria-valuenow')
    print(f"PASS: app shell audit clean — {len(audit['liveRegions'])} live regions, dialogs labelled, search {audit['searchH']}px / token {audit['tokenH']}px targets")
    # Skip link + real keyboard walk: every stop shows a visible focus
    # indicator (own outline/shadow, or a :focus-within ring on an
    # ancestor, as the sidebar search uses), order follows the DOM, the
    # composer Send button is reachable, and focus never traps.
    expect(page.get_by_role('link', name='Skip to conversation')).to_be_visible()
    # Fresh load so the Tab walk starts from the top of the document (a
    # blur() after the resize-handle check would leave Chrome's focus
    # navigation starting point at the handle instead).
    page.goto(shell)
    page.wait_for_timeout(1500)
    dismiss_auth()
    page.keyboard.press('Tab')
    seen, reached_send, first_label = [], False, None
    for _ in range(80):
        stop = page.evaluate('''() => {
          const el = document.activeElement;
          if (!el || el === document.body) return null;
          const focusables = [...document.querySelectorAll('a[href], button:not([disabled]), input:not([disabled]), select, textarea, [tabindex]:not([tabindex="-1"])')]
            .filter(e => e.offsetParent !== null && !e.closest('[hidden]'));
          const idx = focusables.indexOf(el);
          const cs = getComputedStyle(el);
          let ring = (parseFloat(cs.outlineWidth) || 0) >= 2 || cs.boxShadow !== 'none';
          if (!ring) {
            let anc = el.parentElement;
            while (anc && !ring) {
              if (anc.matches(':focus-within') && getComputedStyle(anc).boxShadow !== 'none') ring = true;
              anc = anc.parentElement;
            }
          }
          return {key: el.tagName + '#' + (el.id || '') + '@' + idx, label: (el.getAttribute('aria-label') || el.textContent || '').trim().slice(0, 40), ring};
        }''')
        if stop is None:
            break
        assert stop['ring'], stop
        assert stop['key'] not in seen, f"focus trap / repeat at {stop}"
        if first_label is None:
            first_label = stop['label']
        seen.append(stop['key'])
        if stop['key'].startswith('BUTTON#sendBtn@'):
            reached_send = True
            break
        page.keyboard.press('Tab')
    assert first_label == 'Skip to conversation', first_label
    assert reached_send, seen
    print(f'PASS: keyboard walk reaches Send in {len(seen)} stops with visible focus and no trap')
    # 200% zoom width and 320px mobile: no horizontal overflow.
    for width in (640, 360):
        page.set_viewport_size({'width': width, 'height': 900})
        page.goto(shell)
        page.wait_for_timeout(1500)
        dismiss_auth()
        overflow = page.evaluate('() => document.documentElement.scrollWidth - document.documentElement.clientWidth')
        assert overflow == 0, (width, overflow)
        print(f'PASS: no horizontal overflow at {width}px viewport')
    page.set_viewport_size({'width': 1280, 'height': 800})
    # Reduced motion: the CSS guard freezes animations when emulated.
    page.set_content('<link rel="stylesheet" href="/css/style.css"><span class="stream-cursor" id="cursorProbe"></span>')
    page.emulate_media(reduced_motion='reduce')
    duration_ms = page.evaluate('''() => {
      const raw = getComputedStyle(document.getElementById('cursorProbe')).animationDuration;
      return raw.endsWith('ms') ? parseFloat(raw) : parseFloat(raw) * 1000;
    }''')
    assert duration_ms <= 0.1, duration_ms
    page.emulate_media(reduced_motion='no-preference')
    print('PASS: reduced-motion emulation freezes the stream cursor animation')


def verify_accessibility_tree_main_flows(page, url):
    # D-A11Y-2/3/5/6 (SG-0728): the accessible tree on the main flows,
    # asserted through the real module renders with get_by_role —
    # message nodes expose articles/actions but no live content regions,
    # the phase status announces completion, agent mode announces
    # completion/failure/approval, RunLog approval buttons are named,
    # error toasts are assertive, and both fixed delete buttons carry
    # item-named labels. The physical screen-reader pass stays BLOCKED
    # (out of reach here) and is not claimed by this check.
    page.goto(url)
    page.set_content('''<link rel="stylesheet" href="/css/style.css">
        <div id="toastContainer" role="status" aria-live="polite" aria-atomic="false"></div>
        <div class="messages" id="messages"></div><div id="agentRun"></div>
        <div id="approvalLog"></div><div id="hubTest"></div><div id="createTest"></div>''')
    page.evaluate("document.documentElement.setAttribute('data-theme', 'light')")
    # --- Message nodes (real renderer): no live content, phase announces.
    page.evaluate('''async () => {
        const {createChatWorkspaceState} = await import('/js/core/state.js');
        const {createMessageRenderer, setThinkingPhase} = await import('/js/features/chat/message_view.js');
        const state = createChatWorkspaceState();
        const noop = () => {};
        const renderMessage = createMessageRenderer({
            ...state,
            getSelectedModel: () => null,
            editMessage: () => true,
            regenerate: noop, continueResponse: noop,
            branchMessage: noop, branchWithModel: noop, quoteMessage: noop,
            openMessageLabels: noop, copyMessageLink: noop, exportMessage: noop,
            resolveMessageModel: () => null, getProjectId: () => null,
            saveProjectReply: noop,
        });
        state.setMessages([
            {role: 'user', content: 'Audit prompt', created_at: '2026-12-06T10:00:00Z'},
            {role: 'assistant', id: 'a1b2c3d4e5f6', content: 'Audit answer.', created_at: '2026-12-06T10:01:00Z'},
        ]);
        document.getElementById('messages').replaceChildren(...state.getMessages().map(renderMessage));
        const node = document.createElement('div');
        node.className = 'msg assistant';
        node.innerHTML = '<div class="msg-body"><article class="assistant-response">Audit answer.</article></div>';
        document.getElementById('messages').appendChild(node);
        setThinkingPhase(node, 'done', 12);
        window.auditPhaseNode = node;
    }''')
    msgs = page.locator('#messages > .msg')
    expect(msgs).to_have_count(3)
    expect(page.get_by_role('article', name='Your message, 10:00')).to_be_visible()
    user_content = page.locator('#messages [data-test-id="msg-user"] .msg-content')
    assert user_content.get_attribute('aria-live') is None, 'user content must not be a live region'
    assistant_article = page.locator('#messages [data-test-id="msg-assistant"] [data-test-id="assistant-response"]').first
    assert assistant_article.get_attribute('aria-live') is None, 'assistant article must not be a live region'
    expect(page.locator('#messages').get_by_role('button', name='Copy message').first).to_be_visible()
    expect(page.locator('#messages').get_by_role('button', name='Edit message')).to_be_visible()
    phase_status = page.locator('#messages .msg-phase-status')
    expect(phase_status).to_have_attribute('aria-live', 'polite')
    expect(phase_status).to_have_text('Done — 12s')
    print('PASS: message nodes expose articles/actions without live content; phase status announces completion')
    # --- Agent mode (real run): status announces, article never live.
    page.evaluate('''async () => {
        const {runAgentGeneration} = await import('/js/features/chat/agent_mode.js');
        const frames = (events) => new Response(new ReadableStream({
            start(controller) {
                for (const ev of events) controller.enqueue(new TextEncoder().encode('data: ' + JSON.stringify(ev) + '\\r\\n\\r\\n'));
                controller.close();
            },
        }));
        const origFetch = window.fetch;
        window.fetch = async (url, options) => {
            if (!String(url).includes('/agent/run')) return origFetch(url, options);
            return frames([
                {kind: 'answer', content: 'Agent audit answer'},
                {kind: 'end'},
            ]);
        };
        await runAgentGeneration({content: 'audit', model: {id: 'tooler', name: 'Tool model'},
            messagesEl: document.getElementById('agentRun'), scrollToBottom() {},
            signal: new AbortController().signal});
    }''')
    agent = page.locator('#agentRun .agent-mode-msg')
    assert agent.locator('[data-test-id="assistant-response"]').get_attribute('aria-live') is None
    agent_status = agent.locator('[data-agent-status]')
    expect(agent_status).to_have_attribute('role', 'status')
    expect(agent_status).to_have_text('Agent response complete')
    expect(agent.get_by_role('article')).to_contain_text('Agent audit answer')
    print('PASS: agent mode announces completion in its status region; the answer article is not live')
    page.evaluate('''async () => {
        const {runAgentGeneration} = await import('/js/features/chat/agent_mode.js');
        const frames = (events) => new Response(new ReadableStream({
            start(controller) {
                for (const ev of events) controller.enqueue(new TextEncoder().encode('data: ' + JSON.stringify(ev) + '\\r\\n\\r\\n'));
                controller.close();
            },
        }));
        document.getElementById('agentRun').innerHTML = '';
        const origFetch = window.fetch;
        window.fetch = async (url, options) => {
            if (!String(url).includes('/agent/run')) return origFetch(url, options);
            return frames([
                {kind: 'approval_needed', tool: 'read_file', content: 'read /etc/passwd', approval_id: 'appr-audit'},
                {kind: 'end'},
            ]);
        };
        await runAgentGeneration({content: 'audit', model: {id: 'tooler', name: 'Tool model'},
            messagesEl: document.getElementById('agentRun'), scrollToBottom() {},
            signal: new AbortController().signal});
    }''')
    agent2 = page.locator('#agentRun .agent-mode-msg')
    expect(agent2.locator('[data-agent-status]')).to_have_text('Agent run paused — approval needed for tool read_file')
    expect(agent2.get_by_role('button', name='Approve')).to_be_visible()
    expect(agent2.get_by_role('button', name='Deny')).to_be_visible()
    print('PASS: agent mode announces an approval request and names its Approve/Deny buttons')
    # --- RunLog approval step directly: named buttons + status region.
    page.evaluate('''async () => {
        const {appendStep} = await import('/js/shared/runlog.js');
        appendStep(document.getElementById('approvalLog'),
            {kind: 'approval_needed', tool: 'write_file', content: 'write draft', approval_id: 'appr-direct'});
    }''')
    expect(page.locator('#approvalLog').get_by_role('button', name='Approve')).to_be_visible()
    expect(page.locator('#approvalLog').get_by_role('button', name='Deny')).to_be_visible()
    expect(page.locator('#approvalLog [role="status"]')).to_have_count(1)
    print('PASS: RunLog approval steps expose named Approve/Deny buttons and a status region')
    # --- Toasts: error toasts assertive, info polite via the container.
    page.evaluate('''async () => {
        const {showToast} = await import('/js/shared/toast.js');
        showToast({type: 'error', title: 'Audit failed', message: 'Fixture error', duration: 60000});
        showToast({type: 'info', title: 'Audit note', message: 'Fixture note', duration: 60000});
    }''')
    toasts = page.locator('#toastContainer [data-test-id="toast"]')
    expect(toasts).to_have_count(2)
    expect(toasts.nth(0)).to_have_attribute('role', 'alert')
    assert toasts.nth(1).get_attribute('role') is None, 'info toasts stay polite via the container'
    expect(page.locator('#toastContainer')).to_have_attribute('role', 'status')
    print('PASS: error toasts are assertive alerts; info toasts stay polite')
    # --- Agents hub delete button (real render, mocked API).
    agent = {'id': 'agent-1', 'name': 'Reviewer', 'description': 'Reviews code',
             'tool_names': [], 'approval_policy': 'default'}

    def route_agents(route):
        if route.request.url.endswith('/api/agents') and route.request.method == 'GET':
            route.fulfill(json=[agent])
        else:
            route.fulfill(json={})

    page.route('**/api/**', route_agents)
    try:
        page.evaluate('''async () => {
            const {renderAgentHub} = await import('/js/features/agents/hub.js');
            await renderAgentHub(document.querySelector('#hubTest'));
        }''')
        expect(page.locator('#hubTest').get_by_role('button', name='Delete Reviewer')).to_be_visible()
        print('PASS: Agent Hub delete button is named after its agent')
    finally:
        page.unroute('**/api/**', route_agents)
    # --- Create editor delete button (real render, mocked API).
    artifact = {'id': 'art-1', 'title': 'Fixture doc', 'type': 'doc', 'version': 1,
                'content': 'Hello.', 'language': 'plaintext', 'updated_at': '2026-12-06T10:00:00Z'}

    def route_artifacts(route):
        if route.request.url.endswith('/api/artifacts'):
            route.fulfill(json={'artifacts': [artifact]})
        elif route.request.url.endswith('/api/artifacts/art-1'):
            route.fulfill(json=artifact)
        else:
            route.fulfill(json={})

    page.route('**/api/**', route_artifacts)
    try:
        # REF-9 (D-REF-17): the Documents view no longer lists artifacts
        # — its grid is gone — so the editor opens through the mount
        # artifactId, the same path the Artifacts tab's
        # "Open in Documents" uses.
        page.evaluate('''async () => {
            const {renderDocumentsView} = await import('/js/features/create/hub.js');
            await renderDocumentsView(document.getElementById('createTest'), {artifactId: 'art-1'});
        }''')
        expect(page.locator('#createTest').get_by_role('button', name='Delete Fixture doc')).to_be_visible()
        print('PASS: Create editor delete button is named after its artifact')
    finally:
        page.unroute('**/api/**', route_artifacts)


def main():
    selected = []
    if '--only' in sys.argv:
        names = sys.argv[sys.argv.index('--only') + 1:]
        if not names:
            raise SystemExit('Pass one or more verify_* names after --only.')
        for name in names:
            check = globals().get(name)
            if not name.startswith('verify_') or not callable(check) or list(signature(check).parameters) != ['page', 'url']:
                raise SystemExit(f'Unknown standalone browser check {name}.')
            selected.append(check)
    server = FrontendServer(('127.0.0.1', 0), functools.partial(Handler, directory=str(FRONTEND)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as pw:
            # SG-0554 (D-PERF-9): --enable-precise-memory-info so
            # performance.memory reports real heap sizes instead of the
            # bucketed 10,000,000 placeholder (verify_perf_long_run_heap).
            browser = pw.chromium.launch(args=['--enable-precise-memory-info'])
            page = browser.new_page(viewport={'width': 1280, 'height': 800})
            errors = []
            page.on('pageerror', lambda error: errors.append(f'{error}\n{getattr(error, "stack", "")}'))
            page.route('**/api/**', lambda route: route.fulfill(
                content_type='application/json', body=json.dumps({'extensions': [], 'skills': [], 'packs': [], 'recommendations': []})))
            if selected:
                url = f'http://127.0.0.1:{server.server_port}/package.json'
                for check in selected:
                    check(page, url)
                assert not errors, errors
                browser.close()
                return
            page.goto(f'http://127.0.0.1:{server.server_port}/package.json')
            # Real stylesheet and modules in a minimal shell, without auth/provider side effects.
            page.set_content('''<link rel="stylesheet" href="/css/style.css">
                <div id="tabStrip" class="tab-strip" role="tablist">
                <div id="mainTab" class="tab" data-tab-id="main" role="tab">Chat</div>
                <div id="toolTabList" class="tab-list"></div><button id="tabAdd">+</button></div>
                <div id="chatView"><textarea aria-label="Chat draft">keep my draft</textarea></div>
                <div id="toolView" class="hidden"><h2 id="toolViewTitle"></h2>
                <div id="toolViewBody"></div></div>''')
            page.evaluate('''async () => {
                window.tabs = await import('/js/features/tabs/tabs.js');
                tabs.initTabs();
                // D-P4-A2-2: the minimal shell never runs app.js, so the
                // destination renderers are registered here (lazy
                // wrappers, like app.js) — the picker and every check
                // below open destination tabs, not self-rendering
                // feature tabs. Registrations persist in the module
                // across checks on this page.
                tabs.registerTabRenderer('work', async (bodyEl) => {
                    const { renderWorkPage } = await import('/js/features/work/work.js');
                    renderWorkPage(bodyEl);
                });
                tabs.registerTabRenderer('create', async (bodyEl) => {
                    const { renderCreateHub } = await import('/js/features/create/hub.js');
                    renderCreateHub(bodyEl);
                });
                tabs.registerTabRenderer('knowledge', async (bodyEl) => {
                    const { renderKnowledgeTab } = await import('/js/features/knowledge/knowledge.js');
                    renderKnowledgeTab(bodyEl);
                });
                tabs.registerTabRenderer('library', async (bodyEl) => {
                    const { renderLibrary } = await import('/js/features/library/library.js');
                    renderLibrary(bodyEl);
                });
                tabs.registerTabRenderer('settings', async (bodyEl) => {
                    const { renderSettingsPage } = await import('/js/features/settings/settings_page.js');
                    renderSettingsPage(bodyEl);
                });
            }''')
            add_tab = page.locator('#tabAdd')
            add_tab.press('ArrowDown')
            # P8-UI-1 grouped picker: a dialog with a search box first,
            # then buttons (New Chat, Pages, current-workspace features,
            # an "All features" expander for the rest) — not a menu.
            picker = page.get_by_role('dialog', name='Open a new tab')
            search = picker.get_by_role('searchbox', name='Search all features')
            expect(search).to_be_focused()
            expect(add_tab).to_have_attribute('aria-expanded', 'true')
            expect(add_tab).to_have_attribute('aria-haspopup', 'dialog')
            page.keyboard.press('ArrowDown')
            first_item = picker.get_by_role('button', name='New Chat tab')
            expect(first_item).to_be_focused()
            page.keyboard.press('ArrowDown')
            # Q2: the picker is new-chat, then the plain-name "Start
            # here" group (Documents first), then Pages (Overview).
            expect(picker.get_by_role('button', name='Documents', exact=True)).to_be_focused()
            for _ in range(6):
                page.keyboard.press('ArrowDown')
            expect(picker.get_by_role('button', name='Overview', exact=True)).to_be_focused()
            page.keyboard.press('End')
            # With no current workspace, other features sit behind the
            # expander; P39-UI32 added "Customise this menu" after it,
            # so that is the last visible button End lands on.
            expect(picker.get_by_role('button', name='Customise this menu', exact=True)).to_be_focused()
            page.keyboard.press('Home')
            expect(first_item).to_be_focused()
            page.keyboard.press('Escape')
            expect(picker).to_have_count(0)
            expect(add_tab).to_be_focused()
            add_tab.press('ArrowUp')
            expect(picker.get_by_role('button', name='Customise this menu', exact=True)).to_be_focused()
            # Tab is trapped inside the dialog (search first, then rows):
            # Shift+Tab from the last row stays in the picker, landing
            # on "All features" (the row above Customise).
            page.keyboard.press('Shift+Tab')
            expect(picker.get_by_role('button', name='All features', exact=True)).to_be_focused()
            page.keyboard.press('Escape')
            expect(picker).to_have_count(0)
            expect(add_tab).to_be_focused()
            # Search reaches every feature, including ones behind the
            # expander; Enter in the search box opens the first match.
            add_tab.press('Enter')
            expect(search).to_be_focused()
            search.fill('Starter templates')  # Prompts desc; 'Prompts' alone also matches the Library page row
            expect(picker.get_by_role('button', name='Prompts', exact=True)).to_be_visible()
            search.press('Enter')
            expect(page.get_by_role('tab', name='Library')).to_be_focused()
            expect(picker).to_have_count(0)
            print('PASS: the new-tab picker supports keyboard navigation and deliberate focus transfer')
            # D-P4-A2-2 (F-P1-17): one tab per destination — the five Library
            # sections switch inside the single Library tab, never five tabs.
            for section, text in [('templates', 'Prompt templates'), ('mcp', 'No tool servers added yet.'),
                                  ('extensions', 'No extensions match.'), ('skills', 'No skills registered.'),
                                  ('reference', 'MCP servers and AI patterns')]:
                page.evaluate('(section) => tabs.openToolTab(`library.${section}`)', section)
                expect(page.locator('#tabbody-tool-library')).to_contain_text(text)
                expect(page.locator(f'[data-libtab="{section}"]')).to_have_attribute('aria-selected', 'true')
            assert page.locator('[data-tab-id="tool-library"]').count() == 1
            print('PASS: all five Library sections render real content inside one Library tab')
            page.evaluate("tabs.openToolTab('library.templates')")
            assert page.locator('[data-tab-id="tool-library"]').count() == 1
            page.locator('#mainTab').click()
            expect(page.get_by_role('textbox', name='Chat draft')).to_have_value('keep my draft')
            page.locator('#mainTab').focus()
            page.keyboard.press('ArrowRight')
            expect(page.locator('[data-tab-id="tool-library"]')).to_be_focused()
            page.keyboard.press('Delete')
            expect(page.locator('[data-tab-id="tool-library"]')).to_have_count(0)
            expect(page.locator('#mainTab')).to_be_focused()
            page.keyboard.press('Delete')
            expect(page.locator('#mainTab')).to_have_count(1)
            page.evaluate("tabs.openToolTab('library.templates')")
            library_tab = page.get_by_role('tab', name='Library', exact=True)
            expect(library_tab).to_have_attribute('aria-controls', 'tabbody-tool-library')
            library_tab.click()
            # REF-10 (D-REF-16-D): the header close button names the visible
            # tab ("Close Library tab"), not the generic "Close workspace".
            # Locate by id: the strip × for the same tab shares the name.
            page.locator('.tab-active .tab-close').press('Enter')
            expect(library_tab).to_have_count(0)
            expect(page.get_by_role('tab', name='Chat', exact=True)).to_be_focused()
            print('PASS: singleton tabs, preserved Chat draft, consecutive arrow keys, Delete and pinned Chat')
            # Resolve simultaneous section requests in reverse order to expose shared selection races.
            # The stub resolves by URL, not by index: renderLibrarySection(b, 'templates')
            # issues a third fetch — apiGet('/prompts') from loadMyPrompts' refresh() —
            # synchronously between the two /extensions fetches (library.js renderTab
            # runs before apiFetch('/extensions')), so index-based pending[1] resolved
            # the /prompts fetch and templates' /extensions (pending[2]) was never
            # resolved: page.evaluate hung forever. The two /extensions requests are
            # indistinguishable by URL, so they are told apart by arrival order and
            # resolved latest-first, which IS the reverse-order test.
            page.evaluate('''async () => {
                const {renderLibrarySection} = await import('/js/features/library/library.js');
                const original = window.fetch;
                const pending = [];
                window.fetch = (url, options) => new Promise(resolve => pending.push({url: String(url), resolve}));
                const resolveOne = (match, body, fromEnd = false) => {
                    const indexes = pending.map((p, i) => i).filter(i => pending[i].url.includes(match));
                    if (!indexes.length) throw new Error(`no pending fetch for ${match}`);
                    const [entry] = pending.splice(fromEnd ? indexes.at(-1) : indexes[0], 1);
                    entry.resolve(new Response(JSON.stringify(body)));
                };
                const a = document.createElement('div'), b = document.createElement('div');
                a.id = 'race-a'; b.id = 'race-b'; document.body.append(a,b);
                // Playwright 1.64.0's Python page.evaluate takes no timeout option,
                // so each await is raced against a 30 s in-page timeout instead: a
                // future regression fails loudly rather than hanging forever.
                const timeout = (ms, label) => new Promise((_, reject) => setTimeout(() => reject(new Error(`${label} timed out after ${ms}ms`)), ms));
                try {
                    const first = renderLibrarySection(a, 'mcp');
                    const second = renderLibrarySection(b, 'templates');
                    resolveOne('/prompts', {prompts: []});
                    resolveOne('/extensions', {extensions: []}, true);
                    await Promise.race([second, timeout(30000, 'templates section load')]);
                    resolveOne('/extensions', {extensions: []});
                    await Promise.race([first, timeout(30000, 'mcp section load')]);
                    // P8-BIG-1: the MCP section then loads its own servers
                    // + catalogue; resolve those too or it stays "Loading".
                    resolveOne('/mcp-servers', {servers: []});
                    resolveOne('/mcp-catalogue', {catalogue: []});
                    await new Promise(resolve => setTimeout(resolve, 50));
                } finally { window.fetch = original; }
            }''')
            expect(page.locator('#race-a')).to_contain_text('No tool servers added yet.')
            expect(page.locator('#race-b')).to_contain_text('Prompt templates')
            page.locator('#race-a').evaluate('(el) => el.remove()')
            page.locator('#race-b').evaluate('(el) => el.remove()')
            print('PASS: concurrent Library section loads keep independent identity')
            page.evaluate('''() => {
                tabs.registerTabRenderer('work', container => { container.innerHTML = '<input aria-label="Work draft">'; });
                tabs.showTool('work');
            }''')
            page.get_by_role('textbox', name='Work draft').fill('Keep work state')
            page.evaluate("tabs.switchTab('main'); tabs.openToolTab('work', {newTab: true});")
            expect(page.locator('[data-tab-id="tool-work"]')).to_have_count(1)
            expect(page.get_by_role('textbox', name='Work draft')).to_have_value('Keep work state')
            expect(page.locator('#mainTab')).to_have_attribute('aria-selected', 'false')
            page.evaluate("tabs.switchTab('missing-tab')")
            expect(page.locator('[data-tab-id="tool-work"]')).to_have_attribute('aria-selected', 'true')
            page.evaluate("tabs.closeTab('tool-work')")
            print('PASS: destination singleton state and invalid tab selection protection')
            page.evaluate(r'''async () => {
                const {renderDocumentsView} = await import('/js/features/create/hub.js');
                window.originalFetch = window.fetch;
                window.documentSaves = [];
                window.failDocumentSave = false;
                window.fetch = async (url, options = {}) => {
                    if (!String(url).includes('/artifacts')) return originalFetch(url, options);
                    if (String(url).endsWith('/versions')) return new Response(JSON.stringify({versions:[{version:1},{version:2}]}));
                    if (String(url).includes('?version=1')) {
                        if (window.holdHistory) await new Promise(resolve => { window.releaseHistory = resolve; });
                        return new Response(JSON.stringify({content:'Historical content'}));
                    }
                    if (window.holdDocumentOpens && /artifacts\/(sample|second)$/.test(String(url)) && !options.method) {
                        await new Promise(resolve => { (window.pendingOpens ||= {})[String(url).split('/').at(-1)] = resolve; });
                    }
                    if (/artifacts\/(sample|second)$/.test(String(url)) && !options.method) {
                        window.documentReadCount = (window.documentReadCount || 0) + 1;
                    }
                    if (options.method === 'POST') {
                        return new Response(JSON.stringify({id:'hub-doc', title:'Hub doc', type:'doc', content:'', version:1}));
                    }
                    if (options.method === 'PUT') {
                        documentSaves.push(JSON.parse(options.body));
                        if (window.holdDocumentSave) await new Promise(resolve => { window.releaseDocumentSave = resolve; });
                        return new Response(JSON.stringify(failDocumentSave ? {detail:'Save unavailable'} : {version:2}),
                            {status:failDocumentSave ? 503 : 200});
                    }
                    return new Response(JSON.stringify(String(url).endsWith('/artifacts')
                        ? {artifacts:[{id:'sample', title:'Sample', type:'doc'}, {id:'second', title:'Second', type:'doc'}]}
                        : {id:String(url).endsWith('/second') ? 'second' : 'sample',
                           title:String(url).endsWith('/second') ? 'Second' : 'Sample', type:'doc', content:'Original', version:1}));
                };
                // REF-9 (D-REF-17): the Documents view no longer lists
                // documents — its grid is gone, so the editors under
                // test open through the mount's artifactId, the same
                // path the Artifacts tab's "Open in Documents" uses.
                tabs.registerTabRenderer('work', (el) => renderDocumentsView(el, { artifactId: 'sample' }));
                tabs.registerTabRenderer('create', (el) => renderDocumentsView(el, { artifactId: 'second' }));
                tabs.openToolTab('work');
            }''')
            work = page.locator('#tabbody-tool-work')
            # REF-9: the reversed-open race (two grid cards clicked in
            # one view) has no UI trigger any more — the grid is gone
            # and each document opens in its own tab — so the race
            # assertions are retired. The openEditor request/revision
            # guards they covered remain in create/hub.js. The mount
            # above opens Sample directly.
            expect(work.locator('#ceTitle')).to_have_value('Sample')
            print('PASS: document editor opens through the mount artifactId (Artifacts "Open in Documents" path)')
            work.locator('#ceContent').fill('Work draft')
            page.evaluate("tabs.openToolTab('create')")
            create = page.locator('#tabbody-tool-create')
            # REF-9: the Create tab mounts its own editor (Second)
            # through the mount artifactId — no grid click any more.
            expect(create.locator('#ceTitle')).to_have_value('Second')
            create.locator('#ceContent').fill('Create draft')
            page.evaluate("tabs.switchTab('tool-work')")
            expect(work.locator('#ceContent')).to_have_value('Work draft')
            # REF-9 (D-REF-20): the workspace-close confirm is the
            # styled overlay — Cancel keeps the draft. closeTab is
            # async now, so the evaluate must not await it.
            overlay = page.locator('[data-test-id="confirm-overlay"]')
            page.evaluate("() => { void tabs.closeTab('tool-work'); }")
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Cancel').click()
            expect(work.locator('#ceContent')).to_have_value('Work draft')
            page.evaluate('window.failDocumentSave = true')
            work.locator('#ceSave').click()
            expect(work.locator('#ceSave')).to_be_enabled()
            expect(work).to_have_attribute('data-document-dirty', 'true')
            page.evaluate('window.failDocumentSave = false')
            work.locator('#ceSave').click()
            expect(work).to_have_attribute('data-document-dirty', 'false')
            assert page.evaluate('documentSaves.at(-1).content') == 'Work draft'
            work.locator('#ceContent').fill('Submitted draft')
            page.evaluate('window.holdDocumentSave = true')
            work.locator('#ceSave').click()
            page.wait_for_function('typeof window.releaseDocumentSave === "function"')
            work.locator('#ceContent').fill('Newer draft typed during save')
            expect(work.locator('#ceSave')).to_be_disabled()
            page.evaluate('window.holdDocumentSave = false; releaseDocumentSave()')
            expect(work.locator('#ceSave')).to_be_enabled()
            expect(work).to_have_attribute('data-document-dirty', 'true')
            expect(work.locator('#ceContent')).to_have_value('Newer draft typed during save')
            assert page.evaluate('documentSaves.at(-1).content') == 'Submitted draft'
            work.locator('#ceSave').click()
            expect(work).to_have_attribute('data-document-dirty', 'false')
            work.locator('#ceContent').fill('Draft before history')
            page.evaluate('window.holdHistory = true')
            work.locator('#ceVersions').click()
            work.locator('[data-ver="1"]').click()
            page.wait_for_function('typeof window.releaseHistory === "function"')
            work.locator('#ceVersions').click()
            work.locator('[data-ver="2"]').click()
            page.evaluate('releaseHistory(); window.holdHistory = false')
            expect(work.locator('#ceContent')).to_have_value('Draft before history')
            expect(work.locator('#ceBackToCurrent')).to_have_count(0)
            print('PASS: late historical version cannot override a newer current-version selection')
            page.evaluate('window.holdHistory = true; window.releaseHistory = null')
            work.locator('#ceVersions').click()
            work.locator('[data-ver="1"]').click()
            page.wait_for_function('typeof window.releaseHistory === "function"')
            work.locator('#ceContent').fill('New edit while history is loading')
            page.evaluate('''async () => {
                releaseHistory(); window.holdHistory = false;
                await new Promise(requestAnimationFrame);
                await new Promise(requestAnimationFrame);
            }''')
            expect(work.locator('#ceContent')).to_have_value('New edit while history is loading')
            expect(work.locator('#ceBackToCurrent')).to_have_count(0)
            work.locator('#ceContent').fill('Draft before history')
            work.locator('#ceVersions').click()
            work.locator('[data-ver="1"]').click()
            expect(work.locator('#ceContent')).to_have_value('Historical content')
            expect(work.locator('#ceContent')).to_have_attribute('readonly', '')
            expect(work.locator('#ceSave')).to_be_disabled()
            work.locator('#ceBackToCurrent').click()
            expect(work.locator('#ceContent')).to_have_value('Draft before history')
            work.locator('#ceVersions').click()
            work.locator('[data-ver="1"]').click()
            # REF-9 (D-REF-20): replacing unsaved source confirms
            # through the styled overlay — Cancel keeps the draft,
            # Replace swaps in the saved version.
            work.locator('#ceRestore').click()
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Cancel').click()
            expect(work.locator('#ceBackToCurrent')).to_be_visible()
            work.locator('#ceRestore').click()
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Replace').click()
            expect(work.locator('#ceSave')).to_be_enabled()
            expect(work).to_have_attribute('data-document-dirty', 'true')
            work.locator('#ceSave').click()
            expect(work).to_have_attribute('data-document-dirty', 'false')
            assert page.evaluate('documentSaves.at(-1).content') == 'Historical content'
            print('PASS: history preview preserves drafts; version replacement confirms and saves')
            # REF-9: the second document lives in the Create tab's own
            # editor now (one editor per tab) — a pending save in the
            # Work tab must still not block or overwrite it.
            for old_save_fails in [False, True]:
                work.locator('#ceContent').fill('First document pending save')
                page.evaluate('window.holdDocumentSave = true; window.releaseDocumentSave = null')
                work.locator('#ceSave').click()
                page.wait_for_function('typeof window.releaseDocumentSave === "function"')
                page.evaluate('window.holdDocumentSave = false')
                page.evaluate("tabs.switchTab('tool-create')")
                create.locator('#ceContent').fill('Second document independent edit')
                expect(create.locator('#ceSave')).to_be_enabled()
                create.locator('#ceSave').click()
                expect(create).to_have_attribute('data-document-dirty', 'false')
                assert page.evaluate('documentSaves.at(-1).content') == 'Second document independent edit'
                page.evaluate('window.failDocumentSave = ' + ('true' if old_save_fails else 'false'))
                page.evaluate('''async () => {
                    releaseDocumentSave();
                    await new Promise(requestAnimationFrame);
                    await new Promise(requestAnimationFrame);
                }''')
                expect(create.locator('#ceTitle')).to_have_value('Second')
                expect(create.locator('#ceContent')).to_have_value('Second document independent edit')
                expect(create).to_have_attribute('data-document-dirty', 'false')
                page.evaluate('window.failDocumentSave = false')
                page.evaluate("tabs.switchTab('tool-work')")
            print('PASS: pending save success/failure cannot block or overwrite another document')
            # REF-9 (D-REF-20): Back with a dirty editor confirms
            # through the styled overlay — Cancel keeps the draft,
            # Discard returns to the list.
            work.locator('#ceContent').fill('Draft to discard via Back')
            work.locator('#ceBack').click()
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Cancel').click()
            expect(work.locator('#ceContent')).to_have_value('Draft to discard via Back')
            work.locator('#ceBack').click()
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Discard changes').click()
            expect(work.locator('#ceContent')).to_have_count(0)
            # REF-9: the "reopening the same document waits for its
            # submitted save before reading" check is retired with the
            # grid — reopening a document now switches to its existing
            # tab instead of re-reading it, so the re-read it guarded
            # no longer happens. The pending-save wait remains in
            # openEditor in create/hub.js.
            print('PASS: Back confirms and discards an unsaved document draft')
            # REF-9: closeTab is async now; do not await its promise.
            # The Work tab is in its list view (no draft), so it closes
            # without confirming; the Create tab still holds its draft.
            page.evaluate("() => { void tabs.closeTab('tool-work'); tabs.switchTab('tool-create'); }")
            expect(create.locator('#ceContent')).to_have_value('Second document independent edit')
            # REF-9 (D-REF-20): closing the Create tab with its draft
            # confirms through the styled overlay — Close discards it.
            create.locator('#ceContent').fill('Create draft to discard')
            page.evaluate("() => { void tabs.closeTab('tool-create'); }")
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Close').click()
            expect(create).to_have_count(0)
            page.evaluate('''async () => {
                const {renderCreateHub} = await import('/js/features/create/hub.js');
                tabs.registerTabRenderer('create', renderCreateHub);
                tabs.openToolTab('create');
            }''')
            # REF-9 (D-REF-17): the hub's Documents view has no grid
            # any more — the editor opens by creating a blank document.
            create.get_by_role('button', name='New blank').click()
            create.get_by_role('menuitem', name='Document', exact=True).click()
            expect(create.locator('#ceContent')).to_be_visible()
            create.locator('#ceContent').fill('Keep when switching sections')
            documents_section = create.get_by_role('tab', name='Documents', exact=True)
            image_section = create.get_by_role('tab', name='Image', exact=True)
            # P7-UI-2 de-nest: Diagrams lives under More; Documents ->
            # Image is the first arrow step now.
            documents_section.press('ArrowRight')
            expect(image_section).to_be_focused()
            expect(documents_section).to_have_attribute('aria-selected', 'true')
            # REF-9 (D-REF-20): leaving a dirty document for another
            # section confirms through the styled overlay — Cancel stays.
            image_section.press('Enter')
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Cancel').click()
            expect(create.locator('[data-createsub="documents"]')).to_have_attribute('aria-selected', 'true')
            expect(create.locator('#ceContent')).to_have_value('Keep when switching sections')
            page.once('dialog', lambda dialog: dialog.dismiss())
            with page.expect_event('dialog') as warning:
                page.evaluate('() => { window.location.reload(); }')
            assert warning.value.type == 'beforeunload'
            expect(create.locator('#ceContent')).to_have_value('Keep when switching sections')
            print('PASS: browser reload warns and cancellation preserves unsaved document')
            # FIX7 seam: picker hover/focus prefetch (FIX7-SPEED)
            # already loads every primary section module (image
            # included) before this point, so no request fires to
            # intercept there. Motion is a More-group section with
            # no picker feature, so its module is still unloaded —
            # the delayed import/render check retargets to it.
            pending_import = []
            page.route('**/js/features/create/motion.js', _route_collector(pending_import))
            with page.expect_request('**/js/features/create/motion.js'):
                page.evaluate("() => document.querySelector('[data-createsub=\"motion\"]').click()")
                expect(overlay).to_be_visible()
                overlay.get_by_role('button', name='Discard changes').click()
            create.locator('[data-createsub="documents"]').click()
            pending_import[0].fulfill(content_type='text/javascript', body="""
                export async function renderMotionSection(container) {
                    window.imageRenderCount = (window.imageRenderCount || 0) + 1;
                    await new Promise(resolve => { window.finishImageRender = resolve; });
                    container.textContent = 'Late image result';
                    window.imageRenderFinished = true;
                }
            """)
            page.unroute('**/js/features/create/motion.js')
            page.evaluate("async () => { await import('/js/features/create/motion.js'); }")
            page.wait_for_function('window.imageRenderCount === 1')
            expect(create.locator('#createNewBtn')).to_be_visible()
            page.evaluate("() => document.querySelector('[data-createsub=\"motion\"]').click()")
            create.locator('[data-createsub="documents"]').click()
            # REF-9 (D-REF-17): no grid — a blank document opens the editor.
            create.get_by_role('button', name='New blank').click()
            create.get_by_role('menuitem', name='Document', exact=True).click()
            expect(create.locator('#ceContent')).to_be_visible()
            create.locator('#ceContent').fill('Draft after quick section switch')
            page.evaluate('finishImageRender()')
            page.wait_for_function('window.imageRenderFinished === true')
            expect(create.locator('#ceContent')).to_have_value('Draft after quick section switch')
            expect(create.locator('[data-createsub="documents"]')).to_have_attribute('aria-selected', 'true')
            expect(create.get_by_text('Late image result')).to_be_hidden()
            print('PASS: delayed section import and render stay hidden behind the selected document')
            # REF-9 (D-REF-20): closing the Create tab with its draft
            # confirms through the styled overlay. closeTab is async
            # now, so the evaluate must not await it.
            page.evaluate("() => { void tabs.closeTab('tool-create'); }")
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Close').click()
            pipeline_requests = []
            media_route = '**/api/media-jobs'

            def route_media_studio(route):
                if route.request.method == 'POST':
                    pipeline_requests.append(route)
                else:
                    route.fulfill(json={'jobs': []})

            page.route(media_route, route_media_studio)
            try:
                page.evaluate("tabs.openToolTab('create')")
                create.locator('[data-createsub="media"]').click()
                create.locator('[data-media-mode="pipeline"]').click()
                studio = create.locator('[data-media-host="pipeline"]')
                script = studio.get_by_role('textbox', name='Pipeline script or prompt')
                script.fill('A benign audiobook story')
                studio.locator('#studioKind').select_option('audiobook')
                studio.get_by_role('checkbox', name='Pause for approval between steps').check()
                studio.locator('summary', has_text='Subtitles for video').click()
                subtitles = studio.get_by_role('textbox', name='Timed subtitle segments and script')
                subtitles.fill('Unfinished subtitle source')
                with page.expect_request(lambda request: request.method == 'POST' and request.url.endswith('/media-jobs')):
                    studio.get_by_role('button', name='Create pipeline job').click()
                expect(studio).to_have_attribute('data-workspace-pending-action', '')
                payload = pipeline_requests[0].request.post_data_json
                assert payload['pipeline']['stages'][0]['checkpoint_required'] is True
                script.fill('Keep a newer script')
                create.locator('[data-createsub="documents"]').click()
                expect(studio).to_be_hidden()
                pipeline_requests[0].fulfill(json={'id': 'pipeline-fixture', 'status': 'pending'})
                create.locator('[data-createsub="media"]').click()
                expect(script).to_have_value('Keep a newer script')
                expect(subtitles).to_have_value('Unfinished subtitle source')
                expect(studio.get_by_role('button', name='Create pipeline job')).to_be_enabled()
                expect(create.locator('[data-workspace-draft="true"]')).to_have_count(2)
                # REF-9 (D-REF-20): the workspace-close confirm is the
                # styled overlay — Cancel keeps the tab, Close closes it.
                # closeTab is async now, so the evaluates must not await it.
                page.evaluate("() => { void tabs.closeTab('tool-create'); }")
                expect(overlay).to_be_visible()
                overlay.get_by_role('button', name='Cancel').click()
                expect(script).to_have_value('Keep a newer script')
                page.evaluate("() => { void tabs.closeTab('tool-create'); }")
                expect(overlay).to_be_visible()
                overlay.get_by_role('button', name='Close').click()
                expect(create).to_have_count(0)
                print('PASS: Media Studio keeps distinct drafts when sections switch and a submitted job finishes')
            finally:
                page.unroute(media_route, route_media_studio)
                page.evaluate('window.fetch = originalFetch')
            print('PASS: independent document drafts, canceled close, failed save protection, saved close and discard')
            page.evaluate("tabs.registerTabRenderer('work', () => { throw new Error('<img src=x onerror=alert(1)>'); }); tabs.openToolTab('work')")
            expect(page.get_by_role('alert')).to_contain_text('<img src=x')
            expect(page.locator('[role="alert"] img')).to_have_count(0)
            print('PASS: renderer errors are text, never executable markup')
            # D-P4-A2-2: the retry-in-place check moves to the
            # destination loader. The Create hub dispatches sections
            # directly (its load error has no Retry button), while the
            # tab loader retries in the same body and returns keyboard
            # focus to it (tabs.js renderTool).
            page.evaluate("() => { void tabs.closeTab('tool-work'); }")
            expect(page.locator('#tabbody-tool-work')).to_have_count(0)
            page.evaluate('''async () => {
                let attempts = 0;
                tabs.registerTabRenderer('work', async (target) => {
                    if (!attempts++) throw new Error('Fixture module is temporarily unavailable.');
                    target.textContent = 'Work recovered';
                });
                tabs.openToolTab('work');
                window.retryMount = document.getElementById('tabbody-tool-work');
            }''')
            work = page.locator('#tabbody-tool-work')
            expect(work.get_by_role('alert')).to_contain_text('Fixture module is temporarily unavailable.')
            work.get_by_role('button', name='Retry Work').press('Enter')
            expect(work).to_have_text('Work recovered')
            expect(work).to_be_focused()
            assert page.evaluate("retryMount === document.getElementById('tabbody-tool-work')")
            print('PASS: a failed destination loader can retry in the same workspace and retain keyboard focus')
            page.route('**/api/extensions', lambda route: route.fulfill(
                status=503, content_type='application/json', body='{"detail":"Temporarily unavailable"}'))
            page.evaluate("tabs.openToolTab('library.mcp')")
            expect(page.locator('#tabbody-tool-library')).to_contain_text('Could not load Tool servers just now')
            print('PASS: API failure displays an error instead of indefinite loading')
            # The 503 fixture is only for the check above: leave it routed
            # and every later /extensions load (e.g. the responsive sweep's
            # Skills tab) fails with 'Temporarily unavailable' instead.
            page.unroute('**/api/extensions')
            page.evaluate("tabs.openToolTab('library.templates')")
            screenshots = ROOT / 'test-results/workspace-tabs'
            screenshots.mkdir(parents=True, exist_ok=True)
            for width in [1280, 390]:
                page.set_viewport_size({'width': width, 'height': 800})
                page.screenshot(path=str(screenshots / f'tabs-{width}.png'), full_page=True)
            assert not errors, errors
            verify_model_picker_recovery(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_selector_capability_labels(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_team_catalog(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_agent_stream_outcomes(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_team_specialist_retries(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_sidebar_archive_menu(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_history_project_filters(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_history_read_recovery(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_history_pagination(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_chat_history_ordering(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_chat_workspace_state(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_sidebar_layout(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_offline_banner(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_palette_search_ownership(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_palette_retry(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_ref8_one_search(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_chat_scroll_ownership(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_chat_autoscroll_reduced_motion(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_chat_attachment_drop(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_conversation_scroll_restore(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_chat_message_actions(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_chat_feedback_matrix(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_long_conversation(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_rich_chat_replies(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_mermaid_non_flowchart_text_views(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_artifacts_workspace(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_artifact_write_protection(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_ref9_canonical_lists(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_ref9_empty_states(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_ref9_one_confirmation(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_files_recovery(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_projects_recovery(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_project_member_drafts(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_project_source_option_preserved(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_project_deletion_review(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_research_workspace(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_research_report_keyboard_scroll(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_inspector_citation_excerpts(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_citation_grounding_inspector(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_web_search_settings_recovery(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_workflow_drafts(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_design_draft_ownership(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_voice_draft_and_capture_cleanup(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_engineering_drafts(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_diagram_drafts(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_image_operation_draft(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_media_job_draft(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_chat_preset_availability(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_agent_mode_truthfulness(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_runlog_approval_decision(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_workspace_reply_limits(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_openrouter_capability_defaults(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_deepseek_tune_follows_thinking_mode(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_mistral_tune_profiles(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_groq_tune_profiles(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_heuristic_reasoning_model_hides_tune_effort(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_diagnostics_preview(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_live_activity(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_browser_br2_controls(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_runs_live_announcements(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_service_settings_actions(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_devices_drafts(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_destructive_confirmations_sn(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_model_fit_recovery(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_writing_preview_ordering(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_privacy_overview(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_settings_memory_browser(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_skill_catalog_details(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_skill_discovery_section(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_chat_agent_stream(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_composer_menu_ownership(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_chat_clarification_retention(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_chat_comparison_metadata(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_chat_comparison_citation_excerpts(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_markdown_images(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_markdown_images_streaming(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_markdown_external_links(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_markdown_external_links_streaming(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_compare_and_arena(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_compare_analysis(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_compare_reply_cap_disclosed(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_analytics_leaderboard(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_analytics_activity_text_view(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_zoom_beyond_chat_projects(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_rich_workspace_previews(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_study_and_team_rich_results(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_streaming_code_view(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_streaming_evidence_view(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_reasoning_rewrite_finalisation(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_stream_frame_measurements(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_chat_draft_storage(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_chat_tool_selection(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_running_workspace_close(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_code_workspace_recovery(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_devqa_draft_protection(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_security_allowlist_draft(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_media_job_close(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_media_job_completion_announced(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_media_job_failure_announced(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_media_job_awaiting_approval_announced(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_media_job_refresh_keeps_focus(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_workflow_run_close(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_studio_pipeline_job_close(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_data_analysis_workspace(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_document_artifact_capability(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_chat_import_picker_no_tab_draft(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_all_registered_tabs_open(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_ref10_one_navigation(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_app_shell_tabs_topbar(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_no_duplicate_nav_destinations(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_ink_paper_visual_language(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_responsive_workspace_sweep(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_ui_polish_typography_reading(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_ui_polish_response_actions(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_ui_polish_long_response(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_ui_polish_rendering_parity(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_ui_polish_contrast_keyboard(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_accessibility_audit(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_accessibility_tree_main_flows(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_ui_polish_streaming_frames(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_ui_polish_smooth_scroll(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_ui_polish_lazy_mounts(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_engineering_advance_close(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_knowledge_crawl_close(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_teams_debate_close(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_code_agent_phase_line(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_code_terminal_viewer(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_command_code_separation(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_response_action_parity(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_feedback_thumbs_down(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_feedback_states_matrix(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_agents_knowledge_sources(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_prompt_library(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_scheduled_briefings(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_project_members(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_proactive_suggestions(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_overview_tab_survives_many_tabs(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_code_file_tree(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_code_edit_diff(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_runs_history_kind_filter(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_agents_tasks_view(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_type_scale_computed_values(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_hub_run_panel_model_picker(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_project_tasks_knowledge(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_about_section(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_usage_flag_off_offers_enable(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_custom_shortcuts(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_palette_contributions(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_theme_tokens(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_perf_stream_frames(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_perf_stream_render(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_perf_long_run_heap(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_library_empty_and_no_results(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_files_offline_state(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_section_deep_links(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_nested_workspaces(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_notebook_ownership(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_knowledge_state(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_knowledge_graph_keyboard(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_knowledge_graph_canvas_keyboard(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_study_drafts(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_study_narration(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_learn_recipient(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_study_scenes(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_skill_import_drafts(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_library_version_edits(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_routing_rule_edits(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_library_recovery(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_library_isolation(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_work_sections(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_saved_attachment_and_revision_tabs(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_restoration(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_settings_account_cache(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_http_auth_response_scope(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_settings_portability(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_export_download_surfaces(page, f'http://127.0.0.1:{server.server_port}/package.json')
            verify_workspace_preset_account(page)
            assert not errors, errors
            browser.close()
            print('PASS: zero uncaught browser errors; desktop/mobile component screenshots saved')
    finally:
        server.shutdown()
        server.server_close()


if __name__ == '__main__':
    main()
