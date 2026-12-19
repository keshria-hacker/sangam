"""FIX33-A hunt probe: welcome/login, sidebar, tabs, composer, messages."""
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

GEO = r"""(sels) => { const out={};
 for(const [k,s] of Object.entries(sels)){
  out[k]=[...document.querySelectorAll(s)].filter(el=>{try{return el.checkVisibility()}catch(e){return false}})
   .slice(0,40).map(el=>{const r=el.getBoundingClientRect(),st=getComputedStyle(el);
    return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
     right:Math.round(r.right),bottom:Math.round(r.bottom),font:st.fontSize,lh:st.lineHeight,
     color:st.color,bg:st.backgroundColor,opacity:st.opacity,overflowX:st.overflowX,overflowY:st.overflowY,
     scrollH:el.scrollHeight,clientH:el.clientHeight,scrollW:el.scrollWidth,clientW:el.clientWidth,
     text:(el.innerText||el.getAttribute('aria-label')||el.placeholder||el.value||'').trim().replace(/\s+/g,' ').slice(0,80),
     cls:(el.className||'').toString().slice(0,60),id:el.id,disabled:!!el.disabled,
     expanded:el.getAttribute('aria-expanded'),selected:el.getAttribute('aria-selected'),
     role:el.getAttribute('role'),tabindex:el.getAttribute('tabindex'),
     title:el.getAttribute('title'),aria:el.getAttribute('aria-label')};});}
 out.vw=innerWidth; out.vh=innerHeight; out.overflow=document.documentElement.scrollWidth-innerWidth;
 out.active=document.activeElement?.id||(document.activeElement?.className||'').toString().slice(0,60);
 out.activeText=(document.activeElement?.innerText||document.activeElement?.getAttribute?.('aria-label')||document.activeElement?.placeholder||'').trim().slice(0,60);
 return out;}"""

SELS = {
 "welcome":"#welcomeScreen, .welcome-screen, [class*=welcome]",
 "welcomeKids":"#welcomeScreen button, #welcomeScreen h1, #welcomeScreen p, .welcome-screen button",
 "auth":"#authOverlay, .auth-card, #authForm",
 "authKids":"#authOverlay input, #authOverlay button, #authOverlay a, #authOverlay label, #authOverlay h1, #authOverlay h2, #authError, .auth-error",
 "sidebar":"#sidebar, .sidebar, aside",
 "sideKids":"#sidebar button, #sidebar input, #sidebar a, .sidebar button",
 "chatItems":".chat-item",
 "chatItemKids":".chat-item button, .chat-item .chat-item-title",
 "tabs":".tab, [role=tab]",
 "tabBar":"#tabBar, .tab-bar, .tabs-bar",
 "composer":"#composer","input":"#messageInput",
 "controls":"#composer .composer-controls button, #composer .composer-controls select",
 "send":"#sendBtn","msgs":".msg","msgActions":".msg .msg-actions button",
 "suggest":".suggestion-card, .welcome-suggestion, [class*=starter]",
 "toasts":".toast, [class*=toast]",
 "menus":"[role=menu]:not([hidden]), .dropdown-menu:not(.hidden), .composer-popover:not(.hidden), .model-selector.open #modelDropdown, #composerMore:not(.hidden)",
 "menuKids":"[role=menu] button, .dropdown-menu button, .composer-popover button, #modelDropdown button, #composerMore button",
 "profile":"#profileBtn, .profile-btn, [class*=profile] button",
 "scrollBtn":"#scrollBottomBtn",
 "headKids":"header button, .chat-header button, #chatHeader button",
}
def dump(p,label):
    print(f"\n-- {label}"); print(json.dumps(p.evaluate(GEO,SELS)))
