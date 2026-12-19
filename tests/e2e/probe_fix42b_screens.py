"""FIX42-D probe B: settings sections, accessible-name duplicates,
checkbox/radio label target size, document heading outline, dark-theme
contrast subset, tab picker + profile menu open states, poster layer
colours, library-tab strip scroll/active visibility.
Run: TMPDIR=/dev/shm/s42d ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix42b_screens.py
"""
from __future__ import annotations
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
import probe_fix8_uiux as base
import probe_fix42_screens as f42
from playwright.sync_api import sync_playwright
login, open_tool = f29.login, f29.open_tool
AUDIT = f42.AUDIT

EXTRA = r"""() => {
 const vis=el=>{try{const r=el.getBoundingClientRect();
   return el.checkVisibility({checkOpacity:false})&&r.width>0&&r.height>0
     &&!el.closest('[inert],.sr-only');}catch(e){return false;}};
 const root=document.querySelector('#toolViewBody');
 const scope=(root&&root.checkVisibility()&&root.getBoundingClientRect().width>0)?root:document.body;
 const name=el=>{
   const al=el.getAttribute('aria-label'); if(al) return al.trim();
   const lb=el.getAttribute('aria-labelledby');
   if(lb) return lb.split(/\s+/).map(id=>document.getElementById(id)?.innerText||'').join(' ').trim();
   if(el.labels?.length) return [...el.labels].map(l=>l.innerText).join(' ').trim();
   return (el.innerText||el.value||el.title||el.placeholder||'').trim().replace(/\s+/g,' ');};
 const out={};
 // accessible-name duplicates among buttons/links (same name, diff action?)
 const counts={};
 for(const b of scope.querySelectorAll('button,a[href],[role=button],summary')){
   if(!vis(b))continue; const n=name(b);
   if(n.length>=2&&n.length<=60)counts[n]=(counts[n]||0)+1;}
 out.dupAccessibleNames=Object.entries(counts).filter(([,n])=>n>1)
   .map(([t,n])=>'"'+t+'" x'+n).slice(0,14);
 // checkbox/radio effective target: label rect
 const small=[];
 for(const e of scope.querySelectorAll('input[type=checkbox],input[type=radio]')){
   if(!vis(e))continue;
   const lab=e.closest('label')||(e.id&&document.querySelector('label[for="'+e.id+'"]'));
   const r=(lab||e).getBoundingClientRect();
   if(r.height<40||r.width<40)
     small.push(Math.round(r.width)+'x'+Math.round(r.height)
       +(lab?' label':' NO-LABEL')+' "'+name(e).slice(0,36)+'"');
 }
 out.choiceTargets=small.slice(0,12);
 // document heading outline
 out.docHeads=[...document.querySelectorAll('h1,h2,h3')]
   .filter(vis).slice(0,8).map(h=>h.tagName+':'+h.innerText.trim().slice(0,34));
 // library tab strip: scrollable? active visible?
 const strip=document.querySelector('.library-tabs, [class*=library-tab]')?.parentElement;
 if(strip){
   const act=strip.querySelector('.active,[aria-selected="true"]');
   const sr=strip.getBoundingClientRect(), ar=act?.getBoundingClientRect();
   out.tabStrip={scrollW:strip.scrollWidth,clientW:strip.clientWidth,
     overflowX:getComputedStyle(strip).overflowX,
     active:act?act.innerText.trim().slice(0,24):null,
     activeVisible:!!ar&&ar.left>=sr.left-1&&ar.right<=sr.right+1};
 }
 return out;
}"""

def show(label, r):
    keep = {k: v for k, v in r.items()
            if k == "_density" or (v not in ([], {}, None, "")
                                   and k != "overflowX")}
    print(f"== {label} {json.dumps(keep)}", flush=True)

