"""P51B124-C probe: welcome/auth/sidebar (perfect existing, no redesign).

Audit at base 55aff7c1b (1280x900 + 390x844, real backend + Chromium).
Clean at base: pure welcome (empty chalk scene, chalk Krishna heart
default, Namaste/shloka, Begin focused, overflow 0, RTL language),
artwork/greeting/hint click advances, Back returns, wrong login plain
+ password focus, forgot unknown plain, reset mismatch marks confirm,
second reset re-arms (P51B117-C), sidebar law New chat + Search +
profile only, archived view labelled/counted/announced (P51B111-C),
pin archived keeps focus, clear words in archived view settles.

Measured defects at base, fixed here:
- The hint promises "Click or tap anywhere, or press Enter", but a
  click on the empty chalk scene outside the card did nothing (and
  dropped focus to <body>), and Enter with focus on <body> did
  nothing — the listeners sat on the welcome stage/form only.
- A username corrected on the forgot form was lost: Back and
  re-forgot restored the stale wrong sign-in name, so signing in
  after a successful reset failed on the wrong username.
- Keyboard Archive / Restore-from-archive removed the row under the
  menu and dropped focus to <body> (Pin was fixed in P51B100-C).
Run: TMPDIR=/tmp/s124c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b124_c_welcome.py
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

STATE = """()=>{const q=s=>document.querySelector(s);
 const vis=s=>{const e=q(s);return !!(e&&e.checkVisibility())};
 const r=s=>{const e=q(s);if(!e)return null;const b=e.getBoundingClientRect();
  return [Math.round(b.width),Math.round(b.height)]};
 return {active:document.activeElement?.id||document.activeElement?.tagName,
  activeLabel:document.activeElement?.getAttribute?.('aria-label')||'',
  stage:q('#authForm')?.dataset.stage,overflow:document.documentElement.scrollWidth-innerWidth,
  scene:q('#authOverlay')?.classList.contains('auth-overlay--welcome-scene'),
  art:q('#authWelcomeFrame img')?.getAttribute('src')||'none',
  greeting:q('#authWelcomeGreeting')?.innerText,hint:q('#authWelcomeHint')?.innerText,
  overlayVis:vis('#authOverlay'),user:q('#authUsername')?.value,
  passLen:q('#authPassword')?.value.length,
  forgotUser:q('#authForgotUsername')?.value,tokenVis:vis('#authTokenBox'),
  resetVis:vis('#authResetForm'),resetSubmitVis:vis('#authResetSubmit'),
  resetDisabled:[q('#authResetToken')?.disabled,q('#authResetPassword')?.disabled],
  resetOkVis:vis('#authResetSuccess'),
  hist:q('#chatHistory')?.innerText||'',status:q('#chatHistoryStatus')?.textContent,
  filtersName:q('#chatHistoryFilters')?.getAttribute('aria-label'),
  sizes:Object.fromEntries(['newChatBtn','searchChats','profileSection'].map(
    id=>[id,r('#'+id)])),
  sidebarIds:[...document.querySelectorAll('#sidebar button, #sidebar a, #sidebar input')]
    .filter(e=>e.checkVisibility())
    .map(e=>e.id||e.className.split(' ')[0])}}"""

def new_page(browser, burl, w, h, errors):
    ctx = browser.new_context(viewport={"width": w, "height": h},
                              has_touch=w < 500, is_mobile=w < 500,
                              service_workers="block")
    ctx.add_init_script(
        f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
    p = ctx.new_page(); p.set_default_timeout(20000)
    p.on("pageerror", lambda e: errors.append(str(e)))
    return ctx, p

def menu_archive(p, title, arrows=4):
    p.evaluate("""(t)=>{const e=[...document.querySelectorAll('.chat-item')]
      .find(x=>x.innerText.includes(t));
      e.querySelector('.chat-item-menu-btn').focus()}""", title)
    p.keyboard.press("Enter"); p.wait_for_timeout(450)
    for _ in range(arrows):
        p.keyboard.press("ArrowDown"); p.wait_for_timeout(110)
    label = p.evaluate("()=>document.activeElement.innerText")
    p.keyboard.press("Enter"); p.wait_for_timeout(2000)
    return label

def run(furl, burl):
    errors = []
    base.api(burl, "/api/auth/register",
             {"username": "probe124c", "password": "Probe-Test-Password-123"})
    _, tok = base.api(burl, "/api/auth/login",
                      {"username": "probe124c",
                       "password": "Probe-Test-Password-123"})
    token = tok.get("access_token") or tok.get("token") or ""
    for title in ("Alpha keep", "Beta archive me", "Gamma keep"):
        base.api(burl, "/api/chats",
                 {"title": title, "model": "mock::smoke-test"}, token)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in [(1280, 900), (390, 844)]:
            ctx, p = new_page(browser, burl, w, h, errors)
            p.goto(furl, wait_until="domcontentloaded"); p.wait_for_timeout(1600)
            s = p.evaluate(STATE)
            check(f"{w} pure welcome: empty chalk scene, Krishna heart default, Begin focused, overflow0",
                  s["stage"] == "welcome" and s["scene"]
                  and "welcome-krishna-chalk" in s["art"]
                  and "Namaste" in s["greeting"] and s["active"] == "authBegin"
                  and s["overflow"] == 0, str(s)[:180])
            check(f"{w} hint promises anywhere/Enter",
                  "anywhere" in s["hint"] and "Enter" in s["hint"], s["hint"])
            p.mouse.click(15, 15); p.wait_for_timeout(500)
            s = p.evaluate(STATE)
            check(f"{w} click outside card (empty scene) reaches login, username focused",
                  s["stage"] == "auth" and s["active"] == "authUsername",
                  str(s)[:160])
            p.locator("#authBackToWelcome").click(); p.wait_for_timeout(450)
            p.evaluate("()=>document.activeElement.blur()")
            p.keyboard.press("Enter"); p.wait_for_timeout(500)
            s = p.evaluate(STATE)
            check(f"{w} Enter with focus on body reaches login",
                  s["stage"] == "auth" and s["active"] == "authUsername",
                  str(s)[:160])
            p.locator("#authBackToWelcome").click(); p.wait_for_timeout(450)
            p.locator("#authWelcomeLangLabel").click(); p.wait_for_timeout(350)
            s = p.evaluate(STATE)
            check(f"{w} language label still stays on welcome",
                  s["stage"] == "welcome" and s["active"] == "authWelcomeLang")
            ctx.close()

        # ---- 1280 corrected-username reset, re-arm, login ----
        ctx, p = new_page(browser, burl, 1280, 900, errors)
        p.goto(furl, wait_until="domcontentloaded"); p.wait_for_timeout(1600)
        p.mouse.click(15, 15); p.wait_for_timeout(450)
        p.locator("#authUsername").fill("wrongname124")
        p.locator("#authForgotBtn").click(); p.wait_for_timeout(400)
        p.keyboard.press("Enter"); p.wait_for_timeout(1500)
        p.locator("#authForgotUsername").fill("probe124c")
        p.keyboard.press("Enter"); p.wait_for_timeout(1500)
        s = p.evaluate(STATE)
        check("1280 code issued for corrected username",
              s["tokenVis"] and s["active"] == "authContinueReset", str(s)[:160])
        p.locator("#authForgotBack").click(); p.wait_for_timeout(500)
        s = p.evaluate(STATE)
        check("1280 Back carries corrected username, password focused",
              s["user"] == "probe124c" and s["active"] == "authPassword",
              str(s)[:160])
        for round_no, new_pw in [(1, "New-Probe-Password-456"),
                                 (2, "Final-Probe-Password-789")]:
            p.locator("#authForgotBtn").click(); p.wait_for_timeout(400)
            s = p.evaluate(STATE)
            check(f"1280 forgot #{round_no} carries corrected username",
                  s["forgotUser"] == "probe124c", str(s)[:140])
            p.keyboard.press("Enter"); p.wait_for_timeout(1500)
            p.locator("#authContinueReset").click(); p.wait_for_timeout(450)
            s = p.evaluate(STATE)
            check(f"1280 reset #{round_no} re-armed: enabled, submit shown, no stale success",
                  s["resetVis"] and s["resetSubmitVis"]
                  and s["resetDisabled"] == [False, False]
                  and not s["resetOkVis"] and s["active"] == "authResetPassword",
                  str(s)[:200])
            p.locator("#authResetPassword").fill(new_pw)
            p.locator("#authResetConfirm").fill(new_pw)
            p.locator("#authResetSubmit").click(); p.wait_for_timeout(2000)
            p.locator("#authResetBack").click(); p.wait_for_timeout(500)
            s = p.evaluate(STATE)
            check(f"1280 back after reset #{round_no}: right username, password cleared+focused",
                  s["user"] == "probe124c" and s["passLen"] == 0
                  and s["active"] == "authPassword", str(s)[:160])
        p.locator("#authPassword").fill("Final-Probe-Password-789")
        p.locator("#authSubmit").click(); p.wait_for_timeout(3500)
        s = p.evaluate(STATE)
        check("1280 login after resets succeeds, overflow0",
              not s["overlayVis"] and s["overflow"] == 0, str(s)[:140])

        # ---- sidebar law + archived search (1280) ----
        p.wait_for_function(
            "()=>document.querySelector('#chatHistory')"
            ".innerText.includes('Beta archive')", timeout=20000)
        p.wait_for_timeout(600)
        s = p.evaluate(STATE)
        allowed = {"newChatBtn", "searchChats", "chatHistoryFilters",
                   "searchChatsClear", "chat-item", "chat-item-menu-btn",
                   "profileSection", "sidebarDrawerClose"}
        check("1280 sidebar only New+Search+profile (+history rows/docked filters)",
              set(s["sidebarIds"]) <= allowed
              and {"newChatBtn", "searchChats", "profileSection"} <= set(s["sidebarIds"])
              and all(v[1] >= 40 for v in s["sizes"].values())
              and s["overflow"] == 0, str(s["sidebarIds"]))
        label = menu_archive(p, "Beta archive")
        s = p.evaluate(STATE)
        check("1280 keyboard Archive: row gone, focus on neighbour menu (not body)",
              label == "Archive" and "Beta archive" not in s["hist"]
              and s["active"] != "BODY"
              and "More actions" in s["activeLabel"], str(s)[:220])
        p.locator("#chatHistoryFilters").click(); p.wait_for_timeout(500)
        p.evaluate("()=>document.querySelector('[data-archived-toggle]').click()")
        p.wait_for_timeout(250)
        p.evaluate("""()=>[...document.querySelectorAll('dialog[open] button')]
          .find(b=>/apply/i.test(b.innerText))?.click()""")
        p.wait_for_timeout(1600)
        s = p.evaluate(STATE)
        check("1280 archived view labelled, counted, announced",
              "ARCHIVED CHATS" in s["hist"] and "Beta archive" in s["hist"]
              and s["filtersName"] == "Filters (1)"
              and s["status"] == "1 conversation shown in archived chats.",
              str(s)[:220])
        p.locator("#searchChats").click(); p.keyboard.type("Beta")
        p.wait_for_timeout(1600)
        s = p.evaluate(STATE)
        check("1280 search inside archived finds Beta only",
              "Beta archive" in s["hist"] and "Alpha" not in s["hist"]
              and s["status"] == "1 conversation shown in archived chats.",
              str(s)[:200])
        label = menu_archive(p, "Beta archive")
        s = p.evaluate(STATE)
        check("1280 keyboard Restore: row leaves archived search, focus kept (not body)",
              label == "Restore from archive"
              and "Beta archive" not in s["hist"]
              and s["active"] == "searchChats", str(s)[:220])
        p.locator("#searchChatsClear").click(); p.wait_for_timeout(1600)
        s = p.evaluate(STATE)
        check("1280 clearing words settles archived empty state, announced",
              "No archived chats." in s["hist"]
              and s["status"] == "No archived chats."
              and s["active"] == "searchChats", str(s)[:200])
        p.locator("#newChatBtn").click(); p.wait_for_timeout(1600)
        s = p.evaluate(STATE)
        check("1280 New chat returns full history, archived view off",
              "Alpha keep" in s["hist"] and "Beta archive" in s["hist"]
              and s["filtersName"] == "Filters" and s["overflow"] == 0,
              str(s)[:200])
        ctx.close()

        # ---- 390 drawer sidebar law + search ----
        ctx, p = new_page(browser, burl, 390, 844, errors)
        p.goto(furl, wait_until="domcontentloaded"); p.wait_for_timeout(1600)
        p.mouse.click(15, 15); p.wait_for_timeout(450)
        p.locator("#authUsername").fill("probe124c")
        p.locator("#authPassword").fill("Final-Probe-Password-789")
        p.locator("#authSubmit").click(); p.wait_for_timeout(3500)
        p.locator("#mobileSidebarToggle").click(); p.wait_for_timeout(550)
        s = p.evaluate(STATE)
        check("390 drawer sidebar only New+Search+profile, targets >=44, overflow0",
              set(s["sidebarIds"]) <= allowed
              and {"newChatBtn", "searchChats", "profileSection"} <= set(s["sidebarIds"])
              and all(v[1] >= 44 for v in s["sizes"].values())
              and s["overflow"] == 0, str(s["sidebarIds"]))
        p.locator("#searchChats").click(); p.keyboard.type("Alpha")
        p.wait_for_timeout(1600)
        s = p.evaluate(STATE)
        check("390 search finds Alpha, announced",
              "Alpha keep" in s["hist"]
              and s["status"] == "1 conversation shown.", str(s)[:180])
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
          f"first_load_gz={total} headroom={455000-total}")
    check("no page errors", not errors, "; ".join(errors[:3]))
    failed = [n for n, ok in CHECKS if not ok]
    print(f"RESULT {len(CHECKS)-len(failed)}/{len(CHECKS)} pass", flush=True)
    if failed:
        raise SystemExit(1)

if __name__ == "__main__":
    harness.run = run
    harness.main()
