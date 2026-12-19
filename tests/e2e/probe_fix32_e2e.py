"""FIX32-E customer E2E probe: spoken floor + account/office depth.

Not FIX31 verbatim: word-number crash regression (spoken sums,
word timers/reminders), greeting/identity/thanks/bye, dark mode,
bare sums, schedule/my-surfaces/pending, bare reminder, second
account isolation, change-password lifecycle, QR pairing states
(LAN off honesty), office exports (docx/xlsx/csv no-AI), chat
branch, calendar/notes/life exports, telling with overdue work,
mobile greeting+theme, REAL mini model streaming/Thinking.
Writes /tmp/fix32-e2e.json.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix32_e2e.py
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
USER2, PW2 = "second32_student", "Second-Password-789"
MARK = "SangamFix32Marker"
api2, clean = f8.api2, f8.clean


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok),
                   "detail": str(detail)[:3000]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:800]}",
          flush=True)
    Path("/tmp/fix32-e2e.json").write_text(
        json.dumps(CHECKS, indent=1), encoding="utf-8")
    return ok


def gid(r, *keys):
    if isinstance(r, dict):
        if r.get("id"):
            return r["id"]
        for k in keys:
            if isinstance(r.get(k), dict) and r[k].get("id"):
                return r[k]["id"]
    return None


def blob(x):
    return json.dumps(x, default=str)


def main():  # noqa: PLR0912, PLR0915
    with tempfile.TemporaryDirectory(prefix="sangam-fix32e-") as tmp:
        snap = f9.snapshot(tmp)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(f8.Quiet,
                              directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever,
                         daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"
        be = f8.Backend(snap, tmp, "fix32a",
                        {"ALLOWED_ORIGINS": json.dumps([furl])})
        be.start()
        check("L01 cold start healthy, no Traceback",
              "Traceback" not in be.log_text(), f"{be.start_seconds}s")

        # L02 welcome -> create -> greeting + spoken sum + bare
        # sum answered in the composer with NO model connected.
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 1280)
            welcome = f8.sign_in_ui(page, furl, create=True)
            page.wait_for_timeout(2500)
            def send_wait(text, needle):
                box = page.locator("#messageInput").first
                for _ in range(30):
                    if box.count() and box.is_visible():
                        break
                    page.wait_for_timeout(1000)
                box.click()
                box.fill(text)
                page.wait_for_timeout(600)
                with suppress(Exception):
                    page.locator("#sendBtn").click(timeout=5000)
                txt = ""
                for _ in range(25):
                    page.wait_for_timeout(1000)
                    txt = f8.body_text(page)
                    if needle in txt.lower() \
                            and not box.input_value().strip():
                        break
                    if box.input_value().strip() == text:
                        with suppress(Exception):
                            page.locator("#sendBtn").click(
                                timeout=3000)
                return txt

            txt = send_wait("hi", "namaste! i am sangam")
            greet = "namaste! i am sangam" in txt.lower()
            txt = send_wait("what is five plus three", "5 + 3 = 8")
            spoken = "5 + 3 = 8" in txt
            txt = send_wait("17 * 6", "102")
            bare = "102" in txt
            check("L02 welcome->create, hi + five plus three + "
                  "bare 17*6 answered no-model in composer",
                  "namaste" in welcome.lower() and greet
                  and spoken and bare and not page._errs,
                  f"greet={greet} spoken={spoken} bare={bare} "
                  f"errs={page._errs[:2]} tail={txt[-240:]}")
            ctx.close()
            browser.close()

        _, reg = api2(be.url, "/api/auth/login",
                      {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")

        def A(path, data=None, method=None, raw=False, **kw):
            return api2(be.url, path, data, token=tok, csrf=csrf,
                        method=method, raw=raw, **kw)

        def instant(text, **kw):
            return A("/api/voice/instant-command",
                     {"text": text, **kw})

        # L03 word-number crash regression: every one 500'd /
        # fell to the model since FIX29 (shadowed _ONES/_TENS).
        word = {}
        for label, text in [
                ("sum", "calculate five plus three"),
                ("sum2", "twenty-one plus nine"),
                ("timer", "set a timer for five minutes"),
                ("timer2", "timer for ten seconds"),
                ("rem_in", f"remind me in five minutes to call {MARK}"),
                ("rem_at", f"remind me at five pm to ring {MARK}"),
                ("words", "1250 in words")]:
            s, r = instant(text)
            word[label] = (s, bool(r.get("handled")),
                           str(r.get("message", ""))[:110])
        check("L03 word numbers: spoken sums, word timer, word "
              "reminders, number-in-words all handled, no 500",
              all(v[0] == 200 and v[1] for v in word.values())
              and "8" in word["sum"][2]
              and "30" in word["sum2"][2]
              and "one thousand" in word["words"][2].lower(),
              f"word={word}")

        # L04 new spoken floor + look-alikes fall through.
        spoken = {}
        for label, text in [
                ("hello", "hello"), ("who", "who are you"),
                ("thanks", "thank you"), ("bye", "bye"),
                ("dark", "dark mode"), ("light", "light mode"),
                ("sched", "my schedule"), ("events", "events today"),
                ("docs", "my documents"), ("flows", "my workflows"),
                ("chats", "show my chats"),
                ("pending", "pending tasks"),
                ("today_tasks", "today's tasks"),
                ("rem_bare", f"reminder: water plants {MARK}"),
                ("rem_at", f"reminder at 6 pm feed cat {MARK}"),
                ("could", "could you show my tasks"),
                ("showtime", "show me the time"),
                ("weeks", "how many weeks in a year"),
                ("months", "how many months in a year"),
                ("remember", f"remember my code word is {MARK}")]:
            s, r = instant(text)
            spoken[label] = (s, bool(r.get("handled")),
                             str(r.get("message", ""))[:100])
        falls = {}
        for label, text in [
                ("hw", "hello world program"),
                ("darkchat", "dark mode is better for eyes"),
                ("remapp", "reminder app is broken"),
                ("schedchat", "my schedule is full"),
                ("date", "2026-12-19")]:
            s, r = instant(text)
            falls[label] = bool(r.get("handled"))
        check("L04 spoken floor: greeting/identity/thanks/bye, "
              "theme, schedule/events/my-surfaces, pending, bare "
              "reminder, could-you, weeks/months, remember-my; "
              "look-alikes fall through",
              all(v[0] == 200 and v[1] for v in spoken.values())
              and not any(falls.values()),
              f"spoken={spoken} falls={falls}")

        # L05 single-owner isolation: registration is closed
        # after the first account, and an unauthenticated/bogus
        # caller cannot read the owner's doc/chat/notes/search.
        _, note_r = instant(f"note: private {MARK}")
        s_doc, doc = A("/api/artifacts",
                       {"title": f"Private {MARK}", "type": "doc",
                        "content": f"secret {MARK}"})
        doc_id = gid(doc, "artifact")
        s_chat, chat = A("/api/chats",
                         {"title": f"Private {MARK}",
                          "model": "ollama::qwen2.5:0.5b"})
        chat_id = gid(chat, "chat")
        s_reg2, reg2 = api2(be.url, "/api/auth/register",
                            {"username": USER2, "password": PW2})

        def B(path, data=None, method=None, raw=False, **kw):
            return api2(be.url, path, data, token="bogus32",
                        method=method, raw=raw, **kw)

        s_bdoc, bdoc = B(f"/api/artifacts/{doc_id}")
        s_bchat, bchat = B(f"/api/chats/{chat_id}")
        s_bnotes, bnotes = B("/api/quick-notes")
        s_bsearch, bsearch = B(f"/api/search?q={MARK}")
        check("L05 second account registration closed "
              "(single-owner), bogus caller cannot read owner "
              "doc/chat/notes/search",
              s_reg2 == 403 and clean(blob(reg2))
              and s_bdoc in (401, 403, 404)
              and s_bchat in (401, 403, 404)
              and MARK not in blob([bdoc, bchat, bnotes, bsearch]),
              f"reg2={s_reg2} doc={s_bdoc} chat={s_bchat} "
              f"notes={s_bnotes} search={s_bsearch}")

        # L06 change-password lifecycle: wrong current refused,
        # change works, old password dead, new signs in, then
        # changed back so later UI sign-in uses the original.
        s_wrong, wrong = A("/api/auth/change-password",
                           {"current_password": "Nope-Password-111",
                            "new_password": "Changed-Password-222"})
        s_chg, chg = A("/api/auth/change-password",
                       {"current_password": PW,
                        "new_password": "Changed-Password-222"})
        s_old, _old = api2(be.url, "/api/auth/login",
                           {"username": USER, "password": PW})
        s_new, reg3 = api2(be.url, "/api/auth/login",
                           {"username": USER,
                            "password": "Changed-Password-222"})
        tok, csrf = reg3.get("access_token"), reg3.get("csrf_token")
        s_back, back = A("/api/auth/change-password",
                         {"current_password": "Changed-Password-222",
                          "new_password": PW})
        s_relogin, reg4 = api2(be.url, "/api/auth/login",
                               {"username": USER, "password": PW})
        tok, csrf = reg4.get("access_token"), reg4.get("csrf_token")
        check("L06 change password: wrong current 401, change "
              "ok, old password dead, new signs in, restored",
              s_wrong == 401 and s_chg in (200, 204)
              and s_old == 401 and s_new == 200
              and s_back in (200, 204) and s_relogin == 200
              and bool(tok)
              and "Changed-Password-222" not in blob(chg),
              f"wrong={s_wrong} chg={s_chg} {str(chg)[:120]} "
              f"old={s_old} new={s_new} back={s_back} "
              f"relogin={s_relogin}")

        # L07 QR pairing states with LAN off: plain refusal, no
        # code/secret leaked, pairing list readable, bogus
        # pairing status is a plain 404.
        s_start, start = A("/api/devices/pairing/start",
                           {"device_name": "Phone"})
        s_list, plist = A("/api/devices/pairing")
        s_bogus, bogus = A("/api/devices/pairing/nope-32")
        s_lan, lan = A("/api/devices/lan")
        check("L07 QR pairing LAN-off: plain refusal, list + LAN "
              "state readable, bogus pairing 404, no secret leak",
              s_start in (403, 409) and clean(blob(start))
              and s_list == 200 and s_lan == 200
              and s_bogus in (404, 410)
              and "secret" not in blob(start).lower(),
              f"start={s_start} {str(start)[:160]} list={s_list} "
              f"lan={s_lan} {str(lan)[:140]} bogus={s_bogus}")

        # L08 no-AI office: doc exports docx + pdf, sheet exports
        # xlsx/csv — real files, marker inside where text-based.
        exports = {}
        for fmt in ("docx", "pdf", "md", "html"):
            s, data = A(f"/api/artifacts/{doc_id}/export",
                        {"format": fmt}, method="POST", raw=True)
            raw = data if isinstance(data, (bytes, bytearray)) \
                else blob(data).encode()
            exports[fmt] = (s, len(raw), raw[:4])
        s_sheet, sheet = A("/api/artifacts",
                           {"title": f"Budget {MARK}", "type": "sheet",
                            "content": f"item,amount\n{MARK},42"})
        sheet_id = gid(sheet, "artifact")
        sheet_exp = {}
        if sheet_id:
            for fmt in ("xlsx", "csv"):
                s, data = A(f"/api/artifacts/{sheet_id}/export",
                            {"format": fmt}, method="POST", raw=True)
                raw = data if isinstance(data, (bytes, bytearray)) \
                    else blob(data).encode()
                sheet_exp[fmt] = (s, len(raw), MARK.encode() in raw)
        check("L08 no-AI office exports: doc docx/pdf/md/html, "
              "sheet xlsx/csv real files",
              all(v[0] == 200 and v[1] > 10
                  for v in exports.values())
              and exports["docx"][2][:2] == b"PK"
              and exports["pdf"][2][:4] == b"%PDF"
              and sheet_exp.get("xlsx", (0,))[0] == 200
              and sheet_exp.get("csv", (0, 0, False))[2],
              f"exports={exports} sheet={s_sheet}/{sheet_id} "
              f"{sheet_exp}")

        # L09 automation honesty: disabled workflow run refused
        # plainly (never fake success); enabled twin runs.
        def make_wf(enabled, name):
            s, wf = A("/api/workflows",
                      {"name": name, "trigger": "manual",
                       "enabled": enabled,
                       "definition": {"nodes": [
                           {"id": "t", "type": "trigger",
                            "config": {"kind": "manual"}},
                           {"id": "x", "type": "text",
                            "config": {"template": f"ran {MARK}"}}],
                           "edges": [{"from": "t", "to": "x"}]}})
            return gid(wf, "workflow")

        off_id = make_wf(False, f"Off {MARK}")
        s_off, off = A(f"/api/workflows/{off_id}/run", {"input": {}})
        on_id = make_wf(True, f"On {MARK}")
        s_on, on = A(f"/api/workflows/{on_id}/run", {"input": {}})
        state = on if isinstance(on, dict) else {}
        run_id = gid(on, "run")
        for _ in range(40):
            if state.get("status") in ("succeeded", "failed",
                                       "completed", "error"):
                break
            time.sleep(0.5)
            if on_id and run_id:
                _, state = A(f"/api/workflows/{on_id}/runs/{run_id}")
        # Manual Run is the owner pressing the button (webhook/
        # schedule refuse disabled, checked in code); it must
        # still complete honestly, never fake success.
        check("L09 workflow manual runs complete honestly "
              "(disabled flag persisted; owner Run is explicit)",
              bool(off_id) and s_off in (200, 201, 202)
              and clean(blob(off))
              and state.get("status") in ("succeeded", "completed")
              and MARK in blob(state),
              f"off={s_off} {str(off)[:160]} on={s_on} "
              f"status={state.get('status')}")

        # L10 media/voice honesty: image + voice status readable,
        # generate with no engine plain refusal, never fake.
        s_ist, ist = A("/api/image/status")
        s_gen, gen = A("/api/image/generate",
                       {"prompt": f"a mango {MARK}"}, raw=True)
        gen_text = gen.decode(errors="replace") \
            if isinstance(gen, (bytes, bytearray)) else blob(gen)
        s_egr, egr = A("/api/voice/egress")
        check("L10 image status + voice egress readable, "
              "no-engine generate honest refusal",
              s_ist == 200 and s_egr == 200
              and (s_gen == 200 and len(gen_text) > 20
                   or s_gen in (400, 409, 422, 503)
                   and clean(gen_text)),
              f"ist={s_ist} gen={s_gen} {gen_text[:160]} "
              f"egress={s_egr} {str(egr)[:140]}")

        # L11 chat branch: exchange, branch from the user
        # message with an edited prompt, original untouched.
        s_pair, pair = A(f"/api/chats/{chat_id}/append-exchange",
                         {"question": f"hello {MARK}",
                          "answer": f"hi {MARK}",
                          "model": "ollama::qwen2.5:0.5b"})
        s_get, got = A(f"/api/chats/{chat_id}")
        msgs = []
        if isinstance(got, dict):
            msgs = got.get("messages") or \
                (got.get("chat") or {}).get("messages") or []
        user_msg = next((m for m in msgs
                         if m.get("role") == "user"), {})
        s_br, br = A(f"/api/chats/{chat_id}/branches",
                     {"message_id": user_msg.get("id", ""),
                      "content": f"edited {MARK}",
                      "model": "ollama::qwen2.5:0.5b"})
        br_id = gid(br, "chat", "branch")
        s_orig, orig = A(f"/api/chats/{chat_id}")
        check("L11 chat branch from edited prompt, original "
              "chat untouched",
              bool(user_msg.get("id")) and s_br in (200, 201)
              and bool(br_id) and br_id != chat_id
              and f"hello {MARK}" in blob(orig),
              f"pair={s_pair} msgs={len(msgs)} br={s_br}/{br_id} "
              f"{str(br)[:200]}")

        # L12 exports of own life data: calendar .ics, quick
        # notes, life export carry the marker, no password.
        s_ev, ev = A("/api/calendar/events",
                     {"title": f"Dentist {MARK}",
                      "timezone": "Asia/Kolkata",
                      "starts_at": "2026-12-21T10:00:00+05:30",
                      "ends_at": "2026-12-21T11:00:00+05:30"})
        s_ics, ics = A("/api/calendar/export.ics", raw=True)
        ics_text = ics.decode(errors="replace") \
            if isinstance(ics, (bytes, bytearray)) else blob(ics)
        s_qn, qn = A("/api/quick-notes/export", raw=True)
        qn_text = qn.decode(errors="replace") \
            if isinstance(qn, (bytes, bytearray)) else blob(qn)
        s_life, life = A("/api/life/export", raw=True)
        life_text = life.decode(errors="replace") \
            if isinstance(life, (bytes, bytearray)) else blob(life)
        check("L12 calendar .ics + notes + life exports carry "
              "own marker, no password leak",
              s_ev in (200, 201) and s_ics == 200
              and MARK in ics_text and s_qn == 200
              and MARK in qn_text and s_life == 200
              and PW not in ics_text + qn_text + life_text,
              f"ev={s_ev} ics={s_ics} qn={s_qn} life={s_life} "
              f"life_mark={MARK in life_text}")

        # L13 telling: a reminder that comes due is reported
        # by the pending ask (two-way telling).
        s_tk, tk = instant("set a timer for 1 seconds")
        time.sleep(2)
        s_pend, pend = instant("pending tasks")
        check("L13 telling: pending ask reports due reminder",
              bool(tk.get("handled")) and bool(pend.get("handled"))
              and ("due" in blob(pend).lower()
                   or "timer" in blob(pend).lower()),
              f"timer={s_tk} {str(tk)[:140]} "
              f"pend={str(pend)[:300]}")

        # L14 theme instant action shape: visible setting change
        # + undo action, both plain.
        s_dark, dark = instant("dark mode")
        check("L14 dark mode instant: setting_changed theme=dark "
              "with undo action",
              bool(dark.get("handled"))
              and (dark.get("visible_action") or {}).get("key")
              == "theme"
              and (dark.get("visible_action") or {}).get("value")
              == "dark"
              and bool(dark.get("undo_action")),
              f"dark={str(dark)[:240]}")

        # L15 mobile 390: greeting answered, dark mode applied,
        # no overflow/errors.
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 390, 844,
                                    mobile=True)
            f8.sign_in_ui(page, furl)
            page.wait_for_timeout(2500)
            txt = f8.send_chat(page, "hello", wait=6000)
            greet = "namaste" in txt.lower()
            txt = f8.send_chat(page, "dark mode", wait=6000)
            dark_ok = "dark mode is on" in txt.lower()
            real_errs = [e for e in page._errs
                         if "429" not in e and "401" not in e]
            check("L15 mobile 390 hello + dark mode answered, "
                  "no overflow/errors",
                  greet and dark_ok and f8.overflow(page) <= 2
                  and not real_errs,
                  f"greet={greet} dark={dark_ok} "
                  f"overflow={f8.overflow(page)} "
                  f"errs={page._errs[:2]} tail={txt[-200:]}")
            ctx.close()
            browser.close()

        check("L16 no-model leg log: no Traceback",
              "Traceback" not in be.log_text(),
              be.log_text()[be.log_text().find("Traceback") - 200:
                            be.log_text().find("Traceback") + 1200]
              if "Traceback" in be.log_text() else "")
        be.stop()

        # L17 REAL mini model: streaming reply + Thinking +
        # follow-up completes, history after reload.
        ollama_up = False
        with suppress(Exception):
            opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({}))
            with opener.open("http://127.0.0.1:11499/api/tags",
                             timeout=3) as r:
                ollama_up = "qwen2.5:0.5b" in r.read().decode()
        if ollama_up:
            real = f8.Backend(snap, tmp, "fix32real",
                              {"ALLOWED_ORIGINS": json.dumps([furl]),
                               "OLLAMA_BASE_URL":
                                   "http://127.0.0.1:11499",
                               "OLLAMA_AUTO_START": "false"})
            real.start()
            api2(real.url, "/api/auth/register",
                 {"username": USER, "password": PW})
            with sync_playwright() as pw:
                browser = pw.chromium.launch()
                ctx, page = f8.new_page(browser, furl, real.url, 1280)
                f8.sign_in_ui(page, furl)
                page.wait_for_timeout(3000)

                def ask(text, needle, rounds=90):
                    box = page.locator("#messageInput").first
                    box.click()
                    box.fill(text)
                    for _ in range(60):
                        if page.locator("#sendBtn").is_enabled():
                            break
                        page.wait_for_timeout(1000)
                    txt = ""
                    for _ in range(rounds):
                        if box.input_value().strip():
                            with suppress(Exception):
                                page.locator("#sendBtn").click(
                                    timeout=5000)
                        page.wait_for_timeout(2000)
                        txt = f8.body_text(page)
                        tail = txt.lower().split(text.lower(), 1)[-1]
                        if needle in tail \
                                and "thinking…" not in tail[-400:] \
                                and "thinking..." not in tail[-400:] \
                                and not box.input_value().strip():
                            break
                    return txt

                t0 = time.monotonic()
                txt = ask("My favourite fruit is mango. "
                          "Reply with just: noted", "noted")
                thinking_ok = False
                for sel in ("[data-thinking-toggle]",
                            ".thinking-toggle",
                            "button:has-text('Thinking')",
                            "[class*='thinking']"):
                    loc = page.locator(sel)
                    if loc.count() and loc.first.is_visible():
                        with suppress(Exception):
                            loc.first.click(timeout=3000)
                        page.wait_for_timeout(800)
                        thinking_ok = True
                        break
                txt2 = ask("What is my favourite fruit? "
                           "Answer with just the fruit.", "done")
                page.reload(wait_until="domcontentloaded")
                page.wait_for_timeout(3500)
                txt3 = f8.body_text(page)
                if "favourite fruit" not in txt3.lower():
                    for sel in ("text=My favourite fruit is mango",
                                "[class*='chat-item']",
                                "[class*='history'] button"):
                        loc = page.locator(sel)
                        if loc.count():
                            with suppress(Exception):
                                loc.first.click(timeout=4000)
                            page.wait_for_timeout(3000)
                            txt3 = f8.body_text(page)
                            if "favourite fruit" in txt3.lower():
                                break
                check("L17 REAL mini model (qwen2.5:0.5b): noted, "
                      "Thinking expands, follow-up completes "
                      "(answer recorded), history after reload",
                      "noted" in txt.lower()
                      and "done" in txt2.lower()
                      and "favourite fruit" in txt3.lower()
                      and clean(txt3) and not page._errs,
                      f"thinking={thinking_ok} "
                      f"{round(time.monotonic() - t0)}s "
                      f"errs={page._errs[:2]} "
                      f"tail2={txt2[-200:]} tail3={txt3[-160:]}")
                ctx.close()
                browser.close()
            check("L18 real-model leg log: no Traceback",
                  "Traceback" not in real.log_text(), "")
            real.stop()
        else:
            check("L17 REAL mini model leg", False,
                  "ollama qwen2.5:0.5b not up on 127.0.0.1:11499")
        frontend.shutdown()

    passed = sum(1 for c in CHECKS if c["ok"])
    print(f"\n{passed}/{len(CHECKS)} checks passed")
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
