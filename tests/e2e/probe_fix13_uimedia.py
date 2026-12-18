"""FIX13-UIMEDIA probe: placement/alignment/premium audit, media+design."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
from playwright.sync_api import sync_playwright

SHOTS = Path(os.environ.get("F13M_SHOTS", "/tmp/fix13md")); SHOTS.mkdir(parents=True, exist_ok=True)
FEATS = ["create.image", "create.voice", "create.design", "create.poster",
         "create.media", "create.studio"]

MEASURE = r"""() => {
 const vis=el=>{try{const r=el.getBoundingClientRect();
   return el.checkVisibility({checkOpacity:false,checkVisibilityCSS:true})&&r.width>0&&r.height>0
     &&!el.closest('[aria-hidden="true"],[inert]')&&!el.classList.contains('sr-only');}catch(e){return false;}};
 const body=document.querySelector('.tool-tab-body')||document.body;
 const box=el=>{const r=el.getBoundingClientRect(),s=getComputedStyle(el);
   return {x:Math.round(r.x),y:Math.round(r.y+scrollY),w:Math.round(r.width),h:Math.round(r.height),
     right:Math.round(r.right),font:s.fontSize,fw:s.fontWeight,radius:s.borderRadius,
     shadow:s.boxShadow.slice(0,40),bg:s.backgroundColor,
     text:(el.innerText||el.getAttribute('aria-label')||el.placeholder||'').trim().replace(/\s+/g,' ').slice(0,52)};};
 const ctrls=[...body.querySelectorAll('button,input,select,textarea,a[href],summary')]
   .filter(el=>vis(el)&&el.type!=='hidden');
 // control rows: parents holding >=2 visible controls
 const rows=new Map();
 for(const c of ctrls){const p=c.parentElement; if(!p)continue;
   if(!rows.has(p))rows.set(p,[]); rows.get(p).push(c);}
 const rowInfo=[...rows.entries()].filter(([,cs])=>cs.length>=2).map(([p,cs])=>{
   const bs=cs.map(box); const ys=[...new Set(bs.map(b=>b.y))];
   const hs=[...new Set(bs.map(b=>b.h))];
   const gaps=[]; const sorted=[...bs].sort((a,b)=>a.y-b.y||a.x-b.x);
   for(let i=1;i<sorted.length;i++) if(sorted[i].y===sorted[i-1].y)
     gaps.push(sorted[i].x-(sorted[i-1].x+sorted[i-1].w));
   return {cls:(p.className||p.tagName).toString().slice(0,44),n:cs.length,
     parent:box(p),ys,hs,gaps:[...new Set(gaps)],
     items:bs.map(b=>[b.text.slice(0,26),b.x,b.y,b.w,b.h])};});
 const heads=[...body.querySelectorAll('h1,h2,h3,h4,summary')].filter(vis).map(box);
 const headTexts=heads.map(h=>h.text.toLowerCase());
 const dupHeads=[...new Set(headTexts.filter((t,i)=>t&&headTexts.indexOf(t)!==i))];
 const primaries=ctrls.filter(el=>el.classList.contains('btn-primary')).map(el=>({...box(el),dis:el.disabled}));
 const panels=[...body.querySelectorAll('.sg-panel,.vs-section,.image-studio,.design-studio,.poster-studio,.voice-studio,.studio-panel,details.advanced-section')]
   .filter(vis).map(el=>({cls:(el.className||'').toString().slice(0,40),...box(el)}));
 // empty-but-taking-space visible boxes (no text, no controls, h>=18)
 const empties=[...body.querySelectorAll('div,p,section')].filter(el=>vis(el)
   &&!(el.innerText||'').trim()&&!el.querySelector('button,input,select,textarea,img,video,audio,canvas,iframe,svg')
   &&el.getBoundingClientRect().height>=18&&el.children.length===0)
   .map(el=>({cls:(el.className||el.id||el.tagName).toString().slice(0,40),...box(el)}));
 const radii={},fonts={};
 for(const el of ctrls){const s=getComputedStyle(el);
   radii[s.borderRadius]=(radii[s.borderRadius]||0)+1;
   fonts[s.fontSize]=(fonts[s.fontSize]||0)+1;}
 const disabled=ctrls.filter(el=>el.disabled).map(el=>box(el).text);
 const labels=[...body.querySelectorAll('label')].filter(vis).map(box);
 const hints=[...body.querySelectorAll('.settings-hint')].filter(vis).map(box);
 return {vw:innerWidth,overflow:document.documentElement.scrollWidth-innerWidth,
   bodyBox:box(body),panels,heads,dupHeads,primaries,rowInfo,empties,
   radii,fonts,disabled,labels,hintCount:hints.length,
   hintHeights:hints.map(h=>h.h),ctrlCount:ctrls.length};
}"""

def run(furl, burl):
    base.api(burl, "/api/auth/register", {"username": "fix13md", "password": "Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        widths = [(1440, 900, False), (1024, 800, False), (390, 844, True)]
        if os.environ.get("F13M_ONLY390"):
            widths = [(390, 844, True)]
        for w, h, touch in widths:
            ctx = browser.new_context(viewport={"width": w, "height": h}, has_touch=touch,
                                      is_mobile=touch, service_workers="block")
            ctx.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            ctx.add_init_script(base.CLS_INIT)
            p = ctx.new_page(); errs = []
            p.on("pageerror", lambda e: errs.append(str(e)[:110]))
            base.login_ui(p, furl, "fix13md"); p.wait_for_timeout(700)
            for feat in FEATS:
                cls = base.show(p, feat, wait=1500)
                try:
                    p.wait_for_selector(
                        ".image-studio,.voice-studio,.design-studio,"
                        ".poster-studio,.sg-panel", timeout=6000)
                    p.wait_for_timeout(700)
                except Exception:
                    pass
                m = p.evaluate(MEASURE)
                print(f"\n=== {feat} {w}x{h} overflow={m['overflow']} cls={cls} ctrls={m['ctrlCount']} hints={m['hintCount']} errs={errs[:2]}")
                print(" body", m["bodyBox"])
                print(" panels", [(x["cls"], x["x"], x["w"], x["h"], x["radius"]) for x in m["panels"]])
                print(" heads", [(x["text"][:36], x["x"], x["y"], x["font"], x["fw"]) for x in m["heads"]], "DUP", m["dupHeads"])
                print(" primaries", [(x["text"], x["x"], x["y"], x["w"], x["h"], "dis" if x["dis"] else "") for x in m["primaries"]])
                print(" disabled", m["disabled"])
                print(" radii", m["radii"], "fonts", m["fonts"])
                print(" empties", [(x["cls"], x["w"], x["h"]) for x in m["empties"][:8]])
                for r in m["rowInfo"]:
                    flag = ""
                    if len(r["hs"]) > 1: flag += " HEIGHTS-VARY"
                    if len(r["gaps"]) > 1: flag += " GAPS-VARY"
                    print(f"  row {r['cls']} n={r['n']} x={r['parent']['x']} w={r['parent']['w']} ys={r['ys']} hs={r['hs']} gaps={r['gaps']}{flag}")
                    print("    ", r["items"])
                p.screenshot(path=str(SHOTS / f"{feat}-{w}.png"), full_page=True)
                # expand disclosures and re-measure rows (image edit wall etc.)
                p.evaluate("()=>document.querySelectorAll('.tool-tab-body details').forEach(d=>d.open=true)")
                p.wait_for_timeout(500)
                m2 = p.evaluate(MEASURE)
                print(f" -- expanded overflow={m2['overflow']} dupHeads={m2['dupHeads']}")
                for r in m2["rowInfo"]:
                    if r["n"] >= 4:
                        print(f"  Xrow {r['cls']} n={r['n']} w={r['parent']['w']} ys={r['ys']} hs={r['hs']} gaps={r['gaps']}")
                        print("    ", r["items"][:14])
                p.screenshot(path=str(SHOTS / f"{feat}-{w}-open.png"), full_page=True)
            # Motion lives inside Create hub; render it directly.
            base.show(p, "create.image", wait=900)
            p.evaluate("""async () => { const b=document.querySelector('.tool-tab-body');
              const d=document.createElement('div'); d.id='f13-motion'; b.replaceChildren(d);
              const m=await import('/js/features/create/motion.js');
              await m.renderMotionSection(d); }""")
            p.wait_for_timeout(1200)
            m=p.evaluate(MEASURE)
            print(f"\n=== motion {w}x{h} overflow={m['overflow']} ctrls={m['ctrlCount']}")
            print(" heads",[(x['text'][:30],x['x'],x['y'],x['font']) for x in m['heads']])
            print(" primaries",[(x['text'],x['x'],x['y'],x['w'],x['h']) for x in m['primaries']])
            print(" radii",m['radii'],"fonts",m['fonts'],"disabled",m['disabled'])
            for r in m['rowInfo']:
                if 'library-tabs' not in r['cls']:
                    print(f"  row {r['cls']} n={r['n']} ys={r['ys']} hs={r['hs']} gaps={r['gaps']}",r['items'])
            p.screenshot(path=str(SHOTS/f"motion-{w}.png"),full_page=True)
            ctx.close()
        browser.close()

if __name__ == "__main__":
    base.run = run
    base.main()
