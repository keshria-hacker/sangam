"""FIX25-UI probe: contrast, many chats/tabs, long titles, msg menus, dialogs.

Real backend + Chromium via probe_fix11 harness. Screenshots internal
only (/tmp/s25). Run:
  ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix25_ui.py
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F25_SHOTS", "/tmp/s25")); SHOTS.mkdir(parents=True, exist_ok=True)

GEO = r"""(sels) => { const out={};
 for(const [k,s] of Object.entries(sels)){
  out[k]=[...document.querySelectorAll(s)].filter(el=>el.checkVisibility&&el.checkVisibility()&&getComputedStyle(el).opacity!=='0')
   .slice(0,40).map(el=>{const r=el.getBoundingClientRect(),st=getComputedStyle(el);
    return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
     right:Math.round(r.right),bottom:Math.round(r.bottom),font:st.fontSize,lh:st.lineHeight,
     radius:st.borderRadius,pad:st.padding,color:st.color,bg:st.backgroundColor,
     scrollH:el.scrollHeight,clientH:el.clientHeight,scrollW:el.scrollWidth,clientW:el.clientWidth,
     text:(el.innerText||el.getAttribute('aria-label')||el.placeholder||'').trim().replace(/\s+/g,' ').slice(0,50),
     cls:(el.className||'').toString().slice(0,44),id:el.id};});}
 out.vw=innerWidth; out.vh=innerHeight; out.overflow=document.documentElement.scrollWidth-innerWidth;
 out.active=document.activeElement?.id||(document.activeElement?.className||'').toString().slice(0,40); return out;}"""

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

CONTRAST = r"""() => {
 const parse=c=>{const m=c.match(/rgba?\(([^)]+)\)/);if(!m)return null;
   const p=m[1].split(',').map(Number);return{r:p[0],g:p[1],b:p[2],a:p.length>3?p[3]:1};};
 const lum=({r,g,b})=>{const f=v=>{v/=255;return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4);};
   return 0.2126*f(r)+0.7152*f(g)+0.0722*f(b);};
 const effBg=el=>{let n=el;while(n&&n!==document.documentElement){
   const bg=parse(getComputedStyle(n).backgroundColor);
   if(bg&&bg.a>0.85)return bg; n=n.parentElement;}
   return parse(getComputedStyle(document.body).backgroundColor)||{r:255,g:255,b:255,a:1};};
 const out=[],seen=new Set();
 for(const el of document.querySelectorAll('body *')){
   if(el.closest('svg')||el.closest('[aria-hidden="true"],.sr-only'))continue;
   const direct=[...el.childNodes].some(n=>n.nodeType===3&&n.textContent.trim().length>1);
   if(!direct)continue;
   let r; try{r=el.getBoundingClientRect();}catch(e){continue;}
   if(!el.checkVisibility()||r.width===0||r.height===0)continue;
   const st=getComputedStyle(el); if(st.opacity==='0')continue;
   const fg=parse(st.color); if(!fg)continue;
   const bg=effBg(el);
   const L1=lum(fg),L2=lum(bg);
   const ratio=(Math.max(L1,L2)+0.05)/(Math.min(L1,L2)+0.05);
   const fs=parseFloat(st.fontSize), bold=parseInt(st.fontWeight)>=700;
   const need=(fs>=24||(fs>=18.66&&bold))?3:4.5;
   if(ratio<need){
     const key=(el.className||'').toString().slice(0,34)+'|'+st.color+'|'+fs;
     if(seen.has(key))continue; seen.add(key);
     out.push({cls:(el.className||'').toString().slice(0,40),id:el.id,
       text:el.innerText.trim().replace(/\s+/g,' ').slice(0,44),
       ratio:Math.round(ratio*100)/100,need,fs,color:st.color,
       bg:`rgb(${bg.r},${bg.g},${bg.b})`,x:Math.round(r.x),y:Math.round(r.y),
       w:Math.round(r.width),h:Math.round(r.height)});}
 }
 return out.sort((a,b)=>a.ratio-b.ratio).slice(0,34);}"""

def dump(p,label,sels):
    print(f"\n-- {label}"); print(json.dumps(p.evaluate(GEO,sels)))
def audit(p,label):
    print(f"\n== AUDIT {label}"); print(json.dumps(p.evaluate(AUDIT)))
def contrast(p,label):
    print(f"\n== CONTRAST {label}"); print(json.dumps(p.evaluate(CONTRAST)))
def shot(p,name):
    try: p.screenshot(path=str(SHOTS/f"{name}.png"))
    except Exception as e: print("shot err",name,str(e)[:80])

CHROME={"sidebar":"#sidebar","histItems":"#chatHistory .chat-history-item,#chatHistory button",
 "histGroups":"#chatHistory .history-group,#chatHistory h3,#chatHistory .date-group",
 "tabStrip":"#tabStrip","tabs":"#tabStrip .tab,#toolTabList .tab,#toolTabList button",
 "composer":"#composer","input":"#messageInput","controls":"#composer .composer-controls > *",
 "welcome":"#welcomeScreen","welcomeKids":"#welcomeScreen h1,#welcomeScreen button,#welcomeScreen .suggestion-card",
 "headerKids":".chat-header button,.chat-header h1,.chat-header h2,#chatView header button",
 "msgs":".msg","msgKids":".msg .msg-actions button,.msg button,.msg .thinking,.msg pre,.msg table",
 "scrollBottom":"#scrollBottomBtn","toast":"#toastContainer > *",
 "dialog":"dialog[open],.modal:not(.hidden),[role=dialog]:not(.hidden)",
 "dialogKids":"dialog[open] button,dialog[open] input,dialog[open] select,dialog[open] h2,dialog[open] h3,dialog[open] label",
 "menu":"[role=menu]:not(.hidden),.context-menu,.msg-menu,.chat-row-menu",
 "menuKids":"[role=menu] button,[role=menu] [role=menuitem],.context-menu button,.msg-menu button",
 "notif":"#notificationsPanel","notifKids":"#notificationsPanel button,#notificationsPanel h2,#notificationsPanel h3",
 "telling":"#tellingStrip","approval":"#approvalStrip","conn":"#connPulse",
 "drag":".drag-overlay,.drop-overlay,#dropOverlay,[class*=drag]"}

def login(p,furl,user="fix25ui"):
    p.goto(furl,wait_until="domcontentloaded",timeout=60000); p.wait_for_timeout(1400)
    if p.locator("#messageInput").is_visible() and not p.locator("#authOverlay").is_visible():
        p.keyboard.press("Escape"); p.wait_for_timeout(300); return
    try: p.get_by_role("button",name="Begin").click(); p.wait_for_timeout(500)
    except Exception: pass
    p.locator("#authUsername").fill(user); p.locator("#authPassword").fill("Probe-Test-Password-123")
    p.locator("#authSubmit").click(); p.wait_for_timeout(2800)

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix25ui","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page(); errs=[]
        p.on("pageerror",lambda e:errs.append(str(e)[:140]))
        login(p,furl); print("login errs",errs)
        print("ls keys",p.evaluate("Object.keys(localStorage)"))
        dump(p,"empty",CHROME); audit(p,"empty"); contrast(p,"empty-light"); shot(p,"empty")

        # send two messages for message chrome
        for txt in ["Say hello in one short line",
                    "Explain photosynthesis in exactly three short bullet points please"]:
            try:
                p.locator("#messageInput").click(); p.keyboard.type(txt)
                p.keyboard.press("Enter"); p.wait_for_timeout(8000)
            except Exception as e: print("msg err",str(e)[:120])
        dump(p,"msgs",CHROME); audit(p,"msgs"); contrast(p,"msgs-light"); shot(p,"msgs")

        # hover last assistant message -> actions; open its more/menu if any
        try:
            msgs=p.locator(".msg"); print("msg count",msgs.count())
            msgs.last.hover(); p.wait_for_timeout(600)
            dump(p,"msg-hover",CHROME); shot(p,"msg-hover")
            btns=msgs.last.locator("button")
            print("last msg btns",[(btns.nth(i).get_attribute("aria-label") or btns.nth(i).inner_text().strip()[:20]) for i in range(btns.count())])
            # focus first action via keyboard to check focus visibility geometry
            if btns.count():
                btns.first.focus(); p.wait_for_timeout(300)
                print("focused action outline",p.evaluate("""()=>{const e=document.activeElement,s=getComputedStyle(e);
                  return {cls:e.className,outline:s.outline,shadow:s.boxShadow.slice(0,60),opacity:s.opacity};}"""))
        except Exception as e: print("hover err",str(e)[:140])

        # many chats via API from page context (cookie/token whatever app uses)
        try:
            res=p.evaluate("""async () => {
              const base=localStorage.getItem('sangam-api-base');
              const titles=['A very long chat title about planning the quarterly product launch and everything that follows from it in detail',
                'Short','Notes on the Bhagavad Gita chapter two summary and discussion questions for the study group meeting',
                'x'.repeat(90),'Budget 2027','How do I fix the washing machine drain pump step by step at home'];
              const out=[];
              for(let i=0;i<24;i++){
                const t=titles[i%titles.length]+(i>=titles.length?' #'+i:'');
                let r=await fetch(base+'/chats',{method:'POST',headers:{'Content-Type':'application/json'},
                  body:JSON.stringify({title:t})});
                out.push(r.status);
              }
              return out;}""")
            print("create chats",res)
            p.reload(wait_until="domcontentloaded"); p.wait_for_timeout(2500)
            dump(p,"many-chats",CHROME); audit(p,"many-chats"); contrast(p,"many-chats"); shot(p,"many-chats")
            # search filter + no match
            p.locator("#searchChats").click(); p.keyboard.type("washing machine"); p.wait_for_timeout(900)
            dump(p,"search-hit",CHROME); shot(p,"search-hit")
            p.locator("#searchChats").fill("zzzz-no-such-chat-qqq"); p.wait_for_timeout(900)
            dump(p,"search-none",CHROME); audit(p,"search-none"); shot(p,"search-none")
            p.locator("#searchChats").fill(""); p.wait_for_timeout(600)
        except Exception as e: print("many-chats err",str(e)[:200])

        # chat-row context menu: right-click / kebab on first history item
        try:
            item=p.locator("#chatHistory .chat-history-item").first
            item.hover(); p.wait_for_timeout(500); dump(p,"hist-hover",CHROME); shot(p,"hist-hover")
            kebab=item.locator("button")
            print("hist item btns",kebab.count(),
                  [(kebab.nth(i).get_attribute("aria-label") or "") for i in range(kebab.count())])
            if kebab.count():
                kebab.last.click(); p.wait_for_timeout(700)
                dump(p,"chat-row-menu",CHROME); audit(p,"chat-row-menu"); contrast(p,"chat-row-menu"); shot(p,"chat-row-menu")
                # rename flow
                ren=p.get_by_role("menuitem",name="Rename")
                if not ren.count(): ren=p.locator("[role=menu] button",has_text="Rename")
                if ren.count():
                    ren.first.click(); p.wait_for_timeout(700)
                    dump(p,"rename",CHROME); audit(p,"rename"); shot(p,"rename")
                    p.keyboard.press("Escape"); p.wait_for_timeout(400)
            p.keyboard.press("Escape"); p.wait_for_timeout(300)
        except Exception as e: print("row-menu err",str(e)[:180])

        # many tabs: open several tool tabs from picker
        try:
            for i in range(8):
                p.locator("#tabAdd").click(); p.wait_for_timeout(600)
                items=p.locator(".tab-picker-item,.tool-picker-item,[data-tool-tab]")
                if items.count()>i:
                    items.nth(i).click(); p.wait_for_timeout(1100)
                else:
                    p.keyboard.press("Escape"); break
            dump(p,"many-tabs",CHROME); audit(p,"many-tabs"); contrast(p,"many-tabs"); shot(p,"many-tabs")
            print("tabStrip scroll",p.evaluate("""()=>{const e=document.querySelector('#tabStrip');
              return e?{sw:e.scrollWidth,cw:e.clientWidth,sl:e.scrollLeft}:null;}"""))
        except Exception as e: print("tabs err",str(e)[:180])

        # notifications
        try:
            nb=p.locator("#notificationsBtn,.notifications-btn,[aria-label*='otification']")
            print("notif btn",nb.count())
            if nb.count():
                nb.first.click(); p.wait_for_timeout(800)
                dump(p,"notif",CHROME); audit(p,"notif"); contrast(p,"notif"); shot(p,"notif")
                p.keyboard.press("Escape"); p.wait_for_timeout(300)
        except Exception as e: print("notif err",str(e)[:140])

        # drag-over overlay (synthetic dragover with Files type)
        try:
            p.evaluate("""()=>{const dt=new DataTransfer();
              dt.items.add(new File(['x'],'a.txt',{type:'text/plain'}));
              for(const t of ['dragenter','dragover'])
                document.dispatchEvent(new DragEvent(t,{bubbles:true,cancelable:true,dataTransfer:dt}));}""")
            p.wait_for_timeout(600); dump(p,"drag",CHROME); shot(p,"drag")
            p.evaluate("document.dispatchEvent(new DragEvent('dragleave',{bubbles:true}))")
            p.wait_for_timeout(400)
        except Exception as e: print("drag err",str(e)[:140])

        # dark mode contrast on chat (back to main tab first)
        try:
            tabs=p.locator("#toolTabList .tab,#tabStrip .tab")
            # click first tab (chat)
            if tabs.count(): tabs.first.click(); p.wait_for_timeout(800)
            p.evaluate("document.documentElement.dataset.theme='dark'")
            p.wait_for_timeout(600)
            dump(p,"dark",CHROME); contrast(p,"dark"); audit(p,"dark"); shot(p,"dark")
            p.evaluate("document.documentElement.dataset.theme='light'")
        except Exception as e: print("dark err",str(e)[:140])
        print("pageerrors",errs); c.close()

        # 1024 + 768 + phone guard + 720 (200% zoom-ish)
        for (w,h) in [(1024,768),(768,1024),(720,900),(390,844)]:
            c=browser.new_context(viewport={"width":w,"height":h},service_workers="block",
                                  has_touch=(w==390),is_mobile=(w==390))
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p=c.new_page(); errs=[]
            p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            login(p,furl)
            dump(p,f"empty {w}x{h}",CHROME); audit(p,f"empty-{w}"); contrast(p,f"empty-{w}"); shot(p,f"empty-{w}")
            print(f"{w} pageerrors",errs); c.close()
        browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
