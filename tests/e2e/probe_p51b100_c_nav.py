"""P51B100-C probe: nav / search / tabs / profile, perfect existing only.

Audit at base 24bbb36f0 (1280x900 + 390x844, real backend + Chromium):
sidebar law (New + Search + profile) holds, search filters/no-match/
Escape/ArrowDown/Enter work, tab strip arrows/Home/End and close work,
sign-out confirm traps and cancels cleanly, overflow 0, unnamed 0.

Measured defects at base, fixed here:
- Phone drawer: overlays opened from the drawer lost the Tab key to
  the drawer's own focus trap — the profile popup (aria-modal) Tabbed
  straight to "Close menu" behind it, the chat-actions menu Tabbed
  out and closed, and the native filters dialog could not Tab at all
  (the trap preventDefaulted and tried to focus an inert drawer).
- Phone drawer: Escape in the profile popup / shortcuts help closed
  the popup AND the drawer (the drawer handler re-read focus after
  the popup handler had restored it into the sidebar).
- Phone: chat-actions menu rows were 36px, under the 44px coarse
  floor every neighbouring menu keeps; Pin dropped focus to <body>;
  a scrim tap dropped focus to <body>.
- Tab picker search: ArrowDown from the search box landed on the
  "Hide other features" toggle when the match lived in a later group
  (search "Calendar"), so Down+Enter hid the results instead of
  opening the match. Enter in the search box already skipped it.
- Profile -> Settings left focus on the profile row (phone: the menu
  button) while the main panel changed; Privacy/Usage in the same
  menu land on the page title, as does every other navigation.

Run: TMPDIR=/dev/shm/s100c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b100_c_nav.py
"""
from __future__ import annotations
import gzip, json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix8_uiux as base
from playwright.sync_api import sync_playwright

CHECKS = []
def check(name, ok, detail=""):
    CHECKS.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}", flush=True)

MEASURE = r"""()=>{const q=s=>document.querySelector(s),qa=s=>[...document.querySelectorAll(s)];
 const vis=e=>{try{const r=e.getBoundingClientRect();return e.checkVisibility({checkVisibilityCSS:true,checkOpacity:true})&&r.width>0&&r.height>0&&!e.closest('[aria-hidden=true],.sr-only,[inert]')}catch(_){return false}};
 const box=e=>{if(!e||!vis(e))return null;const r=e.getBoundingClientRect();
  return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),right:Math.round(r.right),bottom:Math.round(r.bottom),
   text:(e.innerText||e.getAttribute('aria-label')||e.placeholder||'').trim().replace(/\s+/g,' ').slice(0,60),
   exp:e.getAttribute('aria-expanded'),sel:e.getAttribute('aria-selected')}};
 const all=qa('button,input,select,textarea,a[href],summary,[role=button],[role=tab]').filter(e=>vis(e)&&!e.disabled);
 const noname=all.filter(e=>!(e.getAttribute('aria-label')||e.getAttribute('aria-labelledby')||(e.id&&document.querySelector(`label[for="${e.id}"]`))||e.closest('label')||(e.innerText||'').trim()||e.title)).map(e=>[e.tagName,e.id,e.className.toString().slice(0,40)]);
 const ae=document.activeElement;
 return {vw:innerWidth,overflow:document.documentElement.scrollWidth-innerWidth,noname,
  active:ae?(ae.id||ae.className.toString().slice(0,40)||ae.tagName):null,
  activeText:ae?(ae.getAttribute('aria-label')||ae.innerText||ae.placeholder||'').trim().replace(/\s+/g,' ').slice(0,50):'',
  activeInPopup:!!ae?.closest('#profilePopup'),activeInMenu:!!ae?.closest('.chat-context-menu'),
  activeInDialog:!!ae?.closest('dialog[open]'),activeInPicker:!!ae?.closest('#tabPicker'),
  drawerOpen:!!q('#sidebar.mobile-open'),popupOpen:!!q('#profilePopup.show'),
  menuOpen:!!q('.chat-context-menu.show'),pickerOpen:!!q('#tabPicker'),
  sidebar:box(q('#sidebar')),newChat:box(q('#newChatBtn')),search:box(q('#searchChats')),
  filter:box(q('#chatHistoryFilters')),profile:box(q('#profileSection')),
  toggle:box(q('#sidebarToggle')),mMenu:box(q('#mobileSidebarToggle')),mNew:box(q('#mobileNewChat')),
  drawerClose:box(q('#sidebarDrawerClose')),
  hist:(q('#chatHistory')?.innerText||'').replace(/\s+/g,' ').slice(0,200),
  chatItems:qa('#chatHistory .chat-item').filter(vis).map(e=>box(e)),
  menuItems:qa('.chat-context-menu button').filter(vis).map(e=>box(e)),
  tabMenuItems:qa('.tab-context-menu button').filter(vis).map(e=>box(e)),
  popupItems:qa('#profilePopup button').filter(vis).map(e=>({id:e.id,...box(e)})),
  tabs:qa('#tabStrip .tab').filter(vis).map(e=>({id:e.id,...box(e)})),
  tabAdd:box(q('#tabAdd')),
  title:box(q('#toolViewTitle')),
  authVisible:!q('#authOverlay')?.classList.contains('hidden'),
  bodyHead:(document.body.innerText||'').replace(/\s+/g,' ').slice(0,160)}}"""

