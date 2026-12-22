"""P51B126-H probe: application usability, measured end to end.

Real backend + Chromium, 1280x900 + 390x844. One journey per width:
welcome -> login (forgot round-trip) -> new chat -> send -> profile
-> Settings -> search Design / Backup / Export -> design theme ->
backup now -> export settings file -> export current chat.
Clicks, focus and target sizes measured at each step.
Defects measured at base 5ae14d9fd, fixed here:
- Settings search "Design" led with the obscure schema row "Design
  preview opens at" (ArrowDown landed on its select); the "Design
  your Sangam" section was suppressed because its own controls
  matched. A section named by the typed first word is the intent.
- The composer send-key hint lived only in the title attribute:
  invisible on touch, unannounced. It is now the aria-description.
- Phone: New chat inside the drawer left drawer + scrim covering
  the composer, so Send was untappable.
Run: TMPDIR=/tmp/s126h CB_SHOTS=/tmp/s126h ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b126_h_usability.py
"""
from __future__ import annotations
import gzip, json, re, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix8_uiux as base
from playwright.sync_api import sync_playwright

CHECKS = []
def check(name, ok, detail=""):
    CHECKS.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}", flush=True)

def vt(p, sel="body"):
    return p.evaluate(
        f"()=>{{const e=document.querySelector({json.dumps(sel)});"
        "return e?e.innerText.replace(/\\s+/g,' '):''}")

def box(p, sel):
    return p.evaluate(
        f"()=>{{const e=document.querySelector({json.dumps(sel)});"
        "if(!e)return null;const r=e.getBoundingClientRect();"
        "return[Math.round(r.width),Math.round(r.height)]}")

def focus(p):
    return p.evaluate("()=>{const e=document.activeElement;"
                      "return[e.tagName,e.id,(e.innerText||'').trim().slice(0,36)]}")

def overflow(p):
    return p.evaluate("()=>document.documentElement.scrollWidth-innerWidth")

def first_result(p):
    return p.evaluate(
        "()=>{const r=document.querySelector('#spList > div');"
        "const rows=[...document.querySelectorAll('#spList .sp-setting-row')]"
        ".filter(e=>e.checkVisibility());"
        "return rows.length?rows[0].innerText.replace(/\\s+/g,' ').slice(0,64):''}")