def fresh(browser, burl, furl, w=1440, user="fix42seed"):
    c = browser.new_context(viewport={"width": w, "height": 900},
                            has_touch=w < 500, is_mobile=w < 500,
                            service_workers="block")
    c.add_init_script(
        f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
    p = c.new_page(); p.set_default_timeout(9000)
    login(p, furl, user=user)
    return c, p

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix42seed", "password": "Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])

        # Settings sections, both widths
        for w in (1440, 390):
            c, p = fresh(browser, burl, furl, w)
            try:
                if open_tool(p, "settings.models"):
                    cats = p.locator(".sp-cat")
                    print(w, "settings cats", cats.count(), flush=True)
                    for i in range(cats.count()):
                        try:
                            cats.nth(i).click(); p.wait_for_timeout(550)
                            label = cats.nth(i).inner_text().strip().split("\n")[0]
                            show(f"{w} settings[{label}]", p.evaluate(AUDIT))
                            print(f"   extra {json.dumps(p.evaluate(EXTRA))}", flush=True)
                        except Exception as e:
                            print("settings cat err", w, i, str(e)[:140], flush=True)
            except Exception as e:
                print("settings err", w, str(e)[:200], flush=True)
            c.close()

        # Extra census on dup-label / choice-target screens
        for w in (1440, 390):
            c, p = fresh(browser, burl, furl, w)
            for tool in ("library.mcp", "library.templates", "library.skills",
                         "library.reference", "library.extensions",
                         "work.security", "work.workflows", "work.agents",
                         "work.devqa", "knowledge.research", "create.poster",
                         "work.calendar", "settings.models"):
                try:
                    if open_tool(p, tool):
                        print(f"== {w} extra {tool} {json.dumps(p.evaluate(EXTRA))}",
                              flush=True)
                except Exception as e:
                    print("extra err", w, tool, str(e)[:140], flush=True)
            c.close()

        # Poster layer colours (kicker on accent band?)
        c, p = fresh(browser, burl, furl, 1440)
        try:
            if open_tool(p, "create.poster"):
                m = p.evaluate(r"""() => [...document.querySelectorAll('#toolViewBody *')]
                  .filter(e=>['YOU ARE INVITED','Spring fair'].includes((e.innerText||'').trim()))
                  .map(e=>({t:e.innerText.trim(),fg:getComputedStyle(e).color,
                    cls:(e.className||'').toString().slice(0,30),
                    parentBg:getComputedStyle(e.parentElement).backgroundColor,
                    rect:(()=>{const r=e.getBoundingClientRect();
                      return [Math.round(r.x),Math.round(r.y),Math.round(r.width),Math.round(r.height)];})()}))""")
                print("poster-layers", json.dumps(m), flush=True)
                # layer row geometry
                m2 = p.evaluate(r"""() => [...document.querySelectorAll('#toolViewBody button')]
                  .filter(b=>/^(Select|Bring|Send|Hide) /.test(b.getAttribute('aria-label')||''))
                  .slice(0,4).map(b=>{const r=b.getBoundingClientRect();
                    return {label:b.getAttribute('aria-label').slice(0,26),
                      w:Math.round(r.width),h:Math.round(r.height),
                      radius:getComputedStyle(b).borderTopLeftRadius,
                      cls:(b.className||'').toString().slice(0,30)};})""")
                print("poster-layer-row", json.dumps(m2), flush=True)
        except Exception as e:
            print("poster err", str(e)[:200], flush=True)
        c.close()

        # Dark theme contrast subset
        for w in (1440, 390):
            c, p = fresh(browser, burl, furl, w)
            try:
                p.evaluate("document.documentElement.setAttribute('data-theme','dark')")
                p.wait_for_timeout(400)
                for tool in ("create.documents", "work.email", "work.calendar",
                             "settings.models", "knowledge.files", "create.poster"):
                    if open_tool(p, tool):
                        p.evaluate("document.documentElement.setAttribute('data-theme','dark')")
                        p.wait_for_timeout(300)
                        r = p.evaluate(AUDIT)
                        print(f"== DARK {w} {tool} contrast={json.dumps(r.get('contrast',[]))} "
                              f"hierarchy={json.dumps(r.get('hierarchy',[]))}", flush=True)
            except Exception as e:
                print("dark err", w, str(e)[:200], flush=True)
            c.close()

        # Open states: tab picker, profile menu
        for w in (1440, 390):
            c, p = fresh(browser, burl, furl, w)
            try:
                p.locator("#tabAdd").click(); p.wait_for_timeout(700)
                print(f"== {w} picker {json.dumps(p.evaluate(EXTRA))}", flush=True)
                r = p.evaluate(AUDIT)
                print(f"== {w} picker-audit {json.dumps({k:v for k,v in r.items() if k!='overflowX'})}",
                      flush=True)
                p.keyboard.press("Escape"); p.wait_for_timeout(400)
            except Exception as e:
                print("picker err", w, str(e)[:160], flush=True)
            c.close()

        browser.close()

if __name__ == "__main__":
    harness.run = run; harness.main()
