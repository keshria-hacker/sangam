"""FIX31-A probe: CLS, token/meta shift, menus short/narrow, focus rings,
slash menu, drag-over, edit/version, dark, RTL. Shots /tmp/s31a."""
from __future__ import annotations
import json, os, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import shot, wait_done
from probe_fix29_chat import act
from probe_fix30_chat import geo
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F31_SHOTS", "/tmp/s31a")); SHOTS.mkdir(parents=True, exist_ok=True)

CLS = "() => ({cls:Math.round((window.__cls||0)*1000)/1000, n:window.__clsN||0})"
RESET_CLS = "() => {window.__cls=0; window.__clsN=0;}"
SENDPOS = """() => {const q=s=>document.querySelector(s);
 const b=el=>{if(!el||!el.checkVisibility())return null;const r=el.getBoundingClientRect();
  return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
   right:Math.round(r.right),text:(el.innerText||'').trim().slice(0,40)}};
 return {composer:b(q('#composer')),send:b(q('#sendBtn')),token:b(q('#tokenCounter')),
  meta:b(q('#composer .composer-meta')),input:b(q('#messageInput')),
  controls:[...document.querySelectorAll('#composer .composer-controls > *')]
   .filter(e=>e.checkVisibility()).map(e=>({id:e.id||e.className.toString().slice(0,24),...b(e)})),
  cls:Math.round((window.__cls||0)*1000)/1000};}"""
