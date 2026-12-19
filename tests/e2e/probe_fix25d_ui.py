"""FIX25-UI probe D: seeded history rows/menus/dialogs, header, model menu, tabs overflow."""
from __future__ import annotations
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix25_ui as p25
from playwright.sync_api import sync_playwright
dump, audit, contrast, shot, login = p25.dump, p25.audit, p25.contrast, p25.shot, p25.login
CHROME=dict(p25.CHROME)
CHROME.update({"histItems":"#chatHistory [data-chat-id],#chatHistory .chat-history-label,#chatHistory .chat-item",
 "sideKids":"#sidebar .new-chat-btn,#sidebar .sidebar-search,#sidebar .profile-section",
 "modelMenu":"#modelDropdown","modelKids":"#modelDropdown input,#modelDropdown button",
 "tabs":"#tabStrip .tab,#tabStrip button",
 "chatHead":"#chatView > *:not(#chatScroll):not(#composerWrap),.chat-topbar,.chat-title-row",
 "headKids":"#chatView button:not(.msg-action-btn):not(#composer button)"})

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix25ui","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page(); errs=[]
        p.on("pageerror",lambda e:errs.append(str(e)[:140]))
        login(p,furl)
        res=p.evaluate("""async () => {
          const base=localStorage.getItem('sangam-api-base');
          const tok=localStorage.getItem('sangam-access-token');
          const H={'Content-Type':'application/json',Authorization:'Bearer '+tok};
          const titles=['A very long chat title about planning the quarterly product launch and everything that follows',
            'Short','Notes on the Bhagavad Gita chapter two summary and discussion questions for the study group',
            'x'.repeat(90),'Budget 2027','How do I fix the washing machine drain pump step by step at home'];
          const out=[];
          for(let i=0;i<24;i++){
            const t=titles[i%titles.length]+(i>=titles.length?' #'+i:'');
            let r=await fetch(base+'/chats',{method:'POST',headers:H,
              body:JSON.stringify({title:t,model:'mock::smoke-test'})});
            out.push(r.status);}
          return out;}""")
        print("create chats",res)
        p.reload(wait_until="domcontentloaded"); p.wait_for_timeout(2600)
        dump(p,"many-chats",CHROME); audit(p,"many-chats"); contrast(p,"many-chats"); shot(p,"many-chats")
        print("hist rows",p.locator("#chatHistory [data-chat-id]").count(),
              "chat-items",p.locator("#chatHistory .chat-item").count())
        print("hist scroll",p.evaluate("""()=>{const e=document.querySelector('#chatHistory');
          return {sh:e.scrollHeight,ch:e.clientHeight,sw:e.scrollWidth,cw:e.clientWidth};}"""))
        # hover a middle row, kebab, menu, rename, delete-cancel
        try:
            item=p.locator("#chatHistory [data-chat-id]").nth(2)
            item.scroll_into_view_if_needed(); item.hover(); p.wait_for_timeout(500)
            dump(p,"hist-hover",CHROME); shot(p,"hist-hover")
            btns=item.locator("button")
            print("row btns",[(btns.nth(i).get_attribute("aria-label") or btns.nth(i).inner_text().strip()[:16],
                   btns.nth(i).bounding_box()) for i in range(btns.count())])
            if btns.count():
                btns.last.click(); p.wait_for_timeout(700)
                dump(p,"row-menu",CHROME); audit(p,"row-menu"); contrast(p,"row-menu"); shot(p,"row-menu")
                ren=p.locator("button:visible",has_text="Rename")
                print("rename btns",ren.count())
                if ren.count():
                    ren.first.click(); p.wait_for_timeout(700)
                    dump(p,"rename",CHROME); audit(p,"rename"); shot(p,"rename")
                    print("rename active",p.evaluate("document.activeElement?.tagName+' '+(document.activeElement?.className||'')+' '+(document.activeElement?.value||'').slice(0,50)"))
                    p.keyboard.press("Escape"); p.wait_for_timeout(400)
                # reopen menu -> delete dialog -> cancel
                item.hover(); p.wait_for_timeout(300); btns.last.click(); p.wait_for_timeout(600)
                dele=p.locator("button:visible",has_text="Delete")
                print("delete btns",dele.count())
                if dele.count():
                    dele.first.click(); p.wait_for_timeout(700)
                    dump(p,"delete",CHROME); audit(p,"delete"); contrast(p,"delete"); shot(p,"delete")
                    print("delete active",p.evaluate("document.activeElement?.tagName+' '+(document.activeElement?.innerText||'').slice(0,40)"))
                    p.keyboard.press("Escape"); p.wait_for_timeout(400)
            p.keyboard.press("Escape"); p.wait_for_timeout(300)
        except Exception as e: print("row err",str(e)[:220])
        # open long-title chat: header geometry
        try:
            p.locator("#chatHistory [data-chat-id]").first.click(); p.wait_for_timeout(1600)
            dump(p,"long-title",CHROME); audit(p,"long-title"); shot(p,"long-title")
            print("chatView kids",p.evaluate("""()=>[...document.querySelector('#chatView').children]
              .map(e=>e.tagName+'.'+(e.className||'').toString().slice(0,30)+(e.id?'#'+e.id:''))"""))
        except Exception as e: print("open err",str(e)[:180])
        # model menu
        try:
            p.locator("#modelSelectorBtn").click(); p.wait_for_timeout(700)
            dump(p,"model-menu",CHROME); audit(p,"model-menu"); contrast(p,"model-menu"); shot(p,"model-menu")
            p.keyboard.press("Escape"); p.wait_for_timeout(300)
        except Exception as e: print("model err",str(e)[:180])
        # send 4 msgs, scroll up, scroll-bottom btn, thinking
        try:
            for i in range(4):
                p.locator("#messageInput").click()
                p.keyboard.type(f"Give me a two sentence answer number {i} about rivers")
                p.keyboard.press("Enter"); p.wait_for_timeout(6500)
            p.evaluate("document.querySelector('#chatScroll').scrollTop=0")
            p.wait_for_timeout(700)
            dump(p,"scrolled-up",CHROME); shot(p,"scrolled-up")
            print("scrollBottom",p.evaluate("""()=>{const e=document.querySelector('#scrollBottomBtn');
              const r=e.getBoundingClientRect(),s=getComputedStyle(e);
              return {cls:e.className,x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
                opacity:s.opacity,vis:s.visibility};}"""))
            think=p.locator(".thinking-toggle,.think-toggle,[class*=thinking] button,details.thinking summary")
            print("thinking toggles",think.count())
        except Exception as e: print("scroll err",str(e)[:200])
        print("pageerrors",errs); c.close()
        # 1024 many tabs overflow
        c=browser.new_context(viewport={"width":1024,"height":768},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page(); login(p,furl)
        try:
            for label in ["Documents","Automations","Files","Overview","Work","Create","Knowledge","Library","Settings"]:
                p.locator("#tabAdd").click(); p.wait_for_timeout(500)
                btn=p.locator(".tab-picker-menu button",has_text=label).first
                if btn.count(): btn.click(); p.wait_for_timeout(1100)
                else: p.keyboard.press("Escape")
                print("opened",label,"tabs",p.locator("#tabStrip .tab").count())
            dump(p,"tabs-1024",CHROME); audit(p,"tabs-1024"); shot(p,"tabs-1024")
            print("tab list",p.evaluate("""()=>{const e=document.querySelector('.tab-list');
              const add=document.querySelector('#tabAdd');const r=add.getBoundingClientRect();
              return e?{sw:e.scrollWidth,cw:e.clientWidth,sl:e.scrollLeft,
                ovL:e.dataset.overflowLeft,ovR:e.dataset.overflowRight,
                addX:Math.round(r.x),addRight:Math.round(r.right)}:null;}"""))
        except Exception as e: print("tabs1024 err",str(e)[:220])
        c.close(); browser.close()
if __name__=="__main__":
    harness.SHOTS=p25.SHOTS; harness.run=run; harness.main()
