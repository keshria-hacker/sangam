"""P51B112-C probe: Ctrl+K / command palette / New chat sidebar reset.

Audit at base e97b911ed (1280x900 + 390x844, real backend + Chromium):
Ctrl+K and palette "New chat" left the old sidebar search view in
place (P51B111-C honest remaining), palette hints lied after a
rebind (welcome hints too), reversed multi-word queries found
nothing among 58 commands, Home/End/Page keys were dead, IME Enter
ran the command and IME Escape closed the palette, switching
palette mode wiped typed words, Export with no chat opened a dead
format dialog, Ctrl+P opened the palette underneath a modal dialog,
held/repeated Enter re-ran commands against the hidden list,
command result counts were never announced, desktop mode buttons
were 36px, and the phone palette list stopped at 320px over an
empty half-sheet.
Run: TMPDIR=/tmp/s112c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b112_c_palette.py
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

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b112probe", "password": "Probe-Test-Password-123"})
    _, tok = base.api(burl, "/api/auth/login",
                      {"username": "p51b112probe", "password": "Probe-Test-Password-123"})
    token = tok.get("access_token") or tok.get("token") or ""
    for title in ("Alpha plan for college", "Beta budget notes"):
        base.api(burl, "/api/chats", {"title": title, "model": "mock::smoke-test"}, token)
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        widths = [(1280, 900), (390, 844)]
        if os.environ.get("S112C_ONLY"):
            widths = [x for x in widths if str(x[0]) == os.environ["S112C_ONLY"]]
        for w, h in widths:
            ctx = browser.new_context(viewport={"width": w, "height": h},
                has_touch=w < 500, is_mobile=w < 500, service_workers="block")
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
            p = ctx.new_page(); p.set_default_timeout(20000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            base.login_ui(p, furl, "p51b112probe"); p.wait_for_timeout(1200)

            def sidebar():
                if w < 500 and not p.evaluate(
                        "()=>document.querySelector('#sidebar').classList.contains('mobile-open')"):
                    p.locator("#mobileSidebarToggle").click(); p.wait_for_timeout(450)
            def hist():
                return p.evaluate("()=>document.querySelector('#chatHistory').innerText")
            def searchval():
                return p.evaluate("()=>document.querySelector('#searchChats').value")
            def palette_open():
                return p.evaluate(
                    "()=>!document.querySelector('#paletteOverlay')?.classList.contains('hidden')")
            def open_alpha_and_search():
                sidebar()
                p.evaluate("""()=>[...document.querySelectorAll('.chat-item')]
                  .find(e=>e.innerText.includes('Alpha'))?.click()""")
                p.wait_for_timeout(900); sidebar()
                p.locator("#searchChats").click(); p.keyboard.type("Alpha")
                p.wait_for_timeout(900)

            # Ctrl+K resets the sidebar view.
            open_alpha_and_search()
            p.keyboard.press("Control+k"); p.wait_for_timeout(1000); sidebar()
            check(f"{w} Ctrl+K New chat resets sidebar to full list",
                  searchval() == "" and "Beta budget" in hist(),
                  f"search={searchval()!r}")
            # Ctrl+K already-new also resets (search again first).
            sidebar(); p.locator("#searchChats").click()
            p.keyboard.type("Alpha"); p.wait_for_timeout(900)
            p.keyboard.press("Control+k"); p.wait_for_timeout(800); sidebar()
            check(f"{w} Ctrl+K already-new resets sidebar + says so",
                  searchval() == "" and "Beta budget" in hist()
                  and "already on a new chat" in p.evaluate("()=>document.body.innerText"))

            # Palette geometry + targets.
            open_alpha_and_search()
            p.keyboard.press("Control+p"); p.wait_for_timeout(900)
            geo = p.evaluate("""()=>{const q=s=>document.querySelector(s);
              const r=s=>{const b=q(s).getBoundingClientRect();
                return [Math.round(b.width),Math.round(b.height),Math.round(b.bottom)]};
              return {mode:r('.palette-modes button'),input:r('#paletteInput'),
                item:r('.palette-item'),list:r('#paletteList'),hint:r('.palette-hint'),
                items:q('#paletteList').querySelectorAll('.palette-item').length,
                status:q('#paletteStatus').textContent,
                overflow:document.documentElement.scrollWidth-innerWidth}}""")
            floor = 44 if w < 500 else 40
            check(f"{w} palette targets >= {floor}px, overflow 0",
                  geo["mode"][1] >= floor and geo["input"][1] >= floor
                  and geo["item"][1] >= floor and geo["overflow"] <= 1, str(geo))
            check(f"{w} command count announced",
                  geo["status"] == f"{geo['items']} results", geo["status"])
            if w < 500:
                check(f"{w} palette list fills sheet (no empty half)",
                      geo["list"][1] > 400 and geo["hint"][2] >= h - 2, str(geo))

            # Multi-word any order.
            p.keyboard.type("settings open"); p.wait_for_timeout(500)
            labels = p.evaluate(
                "()=>[...document.querySelectorAll('.palette-item span')].map(e=>e.textContent)")
            check(f"{w} reversed multi-word query matches",
                  "Open Settings" in labels, str(labels[:4]))
            p.keyboard.press("Control+a"); p.keyboard.type("chat new"); p.wait_for_timeout(400)
            labels = p.evaluate(
                "()=>[...document.querySelectorAll('.palette-item span')].map(e=>e.textContent)")
            check(f"{w} 'chat new' finds New chat", labels[:1] == ["New chat"], str(labels[:3]))

            # Home/End/Page keys over the full list.
            p.keyboard.press("Control+a"); p.keyboard.press("Backspace"); p.wait_for_timeout(400)
            sel = lambda: p.evaluate(
                "()=>document.querySelector('.palette-item.selected')?.dataset.idx")
            p.keyboard.press("End"); p.wait_for_timeout(300)
            end_idx = sel()
            p.keyboard.press("Home"); p.wait_for_timeout(300)
            home_idx = sel()
            p.keyboard.press("PageDown"); p.wait_for_timeout(300)
            page_idx = sel()
            p.keyboard.press("PageUp"); p.wait_for_timeout(300)
            check(f"{w} End/Home/PageDown/PageUp move selection",
                  int(end_idx) == geo["items"] - 1 and home_idx == "0"
                  and page_idx == "10" and sel() == "0",
                  f"end={end_idx} home={home_idx} page={page_idx}")

            # IME Enter/Escape do not run/close.
            p.evaluate("""()=>document.querySelector('#paletteInput').dispatchEvent(
              new KeyboardEvent('keydown',{key:'Enter',bubbles:true,isComposing:true}))""")
            p.wait_for_timeout(400)
            ime_enter = palette_open()
            p.evaluate("""()=>document.querySelector('#paletteInput').dispatchEvent(
              new KeyboardEvent('keydown',{key:'Escape',bubbles:true,isComposing:true}))""")
            p.wait_for_timeout(400)
            check(f"{w} IME Enter/Escape keep palette open",
                  ime_enter and palette_open())

            # Mode switch keeps typed words.
            p.locator("#paletteInput").click(); p.keyboard.type("Alpha"); p.wait_for_timeout(400)
            p.evaluate("()=>document.querySelector('[data-palette-mode=content]').click()")
            p.wait_for_timeout(1200)
            kept = p.evaluate("()=>document.querySelector('#paletteInput').value")
            content_labels = p.evaluate(
                "()=>[...document.querySelectorAll('.palette-item span')].map(e=>e.textContent)")
            p.evaluate("()=>document.querySelector('[data-palette-mode=commands]').click()")
            p.wait_for_timeout(900)
            check(f"{w} mode switch keeps words + content finds Alpha chat",
                  kept == "Alpha"
                  and p.evaluate("()=>document.querySelector('#paletteInput').value") == "Alpha"
                  and any("Alpha plan" in (x or "") for x in content_labels),
                  f"kept={kept!r} content={content_labels[:3]}")

            # Palette New chat resets sidebar.
            p.keyboard.press("Control+a"); p.keyboard.type("New chat"); p.wait_for_timeout(400)
            p.keyboard.press("Enter"); p.wait_for_timeout(1000); sidebar()
            check(f"{w} palette New chat resets sidebar to full list",
                  searchval() == "" and "Beta budget" in hist(),
                  f"search={searchval()!r}")

            # Export with no active chat: says so, no dead dialog.
            p.keyboard.press("Control+p"); p.wait_for_timeout(800)
            p.keyboard.type("Export current"); p.wait_for_timeout(400)
            p.keyboard.press("Enter"); p.wait_for_timeout(700)
            check(f"{w} export no-chat says so, no dialog",
                  not p.evaluate("()=>!!document.querySelector('dialog[open]')")
                  and "No active chat to export" in p.evaluate("()=>document.body.innerText"))

            # Ctrl+P does not open under a modal dialog (filters dialog).
            sidebar(); p.locator("#chatHistoryFilters").click(); p.wait_for_timeout(700)
            dialog_open = p.evaluate("()=>!!document.querySelector('dialog[open]')")
            p.keyboard.press("Control+p"); p.wait_for_timeout(700)
            check(f"{w} Ctrl+P blocked under modal dialog",
                  dialog_open and not palette_open())
            p.keyboard.press("Escape"); p.wait_for_timeout(500)

            # Repeated Enter runs a command once (one toast).
            p.keyboard.press("Control+p"); p.wait_for_timeout(800)
            p.keyboard.type("Toggle web search"); p.wait_for_timeout(400)
            p.evaluate("""()=>{const i=document.querySelector('#paletteInput');
              for(let n=0;n<3;n++) i.dispatchEvent(new KeyboardEvent(
                'keydown',{key:'Enter',bubbles:true,repeat:n>0}))}""")
            p.wait_for_timeout(1200)
            toasts = p.evaluate("""()=>[...document.querySelectorAll('.toast')]
              .filter(e=>/Web search (on|off|unavailable)/.test(e.innerText)).length""")
            check(f"{w} repeated Enter runs command exactly once",
                  toasts == 1 and not palette_open(), f"toasts={toasts}")

            # Rebind truth: new-chat -> Ctrl+Alt+N (full-replace PUT
            # through the page's own session, merged over current).
            status = p.evaluate("""async () => {
              const base = localStorage.getItem('sangam-api-base');
              const headers = {'Content-Type':'application/json',
                Authorization:'Bearer '+localStorage.getItem('sangam-access-token')};
              const cur = await (await fetch(base+'/user/settings',{headers})).json();
              const settings = {...(cur.settings||{}),
                customShortcuts: JSON.stringify({'new-chat':'ctrl+alt+n'})};
              const res = await fetch(base+'/user/settings',
                {method:'PUT',headers,body:JSON.stringify({settings})});
              return res.status;
            }""")
            p.reload(); p.wait_for_timeout(2500)
            welcome = p.evaluate("""()=>document.querySelector(
              '[data-shortcut-hint=new-chat] kbd')?.textContent""")
            p.keyboard.press("Control+p"); p.wait_for_timeout(900)
            hint = p.evaluate("""()=>[...document.querySelectorAll('.palette-item')]
              .find(e=>e.innerText.startsWith('New chat'))?.querySelector('kbd')?.textContent""")
            check(f"{w} rebind shown in welcome + palette hints",
                  status == 200 and welcome == "Ctrl+Alt+N" and hint == "Ctrl+Alt+N",
                  f"put={status} welcome={welcome!r} palette={hint!r}")
            p.keyboard.press("Escape"); p.wait_for_timeout(400)
            p.evaluate("""async () => {
              const base = localStorage.getItem('sangam-api-base');
              const headers = {'Content-Type':'application/json',
                Authorization:'Bearer '+localStorage.getItem('sangam-access-token')};
              const cur = await (await fetch(base+'/user/settings',{headers})).json();
              const settings = {...(cur.settings||{}), customShortcuts:'{}'};
              await fetch(base+'/user/settings',
                {method:'PUT',headers,body:JSON.stringify({settings})});
            }""")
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
