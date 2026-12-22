"""P51B123-I probe: cosmetic round 4 (raw-accent icon/badge marks).

P51B122-I fixed accent-coloured WORDS (--accent-text) and recorded
the remaining raw-accent icon/badge rules. This probe measures
those marks under pale/black custom accents at 1280x900 and
390x844, real backend + Chromium: visible icon contrast on the
chat/home surfaces, a fixture carrying one element per swept
selector class (real CSS, computed colour vs its ground), lone
state-mark backgrounds (dots/bars/cursor/flame), chart/diagram
stroke/fill, kept accent grounds (on-accent text), plus
overflow/clipped/emoji/tiny/worst-text on every surface.
Screenshots internal only (/tmp/s123i/shots).
Run: TMPDIR=/tmp/s123i ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b123_i_cosmetic.py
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
   .trim().replace(/\s+/g,' ').slice(0,40);
 const parse=c=>{const m=String(c).match(/[\d.]+/g);if(!m)return null;
   let[r,g,b,a]=m.map(Number);if(a===undefined)a=1;
   if(String(c).startsWith('color(')){r*=255;g*=255;b*=255}
   return[r,g,b,a]};
 const lum=([r,g,b])=>{const f=v=>{v/=255;
   return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4)};
   return .2126*f(r)+.7152*f(g)+.0722*f(b)};
 const bgOf=e=>{let n=e;while(n){const c=parse(getComputedStyle(n).backgroundColor);
   if(c&&c[3]>0.9)return c;n=n.parentElement}return[255,255,255,1]};
 const opOf=e=>{let o=1,n=e;while(n&&n!==document.body){
   o*=parseFloat(getComputedStyle(n).opacity);n=n.parentElement}return o};
 const ratioC=(fg,bg,o)=>{const mix=fg.map((v,i)=>v*o+bg[i]*(1-o));
   const a=lum(mix),b=lum(bg);
   return Math.round(((Math.max(a,b)+.05)/(Math.min(a,b)+.05))*100)/100};
 const ratio=e=>ratioC(parse(getComputedStyle(e).color),bgOf(e),opOf(e));
 const worst=sel=>qa(sel).filter(vis)
   .filter(e=>(e.innerText||'').trim().length>2
     &&!e.closest('[aria-hidden="true"],.sr-only')&&!e.disabled
     &&opOf(e)>0.05)
   .map(e=>({t:nm(e),r:ratio(e),cls:(e.className||'').toString().slice(0,28)}))
   .sort((a,b)=>a.r-b.r).slice(0,3);
 const icons=qa('i[class*="fa-"]').filter(vis)
   .filter(e=>!e.closest('.sr-only,[disabled]')&&opOf(e)>0.5)
   .map(e=>({cls:(e.className||'').toString().slice(0,36),r:ratio(e)}))
   .sort((a,b)=>a.r-b.r);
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
 const root=document.documentElement,rs=getComputedStyle(root);
 return{ov:document.documentElement.scrollWidth-innerWidth,
  theme:root.dataset.theme,accentVar:rs.getPropertyValue('--accent').trim(),
  clipped:[...new Set(clipped)],emoji:[...new Set(emoji)],tiny,
  worstText:worst('p,span,div,li,label,h1,h2,h3,td,th,a'),
  worstBtn:worst('button'),
  worstIcon:icons.slice(0,3),nIcons:icons.length}}"""

