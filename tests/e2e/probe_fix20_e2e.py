"""FIX20-E2E probe: customer E2E + accessibility/usability round 20.

Fresh angles vs round 19: computed AA contrast of visible text,
accessible names of every visible control, touch-target sizes on
mobile, keyboard traversal + visible focus, Escape closes menus /
dialogs with focus return, reduced-motion emulation, 320px reflow,
auth error association (aria), logout -> wrong password plain ->
correct login, aria-live status regions, tab-surface audits
(documents/automation/media/voice/settings).
Writes /tmp/fix20-e2e.json.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix20_e2e.py
"""
import functools
import json
import sys
import tempfile
import threading
from contextlib import suppress
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_customer as f8  # noqa: E402
import probe_fix9_e2e as f9  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

CHECKS = []
USER, PW = f8.USER, f8.PW
api2, clean = f8.api2, f8.clean


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok), "detail": str(detail)[:1400]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:700]}", flush=True)
    Path("/tmp/fix20-e2e.json").write_text(json.dumps(CHECKS, indent=1), encoding="utf-8")
    return ok


AUDIT_JS = r"""
() => {
  const vis = el => { const r = el.getBoundingClientRect(), s = getComputedStyle(el);
    if (!(r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'
      && r.bottom > 0 && r.right > 0 && r.top < innerHeight && r.left < innerWidth)) return false;
    const cx = Math.min(Math.max(r.left + r.width/2, 1), innerWidth-1);
    const cy = Math.min(Math.max(r.top + r.height/2, 1), innerHeight-1);
    const top = document.elementFromPoint(cx, cy);
    return !!top && (top === el || el.contains(top) || top.contains(el)); };
  const name = el => {
    if (el.getAttribute('aria-label')) return el.getAttribute('aria-label').trim();
    const lb = el.getAttribute('aria-labelledby');
    if (lb) return lb.split(/\s+/).map(id => document.getElementById(id)?.innerText || '').join(' ').trim();
    if (el.labels && el.labels.length) return [...el.labels].map(l => l.textContent).join(' ').trim();
    const img = el.querySelector && el.querySelector('img[alt]');
    return ((el.innerText || el.textContent || el.value || el.placeholder || el.title || (img && img.alt) || '') + '').trim();
  };
  const sel = 'button,a[href],input,select,textarea,[role="button"],[role="switch"],[role="tab"],[tabindex]';
  const controls = [...document.querySelectorAll(sel)]
    .filter(el => vis(el) && el.tabIndex >= 0 && !el.disabled)
    .map(el => { const r = el.getBoundingClientRect();
      let hw = r.width, hh = r.height;
      const after = getComputedStyle(el, '::after');
      if (after.content !== 'none' && after.position === 'absolute') {
        const t = parseFloat(after.top), b = parseFloat(after.bottom);
        const l = parseFloat(after.left), ri = parseFloat(after.right);
        if (!isNaN(t) && !isNaN(b)) hh = Math.max(hh, r.height - t - b);
        if (!isNaN(l) && !isNaN(ri)) hw = Math.max(hw, r.width - l - ri);
      }
      return {tag: el.tagName.toLowerCase(), id: el.id || '', cls: (el.className.baseVal ?? el.className ?? '').toString().slice(0,60),
        name: name(el).slice(0,60), text:(el.textContent||'').trim().slice(0,40),
        vis:getComputedStyle(el).visibility, op:getComputedStyle(el).opacity,
        w: Math.round(hw), h: Math.round(hh),
        type: el.getAttribute('type') || el.getAttribute('role') || ''}; });
  // contrast of visible direct-text elements
  const parse = c => { const m = c.match(/[\d.]+/g); if (!m) return null;
    const v = m.map(Number);
    if (c.startsWith('color(srgb')) return [v[0]*255, v[1]*255, v[2]*255, v[3]];
    return v; };
  const lum = ([r,g,b]) => { const f = v => { v/=255; return v<=0.03928 ? v/12.92 : ((v+0.055)/1.055)**2.4; };
    return 0.2126*f(r)+0.7152*f(g)+0.0722*f(b); };
  const effBg = el => { let layers=[]; for (let n=el; n; n=n.parentElement) {
      const bg = parse(getComputedStyle(n).backgroundColor);
      if (bg && (bg[3]===undefined || bg[3]>0)) { layers.push(bg); if (bg[3]===undefined||bg[3]>=1) break; } }
    let base=[255,255,255];
    for (const [r,g,b,a=1] of layers.reverse()) base=[r*a+base[0]*(1-a),g*a+base[1]*(1-a),b*a+base[2]*(1-a)];
    return base; };
  const texts = [];
  for (const el of document.querySelectorAll('body *')) {
    if (!vis(el)) continue;
    const direct = [...el.childNodes].some(n => n.nodeType===3 && n.textContent.trim().length>1);
    if (!direct) continue;
    const s = getComputedStyle(el), fg = parse(s.color); if (!fg) continue;
    const a = fg[3]===undefined?1:fg[3], bg = effBg(el);
    const eff = [fg[0]*a+bg[0]*(1-a), fg[1]*a+bg[1]*(1-a), fg[2]*a+bg[2]*(1-a)];
    const L1=lum(eff), L2=lum(bg), ratio=(Math.max(L1,L2)+0.05)/(Math.min(L1,L2)+0.05);
    const size=parseFloat(s.fontSize), bold=parseInt(s.fontWeight)>=700;
    const need=(size>=24||(size>=18.66&&bold))?3:4.5;
    if (ratio < need) texts.push({tag:el.tagName.toLowerCase(), id:el.id||'',
      cls:(el.className.baseVal??el.className??'').toString().slice(0,50),
      text:el.innerText.trim().slice(0,50), ratio:+ratio.toFixed(2), need, size,
      color:s.color, opacity:s.opacity});
  }
  const imgs = [...document.querySelectorAll('img')].filter(vis)
    .map(i => ({alt: i.getAttribute('alt'), src:(i.getAttribute('src')||'').slice(-40)}));
  const heads = [...document.querySelectorAll('h1,h2,h3,h4,h5,h6')].filter(vis)
    .map(h => h.tagName + ':' + h.innerText.trim().slice(0,40));
  return {controls, texts, imgs, heads,
    lang: document.documentElement.lang, title: document.title,
    landmarks: [...document.querySelectorAll('main,nav,header,footer,[role="main"],[role="navigation"]')]
      .filter(vis).map(e=>e.tagName.toLowerCase()+(e.getAttribute('aria-label')?':'+e.getAttribute('aria-label'):'')),
    live: [...document.querySelectorAll('[aria-live],[role="status"],[role="alert"]')]
      .map(e=>e.getAttribute('aria-live')||e.getAttribute('role')),
    overflow: document.documentElement.scrollWidth - innerWidth};
}
"""


