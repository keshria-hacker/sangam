"""P51B101-C probe: Settings search keyboard, Design Current honesty
on live writes, typed words, roving tab stops, phone tap floor.

Audit at base dca1e77e6 (1280x900 + 390x844, all 12 categories +
sub-groups): overflow 0, unnamed 0, desktop targets >=40. Measured
defects: text-size/interface-size/background sliders and the accent
+ token colour pickers suppress the re-render, so Paper kept reading
Current (aria-pressed true) after diverging and Reset colours /
token Reset stayed disabled after the first custom colour; a typed
saved-theme name was wiped and a half-typed rename reverted by any
design change, and an invalid accent colour was wiped leaving its
error orphaned; settings search ArrowDown/Enter did nothing (Tab
through clear+categories+Export/Import/Reset to reach a result);
121 design segment buttons were 121 Tab stops (Appearance 300);
phone switch labels were 40x44 and fieldset radio labels 43px.
Run: TMPDIR=/dev/shm/s101c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b101_c_settings.py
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

MEASURE = """(floor) => {
 const els=[...document.querySelectorAll('.sp-page button,.sp-page input,.sp-page select,.sp-page textarea,.sp-page a[href],.sp-page summary')];
 const small=[], noname=[];
 for(const e of els){
   if(!e.checkVisibility()||e.disabled||e.classList.contains('sr-only')) continue;
   const target=(e.type==='checkbox'||e.type==='radio')?(e.closest('label')||e):e;
   const r=target.getBoundingClientRect();
   const name=(e.getAttribute('aria-label')||e.innerText||e.placeholder||'').trim().slice(0,40);
   if(r.height<floor-0.5||r.width<floor-0.5)
     small.push([e.tagName,e.type||'',name,Math.round(r.width),Math.round(r.height)]);
   const labelled=e.getAttribute('aria-label')||e.getAttribute('aria-labelledby')
     ||(e.id&&document.querySelector(`label[for="${e.id}"]`))||e.closest('label')
     ||(['BUTTON','A','SUMMARY'].includes(e.tagName)?(e.innerText||'').trim():'');
   if(!labelled) noname.push([e.tagName,e.type||'',e.className.toString().slice(0,40)]);
 }
 return {small,noname,overflow:document.documentElement.scrollWidth-innerWidth,
   tabStops:els.filter(e=>e.checkVisibility()&&!e.disabled&&e.tabIndex>=0).length};
}"""
GET = """async(keys)=>{const m=await import('/js/shared/settings_store.js');
  return Object.fromEntries(keys.map(k=>[k,m.getSetting(k)]))}"""
SET = """async([k,v])=>{const m=await import('/js/shared/settings_store.js');m.setSetting(k,v)}"""
ACTIVE = """()=>{const e=document.activeElement;return e?(e.getAttribute('aria-label')||e.innerText||e.placeholder||'').trim().replace(/\\s+/g,' ').slice(0,60):''}"""


def open_settings(p, furl, user):
    f29.login(p, furl, user); p.wait_for_timeout(1000)
    p.evaluate("async()=>{const m=await import('/js/features/tabs/tabs.js');m.showTool('settings');}")
    p.wait_for_selector("#spSearchInput"); p.wait_for_timeout(600)


def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b101probe", "password": "Probe-Test-Password-123"})
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in [(1280, 900), (390, 844)]:
            floor = 40 if w > 500 else 44
            ctx = browser.new_context(viewport={"width": w, "height": h},
                has_touch=w < 500, is_mobile=w < 500, service_workers="block")
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
            p = ctx.new_page(); p.set_default_timeout(20000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            open_settings(p, furl, "p51b101probe")
            cats = p.evaluate("()=>[...document.querySelectorAll('.sp-cat')].map(b=>b.dataset.cat)")
            bad, appearance_tabs = [], None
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
                        appearance_tabs = p.evaluate(MEASURE, floor)["tabStops"]
                    m = p.evaluate(MEASURE, floor)
                    if m["small"] or m["noname"] or m["overflow"] > 1:
                        bad.append((cat, g, m))
            check(f"{w} all categories targets>={floor} named overflow0",
                  not bad, str(bad[:2]))
            check(f"{w} appearance tab stops roving (<220, was 300)",
                  appearance_tabs is not None and appearance_tabs < 220,
                  str(appearance_tabs))
            ctx.close()

        ctx = browser.new_context(viewport={"width": 1280, "height": 900},
                                  service_workers="block")
        ctx.add_init_script(
            f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
        p = ctx.new_page(); p.set_default_timeout(20000)
        p.on("pageerror", lambda e: errors.append(str(e)))
        open_settings(p, furl, "p51b101probe")

        # Search keyboard: ArrowDown/Enter to first result, Escape clears.
        p.locator("#spSearchInput").fill("dark"); p.wait_for_timeout(600)
        check("search status announces match",
              "1 match" in p.evaluate("()=>document.querySelector('#spSearchStatus').textContent"))
        p.locator("#spSearchInput").focus(); p.keyboard.press("ArrowDown")
        p.wait_for_timeout(300)
        check("search ArrowDown lands on first result",
              "Theme (Paper or Ink)" in p.evaluate(ACTIVE), p.evaluate(ACTIVE))
        p.locator("#spSearchInput").focus(); p.keyboard.press("Enter")
        p.wait_for_timeout(300)
        check("search Enter lands on first result (no toggle)",
              "Theme (Paper or Ink)" in p.evaluate(ACTIVE), p.evaluate(ACTIVE))
        p.keyboard.press("Enter"); p.wait_for_timeout(900)
        check("result Enter opens Appearance design control",
              p.evaluate("()=>document.querySelector('#spTitle').textContent") == "Appearance"
              and "Mode Theme:" in p.evaluate(ACTIVE), p.evaluate(ACTIVE))
        p.locator("#spSearchInput").fill("zzzzqqqq"); p.wait_for_timeout(600)
        check("no-match named + announced",
              "No settings match" in p.evaluate(
                  "()=>document.querySelector('.sp-list .no-results')?.textContent||''")
              and "0 matches" in p.evaluate(
                  "()=>document.querySelector('#spSearchStatus').textContent"))
        p.locator("#spSearchInput").focus(); p.keyboard.press("Escape")
        p.wait_for_timeout(500)
        check("search Escape clears in place, focus kept",
              p.evaluate("()=>document.querySelector('#spSearchInput').value") == ""
              and p.evaluate(ACTIVE) == "Search settings")

        # Subnav chips: one stop, arrows move.
        p.evaluate("document.querySelector('.sp-cat[data-cat=\"general\"]').click()")
        p.wait_for_timeout(700)
        check("subnav one tab stop",
              p.evaluate("()=>[...document.querySelectorAll('.sp-subnav-chip')].filter(b=>b.tabIndex>=0).length") == 1)
        p.evaluate("()=>document.querySelector('.sp-subnav-chip').focus()")
        p.keyboard.press("ArrowRight"); p.wait_for_timeout(250)
        check("subnav ArrowRight moves", "Notifications" in p.evaluate(ACTIVE),
              p.evaluate(ACTIVE))

        # Design: live sliders/pickers keep Current + resets honest.
        p.evaluate("document.querySelector('.sp-cat[data-cat=\"appearance\"]').click()")
        p.wait_for_timeout(800)
        paper = lambda: p.evaluate(
            "()=>{const b=document.querySelector('[data-theme-preset=\"paper-light\"]');"
            "return [b.innerText.includes('Current'),b.getAttribute('aria-pressed')]}")
        check("Paper Current at default", paper() == [True, "true"], str(paper()))
        p.locator("[data-design-font-size]").focus()
        for _ in range(3):
            p.keyboard.press("ArrowRight"); p.wait_for_timeout(200)
        check("text-size slider drops Paper Current at once",
              p.evaluate(GET, ["fontSize"])["fontSize"] == 17
              and paper() == [False, "false"], str(paper()))
        p.evaluate(SET, ["fontSize", 14]); p.wait_for_timeout(600)
        check("text size back -> Paper Current again", paper() == [True, "true"])
        p.locator("[data-design-bg-strength]").focus()
        p.keyboard.press("ArrowRight"); p.wait_for_timeout(500)
        check("background slider drops Paper Current at once",
              paper() == [False, "false"], str(paper()))
        p.evaluate(SET, ["chatBackgroundOpacity",
                         p.evaluate("async()=>{const m=await import('/js/shared/settings_schema.js');return m.getDefault('chatBackgroundOpacity')}")])
        p.wait_for_timeout(600)
        # Accent picker live write: Current off + Reset colours enabled.
        p.evaluate("""()=>{const i=document.querySelector('[data-accent-picker]');
          i.value='#123456';i.dispatchEvent(new Event('input',{bubbles:true}))}""")
        p.wait_for_timeout(600)
        check("accent picker drops Current + enables Reset colours",
              paper() == [False, "false"]
              and not p.evaluate("()=>document.querySelector('[data-tokens-reset-all]').disabled"))
        p.evaluate(SET, ["customThemeTokens", "{}"]); p.wait_for_timeout(700)
        check("tokens cleared -> Paper Current + Reset colours disabled",
              paper() == [True, "true"]
              and p.evaluate("()=>document.querySelector('[data-tokens-reset-all]').disabled"))

        # Typed words survive design changes; save clears the name.
        p.locator("[data-saved-name]").fill("My typed look")
        p.locator('[data-design-key="density"][data-design-value="roomy"]').click()
        p.wait_for_timeout(700)
        check("typed saved-theme name survives design change",
              p.evaluate("()=>document.querySelector('[data-saved-name]').value")
              == "My typed look")
        p.locator("[data-saved-create]").click(); p.wait_for_timeout(800)
        check("save creates theme, clears name, shows Current",
              p.evaluate("()=>document.querySelector('[data-saved-name]').value") == ""
              and "Current" in p.evaluate(
                  "()=>document.querySelector('[data-saved-row]').innerText"))
        p.locator("[data-saved-rename]").first.click(); p.wait_for_timeout(500)
        p.locator("[data-rename-input]").fill("Renamed typed")
        p.locator('[data-design-key="density"][data-design-value="compact"]').click()
        p.wait_for_timeout(700)
        check("half-typed rename survives design change",
              p.evaluate("()=>document.querySelector('[data-rename-input]')?.value")
              == "Renamed typed")
        p.locator("[data-rename-input]").press("Escape"); p.wait_for_timeout(600)
        check("rename Escape cancels back to Rename",
              "Rename theme" in p.evaluate(ACTIVE), p.evaluate(ACTIVE))
        # Invalid accent words survive, error stays with them.
        p.locator("[data-accent-input]").fill("notacolour")
        p.locator("[data-accent-input]").press("Enter"); p.wait_for_timeout(600)
        p.locator('[data-design-key="density"][data-design-value="comfortable"]').click()
        p.wait_for_timeout(700)
        check("invalid accent words + error survive design change",
              p.evaluate("()=>document.querySelector('[data-accent-input]').value")
              == "notacolour"
              and "not a colour" in p.evaluate(
                  "()=>document.querySelector('[data-tokens-error]').textContent"))
        p.locator("[data-accent-input]").fill(""); p.locator("[data-accent-input]").press("Enter")
        p.wait_for_timeout(600)

        # Roving: segments, presets, swatches.
        seg_stops = p.evaluate(
            "()=>[...document.querySelectorAll('[data-design-key]')].filter(b=>b.tabIndex>=0).length")
        seg_groups = p.evaluate("()=>document.querySelectorAll('.sg-segmented').length")
        check("segment groups one stop each (was 121 stops)",
              seg_stops == seg_groups and seg_stops < 60, f"{seg_stops}/{seg_groups}")
        p.locator('[data-design-key="density"][data-design-value="comfortable"]').focus()
        p.keyboard.press("ArrowRight"); p.wait_for_timeout(300)
        check("segment ArrowRight moves within group",
              "Spacing: Roomy" in p.evaluate(ACTIVE), p.evaluate(ACTIVE))
        check("preset gallery one tab stop",
              p.evaluate("()=>[...document.querySelectorAll('[data-theme-preset]')].filter(b=>b.tabIndex>=0).length") == 1)
        p.evaluate("()=>document.querySelector('[data-theme-preset][tabindex=\"0\"]').focus()")
        p.keyboard.press("ArrowRight"); p.wait_for_timeout(300)
        check("preset ArrowRight moves", "Ink evening" in p.evaluate(ACTIVE),
              p.evaluate(ACTIVE))
        check("accent swatches one tab stop",
              p.evaluate("()=>[...document.querySelectorAll('[data-accent-swatch]')].filter(b=>b.tabIndex>=0).length") == 1)

        # Reset design still truly resets (saved theme kept).
        p.locator("[data-appearance-reset-all]").click(); p.wait_for_timeout(600)
        p.locator("button", has_text="Reset design").last.click(); p.wait_for_timeout(900)
        vals = p.evaluate(GET, ["theme", "density", "fontSize", "customThemeTokens"])
        check("reset design restores defaults + Paper Current + saved kept",
              vals == {"theme": "light", "density": "comfortable",
                       "fontSize": 14, "customThemeTokens": "{}"}
              and paper() == [True, "true"]
              and "My typed look" in p.evaluate(
                  "()=>document.querySelector('[data-saved-row]')?.innerText||''"),
              str(vals))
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
