"""FIX41-D probe E: verify fixes — writing output transparent measure
(1440+390), sidebar F2 rename, poster artwork twin names, tab title
Shift+F10, reference three-dots gone.
Run: TMPDIR=/dev/shm/s41d ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix41e_screens.py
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
        for w in (1440, 390):
            c, p = fresh(browser, burl, furl, w)
            try:
                if open_tool(p, "create.documents"):
                    p.locator("[data-create-more]").first.click(); p.wait_for_timeout(400)
                    p.locator('[data-createsub="writing"]').first.click()
                    p.wait_for_timeout(800)
                    p.locator("[data-ws-purge-input]").fill(
                        "Hello\u200b world.\nSecond line of cleaned text.")
                    p.locator("[data-ws-purge-run]").click()
                    p.wait_for_timeout(2000)
                    m = p.evaluate(r"""() => {
                      const o=document.querySelector('[data-ws-purge-out]');
                      const s=getComputedStyle(o), r=o.getBoundingClientRect();
                      return {bg:s.backgroundColor,border:s.borderTopWidth,
                        font:s.fontFamily.split(',')[0],size:s.fontSize,
                        pad:s.padding,w:Math.round(r.width),h:Math.round(r.height),
                        hidden:o.hidden,text:o.innerText.slice(0,40)};}""")
                    print(f"== {w} writing-after {json.dumps(m)}", flush=True)
            except Exception as e:
                print("writing err", w, str(e)[:200], flush=True)
            c.close()

        c, p = fresh(browser, burl, furl, 1440)
        try:
            p.locator("#messageInput").fill("Rename me please")
            p.keyboard.press("Enter"); p.wait_for_timeout(5000)
            rows = p.locator(".chat-item")
            print("sidebar rows", rows.count(), flush=True)
            if rows.count():
                info = rows.first.evaluate(
                    "e=>({label:e.getAttribute('aria-label'),title:e.title})")
                print(f"== sidebar-row-after {json.dumps(info)}", flush=True)
                rows.first.focus(); p.keyboard.press("F2"); p.wait_for_timeout(700)
                ren = p.evaluate(r"""() => ({
                  renameInput: !!document.querySelector('input[aria-label^="Rename chat"]'),
                  activeLabel: document.activeElement?.getAttribute?.('aria-label')})""")
                print(f"== sidebar-F2-after {json.dumps(ren)}", flush=True)
                p.keyboard.press("Escape"); p.wait_for_timeout(400)
            tab = p.evaluate(r"""() => {
              const t=document.querySelector('[data-tab-id]');
              return t ? {title:t.title} : null;}""")
            print(f"== tab-title {json.dumps(tab)}", flush=True)
        except Exception as e:
            print("sidebar err", str(e)[:240], flush=True)
        c.close()

        c, p = fresh(browser, burl, furl, 1440)
        try:
            if open_tool(p, "create.poster"):
                names = p.evaluate(r"""() => [...document.querySelectorAll('[data-poster-art]')]
                  .slice(0,3).map(e=>e.getAttribute('aria-label'))""")
                print(f"== poster-artwork-names {json.dumps(names)}", flush=True)
            if open_tool(p, "library.reference"):
                r = p.evaluate(AUDIT)
                print(f"== reference-after {json.dumps({k: v for k, v in r.items() if v})}",
                      flush=True)
        except Exception as e:
            print("poster/ref err", str(e)[:200], flush=True)
        c.close()
        browser.close()

if __name__ == "__main__":
    harness.run = run; harness.main()
