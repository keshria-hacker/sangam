"""P51B120-H probe: application usability, first-time customer, measured.

Base d797f086e audit (real backend + Chromium, 1280x900 + 390x844).
Measured clean at base: welcome Begin focused, 1 click to Create
account, username focused; password-mismatch plain + focus on confirm;
register lands in message box; sidebar New chat + Search + profile;
desktop Enter sends; draft survives reload; Tab focus 2px solid;
More menu Escape closes and returns focus; phone main controls 44px;
Settings = profile(1) -> Settings(2), search finds Models/Design.
Defects measured at base, fixed here:
- Wrong password said "Invalid username or password" (jargon, no
  full stop) and focused the already-visible username.
- Phone message-box hint said "Shift+Enter to send" — a phone
  keyboard cannot do that; now "Tap Send to send your message."
- Settings category "Providers & routing" hid Models from browsing
  (search worked); now "Models & providers" (English label; the
  translated packs still carry the old wording — recorded honestly).
No live model/keys: the harness Mock model answers; journeys that
need a real model are not claimed.
Run: TMPDIR=/tmp/s120h ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b120_h_usability.py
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

def new_page(browser, burl, w, h, errors):
    ctx = browser.new_context(viewport={"width": w, "height": h},
                              has_touch=w < 500, is_mobile=w < 500,
                              service_workers="block")
    ctx.add_init_script(
        f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
    p = ctx.new_page(); p.set_default_timeout(20000)
    p.on("pageerror", lambda e: errors.append(str(e)))
    return ctx, p

def settings_search(p, term):
    si = p.locator("#spSearchInput"); si.click(); si.fill(term)
    p.wait_for_timeout(1200)
    return p.evaluate("""()=>[...document.querySelectorAll('button')]
      .filter(e=>e.checkVisibility()).map(e=>e.innerText.trim().split('\\n')[0])""")

def run(furl, burl):
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        # ---------- 1280 first-time customer ----------
        ctx, p = new_page(browser, burl, 1280, 900, errors)
        p.goto(furl, wait_until="domcontentloaded"); p.wait_for_timeout(1500)
        check("1280 welcome: Begin focused, plain hint (0 clicks)",
              p.evaluate("()=>document.activeElement.id") == "authBegin"
              and "press Enter" in p.evaluate(
                  "()=>document.querySelector('#authWelcomeHint').innerText"))
        p.locator("#authBegin").click(); p.wait_for_timeout(400)  # click 1
        check("1280 1 click -> Create account, username focused",
              "Create your Sangam account" in p.evaluate(
                  "()=>document.querySelector('#authTitle').innerText")
              and p.evaluate("()=>document.activeElement.id") == "authUsername")
        p.locator("#authUsername").fill("u120h")
        p.locator("#authPassword").fill("Probe-Test-Password-123")
        p.locator("#authConfirmPassword").fill("Different-Password-456")
        p.locator("#authSubmit").click(); p.wait_for_timeout(1200)
        check("1280 mismatch: plain words, focus confirm, username kept",
              p.evaluate("()=>document.querySelector('#authError').innerText")
              == "Passwords do not match."
              and p.evaluate("()=>document.activeElement.id") == "authConfirmPassword"
              and p.evaluate("()=>document.querySelector('#authUsername').value") == "u120h")
        p.locator("#authConfirmPassword").fill("Probe-Test-Password-123")
        p.locator("#authSubmit").click(); p.wait_for_timeout(3500)
        check("1280 register lands in message box, overflow 0",
              not p.evaluate("()=>document.querySelector('#authOverlay').checkVisibility()")
              and p.evaluate("()=>document.activeElement.id") == "messageInput"
              and p.evaluate("()=>document.documentElement.scrollWidth-innerWidth") == 0)
        side = p.evaluate("""()=>[...document.querySelectorAll('#sidebar button,#sidebar input')]
          .filter(e=>e.checkVisibility()).map(e=>e.id)""")
        check("1280 sidebar law: New chat + Search + profile present",
              all(i in side for i in ("newChatBtn", "searchChats", "profileSection")),
              str(side))
        comp = p.evaluate("""()=>Object.fromEntries(['messageInput','sendBtn','micBtn','composerMoreBtn']
          .map(id=>{const e=document.getElementById(id);return[id,
          {label:e.getAttribute('aria-label'),title:e.title}]}))""")
        check("1280 composer labels plain: Message/Send/Dictate/More, Enter hint true",
              comp["messageInput"]["label"].startswith("Message Sangam")
              and "Enter to send" in comp["messageInput"]["title"]
              and comp["micBtn"]["label"] == "Dictate message"
              and comp["composerMoreBtn"]["label"] == "More message options",
              str(comp)[:200])
        p.locator("#messageInput").fill("hello usability")
        p.keyboard.press("Enter"); p.wait_for_timeout(2500)
        check("1280 Enter sends (Mock model), box cleared",
              p.evaluate("()=>document.querySelector('#messageInput').value") == ""
              and "hello usability" in p.evaluate(
                  "()=>document.querySelector('#chatScroll').innerText"))
        p.locator("#messageInput").fill("draft keep me"); p.wait_for_timeout(800)
        p.reload(wait_until="domcontentloaded"); p.wait_for_timeout(2500)
        check("1280 draft kept after reload",
              p.evaluate("()=>document.querySelector('#messageInput').value")
              == "draft keep me")
        p.evaluate("()=>document.activeElement?.blur()")
        outlines = []
        for _ in range(8):
            p.keyboard.press("Tab"); p.wait_for_timeout(90)
            outlines.append(p.evaluate("""()=>{const e=document.activeElement;
              return e.id+'|'+getComputedStyle(e).outlineStyle}"""))
        check("1280 Tab focus visible (solid outline) on controls",
              sum("|solid" in o for o in outlines) >= 6, str(outlines))
        p.locator("#composerMoreBtn").click(); p.wait_for_timeout(500)
        more = p.evaluate("""()=>[...document.querySelectorAll('#composerMore button')]
          .filter(e=>e.checkVisibility()).map(e=>e.innerText.trim().split('\\n')[0])""")
        check("1280 More (1 click) shows Voice conversation plainly",
              "Voice conversation" in more, str(more))
        p.keyboard.press("Escape"); p.wait_for_timeout(400)
        check("1280 Escape closes More, focus back on More button",
              p.evaluate("()=>document.querySelector('#composerMore').hidden")
              and p.evaluate("()=>document.activeElement.id") == "composerMoreBtn")
        # Settings findability: profile(1) -> Settings(2) -> category/search
        p.locator("#profileSection").click(); p.wait_for_timeout(500)
        p.locator("#preferencesBtn").click(); p.wait_for_timeout(1500)
        cats = p.evaluate("""()=>[...document.querySelectorAll('button')]
          .filter(e=>e.checkVisibility()).map(e=>e.innerText.trim().split('\\n')[0])""")
        check("1280 Settings in 2 clicks; Models & providers + Appearance browsable",
              "Models & providers" in cats and "Appearance" in cats
              and "Providers & routing" not in cats, str(cats[:16]))
        for term, want in [("Backup", "Back up"), ("Design", "Design"),
                           ("Models", "model")]:
            res = settings_search(p, term)
            check(f"1280 Settings search '{term}' finds {want}",
                  any(want.lower() in r.lower() for r in res), str(res[:14]))
        ctx.close()

        # ---------- 390 phone, returning user, wrong password ----------
        ctx, p = new_page(browser, burl, 390, 844, errors)
        p.goto(furl, wait_until="domcontentloaded"); p.wait_for_timeout(1500)
        p.locator("#authBegin").click(); p.wait_for_timeout(400)
        p.locator("#authUsername").fill("u120h")
        p.locator("#authPassword").fill("Wrong-Password-999")
        p.locator("#authSubmit").click(); p.wait_for_timeout(1800)
        check("390 wrong password: plain words, focus password, username kept",
              p.evaluate("()=>document.querySelector('#authError').innerText")
              == "That username or password is not right. Check both and try again."
              and p.evaluate("()=>document.activeElement.id") == "authPassword"
              and p.evaluate("()=>document.querySelector('#authUsername').value") == "u120h",
              p.evaluate("()=>document.querySelector('#authError').innerText"))
        p.locator("#authPassword").fill("Probe-Test-Password-123")
        p.locator("#authSubmit").click(); p.wait_for_timeout(3500)
        check("390 sign-in lands in app, overflow 0",
              not p.evaluate("()=>document.querySelector('#authOverlay').checkVisibility()")
              and p.evaluate("()=>document.documentElement.scrollWidth-innerWidth") == 0)
        sizes = p.evaluate("""()=>Object.fromEntries(['messageInput','sendBtn','micBtn','attachBtn','composerMoreBtn','mobileSidebarToggle']
          .map(id=>{const e=document.getElementById(id);const r=e.getBoundingClientRect();
          return[id,[Math.round(r.width),Math.round(r.height),e.checkVisibility()]]}))""")
        check("390 tap targets >=40px on main controls",
              all(v[0] >= 40 and v[1] >= 40 for v in sizes.values() if v[2]),
              str(sizes))
        check("390 message hint is doable on a phone (Tap Send, no Shift+Enter)",
              p.evaluate("()=>document.querySelector('#messageInput').title")
              == "Enter makes a new line. Tap Send to send your message.",
              p.evaluate("()=>document.querySelector('#messageInput').title"))
        p.locator("#messageInput").click()
        p.locator("#messageInput").fill("phone hello")
        p.keyboard.press("Enter"); p.wait_for_timeout(600)
        check("390 Enter makes a new line, does not send by surprise",
              "phone hello" in p.evaluate(
                  "()=>document.querySelector('#messageInput').value"))
        p.locator("#sendBtn").click(); p.wait_for_timeout(2500)
        check("390 Send button sends (Mock model)",
              p.evaluate("()=>document.querySelector('#messageInput').value").strip() == ""
              and "phone hello" in p.evaluate(
                  "()=>document.querySelector('#chatScroll').innerText"))
        p.locator("#mobileSidebarToggle").click(); p.wait_for_timeout(600)
        side = p.evaluate("""()=>[...document.querySelectorAll('#sidebar button,#sidebar input')]
          .filter(e=>e.checkVisibility()).map(e=>e.id)""")
        check("390 drawer: New chat + Search + profile",
              all(i in side for i in ("newChatBtn", "searchChats", "profileSection")),
              str(side))
        p.locator("#profileSection").click(); p.wait_for_timeout(500)
        p.locator("#preferencesBtn").click(); p.wait_for_timeout(1500)
        res = settings_search(p, "Backup")
        check("390 Settings search 'Backup' finds Back up now (2 clicks + type)",
              any("back up" in r.lower() for r in res), str(res[:14]))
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
