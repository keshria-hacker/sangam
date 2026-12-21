"""P51B85-B chat/Thinking/voice black-box probe (mock provider).

Geometry: mic beside Send at 1280/390/320, same row, visible.
Thinking: real steps only (connecting/asking/connected/writing),
no invented reasoning for a model that sent none, settles to
"Thought for Xs" and reopens. Output: assistant transparent
(no white/black box). Mic click with no STT engine: plain
message, never stuck recording, draft preserved.
Run: TMPDIR=/dev/shm/b85b ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b85_b.py
"""
import functools, json, sys, tempfile, threading, time
from http.server import ThreadingHTTPServer
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_customer as f8
import probe_fix9_e2e as f9
from playwright.sync_api import sync_playwright

CHECKS = []
def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok), "detail": str(detail)[:2000]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:900]}", flush=True)
    return ok

GEOM = """() => {
  const r = (s) => { const e = document.querySelector(s);
    if (!e) return null; const b = e.getBoundingClientRect();
    const cs = getComputedStyle(e);
    return {x: Math.round(b.x), y: Math.round(b.y),
      w: Math.round(b.width), h: Math.round(b.height),
      right: Math.round(b.right), display: cs.display,
      vis: cs.visibility, hidden: e.hidden || e.classList.contains('hidden')}; };
  return {mic: r('#micBtn'), send: r('#sendBtn'), stop: r('#stopBtn'),
    more: r('#composerMoreBtn'), attach: r('#attachBtn'),
    model: r('#modelSelectorBtn'), timer: r('#dictTimer'),
    cancel: r('#dictCancelBtn'), vw: innerWidth,
    overflow: document.documentElement.scrollWidth - innerWidth};
}"""

