"""FIX33-A after-probe: instant welcome, focus hand-offs, guards."""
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
  const r=el.getBoundingClientRect();return{x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height)}};
 return{welcome:b(q('#welcomeScreen')),composer:b(q('#composer')),
 msgs:document.querySelectorAll('.msg').length,
 items:[...document.querySelectorAll('.chat-item')].filter(e=>e.checkVisibility()).length,
 active:(document.activeElement?.id||document.activeElement?.className||'body'),
 search:q('#searchChats')?.value,overflow:document.documentElement.scrollWidth-innerWidth}}"""
def dump(p,label):print(label,json.dumps(p.evaluate(STATE)))
def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix33d","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        f26.login(p,furl,user="fix33d");p.wait_for_timeout(1200);dump(p,"empty")
        # suggestion card focus
        sc=p.locator(".suggestion-card:visible")
        sc.nth(3).click();p.wait_for_timeout(700);dump(p,"suggestion-clicked")
        wait_done(p);p.wait_for_timeout(2500);dump(p,"suggestion-done")
        # follow-up chip focus
        chips=p.locator(".chat-followup-chip:visible");print("chips",chips.count())
        if chips.count():
            chips.first.click();p.wait_for_timeout(700);dump(p,"chip-clicked")
            wait_done(p);p.wait_for_timeout(800);dump(p,"chip-done")
        # new chat + instant welcome
        nb=p.locator(".sidebar button:has-text('New chat'):visible");nb.first.click();p.wait_for_timeout(1000)
        dump(p,"new-empty")
        p.locator("#messageInput").click();p.keyboard.type("What is 2+2?");p.keyboard.press("Enter")
        p.wait_for_timeout(1500);dump(p,"after-instant")
        p.screenshot(path=str(SHOTS/"after-instant.png"))
        p.locator("#messageInput").click();p.keyboard.type("Explain gravity simply please");p.keyboard.press("Enter")
        wait_done(p);p.wait_for_timeout(800);dump(p,"after-normal")
        # search open: clears filter, focus composer
        s=p.locator("#searchChats:visible");s.click();p.keyboard.type("gravity");p.wait_for_timeout(1000)
        dump(p,"searching")
        items=p.locator(".chat-item:visible");print("search items",items.count())
        if items.count():
            items.first.click();p.wait_for_timeout(1500);dump(p,"search-opened")
        # rename escape + enter focus, aria-label
        mb=p.locator(".chat-item .chat-item-menu-btn:visible")
        if mb.count():
            mb.first.click();p.wait_for_timeout(600)
            p.locator("button:has-text('Rename'):visible").first.click();p.wait_for_timeout(600)
            print("rename aria",p.locator(".chat-rename-input").get_attribute("aria-label"))
            dump(p,"rename-open")
            p.keyboard.press("Escape");p.wait_for_timeout(600);dump(p,"rename-esc")
            mb=p.locator(".chat-item .chat-item-menu-btn:visible");mb.first.hover();p.wait_for_timeout(300);mb.first.click();p.wait_for_timeout(600)
            p.locator("button:has-text('Rename'):visible").first.click();p.wait_for_timeout(600)
            p.keyboard.type("Gravity chat");p.keyboard.press("Enter");p.wait_for_timeout(900);dump(p,"rename-enter");print("titles",p.evaluate("()=>[...document.querySelectorAll('.chat-item-title')].map(e=>e.textContent)"))
        # tab picker mouse pick focus
        ta=p.locator("#tabAdd:visible");ta.first.click();p.wait_for_timeout(900)
        opts=p.locator("[data-new-chat-workspace]:visible");print("picker newchat",opts.count())
        if opts.count():
            opts.first.click();p.wait_for_timeout(1200);dump(p,"tab-picked-mouse")
        print("errs",errs);c.close()
        # phone guard
        c=browser.new_context(viewport={"width":390,"height":844},service_workers="block",has_touch=True,is_mobile=True)
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        f26.login(p,furl,user="fix33d");p.wait_for_timeout(1200);dump(p,"phone-empty")
        p.locator("#messageInput").click();p.keyboard.type("What is 3+3?")
        p.locator("#sendBtn").click();p.wait_for_timeout(1500);dump(p,"phone-instant")
        p.screenshot(path=str(SHOTS/"after-phone-instant.png"))
        print("phone errs",errs);c.close();browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS;harness.run=run;harness.main()
