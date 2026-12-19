"""FIX33-A hunt probe B: composer surfaces, tabs, sidebar collapse, profile, draft, scroll."""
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
VIS = """(sels)=>{const out={};for(const[k,s]of Object.entries(sels)){
 out[k]=[...document.querySelectorAll(s)].filter(el=>el.checkVisibility({checkVisibilityCSS:true,checkOpacity:true}))
 .slice(0,40).map(el=>{const r=el.getBoundingClientRect(),st=getComputedStyle(el);
  return{x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),right:Math.round(r.right),bottom:Math.round(r.bottom),
  font:st.fontSize,opacity:st.opacity,text:(el.innerText||el.getAttribute('aria-label')||el.placeholder||'').trim().replace(/\\s+/g,' ').slice(0,70),
  cls:(el.className||'').toString().slice(0,50),id:el.id,disabled:!!el.disabled,expanded:el.getAttribute('aria-expanded'),
  selected:el.getAttribute('aria-selected'),tabindex:el.getAttribute('tabindex'),aria:el.getAttribute('aria-label'),title:el.getAttribute('title')}})}
 out.vw=innerWidth;out.vh=innerHeight;out.overflow=document.documentElement.scrollWidth-innerWidth;
 out.active=document.activeElement?.id||(document.activeElement?.className||'').toString().slice(0,50);
 out.activeText=(document.activeElement?.innerText||document.activeElement?.getAttribute?.('aria-label')||document.activeElement?.placeholder||'').trim().slice(0,60);
 out.input=document.querySelector('#messageInput')?.value; out.search=document.querySelector('#searchChats')?.value;
 return out}"""
SELS={"composer":"#composer","controls":"#composer .composer-controls > button, #composer .composer-controls .model-selector-btn",
 "more":"#composerMore","moreKids":"#composerMore button, #composerMore label, #composerMore select, #composerMore input",
 "sources":"#notebookSourcePicker","sourcesKids":"#notebookSourcePicker button, #notebookSourcePicker input, #notebookSourcePicker label",
 "format":"#composerFormatBar","formatKids":"#composerFormatBar button",
 "tabs":".tab","tabKids":".tab button, .tab [role=tab]","tabBar":"#tabBar,.tab-bar,.tabs-bar,.tabs-container",
 "newTab":"#newTabBtn,.new-tab-btn,button[aria-label*='New tab']",
 "sidebar":"#sidebar","sideKids":"#sidebar button, #sidebar input","chatItems":".chat-item",
 "profileMenu":"[class*=profile-menu],[id*=profileMenu],[role=menu]",
 "profileKids":"[class*=profile-menu] button,[id*=profileMenu] button,[role=menu] button,[role=menuitem]",
 "menus":"[role=menu],.dropdown-menu,.context-menu,.chat-item-menu,.msg-more-menu",
 "menuKids":"[role=menu] button,.dropdown-menu button,.context-menu button,.chat-item-menu button,.msg-more-menu button,[role=menuitem]",
 "filters":"[class*=filter-menu],[id*=filterMenu],[class*=history-filter]",
 "filterKids":"[class*=filter] button",
 "msgs":".msg","msgActions":".msg .msg-actions button","scrollBtn":"#scrollBottomBtn",
 "toasts":".toast","headKids":"header button,.chat-header button,.chat-tools button,[class*=chat-toolbar] button",
 "suggest":".suggestion-card","palette":"[class*=palette]:not(.hidden),#commandPalette",
 "paletteKids":"#commandPalette button,#commandPalette input,[class*=palette] button"}
def dump(p,label): print(f"\n-- {label}"); print(json.dumps(p.evaluate(VIS,SELS)))
def shot(p,name):
    try:p.screenshot(path=str(SHOTS/f"{name}.png"))
    except Exception as e:print("shot",name,str(e)[:80])
