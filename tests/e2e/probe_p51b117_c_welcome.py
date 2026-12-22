"""P51B117-C probe: welcome/auth/sidebar (perfect existing, no redesign).

Audit at base 0efc799ff (1280x900 + 390x844, real backend + Chromium;
retry of blocked 116-C). Clean at base: pure welcome (empty chalk
scene, chalk Krishna default, Namaste/shloka, language, Begin focused,
Tab cycles language/Begin only, label click never advances), sidebar
law (New chat + Search + profile, 40/44px, overflow 0, drawer/Escape/
scrim focus), profile Space/Enter/Escape, long-name overflow 0.

Measured defects at base, fixed here:
- A second password reset in the same visit was a dead form: fields
  stayed disabled, submit stayed hidden, stale success text remained,
  focus fell to <body>.
- A wrong authentication (TOTP) code marked username+password invalid
  and focused username; the code field itself was unmarked.
- Double-clicking Copy code captured the transient label as the
  original, so "Selected — long-press to copy" stuck forever.
- Resizing/scrolling with the profile popup open hid it while
  aria-expanded stayed true and focus dropped to <body>; crossing
  the sidebar breakpoint left it floating over a closed drawer.
- Back to sign-in from forgot/reset focused the already-filled
  username instead of the password; reset invalid marks survived Back.
- Welcome painting alt duplicated its figcaption (said twice);
  profile avatar letter polluted the profile button's name.
Run: TMPDIR=/tmp/s117c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b117_c_welcome.py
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
  return [Math.round(b.x),Math.round(b.y),Math.round(b.width),Math.round(b.height),Math.round(b.right),Math.round(b.bottom)]};
 return {active:document.activeElement?.id||document.activeElement?.tagName,
  stage:q('#authForm')?.dataset.stage,overflow:document.documentElement.scrollWidth-innerWidth,
  scene:q('#authOverlay')?.classList.contains('auth-overlay--welcome-scene'),
  art:q('#authWelcomeFrame img')?.getAttribute('src')||'none',
  artAlt:q('#authWelcomeFrame img')?.alt,caption:q('#authWelcomeCaption')?.innerText,
  greeting:q('#authWelcomeGreeting')?.innerText,overlayVis:vis('#authOverlay'),
  user:q('#authUsername')?.value,passLen:q('#authPassword')?.value.length,
  err:q('#authError')?.innerText,userInv:q('#authUsername')?.getAttribute('aria-invalid'),
  passInv:q('#authPassword')?.getAttribute('aria-invalid'),
  totpVis:vis('#authTotpWrap'),totpInv:q('#authTotp')?.getAttribute('aria-invalid'),
  copy:q('#authCopyToken')?.innerText?.trim(),
  resetVis:vis('#authResetForm'),resetSubmitVis:vis('#authResetSubmit'),
  resetDisabled:[q('#authResetToken')?.disabled,q('#authResetPassword')?.disabled,q('#authResetConfirm')?.disabled],
  resetInv:[q('#authResetToken')?.getAttribute('aria-invalid'),q('#authResetPassword')?.getAttribute('aria-invalid')],
  resetOk:q('#authResetSuccess')?.innerText,resetOkVis:vis('#authResetSuccess'),
  popupVis:vis('#profilePopup'),popupRect:r('#profilePopup'),
  expanded:q('#profileSection')?.getAttribute('aria-expanded'),
  sidebarCls:q('#sidebar')?.className,
  sizes:Object.fromEntries(['newChatBtn','searchChats','profileSection'].map(
    id=>[id,r('#'+id)]))}}"""

