"""FIX30-A probe: chat/composer hunt. Internal shots /tmp/s30a."""
from __future__ import annotations
import json, os, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import dump, shot, wait_done
from probe_fix28_chat import g
from probe_fix29_chat import act
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F30_SHOTS", "/tmp/s30a")); SHOTS.mkdir(parents=True, exist_ok=True)

GEO = """() => {const q=s=>document.querySelector(s),qa=s=>[...document.querySelectorAll(s)];
 const vis=el=>{try{return el&&el.checkVisibility()}catch(e){return false}};
 const box=el=>{if(!vis(el))return null;const r=el.getBoundingClientRect(),st=getComputedStyle(el);
  return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
   right:Math.round(r.right),bottom:Math.round(r.bottom),font:st.fontSize,op:st.opacity,
   sw:el.scrollWidth,cw:el.clientWidth,sh:el.scrollHeight,ch:el.clientHeight,
   text:(el.innerText||el.getAttribute('aria-label')||el.placeholder||'').trim().replace(/\\s+/g,' ').slice(0,60),
   cls:(el.className||'').toString().slice(0,40),id:el.id,dis:!!el.disabled};};
 const kids=s=>qa(s).filter(vis).slice(0,24).map(box);
 return {vw:innerWidth,vh:innerHeight,overflow:document.documentElement.scrollWidth-innerWidth,
  bodyOverflow:document.body.scrollWidth-innerWidth,
  composer:box(q('#composer')),input:box(q('#messageInput')),send:box(q('#sendBtn')),
  controls:kids('#composer .composer-controls > *'),
  chips:kids('#fileChips .file-chip'),chipBtns:kids('#fileChips button'),
  msgs:kids('.msg'),contents:kids('.msg .msg-content'),actions:kids('.msg .msg-actions'),
  actionBtns:kids('.msg .msg-actions > button'),pre:kids('.msg pre'),table:kids('.msg table'),
  tableWrap:kids('.msg .table-wrap'),codeHead:kids('.msg .code-header'),
  follow:kids('.chat-followup-chip'),scrollBtn:box(q('#scrollBottomBtn')),
  meta:box(q('#composer .composer-meta')),token:box(q('#tokenCounter')),
  suggest:kids('.suggestion-card,[class*=suggestion] button'),
  chatScroll:box(q('#chatScroll')),active:document.activeElement?.id||document.activeElement?.tagName};}"""
