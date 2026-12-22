"""P51B121-I probe: cosmetic round 2, surfaces not in P51B120-I.

Real backend + Chromium at 1280x900 and 390x844: sheets, document
editor, automation list + builder, workflow builder, calendar
(month/week/agenda + event form), notebooks/notes, files,
image/media, code workspace, confirm dialog, toast, new-tab menu.
Screenshots internal only, never sent to the owner.

Measured at base 4faeaf439: overflow/clipped/emoji/tiny 0 and
worst contrast >=5.49 on every surface, but real cosmetic defects:
- Calendar event form: the required "*" sat on its own line under
  Title/Starts/Ends (flex-column label makes the mark a flex item).
- Sheet phone toolbar: Undo wrapped alone to the far right and
  the "More tools" summary label wrapped word-by-word beside its
  hint (anonymous flex item squeezed).
- Workflow node heading: description hint jammed against the
  node name with no visible gap.
Run: TMPDIR=/tmp/s121i ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b121_i_cosmetic.py
"""
from __future__ import annotations
import gzip, json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix8_uiux as base
from playwright.sync_api import sync_playwright

CHECKS = []
def check(name, ok, detail=""):
    CHECKS.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}", flush=True)

M = r"""()=>{const q=s=>document.querySelector(s),qa=s=>[...document.querySelectorAll(s)];
 const vis=e=>{try{const r=e.getBoundingClientRect();
   return e.checkVisibility({checkVisibilityCSS:true,checkOpacity:true})
     &&r.width>0&&r.height>0&&!e.closest('[inert]')}catch(_){return false}};
 const nm=e=>(e.getAttribute('aria-label')||e.innerText||e.placeholder||'')
   .trim().replace(/\s+/g,' ').slice(0,36);
 const parse=c=>{const m=String(c).match(/[\d.]+/g);if(!m)return null;
   let[r,g,b,a]=m.map(Number);if(a===undefined)a=1;return[r,g,b,a]};
 const lum=([r,g,b])=>{const f=v=>{v/=255;
   return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4)};
   return .2126*f(r)+.7152*f(g)+.0722*f(b)};
 const bgOf=e=>{let n=e;while(n){const c=parse(getComputedStyle(n).backgroundColor);
   if(c&&c[3]>0.9)return c;n=n.parentElement}return[255,255,255,1]};
 const ratio=e=>{const a=lum(parse(getComputedStyle(e).color)),b=lum(bgOf(e));
   return Math.round(((Math.max(a,b)+.05)/(Math.min(a,b)+.05))*100)/100};
 const worst=sel=>qa(sel).filter(vis)
   .filter(e=>(e.innerText||'').trim().length>2
     &&!e.closest('[aria-hidden="true"],.sr-only')&&!e.disabled)
   .map(e=>({t:nm(e),r:ratio(e)})).sort((a,b)=>a.r-b.r)[0]||null;
 const clipped=qa('button,[role="tab"],label').filter(vis)
   .filter(e=>!e.closest('[aria-hidden="true"]'))
   .filter(e=>e.scrollWidth>e.clientWidth+3
     &&['hidden','clip'].includes(getComputedStyle(e).overflowX)
     &&(e.innerText||'').trim()).map(e=>nm(e));
 const emojiRe=/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}]/u;
 const emoji=qa('button,a,label,h1,h2,h3').filter(vis)
   .filter(e=>emojiRe.test(e.innerText||'')).map(e=>nm(e));
 const tiny=[];const seen=new Set();
 qa('body *').filter(vis).forEach(e=>{
   if(e.closest('svg,[aria-hidden="true"]'))return;
   if(![...e.childNodes].some(n=>n.nodeType===3&&n.textContent.trim().length>1))return;
   const fs=parseFloat(getComputedStyle(e).fontSize);
   if(fs<11){const k=fs+(e.className||'');if(!seen.has(k)){seen.add(k);tiny.push(nm(e))}}});
 const box=e=>{if(!e||!vis(e))return null;const r=e.getBoundingClientRect();
   return{x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),
     h:Math.round(r.height),right:Math.round(r.right),
     radius:getComputedStyle(e).borderRadius}};
 const calLabel=qa('.calendar-editor label').filter(vis)[0];
 const mark=calLabel&&calLabel.querySelector('.sg-required-mark');
 const textNode=calLabel&&[...calLabel.childNodes]
   .find(n=>n.nodeType===3&&n.textContent.trim());
 let markDy=null;
 if(mark&&textNode){const rg=document.createRange();
   rg.selectNodeContents(textNode);
   markDy=Math.round(mark.getBoundingClientRect().y-rg.getBoundingClientRect().y);}
 const summary=q('.sheet-more-tools > summary');
 let summaryLines=null;
 if(summary&&vis(summary)){const tn=[...summary.childNodes]
   .find(n=>n.nodeType===3&&n.textContent.trim());
   if(tn){const rg=document.createRange();rg.selectNodeContents(tn);
     summaryLines=rg.getClientRects().length;}}
 const undo=q('.sheet-undo'),toolbar=q('.sheet-toolbar');
 const nodeH=qa('.wf-canvas-editor h4').filter(vis)[0];
 let nodeGap=null,nodeDebug=null;
 if(nodeH){const hint=nodeH.querySelector('.settings-hint');
   const tn=[...nodeH.childNodes].find(n=>n.nodeType===3&&n.textContent.trim());
   if(hint&&tn){const rg=document.createRange();rg.selectNodeContents(tn);
     const a=rg.getBoundingClientRect(),b=hint.getClientRects()[0];
     nodeGap=(Math.abs(a.y-b.y)<4)?Math.round(b.x-a.right):999;
     nodeDebug={t:nodeH.innerText.slice(0,60),a:{x:Math.round(a.x),y:Math.round(a.y),right:Math.round(a.right)},b:{x:Math.round(b.x),y:Math.round(b.y)}};}}
 const dist=(sel,prop)=>{const d={};qa(sel).filter(vis).forEach(e=>{
   const v=getComputedStyle(e)[prop];d[v]=(d[v]||0)+1});return d};
 return{ov:document.documentElement.scrollWidth-innerWidth,
  clipped:[...new Set(clipped)],emoji:[...new Set(emoji)],tiny,
  worstText:worst('p,span,div,li,label,h1,h2,h3,td,th'),worstBtn:worst('button'),
  btnRadius:dist('button','borderRadius'),btnType:dist('button','fontSize'),
  logos:qa('img.app-logo').filter(vis).map(e=>({src:e.getAttribute('src'),
    w:Math.round(e.getBoundingClientRect().width),nat:e.naturalWidth})),
  title:box(q('.create-ed-title')),
  dialog:box(qa('.confirm-dialog').filter(vis)[0]),
  toast:box(qa('.toast').filter(vis)[0]),
  menu:box(qa('[role="dialog"]').filter(vis)[0]),
  calLabelH:calLabel?Math.round(calLabel.getBoundingClientRect().height):null,
  markDy,summaryLines,
  nodeDebug,undo:box(undo),toolbarX:toolbar?Math.round(toolbar.getBoundingClientRect().x):null,
  nodeGap}}"""

