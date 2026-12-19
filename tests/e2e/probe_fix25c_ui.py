"""FIX25-UI probe C: collapsed-sidebar focus, seeded chats, many tabs, scroll hints."""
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
CHROME.update({"histItems":"#chatHistory [data-chat-id],#chatHistory .chat-history-label",
 "picker":".tab-picker-menu","pickerKids":".tab-picker-menu button,.tab-picker-menu input",
 "msgMenu":".msg-more-menu","msgMenuKids":".msg-more-menu button",
 "sideKids":"#sidebar .new-chat-btn,#sidebar .sidebar-search,#sidebar input,#sidebar .sidebar-search-filter,#sidebar .profile-section,#sidebar .brand",
 "modelMenu":"#modelDropdown","modelKids":"#modelDropdown input,#modelDropdown button",
 "tabs":"#tabStrip .tab,#tabStrip button"})

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix25ui","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page(); errs=[]
        p.on("pageerror",lambda e:errs.append(str(e)[:140]))
        login(p,furl)
        # discover model id + seed chats
        res=p.evaluate("""async () => {
          const base=localStorage.getItem('sangam-api-base');
          const tok=localStorage.getItem('sangam-access-token');
          const H={Authorization:'Bearer '+tok};
          let models=null;
          for(const path of ['/models','/providers/models','/chat/models']){
            try{const r=await fetch(base+path,{headers:H});
              if(r.ok){models={path,body:(await r.text()).slice(0,400)};break;}}catch(e){}}
          return models;}""")
        print("models probe",res)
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
              body:JSON.stringify({title:t,model:'mock'})});
            out.push(r.status+(r.ok?'':':'+(await r.text()).slice(0,80)));}
          return out;}""")
        print("create chats",res)
        p.reload(wait_until="domcontentloaded"); p.wait_for_timeout(2600)
        dump(p,"many-chats",CHROME); audit(p,"many-chats"); shot(p,"many-chats")
        print("hist rows",p.locator("#chatHistory [data-chat-id]").count())
        # hover row + kebab menu + rename + delete dialogs
        try:
            item=p.locator("#chatHistory [data-chat-id]").first
            item.hover(); p.wait_for_timeout(500); dump(p,"hist-hover",CHROME); shot(p,"hist-hover")
            btns=item.locator("button")
            print("row btns",[(btns.nth(i).get_attribute("aria-label") or btns.nth(i).inner_text().strip()[:16]) for i in range(btns.count())])
            if btns.count():
                btns.last.click(); p.wait_for_timeout(700)
                dump(p,"row-menu",CHROME); audit(p,"row-menu"); contrast(p,"row-menu"); shot(p,"row-menu")
                ren=p.locator("button:visible",has_text="Rename")
                print("rename btns",ren.count())
                if ren.count():
                    ren.first.click(); p.wait_for_timeout(700)
                    dump(p,"rename",CHROME); audit(p,"rename"); shot(p,"rename")
                    print("rename active",p.evaluate("document.activeElement?.tagName+' '+(document.activeElement?.className||'')"))
                    p.keyboard.press("Escape"); p.wait_for_timeout(400)
            p.keyboard.press("Escape"); p.wait_for_timeout(300)
        except Exception as e: print("row err",str(e)[:200])
        # collapsed sidebar keyboard walk
        try:
            p.locator("#sidebarToggle").click(); p.wait_for_timeout(800)
            print("collapsed state",p.evaluate("""()=>{const s=document.querySelector('#sidebar');
              const cs=getComputedStyle(s);
              return {w:s.getBoundingClientRect().width,inert:s.inert,ariaHidden:s.getAttribute('aria-hidden'),
                vis:cs.visibility,opacity:cs.opacity,
                focusables:[...s.querySelectorAll('button,input,a[href],[tabindex]')]
                  .filter(e=>e.tabIndex>=0&&!e.disabled).length};}"""))
            p.evaluate("document.body.focus()")
            walk=[]
            for _ in range(14):
                p.keyboard.press("Tab"); p.wait_for_timeout(120)
                walk.append(p.evaluate("""()=>{const e=document.activeElement,r=e.getBoundingClientRect();
                  return (e.id||e.className||e.tagName).toString().slice(0,34)+' @'+Math.round(r.x)+','+Math.round(r.y)+' '+Math.round(r.width)+'x'+Math.round(r.height)
                    +(e.closest('#sidebar')?' IN-SIDEBAR':'');}"""))
            print("tab walk collapsed",walk)
            shot(p,"collapsed")
            p.locator("#sidebarToggle").click(); p.wait_for_timeout(800)
        except Exception as e: print("collapse err",str(e)[:200])
        # picker scroll + open many tabs by label
        try:
            for label in ["Documents","Automations","Email","Calendar","Image","Files","Overview"]:
                p.locator("#tabAdd").click(); p.wait_for_timeout(550)
                if label=="Documents":
                    print("picker scroll",p.evaluate("""()=>{const m=document.querySelector('.tab-picker-menu');
                      const list=m.querySelector('[data-picker-list]')||m;
                      const cs=getComputedStyle(list);
                      return {menu:{sh:m.scrollHeight,ch:m.clientHeight},list:{cls:list.className,sh:list.scrollHeight,ch:list.clientHeight,
                        overflowY:cs.overflowY,scrollbarWidth:cs.scrollbarWidth},
                        after:getComputedStyle(m,'::after').content};}"""))
                btn=p.locator(".tab-picker-menu button",has_text=label).first
                btn.click(); p.wait_for_timeout(1200)
                print("opened",label,"tabs",p.locator("#tabStrip .tab").count())
            dump(p,"many-tabs",CHROME); audit(p,"many-tabs"); contrast(p,"many-tabs"); shot(p,"many-tabs")
            print("tabStrip scroll",p.evaluate("""()=>{const e=document.querySelector('#tabStrip');
              const add=document.querySelector('#tabAdd');const r=add.getBoundingClientRect();
              return {sw:e.scrollWidth,cw:e.clientWidth,addX:Math.round(r.x),addW:Math.round(r.width)};}"""))
        except Exception as e: print("tabs err",str(e)[:220])
        # back to chat tab, model menu geometry
        try:
            p.locator("#tabStrip .tab").first.click(); p.wait_for_timeout(900)
            p.locator("#modelSelectorBtn").click(); p.wait_for_timeout(700)
            dump(p,"model-menu",CHROME); audit(p,"model-menu"); contrast(p,"model-menu"); shot(p,"model-menu")
            p.keyboard.press("Escape"); p.wait_for_timeout(300)
        except Exception as e: print("model err",str(e)[:180])
        print("pageerrors",errs); c.close()
        # phone: drawer closed focusables
        c=browser.new_context(viewport={"width":390,"height":844},service_workers="block",has_touch=True,is_mobile=True)
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page(); login(p,furl)
        print("phone sidebar state",p.evaluate("""()=>{const s=document.querySelector('#sidebar');
          const r=s.getBoundingClientRect(),cs=getComputedStyle(s);
          return {x:Math.round(r.x),w:Math.round(r.width),inert:s.inert,ariaHidden:s.getAttribute('aria-hidden'),
            vis:cs.visibility,focusables:[...s.querySelectorAll('button,input,a[href],[tabindex]')]
              .filter(e=>e.tabIndex>=0&&!e.disabled).length};}"""))
        c.close(); browser.close()
if __name__=="__main__":
    harness.SHOTS=p25.SHOTS; harness.run=run; harness.main()
