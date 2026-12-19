"""FIX9-UI probe: new angles vs fix2-8.

280px fold + landscape-phone all 36 screens, focus-obscured Tab walk,
tables/new-tab/icon-only/infinite-animation/h-scroll-strip cues, nested
interactives, auth validation journey, toast live/overlap, print media,
RTL, IME-Enter in composer, prefers-contrast, selection colours.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix9_ui.py
     F9_FEATS=home,settings F9_ONLY=sweep,auth,focus,misc
"""
from __future__ import annotations

import functools
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from contextlib import suppress
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base  # noqa: E402
from cryptography.fernet import Fernet  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
FEATURES = base.FEATURES
CHECKS = []


def check(name, ok, detail=""):
    CHECKS.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}")


AUDIT = r"""() => {
  const vis = el => { try { const r=el.getBoundingClientRect();
    return el.checkVisibility({checkOpacity:false,checkVisibilityCSS:true})
      && r.width>0 && r.height>0 && !el.closest('[aria-hidden="true"],[inert]')
      && !el.classList.contains('sr-only') && !el.closest('.sr-only'); }
    catch(e){ return false; } };
  const name = el => (el.getAttribute('aria-label')||el.innerText||el.value
    ||el.placeholder||el.title||'').trim().replace(/\s+/g,' ').slice(0,45);
  const small=[];
  for(const el of document.querySelectorAll('button,a[href],input,select,textarea,[role="button"],[role="tab"],summary')){
    if(!vis(el)) continue;
    if(['checkbox','radio','range','hidden','file'].includes(el.type)) continue;
    if(el.tagName==='A'&&el.closest('p,li,td')) continue;
    if(parseFloat(getComputedStyle(el).opacity)<0.05) continue;
    const r=el.getBoundingClientRect();
    let halo=0; const a=getComputedStyle(el,'::after');
    if(a.content!=='none'&&a.position==='absolute')
      halo=Math.abs(parseFloat(a.top)||0)+Math.abs(parseFloat(a.bottom)||0);
    if(r.height+halo<44||r.width<24)
      small.push((name(el)||el.tagName)+' '+Math.round(r.width)+'x'+Math.round(r.height+halo)); }
  const clipped=[];
  for(const el of document.querySelectorAll('button,[role="tab"]')){
    if(!vis(el)) continue;
    if(el.scrollWidth>el.clientWidth+3&&getComputedStyle(el).overflowX==='hidden'
       &&(el.innerText||'').trim()) clipped.push(name(el)); }
  const tables=[];
  for(const t of document.querySelectorAll('table')){
    if(!vis(t)) continue;
    const ths=[...t.querySelectorAll('th')];
    tables.push({rows:t.rows.length, th:ths.length,
      thNoScope:ths.filter(th=>!th.scope&&!th.id).length,
      caption:!!t.querySelector('caption'),
      label:t.getAttribute('aria-label')||''}); }
  const blank=[];
  for(const a of document.querySelectorAll('a[target="_blank"]')){
    if(!vis(a)) continue;
    const nm=(a.getAttribute('aria-label')||a.innerText||'').toLowerCase();
    blank.push({name:name(a), rel:a.rel,
      warned:/new tab|new window|opens/.test(nm)}); }
  const iconOnly=[];
  for(const el of document.querySelectorAll('button')){
    if(!vis(el)) continue;
    const vt=[...el.childNodes]
      .filter(n=>!(n.nodeType===1&&n.classList.contains('sr-only')))
      .map(n=>n.textContent||'').join('').trim();
    if(!vt && !el.title)
      iconOnly.push(name(el)+' '+(el.className||'').toString().slice(0,30)); }
  const nested=[];
  for(const el of document.querySelectorAll('button,[role="button"],a[href]')){
    if(!vis(el)) continue;
    const inner=[...el.querySelectorAll('button,a[href],[role="button"],input,select,textarea')]
      .filter(x=>vis(x));
    if(inner.length) nested.push(name(el)+' > '+inner.map(name).join('|')); }
  const strips=[];
  for(const el of document.querySelectorAll('body *')){
    if(!vis(el)) continue;
    const s=getComputedStyle(el);
    if(['auto','scroll'].includes(s.overflowX)&&el.scrollWidth>el.clientWidth+8){
      strips.push({cls:(el.className||el.tagName).toString().slice(0,44),
        role:el.getAttribute('role')||'', tab:el.tabIndex,
        mask:s.maskImage!=='none'||s.webkitMaskImage!=='none',
        scrollbar:s.scrollbarWidth, over:el.scrollWidth-el.clientWidth}); } }
  const anims=document.getAnimations().filter(a=>a.playState==='running'
    && a.effect && a.effect.getTiming().iterations===Infinity).length;
  const live=[...document.querySelectorAll('[aria-live],[role="status"],[role="alert"]')]
    .filter(el=>!el.closest('[inert]')).length;
  const sel=getComputedStyle(document.body,'::selection');
  return {overflow:document.documentElement.scrollWidth-innerWidth,
    small:small.slice(0,8), smallN:small.length,
    clipped:[...new Set(clipped)].slice(0,6), tables, blank,
    iconOnly:[...new Set(iconOnly)].slice(0,8), iconOnlyN:new Set(iconOnly).size,
    nested:[...new Set(nested)].slice(0,6), nestedN:new Set(nested).size,
    strips:strips.slice(0,6), anims, live,
    selBg:sel.backgroundColor, selFg:sel.color};
}"""


