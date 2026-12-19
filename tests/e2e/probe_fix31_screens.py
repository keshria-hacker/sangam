"""FIX31-D probe: new angles vs fix30 — 320/768/1920 widths, alignment
census, snake/camel/ALL-CAPS visible text, target spacing, CLS shift
sources, API-error + slow-loading states, focus-obscured tab walks,
forced-colors / reduced-motion. Non-chat surfaces; composer untouched.
Run: TMPDIR=/dev/shm/s31d ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix31_screens.py
Env: F31_MODE=widths|cls|errors|focus|verify  F31_ONLY=tool,tool
"""
from __future__ import annotations
import json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F31_SHOTS", "/dev/shm/s31d/shots"))
SHOTS.mkdir(parents=True, exist_ok=True)
TOOLS = f29.TOOLS
login, open_tool = f29.login, f29.open_tool

CLS_SRC = """
window.__shifts=[];
try{new PerformanceObserver(l=>{for(const e of l.getEntries()){
 if(e.hadRecentInput)continue;
 const src=(e.sources||[]).slice(0,4).map(s=>{
   const n=s.node; let d='?';
   if(n&&n.nodeType===1)d=n.tagName.toLowerCase()+'.'+(n.className||'').toString().split(/\\s+/).slice(0,2).join('.')
     +' "'+(n.innerText||'').trim().replace(/\\s+/g,' ').slice(0,36)+'"';
   else if(n)d='text:"'+(n.textContent||'').trim().slice(0,36)+'"';
   return d+' '+(s.previousRect?Math.round(s.previousRect.y):'?')+'->'+(s.currentRect?Math.round(s.currentRect.y):'?');});
 window.__shifts.push({v:Math.round(e.value*10000)/10000,src});}})
 .observe({type:'layout-shift',buffered:true});}catch(e){}
"""