def main():
    with tempfile.TemporaryDirectory(prefix="sangam-b85b-") as tmp:
        snap = f9.snapshot(tmp)
        frontend = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(
            f8.Quiet, directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"
        env = {"ALLOWED_ORIGINS": json.dumps([furl]),
               "TEST_MODE": "1", "SANGAM_MOCK_PROVIDER": "1"}
        be = f8.Backend(snap, tmp, "b85b", env); be.start()
        check("B01 backend healthy", "Traceback" not in be.log_text(),
              f"{be.start_seconds}s")
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 1280)
            f8.sign_in_ui(page, furl, create=True); page.wait_for_timeout(2500)
            for width in (1280, 390, 320):
                page.set_viewport_size({"width": width, "height": 850})
                page.wait_for_timeout(600)
                g = page.evaluate(GEOM)
                mic, send = g["mic"], g["send"]
                same_row = mic and send and abs(mic["y"] - send["y"]) <= 8
                gap = send["x"] - mic["right"] if mic and send else None
                check(f"B02 mic beside Send @{width}",
                      bool(mic and send and mic["w"] >= 32 and send["w"] >= 32
                           and same_row and gap is not None and -2 <= gap <= 24
                           and g["overflow"] <= 1),
                      f"mic={mic} send={send} gap={gap} more={g['more']} "
                      f"attach={g['attach']} model={g['model']} overflow={g['overflow']}")
            page.set_viewport_size({"width": 1280, "height": 850})
            page.wait_for_timeout(500)
            # Draft + mic tap (headless may grant a fake mic / browser STT).
            box = page.locator("#messageInput").first
            box.click(); box.fill("Write a snake game in Python")
            page.locator("#micBtn").first.click()
            page.wait_for_timeout(2000)
            state = page.evaluate("""() => ({
              draft: document.querySelector('#messageInput')?.value,
              micLabel: document.querySelector('#micBtn')?.getAttribute('aria-label'),
              recording: document.querySelector('#micBtn')?.classList.contains('recording'),
              serverStt: window.__sangamServerStt,
              browserStt: !!(window.SpeechRecognition || window.webkitSpeechRecognition),
              toast: document.querySelector('.toast')?.innerText || ''})""")
            check("B03 mic tap: draft kept, honest state",
                  state["draft"] == "Write a snake game in Python",
                  f"{state}")
            if state["recording"]:
                # The premium path: tap Send while dictating. It must
                # not send the draft missing the spoken words.
                page.locator("#sendBtn").first.click()
                page.wait_for_timeout(3000)
                after = page.evaluate("""() => ({
                  users: document.querySelectorAll('.msg.user').length,
                  draft: document.querySelector('#messageInput')?.value,
                  recording: document.querySelector('#micBtn')?.classList.contains('recording'),
                  toast: document.querySelector('.toast')?.innerText || ''})""")
                check("B03b Send while dictating sends nothing yet",
                      after["users"] == 0, f"{after}")
                if after["recording"]:
                    page.locator("#micBtn").first.click()
                    page.wait_for_timeout(3000)
                settled = page.evaluate("""() => ({
                  draft: document.querySelector('#messageInput')?.value,
                  recording: document.querySelector('#micBtn')?.classList.contains('recording'),
                  toast: document.querySelector('.toast')?.innerText || ''})""")
                check("B03c dictation settles, draft intact",
                      not settled["recording"]
                      and "snake game" in (settled["draft"] or ""),
                      f"{settled}")
            users = page.evaluate(
                "() => document.querySelectorAll('.msg.user').length")
            if not users:
                box.click(); page.keyboard.press("Enter")
            t0 = time.monotonic(); done = False
            while time.monotonic() - t0 < 60:
                page.wait_for_timeout(500)
                txt = page.evaluate(
                    "() => document.querySelector('.msg.assistant:last-of-type')?.innerText || ''")
                gen = page.evaluate(
                    "() => { const s = document.querySelector('#stopBtn');"
                    " return s && !s.classList.contains('hidden'); }")
                if txt.strip() and not gen and "Smoke test reply" in txt:
                    done = True; break
            page.wait_for_timeout(800)
            info = page.evaluate("""() => {
              const msg = document.querySelector('.msg.assistant:last-of-type');
              const cs = (e) => e ? getComputedStyle(e) : null;
              const a = cs(msg), resp = cs(msg?.querySelector('.assistant-response'));
              const steps = [...(msg?.querySelectorAll('.thinking-step-text') || [])]
                .map(e => e.textContent);
              const reasoning = msg?.querySelector('.msg-reasoning-content');
              return {
                text: msg?.innerText?.slice(0, 500),
                label: msg?.querySelector('.thinking-label')?.textContent,
                steps,
                reasoningHidden: reasoning ? reasoning.hidden : null,
                reasoningText: reasoning?.textContent?.trim() || '',
                detailsOpen: msg?.querySelector('.msg-thinking details')?.open,
                thinkDisplay: msg?.querySelector('.msg-thinking')?.dataset.thinkingDisplay,
                userToggled: msg?.querySelector('.msg-thinking')?.dataset.userToggled,
                remembered: localStorage.getItem('sangam-thinking-open'),
                pref: localStorage.getItem('sangam:thinking-display'),
                bg: a?.backgroundColor, border: a?.borderTopWidth,
                shadow: a?.boxShadow,
                respBg: resp?.backgroundColor, respBorder: resp?.borderTopWidth,
                truncated: !!msg?.querySelector('.msg-truncated-notice'),
                continueBtn: [...(msg?.querySelectorAll('button') || [])]
                  .map(b => b.textContent.trim()).filter(t => /continue/i.test(t)),
              }; }""")
            check("B04 reply done, Thinking settled real", done
                  and (info["label"] or "").startswith("Thought for"),
                  f"{info}")
            check("B05 Thinking steps real, no invented reasoning",
                  bool(info["steps"]) and info["reasoningText"] == ""
                  and all("undefined" not in s for s in info["steps"]),
                  f"steps={info['steps']}")
            check("B06 assistant output transparent",
                  info["bg"] in ("rgba(0, 0, 0, 0)", "transparent")
                  and info["respBg"] in ("rgba(0, 0, 0, 0)", "transparent")
                  and info["shadow"] in ("none", None),
                  f"bg={info['bg']} respBg={info['respBg']} shadow={info['shadow']} border={info['border']}")
            check("B07 complete reply: no truncation/Continue noise",
                  not info["truncated"] and not info["continueBtn"],
                  f"truncated={info['truncated']} continue={info['continueBtn']}")
            check("B07b Thinking settled collapsed (collapse pref)",
                  info["detailsOpen"] is False, f"{info}")
            # Reopen Thinking: steps still there.
            page.locator(".msg.assistant:last-of-type .msg-thinking summary").first.click()
            page.wait_for_timeout(400)
            reopened = page.evaluate("""() => {
              const d = document.querySelector('.msg.assistant:last-of-type .msg-thinking details');
              return {open: d?.open,
                steps: [...document.querySelectorAll('.msg.assistant:last-of-type .thinking-step-text')]
                  .map(e => e.textContent)}; }""")
            check("B08 Thinking reopens with steps", reopened["open"]
                  and len(reopened["steps"]) >= 2, f"{reopened}")
            check("B09 no page errors / Traceback",
                  not page._errs and "Traceback" not in be.log_text(),
                  f"errs={page._errs[:3]}")
            browser.close(); be.stop()
    print(f"TOTAL {sum(c['ok'] for c in CHECKS)}/{len(CHECKS)}")
    return 0 if all(c["ok"] for c in CHECKS) else 1

if __name__ == "__main__":
    raise SystemExit(main())
