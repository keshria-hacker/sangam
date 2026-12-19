"""FIX34-A probe 3: stop/queue-putback/menu keys/format/markdown/dialogs."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import wait_done
from probe_fix34_chat import STATE, dump, SHOTS
from playwright.sync_api import sync_playwright
DELAY_JS = """(()=>{const orig=window.fetch.bind(window);
 window.fetch=async (input,init={})=>{const url=typeof input==='string'?input:input.url;
  const ms=Number(localStorage.getItem('f34-delay')||0);
  if(ms&&url.includes('/chat/stream')){
    await new Promise((res,rej)=>{const t=setTimeout(res,ms);
      init.signal?.addEventListener('abort',()=>{clearTimeout(t);
        rej(new DOMException('aborted','AbortError'));},{once:true});});}
  return orig(input,init);};})()"""
def msgtext(p): return p.evaluate("()=>document.querySelector('.messages')?.innerText.replace(/\\s+/g,' ').slice(-400)")
def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix34c","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        c.add_init_script(DELAY_JS)
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        f26.login(p,furl,user="fix34c");p.wait_for_timeout(1500)
        inp=p.locator("#messageInput")
        # --- true stop via Escape, with queued follow-up waiting
        p.evaluate("()=>localStorage.setItem('f34-delay','9000')")
        inp.click();p.keyboard.type("Explain gravity simply please");p.keyboard.press("Enter")
        p.wait_for_timeout(1200);dump(p,"generating")
        p.keyboard.type("queued while stopping");p.keyboard.press("Enter");p.wait_for_timeout(500);dump(p,"queued")
        qb=p.locator(".chat-queue-item button:visible")
        print("queue btns",qb.count(),[qb.nth(i).inner_text() for i in range(qb.count())],
              [qb.nth(i).bounding_box() for i in range(qb.count())])
        inp.click();p.keyboard.press("Escape");p.wait_for_timeout(1500);dump(p,"escape-stopped")
        print("after stop text:",msgtext(p))
        p.evaluate("()=>localStorage.setItem('f34-delay','0')")
        p.wait_for_timeout(4000);dump(p,"queue-after-stop")
        print("queue-after-stop text:",msgtext(p))
        # --- queue Put back focus
        p.evaluate("()=>localStorage.setItem('f34-delay','9000')")
        inp.click();p.keyboard.type("Another long explanation please");p.keyboard.press("Enter")
        p.wait_for_timeout(1000)
        p.keyboard.type("put me back words");p.keyboard.press("Enter");p.wait_for_timeout(500)
        qb=p.locator(".chat-queue-item button:visible")
        if qb.count():
            qb.first.focus();p.keyboard.press("Enter");p.wait_for_timeout(600);dump(p,"put-back")
        p.evaluate("()=>localStorage.setItem('f34-delay','0')")
        stop=p.locator("#stopBtn:visible")
        if stop.count(): stop.first.click()
        p.wait_for_timeout(2500);dump(p,"stop-clicked")
        print("stop-clicked text:",msgtext(p))
        # draft with put-back words still there? clear it
        inp.click();p.keyboard.press("Control+a");p.keyboard.press("Backspace")
        # --- Done/Thinking toggle
        th=p.locator(".thinking-toggle:visible,button:has-text('Done —'):visible")
        print("thinking/done btns",th.count())
        if th.count():
            print("done aria",th.last.get_attribute("aria-expanded"),th.last.bounding_box(),th.last.inner_text())
            th.last.click();p.wait_for_timeout(600);dump(p,"done-expanded")
            print("done aria2",th.last.get_attribute("aria-expanded"))
            print("expanded text:",msgtext(p))
            p.screenshot(path=str(SHOTS/"done-expanded.png"))
        # --- message More keys + empty items
        more=p.locator("button[aria-label='More message actions']:visible")
        if more.count():
            more.last.focus();p.keyboard.press("Enter");p.wait_for_timeout(700);dump(p,"msg-more")
            items=p.evaluate("""()=>[...document.querySelectorAll('[role=menu] button,.msg-more-menu button')]
              .filter(e=>e.checkVisibility()).map(e=>({t:e.innerText.trim(),aria:e.getAttribute('aria-label'),
               h:Math.round(e.getBoundingClientRect().height)}))""")
            print("more items",json.dumps(items))
            print("menu box",p.evaluate("""()=>{const m=document.querySelector('[role=menu],.msg-more-menu');
              if(!m)return null;const r=m.getBoundingClientRect();
              return{x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
               scrollH:m.scrollHeight,clientH:m.clientHeight}}"""))
            p.keyboard.press("ArrowDown");p.wait_for_timeout(400);dump(p,"msg-more-down")
            p.keyboard.press("End");p.wait_for_timeout(400);dump(p,"msg-more-end")
            p.keyboard.press("Escape");p.wait_for_timeout(400);dump(p,"msg-more-esc")
        # --- format toolbar on selection
        inp.click();p.keyboard.type("make this bold please");p.keyboard.press("Control+a");p.wait_for_timeout(700);dump(p,"selected")
        print("format visible",p.evaluate("""()=>[...document.querySelectorAll('[class*=format]')]
          .filter(e=>e.checkVisibility()).map(e=>e.className.toString().slice(0,40))"""))
        p.screenshot(path=str(SHOTS/"format.png"))
        p.keyboard.press("End");p.keyboard.press("Control+a");p.keyboard.press("Backspace")
        # --- token counter + multiline max
        inp.click();p.keyboard.type("word "*120);p.wait_for_timeout(600);dump(p,"long-line")
        print("token",p.evaluate("()=>{const t=document.querySelector('#tokenCounter');return t&&[t.hidden,t.innerText,t.getBoundingClientRect().width]}"))
        p.keyboard.press("Control+a");p.keyboard.press("Backspace")
        p.evaluate("""()=>{const ta=document.querySelector('#messageInput');
          ta.value=Array.from({length:30},(_,i)=>'line '+(i+1)).join('\\n');
          ta.dispatchEvent(new Event('input',{bubbles:true}));ta.focus();}""")
        p.wait_for_timeout(600);dump(p,"multiline30")
        print("ta scroll",p.evaluate("()=>{const t=document.querySelector('#messageInput');return[t.clientHeight,t.scrollHeight]}"))
        p.screenshot(path=str(SHOTS/"multiline.png"))
        p.keyboard.press("Control+a");p.keyboard.press("Backspace");p.wait_for_timeout(400);dump(p,"cleared")
        # --- slash mid-text + Tab
        inp.click();p.keyboard.type("hello /");p.wait_for_timeout(600);dump(p,"slash-midtext")
        p.keyboard.press("Tab");p.wait_for_timeout(500);dump(p,"slash-tab")
        p.keyboard.press("Control+a");p.keyboard.press("Backspace")
        # --- markdown echo rendering (code/table/link/html/long token)
        inp.click();p.keyboard.type("show ```python print(1)``` and [link](https://example.com) <b>boldhtml</b> "+"x"*180)
        p.keyboard.press("Enter");wait_done(p);p.wait_for_timeout(1500);dump(p,"markdown-echo")
        print("md text:",msgtext(p))
        print("md links",p.evaluate("""()=>[...document.querySelectorAll('.messages a')]
          .map(a=>[a.href,a.target,a.rel])"""))
        p.screenshot(path=str(SHOTS/"markdown.png"))
        # --- attachment-only send
        f1=SHOTS/"only-file.txt";f1.write_text("only file body\n"*10)
        p.locator("#fileInput").set_input_files([str(f1)]);p.wait_for_timeout(3500);dump(p,"attach-only")
        p.locator("#sendBtn").click();p.wait_for_timeout(2500);dump(p,"attach-only-sent")
        print("attach-only text:",msgtext(p))
        # --- find in chat + instructions dialogs
        for label in ["Find in chat","Chat instructions","Branches"]:
            b=p.locator(f"button:has-text('{label}'):visible")
            print(label,b.count())
            if b.count():
                b.first.click();p.wait_for_timeout(900);dump(p,f"dialog-{label}")
                print(label,"dialog",p.evaluate("""()=>{const d=document.querySelector('dialog[open],[role=dialog]');
                  if(!d||!d.checkVisibility())return null;const r=d.getBoundingClientRect();
                  return[w=>w,Math.round(r.width),Math.round(r.height),document.activeElement?.id||document.activeElement?.className?.toString().slice(0,40)]}"""))
                p.keyboard.press("Escape");p.wait_for_timeout(600);dump(p,f"dialog-{label}-esc")
        print("errs",errs);c.close()
        # phone queue + chips
        c=browser.new_context(viewport={"width":390,"height":844},service_workers="block",has_touch=True,is_mobile=True)
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        c.add_init_script(DELAY_JS)
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        f26.login(p,furl,user="fix34c");p.wait_for_timeout(1500);dump(p,"phone-empty")
        p.evaluate("()=>localStorage.setItem('f34-delay','9000')")
        p.locator("#messageInput").click();p.keyboard.type("Explain gravity simply")
        p.locator("#sendBtn").click();p.wait_for_timeout(1200);dump(p,"phone-generating")
        p.locator("#messageInput").click();p.keyboard.type("phone queued words here")
        p.keyboard.press("Shift+Enter");p.wait_for_timeout(600);dump(p,"phone-queued-shiftenter")
        p.screenshot(path=str(SHOTS/"phone-queued.png"))
        print("phone errs",errs);c.close();browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS;harness.run=run;harness.main()
