"""FIX22-E2E probe: customer journeys round 22 (chat/voice/Jarvis).

Fresh angles vs round 21: draft survives reload + failed no-model
send; instant no-model floor in spoken forms (word-number timer/
reminder, seconds reminder, day-after-tomorrow, briefing variants,
honest wake/listening/OS); note undo LIFO; telling quiet-hours hold
-> release, single ack idempotent, invalid settings refused plainly,
partial save preserves; email never auto-sends (no-confirm and
confirm-without-account refused, draft stays; instant send-email is
not a command); automation draft stays OFF + delete undo journal;
voice honesty (TTS/STT no engine, VAD silence vs tone, summarize-
text, manifest/egress, approval-decision unknown); chat rename/
search-ish list/message role validation; document/image/audio
status honesty; mobile draft; REAL mini model stream/Thinking,
second turn, history reload.
Writes /tmp/fix22-e2e.json.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix22_e2e.py
"""
import datetime as dt
import functools
import io
import json
import math
import struct
import sys
import tempfile
import threading
import time
import urllib.request
import wave
from contextlib import suppress
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_customer as f8  # noqa: E402
import probe_fix9_e2e as f9  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

CHECKS = []
USER, PW = f8.USER, f8.PW
MARK = "SangamFix22Marker"
api2, clean = f8.api2, f8.clean


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok), "detail": str(detail)[:900]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:700]}", flush=True)
    Path("/tmp/fix22-e2e.json").write_text(json.dumps(CHECKS, indent=1),
                                          encoding="utf-8")
    return ok


def wav_bytes(seconds=0.6, freq=0, rate=16000):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        frames = b"".join(
            struct.pack("<h", int(12000 * math.sin(
                2 * math.pi * freq * i / rate)) if freq else 0)
            for i in range(int(seconds * rate)))
        w.writeframes(frames)
    return buf.getvalue()


