"""FIX24-UI probe: broad desktop hunt (sidebar/tabs/dialogs/settings/tools).

Real backend + Chromium via probe_fix11 harness. Screenshots internal
only (/tmp/s24). Run:
  ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix24_ui.py
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F24_SHOTS", "/tmp/s24")); SHOTS.mkdir(parents=True, exist_ok=True)

GEO = r"""(sels) => { const out={};
 for(const [k,s] of Object.entries(sels)){
  out[k]=[...document.querySelectorAll(s)].filter(el=>el.checkVisibility&&el.checkVisibility()&&getComputedStyle(el).opacity!=='0')
   .slice(0,40).map(el=>{const r=el.getBoundingClientRect(),st=getComputedStyle(el);
    return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
     right:Math.round(r.right),bottom:Math.round(r.bottom),font:st.fontSize,lh:st.lineHeight,
     radius:st.borderRadius,pad:st.padding,
     scrollH:el.scrollHeight,clientH:el.clientHeight,scrollW:el.scrollWidth,clientW:el.clientWidth,
     text:(el.innerText||el.getAttribute('aria-label')||el.placeholder||'').trim().replace(/\s+/g,' ').slice(0,50),
     cls:(el.className||'').toString().slice(0,44),id:el.id};});}
 out.vw=innerWidth; out.vh=innerHeight; out.overflow=document.documentElement.scrollWidth-innerWidth;
 out.active=document.activeElement?.id||(document.activeElement?.className||'').toString().slice(0,40); return out;}"""

# Generic audit: tiny/short controls, tiny type, clipped text, off-viewport.
AUDIT = r"""() => {
 const vis=el=>{try{const r=el.getBoundingClientRect();
   return el.checkVisibility()&&r.width>0&&r.height>0&&!el.closest('[aria-hidden="true"],[inert],.sr-only')
     &&getComputedStyle(el).opacity!=='0';}catch(e){return false;}};
 const name=el=>(el.getAttribute('aria-label')||el.innerText||el.value||el.placeholder||el.title||'')
   .trim().replace(/\s+/g,' ').slice(0,42);
 const short=[],tinyType=[],clipped=[],offscreen=[],seen=new Set();
 for(const el of document.querySelectorAll('button,input,select,textarea,a[href],[role=button],[role=tab],[role=menuitem],label')){
   if(!vis(el)||el.closest('svg'))continue;
   const r=el.getBoundingClientRect(),st=getComputedStyle(el);
   const key=(el.id||el.className)+'|'+name(el); if(seen.has(key))continue; seen.add(key);
   const d={id:el.id,cls:(el.className||'').toString().slice(0,36),text:name(el),
     x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),font:st.fontSize};
   if(r.height<32&&el.tagName!=='LABEL')short.push(d);
   if(parseFloat(st.fontSize)<12)tinyType.push(d);
   if(el.scrollWidth>el.clientWidth+2&&st.overflowX==='visible'&&el.children.length===0)clipped.push(d);
   if(r.right>innerWidth+1||r.x<-1)offscreen.push(d);
 }
 return {short:short.slice(0,36),tinyType:tinyType.slice(0,24),clipped:clipped.slice(0,20),
   offscreen:offscreen.slice(0,20),overflow:document.documentElement.scrollWidth-innerWidth};}"""

def dump(p,label,sels):
    print(f"\n-- {label}"); print(json.dumps(p.evaluate(GEO,sels)))
def audit(p,label):
    print(f"\n== AUDIT {label}"); print(json.dumps(p.evaluate(AUDIT)))
def shot(p,name):
    try: p.screenshot(path=str(SHOTS/f"{name}.png"))
    except Exception as e: print("shot err",name,str(e)[:80])

CHROME={"sidebar":"#sidebar","sideKids":"#sidebar button,#sidebar input,#sidebar .chat-history-item,#profileSection",
 "tabStrip":"#tabStrip","tabs":"#tabStrip .tab,#tabStrip button","tabAdd":"#tabAdd",
 "composer":"#composer","input":"#messageInput","welcome":"#welcomeScreen",
 "welcomeKids":"#welcomeScreen h1,#welcomeScreen h2,#welcomeScreen button,#welcomeScreen .suggestion-card,#welcomeScreen .kbd",
 "header":"header,.chat-header,.topbar","headerKids":"header button,.chat-header button",
 "msgs":".msg","scrollBottom":"#scrollBottomBtn","toast":"#toastContainer > *",
 "dialog":"dialog[open],.modal:not(.hidden),[role=dialog]:not(.hidden)",
 "dialogKids":"dialog[open] button,dialog[open] input,dialog[open] select,dialog[open] h2,dialog[open] h3",
 "profile":"#profilePopup","profileKids":"#profilePopup button,#profilePopup a",
 "notif":"#notificationsPanel","notifKids":"#notificationsPanel button,#notificationsPanel h2,#notificationsPanel h3",
 "shortcuts":"#shortcutsOverlay","shortcutKids":"#shortcutsOverlay button,#shortcutsOverlay h2,#shortcutsOverlay kbd",
 "fileChips":"#fileChips","chipKids":"#fileChips > *","chipBtns":"#fileChips button",
 "toolView":"#toolView","toolTitle":"#toolViewTitle","toolKids":"#toolViewBody button,#toolViewBody input,#toolViewBody select,#toolViewBody h1,#toolViewBody h2,#toolViewBody h3",
 "settingsKids":".settings-nav button,.settings-section h2,.settings-section h3,.settings-row",
 "palette":".command-palette,.palette-modal","paletteKids":".command-palette button,.command-palette input",
 "telling":"#tellingStrip","approval":"#approvalStrip","conn":"#connPulse"}

def login(p,furl,user="fix24ui"):
    p.goto(furl,wait_until="domcontentloaded",timeout=60000); p.wait_for_timeout(1400)
    if p.locator("#messageInput").is_visible() and not p.locator("#authOverlay").is_visible():
        p.keyboard.press("Escape"); p.wait_for_timeout(300); return
    try: p.get_by_role("button",name="Begin").click(); p.wait_for_timeout(500)
    except Exception: pass
    p.locator("#authUsername").fill(user); p.locator("#authPassword").fill("Probe-Test-Password-123")
    p.locator("#authSubmit").click(); p.wait_for_timeout(2800)

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix24ui","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        # ---- desktop 1440 main hunt
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page(); errs=[]
        p.on("pageerror",lambda e:errs.append(str(e)[:140]))
        # welcome + login + forgot
        p.goto(furl,wait_until="domcontentloaded",timeout=60000); p.wait_for_timeout(1600)
        dump(p,"welcome",CHROME); audit(p,"welcome"); shot(p,"welcome")
        try:
            p.get_by_role("button",name="Begin").click(); p.wait_for_timeout(600)
            dump(p,"login",{"overlay":"#authOverlay","kids":"#authOverlay button,#authOverlay input,#authOverlay h1,#authOverlay h2,#authOverlay a,#authOverlay label"})
            audit(p,"login"); shot(p,"login")
            p.locator("#authForgotLink").click(); p.wait_for_timeout(600)
            dump(p,"forgot",{"kids":"#authOverlay button,#authOverlay input,#authOverlay h1,#authOverlay h2,#authOverlay a,#authOverlay label"})
            audit(p,"forgot"); shot(p,"forgot")
            p.locator("#authForgotBack").click(); p.wait_for_timeout(500)
        except Exception as e: print("auth err",str(e)[:140])
        login(p,furl)
        print("after login errs",errs)
        dump(p,"empty-chat",CHROME); audit(p,"empty-chat"); shot(p,"empty")
        # attachment chips: long names, several files
        try:
            (SHOTS/"a-very-long-report-name-for-the-quarterly-review-final-v2.txt").write_text("hello "*200)
            (SHOTS/"notes.md").write_text("# notes\n")
            (SHOTS/"data.csv").write_text("a,b\n1,2\n")
            p.locator("#fileInput").set_input_files([
                str(SHOTS/"a-very-long-report-name-for-the-quarterly-review-final-v2.txt"),
                str(SHOTS/"notes.md"),str(SHOTS/"data.csv")])
            p.wait_for_timeout(1200)
            dump(p,"chips",CHROME); audit(p,"chips"); shot(p,"chips")
            # remove middle chip
            btns=p.locator("#fileChips button")
            print("chip btns",btns.count())
            if btns.count()>1: btns.nth(1).click(); p.wait_for_timeout(500); dump(p,"chips-after-remove",CHROME)
        except Exception as e: print("chips err",str(e)[:160])
        # send a message (with remaining chips) then another plain
        try:
            p.locator("#messageInput").click(); p.keyboard.type("Say hello in one short line")
            p.keyboard.press("Enter"); p.wait_for_timeout(9000)
            dump(p,"msgs",CHROME); audit(p,"msgs"); shot(p,"msgs")
            p.locator("#messageInput").click(); p.keyboard.type("And one more short line please")
            p.keyboard.press("Enter"); p.wait_for_timeout(9000)
            dump(p,"msgs2",CHROME); shot(p,"msgs2")
        except Exception as e: print("msg err",str(e)[:160])
        # token counter dialog
        try:
            p.locator("#messageInput").click(); p.keyboard.type("count my tokens please this is a longer draft to count")
            p.wait_for_timeout(600)
            tc=p.locator("#tokenCounter")
            print("tokenCounter visible",tc.is_visible(),tc.inner_text() if tc.is_visible() else "")
            if tc.is_visible():
                tc.click(); p.wait_for_timeout(700)
                dump(p,"token-dialog",CHROME); audit(p,"token-dialog"); shot(p,"token-dialog")
                p.keyboard.press("Escape"); p.wait_for_timeout(400)
            p.locator("#messageInput").fill(""); p.wait_for_timeout(300)
        except Exception as e: print("token err",str(e)[:140])
        # shortcuts overlay
        try:
            p.locator("#shortcutsBtn").click(); p.wait_for_timeout(700)
            dump(p,"shortcuts",CHROME); audit(p,"shortcuts"); shot(p,"shortcuts")
            p.keyboard.press("Escape"); p.wait_for_timeout(400)
            print("shortcuts after esc visible",p.locator("#shortcutsOverlay").is_visible())
        except Exception as e: print("shortcuts err",str(e)[:140])
        # profile popup
        try:
            p.locator("#profileSection").click(); p.wait_for_timeout(700)
            dump(p,"profile",CHROME); audit(p,"profile"); shot(p,"profile")
        except Exception as e: print("profile err",str(e)[:140])
        # settings via preferences
        try:
            p.locator("#preferencesBtn").click(); p.wait_for_timeout(1600)
            dump(p,"settings",CHROME); audit(p,"settings"); shot(p,"settings")
            nav=p.locator(".settings-nav button")
            print("settings nav count",nav.count(),
                  [nav.nth(i).inner_text().strip()[:24] for i in range(min(nav.count(),14))])
            for i in range(min(nav.count(),10)):
                try:
                    nav.nth(i).click(); p.wait_for_timeout(900)
                    print(f"\n-- settings[{i}] {nav.nth(i).inner_text().strip()[:30]}")
                    audit(p,f"settings-{i}"); shot(p,f"settings-{i}")
                except Exception as e: print("settings nav err",i,str(e)[:100])
            p.keyboard.press("Escape"); p.wait_for_timeout(500)
        except Exception as e: print("settings err",str(e)[:160])
        # back to chat, tab picker + open tool tabs
        try:
            login(p,furl)
            p.locator("#tabAdd").click(); p.wait_for_timeout(800)
            dump(p,"tab-picker",CHROME); audit(p,"tab-picker"); shot(p,"tab-picker")
            items=p.locator(".tab-picker-item,.tool-picker-item,[data-tool-tab]")
            print("picker items",items.count(),
                  [items.nth(i).inner_text().strip().replace("\n"," ")[:36] for i in range(min(items.count(),24))])
            p.keyboard.press("Escape"); p.wait_for_timeout(400)
        except Exception as e: print("tabpicker err",str(e)[:160])
        print("pageerrors",errs); c.close()
        # ---- 1024 + 768 + phone guard
        for (w,h) in [(1024,768),(768,1024),(390,844)]:
            c=browser.new_context(viewport={"width":w,"height":h},service_workers="block",
                                  has_touch=(w==390),is_mobile=(w==390))
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p=c.new_page(); errs=[]
            p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            login(p,furl)
            dump(p,f"empty {w}x{h}",CHROME); audit(p,f"empty-{w}"); shot(p,f"empty-{w}")
            print(f"{w} pageerrors",errs); c.close()
        browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
