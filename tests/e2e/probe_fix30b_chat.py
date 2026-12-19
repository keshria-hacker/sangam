"""FIX30-A probe B: verify candidates. Internal shots /tmp/s30a."""
from __future__ import annotations
import json, os, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import shot, wait_done
from probe_fix29_chat import act, SHOTS as _s
from probe_fix30_chat import geo, SHOTS
from playwright.sync_api import sync_playwright

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix30b","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w,h,**kw):
            c=browser.new_context(viewport={"width":w,"height":h},service_workers="block",**kw)
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p=c.new_page(); errs=[]; p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            f26.login(p,furl,user="fix30b"); return c,p,errs
        c,p,errs=ctx(1440,900)
        # send-state via real keyboard
        st="""()=>{const s=document.querySelector('#sendBtn'),t=document.querySelector('#messageInput');
         return {val:JSON.stringify(t.value),empty:s.dataset.empty,label:s.getAttribute('aria-label'),
          dis:s.disabled,cls:s.className};}"""
        print("send initial",p.evaluate(st))
        p.locator("#messageInput").click(); p.keyboard.type("   "); p.wait_for_timeout(400)
        print("send spaces typed",p.evaluate(st))
        p.keyboard.press("Enter"); p.wait_for_timeout(800)
        print("after enter spaces",p.evaluate(st),"msgs",p.locator(".msg").count())
        p.keyboard.press("Control+a"); p.keyboard.press("Backspace"); p.wait_for_timeout(400)
        print("send cleared",p.evaluate(st))
        p.keyboard.type("hi"); p.wait_for_timeout(300); print("send hi",p.evaluate(st))
        p.keyboard.press("Backspace"); p.keyboard.press("Backspace"); p.wait_for_timeout(400)
        print("send backspaced empty",p.evaluate(st))
        # long word message, assistant overflow child hunt
        p.keyboard.type("check "+"x"*180+" end"); p.keyboard.press("Enter")
        wait_done(p); p.wait_for_timeout(1200)
        print("assistant html",p.evaluate("""()=>{const m=document.querySelector('.msg.assistant');
         return m?m.innerHTML.slice(0,1500):null}"""))
        print("overflow kids",json.dumps(p.evaluate("""()=>{const m=document.querySelector('.msg.assistant');
         if(!m)return null; const mr=m.getBoundingClientRect();
         return [...m.querySelectorAll('*')].map(el=>{const r=el.getBoundingClientRect();
          return {tag:el.tagName,cls:(el.className||'').toString().slice(0,40),
           x:Math.round(r.x),w:Math.round(r.width),right:Math.round(r.right),
           sw:el.scrollWidth,cw:el.clientWidth,
           ox:getComputedStyle(el).overflowX,wrap:getComputedStyle(el).overflowWrap,
           text:(el.innerText||'').slice(0,40)}})
          .filter(o=>o.right>mr.right+1||o.sw>o.cw+1).slice(0,20);}""")))
        print("chatScroll",p.evaluate("""()=>{const s=document.querySelector('#chatScroll');
         return {sw:s.scrollWidth,cw:s.clientWidth,ox:getComputedStyle(s).overflowX,
          scrollLeft:s.scrollLeft}}"""))
        geo(p,"sent1440"); shot(p,"sent1440")
        # follow strip box + scrollability
        print("follow wrap",p.evaluate("""()=>{const w=document.querySelector('.chat-followups');
         if(!w)return null;const r=w.getBoundingClientRect(),st=getComputedStyle(w);
         const comp=document.querySelector('#composer').getBoundingClientRect();
         return {x:Math.round(r.x),w:Math.round(r.width),right:Math.round(r.right),
          compX:Math.round(comp.x),compRight:Math.round(comp.right),
          sw:w.scrollWidth,cw:w.clientWidth,ox:st.overflowX,wrap:st.flexWrap,
          mask:(st.maskImage||'').slice(0,60)}}"""))
        for w in [1100,1024,900,720,660,640,620,600,560,520,500,480,460,440,420]:
            p.set_viewport_size({"width":w,"height":900}); p.wait_for_timeout(380)
            print(f"w{w}",p.evaluate("""()=>{const q=s=>document.querySelector(s);
             const b=el=>{if(!el||!el.checkVisibility())return null;const r=el.getBoundingClientRect();
              return [Math.round(r.x),Math.round(r.y),Math.round(r.width),Math.round(r.height)]};
             const fw=q('.chat-followups');
             return {ov:document.documentElement.scrollWidth-innerWidth,comp:b(q('#composer')),
              model:b(q('#modelSelector')),attach:b(q('#attachBtn')),src:b(q('#sourcesBtn')),
              more:b(q('#composerMoreBtn')),fmt:b(q('[data-format-toggle]')),send:b(q('#sendBtn')),
              input:b(q('#messageInput')),follow:fw?{box:b(fw),sw:fw.scrollWidth,cw:fw.clientWidth}:null,
              chips:[...document.querySelectorAll('.chat-followup-chip')].map(b)};}"""))
        p.set_viewport_size({"width":1440,"height":900}); p.wait_for_timeout(400)
        # scroll button via wheel up after long history: send 3 more
        for i in range(3):
            p.locator("#messageInput").click(); p.keyboard.type(f"story number {i} please tell more")
            p.keyboard.press("Enter"); wait_done(p); p.wait_for_timeout(700)
        p.mouse.move(900,400); p.mouse.wheel(0,-3000); p.wait_for_timeout(900)
        geo(p,"wheel-up"); shot(p,"wheel-up")
        print("scrollbtn",p.evaluate("""()=>{const b=document.querySelector('#scrollBottomBtn');
         if(!b)return null;const r=b.getBoundingClientRect();
         return {vis:b.checkVisibility(),x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),
          h:Math.round(r.height),label:b.getAttribute('aria-label'),cls:b.className}}"""))
        sb=p.locator("#scrollBottomBtn")
        if sb.count() and sb.is_visible():
            sb.focus(); act(p,"scrollbtn-focus")
            p.keyboard.press("Enter"); p.wait_for_timeout(1000); act(p,"scrollbtn-after-enter")
        # chips: upload focus retention + vanishing + toast
        tmp=Path(tempfile.mkdtemp()); files=[]
        for name in ["notes.txt","data.csv","slides.pptx","report.pdf","x.txt","y.txt"]:
            fp=tmp/name; fp.write_bytes(b"hello world "*50); files.append(str(fp))
        p.locator("input[type=file]").first.set_input_files(files)
        for t in [150,400,900,1800,3500]:
            p.wait_for_timeout(t)
            print(f"chips@{t}",p.evaluate("""()=>({chips:[...document.querySelectorAll('#fileChips .file-chip')]
             .map(c=>c.innerText.replace(/\\s+/g,' ').slice(0,50)),
             toasts:[...document.querySelectorAll('.toast')].map(x=>x.innerText.slice(0,90)),
             active:document.activeElement?.tagName})"""))
        geo(p,"chips-done"); shot(p,"chips-done")
        btns=p.locator("#fileChips .file-chip-remove, #fileChips button")
        print("chip btn labels",p.evaluate("""()=>[...document.querySelectorAll('#fileChips button')]
         .map(b=>b.getAttribute('aria-label')||b.innerText)"""))
        # focus remove, wait for any re-render, arrows
        rm=p.locator("#fileChips button[aria-label^='Remove']")
        if rm.count():
            rm.first.focus(); act(p,"remove-focus")
            for k in ["ArrowRight","ArrowLeft","End","Home"]:
                p.keyboard.press(k); p.wait_for_timeout(250); act(p,f"remove-{k}")
            # remove via keyboard, where does focus go?
            rm.first.focus(); p.keyboard.press("Enter"); p.wait_for_timeout(700)
            act(p,"after-remove-enter")
            print("chips after remove",p.locator("#fileChips .file-chip").count())
        print("pageerrors",errs); c.close(); browser.close()

if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
