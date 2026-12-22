"""P51B103-C probe: Create / Document / Sheet / Design tabs.

Audit at base 5d4e4e79c (1280x900 + 390x844, real backend +
Chromium): overflow 0, unnamed 0, phone targets >=44, desktop
36px btn-sm toolbar rhythm documented. Measured defects: saving
a document/sheet with a blank title travelled to the server and
returned a 422 toast naming an "artifact", focus lost to the
body, title unmarked; a failed save also left focus on the body;
Design Generate hid itself and disabled its neighbours, dropping
keyboard focus to the body with Stop unfocused, and stopping left
a blank log with no plain words; sheet Undo sat enabled on a
fresh sheet and clicking it silently did nothing; Tab at the
first/last sheet column stayed put forever, so the keyboard
could never leave the grid (Escape did nothing there either).
Run: TMPDIR=/dev/shm/s103c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b103_c_create.py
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
 const root=document.querySelector('.create-page')||document.body;
 const els=[...root.querySelectorAll('button,input,select,textarea,a[href],summary,[role="tab"]')];
 const small=[], noname=[];
 for(const e of els){
   if(!e.checkVisibility()||e.disabled||e.classList.contains('sr-only')) continue;
   const target=(['checkbox','radio','range','color'].includes(e.type))?(e.closest('label')||e):e;
   const r=target.getBoundingClientRect();
   const name=(e.getAttribute('aria-label')||e.innerText||e.placeholder||e.title||'').trim().replace(/\\s+/g,' ').slice(0,40);
   if(r.height<floor-0.5||r.width<floor-0.5)
     small.push([e.tagName,name,Math.round(r.width),Math.round(r.height)]);
   const labelled=e.getAttribute('aria-label')||e.getAttribute('aria-labelledby')
     ||(e.id&&document.querySelector(`label[for="${e.id}"]`))||e.closest('label')
     ||(['BUTTON','A','SUMMARY'].includes(e.tagName)?(e.innerText||'').trim():'')
     ||e.title||e.placeholder;
   if(!labelled) noname.push([e.tagName,e.className.toString().slice(0,40)]);
 }
 return {small,noname,overflow:document.documentElement.scrollWidth-innerWidth};
}"""
ACTIVE = """()=>{const e=document.activeElement;return e?(e.id||e.tagName+' '+(e.getAttribute('aria-label')||e.innerText||e.placeholder||'').trim().replace(/\\s+/g,' ').slice(0,50)):''}"""


def open_create(p, furl, user):
    f29.login(p, furl, user); p.wait_for_timeout(800)
    p.evaluate("async()=>{const m=await import('/js/features/tabs/tabs.js');m.showTool('create');}")
    p.wait_for_timeout(1800)