def geo(p,label):
    print(f"\n-- {label}"); print(json.dumps(p.evaluate(GEO)))

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix30a","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w,h,**kw):
            c=browser.new_context(viewport={"width":w,"height":h},service_workers="block",**kw)
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p=c.new_page(); errs=[]; p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            f26.login(p,furl,user="fix30a"); return c,p,errs
        # Width sweep empty + typed
        c,p,errs=ctx(1920,1080)
        for w in [1920,1600,1440,1280,1100,1024,900,800,720,640,560,480]:
            p.set_viewport_size({"width":w,"height":900}); p.wait_for_timeout(450)
            geo(p,f"empty-{w}")
        p.set_viewport_size({"width":1440,"height":900}); p.wait_for_timeout(400)
        shot(p,"empty1440")
        # Long unbroken word + long URL user message
        p.locator("#messageInput").click()
        p.keyboard.type("check "+"x"*180+" and https://example.com/"+"a"*160+"/end please")
        p.keyboard.press("Enter"); wait_done(p); p.wait_for_timeout(1200)
        geo(p,"longword-sent"); shot(p,"longword")
        # Inject assistant-like rich content into a clone for CSS geometry only
        p.evaluate("""()=>{const m=document.querySelector('.msg.assistant')||document.querySelector('.msg');
         if(!m)return; const c=m.cloneNode(true); c.className='msg assistant';
         const body=c.querySelector('.msg-content')||c;
         body.innerHTML=`<p>Intro ${'word '.repeat(30)}</p>
          <div class="code-block"><div class="code-header"><span>python</span><button>Copy</button></div>
          <pre><code>${'very_long_line_of_code_'.repeat(12)}</code></pre></div>
          <div class="table-wrap"><table><thead><tr>${'<th>ColumnHeaderLong</th>'.repeat(8)}</tr></thead>
          <tbody><tr>${'<td>cell content here</td>'.repeat(8)}</tr></tbody></table></div>
          <p>${'y'.repeat(220)}</p>
          <blockquote>${'quoted '.repeat(40)}</blockquote>
          <ul><li>${'item '.repeat(30)}</li></ul>
          <h2>${'Heading '.repeat(12)}</h2>`;
         m.parentNode.appendChild(c);}""")
        p.wait_for_timeout(600); geo(p,"rich-injected"); shot(p,"rich")
        for w in [1024,800,720,560]:
            p.set_viewport_size({"width":w,"height":900}); p.wait_for_timeout(450)
            geo(p,f"rich-{w}"); shot(p,f"rich-{w}")
        p.set_viewport_size({"width":1440,"height":900}); p.wait_for_timeout(400)
        # Scroll up: jump button vs composer/followups
        p.evaluate("()=>{const s=document.querySelector('#chatScroll'); if(s)s.scrollTop=0;}")
        p.wait_for_timeout(700); geo(p,"scrolled-top"); shot(p,"scrolled-top")
        sb=p.locator("#scrollBottomBtn")
        print("scrollBtn visible", sb.is_visible() if sb.count() else None)
        if sb.count() and sb.is_visible():
            sb.focus(); act(p,"scrollbtn-focus")
            p.keyboard.press("Enter"); p.wait_for_timeout(900); act(p,"scrollbtn-enter"); geo(p,"after-jump")
        # Attachments: many, long names
        tmp=Path(tempfile.mkdtemp())
        files=[]
        for i,name in enumerate(["a-very-long-file-name-for-a-quarterly-report-final-version-2026.pdf",
                                  "photo.png","notes.txt","data.csv","slides.pptx","archive.zip",
                                  "another-extremely-long-document-name-that-keeps-going-and-going.docx","x.txt"]):
            fp=tmp/name; fp.write_bytes(b"hello world "*20); files.append(str(fp))
        inp=p.locator("input[type=file]")
        print("file inputs",inp.count(), p.evaluate("()=>[...document.querySelectorAll('input[type=file]')].map(i=>i.id+' accept='+i.accept+' multiple='+i.multiple)"))
        try:
            inp.first.set_input_files(files); p.wait_for_timeout(1500)
            geo(p,"attach-many"); shot(p,"attach-many")
            # chip remove buttons: size, focus, keyboard
            btns=p.locator("#fileChips button")
            print("chip btns",btns.count())
            if btns.count():
                btns.first.focus(); act(p,"chipbtn-focus")
                for k in ["ArrowRight","ArrowRight","End","Home","Tab"]:
                    p.keyboard.press(k); p.wait_for_timeout(250); act(p,f"chip-{k}")
            for w in [800,560]:
                p.set_viewport_size({"width":w,"height":900}); p.wait_for_timeout(450)
                geo(p,f"attach-{w}"); shot(p,f"attach-{w}")
            p.set_viewport_size({"width":1440,"height":900}); p.wait_for_timeout(400)
        except Exception as e: print("attach err",str(e)[:300])
        # Long single-line paste autogrow + token/meta
        p.locator("#messageInput").fill("z"*3000); p.wait_for_timeout(600)
        geo(p,"paste3000"); shot(p,"paste3000")
        p.locator("#messageInput").fill(""); p.wait_for_timeout(400)
        # Send state empty vs typed vs spaces-only
        for label,val in [("empty",""),("spaces","   "),("typed","hi")]:
            p.locator("#messageInput").fill(val); p.wait_for_timeout(350)
            print(label, p.evaluate("""()=>{const s=document.querySelector('#sendBtn');
             return {dis:s.disabled,empty:s.dataset.empty,label:s.getAttribute('aria-label'),
              cls:s.className,op:getComputedStyle(s).opacity,
              mic:(()=>{const m=document.querySelector('#micBtn');return m?{vis:m.checkVisibility(),w:Math.round(m.getBoundingClientRect().width)}:null})()};}"""))
        p.locator("#messageInput").fill("")
        print("pageerrors",errs); c.close()
        c,p,errs=ctx(390,844,has_touch=True,is_mobile=True)
        geo(p,"phone390"); print("phone errors",errs); c.close(); browser.close()

if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
