"""FIX35-A probe: chat/composer fresh angles, before/after."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import wait_done
from probe_fix34_chat import dump
from probe_fix34c_chat import DELAY_JS, msgtext
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F35_SHOTS", "/dev/shm/fix35a")); SHOTS.mkdir(parents=True, exist_ok=True)
EXTRA = """()=>{const q=s=>document.querySelector(s);
 const vis=e=>e&&e.checkVisibility({checkVisibilityCSS:true,checkOpacity:true});
 const ae=document.activeElement;
 return{active:(ae?.id||ae?.className?.toString().slice(0,50)||ae?.tagName),
  activeAria:ae?.getAttribute?.('aria-label'),activeText:ae?.innerText?.replace(/\\s+/g,' ').slice(0,50),
  msgs:[...document.querySelectorAll('.msg')].map(m=>m.innerText.replace(/\\s+/g,' ').slice(0,70)),
  queueItems:[...document.querySelectorAll('.chat-queue-item')].filter(vis).map(e=>e.innerText.replace(/\\s+/g,' ').slice(0,80)),
  scroll:(()=>{const m=q('.messages');return m&&{top:Math.round(m.scrollTop),h:m.scrollHeight,c:m.clientHeight}})(),
  scrollBtn:vis(q('.scroll-bottom-btn'))?q('.scroll-bottom-btn').getBoundingClientRect().toJSON():null,
  dialog:q('dialog[open]')?.id||null,
  menuItems:[...document.querySelectorAll('[role=menu] button,[role=listbox] [role=option],.slash-menu button,[class*=slash] button')]
    .filter(vis).map(e=>e.innerText.replace(/\\s+/g,' ').slice(0,40))}}"""
def dump2(p,label):
    dump(p,label); print(label+"-x",json.dumps(p.evaluate(EXTRA)),flush=True)
def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix35a","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        c.add_init_script(DELAY_JS)
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        f26.login(p,furl,user="fix35a");p.wait_for_timeout(1500);dump2(p,"empty")
        inp=p.locator("#messageInput")
        # Tab order starting in composer
        inp.click(); seq=[]
        for i in range(14):
            p.keyboard.press("Tab");p.wait_for_timeout(180)
            seq.append(p.evaluate("()=>{const a=document.activeElement;return (a.id||a.className?.toString().slice(0,30)||a.tagName)+'|'+(a.getAttribute?.('aria-label')||a.innerText?.replace(/\\s+/g,' ').slice(0,30)||'')}"))
        print("tab-seq",json.dumps(seq))
        # Shift+Tab back
        seq=[]
        for i in range(6):
            p.keyboard.press("Shift+Tab");p.wait_for_timeout(180)
            seq.append(p.evaluate("()=>document.activeElement.id||document.activeElement.className?.toString().slice(0,30)"))
        print("shifttab-seq",json.dumps(seq))
        # slash filter + wrap + enter
        inp.click();p.keyboard.type("/");p.wait_for_timeout(600);dump2(p,"slash-open")
        p.keyboard.type("zzzz");p.wait_for_timeout(600);dump2(p,"slash-nomatch")
        p.keyboard.press("Enter");p.wait_for_timeout(600);dump2(p,"slash-nomatch-enter")
        p.keyboard.press("Control+a");p.keyboard.press("Backspace")
        inp.click();p.keyboard.type("/");p.wait_for_timeout(600)
        for i in range(3): p.keyboard.press("ArrowUp");p.wait_for_timeout(250)
        dump2(p,"slash-up3-wrap")
        p.keyboard.press("Escape");p.wait_for_timeout(300)
        p.keyboard.press("Control+a");p.keyboard.press("Backspace")
        # double-send: delayed stream, hammer Enter + click send area
        p.evaluate("()=>localStorage.setItem('f34-delay','6000')")
        inp.click();p.keyboard.type("double send guard question")
        p.keyboard.press("Enter");p.keyboard.press("Enter");p.keyboard.press("Enter")
        p.wait_for_timeout(800);dump2(p,"double-enter")
        # queue two, remove first individually, check focus + remaining
        p.keyboard.type("queued one alpha");p.keyboard.press("Enter");p.wait_for_timeout(400)
        p.keyboard.type("queued two beta");p.keyboard.press("Enter");p.wait_for_timeout(500);dump2(p,"queued2")
        qb=p.locator(".chat-queue-item button:visible")
        print("queue btns",qb.count(),[(qb.nth(i).inner_text(),qb.nth(i).get_attribute("aria-label")) for i in range(qb.count())])
        # edit queued? click item text?
        qi=p.locator(".chat-queue-item:visible")
        if qi.count()>1:
            qi.first.click();p.wait_for_timeout(500);dump2(p,"queue-item-clicked")
        p.evaluate("()=>localStorage.setItem('f34-delay','0')")
        p.locator("#stopBtn:visible").click();p.wait_for_timeout(1500);dump2(p,"stopped-queue-back")
        inp.click();p.keyboard.press("Control+a");p.keyboard.press("Backspace");p.wait_for_timeout(300)
        # normal reply, then regenerate / edit / actions
        inp.click();p.keyboard.type("What is the capital of France?");p.keyboard.press("Enter")
        wait_done(p);p.wait_for_timeout(1500);dump2(p,"reply1")
        acts=p.locator(".msg-actions button:visible,.message-actions button:visible")
        print("actions",acts.count(),[(acts.nth(i).get_attribute("aria-label") or acts.nth(i).inner_text()[:24],acts.nth(i).get_attribute("aria-pressed")) for i in range(min(acts.count(),16))])
        # like/dislike toggle if present
        for name in ["Good response","Like","Helpful","Bad response","Dislike"]:
            b=p.locator(f"button[aria-label*='{name}']:visible")
            if b.count():
                b.last.click();p.wait_for_timeout(600);dump2(p,f"feedback-{name}")
                print(name,"pressed",b.last.get_attribute("aria-pressed"))
                b.last.click();p.wait_for_timeout(600);dump2(p,f"feedback-{name}-again")
                print(name,"pressed2",b.last.get_attribute("aria-pressed"))
                break
        # regenerate
        rg=p.locator("button[aria-label*='Regenerate']:visible,button:has-text('Regenerate'):visible")
        print("regen btns",rg.count())
        if rg.count():
            rg.last.focus();p.keyboard.press("Enter");p.wait_for_timeout(1200);dump2(p,"regen-started")
            wait_done(p);p.wait_for_timeout(1500);dump2(p,"regen-done")
        # edit user message: open, cancel, reopen, save changed
        ed=p.locator("button[aria-label*='Edit']:visible")
        print("edit btns",ed.count(),[ed.nth(i).get_attribute("aria-label") for i in range(ed.count())])
        if ed.count():
            ed.first.focus();p.keyboard.press("Enter");p.wait_for_timeout(700);dump2(p,"edit-open")
            ta=p.locator(".msg textarea:visible,textarea:visible")
            print("edit textareas",ta.count())
            p.keyboard.press("Escape");p.wait_for_timeout(600);dump2(p,"edit-esc")
            ed=p.locator("button[aria-label*='Edit']:visible")
            if ed.count():
                ed.first.click();p.wait_for_timeout(700);dump2(p,"edit-open2")
                # find save/cancel buttons in msg
                btns=p.locator(".msg button:visible")
                print("edit-mode btns",[(btns.nth(i).inner_text()[:24],btns.nth(i).get_attribute("aria-label")) for i in range(min(btns.count(),12))])
                p.keyboard.press("Escape");p.wait_for_timeout(500)
        # draft per chat: type draft in this chat, new chat, type other, switch back
        inp.click();p.keyboard.type("draft for chat one");p.wait_for_timeout(900)
        nb=p.locator(".sidebar button:has-text('New chat'):visible");nb.first.click();p.wait_for_timeout(1000);dump2(p,"newchat-draftcheck")
        inp.click();p.keyboard.type("draft for new chat");p.wait_for_timeout(900)
        rows=p.locator(".chat-item:visible");print("rows",rows.count())
        if rows.count():
            rows.first.click();p.wait_for_timeout(1200);dump2(p,"back-to-chat1-draft")
            nb.first.click();p.wait_for_timeout(1000);dump2(p,"newchat-again-draft")
        # send while uploading immediately
        inp.click();p.keyboard.press("Control+a");p.keyboard.press("Backspace")
        f1=SHOTS/"upload-send.txt";f1.write_text("upload send body\n"*50)
        p.locator("#fileInput").set_input_files([str(f1)]);p.wait_for_timeout(150);dump2(p,"attached-instant")
        inp.click();p.keyboard.type("summarise this file");p.keyboard.press("Enter");p.wait_for_timeout(1000);dump2(p,"send-while-uploading")
        wait_done(p);p.wait_for_timeout(2500);dump2(p,"upload-send-done")
        print("upload-send text",msgtext(p))
        # synthetic paste image + text together
        p.evaluate("""()=>{const ta=document.querySelector('#messageInput');ta.focus();
          const dt=new DataTransfer();
          dt.items.add(new File([new Uint8Array([137,80,78,71,13,10,26,10])],'shot.png',{type:'image/png'}));
          dt.setData('text/plain','caption words here');
          ta.dispatchEvent(new ClipboardEvent('paste',{clipboardData:dt,bubbles:true,cancelable:true}));}""")
        p.wait_for_timeout(1500);dump2(p,"paste-image-text")
        # scroll: many turns then scroll up, send new
        for i in range(4):
            inp.click();p.keyboard.press("Control+a");p.keyboard.press("Backspace")
            inp.click();p.keyboard.type(f"scroll filler question {i} about rivers");p.keyboard.press("Enter")
            wait_done(p);p.wait_for_timeout(800)
        dump2(p,"many-turns")
        p.evaluate("()=>{const m=document.querySelector('.messages');m.scrollTop=0;m.dispatchEvent(new Event('scroll'))}")
        p.wait_for_timeout(700);dump2(p,"scrolled-top")
        sb=p.locator(".scroll-bottom-btn:visible");print("scrollbtn",sb.count())
        if sb.count():
            sb.first.focus();p.keyboard.press("Enter");p.wait_for_timeout(900);dump2(p,"scrollbtn-enter")
        p.evaluate("()=>{const m=document.querySelector('.messages');m.scrollTop=0}")
        p.wait_for_timeout(500)
        inp.click();p.keyboard.type("sent while scrolled up");p.keyboard.press("Enter");p.wait_for_timeout(1000);dump2(p,"send-scrolled-up")
        wait_done(p);p.wait_for_timeout(1200);dump2(p,"send-scrolled-done")
        p.screenshot(path=str(SHOTS/"desktop-end.png"))
        print("errs",errs);c.close()
        # phone fresh angles
        c=browser.new_context(viewport={"width":390,"height":844},service_workers="block",has_touch=True,is_mobile=True)
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        c.add_init_script(DELAY_JS)
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        f26.login(p,furl,user="fix35a");p.wait_for_timeout(1500);dump2(p,"phone-empty")
        # chips + typed + generating geometry
        f2=SHOTS/"phone-file.txt";f2.write_text("phone body\n"*20)
        p.locator("#fileInput").set_input_files([str(f2)]);p.wait_for_timeout(2500);dump2(p,"phone-chip")
        p.locator("#messageInput").click();p.keyboard.type("phone question with file")
        p.wait_for_timeout(400);dump2(p,"phone-chip-typed")
        p.screenshot(path=str(SHOTS/"phone-chip.png"))
        # remove chip by tap, focus?
        rm=p.locator(".file-chip-remove:visible")
        if rm.count(): rm.first.click();p.wait_for_timeout(600);dump2(p,"phone-chip-removed")
        # message actions on phone (tap message?)
        p.locator("#messageInput").click();p.keyboard.type("phone capital question")
        p.locator("#sendBtn").click();wait_done(p);p.wait_for_timeout(1500);dump2(p,"phone-reply")
        acts=p.locator(".msg-actions button:visible,.message-actions button:visible")
        print("phone actions",acts.count(),[(acts.nth(i).get_attribute("aria-label") or acts.nth(i).inner_text()[:20]) for i in range(min(acts.count(),10))])
        p.screenshot(path=str(SHOTS/"phone-reply.png"))
        print("phone errs",errs);c.close();browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS;harness.run=run;harness.main()