def new_page(browser, burl, w, h, errors):
    ctx = browser.new_context(viewport={"width": w, "height": h},
                              has_touch=w < 500, is_mobile=w < 500,
                              service_workers="block")
    ctx.add_init_script(
        f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
    p = ctx.new_page(); p.set_default_timeout(20000)
    p.on("pageerror", lambda e: errors.append(str(e)))
    return ctx, p

def run(furl, burl):
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in [(1280, 900), (390, 844)]:
            ctx, p = new_page(browser, burl, w, h, errors)
            p.goto(furl, wait_until="domcontentloaded"); p.wait_for_timeout(1600)
            s = p.evaluate(STATE)
            check(f"{w} pure welcome: empty chalk scene + chalk Krishna default, Begin focused, overflow0",
                  s["stage"] == "welcome" and s["scene"]
                  and "welcome-krishna-chalk" in s["art"]
                  and "Namaste" in s["greeting"] and s["active"] == "authBegin"
                  and s["overflow"] == 0, str(s)[:200])
            check(f"{w} painting alt does not duplicate caption",
                  s["artAlt"] == "" and "Krishna" in s["caption"], str(s)[:160])
            seq = []
            for _ in range(4):
                p.keyboard.press("Tab"); p.wait_for_timeout(120)
                seq.append(p.evaluate("()=>document.activeElement.id"))
            check(f"{w} welcome Tab cycles language/Begin only",
                  set(seq) == {"authWelcomeLang", "authBegin"}, str(seq))
            p.locator("#authWelcomeLangLabel").click(); p.wait_for_timeout(300)
            s = p.evaluate(STATE)
            check(f"{w} language label click stays on welcome, focus select",
                  s["stage"] == "welcome" and s["active"] == "authWelcomeLang")
            ctx.close()

        # ---- 1280 register + sidebar law + profile popup resize/scroll ----
        ctx, p = new_page(browser, burl, 1280, 900, errors)
        p.goto(furl, wait_until="domcontentloaded"); p.wait_for_timeout(1600)
        p.locator("#authBegin").click(); p.wait_for_timeout(400)
        p.locator("#authUsername").fill("probe117c")
        p.locator("#authPassword").fill("Probe-Test-Password-123")
        p.locator("#authConfirmPassword").fill("Probe-Test-Password-123")
        p.locator("#authSubmit").click(); p.wait_for_timeout(3500)
        s = p.evaluate(STATE)
        check("1280 register succeeds, sidebar New/Search/profile >=40px overflow0",
              not s["overlayVis"] and s["overflow"] == 0
              and all(v[3] >= 40 for v in s["sizes"].values()), str(s["sizes"]))
        check("1280 profile name has no avatar-letter prefix",
              p.evaluate("""()=>document.querySelector('#profileAvatar')
                .getAttribute('aria-hidden')""") == "true")
        p.locator("#profileSection").focus(); p.keyboard.press("Space")
        p.wait_for_timeout(400); s = p.evaluate(STATE)
        check("1280 profile Space opens popup, first item focused",
              s["popupVis"] and s["expanded"] == "true"
              and s["active"] == "accountSettingsBtn", str(s)[:180])
        p.set_viewport_size({"width": 1100, "height": 800}); p.wait_for_timeout(600)
        s = p.evaluate(STATE)
        check("1280->1100 resize keeps popup open+expanded, focus kept, overflow0",
              s["popupVis"] and s["expanded"] == "true"
              and s["active"] == "accountSettingsBtn" and s["overflow"] == 0,
              str(s)[:220])
        p.evaluate("()=>window.dispatchEvent(new Event('scroll'))")
        p.wait_for_timeout(300); s = p.evaluate(STATE)
        check("scroll reposition keeps popup open", s["popupVis"]
              and s["expanded"] == "true")
        p.set_viewport_size({"width": 390, "height": 844}); p.wait_for_timeout(700)
        s = p.evaluate(STATE)
        check("crossing to phone closes popup truthfully, focus on menu, overflow0",
              not s["popupVis"] and s["expanded"] == "false"
              and s["active"] == "mobileSidebarToggle" and s["overflow"] == 0,
              str(s)[:220])
        p.set_viewport_size({"width": 1280, "height": 900}); p.wait_for_timeout(500)
        ctx.close()

        # ---- 390 login/forgot/reset twice in one visit ----
        ctx, p = new_page(browser, burl, 390, 844, errors)
        p.goto(furl, wait_until="domcontentloaded"); p.wait_for_timeout(1600)
        p.locator("#authBegin").click(); p.wait_for_timeout(400)
        p.locator("#authUsername").fill("probe117c")
        p.locator("#authPassword").fill("Wrong-Password-123")
        p.locator("#authForgotBtn").click(); p.wait_for_timeout(400)
        p.locator("#authForgotBack").click(); p.wait_for_timeout(400)
        s = p.evaluate(STATE)
        check("390 forgot Back focuses password (username already filled)",
              s["active"] == "authPassword" and s["user"] == "probe117c",
              str(s)[:180])
        for round_no, new_pw in [(1, "New-Probe-Password-456"),
                                 (2, "Final-Probe-Password-789")]:
            p.locator("#authForgotBtn").click(); p.wait_for_timeout(400)
            p.keyboard.press("Enter"); p.wait_for_timeout(1600)
            if round_no == 1:
                p.evaluate("""()=>{Object.defineProperty(navigator,'clipboard',
                  {value:{writeText:()=>Promise.reject(new Error('denied'))},
                   configurable:true});}""")
                p.locator("#authCopyToken").click(); p.wait_for_timeout(200)
                p.locator("#authCopyToken").click(); p.wait_for_timeout(2900)
                s = p.evaluate(STATE)
                check("390 copy double-click label restored to Copy code",
                      s["copy"] == "Copy code", str(s["copy"]))
            p.locator("#authContinueReset").click(); p.wait_for_timeout(400)
            s = p.evaluate(STATE)
            check(f"390 reset #{round_no} form armed: fields enabled, submit shown, focus password, no stale success",
                  s["resetVis"] and s["resetSubmitVis"]
                  and s["resetDisabled"] == [False, False, False]
                  and s["active"] == "authResetPassword"
                  and not s["resetOkVis"] and s["overflow"] == 0, str(s)[:240])
            p.locator("#authResetPassword").fill(new_pw)
            p.locator("#authResetConfirm").fill(new_pw)
            p.locator("#authResetSubmit").click(); p.wait_for_timeout(2000)
            s = p.evaluate(STATE)
            check(f"390 reset #{round_no} succeeds, focus Back",
                  "Password reset successfully" in s["resetOk"]
                  and s["active"] == "authResetBack", str(s)[:200])
            p.locator("#authResetBack").click(); p.wait_for_timeout(400)
            s = p.evaluate(STATE)
            check(f"390 back after reset #{round_no}: password cleared+focused, marks cleared",
                  s["passLen"] == 0 and s["active"] == "authPassword"
                  and s["resetInv"] == [None, None], str(s)[:200])
        p.locator("#authPassword").fill("Final-Probe-Password-789")
        p.locator("#authSubmit").click(); p.wait_for_timeout(3500)
        s = p.evaluate(STATE)
        check("390 login with second-reset password succeeds, overflow0",
              not s["overlayVis"] and s["overflow"] == 0, str(s)[:160])
        # phone drawer + profile
        p.locator("#mobileSidebarToggle").click(); p.wait_for_timeout(500)
        s = p.evaluate(STATE)
        check("390 drawer: New/Search/profile >=44px, close focused, overflow0",
              s["active"] == "sidebarDrawerClose" and s["overflow"] == 0
              and all(v[3] >= 44 for v in s["sizes"].values()), str(s["sizes"]))
        p.locator("#profileSection").click(); p.wait_for_timeout(400)
        p.keyboard.press("Escape"); p.wait_for_timeout(300); s = p.evaluate(STATE)
        check("390 Escape closes popup only, focus profile, drawer stays",
              not s["popupVis"] and s["expanded"] == "false"
              and s["active"] == "profileSection"
              and "mobile-open" in s["sidebarCls"], str(s)[:200])
        ctx.close()

        # ---- TOTP wrong code marks the code field (intercepted) ----
        ctx, p = new_page(browser, burl, 390, 844, errors)
        calls = {"n": 0}
        def totp_route(route):
            if "/auth/login" in route.request.url:
                calls["n"] += 1
                detail = "totp_required" if calls["n"] == 1 \
                    else "Invalid authentication code"
                route.fulfill(status=401, content_type="application/json",
                              body=json.dumps({"detail": detail}))
            else:
                route.continue_()
        p.route("**/api/**", totp_route)
        p.goto(furl, wait_until="domcontentloaded"); p.wait_for_timeout(1600)
        p.locator("#authBegin").click(); p.wait_for_timeout(400)
        p.locator("#authUsername").fill("probe117c")
        p.locator("#authPassword").fill("Final-Probe-Password-789")
        p.locator("#authSubmit").click(); p.wait_for_timeout(1400)
        p.locator("#authTotp").fill("000000")
        p.locator("#authSubmit").click(); p.wait_for_timeout(1400)
        s = p.evaluate(STATE)
        check("390 wrong code: only code field invalid+focused",
              s["totpVis"] and s["totpInv"] == "true"
              and s["userInv"] is None and s["passInv"] is None
              and s["active"] == "authTotp"
              and "Invalid authentication code" in s["err"], str(s)[:240])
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
