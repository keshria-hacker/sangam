"""FIX41-D probe C: fresh context per surface (slide editor overlay
trapped probe B). Slides editor thumbs/audit, Settings sections,
poster hints, Files busy settle, sidebar row F2 via seeded chat API,
writing output at 1440 with longer wait, search/composer wrapper
focus rings.
Run: TMPDIR=/dev/shm/s41d ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix41c_screens.py
"""
from __future__ import annotations
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
import probe_fix8_uiux as base
import probe_fix41_screens as f41
from playwright.sync_api import sync_playwright
login, open_tool = f29.login, f29.open_tool
AUDIT = f41.AUDIT

def show(label, r):
    print(f"== {label} {json.dumps({k: v for k, v in r.items() if v})}", flush=True)

def fresh(browser, burl, furl, w=1440):
    c = browser.new_context(viewport={"width": w, "height": 900},
                            has_touch=w < 500, is_mobile=w < 500,
                            service_workers="block")
    c.add_init_script(
        f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
    p = c.new_page(); p.set_default_timeout(9000)
    login(p, furl, user="fix41seed")
    return c, p

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix41seed", "password": "Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])

        # Slides editor
        for w in (1440, 390):
            c, p = fresh(browser, burl, furl, w)
            try:
                if open_tool(p, "create.documents"):
                    p.wait_for_timeout(600)
                    btn = p.get_by_role("button", name="Lesson slides")
                    print(w, "lesson btn", btn.count(), flush=True)
                    if btn.count():
                        btn.first.click(); p.wait_for_timeout(2000)
                    dump = p.evaluate(r"""() => ({
                      thumbs: document.querySelectorAll('.slide-thumb').length,
                      editor: !!document.querySelector('.slide-editor'),
                      dialogs: [...document.querySelectorAll('[role=dialog],dialog')]
                        .map(e=>(e.className||'').toString().slice(0,40)),
                      bodyText: document.body.innerText.slice(0,200)})""")
                    print(f"== {w} slides-dump {json.dumps(dump)}", flush=True)
                    show(f"{w} slides-audit", p.evaluate(AUDIT))
                    m = p.evaluate(r"""() => [...document.querySelectorAll('.slide-thumb')]
                      .slice(0,3).map(e=>({tag:e.tagName,role:e.getAttribute('role'),
                        ti:e.tabIndex,label:e.getAttribute('aria-label'),
                        current:e.getAttribute('aria-current'),
                        nestedBtns:e.querySelectorAll('button').length,
                        bg:getComputedStyle(e).backgroundColor,
                        border:getComputedStyle(e).borderTopWidth}))""")
                    print(f"== {w} slide-thumbs {json.dumps(m)}", flush=True)
            except Exception as e:
                print("slides err", w, str(e)[:200], flush=True)
            c.close()

        # Settings sections
        for w in (1440, 390):
            c, p = fresh(browser, burl, furl, w)
            try:
                if open_tool(p, "settings.models"):
                    cats = p.locator(".sp-cat")
                    for i in range(cats.count()):
                        try:
                            cats.nth(i).click(); p.wait_for_timeout(500)
                            label = cats.nth(i).inner_text().strip().split("\n")[0]
                            show(f"{w} settings[{label}]", p.evaluate(AUDIT))
                        except Exception as e:
                            print("settings cat err", w, i, str(e)[:120], flush=True)
            except Exception as e:
                print("settings err", w, str(e)[:200], flush=True)
            c.close()

        # Poster hints + files busy + writing 1440 long wait
        c, p = fresh(browser, burl, furl, 1440)
        try:
            if open_tool(p, "create.poster"):
                hints = p.evaluate(r"""() => [...document.querySelectorAll('.settings-hint')]
                  .map(e=>e.innerText.trim()).filter(t=>/drag/i.test(t))""")
                print(f"== poster-hints {json.dumps(hints)}", flush=True)
        except Exception as e:
            print("poster err", str(e)[:160], flush=True)
        c.close()

        c, p = fresh(browser, burl, furl, 1440)
        try:
            if open_tool(p, "knowledge.files"):
                p.wait_for_timeout(3500)
                busy = p.evaluate(r"""() => [...document.querySelectorAll('[aria-busy="true"]')]
                  .map(e=>e.tagName+'.'+(e.className||'').toString().slice(0,30)
                    +' "'+e.innerText.trim().slice(0,40)+'"')""")
                print(f"== files-busy-settled {json.dumps(busy)}", flush=True)
        except Exception as e:
            print("files err", str(e)[:160], flush=True)
        c.close()

        c, p = fresh(browser, burl, furl, 1440)
        try:
            if open_tool(p, "create.documents"):
                p.locator("[data-create-more]").first.click(); p.wait_for_timeout(400)
                p.locator('[data-createsub="writing"]').first.click()
                p.wait_for_timeout(800)
                p.locator("[data-ws-purge-input]").fill("Hello\u200b world.\nSecond line.")
                p.locator("[data-ws-purge-run]").click()
                p.wait_for_timeout(2500)
                m = p.evaluate(r"""() => {const o=document.querySelector('[data-ws-purge-out]');
                  return {hidden:o.hidden,text:o.innerText.slice(0,60),
                    count:document.querySelector('[data-ws-purge-count]')?.innerText};}""")
                print(f"== writing-1440-long {json.dumps(m)}", flush=True)
                # grammar check output too (offline, prose)
                show("writing-audit", p.evaluate(AUDIT))
        except Exception as e:
            print("writing err", str(e)[:200], flush=True)
        c.close()

        # Sidebar row: seed via chat send, wait longer, dump history html
        c, p = fresh(browser, burl, furl, 1440)
        try:
            p.locator("#messageInput").fill("Rename me please")
            p.keyboard.press("Enter")
            p.wait_for_timeout(6000)
            dump = p.evaluate(r"""() => ({
              rows: document.querySelectorAll('.chat-item').length,
              history: document.querySelector('.chat-history')?.innerText.slice(0,200),
              msgs: document.querySelectorAll('.msg').length})""")
            print(f"== sidebar-dump {json.dumps(dump)}", flush=True)
            rows = p.locator(".chat-item")
            if rows.count():
                info = rows.first.evaluate(r"""e=>({tag:e.tagName,role:e.getAttribute('role'),
                  ti:e.tabIndex,label:e.getAttribute('aria-label'),title:e.title,
                  text:e.innerText.trim().slice(0,60)})""")
                print(f"== sidebar-row {json.dumps(info)}", flush=True)
                rows.first.focus(); p.keyboard.press("F2"); p.wait_for_timeout(600)
                ren = p.evaluate(r"""() => ({
                  renameInput: !!document.querySelector('input[aria-label^="Rename chat"]'),
                  active: document.activeElement?.tagName})""")
                print(f"== sidebar-F2 {json.dumps(ren)}", flush=True)
            # wrapper focus rings for search + composer
            rings = p.evaluate(r"""() => {
              const out={};
              const s=document.querySelector('#searchChats, .sidebar-search input');
              if(s){s.focus(); const w=s.closest('.sidebar-search')||s.parentElement;
                out.search={wrapShadow:getComputedStyle(w).boxShadow.slice(0,60),
                  wrapBorder:getComputedStyle(w).borderTopColor};}
              const t=document.querySelector('#messageInput');
              if(t){t.focus(); let w=t.parentElement, found=null;
                for(let i=0;i<5&&w;i++){const sh=getComputedStyle(w).boxShadow;
                  if(sh!=='none'){found=w.className.toString().slice(0,40)+' '+sh.slice(0,60);break;}
                  w=w.parentElement;}
                out.composer={ancestorShadow:found};}
              const r=document.querySelector('.sidebar-resize');
              if(r){r.focus(); const a=getComputedStyle(r,'::after');
                out.resize={afterBg:a.backgroundColor,afterShadow:a.boxShadow.slice(0,60)};}
              return out;}""")
            print(f"== focus-wrappers {json.dumps(rings)}", flush=True)
        except Exception as e:
            print("sidebar err", str(e)[:240], flush=True)
        c.close()
        browser.close()

if __name__ == "__main__":
    harness.run = run; harness.main()
