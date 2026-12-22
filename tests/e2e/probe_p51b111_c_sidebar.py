"""P51B111-C probe: sidebar/search truth (perfect existing, no redesign).

Audit at base 96ac47f66 (1280x900 + 390x844, real backend + Chromium):
sidebar law held (brand, New chat, Search chats + docked Filters,
history, profile; 40px desktop / 44px phone, overflow 0), but the
archived view had no visible sign and no Filters count, "Clear
filters" left archived on, Escape clearing search words while
archived/filters were on stranded "Searching chat history…" forever,
New chat left the old search view in place, there was no visible
search-clear button (Escape is unreachable on phones), results and
no-results were never announced, active/pinned rows were visual-only,
ArrowUp on the first row and arrows on a row's menu button did
nothing, IME Escape cleared the whole search, a 1-character query
said "Searching…" before the minimum-length prompt, each new query
blanked previous results, and clearing a rename silently restored
the old name.
Run: TMPDIR=/tmp/s111c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b111_c_sidebar.py
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix8_uiux as base
from playwright.sync_api import sync_playwright

CHECKS = []
def check(name, ok, detail=""):
    CHECKS.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}", flush=True)

def ensure_sidebar(p, w):
    if w < 500 and not p.evaluate(
            "()=>document.querySelector('#sidebar').classList.contains('mobile-open')"):
        p.locator("#mobileSidebarToggle").click(); p.wait_for_timeout(450)

def history(p):
    return p.evaluate("()=>document.querySelector('#chatHistory').innerText")

def wait_history(p, needle, timeout=15000):
    p.wait_for_function(
        "(n)=>document.querySelector('#chatHistory').innerText.includes(n)",
        arg=needle, timeout=timeout)

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b111probe", "password": "Probe-Test-Password-123"})
    _, tok = base.api(burl, "/api/auth/login",
                      {"username": "p51b111probe", "password": "Probe-Test-Password-123"})
    token = tok.get("access_token") or tok.get("token") or ""
    ids = {}
    for title in ("Alpha plan for college", "Beta budget notes", "Old archived topic"):
        _, body = base.api(burl, "/api/chats",
                           {"title": title, "model": "mock::smoke-test"}, token)
        ids[title] = body.get("id")
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        widths = [(1280, 900), (390, 844)]
        if os.environ.get("S111C_ONLY"):
            widths = [x for x in widths if str(x[0]) == os.environ["S111C_ONLY"]]
        for w, h in widths:
            floor = 44 if w < 500 else 40
            ctx = browser.new_context(viewport={"width": w, "height": h},
                has_touch=w < 500, is_mobile=w < 500, service_workers="block")
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});"
                f"localStorage.setItem('sangam-pinned-chats',"
                f"{json.dumps(json.dumps([ids['Beta budget notes']]))});")
            p = ctx.new_page(); p.set_default_timeout(20000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            base.login_ui(p, furl, "p51b111probe"); p.wait_for_timeout(1200)
            ensure_sidebar(p, w)

            sizes = p.evaluate("""()=>{const m={};for(const id of
              ['newChatBtn','searchChats','chatHistoryFilters','profileSection']){
              const r=document.getElementById(id).getBoundingClientRect();
              m[id]=[Math.round(r.width),Math.round(r.height)]}return m}""")
            check(f"{w} sidebar law targets >= {floor}px",
                  all(v[1] >= floor for v in sizes.values()), str(sizes))
            check(f"{w} clear button hidden with empty search",
                  not p.evaluate("()=>document.querySelector('#searchChatsClear').checkVisibility()"))

            # Open Alpha: active + pinned row truth.
            p.evaluate("""()=>[...document.querySelectorAll('.chat-item')]
              .find(e=>e.innerText.includes('Alpha')).click()""")
            p.wait_for_timeout(1000); ensure_sidebar(p, w)
            check(f"{w} active row aria-current + pinned named",
                  p.evaluate("""()=>{const a=document.querySelector('.chat-item.active');
                    const pin=document.querySelector('.chat-item.pinned');
                    return [a?.getAttribute('aria-current'),
                      pin?.getAttribute('aria-label')?.startsWith('Pinned.')]}""")
                  == ["true", True])

            # Archive Old (first leg only; already archived on phone leg).
            if "Old archived" in history(p):
                p.evaluate("""()=>{const e=[...document.querySelectorAll('.chat-item')]
                  .find(x=>x.innerText.includes('Old archived'));
                  e.querySelector('.chat-item-menu-btn').click()}""")
                p.wait_for_timeout(400)
                p.evaluate("()=>document.querySelector('[data-action=archive]').click()")
                p.wait_for_function(
                    "()=>![...document.querySelectorAll('.chat-item')]"
                    ".some(e=>e.innerText.includes('Old archived'))", timeout=15000)
                ensure_sidebar(p, w)

            # Search: clear button, announcement, IME Escape, clear path.
            p.locator("#searchChats").click(); p.keyboard.type("Alpha")
            wait_history(p, "Alpha plan"); p.wait_for_timeout(600)
            clear_size = p.evaluate("""()=>{const e=document.querySelector('#searchChatsClear');
              const r=e.getBoundingClientRect();
              return [e.checkVisibility(),Math.round(r.width),Math.round(r.height)]}""")
            check(f"{w} search clear visible + sized",
                  clear_size[0] and clear_size[1] >= (44 if w < 500 else 32)
                  and clear_size[2] >= (44 if w < 500 else 32), str(clear_size))
            check(f"{w} search result announced",
                  p.evaluate("()=>document.querySelector('#chatHistoryStatus').textContent")
                  == "1 conversation shown.")
            p.evaluate("""()=>document.querySelector('#searchChats').dispatchEvent(
              new KeyboardEvent('keydown',{key:'Escape',bubbles:true,isComposing:true}))""")
            p.wait_for_timeout(250)
            check(f"{w} IME Escape keeps search words + drawer",
                  p.evaluate("()=>document.querySelector('#searchChats').value") == "Alpha"
                  and (w >= 500 or p.evaluate(
                      "()=>document.querySelector('#sidebar').classList.contains('mobile-open')")))
            p.locator("#searchChatsClear").click(); p.wait_for_timeout(700)
            check(f"{w} clear button restores full list + focus",
                  p.evaluate("()=>document.querySelector('#searchChats').value") == ""
                  and "Beta budget" in history(p)
                  and p.evaluate("()=>document.activeElement.id") == "searchChats")

            # 1-char prompt is immediate; no-results announced.
            p.keyboard.type("z"); p.wait_for_timeout(120)
            check(f"{w} 1-char prompt immediate, no Searching flash",
                  "Type at least 2 characters" in history(p)
                  and "Searching" not in history(p), repr(history(p)))
            p.keyboard.type("zzzqqqq")
            wait_history(p, "No results for"); p.wait_for_timeout(400)
            check(f"{w} no-results announced",
                  "No results for" in p.evaluate(
                      "()=>document.querySelector('#chatHistoryStatus').textContent"))
            p.keyboard.press("Escape"); p.wait_for_timeout(700)
            check(f"{w} Escape restores full list",
                  "Beta budget" in history(p)
                  and p.evaluate("()=>document.querySelector('#searchChats').value") == "")

            # Keyboard: ArrowDown into rows, ArrowUp back, menu-button arrows.
            p.locator("#searchChats").click()
            p.keyboard.press("ArrowDown"); p.wait_for_timeout(250)
            in_row = p.evaluate("()=>document.activeElement.classList.contains('chat-item')")
            p.keyboard.press("ArrowUp"); p.wait_for_timeout(250)
            check(f"{w} ArrowDown to first row, ArrowUp back to search",
                  in_row and p.evaluate("()=>document.activeElement.id") == "searchChats")
            p.evaluate("()=>document.querySelector('.chat-item-menu-btn').focus()")
            p.keyboard.press("ArrowDown"); p.wait_for_timeout(250)
            check(f"{w} menu-button ArrowDown moves to next row",
                  p.evaluate("""()=>document.activeElement.classList.contains('chat-item')
                    && !document.activeElement.classList.contains('chat-item-menu-btn')"""))

            # Filters: first control focus, archived labelled + counted.
            p.locator("#chatHistoryFilters").click(); p.wait_for_timeout(600)
            check(f"{w} filters dialog focuses first control (archived)",
                  p.evaluate("()=>document.activeElement.hasAttribute('data-archived-toggle')"))
            p.evaluate("()=>document.querySelector('[data-archived-toggle]').click()")
            p.evaluate("()=>document.querySelector('.chat-history-filter-dialog [type=submit]').click()")
            wait_history(p, "ARCHIVED CHATS")  # label style uppercases; wait_history(p, "Old archived")
            p.wait_for_timeout(500)
            check(f"{w} archived view labelled, counted, announced",
                  p.evaluate("""()=>{const b=document.querySelector('#chatHistoryFilters');
                    return [b.getAttribute('aria-label'),
                      b.querySelector('.sidebar-search-filter-count').textContent,
                      document.querySelector('#chatHistoryStatus').textContent]}""")
                  == ["Filters (1)", "1", "1 conversation shown in archived chats."])
            check(f"{w} archived row named",
                  p.evaluate("""()=>document.querySelector('.chat-item')
                    ?.getAttribute('aria-label')?.startsWith('Archived chat.')"""))
            # Escape inside archived search returns to archived list, not stuck.
            p.locator("#searchChats").click(); p.keyboard.type("Old")
            wait_history(p, "Old archived"); p.wait_for_timeout(500)
            p.keyboard.press("Escape")
            p.wait_for_function(
                "()=>{const t=document.querySelector('#chatHistory').innerText;"
                "return t.includes('ARCHIVED CHATS')&&t.includes('Old archived')"
                "&&!t.includes('Searching')}", timeout=15000)
            check(f"{w} Escape in archived search settles, not stranded", True)
            # Clear filters clears archived too.
            p.locator("#chatHistoryFilters").click(); p.wait_for_timeout(600)
            p.evaluate("()=>document.querySelector('[data-clear]').click()")
            wait_history(p, "Beta budget"); p.wait_for_timeout(600)
            check(f"{w} Clear filters exits archived view",
                  "ARCHIVED CHATS" not in history(p)
                  and p.evaluate("()=>document.querySelector('#chatHistoryFilters')"
                                 ".getAttribute('aria-label')") == "Filters")

            # New chat while searching resets the view.
            p.locator("#searchChats").click(); p.keyboard.type("Alpha")
            wait_history(p, "Alpha plan"); p.wait_for_timeout(500)
            p.locator("#newChatBtn").click(); p.wait_for_timeout(1000)
            ensure_sidebar(p, w)
            check(f"{w} New chat resets search view to full list",
                  p.evaluate("()=>document.querySelector('#searchChats').value") == ""
                  and "Beta budget" in history(p))

            # Empty rename says why and keeps the name.
            p.evaluate("""()=>{const e=[...document.querySelectorAll('.chat-item')]
              .find(x=>x.innerText.includes('Beta'));
              e.querySelector('.chat-item-menu-btn').click()}""")
            p.wait_for_timeout(400)
            p.evaluate("()=>document.querySelector('[data-action=rename]').click()")
            p.wait_for_timeout(400)
            p.keyboard.press("Control+A"); p.keyboard.press("Backspace")
            p.keyboard.press("Enter"); p.wait_for_timeout(700)
            check(f"{w} empty rename says why, name kept",
                  "cannot be empty" in p.evaluate("()=>document.body.innerText")
                  and "Beta budget" in history(p))
            check(f"{w} overflow 0",
                  p.evaluate("()=>document.documentElement.scrollWidth-innerWidth") <= 1)
            ctx.close()
        browser.close()
    check("no page errors", not errors, "; ".join(errors[:3]))
    failed = [n for n, ok in CHECKS if not ok]
    print(f"RESULT {len(CHECKS)-len(failed)}/{len(CHECKS)} pass", flush=True)
    if failed:
        raise SystemExit(1)

if __name__ == "__main__":
    harness.run = run
    harness.main()
