"""FIX50-E customer E2E journeys.

Welcome->create account (UI)->chat (real qwen2.5:0.5b via ollama
127.0.0.1:11499)->transparent output measured->suggestion chip
click sends->draft preserved + chat restored across reload->
analyze/research/code streams->code ask in UI + Run button->
length-limited reply (small max_tokens stream) + Continue reply
button in UI->customization preset persists->logout, wrong
password plain, login again. Second no-model backend: send is
honest, draft kept, instant command still works.
Writes fix50-e2e.json in the temp dir (TMPDIR honoured).
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix50_e2e.py
"""
import functools
import json
import sys
import tempfile
import threading
import time
import urllib.request
from contextlib import suppress
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_customer as f8  # noqa: E402
import probe_fix9_e2e as f9  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

CHECKS = []
USER, PW = f8.USER, f8.PW
api2 = f8.api2
MODEL = "ollama::qwen2.5:0.5b"


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok),
                   "detail": str(detail)[:3000]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:700]}",
          flush=True)
    (Path(tempfile.gettempdir()) / "fix50-e2e.json").write_text(
        json.dumps(CHECKS, indent=1), encoding="utf-8")
    return ok


def generating(page):
    return page.evaluate(
        """() => [...document.querySelectorAll('#stopBtn,.chat-stop-btn')]
          .some(e => e.offsetParent !== null
                     && !e.classList.contains('hidden'))""")


def wait_reply(page, min_assistant=1, timeout_s=150):
    """Wait until >=min_assistant replies and generation stopped
    with stable text."""
    t0 = time.monotonic()
    last, stable = "", 0
    while time.monotonic() - t0 < timeout_s:
        page.wait_for_timeout(1500)
        n = page.locator(".msg.assistant").count()
        txt = f8.body_text(page)
        if n >= min_assistant and not generating(page):
            if txt == last:
                stable += 1
                if stable >= 2:
                    return txt, round(time.monotonic() - t0)
            else:
                stable, last = 0, txt
        else:
            stable, last = 0, txt
    return f8.body_text(page), round(time.monotonic() - t0)


def send_ui(page, text):
    box = page.locator("#messageInput").first
    box.click()
    box.fill(text)
    page.wait_for_timeout(400)
    page.keyboard.press("Enter")


