"""P51B124-H probe: usability round 3 (retry of blocked 123-H), measured.

Real backend + Chromium, 1280x900 + 390x844. Journeys: first-run
no-model setup (local-model path, Check Ollama, download landing,
skip banner, send with no model), add a local model (Settings search
-> Models for this computer -> Pull with no name), attach file +
unsupported file, dictation states (listening/hearing/stop keeps
words, permission refused), export current chat (real download),
backup now + verify restore, notifications open/Escape.
No-model is route-shaped (providers/models empty) because the harness
always serves a Mock model; Ollama here is real but has no models, so
no download/pull success is claimed. Dictation uses a fake
SpeechRecognition (no microphone in headless); words/focus/states are
the product's own.
Defects measured at base 55aff7c1b, fixed here:
- Setup step 2 left keyboard focus on <body>; its words named
  Settings sections that no longer exist ("Model Fit", "Doctor").
- Export dialog close dropped focus to <body>; the downloaded file
  was named sangam-chat-<id> although the server sends the chat
  title, and an error reply would download as a "successful" file.
- Notifications opened from Ctrl+P never moved focus into the panel.
Run: TMPDIR=/tmp/s124h CB_SHOTS=/tmp/s124h ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b124_h_usability.py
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

FAKE_MIC = r"""
window.__rec = null;
class FakeRec { constructor() { window.__rec = this; }
  start() { setTimeout(() => this.onstart && this.onstart(), 10); }
  stop() { setTimeout(() => this.onend && this.onend(), 10); }
  abort() { setTimeout(() => this.onend && this.onend(), 10); } }
window.SpeechRecognition = FakeRec; window.webkitSpeechRecognition = FakeRec;
Object.defineProperty(navigator, 'mediaDevices', {configurable: true, value: {
  getUserMedia: async () => ({getTracks: () => [{stop() {}, enabled: true}]})}});
window.__hear = (text, final) => { const r = [{transcript: text}];
  r.isFinal = final; window.__rec.onresult({resultIndex: 0, results: [r]}); };
