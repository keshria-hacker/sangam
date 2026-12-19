"""FIX25c after-checks: voice/code/email/poster/night/strip geometry."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix25_screens as a
from playwright.sync_api import sync_playwright
SHOTS = Path("/tmp/s25after"); SHOTS.mkdir(parents=True, exist_ok=True)
a.SHOTS = SHOTS

GEO = r"""(sels) => Object.fromEntries(sels.map(s => {
  const el = document.querySelector(s);
  if (!el) return [s, null];
  const r = el.getBoundingClientRect();
  return [s, {x: Math.round(r.x), y: Math.round(r.y),
    w: Math.round(r.width), h: Math.round(r.height),
    text: (el.innerText || el.value || '').trim().slice(0, 60),
    title: el.title || ''}];
}))"""

def open_tool(p, tool):
    p.locator("#tabAdd").click(); p.wait_for_timeout(500)
    p.evaluate("(t)=>document.querySelector(`[data-tab-tool=\"${t}\"]`)?.click()", tool)
    p.wait_for_timeout(1500)

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix25scr", "password": "Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h, tag in [(1440, 900, "d"), (390, 844, "p")]:
            c = browser.new_context(viewport={"width": w, "height": h},
                service_workers="block",
                has_touch=(tag == "p"), is_mobile=(tag == "p"))
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
            p = c.new_page(); p.set_default_timeout(8000); errs = []
            p.on("pageerror", lambda e: errs.append(str(e)[:140]))
            a.login(p, furl)
            open_tool(p, "create.voice")
            print(tag, "VOICE", json.dumps(p.evaluate(GEO,
                ["#vsVoice", "#vsSpeed", "#vsSpeak", "#vsSaveNote"])))
            print(tag, "VOICE checkbox label dir", p.evaluate(
                "()=>getComputedStyle(document.querySelector('#vsSaveNote').closest('label')).flexDirection"))
            a.shot(p, f"{tag}-voice")
            open_tool(p, "work.code")
            print(tag, "CODE", json.dumps(p.evaluate(GEO,
                ["#caHumanPath", "#caHumanCode", "#caHumanRun"])))
            a.shot(p, f"{tag}-code")
            open_tool(p, "work.email")
            print(tag, "EMAIL", json.dumps(p.evaluate(GEO,
                ["[data-email-account]", "[data-email-reader]"])))
            a.shot(p, f"{tag}-email")
            open_tool(p, "create.poster")
            print(tag, "POSTER", json.dumps(p.evaluate(GEO,
                ["[data-poster-save]", "[data-poster-png-scale]",
                 "[data-poster-png]", "[data-poster-jpg]", "[data-poster-svg]"])))
            a.shot(p, f"{tag}-poster")
            open_tool(p, "work.night")
            print(tag, "NIGHT", json.dumps(p.evaluate(
                """()=>{const cb=document.querySelector('[data-night-caps] input[type=checkbox]');
                  const lab=cb?.closest('label');
                  return {dir: lab?getComputedStyle(lab).flexDirection:null,
                    label: lab?.innerText?.trim(),
                    scheduler: document.querySelector('[data-night-scheduler]')?.innerText};}""")))
            a.shot(p, f"{tag}-night")
            open_tool(p, "work.calendar")
            print(tag, "CALENDAR strip", json.dumps(p.evaluate(
                """()=>{const tabs=[...document.querySelectorAll('.library-tab')];
                  const act=tabs.find(t=>t.classList.contains('active')&&t.checkVisibility());
                  const more=document.querySelector('.sg-tab-more');
                  const g=el=>el?{x:Math.round(el.getBoundingClientRect().x),
                    right:Math.round(el.getBoundingClientRect().right),
                    text:el.innerText.trim()}:null;
                  return {innerWidth, active:g(act), more:g(more)};}""")))
            a.shot(p, f"{tag}-calendar")
            print(tag, "errs", errs)
            c.close()
        browser.close()

if __name__ == "__main__":
    harness.SHOTS = SHOTS; harness.run = run; harness.main()
