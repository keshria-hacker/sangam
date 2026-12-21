"""P51B91-C probe: settings search plain-word dead ends.

Desktop 1280x900 + phone 390x844. At base, searching Settings for
things that exist returned nothing: "night"/"night mode" (Theme is
in Design your Sangam; the schema synonym never reaches custom
sections), "vibration" (Haptic feedback says "Vibrate"),
"username" (shown in Profile & password), "incognito" (Temporary
chat), "otp" (Security authenticator), "change name", "backup now",
and the header actions "reset settings"/"export settings"/
"import settings" (buttons sat above the results, unsearchable).
Run: TMPDIR=/dev/shm/p51b91c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b91_c_settings.py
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
    p.wait_for_timeout(600)
    return p.evaluate("""() => [...document.querySelectorAll('.sp-list .sp-setting-row')]
      .filter(e => e.checkVisibility())
      .map(e => (e.querySelector('.sp-setting-label')?.innerText
        || e.querySelector('button')?.innerText || '').trim())""")

WANT = [("night", "Theme (Paper or Ink)"),
        ("night mode", "Theme (Paper or Ink)"),
        ("vibration", "Haptic feedback"),
        ("username", "Display name & avatar"),
        ("incognito", "Temporary chat by default"),
        ("otp", "Security"),
        ("change name", "Display name & avatar"),
        ("backup now", "Back up now"),
        ("reset settings", "Reset all settings"),
        ("export settings", "Export settings"),
        ("import settings", "Import settings")]

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b91probe", "password": "Probe-Test-Password-123"})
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
            f29.login(p, furl, "p51b91probe"); p.wait_for_timeout(1200)
            p.evaluate("async () => { const m = await import('/js/features/tabs/tabs.js'); m.showTool('settings'); }")
            p.wait_for_selector("#spSearchInput", timeout=15000)
            p.wait_for_timeout(1000)
            for q, want in WANT:
                res = search(p, q)
                check(f"{w} search {q!r} finds {want!r}", want in res, str(res[:4]))
            # Reset result only focuses the header button — pressing
            # it (with its confirm) stays the user's own action.
            search(p, "reset settings")
            p.locator(".sp-list .sp-setting-row button",
                      has_text="Reset all settings").first.click()
            p.wait_for_timeout(600)
            state = p.evaluate("""() => ({focus: document.activeElement?.id,
              dialog: [...document.querySelectorAll('button')]
                .filter(e => e.checkVisibility())
                .some(e => e.innerText.trim() === 'Cancel'),
              overflow: document.documentElement.scrollWidth - innerWidth})""")
            check(f"{w} reset result focuses header button, no dialog yet",
                  state["focus"] == "spResetAll" and not state["dialog"]
                  and state["overflow"] <= 1, str(state))
            # Night result lands on the real Theme control in Design.
            search(p, "night mode")
            p.locator(".sp-list .sp-setting-row button",
                      has_text="Theme (Paper or Ink)").first.click()
            p.wait_for_selector('[data-design-key="theme"]', timeout=15000)
            p.wait_for_timeout(800)
            vis = p.evaluate("""() => { const e = document.querySelector('[data-design-key="theme"]');
              return !!e && e.checkVisibility(); }""")
            check(f"{w} night mode lands on Theme control", vis)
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
