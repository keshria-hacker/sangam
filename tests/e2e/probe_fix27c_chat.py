"""FIX27-A probe3: confirm candidates with exact numbers."""
from __future__ import annotations
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import dump, shot, wait_done
from playwright.sync_api import sync_playwright
SHOTS = Path("/tmp/s27a")

GEO2 = r"""() => {
 const q=s=>document.querySelector(s), qa=s=>[...document.querySelectorAll(s)];
 const box=el=>{if(!el)return null;const r=el.getBoundingClientRect(),s=getComputedStyle(el);
  return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
   bottom:Math.round(r.bottom),right:Math.round(r.right),z:s.zIndex,mask:s.maskImage.slice(0,40),
   scrollH:el.scrollHeight,clientH:el.clientHeight,scrollTop:el.scrollTop,
   cls:(el.className||'').toString().slice(0,40)};};
 const menus=qa('.msg-more-menu:not(.hidden)');
 return {vw:innerWidth,vh:innerHeight,
  composer:box(q('#composer')), composerWrap:box(q('.composer-wrap')),
  menus:menus.map(m=>({...box(m),
    items:[...m.querySelectorAll('button')].filter(b=>b.checkVisibility())
      .map(b=>{const r=b.getBoundingClientRect();
        return {t:(b.innerText||b.getAttribute('aria-label')||'').trim().slice(0,30),
         y:Math.round(r.y),h:Math.round(r.height),bottom:Math.round(r.bottom)};})})),
  active:document.activeElement?.id||(document.activeElement?.className||'').toString().slice(0,40),
  inputVal:(q('#messageInput')?.value||'').slice(0,40),
  token:box(q('#tokenCounter')), tokenText:q('#tokenCounter')?.textContent,
  tokenHidden:q('#tokenCounter')?.hidden,
  tables:qa('.msg table').map(t=>({...box(t),sw:t.scrollWidth,
    pCls:(t.parentElement.className||'').toString().slice(0,30),
    pOverflow:getComputedStyle(t.parentElement).overflowX,pBox:box(t.parentElement)})),
  pres:qa('.msg pre').map(t=>({...box(t),sw:t.scrollWidth,overflowX:getComputedStyle(t).overflowX})),
  codeHeads:qa('.msg .code-header').map(box),
  headings:qa('.msg h1,.msg h2,.msg h3').map(h=>({tag:h.tagName,
    font:getComputedStyle(h).fontSize,...box(h)})),
  editArea:box(q('.msg-edit-textarea')),
  slashMenu:box(q('.slash-menu:not(.hidden),.trigger-menu:not(.hidden)')),
  slashText:q('.slash-menu:not(.hidden),.trigger-menu:not(.hidden)')?.innerText?.slice(0,120),
  scrollBtn:box(q('#scrollBottomBtn')),
  msgs:qa('.msg').length,
 };}"""
