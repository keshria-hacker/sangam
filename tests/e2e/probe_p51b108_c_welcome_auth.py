"""P51B108-C probe: welcome/auth perfect existing only.

Audit at base d3372a47f (1280x900 + 390x844, real backend +
Chromium; variants returning/greeting-off/motif/oil/shloka-off,
Urdu RTL, short heights 390x500/844x390/320x568). Clean at base:
pure welcome (chalk Krishna, Namaste/shloka, language, Begin, no
fields, Begin focused), click/Enter to sign-in, targets >=44,
overflow 0, forgot/reset Enter, token focus, reset success focus,
username spaces trimmed, RTL dir/lang.

Measured defects at base, fixed here:
- Forgot password blanked the username just typed on sign-in.
- After a code was issued the username stayed editable and Enter
  re-clicked the hidden submit: a new code silently replaced the
  saved one and burned the 3-per-hour forgot limit.
- Token buttons squeezed at 390px (Continue 95x108px once the copy
  label grew); copy fallback said "press Ctrl+C" on a phone.
- After a successful reset, Back to sign-in kept the old wrong
  password in the field (typing the new one appended and failed).
- A weak-password error marked the fine username aria-invalid too.
- Unknown-user forgot message was bureaucratic ("a password reset
  token would be issued").
- Shloka off left an empty reserved 7.5rem block under the art;
  greeting off still downloaded the painting into a hidden stage.
- On a short screen the focused Begin sat below the fold
  (preventScroll), invisible to a keyboard user.

Run: TMPDIR=/tmp/s108c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b108_c_welcome_auth.py
(/dev/shm was 100% full from other lanes at audit time.)
"""
from __future__ import annotations
import gzip, json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
from playwright.sync_api import sync_playwright

CHECKS = []
def check(name, ok, detail=""):
    CHECKS.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}", flush=True)

STATE = """()=>{const q=s=>document.querySelector(s);
 const vis=s=>{const e=q(s);return !!(e&&e.checkVisibility({checkVisibilityCSS:true,checkOpacity:true}))};
 const rect=s=>{const e=q(s);if(!e)return null;const r=e.getBoundingClientRect();
  return [Math.round(r.x),Math.round(r.y),Math.round(r.width),Math.round(r.height),Math.round(r.bottom)]};
 const txt=s=>(q(s)?.innerText||'').trim().replace(/\\s+/g,' ').slice(0,300);
 return {stage:q('#authForm')?.dataset.stage,mode:q('#authForm')?.dataset.mode,
  overflow:document.documentElement.scrollWidth-innerWidth,
  active:document.activeElement?.id||document.activeElement?.tagName,
  greeting:txt('#authWelcomeGreeting'),begin:txt('#authBegin'),beginRect:rect('#authBegin'),
  art:q('#authWelcomeFrame img')?.getAttribute('src')||(q('#authWelcomeFrame svg')?'svg':'none'),
  shlokaVis:vis('#authWelcomeShloka'),shlokaH:rect('#authWelcomeShloka')?.[3],
  cardH:rect('#authForm')?.[3],dir:document.documentElement.dir,
  user:q('#authUsername')?.value,passLen:q('#authPassword')?.value.length,
  userInv:q('#authUsername')?.getAttribute('aria-invalid'),
  passInv:q('#authPassword')?.getAttribute('aria-invalid'),
  err:txt('#authError'),errVis:vis('#authError'),
  forgotUser:q('#authForgotUsername')?.value,
  forgotUserDisabled:q('#authForgotUsername')?.disabled,
  forgotErr:txt('#authForgotError'),forgotErrVis:vis('#authForgotError'),
  tokenLen:(q('#authTokenText')?.innerText||'').length,
  tokenVis:vis('#authTokenBox'),copyTxt:txt('#authCopyToken'),
  copyRect:rect('#authCopyToken'),contRect:rect('#authContinueReset'),
  resetOk:txt('#authResetSuccess'),totpVis:vis('#authTotpWrap'),
  overlayVis:vis('#authOverlay')}}"""

def new_page(browser, burl, w, h, errors, init="", requests=None):
    ctx = browser.new_context(viewport={"width": w, "height": h},
                              has_touch=w < 500, is_mobile=w < 500,
                              service_workers="block")
    ctx.add_init_script(
        f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});" + init)
    p = ctx.new_page(); p.set_default_timeout(20000)
    p.on("pageerror", lambda e: errors.append(str(e)))
    if requests is not None:
        p.on("request", lambda r: requests.append(r.url))
    return ctx, p

