"""P51B120-I probe: cosmetic / visual-consistency audit, measured.

Owner added cosmetic testing 2026-12-22 before the after-21:00 IST
delivery. Real backend + Chromium at 1280x900 and 390x844 across
welcome, login, chat empty + messages, sidebar, composer, More
panel, artifacts panel, Settings (General/Appearance/Chat &
Composer), Design your Sangam, and dark (Ink). Screenshots internal
only, never sent to the owner.

Measured at base d797f086e: overflow 0 on every surface, worst
visible text/button contrast 5.49 light / 5.02 dark, no emoji
icons, one solid Font Awesome family, current logo everywhere,
transparent message ground. Real cosmetic defects found + fixed:
- Document title input squeezed to 44px in the desktop split
  panel (106px on phones): the long title showed as "Cc".
- Page-size select overlapped the "Margins" label by 23px on
  phones in the document tools toolbar.
- Model name painted over the sources icon when the chat column
  narrowed in split view (wide viewport, narrow container).
- "Documents" tab label truncated to "Docu..." on phones even
  with only two tabs and free strip space beside it.
Run: TMPDIR=/tmp/s120i ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b120_i_cosmetic.py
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

STREAM_JS = r"""
window.__ctl = null;
const _fetch = window.fetch.bind(window);
window.fetch = (url, opts = {}) => {
  if (String(url).includes('/chat/stream')) {
    let ctl; const stream = new ReadableStream({start(c){ ctl = c; }});
    const enc = new TextEncoder();
    window.__ctl = {push: t => ctl.enqueue(enc.encode(t)),
      end: () => { try { ctl.close(); } catch (e) {} window.__ctl = null; }};
    return Promise.resolve(new Response(stream,
      {status: 200, headers: {'Content-Type': 'text/event-stream'}}));
  }
  return _fetch(url, opts);
};"""

M = r"""()=>{const q=s=>document.querySelector(s),qa=s=>[...document.querySelectorAll(s)];
 const vis=e=>{try{const r=e.getBoundingClientRect();
   return e.checkVisibility({checkVisibilityCSS:true,checkOpacity:true})
     &&r.width>0&&r.height>0&&!e.closest('[inert]')}catch(_){return false}};
 const box=e=>{if(!e||!vis(e))return null;const r=e.getBoundingClientRect();
   return{x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),
     h:Math.round(r.height),right:Math.round(r.right),cy:Math.round(r.y+r.height/2)}};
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
   .filter(e=>(e.innerText||'').trim().length>2&&!e.closest('[aria-hidden="true"],.sr-only')
     &&!e.disabled&&!e.classList.contains('sr-only'))
   .map(e=>({t:(e.innerText||'').trim().replace(/\s+/g,' ').slice(0,34),r:ratio(e)}))
   .sort((a,b)=>a.r-b.r)[0]||null;
 const clipped=qa('button,[role="tab"],label').filter(vis)
   .filter(e=>!e.closest('[aria-hidden="true"]'))
   .filter(e=>e.scrollWidth>e.clientWidth+3
     &&['hidden','clip'].includes(getComputedStyle(e).overflowX)
     &&(e.innerText||'').trim())
   .map(e=>(e.getAttribute('aria-label')||e.innerText).trim().slice(0,34));
 const emojiRe=/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}]/u;
 const emoji=qa('button,a,label,h1,h2,h3').filter(vis)
   .filter(e=>emojiRe.test(e.innerText||'')).map(e=>e.innerText.trim().slice(0,30));
 const icons=qa('i[class*="fa-"]').filter(vis);
 const iconSizes={},iconWeights={};
 icons.forEach(e=>{const s=getComputedStyle(e).fontSize;
   iconSizes[s]=(iconSizes[s]||0)+1;
   const w=e.className.includes('fa-regular')?'regular'
     :e.className.includes('fa-brands')?'brands':'solid';
   iconWeights[w]=(iconWeights[w]||0)+1});
 const labels=qa('.create-ed-tools label').filter(vis);
 let toolOverlap=0;
 for(let i=0;i<labels.length;i++)for(let j=0;j<labels.length;j++){
   if(i===j)continue;const sel=labels[i].querySelector('select');
   if(!sel)continue;const a=sel.getBoundingClientRect(),b=labels[j].getBoundingClientRect();
   const ox=Math.min(a.right,b.right)-Math.max(a.left,b.left);
   const oy=Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top);
   if(ox>0&&oy>0)toolOverlap=Math.max(toolOverlap,Math.round(ox));}
 const modelBtn=q('#modelSelectorBtn'),modelName=q('.model-name');
 const nextCtl=[q('#attachBtn'),q('#sourcesBtn')].filter(vis)
   .sort((a,b)=>a.getBoundingClientRect().x-b.getBoundingClientRect().x)[0];
 return {ov:document.documentElement.scrollWidth-innerWidth,
  theme:document.documentElement.dataset.theme,
  clipped:[...new Set(clipped)],emoji:[...new Set(emoji)],
  worstText:worst('p,span,div,li,label,h1,h2,h3'),worstBtn:worst('button'),
  icons:icons.length,iconSizes,iconWeights,
  logos:qa('img.app-logo').filter(vis).map(e=>({src:e.getAttribute('src'),
    w:Math.round(e.getBoundingClientRect().width),complete:e.complete,
    nat:e.naturalWidth})),
  tabbar:box(q('#tabStrip')),
  tabs:qa('#tabStrip [role="tab"]').filter(vis).map(e=>{
    const lab=[...e.querySelectorAll('span')]
      .find(s=>!s.classList.contains('sr-only'));
    return{t:e.innerText.trim().slice(0,20),w:box(e)?.w,
      labW:lab?Math.round(lab.getBoundingClientRect().width):null,
      labSW:lab?lab.scrollWidth:null}}),
  composer:box(q('#composer')),
  composerCy:qa('#composer .composer-controls button').filter(vis)
    .map(e=>box(e).cy),
  sidebar:box(q('#sidebar')),
  msgBg:qa('.msg').filter(vis).map(e=>getComputedStyle(e).backgroundColor),
  morePanel:box(q('#composerMore')),
  titleInput:box(q('.create-ed-title')),
  toolOverlap,toolsH:box(q('.create-ed-tools'))?.h,
  modelOverlap:(modelBtn&&nextCtl&&vis(modelBtn))
    ?Math.max(0,Math.round(modelBtn.getBoundingClientRect().right
        -nextCtl.getBoundingClientRect().x)):0,
  modelName:modelName?{t:modelName.innerText,
    w:Math.round(modelName.getBoundingClientRect().width),
    sw:modelName.scrollWidth,title:modelBtn?.title||''}:null,
  spCats:qa('.sp-cat').filter(vis).map(e=>box(e).h),
  presetBtns:qa('.sg-preset-preview-btn').filter(vis).map(e=>ratio(e)),
  presetRadius:[...new Set(qa('.sg-preset-card').filter(vis)
    .map(e=>getComputedStyle(e).borderRadius))],
  designHead:qa('h2,h3,h4').filter(vis)
    .some(e=>/Design your Sangam/.test(e.innerText)),
  primary:(()=>{const e=qa('button').filter(vis)
    .find(x=>x.classList.contains('btn-primary')
      ||x.classList.contains('auth-submit'));
    return e?{t:e.innerText.trim().slice(0,24),r:ratio(e)}:null})(),
 }}"""

def surface(w, tag, m, contrast=True):
    ok = (m["ov"] == 0 and not m["clipped"] and not m["emoji"]
          and (not contrast or (m["worstText"]["r"] >= 4.5
                                and m["worstBtn"]["r"] >= 4.5)))
    check(f"{w} {tag}: overflow0, no clipped primary, no emoji icons, contrast>=4.5",
          ok, f"ov={m['ov']} clip={m['clipped'][:3]} emoji={m['emoji'][:2]} "
              f"worstText={m['worstText']} worstBtn={m['worstBtn']}")

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p120iprobe", "password": "Probe-Test-Password-123"})
    _, tok = base.api(burl, "/api/auth/login",
                      {"username": "p120iprobe",
                       "password": "Probe-Test-Password-123"})
    token = tok.get("access_token") or tok.get("token")
    _, art = base.api(burl, "/api/artifacts",
                      {"title": "Cosmetic audit note with a fairly long title here",
                       "type": "doc",
                       "content": "# Hello\n\nSome words. " + "Long line. " * 20},
                      token)
    aid = art["id"]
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
            ctx.add_init_script(STREAM_JS)
            p = ctx.new_page(); p.set_default_timeout(20000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            p.goto(furl, wait_until="domcontentloaded", timeout=60000)
            p.wait_for_timeout(1400); m = p.evaluate(M)
            surface(w, "welcome", m)
            check(f"{w} welcome: Begin primary contrast>=4.5",
                  m["primary"] and m["primary"]["r"] >= 4.5, str(m["primary"]))
            p.get_by_role("button", name="Begin").click(); p.wait_for_timeout(600)
            m = p.evaluate(M); surface(w, "login", m)
            check(f"{w} login: current logo mark, loaded",
                  bool(m["logos"]) and all(
                      l["src"] == "assets/logo.png" and l["complete"]
                      and l["nat"] == 256 for l in m["logos"]), str(m["logos"]))
            p.locator("#authUsername").fill("p120iprobe")
            p.locator("#authPassword").fill("Probe-Test-Password-123")
            p.locator("#authSubmit").click(); p.wait_for_timeout(3000)
            m = p.evaluate(M); surface(w, "chat-empty+sidebar+composer", m)
            check(f"{w} chat-empty: tabbar clean, composer controls one baseline, "
                  "icons one solid family, logo current",
                  m["tabbar"] and m["tabbar"]["h"] in (41, 49)
                  and m["composer"] and m["composer"]["right"] <= w
                  and (max(m["composerCy"]) - min(m["composerCy"]) <= 1)
                  and set(m["iconWeights"]) == {"solid"} and m["icons"] >= 10
                  and bool(m["logos"]) and all(
                      l["src"] == "assets/logo.png" for l in m["logos"])
                  and (mob or (m["sidebar"] and m["sidebar"]["w"] == 280)),
                  f"tabbar={m['tabbar']} cy={m['composerCy']} "
                  f"icons={m['icons']}{m['iconSizes']}{m['iconWeights']} "
                  f"logos={m['logos']} sidebar={m['sidebar']}")
            # Messages round trip (push-controlled stream).
            p.route("**/api/**", lambda r: r.fulfill(
                status=200, content_type="application/json",
                body='{"suggestions":[]}')
                if "follow-up-suggestions" in r.request.url else r.continue_())
            p.locator("#messageInput").fill(
                "Explain photosynthesis in simple words please, with a list")
            p.locator("#sendBtn").click(); p.wait_for_timeout(600)
            reply = ("## Photosynthesis\n\nPlants make food from **sunlight**. "
                     "A verylongunbrokenwordthatkeepsgoingandgoingandgoing"
                     "andgoingandgoingandgoing should wrap.\n\n"
                     "- Sunlight gives energy\n- Oxygen comes out\n\n"
                     "`code_sample()` and a [link](https://example.com).")
            frames = "event: chat_id\ndata: abcdef012345\n\n"
            for i, e in enumerate([
                    {"type": "message_start"}, {"type": "text_start"},
                    {"type": "text_delta", "content": reply},
                    {"type": "text_end"},
                    {"type": "message_end", "finish_reason": "stop"}]):
                frames += ("event: response_event\ndata: " + json.dumps(
                    {**e, "sequence": i + 1, "message_id": "0000000000ee"})
                    + "\n\n")
            frames += "event: generation_details\ndata: {}\n\ndata: [DONE]\n\n"
            p.wait_for_function("()=>window.__ctl!==null", timeout=15000)
            p.evaluate("t=>{window.__ctl.push(t);window.__ctl.end()}", frames)
            p.wait_for_timeout(1800); m = p.evaluate(M)
            surface(w, "chat-messages", m)
            check(f"{w} chat-messages: output transparent (no white/black box)",
                  len(m["msgBg"]) >= 2
                  and all(b == "rgba(0, 0, 0, 0)" for b in m["msgBg"]),
                  str(m["msgBg"]))
            p.locator("#composerMoreBtn").click(); p.wait_for_timeout(600)
            m = p.evaluate(M); surface(w, "more-panel", m)
            check(f"{w} more-panel: inside viewport",
                  m["morePanel"] and m["morePanel"]["x"] >= 0
                  and m["morePanel"]["right"] <= w, str(m["morePanel"]))
            p.keyboard.press("Escape"); p.wait_for_timeout(400)
            # Artifacts side panel / phone sheet.
            p.evaluate("async(id)=>{const m=await import("
                       "'/js/features/tabs/tabs.js');"
                       "return m.openArtifactBesideChat(id)}", aid)
            p.wait_for_timeout(2200); m = p.evaluate(M)
            surface(w, "artifacts", m)
            doc_tab = [t for t in m["tabs"] if "Docu" in t["t"]]
            check(f"{w} artifacts: title readable, doc tools no overlap, "
                  "model name paints over nothing, tab label whole",
                  m["titleInput"] and m["titleInput"]["w"] >= 160
                  and m["toolOverlap"] == 0 and m["modelOverlap"] == 0
                  and doc_tab and doc_tab[0]["labSW"] <= doc_tab[0]["labW"] + 1,
                  f"title={m['titleInput']} toolOverlap={m['toolOverlap']} "
                  f"toolsH={m['toolsH']} modelOverlap={m['modelOverlap']} "
                  f"model={m['modelName']} tabs={m['tabs']}")
            p.keyboard.press("Escape"); p.wait_for_timeout(500)
            # Settings: three categories incl. Design your Sangam.
            p.evaluate("async()=>{const m=await import("
                       "'/js/features/tabs/tabs.js');m.showTool('settings')}")
            p.wait_for_selector("#spSearchInput"); p.wait_for_timeout(900)
            m = p.evaluate(M); surface(w, "settings-general", m)
            check(f"{w} settings: category rows one height",
                  bool(m["spCats"]) and len(set(m["spCats"])) == 1,
                  str(m["spCats"]))
            for label, tag in [("Appearance", "settings-appearance/design"),
                               ("Chat & Composer", "settings-chat")]:
                p.evaluate("""(label)=>{const b=[...document.querySelectorAll(
                    '.sp-cat')].find(x=>x.innerText.includes(label));
                    b&&b.click()}""", label)
                p.wait_for_timeout(1100); m = p.evaluate(M)
                surface(w, tag, m)
                if "Appearance" in label:
                    check(f"{w} design: heading, preset cards one radius, "
                          "preview Button contrast>=4.5",
                          m["designHead"] and len(m["presetRadius"]) == 1
                          and bool(m["presetBtns"])
                          and min(m["presetBtns"]) >= 4.5,
                          f"radius={m['presetRadius']} "
                          f"presetBtns={m['presetBtns']}")
            # Dark (Ink) from Appearance, then chat in dark.
            p.evaluate("""()=>{const b=[...document.querySelectorAll('.sp-cat')]
                .find(x=>x.innerText.includes('Appearance'));b&&b.click()}""")
            p.wait_for_timeout(900)
            p.evaluate("""()=>{const b=[...document.querySelectorAll(
                '.sg-segment')].find(e=>e.innerText.trim()==='Ink'
                &&e.checkVisibility());b&&b.click()}""")
            p.wait_for_timeout(1200); m = p.evaluate(M)
            surface(w, "settings-dark", m)
            check(f"{w} dark: theme applied, logo still current mark",
                  m["theme"] == "dark" and bool(m["logos"])
                  and all(l["src"] == "assets/logo.png" for l in m["logos"]),
                  f"theme={m['theme']} logos={m['logos']}")
            p.evaluate("""()=>{const t=document.querySelector(
                '#tabStrip [role="tab"]');t&&t.click()}""")
            p.wait_for_timeout(1000); m = p.evaluate(M)
            surface(w, "chat-dark", m)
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
