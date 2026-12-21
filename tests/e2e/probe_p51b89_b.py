"""P51B89-B chat/voice/settings probe (mock provider).

At base: no Speak button on replies by default (gated on a
default-off toggle / server engine, buried in More even then);
settings search dead ends for dictation/audio/talk/internet/
zoom/apikey/clear/archive/history/mute/volume/rate; "enter"
led with a description match over Send message with.
Run: TMPDIR=/dev/shm/p51b89b ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b89_b.py
"""
import functools, json, sys, tempfile, threading
from http.server import ThreadingHTTPServer
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_customer as f8
import probe_fix9_e2e as f9
from playwright.sync_api import sync_playwright

CHECKS = []
def check(name, ok, detail=""):
    CHECKS.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:500]}", flush=True)

def main():
    with tempfile.TemporaryDirectory(prefix="sangam-b89b-") as tmp:
        snap = f9.snapshot(tmp)
        frontend = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(
            f8.Quiet, directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"
        env = {"ALLOWED_ORIGINS": json.dumps([furl]), "TEST_MODE": "1",
               "SANGAM_MOCK_PROVIDER": "1"}
        be = f8.Backend(snap, tmp, "b89b", env); be.start()
        check("backend healthy", "Traceback" not in be.log_text())
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--no-sandbox"])
            ctx, page = f8.new_page(browser, furl, be.url, 1280)
            f8.sign_in_ui(page, furl, create=True); page.wait_for_timeout(2500)
            box = page.locator("#messageInput").first
            box.click(); box.fill("   \n  "); page.keyboard.press("Enter")
            page.wait_for_timeout(600)
            check("whitespace-only Enter sends nothing, draft kept",
                  page.evaluate("() => document.querySelectorAll('.msg.user').length") == 0
                  and "  " in box.input_value())
            box.fill("line one"); box.press("Shift+Enter")
            page.keyboard.type("line two"); page.wait_for_timeout(300)
            check("Shift+Enter newline, no send",
                  box.input_value() == "line one\nline two")
            page.keyboard.press("Enter")
            for _ in range(60):
                page.wait_for_timeout(500)
                if page.evaluate("""() => {const s=document.querySelector('#stopBtn');
                    const a=document.querySelector('.msg.assistant:last-of-type');
                    return a && a.innerText.includes('Smoke')
                      && s.classList.contains('hidden');}"""):
                    break
            page.wait_for_timeout(800)
            speak = page.evaluate("""() => {const b=document.querySelector(
                '.msg.assistant:last-of-type .speak-msg-btn');
              return {exists: !!b, vis: !!b?.checkVisibility(),
                inMore: !!b?.closest('.msg-more-menu'),
                synth: 'speechSynthesis' in window,
                label: b?.getAttribute('aria-label')};}""")
            check("Speak visible in main action row by default",
                  speak["exists"] and speak["vis"] and not speak["inMore"], speak)
            if speak["exists"]:
                page.locator(".msg.assistant:last-of-type .speak-msg-btn").click()
                settled = False
                for _ in range(20):
                    page.wait_for_timeout(500)
                    settled = page.evaluate("""() => {const b=document.querySelector(
                        '.msg.assistant:last-of-type .speak-msg-btn');
                      return b && !b.classList.contains('speaking');}""")
                    if settled:
                        break
                check("Speak tap settles, never stuck speaking", settled)
            # Settings search dead ends + ranking, desktop + phone.
            for width in (1280, 390):
                page.set_viewport_size({"width": width, "height": 850})
                page.evaluate("async () => { const m = await import('/js/features/tabs/tabs.js'); m.showTool('settings'); }")
                page.wait_for_selector("#spSearchInput", timeout=15000)
                page.wait_for_timeout(900)
                def search(q):
                    page.locator("#spSearchInput").fill(q)
                    page.wait_for_timeout(350)
                    return page.evaluate("""() => [...document.querySelectorAll('.sp-list .sp-setting-row')]
                      .filter(e => e.checkVisibility())
                      .map(e => (e.querySelector('.sp-setting-label')?.innerText
                        || e.querySelector('button')?.innerText || '').trim())""")
                for q, want in [("dictation", "Voice"), ("audio", "Voice"),
                                ("talk", "Voice"), ("internet", "Test web search"),
                                ("zoom", "Design your Sangam"),
                                ("apikey", "Provider API keys"),
                                ("clear", "Data overview"),
                                ("archive", "Data overview"),
                                ("history", "Data overview"),
                                ("mute", "Notification sound"),
                                ("volume", "Notification sound"),
                                ("rate", "Speech speed"),
                                ("logout", "Sign out")]:
                    res = search(q)
                    check(f"{width} search {q!r} finds {want!r}", want in res, res[:4])
                res = search("enter")
                check(f"{width} search 'enter' leads Send message with",
                      res[:1] == ["Send message with"], res[:4])
                res = search("about")
                check(f"{width} search 'about' leads About Sangam",
                      res[:1] == ["About Sangam"], res[:4])
                check(f"{width} overflow 0",
                      page.evaluate("() => document.documentElement.scrollWidth - innerWidth") <= 1)
            # Speak tap tries server TTS first: mock has no engine,
            # so one 503 console line before browser fallback is honest.
            errs = [e for e in page._errs if "503" not in e]
            check("no page errors / Traceback",
                  not errs and "Traceback" not in be.log_text(), errs[:3])
            browser.close(); be.stop()
    print(f"TOTAL {sum(CHECKS)}/{len(CHECKS)}")
    return 0 if all(CHECKS) else 1

if __name__ == "__main__":
    raise SystemExit(main())
