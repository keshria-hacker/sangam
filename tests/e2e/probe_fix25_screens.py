"""FIX25-SCREENS probe: non-chat screens audit (measured, internal shots).
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix25_screens.py
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F25_SHOTS", "/tmp/s25")); SHOTS.mkdir(parents=True, exist_ok=True)

AUDIT = r"""() => {
 const vis=el=>{try{const r=el.getBoundingClientRect();
   return el.checkVisibility()&&r.width>0&&r.height>0&&!el.closest('[aria-hidden="true"],[inert],.sr-only')
     &&getComputedStyle(el).opacity!=='0';}catch(e){return false;}};
 const name=el=>{let n=(el.getAttribute('aria-label')||'').trim();
   if(!n&&el.id){const l=document.querySelector(`label[for="${CSS.escape(el.id)}"]`); if(l)n=l.innerText.trim();}
   if(!n){const l=el.closest('label'); if(l)n=l.innerText.trim();}
   if(!n)n=(el.innerText||el.value||el.title||'').trim();
   return n.replace(/\s+/g,' ').slice(0,46);};
 const rgb=s=>{const m=s.match(/[\d.]+/g);return m?m.slice(0,4).map(Number):null;};
 const lum=c=>{const f=v=>{v/=255;return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4);};
   return 0.2126*f(c[0])+0.7152*f(c[1])+0.0722*f(c[2]);};
 const effBg=el=>{let e=el;while(e){const b=rgb(getComputedStyle(e).backgroundColor);
   if(b&&(b.length<4||b[3]>0.95))return b; e=e.parentElement;}return [255,255,255];};
 const short=[],tiny=[],clipped=[],off=[],noname=[],nolabel=[],lowcon=[],dupids=[],imgs=[];
 const seen=new Set();
 for(const el of document.querySelectorAll('button,input,select,textarea,a[href],[role=button],[role=tab],[role=menuitem],[role=switch],[role=checkbox]')){
   if(!vis(el)||el.closest('svg'))continue;
   const r=el.getBoundingClientRect(),st=getComputedStyle(el);
   const key=(el.id||el.className)+'|'+name(el)+'|'+Math.round(r.y); if(seen.has(key))continue; seen.add(key);
   const d={id:el.id,cls:(el.className||'').toString().slice(0,34),text:name(el),
     x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),font:st.fontSize};
   const type=(el.getAttribute('type')||'').toLowerCase();
   if(el.tagName==='INPUT'&&['checkbox','radio'].includes(type)){
     const lab=el.closest('label'); const lr=lab?lab.getBoundingClientRect():null;
     if((!lr||lr.height<32)&&r.height<24)short.push({...d,why:'check/radio small, label '+(lr?Math.round(lr.height):'none')});
   } else if(r.height<32) short.push(d);
   if(parseFloat(st.fontSize)<12&&name(el))tiny.push(d);
   if(el.scrollWidth>el.clientWidth+2&&st.overflowX==='visible'&&el.children.length===0&&name(el))clipped.push(d);
   if(r.right>innerWidth+1||r.x<-1)off.push(d);
   if(!name(el)&&!(el.tagName==='INPUT'&&type==='file'))noname.push(d);
   if(['INPUT','SELECT','TEXTAREA'].includes(el.tagName)&&!['hidden','file','submit','button'].includes(type)){
     const labelled=el.getAttribute('aria-label')||el.getAttribute('aria-labelledby')||el.closest('label')||
       (el.id&&document.querySelector(`label[for="${CSS.escape(el.id)}"]`));
     if(!labelled)nolabel.push({...d,ph:el.placeholder||''});
   }
   // contrast for text-bearing controls
   if(name(el)&&!el.disabled){const fg=rgb(st.color),bg=effBg(el);
     if(fg&&bg){const L1=lum(fg),L2=lum(bg);const ratio=(Math.max(L1,L2)+0.05)/(Math.min(L1,L2)+0.05);
       const need=parseFloat(st.fontSize)>=18||(parseFloat(st.fontSize)>=14&&parseInt(st.fontWeight)>=700)?3:4.5;
       if(ratio<need)lowcon.push({...d,ratio:Math.round(ratio*100)/100,fg:st.color,bg:'rgb('+bg.slice(0,3).join(',')+')'});}}
 }
 const idcount={};
 for(const el of document.querySelectorAll('[id]')){if(vis(el))idcount[el.id]=(idcount[el.id]||0)+1;}
 for(const [k,v] of Object.entries(idcount))if(v>1)dupids.push(k+'x'+v);
 for(const el of document.querySelectorAll('img')){if(vis(el)&&!el.hasAttribute('alt'))imgs.push(el.src.slice(-50));}
 // plain text contrast: headings/paragraphs/labels/spans with direct text
 const textlow=[]; const tseen=new Set();
 for(const el of document.querySelectorAll('h1,h2,h3,h4,p,label,span,td,th,li,small')){
   if(!vis(el))continue;
   const direct=[...el.childNodes].some(n=>n.nodeType===3&&n.textContent.trim().length>2);
   if(!direct)continue;
   const st=getComputedStyle(el);const txt=el.innerText.trim().replace(/\s+/g,' ').slice(0,44);
   const key=txt+'|'+st.color+'|'+st.fontSize; if(tseen.has(key))continue; tseen.add(key);
   const fg=rgb(st.color),bg=effBg(el); if(!fg||!bg)continue;
   const L1=lum(fg),L2=lum(bg);const ratio=(Math.max(L1,L2)+0.05)/(Math.min(L1,L2)+0.05);
   const need=parseFloat(st.fontSize)>=24||(parseFloat(st.fontSize)>=18.66&&parseInt(st.fontWeight)>=700)?3:4.5;
   const r=el.getBoundingClientRect();
   if(ratio<need)textlow.push({cls:(el.className||'').toString().slice(0,34),text:txt,font:st.fontSize,
     ratio:Math.round(ratio*100)/100,fg:st.color,bg:'rgb('+bg.slice(0,3).join(',')+')',x:Math.round(r.x),y:Math.round(r.y)});
   if(parseFloat(st.fontSize)<11)tiny.push({cls:(el.className||'').toString().slice(0,34),text:txt,font:st.fontSize,x:Math.round(r.x),y:Math.round(r.y)});
 }
 return {short:short.slice(0,30),tiny:tiny.slice(0,20),clipped:clipped.slice(0,16),off:off.slice(0,16),
   noname:noname.slice(0,20),nolabel:nolabel.slice(0,24),lowcon:lowcon.slice(0,20),textlow:textlow.slice(0,24),
   dupids:dupids.slice(0,12),imgs:imgs.slice(0,8),
   overflow:document.documentElement.scrollWidth-innerWidth};
}"""

def audit(p,label):
    try:
        r=p.evaluate(AUDIT)
        flags={k:v for k,v in r.items() if v and k!='overflow'}
        print(f"\n== {label} overflow={r['overflow']}")
        for k,v in flags.items(): print(f"  {k}: {json.dumps(v)}")
        if not flags: print("  clean")
    except Exception as e: print(label,"audit err",str(e)[:160])

def shot(p,name):
    try: p.screenshot(path=str(SHOTS/f"{name}.png"))
    except Exception as e: print("shot err",name,str(e)[:80])

def login(p,furl,user="fix25scr"):
    p.goto(furl,wait_until="domcontentloaded",timeout=60000); p.wait_for_timeout(1400)
    if p.locator("#messageInput").is_visible() and not p.locator("#authOverlay").is_visible():
        p.keyboard.press("Escape"); p.wait_for_timeout(300); return
    try: p.get_by_role("button",name="Begin").click(); p.wait_for_timeout(500)
    except Exception: pass
    p.locator("#authUsername").fill(user); p.locator("#authPassword").fill("Probe-Test-Password-123")
    p.locator("#authSubmit").click(); p.wait_for_timeout(2800)

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix25scr","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page(); p.set_default_timeout(8000); errs=[]
        p.on("pageerror",lambda e:errs.append(str(e)[:140]))
        # welcome/login/forgot/reset
        p.goto(furl,wait_until="domcontentloaded",timeout=60000); p.wait_for_timeout(1600)
        audit(p,"welcome"); shot(p,"welcome")
        try:
            p.get_by_role("button",name="Begin").click(); p.wait_for_timeout(600)
            audit(p,"login"); shot(p,"login")
            p.locator("#authForgotLink").click(); p.wait_for_timeout(600)
            audit(p,"forgot"); shot(p,"forgot")
            p.locator("#authForgotBack").click(); p.wait_for_timeout(500)
        except Exception as e: print("auth err",str(e)[:160])
        login(p,furl)
        print("after login errs",errs)
        # enumerate tools
        tools=[]
        try:
            p.locator("#tabAdd").click(); p.wait_for_timeout(900)
            audit(p,"tab-picker"); shot(p,"tab-picker")
            items=p.locator("[data-tab-tool]")
            tools=[items.nth(i).get_attribute("data-tab-tool") for i in range(items.count())]
            print("TOOLS",tools)
            p.keyboard.press("Escape"); p.wait_for_timeout(400)
        except Exception as e: print("picker err",str(e)[:160])
        for tool in tools:
            try:
                p.locator("#tabAdd").click(); p.wait_for_timeout(600)
                item=p.locator(f'[data-tab-tool="{tool}"]')
                if item.count()==0:
                    print(tool,"not in picker (already open?)"); p.keyboard.press("Escape"); continue
                p.evaluate("(tool)=>{document.querySelector(`[data-tab-tool=\"${tool}\"]`)?.click();}",tool)
                p.wait_for_timeout(1600)
                title=""
                try: title=p.locator("#toolViewTitle").inner_text(timeout=800)
                except Exception: pass
                audit(p,f"tool {tool} [{title}]"); shot(p,f"tool-{tool}")
            except Exception as e: print("tool err",tool,str(e)[:160])
        # settings all sections
        try:
            p.locator("#profileSection").click(); p.wait_for_timeout(700)
            audit(p,"profile"); shot(p,"profile")
            p.locator("#preferencesBtn").click(); p.wait_for_timeout(1600)
            audit(p,"settings-open"); shot(p,"settings")
            nav=p.locator(".sp-cat")
            print("settings nav",nav.count(),[nav.nth(i).inner_text().strip()[:26] for i in range(nav.count())])
            for i in range(nav.count()):
                try:
                    nav.nth(i).scroll_into_view_if_needed(); nav.nth(i).click(); p.wait_for_timeout(1000)
                    audit(p,f"settings[{i}] {nav.nth(i).inner_text().strip()[:30]}")
                except Exception as e: print("settings nav err",i,str(e)[:120])
            p.keyboard.press("Escape"); p.wait_for_timeout(500)
        except Exception as e: print("settings err",str(e)[:200])
        # notifications + palette + shortcuts
        for sel,label in [("#notificationsBtn","notifications"),("#shortcutsBtn","shortcuts")]:
            try:
                if p.locator(sel).count():
                    p.locator(sel).first.click(); p.wait_for_timeout(800)
                    audit(p,label); shot(p,label)
                    p.keyboard.press("Escape"); p.wait_for_timeout(400)
            except Exception as e: print(label,"err",str(e)[:140])
        try:
            p.keyboard.press("Control+k"); p.wait_for_timeout(900)
            audit(p,"palette"); shot(p,"palette")
            p.keyboard.press("Escape"); p.wait_for_timeout(400)
        except Exception as e: print("palette err",str(e)[:140])
        print("desktop pageerrors",errs); c.close()
        # phone: welcome/login + a few tools + settings
        c=browser.new_context(viewport={"width":390,"height":844},service_workers="block",has_touch=True,is_mobile=True)
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page(); p.set_default_timeout(8000); errs=[]
        p.on("pageerror",lambda e:errs.append(str(e)[:140]))
        p.goto(furl,wait_until="domcontentloaded",timeout=60000); p.wait_for_timeout(1500)
        audit(p,"phone welcome"); shot(p,"phone-welcome")
        login(p,furl)
        audit(p,"phone chat-empty")
        for tool in tools[:14]:
            try:
                p.locator("#tabAdd").click(); p.wait_for_timeout(600)
                item=p.locator(f'[data-tab-tool="{tool}"]')
                if item.count()==0:
                    p.keyboard.press("Escape"); p.wait_for_timeout(300); continue
                p.evaluate("(tool)=>{document.querySelector(`[data-tab-tool=\"${tool}\"]`)?.click();}",tool)
                p.wait_for_timeout(1400)
                audit(p,f"phone tool {tool}"); shot(p,f"phone-{tool}")
            except Exception as e: print("phone tool err",tool,str(e)[:140])
        print("phone pageerrors",errs); c.close()
        browser.close()

if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
