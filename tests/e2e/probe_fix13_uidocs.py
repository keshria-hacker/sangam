"""FIX13-UIDOCS probe: docs/sheets/slides/notes/library placement audit.

Measured: control boxes, heights, left/right edges, row groupings,
duplicate labels, overflow, tiny text, absolute/fixed controls.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix13_uidocs.py
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
from playwright.sync_api import sync_playwright

SHOTS = Path(os.environ.get("DOC_SHOTS", "/tmp/fix13doc")); SHOTS.mkdir(parents=True, exist_ok=True)

MEASURE = r"""() => {
 const vis=el=>{try{const r=el.getBoundingClientRect();
   return el.checkVisibility({checkOpacity:false,checkVisibilityCSS:true})
     && r.width>0 && r.height>0 && !el.closest('[aria-hidden="true"],[inert],.sr-only');}
  catch(e){return false;}};
 const name=el=>(el.getAttribute('aria-label')||el.innerText||el.value||el.placeholder||el.title||'')
   .trim().replace(/\s+/g,' ').slice(0,42);
 const root=document.querySelector('.tool-tab-body:not(.hidden)')||document.body;
 const ctrls=[...root.querySelectorAll('button,input,select,textarea,a[href],[role=tab],[role=menuitem],summary')]
   .filter(vis).map(el=>{const r=el.getBoundingClientRect(),s=getComputedStyle(el);
     return {n:name(el),tag:el.tagName.toLowerCase(),cls:(el.className||'').toString().slice(0,44),
       x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
       right:Math.round(r.right),font:s.fontSize,radius:s.borderRadius,
       pos:s.position,dis:!!el.disabled};});
 const heads=[...root.querySelectorAll('h1,h2,h3,h4')].filter(vis).map(el=>{
   const r=el.getBoundingClientRect(),s=getComputedStyle(el);
   return {n:(el.innerText||'').trim().slice(0,42),x:Math.round(r.x),y:Math.round(r.y),
     w:Math.round(r.width),h:Math.round(r.height),font:s.fontSize,lh:s.lineHeight};});
 const dups={}; for(const c of ctrls){ if(c.n) (dups[c.n]=dups[c.n]||[]).push(c); }
 const dupList=Object.entries(dups).filter(([,v])=>v.length>1)
   .map(([n,v])=>({n,count:v.length,at:v.map(c=>[c.x,c.y,c.w,c.h])}));
 const small=ctrls.filter(c=>c.h<36|| (c.w<36&&c.h<44));
 const tiny=[]; const seen=new Set();
 for(const el of root.querySelectorAll('*')){
   if(!vis(el)) continue;
   const direct=[...el.childNodes].some(n=>n.nodeType===3&&n.textContent.trim().length>1);
   if(!direct) continue;
   const fs=parseFloat(getComputedStyle(el).fontSize);
   if(fs<12){const k=fs+' '+(el.className||'').toString().slice(0,28);
     if(!seen.has(k)){seen.add(k);tiny.push(fs+'px "'+(el.innerText||'').trim().slice(0,30)+'" '+(el.className||'').toString().slice(0,28));}}}
 const lefts=[...new Set(ctrls.map(c=>c.x))].sort((a,b)=>a-b);
 const rights=[...new Set(ctrls.map(c=>c.right))].sort((a,b)=>a-b);
 const heights={}; for(const c of ctrls) heights[c.h]=(heights[c.h]||0)+1;
 const radii={}; for(const c of ctrls) radii[c.radius]=(radii[c.radius]||0)+1;
 return {vw:innerWidth,vh:innerHeight,overflow:document.documentElement.scrollWidth-innerWidth,
   rootCls:root.className,rootBox:(()=>{const r=root.getBoundingClientRect();
     return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height)};})(),
   heads,ctrlN:ctrls.length,ctrls,small,dupList,tiny,lefts,rights,heights,radii,
   floating:ctrls.filter(c=>c.pos==='absolute'||c.pos==='fixed')};
}"""

def show(page, feat, wait=1400):
    page.evaluate(f"async () => {{ const m=await import('/js/features/tabs/tabs.js'); m.showTool({json.dumps(feat)}); }}")
    page.wait_for_timeout(wait)

def report(page, tag):
    m = page.evaluate(MEASURE)
    print(f"\n=== {tag} vw={m['vw']} overflow={m['overflow']} ctrls={m['ctrlN']} root={m['rootBox']}")
    print(" heads", m['heads'][:10])
    print(" heights", m['heights'], "radii", m['radii'])
    print(" lefts", m['lefts'][:24], "rights", m['rights'][-12:])
    print(" small(<36h)", [(c['n'],c['x'],c['y'],c['w'],c['h'],c['cls']) for c in m['small'][:24]])
    print(" dups", m['dupList'][:12])
    print(" tiny", m['tiny'][:12])
    print(" floating", [(c['n'],c['x'],c['y'],c['w'],c['h'],c['pos']) for c in m['floating'][:12]])
    for c in m['ctrls'][:70]:
        print(f"   {c['y']:4d} x={c['x']:4d} r={c['right']:4d} {c['w']:4d}x{c['h']:<3d} {c['font']:>6} {c['n']!r} [{c['cls']}]")
    page.screenshot(path=str(SHOTS / (tag.replace(' ','_').replace('/','-') + ".png")))
    return m

def run(furl, burl):
    base.api(burl, "/api/auth/register", {"username": "fix13doc", "password": "Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w,h,touch=False):
            c=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,service_workers="block")
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            c.add_init_script(base.CLS_INIT); return c
        for w,h,touch in [(1280,900,False),(900,800,False),(390,844,True)]:
            c=ctx(w,h,touch); p=c.new_page(); errs=[]
            p.on("pageerror",lambda e:errs.append(str(e)[:120]))
            base.login_ui(p,furl,"fix13doc"); p.wait_for_timeout(900)
            for feat in ["create.documents","knowledge","knowledge.files","knowledge.projects",
                         "library.skills","library.templates","library.mcp","library.extensions","library.reference"]:
                show(p,feat); report(p,f"{feat} {w}")
            print("errs",errs[:4])
            c.close()
        # Editors: create each blank type at desktop, then narrow
        for w,h in [(1280,900),(700,800)]:
            c=ctx(w,h); p=c.new_page(); errs=[]
            p.on("pageerror",lambda e:errs.append(str(e)[:120]))
            base.login_ui(p,furl,"fix13doc"); p.wait_for_timeout(900)
            for typ in ["doc","sheet","slides"]:
                show(p,"create.documents",1100)
                # back to list if an editor is open
                back=p.locator("#ceBack")
                if back.count() and back.first.is_visible():
                    back.first.click(); p.wait_for_timeout(600)
                p.locator("#createNewBtn").click(); p.wait_for_timeout(500)
                report(p,f"new-menu {w}")
                p.locator(f"[data-newtype='{typ}']").click(); p.wait_for_timeout(1600)
                report(p,f"editor-{typ} {w}")
                if typ=="sheet":
                    p.locator(".sheet-more-tools > summary").click(); p.wait_for_timeout(500)
                    report(p,f"editor-sheet-more-open {w}")
                # type a little so Save enables / word count shows
                ta=p.locator(".create-ed-text, textarea").first
                try:
                    if ta.count() and ta.is_visible():
                        ta.click(); p.keyboard.type("# Hello\nSome calm words here for counting.")
                        p.wait_for_timeout(600); report(p,f"editor-{typ}-typed {w}")
                except Exception as e: print("type err",typ,e)
            print("editor errs",errs[:4])
            c.close()
        browser.close()

if __name__ == "__main__":
    harness.SHOTS = SHOTS; harness.run = run; harness.main()
