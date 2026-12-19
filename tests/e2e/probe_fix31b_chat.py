"""FIX31-A probe b: real-visibility menu geometry vs anchor, resize-while-open,
drag state, fonts. Shots /tmp/s31a."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import shot, wait_done
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F31_SHOTS", "/tmp/s31a")); SHOTS.mkdir(parents=True, exist_ok=True)

STATE = """() => {const q=s=>document.querySelector(s);
 const vis=el=>{if(!el)return false;const s=getComputedStyle(el),r=el.getBoundingClientRect();
  return s.display!=='none'&&s.visibility!=='hidden'&&+s.opacity>0.05&&r.width>0&&r.height>0&&!el.hidden;};
 const b=el=>{if(!vis(el))return null;const r=el.getBoundingClientRect();
  return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
   right:Math.round(r.right),bottom:Math.round(r.bottom),
   off:[r.x<0,r.y<0,r.right>innerWidth,r.bottom>innerHeight].map(v=>v?1:0).join(''),
   sh:el.scrollHeight,ch:el.clientHeight,sw:el.scrollWidth,cw:el.clientWidth};};
 return {vw:innerWidth,vh:innerHeight,composer:b(q('#composer')),
  modelBtn:b(q('#modelSelectorBtn')),modelMenu:b(q('#modelDropdown')),
  moreBtn:b(q('#composerMoreBtn')),moreMenu:b(q('#composerMore')),
  sourcesBtn:b(q('#sourcesBtn')),sourcesPanel:b(q('#notebookSourcePicker')),
  formatBtn:b(q('#formatToggleBtn'))||b(document.querySelector('.pill-control')),
  formatBar:b(q('#composerFormatBar')),
  slash:b(document.querySelector('.slash-menu')),trigger:b(document.querySelector('.trigger-menu')),
  msgMenu:b(document.querySelector('.msg-more-menu')),
  active:document.activeElement?.id||document.activeElement?.className?.toString().slice(0,30),
  overflow:document.documentElement.scrollWidth-innerWidth};}"""
def st(p,label): print(label, json.dumps(p.evaluate(STATE)))

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix31b","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w,h,**kw):
            c=browser.new_context(viewport={"width":w,"height":h},service_workers="block",**kw)
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p=c.new_page(); errs=[]; p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            f26.login(p,furl,user="fix31b"); return c,p,errs
        c,p,errs=ctx(1440,900)
        p.wait_for_timeout(1000)
        # one reply so followups exist (taller composer, like real use)
        p.locator("#messageInput").click(); p.keyboard.type("hello there")
        p.keyboard.press("Enter"); wait_done(p); p.wait_for_timeout(1500)
        st(p,"base1440x900")
        print("fonts", p.evaluate("""()=>{const q=s=>document.querySelector(s);
         const f=el=>el?{font:getComputedStyle(el).fontSize,lh:getComputedStyle(el).lineHeight}:null;
         return {input:f(q('#messageInput')),msg:f(q('.msg .msg-content')),
          assistant:f(q('.assistant-response')),placeholder:getComputedStyle(q('#messageInput'),'::placeholder').fontSize,
          mic:!!q('#micBtn'),voice:[...document.querySelectorAll('#composer button')].map(b=>b.id||b.getAttribute('aria-label'))}}"""))
        for w,h in [(1440,900),(1440,700),(1440,600),(1440,500),(1440,450),
                    (800,500),(720,450),(641,800),(640,800),(560,800),(480,800)]:
            p.set_viewport_size({"width":w,"height":h}); p.wait_for_timeout(420)
            for btn,label in [("#modelSelectorBtn","model"),("#composerMoreBtn","more")]:
                p.locator(btn).click(); p.wait_for_timeout(550)
                st(p,f"{w}x{h} {label}-open")
                if h<=500: shot(p,f"{label}-{w}x{h}")
                p.keyboard.press("Escape"); p.wait_for_timeout(350)
                st(p,f"{w}x{h} {label}-esc")
        # resize while open
        p.set_viewport_size({"width":1440,"height":900}); p.wait_for_timeout(450)
        p.locator("#modelSelectorBtn").click(); p.wait_for_timeout(500)
        p.set_viewport_size({"width":1440,"height":480}); p.wait_for_timeout(600)
        st(p,"model-open-resize480"); shot(p,"model-resize480")
        p.keyboard.press("Escape"); p.wait_for_timeout(300)
        p.set_viewport_size({"width":1440,"height":900}); p.wait_for_timeout(450)
        p.locator("#composerMoreBtn").click(); p.wait_for_timeout(500)
        st(p,"more-open-900")
        p.set_viewport_size({"width":1440,"height":480}); p.wait_for_timeout(600)
        st(p,"more-open-resize480"); shot(p,"more-resize480")
        p.keyboard.press("Escape"); p.wait_for_timeout(300)
        # opening one closes the other (real visibility)
        p.set_viewport_size({"width":1440,"height":900}); p.wait_for_timeout(450)
        p.locator("#modelSelectorBtn").click(); p.wait_for_timeout(450)
        p.locator("#composerMoreBtn").click(); p.wait_for_timeout(450)
        st(p,"model-then-more")
        p.locator("#modelSelectorBtn").click(); p.wait_for_timeout(450)
        st(p,"more-then-model")
        p.keyboard.press("Escape"); p.wait_for_timeout(300)
        # sources + format geometry short window
        p.set_viewport_size({"width":1280,"height":500}); p.wait_for_timeout(450)
        for btn,label in [("#sourcesBtn","sources")]:
            p.locator(btn).click(); p.wait_for_timeout(700); st(p,f"1280x500 {label}")
            shot(p,"sources-500"); p.keyboard.press("Escape"); p.wait_for_timeout(300)
        fb=p.evaluate("""()=>{const b=[...document.querySelectorAll('#composer button')]
          .find(x=>(x.getAttribute('aria-label')||x.innerText||'').includes('Format'));
          return b?b.id||b.className:null}""")
        print("format btn",fb)
        p.locator("#composer .pill-control").first.click(); p.wait_for_timeout(600)
        st(p,"1280x500 format"); shot(p,"format-500")
        p.keyboard.press("Escape"); p.wait_for_timeout(300)
        # slash short window
        p.locator("#messageInput").click(); p.keyboard.type("/"); p.wait_for_timeout(600)
        st(p,"1280x500 slash"); shot(p,"slash-500")
        p.keyboard.press("Escape"); p.locator("#messageInput").fill("")
        # drag state detail
        p.set_viewport_size({"width":1440,"height":900}); p.wait_for_timeout(450)
        print("drag before", p.evaluate("""()=>{const c=document.querySelector('#composer');
          const s=getComputedStyle(c);return {cls:c.className,border:s.borderColor,bg:s.backgroundColor}}"""))
        p.evaluate("""()=>{const dt=new DataTransfer();
         dt.items.add(new File(['x'],'a.txt',{type:'text/plain'}));
         for(const t of ['dragenter','dragover'])
          document.querySelector('#composer').dispatchEvent(new DragEvent(t,{bubbles:true,dataTransfer:dt}));}""")
        p.wait_for_timeout(500)
        print("drag over", p.evaluate("""()=>{const c=document.querySelector('#composer');
          const s=getComputedStyle(c);
          return {cls:c.className,border:s.borderColor,bg:s.backgroundColor,outline:s.outline,
           overlays:[...document.querySelectorAll('[class*=drag],[class*=drop]')]
            .map(e=>({cls:e.className.toString().slice(0,40),
             vis:getComputedStyle(e).display+'/'+getComputedStyle(e).visibility,
             text:(e.innerText||'').trim().slice(0,40)}))}}"""))
        shot(p,"drag-over2")
        p.evaluate("""()=>{const dt=new DataTransfer();
         document.dispatchEvent(new DragEvent('dragleave',{bubbles:true,dataTransfer:dt}));
         document.querySelector('#composer').dispatchEvent(new DragEvent('dragleave',{bubbles:true,dataTransfer:dt}));}""")
        p.wait_for_timeout(400)
        print("drag after", p.evaluate("()=>document.querySelector('#composer').className"))
        # thinking geometry
        print("thinking", p.evaluate("""()=>[...document.querySelectorAll('.thinking-block,.thinking-summary,[class*=thinking]')]
          .slice(0,6).map(e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);
           return {cls:e.className.toString().slice(0,40),x:Math.round(r.x),y:Math.round(r.y),
            w:Math.round(r.width),h:Math.round(r.height),font:s.fontSize,
            text:(e.innerText||'').trim().replace(/\\s+/g,' ').slice(0,50)}})"""))
        print("pageerrors",errs); c.close()
        c,p,errs=ctx(390,844,has_touch=True,is_mobile=True)
        p.wait_for_timeout(1000); st(p,"phone390")
        p.locator("#composerMoreBtn").click(); p.wait_for_timeout(600)
        st(p,"phone390 more-open"); shot(p,"phone-more2")
        p.keyboard.press("Escape"); p.wait_for_timeout(300); st(p,"phone390 more-esc")
        print("phone errors",errs); c.close(); browser.close()

if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