def shot(p,name):
    try: p.screenshot(path=str(SHOTS/f"{name}.png"))
    except Exception as e: print("shot err",name,str(e)[:80])

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix33a","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w,h,**kw):
            c=browser.new_context(viewport={"width":w,"height":h},service_workers="block",**kw)
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            c.add_init_script(base.CLS_INIT)
            p=c.new_page(); errs=[]
            p.on("pageerror",lambda e:errs.append(str(e)[:160]))
            return c,p,errs
        # --- logged out welcome/login various sizes
        for (w,h) in [(1440,900),(390,844),(320,700),(800,400)]:
            c,p,errs=ctx(w,h,has_touch=(w<500),is_mobile=(w<500))
            p.goto(furl,wait_until="domcontentloaded",timeout=60000); p.wait_for_timeout(1800)
            dump(p,f"loggedout {w}x{h}"); shot(p,f"loggedout-{w}")
            # tab walk first 12
            seq=[]
            for i in range(12):
                p.keyboard.press("Tab"); p.wait_for_timeout(120)
                seq.append(p.evaluate("()=> (document.activeElement?.id||document.activeElement?.className||document.activeElement?.tagName)+':'+((document.activeElement?.innerText||document.activeElement?.getAttribute?.('aria-label')||document.activeElement?.placeholder||'').trim().slice(0,40))"))
            print("tabwalk",w,seq)
            # begin -> login form, wrong password
            try:
                p.get_by_role("button",name="Begin").click(); p.wait_for_timeout(600)
                dump(p,f"login {w}x{h}"); shot(p,f"login-{w}")
                # empty submit
                p.locator("#authSubmit").click(); p.wait_for_timeout(600)
                dump(p,f"login-empty-submit {w}")
                p.locator("#authUsername").fill("fix33a")
                p.locator("#authPassword").fill("Wrong-Password-123")
                p.locator("#authSubmit").click(); p.wait_for_timeout(1500)
                dump(p,f"login-wrong {w}"); shot(p,f"login-wrong-{w}")
                # caps / spaces username, show password existence
                print("pw type/show", p.evaluate("()=>({t:document.querySelector('#authPassword')?.type, show:[...document.querySelectorAll('#authOverlay button')].map(b=>b.innerText||b.getAttribute('aria-label'))})"))
            except Exception as e: print("login flow err",w,str(e)[:200])
            print("errs",errs); c.close()

        # --- logged in desktop deep
        c,p,errs=ctx(1440,900)
        f26.login(p,furl,user="fix33a"); p.wait_for_timeout(1200)
        dump(p,"empty desktop"); shot(p,"empty-desktop")
        # create several chats with long titles via sending
        for i,msg in enumerate([
            "Explain photosynthesis in detail with steps and examples for a school student please",
            "Write a very long title test "+"supercalifragilisticexpialidocious "*4,
            "What is 2+2?"]):
            p.locator("#messageInput").click(); p.keyboard.type(msg)
            p.keyboard.press("Enter"); wait_done(p); p.wait_for_timeout(800)
            if i<2:
                # new chat
                nb=p.locator("#newChatBtn:visible, .sidebar button:has-text('New chat'):visible")
                print("newchat count",nb.count())
                if nb.count(): nb.first.click(); p.wait_for_timeout(900)
        dump(p,"after 3 chats"); shot(p,"chats-desktop")
        # sidebar search: no results, clear, escape
        s=p.locator("#searchChats")
        if s.count():
            s.click(); p.keyboard.type("zzzznope"); p.wait_for_timeout(900)
            dump(p,"search-noresults"); shot(p,"search-none")
            p.keyboard.press("Escape"); p.wait_for_timeout(500); dump(p,"search-escape")
            s.click(); p.keyboard.type("photo"); p.wait_for_timeout(900); dump(p,"search-photo")
            p.keyboard.press("ArrowDown"); p.wait_for_timeout(400); dump(p,"search-arrowdown")
            p.keyboard.press("Enter"); p.wait_for_timeout(900); dump(p,"search-enter-open")
        # chat item menu keyboard
        items=p.locator(".chat-item")
        print("chat items",items.count())
        if items.count():
            items.first.hover(); p.wait_for_timeout(400)
            mb=p.locator(".chat-item .chat-item-menu-btn")
            print("menu btns",mb.count())
            if mb.count():
                mb.first.click(); p.wait_for_timeout(600); dump(p,"chatitem-menu"); shot(p,"chatitem-menu")
                p.keyboard.press("ArrowDown"); p.wait_for_timeout(300); dump(p,"chatitem-menu-arrow")
                p.keyboard.press("Escape"); p.wait_for_timeout(400); dump(p,"chatitem-menu-esc")
        # tabs: open features via More / sidebar? list tab controls, open several surfaces if buttons exist
        dump(p,"tabs-state")
        # composer menus: model, more, slash, @
        for label,sel in [("model","#modelSelectorBtn"),("more","button[aria-label*='More'], #moreBtn")]:
            b=p.locator(sel)
            print(label,"count",b.count(), [b.nth(i).is_visible() for i in range(min(b.count(),3))])
            if b.count() and b.first.is_visible():
                b.first.click(); p.wait_for_timeout(700); dump(p,f"menu-{label}"); shot(p,f"menu-{label}")
                # arrow walk + typeahead?
                for k in ["ArrowDown","ArrowDown","ArrowUp","End","Home"]:
                    p.keyboard.press(k); p.wait_for_timeout(200)
                    print(label,k,p.evaluate("()=>document.activeElement?.innerText?.trim().slice(0,50)||document.activeElement?.id"))
                p.keyboard.press("Escape"); p.wait_for_timeout(400); dump(p,f"menu-{label}-esc")
        # slash menu wrap-around
        p.locator("#messageInput").click(); p.keyboard.type("/"); p.wait_for_timeout(700)
        dump(p,"slash-open"); shot(p,"slash")
        for k in ["ArrowUp","ArrowDown","ArrowDown"]:
            p.keyboard.press(k); p.wait_for_timeout(250); dump(p,f"slash-{k}")
        p.keyboard.press("Escape"); p.wait_for_timeout(300)
        print("after slash esc input=",repr(p.locator("#messageInput").input_value()))
        p.locator("#messageInput").fill("")
        # @ menu
        p.locator("#messageInput").click(); p.keyboard.type("@"); p.wait_for_timeout(700)
        dump(p,"at-open"); p.keyboard.press("Escape"); p.wait_for_timeout(300)
        print("after @ esc input=",repr(p.locator("#messageInput").input_value()))
        p.locator("#messageInput").fill("")
        # message actions: tab to them, copy feedback
        acts=p.locator(".msg .msg-actions button")
        print("msg action btns",acts.count())
        if acts.count():
            acts.first.focus(); p.wait_for_timeout(400); dump(p,"msgaction-focused")
        # sidebar collapse toggle
        tog=p.locator("#sidebarToggle, button[aria-label*='sidebar' i], button[aria-label*='Collapse'], button[aria-label*='menu' i]")
        print("sidebar toggles",tog.count(),[ (tog.nth(i).get_attribute("aria-label"),tog.nth(i).is_visible()) for i in range(min(tog.count(),5))])
        if tog.count() and tog.first.is_visible():
            tog.first.click(); p.wait_for_timeout(700); dump(p,"sidebar-collapsed"); shot(p,"collapsed")
            # tab walk collapsed
            seq=[]
            for i in range(10):
                p.keyboard.press("Tab"); p.wait_for_timeout(120)
                seq.append(p.evaluate("()=> (document.activeElement?.id||document.activeElement?.className||'')+':'+((document.activeElement?.innerText||document.activeElement?.getAttribute?.('aria-label')||'').trim().slice(0,40))"))
            print("collapsed tabwalk",seq)
            tog.first.click(); p.wait_for_timeout(700); dump(p,"sidebar-expanded-again")
        # narrow widths logged in
        for (w,h) in [(768,900),(641,800),(640,800),(480,800),(401,800),(320,700)]:
            p.set_viewport_size({"width":w,"height":h}); p.wait_for_timeout(800)
            dump(p,f"width {w}"); shot(p,f"width-{w}")
        print("desktop errs",errs); c.close()

        # phone logged in
        c,p,errs=ctx(390,844,has_touch=True,is_mobile=True)
        f26.login(p,furl,user="fix33a"); p.wait_for_timeout(1200)
        dump(p,"phone empty"); shot(p,"phone-empty")
        # open sidebar drawer on phone?
        tog=p.locator("button[aria-label*='menu' i], button[aria-label*='sidebar' i], #sidebarToggle, .mobile-menu-btn")
        print("phone toggles",tog.count(),[(tog.nth(i).get_attribute("aria-label"),tog.nth(i).is_visible()) for i in range(min(tog.count(),5))])
        if tog.count() and tog.first.is_visible():
            tog.first.click(); p.wait_for_timeout(800); dump(p,"phone drawer"); shot(p,"phone-drawer")
            p.keyboard.press("Escape"); p.wait_for_timeout(500); dump(p,"phone drawer esc")
        print("phone errs",errs); c.close(); browser.close()

if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