MENUS = """() => {const qa=s=>[...document.querySelectorAll(s)];
 const vis=el=>{try{return el.checkVisibility()}catch(e){return false}};
 return qa('[role=menu],[role=listbox],[class*=dropdown],[class*=menu],[class*=popup],[class*=popover]')
  .filter(vis).map(el=>{const r=el.getBoundingClientRect();
   return {id:el.id,cls:el.className.toString().slice(0,50),x:Math.round(r.x),y:Math.round(r.y),
    w:Math.round(r.width),h:Math.round(r.height),right:Math.round(r.right),bottom:Math.round(r.bottom),
    offL:r.x<0,offT:r.y<0,offR:r.right>innerWidth,offB:r.bottom>innerHeight,
    sw:el.scrollWidth,cw:el.clientWidth,sh:el.scrollHeight,ch:el.clientHeight,
    rows:el.querySelectorAll('button,[role=menuitem],[role=option]').length,
    text:(el.innerText||'').trim().replace(/\\s+/g,' ').slice(0,80)}});}"""

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix31a","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w,h,**kw):
            c=browser.new_context(viewport={"width":w,"height":h},service_workers="block",**kw)
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            c.add_init_script(base.CLS_INIT)
            p=c.new_page(); errs=[]; p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            f26.login(p,furl,user="fix31a"); return c,p,errs
        c,p,errs=ctx(1440,900)
        p.wait_for_timeout(1500)
        print("load CLS", p.evaluate(CLS)); print("empty", json.dumps(p.evaluate(SENDPOS)))
        shot(p,"empty1440")
        # typing: token counter appearance / digit growth moving Send?
        p.evaluate(RESET_CLS)
        p.locator("#messageInput").click()
        for label,txt in [("1char","h"),("short","ello there friend"),
                          ("long"," word"*120),("huge"," more words here"*400)]:
            p.keyboard.type(txt); p.wait_for_timeout(500)
            print(f"typed-{label}", json.dumps(p.evaluate(SENDPOS)))
        print("typing CLS", p.evaluate(CLS))
        p.locator("#messageInput").fill(""); p.wait_for_timeout(400)
        print("cleared", json.dumps(p.evaluate(SENDPOS)))
        # send + stream CLS, followups landing
        p.evaluate(RESET_CLS)
        p.locator("#messageInput").click()
        p.keyboard.type("Explain photosynthesis in detail with steps")
        p.keyboard.press("Enter")
        for t in [300,700,1500,3000]:
            p.wait_for_timeout(t); print(f"stream+{t} CLS", p.evaluate(CLS),
                "stop", p.evaluate("""()=>{const s=document.querySelector('#stopBtn');
                 const sd=document.querySelector('#sendBtn');
                 const b=e=>e&&e.checkVisibility()?{x:Math.round(e.getBoundingClientRect().x),
                  y:Math.round(e.getBoundingClientRect().y),w:Math.round(e.getBoundingClientRect().width),
                  h:Math.round(e.getBoundingClientRect().height)}:null;
                 return {stop:b(s),send:b(sd)}}"""))
        wait_done(p); p.wait_for_timeout(2500)
        print("after-reply CLS", p.evaluate(CLS)); geo(p,"after-reply"); shot(p,"after-reply")
        # hover message: meta time expansion shift
        p.evaluate(RESET_CLS)
        msg=p.locator(".msg.assistant").last
        if msg.count():
            msg.hover(); p.wait_for_timeout(800)
            print("hover CLS", p.evaluate(CLS))
            print("msg meta", p.evaluate("""()=>{const m=document.querySelector('.msg.assistant:last-of-type')||document.querySelector('.msg.assistant');
             return [...m.querySelectorAll('*')].filter(e=>e.checkVisibility()&&e.children.length===0)
              .slice(0,14).map(e=>({cls:e.className.toString().slice(0,30),
               w:Math.round(e.getBoundingClientRect().width),h:Math.round(e.getBoundingClientRect().height),
               text:(e.innerText||'').trim().slice(0,30)}))}"""))
            shot(p,"hover-msg")
            p.mouse.move(20,20); p.wait_for_timeout(600)
            print("unhover CLS", p.evaluate(CLS))
        # menus at sizes: model, more, attach(?), message more
        for w,h in [(1440,900),(1024,600),(800,500),(720,450),(640,800),(480,800)]:
            p.set_viewport_size({"width":w,"height":h}); p.wait_for_timeout(450)
            for btn,label in [("#modelSelectorBtn","model"),("#composerMoreBtn","more"),
                              ("#attachBtn","attach"),("#sourcesBtn","sources")]:
                loc=p.locator(btn)
                if not loc.count() or not loc.is_visible():
                    print(f"{w}x{h} {label} btn not visible"); continue
                loc.click(); p.wait_for_timeout(600)
                print(f"{w}x{h} {label}", json.dumps(p.evaluate(MENUS)))
                if label=="more": shot(p,f"more-{w}x{h}")
                p.keyboard.press("Escape"); p.wait_for_timeout(300)
            print(f"{w}x{h} overflow", p.evaluate("()=>document.documentElement.scrollWidth-innerWidth"))
        p.set_viewport_size({"width":1440,"height":900}); p.wait_for_timeout(500)
        # slash menu
        p.locator("#messageInput").click(); p.keyboard.type("/")
        p.wait_for_timeout(700); print("slash", json.dumps(p.evaluate(MENUS))); shot(p,"slash")
        p.keyboard.type("he"); p.wait_for_timeout(500)
        print("slash-he", json.dumps(p.evaluate(MENUS)))
        for k in ["ArrowDown","ArrowDown","ArrowUp","Escape"]:
            p.keyboard.press(k); p.wait_for_timeout(300); act(p,f"slash-{k}")
        print("slash after esc value", p.locator("#messageInput").input_value())
        p.locator("#messageInput").fill("")
        # @ mention
        p.locator("#messageInput").click(); p.keyboard.type("@")
        p.wait_for_timeout(600); print("at", json.dumps(p.evaluate(MENUS))); shot(p,"at")
        p.keyboard.press("Escape"); p.locator("#messageInput").fill("")
        # drag-over state
        p.evaluate("""()=>{const dt=new DataTransfer();
         dt.items.add(new File(['x'],'a.txt',{type:'text/plain'}));
         for(const t of ['dragenter','dragover'])
          document.querySelector('#composer').dispatchEvent(
           new DragEvent(t,{bubbles:true,dataTransfer:dt}));}""")
        p.wait_for_timeout(500); geo(p,"drag-over"); shot(p,"drag-over")
        print("drag menus/overlay", json.dumps(p.evaluate(MENUS)))
        p.evaluate("""()=>{const dt=new DataTransfer();
         document.querySelector('#composer').dispatchEvent(
          new DragEvent('dragleave',{bubbles:true,dataTransfer:dt}));}""")
        p.wait_for_timeout(400); geo(p,"drag-leave")
        # focus ring clipping: tab from textarea backwards/forwards, computed outline
        p.locator("#messageInput").focus()
        for i in range(8):
            p.keyboard.press("Tab"); p.wait_for_timeout(220)
            print(f"tab{i}", p.evaluate("""()=>{const e=document.activeElement;
             if(!e)return null;const s=getComputedStyle(e),r=e.getBoundingClientRect();
             let clip=null,par=e.parentElement;
             while(par){const ps=getComputedStyle(par);
              if(ps.overflow!=='visible'||ps.overflowX!=='visible'||ps.overflowY!=='visible'){
               const pr=par.getBoundingClientRect();
               clip={cls:par.className.toString().slice(0,30),ox:ps.overflowX,oy:ps.overflowY,
                dx:Math.round(r.x-pr.x),dy:Math.round(r.y-pr.y),
                dr:Math.round(pr.right-r.right),db:Math.round(pr.bottom-r.bottom)};break;}
              par=par.parentElement;}
             return {id:e.id||e.className.toString().slice(0,30),
              label:e.getAttribute('aria-label'),outline:s.outlineWidth+' '+s.outlineStyle+' '+s.outlineOffset,
              shadow:s.boxShadow.slice(0,60),w:Math.round(r.width),h:Math.round(r.height),clip}}"""))
        # message More menu position (last assistant)
        mm=p.locator(".msg.assistant .msg-actions button[aria-label*='More'], .msg.assistant .msg-actions button[title*='More']")
        print("msg more btns", mm.count())
        if mm.count():
            mm.last.scroll_into_view_if_needed(); mm.last.click(); p.wait_for_timeout(600)
            print("msg-more menu", json.dumps(p.evaluate(MENUS))); shot(p,"msg-more")
            p.keyboard.press("Escape"); p.wait_for_timeout(300); act(p,"msg-more-esc")
        # edit user message geometry
        p.evaluate("()=>{const s=document.querySelector('#chatScroll'); if(s)s.scrollTop=s.scrollHeight;}")
        ed=p.locator(".msg.user .msg-actions button[aria-label*='Edit'], .msg.user .msg-actions button[title*='Edit']")
        print("edit btns", ed.count())
        if ed.count():
            ed.last.hover(); p.wait_for_timeout(300); ed.last.click(); p.wait_for_timeout(600)
            geo(p,"editing"); shot(p,"editing")
            print("edit area", p.evaluate("""()=>{const t=document.querySelector('.msg-edit-textarea');
             if(!t)return null;const r=t.getBoundingClientRect();
             return {x:Math.round(r.x),w:Math.round(r.width),h:Math.round(r.height),
              font:getComputedStyle(t).fontSize,active:document.activeElement===t,
              btns:[...document.querySelectorAll('.msg-edit-actions button')].map(b=>{
               const br=b.getBoundingClientRect();
               return {t:b.innerText.trim(),w:Math.round(br.width),h:Math.round(br.height)}})}}"""))
            p.keyboard.press("Escape"); p.wait_for_timeout(400); act(p,"edit-esc")
        # RTL + emoji + combining message
        p.locator("#messageInput").click()
        p.keyboard.type("مرحبا بالعالم هذا نص عربي طويل للاختبار مع كلمات كثيرة جدا هنا والآن 👨‍👩‍👧‍👦🇮🇳 ééé")
        p.keyboard.press("Enter"); wait_done(p); p.wait_for_timeout(1200)
        geo(p,"rtl-emoji"); shot(p,"rtl")
        # dark theme composer
        p.evaluate("()=>{document.documentElement.dataset.theme='dark';document.body.dataset.theme='dark';}")
        p.wait_for_timeout(600); print("dark", json.dumps(p.evaluate(SENDPOS))); shot(p,"dark")
        p.evaluate("()=>{document.documentElement.dataset.theme='light';document.body.dataset.theme='light';}")
        print("pageerrors",errs); c.close()
        # phone guard + menus + slash
        c,p,errs=ctx(390,844,has_touch=True,is_mobile=True)
        p.wait_for_timeout(1200); print("phone390 load CLS", p.evaluate(CLS))
        print("phone390", json.dumps(p.evaluate(SENDPOS))); shot(p,"phone390")
        for btn,label in [("#modelSelectorBtn","model"),("#composerMoreBtn","more")]:
            loc=p.locator(btn)
            if loc.count() and loc.is_visible():
                loc.click(); p.wait_for_timeout(600)
                print(f"phone {label}", json.dumps(p.evaluate(MENUS))); shot(p,f"phone-{label}")
                p.keyboard.press("Escape"); p.wait_for_timeout(300)
        p.locator("#messageInput").click(); p.keyboard.type("/")
        p.wait_for_timeout(600); print("phone slash", json.dumps(p.evaluate(MENUS))); shot(p,"phone-slash")
        print("phone errors",errs); c.close(); browser.close()

if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