def surface(w, tag, m):
    ok = (m["ov"] == 0 and not m["clipped"] and not m["emoji"]
          and not m["tiny"] and m["worstText"]["r"] >= 4.5
          and m["worstBtn"]["r"] >= 4.5)
    check(f"{w} {tag}: overflow0 clipped0 emoji0 tiny0 contrast>=4.5", ok,
          f"ov={m['ov']} clip={m['clipped'][:3]} emoji={m['emoji'][:2]} "
          f"tiny={m['tiny'][:2]} worstText={m['worstText']} "
          f"worstBtn={m['worstBtn']} radius={m['btnRadius']} "
          f"type={m['btnType']} logos={m['logos']}")

def show(p, tool):
    p.evaluate("async(t)=>{const m=await import('/js/features/tabs/tabs.js');"
               "m.showTool(t)}", tool)
    p.wait_for_timeout(2000)

def click(p, text, exact=False):
    ok = p.evaluate("""([t,ex])=>{const b=[...document.querySelectorAll(
        'button,a,[role="tab"]')]
      .filter(e=>e.checkVisibility()&&e.getBoundingClientRect().width>0)
      .find(e=>{const s=(e.getAttribute('aria-label')||e.innerText||'')
        .trim().replace(/\\s+/g,' ');return ex?s===t:s.includes(t)});
      if(b){b.scrollIntoView({block:'center'});b.click();return true}
      return false}""", [text, exact])
    p.wait_for_timeout(1600)
    return ok

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p121iprobe", "password": "Probe-Test-Password-123"})
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in [(1280, 900), (390, 844)]:
            mob = w < 500
            ctx = browser.new_context(viewport={"width": w, "height": h},
                                      has_touch=mob, is_mobile=mob,
                                      service_workers="block")
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
            p = ctx.new_page(); p.set_default_timeout(20000)
            p.on("pageerror", lambda e: errors.append(str(e)[:140]))
            base.login_ui(p, furl, "p121iprobe"); p.wait_for_timeout(1000)
            # Documents list -> confirm dialog -> document editor.
            show(p, "create.documents"); m = p.evaluate(M)
            surface(w, "documents-list", m)
            click(p, "Letter Document"); m = p.evaluate(M)
            surface(w, "confirm-dialog", m)
            check(f"{w} confirm dialog inside viewport, one radius",
                  m["dialog"] and m["dialog"]["x"] >= 0
                  and m["dialog"]["right"] <= w
                  and m["dialog"]["radius"] == "20px", str(m["dialog"]))
            click(p, "Create Document", True); p.wait_for_timeout(900)
            m = p.evaluate(M); surface(w, "document-editor", m)
            check(f"{w} document editor: title readable, logo current",
                  m["title"] and m["title"]["w"] >= 160
                  and bool(m["logos"]) and all(
                      l["src"] == "assets/logo.png" and l["nat"] == 256
                      for l in m["logos"]),
                  f"title={m['title']} logos={m['logos']}")
            # Sheet editor.
            click(p, "Back to list", True); p.wait_for_timeout(700)
            click(p, "Monthly budget Spreadsheet")
            click(p, "Create Spreadsheet", True); p.wait_for_timeout(900)
            m = p.evaluate(M); surface(w, "sheet-editor", m)
            check(f"{w} sheet: 'More tools' label one line, Undo aligned",
                  m["summaryLines"] == 1 and m["undo"]
                  and (not mob or m["undo"]["x"] - m["toolbarX"] <= 24),
                  f"summaryLines={m['summaryLines']} undo={m['undo']} "
                  f"toolbarX={m['toolbarX']}")
            # Automations list + builder form.
            show(p, "work.automations"); m = p.evaluate(M)
            surface(w, "automations-list", m)
            click(p, "New automation", True); m = p.evaluate(M)
            surface(w, "automation-builder", m)
            p.keyboard.press("Escape"); p.wait_for_timeout(500)
            # Workflow builder (template) + toast + node heading.
            show(p, "work.workflows")
            click(p, "Use template: Daily reminder"); p.wait_for_timeout(700)
            m = p.evaluate(M); surface(w, "workflow-builder", m)
            check(f"{w} workflow: toast inside viewport, node heading gap",
                  m["toast"] and m["toast"]["right"] <= w
                  and m["toast"]["radius"] == "12px"
                  and m["nodeGap"] is not None and m["nodeGap"] >= 4,
                  f"toast={m['toast']} nodeGap={m['nodeGap']} {m['nodeDebug']}")
            # Calendar month/week/agenda + event form.
            show(p, "work.calendar"); m = p.evaluate(M)
            surface(w, "calendar-month", m)
            click(p, "Week", True); m = p.evaluate(M)
            surface(w, "calendar-week", m)
            click(p, "Agenda", True); m = p.evaluate(M)
            surface(w, "calendar-agenda", m)
            click(p, "New event", True); m = p.evaluate(M)
            surface(w, "calendar-event-form", m)
            check(f"{w} calendar form: required mark on the label line",
                  m["markDy"] is not None and abs(m["markDy"]) <= 3
                  and m["calLabelH"] is not None and m["calLabelH"] <= 72,
                  f"markDy={m['markDy']} calLabelH={m['calLabelH']}")
            p.keyboard.press("Escape"); p.wait_for_timeout(500)
            # Notebooks / notes, files, image, media, code.
            show(p, "knowledge.files"); click(p, "Notebooks", True)
            m = p.evaluate(M); surface(w, "notebooks-notes", m)
            show(p, "knowledge.files"); m = p.evaluate(M)
            surface(w, "files", m)
            show(p, "create.image"); m = p.evaluate(M)
            surface(w, "image", m)
            show(p, "create.media"); m = p.evaluate(M)
            surface(w, "media", m)
            show(p, "work.code"); m = p.evaluate(M)
            surface(w, "code-workspace", m)
            # New-tab menu.
            click(p, "Open a new tab", True); m = p.evaluate(M)
            surface(w, "new-tab-menu", m)
            check(f"{w} new-tab menu inside viewport",
                  m["menu"] and m["menu"]["x"] >= 0
                  and m["menu"]["right"] <= w, str(m["menu"]))
            p.keyboard.press("Escape"); p.wait_for_timeout(400)
            ctx.close()
        browser.close()

    fe = Path(__file__).resolve().parents[2] / "mainfiles/frontend"
    rx = re.compile(r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
                    r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [fe / "js/app.js"]
    while stack:
        cur = stack.pop()
        if cur in seen or not cur.is_file():
            continue
        seen.add(cur)
        for mo in rx.finditer(cur.read_text(errors="ignore", encoding="utf-8")):
            stack.append((cur.parent / (mo.group(1) or mo.group(2))).resolve())
    files = list(seen) + [fe / r for r in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js", "js/vendor/highlight/github-dark.min.css",
        "manifest.json")]
    total = sum(len(gzip.compress(f.read_bytes(), compresslevel=9, mtime=0))
                for f in files)
    check("first-load gzip <=455000", total <= 455000,
          f"first_load_gz={total} headroom={455000 - total}")
    check("no page errors", not errors, "; ".join(errors[:3]))
    failed = [n for n, ok in CHECKS if not ok]
    print(f"RESULT {len(CHECKS) - len(failed)}/{len(CHECKS)} pass", flush=True)
    if failed:
        raise SystemExit(1)

if __name__ == "__main__":
    harness.run = run
    harness.main()