AUDIT = r"""() => {
 const vis=el=>{try{const r=el.getBoundingClientRect();
   return el.checkVisibility()&&r.width>0&&r.height>0
     &&!el.closest('[aria-hidden="true"],[inert],.sr-only,svg')
     &&getComputedStyle(el).opacity!=='0';}catch(e){return false;}};
 const nm=el=>(el.getAttribute('aria-label')||el.innerText||el.value
   ||el.placeholder||el.title||'').trim().replace(/\s+/g,' ').slice(0,40);
 const root=document.querySelector('#toolViewBody')||document.body;
 // elements spilling past viewport (not inside a horizontal scroller)
 const spill=[];
 for(const e of root.querySelectorAll('*')){
   if(!vis(e))continue; const r=e.getBoundingClientRect();
   if(r.right<=innerWidth+2&&r.left>=-2)continue;
   let n=e.parentElement,scroller=false;
   while(n&&n!==root){const s=getComputedStyle(n);
     if(['auto','scroll'].includes(s.overflowX)){scroller=true;break;} n=n.parentElement;}
   if(scroller)continue;
   spill.push(nm(e)||e.tagName+'.'+(e.className||'').toString().slice(0,26)
     +' L'+Math.round(r.left)+' R'+Math.round(r.right)+'/'+innerWidth);
   if(spill.length>7)break;}
 // snake_case / camelCase / long ALL-CAPS visible leaf text
 const snake=[],camel=[],caps=[];
 for(const e of root.querySelectorAll('p,span,li,td,label,button,a,small,h2,h3,h4,div,option,summary')){
   if(!vis(e)||e.children.length)continue;
   if(e.closest('.poster-layer,.poster-stage,code,pre'))continue;
   const t=(e.innerText||'').trim(); if(t.length<4)continue;
   const sm=t.match(/\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b/);
   if(sm&&snake.length<8)snake.push(sm[0]+' :: '+t.slice(0,52));
   const cm=t.match(/\b[a-z]+(?:[A-Z][a-z]+){2,}\b/);
   if(cm&&camel.length<6)camel.push(cm[0]+' :: '+t.slice(0,52));
   if(/^[A-Z][A-Z0-9 ,\-/&]{11,}$/.test(t)&&caps.length<6)caps.push(t.slice(0,52));
 }
 // sibling button height variance + tiny adjacent gaps
 const rowVar=[],gaps=[];
 for(const parent of root.querySelectorAll('div,section,form,header,footer,li')){
   const btns=[...parent.children].filter(c=>vis(c)
     &&(c.tagName==='BUTTON'||c.getAttribute('role')==='button'));
   if(btns.length<2)continue;
   const hs=btns.map(b=>Math.round(b.getBoundingClientRect().height));
   if(Math.max(...hs)-Math.min(...hs)>6)
     rowVar.push(btns.map((b,i)=>nm(b).slice(0,18)+'='+hs[i]).join(' | ').slice(0,110));
   const sorted=btns.map(b=>b.getBoundingClientRect())
     .sort((a,b)=>a.left-b.left);
   for(let i=1;i<sorted.length;i++){
     const g=sorted[i].left-sorted[i-1].right;
     const sameRow=Math.abs(sorted[i].top-sorted[i-1].top)<10;
     if(sameRow&&g>=0&&g<4&&gaps.length<6)
       gaps.push('gap '+Math.round(g)+'px near y'+Math.round(sorted[i].top));}
   if(rowVar.length>5)break;
 }
 // heading left-edge alignment
 const hx=[...new Set([...root.querySelectorAll('h2,h3')]
   .filter(vis).map(e=>Math.round(e.getBoundingClientRect().left)))].sort((a,b)=>a-b);
 // unnamed controls / vague links / input typing
 const unnamed=[],vague=[],badType=[];
 for(const e of root.querySelectorAll('button,a[href],[role=button]')){
   if(!vis(e))continue;
   const name=(e.getAttribute('aria-label')||e.innerText||e.title||'').trim();
   if(!name)unnamed.push(e.tagName+'.'+(e.className||'').toString().slice(0,30));
   if(/^(click here|here|more|link|go|ok)$/i.test(name))vague.push(name);
 }
 for(const e of root.querySelectorAll('input')){
   if(!vis(e))continue;
   const hint=((e.placeholder||'')+' '+(e.getAttribute('aria-label')||'')+' '+(e.name||'')).toLowerCase();
   const type=(e.getAttribute('type')||'text').toLowerCase();
   if(/e-?mail/.test(hint)&&type!=='email')badType.push('email as '+type);
   if(/\b(url|website|link address)\b/.test(hint)&&type==='text')badType.push('url as text');
   if(/password/.test(hint)&&type!=='password')badType.push('password as '+type);
 }
 // empty-state presence (informational)
 const empty=[...root.querySelectorAll('*')].filter(e=>vis(e)&&!e.children.length
   &&/^(no |nothing|empty|not set up|none yet)/i.test((e.innerText||'').trim()))
   .map(e=>(e.innerText||'').trim().slice(0,60)).slice(0,3);
 return {overflow:document.documentElement.scrollWidth-innerWidth,
   spill,snake,camel,caps,rowVar:[...new Set(rowVar)].slice(0,5),
   gaps:[...new Set(gaps)],hx:hx.slice(0,10),
   unnamed:[...new Set(unnamed)].slice(0,6),vague,badType:[...new Set(badType)],empty};
}"""

FOCUS_CHECK = r"""() => {
 const e=document.activeElement;
 if(!e||e===document.body)return 'body';
 const r=e.getBoundingClientRect(),s=getComputedStyle(e);
 const cx=Math.min(Math.max(r.left+r.width/2,1),innerWidth-1);
 const cy=Math.min(Math.max(r.top+r.height/2,1),innerHeight-1);
 const hit=document.elementFromPoint(cx,cy);
 const covered=hit&&hit!==e&&!e.contains(hit)&&!hit.contains(e);
 const name=(e.getAttribute('aria-label')||e.innerText||e.placeholder||e.id||e.tagName)
   .toString().trim().replace(/\s+/g,' ').slice(0,34);
 return name+' '+Math.round(r.width)+'x'+Math.round(r.height)
   +' y'+Math.round(r.top)+'/'+innerHeight
   +(r.top<0||r.bottom>innerHeight?' OFFVIEW':'')
   +(covered?' COVERED-BY '+(hit.className||hit.tagName).toString().slice(0,30):'')
   +' outline:'+s.outlineStyle+'/'+s.outlineWidth
   +' shadow:'+(s.boxShadow==='none'?'none':'yes');
}"""