def report(tag, m):
    flags = []
    if m["overflow"] > 1:
        flags.append(f"OVERFLOW {m['overflow']}")
    if m["clipped"]:
        flags.append(f"CLIPPED {m['clipped']}")
    bad_t = [t for t in m["tables"] if t["thNoScope"] or (t["rows"] > 2 and not t["th"])]
    if bad_t:
        flags.append(f"TABLES {bad_t}")
    bad_b = [b for b in m["blank"] if "noopener" not in b["rel"] or not b["warned"]]
    if bad_b:
        flags.append(f"NEW-TAB {bad_b}")
    if m["nestedN"]:
        flags.append(f"NESTED x{m['nestedN']} {m['nested']}")
    print(f"[{tag}] small={m['smallN']} {m['small'][:4]} iconNoTitle={m['iconOnlyN']} {m['iconOnly'][:4]} "
          f"strips={m['strips']} anims={m['anims']} live={m['live']}")
    for f in flags:
        print(f"    !! {f}")
    return flags


def run(furl, burl):  # noqa: PLR0912, PLR0915
    base.api(burl, "/api/auth/register",
             {"username": "fix9ui", "password": "Probe-Test-Password-123"})
    feats = (os.environ.get("F9_FEATS", "").split(",")
             if os.environ.get("F9_FEATS") else FEATURES)
    only = os.environ.get("F9_ONLY", "")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])

        def new_ctx(w, h, touch=False, **kw):
            ctx = browser.new_context(viewport={"width": w, "height": h},
                                      has_touch=touch, is_mobile=touch,
                                      service_workers="block", **kw)
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
            return ctx

        if not only or "auth" in only:
            ctx = new_ctx(360, 740, touch=True)
            page = ctx.new_page()
            page.goto(furl, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(1000)
            meta = page.evaluate("""() => ({viewport:document.querySelector(
              'meta[name=viewport]')?.content, lang:document.documentElement.lang,
              dir:document.documentElement.dir})""")
            print(f"    meta: {meta}")
            check("viewport allows pinch zoom",
                  "maximum-scale" not in (meta["viewport"] or "")
                  and "user-scalable=no" not in (meta["viewport"] or ""), str(meta))
            page.get_by_role("button", name="Begin").click()
            page.wait_for_timeout(400)
            auth = page.evaluate("""() => { const g=id=>document.getElementById(id);
              const f=el=>el?{type:el.type,ac:el.autocomplete,req:el.required,
                invalid:el.getAttribute('aria-invalid'),
                describedby:el.getAttribute('aria-describedby')}:null;
              return {user:f(g('authUsername')), pw:f(g('authPassword')),
                confirm:f(g('authConfirmPassword')), totp:f(g('authTotp')),
                forgotUser:f(g('authForgotUsername')), resetTok:f(g('authResetToken')),
                resetPw:f(g('authResetPassword')), resetConfirm:f(g('authResetConfirm')),
                showPw:!!document.querySelector('[aria-label*="password" i][aria-pressed],'
                  +'[aria-label*="Show password" i],[aria-label*="Hide password" i]'),
                errRole:g('authError')?.getAttribute('role')}; }""")
            print(f"    auth fields: {json.dumps(auth)}")
            # empty submit -> native validation focus?
            page.locator("#authSubmit").click()
            page.wait_for_timeout(500)
            print(f"    empty submit focus: {base.focus_info(page)} "
                  f"err={page.evaluate('() => document.getElementById(\"authError\")?.innerText')!r}")
            # wrong password
            page.locator("#authUsername").fill("fix9ui")
            page.locator("#authPassword").fill("Wrong-Password-999")
            page.locator("#authSubmit").click()
            page.wait_for_timeout(1800)
            wrong = page.evaluate("""() => { const e=document.getElementById('authError');
              const u=document.getElementById('authUsername');
              const p=document.getElementById('authPassword');
              return {err:e?.innerText, errVis:e?.checkVisibility(), role:e?.getAttribute('role'),
                uInvalid:u.getAttribute('aria-invalid'), pInvalid:p.getAttribute('aria-invalid'),
                uDesc:u.getAttribute('aria-describedby'), pDesc:p.getAttribute('aria-describedby'),
                pwKept:p.value.length>0}; }""")
            print(f"    wrong password: {wrong} focus={base.focus_info(page)}")
            check("wrong password error announced (role=alert, visible)",
                  bool(wrong["errVis"] and wrong["err"] and wrong["role"] == "alert"),
                  str(wrong))
            ctx.close()

        if not only or "sweep" in only:
            for w, h, tag in [(280, 653, "280fold"), (844, 390, "landscape844"),
                              (667, 375, "landscape667")]:
                ctx = new_ctx(w, h, touch=True)
                page = ctx.new_page()
                errs = []
                page.on("pageerror", lambda e, errs=errs: errs.append(str(e)[:140]))
                base.login_ui(page, furl, "fix9ui")
                tot_small = tot_over = 0
                for feat in feats:
                    base.show(page, feat, 900)
                    m = page.evaluate(AUDIT)
                    tot_small += m["smallN"]
                    tot_over += m["overflow"] > 1
                    report(f"{tag} {feat}", m)
                print(f"{tag}: screensOverflow={tot_over} totalSmall={tot_small} errs={errs[:3]}")
                check(f"{tag}: zero horizontal overflow all screens", tot_over == 0)
                ctx.close()

        if not only or "focus" in only:
            ctx = new_ctx(1280, 900)
            page = ctx.new_page()
            base.login_ui(page, furl, "fix9ui")
            for feat in ["home", "settings", "work.calendar", "library.skills"]:
                base.show(page, feat, 1100)
                page.evaluate("() => document.body.focus()")
                obscured, offview, stops = [], [], 0
                seen = set()
                for _ in range(70):
                    page.keyboard.press("Tab")
                    page.wait_for_timeout(60)
                    info = page.evaluate("""() => { const el=document.activeElement;
                      if(!el||el===document.body) return null;
                      const r=el.getBoundingClientRect();
                      const cx=r.x+r.width/2, cy=r.y+r.height/2;
                      const hit=(cx>=0&&cy>=0&&cx<innerWidth&&cy<innerHeight)
                        ? document.elementFromPoint(cx,cy) : null;
                      return {name:(el.getAttribute('aria-label')||el.innerText
                          ||el.placeholder||el.id||el.tagName).trim().replace(/\\s+/g,' ').slice(0,40),
                        x:Math.round(r.x), y:Math.round(r.y),
                        w:Math.round(r.width), h:Math.round(r.height),
                        inView:r.bottom>0&&r.top<innerHeight&&r.right>0&&r.left<innerWidth,
                        hitSelf:!!hit&&(hit===el||el.contains(hit)||hit.contains(el)
                          ||!!el.closest('.switch')?.contains(hit)),
                        hitName:hit?((hit.className||hit.tagName).toString().slice(0,36)):''}; }""")
                    if not info:
                        continue
                    key = (info["name"], info["x"], info["y"])
                    if key in seen:
                        break
                    seen.add(key)
                    stops += 1
                    if not info["inView"]:
                        offview.append(info)
                    elif not info["hitSelf"] and info["h"] <= 900:
                        obscured.append(info)
                print(f"[tabwalk {feat}] stops={stops} obscured={obscured[:6]} offview={offview[:6]}")
                check(f"tabwalk {feat}: focus never obscured/off-view",
                      not obscured and not offview,
                      f"obscured={len(obscured)} offview={len(offview)}")
            ctx.close()

        if not only or "misc" in only:
            ctx = new_ctx(390, 844, touch=True)
            page = ctx.new_page()
            base.login_ui(page, furl, "fix9ui")
            page.wait_for_timeout(800)  # chat view (composer visible)
            # IME Enter must not send
            page.locator("#messageInput").fill("namaste draft")
            page.evaluate("""() => { const el=document.getElementById('messageInput');
              el.focus();
              el.dispatchEvent(new CompositionEvent('compositionstart',{bubbles:true}));
              el.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true,
                cancelable:true,isComposing:true})); }""")
            page.wait_for_timeout(700)
            ime = page.evaluate("""() => ({val:document.getElementById('messageInput').value,
              msgs:document.querySelectorAll('.message,.chat-message,[data-role]').length})""")
            print(f"    IME enter: {ime}")
            check("IME composition Enter does not send/clear draft",
                  ime["val"] == "namaste draft", str(ime))
            page.evaluate("() => document.getElementById('messageInput').value=''")
            # toast live + overlap with composer
            page.evaluate("""async () => { const m=await import('/js/shared/toast.js');
              m.showToast({type:'error', title:'Could not save',
                message:'Check your connection and try again.', duration:60000}); }""")
            page.wait_for_timeout(600)
            toast = page.evaluate("""() => { const t=document.querySelector('[data-test-id="toast"]');
              const c=document.getElementById('messageInput')?.getBoundingClientRect();
              if(!t) return null; const r=t.getBoundingClientRect();
              const btns=[...t.querySelectorAll('button')].map(b=>({
                n:b.getAttribute('aria-label')||b.innerText,
                w:Math.round(b.getBoundingClientRect().width),
                h:Math.round(b.getBoundingClientRect().height)}));
              return {role:t.getAttribute('role'), live:t.getAttribute('aria-live')
                  ||t.closest('[aria-live]')?.getAttribute('aria-live'),
                rect:[Math.round(r.x),Math.round(r.y),Math.round(r.width),Math.round(r.height)],
                composerY:c?Math.round(c.y):null,
                overlapsComposer:!!c&&r.bottom>c.top&&r.top<c.bottom,
                btns, text:t.innerText.slice(0,80)}; }""")
            print(f"    toast: {toast}")
            check("error toast announced + dismissible 44px",
                  bool(toast and (toast["role"] in ("alert", "status") or toast["live"])
                       and any(b["h"] >= 44 for b in toast["btns"])), str(toast))
            # RTL pseudo (Urdu is an Indian language; dir flip must not overflow)
            for feat in ["home", "settings", "work.email", "create.documents"]:
                base.show(page, feat, 900)
                page.evaluate("() => document.documentElement.dir='rtl'")
                page.wait_for_timeout(400)
                m = page.evaluate(AUDIT)
                print(f"[rtl {feat}] overflow={m['overflow']} small={m['smallN']}")
                page.evaluate("() => document.documentElement.dir=''")
            # print media
            page.emulate_media(media="print")
            for feat in ["home", "settings"]:
                base.show(page, feat, 900)
                pr = page.evaluate("""() => { const vis=sel=>{const el=document.querySelector(sel);
                    return el?{disp:getComputedStyle(el).display,
                      vis:el.checkVisibility()}:null;};
                  return {sidebar:vis('#sidebar,.sidebar'), composer:vis('#messageInput'),
                    topbar:vis('#tabStrip'), bodyBg:getComputedStyle(document.body).backgroundColor,
                    bodyOverflow:getComputedStyle(document.body).overflow,
                    mainH:document.querySelector('main')?.getBoundingClientRect().height}; }""")
                print(f"[print {feat}] {pr}")
                check(f"print {feat}: chrome hidden, content expanded",
                      pr["sidebar"]["disp"] == "none"
                      and pr["topbar"]["disp"] == "none"
                      and pr["bodyOverflow"] == "visible"
                      and pr["bodyBg"] == "rgb(255, 255, 255)", str(pr))
            page.emulate_media(media="screen")
            # compact density + smallest font on touch: targets must hold
            page.set_viewport_size({"width": 360, "height": 740})
            page.evaluate("""() => { document.body.dataset.density='compact';
              document.body.style.setProperty('--font-scale','0.8'); }""")
            for feat in ["home", "settings", "work.email", "library.skills"]:
                base.show(page, feat, 900)
                m = page.evaluate(AUDIT)
                print(f"[compact-smallfont {feat}] overflow={m['overflow']} "
                      f"small={m['smallN']} {m['small'][:5]}")
            page.evaluate("""() => { document.body.dataset.density='comfortable';
              document.body.style.removeProperty('--font-scale'); }""")
            # every shipped theme value must define readable tokens
            base.show(page, "settings", 1000)
            for theme in ["light", "dark", "oled", "contrast"]:
                th = page.evaluate("""async (theme) => {
                  const root=document.documentElement;
                  root.setAttribute('data-theme', theme==='contrast'?'dark':theme);
                  root.toggleAttribute('data-high-contrast', theme==='contrast');
                  await new Promise(r=>setTimeout(r,450));  // body colour transition
                  const cs=getComputedStyle(root), bs=getComputedStyle(document.body);
                  const g=n=>cs.getPropertyValue(n).trim();
                  return {theme, bodyColor:bs.color, bodyBg:bs.backgroundColor,
                    text:g('--text-primary'), tertiary:g('--text-tertiary'),
                    accent:g('--accent'), border:g('--border'),
                    codeBg:g('--code-block-bg')}; }""", theme)
                print(f"[theme {theme}] {th}")
                check(f"theme {theme}: text token defined and not body-bg colour",
                      bool(th["text"]) and th["bodyColor"] != th["bodyBg"], str(th))
            page.evaluate("""() => { document.documentElement.setAttribute('data-theme','light');
              document.documentElement.removeAttribute('data-high-contrast'); }""")
            ctx.close()
            # prefers-contrast more, both themes: tertiary token value
            for scheme in ["light", "dark"]:
                ctx = new_ctx(1280, 900, color_scheme=scheme, contrast="more")
                page = ctx.new_page()
                base.login_ui(page, furl, "fix9ui")
                base.show(page, "settings", 1000)
                if scheme == "dark":
                    page.evaluate("() => document.documentElement.setAttribute('data-theme','dark')")
                    page.wait_for_timeout(400)
                tok = page.evaluate("""() => { const s=getComputedStyle(document.documentElement);
                  const g=n=>s.getPropertyValue(n).trim();
                  return {theme:document.documentElement.dataset.theme,
                    mq:matchMedia('(prefers-contrast: more)').matches,
                    tertiary:g('--text-tertiary'), secondary:g('--text-secondary'),
                    border:g('--border'), bg:g('--bg-base')}; }""")
                print(f"[contrast-more {scheme}] {tok}")
                check(f"prefers-contrast more ({scheme}): borders strengthened",
                      tok["border"] == "currentColor", str(tok))
                ctx.close()
        browser.close()
    bad = [n for n, ok in CHECKS if not ok]
    print(f"\n{len(CHECKS) - len(bad)}/{len(CHECKS)} checks pass; fails={bad}")


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def copyfile(self, s, o):
        with suppress(BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            super().copyfile(s, o)


def main():
    scratch = Path("/dev/shm/sangam-fix9ui")
    scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-fix9u-", dir=scratch) as tmp:
        snap = Path(tmp)
        paths = subprocess.check_output(
            ["git", "ls-files", "-z", "mainfiles"], cwd=ROOT).decode().split("\0")
        new = subprocess.check_output(
            ["git", "ls-files", "--others", "--exclude-standard", "-z",
             "mainfiles/frontend", "mainfiles/backend"], cwd=ROOT).decode().split("\0")
        paths.extend(p for p in new if p.endswith((".py", ".js", ".css", ".html")))
        for rel in filter(None, dict.fromkeys(paths)):
            src = ROOT / rel
            if src.is_file():
                d = snap / rel
                d.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, d)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(Quiet, directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        furl = f"http://127.0.0.1:{frontend.server_port}"
        falias = f"http://localhost:{frontend.server_port}"
        burl = f"http://127.0.0.1:{port}"
        bcwd = snap / "backend-cwd"
        bcwd.mkdir()
        env = {k: v for k, v in os.environ.items()
               if k.upper() in {"PATH", "HOME", "TEMP", "TMP"}}
        env.update(TEST_MODE="1", SANGAM_MOCK_PROVIDER="1", PYTHONUNBUFFERED="1",
                   PYTHONPATH=str(snap / "mainfiles"),
                   MASTER_KEY=Fernet.generate_key().decode(),
                   DATABASE_URL=f"sqlite+aiosqlite:///{snap}/probe.db",
                   ALLOWED_ORIGINS=json.dumps([furl, falias]),
                   FEATURE_MCP="false", OLLAMA_AUTO_START="false",
                   VOICE_TTS_ENGINE="none", VOICE_STT_ENGINE="none",
                   IMAGE_GEN_ENGINE="none")
        with (scratch / "backend.log").open("w", encoding="utf-8") as log:
            proc = subprocess.Popen(
                [sys.executable, "-u", "-c", base.BOOT.format(port=port)],
                cwd=bcwd, env=env, stdout=log, stderr=subprocess.STDOUT)
            try:
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                deadline = time.monotonic() + 120
                while time.monotonic() < deadline:
                    if proc.poll() is not None:
                        raise RuntimeError(f"backend exited {proc.returncode}")
                    try:
                        with opener.open(burl + "/api/health", timeout=1) as r:
                            if r.status == 200:
                                break
                    except Exception:
                        time.sleep(0.5)
                else:
                    raise RuntimeError("startup timeout")
                run(furl, burl)
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    with suppress(subprocess.TimeoutExpired):
                        proc.wait(timeout=10)
                frontend.shutdown()


if __name__ == "__main__":
    main()