def g(p,label):
    print(f"\n==G {label}"); print(json.dumps(p.evaluate(GEO2)))

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix27c","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page(); errs=[]; p.on("pageerror",lambda e:errs.append(str(e)[:140]))
        f26.login(p,furl,user="fix27c")
        # whitespace token
        p.locator("#messageInput").click(); p.keyboard.type("   "); p.wait_for_timeout(500)
        g(p,"whitespace")
        p.locator("#messageInput").fill("")
        # slash/@/: no results
        for txt in ["/zzzzqq","@zzzzqq",":zzzzqq","$zzzzqq"]:
            p.locator("#messageInput").click(); p.keyboard.type(txt); p.wait_for_timeout(900)
            g(p,f"noresults {txt}")
            p.keyboard.press("Escape"); p.wait_for_timeout(250)
            p.locator("#messageInput").fill(""); p.wait_for_timeout(250)
        # rich via fill (newlines preserved), mock echoes first 200 chars
        rich="# Head\n\n| A | B | C |\n|---|---|---|\n| aaaa | bbbb | cccc |\n\n```python\nx = 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'\n```"
        print("rich len",len(rich))
        p.locator("#messageInput").fill(rich); p.wait_for_timeout(400)
        p.keyboard.press("Enter"); wait_done(p); g(p,"rich-fill"); shot(p,"richfill")
        # wide table
        wide="| "+" | ".join(f"Col{i}" for i in range(10))+" |\n|"+"---|"*10+"\n| "+" | ".join("valuevalue" for _ in range(10))+" |"
        print("wide len",len(wide))
        p.locator("#messageInput").fill(wide); p.keyboard.press("Enter"); wait_done(p)
        g(p,"wide-table"); shot(p,"widetable")
        # user More menu geometry (last user msg, near composer)
        um=p.locator(".msg.user").last; um.hover(); p.wait_for_timeout(400)
        mb=um.locator("button[aria-label*='ore']"); mb.first.click(); p.wait_for_timeout(900)
        g(p,"user-more-menu"); shot(p,"usermenu")
        p.keyboard.press("Escape"); p.wait_for_timeout(400)
        # assistant More menu + scroll to bottom of menu
        am=p.locator(".msg.assistant").last; am.hover(); p.wait_for_timeout(400)
        mb2=am.locator("button[aria-label*='ore']"); mb2.first.click(); p.wait_for_timeout(900)
        g(p,"assistant-more-menu"); shot(p,"asstmenu")
        p.evaluate("""()=>{const m=document.querySelector('.msg-more-menu:not(.hidden)');
          if(m)m.scrollTop=m.scrollHeight;}""")
        p.wait_for_timeout(500); g(p,"assistant-menu-scrolled-bottom"); shot(p,"asstmenubot")
        p.keyboard.press("Escape"); p.wait_for_timeout(400)
        # drag outside composer: defaultPrevented?
        print("DRAG",p.evaluate("""()=>{
          const mk=()=>{const dt=new DataTransfer();
            dt.items.add(new File(['x'],'a.txt',{type:'text/plain'}));return dt;};
          const out={};
          for(const [name,el] of [['body',document.body],
              ['chatScroll',document.querySelector('#chatScroll')],
              ['composer',document.querySelector('#composer')]]){
            const ev=new DragEvent('dragover',{bubbles:true,cancelable:true,dataTransfer:mk()});
            el.dispatchEvent(ev); out[name+'OverPrevented']=ev.defaultPrevented;
            const ev2=new DragEvent('drop',{bubbles:true,cancelable:true,dataTransfer:mk()});
            el.dispatchEvent(ev2); out[name+'DropPrevented']=ev2.defaultPrevented;
          }
          out.composerDragAttr=document.querySelector('#composer')?.hasAttribute('data-file-drag');
          return out;}"""))
        p.wait_for_timeout(800); g(p,"after-drops")
        # edit grow
        um=p.locator(".msg.user").last; um.hover(); p.wait_for_timeout(400)
        eb=um.locator("button[aria-label*='dit']")
        if eb.count():
            eb.first.click(); p.wait_for_timeout(600)
            ea=p.locator(".msg-edit-textarea").first
            ea.fill("\n".join(f"edit line {i}" for i in range(20))); p.wait_for_timeout(500)
            g(p,"edit-20lines")
            ea.fill("one line"); p.wait_for_timeout(400); g(p,"edit-1line")
            p.keyboard.press("Escape"); p.wait_for_timeout(400)
        # scroll button focus
        for i in range(4):
            p.locator("#messageInput").fill(f"Filler {i} "+"some words here "*8)
            p.keyboard.press("Enter"); wait_done(p)
        p.evaluate("""()=>{const s=document.querySelector('#chatScroll');
          s.scrollTop=0;s.dispatchEvent(new Event('scroll',{bubbles:true}));}""")
        p.wait_for_timeout(800); g(p,"scrolled-top")
        sb=p.locator("#scrollBottomBtn")
        if sb.count() and sb.first.is_visible():
            sb.first.focus(); p.wait_for_timeout(300); g(p,"scrollbtn-focused")
            p.keyboard.press("Enter"); p.wait_for_timeout(800); g(p,"scrollbtn-entered")
        # regenerate focus
        am=p.locator(".msg.assistant").last; am.hover(); p.wait_for_timeout(400)
        rg=am.locator("button:has-text('Regenerate')")
        if rg.count():
            rg.first.focus(); p.keyboard.press("Enter"); wait_done(p); g(p,"after-regen-focus")
        print("pageerrors",errs); c.close()
        # phone guard
        c=browser.new_context(viewport={"width":390,"height":844},service_workers="block",
                              has_touch=True,is_mobile=True)
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page(); f26.login(p,furl,user="fix27c"); dump(p,"phone390")
        c.close(); browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
