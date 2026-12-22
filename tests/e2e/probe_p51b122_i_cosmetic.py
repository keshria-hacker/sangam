"""P51B122-I probe: cosmetic round 3 (themes/welcome/states).

Real backend + Chromium at 1280x900 and 390x844. Surfaces not in
rounds 1-2: dark + OLED + high-contrast + every accent preset +
custom accent tokens, welcome chalk/oil/motif, devotional chat
background, login + wrong-password error, empty states, loading
skeleton (delayed API), error state (aborted API). Contrast is
opacity-aware (cumulative opacity blended over the ground) and
includes input placeholders. Screenshots internal only.
Run: TMPDIR=/tmp/s122i ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b122_i_cosmetic.py
"""
from __future__ import annotations
import gzip, json, re, sys, threading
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
 const ph=qa('input[placeholder],textarea[placeholder]').filter(vis)
   .map(e=>({t:e.placeholder.slice(0,28),
     r:ratioC(parse(getComputedStyle(e,'::placeholder').color),bgOf(e),opOf(e))}))
   .sort((a,b)=>a.r-b.r)[0]||null;
 const box=e=>{if(!e||!vis(e))return null;const r=e.getBoundingClientRect();
   const s=getComputedStyle(e);
   return{x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),
     h:Math.round(r.height),right:Math.round(r.right),
     radius:s.borderRadius,font:s.fontSize}};
 const dist=(sel,prop)=>{const d={};qa(sel).filter(vis).forEach(e=>{
   const v=getComputedStyle(e)[prop];d[v]=(d[v]||0)+1});return d};
 const root=document.documentElement,rs=getComputedStyle(root);
 const art=q('#authWelcomeFrame img'),frame=q('#authWelcomeFrame');
 const skel=qa('.sg-skeleton-line,.skeleton-lines span,.skeleton-avatar').filter(vis);
 return{ov:document.documentElement.scrollWidth-innerWidth,
  theme:root.dataset.theme,hc:root.hasAttribute('data-high-contrast'),
  accent:root.dataset.accent,
  accentVar:rs.getPropertyValue('--accent').trim(),
  onAccent:rs.getPropertyValue('--on-accent').trim(),
  clipped:[...new Set(clipped)],emoji:[...new Set(emoji)],tiny,ph,
  worstText:worst('p,span,div,li,label,h1,h2,h3,td,th,a'),
  worstBtn:worst('button'),
  btnRadius:dist('button','borderRadius'),btnType:dist('button','fontSize'),
  logos:qa('img.app-logo').filter(vis).map(e=>({src:e.getAttribute('src'),
    w:Math.round(e.getBoundingClientRect().width),nat:e.naturalWidth})),
  art:art?{src:(art.getAttribute('src')||'').split('/').pop(),
    nat:art.naturalWidth,box:box(art),frame:box(frame),
    fit:getComputedStyle(art).objectFit}:null,
  caption:box(q('#authWelcomeCaption')),shloka:box(q('#authWelcomeShloka')),
  begin:box(q('#authBegin')),authCard:box(q('#authForm')),
  authErr:(()=>{const e=q('#authError');return e&&vis(e)?
    {t:e.innerText.slice(0,60),r:ratio(e),box:box(e)}:null})(),
  empties:qa('.sg-empty,.sg-empty-designed').filter(vis)
    .map(e=>({t:(e.innerText||'').trim().replace(/\s+/g,' ').slice(0,44),
      box:box(e)})),
  skel:{n:skel.length,boxes:skel.slice(0,4).map(box),
    anim:skel.length?getComputedStyle(skel[0]).animationName:null,
    bg:skel.length?getComputedStyle(skel[0]).backgroundColor:null},
  knErr:(()=>{const e=q('.kn-loading');return e&&vis(e)?
    {t:e.textContent.slice(0,40),
     r:ratioC(parse(getComputedStyle(e).fill),bgOf(e),opOf(e)),
     font:getComputedStyle(e).fontSize}:null})(),
  alerts:qa('[role="alert"]').filter(vis)
    .map(e=>({t:(e.innerText||'').trim().slice(0,60),r:ratio(e)})),
  chatBg:getComputedStyle(document.body).getPropertyValue('--chat-bg-image').trim().slice(0,90),
  primary:qa('.btn-primary,.auth-submit').filter(vis)
    .map(e=>({t:nm(e),r:ratio(e),box:box(e)}))}}"""

def surface(w, tag, m, floor=4.5):
    wt = m["worstText"][0] if m["worstText"] else {"r": 99}
    wb = m["worstBtn"][0] if m["worstBtn"] else {"r": 99}
    ok = (m["ov"] == 0 and not m["clipped"] and not m["emoji"]
          and not m["tiny"] and wt["r"] >= floor and wb["r"] >= floor)
    check(f"{w} {tag}: overflow0 clipped0 emoji0 tiny0 contrast>={floor}", ok,
          f"ov={m['ov']} clip={m['clipped'][:3]} emoji={m['emoji'][:2]} "
          f"tiny={m['tiny'][:2]} worstText={m['worstText']} "
          f"worstBtn={m['worstBtn']} ph={m['ph']} "
          f"radius={m['btnRadius']} type={m['btnType']} logos={m['logos']}")
    return ok

SET = """async([k,v])=>{const m=await import('/js/shared/settings_store.js');
  m.setSetting(k,v)}"""

def show(p, tool, wait=2000):
    p.evaluate("async(t)=>{const m=await import('/js/features/tabs/tabs.js');"
               "m.showTool(t)}", tool)
    p.wait_for_timeout(wait)

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p122iprobe", "password": "Probe-Test-Password-123"})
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
            # Welcome chalk (default) -> oil -> motif -> chalk.
            p.goto(furl, wait_until="domcontentloaded"); p.wait_for_timeout(1600)
            m = p.evaluate(M); surface(w, "welcome-chalk", m)
            check(f"{w} welcome chalk art loaded, inside viewport",
                  m["art"] and m["art"]["nat"] > 0
                  and "chalk" in m["art"]["src"]
                  and m["art"]["box"]["right"] <= w
                  and m["begin"] and m["begin"]["right"] <= w,
                  f"art={m['art']} caption={m['caption']} "
                  f"shloka={m['shloka']} begin={m['begin']}")
            p.screenshot(path=f"/tmp/s122i/shots/welcome-chalk-{w}.png")
            for art in ("oil", "motif"):
                p.evaluate(f"localStorage.setItem('sangam:welcome-art','{art}')")
                p.reload(wait_until="domcontentloaded"); p.wait_for_timeout(1400)
                m = p.evaluate(M); surface(w, f"welcome-{art}", m)
                print(f"  {w} welcome-{art} art={m['art']}", flush=True)
            p.evaluate("localStorage.setItem('sangam:welcome-art','chalk')")
            p.reload(wait_until="domcontentloaded"); p.wait_for_timeout(1400)
            # Welcome + login in dark / high-contrast (token flip, same CSS).
            for tag, js in [("welcome-dark",
                             "r.dataset.theme='dark';r.removeAttribute('data-high-contrast')"),
                            ("welcome-hc",
                             "r.dataset.theme='dark';r.setAttribute('data-high-contrast','')")]:
                p.evaluate(f"()=>{{const r=document.documentElement;{js}}}")
                p.wait_for_timeout(300)
                m = p.evaluate(M); surface(w, tag, m)
                p.screenshot(path=f"/tmp/s122i/shots/{tag}-{w}.png")
            p.evaluate("()=>{const r=document.documentElement;"
                       "r.dataset.theme='light';r.removeAttribute('data-high-contrast')}")
            # Login + wrong-password error state.
            p.get_by_role("button", name="Begin").click(); p.wait_for_timeout(500)
            m = p.evaluate(M); surface(w, "login", m)
            check(f"{w} login card inside viewport, logo current",
                  m["authCard"] and m["authCard"]["x"] >= 0
                  and m["authCard"]["right"] <= w
                  and all(l["src"] == "assets/logo.png" and l["nat"] == 256
                          for l in m["logos"]),
                  f"card={m['authCard']} logos={m['logos']} primary={m['primary']}")
            p.locator("#authUsername").fill("p122iprobe")
            p.locator("#authPassword").fill("Wrong-Password-123")
            p.locator("#authSubmit").click(); p.wait_for_timeout(1600)
            m = p.evaluate(M); surface(w, "login-error", m)
            check(f"{w} login error readable >=4.5",
                  m["authErr"] and m["authErr"]["r"] >= 4.5, str(m["authErr"]))
            for tag, js in [("login-dark",
                             "r.dataset.theme='dark'"),
                            ("login-hc",
                             "r.setAttribute('data-high-contrast','')")]:
                p.evaluate(f"()=>{{const r=document.documentElement;{js}}}")
                p.wait_for_timeout(300)
                m = p.evaluate(M); surface(w, tag, m)
            p.evaluate("()=>{const r=document.documentElement;"
                       "r.dataset.theme='light';r.removeAttribute('data-high-contrast')}")
            # Real login.
            p.locator("#authPassword").fill("Probe-Test-Password-123")
            p.locator("#authSubmit").click(); p.wait_for_timeout(2800)
            m = p.evaluate(M); surface(w, "chat-empty-light", m)
            # Themes via real settings path.
            for theme in ("dark", "oled", "contrast"):
                p.evaluate(SET, ["theme", theme]); p.wait_for_timeout(700)
                m = p.evaluate(M); surface(w, f"chat-{theme}", m)
                print(f"  {w} {theme}: theme={m['theme']} hc={m['hc']} "
                      f"accent={m['accentVar']} on={m['onAccent']} "
                      f"primary={m['primary']}", flush=True)
                p.screenshot(path=f"/tmp/s122i/shots/chat-{theme}-{w}.png")
            # Every accent preset in dark and light.
            for theme in ("dark", "light"):
                p.evaluate(SET, ["theme", theme]); p.wait_for_timeout(500)
                for acc in ("amber", "blue", "teal", "leaf", "plum", "clay"):
                    p.evaluate(SET, ["accentColor", acc]); p.wait_for_timeout(350)
                    m = p.evaluate(M)
                    surface(w, f"accent-{acc}-{theme}", m)
            # Custom accent tokens (guard must keep text readable),
            # incl. extremes, light and dark; prose toggles too.
            for theme, hexes in [("light", ("#FFE600", "#00C853",
                                            "#7A00FF", "#FF1744", "#FFFFFF")),
                                 ("dark", ("#000000", "#FFE600"))]:
                p.evaluate(SET, ["theme", theme]); p.wait_for_timeout(500)
                for hexv in hexes:
                    p.evaluate(SET, ["customThemeTokens",
                                     json.dumps({"--accent": hexv})])
                    p.wait_for_timeout(600)
                    m = p.evaluate(M)
                    surface(w, f"custom-accent-{hexv}-{theme}", m)
                    print(f"  {w} custom {hexv} {theme}: "
                          f"accent={m['accentVar']} on={m['onAccent']}",
                          flush=True)
                show(p, "work.automations")
                m = p.evaluate(M)
                surface(w, f"custom-accent-prose-{theme}", m)
                show(p, "home", wait=900)
            p.evaluate(SET, ["theme", "light"]); p.wait_for_timeout(400)
            p.evaluate(SET, ["customThemeTokens", "{}"]); p.wait_for_timeout(500)
            p.evaluate(SET, ["accentColor", "amber"]); p.wait_for_timeout(300)
            # Devotional chat background.
            p.evaluate(SET, ["chatBackground", "god-ganesh"])
            p.wait_for_timeout(1200)
            m = p.evaluate(M); surface(w, "chat-devotional-bg", m)
            print(f"  {w} devotional chatBg={m['chatBg']}", flush=True)
            p.screenshot(path=f"/tmp/s122i/shots/devotional-{w}.png")
            p.evaluate(SET, ["chatBackground", "scene-lotus-dawn"])
            p.wait_for_timeout(600)
            # Empty states (fresh user data).
            for tool, tag in [("work.automations", "empty-automations"),
                              ("create.documents", "empty-documents"),
                              ("knowledge.files", "empty-files"),
                              ("work.email", "empty-email")]:
                show(p, tool); m = p.evaluate(M); surface(w, tag, m)
                print(f"  {w} {tag} empties={m['empties']}", flush=True)
            show(p, "work.calendar")
            p.evaluate("""()=>{const b=[...document.querySelectorAll('button')]
              .find(e=>e.checkVisibility()&&e.innerText.trim()==='Agenda');
              b&&b.click()}""")
            p.wait_for_timeout(1200)
            m = p.evaluate(M); surface(w, "empty-calendar-agenda", m)
            # Loading skeleton: delay the knowledge graph API.
            def delay(route):
                # Threaded: a blocking sleep here stalls the driver,
                # so the skeleton would be gone before measuring.
                threading.Timer(4, route.continue_).start()
            p.route("**/knowledge/graph*", delay)
            p.reload(wait_until="domcontentloaded"); p.wait_for_timeout(2200)
            show(p, "knowledge.files", wait=700)
            p.evaluate("""()=>{const b=[...document.querySelectorAll(
              'button,[role="tab"]')].find(e=>e.checkVisibility()
              &&e.innerText.trim().startsWith('Graph'));b&&b.click()}""")
            p.wait_for_timeout(900)
            m = p.evaluate(M)
            print(f"  {w} loading skel={m['skel']}", flush=True)
            surface(w, "loading-skeleton", m)
            check(f"{w} skeleton lines visible while loading",
                  m["skel"]["n"] > 0
                  and all(b["right"] <= w for b in m["skel"]["boxes"]),
                  str(m["skel"]))
            p.screenshot(path=f"/tmp/s122i/shots/loading-{w}.png")
            p.unroute("**/knowledge/graph*", delay); p.wait_for_timeout(3500)
            # Error state: abort the graph API and reload the graph.
            def abort(route):
                route.abort()
            p.route("**/knowledge/graph*", abort)
            p.reload(wait_until="domcontentloaded"); p.wait_for_timeout(2200)
            show(p, "knowledge.files", wait=700)
            p.evaluate("""()=>{const b=[...document.querySelectorAll(
              'button,[role="tab"]')].find(e=>e.checkVisibility()
              &&e.innerText.trim().startsWith('Graph'));b&&b.click()}""")
            p.wait_for_timeout(1800)
            m = p.evaluate(M); surface(w, "error-graph", m)
            print(f"  {w} error alerts={m['alerts']} knErr={m['knErr']}",
                  flush=True)
            check(f"{w} graph error words readable >=4.5",
                  m["knErr"] and m["knErr"]["r"] >= 4.5, str(m["knErr"]))
            p.screenshot(path=f"/tmp/s122i/shots/error-{w}.png")
            p.unroute("**/knowledge/graph*", abort)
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
