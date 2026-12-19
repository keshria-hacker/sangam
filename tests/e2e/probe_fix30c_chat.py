"""FIX30-A probe C: phone widths, chip focus during upload, short window."""
from __future__ import annotations
import json, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import shot, wait_done
from probe_fix29_chat import act
from probe_fix30_chat import geo, SHOTS
from playwright.sync_api import sync_playwright

CTRL="""()=>{const q=s=>document.querySelector(s);
 const b=el=>{if(!el||!el.checkVisibility())return null;const r=el.getBoundingClientRect();
  return [Math.round(r.x),Math.round(r.y),Math.round(r.width),Math.round(r.height)]};
 return {vw:innerWidth,ov:document.documentElement.scrollWidth-innerWidth,comp:b(q('#composer')),
  model:b(q('#modelSelector')),attach:b(q('#attachBtn')),src:b(q('#sourcesBtn')),
  more:b(q('#composerMoreBtn')),fmt:b(q('[data-format-toggle]')),send:b(q('#sendBtn')),
  input:b(q('#messageInput'))};}"""

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix30c","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w,h,**kw):
            c=browser.new_context(viewport={"width":w,"height":h},service_workers="block",**kw)
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p=c.new_page(); errs=[]; p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            f26.login(p,furl,user="fix30c"); return c,p,errs
        for w in [430,412,390,360]:
            c,p,errs=ctx(w,844,has_touch=True,is_mobile=True)
            print(f"phone{w}",p.evaluate(CTRL)); shot(p,f"phone{w}")
            print(" errs",errs); c.close()
        c,p,errs=ctx(1440,900)
        # chip focus during upload re-renders
        tmp=Path(tempfile.mkdtemp()); files=[]
        for name in ["one.txt","two.txt","three.txt","four.txt"]:
            fp=tmp/name; fp.write_bytes(b"hello world "*200); files.append(str(fp))
        p.locator("input[type=file]").first.set_input_files(files)
        p.wait_for_timeout(120)
        rm=p.locator("#fileChips button[aria-label^='Remove']")
        print("removes early",rm.count())
        if rm.count():
            rm.nth(min(1,rm.count()-1)).focus(); act(p,"chip-focus-early")
            for t in [300,700,1500,3000]:
                p.wait_for_timeout(t); act(p,f"chip-focus+{t}")
                print(" chips",p.evaluate("()=>[...document.querySelectorAll('#fileChips .file-chip')].map(c=>c.innerText.replace(/\\s+/g,' ').slice(0,40))"))
        # short window with followups + chips + multiline
        p.locator("#messageInput").click(); p.keyboard.type("hello short window test")
        p.keyboard.press("Enter"); wait_done(p); p.wait_for_timeout(900)
        p.set_viewport_size({"width":1440,"height":500}); p.wait_for_timeout(500)
        geo(p,"short500"); shot(p,"short500")
        p.locator("#messageInput").fill("\n".join(f"line {i}" for i in range(12)))
        p.wait_for_timeout(500); geo(p,"short500-multiline"); shot(p,"short500-multi")
        print("chat visible",p.evaluate("""()=>{const s=document.querySelector('#chatScroll');
         const c=document.querySelector('#composer').getBoundingClientRect();
         return {scrollH:s.clientHeight,compY:Math.round(c.y),compH:Math.round(c.height),vh:innerHeight}}"""))
        p.set_viewport_size({"width":1440,"height":900}); p.wait_for_timeout(400)
        p.locator("#messageInput").fill("")
        # assistant inline code / link / heading long tokens (CSS geometry)
        p.evaluate("""()=>{const m=document.querySelector('.msg.assistant');if(!m)return;
         const c=m.cloneNode(true);const a=c.querySelector('.assistant-response');
         a.innerHTML=`<h2>${'Headingword'.repeat(10)}</h2>
          <p>Use <code>${'someVeryLongFunctionName'.repeat(6)}()</code> now.</p>
          <p><a href="#">https://example.com/${'pathsegment/'.repeat(12)}</a></p>
          <p>${'word '.repeat(10)}<strong>${'boldword'.repeat(20)}</strong></p>`;
         m.parentNode.appendChild(c);}""")
        p.wait_for_timeout(500)
        print("rich2 overflow",json.dumps(p.evaluate("""()=>{const ms=[...document.querySelectorAll('.msg.assistant')];
         const m=ms.at(-1),mr=m.getBoundingClientRect();
         return [...m.querySelectorAll('*')].map(el=>{const r=el.getBoundingClientRect();
          return {tag:el.tagName,cls:(el.className||'').toString().slice(0,30),
           w:Math.round(r.width),right:Math.round(r.right),sw:el.scrollWidth,cw:el.clientWidth}})
          .filter(o=>o.right>mr.right+1||o.sw>o.cw+1).slice(0,14);}""")))
        shot(p,"rich2")
        print("pageerrors",errs); c.close(); browser.close()

if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