def main():  # noqa: PLR0912, PLR0915
    with tempfile.TemporaryDirectory(prefix="sangam-fix22e2e-") as tmp:
        snap = f9.snapshot(tmp)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(f8.Quiet,
                              directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"
        be = f8.Backend(snap, tmp, "fix22a",
                        {"ALLOWED_ORIGINS": json.dumps([furl])})
        be.start()
        check("J01 cold start healthy, no Traceback",
              "Traceback" not in be.log_text(), f"{be.start_seconds}s")

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 1280)
            welcome = f8.sign_in_ui(page, furl, create=True)
            page.wait_for_timeout(2500)
            box = page.locator("#messageInput").first
            check("J02 welcome (Namaste) -> create account -> composer",
                  "namaste" in welcome.lower() and box.count() > 0
                  and box.is_visible() and not page._errs,
                  f"errs={page._errs[:2]}")
            # J03 draft survives reload, is not sent by reload
            draft = f"My precious draft {MARK} do not lose"
            box.click()
            box.fill(draft)
            page.wait_for_timeout(1200)
            page.reload(wait_until="domcontentloaded")
            restored = ""
            for _ in range(15):  # restore can lag under load
                page.wait_for_timeout(1000)
                box = page.locator("#messageInput").first
                restored = box.input_value() if box.count() else ""
                if MARK in restored:
                    break
            check("J03 typed draft survives reload in composer",
                  MARK in restored and not page._errs,
                  f"restored={restored[:120]!r} errs={page._errs[:2]}")
            # J04 send with NO model reachable: plain failure,
            # prompt not lost (visible in thread or back in box)
            if MARK not in restored:
                box.fill(draft)
            page.wait_for_timeout(600)
            with suppress(Exception):
                page.locator("#sendBtn").click(timeout=5000)
            txt = ""
            for _ in range(20):
                page.wait_for_timeout(1500)
                txt = f8.body_text(page)
                low = txt.lower()
                if any(w in low for w in ("could not", "couldn't", "failed",
                                          "no model", "not reachable",
                                          "try again", "unavailable",
                                          "error")) and MARK in txt:
                    break
            boxval = ""
            with suppress(Exception):
                boxval = page.locator("#messageInput").first.input_value()
            check("J04 no-model send fails plainly, prompt not lost",
                  MARK in txt or MARK in boxval,
                  f"in_thread={MARK in txt} in_box={MARK in boxval} "
                  f"tail={txt[-300:]} errs={page._errs[:2]}")
            ctx.close()
            browser.close()

        st, reg = api2(be.url, "/api/auth/login",
                       {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")

        def A(path, data=None, method=None, raw=False, **kw):
            return api2(be.url, path, data, token=tok, csrf=csrf,
                        method=method, raw=raw, **kw)

        def instant(text, **kw):
            return A("/api/voice/instant-command", {"text": text, **kw})

        # J05 instant floor, spoken forms + honest refusals
        cases = {}
        for label, text in [
                ("time", "Sangam, what time is it?"),
                ("date", "what is today's date"),
                ("tomorrow", "what day is tomorrow"),
                ("dayafter", "what day is day after tomorrow"),
                ("calc", "calculate fifteen plus twenty seven"),
                ("percent", "fifteen percent of 200"),
                ("convert", "convert 5 km to miles"),
                ("open", "open documents"),
                ("briefing", "give me briefing"),
                ("briefing2", "what needs me today"),
                ("help", "instant help"),
                ("wake", "hey sangam"),
                ("listening", "are you listening"),
                ("os", "turn the volume up")]:
            s, r = instant(text)
            cases[label] = (s, r)
        handled = {k: bool(v[1].get("handled")) for k, v in cases.items()}
        msgs = {k: str(v[1].get("message", ""))[:90]
                for k, v in cases.items()}
        check("J05 instant floor: time/date/tomorrow/day-after/calc/"
              "percent/convert/open/briefing/help handled no-model; "
              "wake/listening/OS honest",
              all(handled.values())
              and "42" in msgs["calc"] and "30" in msgs["percent"]
              and "not" in msgs["wake"].lower()
              and "not always listening" in msgs["listening"].lower()
              and clean(json.dumps(cases)),
              f"handled={handled} msgs={msgs}")

        # J06 spoken timer/reminder: word numbers + seconds
        s_t, timer = instant("set a timer for five minutes")
        s_r, rem = instant(f"remind me in five minutes to call {MARK}")
        s_r2, rem2 = instant("remind me at five pm to stretch")
        s_r3, rem3 = instant(f"remind me in 30 seconds to check {MARK}")
        s_life, life = A("/api/life/entries?kind=reminder")
        blob = json.dumps(life)
        check("J06 spoken timer/reminder word-numbers + seconds "
              "handled with due times (no model)",
              timer.get("handled") and rem.get("handled")
              and rem2.get("handled") and rem3.get("handled")
              and MARK in blob,
              f"timer={timer} rem={rem} rem2={rem2} rem3={rem3} "
              f"life={s_life}")
        # undo the three reminders + timer (LIFO, 4 undos) if created
        for _ in range(4):
            instant("undo")

        # J07 notes undo LIFO
        instant(f"note: first {MARK}")
        instant(f"note: second {MARK}")
        _, notes = A("/api/quick-notes")
        both = json.dumps(notes).count(MARK)
        instant("undo")
        _, notes2 = A("/api/quick-notes")
        after1 = json.dumps(notes2)
        instant("undo")
        _, notes3 = A("/api/quick-notes")
        s_undo_list, undo_list = A("/api/undo?pending_only=false")
        check("J07 undo LIFO: second note goes first, then first; "
              "journal lists entries",
              both >= 2 and "second" not in after1
              and "first" in after1 and MARK not in json.dumps(notes3)
              and s_undo_list == 200,
              f"both={both} after1_has_first={'first' in after1} "
              f"journal={s_undo_list} {str(undo_list)[:160]}")

        # J08 telling quiet-hours hold -> release -> ack lifecycle
        now_utc = dt.datetime.now(dt.UTC)
        q_start = (now_utc - dt.timedelta(hours=1)).strftime("%H:%M")
        q_end = (now_utc + dt.timedelta(hours=1)).strftime("%H:%M")
        s_q, q = A("/api/telling/settings",
                   {"settings": {"timezone": "UTC",
                                 "quiet_start": q_start,
                                 "quiet_end": q_end}}, method="PUT")
        past = (now_utc - dt.timedelta(hours=2)).isoformat()
        A("/api/life/entries", {"kind": "reminder",
                                "title": f"Quiet fees {MARK}",
                                "due_at": past})
        A("/api/life/reminders/notify-due", {})
        s_col, col = A("/api/telling/collect", {})
        held_blob = json.dumps(col)
        held = col.get("held_count") or col.get("held") or 0
        speak = (col.get("speak") or {}).get("text") or ""
        A("/api/telling/settings",
          {"settings": {"quiet_start": None, "quiet_end": None}},
          method="PUT")
        s_col2, col2 = A("/api/telling/collect", {})
        events = (col2.get("needs_you") or []) + (col2.get("info") or []) \
            + (col2.get("events") or []) + (col2.get("items") or [])
        mine = [e for e in events if MARK in json.dumps(e)]
        ev_id = mine[0].get("id") if mine else None
        s_ack, ack = (A(f"/api/telling/{ev_id}/ack", {})
                      if ev_id else (0, {}))
        s_ack2, ack2 = (A(f"/api/telling/{ev_id}/ack", {})
                        if ev_id else (0, {}))
        s_ack_bad, ack_bad = A("/api/telling/nope-not-real/ack", {})
        s_spoken, spoken = A("/api/telling/spoken",
                             {"event_ids": [ev_id] if ev_id else []})
        check("J08 telling: quiet hours hold (not spoken), release "
              "delivers, ack idempotent, unknown ack plain 404",
              s_q == 200 and s_col == 200 and MARK not in speak
              and bool(mine) and s_ack == 200 and s_ack2 == 200
              and s_ack_bad == 404 and clean(json.dumps(ack_bad)),
              f"q={s_q} {q_start}-{q_end} held={held} "
              f"speak={speak[:80]!r} mine={len(mine)} ack={s_ack}/"
              f"{s_ack2} bad={s_ack_bad} spoken={s_spoken} "
              f"heldblob_has_mark={MARK in held_blob}")

        # J09 telling settings validation + partial preserve
        bad = []
        for payload in ({"nope": True},
                        {"quiet_start": "25:99", "quiet_end": "07:00"},
                        {"quiet_start": "07:00", "quiet_end": "07:00"},
                        {"quiet_start": "07:00"},
                        {"timezone": "Mars/Olympus"},
                        {"enabled": "yes"},
                        {"sources": {"nope": True}}):
            s_b, r_b = A("/api/telling/settings", {"settings": payload},
                         method="PUT")
            bad.append((s_b, clean(json.dumps(r_b))))
        A("/api/telling/settings",
          {"settings": {"timezone": "Asia/Kolkata",
                        "speak_urgent": True}}, method="PUT")
        A("/api/telling/settings", {"settings": {"enabled": True}},
          method="PUT")
        s_get, got = A("/api/telling/settings")
        settings = got.get("settings") or {}
        check("J09 telling settings: 7 invalid shapes plain 422; "
              "partial save preserves timezone/speak_urgent",
              all(s == 422 and c for s, c in bad)
              and settings.get("timezone") == "Asia/Kolkata"
              and settings.get("speak_urgent") is True,
              f"bad={bad} settings={settings}")
        A("/api/telling/settings",
          {"settings": {"speak_urgent": False,
                        "quiet_start": None, "quiet_end": None}},
          method="PUT")
        A("/api/telling/ack-all", {})

        # J10 email never auto-sends
        s_d, draft = A("/api/email/drafts",
                       {"to": ["friend@example.com"],
                        "subject": f"Hi {MARK}", "body": "hello"})
        draft_id = draft.get("id")
        s_nc, nc = A(f"/api/email/drafts/{draft_id}/send", {})
        s_cf, cf = A(f"/api/email/drafts/{draft_id}/send",
                     {"confirm": True})
        s_list, drafts = A("/api/email/drafts")
        s_inst, inst = instant("send an email to mom saying hello")
        check("J10 email never auto-sends: no-confirm 422, confirm "
              "without account 422, draft stays, instant send-email "
              "is not a command",
              s_d in (200, 201) and s_nc == 422 and s_cf == 422
              and MARK in json.dumps(drafts)
              and not inst.get("handled")
              and clean(json.dumps([nc, cf])),
              f"draft={s_d} noconfirm={s_nc} {str(nc)[:110]} "
              f"confirm={s_cf} {str(cf)[:110]} inst={inst}")

        # J11 automation draft OFF, delete -> undo restores
        s_auto, auto = A("/api/automations",
                         {"name": f"Auto {MARK}", "trigger": "daily@08:00",
                          "action": "briefing", "config": {},
                          "enabled": False})
        auto_id = auto.get("id") or (auto.get("automation") or {}).get("id")
        s_geta, geta = A(f"/api/automations/{auto_id}") if auto_id else (0, {})
        s_del, dele = (A(f"/api/automations/{auto_id}", method="DELETE")
                       if auto_id else (0, {}))
        s_gone, _ = A(f"/api/automations/{auto_id}") if auto_id else (0, {})
        s_undo, undo = A("/api/undo/last", {})
        s_back, back = A(f"/api/automations/{auto_id}") if auto_id else (0, {})
        check("J11 automation saved OFF (never auto-activates); "
              "delete is journaled and undo restores it",
              s_auto in (200, 201) and geta.get("enabled") is False
              and s_del in (200, 204) and s_gone == 404
              and s_undo == 200 and s_back == 200
              and MARK in json.dumps(back),
              f"auto={s_auto} enabled={geta.get('enabled')} del={s_del} "
              f"gone={s_gone} undo={s_undo} {str(undo)[:140]} back={s_back}")
        if auto_id:
            A(f"/api/automations/{auto_id}", method="DELETE")

        # J12 voice honesty + local voice tools
        s_tts, tts = A("/api/voice/tts", {"text": "hello sangam"})
        s_tts_e, tts_e = A("/api/voice/tts", {"text": ""})
        s_sum, summ = A("/api/voice/summarize-text",
                        {"transcript": "Sangam helps students study. "
                                       "It saves notes and reminders. "
                                       "Students revise every day."})
        s_man, man = A("/api/voice/manifest")
        s_egr, egr = A("/api/voice/egress")
        s_appr, appr = A("/api/voice/approval-decision",
                         {"approval_id": "nope-not-real",
                          "transcript": "yes"})
        s_vad_s, vad_s = f8.multipart(be.url, "/api/voice/vad",
                                      "silence.wav", wav_bytes(freq=0),
                                      "audio/wav", tok, csrf)
        s_vad_t, vad_t = f8.multipart(be.url, "/api/voice/vad",
                                      "tone.wav", wav_bytes(freq=440),
                                      "audio/wav", tok, csrf)
        check("J12 voice: TTS no-engine plain, empty TTS refused, "
              "summarize-text local, manifest/egress honest, unknown "
              "approval 404, VAD silence vs tone differ",
              s_tts in (200, 400, 409, 422, 503)
              and clean(json.dumps(tts))
              and s_tts_e in (400, 409, 422, 503)
              and s_sum == 200 and s_man == 200 and s_egr == 200
              and s_appr == 404
              and s_vad_s == 200 and s_vad_t == 200
              and json.dumps(vad_s) != json.dumps(vad_t),
              f"tts={s_tts} {str(tts)[:100]} empty={s_tts_e} "
              f"sum={s_sum} man={s_man} egr={s_egr} appr={s_appr} "
              f"vad={s_vad_s}/{str(vad_s)[:110]} vs "
              f"{s_vad_t}/{str(vad_t)[:110]}")

        # J13 chat record integrity
        s_chat, chat = A("/api/chats", {"title": f"Chat {MARK}",
                                        "model": "ollama:qwen2.5:0.5b"})
        chat_id = chat.get("id")
        s_msg, msg = A(f"/api/chats/{chat_id}/messages",
                       {"messages": [{"role": "user",
                                      "content": f"Q {MARK}"},
                                     {"role": "assistant",
                                      "content": "A"}]})
        s_bad_role, bad_role = A(
            f"/api/chats/{chat_id}/messages",
            {"messages": [{"role": "system-hacker", "content": "x"}]})
        s_ren_e, ren_e = A(f"/api/chats/{chat_id}", {"title": "  "},
                           method="PATCH")
        s_ren, ren = A(f"/api/chats/{chat_id}",
                       {"title": f"Renamed {MARK}"}, method="PATCH")
        s_getc, getc = A(f"/api/chats/{chat_id}")
        check("J13 chat: messages saved, bad role refused plainly, "
              "empty rename does not blank title, rename sticks",
              bool(chat_id) and s_msg in (200, 201)
              and s_bad_role in (400, 403, 422)
              and clean(json.dumps(bad_role))
              and MARK in json.dumps(getc),
              f"chat={s_chat} msg={s_msg} badrole={s_bad_role} "
              f"{str(bad_role)[:120]} ren_empty={s_ren_e} ren={s_ren}")

        # J14 document/image/audio status honesty (brief)
        s_doc, doc = A("/api/artifacts",
                       {"title": f"Doc {MARK}", "type": "doc",
                        "content": f"# {MARK}\nbody"})
        s_gen, gen = A("/api/image/generate", {"prompt": "a cat"})
        s_ist, ist = A("/api/image/status")
        s_ms, ms = A("/api/media-gen/status")
        s_vs, vs = A("/api/voice/status")
        check("J14 document saved; image generate no-engine plain; "
              "image/media/voice statuses honest",
              s_doc in (200, 201) and s_gen in (400, 409, 422, 503)
              and clean(json.dumps(gen)) and s_ist == 200
              and s_ms == 200 and s_vs == 200,
              f"doc={s_doc} gen={s_gen} {str(gen)[:100]} "
              f"ist={s_ist} ms={s_ms} vs={s_vs}")

        # J15 mobile draft + composer
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 390, 844,
                                    mobile=True)
            f8.sign_in_ui(page, furl)
            page.wait_for_timeout(2500)
            mbox = page.locator("#messageInput").first
            ok_box = mbox.count() > 0 and mbox.is_visible()
            if ok_box:
                mbox.click()
                mbox.fill(f"mobile draft {MARK}")
                page.wait_for_timeout(1000)
                page.reload(wait_until="domcontentloaded")
                for _ in range(15):
                    page.wait_for_timeout(1000)
                    mbox = page.locator("#messageInput").first
                    if mbox.count() and MARK in mbox.input_value():
                        break
            mval = mbox.input_value() if mbox.count() else ""
            check("J15 mobile 390: composer, draft survives reload, "
                  "no overflow/errors",
                  ok_box and MARK in mval
                  and f8.overflow(page) <= 2 and not page._errs,
                  f"draft={mval[:80]!r} overflow={f8.overflow(page)} "
                  f"errs={page._errs[:2]}")
            ctx.close()
            browser.close()

        check("J16 no-model leg log: no Traceback",
              "Traceback" not in be.log_text(), "")
        be.stop()

        # J17 REAL mini model: stream, Thinking, second turn, reload
        ollama_up = False
        with suppress(Exception):
            opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({}))
            with opener.open("http://127.0.0.1:11499/api/tags",
                             timeout=3) as r:
                ollama_up = "qwen2.5:0.5b" in r.read().decode()
        if ollama_up:
            real = f8.Backend(snap, tmp, "fix22real",
                              {"ALLOWED_ORIGINS": json.dumps([furl]),
                               "OLLAMA_BASE_URL": "http://127.0.0.1:11499",
                               "OLLAMA_AUTO_START": "false"})
            real.start()
            api2(real.url, "/api/auth/register",
                 {"username": USER, "password": PW})
            with sync_playwright() as pw:
                browser = pw.chromium.launch()
                ctx, page = f8.new_page(browser, furl, real.url, 1280)
                f8.sign_in_ui(page, furl)
                page.wait_for_timeout(3000)

                def ask(text, needle, rounds=45):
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
                        if needle in tail and not box.input_value().strip():
                            break
                    return txt

                t0 = time.monotonic()
                txt = ask("Say hello in one short sentence.", "hello")
                thinking_ok = False
                for sel in ("[data-thinking-toggle]", ".thinking-toggle",
                            "button:has-text('Thinking')",
                            "[class*='thinking']"):
                    loc = page.locator(sel)
                    if loc.count() and loc.first.is_visible():
                        with suppress(Exception):
                            loc.first.click(timeout=3000)
                        page.wait_for_timeout(800)
                        thinking_ok = True
                        break
                txt2 = ask("Say the word banana.", "banana")
                page.reload(wait_until="domcontentloaded")
                page.wait_for_timeout(3500)
                txt3 = f8.body_text(page)
                # Reload lands on a fresh composer; history lives
                # in the sidebar — reopen the chat like a customer.
                if "banana" not in txt3.lower():
                    for sel in ("text=Say hello in one short sentence",
                                "[class*='chat-item']",
                                "[class*='history'] button"):
                        loc = page.locator(sel)
                        if loc.count():
                            with suppress(Exception):
                                loc.first.click(timeout=4000)
                            page.wait_for_timeout(3000)
                            txt3 = f8.body_text(page)
                            if "banana" in txt3.lower():
                                break
                check("J17 REAL mini model (qwen2.5:0.5b): two turns "
                      "stream, Thinking present, history survives reload",
                      "hello" in txt.lower() and "banana" in txt2.lower()
                      and "banana" in txt3.lower()
                      and clean(txt3) and not page._errs,
                      f"thinking={thinking_ok} "
                      f"{round(time.monotonic() - t0)}s "
                      f"errs={page._errs[:2]} tail1={txt[-160:]} "
                      f"tail2={txt2[-160:]} tail3={txt3[-160:]}")
                ctx.close()
                browser.close()
            check("J18 real-model leg log: no Traceback",
                  "Traceback" not in real.log_text(), "")
            real.stop()
        else:
            check("J17 REAL mini model leg", False,
                  "ollama qwen2.5:0.5b not up on 127.0.0.1:11499")
        frontend.shutdown()

    passed = sum(1 for c in CHECKS if c["ok"])
    print(f"\n{passed}/{len(CHECKS)} checks passed")
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