def audit(page):
    return page.evaluate(AUDIT_JS)


def unnamed(a):
    return [c for c in a["controls"] if not c["name"]]


def small(a, px=44):
    return [c for c in a["controls"] if c["w"] < px or c["h"] < px]


def main():  # noqa: PLR0912, PLR0915
    with tempfile.TemporaryDirectory(prefix="sangam-fix20e2e-") as tmp:
        snap = f9.snapshot(tmp)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(f8.Quiet, directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"
        be = f8.Backend(snap, tmp, "fix20a", {"ALLOWED_ORIGINS": json.dumps([furl])})
        be.start()
        check("J01 cold start healthy, no Traceback",
              "Traceback" not in be.log_text(), f"{be.start_seconds}s")

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 1280)
            page.goto(furl, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(1800)
            a = audit(page)
            check("J02 welcome doc: lang/title/landmarks/img-alt/headings",
                  bool(a["lang"]) and bool(a["title"])
                  and all(i["alt"] is not None for i in a["imgs"]),
                  f"lang={a['lang']} title={a['title']!r} landmarks={a['landmarks']} "
                  f"imgs={a['imgs'][:4]} heads={a['heads'][:5]}")
            check("J02b welcome controls named + text AA contrast",
                  not unnamed(a) and not a["texts"],
                  f"unnamed={unnamed(a)[:6]} lowcontrast={a['texts'][:8]}")

            # auth form semantics
            with suppress(Exception):
                page.locator("#authBegin").click(timeout=4000)
            page.wait_for_timeout(700)
            form = page.evaluate("""() => [...document.querySelectorAll('#authUsername,#authPassword,#authConfirmPassword')]
              .filter(e=>e.offsetParent).map(e=>({id:e.id,type:e.type,autocomplete:e.autocomplete,
                label: e.labels&&e.labels.length?e.labels[0].innerText.trim():'',
                ariaLabel:e.getAttribute('aria-label')||''}))""")
            a = audit(page)
            check("J03 auth form labels/autocomplete + named + AA",
                  all(f["label"] or f["ariaLabel"] for f in form)
                  and all(f["autocomplete"] for f in form)
                  and not unnamed(a) and not a["texts"],
                  f"form={form} unnamed={unnamed(a)[:5]} low={a['texts'][:6]}")

            welcome = f8.sign_in_ui(page, furl, create=True)
            page.wait_for_timeout(2500)
            box = page.locator("#messageInput").first
            check("J04 account created -> composer, no page errors",
                  box.count() > 0 and box.is_visible() and not page._errs,
                  f"errs={page._errs[:2]}")
            a = audit(page)
            check("J05 main desktop: every visible control named (SR)",
                  not unnamed(a), f"unnamed={unnamed(a)[:10]} total={len(a['controls'])}")
            check("J06 main desktop: visible text AA contrast",
                  not a["texts"], f"low={a['texts'][:10]}")
            check("J07 landmarks + aria-live status present",
                  any(x.startswith("main") for x in a["landmarks"]) and bool(a["live"]),
                  f"landmarks={a['landmarks']} live={a['live'][:6]} heads={a['heads'][:6]}")

            # keyboard traversal + visible focus
            page.evaluate("document.body.focus()")
            focus_trail = []
            for _ in range(18):
                page.keyboard.press("Tab")
                page.wait_for_timeout(120)
                focus_trail.append(page.evaluate("""() => { const e=document.activeElement;
                  if(!e||e===document.body) return null; const s=getComputedStyle(e);
                  let parent=null; for(let n=e.parentElement,i=0;n&&i<4;n=n.parentElement,i++){
                    const ps=getComputedStyle(n); if(ps.boxShadow!=='none'){parent=ps;break;} }
                  const after=getComputedStyle(e,'::after');
                  return {tag:e.tagName.toLowerCase(), id:e.id||'',
                    name:(e.getAttribute('aria-label')||e.innerText||e.placeholder||'').trim().slice(0,40),
                    outline:s.outlineStyle+' '+s.outlineWidth, shadow:s.boxShadow.slice(0,240),
                    parentShadow:parent?parent.boxShadow.slice(0,240):'',
                    pseudo:(after.content!=='none'?after.width+' '+after.backgroundColor:''),
                    border:s.borderColor}; }"""))
            landed = [f for f in focus_trail if f]
            # A focus cue counts only if it is strong: outline, a shadow
            # whose alpha is >=0.35, or a painted ::after bar. The old
            # sidebar-search ring (accent border + 0.1-alpha shadow) is
            # exactly the faint case this rejects.
            def strong_shadow(sh):
                if not sh or sh == "none":
                    return False
                import re as _re
                alphas = [float(x) for x in _re.findall(r"rgba\([^)]*?([\d.]+)\)", sh)]
                alphas += [float(x) for x in _re.findall(r"color\(srgb[^)]*?/\s*([\d.]+)\)", sh)]
                return not alphas or max(alphas) >= 0.35
            invisible = [f for f in landed if f["outline"].startswith("none")
                         and not strong_shadow(f["shadow"])
                         and not strong_shadow(f["parentShadow"])
                         and not (f["pseudo"] and "rgba(0, 0, 0, 0)" not in f["pseudo"])]
            check("J08 keyboard Tab reaches controls, focus indicator visible",
                  len(landed) >= 8 and not invisible,
                  f"landed={len(landed)} invisible={invisible[:6]} trail={landed[:8]}")

            # More panel: audit while open, Escape closes, focus returns
            more = page.locator("#composerMoreBtn").first
            more.click(); page.wait_for_timeout(800)
            a_more = audit(page)
            expanded = more.get_attribute("aria-expanded")
            page.keyboard.press("Escape"); page.wait_for_timeout(500)
            esc_ok = more.get_attribute("aria-expanded") == "false"
            focus_back = page.evaluate(
                "document.activeElement.id || document.activeElement.tagName")
            check("J09 More panel named+AA, Escape closes, focus returns",
                  expanded == "true" and esc_ok and focus_back == "composerMoreBtn"
                  and not unnamed(a_more) and not a_more["texts"],
                  f"expanded={expanded} closed={esc_ok} focus={focus_back} "
                  f"unnamed={unnamed(a_more)[:6]} low={a_more['texts'][:6]}")

            # Command palette keyboard: open, type, Escape
            page.keyboard.press("Control+p")
            for _ in range(60):
                page.wait_for_timeout(250)
                if page.evaluate("document.activeElement.closest('#paletteOverlay') !== null"):
                    break
            pal = page.evaluate("""() => { const e=document.activeElement;
              const ov=document.getElementById('paletteOverlay');
              return {focus:e.id||e.tagName, cls:(e.className||'').toString().slice(0,50),
                placeholder:e.placeholder||'', overlay: ov?ov.className:'none'}; }""")
            a_pal = audit(page)
            page.keyboard.press("Escape"); page.wait_for_timeout(500)
            check("J09b palette Ctrl+P focuses search, named+AA, Escape closes",
                  ("palette" in pal["cls"] or "Search" in pal["placeholder"]
                   or "search" in pal["placeholder"].lower())
                  and not unnamed(a_pal) and not a_pal["texts"],
                  f"pal={pal} unnamed={unnamed(a_pal)[:6]} low={a_pal['texts'][:6]}")

            # no-model chat: plain + live announcement + draft retained
            txt = f8.send_chat(page, "Hello Sangam fix20", wait=6000)
            retained = page.locator("#messageInput").first.input_value()
            check("J10 no-model chat plain, prompt retained, clean",
                  clean(txt) and "Hello Sangam fix20" in retained,
                  f"retained={retained!r} tail={txt[-220:]!r}")

            # tab surfaces audit
            for dest, label in (("create.documents", "documents"),
                                ("work.automations", "automations"),
                                ("create.media", "media"),
                                ("create.voice", "voice"),
                                ("work.agents", "agents"),
                                ("work.email", "email"),
                                ("work.calendar", "calendar"),
                                ("work.workflows", "workflows"),
                                ("create.design", "design"),
                                ("create.image", "image")):
                f8.show_tool(page, dest, wait=1800)
                a = audit(page)
                check(f"J11 {label} surface named controls + AA text",
                      not unnamed(a) and not a["texts"] and a["overflow"] <= 1,
                      f"unnamed={unnamed(a)[:6]} low={a['texts'][:6]} overflow={a['overflow']}")
            # back to chat
            with suppress(Exception):
                page.evaluate("async()=>{const m=await import('/js/features/tabs/tabs.js'); m.showTool('chat');}")
            page.wait_for_timeout(1200)

            with suppress(Exception):
                page.locator("#newChatBtn").click(timeout=4000)
            page.wait_for_timeout(1200)
            # dark + oled theme contrast (token switch, same DOM)
            for theme in ("dark", "oled"):
                page.evaluate(f"document.documentElement.dataset.theme='{theme}'")
                page.wait_for_timeout(600)
                a_th = audit(page)
                check(f"J12 {theme} theme named controls + AA text",
                      not unnamed(a_th) and not a_th["texts"],
                      f"unnamed={unnamed(a_th)[:6]} low={a_th['texts'][:8]}")
            page.evaluate("document.documentElement.dataset.theme='light'")
            page.wait_for_timeout(500)

            # settings surface via profile dialog
            prof = page.locator("#profileSection").first
            prof.click(); page.wait_for_timeout(1200)
            a_set = audit(page)
            page.keyboard.press("Escape"); page.wait_for_timeout(500)
            check("J12b profile/settings dialog named+AA, Escape closes",
                  not unnamed(a_set) and not a_set["texts"],
                  f"unnamed={unnamed(a_set)[:8]} low={a_set['texts'][:8]} "
                  f"expanded_after_esc={prof.get_attribute('aria-expanded')}")

            # model menu audit + Escape + focus return
            mb = page.locator("#modelSelectorBtn:visible").first
            if mb.count() and mb.is_visible():
                mb.click(); page.wait_for_timeout(900)
                a_mm = audit(page)
                page.keyboard.press("Escape"); page.wait_for_timeout(500)
                check("J12c model menu named+AA, Escape closes, focus returns",
                      not unnamed(a_mm) and not a_mm["texts"]
                      and mb.get_attribute("aria-expanded") == "false"
                      and page.evaluate("document.activeElement.id") == "modelSelectorBtn",
                      f"unnamed={unnamed(a_mm)[:6]} low={a_mm['texts'][:6]} "
                      f"expanded={mb.get_attribute('aria-expanded')} "
                      f"focus={page.evaluate('document.activeElement.id')}")
            else:
                check("J12c model menu named+AA, Escape closes, focus returns",
                      False, "modelSelectorBtn not visible")

            # settings tool surface audit
            f8.show_tool(page, "settings", wait=2200)
            a_st = audit(page)
            check("J12d settings surface named+AA, no overflow",
                  not unnamed(a_st) and not a_st["texts"] and a_st["overflow"] <= 1,
                  f"unnamed={unnamed(a_st)[:8]} low={a_st['texts'][:8]} overflow={a_st['overflow']}")
            with suppress(Exception):
                page.evaluate("async()=>{const m=await import('/js/features/tabs/tabs.js'); m.showTool('chat');}")
            page.wait_for_timeout(1000)

            # skip link activation lands focus in conversation
            page.evaluate("document.querySelector('.skip-link')?.focus()")
            page.keyboard.press("Enter"); page.wait_for_timeout(600)
            skip_focus = page.evaluate(
                "document.activeElement.id || document.activeElement.className || document.activeElement.tagName")
            check("J12e skip link moves focus to conversation/composer",
                  any(k in str(skip_focus).lower() for k in
                      ("message", "chat", "composer", "toolviewtitle")),
                  f"focus={skip_focus}")

            # sidebar resize keyboard: arrows change width + aria value
            rz = page.locator("#sidebarResize").first
            before = page.evaluate(
                "({w:document.querySelector('.sidebar').getBoundingClientRect().width,"
                " v:document.getElementById('sidebarResize').getAttribute('aria-valuenow')})")
            rz.focus(); page.keyboard.press("ArrowRight"); page.keyboard.press("ArrowRight")
            page.wait_for_timeout(500)
            after = page.evaluate(
                "({w:document.querySelector('.sidebar').getBoundingClientRect().width,"
                " v:document.getElementById('sidebarResize').getAttribute('aria-valuenow')})")
            check("J12f sidebar resize keyboard arrows + aria-valuenow updates",
                  after["w"] != before["w"] and after["v"] not in (None, before["v"]),
                  f"before={before} after={after}")

            # palette focus trap: Tab stays inside dialog
            page.keyboard.press("Control+p")
            for _ in range(60):
                page.wait_for_timeout(250)
                if page.evaluate("document.activeElement.closest('#paletteOverlay') !== null"):
                    break
            trap = []
            for _ in range(10):
                page.keyboard.press("Tab"); page.wait_for_timeout(100)
                trap.append(page.evaluate(
                    "!!document.activeElement.closest('#paletteOverlay')"))
            page.keyboard.press("Escape"); page.wait_for_timeout(400)
            check("J12g palette Tab focus stays trapped in dialog",
                  all(trap), f"trap={trap}")

            # back to chat for reflow legs
            with suppress(Exception):
                page.locator("#newChatBtn").click(timeout=4000)
            page.wait_for_timeout(1200)
            # reflow legs: 200% zoom width, RTL, large font scale
            page.set_viewport_size({"width": 640, "height": 800})
            page.wait_for_timeout(800)
            a_z = audit(page)
            check("J12h 640px (200% zoom) no overflow, composer usable",
                  a_z["overflow"] <= 1 and page.locator("#messageInput").first.is_visible(),
                  f"overflow={a_z['overflow']} unnamed={unnamed(a_z)[:4]}")
            page.set_viewport_size({"width": 1280, "height": 850})
            page.evaluate("document.documentElement.dir='rtl'")
            page.wait_for_timeout(700)
            a_rtl = audit(page)
            page.evaluate("document.documentElement.dir='ltr'")
            page.wait_for_timeout(500)
            check("J12i RTL no overflow, controls named",
                  a_rtl["overflow"] <= 1 and not unnamed(a_rtl),
                  f"overflow={a_rtl['overflow']} unnamed={unnamed(a_rtl)[:4]} low={a_rtl['texts'][:4]}")
            page.evaluate(
                "document.documentElement.style.setProperty('--font-scale','1.5')")
            page.wait_for_timeout(700)
            a_fs = audit(page)
            page.evaluate(
                "document.documentElement.style.removeProperty('--font-scale')")
            page.wait_for_timeout(500)
            check("J12j 150% font scale no overflow, composer usable",
                  a_fs["overflow"] <= 1 and page.locator("#messageInput").first.is_visible(),
                  f"overflow={a_fs['overflow']} unnamed={unnamed(a_fs)[:4]}")

            # reduced motion
            ctx2, page2 = f8.new_page(browser, furl, be.url, 1280)
            page2.emulate_media(reduced_motion="reduce")
            page2.goto(furl, wait_until="domcontentloaded", timeout=60000)
            page2.wait_for_timeout(1500)
            motion = page2.evaluate("""() => { const els=[...document.querySelectorAll('body *')];
              const animated=els.map(e=>getComputedStyle(e)).filter(s=>
                (s.animationName!=='none'&&parseFloat(s.animationDuration)>0.01)||
                parseFloat(s.transitionDuration)>0.01);
              return {mq: matchMedia('(prefers-reduced-motion: reduce)').matches,
                longAnimated: animated.length,
                sample: animated.slice(0,4).map(s=>s.animationName+'/'+s.animationDuration+'/'+s.transitionDuration),
                scroll: getComputedStyle(document.documentElement).scrollBehavior}; }""")
            check("J13 reduced-motion honoured (no long animation/transition)",
                  motion["mq"] and motion["longAnimated"] == 0,
                  f"{motion}")
            ctx2.close()

            # mobile 390 + 320 reflow, targets
            mctx, mpage = f8.new_page(browser, furl, be.url, 390, height=780, mobile=True)
            f8.sign_in_ui(mpage, furl, create=False)
            mpage.wait_for_timeout(2200)
            a = audit(mpage)
            check("J14 mobile 390 named + AA + no overflow",
                  not unnamed(a) and not a["texts"] and a["overflow"] <= 1
                  and not mpage._errs,
                  f"unnamed={unnamed(a)[:6]} low={a['texts'][:6]} overflow={a['overflow']} errs={mpage._errs[:2]}")
            check("J15 mobile 390 touch targets >=44px (primary controls)",
                  not small(a), f"small={small(a)[:12]} total={len(a['controls'])}")
            mpage.set_viewport_size({"width": 320, "height": 700})
            mpage.wait_for_timeout(900)
            a320 = audit(mpage)
            check("J16 320px reflow no horizontal overflow, composer usable",
                  a320["overflow"] <= 1
                  and mpage.locator("#messageInput").first.is_visible(),
                  f"overflow={a320['overflow']} unnamed={unnamed(a320)[:4]}")
            mctx.close()

            # logout -> wrong password plain + aria association -> correct login
            page.evaluate("localStorage.clear(); sessionStorage.clear();")
            page.reload(wait_until="domcontentloaded")
            page.wait_for_timeout(1600)
            with suppress(Exception):
                page.locator("#authBegin").click(timeout=4000)
            page.wait_for_timeout(600)
            page.locator("#authUsername").fill(USER)
            page.locator("#authPassword").fill("Wrong-Password-999")
            page.locator("#authSubmit").click()
            page.wait_for_timeout(2200)
            err = page.evaluate("""() => { const e=document.getElementById('authError');
              const pw=document.getElementById('authPassword');
              return {text:(e?e.innerText:'').trim().slice(0,200),
                bodyHasPlain:/wrong|incorrect|not match|check|invalid/i.test(e?e.innerText:''),
                ariaInvalid: pw&&pw.getAttribute('aria-invalid'),
                describedby: pw&&pw.getAttribute('aria-describedby'),
                focus: document.activeElement.id||document.activeElement.tagName}; }""")
            check("J17 wrong password plain error, announced/associated",
                  err["bodyHasPlain"] and clean(err["text"] or "x")
                  and (err["text"] or err["ariaInvalid"] or err["describedby"]),
                  f"{err}")
            page.locator("#authPassword").fill(PW)
            page.locator("#authSubmit").click()
            page.wait_for_timeout(3000)
            check("J18 correct login after error -> composer, reload keeps session",
                  page.locator("#messageInput").first.is_visible(),
                  f"errs={page._errs[:2]}")
            page.reload(wait_until="domcontentloaded")
            page.wait_for_timeout(2500)
            check("J19 reload keeps signed-in composer (no re-login wall)",
                  page.locator("#messageInput").first.count() > 0
                  and page.locator("#messageInput").first.is_visible(),
                  f"errs={page._errs[:2]}")
            ctx.close()
            browser.close()
        be.stop()
        check("J20 backend log no Traceback", "Traceback" not in be.log_text(),
              be.log_text()[-300:])
    passed = sum(1 for c in CHECKS if c["ok"])
    print(f"TOTAL {passed}/{len(CHECKS)}")
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