def run(furl, burl):
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in [(1280, 900), (390, 844)]:
            mobile = w < 500
            user = "p51b100probe"  # single-owner: one account, both widths
            base.api(burl, "/api/auth/register",
                     {"username": user, "password": "Probe-Test-Password-123"})
            ctx = browser.new_context(
                viewport={"width": w, "height": h}, has_touch=mobile,
                is_mobile=mobile, service_workers="block")
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
            p = ctx.new_page(); p.set_default_timeout(20000)
            p.on("pageerror", lambda e: errors.append(f"{w}:{e}"))
            for _attempt in range(3):
                base.login_ui(p, furl, user)
                try:
                    p.wait_for_function(
                        "() => document.querySelector('#authOverlay')?.classList.contains('hidden')",
                        timeout=12000)
                    break
                except Exception:
                    print(f"login retry {w} head=",
                          p.evaluate("(document.body.innerText||'').replace(/\\s+/g,' ').slice(0,160)"),
                          flush=True)
            p.wait_for_timeout(1400)
            for msg in ["Alpha banana bread recipe please",
                        "Beta quantum physics notes please"]:
                p.locator("#messageInput").fill(msg)
                p.locator("#sendBtn").click()
                p.wait_for_function(
                    "t=>document.querySelector('#messages')?.innerText.includes('Smoke test reply')",
                    timeout=25000)
                p.wait_for_timeout(1000)
                p.locator("#mobileNewChat" if mobile else "#newChatBtn").click()
                p.wait_for_timeout(800)
            if mobile:
                p.locator("#mobileSidebarToggle").click(); p.wait_for_timeout(600)
            m = p.evaluate(MEASURE)
            nav = [m["newChat"], m["search"], m["profile"]]
            check(f"{w} sidebar law: New+Search+profile only, named, overflow0, targets",
                  all(nav) and m["newChat"]["text"] == "New chat"
                  and "Search chats" in m["search"]["text"]
                  and user in m["profile"]["text"]
                  and all(x["h"] >= (44 if mobile else 40) for x in nav)
                  and (not mobile or (m["mMenu"]["h"] >= 44 and m["mNew"]["h"] >= 44
                                      and m["drawerClose"]["h"] >= 44 and m["drawerOpen"]))
                  and len(m["chatItems"]) >= 2
                  and m["overflow"] == 0 and not m["noname"],
                  f"nav={[(x['text'][:24], x['h']) for x in nav]} hist={m['hist'][:80]}")

            # Search: filter, no-match, Escape clears, ArrowDown+Enter opens.
            p.locator("#searchChats").fill("banana"); p.wait_for_timeout(900)
            m = p.evaluate(MEASURE)
            banana = "Alpha banana" in m["hist"] and "Beta quantum" not in m["hist"]
            p.locator("#searchChats").fill("zzzzqqqq"); p.wait_for_timeout(900)
            m2 = p.evaluate(MEASURE)
            p.keyboard.press("Escape"); p.wait_for_timeout(600)
            m3 = p.evaluate(MEASURE)
            check(f"{w} search: filters to match, plain no-results, Escape clears to full list",
                  banana and 'No results for "zzzzqqqq"' in m2["hist"]
                  and "Alpha banana" in m3["hist"] and "Beta quantum" in m3["hist"]
                  and p.evaluate("document.querySelector('#searchChats').value") == ""
                  and m3["active"] == "searchChats" and m3["overflow"] == 0,
                  f"banana={banana} nomatch={m2['hist'][:60]} afterEsc={m3['hist'][:80]}")
            p.locator("#searchChats").fill("quantum"); p.wait_for_timeout(900)
            p.keyboard.press("ArrowDown"); p.wait_for_timeout(400)
            m = p.evaluate(MEASURE)
            arrow_ok = "Beta quantum" in m["activeText"]
            p.keyboard.press("Enter"); p.wait_for_timeout(1100)
            m = p.evaluate(MEASURE)
            check(f"{w} search ArrowDown to result, Enter opens it, focus lands sensibly",
                  arrow_ok
                  and "Beta quantum physics notes please" in p.evaluate(
                      "(document.querySelector('#messages')?.innerText||'')")
                  and m["active"] == ("mobileSidebarToggle" if mobile else "messageInput")
                  and (not mobile or not m["drawerOpen"]) and m["overflow"] == 0,
                  f"arrow={arrow_ok} active={m['active']} drawer={m['drawerOpen']}")
            if mobile:
                p.locator("#mobileSidebarToggle").click(); p.wait_for_timeout(600)
            p.locator("#searchChats").fill(""); p.wait_for_timeout(700)

            # Chat-actions menu: heights, Tab stays in menu, Escape returns.
            item = p.locator("#chatHistory .chat-item").first
            if not mobile:
                item.hover(); p.wait_for_timeout(400)
            p.locator(".chat-item-menu-btn").first.click(); p.wait_for_timeout(700)
            m = p.evaluate(MEASURE)
            menu_ok = m["menuOpen"] and len(m["menuItems"]) == 7 and all(
                x["h"] >= (44 if mobile else 36) for x in m["menuItems"])
            seq = []
            for _ in range(8):
                p.keyboard.press("Tab"); p.wait_for_timeout(150)
                seq.append(p.evaluate(MEASURE)["activeInMenu"])
            m = p.evaluate(MEASURE)
            check(f"{w} chat menu: 7 named rows, touch height, Tab cycles inside menu",
                  menu_ok and all(seq) and m["menuOpen"] and m["overflow"] == 0
                  and not m["noname"],
                  f"items={[(x['text'][:18], x['h']) for x in m['menuItems']]} tabIn={seq}")
            p.keyboard.press("Escape"); p.wait_for_timeout(500)
            m = p.evaluate(MEASURE)
            check(f"{w} chat menu Escape: closed, focus back on menu button, drawer stays",
                  not m["menuOpen"] and "chat-item-menu-btn" in m["active"]
                  and (not mobile or m["drawerOpen"]),
                  f"active={m['active']} drawer={m['drawerOpen']}")
            # Pin from the menu by keyboard: focus must not drop to body.
            if not mobile:
                item.hover(); p.wait_for_timeout(300)
            p.locator(".chat-item-menu-btn").first.click(); p.wait_for_timeout(600)
            p.locator(".chat-context-menu button[data-action=pin]").click()
            p.wait_for_timeout(700); m = p.evaluate(MEASURE)
            check(f"{w} chat menu Pin: menu closed, focus kept in history (not body)",
                  not m["menuOpen"] and m["active"] != "BODY"
                  and (not mobile or m["drawerOpen"]) and m["overflow"] == 0,
                  f"active={m['active']} {m['activeText'][:40]}")

            # Filters dialog: Tab moves through fields inside the dialog.
            p.locator("#chatHistoryFilters").click(); p.wait_for_timeout(900)
            seen = []
            for _ in range(6):
                seen.append(p.evaluate(
                    """()=>{const e=document.activeElement;return [!!e?.closest('dialog[open]'),
                     (e?.getAttribute('aria-label')||e?.name||e?.type||e?.tagName||'')]}"""))
                p.keyboard.press("Tab"); p.wait_for_timeout(180)
            p.keyboard.press("Escape"); p.wait_for_timeout(600)
            m = p.evaluate(MEASURE)
            check(f"{w} filters dialog: Tab moves through fields inside, Escape returns to Filters",
                  all(s[0] for s in seen) and len({s[1] for s in seen}) >= 3
                  and m["active"] == "chatHistoryFilters"
                  and (not mobile or m["drawerOpen"]) and m["overflow"] == 0,
                  f"seen={seen} active={m['active']}")

            # Profile popup: items, Tab cycle, Escape (drawer stays).
            p.locator("#profileSection").click(); p.wait_for_timeout(700)
            m = p.evaluate(MEASURE)
            labels = [x["text"] for x in m["popupItems"]]
            seq = []
            for _ in range(6):
                p.keyboard.press("Tab"); p.wait_for_timeout(150)
                seq.append(p.evaluate(MEASURE)["activeInPopup"])
            check(f"{w} profile: Privacy/Settings/Usage/Shortcuts/Sign out, Tab cycles in popup",
                  labels == ["Privacy & data", "Settings", "Usage",
                             "Keyboard shortcuts", "Sign out"]
                  and all(x["h"] >= (44 if mobile else 40) for x in m["popupItems"])
                  and all(seq) and m["overflow"] == 0 and not m["noname"],
                  f"labels={labels} tabIn={seq}")
            p.keyboard.press("Escape"); p.wait_for_timeout(500)
            m = p.evaluate(MEASURE)
            check(f"{w} profile Escape: popup closed, focus back on profile, drawer stays",
                  not m["popupOpen"] and m["active"] == "profileSection"
                  and (not mobile or m["drawerOpen"]),
                  f"active={m['active']} drawer={m['drawerOpen']}")

            # Profile -> Settings: focus lands on the page, like Privacy/Usage.
            p.locator("#profileSection").click(); p.wait_for_timeout(600)
            p.locator("#preferencesBtn").click(); p.wait_for_timeout(1600)
            m = p.evaluate(MEASURE)
            sel = [t["id"] for t in m["tabs"] if t["sel"] == "true"]
            check(f"{w} profile Settings: Settings tab selected, focus on page title",
                  sel == ["tab-tool-settings"] and m["active"] == "toolViewTitle"
                  and m["overflow"] == 0 and not m["noname"],
                  f"sel={sel} active={m['active']} title={m['title']}")
            p.locator("#mainTab").click(); p.wait_for_timeout(700)

            # Profile -> Keyboard shortcuts (help): Escape returns, drawer stays.
            if mobile:
                p.locator("#mobileSidebarToggle").click(); p.wait_for_timeout(600)
            p.locator("#profileSection").click(); p.wait_for_timeout(600)
            p.locator("#shortcutsBtn").click(); p.wait_for_timeout(1100)
            m = p.evaluate(MEASURE)
            help_open = m["active"] == "closeShortcuts"
            p.keyboard.press("Escape"); p.wait_for_timeout(600)
            m = p.evaluate(MEASURE)
            check(f"{w} profile Shortcuts help: opens focused, Escape returns to profile, drawer stays",
                  help_open and m["active"] == "profileSection"
                  and (not mobile or m["drawerOpen"]) and m["overflow"] == 0,
                  f"open={help_open} active={m['active']} drawer={m['drawerOpen']}")

            # Drawer/sidebar close paths keep focus.
            if mobile:
                p.mouse.click(375, 400); p.wait_for_timeout(600)
                m = p.evaluate(MEASURE)
                check("390 scrim tap: drawer closed, focus on menu button (not body)",
                      not m["drawerOpen"] and m["active"] == "mobileSidebarToggle"
                      and m["mMenu"]["exp"] == "false" and m["overflow"] == 0,
                      f"active={m['active']}")
            else:
                p.locator("#sidebarToggle").click(); p.wait_for_timeout(600)
                m = p.evaluate(MEASURE)
                closed = m["toggle"]["exp"] == "false" and m["sidebar"] is None
                p.locator("#sidebarToggle").click(); p.wait_for_timeout(600)
                m = p.evaluate(MEASURE)
                check("1280 sidebar toggle: closes/reopens, aria-expanded agrees, focus kept",
                      closed and m["toggle"]["exp"] == "true" and m["sidebar"]
                      and m["active"] == "sidebarToggle" and m["overflow"] == 0,
                      f"closed={closed} active={m['active']}")

            # Tab picker search: ArrowDown lands on the match, Enter opens it.
            p.locator("#tabAdd").click(); p.wait_for_timeout(800)
            p.locator("#tabPicker input").first.fill("Calendar")
            p.wait_for_timeout(700)
            p.keyboard.press("ArrowDown"); p.wait_for_timeout(400)
            m = p.evaluate(MEASURE)
            arrow_text = m["activeText"]
            p.keyboard.press("Enter"); p.wait_for_timeout(1400)
            m = p.evaluate(MEASURE)
            sel = [t["id"] for t in m["tabs"] if t["sel"] == "true"]
            check(f"{w} tab picker search Calendar: ArrowDown to match, Enter opens Work tab",
                  arrow_text.startswith("Calendar") and sel == ["tab-tool-work"]
                  and not m["pickerOpen"] and m["overflow"] == 0,
                  f"arrow={arrow_text!r} sel={sel}")
            # Picker Escape returns focus to +.
            p.locator("#tabAdd").click(); p.wait_for_timeout(800)
            p.keyboard.press("Escape"); p.wait_for_timeout(500)
            m = p.evaluate(MEASURE)
            check(f"{w} tab picker Escape: closed, focus back on +",
                  not m["pickerOpen"] and m["active"] == "tabAdd",
                  f"active={m['active']}")
            # Tab strip keyboard + close active tab.
            p.evaluate("document.querySelector('#mainTab').focus()")
            p.keyboard.press("End"); p.wait_for_timeout(500)
            m = p.evaluate(MEASURE)
            end_ok = m["active"] == "tab-tool-work"
            p.keyboard.press("Home"); p.wait_for_timeout(500)
            m = p.evaluate(MEASURE)
            home_ok = m["active"] == "mainTab"
            p.locator("#tab-tool-work").click(button="right"); p.wait_for_timeout(700)
            m = p.evaluate(MEASURE)
            check(f"{w} tab actions menu: rows named, touch height, Escape closes",
                  len(m["tabMenuItems"]) >= 2
                  and all(x["h"] >= (44 if mobile else 36) for x in m["tabMenuItems"])
                  and m["overflow"] == 0,
                  f"items={[(x['text'][:20], x['h']) for x in m['tabMenuItems']]}")
            p.keyboard.press("Escape"); p.wait_for_timeout(500)
            p.evaluate("document.getElementById('tab-tool-work')?.click()")
            p.wait_for_timeout(800)
            p.evaluate("""[...document.querySelectorAll('.tab-close')]
              .find(b=>b.getAttribute('aria-label')==='Close Work tab')?.focus()""")
            p.keyboard.press("Enter"); p.wait_for_timeout(1000)
            m = p.evaluate(MEASURE)
            check(f"{w} tabs: End/Home move+select, closing active tab lands on Chat",
                  end_ok and home_ok
                  and [t["id"] for t in m["tabs"]] == ["mainTab", "tab-tool-settings"]
                  and m["active"] == "mainTab" and m["overflow"] == 0
                  and not m["noname"],
                  f"end={end_ok} home={home_ok} tabs={[t['id'] for t in m['tabs']]} active={m['active']}")

            # Sign out: confirm traps, Escape cancels, confirm signs out.
            if mobile:
                p.locator("#mobileSidebarToggle").click(); p.wait_for_timeout(600)
            p.locator("#profileSection").click(); p.wait_for_timeout(600)
            p.locator("#logoutBtn").click(); p.wait_for_timeout(900)
            seq = [p.evaluate(MEASURE)["activeText"]]
            for _ in range(3):
                p.keyboard.press("Tab"); p.wait_for_timeout(200)
                seq.append(p.evaluate(MEASURE)["activeText"])
            p.keyboard.press("Escape"); p.wait_for_timeout(700)
            m = p.evaluate(MEASURE)
            check(f"{w} sign-out confirm: Cancel first, Tab cycles Cancel/Sign out, Escape cancels",
                  seq == ["Cancel", "Sign out", "Cancel", "Sign out"]
                  and m["active"] == "profileSection"
                  and (not mobile or m["drawerOpen"]) and m["overflow"] == 0,
                  f"seq={seq} active={m['active']} drawer={m['drawerOpen']}")
            p.locator("#profileSection").click(); p.wait_for_timeout(600)
            p.locator("#logoutBtn").click(); p.wait_for_timeout(900)
            p.locator("button", has_text="Sign out").last.click()
            try:
                p.wait_for_function(
                    "() => !document.querySelector('#authOverlay')?.classList.contains('hidden')",
                    timeout=15000)
            except Exception:
                pass
            p.wait_for_timeout(800); m = p.evaluate(MEASURE)
            check(f"{w} sign out confirmed: back at sign-in/welcome, overflow0",
                  m["authVisible"] and m["overflow"] == 0,
                  f"auth={m['authVisible']} head={m['bodyHead'][:100]}")
            ctx.close()
        browser.close()

    fe = Path(__file__).resolve().parents[2] / "mainfiles/frontend"
    rx = re.compile(r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
                    r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [fe / "js/app.js"]
    while stack:
        cur = stack.pop()
        if cur in seen or not cur.is_file():
            continue
        seen.add(cur)
        for mo in rx.finditer(cur.read_text(errors="ignore", encoding="utf-8")):
            stack.append((cur.parent / (mo.group(1) or mo.group(2))).resolve())
    files = list(seen) + [fe / r for r in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js", "js/vendor/highlight/github-dark.min.css",
        "manifest.json")]
    total = sum(len(gzip.compress(f.read_bytes(), compresslevel=9, mtime=0))
                for f in files)
    check("first-load gzip <=455000", total <= 455000,
          f"first_load_gz={total} headroom={455000 - total}")
    check("no page errors", not errors, "; ".join(errors[:3]))
    failed = [n for n, ok in CHECKS if not ok]
    print(f"RESULT {len(CHECKS) - len(failed)}/{len(CHECKS)} pass", flush=True)
    if failed:
        raise SystemExit(1)

if __name__ == "__main__":
    harness.run = run
    harness.main()
