"""P51B84-SETTINGS probe: Settings duplicates gone, one place each.

Desktop 1280x900 + phone 390x844: nav has no Most-used duplicates,
Appearance leads with Design your Sangam and repeats no key, Chat
has no look rows, General groups reach Telling, search finds one
place, overflow 0.
Run: TMPDIR=/dev/shm/settings-audit ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b84_settings.py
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

MEASURE = r"""() => {
 const cats=[...document.querySelectorAll('#spCats button.sp-cat')]
   .map(b=>b.innerText.trim().replace(/\s+/g,' '));
 const rows=[...document.querySelectorAll('.sp-setting-row[data-key]')]
   .filter(e=>e.checkVisibility()).map(e=>e.dataset.key);
 const design=[...document.querySelectorAll('[data-design-key]')]
   .map(e=>e.dataset.designKey);
 const dupDesignRows=rows.filter(k=>design.includes(k));
 const heads=[...document.querySelectorAll('.sp-list h3')]
   .filter(e=>e.checkVisibility()).map(e=>e.innerText.trim());
 return {cats, rows, designKeys:[...new Set(design)], dupDesignRows, heads,
   title:document.querySelector('#spTitle')?.innerText,
   hint:document.querySelector('#spCatHint')?.innerText,
   overflow:document.documentElement.scrollWidth-innerWidth};
}"""

def open_settings(p):
    p.evaluate("async () => { const m=await import('/js/features/tabs/tabs.js'); m.showTool('settings'); }")
    p.wait_for_selector("#spSearchInput", timeout=15000)
    p.wait_for_timeout(1200)

def click_cat(p, cat):
    p.locator(f"#spCats button[data-cat='{cat}']").click()
    p.wait_for_timeout(1400)

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b84probe", "password": "Probe-Test-Password-123"})
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in [(1280, 900), (390, 844)]:
            ctx = browser.new_context(viewport={"width": w, "height": h},
                has_touch=w < 500, is_mobile=w < 500, service_workers="block")
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
            p = ctx.new_page(); p.set_default_timeout(15000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            f29.login(p, furl, "p51b84probe"); p.wait_for_timeout(1500)
            open_settings(p)
            m = p.evaluate(MEASURE)
            print(f"MEASURE {w} general " + json.dumps(m), flush=True)
            check(f"{w} nav one list, 12 categories, no duplicates",
                  len(m["cats"]) == 12 and len(set(m["cats"])) == 12, str(m["cats"]))
            check(f"{w} overflow 0", m["overflow"] <= 1, str(m["overflow"]))
            # General > Notifications reaches Telling (was search-only)
            p.locator("[data-settings-group='notifications']").click()
            p.wait_for_timeout(1400)
            body = p.locator(".sp-list").inner_text()
            check(f"{w} notifications group has Telling + push + channels",
                  "Telling you things" in body and "Push notifications" in body
                  and "Notification channels" in body)
            # Appearance: Design first, no repeated key
            click_cat(p, "appearance")
            m = p.evaluate(MEASURE)
            print(f"MEASURE {w} appearance rows={m['rows']} heads={m['heads'][:6]}", flush=True)
            check(f"{w} appearance Design leads, no duplicate key rows",
                  m["heads"] and "Design your Sangam" in m["heads"][0]
                  and m["dupDesignRows"] == []
                  and "theme" not in m["rows"] and "accentColor" not in m["rows"],
                  str(m["dupDesignRows"]))
            check(f"{w} appearance overflow 0", m["overflow"] <= 1, str(m["overflow"]))
            # Chat: behaviour only, no look rows
            click_cat(p, "chat")
            m = p.evaluate(MEASURE)
            check(f"{w} chat has no look rows",
                  not ({"composerSize", "chatBubble", "showMessageTimes",
                        "messageSpacing"} & set(m["rows"])), str(m["rows"]))
            # Search: dark mode -> one Design place, no theme row
            p.locator("#spSearchInput").fill("dark mode")
            p.wait_for_timeout(900)
            m = p.evaluate(MEASURE)
            body = p.locator(".sp-list").inner_text()
            check(f"{w} search 'dark mode' one place",
                  "Design your Sangam" in body and "theme" not in m["rows"],
                  body[:200].replace("\n", " | "))
            p.locator("#spSearchInput").fill("password")
            p.wait_for_timeout(900)
            body = p.locator(".sp-list").inner_text()
            check(f"{w} search 'password' finds Profile & password",
                  "Change password" in body, body[:160].replace("\n", " | "))
            p.screenshot(path=f"/tmp/p51b84-settings-{w}.png")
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
