"""FIX25-UI probe B: many chats/tabs (authed), menus, header, sidebar states."""
from __future__ import annotations
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix25_ui as p25
from playwright.sync_api import sync_playwright
dump, audit, contrast, shot, CHROME, login = p25.dump, p25.audit, p25.contrast, p25.shot, p25.CHROME, p25.login
CHROME = dict(CHROME)
CHROME.update({"histItems":"#chatHistory [data-chat-id],#chatHistory button",
  "picker":".tab-picker-menu","pickerKids":".tab-picker-menu button,.tab-picker-menu input",
  "msgMenu":".msg-more-menu,.message-menu,[role=menu]",
  "msgMenuKids":".msg-more-menu button,[role=menu] button,[role=menu] [role=menuitem]",
  "sideKids":"#sidebar > * ,#sidebar button,#sidebar input",
  "chatTools":".chat-tools button,#chatView .chat-header button,.chat-toolbar button"})

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix25ui","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page(); errs=[]
        p.on("pageerror",lambda e:errs.append(str(e)[:140]))
        login(p,furl)
        print("modelDropdown state",p.evaluate("""()=>{const e=document.querySelector('#modelDropdown');
          const s=getComputedStyle(e),r=e.getBoundingClientRect();
          return {cls:e.className,hidden:e.hidden,display:s.display,vis:s.visibility,opacity:s.opacity,
            x:r.x,y:r.y,w:r.width,h:r.height,ariaHidden:e.getAttribute('aria-hidden')};}"""))
        print("sidebar html classes",p.evaluate("""()=>[...document.querySelectorAll('#sidebar *')]
          .slice(0,60).map(e=>e.tagName+'.'+(e.className||'').toString().slice(0,34)+(e.id?'#'+e.id:''))"""))
        # seed many chats with auth
        res=p.evaluate("""async () => {
          const base=localStorage.getItem('sangam-api-base');
          const tok=localStorage.getItem('sangam-access-token');
          const titles=['A very long chat title about planning the quarterly product launch and everything that follows from it in detail',
            'Short','Notes on the Bhagavad Gita chapter two summary and discussion questions for the study group meeting',
            'x'.repeat(90),'Budget 2027','How do I fix the washing machine drain pump step by step at home'];
          const out=[];
          for(let i=0;i<24;i++){
            const t=titles[i%titles.length]+(i>=titles.length?' #'+i:'');
            let r=await fetch(base+'/chats',{method:'POST',
              headers:{'Content-Type':'application/json',Authorization:'Bearer '+tok},
              body:JSON.stringify({title:t})});
            out.push(r.status);}
          return out;}""")
        print("create chats",res)
        p.reload(wait_until="domcontentloaded"); p.wait_for_timeout(2600)
        dump(p,"many-chats",CHROME); audit(p,"many-chats"); contrast(p,"many-chats"); shot(p,"many-chats")
        print("hist scroll",p.evaluate("""()=>{const e=document.querySelector('#chatHistory');
          return {sw:e.scrollWidth,cw:e.clientWidth,sh:e.scrollHeight,ch:e.clientHeight,
            cls:e.className};}"""))
        # hover first history row, open its menu
        try:
            item=p.locator("#chatHistory [data-chat-id]").first
            print("hist rows",p.locator("#chatHistory [data-chat-id]").count())
            item.hover(); p.wait_for_timeout(500); dump(p,"hist-hover",CHROME); shot(p,"hist-hover")
            btns=item.locator("button")
            print("row btns",[(btns.nth(i).get_attribute("aria-label") or btns.nth(i).inner_text().strip()[:16]) for i in range(btns.count())])
            if btns.count():
                btns.last.click(); p.wait_for_timeout(700)
                dump(p,"row-menu",CHROME); audit(p,"row-menu"); contrast(p,"row-menu"); shot(p,"row-menu")
                ren=p.locator("[role=menu] button,.context-menu button",has_text="Rename")
                print("rename items",ren.count())
                if ren.count():
                    ren.first.click(); p.wait_for_timeout(700)
                    dump(p,"rename",CHROME); audit(p,"rename"); shot(p,"rename")
                    print("rename active",p.evaluate("document.activeElement?.tagName+' '+(document.activeElement?.className||'')+' val='+(document.activeElement?.value||'').slice(0,40)"))
                    p.keyboard.press("Escape"); p.wait_for_timeout(400)
            p.keyboard.press("Escape"); p.wait_for_timeout(300)
        except Exception as e: print("row err",str(e)[:200])
        # open a long-title chat -> header geometry
        try:
            p.locator("#chatHistory [data-chat-id]").first.click(); p.wait_for_timeout(1500)
            dump(p,"long-title-chat",CHROME); audit(p,"long-title"); shot(p,"long-title")
        except Exception as e: print("open chat err",str(e)[:160])
        # send msg, open message More menu (24 actions)
        try:
            p.locator("#messageInput").click(); p.keyboard.type("Say hello in one short line")
            p.keyboard.press("Enter"); p.wait_for_timeout(8000)
            more=p.locator(".msg .msg-more-btn").last
            more.click(); p.wait_for_timeout(700)
            dump(p,"msg-more-menu",CHROME); audit(p,"msg-more"); contrast(p,"msg-more"); shot(p,"msg-more")
            print("menu scroll",p.evaluate("""()=>[...document.querySelectorAll('[role=menu],.msg-more-menu')]
              .filter(e=>e.checkVisibility()).map(e=>({cls:e.className,sh:e.scrollHeight,ch:e.clientHeight,
                sw:e.scrollWidth,cw:e.clientWidth}))"""))
            p.keyboard.press("Escape"); p.wait_for_timeout(400)
            print("after esc active",p.evaluate("document.activeElement?.getAttribute('aria-label')||document.activeElement?.id"))
        except Exception as e: print("msg-more err",str(e)[:200])
        # many tabs via picker buttons
        try:
            for i in range(9):
                p.locator("#tabAdd").click(); p.wait_for_timeout(600)
                if i==0:
                    dump(p,"picker",CHROME); audit(p,"picker"); shot(p,"picker")
                items=p.locator(".tab-picker-menu button[data-tool],.tab-picker-menu [data-picker-tool],.tab-picker-menu .tab-picker-item")
                print("picker tool btns",items.count())
                if items.count()>i:
                    items.nth(i).click(); p.wait_for_timeout(1100)
                else:
                    # fallback: any picker button beyond search/all
                    allb=p.locator(".tab-picker-menu button")
                    print("picker all btns",allb.count(),
                      [(allb.nth(j).inner_text().strip().replace("\n"," ")[:26]) for j in range(min(allb.count(),14))])
                    p.keyboard.press("Escape"); break
            dump(p,"many-tabs",CHROME); audit(p,"many-tabs"); contrast(p,"many-tabs"); shot(p,"many-tabs")
            print("tabStrip",p.evaluate("""()=>{const e=document.querySelector('#tabStrip');
              const l=document.querySelector('#toolTabList');
              return {strip:{sw:e.scrollWidth,cw:e.clientWidth},list:l?{sw:l.scrollWidth,cw:l.clientWidth,sl:l.scrollLeft}:null};}"""))
        except Exception as e: print("tabs err",str(e)[:200])
        # notifications visible bell
        try:
            bell=p.locator("[data-notifications-bell]:visible")
            print("visible bells",bell.count())
            if bell.count():
                bell.first.click(); p.wait_for_timeout(800)
                dump(p,"notif",CHROME); audit(p,"notif"); contrast(p,"notif"); shot(p,"notif")
                p.keyboard.press("Escape"); p.wait_for_timeout(300)
        except Exception as e: print("notif err",str(e)[:160])
        # sidebar collapse + resize handle
        try:
            p.locator("#sidebarToggle").click(); p.wait_for_timeout(700)
            dump(p,"collapsed",CHROME); audit(p,"collapsed"); shot(p,"collapsed")
            p.locator("#sidebarToggle").click(); p.wait_for_timeout(700)
            dump(p,"expanded",CHROME)
        except Exception as e: print("collapse err",str(e)[:160])
        print("pageerrors",errs); c.close(); browser.close()
if __name__=="__main__":
    harness.SHOTS=p25.SHOTS; harness.run=run; harness.main()
