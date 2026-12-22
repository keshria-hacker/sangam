"""P51B115-C probe: Settings self-organized re-probe (owner complaint).

Audit at base fd73398f0 (1280x900 + 390x844, real backend + Chromium):
12 categories/hints/order, search one-place, draft kept, save truth,
keyboard/tap. Clean at base: overflow 0, no duplicate row labels or
search titles, draft through search/category kept, toggle persists
across reload, tap targets 40/44, hints present. Measured defects:
schema rows floated headingless above named sections in nine
categories/groups and All models opened with Default image/System
above Default & pinned models; exact 'Web search' ranked below
'Web search test query', category words 'general'/'privacy' led
with other categories' description matches; ArrowUp on the first
search result silently changed+saving Chat width 0->20 and Escape
in results did nothing; every row's Reset was a Tab stop even when
unchanged and claimed 'restored' at default; landing on a search
result wiped the search words with no way back.
Run: TMPDIR=/tmp/s115c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b115_c_settings.py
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

def open_settings(p, furl, user):
    f29.login(p, furl, user); p.wait_for_timeout(900)
    p.evaluate("async()=>{const m=await import('/js/features/tabs/tabs.js');m.showTool('settings');}")
    p.wait_for_selector("#spSearchInput"); p.wait_for_timeout(600)

def goto(p, cat, chip=None):
    p.evaluate(f"document.querySelector('.sp-cat[data-cat=\"{cat}\"]').click()")
    p.wait_for_timeout(650)
    if chip:
        p.evaluate("""(g)=>{const b=[...document.querySelectorAll('.sp-subnav-chip')]
          .find(x=>x.innerText.trim()===g);b&&b.click()}""", chip)
        p.wait_for_timeout(650)

def search(p, q):
    p.evaluate("""(q)=>{const i=document.querySelector('#spSearchInput');i.focus();
      document.execCommand('selectAll',false,null);
      document.execCommand('insertText',false,q);}""", q)
    p.wait_for_timeout(600)
    return p.evaluate("""()=>[...document.querySelectorAll('#spList .sp-setting-row')]
      .filter(e=>e.checkVisibility()).map(r=>(r.querySelector('.sp-setting-label')
      ?.innerText||r.querySelector('button')?.innerText||'')
      .replace(/\\(changed from default\\)/,'').replace(/\\s+/g,' ').trim())""")

ORDER = """()=>[...document.querySelectorAll('#spList h3,#spList .sp-setting-label')]
  .filter(e=>e.checkVisibility()).map(e=>(e.tagName==='H3'?'## ':'')
  +e.innerText.replace(/\\(changed from default\\)/,'').replace(/\\s+/g,' ').trim())"""

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b115probe", "password": "Probe-Test-Password-123"})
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
            open_settings(p, furl, "p51b115probe")

            cats = p.evaluate(
                "()=>[...document.querySelectorAll('.sp-cat')].map(b=>b.querySelector('span').innerText.trim())")
            check(f"{w} 12 categories in order", cats == [
                "General", "Appearance", "Chat & Composer", "Writing",
                "Voice & Output", "Knowledge & Memory", "Research & Web",
                "Providers & routing", "Agents & Safety", "Usage",
                "Privacy & Data", "Devices"], str(cats))

            # Row blocks sit under a plain heading; All models first
            # place is Default & pinned models.
            for cat, chip, heading in [
                    ("general", "Notifications", "## Notification switches"),
                    ("general", "Opening & about", "## Opening choices"),
                    ("writing", None, "## How replies are written"),
                    ("knowledge", None, "## Memory & uploads"),
                    ("research", None, "## Web search choices"),
                    ("agents", None, "## Agent limits & approvals"),
                    ("privacy", None, "## Data choices"),
                    ("devices", None, "## LAN access switches")]:
                goto(p, cat, chip); p.wait_for_timeout(700)
                order = p.evaluate(ORDER)
                check(f"{w} {cat} rows under {heading!r}",
                      order[:1] == [heading.upper()], str(order[:3]))
            goto(p, "models", "All models"); p.wait_for_timeout(900)
            order = p.evaluate(ORDER)
            check(f"{w} All models: Default & pinned before other choices",
                  order.index("## Default & pinned models")
                  < order.index("## OTHER MODEL CHOICES")
                  < order.index("Default image model"), str(order[:6]))
            check(f"{w} models hint names local models",
                  "local models" in p.evaluate(
                      "()=>document.querySelector('#spCatHint').innerText"))

            # Search: exact name first, category word lands at home,
            # one result per setting (no duplicate titles).
            res = search(p, "web search")
            check(f"{w} exact 'web search' first", res[:1] == ["Web search"], str(res[:3]))
            res = search(p, "general")
            check(f"{w} 'general' lands on General places",
                  res[:1] != ["Technical depth"] and len(res) == len(set(res)),
                  str(res[:4]))
            res = search(p, "privacy")
            check(f"{w} 'privacy' lands on Privacy places",
                  res[:1] == ["Data overview"], str(res[:4]))
            res = search(p, "dark mode")
            check(f"{w} 'dark mode' one place", res == ["Theme (Paper or Ink)"], str(res))

            # Keyboard: ArrowUp from first result returns to search
            # words without editing the setting; Escape clears.
            goto(p, "chat")
            before = p.evaluate(
                "()=>document.querySelector('[aria-label=\"Chat width (exact pixels)\"]')?.value")
            search(p, "chat width")
            p.keyboard.press("ArrowDown"); p.wait_for_timeout(250)
            p.keyboard.press("ArrowUp"); p.wait_for_timeout(250)
            check(f"{w} ArrowUp returns to search, value untouched",
                  p.evaluate("()=>document.activeElement?.id") == "spSearchInput"
                  and p.evaluate("()=>document.querySelector('[aria-label=\"Chat width (exact pixels)\"]')?.value") == before)
            p.keyboard.press("ArrowDown"); p.wait_for_timeout(250)
            p.keyboard.press("Escape"); p.wait_for_timeout(500)
            check(f"{w} Escape in results clears search, focus back",
                  p.evaluate("()=>[document.querySelector('#spSearchInput').value,"
                             "document.activeElement?.id]") == ["", "spSearchInput"])

            # Back to search results after landing on a result.
            search(p, "dark mode")
            p.evaluate("""()=>{const b=[...document.querySelectorAll('#spList .sp-setting-row button')]
              .find(x=>x.innerText.includes('Theme'));b.click()}""")
            p.wait_for_timeout(1000)
            check(f"{w} landing offers way back to results",
                  "dark mode" in (p.evaluate(
                      "()=>document.querySelector('#spBackRow button')?.innerText") or ""))
            p.evaluate("document.querySelector('#spBackRow button').click()")
            p.wait_for_timeout(700)
            check(f"{w} back restores search words + results",
                  p.evaluate("()=>document.querySelector('#spSearchInput').value") == "dark mode"
                  and p.evaluate("()=>document.querySelector('#spTitle').innerText") == "Search results")
            goto(p, "chat")
            check(f"{w} manual category clears back chip",
                  p.evaluate("()=>document.querySelector('#spBackRow').hidden") is True)

            # Reset: unchanged is not a Tab stop and tells the truth;
            # changed is a Tab stop and resets.
            tabs = p.evaluate("""()=>[...document.querySelectorAll('.sp-reset-btn')]
              .map(b=>b.tabIndex)""")
            check(f"{w} unchanged Resets are not Tab stops",
                  bool(tabs) and all(t == -1 for t in tabs), str(tabs[:5]))
            p.evaluate("""()=>document.querySelector('.sp-setting-row[data-key="showThinking"]')
              .querySelector('.sp-reset-btn').click()""")
            p.wait_for_timeout(600)
            check(f"{w} unchanged Reset says already at default",
                  "Already at default" in (p.evaluate(
                      "()=>document.querySelector('.toast-container')?.innerText") or ""))
            p.evaluate("""()=>{const e=document.querySelector('[aria-label="Chat width (exact pixels)"]');
              e.scrollIntoView();e.focus();document.execCommand('selectAll',false,null);
              document.execCommand('insertText',false,'800')}""")
            p.keyboard.press("Enter"); p.wait_for_timeout(900)
            check(f"{w} changed Reset becomes a Tab stop",
                  p.evaluate("""()=>document.querySelector('[aria-label="Chat width (exact pixels)"]')
                    .closest('.sp-setting-row').querySelector('.sp-reset-btn').tabIndex""") == 0)
            p.evaluate("""()=>document.querySelector('[aria-label="Chat width (exact pixels)"]')
              .closest('.sp-setting-row').querySelector('.sp-reset-btn').click()""")
            p.wait_for_timeout(700)
            check(f"{w} reset restores + leaves Tab order",
                  p.evaluate("""()=>{const e=document.querySelector('[aria-label="Chat width (exact pixels)"]');
                    return [e.value,e.closest('.sp-setting-row')
                      .querySelector('.sp-reset-btn').tabIndex]}""") == ["0", -1])

            # Draft kept + save truth still hold (110 contract).
            goto(p, "general", "You"); p.wait_for_selector("[data-profile-name]")
            p.wait_for_timeout(600)
            p.evaluate("""()=>{const e=document.querySelector('[data-profile-name]');
              e.scrollIntoView();e.focus();document.execCommand('selectAll',false,null);
              document.execCommand('insertText',false,'Draft115XYZ')}""")
            p.wait_for_timeout(250)
            goto(p, "chat"); goto(p, "general", "You"); p.wait_for_timeout(800)
            check(f"{w} typed profile words kept on round-trip",
                  p.evaluate("()=>document.querySelector('[data-profile-name]')?.value")
                  == "Draft115XYZ")
            p.evaluate("document.querySelector('[data-profile-save]').click()")
            p.wait_for_timeout(1400)
            check(f"{w} profile save clears draft marker",
                  p.evaluate("""()=>document.querySelector(
                    '[data-settings-section="profile"]')?.dataset.workspaceDraft""")
                  == "false")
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