def run(furl, burl):
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])

        # ---- 1280 register: weak password marks only password ----
        ctx, p = new_page(browser, burl, 1280, 900, errors)
        p.goto(furl, wait_until="domcontentloaded"); p.wait_for_timeout(1600)
        s = p.evaluate(STATE)
        check("1280 pure welcome chalk/Namaste/Begin focused overflow0",
              s["stage"] == "welcome" and "welcome-krishna-chalk" in s["art"]
              and "Namaste" in s["greeting"] and s["active"] == "authBegin"
              and s["overflow"] == 0, str(s)[:220])
        p.locator("#authWelcomeLang").select_option("ur"); p.wait_for_timeout(1200)
        s = p.evaluate(STATE)
        check("1280 Urdu RTL, greeting beside Namaste, overflow0",
              s["dir"] == "rtl" and "السلام علیکم" in s["greeting"]
              and s["overflow"] == 0, str(s)[:200])
        p.locator("#authWelcomeLang").select_option("en"); p.wait_for_timeout(600)
        p.locator("#authBegin").click(); p.wait_for_timeout(500)
        p.locator("#authUsername").fill("probe108c")
        p.locator("#authPassword").fill("alllowercase1")
        p.locator("#authConfirmPassword").fill("alllowercase1")
        p.locator("#authSubmit").click(); p.wait_for_timeout(1500)
        s = p.evaluate(STATE)
        check("1280 weak password: only password aria-invalid, focus password",
              s["errVis"] and "uppercase" in s["err"] and s["passInv"] == "true"
              and s["userInv"] is None and s["active"] == "authPassword",
              str(s)[:240])
        p.locator("#authPassword").fill("Probe-Test-Password-123")
        p.locator("#authConfirmPassword").fill("Probe-Test-Password-123")
        p.locator("#authSubmit").click(); p.wait_for_timeout(3500)
        s = p.evaluate(STATE)
        check("1280 register succeeds, overlay gone",
              not s["overlayVis"], str(s)[:160])
        ctx.close()

        # ---- 390 login wrong -> forgot carries user -> reset -> login ----
        forgot_calls = []
        ctx, p = new_page(browser, burl, 390, 844, errors, requests=forgot_calls)
        p.goto(furl, wait_until="domcontentloaded"); p.wait_for_timeout(1600)
        p.locator("#authBegin").click(); p.wait_for_timeout(500)
        p.locator("#authUsername").fill("probe108c")
        p.locator("#authPassword").fill("Wrong-Password-123")
        p.locator("#authSubmit").click(); p.wait_for_timeout(1600)
        s = p.evaluate(STATE)
        check("390 wrong password: both fields invalid (message names both)",
              s["errVis"] and "Invalid username or password" in s["err"]
              and s["userInv"] == "true" and s["passInv"] == "true", str(s)[:220])
        p.locator("#authForgotBtn").click(); p.wait_for_timeout(500)
        s = p.evaluate(STATE)
        check("390 forgot carries typed username, focused, overflow0",
              s["forgotUser"] == "probe108c" and s["active"] == "authForgotUsername"
              and s["overflow"] == 0, str(s)[:200])
        p.locator("#authForgotUsername").fill("nosuchuser108")
        p.locator("#authForgotSubmit").click(); p.wait_for_timeout(1400)
        s = p.evaluate(STATE)
        check("390 unknown user: plain no-code message",
              s["forgotErrVis"] and "No reset code was made" in s["forgotErr"]
              and "would be issued" not in s["forgotErr"], str(s)[:220])
        p.locator("#authForgotBack").click(); p.wait_for_timeout(500)
        p.locator("#authForgotBtn").click(); p.wait_for_timeout(500)
        s = p.evaluate(STATE)
        check("390 forgot again: username carried again, stale error cleared",
              s["forgotUser"] == "probe108c" and not s["forgotErrVis"], str(s)[:200])
        p.keyboard.press("Enter"); p.wait_for_timeout(1600)
        s = p.evaluate(STATE)
        token_before = p.evaluate("()=>document.querySelector('#authTokenText').innerText")
        check("390 Enter issues code, username locked, Continue focused",
              s["tokenVis"] and s["tokenLen"] > 20 and s["forgotUserDisabled"]
              and s["active"] == "authContinueReset" and not s["forgotErrVis"],
              str(s)[:240])
        # Enter on the locked field must not mint a second code.
        p.evaluate("""()=>{const e=document.querySelector('#authForgotUsername');
          e.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}));}""")
        p.wait_for_timeout(900)
        token_after = p.evaluate("()=>document.querySelector('#authTokenText').innerText")
        n_forgot = sum(1 for u in forgot_calls if "forgot-password" in u)
        check("390 Enter after code: same code, no extra forgot call (2 total)",
              token_after == token_before and n_forgot == 2,
              f"calls={n_forgot}")
        # Copy fallback on coarse pointer + button geometry.
        p.evaluate("""()=>{Object.defineProperty(navigator,'clipboard',
          {value:{writeText:()=>Promise.reject(new Error('denied'))},configurable:true});}""")
        p.locator("#authCopyToken").click(); p.wait_for_timeout(700)
        s = p.evaluate(STATE)
        check("390 copy fallback says long-press, buttons not squeezed",
              "long-press" in s["copyTxt"] and s["copyRect"][3] <= 56
              and s["contRect"][3] <= 56 and s["contRect"][2] >= 200
              and s["overflow"] == 0, str(s)[:260])
        p.locator("#authContinueReset").click(); p.wait_for_timeout(500)
        p.locator("#authResetPassword").fill("New-Probe-Password-456")
        p.locator("#authResetConfirm").fill("Mismatch-Password-456")
        p.locator("#authResetSubmit").click(); p.wait_for_timeout(700)
        s = p.evaluate(STATE)
        check("390 reset mismatch plain error", "do not match" in
              p.evaluate("()=>document.querySelector('#authResetError').innerText"),
              str(s)[:160])
        p.locator("#authResetConfirm").fill("New-Probe-Password-456")
        p.keyboard.press("Enter"); p.wait_for_timeout(2000)
        s = p.evaluate(STATE)
        check("390 reset success plain, focus Back",
              "Password reset successfully" in s["resetOk"]
              and s["active"] == "authResetBack", str(s)[:220])
        p.locator("#authResetBack").click(); p.wait_for_timeout(600)
        s = p.evaluate(STATE)
        check("390 back to sign-in: old password cleared, username kept, focus password",
              s["passLen"] == 0 and s["user"] == "probe108c"
              and s["active"] == "authPassword", str(s)[:220])
        p.locator("#authPassword").fill("New-Probe-Password-456")
        p.locator("#authSubmit").click(); p.wait_for_timeout(3500)
        s = p.evaluate(STATE)
        check("390 login with new password succeeds", not s["overlayVis"],
              str(s)[:160])
        ctx.close()

        # ---- TOTP step appears plainly (intercepted) ----
        ctx, p = new_page(browser, burl, 390, 844, errors)
        def totp_route(route):
            if "/auth/login" in route.request.url:
                route.fulfill(status=401, content_type="application/json",
                              body=json.dumps({"detail": "totp_required"}))
            else:
                route.continue_()
        p.route("**/api/**", totp_route)
        p.goto(furl, wait_until="domcontentloaded"); p.wait_for_timeout(1600)
        p.locator("#authBegin").click(); p.wait_for_timeout(500)
        p.locator("#authUsername").fill("probe108c")
        p.locator("#authPassword").fill("New-Probe-Password-456")
        p.locator("#authSubmit").click(); p.wait_for_timeout(1400)
        s = p.evaluate(STATE)
        check("390 TOTP required: code field shown+focused, plain words",
              s["totpVis"] and s["active"] == "authTotp"
              and "6-digit code" in s["err"], str(s)[:220])
        ctx.close()

        # ---- Variants both widths ----
        for label, init, want in [
            ("shloka-off", "localStorage.setItem('sangam:welcome-shloka','off');", "shloka"),
            ("greeting-off", "localStorage.setItem('sangam:welcome-greeting','off');", "plain"),
            ("returning", "localStorage.setItem('sangam:welcome-known-user','1');", "returning"),
            ("motif", "localStorage.setItem('sangam:welcome-art','motif');", "motif"),
        ]:
            for w, h in [(1280, 900), (390, 844)]:
                reqs = []
                ctx, p = new_page(browser, burl, w, h, errors, init, reqs)
                p.goto(furl, wait_until="domcontentloaded"); p.wait_for_timeout(1500)
                s = p.evaluate(STATE)
                art_reqs = [u.rsplit("/",1)[-1] for u in reqs if "welcome-krishna" in u]
                if want == "shloka":
                    ok = not s["shlokaVis"] and (s["shlokaH"] or 0) == 0
                elif want == "plain":
                    ok = s["stage"] == "auth" and not art_reqs and s["art"] == "none"
                elif want == "returning":
                    ok = s["stage"] == "welcome" and not s["shlokaVis"]
                else:
                    ok = s["art"] == "svg" and s["shlokaVis"]
                check(f"{w} {label} clean overflow0", ok and s["overflow"] == 0,
                      str(s)[:200] + f" painting_reqs={art_reqs}")
                ctx.close()

        # ---- Short screen: focused Begin must be visible ----
        ctx, p = new_page(browser, burl, 390, 500, errors)
        p.goto(furl, wait_until="domcontentloaded"); p.wait_for_timeout(1600)
        s = p.evaluate(STATE)
        check("390x500 Begin focused and inside viewport",
              s["active"] == "authBegin" and s["beginRect"][4] <= 500
              and s["beginRect"][1] >= 0 and s["overflow"] == 0, str(s)[:240])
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