def settings_search(p, term):
    p.locator("#spSearchInput").fill(term); p.wait_for_timeout(1500)

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "u126h", "password": "Probe-Test-Password-123"})
    _, tok = base.api(burl, "/api/auth/login",
                      {"username": "u126h",
                       "password": "Probe-Test-Password-123"})
    token = tok.get("access_token") or tok.get("token")
    base.api(burl, "/api/chats",
             {"title": "Journey export zebra", "model": "mock::smoke-test"},
             token)
    Path("/tmp/s126h").mkdir(parents=True, exist_ok=True)
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in [(1280, 900), (390, 844)]:
            mob = w < 500
            floor = 44 if mob else 36
            ctx = browser.new_context(
                viewport={"width": w, "height": h}, has_touch=mob,
                is_mobile=mob, service_workers="block",
                accept_downloads=True)
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',"
                f"{json.dumps(burl + '/api')});")
            p = ctx.new_page(); p.set_default_timeout(25000)
            p.on("pageerror", lambda e: errors.append(str(e)))

            # Welcome: Begin focused, big targets, language Enter stays.
            t0 = time.time()
            p.goto(furl, wait_until="domcontentloaded")
            p.locator("#authBegin").wait_for(state="visible", timeout=20000)
            p.wait_for_timeout(800)
            check(f"{w} welcome: Begin focused, targets, overflow 0",
                  focus(p)[1] == "authBegin"
                  and box(p, "#authBegin")[1] >= 44
                  and box(p, "#authWelcomeLang")[1] >= 44
                  and overflow(p) == 0,
                  f"{time.time()-t0:.1f}s begin={box(p, '#authBegin')} "
                  f"lang={box(p, '#authWelcomeLang')}")
            p.locator("#authWelcomeLang").focus()
            p.keyboard.press("Enter"); p.wait_for_timeout(500)
            check(f"{w} welcome: Enter on language does not advance",
                  p.evaluate("()=>document.querySelector('#authForm')"
                             ".dataset.stage") == "welcome")
            p.locator("#authWelcomeHint").click(); p.wait_for_timeout(700)
            check(f"{w} welcome 1 click -> login, username focused",
                  focus(p)[1] == "authUsername"
                  and box(p, "#authSubmit")[1] >= 44
                  and box(p, "#authForgotBtn")[1] >= 44,
                  f"focus={focus(p)} submit={box(p, '#authSubmit')}")

            # Forgot round-trip keeps place.
            p.locator("#authForgotBtn").click(); p.wait_for_timeout(700)
            forgot_focus = focus(p)[1]
            p.locator("#authForgotBack").click(); p.wait_for_timeout(700)
            check(f"{w} forgot: focus in, back returns to username",
                  forgot_focus == "authForgotUsername"
                  and focus(p)[1] == "authUsername")

            # Login -> message box, send-key hint announced.
            p.locator("#authUsername").fill("u126h")
            p.locator("#authPassword").fill("Probe-Test-Password-123")
            p.locator("#authSubmit").click()
            for _ in range(20):
                p.wait_for_timeout(500)
                if focus(p)[1] == "messageInput": break
            hint = p.evaluate("()=>document.querySelector('#messageInput')"
                              ".getAttribute('aria-description')||''")
            want = ("Tap Send" if mob else "Enter to send")
            check(f"{w} login: focus message box, send hint announced",
                  focus(p)[1] == "messageInput" and want in hint
                  and overflow(p) == 0, f"hint={hint!r}")

            # New chat: 1 click desktop, 2 on phone (drawer + New chat).
            clicks = 0
            if mob:
                p.locator("#mobileSidebarToggle").click(); clicks += 1
                p.wait_for_timeout(700)
            check(f"{w} new-chat target >= {floor}",
                  box(p, "#newChatBtn")[1] >= floor,
                  f"{box(p, '#newChatBtn')}")
            p.locator("#newChatBtn").click(); clicks += 1
            p.wait_for_timeout(1200)
            check(f"{w} new chat in {clicks} click(s): welcome, focus kept, drawer closed",
                  p.locator("#welcomeScreen").is_visible()
                  and focus(p)[1] == "messageInput"
                  and not p.evaluate(
                      "()=>document.querySelector('#sidebarScrim')"
                      ".classList.contains('show')"))
            p.locator("#messageInput").fill("unsent draft zebra")
            p.keyboard.press("Control+k"); p.wait_for_timeout(900)
            check(f"{w} Ctrl+K new chat: draft never lost",
                  p.evaluate("()=>document.querySelector('#messageInput')"
                             ".value") == "unsent draft zebra")
            p.locator("#messageInput").fill("hello journey zebra")
            if mob:
                p.locator("#sendBtn").click()
            else:
                p.keyboard.press("Enter")
            for _ in range(30):
                p.wait_for_timeout(1000)
                if "Smoke test reply" in vt(p) \
                        and (box(p, "#sendBtn") or [0, 0])[1] >= floor:
                    break
            check(f"{w} send: reply shown, draft cleared, focus kept",
                  "Smoke test reply" in vt(p)
                  and p.evaluate("()=>document.querySelector('#messageInput')"
                                 ".value") == ""
                  and focus(p)[1] == "messageInput"
                  and box(p, "#sendBtn")[1] >= floor,
                  f"send={box(p, '#sendBtn')} focus={focus(p)}")

            # Profile menu: 2 clicks to Settings, Escape returns focus.
            if mob:
                p.locator("#mobileSidebarToggle").click(); p.wait_for_timeout(700)
            p.locator("#profileSection").click(); p.wait_for_timeout(800)
            check(f"{w} profile menu: focus inside, Settings target",
                  focus(p)[0] == "BUTTON"
                  and box(p, "#preferencesBtn")[1] >= floor,
                  f"focus={focus(p)}")
            p.keyboard.press("Escape"); p.wait_for_timeout(600)
            check(f"{w} profile Escape: focus back on profile",
                  focus(p)[1] == "profileSection", f"focus={focus(p)}")
            if mob and p.locator("#sidebarDrawerClose").is_visible():
                p.locator("#sidebarDrawerClose").click(); p.wait_for_timeout(500)

            # Settings via palette; search Design leads with the place.
            p.keyboard.press("Control+p"); p.wait_for_timeout(800)
            p.locator("#paletteInput").fill("Settings"); p.wait_for_timeout(600)
            p.keyboard.press("Enter"); p.wait_for_timeout(2800)
            check(f"{w} settings: heading focused, overflow 0",
                  focus(p)[2] == "Settings" and overflow(p) == 0,
                  f"focus={focus(p)}")
            settings_search(p, "Design")
            first = first_result(p)
            p.locator("#spSearchInput").focus()
            p.keyboard.press("ArrowDown"); p.wait_for_timeout(600)
            check(f"{w} search Design: Design your Sangam first, ArrowDown lands there",
                  first.startswith("Design your Sangam")
                  and focus(p)[2] == "Design your Sangam",
                  f"first={first!r} focus={focus(p)}")
            p.keyboard.press("Enter"); p.wait_for_timeout(2500)
            check(f"{w} design place: ready looks, Paper pressed, back link",
                  "Design your Sangam" in vt(p)
                  and "Back to search results" in vt(p)
                  and overflow(p) == 0, f"focus={focus(p)}")
            ink = p.evaluate(
                "()=>{const el=[...document.querySelectorAll('button')]"
                ".find(e=>e.checkVisibility()&&e.innerText.trim()==='Ink');"
                "if(!el)return false;el.scrollIntoView();el.click();"
                "return true}")
            p.wait_for_timeout(1200)
            pressed = p.evaluate(
                "()=>[...document.querySelectorAll('button')]"
                ".filter(e=>e.checkVisibility()&&"
                "['Paper','Ink'].includes(e.innerText.trim()))"
                ".map(e=>[e.innerText.trim(),e.getAttribute('aria-pressed')])")
            check(f"{w} design Ink: pressed truth, focus not lost",
                  ink and ["Ink", "true"] in pressed
                  and focus(p)[0] != "BODY", f"pressed={pressed}")
            p.evaluate(
                "()=>{const el=[...document.querySelectorAll('button')]"
                ".find(e=>e.checkVisibility()&&e.innerText.trim()==='Paper');"
                "el&&el.click()}")
            p.wait_for_timeout(1000)

            # Backup: search leads with Back up now, real backup runs.
            settings_search(p, "Backup")
            first = first_result(p)
            check(f"{w} search Backup: Back up now first",
                  first.startswith("Back up now"), f"first={first!r}")
            p.evaluate(
                "()=>{const b=[...document.querySelectorAll("
                "'#spList .sp-setting-row button')]"
                ".find(e=>e.checkVisibility()&&"
                "e.innerText.trim()==='Back up now');b&&b.click()}")
            p.wait_for_timeout(2500)
            check(f"{w} backup place: Back up now button, focus kept",
                  p.locator("[data-backup-run]").count() > 0
                  and focus(p)[0] != "BODY", f"focus={focus(p)}")
            run_btn = p.locator("[data-backup-run]").first
            run_btn.scroll_into_view_if_needed(); run_btn.click()
            done = False
            for _ in range(30):
                p.wait_for_timeout(1000)
                if "Backup complete" in vt(p, "[data-backups-status]"):
                    done = True; break
            check(f"{w} Back up now: complete + restore verified",
                  done and "restore verified" in vt(p, "[data-backups-status]"),
                  vt(p, "[data-backups-status]")[:140])

            # Export: search leads with Export settings, file downloads.
            settings_search(p, "Export")
            first = first_result(p)
            check(f"{w} search Export: Export settings first",
                  first.startswith("Export settings"), f"first={first!r}")
            with p.expect_download(timeout=15000) as dl:
                p.locator("#spExport").click()
            check(f"{w} export settings: named file, focus kept",
                  dl.value.suggested_filename == "sangam-settings.json"
                  and focus(p)[1] == "spExport",
                  dl.value.suggested_filename)

            # Export current chat from the palette.
            if mob:
                p.locator("#mobileSidebarToggle").click(); p.wait_for_timeout(700)
                p.locator("#searchChats").fill("Journey export zebra")
                p.wait_for_timeout(2000)
                p.locator(".chat-item", has_text="Journey export zebra"
                          ).first.click(); p.wait_for_timeout(1800)
            else:
                p.locator("#searchChats").fill("Journey export zebra")
                p.wait_for_timeout(2000)
                p.locator(".chat-item", has_text="Journey export zebra"
                          ).first.click(); p.wait_for_timeout(1800)
            p.keyboard.press("Control+p"); p.wait_for_timeout(800)
            p.locator("#paletteInput").fill("Export current chat")
            p.wait_for_timeout(700); p.keyboard.press("Enter")
            p.wait_for_timeout(1200)
            check(f"{w} export chat dialog: Markdown focused",
                  "Choose a format" in vt(p, "dialog")
                  and focus(p)[2] == "Markdown", f"focus={focus(p)}")
            with p.expect_download(timeout=15000) as dl:
                p.locator("[data-format=markdown]").click()
            saved = f"/tmp/s126h/export-{w}.md"; dl.value.save_as(saved)
            p.wait_for_timeout(900)
            check(f"{w} export chat: title filename, content, focus kept",
                  dl.value.suggested_filename == "Journey-export-zebra.md"
                  and "# Journey export zebra" in Path(saved).read_text()
                  and focus(p)[0] != "BODY",
                  f"file={dl.value.suggested_filename} focus={focus(p)}")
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