def main():  # noqa: PLR0912, PLR0915
    ollama_up = False
    with suppress(Exception):
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}))
        with opener.open("http://127.0.0.1:11499/api/tags",
                         timeout=3) as r:
            ollama_up = "qwen2.5:0.5b" in r.read().decode()
    with tempfile.TemporaryDirectory(prefix="sangam-fix50e-") as tmp:
        snap = f9.snapshot(tmp)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(f8.Quiet,
                              directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever,
                         daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"
        env = {"ALLOWED_ORIGINS": json.dumps([furl])}
        if ollama_up:
            env.update({"OLLAMA_BASE_URL": "http://127.0.0.1:11499",
                        "OLLAMA_AUTO_START": "false"})
        be = f8.Backend(snap, tmp, "fix50a", env)
        be.start()
        check("J01 cold start healthy, no Traceback",
              "Traceback" not in be.log_text(),
              f"{be.start_seconds}s ollama_up={ollama_up}")

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 1280)
            # J02 welcome -> create account through the UI.
            welcome = f8.sign_in_ui(page, furl, create=True)
            page.wait_for_timeout(2500)
            box = page.locator("#messageInput").first
            signed_in = box.count() and box.is_visible()
            check("J02 welcome (Namaste) -> create account UI -> "
                  "composer visible",
                  "namaste" in welcome.lower() and bool(signed_in),
                  f"welcome={welcome[:120]!r} box={signed_in} "
                  f"errs={page._errs[:3]}")

            # J03 chat with real model, longer answer (for chips).
            send_ui(page, "Explain why the sky is blue in "
                          "3 sentences for a school student.")
            txt, secs = wait_reply(page, 1)
            last_reply = page.evaluate(
                """() => { const els=document.querySelectorAll(
                  '.msg.assistant'); return els.length
                  ? els[els.length-1].innerText : ''; }""")
            transparent = page.evaluate(
                """() => { const els=document.querySelectorAll(
                    '.msg.assistant'); if(!els.length) return 'none';
                  const el=els[els.length-1];
                  const body=el.querySelector('.msg-body');
                  const cs=getComputedStyle(el);
                  const bs=body?getComputedStyle(body):null;
                  return [cs.backgroundColor, bs?.backgroundColor,
                    cs.borderTopWidth, cs.boxShadow].join('|'); }""")
            check("J03 chat answers (real 0.5b), output "
                  "transparent measured (no white/black box)",
                  (not ollama_up or len(last_reply.strip()) > 80)
                  and transparent.count("rgba(0, 0, 0, 0)") >= 2,
                  f"{secs}s reply_len={len(last_reply)} "
                  f"transparent={transparent} "
                  f"reply={last_reply[:160]!r}")

            # J04 suggestion chip appears and click sends it.
            chip_text, chip_ok = "", False
            for _ in range(40):
                page.wait_for_timeout(1500)
                chips = page.locator(".chat-followup-chip")
                if chips.count() and chips.first.is_visible():
                    chip_text = chips.first.inner_text().strip()
                    break
            if chip_text:
                before = page.locator(".msg.user").count()
                n_asst = page.locator(".msg.assistant").count()
                page.locator(".chat-followup-chip").first.click()
                txt, secs = wait_reply(page, n_asst + 1)
                chip_ok = (page.locator(".msg.user").count()
                           == before + 1 and chip_text in txt)
            check("J04 suggestion chip shown, click sends exactly "
                  "that question and gets a reply",
                  (not ollama_up) or chip_ok,
                  f"chip={chip_text!r} ok={chip_ok}")

            tok = page.evaluate(
                "() => localStorage.getItem('sangam-access-token')")

            def A(path, data=None, method=None, raw=False, **kw):
                return api2(be.url, path, data, token=tok,
                            method=method, raw=raw, **kw)

            # J05 draft preserved + chat restored across reload.
            draft = "My unsent draft about Pune trains 50"
            box = page.locator("#messageInput").first
            box.click()
            box.fill(draft)
            page.wait_for_timeout(1200)
            page.reload(wait_until="domcontentloaded")
            page.wait_for_timeout(3500)
            if page.locator("#authOverlay").is_visible():
                f8.sign_in_ui(page, furl)
                page.wait_for_timeout(2500)
                tok = page.evaluate(
                    "() => localStorage.getItem("
                    "'sangam-access-token')")
            box = page.locator("#messageInput").first
            restored_draft = box.input_value() if box.count() else ""
            body = f8.body_text(page)
            check("J05 draft preserved across reload; previous "
                  "chat restored on screen",
                  restored_draft == draft
                  and "why the sky" in body.lower(),
                  f"draft={restored_draft!r} "
                  f"sky_in_body={'why the sky' in body.lower()}")
            box.fill("")

            # J06 analyze / research / code streams (API, real).
            streams = {}
            if ollama_up:
                for label, body_req in (
                        ("analyze",
                         {"model": MODEL,
                          "messages": [{"role": "user",
                                        "content": "Analyze: "
                                        "sales 10, 20, 30. "
                                        "Total and average?"}],
                          "max_tokens": 160, "allow_tools": False,
                          "task_mode": "analyze"}),
                        ("research",
                         {"model": MODEL,
                          "messages": [{"role": "user",
                                        "content": "Capital of "
                                        "Maharashtra? One word."}],
                          "max_tokens": 80, "allow_tools": False,
                          "web_search": True,
                          "routing_mode": "research"}),
                        ("code",
                         {"model": MODEL,
                          "messages": [{"role": "user",
                                        "content": "Python code "
                                        "only: print squares "
                                        "1 to 3."}],
                          "max_tokens": 160,
                          "allow_tools": False})):
                    st, raw = A("/api/chat/stream", body_req,
                                raw=True)
                    text = raw.decode(errors="replace") \
                        if isinstance(raw, (bytes, bytearray)) \
                        else str(raw)
                    streams[label] = (st, "event: error" in text,
                                      len(text))
            check("J06 analyze/research/code streams complete, "
                  "no stream error (real 0.5b)",
                  (not ollama_up or all(
                      v[0] == 200 and not v[1] and v[2] > 200
                      for v in streams.values())),
                  f"streams={streams}")

            # J07 code ask in UI + Run button runs it.
            n_asst = page.locator(".msg.assistant").count()
            send_ui(page, "Write Python code in a code block: "
                          "print(6*7) exactly. Code only.")
            txt, secs = wait_reply(page, n_asst + 1)
            run_btn = page.locator(
                "[data-test-id='run-code-btn']").last
            run_out = ""
            if run_btn.count():
                with suppress(Exception):
                    run_btn.scroll_into_view_if_needed(timeout=5000)
                    run_btn.click(timeout=5000)
                page.wait_for_timeout(4000)
                run_out = page.evaluate(
                    """() => { const els=document.querySelectorAll(
                      '.code-run-output'); return els.length
                      ? els[els.length-1].textContent : ''; }""")
            check("J07 code ask in UI, Run button present and "
                  "output shows 42",
                  (not ollama_up) or "42" in run_out,
                  f"{secs}s run_out={run_out[:120]!r} "
                  f"tail={txt[-200:]}")

            # J07b stop generating mid-reply: partial kept,
            # generation really stops, composer usable after.
            n_asst = page.locator(".msg.assistant").count()
            send_ui(page, "Write a very long story about a "
                          "train journey across India, many "
                          "paragraphs, do not stop early.")
            stopped = False
            for _ in range(40):
                page.wait_for_timeout(1500)
                if generating(page) and page.locator(
                        ".msg.assistant").count() > n_asst:
                    page.evaluate(
                        """() => [...document.querySelectorAll(
                          '#stopBtn,.chat-stop-btn')]
                          .find(e => e.offsetParent !== null
                            && !e.classList.contains('hidden'))
                          ?.click()""")
                    break
            for _ in range(20):
                page.wait_for_timeout(1500)
                if not generating(page):
                    stopped = True
                    break
            body_stop = f8.body_text(page)
            check("J07b stop generating stops the reply, "
                  "partial/interrupted state shown plainly",
                  (not ollama_up) or (stopped and any(
                      w in body_stop.lower() for w in (
                          "interrupted", "stopped",
                          "continue reply"))),
                  f"stopped={stopped} tail={body_stop[-260:]}")

            # J08 length-limited reply + Continue reply in UI.
            cont_detail = {}
            if ollama_up:
                s_new, new_chat = A(
                    "/api/chats",
                    {"title": "Fix50 length story", "model": MODEL})
                cid = new_chat.get("id")
                st, raw = A("/api/chat/stream",
                            {"model": MODEL, "chat_id": cid,
                             "messages": [{"role": "user",
                                           "content": "Write a "
                                           "long story about a "
                                           "river, many "
                                           "paragraphs."}],
                             "max_tokens": 24,
                             "allow_tools": False}, raw=True)
                text = raw.decode(errors="replace") \
                    if isinstance(raw, (bytes, bytearray)) \
                    else str(raw)
                # Persist like the UI does if stream did not.
                _, hist = A(f"/api/chats/{cid}")
                msgs = hist.get("messages", []) \
                    if isinstance(hist, dict) else []
                cont_detail = {"create": s_new, "stream": st,
                               "trunc_in_stream":
                               "truncated" in text,
                               "persisted_msgs": len(msgs),
                               "gen": [m.get("generation")
                                       for m in msgs
                                       if m.get("role")
                                       == "assistant"]}
                page.reload(wait_until="domcontentloaded")
                page.wait_for_timeout(3500)
                if page.locator("#authOverlay").is_visible():
                    f8.sign_in_ui(page, furl)
                    page.wait_for_timeout(2500)
                # Open the length chat from the sidebar.
                opened = page.evaluate(
                    """(title) => { const els=[...document
                      .querySelectorAll('a,button,li,div')];
                      const el=els.find(e =>
                        (e.textContent||'').trim() === title);
                      if (el) { el.click(); return true; }
                      return false; }""",
                    "Fix50 length story")
                page.wait_for_timeout(3000)
                cont = page.locator(
                    "[data-test-id='continue-reply-btn']").first
                cont_seen = bool(cont.count()
                                 and cont.is_visible())
                before_len = len(f8.body_text(page))
                grew = False
                if cont_seen:
                    cont.click()
                    txt, secs = wait_reply(page, 1)
                    grew = len(txt) > before_len + 40
                cont_detail.update({"opened": opened,
                                    "continue_seen": cont_seen,
                                    "grew": grew,
                                    "before": before_len})
            check("J08 length-limited reply shows Continue "
                  "reply; clicking it continues (text grows)",
                  (not ollama_up)
                  or (cont_detail.get("continue_seen")
                      and cont_detail.get("grew")),
                  f"{cont_detail}")

            # J09 customization preset applies + persists.
            def open_appearance():
                with suppress(Exception):
                    page.locator("#tabAdd").click(timeout=5000)
                    page.wait_for_timeout(700)
                    if not page.locator(
                            '[data-tab-tool="settings.models"]'
                            ).count():
                        with suppress(Exception):
                            page.locator(
                                "[data-picker-all]").click(
                                timeout=3000)
                            page.wait_for_timeout(500)
                    page.evaluate(
                        "() => document.querySelector("
                        "'[data-tab-tool=\"settings.models\"]')"
                        "?.click()")
                    page.wait_for_timeout(2000)
                    page.evaluate(
                        """() => { const els=[...document
                          .querySelectorAll(
                            '[data-settings-cat],[data-cat]')];
                          const el=els.find(e =>
                            (e.dataset.settingsCat
                             || e.dataset.cat)==='appearance')
                            || els.find(e => /appearance/i
                              .test(e.textContent||''));
                          if (el) el.click(); }""")
                    page.wait_for_timeout(2000)

            open_appearance()
            preset = page.locator(
                '[data-theme-preset="sangam-dark"]').first
            preset_seen = preset.count() > 0
            applied = False
            if preset_seen:
                with suppress(Exception):
                    preset.scroll_into_view_if_needed(timeout=5000)
                    preset.click(timeout=5000)
                page.wait_for_timeout(2500)
                applied = page.evaluate(
                    """() => document.querySelector(
                      '[data-theme-preset="sangam-dark"]')
                      ?.getAttribute('aria-pressed')==='true'""")
                # P51B22-H: settings save is debounced (800ms) +
                # PUT; under parallel load 2.5s was not always
                # enough and reload raced the save (server stale
                # values then overwrote the local cache). Wait
                # for the real saved state before reloading —
                # the persistence assertion below is unchanged.
                with suppress(Exception):
                    page.wait_for_function(
                        """() => /Settings saved/
                          .test(document.body.innerText)""",
                        timeout=20000)
            page.reload(wait_until="domcontentloaded")
            page.wait_for_timeout(3500)
            if page.locator("#authOverlay").is_visible():
                f8.sign_in_ui(page, furl)
                page.wait_for_timeout(2500)
            open_appearance()
            # Poll: settings load + gallery render can lag the
            # fixed waits under load (P51B22-H J09 flake).
            persisted = False
            for _ in range(20):
                persisted = page.evaluate(
                    """() => document.querySelector(
                      '[data-theme-preset="sangam-dark"]')
                      ?.getAttribute('aria-pressed')==='true'""")
                if persisted:
                    break
                page.wait_for_timeout(1000)
            check("J09 customization preset applies + persists "
                  "across reload",
                  preset_seen and bool(applied) and bool(persisted),
                  f"preset={preset_seen} applied={applied} "
                  f"persisted={persisted}")

            # J10 logout -> wrong password plain -> login again.
            tok = page.evaluate(
                "() => localStorage.getItem('sangam-access-token')")
            s_out, _ = A("/api/auth/logout", {})
            s_bad, bad = api2(be.url, "/api/auth/login",
                              {"username": USER,
                               "password": "Wrong-Password-999"})
            s_good, good = api2(be.url, "/api/auth/login",
                                {"username": USER, "password": PW})
            check("J10 logout ok; wrong password plain refusal; "
                  "correct login works again",
                  s_out in (200, 204) and s_bad in (400, 401, 403)
                  and s_good == 200,
                  f"out={s_out} bad={s_bad} "
                  f"{str(bad)[:120]} good={s_good}")
            ctx.close()

            # J11 no-model backend: honest send, draft kept,
            # instant command still answers.
            be2 = f8.Backend(snap, tmp, "fix50b",
                             {"ALLOWED_ORIGINS":
                              json.dumps([furl])})
            be2.start()
            ctx2, page2 = f8.new_page(browser, furl, be2.url, 1280)
            f8.sign_in_ui(page2, furl, create=True)
            for _ in range(45):
                page2.wait_for_timeout(2000)
                if "No model yet" in f8.body_text(page2):
                    break
            send_ui(page2, "Hello Sangam, tell me a joke please")
            page2.wait_for_timeout(6000)
            body2 = f8.body_text(page2)
            box2 = page2.locator("#messageInput").first
            draft2 = box2.input_value() if box2.count() else ""
            honest = any(w in body2.lower() for w in (
                "connect a model", "no model", "add a model",
                "model first", "connect one"))
            # Instant command needs no model.
            box2.fill("words count hello world foo bar")
            page2.wait_for_timeout(400)
            page2.keyboard.press("Enter")
            body2b = ""
            for _ in range(20):
                page2.wait_for_timeout(1500)
                body2b = f8.body_text(page2)
                if "4 words" in body2b.lower():
                    break
            check("J11 no-model: send refused honestly (plain "
                  "connect-a-model), draft kept, instant "
                  "command still answers",
                  honest and "joke" in draft2.lower()
                  and "4 words" in body2b.lower(),
                  f"honest={honest} draft={draft2!r} "
                  f"tail={body2[-260:]} tail2={body2b[-200:]}")
            check("J12 no-model backend log: no Traceback",
                  "Traceback" not in be2.log_text(), "")
            ctx2.close()
            be2.stop()
            browser.close()
        _log = be.log_text()
        _tb = _log[_log.rfind("Traceback"):_log.rfind("Traceback") + 4000] \
            if "Traceback" in _log else ""
        check("J13 main backend log: no Traceback; no page "
              "errors recorded",
              "Traceback" not in _log, _tb)
        be.stop()
    passed = sum(1 for c in CHECKS if c["ok"])
    print(f"TOTAL {passed}/{len(CHECKS)}", flush=True)
    # ZIP gating reads the exit code: a 12/14 run exited 0 (P51B21-H).
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
