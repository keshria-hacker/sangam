"""FIX38-A probe: composer/message edges not covered fix26-37."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import wait_done
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F38_SHOTS", "/dev/shm/fix38a")); SHOTS.mkdir(parents=True, exist_ok=True)
STATE = """()=>{const q=s=>document.querySelector(s);const vis=e=>e&&e.checkVisibility({checkVisibilityCSS:true,checkOpacity:true});
 const ae=document.activeElement;const c=q('#composer')?.getBoundingClientRect();const ta=q('#messageInput');
 const send=q('#sendBtn');
 return{active:(ae?.id||ae?.className?.toString().slice(0,40)||ae?.tagName),aria:ae?.getAttribute?.('aria-label'),
  val:(ta?.value||'').slice(0,100),vallen:ta?.value.length,sel:[ta?.selectionStart,ta?.selectionEnd],
  taH:ta&&Math.round(ta.getBoundingClientRect().height),taScroll:ta&&[ta.scrollHeight,ta.clientHeight,ta.scrollTop],
  comp:c&&[Math.round(c.width),Math.round(c.height)],overflow:document.documentElement.scrollWidth-innerWidth,
  send:send&&{dis:send.disabled,empty:send.dataset.empty,aria:send.getAttribute('aria-label'),cls:send.className.slice(0,40)},
  stopVis:vis(q('#stopBtn')),queue:vis(q('.chat-queue'))?q('.chat-queue').innerText.replace(/\\s+/g,' ').slice(0,120):null,
  menus:[...document.querySelectorAll('.trigger-menu,.slash-menu,#composerMore,#modelDropdown,.msg-more-menu')].filter(vis).map(e=>e.innerText.replace(/\\s+/g,' ').slice(0,120)),
  chips:[...document.querySelectorAll('#fileChips > *')].filter(vis).map(e=>e.innerText.replace(/\\s+/g,' ').slice(0,60)),
  toasts:[...document.querySelectorAll('.toast')].filter(vis).map(e=>e.innerText.replace(/\\s+/g,' ').slice(0,100)),
  msgs:[...document.querySelectorAll('.msg')].map(m=>m.innerText.replace(/\\s+/g,' ').slice(0,90)),
  msgBtns:[...document.querySelectorAll('.msg .msg-actions button')].filter(vis).map(e=>e.getAttribute('aria-label')||e.innerText.slice(0,20)),
  editbox:[...document.querySelectorAll('.msg textarea')].filter(vis).map(e=>(e.value||'').slice(0,60)),
  follow:[...document.querySelectorAll('.chat-followup-chip')].filter(vis).map(e=>e.innerText.slice(0,50)),
  sidebar:[...document.querySelectorAll('.sidebar-chat-item,.chat-list-item,[class*=chat-item]')].filter(vis).map(e=>e.innerText.replace(/\\s+/g,' ').slice(0,50)).slice(0,6),
  scrollBtn:vis(q('#scrollBottomBtn')),placeholder:ta?.placeholder}}"""
def dump(p,label): print(label,json.dumps(p.evaluate(STATE)),flush=True)
def clear(p):
    p.locator("#messageInput").click();p.keyboard.press("Control+a");p.keyboard.press("Backspace");p.wait_for_timeout(250)
def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix38a","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block",
                              permissions=["clipboard-read","clipboard-write"])
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        f26.login(p,furl,user="fix38a");p.wait_for_timeout(1500);dump(p,"empty")
        inp=p.locator("#messageInput")
        # whitespace-only: Enter and Send click
        inp.click();p.keyboard.type("   ");p.wait_for_timeout(400);dump(p,"ws-only")
        p.keyboard.press("Enter");p.wait_for_timeout(600);dump(p,"ws-enter")
        p.locator("#sendBtn").click();p.wait_for_timeout(600);dump(p,"ws-sendclick")
        clear(p)
        # auto-grow cap + shrink back
        inp.click();p.keyboard.type("\n".join(f"line {i} some words here" for i in range(20)))
        p.wait_for_timeout(500);dump(p,"grow-20lines")
        p.keyboard.press("Control+a");p.keyboard.press("Backspace");p.wait_for_timeout(500);dump(p,"grow-shrunk")
        # Shift+Enter newline, Ctrl+Enter send
        inp.click();p.keyboard.type("first");p.keyboard.press("Shift+Enter");p.keyboard.type("second")
        p.wait_for_timeout(300);dump(p,"shift-enter")
        p.keyboard.press("Control+Enter");wait_done(p);p.wait_for_timeout(2500);dump(p,"ctrl-enter-sent")
        # ArrowUp empty composer after a message (edit-last?)
        inp.click();p.keyboard.press("ArrowUp");p.wait_for_timeout(400);dump(p,"up-after-msg")
        p.keyboard.press("Escape");clear(p)
        # double Enter rapid / double send click
        inp.click();p.keyboard.type("What is 2+2?")
        p.keyboard.press("Enter");p.keyboard.press("Enter");p.wait_for_timeout(400);dump(p,"double-enter")
        wait_done(p);p.wait_for_timeout(2500);dump(p,"double-enter-done")
        # copy assistant + user message, clipboard content
        btns=p.locator(".msg .msg-actions button:visible")
        print("msgbtn count",btns.count(),[btns.nth(i).get_attribute("aria-label") for i in range(btns.count())])
        for i in range(btns.count()):
            if (btns.nth(i).get_attribute("aria-label") or "").lower().startswith("copy"):
                btns.nth(i).click();p.wait_for_timeout(600);dump(p,f"copy-{i}")
                print("clipboard",repr(p.evaluate("navigator.clipboard.readText()"))[:200]);break
        # edit user message: Escape cancel, then Ctrl+Enter save?
        for i in range(btns.count()):
            if (btns.nth(i).get_attribute("aria-label") or "").lower().startswith("edit"):
                btns.nth(i).click();p.wait_for_timeout(600);dump(p,"edit-open")
                p.keyboard.type(" EDITED");p.keyboard.press("Escape");p.wait_for_timeout(500);dump(p,"edit-esc")
                break
        btns=p.locator(".msg .msg-actions button:visible")
        for i in range(btns.count()):
            if (btns.nth(i).get_attribute("aria-label") or "").lower().startswith("edit"):
                btns.nth(i).click();p.wait_for_timeout(600)
                p.keyboard.press("Control+Enter");p.wait_for_timeout(800);dump(p,"edit-ctrl-enter")
                break
        wait_done(p);p.wait_for_timeout(2000);dump(p,"edit-done")
        # draft preserved across new chat + back
        inp.click();p.keyboard.type("draft for chat one xyz");p.wait_for_timeout(800);dump(p,"draft-typed")
        nc=p.locator("#newChatBtn:visible, button:has-text('New chat'):visible")
        print("newchat",nc.count())
        if nc.count(): nc.first.click();p.wait_for_timeout(1200);dump(p,"draft-newchat")
        items=p.locator(".sidebar-chat-item:visible,[class*=chat-item]:visible")
        print("sidebar items",items.count())
        if items.count():
            items.first.click();p.wait_for_timeout(1200);dump(p,"draft-back")
        clear(p)
        # slash menu mouse click; @ menu mouse
        inp.click();p.keyboard.type("/");p.wait_for_timeout(700);dump(p,"slash-open2")
        opts=p.locator(".slash-menu [role=option]:visible,.slash-menu button:visible,.slash-menu .slash-item:visible")
        print("slash opts",opts.count(),[opts.nth(i).inner_text()[:40] for i in range(min(5,opts.count()))])
        p.keyboard.press("Escape");clear(p)
        inp.click();p.keyboard.type("@");p.wait_for_timeout(700);dump(p,"at-open")
        p.keyboard.press("Escape");clear(p)
        # model menu type-ahead letters
        p.locator("#modelSelectorBtn").click();p.wait_for_timeout(700);dump(p,"model-open2")
        p.keyboard.type("qwen");p.wait_for_timeout(600);dump(p,"model-typeahead")
        p.keyboard.press("Escape");p.wait_for_timeout(300);dump(p,"model-esc2")
        # format Ctrl+B/I/K
        inp.click();p.keyboard.type("bold me");p.keyboard.press("Control+a");p.keyboard.press("Control+b")
        p.wait_for_timeout(400);dump(p,"ctrl-b")
        p.keyboard.press("Control+a");p.keyboard.press("Control+i");p.wait_for_timeout(400);dump(p,"ctrl-i")
        p.keyboard.press("Control+a");p.keyboard.press("Control+k");p.wait_for_timeout(500);dump(p,"ctrl-k")
        p.keyboard.press("Escape");clear(p)
        # attach txt file, send attachment-only (no text)
        p.locator("#fileInput").set_input_files({"name":"note.txt","mimeType":"text/plain","buffer":b"hello attachment world"})
        p.wait_for_timeout(1500);dump(p,"attached")
        p.locator("#sendBtn").click();p.wait_for_timeout(800);dump(p,"attach-only-send")
        wait_done(p);p.wait_for_timeout(3000);dump(p,"attach-only-done")
        # follow-up chip click
        chips=p.locator(".chat-followup-chip:visible")
        print("follow chips",chips.count())
        if chips.count():
            chips.first.click();p.wait_for_timeout(800);dump(p,"follow-clicked")
            wait_done(p);p.wait_for_timeout(2000);dump(p,"follow-done")
        print("errs",errs);p.screenshot(path=str(SHOTS/"desktop.png"));c.close()
        # phone
        c=browser.new_context(viewport={"width":390,"height":844},service_workers="block",has_touch=True,is_mobile=True)
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:140]))
        f26.login(p,furl,user="fix38a");p.wait_for_timeout(1800);dump(p,"phone-empty")
        inp=p.locator("#messageInput");inp.tap();p.keyboard.type("What is 3+3?");p.wait_for_timeout(400);dump(p,"phone-typed")
        p.locator("#sendBtn").tap();wait_done(p);p.wait_for_timeout(2500);dump(p,"phone-reply")
        # tap message (actions?)
        msg=p.locator(".msg:visible")
        if msg.count(): msg.last.tap();p.wait_for_timeout(600);dump(p,"phone-msg-tap")
        print("phone errs",errs);p.screenshot(path=str(SHOTS/"phone.png"));c.close();browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS;harness.run=run;harness.main()
