"""FIX28-A probe2 targeted. Internal shots /tmp/s28a."""
from __future__ import annotations
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import shot, wait_done
from probe_fix28_chat import g, SHOTS
from playwright.sync_api import sync_playwright

def act(p,label):
    print(label, p.evaluate("""()=>{const a=document.activeElement;
      const r=a?.getBoundingClientRect();
      return {id:a?.id,cls:(a?.className||'').toString().slice(0,40),
       text:(a?.innerText||a?.getAttribute?.('aria-label')||'').trim().slice(0,40),
       x:r&&Math.round(r.x),y:r&&Math.round(r.y),w:r&&Math.round(r.width),h:r&&Math.round(r.height),
       expanded:a?.getAttribute?.('aria-expanded')};}"""))

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix28b","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page(); errs=[]; p.on("pageerror",lambda e:errs.append(str(e)[:140]))
        f26.login(p,furl,user="fix28b")
        # Format bar correct selector
        fb=p.locator("[data-format-toggle]")
        print("format toggle",fb.count())
        fb.first.click(); p.wait_for_timeout(600); g(p,"format-open"); shot(p,"format"); act(p,"format-open-active")
        p.locator("#messageInput").fill("hello world"); p.wait_for_timeout(300)
        p.evaluate("()=>{const t=document.querySelector('#messageInput');t.focus();t.setSelectionRange(0,5);}")
        bold=p.locator("#composerFormatBar button[data-format-action='bold']")
        print("bold",bold.count())
        bold.first.click(); p.wait_for_timeout(500); g(p,"format-bold"); act(p,"bold-active")
        print("sel",p.evaluate("()=>{const t=document.querySelector('#messageInput');return [t.value,t.selectionStart,t.selectionEnd]}"))
        p.keyboard.press("Escape"); p.wait_for_timeout(500); g(p,"format-esc")
        # Tab into format bar: from input shift-tab?
        p.locator("#messageInput").focus()
        for i in range(3):
            p.keyboard.press("Shift+Tab"); p.wait_for_timeout(250); act(p,f"format-shifttab{i}")
        for k in ["ArrowRight","ArrowRight","ArrowLeft","End","Home"]:
            p.keyboard.press(k); p.wait_for_timeout(250); act(p,f"format-{k}")
        if p.locator("#composerFormatBar").is_visible():
            fb.first.click(); p.wait_for_timeout(400); g(p,"format-closed-by-toggle"); act(p,"format-closed-active")
        p.locator("#messageInput").fill("")
        # More Tab path + arrows once inside
        p.locator("#composerMoreBtn").focus(); p.keyboard.press("Enter"); p.wait_for_timeout(600)
        for i in range(6):
            p.keyboard.press("Tab"); p.wait_for_timeout(250); act(p,f"more-tab{i}")
        p.keyboard.press("ArrowDown"); p.wait_for_timeout(300); act(p,"more-inside-arrowdown")
        p.keyboard.press("Escape"); p.wait_for_timeout(400); act(p,"more-esc")
        # Chat(mode) popover fade + arrows
        p.locator("#composerMoreBtn").click(); p.wait_for_timeout(600)
        p.locator("#modeBtn").click(); p.wait_for_timeout(700); g(p,"mode-open"); shot(p,"mode"); act(p,"mode-active")
        p.evaluate("()=>{const m=document.querySelector('#modePopover'); if(m)m.scrollTop=m.scrollHeight;}")
        p.wait_for_timeout(400); g(p,"mode-bottom")
        p.keyboard.press("Escape"); p.wait_for_timeout(400); act(p,"mode-esc")
        p.keyboard.press("Escape"); p.wait_for_timeout(400); act(p,"mode-esc2")
        # Model search arrows + provider chip keyboard
        p.locator("#modelSelectorBtn").click(); p.wait_for_timeout(800); act(p,"model-open-active")
        for k in ["ArrowDown","ArrowDown","ArrowUp","End","Home"]:
            p.keyboard.press(k); p.wait_for_timeout(300); act(p,f"model-{k}")
        p.keyboard.press("Escape"); p.wait_for_timeout(400); act(p,"model-esc")
        # Slash active scrolls into view?
        p.locator("#messageInput").click(); p.keyboard.type("/"); p.wait_for_timeout(800)
        for i in range(12):
            p.keyboard.press("ArrowDown"); p.wait_for_timeout(120)
        print("slash-active12",p.evaluate("""()=>{const m=document.querySelector('#slashMenu,.slash-menu');
          const a=m?.querySelector('.slash-item.active');const mr=m?.getBoundingClientRect(),ar=a?.getBoundingClientRect();
          return {menuTop:mr&&Math.round(mr.top),menuBottom:mr&&Math.round(mr.bottom),scrollTop:m?.scrollTop,
           active:a?.innerText?.slice(0,40),aTop:ar&&Math.round(ar.top),aBottom:ar&&Math.round(ar.bottom),
           desc:document.querySelector('#messageInput')?.getAttribute('aria-activedescendant')};}"""))
        shot(p,"slash12")
        for k in ["End","Home","PageDown"]:
            p.keyboard.press(k); p.wait_for_timeout(300)
            print(f"slash-{k}",p.evaluate("""()=>{const m=document.querySelector('#slashMenu,.slash-menu');
              const a=m?.querySelector('.slash-item.active');
              return {scrollTop:m?.scrollTop,active:a?.innerText?.slice(0,40),
               input:document.querySelector('#messageInput')?.value,
               sel:document.querySelector('#messageInput')?.selectionStart};}"""))
        p.keyboard.press("Escape"); p.wait_for_timeout(300); p.locator("#messageInput").fill("")
        # @ trigger active scroll
        p.locator("#messageInput").click(); p.keyboard.type("@"); p.wait_for_timeout(900); g(p,"at-open")
        for i in range(8):
            p.keyboard.press("ArrowDown"); p.wait_for_timeout(120)
        print("at-active8",p.evaluate("""()=>{const m=document.querySelector('.trigger-menu:not(.hidden)');
          const a=m?.querySelector('.active,[aria-selected=\"true\"]');const mr=m?.getBoundingClientRect(),ar=a?.getBoundingClientRect();
          return {menu:m&&[Math.round(mr.top),Math.round(mr.bottom)],scrollTop:m?.scrollTop,
           active:a?.innerText?.slice(0,50),a:ar&&[Math.round(ar.top),Math.round(ar.bottom)]};}"""))
        p.keyboard.press("Escape"); p.wait_for_timeout(300); p.locator("#messageInput").fill("")
        # Sources text no-results
        p.locator("#sourcesBtn").click(); p.wait_for_timeout(900)
        si=p.locator("#notebookSourcePicker input")
        if si.count():
            si.first.click(); p.keyboard.type("zzzzqq"); p.wait_for_timeout(800)
            print("sources-text",p.evaluate("()=>document.querySelector('#notebookSourcePicker')?.innerText?.slice(0,600)"))
            g(p,"sources-none2")
        p.keyboard.press("Escape"); p.wait_for_timeout(400)
        # Message + followups
        p.locator("#messageInput").fill("hello there"); p.keyboard.press("Enter"); wait_done(p)
        print("follow-scroll",p.evaluate("""()=>{const f=document.querySelector('.chat-followups');
          if(!f)return null; const before={mask:getComputedStyle(f).maskImage.slice(0,30),scrollW:f.scrollWidth,clientW:f.clientWidth,scrollLeft:f.scrollLeft};
          f.scrollLeft=f.scrollWidth; return {before,afterLeft:f.scrollLeft,maskAfter:getComputedStyle(f).maskImage.slice(0,30)};}"""))
        p.wait_for_timeout(400); g(p,"follow-end"); shot(p,"follow-end")
        # message More menu arrows
        am=p.locator(".msg.assistant").last; am.hover(); p.wait_for_timeout(400)
        am.locator("button[aria-label*='ore']").first.click(); p.wait_for_timeout(800); act(p,"msgmenu-open")
        for k in ["ArrowDown","ArrowDown","ArrowUp","End","Home","Tab"]:
            p.keyboard.press(k); p.wait_for_timeout(300); act(p,f"msgmenu-{k}")
        p.keyboard.press("Escape"); p.wait_for_timeout(400); act(p,"msgmenu-esc")
        # user menu arrows
        um=p.locator(".msg.user").last; um.hover(); p.wait_for_timeout(400)
        um.locator("button[aria-label*='ore']").first.focus(); p.keyboard.press("Enter"); p.wait_for_timeout(800); act(p,"usermenu-open")
        for k in ["ArrowDown","End"]:
            p.keyboard.press(k); p.wait_for_timeout(300); act(p,f"usermenu-{k}")
        p.keyboard.press("Escape"); p.wait_for_timeout(400); act(p,"usermenu-esc")
        print("pageerrors",errs); c.close(); browser.close()

if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
