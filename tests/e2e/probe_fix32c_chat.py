"""FIX32-A after-probe: chips in flow, composer constant, input
16px, edit Save, format Esc, file chip height, phone guard."""
from __future__ import annotations
import json, os, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import shot, wait_done
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F32_SHOTS", "/tmp/s32a")); SHOTS.mkdir(parents=True, exist_ok=True)
STATE = """() => {const q=s=>document.querySelector(s);
 const b=el=>{if(!el||!el.checkVisibility())return null;const r=el.getBoundingClientRect();
  return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
   bottom:Math.round(r.bottom),font:getComputedStyle(el).fontSize,
   text:(el.innerText||'').trim().replace(/\\s+/g,' ').slice(0,70)}};
 const msgs=[...document.querySelectorAll('.msg')];
 return {composer:b(q('#composer')),input:b(q('#messageInput')),
  followups:b(q('.chat-followups:not([hidden])')),
  chips:[...document.querySelectorAll('.chat-followup-chip')]
   .filter(e=>e.checkVisibility()).map(b),
  lastMsg:msgs.length?b(msgs[msgs.length-1]):null,
  formatBar:b(q('.format-bar:not([hidden])')),
  fileChips:[...document.querySelectorAll('.file-chip')]
   .filter(e=>e.checkVisibility()).map(b),
  msgs:msgs.length,overflow:document.documentElement.scrollWidth-innerWidth,
  cls:Math.round((window.__cls||0)*1000)/1000};}"""

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix32c", "password": "Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w, h, **kw):
            c = browser.new_context(viewport={"width": w, "height": h},
                                    service_workers="block", **kw)
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            c.add_init_script(base.CLS_INIT)
            p = c.new_page(); errs = []
            p.on("pageerror", lambda e: errs.append(str(e)[:140]))
            f26.login(p, furl, user="fix32c"); return c, p, errs
        c, p, errs = ctx(1440, 900); p.wait_for_timeout(1500)
        print("empty", json.dumps(p.evaluate(STATE)))
        p.evaluate("()=>{window.__cls=0;window.__clsN=0;}")
        p.locator("#messageInput").click()
        p.keyboard.type("Explain photosynthesis in detail with steps")
        p.keyboard.press("Enter"); wait_done(p); p.wait_for_timeout(3000)
        print("chips-landed", json.dumps(p.evaluate(STATE))); shot(p, "after-chips")
        # send own question: chips must leave immediately
        p.locator("#messageInput").click(); p.keyboard.type("my own next question")
        p.keyboard.press("Enter"); p.wait_for_timeout(350)
        print("after-send", json.dumps(p.evaluate(STATE)))
        wait_done(p); p.wait_for_timeout(3000)
        print("second-chips", json.dumps(p.evaluate(STATE)))
        # multiline growth at 16px
        for n in [2, 3]:
            p.locator("#messageInput").fill("\n".join(f"line {i}" for i in range(n)))
            p.wait_for_timeout(350)
            print(f"lines-{n}", json.dumps(p.evaluate(STATE)["composer"]),
                  json.dumps(p.evaluate(STATE)["input"]))
        p.locator("#messageInput").fill(""); p.wait_for_timeout(300)
        # file chip height
        d = Path(tempfile.mkdtemp()); fp = d / "notes.txt"
        fp.write_bytes(b"hello " * 50)
        p.locator("#fileInput").set_input_files(str(fp)); p.wait_for_timeout(2500)
        print("attached", json.dumps(p.evaluate(STATE))); shot(p, "after-attach")
        rm = p.locator(".file-chip button[aria-label*='Remove']")
        if rm.count():
            rm.first.click(); p.wait_for_timeout(600)
        # edit empty Save disabled
        ed = p.locator(".msg.user .msg-actions button[aria-label*='Edit'],"
                       " .msg.user .msg-actions button[title*='Edit']")
        if ed.count():
            ed.first.scroll_into_view_if_needed(); ed.first.hover()
            p.wait_for_timeout(300); ed.first.click(); p.wait_for_timeout(600)
            p.locator(".msg-edit-textarea").fill(""); p.wait_for_timeout(400)
            save = p.locator(".msg-edit-actions button", has_text="Save")
            print("edit-empty-save-disabled", save.first.is_disabled())
            p.locator(".msg-edit-textarea").fill("changed words")
            p.wait_for_timeout(400)
            print("edit-filled-save-disabled", save.first.is_disabled())
            p.keyboard.press("Escape"); p.wait_for_timeout(500)
        # format bar Esc from textarea
        fb = p.locator("button[aria-label*='Format'], button[title*='Format']")
        if fb.count() and fb.first.is_visible():
            fb.first.click(); p.wait_for_timeout(600)
            print("format-open", json.dumps(p.evaluate(STATE)["formatBar"]),
                  "expanded", fb.first.get_attribute("aria-expanded"))
            p.keyboard.press("Escape"); p.wait_for_timeout(500)
            print("format-after-esc", json.dumps(p.evaluate(STATE)["formatBar"]),
                  "expanded", fb.first.get_attribute("aria-expanded"))
        print("pageerrors", errs); c.close()
        # phone guard + chips
        c, p, errs = ctx(390, 844, has_touch=True, is_mobile=True)
        p.wait_for_timeout(1500)
        print("phone-empty", json.dumps(p.evaluate(STATE)))
        p.locator("#messageInput").click()
        p.keyboard.type("Explain photosynthesis in detail")
        p.locator("#sendBtn").click(); wait_done(p); p.wait_for_timeout(3000)
        print("phone-chips", json.dumps(p.evaluate(STATE))); shot(p, "after-phone")
        print("phone errors", errs); c.close(); browser.close()

if __name__ == "__main__":
    harness.SHOTS = SHOTS; harness.run = run; harness.main()
