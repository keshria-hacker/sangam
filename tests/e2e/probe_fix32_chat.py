"""FIX32-A probe: follow-up shift, meta hover shift, attachments,
queue, scroll button, edit, multiline growth, mic, format bar,
model-menu keys, message actions focus, phone guard. Shots /tmp/s32a."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import shot, wait_done
from probe_fix29_chat import act
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F32_SHOTS", "/tmp/s32a")); SHOTS.mkdir(parents=True, exist_ok=True)

GEO = """() => {const q=s=>document.querySelector(s);
 const b=el=>{if(!el||!el.checkVisibility())return null;const r=el.getBoundingClientRect();
  const s=getComputedStyle(el);
  return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
   right:Math.round(r.right),bottom:Math.round(r.bottom),font:s.fontSize,
   text:(el.innerText||el.getAttribute('aria-label')||'').trim().replace(/\\s+/g,' ').slice(0,60)}};
 const msgs=[...document.querySelectorAll('.msg')];
 return {vw:innerWidth,vh:innerHeight,overflow:document.documentElement.scrollWidth-innerWidth,
  composer:b(q('#composer')),input:b(q('#messageInput')),send:b(q('#sendBtn')),
  followups:b(q('.chat-followups:not([hidden])')),
  chips:[...document.querySelectorAll('.chat-followup-chip')].filter(e=>e.checkVisibility()).map(b),
  queue:b(q('.chat-queue:not([hidden])')),
  fileChips:[...document.querySelectorAll('.file-chip')].filter(e=>e.checkVisibility()).map(b),
  scrollBtn:b(q('#scrollBottomBtn')),formatBar:b(q('.format-bar:not([hidden])')),
  voiceCaption:b(q('#voiceCaption:not([hidden])')),
  lastMsg:msgs.length?b(msgs[msgs.length-1]):null,
  lastAssistant:(()=>{const m=[...document.querySelectorAll('.msg.assistant')].pop();
    if(!m)return null;const body=m.querySelector('.assistant-response,.msg-body,.msg-content');
    return {msg:b(m),body:b(body),
     time:b(m.querySelector('.msg-time')),author:b(m.querySelector('.msg-author,.msg-name')),
     respTime:b(m.querySelector('.msg-response-time')),
     actions:b(m.querySelector('.msg-actions')),
     actionBtns:[...m.querySelectorAll('.msg-actions button')].filter(e=>e.checkVisibility()).map(b),
     thinking:b(m.querySelector('.msg-phase-status,.thinking-block,details'))};})(),
  cls:Math.round((window.__cls||0)*1000)/1000};}"""
RESET = "() => {window.__cls=0; window.__clsN=0;}"

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix32a", "password": "Probe-Test-Password-123"})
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
            f26.login(p, furl, user="fix32a"); return c, p, errs
        c, p, errs = ctx(1440, 900)
        p.wait_for_timeout(1500)
        print("empty", json.dumps(p.evaluate(GEO))); shot(p, "empty")
        # multiline growth steps + scrollbar width
        p.locator("#messageInput").click()
        for n in [1, 2, 3, 5, 8, 12, 20]:
            p.locator("#messageInput").fill("\n".join(f"line {i}" for i in range(n)))
            p.wait_for_timeout(350)
            print(f"lines-{n}", json.dumps(p.evaluate(
                """()=>{const t=document.querySelector('#messageInput');
                 const c=document.querySelector('#composer').getBoundingClientRect();
                 return {taH:Math.round(t.getBoundingClientRect().height),
                  taW:Math.round(t.getBoundingClientRect().width),clientW:t.clientWidth,
                  scrollH:t.scrollHeight,compH:Math.round(c.height),compY:Math.round(c.y),
                  overflowY:getComputedStyle(t).overflowY}}""")))
        p.locator("#messageInput").fill(""); p.wait_for_timeout(300)
        # spaces-only send state
        p.keyboard.type("   "); p.wait_for_timeout(400)
        print("spaces", json.dumps(p.evaluate(
            "()=>({sendDisabled:document.querySelector('#sendBtn').disabled,"
            "empty:document.querySelector('#sendBtn').dataset.empty})")))
        p.locator("#messageInput").fill("")
        # send + follow-up landing shift
        p.evaluate(RESET)
        p.locator("#messageInput").click()
        p.keyboard.type("Explain photosynthesis in detail with steps")
        p.keyboard.press("Enter")
        wait_done(p)
        print("reply-done", json.dumps(p.evaluate(GEO)))
        for t in [800, 1600, 3000]:
            p.wait_for_timeout(t)
            print(f"followup+{t}", json.dumps(p.evaluate(GEO)))
        shot(p, "followups")
        # hover meta shift
        p.mouse.move(20, 20); p.wait_for_timeout(600); p.evaluate(RESET)
        msg = p.locator(".msg.assistant").last
        msg.scroll_into_view_if_needed(); p.wait_for_timeout(400)
        print("meta-before", json.dumps(p.evaluate(GEO)["lastAssistant"]))
        msg.hover(); p.wait_for_timeout(700)
        print("meta-hover", json.dumps(p.evaluate(GEO)["lastAssistant"]),
              "cls", p.evaluate("()=>window.__cls"))
        shot(p, "hover")
        p.mouse.move(20, 20); p.wait_for_timeout(600)
        # message actions keyboard reachability: tab from composer backwards?
        print("actions-visibility", json.dumps(p.evaluate(
            """()=>{const m=[...document.querySelectorAll('.msg.assistant')].pop();
             const a=m.querySelector('.msg-actions');const s=getComputedStyle(a);
             return {opacity:s.opacity,visibility:s.visibility,
              btnTab:[...a.querySelectorAll('button')].map(b=>b.tabIndex)}}""")))
        # edit user message
        ed = p.locator(".msg.user .msg-actions button[aria-label*='Edit'],"
                       " .msg.user .msg-actions button[title*='Edit']")
        if ed.count():
            ed.last.scroll_into_view_if_needed(); ed.last.hover()
            p.wait_for_timeout(300); ed.last.click(); p.wait_for_timeout(600)
            print("editing", json.dumps(p.evaluate(
                """()=>{const t=document.querySelector('.msg-edit-textarea');
                 if(!t)return null;const r=t.getBoundingClientRect();
                 return {x:Math.round(r.x),w:Math.round(r.width),h:Math.round(r.height),
                  font:getComputedStyle(t).fontSize,active:document.activeElement===t,
                  val:t.value.slice(0,50),
                  btns:[...document.querySelectorAll('.msg-edit-actions button')].map(b=>{
                   const br=b.getBoundingClientRect();
                   return {t:b.innerText.trim(),w:Math.round(br.width),
                    h:Math.round(br.height),disabled:b.disabled}})}}""")))
            shot(p, "editing")
            # clear edit text: save disabled?
            p.locator(".msg-edit-textarea").fill(""); p.wait_for_timeout(400)
            print("edit-empty", json.dumps(p.evaluate(
                """()=>[...document.querySelectorAll('.msg-edit-actions button')]
                 .map(b=>({t:b.innerText.trim(),disabled:b.disabled}))""")))
            p.keyboard.press("Escape"); p.wait_for_timeout(500); act(p, "edit-esc")
        # attachments: long names, several, remove focus, send-empty state
        print("file inputs", p.evaluate(
            "()=>[...document.querySelectorAll('input[type=file]')]"
            ".map(i=>({id:i.id,accept:i.accept,multiple:i.multiple}))"))
        fin = p.locator("input[type=file]").first
        if fin.count():
            import tempfile
            d = Path(tempfile.mkdtemp())
            files = []
            for name in ["a-very-long-attachment-file-name-for-testing-overflow-behaviour.pdf",
                         "notes.txt", "photo-of-the-whiteboard-from-yesterday-meeting.png"]:
                fp = d / name; fp.write_bytes(b"hello sangam " * 40); files.append(str(fp))
            fin.set_input_files(files); p.wait_for_timeout(1500)
            print("attached", json.dumps(p.evaluate(GEO))); shot(p, "attached")
            print("attach-send-state", json.dumps(p.evaluate(
                "()=>({sendDisabled:document.querySelector('#sendBtn').disabled,"
                "empty:document.querySelector('#sendBtn').dataset.empty,"
                "inputVal:document.querySelector('#messageInput').value})")))
            # remove middle chip via keyboard focus + Enter, where does focus go?
            rm = p.locator(".file-chip button")
            print("chip buttons", rm.count(), p.evaluate(
                "()=>[...document.querySelectorAll('.file-chip button')]"
                ".map(b=>b.getAttribute('aria-label')||b.title)"))
            if rm.count() > 1:
                rm.nth(1).focus(); p.keyboard.press("Enter"); p.wait_for_timeout(700)
                act(p, "chip-removed-focus")
                print("after-remove", json.dumps(p.evaluate(GEO)["fileChips"]))
            # clear remaining
            for _ in range(4):
                rm = p.locator(".file-chip button[aria-label*='Remove'],"
                               " .file-chip button[title*='Remove']")
                if not rm.count():
                    break
                rm.first.click(); p.wait_for_timeout(500)
            print("chips-cleared", json.dumps(p.evaluate(GEO)))
        # format bar
        fb = p.locator("#formatBtn, button[aria-label*='Format'], button[title*='Format']")
        print("format btns", fb.count())
        if fb.count() and fb.first.is_visible():
            fb.first.click(); p.wait_for_timeout(600)
            print("format-open", json.dumps(p.evaluate(GEO))); shot(p, "format")
            p.keyboard.press("Escape"); p.wait_for_timeout(400); act(p, "format-esc")
        # mic (no permission in headless): state + toast
        mic = p.locator("#micBtn")
        if mic.count() and mic.is_visible():
            mic.click(); p.wait_for_timeout(1500)
            print("mic-clicked", json.dumps(p.evaluate(GEO)))
            print("toasts", p.evaluate(
                "()=>[...document.querySelectorAll('[class*=toast]')]"
                ".filter(e=>e.checkVisibility()).map(e=>e.innerText.trim().slice(0,100))"))
            shot(p, "mic")
        # queue while streaming + scroll-up button
        p.locator("#messageInput").click()
        p.keyboard.type("Write a long detailed essay about rivers and mountains")
        p.keyboard.press("Enter"); p.wait_for_timeout(900)
        print("streaming", json.dumps(p.evaluate(GEO)))
        p.locator("#messageInput").click()
        p.keyboard.type("queued second question")
        p.keyboard.press("Enter"); p.wait_for_timeout(800)
        print("queued", json.dumps(p.evaluate(GEO))); shot(p, "queued")
        print("queue-html", p.evaluate(
            "()=>{const q=document.querySelector('.chat-queue');"
            "return q?q.innerText.trim().slice(0,200):null}"))
        # scroll up mid-stream
        p.evaluate("()=>{const s=document.querySelector('#chatScroll');"
                   "if(s)s.scrollTop=0;}")
        p.wait_for_timeout(1200)
        print("scrolled-up", json.dumps(p.evaluate(GEO))); shot(p, "scrollup")
        sb = p.locator("#scrollBottomBtn")
        if sb.count() and sb.is_visible():
            sb.click(); p.wait_for_timeout(900)
            print("scrollbtn-clicked", json.dumps(p.evaluate(GEO)))
        wait_done(p); p.wait_for_timeout(2500)
        print("queue-drained", json.dumps(p.evaluate(GEO)))
        # model menu keyboard: Home/End/typeahead
        p.locator("#modelSelectorBtn").click(); p.wait_for_timeout(700)
        act(p, "model-open")
        for k in ["End", "Home", "ArrowDown"]:
            p.keyboard.press(k); p.wait_for_timeout(350); act(p, f"model-{k}")
        p.keyboard.press("Escape"); p.wait_for_timeout(400); act(p, "model-esc")
        # draft persistence across reload
        p.locator("#messageInput").click()
        p.keyboard.type("draft that must survive reload")
        p.wait_for_timeout(1200); p.reload(); p.wait_for_timeout(2500)
        print("draft-after-reload", p.locator("#messageInput").input_value())
        print("pageerrors", errs); c.close()
        # phone guard
        c, p, errs = ctx(390, 844, has_touch=True, is_mobile=True)
        p.wait_for_timeout(1500)
        print("phone390", json.dumps(p.evaluate(GEO))); shot(p, "phone390")
        p.locator("#messageInput").click()
        p.keyboard.type("Explain photosynthesis in detail")
        p.keyboard.press("Enter"); wait_done(p); p.wait_for_timeout(3000)
        print("phone390-reply", json.dumps(p.evaluate(GEO))); shot(p, "phone-reply")
        print("phone errors", errs); c.close(); browser.close()

if __name__ == "__main__":
    harness.SHOTS = SHOTS; harness.run = run; harness.main()
