"""P51B88-C probe: settings search dead ends + checkbox tap rows.

Desktop 1280x900 + phone 390x844. At base, settings search for
"logout", "sign out", "help" and "delete account" returned no
results at all (sign out lived only in the profile popup, help
only as About's support/docs, account-data deletion only under
Data overview), "about" dragged in description-word noise (Open
Memories, Faster file/email search), and plain checkbox rows in
custom sections (Privacy draft recovery, Search tuning hybrid)
were ~20px tall while schema switch rows are 40/44px.
Run: TMPDIR=/dev/shm/p51b88c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b88_c_settings.py
"""
from __future__ import annotations
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
import probe_fix8_uiux as base
from playwright.sync_api import sync_playwright

CHECKS = []
def check(name, ok, detail=""):
    CHECKS.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}", flush=True)

def open_settings(p):
    p.evaluate("async () => { const m = await import('/js/features/tabs/tabs.js'); m.showTool('settings'); }")
    p.wait_for_selector("#spSearchInput", timeout=15000)
    p.wait_for_timeout(1000)

def search(p, q):
    p.locator("#spSearchInput").fill(q)
    p.wait_for_timeout(700)
    return p.evaluate("""() => [...document.querySelectorAll('.sp-list .sp-setting-row')]
      .filter(e => e.checkVisibility())
      .map(e => (e.querySelector('.sp-setting-label')?.innerText
        || e.querySelector('button')?.innerText || '').trim())""")

ROWS = """() => {
 const h = (sel) => [...document.querySelectorAll(sel)]
   .filter(e => e.checkVisibility())
   .map(e => Math.round(e.getBoundingClientRect().height));
 return {privacy: h('.privacy-overview-grid label'),
   check: h('.settings-check'), spcheck: h('.sp-check'),
   overflow: document.documentElement.scrollWidth - innerWidth};
}"""

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b88probe", "password": "Probe-Test-Password-123"})
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in [(1280, 900), (390, 844)]:
            floor = 44 if w < 500 else 40
            ctx = browser.new_context(viewport={"width": w, "height": h},
                has_touch=w < 500, is_mobile=w < 500, service_workers="block")
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
            p = ctx.new_page(); p.set_default_timeout(20000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            f29.login(p, furl, "p51b88probe"); p.wait_for_timeout(1200)
            open_settings(p)
            for q, want in [("logout", "Sign out"), ("sign out", "Sign out"),
                            ("help", "About Sangam"),
                            ("delete account", "Data overview")]:
                res = search(p, q)
                check(f"{w} search {q!r} finds {want!r}", want in res, str(res))
            res = search(p, "about")
            check(f"{w} search 'about' no description noise",
                  res[:1] == ["About Sangam"]
                  and "Open Memories in Knowledge" not in res
                  and "Faster file search" not in res
                  and "Faster email search" not in res, str(res))
            # Sign-out result lands on a real button in Profile; the
            # button asks first (cancel keeps the session).
            search(p, "logout")
            p.locator(".sp-list .sp-setting-row button",
                      has_text="Sign out").first.click()
            p.wait_for_selector("[data-profile-signout]", timeout=15000)
            p.wait_for_timeout(800)
            vis = p.evaluate("""() => { const b = document.querySelector('[data-profile-signout]');
              return b && b.checkVisibility() ? b.innerText.trim() : null; }""")
            check(f"{w} sign-out button in Profile", vis == "Sign out", str(vis))
            p.locator("[data-profile-signout]").click()
            p.wait_for_timeout(1200)
            dlg = p.evaluate("""() => [...document.querySelectorAll('button')]
              .filter(e => e.checkVisibility()).map(e => e.innerText.trim())""")
            check(f"{w} sign-out asks first", "Cancel" in dlg, str(dlg[-6:]))
            p.locator("button", has_text="Cancel").last.click()
            p.wait_for_timeout(600)
            # Checkbox rows: Privacy + Search tuning at switch height.
            p.locator("#spSearchInput").fill("")
            p.wait_for_timeout(600)
            p.locator("#spCats button[data-cat='privacy']").click()
            p.wait_for_timeout(1200)
            m = p.evaluate(ROWS)
            check(f"{w} privacy checkbox rows >={floor}px",
                  bool(m["privacy"]) and min(m["privacy"]) >= floor, str(m))
            p.locator("#spCats button[data-cat='knowledge']").click()
            p.wait_for_timeout(1200)
            m = p.evaluate(ROWS)
            check(f"{w} settings-check rows >={floor}px, overflow 0",
                  bool(m["check"]) and min(m["check"]) >= floor
                  and m["overflow"] <= 1, str(m))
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
