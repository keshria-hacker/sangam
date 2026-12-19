"""FIX27-A after-probe: verify the seven groups + phone guard."""
from __future__ import annotations
import json, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import dump, shot, wait_done
from probe_fix27c_chat import GEO2, g
from playwright.sync_api import sync_playwright
SHOTS = Path("/tmp/s27a")

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix27d","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page(); errs=[]; p.on("pageerror",lambda e:errs.append(str(e)[:140]))
        f26.login(p,furl,user="fix27d")
        # 1 whitespace token
        p.locator("#messageInput").click(); p.keyboard.type("   "); p.wait_for_timeout(500)
        g(p,"whitespace-after")
        p.locator("#messageInput").fill("hello"); p.wait_for_timeout(500); g(p,"typed-after")
        p.locator("#messageInput").fill("")
        # 2 no-results hints + Enter swallowed + Esc then Enter sends
        for txt in ["/zzzzqq","@zzzzqq",":zzzzqq"]:
            p.locator("#messageInput").click(); p.keyboard.type(txt); p.wait_for_timeout(900)
            g(p,f"hint {txt}"); shot(p,"hint"+txt[0])
            p.keyboard.press("Enter"); p.wait_for_timeout(700); g(p,f"hint-enter {txt}")
            p.keyboard.press("Escape"); p.wait_for_timeout(300); g(p,f"hint-esc {txt}")
            p.locator("#messageInput").fill(""); p.wait_for_timeout(250)
        # rich + messages for menu/edit
        rich="# Head\n\n| A | B | C |\n|---|---|---|\n| aaaa | bbbb | cccc |\n\n```python\nx = 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'\n```"
        p.locator("#messageInput").fill(rich); p.keyboard.press("Enter"); wait_done(p)
        p.locator("#messageInput").fill("second question please")
        p.keyboard.press("Enter"); wait_done(p); g(p,"two-exchanges")
        # 3 user menu placement + fade; assistant menu + scroll bottom fade
        um=p.locator(".msg.user").last; um.hover(); p.wait_for_timeout(400)
        um.locator("button[aria-label*='ore']").first.click(); p.wait_for_timeout(900)
        g(p,"user-menu-after"); shot(p,"usermenu-after")
        p.keyboard.press("Escape"); p.wait_for_timeout(400)
        am=p.locator(".msg.assistant").last; am.hover(); p.wait_for_timeout(400)
        am.locator("button[aria-label*='ore']").first.click(); p.wait_for_timeout(900)
        g(p,"assistant-menu-after"); shot(p,"asstmenu-after")
        p.evaluate("""()=>{const m=document.querySelector('.msg-more-menu:not(.hidden)');
          if(m)m.scrollTop=m.scrollHeight;}""")
        p.wait_for_timeout(500); g(p,"assistant-menu-bottom-after")
        p.keyboard.press("Escape"); p.wait_for_timeout(400)
        # 4 drag guard
        print("DRAG",p.evaluate("""()=>{
          const mk=()=>{const dt=new DataTransfer();
            dt.items.add(new File(['x'],'a.txt',{type:'text/plain'}));return dt;};
          const out={};
          for(const [name,el] of [['body',document.body],
              ['chatScroll',document.querySelector('#chatScroll')],
              ['composer',document.querySelector('#composer')]]){
            const ev=new DragEvent('dragover',{bubbles:true,cancelable:true,dataTransfer:mk()});
            el.dispatchEvent(ev); out[name+'OverPrevented']=ev.defaultPrevented;
          }
          out.dragAttrOverChat=document.querySelector('#composer')?.hasAttribute('data-file-drag');
          const ev2=new DragEvent('drop',{bubbles:true,cancelable:true,dataTransfer:mk()});
          document.body.dispatchEvent(ev2); out.bodyDropPrevented=ev2.defaultPrevented;
          out.dragAttrAfterBodyDrop=document.querySelector('#composer')?.hasAttribute('data-file-drag');
          return out;}"""))
        p.wait_for_timeout(600); g(p,"after-body-drop")
        # drop on chat surface attaches (real file via DataTransfer)
        p.evaluate("""()=>{const dt=new DataTransfer();
          dt.items.add(new File(['hello drop'],'dropped.txt',{type:'text/plain'}));
          document.querySelector('#chatScroll').dispatchEvent(
            new DragEvent('drop',{bubbles:true,cancelable:true,dataTransfer:dt}));}""")
        p.wait_for_timeout(2500); dump(p,"drop-on-chat-attaches"); shot(p,"dropattach")
        rm=p.locator("#fileChips .file-chip-remove")
        while rm.count():
            rm.first.click(); p.wait_for_timeout(400)
        # 5 edit grow
        um=p.locator(".msg.user").last; um.hover(); p.wait_for_timeout(400)
        eb=um.locator("button[aria-label*='dit']")
        if eb.count():
            eb.first.click(); p.wait_for_timeout(600)
            ea=p.locator(".msg-edit-textarea").first
            ea.fill("\n".join(f"edit line {i}" for i in range(20))); p.wait_for_timeout(500)
            g(p,"edit-20-after"); shot(p,"edit20-after")
            ea.fill("one line"); p.wait_for_timeout(400); g(p,"edit-1-after")
            ea.fill("\n".join(f"line {i}" for i in range(6))); p.wait_for_timeout(400)
            g(p,"edit-6-after")
            p.keyboard.press("Escape"); p.wait_for_timeout(400)
        # 6 scroll button focus + 7 regen focus
        for i in range(4):
            p.locator("#messageInput").fill(f"Filler {i} "+"some words here "*8)
            p.keyboard.press("Enter"); wait_done(p)
        p.evaluate("""()=>{const s=document.querySelector('#chatScroll');
          s.scrollTop=0;s.dispatchEvent(new Event('scroll',{bubbles:true}));}""")
        p.wait_for_timeout(800)
        sb=p.locator("#scrollBottomBtn")
        if sb.count() and sb.first.is_visible():
            sb.first.focus(); p.keyboard.press("Enter"); p.wait_for_timeout(800)
            g(p,"scrollbtn-after")
        am=p.locator(".msg.assistant").last; am.hover(); p.wait_for_timeout(400)
        rg=am.locator("button:has-text('Regenerate')")
        if rg.count():
            rg.first.focus(); p.keyboard.press("Enter"); wait_done(p); g(p,"regen-after")
        print("pageerrors",errs); c.close()
        # phone guard
        c=browser.new_context(viewport={"width":390,"height":844},service_workers="block",
                              has_touch=True,is_mobile=True)
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page(); f26.login(p,furl,user="fix27d"); dump(p,"phone390-after")
        # slash hint on phone geometry
        p.locator("#messageInput").click(); p.keyboard.type("/zzzzqq"); p.wait_for_timeout(900)
        g(p,"phone-slash-hint"); shot(p,"phonehint")
        c.close(); browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
