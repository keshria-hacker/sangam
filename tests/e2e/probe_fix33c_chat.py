"""FIX33-A hunt probe C: instant welcome, tabs, focus returns, header panels."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import wait_done
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F33_SHOTS", "/tmp/s33a")); SHOTS.mkdir(parents=True, exist_ok=True)
STATE="""()=>{const q=s=>document.querySelector(s);
 const b=el=>{if(!el||!el.checkVisibility({checkVisibilityCSS:true,checkOpacity:true}))return null;
  const r=el.getBoundingClientRect();return{x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
  text:(el.innerText||el.getAttribute('aria-label')||'').trim().replace(/\\s+/g,' ').slice(0,70)}};
 return{welcome:b(q('#welcomeScreen')),suggest:[...document.querySelectorAll('.suggestion-card')].filter(e=>e.checkVisibility()).length,
 composer:b(q('#composer')),msgs:[...document.querySelectorAll('.msg')].map(b),
 chatItems:[...document.querySelectorAll('.chat-item')].filter(e=>e.checkVisibility()).map(b),
 tabs:[...document.querySelectorAll('.tab')].filter(e=>e.checkVisibility({checkVisibilityCSS:true})).map(e=>({...b(e),sel:e.getAttribute('aria-selected'),cls:e.className})),
 tabBar:b(q('#tabBar'))||b(q('.tabs-bar'))||b(q('.tab-bar')),
 active:(document.activeElement?.id||document.activeElement?.className||'')+':'+((document.activeElement?.innerText||document.activeElement?.getAttribute?.('aria-label')||document.activeElement?.placeholder||'').trim().slice(0,60)),
 input:q('#messageInput')?.value,search:q('#searchChats')?.value,
 overflow:document.documentElement.scrollWidth-innerWidth,
 panels:[...document.querySelectorAll('[role=dialog],[class*=panel]:not(.hidden),[class*=drawer]')].filter(e=>e.checkVisibility({checkVisibilityCSS:true,checkOpacity:true})).slice(0,8).map(b),
 toasts:[...document.querySelectorAll('.toast')].filter(e=>e.checkVisibility({checkOpacity:true})).map(b)}}"""
def dump(p,label):print(f"\n-- {label}");print(json.dumps(p.evaluate(STATE)))
def shot(p,name):
    try:p.screenshot(path=str(SHOTS/f"{name}.png"))
    except Exception as e:print("shot",name,str(e)[:80])
def act(p):return p.evaluate("()=>(document.activeElement?.id||document.activeElement?.className||'')+':'+((document.activeElement?.innerText||document.activeElement?.getAttribute?.('aria-label')||document.activeElement?.placeholder||'').trim().slice(0,60))")

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix33c","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        f26.login(p,furl,user="fix33c");p.wait_for_timeout(1200);dump(p,"empty")
        # instant command
        p.locator("#messageInput").click();p.keyboard.type("What is 2+2?");p.keyboard.press("Enter")
        p.wait_for_timeout(1500);dump(p,"after-instant");shot(p,"instant-welcome")
        print("focus after instant",act(p))
        # second instant
        p.locator("#messageInput").click();p.keyboard.type("what time is it");p.keyboard.press("Enter")
        p.wait_for_timeout(1500);dump(p,"after-instant2")
        # normal message
        p.locator("#messageInput").click();p.keyboard.type("Explain gravity simply please");p.keyboard.press("Enter")
        wait_done(p);p.wait_for_timeout(800);dump(p,"after-normal");shot(p,"after-normal")
        print("focus after normal",act(p))
        # follow-up chip click focus
        chips=p.locator(".chat-followup-chip:visible");print("chips",chips.count())
        if chips.count():
            chips.first.click();p.wait_for_timeout(600);print("focus after chip click",act(p));dump(p,"chip-sent")
            wait_done(p);p.wait_for_timeout(800);print("focus after chip reply",act(p))
        # header panels
        for bid in ["chatFindBtn","chatInstructionsBtn","chatBranchesBtn","chatCompareBtn"]:
            b=p.locator(f"#{bid}:visible");print(bid,b.count())
            if b.count():
                b.first.click();p.wait_for_timeout(900);dump(p,f"panel-{bid}");shot(p,f"panel-{bid}")
                print(bid,"active",act(p))
                p.keyboard.press("Escape");p.wait_for_timeout(500);print(bid,"esc active",act(p));dump(p,f"panel-{bid}-esc")
        # tabs: add button picker
        ta=p.locator("#tabAdd:visible");print("tabAdd",ta.count(),ta.first.get_attribute("aria-label") if ta.count() else "")
        if ta.count():
            for i in range(4):
                ta=p.locator("#tabAdd:visible")
                if not ta.count():break
                ta.first.click();p.wait_for_timeout(900);dump(p,f"tabadd-{i}");shot(p,f"tabadd-{i}")
                print("tabadd active",act(p))
                # if picker: click a feature entry (not Chat)
                opts=p.locator("[class*=tab-picker] button:visible,[class*=new-tab] button:visible,[role=menu] button:visible,.tab-menu button:visible")
                print(" picker opts",opts.count(),[opts.nth(j).inner_text().strip()[:30] for j in range(min(opts.count(),12))])
                picked=False
                for j in range(opts.count()):
                    t=opts.nth(j).inner_text().strip()
                    if t and not t.lower().startswith("chat"):
                        opts.nth(j).click();picked=True;print(" picked",t[:40]);break
                p.wait_for_timeout(1200);dump(p,f"tab-opened-{i}")
                if not picked:
                    p.keyboard.press("Escape");p.wait_for_timeout(400);break
            dump(p,"tabs-many");shot(p,"tabs-many")
            tabs=p.locator(".tab:visible");print("tabs",tabs.count())
            if tabs.count()>1:
                tabs.first.click();p.wait_for_timeout(800);print("tab1 click active",act(p))
                for k in ["ArrowRight","ArrowRight","End","Home"]:
                    p.keyboard.press(k);p.wait_for_timeout(350);print("tabkey",k,act(p));dump(p,f"tabkey-{k}")
                # close current tab via its close btn
                cb=p.locator(".tab.active .tab-close:visible,.tab[aria-selected=true] button:visible")
                print("tab close btns",cb.count())
                if cb.count():
                    cb.first.click();p.wait_for_timeout(900);dump(p,"tab-closed");print("after close active",act(p))
            # back to chat tab
            ct=p.locator("#mainTab:visible,.tab:has-text('Chat'):visible")
            if ct.count():ct.first.click();p.wait_for_timeout(900);dump(p,"back-chat-tab")
        # chat item click focus + search persistence
        items=p.locator(".chat-item:visible");print("items",items.count())
        s=p.locator("#searchChats:visible")
        if s.count() and items.count():
            s.click();p.keyboard.type("gravity");p.wait_for_timeout(900);dump(p,"search-gravity")
            items=p.locator(".chat-item:visible")
            if items.count():
                items.first.click();p.wait_for_timeout(1000);dump(p,"search-click-open");print("active",act(p))
        # rename chat
        mb=p.locator(".chat-item .chat-item-menu-btn:visible")
        if mb.count():
            mb.first.click();p.wait_for_timeout(600)
            rn=p.locator("button:has-text('Rename'):visible")
            print("rename btn",rn.count())
            if rn.count():
                rn.first.click();p.wait_for_timeout(700);dump(p,"rename-open");shot(p,"rename")
                print("rename active",act(p),p.evaluate("()=>document.activeElement?.value"))
                p.keyboard.press("Escape");p.wait_for_timeout(500);print("rename esc",act(p));dump(p,"rename-esc")
        # edit message focus return
        ed=p.locator(".msg.user .msg-actions button:has-text('Edit'):visible")
        if ed.count():
            ed.last.scroll_into_view_if_needed();ed.last.hover();p.wait_for_timeout(300);ed.last.click();p.wait_for_timeout(600)
            print("edit active",act(p))
            p.keyboard.press("Escape");p.wait_for_timeout(500);print("edit esc active",act(p))
        # regenerate focus
        rg=p.locator(".msg .msg-actions button:has-text('Regenerate'):visible")
        if rg.count():
            rg.last.scroll_into_view_if_needed();rg.last.hover();p.wait_for_timeout(300);rg.last.click();p.wait_for_timeout(800)
            print("regen active",act(p));wait_done(p);p.wait_for_timeout(600);print("regen done active",act(p))
        print("errs",errs);c.close();browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS;harness.run=run;harness.main()
