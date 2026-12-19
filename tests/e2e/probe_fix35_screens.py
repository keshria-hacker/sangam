"""FIX35-C probe: screens/content/buttons/a11y, new angles vs fix34.
Leftovers: phone model-provider filter chips (21px?), Format pill
(28px visual, halo hit area?), model name truncated w/o title at 320.
Plus: coarse-pointer 44px targets on every tool (halo-aware hit test),
duplicate ids, label-in-name, aria-expanded/pressed/selected state
sanity, icon-only names, menu keyboard (Escape/focus return), plain
content patterns (1 items, shouting caps, click-here links).
Run: TMPDIR=/dev/shm/fix35c ~/workspace/sangam/.venv-linux/bin/python \
  -u tests/e2e/probe_fix35_screens.py
Env: F35_MODE=leftovers|tools|states|verify  F35_ONLY=tool,tool
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
import probe_fix8_uiux as base
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F35_SHOTS", "/dev/shm/fix35c/shots"))
SHOTS.mkdir(parents=True, exist_ok=True)
TOOLS = f29.TOOLS
login, open_tool = f29.login, f29.open_tool

AUDIT = r"""() => {
 const vis=el=>{try{const r=el.getBoundingClientRect();
   if(!(el.checkVisibility()&&r.width>0&&r.height>0
     &&!el.closest('[aria-hidden="true"],[inert],.sr-only,svg')))
     return false;
   // opacity-hidden / off-canvas ancestors (closed dropdown, sidebar)
   for(let n=el;n;n=n.parentElement){const cs=getComputedStyle(n);
     if(cs.opacity==='0'||cs.visibility==='hidden')return false;}
   return r.bottom>0&&r.top<innerHeight&&r.right>0&&r.left<innerWidth;
   }catch(e){return false;}};
 const nm=el=>(el.getAttribute('aria-label')||el.innerText||el.value
   ||el.placeholder||el.title||'').trim().replace(/\s+/g,' ').slice(0,44);
 const root=document.querySelector('#toolViewBody');
 const scope=(root&&root.checkVisibility()&&root.getBoundingClientRect().width>0)
   ?root:document.body;
 const out={};
 // duplicate ids anywhere in document (aria refs/labels break)
 const ids={}; for(const e of document.querySelectorAll('[id]'))
   ids[e.id]=(ids[e.id]||0)+1;
 const dup=Object.entries(ids).filter(([,c])=>c>1).map(([i,c])=>i+' x'+c);
 if(dup.length)out.dupIds=dup.slice(0,8);
 // coarse 44px: height<44 and halo does not rescue (hit test 4px
 // beyond top/bottom edge at centre x must land on the control)
 const small=[];
 for(const e of scope.querySelectorAll(
   'button,a[href],select,[role=button],[role=tab],[role=switch],summary,input:not([type=checkbox]):not([type=radio]):not([type=hidden])')){
   if(!vis(e)||e.disabled)continue;
   const r=e.getBoundingClientRect();
   if(r.height>=44)continue;
   // inline link inside a sentence: WCAG inline exception
   if(e.tagName==='A'&&e.parentElement&&
      /^(P|LI|SPAN|TD|SMALL|DIV)$/.test(e.parentElement.tagName)&&
      (e.parentElement.innerText||'').trim().length>(e.innerText||'').trim().length+12)
     continue;
   const cx=r.left+r.width/2;
   const hit=y=>{const t=document.elementFromPoint(cx,y);
     return t&&(t===e||e.contains(t));};
   const halo=hit(r.top-4)&&hit(r.bottom+4);
   if(halo&&r.height>=28)continue;
   small.push('"'+nm(e).slice(0,26)+'" '+Math.round(r.width)+'x'
     +Math.round(r.height)+' '+(e.className||'').toString().slice(0,34)
     +(halo?' halo-ok':''));
   if(small.length>9)break;}
 if(small.length)out.small44=[...new Set(small)].slice(0,10);
 // label-in-name: visible text must be inside accessible name
 const lin=[];
 for(const e of scope.querySelectorAll('button,a[href],[role=button]')){
   if(!vis(e))continue;
   const label=e.getAttribute('aria-label'); if(!label)continue;
   const text=(e.innerText||'').trim().replace(/\s+/g,' ');
   if(text.length>=3&&!label.toLowerCase().includes(text.toLowerCase()))
     lin.push('"'+text.slice(0,28)+'" vs aria "'+label.slice(0,36)+'"');
   if(lin.length>5)break;}
 if(lin.length)out.labelInName=[...new Set(lin)].slice(0,6);
 // aria state sanity
 const st=[];
 for(const e of scope.querySelectorAll('[aria-expanded]')){
   if(!vis(e))continue;
   const v=e.getAttribute('aria-expanded');
   if(!['true','false'].includes(v))st.push('expanded='+v+' "'+nm(e).slice(0,24)+'"');
   const ctl=e.getAttribute('aria-controls');
   if(ctl){const t=document.getElementById(ctl);
     if(t&&v==='false'&&vis(t)&&t.getBoundingClientRect().height>4
        &&!t.closest('[hidden]')&&!/^sg-long-/.test(ctl))
       st.push('expanded=false but #'+ctl+' visible ("'+nm(e).slice(0,20)+'")');
     if(t&&v==='true'&&!vis(t))
       st.push('expanded=true but #'+ctl+' hidden ("'+nm(e).slice(0,20)+'")');}}
 for(const e of scope.querySelectorAll('[role=tab]')){
   if(vis(e)&&!e.hasAttribute('aria-selected'))
     st.push('tab no aria-selected "'+nm(e).slice(0,24)+'"');}
 for(const e of scope.querySelectorAll('[role=switch],[role=checkbox],[role=radio]')){
   if(vis(e)&&!e.hasAttribute('aria-checked'))
     st.push(e.getAttribute('role')+' no aria-checked "'+nm(e).slice(0,24)+'"');}
 if(st.length)out.ariaState=[...new Set(st)].slice(0,8);
 // icon-only controls with no name at all
 const noname=[];
 for(const e of scope.querySelectorAll('button,a[href],[role=button]')){
   if(!vis(e))continue;
   if(!nm(e))noname.push(e.tagName+'.'+(e.className||'').toString().slice(0,34)
     +' #'+(e.id||''));
   if(noname.length>5)break;}
 if(noname.length)out.noName=noname;
 // plain content
 const text=(scope.innerText||'');
 const content=[];
 for(const [re,label] of [[/\b1 (items|files|results|messages|models|tabs|days|hours|minutes|seconds|users|projects|notes|events|tasks|rows|pages|images|documents|chats|tools|agents|workflows|automations|templates|skills|extensions|sources|chunks|tokens|requests|errors|warnings|changes|steps|options|fields|columns|records|entries|attempts|retries)\b/,'"1 <plural>"'],
     [/\b0 (item|file|result|message|model|day|hour|minute|second|user|project|note|event|task|row|page|image|document|chat|agent|workflow|template|skill|source|token|request|error|warning|change|step|option|field|record|entry)\b/,'"0 <singular>"'],
     [/\bclick here\b/i,'click here'],[/\bread more\b/i,'read more'],
     [/\bplease wait\b/i,'please wait'],[/\bOops\b/,'Oops'],
     [/\bfailed to\b/i,'failed to'],[/\berror:/i,'error:'],
     [/\b[A-Z]{4,}( [A-Z]{3,}){2,}\b/,'SHOUTING']]){
   const m=text.match(re);
   if(m)content.push(label+': ...'+text.slice(Math.max(0,m.index-30),
     m.index+40).replace(/\s+/g,' ')+'...');}
 if(content.length)out.content=content.slice(0,8);
 // spill at this width
 const spill=[];
 for(const e of scope.querySelectorAll('*')){
   if(!vis(e))continue; const r=e.getBoundingClientRect();
   if(r.right<=innerWidth+2&&r.left>=-2)continue;
   let n=e.parentElement,sc=false;
   while(n&&n!==scope){if(['auto','scroll'].includes(
     getComputedStyle(n).overflowX)){sc=true;break;}n=n.parentElement;}
   if(sc)continue;
   spill.push((nm(e)||e.tagName+'.'+(e.className||'').toString().slice(0,24))
     +' L'+Math.round(r.left)+' R'+Math.round(r.right)+'/'+innerWidth);
   if(spill.length>5)break;}
 if(spill.length)out.spill=spill;
 return out;
}"""

def show(label, r):
    keep = {k: v for k, v in r.items() if v not in ([], 0, None, "")}
    if keep:
        print(f"\n== {label} {json.dumps(keep)}", flush=True)

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix35scr", "password": "Probe-Test-Password-123"})
    mode = os.environ.get("F35_MODE", "leftovers")
    only = os.environ.get("F35_ONLY", "")
    tools = [t for t in TOOLS if not only or t in only.split(",")]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w=1440, h=900, **kw):
            c = browser.new_context(viewport={"width": w, "height": h},
                                    service_workers="block", **kw)
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',"
                f"{json.dumps(burl + '/api')});")
            return c
        if mode in ("leftovers", "verify"):
            for w, h in [(320, 700), (390, 844)]:
                c = ctx(w, h, has_touch=True, is_mobile=True)
                p = c.new_page(); p.set_default_timeout(9000)
                errs = []; p.on("pageerror", lambda e: errs.append(str(e)[:120]))
                login(p, furl, "fix35scr"); p.wait_for_timeout(900)
                print(f"\nLEFT{w} composer", p.evaluate(r"""() => {
                  const q=s=>document.querySelector(s);
                  const box=e=>{if(!e)return null;const r=e.getBoundingClientRect();
                    return {w:Math.round(r.width),h:Math.round(r.height),
                      x:Math.round(r.x),y:Math.round(r.y)};};
                  const fmt=q('[data-format-toggle]');
                  const hit=(e,dx,dy)=>{const r=e.getBoundingClientRect();
                    const t=document.elementFromPoint(r.left+r.width/2+dx,
                      dy<0?r.top+dy:r.bottom+dy);
                    return !!(t&&(t===e||e.contains(t)));};
                  const name=q('.model-name');
                  return {coarse:matchMedia('(pointer:coarse)').matches,
                    composer:box(q('#composer')),
                    format:fmt?{...box(fmt),text:fmt.innerText.trim(),
                      hitAbove6:hit(fmt,0,-6),hitBelow6:hit(fmt,0,6),
                      hitAbove10:hit(fmt,0,-10),hitBelow10:hit(fmt,0,10)}:null,
                    modelBtn:box(q('#modelSelectorBtn')),
                    modelName:name?{text:name.textContent,
                      scrollW:name.scrollWidth,clientW:name.clientWidth,
                      truncated:name.scrollWidth>name.clientWidth+2,
                      title:name.title||null,
                      btnTitle:q('#modelSelectorBtn').title,
                      aria:q('#modelSelectorBtn').getAttribute('aria-label')}:null};
                }"""), flush=True)
                # open model menu, measure provider chips + options
                p.locator("#modelSelectorBtn").click(); p.wait_for_timeout(900)
                print(f"LEFT{w} modelmenu", p.evaluate(r"""() => {
                  const chips=[...document.querySelectorAll(
                    '#modelProviderFilters button')].filter(e=>e.checkVisibility());
                  const hit=(e,dy)=>{const r=e.getBoundingClientRect();
                    const t=document.elementFromPoint(r.left+r.width/2,
                      dy<0?r.top+dy:r.bottom+dy);
                    return !!(t&&(t===e||e.contains(t)));};
                  const opts=[...document.querySelectorAll('.model-option')]
                    .filter(e=>e.checkVisibility());
                  const names=[...document.querySelectorAll('.model-option-name')]
                    .filter(e=>e.checkVisibility()).map(e=>({
                      text:e.textContent.slice(0,40),
                      truncated:e.scrollWidth>e.clientWidth+2,
                      title:e.title||e.closest('button')?.title||null}));
                  return {chips:chips.map(e=>{const r=e.getBoundingClientRect();
                      return {t:e.innerText.trim(),w:Math.round(r.width),
                        h:Math.round(r.height),font:getComputedStyle(e).fontSize,
                        hitAbove4:hit(e,-4),hitBelow4:hit(e,4),
                        belowEl:(()=>{const r=e.getBoundingClientRect();
                          const t=document.elementFromPoint(
                            r.left+r.width/2,r.bottom+4);
                          return t?t.tagName+'.'+(t.className||'')
                            .toString().slice(0,30):null;})(),
                        after:getComputedStyle(e,'::after').inset,
                        rect:(()=>{const q=e.getBoundingClientRect();return [Math.round(q.top),Math.round(q.bottom)];})()};}),
                    chipRow:(()=>{const e=document.querySelector(
                      '#modelProviderFilters');const r=e.getBoundingClientRect();
                      return {h:Math.round(r.height),
                        pad:getComputedStyle(e).padding,
                        rect:[Math.round(r.top),Math.round(r.bottom)],
                        listTop:Math.round(document.querySelector(
                          '.model-list').getBoundingClientRect().top)};})(),
                    options:opts.slice(0,4).map(e=>{const r=
                      e.getBoundingClientRect();
                      return {h:Math.round(r.height),
                        t:e.innerText.trim().replace(/\s+/g,' ').slice(0,40)};}),
                    names:names.slice(0,6),
                    search:(()=>{const i=document.querySelector('#modelSearch');
                      const r=i.getBoundingClientRect();
                      const row=document.querySelector('.model-dropdown-search')
                        .getBoundingClientRect();
                      return {inputH:Math.round(r.height),
                        rowH:Math.round(row.height)};})(),
                    dropdown:(()=>{const r=document.querySelector(
                      '#modelDropdown').getBoundingClientRect();
                      return {w:Math.round(r.width),h:Math.round(r.height),
                        x:Math.round(r.x)};})()};
                }"""), flush=True)
                p.screenshot(path=str(SHOTS / f"left-{w}-modelmenu.png"))
                p.keyboard.press("Escape"); p.wait_for_timeout(400)
                print(f"LEFT{w} afterEscape focus", p.evaluate(
                    "()=>document.activeElement?.id||document.activeElement?.tagName"),
                    "errors", errs[:3], flush=True)
                c.close()
        if mode in ("tools", "verify"):
            for w, h, touch in [(390, 844, True), (320, 700, True)]:
                c = ctx(w, h, has_touch=touch, is_mobile=True)
                p = c.new_page(); p.set_default_timeout(9000)
                errs = []; p.on("pageerror", lambda e: errs.append(str(e)[:120]))
                login(p, furl, "fix35scr")
                show(f"W{w} chrome", p.evaluate(AUDIT))
                for tool in tools:
                    try:
                        if open_tool(p, tool):
                            p.wait_for_timeout(650)
                            show(f"W{w} {tool}", p.evaluate(AUDIT))
                    except Exception as e:
                        print("err", w, tool, str(e)[:130], flush=True)
                print(f"W{w} pageerrors", errs[:4], flush=True); c.close()
        if mode in ("states", "verify"):
            for w, h, touch in [(1440, 900, False), (390, 844, True)]:
                c = ctx(w, h, has_touch=touch, is_mobile=touch)
                p = c.new_page(); p.set_default_timeout(9000)
                errs = []; p.on("pageerror", lambda e: errs.append(str(e)[:120]))
                login(p, furl, "fix35scr"); p.wait_for_timeout(700)
                # More menu: open, audit, Escape, focus return
                for name, opener in [
                        ("more", "#composerMoreBtn"),
                        ("model", "#modelSelectorBtn"),
                        ("tabpicker", "#tabAdd")]:
                    try:
                        p.locator(opener).first.click(); p.wait_for_timeout(800)
                        show(f"S{w} {name}-open", p.evaluate(AUDIT))
                        p.keyboard.press("Escape"); p.wait_for_timeout(450)
                        print(f"S{w} {name} afterEscape focus=",
                              p.evaluate("()=>document.activeElement?.id||"
                                         "document.activeElement?.tagName"),
                              flush=True)
                    except Exception as e:
                        print(f"S{w} {name} err", str(e)[:120], flush=True)
                # palette + shortcuts
                for name, keys in [("palette", "Control+p")]:
                    try:
                        p.locator("#messageInput").click()
                        p.keyboard.press("Escape")
                        p.evaluate("()=>document.body.focus()")
                        p.keyboard.press(keys); p.wait_for_timeout(800)
                        show(f"S{w} {name}-open", p.evaluate(AUDIT))
                        p.keyboard.press("Escape"); p.wait_for_timeout(400)
                    except Exception as e:
                        print(f"S{w} {name} err", str(e)[:120], flush=True)
                # settings categories audit (body scope via AUDIT fallback
                # only when tool view hidden; force by closing tool view)
                try:
                    p.keyboard.press("Control+,"); p.wait_for_timeout(1300)
                    cats = p.evaluate(r"""()=>[...document.querySelectorAll(
                      '#spCats button')].filter(e=>e.checkVisibility())
                      .map(e=>(e.innerText||'').trim().replace(/\s+/g,' ')
                      .slice(0,30))""")
                    print(f"S{w} settings cats={cats}", flush=True)
                    for cat in cats:
                        p.evaluate(r"""(n)=>{const els=[...document
                          .querySelectorAll('#spCats button')]
                          .filter(e=>e.checkVisibility()&&(e.innerText||'')
                          .trim().replace(/\s+/g,' ').startsWith(n));
                          els[0]?.click();}""", cat)
                        p.wait_for_timeout(650)
                        show(f"S{w} settings:{cat}", p.evaluate(AUDIT))
                except Exception as e:
                    print(f"S{w} settings err", str(e)[:140], flush=True)
                print(f"S{w} pageerrors", errs[:4], flush=True); c.close()
        if mode in ("deep", "verify"):
            plans = [
                ("create.image", None), ("create.voice", None),
                ("work.email", "Compose"), ("work.calendar", "New event"),
                ("work.automations", "New automation"),
                ("knowledge.files", None), ("settings.models", None),
                ("create.documents", "New blank"),
                ("work.workflows", "New workflow"),
                ("library.templates", "New prompt"),
            ]
            for w, h in [(390, 844), (1440, 900)]:
                c = ctx(w, h, has_touch=w < 500, is_mobile=w < 500)
                p = c.new_page(); p.set_default_timeout(9000)
                errs = []; p.on("pageerror", lambda e: errs.append(str(e)[:120]))
                login(p, furl, "fix35scr")
                for tool, name in plans:
                    if only and tool not in only.split(","): continue
                    try:
                        if not open_tool(p, tool): continue
                        p.wait_for_timeout(700)
                        if name:
                            ok = p.evaluate(r"""(n)=>{const r=document
                              .querySelector('#toolViewBody');
                              const els=[...r.querySelectorAll(
                                'button,a[href],[role=button]')]
                                .filter(e=>e.checkVisibility()
                                  &&(e.innerText||'').trim()
                                  .replace(/\s+/g,' ').startsWith(n));
                              if(!els.length)return false;
                              els[0].click(); return true;}""", name)
                            print(f"DEEP{w} {tool} click {name!r} ok={ok}",
                                  flush=True)
                            if not ok: continue
                            p.wait_for_timeout(1500)
                        show(f"DEEP{w} {tool}:{name}", p.evaluate(AUDIT))
                        p.keyboard.press("Escape"); p.wait_for_timeout(350)
                    except Exception as e:
                        print("deep err", w, tool, str(e)[:140], flush=True)
                print(f"DEEP{w} pageerrors", errs[:3], flush=True); c.close()
        if mode in ("focus", "verify"):
            for w, h, kw in [(1440, 900, {}),
                             (390, 844, dict(has_touch=True, is_mobile=True)),
                             (1440, 900, dict(forced_colors="active"))]:
                c = ctx(w, h, **kw)
                p = c.new_page(); p.set_default_timeout(9000)
                login(p, furl, "fix35scr"); p.wait_for_timeout(700)
                seen = []
                for _ in range(28):
                    p.keyboard.press("Tab"); p.wait_for_timeout(120)
                    seen.append(p.evaluate(r"""() => {
                      const e=document.activeElement;
                      if(!e||e===document.body)return null;
                      const s=getComputedStyle(e);
                      const r=e.getBoundingClientRect();
                      return {name:(e.getAttribute('aria-label')
                          ||e.innerText||e.placeholder||e.id||e.tagName)
                          .trim().replace(/\s+/g,' ').slice(0,34),
                        outline:s.outlineStyle+' '+s.outlineWidth,
                        shadow:s.boxShadow.slice(0,40),
                        border:s.borderTopColor,
                        w:Math.round(r.width),h:Math.round(r.height),
                        inView:r.bottom>0&&r.top<innerHeight
                          &&r.right>0&&r.left<innerWidth};}"""))
                tag = "forced" if kw.get("forced_colors") else str(w)
                print(f"FOCUS{tag}", json.dumps([x for x in seen if x]),
                      flush=True)
                show(f"FOCUS{tag} audit", p.evaluate(AUDIT))
                c.close()
        browser.close()

if __name__ == "__main__":
    harness.SHOTS = SHOTS; harness.run = run; harness.main()