# One element per swept selector class, in real CSS. data-k names it,
# data-m says which computed colour is the mark: color (default),
# bg (lone state-mark background vs fixture ground), stroke, fill.
FIXTURE = r"""()=>{document.getElementById('p123fx')?.remove();
 const d=document.createElement('div');d.id='p123fx';
 d.style.cssText='position:fixed;left:8px;top:8px;width:min(360px,92vw);'
  +'max-height:92vh;overflow:hidden;z-index:99999;padding:10px;'
  +'background:var(--bg-surface);color:var(--text-primary)';
 const I='<i class="fa-solid fa-star" aria-hidden="true"></i>';
 d.innerHTML=`
 <span class="msg-agent-badge" data-k="msg-agent-badge">Agent</span>
 <span class="badge cat-engineering" data-k="badge-engineering">Engineering</span>
 <span class="badge inv-user" data-k="badge-inv-user">User</span>
 <span class="inv-user" data-k="inv-user">User</span>
 <div class="memory-row"><span class="memory-kind semantic" data-k="memory-kind">semantic</span></div>
 <div class="skill-card selected" data-k="skill-card-selected">Selected skill</div>
 <p class="auth-kicker" data-k="auth-kicker">SANGAM</p>
 <button class="auth-link-btn" data-k="auth-link-btn">Forgot password?</button>
 <div class="auth-token-box"><code data-k="auth-token">token-value-123</code></div>
 <button class="sg-more-btn" data-k="sg-more-btn">Show more</button>
 <div class="code-block-controls"><button class="run-code-btn" data-k="run-code-btn">Run</button></div>
 <span class="toggle-pill active" data-k="toggle-pill-active">Active pill</span>
 <span class="model-selector-btn"><span class="reasoning-effort" data-k="reasoning-effort">Deep</span></span>
 <div class="assistant-response"><a href="#" data-k="prose-link">a link</a></div>
 <span class="tool-call-status running" data-k="tool-running">Running</span>
 <span class="artifact-type" data-k="artifact-type">${I} Document</span>
 <span class="learn-pbl-status" data-status="submitted" data-k="learn-submitted">Submitted</span>
 <button class="sidebar-search-filter has-filters" data-k="filter-has">${I}</button>
 <button class="sg-tab-more active" data-k="tab-more-active">More</button>
 <div class="chat-overview-card"><button aria-pressed="true" data-k="overview-pressed">Overview</button></div>
 <div class="change-review-card-head"><button aria-pressed="true" data-k="review-pressed">Keep</button></div>
 <button class="image-overlay-tool-active" data-k="overlay-tool-active">${I}</button>
 <button class="msg-action-btn feedback-active" data-k="feedback-active">${I}</button>
 <span class="run-board"><span data-board-stage data-board-status="active" data-k="run-board-active">Working</span></span>
 <span class="tab-active"><i class="fa-solid fa-star" data-k="tab-icon"></i></span>
 <div class="onboarding-card"><i class="fa-solid fa-star" data-k="onboarding-icon"></i></div>
 <div class="suggestion-card"><i class="fa-solid fa-star" data-k="suggestion-icon"></i></div>
 <div class="home-section"><h3><i class="fa-solid fa-star" data-k="home-section-icon"></i>Home</h3></div>
 <div class="home-card"><i class="fa-solid fa-star" data-k="home-card-icon"></i></div>
 <div class="hub-card-head"><i class="fa-solid fa-star" data-k="hub-icon"></i></div>
 <div class="skill-preview"><i class="fa-solid fa-star" data-k="skill-preview-icon"></i></div>
 <span class="auto-badge"><i class="fa-solid fa-star" data-k="auto-badge-icon"></i>Auto</span>
 <div class="chat-item active"><i class="fa-solid fa-star chat-icon" data-k="chat-icon"></i>Chat</div>
 <div class="sp-cat active"><i class="fa-solid fa-star" data-k="sp-cat-icon"></i>Settings</div>
 <div class="create-new-menu"><button><i class="fa-solid fa-star" data-k="create-menu-icon"></i>New</button></div>
 <span class="model-option-check" data-k="model-check">${I}</span>
 <div class="toast info"><span class="toast-icon" data-k="toast-icon">${I}</span></div>
 <span class="msg-phase-status"><i class="fa-solid fa-star" data-k="phase-icon"></i></span>
 <div class="tool-call"><summary><i class="fa-solid fa-star" data-k="tool-icon"></i>Tool</summary></div>
 <p class="auth-welcome-om" data-k="welcome-om">Om</p>
 <p class="auth-welcome-own" data-k="welcome-own">Your Sangam</p>
 <span class="thinking-dot" data-k="thinking-dot" data-m="bg"></span>
 <span class="composer-more-dot" data-k="more-dot" data-m="bg"></span>
 <span class="sp-changed-dot" data-k="changed-dot" data-m="bg"></span>
 <span class="stream-cursor" data-k="stream-cursor" data-m="bg"></span>
 <div class="toast info"><div class="toast-bar" data-k="toast-bar" data-m="bg" style="width:40px;height:6px"></div></div>
 <div class="abar-fill" data-k="abar-fill" data-m="bg" style="width:60px;height:8px"></div>
 <div class="setup-progress-bar" data-k="setup-bar" data-m="bg" style="width:60px;height:8px"></div>
 <div class="chart-bar" data-k="chart-bar" data-m="bg" style="position:static;width:60px;height:10px"></div>
 <span class="spinner-dot" data-k="spinner-flame" data-m="bg" style="position:static;display:inline-block"></span>
 <span class="sheet-fill-handle" data-k="sheet-handle" data-m="bg" style="position:static;display:inline-block"></span>
 <label class="switch"><input type="checkbox" checked><span class="switch-track" data-k="switch-track" data-m="bg" style="display:inline-block"></span></label>
 <span class="query-mode-toggle"><input type="checkbox" checked data-k="query-toggle" data-m="bg"></span>
 <svg width="60" height="20"><polyline class="chart-line-series" data-k="chart-series" data-m="stroke" points="0,15 30,5 60,10"/></svg>
 <svg width="20" height="20"><circle class="chart-line-point" data-k="chart-point" data-m="fill" cx="10" cy="10" r="4"/></svg>
 <svg width="60" height="20"><rect class="cd-node" data-k="diagram-node" data-m="stroke" x="2" y="2" width="50" height="16"/></svg>
 <button class="btn-primary" data-k="kept-primary">Primary</button>
 <span class="sp-cat-count" data-k="kept-count">3</span>
 <span class="studio-preview-badge" data-k="kept-badge">Preview</span>`;
 document.body.appendChild(d);
 const parse=c=>{const m=String(c).match(/[\d.]+/g);if(!m)return null;
   let[r,g,b,a]=m.map(Number);if(a===undefined)a=1;
   if(String(c).startsWith('color(')){r*=255;g*=255;b*=255}return[r,g,b,a]};
 const lum=([r,g,b])=>{const f=v=>{v/=255;
   return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4)};
   return .2126*f(r)+.7152*f(g)+.0722*f(b)};
 const ratio=(fg,bg)=>{const a=lum(fg),b=lum(bg);
   return Math.round(((Math.max(a,b)+.05)/(Math.min(a,b)+.05))*100)/100};
 const ground=parse(getComputedStyle(d).backgroundColor);
 const out={};
 d.querySelectorAll('[data-k]').forEach(e=>{
   const s=getComputedStyle(e),mode=e.dataset.m||'color';
   let fg,bg=ground;
   if(mode==='bg')fg=parse(s.backgroundColor);
   else if(mode==='stroke')fg=parse(s.stroke);
   else if(mode==='fill')fg=parse(s.fill);
   else{fg=parse(s.color);
     const own=parse(s.backgroundColor);
     if(own&&own[3]>0.9)bg=own;
     else if(own&&own[3]>0)bg=own.map((v,i)=>v*own[3]+ground[i]*(1-own[3]));}
   out[e.dataset.k]=fg?ratio(fg,bg):0;});
 const ov=document.documentElement.scrollWidth-innerWidth;
 d.remove();
 return{marks:out,ov}}"""