def act(p): return p.evaluate("()=>(document.activeElement?.id||document.activeElement?.className||'')+':'+((document.activeElement?.innerText||document.activeElement?.getAttribute?.('aria-label')||document.activeElement?.placeholder||'').trim().slice(0,60))")

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix33b","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        c.add_init_script(base.CLS_INIT)
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        f26.login(p,furl,user="fix33b");p.wait_for_timeout(1200)
        # suggestion card behaviour
        sc=p.locator(".suggestion-card:visible")
        print("suggestions",sc.count())
        if sc.count():
            sc.first.click();p.wait_for_timeout(1500);dump(p,"after-suggestion-click");shot(p,"suggestion")
            wait_done(p);p.wait_for_timeout(600)
        # composer More proper
        for label,sel in [("more","#composerMoreBtn"),("sources","#sourcesBtn")]:
            b=p.locator(sel);print(label,b.count(),b.first.is_visible() if b.count() else None)
            if b.count():
                b.first.click();p.wait_for_timeout(800);dump(p,f"composer-{label}");shot(p,f"composer-{label}")
                for k in ["ArrowDown","ArrowDown","End","Home","Tab"]:
                    p.keyboard.press(k);p.wait_for_timeout(250);print(label,k,act(p))
                p.keyboard.press("Escape");p.wait_for_timeout(400);print(label,"esc",act(p))
                dump(p,f"composer-{label}-esc")
        # Format bar buttons tab order / tooltips
        fb=p.locator("#composer button:has-text('Format'):visible")
        print("format btn",fb.count())
        if fb.count():
            fb.first.click();p.wait_for_timeout(600);dump(p,"format-open");shot(p,"format-open")
            p.keyboard.press("Escape");p.wait_for_timeout(400)
        # token counter dialog
        p.locator("#messageInput").click();p.keyboard.type("hello world this is a token test "*3);p.wait_for_timeout(700)
        tc=p.locator("#tokenCounter:visible");print("token",tc.count(),tc.first.inner_text() if tc.count() else "")
        if tc.count():
            tc.first.click();p.wait_for_timeout(700);dump(p,"token-dialog");shot(p,"token-dialog")
            p.keyboard.press("Escape");p.wait_for_timeout(400);print("token esc",act(p))
        # draft survives chat switch
        p.locator("#messageInput").fill("DRAFT-KEEP-ME please");p.wait_for_timeout(900)
        items=p.locator(".chat-item:visible");print("items for draft",items.count())
        nb=p.locator(".sidebar button:has-text('New chat'):visible")
        if nb.count():
            nb.first.click();p.wait_for_timeout(1000);dump(p,"newchat-with-draft-elsewhere")
            items=p.locator(".chat-item:visible");print("items after new",items.count())
            if items.count():
                items.first.click();p.wait_for_timeout(1000);dump(p,"back-to-draft-chat")
        p.locator("#messageInput").fill("");p.wait_for_timeout(500)
        # sidebar filters
        f=p.locator("#chatHistoryFilters:visible")
        if f.count():
            f.first.click();p.wait_for_timeout(700);dump(p,"filters-open");shot(p,"filters")
            for k in ["ArrowDown","End","Home"]:
                p.keyboard.press(k);p.wait_for_timeout(200);print("filters",k,act(p))
            p.keyboard.press("Escape");p.wait_for_timeout(400);print("filters esc",act(p))
        # profile menu
        prof=p.locator("#profileSection:visible")
        print("profile",prof.count())
        if prof.count():
            prof.first.click();p.wait_for_timeout(800);dump(p,"profile-open");shot(p,"profile")
            for k in ["ArrowDown","ArrowDown","End","Home"]:
                p.keyboard.press(k);p.wait_for_timeout(200);print("profile",k,act(p))
            p.keyboard.press("Escape");p.wait_for_timeout(400);print("profile esc",act(p));dump(p,"profile-esc")
        # sidebar collapse (visible toggle)
        tog=p.locator("button[aria-label='Close sidebar']:visible")
        print("collapse tog",tog.count())
        if tog.count():
            tog.first.click();p.wait_for_timeout(800);dump(p,"collapsed");shot(p,"collapsed")
            seq=[]
            p.evaluate("()=>document.body.focus()")
            for i in range(14):
                p.keyboard.press("Tab");p.wait_for_timeout(130);seq.append(act(p))
            print("collapsed tabwalk",seq)
            # expand again: find visible toggle
            tog2=p.locator("button[aria-label*='sidebar' i]:visible, button[aria-label*='Open menu']:visible")
            print("expand candidates",tog2.count(),[tog2.nth(i).get_attribute("aria-label") for i in range(tog2.count())])
            if tog2.count(): tog2.first.click();p.wait_for_timeout(800);dump(p,"expanded-again")
        # tabs: new tab button, open several
        dump(p,"tabs-before")
        nt=p.locator("#newTabBtn:visible,.new-tab-btn:visible,button[aria-label*='New tab']:visible")
        print("newtab",nt.count(),[nt.nth(i).get_attribute("aria-label") for i in range(min(nt.count(),3))])
        if nt.count():
            for i in range(3):
                nt.first.click();p.wait_for_timeout(900);dump(p,f"newtab-{i}");shot(p,f"newtab-{i}")
                # if a picker opened, pick first feature-ish button
                print(" after newtab active",act(p))
        dump(p,"tabs-after")
        # tab keyboard: focus first tab, arrows, delete/close key?
        tabs=p.locator(".tab:visible");print("tabs visible",tabs.count())
        if tabs.count():
            tabs.first.click();p.wait_for_timeout(600)
            for k in ["ArrowRight","ArrowRight","ArrowLeft","End","Home"]:
                p.keyboard.press(k);p.wait_for_timeout(300);print("tabkey",k,act(p))
            dump(p,"tabs-keyboard")
        # many messages scroll behaviour
        p.locator("#messageInput").click()
        for i in range(6):
            p.keyboard.type(f"Question number {i} about topic {i} please explain")
            p.keyboard.press("Enter");wait_done(p);p.wait_for_timeout(400)
            p.locator("#messageInput").click()
        dump(p,"many-msgs")
        print("scroll info",p.evaluate("()=>{const s=document.querySelector('#chatScroll')||document.querySelector('.chat-scroll')||document.querySelector('.messages')?.parentElement;return s?{cls:s.className,id:s.id,top:s.scrollTop,h:s.scrollHeight,ch:s.clientHeight}:null}"))
        p.evaluate("()=>{const s=document.querySelector('#chatScroll')||document.querySelector('.messages')?.parentElement;if(s)s.scrollTop=0}")
        p.wait_for_timeout(800);dump(p,"scrolled-top");shot(p,"scrolled-top")
        sb=p.locator("#scrollBottomBtn:visible");print("scrollbtn",sb.count())
        if sb.count():
            sb.first.click();p.wait_for_timeout(900);dump(p,"after-scroll-bottom")
        # message More menu
        mm=p.locator(".msg .msg-actions button:has-text('More'):visible")
        print("msg more",mm.count())
        if mm.count():
            mm.last.scroll_into_view_if_needed();mm.last.hover();p.wait_for_timeout(300);mm.last.click();p.wait_for_timeout(700)
            dump(p,"msg-more-open");shot(p,"msg-more")
            for k in ["ArrowDown","End","Home"]:
                p.keyboard.press(k);p.wait_for_timeout(200);print("msgmore",k,act(p))
            p.keyboard.press("Escape");p.wait_for_timeout(400);print("msgmore esc",act(p))
        # copy feedback
        cp=p.locator(".msg .msg-actions button:has-text('Copy'):visible")
        if cp.count():
            cp.last.scroll_into_view_if_needed();cp.last.hover();p.wait_for_timeout(300);cp.last.click();p.wait_for_timeout(700)
            dump(p,"after-copy")
        # dark theme
        th=p.locator("button[aria-label*='theme' i]:visible")
        print("theme btns",th.count())
        if th.count():
            th.first.click();p.wait_for_timeout(900);dump(p,"dark");shot(p,"dark")
            th.first.click();p.wait_for_timeout(700)
        print("errs",errs);c.close();browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS;harness.run=run;harness.main()
