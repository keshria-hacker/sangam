"""P51B94-C probe: settings search plurals + plain words.

Desktop 1280x900 + phone 390x844. At base (audit, 1280): "sounds",
"passwords", "larger text", "increase font", "decrease font",
"animation(s)", "haptics", "longer/shorter replies", "custom
instructions", "tone", "translate", "search engine", "suggestions",
"folders", "attachments", "code theme", "syntax highlighting",
"word wrap", "forgot password", "image size" returned nothing and
"max tokens"/"follow system"/"text to speech" missed their control
— every one is an existing setting. Honest non-mappings stay dead
(timezone, currency, camera, spellcheck: no such setting).
Run: TMPDIR=/tmp/p51b94c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b94_c_settings.py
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

def search(p, q):
    p.locator("#spSearchInput").fill(q)
    p.wait_for_timeout(500)
    return p.evaluate("""() => [...document.querySelectorAll('.sp-list .sp-setting-row')]
      .filter(e => e.checkVisibility())
      .map(e => (e.querySelector('.sp-setting-label')?.innerText
        || e.querySelector('button')?.innerText || '').trim())""")

WANT = [("sounds", "Notification sound"), ("passwords", "Change password"),
        ("larger text", "Text size"), ("increase font", "Text size"),
        ("decrease font", "Text size"), ("animation", "Reduce motion"),
        ("animations", "Reduce motion"), ("haptics", "Haptic feedback"),
        ("longer replies", "Reply length limit"),
        ("shorter replies", "Reply length limit"),
        ("custom instructions", "Account system prompt"),
        ("tone", "Formality"), ("translate", "Language"),
        ("search engine", "Web search provider"),
        ("suggestions", "Follow-up auto-generation"),
        ("folders", "Make Sangam yours"),
        ("attachments", "Compress images on attach"),
        ("code theme", "Code colours"),
        ("syntax highlighting", "Code colours"),
        ("word wrap", "Wrap long code lines"),
        ("forgot password", "Change password"),
        ("image size", "Image max width"),
        ("max tokens", "Reply length limit"),
        ("follow system", "Theme (Paper or Ink)"),
        ("text to speech", "Voice for reading replies"),
        ("font-size", "Text size"), ("dark-mode", "Theme (Paper or Ink)")]
DEAD = ["timezone", "currency", "camera", "spellcheck"]

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b94probe", "password": "Probe-Test-Password-123"})
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in [(1280, 900), (390, 844)]:
            ctx = browser.new_context(viewport={"width": w, "height": h},
                has_touch=w < 500, is_mobile=w < 500, service_workers="block")
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
            p = ctx.new_page(); p.set_default_timeout(20000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            f29.login(p, furl, "p51b94probe"); p.wait_for_timeout(1200)
            p.evaluate("async () => { const m = await import('/js/features/tabs/tabs.js'); m.showTool('settings'); }")
            p.wait_for_selector("#spSearchInput", timeout=15000)
            p.wait_for_timeout(1000)
            for q, want in WANT:
                res = search(p, q)
                check(f"{w} search {q!r} finds {want!r}", want in res, str(res[:4]))
            for q in DEAD:
                res = search(p, q)
                check(f"{w} search {q!r} stays honestly empty", not res, str(res[:3]))
            # Code theme result lands on the real Design control.
            search(p, "code theme")
            p.locator(".sp-list .sp-setting-row button",
                      has_text="Code colours").first.click()
            p.wait_for_selector('[data-design-key="codeTheme"]', timeout=15000)
            p.wait_for_timeout(800)
            state = p.evaluate("""() => { const e = document.querySelector('[data-design-key="codeTheme"]');
              return {vis: !!e && e.checkVisibility(),
                overflow: document.documentElement.scrollWidth - innerWidth}; }""")
            check(f"{w} code theme lands on Code colours control",
                  state["vis"] and state["overflow"] <= 1, str(state))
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