def show(label, r):
    keep = {k: v for k, v in r.items() if v not in ([], 0, None, "")}
    # hx alone is informational only when many distinct edges
    if set(keep) <= {"hx", "empty"} and len(keep.get("hx", [])) <= 4:
        keep.pop("hx", None)
    if keep:
        print(f"\n== {label} {json.dumps(keep)}", flush=True)

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix31scr", "password": "Probe-Test-Password-123"})
    mode = os.environ.get("F31_MODE", "widths")
    only = os.environ.get("F31_ONLY", "")
    tools = [t for t in TOOLS if not only or t in only.split(",")]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w=1440, h=900, **kw):
            c = browser.new_context(viewport={"width": w, "height": h},
                                    service_workers="block", **kw)
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            c.add_init_script(CLS_SRC)
            return c
        if mode == "widths":
            for w, h, touch in [(320, 700, True), (768, 1024, True),
                                (1920, 1080, False)]:
                c = ctx(w, h, has_touch=touch, is_mobile=touch and w < 500)
                p = c.new_page(); p.set_default_timeout(8000)
                errs = []; p.on("pageerror", lambda e: errs.append(str(e)[:120]))
                login(p, furl, "fix31scr")
                show(f"W{w} shell", p.evaluate(AUDIT))
                for tool in tools:
                    try:
                        if open_tool(p, tool):
                            p.wait_for_timeout(500)
                            show(f"W{w} {tool}", p.evaluate(AUDIT))
                    except Exception as e:
                        print("width err", w, tool, str(e)[:130], flush=True)
                print(f"W{w} pageerrors", errs[:4]); c.close()
        elif mode == "cls":
            for w, h, touch in [(1440, 900, False), (390, 844, True)]:
                c = ctx(w, h, has_touch=touch, is_mobile=touch)
                p = c.new_page(); p.set_default_timeout(8000)
                login(p, furl, "fix31scr"); p.wait_for_timeout(1500)
                print(f"CLS{w} shell-after-login",
                      p.evaluate("()=>window.__shifts"))
                for tool in tools:
                    try:
                        p.evaluate("()=>{window.__shifts=[];}")
                        if open_tool(p, tool):
                            p.wait_for_timeout(1600)
                            shifts = p.evaluate("()=>window.__shifts")
                            total = round(sum(s["v"] for s in shifts), 4)
                            if total > 0.005:
                                print(f"CLS{w} {tool} total={total} {json.dumps(shifts[:6])}",
                                      flush=True)
                    except Exception as e:
                        print("cls err", w, tool, str(e)[:130], flush=True)
                c.close()
        elif mode == "errors":
            state = {"mode": "ok"}
            for tool in tools:
                c = ctx(); p = c.new_page(); p.set_default_timeout(8000)
                errs = []; p.on("pageerror", lambda e: errs.append(str(e)[:120]))
                login(p, furl, "fix31scr")
                def handler(route):
                    url = route.request.url
                    if state["mode"] == "fail" and "/api/" in url \
                            and not any(k in url for k in
                                        ("/auth/", "/chats", "/user/settings")):
                        route.fulfill(status=500, content_type="application/json",
                                      body='{"detail":"Internal Server Error"}')
                    elif state["mode"] == "slow" and "/api/" in url \
                            and not any(k in url for k in
                                        ("/auth/", "/chats", "/user/settings")):
                        time.sleep(2.2)
                        try: route.continue_()
                        except Exception: pass
                    else:
                        route.continue_()
                p.route("**/*", handler)
                try:
                    state["mode"] = "slow"
                    # open without the long settle: inspect mid-load
                    p.locator("#tabAdd").click(); p.wait_for_timeout(550)
                    if p.locator(f'[data-tab-tool="{tool}"]').count() == 0:
                        try:
                            p.locator("[data-picker-all]").click()
                            p.wait_for_timeout(400)
                        except Exception: pass
                    if p.locator(f'[data-tab-tool="{tool}"]').count() == 0:
                        print(tool, "NOT IN PICKER"); c.close(); continue
                    p.evaluate("(t)=>{document.querySelector(`[data-tab-tool=\"${t}\"]`)?.click();}", tool)
                    p.wait_for_timeout(900)
                    loading = p.evaluate(r"""()=>{
                      const root=document.querySelector('#toolViewBody');
                      if(!root)return 'no-root';
                      const busy=root.getAttribute('aria-busy')
                        ||root.querySelector('[aria-busy="true"]')?'busy':'';
                      const skel=root.querySelectorAll('[class*=skeleton],[class*=shimmer]').length;
                      const txt=(root.innerText||'').trim().replace(/\s+/g,' ');
                      return {busy,skel,len:txt.length,
                        loadTxt:/loading|please wait/i.test(txt),
                        head:txt.slice(0,90)};}""")
                    p.wait_for_timeout(3200)
                    state["mode"] = "ok"
                    # close tab, reopen under failure
                    p.evaluate(r"""()=>{const b=document.querySelector(
                      '.tab.tab-active .tab-close,[data-close-tab]');
                      b?.click();}""")
                    p.wait_for_timeout(500)
                    state["mode"] = "fail"
                    if open_tool(p, tool):
                        p.wait_for_timeout(1200)
                        r = p.evaluate(r"""()=>{
                          const root=document.querySelector('#toolViewBody');
                          const txt=(root?.innerText||'').trim().replace(/\s+/g,' ');
                          const retry=[...root.querySelectorAll('button')]
                            .filter(e=>e.checkVisibility()
                              &&/retry|try again|reload/i.test(e.innerText||''))
                            .map(e=>(e.innerText||'').trim().slice(0,30));
                          const live=[...document.querySelectorAll('[role=alert],[aria-live]')]
                            .filter(e=>e.checkVisibility()&&(e.innerText||'').trim())
                            .map(e=>(e.innerText||'').trim().slice(0,80)).slice(0,3);
                          return {len:txt.length,retry,live,
                            raw500:/\b500\b|internal server error/i.test(txt),
                            errWords:/couldn|failed|went wrong|unable|error/i.test(txt),
                            head:txt.slice(0,160)};}""")
                        print(f"ERR {tool} loading={json.dumps(loading)} fail={json.dumps(r)} errs={errs[:2]}",
                              flush=True)
                    state["mode"] = "ok"
                except Exception as e:
                    print("errors err", tool, str(e)[:160], flush=True)
                    state["mode"] = "ok"
                c.close()
        elif mode == "focus":
            # tab walks: focus obscured / offview / invisible outline
            for tool in tools:
                c = ctx(); p = c.new_page(); p.set_default_timeout(8000)
                login(p, furl, "fix31scr")
                try:
                    if not open_tool(p, tool):
                        c.close(); continue
                    p.evaluate(r"""()=>{const r=document.querySelector('#toolViewBody');
                      r.scrollTop=0;
                      const f=r.querySelector('button,input,select,textarea,a[href],[tabindex]');
                      f?.focus();}""")
                    bad = []
                    for _ in range(36):
                        p.keyboard.press("Tab"); p.wait_for_timeout(90)
                        s = p.evaluate(FOCUS_CHECK)
                        if any(k in s for k in ("COVERED", "OFFVIEW")) \
                                or ("outline:none" in s and "shadow:none" in s
                                    and s != "body"):
                            bad.append(s)
                        if s == "body":
                            break
                    if bad:
                        print(f"FOCUS {tool}:"); [print("  ", b) for b in bad]
                except Exception as e:
                    print("focus err", tool, str(e)[:130], flush=True)
                c.close()
            # forced-colors + reduced-motion
            for label, kw in [("forced-colors", {"forced_colors": "active"}),
                              ("reduced-motion", {"reduced_motion": "reduce"})]:
                c = ctx(**kw); p = c.new_page(); p.set_default_timeout(8000)
                login(p, furl, "fix31scr")
                for tool in tools[:12]:
                    try:
                        if open_tool(p, tool):
                            r = p.evaluate(r"""()=>{
                              const root=document.querySelector('#toolViewBody');
                              const btns=[...root.querySelectorAll('button')]
                                .filter(e=>e.checkVisibility()).slice(0,20);
                              const noBorder=btns.filter(e=>{
                                const s=getComputedStyle(e);
                                return parseFloat(s.borderTopWidth)===0
                                  &&s.backgroundColor==='rgba(0, 0, 0, 0)';})
                                .map(e=>(e.innerText||'').trim().slice(0,24));
                              const anims=document.getAnimations()
                                .filter(a=>a.playState==='running').length;
                              return {overflow:document.documentElement.scrollWidth-innerWidth,
                                noBorder:noBorder.slice(0,5),anims};}""")
                            show(f"{label} {tool}", r)
                    except Exception as e:
                        print(label, "err", tool, str(e)[:120], flush=True)
                c.close()
        elif mode == "detail":
            for w, h, touch in [(1440, 900, False), (390, 844, True),
                                (320, 700, True), (768, 1024, True)]:
                c = ctx(w, h, has_touch=touch, is_mobile=touch and w < 500)
                p = c.new_page(); p.set_default_timeout(8000)
                login(p, furl, "fix31scr")
                for tool in ("create.documents", "work.activity",
                             "create.poster", "library.templates",
                             "library.mcp", "work.agents", "work.code"):
                    try:
                        if not open_tool(p, tool):
                            continue
                        p.wait_for_timeout(1600)
                        r = p.evaluate(r"""()=>{
                          const q=s=>document.querySelector(s);
                          const rect=s=>{const e=q(s);if(!e)return null;
                            const r=e.getBoundingClientRect();
                            return [Math.round(r.left),Math.round(r.top),
                              Math.round(r.width),Math.round(r.height)];};
                          const spill=[...document.querySelectorAll('#toolViewBody *')]
                            .filter(e=>{try{const r=e.getBoundingClientRect();
                              return e.checkVisibility()&&r.width>0
                                &&(r.right>innerWidth+2||r.left<-2);}catch(x){return false;}})
                            .slice(0,8).map(e=>{const r=e.getBoundingClientRect();
                              return e.tagName+'.'+(e.className||'').toString().slice(0,28)
                                +' L'+Math.round(r.left)+' R'+Math.round(r.right)
                                +' "'+(e.innerText||e.getAttribute('aria-label')||'').trim().slice(0,30)+'"';});
                          return {tabs:rect('.library-tabs'),job:rect('#createSubviewJob'),
                            sub:rect('#createSubBody'),workSub:rect('#workSubBody'),
                            live:rect('#liveRuns'),ops:rect('#opsStrip'),
                            needs:rect('#needsYou'),crew:rect('[data-crew-list]'),
                            liveTxt:(q('#liveRuns')?.innerText||'').slice(0,80),
                            needsTxt:(q('#needsYou')?.innerText||'').slice(0,80),
                            spill};}""")
                        print(f"DETAIL{w} {tool} {json.dumps(r)}", flush=True)
                    except Exception as e:
                        print("detail err", w, tool, str(e)[:130], flush=True)
                if w == 1440:
                    if open_tool(p, "work.calendar"):
                        p.evaluate(r"""()=>{const e=document.querySelector(
                          'input[name="due_at"]');e?.scrollIntoView();e?.focus();}""")
                        p.wait_for_timeout(300)
                        print("DUE focus", p.evaluate(r"""()=>{
                          const e=document.activeElement,s=getComputedStyle(e);
                          return {name:e.getAttribute('aria-label'),
                            fv:e.matches(':focus-visible'),f:e.matches(':focus'),
                            outline:s.outlineStyle+'/'+s.outlineWidth+'/'+s.outlineColor,
                            border:s.borderTopColor,shadow:s.boxShadow};}"""))
                        p.keyboard.press("Tab"); p.wait_for_timeout(200)
                        p.keyboard.press("Shift+Tab"); p.wait_for_timeout(200)
                        print("DUE tab-back focus", p.evaluate(r"""()=>{
                          const e=document.activeElement,s=getComputedStyle(e);
                          return {name:e.getAttribute('aria-label')||e.tagName,
                            fv:e.matches(':focus-visible'),
                            outline:s.outlineStyle+'/'+s.outlineWidth};}"""))
                c.close()
        elif mode == "verify":
            for w, h, touch in [(320, 700, True), (390, 844, True),
                                (768, 1024, True), (1440, 900, False),
                                (1920, 1080, False)]:
                c = ctx(w, h, has_touch=touch, is_mobile=touch and w < 500)
                p = c.new_page(); p.set_default_timeout(8000)
                login(p, furl, "fix31scr")
                show(f"VERIFY{w} shell", p.evaluate(AUDIT))
                for tool in tools:
                    try:
                        p.evaluate("()=>{window.__shifts=[];}")
                        if open_tool(p, tool):
                            p.wait_for_timeout(900)
                            show(f"VERIFY{w} {tool}", p.evaluate(AUDIT))
                            shifts = p.evaluate("()=>window.__shifts")
                            total = round(sum(s["v"] for s in shifts), 4)
                            if total > 0.01:
                                print(f"VERIFY-CLS{w} {tool} total={total} {json.dumps(shifts[:4])}",
                                      flush=True)
                    except Exception as e:
                        print("verify err", w, tool, str(e)[:130], flush=True)
                c.close()
        browser.close()

if __name__ == "__main__":
    harness.SHOTS = SHOTS; harness.run = run; harness.main()
