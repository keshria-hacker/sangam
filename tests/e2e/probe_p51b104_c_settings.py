"""P51B104-C probe: settings search order/duplicates + browse order.

Audit at base 44af66385 (1280x900 + 390x844, all 12 categories +
sub-groups, 180 queries): overflow 0, no duplicate row/heading
labels. Measured defects: category labels + camelCase keys in the
schema haystack flooded broad searches (chat 52, model 37, composer
29, provider 27, general 20, token 19, routing 12); prefix of a
different word outranked exact words ('lan' led with Language/
Landing, 'research' with the researcher preset, 'web' with
webhook/website, 'import' with important); every provider key
matched provider/model/chat/token and the gateway key appeared
twice; export/import/background read as generic duplicate sections;
'show attach', 'message actions', 'sidebar starts open', 'home',
'recent chats', 'engine url', 'encryption', 'secure' and exact key
names were dead ends; connected services appended unranked (exact
'Slack' last, 'connect' listed every service); Save budgets ranked
before the budget limits. Browse: memory switches below Search
tuning, 'Usage screen opens on' below the Budgets ledger, About
below 38 shortcut rows, web search provider last, system/title
rows before Default image model.
Run: TMPDIR=/dev/shm/s104c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b104_c_settings.py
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

RESULTS = """()=>{
 const rows=[...document.querySelectorAll('.sp-list .sp-setting-row')]
   .filter(e=>e.checkVisibility());
 return rows.map(r=>{
   const b=r.querySelector('button');
   const lab=r.querySelector('.sp-setting-label');
   return (lab?lab.innerText:(b?b.innerText:'')).trim().replace(/\\s+/g,' ');
 });
}"""
ORDER = """()=>{
 const out=[];
 for(const e of document.querySelectorAll(
   '.sp-list [data-settings-section], .sp-list .sp-setting-row')){
   if(!e.checkVisibility()) continue;
   out.push(e.dataset.settingsSection
     ? 'SEC:'+e.getAttribute('aria-label')
     : 'ROW:'+(e.querySelector('.sp-setting-label')?.innerText||'').trim());
 }
 return out;
}"""
ACTIVE = """()=>{const e=document.activeElement;return e?
  (e.getAttribute('aria-label')||e.innerText||e.placeholder||'')
  .trim().replace(/\\s+/g,' ').slice(0,70):''}"""


def open_settings(p, furl, user):
    f29.login(p, furl, user); p.wait_for_timeout(1000)
    p.evaluate("async()=>{const m=await import('/js/features/tabs/tabs.js');m.showTool('settings');}")
    p.wait_for_selector("#spSearchInput"); p.wait_for_timeout(600)


def search(p, q):
    p.locator("#spSearchInput").fill(q); p.wait_for_timeout(650)
    return p.evaluate(RESULTS)


def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b104probe", "password": "Probe-Test-Password-123"})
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
            open_settings(p, furl, "p51b104probe")
            cats = p.evaluate(
                "()=>[...document.querySelectorAll('.sp-cat')].map(b=>b.dataset.cat)")
            bad = []
            orders = {}
            for cat in cats:
                p.evaluate(f"document.querySelector('.sp-cat[data-cat=\"{cat}\"]').click()")
                p.wait_for_timeout(650)
                groups = p.evaluate(
                    "()=>[...document.querySelectorAll('.sp-subnav-chip')]"
                    ".map(b=>b.innerText.trim())")
                for g in [None] + groups:
                    if g:
                        p.evaluate("""(g)=>{const b=[...document.querySelectorAll('.sp-subnav-chip')]
                          .find(x=>x.innerText.trim()===g);b&&b.click()}""", g)
                        p.wait_for_timeout(550)
                    orders[f"{cat}/{g or '-'}"] = p.evaluate(ORDER)
                    ov = p.evaluate(
                        "()=>document.documentElement.scrollWidth-innerWidth")
                    if ov > 1:
                        bad.append((cat, g, ov))
            check(f"{w} all categories overflow 0", not bad, str(bad[:2]))
            know = orders["knowledge/-"]
            check(f"{w} knowledge memory switches before Search tuning",
                  know.index("ROW:Auto-extract memories")
                  < know.index("SEC:Memories")
                  < know.index("SEC:Search tuning"), str(know))
            usage = orders["usage/-"]
            check(f"{w} usage opening row before Usage/Budgets",
                  usage[0] == "ROW:Usage screen opens on", str(usage))
            opening = orders["general/Opening & about"]
            check(f"{w} About before Shortcuts rows",
                  opening.index("SEC:About Sangam")
                  < opening.index("SEC:Shortcuts"), str(opening[:7]))
            research = orders["research/-"]
            check(f"{w} web search provider with Web search",
                  research[:2] == ["ROW:Web search", "ROW:Web search provider"],
                  str(research))
            models = orders["models/All models"]
            check(f"{w} default image model before system/title rows",
                  models.index("ROW:Default image model")
                  < models.index("ROW:System model"), str(models[:4]))
            ctx.close()

        ctx = browser.new_context(viewport={"width": 1280, "height": 900},
                                  service_workers="block")
        ctx.add_init_script(
            f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
        p = ctx.new_page(); p.set_default_timeout(20000)
        p.on("pageerror", lambda e: errors.append(str(e)))
        open_settings(p, furl, "p51b104probe")

        # Floods cut, exact word first.
        for q, cap, first in [
                ("composer", 5, "Default composer mode"),
                ("chat", 30, "Chat width (exact pixels)"),
                ("provider", 18, "Provider API keys"),
                ("token", 10, None),
                ("general", 14, None),
                ("routing", 11, "Add routing rule"),
                ("lan", 6, "Devices & LAN access"),
                ("research", 6, "Test web search"),
                ("knowledge", 3, "Open Memories in Knowledge"),
                ("appearance", 3, "Theme (Paper or Ink)"),
                ("connect", 16, "Connected services")]:
            res = search(p, q)
            check(f"search {q!r} count<={cap}" + (f" first {first}" if first else ""),
                  len(res) <= cap and (first is None or res[:1] == [first]),
                  f"n={len(res)} {res[:4]}")
        res = search(p, "lan")
        check("lan exact LAN rows before Language/Landing",
              res.index("Allow devices on my Wi-Fi (LAN mode)")
              < res.index("Language"), str(res))
        res = search(p, "research")
        check("research exact before researcher preset",
              res.index("Web search") < res.index("Setup presets"), str(res))
        res = search(p, "import")
        check("import named places before important",
              res[:4] == ["Import settings", "Import your data",
                          "Import theme", "Import package"], str(res))
        res = search(p, "export")
        check("export named places, no generic sections",
              res[:4] == ["Export settings", "Export your data",
                          "Export theme", "Export package"]
              and "Make Sangam yours" not in res
              and "Design your Sangam" not in res, str(res))
        res = search(p, "gateway")
        check("gateway key one place",
              res.count("Smart gateway API key") == 0
              and "Gateway access key" in res, str(res))
        res = search(p, "api token")
        check("api token only Security", res == ["Security"], str(res))
        res = search(p, "budget")
        check("budget limits before Save",
              res[:3] == ["Daily budget limit", "Monthly budget limit",
                          "Save budgets"], str(res))
        res = search(p, "slack")
        check("connected Slack ranks first", res[:1] == ["Slack"], str(res))
        res = search(p, "password")
        check("password only Change password", res == ["Change password"],
              str(res))
        res = search(p, "profile")
        check("profile no preset noise",
              res == ["Display name & avatar", "Change password"], str(res))
        res = search(p, "changelog")
        check("changelog no About duplicate",
              "About Sangam" not in res and res[:1] == ["Changelog"], str(res))
        res = search(p, "background")
        check("background specific places, no generic Design",
              "Design your Sangam" not in res
              and "Background artwork" in res, str(res))

        # Dead ends now land on the exact control.
        for q, first in [("show attach", "Attach button"),
                         ("message actions", "Message actions"),
                         ("sidebar starts open", "Sidebar starts open"),
                         ("recent chats", "Recent chats on Home"),
                         ("home", "Recent chats on Home"),
                         ("engine url", "Local speech engine URL"),
                         ("fontSize", "Text size"),
                         ("defaultModel", "Default model"),
                         ("encryption", "Devices & LAN access"),
                         ("secure", "Devices & LAN access"),
                         ("tab bar", "Tab bar look"),
                         ("welcome", "Welcome greeting & artwork")]:
            res = search(p, q)
            check(f"search {q!r} first {first}", res[:1] == [first],
                  f"n={len(res)} {res[:3]}")

        # Landing focus: result opens the one place, control focused.
        search(p, "show attach")
        p.locator(".sp-list .sp-setting-row button").first.click()
        p.wait_for_timeout(900)
        check("attach result lands on Attach button control",
              p.evaluate("()=>document.querySelector('#spTitle').textContent")
              == "Appearance" and "Attach button" in p.evaluate(ACTIVE),
              p.evaluate(ACTIVE))
        search(p, "export your data")
        p.locator(".sp-list .sp-setting-row button").first.click()
        p.wait_for_timeout(900)
        check("export your data lands on Download my data",
              "Download my data" in p.evaluate(ACTIVE), p.evaluate(ACTIVE))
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