def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b103probe", "password": "Probe-Test-Password-123"})
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in [(1280, 900), (390, 844)]:
            floor = 36 if w > 500 else 44
            ctx = browser.new_context(viewport={"width": w, "height": h},
                has_touch=w < 500, is_mobile=w < 500, service_workers="block")
            # try/catch: the init script also runs in the sandboxed
            # design-preview iframe, where localStorage throws.
            ctx.add_init_script(
                "try{localStorage.setItem('sangam-api-base',"
                f"{json.dumps(burl + '/api')});}}catch(e){{}}")
            p = ctx.new_page(); p.set_default_timeout(20000)
            p.on("pageerror", lambda e: errors.append(str(e)[:160]))
            bad_puts = []
            p.on("response", lambda r: bad_puts.append(r.status)
                 if "/artifacts/" in r.url and r.request.method == "PUT"
                 and r.status >= 400 else None)
            open_create(p, furl, "p51b103probe")
            m = p.evaluate(MEASURE, floor)
            check(f"{w} documents home targets/named/overflow",
                  not m["small"] and not m["noname"] and m["overflow"] <= 1, str(m)[:200])

            # Tab strip keyboard: arrows move focus only (manual),
            # More expands, Escape closes it back to More, a grouped
            # section names itself on the More button.
            p.locator("[data-createsub='documents']").focus()
            p.keyboard.press("ArrowRight"); p.wait_for_timeout(250)
            check(f"{w} tab ArrowRight moves focus, panel stays",
                  p.evaluate("()=>document.activeElement.dataset.createsub") == "image"
                  and "Start from a template" in p.evaluate(
                      "()=>document.querySelector('.create-page').innerText"),
                  p.evaluate(ACTIVE))
            p.keyboard.press("Home"); p.wait_for_timeout(250)
            p.locator("[data-create-more]").click(); p.wait_for_timeout(350)
            check(f"{w} More expands grouped tabs",
                  p.evaluate("()=>document.querySelector('[data-create-more]').getAttribute('aria-expanded')") == "true"
                  and p.locator("[data-createsub='diagrams']").is_visible())
            p.keyboard.press("Escape"); p.wait_for_timeout(300)
            check(f"{w} More Escape closes, focus on More",
                  p.evaluate("()=>document.querySelector('[data-create-more]').getAttribute('aria-expanded')") == "false"
                  and "More" in p.evaluate(ACTIVE), p.evaluate(ACTIVE))
            p.locator("[data-create-more]").click(); p.wait_for_timeout(300)
            p.locator("[data-createsub='diagrams']").click(); p.wait_for_timeout(1500)
            check(f"{w} grouped section names itself on More",
                  "More · Diagrams" in p.evaluate(
                      "()=>document.querySelector('[data-create-more]').innerText")
                  and p.evaluate("()=>document.querySelector('[data-create-more]').getAttribute('aria-current')") == "true")
            p.locator("[data-createsub='documents']").click(); p.wait_for_timeout(1500)

            # Template preview: Escape cancels back to the card.
            card = p.locator(".create-page [data-tpl]", has_text="Letter").first
            card.focus(); p.keyboard.press("Enter"); p.wait_for_timeout(700)
            check(f"{w} template preview dialog, Cancel focused",
                  p.evaluate(ACTIVE).endswith("Cancel"), p.evaluate(ACTIVE))
            p.keyboard.press("Escape"); p.wait_for_timeout(450)
            check(f"{w} preview Escape restores card focus",
                  "Letter" in p.evaluate(ACTIVE), p.evaluate(ACTIVE))
            card.click(); p.wait_for_timeout(700)
            p.locator("button", has_text="Create Document").last.click()
            p.wait_for_timeout(2500)
            m = p.evaluate(MEASURE, floor)
            check(f"{w} document editor targets/named/overflow",
                  not m["small"] and not m["noname"] and m["overflow"] <= 1, str(m)[:200])

            # Blank title: plain words, field marked + focused, no
            # server round-trip, typed words kept.
            p.locator("#ceTitle").fill("")
            ta = p.locator("#ceContent"); ta.click()
            p.keyboard.press("Control+End"); p.keyboard.type(" Extra.")
            p.wait_for_timeout(350)
            p.locator("#ceSave").click(); p.wait_for_timeout(700)
            check(f"{w} blank-title save marks+focuses title, plain toast",
                  p.evaluate(ACTIVE) == "ceTitle"
                  and p.evaluate("()=>document.querySelector('#ceTitle').getAttribute('aria-invalid')") == "true"
                  and "Add a title first" in p.evaluate(
                      "()=>[...document.querySelectorAll('.toast')].map(t=>t.innerText).join(' ')"),
                  p.evaluate(ACTIVE))
            check(f"{w} blank-title save sent nothing (no 4xx PUT)",
                  not bad_puts, str(bad_puts))
            p.locator("#ceTitle").fill("My letter"); p.wait_for_timeout(250)
            check(f"{w} typing a title clears the mark",
                  p.evaluate("()=>document.querySelector('#ceTitle').getAttribute('aria-invalid')") is None)
            p.locator("#ceSave").click(); p.wait_for_timeout(2000)
            check(f"{w} titled save succeeds, focus not on body",
                  "Saved as version 2" in p.evaluate(
                      "()=>[...document.querySelectorAll('.toast')].map(t=>t.innerText).join(' ')")
                  and not p.evaluate(ACTIVE).startswith("BODY"), p.evaluate(ACTIVE))

            # Sheet: Undo honesty + grid keyboard exit.
            p.locator("#ceBack").click(); p.wait_for_timeout(1200)
            p.locator(".create-page [data-tpl]", has_text="Monthly budget").first.click()
            p.wait_for_timeout(700)
            p.locator("button", has_text="Create Spreadsheet").last.click()
            p.wait_for_timeout(3000)
            m = p.evaluate(MEASURE, floor)
            check(f"{w} sheet editor targets/named/overflow",
                  not m["small"] and not m["noname"] and m["overflow"] <= 1, str(m)[:200])
            check(f"{w} fresh sheet Undo disabled with reason",
                  p.evaluate("()=>{const b=document.querySelector('.sheet-undo');return b.disabled&&b.title.includes('available after you make a change')}"))
            p.evaluate("document.querySelector('td[data-row=\"2\"][data-col=\"2\"]').click()")
            p.wait_for_timeout(400)
            fb = p.locator(".sheet-formula"); fb.click(); fb.fill("500")
            p.keyboard.press("Enter"); p.wait_for_timeout(800)
            check(f"{w} first change enables Undo",
                  p.evaluate("()=>!document.querySelector('.sheet-undo').disabled"))
            p.locator(".sheet-undo").click(); p.wait_for_timeout(800)
            check(f"{w} undoing last change disables Undo again, focus in grid",
                  p.evaluate("()=>document.querySelector('.sheet-undo').disabled")
                  and p.evaluate("()=>document.activeElement.classList.contains('sheet-cell')"),
                  p.evaluate(ACTIVE))
            p.evaluate("document.querySelector('td[data-row=\"1\"][data-col=\"1\"]').focus()")
            p.keyboard.press("Shift+Tab"); p.wait_for_timeout(350)
            check(f"{w} Shift+Tab at first column leaves the grid",
                  not p.evaluate("()=>document.activeElement.classList.contains('sheet-cell')"),
                  p.evaluate(ACTIVE))
            p.evaluate("document.querySelector('td[data-row=\"1\"][data-col=\"1\"]').focus()")
            p.keyboard.press("End"); p.wait_for_timeout(300)
            p.keyboard.press("Tab"); p.wait_for_timeout(350)
            check(f"{w} Tab at last column leaves the grid",
                  not p.evaluate("()=>document.activeElement.classList.contains('sheet-cell')"),
                  p.evaluate(ACTIVE))
            p.evaluate("document.querySelector('td[data-row=\"2\"][data-col=\"2\"]').focus()")
            p.keyboard.press("Escape"); p.wait_for_timeout(300)
            check(f"{w} Escape in grid lands on formula bar",
                  p.evaluate("()=>document.activeElement.classList.contains('sheet-formula')"),
                  p.evaluate(ACTIVE))
            p.keyboard.press("Escape"); p.wait_for_timeout(300)
            check(f"{w} Escape in formula bar returns to cell",
                  p.evaluate("()=>document.activeElement.classList.contains('sheet-cell')"),
                  p.evaluate(ACTIVE))

            # Design: empty states plain, Generate focus, Stop words.
            p.locator("[data-createsub='design']").click(); p.wait_for_timeout(900)
            disc = p.locator("button", has_text="Discard")
            for i in range(disc.count()):
                if disc.nth(i).is_visible():
                    disc.nth(i).click(); break
            p.wait_for_timeout(1500)
            p.locator("#dsGuide summary").click(); p.wait_for_timeout(400)
            m = p.evaluate(MEASURE, floor)
            check(f"{w} design+guide targets/named/overflow",
                  not m["small"] and not m["noname"] and m["overflow"] <= 1, str(m)[:200])
            check(f"{w} design preview controls disabled with reason",
                  p.evaluate("()=>['dsRefresh','dsOpen','dsDownload'].every(id=>{const b=document.getElementById(id);return b.disabled&&b.title==='Generate a design first'})"))
            p.locator("#dsGenerate").click(); p.wait_for_timeout(700)
            check(f"{w} empty Generate marks+focuses brief",
                  p.evaluate(ACTIVE) == "dsBrief"
                  and p.evaluate("()=>document.querySelector('#dsBrief').getAttribute('aria-invalid')") == "true",
                  p.evaluate(ACTIVE))
            p.locator("#dsBrief").fill("A small bakery page")
            p.locator("#dsGenerate").click(); p.wait_for_timeout(1500)
            check(f"{w} Generate hands focus to Stop while running",
                  p.evaluate(ACTIVE) == "dsStop", p.evaluate(ACTIVE))
            p.locator("#dsStop").click(); p.wait_for_timeout(3000)
            check(f"{w} Stop says so plainly, brief kept, Generate back",
                  "Stopped. Your brief is kept" in p.evaluate(
                      "()=>document.querySelector('#dsLog').innerText")
                  and p.evaluate("()=>document.querySelector('#dsBrief').value") == "A small bakery page"
                  and p.evaluate("()=>document.querySelector('#dsGenerate').checkVisibility()"),
                  p.evaluate("()=>document.querySelector('#dsLog').innerText.slice(0,160)"))
            check(f"{w} after Stop focus returns to Generate",
                  p.evaluate(ACTIVE) == "dsGenerate", p.evaluate(ACTIVE))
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
