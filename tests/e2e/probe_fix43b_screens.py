"""FIX43-C probe B: expanded/open states (details, Show details, menus,
dialogs, tab picker, profile, palette), welcome/login, settings subnav.
Run: TMPDIR=/dev/shm/s43c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix43b_screens.py
Env: F43_ONLY=tool,.. F43_W=1440,390
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
import probe_fix8_uiux as base
import probe_fix43_screens as f43
from playwright.sync_api import sync_playwright
login, open_tool = f29.login, f29.open_tool
AUDIT = f43.AUDIT

EXPAND = r"""async () => {
  const root=document.querySelector('#toolViewBody')||document.body;
  let n=0;
  for(const d of root.querySelectorAll('details:not([open])')){
    if(d.checkVisibility()){d.open=true;n++;}
  }
  await new Promise(r=>setTimeout(r,250));
  for(const b of root.querySelectorAll('button')){
    const t=(b.innerText||b.getAttribute('aria-label')||'').trim();
    if(b.checkVisibility()&&/^(show details|show more|more details|advanced)/i.test(t)
       &&b.getAttribute('aria-expanded')!=='true'){try{b.click();n++;}catch(e){}}
  }
  await new Promise(r=>setTimeout(r,700));
  return n;
}"""

def show(label, r):
    keep = {k: v for k, v in r.items() if v not in ([], 0, None, "")}
    print(f"\n== {label} {json.dumps(keep)}", flush=True)

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix43scrb", "password": "Probe-Test-Password-123"})
    only = os.environ.get("F43_ONLY", "")
    tools = [t for t in f29.TOOLS if not only or t in only.split(",")]
    widths = [int(x) for x in os.environ.get("F43_W", "1440,390").split(",")]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w=1440, h=900):
            c = browser.new_context(viewport={"width": w, "height": h},
                                    has_touch=w < 500, is_mobile=w < 500,
                                    service_workers="block")
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            c.add_init_script(base.CLS_INIT)
            return c
        for w in widths:
            c = ctx(w, 900 if w > 500 else 844)
            p = c.new_page(); p.set_default_timeout(9000)
            # welcome + login (fresh, before auth)
            p.goto(furl, wait_until="domcontentloaded", timeout=60000)
            p.wait_for_timeout(1600)
            show(f"welcome@{w}", p.evaluate(AUDIT))
            try:
                p.get_by_role("button", name="Begin").click()
                p.wait_for_timeout(700)
                show(f"login@{w}", p.evaluate(AUDIT))
            except Exception as e:
                print("begin err", str(e)[:120])
            login(p, furl, "fix43scrb")
            # chrome open states: tab picker, profile menu, palette
            for label, act in [
                ("tab-picker", lambda: p.locator("#tabAdd").click()),
                ("profile-menu", lambda: p.evaluate(
                    "()=>document.querySelector('#profileBtn,.profile-btn,[data-profile]')?.click()")),
                ("palette", lambda: p.keyboard.press("Control+p")),
            ]:
                try:
                    act(); p.wait_for_timeout(800)
                    show(f"{label}@{w}", p.evaluate(AUDIT))
                    p.keyboard.press("Escape"); p.wait_for_timeout(400)
                except Exception as e:
                    print(label, "err", str(e)[:120])
            for tool in tools:
                try:
                    if open_tool(p, tool):
                        n = p.evaluate(EXPAND)
                        show(f"expanded:{tool}@{w}(n={n})", p.evaluate(AUDIT))
                except Exception as e:
                    print("err", tool, w, str(e)[:140], flush=True)
            # settings subnav chips (models + others with chips)
            try:
                if open_tool(p, "settings.models"):
                    chips = p.evaluate("""()=>[...document.querySelectorAll('.sp-subnav-chip')]
                      .filter(e=>e.checkVisibility()).map(e=>e.innerText.trim())""")
                    print("SUBNAV", w, chips, flush=True)
                    for chip in chips:
                        p.evaluate("""(t)=>{[...document.querySelectorAll('.sp-subnav-chip')]
                          .find(e=>e.innerText.trim()===t)?.click();}""", chip)
                        p.wait_for_timeout(800)
                        p.evaluate(EXPAND)
                        show(f"settings-sub:{chip}@{w}", p.evaluate(AUDIT))
            except Exception as e:
                print("subnav err", str(e)[:140])
            c.close()
        browser.close()

if __name__ == "__main__":
    harness.run = run
    harness.main()
