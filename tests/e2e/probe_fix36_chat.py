"""FIX36-A probe: undo, version/branch focus, copy/quote, draft reload, geometry."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import wait_done
from probe_fix34c_chat import DELAY_JS, msgtext
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F36_SHOTS", "/dev/shm/fix36a")); SHOTS.mkdir(parents=True, exist_ok=True)
STATE = """()=>{const q=s=>document.querySelector(s);const vis=e=>e&&e.checkVisibility({checkVisibilityCSS:true,checkOpacity:true});
 const ae=document.activeElement;const c=q('#composer')?.getBoundingClientRect();const ta=q('#messageInput');
 return{active:(ae?.id||ae?.className?.toString().slice(0,40)||ae?.tagName),aria:ae?.getAttribute?.('aria-label'),
  val:ta?.value,sel:[ta?.selectionStart,ta?.selectionEnd],comp:c&&[Math.round(c.width),Math.round(c.height),Math.round(c.x),Math.round(c.y)],
  overflow:document.documentElement.scrollWidth-innerWidth,vw:innerWidth,vh:innerHeight,
  menus:[...document.querySelectorAll('.trigger-menu,.slash-menu,#composerMore,#modelDropdown')].filter(vis).map(e=>e.innerText.replace(/\\s+/g,' ').slice(0,90)),
  toasts:[...document.querySelectorAll('.toast')].filter(vis).map(e=>e.innerText.replace(/\\s+/g,' ').slice(0,90)),
  msgs:[...document.querySelectorAll('.msg')].map(m=>m.innerText.replace(/\\s+/g,' ').slice(0,80))}}"""
def dump(p,label): print(label,json.dumps(p.evaluate(STATE)),flush=True)
def clear(p):
    p.locator("#messageInput").click();p.keyboard.press("Control+a");p.keyboard.press("Backspace");p.wait_for_timeout(250)
def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix36a","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block",
                              permissions=["clipboard-read","clipboard-write"])
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        c.add_init_script(DELAY_JS)
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        f26.login(p,furl,user="fix36a");p.wait_for_timeout(1500);dump(p,"empty")
        inp=p.locator("#messageInput")
        print("attrs",p.evaluate("""()=>{const t=document.querySelector('#messageInput');
          return{spell:t.spellcheck,autoCap:t.autocapitalize,autoCorr:t.getAttribute('autocorrect'),
          enter:t.getAttribute('enterkeyhint'),describedby:t.getAttribute('aria-describedby'),
          label:t.getAttribute('aria-label'),ph:t.placeholder}}"""))
        # --- undo after emoji trigger replace
        inp.click();p.keyboard.type("hello :smile");p.wait_for_timeout(700);dump(p,"emoji-menu")
        p.keyboard.press("Enter");p.wait_for_timeout(400);dump(p,"emoji-inserted")
        p.keyboard.press("Control+z");p.wait_for_timeout(400);dump(p,"emoji-undo")
        p.keyboard.press("Control+Shift+z");p.wait_for_timeout(400);dump(p,"emoji-redo")
        clear(p)
        # --- undo after slash insert (pick a command that inserts text)
        inp.click();p.keyboard.type("/");p.wait_for_timeout(700);dump(p,"slash-open")
        items=p.locator(".slash-menu button:visible,[class*=slash] button:visible")
        print("slash items",[(items.nth(i).inner_text().replace("\n"," ")[:50]) for i in range(min(items.count(),12))])
        p.keyboard.press("Escape");clear(p)
        # --- undo after format bold (select word, Ctrl+B if supported)
        inp.click();p.keyboard.type("make this bold please");p.wait_for_timeout(300)
        p.keyboard.press("Control+a");p.keyboard.press("Control+b");p.wait_for_timeout(500);dump(p,"ctrl-b")
        p.keyboard.press("Control+z");p.wait_for_timeout(400);dump(p,"ctrl-b-undo")
        clear(p)
        # --- trigger false-opens
        for txt in ["meet @ 5 pm","price $ 5 only","item #1 priority","ratio 1:2 done","mail me at a@b.com","see https://x.com/a:b"]:
            clear(p);inp.click();p.keyboard.type(txt);p.wait_for_timeout(600);dump(p,f"trigger[{txt}]")
        clear(p)
        # --- whitespace-only send + empty send click
        inp.click();p.keyboard.type("   ");p.wait_for_timeout(300);dump(p,"whitespace")
        print("send aria ws",p.locator("#sendBtn").get_attribute("aria-label"),p.locator("#sendBtn").is_visible())
        p.locator("#sendBtn").click();p.wait_for_timeout(700);dump(p,"whitespace-sent-click")
        clear(p)
        # --- normal reply, copy, quote, more menu inventory
        inp.click();p.keyboard.type("What is the capital of France?");p.keyboard.press("Enter")
        wait_done(p);p.wait_for_timeout(1800);dump(p,"reply1")
        acts=p.locator(".msg-actions button:visible")
        print("actions",[(acts.nth(i).get_attribute("aria-label") or acts.nth(i).inner_text()[:28]) for i in range(acts.count())])
        copyb=p.locator("button[aria-label*='Copy']:visible")
        print("copy btns",copyb.count(),[copyb.nth(i).get_attribute("aria-label") for i in range(copyb.count())])
        if copyb.count():
            copyb.last.focus();p.keyboard.press("Enter");p.wait_for_timeout(700);dump(p,"copy-enter")
            print("clip",p.evaluate("()=>navigator.clipboard.readText().catch(e=>'ERR '+e)"))
            print("copy label after",copyb.last.get_attribute("aria-label"),copyb.last.inner_text()[:40])
        more=p.locator("button[aria-label='More message actions']:visible")
        if more.count():
            more.last.click();p.wait_for_timeout(700);dump(p,"msg-more")
            mi=p.evaluate("""()=>[...document.querySelectorAll('[role=menu] button,.msg-more-menu button')]
              .filter(e=>e.checkVisibility()).map(e=>e.innerText.trim().slice(0,40))""")
            print("more items",mi)
            p.keyboard.press("Escape");p.wait_for_timeout(400);dump(p,"msg-more-esc")
        # --- regenerate to create a version, then version nav focus
        rg=p.locator("button[aria-label*='Regenerate']:visible")
        if rg.count():
            rg.last.click();wait_done(p);p.wait_for_timeout(2000);dump(p,"regen-done")
        prev=p.locator(".version-prev-btn:visible");nxt=p.locator(".version-next-btn:visible")
        print("version btns",prev.count(),nxt.count(),
              p.evaluate("()=>document.querySelector('.msg-version-label')?.innerText"))
        if prev.count():
            prev.last.focus();p.keyboard.press("Enter");p.wait_for_timeout(700);dump(p,"version-prev")
            print("label",p.evaluate("()=>[...document.querySelectorAll('.msg-version-label')].map(e=>e.innerText)"))
            nxt=p.locator(".version-next-btn:visible")
            if nxt.count():
                nxt.last.focus();p.keyboard.press("Enter");p.wait_for_timeout(700);dump(p,"version-next")
        # --- branch focus
        br=p.locator(".branch-msg-btn:visible")
        print("branch btns",br.count())
        if br.count():
            br.last.focus();p.keyboard.press("Enter");p.wait_for_timeout(600);dump(p,"branch-pressed")
            p.wait_for_timeout(2500);dump(p,"branch-settled")
        # --- draft reload restore (text + caret + multiline)
        clear(p);inp.click();p.keyboard.type("draft line one\nsecond line here")
        p.wait_for_timeout(1200);dump(p,"draft-before-reload")
        p.reload(wait_until="domcontentloaded");p.wait_for_timeout(3000);dump(p,"draft-after-reload")
        # --- stop focus (keyboard on Stop)
        clear(p)
        p.evaluate("()=>localStorage.setItem('f34-delay','9000')")
        inp.click();p.keyboard.type("stop focus question please");p.keyboard.press("Enter");p.wait_for_timeout(1500)
        stop=p.locator("#stopBtn:visible");print("stop vis",stop.count())
        if stop.count():
            stop.first.focus();p.keyboard.press("Enter");p.wait_for_timeout(1500);dump(p,"stop-enter")
        p.evaluate("()=>localStorage.setItem('f34-delay','0')");p.wait_for_timeout(1000)
        # --- double-click send
        clear(p);inp.click();p.keyboard.type("double click send question")
        p.locator("#sendBtn").dblclick();p.wait_for_timeout(1200);dump(p,"dblclick-send")
        wait_done(p);p.wait_for_timeout(1500);dump(p,"dblclick-done")
        print("errs",errs);p.screenshot(path=str(SHOTS/"desktop.png"));c.close()
        # --- geometry: landscape phone, 320, short desktop, phone keyboard-shrunk
        for (w,h,touch,label) in [(844,390,True,"landscape"),(320,640,True,"w320"),(720,450,False,"zoom720"),(390,500,True,"phone-short"),(390,844,True,"phone")]:
            c=browser.new_context(viewport={"width":w,"height":h},service_workers="block",has_touch=touch,is_mobile=touch)
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            f26.login(p,furl,user="fix36a");p.wait_for_timeout(1500);dump(p,f"{label}-empty")
            mb=p.locator("#composerMoreBtn:visible")
            if mb.count():
                mb.first.click();p.wait_for_timeout(700);dump(p,f"{label}-more")
                print(label,"more box",p.evaluate("""()=>{const m=document.querySelector('#composerMore');
                  if(!m)return null;const r=m.getBoundingClientRect();
                  return{x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
                  bottom:Math.round(r.bottom),scrollH:m.scrollHeight,clientH:m.clientHeight}}"""))
                p.screenshot(path=str(SHOTS/f"{label}-more.png"))
                p.keyboard.press("Escape");p.wait_for_timeout(300)
            p.locator("#messageInput").click();p.keyboard.type("geometry question here");p.wait_for_timeout(400)
            dump(p,f"{label}-typed")
            print(label,"errs",errs);c.close()
        browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS;harness.run=run;harness.main()
