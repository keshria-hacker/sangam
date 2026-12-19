"""FIX32-D probe: welcome/login pre-auth, disabled-without-reason,
vague buttons, target sizes, dark theme, text-spacing, landscape,
required/autocomplete/inputmode, radius rhythm. Non-chat; composer untouched.
Run: TMPDIR=/dev/shm/s32d ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix32_screens.py
Env: F32_MODE=auth|tools|dark|spacing|verify  F32_ONLY=tool,tool
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F32_SHOTS", "/dev/shm/s32d/shots"))
SHOTS.mkdir(parents=True, exist_ok=True)
TOOLS = f29.TOOLS
login, open_tool = f29.login, f29.open_tool

AUDIT = r"""(arg) => {
 const minTarget=typeof arg==="number"?arg:arg.min; const forceBody=typeof arg==="object"&&arg.body;
 const vis=el=>{try{const r=el.getBoundingClientRect();
   return el.checkVisibility()&&r.width>0&&r.height>0
     &&!el.closest('[aria-hidden="true"],[inert],.sr-only,svg')
     &&getComputedStyle(el).opacity!=='0';}catch(e){return false;}};
 const nm=el=>(el.getAttribute('aria-label')||el.innerText||el.value
   ||el.placeholder||el.title||'').trim().replace(/\s+/g,' ').slice(0,44);
 const _tv=document.querySelector('#toolViewBody');
 const root=(!forceBody&&_tv&&_tv.checkVisibility()&&_tv.getBoundingClientRect().width>0)?_tv:document.body;
 const spill=[];
 for(const e of root.querySelectorAll('*')){
   if(!vis(e))continue; const r=e.getBoundingClientRect();
   if(r.right<=innerWidth+2&&r.left>=-2)continue;
   let n=e.parentElement,sc=false;
   while(n&&n!==root){if(['auto','scroll'].includes(getComputedStyle(n).overflowX)){sc=true;break;}n=n.parentElement;}
   if(sc)continue;
   spill.push((nm(e)||e.tagName+'.'+(e.className||'').toString().slice(0,26))+' L'+Math.round(r.left)+' R'+Math.round(r.right)+'/'+innerWidth);
   if(spill.length>7)break;}
 // disabled without reason: no title/describedby, no nearby hint text mentioning why
 const disNoReason=[];
 for(const e of root.querySelectorAll('button,input,select,textarea,[aria-disabled="true"]')){
   if(!vis(e))continue;
   const dis=e.disabled||e.getAttribute('aria-disabled')==='true';
   if(!dis)continue;
   if(e.title||e.getAttribute('aria-describedby'))continue;
   // nearby: parent text beyond the control's own label, or sibling hint
   const par=e.parentElement;
   const extra=par?((par.innerText||'').replace(nm(e),'').trim()):'';
   const hint=par&&par.querySelector('small,.hint,.help,[class*=hint],[class*=note]');
   if(hint&&vis(hint)&&(hint.innerText||'').trim().length>8)continue;
   if(extra.length>30&&/(first|need|add|select|choose|enter|connect|set up|unavailable|off|enable|sign|wait|loading|no )/i.test(extra))continue;
   disNoReason.push(nm(e)||e.tagName+'.'+(e.className||'').toString().slice(0,28));
 }
 // vague buttons: bare verb/noun with no object and no aria-label/title context
 const vague=[];
 for(const e of root.querySelectorAll('button,a[href],[role=button]')){
   if(!vis(e))continue;
   const label=(e.innerText||'').trim().replace(/\s+/g,' ');
   const aria=e.getAttribute('aria-label')||'';
   if(/^(submit|ok|okay|yes|no|go|here|click here|more|open|view|edit|add|create|save|delete|remove|update|apply|confirm|continue|next|back|done|close|cancel|start|run|send|download|upload|copy|clear|reset|refresh|check|test|connect|enable|disable|show|hide)$/i.test(label)
      &&!aria&&!e.title)
     vague.push(label+' <'+(e.className||'').toString().slice(0,26)+'>');
 }
 // target sizes
 const small=[];
 for(const e of root.querySelectorAll('button,a[href],input,select,textarea,summary,[role=button],[role=tab],[role=switch],[role=checkbox]')){
   if(!vis(e))continue;
   const t=(e.getAttribute('type')||'').toLowerCase();
   if(['hidden','checkbox','radio','range','color'].includes(t))continue;
   if(e.closest('label')&&t==='checkbox')continue;
   const r=e.getBoundingClientRect();
   // inline text links inside a sentence are exempt-ish; flag only standalone-ish
   if(e.tagName==='A'&&e.parentElement&&e.parentElement.children.length===0
      &&(e.parentElement.innerText||'').length>nm(e).length+12)continue;
   if(r.height<minTarget||r.width<24)
     small.push(nm(e).slice(0,30)+' '+Math.round(r.width)+'x'+Math.round(r.height));
   if(small.length>14)break;
 }
 // required marking, autocomplete, inputmode
 const formIssues=[];
 for(const e of root.querySelectorAll('input,select,textarea')){
   if(!vis(e))continue;
   const hint=((e.placeholder||'')+' '+(e.getAttribute('aria-label')||'')+' '+(e.name||'')+' '+(e.id||'')).toLowerCase();
   const type=(e.getAttribute('type')||'text').toLowerCase();
   if(/e-?mail/.test(hint)&&!e.autocomplete)formIssues.push('email no autocomplete: '+nm(e).slice(0,26));
   if(/password/.test(hint)&&type==='password'&&!e.autocomplete)formIssues.push('password no autocomplete: '+nm(e).slice(0,26));
   if(/\b(phone|mobile|tel)\b/.test(hint)&&type==='text'&&!e.inputMode)formIssues.push('phone no inputmode/tel: '+nm(e).slice(0,26));
   if(/(^|[^a-z])(age|count|quantity|port|width|height|seed|steps)([^a-z]|$)/.test(hint)&&type==='text'&&!e.inputMode)
     formIssues.push('numeric no inputmode: '+nm(e).slice(0,26));
   if(e.required){
     const lab=e.closest('label')||(e.id&&document.querySelector(`label[for="${CSS.escape(e.id)}"]`));
     const lt=lab?(lab.innerText||''):'';
     if(!/\*|required/i.test(lt)&&e.getAttribute('aria-required')!=='true')
       formIssues.push('required unmarked: '+nm(e).slice(0,26));
   }
 }
 // radius rhythm census on buttons/cards
 const radii={};
 for(const e of root.querySelectorAll('button')){
   if(!vis(e))continue;
   const r=getComputedStyle(e).borderTopLeftRadius;
   radii[r]=(radii[r]||0)+1;
 }
 // contrast (leaf text)
 const lum=c=>{const f=v=>{v/=255;return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4);};
   return 0.2126*f(c[0])+0.7152*f(c[1])+0.0722*f(c[2]);};
 const parse=s=>{const m=s.match(/rgba?\(([^)]+)\)/);if(!m)return null;
   const p=m[1].split(',').map(Number);return{c:p,a:p.length>3?p[3]:1};};
 const effBg=e=>{let n=e;while(n){const b=parse(getComputedStyle(n).backgroundColor);
   if(b&&b.a>0.85)return b.c;n=n.parentElement;}return[255,255,255];};
 const lowContrast=[];
 for(const e of root.querySelectorAll('p,span,li,td,label,button,a,small,h2,h3,h4,div')){
   if(!vis(e)||e.children.length)continue;
   const t=(e.innerText||'').trim(); if(t.length<3)continue;
   if(e.closest('[disabled],[aria-disabled="true"]'))continue;
   const s=getComputedStyle(e),fg=parse(s.color); if(!fg)continue;
   const bg=effBg(e),ratio=(Math.max(lum(fg.c),lum(bg))+0.05)/(Math.min(lum(fg.c),lum(bg))+0.05);
   const fs=parseFloat(s.fontSize),bold=+s.fontWeight>=700;
   const need=(fs>=24||(fs>=18.66&&bold))?3:4.5;
   if(ratio<need)lowContrast.push(t.slice(0,34)+' '+Math.round(ratio*100)/100+':1 fs'+fs+' fg'+s.color);
   if(lowContrast.length>8)break;
 }
 return {overflow:document.documentElement.scrollWidth-innerWidth,spill,
   disNoReason:[...new Set(disNoReason)].slice(0,10),
   vague:[...new Set(vague)].slice(0,12),
   small:[...new Set(small)].slice(0,14),
   formIssues:[...new Set(formIssues)].slice(0,8),
   radii,lowContrast};
}"""

def show(label, r):
    keep = {k: v for k, v in r.items() if v not in ([], 0, None, "")}
    if "radii" in keep and len(keep["radii"]) <= 3:
        keep.pop("radii")
    if keep:
        print(f"\n== {label} {json.dumps(keep)}", flush=True)

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix32scr", "password": "Probe-Test-Password-123"})
    mode = os.environ.get("F32_MODE", "tools")
    only = os.environ.get("F32_ONLY", "")
    tools = [t for t in TOOLS if not only or t in only.split(",")]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w=1440, h=900, **kw):
            c = browser.new_context(viewport={"width": w, "height": h},
                                    service_workers="block", **kw)
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            return c
        if mode == "auth":
            for w, h, touch in [(320,700,True),(390,844,True),(768,1024,True),(1440,900,False)]:
                c = ctx(w,h,has_touch=touch,is_mobile=touch and w<500)
                p = c.new_page(); p.set_default_timeout(9000)
                errs=[]; p.on("pageerror", lambda e: errs.append(str(e)[:120]))
                p.goto(furl, wait_until="domcontentloaded", timeout=60000)
                p.wait_for_timeout(1600)
                print(f"\nAUTH{w} welcome title={p.title()!r} lang={p.evaluate('document.documentElement.lang')}")
                show(f"AUTH{w} welcome", p.evaluate(AUDIT, 44 if touch else 40))
                # keyboard: first tabs
                p.keyboard.press("Tab"); p.wait_for_timeout(200)
                print(f"AUTH{w} first-tab", p.evaluate("""()=>{const e=document.activeElement;
                  return (e.getAttribute('aria-label')||e.innerText||e.id||e.tagName).toString().trim().slice(0,40)
                  +' outline:'+getComputedStyle(e).outlineStyle+'/'+getComputedStyle(e).outlineWidth;}"""))
                try:
                    p.get_by_role("button", name="Begin").click(); p.wait_for_timeout(700)
                except Exception as e:
                    print(f"AUTH{w} no Begin", str(e)[:100])
                show(f"AUTH{w} login", p.evaluate(AUDIT, 44 if touch else 40))
                print(f"AUTH{w} login-fields", p.evaluate(r"""()=>{
                  const f=id=>{const e=document.getElementById(id);if(!e)return null;
                    const r=e.getBoundingClientRect();
                    const lab=e.id&&document.querySelector(`label[for="${e.id}"]`);
                    return {type:e.type,ac:e.autocomplete,req:e.required,
                      label:lab?lab.innerText.trim().slice(0,30):null,
                      aria:e.getAttribute('aria-label'),ph:e.placeholder,
                      desc:e.getAttribute('aria-describedby'),
                      w:Math.round(r.width),h:Math.round(r.height),
                      vis:e.checkVisibility()};};
                  const btns=[...document.querySelectorAll('#authOverlay button, .auth-card button, [class*=auth] button')]
                    .filter(e=>e.checkVisibility()).map(e=>({t:(e.innerText||'').trim().slice(0,34),
                      aria:e.getAttribute('aria-label'),dis:e.disabled,
                      h:Math.round(e.getBoundingClientRect().height)}));
                  return {user:f('authUsername'),pass:f('authPassword'),
                    submit:(()=>{const e=document.getElementById('authSubmit');
                      return e?{t:e.innerText.trim(),dis:e.disabled,
                        h:Math.round(e.getBoundingClientRect().height)}:null;})(),
                    btns, active:document.activeElement.id||document.activeElement.tagName};}"""))
                # wrong password error state
                try:
                    p.locator("#authUsername").fill("fix32scr")
                    p.locator("#authPassword").fill("Wrong-Password-999")
                    p.locator("#authSubmit").click(); p.wait_for_timeout(1800)
                    print(f"AUTH{w} wrong-pass", p.evaluate(r"""()=>{
                      const alerts=[...document.querySelectorAll('[role=alert],[aria-live]')]
                        .filter(e=>e.checkVisibility()&&(e.innerText||'').trim())
                        .map(e=>(e.innerText||'').trim().slice(0,100)).slice(0,4);
                      const pass=document.getElementById('authPassword');
                      return {alerts, passValLen:pass?pass.value.length:null,
                        passInvalid:pass?pass.getAttribute('aria-invalid'):null,
                        passDesc:pass?pass.getAttribute('aria-describedby'):null,
                        active:document.activeElement.id||document.activeElement.tagName,
                        submitDis:document.getElementById('authSubmit')?.disabled};}"""))
                except Exception as e:
                    print(f"AUTH{w} wrong-pass err", str(e)[:140])
                print(f"AUTH{w} pageerrors", errs[:3]); c.close()
        elif mode in ("tools", "verify"):
            widths = [(1440,900,False,40),(390,844,True,44)] if mode=="tools" else \
                [(320,700,True,44),(390,844,True,44),(768,1024,True,44),(1440,900,False,40),(844,390,True,44)]
            for w,h,touch,mt in widths:
                c = ctx(w,h,has_touch=touch,is_mobile=touch and w<500)
                p = c.new_page(); p.set_default_timeout(9000)
                errs=[]; p.on("pageerror", lambda e: errs.append(str(e)[:120]))
                login(p, furl, "fix32scr")
                show(f"W{w} shell", p.evaluate(AUDIT, mt))
                for tool in tools:
                    try:
                        if open_tool(p, tool):
                            p.wait_for_timeout(600)
                            show(f"W{w} {tool}", p.evaluate(AUDIT, mt))
                    except Exception as e:
                        print("err", w, tool, str(e)[:130], flush=True)
                print(f"W{w} pageerrors", errs[:4]); c.close()

        elif mode == "chrome":
            for w,h,touch,mt in [(1440,900,False,40),(390,844,True,44),(320,700,True,44)]:
                c = ctx(w,h,has_touch=touch,is_mobile=touch and w<500)
                p = c.new_page(); p.set_default_timeout(9000)
                errs=[]; p.on("pageerror", lambda e: errs.append(str(e)[:120]))
                login(p, furl, "fix32scr"); p.wait_for_timeout(800)
                # tab picker
                try:
                    p.locator("#tabAdd").click(); p.wait_for_timeout(700)
                    show(f"CHROME{w} picker", p.evaluate(AUDIT, {"min":mt,"body":True}))
                    p.keyboard.press("Escape"); p.wait_for_timeout(400)
                except Exception as e: print("picker err",w,str(e)[:120])
                # command palette
                try:
                    p.keyboard.press("Control+p"); p.wait_for_timeout(800)
                    show(f"CHROME{w} palette", p.evaluate(AUDIT, {"min":mt,"body":True}))
                    print(f"CHROME{w} palette-active", p.evaluate("document.activeElement.id||document.activeElement.placeholder||document.activeElement.tagName"))
                    p.keyboard.press("Escape"); p.wait_for_timeout(400)
                except Exception as e: print("palette err",w,str(e)[:120])
                # settings via Ctrl+,
                try:
                    p.keyboard.press("Control+,"); p.wait_for_timeout(1200)
                    show(f"CHROME{w} settings", p.evaluate(AUDIT, {"min":mt,"body":True}))
                    nav = p.evaluate(r"""()=>[...document.querySelectorAll(
                      '[class*=settings] [role=tab],[class*=settings] nav button,[data-settings-section],[data-section]')]
                      .filter(e=>e.checkVisibility())
                      .map(e=>(e.innerText||e.getAttribute('aria-label')||'').trim().slice(0,30))""")
                    print(f"CHROME{w} settings-nav", nav[:20])
                    # click each settings section button by text
                    for name in nav[:14]:
                        if not name: continue
                        try:
                            p.evaluate(r"""(n)=>{const els=[...document.querySelectorAll(
                              '[class*=settings] [role=tab],[class*=settings] nav button,[data-settings-section],[data-section]')]
                              .filter(e=>e.checkVisibility()&&(e.innerText||'').trim().startsWith(n));
                              els[0]?.click();}""", name)
                            p.wait_for_timeout(650)
                            r=p.evaluate(AUDIT, {"min":mt,"body":True})
                            r={k:v for k,v in r.items() if k!="radii"}
                            show(f"CHROME{w} settings:{name}", r)
                        except Exception as e: print("settings sec err",w,name,str(e)[:100])
                    p.keyboard.press("Escape"); p.wait_for_timeout(500)
                except Exception as e: print("settings err",w,str(e)[:140])
                # profile popup
                try:
                    p.evaluate(r"""()=>{const e=document.querySelector(
                      '#profileBtn,[data-profile],.sidebar-profile,button[aria-label*=rofile i]');
                      e?.click();}""")
                    p.wait_for_timeout(700)
                    show(f"CHROME{w} profile", p.evaluate(AUDIT, {"min":mt,"body":True}))
                    p.keyboard.press("Escape"); p.wait_for_timeout(300)
                except Exception as e: print("profile err",w,str(e)[:120])
                print(f"CHROME{w} pageerrors", errs[:3]); c.close()
        elif mode == "sub":
            for w,h,touch,mt in [(1440,900,False,40),(390,844,True,44)]:
                c = ctx(w,h,has_touch=touch,is_mobile=touch)
                p = c.new_page(); p.set_default_timeout(9000)
                login(p, furl, "fix32scr")
                for tool in tools:
                    try:
                        if not open_tool(p, tool): continue
                        p.wait_for_timeout(500)
                        subs = p.evaluate(r"""()=>{
                          const root=document.querySelector('#toolViewBody');
                          const els=[...root.querySelectorAll(
                            '[role=tab],.library-tabs button,.segmented button,[data-subview],[data-create-sub],[data-work-sub],[data-lib-sub]')]
                            .filter(e=>e.checkVisibility());
                          return [...new Set(els.map(e=>(e.innerText||e.getAttribute('aria-label')||'').trim().replace(/\s+/g,' ').slice(0,34)))].filter(Boolean);}""")
                        if subs: print(f"SUB{w} {tool} tabs={subs}", flush=True)
                        for name in subs[1:10]:
                            clicked = p.evaluate(r"""(n)=>{
                              const root=document.querySelector('#toolViewBody');
                              const els=[...root.querySelectorAll(
                                '[role=tab],.library-tabs button,.segmented button,[data-subview],[data-create-sub],[data-work-sub],[data-lib-sub]')]
                                .filter(e=>e.checkVisibility()
                                  &&(e.innerText||e.getAttribute('aria-label')||'').trim().replace(/\s+/g,' ').startsWith(n));
                              if(!els.length)return false; els[0].click(); return true;}""", name)
                            if not clicked: continue
                            p.wait_for_timeout(800)
                            show(f"SUB{w} {tool}:{name}", p.evaluate(AUDIT, mt))
                    except Exception as e:
                        print("sub err", w, tool, str(e)[:130], flush=True)
                c.close()

        elif mode == "detail":
            for w,h,touch,mt in [(1440,900,False,40),(390,844,True,44),(320,700,True,44)]:
                c = ctx(w,h,has_touch=touch,is_mobile=touch and w<500)
                p = c.new_page(); p.set_default_timeout(9000)
                login(p, furl, "fix32scr"); p.wait_for_timeout(600)
                p.keyboard.press("Control+,"); p.wait_for_timeout(1300)
                cats = p.evaluate(r"""()=>[...document.querySelectorAll('#spCats button')]
                  .filter(e=>e.checkVisibility())
                  .map(e=>({t:(e.innerText||'').trim().replace(/\s+/g,' ').slice(0,34),
                    cat:e.dataset.cat||e.dataset.quick||'',
                    h:Math.round(e.getBoundingClientRect().height)}))""")
                print(f"DETAIL{w} cats={cats}", flush=True)
                print(f"DETAIL{w} search", p.evaluate(r"""()=>{
                  const e=document.getElementById('spSearchInput');
                  const cl=document.getElementById('spSearchClear');
                  const r=e?.getBoundingClientRect();
                  return {h:r?Math.round(r.height):null, clearHidden:cl?.hidden,
                    title:document.getElementById('spTitle')?.innerText};}"""))
                for cat in cats:
                    if not cat["cat"]: continue
                    p.evaluate(r"""(id)=>{document.querySelector(
                      `#spCats button[data-cat="${id}"],#spCats button[data-quick="${id}"]`)?.click();}""", cat["cat"])
                    p.wait_for_timeout(900)
                    r=p.evaluate(AUDIT, {"min":mt,"body":True})
                    r={k:v for k,v in r.items() if k!="radii"}
                    # drop shell tab/composer noise
                    if "small" in r:
                        r["small"]=[x for x in r["small"] if not any(k in x for k in
                          ("Chat ","Open a new tab","Settings 128","Close Settings","Message Sangam","Model:","Attach","Knowledge sources","More message","Format","Send message"))]
                        if not r["small"]: r.pop("small")
                    show(f"DETAIL{w} settings:{cat['t']}", r)
                p.keyboard.press("Escape"); p.wait_for_timeout(400)
                # agents inner tabs + calendar views
                for tool, names in [("work.agents",["Tasks","Teams","Compare","Prompt studio","Agent runs","Approvals"]),
                                    ("work.calendar",["Month","Week","Agenda"])]:
                    try:
                        if not open_tool(p, tool): continue
                        for name in names:
                            ok=p.evaluate(r"""(n)=>{const root=document.querySelector('#toolViewBody');
                              const els=[...root.querySelectorAll('button,[role=tab]')]
                                .filter(e=>e.checkVisibility()&&(e.innerText||'').trim()===n);
                              if(!els.length)return false; els[0].click(); return true;}""", name)
                            if not ok: print(f"DETAIL{w} {tool}:{name} NOT FOUND"); continue
                            p.wait_for_timeout(900)
                            show(f"DETAIL{w} {tool}:{name}", p.evaluate(AUDIT, mt))
                    except Exception as e: print("detail err",w,tool,str(e)[:120])
                c.close()
        elif mode == "dark":
            for w,h,touch,mt in [(1440,900,False,40),(390,844,True,44)]:
                c = ctx(w,h,has_touch=touch,is_mobile=touch,color_scheme="dark")
                p = c.new_page(); p.set_default_timeout(9000)
                login(p, furl, "fix32scr")
                print(f"DARK{w} theme", p.evaluate("document.documentElement.dataset.theme||document.documentElement.className"))
                # try toggling theme via settings storage if app uses it
                show(f"DARK{w} shell", p.evaluate(AUDIT, mt))
                for tool in tools:
                    try:
                        if open_tool(p, tool):
                            p.wait_for_timeout(500)
                            r = p.evaluate(AUDIT, mt)
                            r = {k:r[k] for k in ("overflow","spill","lowContrast") if r.get(k)}
                            if r: print(f"\n== DARK{w} {tool} {json.dumps(r)}", flush=True)
                    except Exception as e:
                        print("dark err", w, tool, str(e)[:120], flush=True)
                c.close()
        elif mode == "spacing":
            # WCAG 1.4.12 text spacing injection
            css = "*{line-height:1.5!important;letter-spacing:0.12em!important;word-spacing:0.16em!important;} p{margin-bottom:2em!important;}"
            for w,h,touch in [(1440,900,False),(390,844,True)]:
                c = ctx(w,h,has_touch=touch,is_mobile=touch)
                p = c.new_page(); p.set_default_timeout(9000)
                login(p, furl, "fix32scr")
                for tool in tools:
                    try:
                        if open_tool(p, tool):
                            p.add_style_tag(content=css); p.wait_for_timeout(400)
                            r = p.evaluate(r"""()=>{
                              const root=document.querySelector('#toolViewBody');
                              const clip=[];
                              for(const e of root.querySelectorAll('button,a,label,span,td,h3')){
                                if(!e.checkVisibility()||e.children.length)continue;
                                const s=getComputedStyle(e);
                                if(e.scrollHeight>e.clientHeight+4&&['hidden','clip'].includes(s.overflowY)){
                                  const t=(e.innerText||'').trim(); if(t.length>3)
                                    clip.push(t.slice(0,36)+' sh'+e.scrollHeight+'/ch'+e.clientHeight);}
                                if(clip.length>6)break;}
                              return {overflow:document.documentElement.scrollWidth-innerWidth,clip};}""")
                            if r["overflow"] or r["clip"]:
                                print(f"\n== SPACING{w} {tool} {json.dumps(r)}", flush=True)
                    except Exception as e:
                        print("spacing err", w, tool, str(e)[:120], flush=True)
                c.close()
        browser.close()

if __name__ == "__main__":
    harness.SHOTS = SHOTS; harness.run = run; harness.main()