"""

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
                      "return[e.tagName,e.id,(e.innerText||'').trim().slice(0,30)]}")

def overflow(p):
    return p.evaluate("()=>document.documentElement.scrollWidth-innerWidth")

def no_model_ctx(browser, w, h, burl):
    mob = w < 500
    ctx = browser.new_context(viewport={"width": w, "height": h},
                              has_touch=mob, is_mobile=mob,
                              service_workers="block")
    ctx.add_init_script(
        f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
    ctx.route("**/api/providers", lambda r: r.fulfill(
        status=200, content_type="application/json", body="[]"))
    ctx.route("**/api/models", lambda r: r.fulfill(
        status=200, content_type="application/json", body='{"models":[]}'))
    return ctx

def settings_search_click(p, words):
    p.keyboard.press("Control+p"); p.wait_for_timeout(900)
    p.locator("#paletteInput").fill("Settings"); p.wait_for_timeout(700)
    p.keyboard.press("Enter"); p.wait_for_timeout(3000)
    p.locator("#spSearchInput").fill(words); p.wait_for_timeout(1600)
    clicked = p.evaluate(
        """(words) => { const els = [...document.querySelectorAll(
             'button, a, [role=button]')].filter(e => e.checkVisibility()
             && e.innerText.includes(words)
             && !e.closest('#sidebar'));
           const el = els.sort((a, b) =>
             a.innerText.length - b.innerText.length)[0];
           if (!el) return ''; el.scrollIntoView(); el.click();
           return el.innerText.replace(/\\s+/g, ' ').slice(0, 80); }""", words)
    p.wait_for_timeout(3000)
    return clicked

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "u124h", "password": "Probe-Test-Password-123"})
    _, tok = base.api(burl, "/api/auth/login",
                      {"username": "u124h",
                       "password": "Probe-Test-Password-123"})
    token = tok.get("access_token")
    base.api(burl, "/api/chats",
             {"title": "Export me zebra", "model": "mock::smoke-test"}, token)
    Path("/tmp/s124h").mkdir(parents=True, exist_ok=True)
    Path("/tmp/s124h/note.txt").write_text("hello attachment zebra\n" * 3)
    Path("/tmp/s124h/evil.exe").write_bytes(b"MZ" + b"\0" * 100)
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in [(1280, 900), (390, 844)]:
            mob = w < 500
            floor = 44 if mob else 36

            # First run, no model: one plain choice, local path.
            ctx = no_model_ctx(browser, w, h, burl)
            p = ctx.new_page(); p.set_default_timeout(25000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            t0 = time.time()
            base.login_ui(p, furl, "u124h"); p.wait_for_timeout(2500)
            panel = vt(p, "#firstRunSetup")
            check(f"{w} first-run no-model: plain paths, targets, overflow 0",
                  "Use a free local model" in panel
                  and "Use a cloud provider" in panel
                  and "Look around first" in panel
                  and box(p, "[data-path=ollama]")[1] >= floor
                  and overflow(p) == 0,
                  f"{time.time()-t0:.1f}s path={box(p, '[data-path=ollama]')}")
            p.locator("[data-path=ollama]").focus()
            p.keyboard.press("Enter"); p.wait_for_timeout(1200)
            check(f"{w} local-model step: focus inside panel, real section names",
                  p.evaluate("()=>document.querySelector('#firstRunSetup')"
                             ".contains(document.activeElement)")
                  and "Models for this computer" in vt(p, "#firstRunSetup")
                  and "Model Fit" not in vt(p, "#firstRunSetup"),
                  f"focus={focus(p)}")
            p.locator("#setupOllama").click(); p.wait_for_timeout(3500)
            status = vt(p, "#setupOllamaStatus")
            check(f"{w} Check Ollama: plain honest status, button back",
                  bool(status) and "Model Fit" not in status
                  and "Doctor" not in status
                  and not p.evaluate(
                      "()=>document.querySelector('#setupOllama').disabled"),
                  status[:160])
            p.locator("#setupOllamaFit").click(); p.wait_for_timeout(4000)
            check(f"{w} Download a model: lands on Models for this computer",
                  "Models for this computer" in vt(p)
                  and focus(p)[0] != "BODY" and overflow(p) == 0,
                  f"focus={focus(p)}")
            ctx.close()

            # Skip: banner once, send keeps draft, plain toast.
            ctx = no_model_ctx(browser, w, h, burl)
            p = ctx.new_page(); p.set_default_timeout(25000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            base.login_ui(p, furl, "u124h"); p.wait_for_timeout(2500)
            p.locator("#setupSkipLink").click(); p.wait_for_timeout(900)
            check(f"{w} skip: banner plain, Connect target, focus heading",
                  "No model connected yet" in vt(p, "#setupBanner")
                  and box(p, "#setupBannerBtn")[1] >= floor
                  and focus(p)[0] == "H1", f"focus={focus(p)}")
            p.locator("#messageInput").fill("hello no model zebra")
            if mob:
                p.locator("#sendBtn").click()
            else:
                p.keyboard.press("Enter")
            p.wait_for_timeout(3000)
            check(f"{w} send with no model: draft kept, plain toast",
                  p.evaluate("()=>document.querySelector('#messageInput').value")
                  == "hello no model zebra"
                  and "Connect a model first" in vt(p, "#toastContainer"),
                  vt(p, "#toastContainer")[:160])
            ctx.close()

            # Normal account journeys.
            ctx = browser.new_context(
                viewport={"width": w, "height": h}, has_touch=mob,
                is_mobile=mob, service_workers="block", accept_downloads=True)
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',"
                f"{json.dumps(burl + '/api')});")
            ctx.add_init_script(FAKE_MIC)
            p = ctx.new_page(); p.set_default_timeout(25000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            base.login_ui(p, furl, "u124h"); p.wait_for_timeout(2000)

            # Attach: chip settles with size, remove returns focus.
            t0 = time.time()
            p.locator("#fileInput").set_input_files("/tmp/s124h/note.txt")
            settled = False
            for _ in range(30):
                p.wait_for_timeout(1000)
                if "69 B" in vt(p, "#fileChips"):
                    settled = True; break
            check(f"{w} attach note.txt: chip with size, remove target",
                  settled and "note.txt" in vt(p, "#fileChips")
                  and box(p, ".file-chip-remove")[1] >= floor,
                  f"{time.time()-t0:.0f}s chip={vt(p, '#fileChips')[:80]}")
            p.locator(".file-chip-remove").focus()
            p.keyboard.press("Enter"); p.wait_for_timeout(800)
            check(f"{w} remove attachment: gone, focus message box",
                  p.locator(".file-chip").count() == 0
                  and focus(p)[1] == "messageInput")
            p.locator("#fileInput").set_input_files("/tmp/s124h/evil.exe")
            p.wait_for_timeout(2500)
            check(f"{w} attach .exe: refused plainly, no chip",
                  p.locator(".file-chip").count() == 0
                  and "Unsupported file type" in vt(p, "#toastContainer"),
                  vt(p, "#toastContainer")[:120])

            # Dictation: listening -> hearing -> stop keeps words.
            p.locator("#messageInput").fill("draft before ")
            p.locator("#micBtn").click(); p.wait_for_timeout(1500)
            check(f"{w} dictation start: pressed, stop label, Listening caption",
                  p.evaluate("()=>document.querySelector('#micBtn')"
                             ".getAttribute('aria-pressed')") == "true"
                  and p.evaluate("()=>document.querySelector('#micBtn')"
                                 ".getAttribute('aria-label')")
                  == "Stop dictation and keep the words"
                  and "Listening" in vt(p, "#dictCaption"))
            p.evaluate("()=>window.__hear('hello sangam', false)")
            p.wait_for_timeout(600)
            check(f"{w} dictation interim: Hearing caption shows words",
                  "Hearing: hello sangam" in vt(p))
            p.evaluate("()=>window.__hear('hello sangam plan my day', true)")
            p.wait_for_timeout(500)
            p.locator("#micBtn").click(); p.wait_for_timeout(1500)
            check(f"{w} dictation stop: words kept after draft, idle label",
                  p.evaluate("()=>document.querySelector('#messageInput').value")
                  == "draft before Hello sangam plan my day"
                  and p.evaluate("()=>document.querySelector('#micBtn')"
                                 ".getAttribute('aria-label')")
                  == "Dictate message" and focus(p)[1] == "messageInput")
            # Permission refused: plain toast, draft untouched.
            p.locator("#micBtn").click(); p.wait_for_timeout(1200)
            p.evaluate("()=>window.__rec.onerror({error:'not-allowed'})")
            p.wait_for_timeout(1200)
            check(f"{w} dictation refused: plain fix named, draft kept",
                  "Microphone permission was refused" in vt(p, "#toastContainer")
                  and "Nothing was sent" in vt(p, "#toastContainer")
                  and p.evaluate("()=>document.querySelector('#messageInput').value")
                  == "draft before Hello sangam plan my day",
                  vt(p, "#toastContainer")[:160])

            # Export current chat: real download, title filename.
            if mob:
                p.locator("#mobileSidebarToggle").click(); p.wait_for_timeout(700)
            p.locator("#searchChats").fill("Export me zebra")
            p.wait_for_timeout(2200)
            p.locator(".chat-item", has_text="Export me zebra").first.click()
            p.wait_for_timeout(2000)
            p.keyboard.press("Control+p"); p.wait_for_timeout(900)
            p.locator("#paletteInput").fill("Export current chat")
            p.wait_for_timeout(800); p.keyboard.press("Enter")
            p.wait_for_timeout(1200)
            check(f"{w} export dialog: plain formats, Markdown focused",
                  "Choose a format" in vt(p, "dialog")
                  and focus(p)[2] == "Markdown", f"focus={focus(p)}")
            with p.expect_download(timeout=20000) as dl:
                p.locator("[data-format=markdown]").click()
            d = dl.value
            saved = f"/tmp/s124h/export-{w}.md"; d.save_as(saved)
            p.wait_for_timeout(900)
            check(f"{w} export download: chat-title filename, content, focus kept",
                  d.suggested_filename == "Export-me-zebra.md"
                  and "# Export me zebra" in Path(saved).read_text()
                  and "Chat exported" in vt(p, "#toastContainer")
                  and focus(p)[0] != "BODY",
                  f"file={d.suggested_filename} focus={focus(p)}")

            # Notifications from Ctrl+P: focus in, Escape out.
            p.keyboard.press("Control+p"); p.wait_for_timeout(900)
            p.locator("#paletteInput").fill("Open notifications")
            p.wait_for_timeout(800); p.keyboard.press("Enter")
            p.wait_for_timeout(2500)
            check(f"{w} notifications open: plain state, focus in panel",
                  not p.evaluate(
                      "()=>document.querySelector('#notificationsPanel').hidden")
                  and ("No notifications yet" in vt(p, "#notificationsPanel")
                       or "Mark read" in vt(p, "#notificationsPanel"))
                  and p.evaluate("()=>document.querySelector("
                                 "'#notificationsPanel')"
                                 ".contains(document.activeElement)")
                  and box(p, "[data-notifications-close]")[1] >= floor
                  and overflow(p) == 0,
                  f"focus={focus(p)} close={box(p, '[data-notifications-close]')} "
                  f"panel={vt(p, '#notificationsPanel')[:160]}")
            p.keyboard.press("Escape"); p.wait_for_timeout(700)
            check(f"{w} notifications Escape: closed, focus not lost",
                  p.evaluate(
                      "()=>document.querySelector('#notificationsPanel').hidden")
                  and focus(p)[0] != "BODY", f"focus={focus(p)}")

            # Backup now + verify restore via Settings search.
            clicked = settings_search_click(p, "Back up now")
            check(f"{w} settings search 'Back up now': lands on Backups",
                  bool(clicked) and p.locator("[data-backup-run]").count() > 0,
                  f"clicked={clicked}")
            p.locator("[data-backup-run]").first.scroll_into_view_if_needed()
            p.locator("[data-backup-run]").first.click()
            done = False
            for _ in range(30):
                p.wait_for_timeout(1000)
                if "Backup complete" in vt(p, "[data-backups-status]"):
                    done = True; break
            check(f"{w} Back up now: complete + restore verified, listed",
                  done and "restore verified" in vt(p, "[data-backups-status]")
                  and "Backup complete" in vt(p, "[data-backups-body]"),
                  vt(p, "[data-backups-status]")[:180])
            vb = p.locator("[data-backup-verify]").first
            vb.scroll_into_view_if_needed(); vb.click()
            verified = False
            for _ in range(30):
                p.wait_for_timeout(1000)
                if "Restore verified" in vt(p, "[data-backups-status]"):
                    verified = True; break
            check(f"{w} Verify restore: plain verified status",
                  verified, vt(p, "[data-backups-status]")[:180])

            # Add a local model: Pull with no name is plain, no fake start.
            clicked = settings_search_click(p, "Models for this computer")
            check(f"{w} settings search local models: lands, Pull visible",
                  bool(clicked) and p.locator("[data-fit-pull]").count() > 0,
                  f"clicked={clicked}")
            pull = p.locator("[data-fit-pull]").first
            pull.scroll_into_view_if_needed(); pull.click()
            p.wait_for_timeout(2500)
            out = vt(p, "[data-fit-ollama-out]")
            check(f"{w} Pull with no model name: plain ask, focus kept",
                  bool(out) and focus(p)[0] != "BODY" and overflow(p) == 0,
                  f"out={out[:160]} focus={focus(p)}")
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
