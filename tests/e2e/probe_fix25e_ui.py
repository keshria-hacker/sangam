"""FIX25-UI after-checks: model selected visible, rename, search fields,
scroll-bottom axis, hover preview, phone guard."""
from __future__ import annotations
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix25_ui as p25
from playwright.sync_api import sync_playwright
dump, audit, shot, login = p25.dump, p25.audit, p25.shot, p25.login
CHROME=dict(p25.CHROME)
CHROME.update({"histItems":"#chatHistory [data-chat-id]",
 "modelMenu":"#modelDropdown","modelKids":"#modelDropdown input,#modelDropdown .model-option",
 "sideKids":"#sidebar .sidebar-search,#sidebar input,#sidebar .sidebar-search-filter",
 "preview":".chat-hover-preview","rename":".chat-rename-input"})

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix25ui","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        for (w,h) in [(1440,900),(1024,768)]:
            c=browser.new_context(viewport={"width":w,"height":h},service_workers="block")
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p=c.new_page(); errs=[]
            p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            login(p,furl)
            if w==1440:
                p.evaluate("""async () => {
                  const base=localStorage.getItem('sangam-api-base');
                  const tok=localStorage.getItem('sangam-access-token');
                  const H={'Content-Type':'application/json',Authorization:'Bearer '+tok};
                  const titles=['A very long chat title about planning the quarterly product launch and everything that follows','Short','Budget 2027'];
                  for(let i=0;i<9;i++) await fetch(base+'/chats',{method:'POST',headers:H,
                    body:JSON.stringify({title:titles[i%3]+(i>=3?' #'+i:''),model:'mock::smoke-test'})});}""")
                p.reload(wait_until="domcontentloaded"); p.wait_for_timeout(2400)
            # model menu: selected fully inside menu?
            p.locator("#modelSelectorBtn").click(); p.wait_for_timeout(700)
            print(f"{w} model selected",p.evaluate("""()=>{const m=document.querySelector('#modelDropdown');
              const s=m.querySelector('.model-option.selected');const l=document.querySelector('#modelList');
              const mr=m.getBoundingClientRect(),sr=s.getBoundingClientRect(),lr=l.getBoundingClientRect();
              const inp=document.querySelector('#modelSearch').getBoundingClientRect();
              return {menuBottom:Math.round(mr.bottom),selTop:Math.round(sr.top),selBottom:Math.round(sr.bottom),
                laneBottom:Math.round(lr.bottom),listScrollTop:l.scrollTop,searchH:Math.round(inp.height)};}"""))
            dump(p,f"model-{w}",CHROME); shot(p,f"model-after-{w}")
            p.keyboard.press("Escape"); p.wait_for_timeout(300)
            print(f"{w} search field",p.evaluate("""()=>{const c=document.querySelector('.sidebar-search');
              const i=document.querySelector('#searchChats');
              return {boxH:Math.round(c.getBoundingClientRect().height),
                inputH:Math.round(i.getBoundingClientRect().height)};}"""))
            if w==1440:
                # hover preview: short title -> none; long title -> after delay, plain model
                items=p.locator("#chatHistory [data-chat-id]")
                print("rows",items.count(),
                      [items.nth(i).inner_text().strip()[:24] for i in range(min(items.count(),6))])
                for i in range(items.count()):
                    t=items.nth(i).inner_text().strip()
                    if t.startswith("Short"):
                        items.nth(i).hover(); p.wait_for_timeout(1000)
                        print("preview short-title",p.locator(".chat-hover-preview").count()); break
                for i in range(items.count()):
                    t=items.nth(i).inner_text().strip()
                    if t.startswith("A very long"):
                        items.nth(i).hover(); p.wait_for_timeout(250)
                        print("preview long @250ms",p.locator(".chat-hover-preview").count())
                        p.wait_for_timeout(700)
                        pv=p.locator(".chat-hover-preview")
                        print("preview long @950ms",pv.count(),
                              pv.first.inner_text() if pv.count() else "")
                        shot(p,"preview-after"); break
                # rename geometry
                item=items.nth(1); item.hover(); p.wait_for_timeout(400)
                item.locator("button").last.click(); p.wait_for_timeout(600)
                print("preview during menu",p.locator(".chat-hover-preview").count())
                p.locator("button:visible",has_text="Rename").first.click(); p.wait_for_timeout(600)
                dump(p,"rename-after",CHROME); shot(p,"rename-after")
                print("rename row h",p.evaluate("""()=>{const i=document.querySelector('.chat-rename-input');
                  const row=i.closest('[data-chat-id]');
                  return {inputH:Math.round(i.getBoundingClientRect().height),
                    inputW:Math.round(i.getBoundingClientRect().width),
                    font:getComputedStyle(i).fontSize,
                    rowH:Math.round(row.getBoundingClientRect().height)};}"""))
                p.keyboard.press("Escape"); p.wait_for_timeout(300)
                # scroll-bottom axis
                p.locator("#chatHistory [data-chat-id]").first.click(); p.wait_for_timeout(1200)
                for i in range(5):
                    p.locator("#messageInput").click()
                    p.keyboard.type(f"Give me a two sentence answer number {i} about rivers")
                    p.keyboard.press("Enter"); p.wait_for_timeout(6000)
                p.evaluate("document.querySelector('#chatScroll').scrollTop=0")
                p.wait_for_timeout(700)
                print("scrollBottom axis",p.evaluate("""()=>{const b=document.querySelector('#scrollBottomBtn').getBoundingClientRect();
                  const c=document.querySelector('#composer').getBoundingClientRect();
                  return {btnCenter:Math.round(b.x+b.width/2),composerCenter:Math.round(c.x+c.width/2),
                    composer:`${Math.round(c.width)}x${Math.round(c.height)}`};}"""))
                shot(p,"scrollbottom-after")
            audit(p,f"after-{w}")
            print(w,"pageerrors",errs); c.close()
        # phone guard
        c=browser.new_context(viewport={"width":390,"height":844},service_workers="block",has_touch=True,is_mobile=True)
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page(); login(p,furl)
        print("phone composer",p.evaluate("""()=>{const c=document.querySelector('#composer').getBoundingClientRect();
          return `${Math.round(c.width)}x${Math.round(c.height)}`;}"""))
        dump(p,"phone",CHROME); shot(p,"phone-after"); c.close(); browser.close()
if __name__=="__main__":
    harness.SHOTS=p25.SHOTS; harness.run=run; harness.main()
