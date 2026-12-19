"""FIX39-C probe: duplicate names, label-in-name, disabled-no-reason,
320/768/1024 spill, touch height<40, img CLS reserve, nested interactive,
expanded-without-controls, empty controls.
Run: TMPDIR=/dev/shm/fix39c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix39_screens.py
Env: F39_ONLY=tool,tool F39_W=320,768,1024
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
import probe_fix8_uiux as base
from playwright.sync_api import sync_playwright
TOOLS = f29.TOOLS
login, open_tool = f29.login, f29.open_tool

AUDIT = r"""() => {
 const vis=el=>{try{const r=el.getBoundingClientRect();
   return el.checkVisibility({checkOpacity:false})&&r.width>0&&r.height>0
     &&!el.closest('[aria-hidden="true"],[inert],.sr-only')
     &&getComputedStyle(el).visibility!=='hidden';}catch(e){return false;}};
 const root=document.querySelector('#toolViewBody');
 const scope=(root&&root.checkVisibility()&&root.getBoundingClientRect().width>0)?root:document.body;
 const name=el=>{
   const al=el.getAttribute('aria-label'); if(al) return al.trim();
   const lb=el.getAttribute('aria-labelledby');
   if(lb) return lb.split(/\s+/).map(id=>document.getElementById(id)?.innerText||'').join(' ').trim();
   if(el.labels?.length) return [...el.labels].map(l=>l.innerText).join(' ').trim();
   return (el.innerText||el.value||el.title||'').trim().replace(/\s+/g,' ');};
 const out={};
 // spill beyond viewport (visible, not inside horizontal scroller)
 const spill=[];
 for(const e of scope.querySelectorAll('*')){
   if(!vis(e))continue; const r=e.getBoundingClientRect();
   if(r.right<=innerWidth+2 && r.left>=-2) continue;
   let p=e.parentElement, inScroll=false;
   while(p&&p!==scope){const s=getComputedStyle(p);
     if(['auto','scroll'].includes(s.overflowX)&&p.scrollWidth>p.clientWidth+4){inScroll=true;break;}
     p=p.parentElement;}
   if(inScroll)continue;
   const t=(e.innerText||e.getAttribute('aria-label')||'').trim().replace(/\s+/g,' ').slice(0,34);
   spill.push(e.tagName+'.'+(e.className||'').toString().slice(0,34)+' L'+Math.round(r.left)+' R'+Math.round(r.right)+' "'+t+'"');
   if(spill.length>8)break;}
 if(spill.length)out.spill=[...new Set(spill)];
 if(document.documentElement.scrollWidth>innerWidth+2)
   out.docScrollW=document.documentElement.scrollWidth+'/'+innerWidth;
 // duplicate accessible names (button/link/tab/menuitem), same name x>=2
 const counts={};
 for(const e of scope.querySelectorAll('button,a[href],[role=tab],[role=menuitem],summary')){
   if(!vis(e))continue; const n=name(e).replace(/\s+/g,' ').slice(0,140);
   if(!n)continue; const k=e.tagName+'|'+n; counts[k]=(counts[k]||0)+1;}
 const dups=Object.entries(counts).filter(([,v])=>v>=2).map(([k,v])=>v+'x '+k);
 if(dups.length)out.dupNames=dups.slice(0,10);
 // label-in-name: visible text not in aria-label
 const lin=[];
 for(const e of scope.querySelectorAll('button,a[href],[role=tab],summary')){
   if(!vis(e))continue; const al=e.getAttribute('aria-label'); if(!al)continue;
   const clone=e.cloneNode(true);
   clone.querySelectorAll('.sr-only,[aria-hidden="true"]').forEach(x=>x.remove());
   const vt=(clone.innerText||clone.textContent||'').trim().replace(/\s+/g,' ');
   if(vt&&vt.length>1&&!al.toLowerCase().includes(vt.toLowerCase()))
     lin.push('"'+vt.slice(0,34)+'" vs label "'+al.slice(0,44)+'"');}
 if(lin.length)out.labelInName=[...new Set(lin)].slice(0,8);
 // disabled without reason: no title/describedby, and no nearby hint text
 const dis=[];
 for(const e of scope.querySelectorAll('button,input,select,textarea')){
   if(!vis(e)||!e.disabled)continue;
   if(e.title||e.getAttribute('aria-describedby'))continue;
   const near=(e.closest('label,li,div,section,form')?.innerText||'')
     .replace(name(e),'').trim();
   dis.push(e.tagName+' "'+name(e).slice(0,40)+'" near:"'+near.slice(0,50)+'"');}
 if(dis.length)out.disabledNoReason=[...new Set(dis)].slice(0,10);
 // touch height <40 (report; coarse rules may raise)
 const small=[];
 for(const e of scope.querySelectorAll('button,a[href],summary,[role=tab],input:not([type=checkbox]):not([type=radio]),select')){
   if(!vis(e)||e.disabled)continue; const r=e.getBoundingClientRect();
   if(r.height<40)small.push('"'+name(e).slice(0,30)+'" '+Math.round(r.width)+'x'+Math.round(r.height)
     +' .'+(e.className||'').toString().slice(0,30));}
 if(small.length)out.heightUnder40=[...new Set(small)].slice(0,10);
 // img CLS reserve: no width/height attrs and no aspect-ratio / fixed height
 const imgs=[];
 for(const e of scope.querySelectorAll('img')){
   if(!vis(e))continue; const s=getComputedStyle(e); const r=e.getBoundingClientRect();
   const reserved=(e.getAttribute('width')&&e.getAttribute('height'))
     ||s.aspectRatio!=='auto'||e.style.height;
   if(!reserved)imgs.push((e.alt||e.src.split('/').pop()||'').slice(0,36)+' '
     +Math.round(r.width)+'x'+Math.round(r.height)+' ar='+s.aspectRatio
     +' .'+(e.className||'').toString().slice(0,26));}
 if(imgs.length)out.imgNoReserve=[...new Set(imgs)].slice(0,8);
 // nested interactive + empty controls + expanded w/o controls
 const nest=[],empty=[],exp=[];
 for(const e of scope.querySelectorAll('button,a[href]')){
   if(!vis(e))continue;
   if(e.querySelector('button,a[href],input,select,textarea'))
     nest.push(e.tagName+' "'+name(e).slice(0,34)+'" contains interactive');
   if(!name(e))empty.push(e.tagName+'.'+(e.className||'').toString().slice(0,40));}
 for(const e of scope.querySelectorAll('[aria-expanded]')){
   if(!vis(e))continue;
   if(!e.getAttribute('aria-controls'))
     exp.push('"'+name(e).slice(0,36)+'" expanded='+e.getAttribute('aria-expanded')
       +' .'+(e.className||'').toString().slice(0,30));}
 if(nest.length)out.nested=[...new Set(nest)].slice(0,6);
 if(empty.length)out.emptyControls=[...new Set(empty)].slice(0,6);
 if(exp.length)out.expandedNoControls=[...new Set(exp)].slice(0,10);
 return out;
}"""

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix39scr", "password": "Probe-Test-Password-123"})
    only = os.environ.get("F39_ONLY", "")
    tools = [t for t in TOOLS if not only or t in only.split(",")]
    widths = [int(w) for w in os.environ.get("F39_W", "390").split(",")]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w in widths:
            c = browser.new_context(viewport={"width": w, "height": 844},
                                    has_touch=w < 500, is_mobile=w < 500,
                                    service_workers="block")
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p = c.new_page(); p.set_default_timeout(9000)
            login(p, furl, user="fix39scr")
            print(f"\n### W={w} chat {json.dumps(p.evaluate(AUDIT))}")
            for tool in tools:
                try:
                    if open_tool(p, tool):
                        r = p.evaluate(AUDIT)
                        keep = {k: v for k, v in r.items() if v}
                        print(f"== {w} {tool} {json.dumps(keep)}")
                except Exception as e:
                    print("err", w, tool, str(e)[:160])
            c.close()
        browser.close()

if __name__ == "__main__":
    harness.run = run; harness.main()
