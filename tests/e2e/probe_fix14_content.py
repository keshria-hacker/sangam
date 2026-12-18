"""FIX14-CONTENT probe: copy/buttons/states/a11y on remaining surfaces.

Measures per surface: unnamed controls, duplicate accessible names,
vague one-word names, placeholder-only fields, disabled-without-reason,
heading order, tiny text (<12px), low contrast text (WCAG ratio),
small targets, images without alt, empty-state copy, jargon in visible
text. Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix14_content.py
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
from playwright.sync_api import sync_playwright

SHOTS = Path(os.environ.get("DOC_SHOTS", "/tmp/fix14content")); SHOTS.mkdir(parents=True, exist_ok=True)

MEASURE = r"""() => {
 const vis=el=>{try{const r=el.getBoundingClientRect();
   return el.checkVisibility({checkOpacity:false,checkVisibilityCSS:true})
     && r.width>0 && r.height>0 && !el.closest('[aria-hidden="true"],[inert],.sr-only');}
  catch(e){return false;}};
 const root=document.querySelector('.tool-tab-body:not(.hidden)')||document.body;
 const labelFor=el=>{
   if(el.id){const l=document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
     if(l) return l.innerText.trim();}
   const w=el.closest('label'); return w?w.innerText.trim():'';};
 const name=el=>(el.getAttribute('aria-label')||el.getAttribute('aria-labelledby')
   ||(el.innerText||'').trim()||labelFor(el)||el.value||el.placeholder||el.title||'')
   .toString().trim().replace(/\s+/g,' ').slice(0,60);
 const ctrls=[...root.querySelectorAll('button,input,select,textarea,a[href],summary,[role=tab],[role=switch],[role=checkbox]')]
   .filter(vis);
 const unnamed=ctrls.filter(el=>!name(el)).map(el=>el.outerHTML.slice(0,180));
 const names={}; for(const el of ctrls){const n=name(el); if(n) (names[n]=names[n]||[]).push(el.tagName);}
 const dups=Object.entries(names).filter(([,v])=>v.length>1).map(([n,v])=>n+' x'+v.length);
 const VAGUE=/^(ok|submit|go|click here|here|yes|no|apply|confirm|proceed|more|less|show|hide|open|view|edit|add|create|new|check|test|load|clear|reset|done|next|back|run|start|send|save|delete|remove|cancel|close|download|upload|import|export|refresh|retry|search|copy|select|choose|change|update|manage|settings|details|info|help|\?|…|\.\.\.)$/i;
 const vague=ctrls.filter(el=>VAGUE.test(name(el))).map(el=>name(el)+' <'+el.tagName.toLowerCase()+'>');
 const phOnly=[...root.querySelectorAll('input,select,textarea')].filter(vis)
   .filter(el=>el.placeholder && !el.getAttribute('aria-label') && !labelFor(el))
   .map(el=>el.placeholder.slice(0,40));
 const disNoReason=ctrls.filter(el=>el.disabled && !el.title && !el.getAttribute('aria-describedby'))
   .map(el=>name(el)||el.tagName);
 const heads=[...root.querySelectorAll('h1,h2,h3,h4,h5,h6')].filter(vis)
   .map(el=>el.tagName+':'+(el.innerText||'').trim().slice(0,40));
 let headSkip=[]; let prev=0;
 for(const h of heads){const lvl=+h[1]; if(prev && lvl>prev+1) headSkip.push(prev+'->'+h); prev=lvl;}
 const imgs=[...root.querySelectorAll('img')].filter(vis)
   .filter(el=>el.getAttribute('alt')===null).map(el=>(el.src||'').slice(-40));
 // tiny + contrast on direct-text elements
 const parseRgb=s=>{const m=s.match(/[\d.]+/g); if(!m) return null; const v=m.slice(0,3).map(Number); return v.every(x=>x<=1)?v.map(x=>x*255):v;};
 const lum=c=>{const f=v=>{v/=255; return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4);};
   return 0.2126*f(c[0])+0.7152*f(c[1])+0.0722*f(c[2]);};
 const bgOf=el=>{let n=el; while(n){const b=getComputedStyle(n).backgroundColor;
   const m=b.match(/[\d.]+/g); if(m && (m.length<4||+m[3]>0)) return parseRgb(b); n=n.parentElement;}
   return [255,255,255];};
 const tiny=[], lowC=[]; const seenT=new Set(), seenC=new Set();
 for(const el of root.querySelectorAll('*')){
   if(!vis(el)) continue;
   const txt=[...el.childNodes].filter(n=>n.nodeType===3).map(n=>n.textContent.trim()).join(' ');
   if(txt.length<2) continue;
   const s=getComputedStyle(el); const fs=parseFloat(s.fontSize);
   if(fs<12){const k=fs+txt.slice(0,24); if(!seenT.has(k)){seenT.add(k); tiny.push(fs+'px "'+txt.slice(0,36)+'"');}}
   const fg=parseRgb(s.color); if(!fg) continue;
   const bg=bgOf(el); const ratio=(Math.max(lum(fg),lum(bg))+0.05)/(Math.min(lum(fg),lum(bg))+0.05);
   const need=fs>=18||(fs>=14&&+s.fontWeight>=700)?3:4.5;
   if(ratio<need){const k=txt.slice(0,24)+s.color; if(!seenC.has(k)){seenC.add(k);
     lowC.push(ratio.toFixed(2)+' (need '+need+') '+fs+'px '+s.color+' on rgb('+bg+') "'+txt.slice(0,36)+'"');}}
 }
 const small=ctrls.filter(el=>{const r=el.getBoundingClientRect();
   return el.tagName!=='INPUT'||!['checkbox','radio','range','color'].includes(el.type);
 }).filter(el=>{const r=el.getBoundingClientRect(); return r.height<36||r.width<24;})
   .map(el=>{const r=el.getBoundingClientRect(); return name(el).slice(0,28)+' '+Math.round(r.width)+'x'+Math.round(r.height);});
 const empties=[...root.querySelectorAll('[class*=empty]')].filter(vis)
   .map(el=>(el.innerText||'').trim().replace(/\s+/g,' ').slice(0,110));
 const text=(root.innerText||'').replace(/\s+/g,' ');
 const JARGON=['RAG','embedding','webhook','cron','endpoint','payload','telemetry','latency','orchestrat','token','JSON','backend','frontend','runtime','inference','chunk','vector','schema','regex','WYSIWYG','sandboxed','persist state','TopK','MCP','SMTP','IMAP','OAuth'];
 const jargon=JARGON.filter(j=>new RegExp('\\b'+j,'i').test(text));
 const loading=[...root.querySelectorAll('*')].filter(vis)
   .filter(el=>/^(loading|please wait|working)/i.test((el.innerText||'').trim()) && el.children.length<3)
   .map(el=>(el.innerText||'').trim().slice(0,50)+' live='+(el.getAttribute('aria-live')||el.getAttribute('role')||'none'));
 return {vw:innerWidth,overflow:document.documentElement.scrollWidth-innerWidth,
   ctrlN:ctrls.length,unnamed,dups,vague,phOnly,disNoReason,heads:heads.slice(0,14),
   headSkip,imgs,tiny:tiny.slice(0,14),lowC:lowC.slice(0,14),small:small.slice(0,20),
   empties:empties.slice(0,6),jargon,loading:loading.slice(0,6)};
}"""

FEATS = ["home", "create.documents", "create.data", "create.diagrams",
         "create.image", "create.voice", "create.design", "create.poster",
         "create.media", "create.studio",
         "work.automations", "work.workflows", "work.calendar", "work.email",
         "work.agents", "work.activity", "work.night",
         "knowledge", "knowledge.files", "knowledge.projects", "knowledge.research",
         "library", "library.templates", "library.skills", "library.mcp",
         "library.extensions", "library.reference",
         "settings", "settings.models", "learn"]

def show(page, feat, wait=1500):
    page.evaluate(f"async () => {{ const m=await import('/js/features/tabs/tabs.js'); m.showTool({json.dumps(feat)}); }}")
    page.wait_for_timeout(wait)

def report(page, tag):
    m = page.evaluate(MEASURE)
    print(f"\n=== {tag} vw={m['vw']} overflow={m['overflow']} ctrls={m['ctrlN']}")
    for k in ("unnamed","dups","vague","phOnly","disNoReason","headSkip","imgs","tiny","lowC","small","empties","jargon","loading"):
        if m[k]: print(f" {k}: {m[k]}")
    print(" heads:", m["heads"])
    return m

def run(furl, burl):
    base.api(burl, "/api/auth/register", {"username": "fix14content", "password": "Probe-Test-Password-123"})
    feats = FEATS
    if os.environ.get("FEATS"):
        feats = os.environ["FEATS"].split(",")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h, touch in [(1280, 900, False), (390, 844, True)]:
            c = browser.new_context(viewport={"width": w, "height": h}, has_touch=touch,
                                    is_mobile=touch, service_workers="block")
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            c.add_init_script(base.CLS_INIT)
            p = c.new_page(); errs = []
            p.on("pageerror", lambda e: errs.append(str(e)[:140]))
            base.login_ui(p, furl, "fix14content"); p.wait_for_timeout(900)
            for feat in feats:
                try:
                    show(p, feat); report(p, f"{feat} {w}")
                except Exception as e:
                    print(f"\n=== {feat} {w} PROBE-ERR {e}")
            print("pageerrors", errs[:5])
            c.close()
        browser.close()

if __name__ == "__main__":
    harness.SHOTS = SHOTS; harness.run = run; harness.main()
