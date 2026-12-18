"""FIX17-UI probe: composer states, empty-chat alignment, messages, menus,
focus journey, dark. Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix17_ui.py"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix15_ui as f15
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F17_SHOTS", "/dev/shm/s17ui/shots")); SHOTS.mkdir(parents=True, exist_ok=True)

GEO = r"""(sels) => {
 const out={};
 for(const [k,s] of Object.entries(sels)){
   const els=[...document.querySelectorAll(s)].filter(el=>el.checkVisibility&&el.checkVisibility());
   out[k]=els.slice(0,14).map(el=>{const r=el.getBoundingClientRect(),st=getComputedStyle(el);
     return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
       right:Math.round(r.right),bottom:Math.round(r.bottom),font:st.fontSize,lh:st.lineHeight,
       radius:st.borderRadius,pad:st.padding,op:st.opacity,bg:st.backgroundColor,color:st.color,
       border:st.borderTopWidth+' '+st.borderTopColor,shadow:st.boxShadow.slice(0,70),
       outline:st.outlineWidth+' '+st.outlineStyle+' '+st.outlineColor,
       text:(el.innerText||el.getAttribute('aria-label')||el.placeholder||'').trim().replace(/\s+/g,' ').slice(0,56),
       cls:(el.className||'').toString().slice(0,48),id:el.id};});}
 out.vw=innerWidth; out.overflow=document.documentElement.scrollWidth-innerWidth;
 out.theme=document.documentElement.dataset.theme;
 out.active=document.activeElement?.id||document.activeElement?.className?.toString().slice(0,40);
 return out;}"""

SCAN = r"""() => {
 // generic: visible buttons/inputs in main area: height/radius/font variance, small, gaps in composer row
 const vis=el=>{try{const r=el.getBoundingClientRect();return el.checkVisibility()&&r.width>0&&r.height>0;}catch(e){return false;}};
 const ctrls=[...document.querySelectorAll('#composer button, #composer textarea, .msg-actions button, #tabStrip button, #sidebar button')]
   .filter(vis).map(el=>{const r=el.getBoundingClientRect(),s=getComputedStyle(el);
     return {n:(el.getAttribute('aria-label')||el.innerText||el.id||'').trim().replace(/\s+/g,' ').slice(0,30),
       id:el.id,cls:(el.className||'').toString().slice(0,36),x:Math.round(r.x),y:Math.round(r.y),
       w:Math.round(r.width),h:Math.round(r.height),right:Math.round(r.right),font:s.fontSize,
       radius:s.borderRadius,op:s.opacity,disabled:!!el.disabled,bg:s.backgroundColor,color:s.color};});
 const comp=document.querySelector('#composer');
 const row=[...document.querySelectorAll('#composer .composer-controls > *')].filter(vis)
   .map(el=>{const r=el.getBoundingClientRect();return {id:el.id||el.className.toString().slice(0,24),x:Math.round(r.x),right:Math.round(r.right),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height)};})
   .sort((a,b)=>a.x-b.x);
 const gaps=row.slice(1).map((c,i)=>c.x-row[i].right);
 return {ctrls,row,gaps,composer:comp?(()=>{const r=comp.getBoundingClientRect(),s=getComputedStyle(comp);
   return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),radius:s.borderRadius,pad:s.padding,border:s.borderTopWidth+' '+s.borderTopColor,shadow:s.boxShadow.slice(0,80)};})():null};
}"""

def run(furl, burl):
    base.api(burl, "/api/auth/register", {"username": "fix17ui", "password": "Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        widths=[int(x) for x in os.environ.get("F17_WIDTHS","1440,1024,768,390").split(",")]
        for w,h,touch in [(x,900 if x>390 else 844,x<=390) for x in widths]:
            c=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,service_workers="block")
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p=c.new_page(); errs=[]
            p.on("pageerror", lambda e: errs.append(str(e)))
            base.login_ui(p,furl,"fix17ui"); p.wait_for_timeout(1200)
            print(f"\n##### {w} errs={errs}")
            print("EMPTY", json.dumps(p.evaluate(GEO,{
              "composer":"#composer","input":"#messageInput","greet":".chat-welcome h1,.welcome-greeting,.empty-chat h1,.chat-empty h1,[class*=welcome] h1,[class*=empty] h2",
              "suggestGrid":".suggestion-grid","suggest":".suggestion-grid > *,.suggestion-chip",
              "hint":".welcome-keyhints","welcome":".welcome-screen","sub":".welcome-sub","mark":".welcome-mark",
              "tabs":"#tabStrip .tab","topBtns":".top-bar button,header button"})))
            print("SCAN-empty", json.dumps(p.evaluate(SCAN)))
            p.screenshot(path=str(SHOTS/f"empty-{w}.png"))
            if w==390:
                # typed phone guard
                p.locator("#messageInput").click(); p.keyboard.type("hello phone"); p.wait_for_timeout(400)
                print("PHONE-typed", json.dumps(p.evaluate(SCAN)))
                print("pageerrors",errs); c.close(); continue
            # focus journey from top
            p.evaluate("()=>{document.body.focus(); window.scrollTo(0,0);}")
            stops=[]
            for i in range(28):
                p.keyboard.press("Tab"); p.wait_for_timeout(90)
                stops.append(p.evaluate("""()=>{const el=document.activeElement;if(!el||el===document.body)return null;
                  const r=el.getBoundingClientRect(),s=getComputedStyle(el);
                  return {id:el.id,cls:(el.className||'').toString().slice(0,36),tag:el.tagName,
                    n:(el.getAttribute('aria-label')||el.innerText||el.placeholder||'').trim().replace(/\\s+/g,' ').slice(0,34),
                    x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
                    outline:s.outlineWidth+' '+s.outlineStyle,shadow:s.boxShadow.slice(0,50)};}"""))
            print("TABSTOPS", json.dumps([s for s in stops if s]))
            # composer states
            p.locator("#messageInput").click(); p.wait_for_timeout(300)
            print("FOCUSED-empty", json.dumps(p.evaluate(SCAN)))
            p.keyboard.type("Plan my day please"); p.wait_for_timeout(400)
            print("TYPED", json.dumps(p.evaluate(SCAN)))
            print("TYPED-geo", json.dumps(p.evaluate(GEO,{"send":"#sendBtn","mic":"#micBtn","token":"#tokenEstimate,.token-estimate,[class*=token]","meta":".composer-meta"})))
            # multiline
            p.evaluate("""()=>{const ta=document.querySelector('#messageInput');ta.value='line one\\nline two\\nline three\\nline four\\nline five\\nline six\\nline seven\\nline eight';ta.dispatchEvent(new Event('input',{bubbles:true}));}""")
            p.wait_for_timeout(500)
            print("MULTILINE8", json.dumps(p.evaluate(GEO,{"composer":"#composer","input":"#messageInput","controls":".composer-controls"})))
            p.screenshot(path=str(SHOTS/f"multiline-{w}.png"))
            p.evaluate("""()=>{const ta=document.querySelector('#messageInput');ta.value='';ta.dispatchEvent(new Event('input',{bubbles:true}));}""")
            p.wait_for_timeout(300)
            # hover send/more/model
            for sel in ["#composerMoreBtn","#modelSelectorBtn","#attachBtn","#sourcesBtn","#sendBtn","[data-format-toggle]"]:
                try:
                    p.locator(sel).hover(); p.wait_for_timeout(300)
                    print("HOVER",sel,json.dumps(p.evaluate(GEO,{ "el":sel})))
                except Exception as e: print("hover err",sel,e)
            # menus row geometry
            for name,sel,menu in [("more","#composerMoreBtn","#composerMore"),("model","#modelSelectorBtn","#modelDropdown")]:
                try:
                    p.locator(sel).click(); p.wait_for_timeout(600)
                    print(f"MENU-{name}",json.dumps(p.evaluate(GEO,{"menu":menu,"rows":menu+" button,"+menu+" [role=menuitem],"+menu+" label","trigger":sel})))
                    p.screenshot(path=str(SHOTS/f"menu-{name}-{w}.png"))
                    p.keyboard.press("Escape"); p.wait_for_timeout(300)
                    print(f"MENU-{name}-afterEsc active", p.evaluate("()=>document.activeElement?.id"))
                except Exception as e: print(name,"err",e); p.keyboard.press("Escape")
            # send message -> messages
            try:
                p.locator("#messageInput").click(); p.keyboard.type("Explain photosynthesis in short, with a list and code")
                p.keyboard.press("Enter"); p.wait_for_timeout(4000)
                print("MSGS",json.dumps(p.evaluate(GEO,{
                  "msg":".msg","user":".msg.user .msg-content,.msg.user .message-content,.msg.user",
                  "asst":".msg.assistant .msg-content,.msg.assistant","meta":".msg-meta,.message-meta",
                  "actions":".msg-actions","actionBtns":".msg-action-btn",
                  "code":".msg pre","codeHead":".code-header,.code-block-header",
                  "composer":"#composer","scrollBtn":"#scrollBottomBtn","followups":".chat-followups","chips":".chat-followup-chip","compare":".chat-compare-bar","compareBtns":".chat-compare-bar button","metaKids":".msg-meta > *","phase":".msg-phase-status","avatar":".msg-avatar,.msg .avatar"})))
                p.screenshot(path=str(SHOTS/f"msgs-{w}.png"))
                # hover message
                box=p.locator(".msg.assistant").first.bounding_box()
                if box: p.mouse.move(box["x"]+80, box["y"]+40); p.wait_for_timeout(500)
                print("MSGS-hover",json.dumps(p.evaluate(GEO,{"actions":".msg-actions","actionBtns":".msg-action-btn"})))
            except Exception as e: print("msg err",e)
            if w==1440:
                # profile menu
                for sel in ["#profileSection"]:
                    try:
                        p.locator(sel).first.click(); p.wait_for_timeout(600)
                        print("PROFILE",json.dumps(p.evaluate(GEO,{"menu":"[role=menu],.profile-menu,.user-menu","rows":"[role=menu] button,.profile-menu button,.user-menu button"})))
                        p.screenshot(path=str(SHOTS/"profile-1440.png"))
                        p.keyboard.press("Escape"); p.wait_for_timeout(300); break
                    except Exception as e: print("profile err",sel,e)
                # dark theme
                p.evaluate("()=>{document.documentElement.dataset.theme='dark';}")
                p.wait_for_timeout(600)
                print("DARK",json.dumps(p.evaluate(GEO,{"composer":"#composer","input":"#messageInput","send":"#sendBtn","msg":".msg.assistant","sidebar":"#sidebar"})))
                p.screenshot(path=str(SHOTS/"dark-1440.png"))
                f15.report(p,"dark-chat 1440")
            print("pageerrors",errs); c.close()
        browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
