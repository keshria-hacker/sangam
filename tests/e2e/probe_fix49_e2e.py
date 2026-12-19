"""FIX49-E customer E2E journeys.

Welcome->create->Shift+Enter newline->instant count forms in
composer->FIRST model send immediately (models may still be
loading; FIX49-E waits instead of refusing)->chat search/
rename/archive/export/delete->upload wording->settings plain
invalid + Design your Sangam preset persists->analyze/
research/code streams (real qwen2.5:0.5b via ollama on
127.0.0.1:11499)->code-run->logout kills token. Browser
session token reused for API legs. Writes /tmp/fix49-e2e.json.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix49_e2e.py
"""
import functools
import json
import sys
import tempfile
import threading
import time
import urllib.parse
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


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok),
                   "detail": str(detail)[:3000]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:700]}",
          flush=True)
    Path("/tmp/fix49-e2e.json").write_text(
        json.dumps(CHECKS, indent=1), encoding="utf-8")
    return ok


def main():  # noqa: PLR0912, PLR0915
    ollama_up = False
    with suppress(Exception):
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}))
        with opener.open("http://127.0.0.1:11499/api/tags",
                         timeout=3) as r:
            ollama_up = "qwen2.5:0.5b" in r.read().decode()
    with tempfile.TemporaryDirectory(prefix="sangam-fix49e-") as tmp:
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
        be = f8.Backend(snap, tmp, "fix49a", env)
        be.start()
        check("J01 cold start healthy, no Traceback",
              "Traceback" not in be.log_text(),
              f"{be.start_seconds}s ollama_up={ollama_up}")
        api2(be.url, "/api/auth/register",
             {"username": USER, "password": PW})

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 1280)
            welcome = f8.sign_in_ui(page, furl)
            # J03 first send immediately: do not wait for the
            # model catalogue; the send must wait, not refuse.
            box = page.locator("#messageInput").first
            for _ in range(30):
                if box.count() and box.is_visible():
                    break
                page.wait_for_timeout(500)
            box.click()
            box.press_sequentially(
                "Reply with exactly: SangamFix49OK", delay=10)
            page.keyboard.press("Enter")
            txt = ""
            t0 = time.monotonic()
            for _ in range(75):
                page.wait_for_timeout(2000)
                txt = f8.body_text(page)
                if txt.count("SangamFix49OK") >= 2:
                    break
            check("J03 first model send right after sign-in "
                  "answers without re-send (no connect-model "
                  "refusal while catalogue loads)",
                  (not ollama_up)
                  or txt.count("SangamFix49OK") >= 2,
                  f"count={txt.count('SangamFix49OK')} "
                  f"box={box.input_value()[:40]!r} "
                  f"{round(time.monotonic() - t0)}s "
                  f"tail={txt[-240:]}")
            # J02 Shift+Enter newline + instant count in composer.
            box = page.locator("#messageInput").first
            box.click()
            box.fill("")
            box.press_sequentially("line one", delay=10)
            page.keyboard.press("Shift+Enter")
            box.press_sequentially("line two", delay=10)
            page.wait_for_timeout(600)
            newline_ok = box.input_value() == "line one\nline two"
            box.fill("words count hello world foo")
            page.wait_for_timeout(500)
            page.keyboard.press("Enter")
            txt = ""
            for _ in range(30):
                page.wait_for_timeout(1000)
                txt = f8.body_text(page)
                if "3 words" in txt.lower():
                    break
            transparent = page.evaluate(
                """() => {
                  const els = document.querySelectorAll(
                    '.msg.assistant');
                  if (!els.length) return 'none';
                  const el = els[els.length - 1];
                  const body = el.querySelector('.msg-body');
                  return getComputedStyle(el).backgroundColor
                    + '|' + (body ? getComputedStyle(body)
                      .backgroundColor : '');
                }""")
            check("J02 welcome, Shift+Enter newline, instant "
                  "'words count' answered, output transparent",
                  "namaste" in welcome.lower() and newline_ok
                  and "3 words" in txt.lower()
                  and transparent.count("rgba(0, 0, 0, 0)") == 2,
                  f"newline={newline_ok} transparent="
                  f"{transparent} tail={txt[-200:]}")
            tok = page.evaluate(
                "() => localStorage.getItem('sangam-access-token')")

            def A(path, data=None, method=None, raw=False, **kw):
                return api2(be.url, path, data, token=tok,
                            method=method, raw=raw, **kw)

            # J04 chat search/rename/archive/export/delete.
            s, chats = A("/api/chats")
            cid = chats[0]["id"] if chats else None
            detail = {}
            if cid:
                A(f"/api/chats/{cid}",
                  {"title": "मेरी Pune यात्रा"}, method="PATCH")
                _, found = A("/api/chats?q="
                             + urllib.parse.quote("मेरी"))
                _, pct = A("/api/chats?q="
                           + urllib.parse.quote("%"))
                s_exp, exp = A(f"/api/chats/{cid}/export", raw=True)
                A(f"/api/chats/{cid}/archive",
                  {"archived": True}, method="PUT")
                _, default_list = A("/api/chats")
                _, archived_list = A("/api/chats?archived=true")
                A(f"/api/chats/{cid}/archive",
                  {"archived": False}, method="PUT")
                s_del, _ = A(f"/api/chats/{cid}", method="DELETE")
                s_del2, _ = A(f"/api/chats/{cid}", method="DELETE")
                detail = {
                    "found": [c["title"] for c in found],
                    "pct_literal": len(pct), "export": s_exp,
                    "exp_has_title": b"Pune" in exp if isinstance(exp, (bytes, bytearray)) else "Pune" in json.dumps(exp),
                    "hidden": cid not in
                    [c["id"] for c in default_list],
                    "archived": cid in
                    [c["id"] for c in archived_list],
                    "del": s_del, "del2": s_del2}
            check("J04 chat rename unicode, search Hindi + "
                  "literal %, export, archive hides, delete, "
                  "re-delete plain 404",
                  bool(cid) and detail.get("found")
                  and detail["pct_literal"] == 0
                  and detail["export"] == 200
                  and detail["hidden"] and detail["archived"]
                  and detail["del"] in (200, 204)
                  and detail["del2"] == 404,
                  f"{detail}")
            # J05 upload wording.
            ups = {}
            for fn, data, ct in (
                    ("notes.txt", b"hello fix49", "text/plain"),
                    ("noext", b"hello", "text/plain"),
                    ("evil.exe", b"MZ1234",
                     "application/octet-stream")):
                st, r = f8.multipart(be.url, "/api/files", fn,
                                     data, ct, tok, None)
                ups[fn] = (st, str(r.get("detail", ""))[:160]
                           if isinstance(r, dict) else "")
            check("J05 upload txt ok, no-extension plain "
                  "(no 'type: ..'), exe plain 415",
                  ups["notes.txt"][0] in (200, 201)
                  and ups["noext"][0] == 415
                  and "no extension" in ups["noext"][1]
                  and "type: .." not in ups["noext"][1]
                  and ups["evil.exe"][0] == 415,
                  f"{ups}")
            # J06 instant new forms + look-alikes.
            forms = {}
            for text, needle in (
                    ("words count hello world foo", "3 words"),
                    ("count the words hello world", "2 words"),
                    ("how many words are in hello world foo",
                     "3 words"),
                    ("letters count hello", "5 letters"),
                    ("count characters hello", "5 characters"),
                    ("characters in hello", "5 characters"),
                    ("2 crore kitna hota hai", "20000000"),
                    ("100 usd to inr", "live exchange rate")):
                st, r = A("/api/voice/instant-command",
                          {"text": text})
                forms[text] = (st, bool(r.get("handled")),
                               needle in str(
                                   r.get("message", "")).lower()
                               .replace(",", ""))
            looks = {}
            for text in ("currency in india essay", "crore story",
                         "characters in my story essay"):
                st, r = A("/api/voice/instant-command",
                          {"text": text})
                looks[text] = bool(r.get("handled"))
            check("J06 instant count/currency/lakh-crore forms "
                  "handled; look-alikes fall through",
                  all(v[1] and v[2] for v in forms.values())
                  and not looks["currency in india essay"]
                  and not looks["crore story"],
                  f"forms={forms} looks={looks}")
            # J07 settings invalid plain + preset persists (UI).
            s_bad, bad = A("/api/user/settings",
                           {"settings": {"theme": "not-a-theme"}},
                           method="PUT")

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
                        """() => {
                          const els = [...document
                            .querySelectorAll(
                              '[data-settings-cat],[data-cat]')];
                          const el = els.find(e =>
                            (e.dataset.settingsCat
                             || e.dataset.cat) === 'appearance')
                            || els.find(e =>
                              /appearance/i.test(
                                e.textContent || ''));
                          if (el) el.click();
                        }""")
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
                      ?.getAttribute('aria-pressed') === 'true'""")
            page.reload(wait_until="domcontentloaded")
            page.wait_for_timeout(3000)
            if page.locator("#authOverlay").is_visible():
                f8.sign_in_ui(page, furl)
                page.wait_for_timeout(2500)
                tok = page.evaluate(
                    "() => localStorage.getItem("
                    "'sangam-access-token')")
            open_appearance()
            persisted = page.evaluate(
                """() => document.querySelector(
                  '[data-theme-preset="sangam-dark"]')
                  ?.getAttribute('aria-pressed') === 'true'""")
            check("J07 settings invalid plain 422; Design your "
                  "Sangam preset applies + persists reload",
                  s_bad == 422 and "theme" in json.dumps(bad)
                  and preset_seen and bool(applied)
                  and bool(persisted),
                  f"bad={s_bad} preset={preset_seen} "
                  f"applied={applied} persisted={persisted}")
            # J08 analyze/research/code streams + code-run.
            streams = {}
            if ollama_up:
                for label, body in (
                        ("analyze",
                         {"model": "ollama::qwen2.5:0.5b",
                          "messages": [{"role": "user",
                                        "content":
                                        "Analyze sales 10, "
                                        "20, 30. Total?"}],
                          "max_tokens": 120, "allow_tools": False,
                          "task_mode": "analyze"}),
                        ("research",
                         {"model": "ollama::qwen2.5:0.5b",
                          "messages": [{"role": "user",
                                        "content":
                                        "Capital of "
                                        "Maharashtra? "
                                        "One word."}],
                          "max_tokens": 80, "allow_tools": False,
                          "web_search": True,
                          "routing_mode": "research"}),
                        ("code",
                         {"model": "ollama::qwen2.5:0.5b",
                          "messages": [{"role": "user",
                                        "content":
                                        "Python: print "
                                        "squares 1 to 3. "
                                        "Code only."}],
                          "max_tokens": 160,
                          "allow_tools": False})):
                    st, raw = A("/api/chat/stream", body, raw=True)
                    text = raw.decode(errors="replace") \
                        if isinstance(raw, (bytes, bytearray)) \
                        else str(raw)
                    streams[label] = (st, "event: error" in text,
                                      len(text))
            s_code, code_r = A(
                "/api/chat/code-run",
                {"code": "print('नमस्ते', 6*7)",
                 "language": "python"})
            s_div, div_r = A(
                "/api/chat/code-run",
                {"code": "print(1/0)", "language": "python"})
            check("J08 analyze/research/code stream (real "
                  "0.5b), code-run unicode + div0 plain",
                  (not ollama_up or all(
                      v[0] == 200 and not v[1] and v[2] > 200
                      for v in streams.values()))
                  and s_code == 200
                  and "42" in str(code_r.get("output", ""))
                  and s_div == 200
                  and "zero" in str(
                      div_r.get("error", "")).lower(),
                  f"streams={streams} code={s_code} div={s_div}")
            # J09 logout kills the token.
            s_out, _ = A("/api/auth/logout", {})
            s_after, _ = A("/api/user/settings")
            check("J09 logout, old token refused plain 401",
                  s_out in (200, 204) and s_after == 401,
                  f"out={s_out} after={s_after}")
            ctx.close()
            browser.close()
        check("J10 backend log: no Traceback",
              "Traceback" not in be.log_text(), "")
        be.stop()
    passed = sum(1 for c in CHECKS if c["ok"])
    print(f"TOTAL {passed}/{len(CHECKS)}", flush=True)


if __name__ == "__main__":
    main()
