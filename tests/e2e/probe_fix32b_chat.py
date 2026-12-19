"""FIX32-A probe2: queue, draft reload, attachments, edit-empty,
format Esc, stale chips, phone send, action tabbables, stop."""
from __future__ import annotations
import json, os, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import shot, wait_done
from probe_fix29_chat import act
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F32_SHOTS", "/tmp/s32a")); SHOTS.mkdir(parents=True, exist_ok=True)
STATE = """() => {const q=s=>document.querySelector(s);
 const b=el=>{if(!el||!el.checkVisibility())return null;const r=el.getBoundingClientRect();
  return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
   text:(el.innerText||'').trim().replace(/\\s+/g,' ').slice(0,90)}};
 return {composer:b(q('#composer')),inputVal:q('#messageInput')?.value,
  msgs:document.querySelectorAll('.msg').length,
  userMsgs:[...document.querySelectorAll('.msg.user')].map(m=>m.innerText.trim().slice(0,50)),
  followups:b(q('.chat-followups:not([hidden])')),queue:b(q('.chat-queue:not([hidden])')),
  queueText:q('.chat-queue')?.innerText.trim().slice(0,160),
  stop:b(q('#stopBtn')),send:b(q('#sendBtn')),
  formatBar:b(q('.format-bar:not([hidden])')),
  fileChips:[...document.querySelectorAll('.file-chip')].filter(e=>e.checkVisibility()).map(b),
  toasts:[...document.querySelectorAll('[class*=toast]')].filter(e=>e.checkVisibility())
   .map(e=>e.innerText.trim().replace(/\\s+/g,' ').slice(0,140)),
  assistantFont:(()=>{const m=document.querySelector('.msg.assistant .assistant-response p,'
    +'.msg.assistant .msg-content p,.msg.assistant p');
    return m?getComputedStyle(m).fontSize+'/'+getComputedStyle(m).lineHeight:null})(),
  overflow:document.documentElement.scrollWidth-innerWidth};}"""

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix32b", "password": "Probe-Test-Password-123"})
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
            f26.login(p, furl, user="fix32b"); return c, p, errs
        c, p, errs = ctx(1440, 900); p.wait_for_timeout(1500)
        # attachments one by one: pdf, png, txt, huge-name txt
        d = Path(tempfile.mkdtemp())
        for name, data in [("report.pdf", b"%PDF-1.4 fake"),
                           ("photo.png", b"\x89PNG fake"),
                           ("a-very-long-attachment-file-name-for-testing-overflow.txt",
                            b"hello " * 50),
                           ("second.txt", b"world " * 50)]:
            fp = d / name; fp.write_bytes(data)
            p.locator("#fileInput").set_input_files(str(fp))
            p.wait_for_timeout(1800)
            print(f"attach-{name}", json.dumps(p.evaluate(STATE)))
        shot(p, "attach2")
        # wait uploads settle
        p.wait_for_timeout(3000); print("attach-settled", json.dumps(p.evaluate(STATE)))
        # remove all chips
        for _ in range(6):
            rm = p.locator(".file-chip button[aria-label*='Remove']")
            if not rm.count():
                break
            rm.first.click(); p.wait_for_timeout(600)
        print("attach-cleared", json.dumps(p.evaluate(STATE)))
        # first reply + chips, then type (chips stale?) then send (chips during stream?)
        p.locator("#messageInput").click()
        p.keyboard.type("Explain photosynthesis in detail with steps")
        p.keyboard.press("Enter"); wait_done(p); p.wait_for_timeout(2500)
        print("chips-landed", json.dumps(p.evaluate(STATE)))
        p.locator("#messageInput").click(); p.keyboard.type("my own next question")
        p.wait_for_timeout(600); print("chips-while-typing", json.dumps(p.evaluate(STATE)))
        p.keyboard.press("Enter"); p.wait_for_timeout(1000)
        print("chips-during-stream", json.dumps(p.evaluate(STATE)))
        # queue a follow-up while streaming (no format bar)
        p.locator("#messageInput").click(); p.keyboard.type("queued second question")
        p.keyboard.press("Enter"); p.wait_for_timeout(800)
        print("queued", json.dumps(p.evaluate(STATE))); shot(p, "queued2")
        # queue another, then try removing/editing queued item
        p.locator("#messageInput").click(); p.keyboard.type("queued third question")
        p.keyboard.press("Enter"); p.wait_for_timeout(800)
        print("queued2", json.dumps(p.evaluate(STATE)))
        print("queue-buttons", p.evaluate(
            "()=>[...document.querySelectorAll('.chat-queue button')]"
            ".map(b=>({label:b.getAttribute('aria-label')||b.title||b.innerText.trim(),"
            "vis:b.checkVisibility(),w:Math.round(b.getBoundingClientRect().width),"
            "h:Math.round(b.getBoundingClientRect().height)}))"))
        wait_done(p); p.wait_for_timeout(6000)
        print("queue-drained", json.dumps(p.evaluate(STATE)))
        wait_done(p); p.wait_for_timeout(3000)
        print("all-done", json.dumps(p.evaluate(STATE)))
        # stop mid-stream
        p.locator("#messageInput").click()
        p.keyboard.type("Write a long detailed essay about rivers")
        p.keyboard.press("Enter"); p.wait_for_timeout(1200)
        print("pre-stop", json.dumps(p.evaluate(STATE)))
        stop = p.locator("#stopBtn")
        if stop.count() and stop.is_visible():
            stop.click(); p.wait_for_timeout(1500)
            print("stopped", json.dumps(p.evaluate(STATE))); shot(p, "stopped")
        # edit save with empty text
        ed = p.locator(".msg.user .msg-actions button[aria-label*='Edit'],"
                       " .msg.user .msg-actions button[title*='Edit']")
        if ed.count():
            ed.first.scroll_into_view_if_needed(); ed.first.hover()
            p.wait_for_timeout(300); ed.first.click(); p.wait_for_timeout(600)
            p.locator(".msg-edit-textarea").fill(""); p.wait_for_timeout(400)
            save = p.locator(".msg-edit-actions button", has_text="Save")
            print("edit-empty-save", save.count(),
                  save.first.is_disabled() if save.count() else None)
            if save.count() and not save.first.is_disabled():
                save.first.click(); p.wait_for_timeout(1200)
                print("edit-empty-saved", json.dumps(p.evaluate(STATE)))
            p.keyboard.press("Escape"); p.wait_for_timeout(500)
        # format bar Esc / toggle
        fb = p.locator("button[aria-label*='Format'], button[title*='Format']")
        if fb.count() and fb.first.is_visible():
            fb.first.click(); p.wait_for_timeout(600)
            print("format-open", json.dumps(p.evaluate(STATE)),
                  "expanded", fb.first.get_attribute("aria-expanded"),
                  "pressed", fb.first.get_attribute("aria-pressed"))
            p.locator("#messageInput").click(); p.keyboard.press("Escape")
            p.wait_for_timeout(500)
            print("format-after-esc-in-input", json.dumps(p.evaluate(STATE)))
            fb.first.click(); p.wait_for_timeout(500)
            print("format-after-toggle-click", json.dumps(p.evaluate(STATE)))
        # action buttons tabbable-but-invisible count
        print("action-tabbables", json.dumps(p.evaluate(
            """()=>{const m=[...document.querySelectorAll('.msg.assistant')].pop();
             if(!m)return null;const btns=[...m.querySelectorAll('.msg-actions button')];
             return {total:btns.length,visible:btns.filter(b=>b.checkVisibility()).length,
              hiddenTabbable:btns.filter(b=>!b.checkVisibility()&&b.tabIndex>=0
               &&!b.disabled).map(b=>b.getAttribute('aria-label')||b.innerText.trim().slice(0,30))}}""")))
        # draft reload: type, wait, inspect storage, reload, sidebar reopen
        p.locator("#messageInput").click()
        p.keyboard.type("draft that must survive reload")
        p.wait_for_timeout(2500)
        print("draft-storage", p.evaluate(
            "()=>Object.keys(localStorage).filter(k=>k.includes('draft'))"
            ".map(k=>[k,localStorage.getItem(k).slice(0,200)])"))
        print("pre-reload", json.dumps(p.evaluate(STATE)))
        p.reload(); p.wait_for_timeout(3000)
        print("post-reload", json.dumps(p.evaluate(STATE)))
        print("sidebar-chats", p.evaluate(
            "()=>[...document.querySelectorAll('.chat-history button,.sidebar button')]"
            ".filter(e=>e.checkVisibility()).map(e=>e.innerText.trim().slice(0,40)).slice(0,12)"))
        shot(p, "post-reload")
        print("pageerrors", errs); c.close()
        # phone: tap send button
        c, p, errs = ctx(390, 844, has_touch=True, is_mobile=True)
        p.wait_for_timeout(1500)
        p.locator("#messageInput").click()
        p.keyboard.type("Explain photosynthesis in detail")
        p.wait_for_timeout(500); print("phone-typed", json.dumps(p.evaluate(STATE)))
        p.locator("#sendBtn").click(); p.wait_for_timeout(1500)
        print("phone-sent", json.dumps(p.evaluate(STATE)))
        wait_done(p); p.wait_for_timeout(3000)
        print("phone-reply", json.dumps(p.evaluate(STATE))); shot(p, "phone2")
        print("phone errors", errs); c.close(); browser.close()

if __name__ == "__main__":
    harness.SHOTS = SHOTS; harness.run = run; harness.main()