def surface(w, tag, m, floor=4.5):
    wt = m["worstText"][0] if m["worstText"] else {"r": 99}
    wb = m["worstBtn"][0] if m["worstBtn"] else {"r": 99}
    wi = m["worstIcon"][0] if m["worstIcon"] else {"r": 99}
    ok = (m["ov"] == 0 and not m["clipped"] and not m["emoji"]
          and not m["tiny"] and wt["r"] >= floor and wb["r"] >= floor
          and wi["r"] >= 3.0)
    check(f"{w} {tag}: overflow0 clipped0 emoji0 tiny0 text>={floor} icon>=3",
          ok, f"ov={m['ov']} clip={m['clipped'][:3]} emoji={m['emoji'][:2]} "
          f"tiny={m['tiny'][:2]} worstText={m['worstText']} "
          f"worstBtn={m['worstBtn']} worstIcon={m['worstIcon']} "
          f"nIcons={m['nIcons']} accent={m['accentVar']}")
    return ok

SET = """async([k,v])=>{const m=await import('/js/shared/settings_store.js');
  m.setSetting(k,v)}"""

def show(p, tool, wait=1600):
    p.evaluate("async(t)=>{const m=await import('/js/features/tabs/tabs.js');"
               "m.showTool(t)}", tool)
    p.wait_for_timeout(wait)

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p123iprobe", "password": "Probe-Test-Password-123"})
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
            p.goto(furl, wait_until="domcontentloaded"); p.wait_for_timeout(1600)
            surface(w, "welcome", p.evaluate(M))
            p.get_by_role("button", name="Begin").click(); p.wait_for_timeout(500)
            surface(w, "login", p.evaluate(M))
            p.locator("#authUsername").fill("p123iprobe")
            p.locator("#authPassword").fill("Probe-Test-Password-123")
            p.locator("#authSubmit").click(); p.wait_for_timeout(2800)
            # (theme, custom accent or None for the amber preset)
            combos = [("light", "#FFFFFF"), ("light", "#FFE600"),
                      ("dark", "#000000"), ("dark", "#FFFFFF"),
                      ("light", None), ("dark", None)]
            for theme, hexv in combos:
                tag = f"{theme}-{hexv or 'amber'}"
                p.evaluate(SET, ["theme", theme]); p.wait_for_timeout(500)
                p.evaluate(SET, ["customThemeTokens",
                                 json.dumps({"--accent": hexv}) if hexv else "{}"])
                p.wait_for_timeout(600)
                if not hexv:
                    p.evaluate(SET, ["accentColor", "amber"])
                    p.wait_for_timeout(300)
                p.evaluate("""()=>{const b=[...document.querySelectorAll(
                  'button,[role="tab"]')].find(e=>e.checkVisibility()
                  &&/^(Chat|New chat)\\b/.test(e.innerText.trim()));
                  b&&b.click()}""")
                p.wait_for_timeout(1000)
                surface(w, f"chat-{tag}", p.evaluate(M))
                show(p, "home", wait=1200)
                surface(w, f"home-{tag}", p.evaluate(M))
                if hexv in ("#FFFFFF", "#000000"):
                    p.screenshot(path=f"/tmp/s123i/shots/home-{tag}-{w}.png")
                fx = p.evaluate(FIXTURE)
                marks = fx["marks"]
                worst = sorted(marks.items(), key=lambda kv: kv[1])[:5]
                check(f"{w} fixture-{tag}: every icon/badge mark >=3, "
                      f"words >=4.5", fx["ov"] == 0
                      and all(v >= 3.0 for v in marks.values())
                      and all(marks[k] >= 4.5 for k in (
                          "msg-agent-badge", "badge-engineering",
                          "auth-link-btn", "sg-more-btn", "prose-link",
                          "kept-primary", "kept-count", "kept-badge")),
                      f"n={len(marks)} worst={worst} ov={fx['ov']}")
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
