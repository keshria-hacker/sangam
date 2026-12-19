"""FIX37-A probe: menu wrap, edit save, paste, attach focus, scroll, overflow."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import wait_done
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F37_SHOTS", "/dev/shm/fix37a")); SHOTS.mkdir(parents=True, exist_ok=True)
STATE = """()=>{const q=s=>document.querySelector(s);const vis=e=>e&&e.checkVisibility({checkVisibilityCSS:true,checkOpacity:true});
 const ae=document.activeElement;const c=q('#composer')?.getBoundingClientRect();const ta=q('#messageInput');
 const hl=[...document.querySelectorAll('.slash-menu [aria-selected=true],.trigger-menu [aria-selected=true],.slash-menu .active,.trigger-menu .active,.slash-menu .selected,.trigger-menu .selected')].filter(vis).map(e=>e.innerText.replace(/\\s+/g,' ').slice(0,60));
 return{active:(ae?.id||ae?.className?.toString().slice(0,40)||ae?.tagName),aria:ae?.getAttribute?.('aria-label'),
  val:(ta?.value||'').slice(0,120),vallen:ta?.value.length,sel:[ta?.selectionStart,ta?.selectionEnd],
  comp:c&&[Math.round(c.width),Math.round(c.height)],
  overflow:document.documentElement.scrollWidth-innerWidth,
  menus:[...document.querySelectorAll('.trigger-menu,.slash-menu,#composerMore,#modelDropdown,.msg-more-menu')].filter(vis).map(e=>e.innerText.replace(/\\s+/g,' ').slice(0,140)),
  hl, chips:[...document.querySelectorAll('#fileChips > *')].filter(vis).map(e=>e.innerText.replace(/\\s+/g,' ').slice(0,60)),
  toasts:[...document.querySelectorAll('.toast')].filter(vis).map(e=>e.innerText.replace(/\\s+/g,' ').slice(0,100)),
  msgs:[...document.querySelectorAll('.msg')].map(m=>m.innerText.replace(/\\s+/g,' ').slice(0,90)),
  editbox:[...document.querySelectorAll('textarea')].filter(vis).map(e=>[e.id||e.className.slice(0,30),(e.value||'').slice(0,60)]),
  scrollBtn:[...document.querySelectorAll('button')].filter(vis).filter(e=>/bottom|latest|scroll/i.test(e.getAttribute('aria-label')||'')).map(e=>e.getAttribute('aria-label'))}}"""
def dump(p,label): print(label,json.dumps(p.evaluate(STATE)),flush=True)
def clear(p):
    p.locator("#messageInput").click();p.keyboard.press("Control+a");p.keyboard.press("Backspace");p.wait_for_timeout(250)
def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix37a","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block",
                              permissions=["clipboard-read","clipboard-write"])
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        f26.login(p,furl,user="fix37a");p.wait_for_timeout(1500);dump(p,"empty")
        inp=p.locator("#messageInput")
        # slash menu wrap / Tab / Home End / PageDown
        inp.click();p.keyboard.type("/");p.wait_for_timeout(700);dump(p,"slash-open")
        for k in ["ArrowUp","ArrowUp","ArrowDown","End","Home","PageDown","Tab"]:
            p.keyboard.press(k);p.wait_for_timeout(350);dump(p,f"slash-{k}")
        p.keyboard.press("Escape");p.wait_for_timeout(300);dump(p,"slash-esc");clear(p)
        # trigger menu wrap
        inp.click();p.keyboard.type("hi :sm");p.wait_for_timeout(700);dump(p,"trig-open")
        for k in ["ArrowUp","End","Home","Tab"]:
            p.keyboard.press(k);p.wait_for_timeout(350);dump(p,f"trig-{k}")
        p.keyboard.press("Escape");clear(p)
        # Up arrow empty composer (edit-last?)
        inp.click();p.keyboard.press("ArrowUp");p.wait_for_timeout(300);dump(p,"up-empty-nomsg")
        # model menu keyboard
        p.locator("#modelSelectorBtn").click();p.wait_for_timeout(700);dump(p,"model-open")
        for k in ["ArrowDown","ArrowDown","ArrowUp","End","Home"]:
            p.keyboard.press(k);p.wait_for_timeout(300);dump(p,f"model-{k}")
        p.keyboard.press("Escape");p.wait_for_timeout(300);dump(p,"model-esc")
        # More menu keyboard
        p.locator("#composerMoreBtn").click();p.wait_for_timeout(600);dump(p,"more-open")
        for k in ["ArrowDown","ArrowDown","ArrowUp","End","Home","Tab"]:
            p.keyboard.press(k);p.wait_for_timeout(300);dump(p,f"more-{k}")
        p.keyboard.press("Escape");p.wait_for_timeout(300);dump(p,"more-esc")
        # sources popover
        sb=p.locator("#sourcesBtn:visible")
        if sb.count():
            sb.first.click();p.wait_for_timeout(600);dump(p,"sources-open")
            p.keyboard.press("Escape");p.wait_for_timeout(300);dump(p,"sources-esc")
        # paste large text as file + chip remove focus + undo
        inp.click();p.keyboard.type("before paste ")
        p.evaluate("""()=>{const ta=document.querySelector('#messageInput');
          const dt=new DataTransfer();dt.setData('text/plain','x'.repeat(9000));
          ta.dispatchEvent(new ClipboardEvent('paste',{clipboardData:dt,bubbles:true,cancelable:true}));}""")
        p.wait_for_timeout(900);dump(p,"paste-large")
        p.keyboard.press("Control+z");p.wait_for_timeout(400);dump(p,"paste-large-undo")
        rm=p.locator("#fileChips button:visible")
        print("chip btns",rm.count(),[rm.nth(i).get_attribute("aria-label") for i in range(rm.count())])
        if rm.count():
            rm.last.focus();p.keyboard.press("Enter");p.wait_for_timeout(600);dump(p,"chip-removed-kbd")
        clear(p)
        # paste image+text together (1x1 png)
        inp.click()
        p.evaluate("""async()=>{const ta=document.querySelector('#messageInput');
          const b64='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8Xw8AAwMCAO+ip1sAAAAASUVORK5CYII=';
          const bin=atob(b64);const arr=new Uint8Array(bin.length);
          for(let i=0;i<bin.length;i++)arr[i]=bin.charCodeAt(i);
          const f=new File([arr],'shot.png',{type:'image/png'});
          const dt=new DataTransfer();dt.items.add(f);dt.setData('text/plain','caption words here');
          ta.dispatchEvent(new ClipboardEvent('paste',{clipboardData:dt,bubbles:true,cancelable:true}));}""")
        p.wait_for_timeout(1200);dump(p,"paste-img-text")
        rm=p.locator("#fileChips button:visible")
        if rm.count():
            rm.last.click();p.wait_for_timeout(500);dump(p,"paste-img-chip-removed")
        clear(p)
        # send a message, then edit flows
        inp.click();p.keyboard.type("What is the capital of France?");p.keyboard.press("Enter")
        wait_done(p);p.wait_for_timeout(1500);dump(p,"reply1")
        # Up arrow empty after reply
        inp.click();p.keyboard.press("ArrowUp");p.wait_for_timeout(400);dump(p,"up-empty-after-reply");clear(p)
        # edit user message
        acts=p.locator(".msg-actions button:visible")
        print("actions",[(acts.nth(i).get_attribute("aria-label") or acts.nth(i).inner_text()[:24]) for i in range(acts.count())])
        ed=p.locator("button[aria-label*='Edit']:visible")
        print("edit btns",ed.count(),[ed.nth(i).get_attribute("aria-label") for i in range(ed.count())])
        if ed.count():
            ed.first.focus();p.keyboard.press("Enter");p.wait_for_timeout(700);dump(p,"edit-open")
            # whitespace-only save attempt via keyboard
            p.keyboard.press("Control+a");p.keyboard.type("   ");p.wait_for_timeout(300);dump(p,"edit-ws")
            sv=p.locator("button:visible").filter(has_text="Save")
            print("save btns",sv.count(),[sv.nth(i).inner_text()[:30] for i in range(min(sv.count(),4))],
                  [sv.nth(i).is_disabled() for i in range(min(sv.count(),4))])
            if sv.count():
                sv.first.click();p.wait_for_timeout(900);dump(p,"edit-ws-save-click")
            # if still editing, restore text and Ctrl+Enter
            dump(p,"edit-after-ws")
            eb=p.evaluate("()=>[...document.querySelectorAll('textarea')].filter(e=>e.checkVisibility()&&e.id!=='messageInput').length")
            if eb:
                p.keyboard.press("Control+a");p.keyboard.type("What is the capital of Japan?")
                p.keyboard.press("Control+Enter");p.wait_for_timeout(1200);dump(p,"edit-ctrl-enter")
                wait_done(p);p.wait_for_timeout(1200);dump(p,"edit-saved-reply")
        # long unbroken word + long URL overflow (user bubble)
        inp.click();p.keyboard.type("see "+"a"*300+" end");p.keyboard.press("Enter")
        wait_done(p);p.wait_for_timeout(1200);dump(p,"longword")
        print("bubble overflow",p.evaluate("""()=>[...document.querySelectorAll('.msg')].map(m=>[m.scrollWidth,m.clientWidth]).slice(-3)"""))
        # message search dialog if any button
        ms=p.locator("button[aria-label*='Search in'],button[aria-label*='search messages' i]:visible")
        print("msg search btns",ms.count())
        # scroll: shrink viewport content by many msgs? check scroll container + button after scroll up
        print("scroll info",p.evaluate("""()=>{const els=[...document.querySelectorAll('*')].filter(e=>e.scrollHeight>e.clientHeight+200&&e.clientHeight>200);
          return els.slice(0,5).map(e=>[e.id||e.className.toString().slice(0,40),e.scrollTop,e.scrollHeight,e.clientHeight])}"""))
        p.evaluate("""()=>{const els=[...document.querySelectorAll('*')].filter(e=>e.scrollHeight>e.clientHeight+200&&e.clientHeight>200);
          els.forEach(e=>{e.scrollTop=0;e.dispatchEvent(new Event('scroll',{bubbles:true}))});}""")
        p.wait_for_timeout(700);dump(p,"scrolled-top")
        print("errs",errs);p.screenshot(path=str(SHOTS/"before-desktop.png"));c.close()
        # phone: longword + composer + edit
        c=browser.new_context(viewport={"width":390,"height":844},service_workers="block",has_touch=True,is_mobile=True)
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:140]))
        f26.login(p,furl,user="fix37a");p.wait_for_timeout(1500);dump(p,"phone-empty")
        print("phone errs",errs);c.close();browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS;harness.run=run;harness.main()
