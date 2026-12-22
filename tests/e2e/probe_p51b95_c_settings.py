"""P51B95-C probe: Settings + Design-your-Sangam usability beyond search.

Audit at base (1280x900 + 390x844, all 12 categories + sub-groups,
46 views): overflow 0, no unnamed controls, every visible target
>=40px except the settings search-clear button (36x36 desktop).
Design segment names repeated bare ("Show (1 of 14)", "Off (2 of
4)"); the Mode control read "Look" while search calls it Theme.
Saved themes never showed Current (not after save, not after
apply); Paper read Current with a custom banner + message-box
words set and applying it cleared neither; Reset colours dropped
keyboard focus to <body> (it disables itself). Reset design truly
reset and Paper read Current after it.
Run: TMPDIR=/tmp/p51b95c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b95_c_settings.py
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

MEASURE = """() => {
 const els=[...document.querySelectorAll('.sp-page button,.sp-page input,.sp-page select,.sp-page textarea,.sp-page a[href],.sp-page summary,label.switch')];
 const small=[], noname=[];
 for(const e of els){
   if(!e.checkVisibility()||e.disabled) continue;
   // Checkbox/radio tap target is its wrapping label.
   const target=(e.type==='checkbox'||e.type==='radio')?(e.closest('label')||e):e;
   const r=target.getBoundingClientRect();
   const name=(e.getAttribute('aria-label')||e.innerText||e.placeholder||'').trim().slice(0,40);
   // A switch's label is the tap target; its hidden checkbox is not.
   if(r.height<39.5||r.width<39.5)
     small.push([e.tagName,e.className.toString().slice(0,40),name,Math.round(r.width),Math.round(r.height)]);
   const labelled=e.getAttribute('aria-label')||e.getAttribute('aria-labelledby')
     ||(e.id&&document.querySelector(`label[for="${e.id}"]`))||e.closest('label')
     ||(['BUTTON','A','SUMMARY','LABEL'].includes(e.tagName)?(e.innerText||'').trim():'');
   if(!labelled) noname.push([e.tagName,e.type||'',e.className.toString().slice(0,40)]);
 }
 return {small,noname,overflow:document.documentElement.scrollWidth-innerWidth};
}"""
GET = """async(keys)=>{const m=await import('/js/shared/settings_store.js');
  return Object.fromEntries(keys.map(k=>[k,m.getSetting(k)]))}"""
SET = """async([k,v])=>{const m=await import('/js/shared/settings_store.js');m.setSetting(k,v)}"""


def open_settings(p, furl, user):
    f29.login(p, furl, user); p.wait_for_timeout(1000)
    p.evaluate("async()=>{const m=await import('/js/features/tabs/tabs.js');m.showTool('settings');}")
    p.wait_for_selector("#spSearchInput"); p.wait_for_timeout(600)


def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b95probe", "password": "Probe-Test-Password-123"})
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
            open_settings(p, furl, "p51b95probe")
            # Search-clear tap target.
            p.locator("#spSearchInput").fill("dark"); p.wait_for_timeout(500)
            clear = p.evaluate("""()=>{const r=document.querySelector('#spSearchClear')
              .getBoundingClientRect();return [r.width,r.height]}""")
            check(f"{w} search-clear >=40px", clear[0] >= 40 and clear[1] >= 40, str(clear))
            p.locator("#spSearchInput").fill(""); p.wait_for_timeout(400)
            # Every category (+ sub-groups): targets, names, overflow.
            cats = p.evaluate("()=>[...document.querySelectorAll('.sp-cat')].map(b=>b.dataset.cat)")
            bad = []
            for cat in cats:
                p.evaluate(f"document.querySelector('.sp-cat[data-cat=\"{cat}\"]').click()")
                p.wait_for_timeout(650)
                groups = p.evaluate("()=>[...document.querySelectorAll('.sp-subnav-chip')].map(b=>b.innerText.trim())")
                for g in [None] + groups:
                    if g:
                        p.evaluate("""(g)=>{const b=[...document.querySelectorAll('.sp-subnav-chip')]
                          .find(x=>x.innerText.trim()===g);b&&b.click()}""", g)
                        p.wait_for_timeout(550)
                    if cat == "appearance":
                        p.evaluate("document.querySelectorAll('.sp-list details').forEach(d=>d.open=true)")
                        p.wait_for_timeout(400)
                    m = p.evaluate(MEASURE)
                    if m["small"] or m["noname"] or m["overflow"] > 1:
                        bad.append((cat, g, m))
            check(f"{w} all categories targets>=40 named overflow0", not bad, str(bad[:2]))
            # Keyboard: Tab from search reaches Design controls, focus visible.
            p.evaluate("document.querySelector('.sp-cat[data-cat=\"appearance\"]').click()")
            p.wait_for_timeout(700)
            p.evaluate("document.querySelectorAll('.sp-list details').forEach(d=>d.open=false);"
                       "document.querySelector('#spSearchInput').focus()")
            seen, nofocus = [], []
            for _ in range(30):
                p.keyboard.press("Tab"); p.wait_for_timeout(50)
                f = p.evaluate("""()=>{const e=document.activeElement;if(!e)return null;
                  const cs=getComputedStyle(e);
                  return {name:(e.getAttribute('aria-label')||e.innerText||e.placeholder||'')
                    .trim().slice(0,45), outline:cs.outlineStyle+' '+cs.outlineWidth}}""")
                seen.append(f["name"])
                if f["outline"].startswith("none") or f["outline"].endswith(" 0px"):
                    nofocus.append(f)
            check(f"{w} tab reaches preset+saved+accent, focus visible",
                  any("Paper (default)" in s for s in seen)
                  and "Name for the current theme" in seen
                  and "Pick accent colour" in seen and not nofocus,
                  str(seen[:6]) + str(nofocus[:2]))
            # Segment names say which control they belong to.
            seg = p.evaluate("""()=>[...document.querySelectorAll('[data-design-key]')]
              .map(b=>b.getAttribute('aria-label'))""")
            check(f"{w} segment names unique + labelled",
                  len(seg) == len(set(seg)) and all(seg)
                  and "Mode Theme: Paper" in seg
                  and any(s.startswith("Message box Attach button:") for s in seg),
                  str(seg[:3]))
            ctx.close()

        # --- Desktop flows: preset/saved Current honesty + restore + reset ---
        ctx = browser.new_context(viewport={"width": 1280, "height": 900},
                                  service_workers="block")
        ctx.add_init_script(
            f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
        p = ctx.new_page(); p.set_default_timeout(20000)
        p.on("pageerror", lambda e: errors.append(str(e)))
        open_settings(p, furl, "p51b95probe")
        p.evaluate("document.querySelector('.sp-cat[data-cat=\"appearance\"]').click()")
        p.wait_for_timeout(800)
        presets = lambda: p.evaluate(
            "()=>Object.fromEntries([...document.querySelectorAll('[data-theme-preset]')]"
            ".map(b=>[b.dataset.themePreset,b.innerText.includes('Current')]))")
        saved_row = lambda: p.evaluate(
            "()=>document.querySelector('[data-saved-row]')?.innerText.replace(/\\n/g,' | ')||''")
        check("Paper Current at default", presets()["paper-light"] is True, str(presets()))
        # Banner/placeholder words: preset must stop claiming Current.
        p.evaluate(SET, ["announcementBanner", "Hello banner"]); p.wait_for_timeout(600)
        check("banner set -> Paper not Current", presets()["paper-light"] is False, str(presets()))
        p.evaluate(SET, ["announcementBanner", ""]); p.wait_for_timeout(600)
        p.evaluate(SET, ["composerPlaceholder", "Ask me anything"]); p.wait_for_timeout(600)
        check("placeholder set -> Paper not Current", presets()["paper-light"] is False)
        p.evaluate(SET, ["composerPlaceholder", ""]); p.wait_for_timeout(600)
        check("words cleared -> Paper Current again", presets()["paper-light"] is True)
        # Apply Ink, diverge, re-apply restores.
        p.locator('[data-theme-preset="sangam-dark"]').click(); p.wait_for_timeout(700)
        check("Ink applied + Current",
              presets()["sangam-dark"] and p.evaluate(GET, ["theme"])["theme"] == "dark")
        p.locator('[data-design-key="density"][data-design-value="roomy"]').click()
        p.wait_for_timeout(500)
        check("diverge density -> Ink not Current", not presets()["sangam-dark"])
        p.locator('[data-theme-preset="sangam-dark"]').click(); p.wait_for_timeout(700)
        check("re-apply Ink restores density + Current",
              presets()["sangam-dark"]
              and p.evaluate(GET, ["density"])["density"] == "comfortable")
        # Save a look, diverge, apply restores + shows Current, diverge hides it.
        p.locator('[data-design-key="density"][data-design-value="roomy"]').click()
        p.wait_for_timeout(500)
        p.locator('[data-accent-swatch="teal"]').click(); p.wait_for_timeout(500)
        p.locator("[data-saved-name]").fill("Probe look")
        p.locator("[data-saved-create]").click(); p.wait_for_timeout(800)
        check("saved theme shows Current after save", "Current" in saved_row(), saved_row())
        p.locator('[data-design-key="density"][data-design-value="compact"]').click()
        p.wait_for_timeout(500)
        p.locator('[data-accent-swatch="blue"]').click(); p.wait_for_timeout(500)
        check("diverged -> saved not Current", "Current" not in saved_row(), saved_row())
        # Saved actions are one Tab stop with arrow movement.
        p.locator("[data-saved-apply]").first.focus()
        p.keyboard.press("ArrowRight"); p.wait_for_timeout(200)
        check("saved actions arrow-key reachable",
              p.evaluate("()=>!!document.activeElement?.dataset?.savedDuplicate"))
        p.locator("[data-saved-apply]").first.click(); p.wait_for_timeout(800)
        vals = p.evaluate(GET, ["density", "accentColor", "theme"])
        check("apply saved restores + Current",
              vals == {"density": "roomy", "accentColor": "teal", "theme": "dark"}
              and "Current" in saved_row(), f"{vals} {saved_row()}")
        # Reset colours: tokens cleared, focus lands (not body).
        p.locator("[data-accent-input]").fill("#123456")
        p.locator("[data-accent-input]").press("Enter"); p.wait_for_timeout(700)
        p.locator("[data-tokens-reset-all]").click(); p.wait_for_timeout(600)
        p.locator("button", has_text="Reset tokens").last.click(); p.wait_for_timeout(800)
        focus = p.evaluate("()=>document.activeElement?.tagName+' '"
                           "+(document.activeElement?.innerText||'')")
        check("reset colours clears + focus lands on Reset design",
              p.evaluate(GET, ["customThemeTokens"])["customThemeTokens"] == "{}"
              and "Reset design" in focus, focus)
        # Reset design truly resets; saved theme kept, Paper Current.
        p.evaluate(SET, ["reduceMotion", True]); p.wait_for_timeout(400)
        p.locator("[data-appearance-reset-all]").click(); p.wait_for_timeout(600)
        p.locator("button", has_text="Reset design").last.click(); p.wait_for_timeout(900)
        vals = p.evaluate(GET, ["theme", "accentColor", "density", "fontSize",
                                "customThemeTokens", "reduceMotion"])
        check("reset design restores defaults + Paper Current + saved kept",
              vals == {"theme": "light", "accentColor": "amber",
                       "density": "comfortable", "fontSize": 14,
                       "customThemeTokens": "{}", "reduceMotion": False}
              and presets()["paper-light"] and "Probe look" in saved_row()
              and "Current" not in saved_row(), f"{vals} {saved_row()}")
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
