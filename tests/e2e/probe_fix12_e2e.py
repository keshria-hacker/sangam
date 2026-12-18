"""FIX12-E2E probe: customer journeys chat/voice/Jarvis (round 12 B).

New angles vs FIX7-11: draft reload, rename/search/delete chats,
branch exactly-once + original kept, project share snapshot/revoke,
dangerous attachment, voice summarize/VAD/instant variants (note,
reminder, calculate, wake-word honesty, OS refusal), telling with a
due task, temporary chat not persisted (mock), agent calendar/task/
note/email-draft (never sends), approval APPROVE path + double
decide, voice approval on sensitive tool, undo twice, real mini model.
Writes /tmp/fix12-e2e.json; exit 1 if any check fails.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix12_e2e.py
"""
import functools
import io
import json
import os
import struct
import sys
import tempfile
import threading
import time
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
MARK = "SangamFix12Marker"
api2, clean, multipart = f8.api2, f8.clean, f8.multipart


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok), "detail": str(detail)[:700]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:300]}", flush=True)
    return ok


def wav_bytes(seconds=0.6, rate=16000, loud=True):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        frames = b"".join(struct.pack("<h", 12000 if (i // 400) % 2 else -12000)
                           if loud else struct.pack("<h", 0)
                           for i in range(int(rate * seconds)))
        w.writeframes(frames)
    return buf.getvalue()


def main():  # noqa: PLR0912, PLR0915
    with tempfile.TemporaryDirectory(prefix="sangam-fix12e2e-") as tmp:
        snap = f9.snapshot(tmp)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(f8.Quiet, directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"

        # ===== Leg A: no model =====
        be = f8.Backend(snap, tmp, "fix12a", {"ALLOWED_ORIGINS": json.dumps([furl])})
        be.start()
        check("G01 cold start healthy, no Traceback",
              "Traceback" not in be.log_text(), f"{be.start_seconds}s")
        st, reg = api2(be.url, "/api/auth/register", {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")

        def A(path, data=None, method=None, raw=False, **kw):
            return api2(be.url, path, data, token=tok, csrf=csrf,
                        method=method, raw=raw, **kw)

        # draft survives reload (UI)
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 1280)
            f8.sign_in_ui(page, furl)
            draft = f"Draft {MARK} do not lose me ₹"
            box = page.locator("#messageInput").first
            box.click()
            box.press_sequentially(draft, delay=15)
            page.wait_for_timeout(1200)
            page.reload(wait_until="domcontentloaded")
            page.wait_for_timeout(3000)
            if page.locator("#authUsername").count() and page.locator("#authUsername").is_visible():
                f8.sign_in_ui(page, furl)
            after = ""
            for _ in range(20):
                with suppress(Exception):
                    after = page.locator("#messageInput").first.input_value()
                if draft in after:
                    break
                page.wait_for_timeout(500)
            stored = page.evaluate(
                "Object.keys(localStorage).filter(k=>k.includes('draft'))"
                ".map(k=>k+'='+String(localStorage.getItem(k)).slice(0,160))")
            check("G02 typed draft survives reload verbatim",
                  draft in after and not page._errs, f"after={after[:80]!r} stored={stored} errs={page._errs[:2]}")
            ctx.close()
            browser.close()
        # UI sign-in superseded API session; re-login
        st, reg = api2(be.url, "/api/auth/login", {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")

        # chats: create, rename, search (case/unicode), delete
        st, c1 = A("/api/chats", {"title": f"Alpha {MARK}", "model": "ollama:test"})
        cid = c1.get("id")
        A(f"/api/chats/{cid}/append-exchange",
          {"question": f"कॉलेज बजट {MARK}?", "answer": "ठीक है।", "model": "ollama:test"})
        st_r, _ = A(f"/api/chats/{cid}", {"title": f"Renamed {MARK}"}, method="PATCH")
        st_bad, bad = A(f"/api/chats/{cid}", {"title": "   "}, method="PATCH")
        st_s, found = A(f"/api/chats?q={MARK.lower()}")
        from urllib.parse import quote as _q
        st_s2, found2 = A("/api/chats?q=" + _q("कॉलेज"))
        st_s3, found3 = A("/api/chats?q=zzz-no-such-thing-12")
        check("G03 rename works, blank rename refused plainly, search "
              "case-insensitive + Hindi content, empty search empty",
              st_r == 200 and st_bad in (400, 422) and clean(json.dumps(bad))
              and MARK in json.dumps(found) and MARK in json.dumps(found2)
              and MARK not in json.dumps(found3),
              f"rename={st_r} blank={st_bad} search={st_s}/{st_s2}/{st_s3}")

        # branch: needs resolvable model -> no-model plain refusal, original intact
        st_g, chat = A(f"/api/chats/{cid}")
        msgs = chat.get("messages") or []
        umid = next((m.get("id") for m in msgs if m.get("role") == "user"), None)
        st_b, branch = A(f"/api/chats/{cid}/branches",
                         {"message_id": umid, "model": "ollama:test",
                          "idempotency_key": "fix12-branch-1"})
        st_g2, chat2 = A(f"/api/chats/{cid}")
        check("G04 branch copy created, original path kept intact",
              st_b in (200, 201) and clean(json.dumps(branch))
              and MARK in json.dumps(chat2),
              f"branch={st_b} {str(branch)[:160]} umid={umid}")

        # share: non-project chat unavailable plainly
        st_sh, share = A(f"/api/chats/{cid}/share")
        check("G05 share status for plain chat is plain unavailable (no fake link)",
              st_sh == 200 and share.get("available") is False,
              f"{st_sh} {str(share)[:140]}")

        # project chat share snapshot -> public read -> revoke -> gone
        st_p, proj = A("/api/projects", {"name": f"Proj {MARK}"})
        pid = proj.get("id") or (proj.get("project") or {}).get("id")
        st_c, pc = A("/api/chats", {"title": f"Shared {MARK}", "model": "ollama:test",
                                    "project_id": pid}) if pid else (0, {})
        pcid = pc.get("id")
        if pcid:
            A(f"/api/chats/{pcid}/append-exchange",
              {"question": f"SecretQ {MARK}", "answer": "Shared answer.",
               "model": "ollama:test"})
        st_prev, prev = A(f"/api/chats/{pcid}/share?preview=true") if pcid else (0, {})
        rev = prev.get("revision")
        st_pub, pub = A(f"/api/chats/{pcid}/share", {"confirmed": True, "revision": rev},
                        method="PUT") if pcid and rev else (0, {})
        share_meta = pub.get("share") or {}
        url = share_meta.get("url") or share_meta.get("link") or ""
        token_part = share_meta.get("token") or (url.split("#")[-1] if "#" in url else "")
        st_read, read_body = (0, b"")
        if token_part:
            st_read, read_body = api2(be.url, "/api/chats/shared",
                                      body=token_part.encode(), raw=True,
                                      ctype="text/plain")
        # later message must NOT leak into snapshot
        if pcid:
            A(f"/api/chats/{pcid}/append-exchange",
              {"question": f"LaterSecret {MARK}", "answer": "later",
               "model": "ollama:test"})
        st_read2, read2 = (0, b"")
        if token_part:
            st_read2, read2 = api2(be.url, "/api/chats/shared",
                                   body=token_part.encode(), raw=True,
                                   ctype="text/plain")
        nonce = share_meta.get("id") or share_meta.get("nonce") or token_part[:32]
        st_rev, _ = A(f"/api/chats/{pcid}/share?expected={nonce}",
                      method="DELETE") if pcid and nonce else (0, {})
        st_gone, _b = (0, b"")
        if token_part:
            st_gone, _b = api2(be.url, "/api/chats/shared",
                               body=token_part.encode(), raw=True, ctype="text/plain")
        check("G06 project share: publish snapshot, public read, later "
              "message not leaked, revoke kills link",
              bool(pid and pcid) and st_pub == 200 and st_read == 200
              and MARK.encode() in read_body
              and b"LaterSecret" not in read2
              and st_rev == 200 and st_gone in (404, 410),
              f"proj={st_p}/{pid} chat={st_c} prev={st_prev} pub={st_pub} "
              f"read={st_read} revoke={st_rev} gone={st_gone} url={url[:80]}")

        # dangerous attachment refused plainly
        st_exe, exe = multipart(be.url, "/api/files", "evil.exe",
                                b"MZ" + b"\x00" * 100,
                                "application/octet-stream", tok, csrf)
        st_html, html = multipart(be.url, "/api/files", "page.html",
                                  b"<script>alert(1)</script>",
                                  "text/html", tok, csrf)
        check("G07 dangerous uploads (.exe/.html script) refused or "
              "neutralised plainly, never 500",
              st_exe != 500 and st_html != 500
              and clean(json.dumps(exe)) and clean(json.dumps(html)),
              f"exe={st_exe} {str(exe)[:120]} html={st_html} {str(html)[:120]}")

        # voice: summarize-text, VAD, instant variants
        transcript = (f"The college project {MARK} needs a demo next week. "
                      "Abhishek will present the chat and voice features. "
                      "The budget is five thousand rupees for printing. "
                      "Everyone agreed the demo must work without internet.")
        st_sum, summ = A("/api/voice/summarize-text", {"transcript": transcript})
        st_vad, vad = multipart(be.url, "/api/voice/vad", "a.wav",
                                wav_bytes(), "audio/wav", tok, csrf)
        st_vad2, vad2 = multipart(be.url, "/api/voice/vad", "a.wav",
                                  b"not audio", "audio/wav", tok, csrf)
        check("G08 transcript summary from real words; VAD on WAV answers, "
              "junk audio plain 422",
              st_sum == 200 and MARK in json.dumps(summ)
              and st_vad == 200 and st_vad2 in (400, 422),
              f"sum={st_sum} {str(summ)[:160]} vad={st_vad} junk={st_vad2}")

        inst_cases = [
            ("calculate (2+3)*4", True, "20"),
            ("what is 15% of 200", True, "30"),
            ("what is 7 times 8", True, "56"),
            ("what day is today", True, ""),
            ("note down that buy milk tomorrow", True, "buy milk"),
            ("remind me in 2 hours to call home", True, "call home"),
            ("remind me to take medicine daily", False, ""),
            ("hey sangam", True, ""),  # wake honesty
            ("turn the volume up", True, ""),  # OS unavailable plain
            ("what needs me", True, ""),
            ("instant help", True, ""),
            ("tell me a story about a king", False, ""),
        ]
        inst_results = []
        for text, want_handled, needle in inst_cases:
            s, r = A("/api/voice/instant-command", {"text": text})
            handled = r.get("handled")
            ok = s == 200 and clean(json.dumps(r)) and (
                want_handled is None or handled is want_handled) and (
                not needle or needle.lower() in json.dumps(r).lower())
            inst_results.append((text, s, handled, ok, str(r)[:140]))
        check("G09 instant commands: calc/note/reminder/wake-honest/OS-"
              "refusal/what-needs-me/help; story+recurring fall through",
              all(r[3] for r in inst_results), str(inst_results))

        # note/reminder actually stored + idempotent double-send
        key = "fix12-note-1"
        s1, n1 = A("/api/voice/instant-command",
                   {"text": f"note: {MARK} idempotent note", "idempotency_key": key})
        s2, n2 = A("/api/voice/instant-command",
                   {"text": f"note: {MARK} idempotent note", "idempotency_key": key})
        st_notes, notes = A("/api/quick-notes?q=" + MARK)
        rows = notes.get("notes") or notes.get("items") or []
        count = sum(1 for r in rows if f"{MARK} idempotent note" in json.dumps(r))
        check("G10 instant note stored once despite double-send (same key)",
              s1 == s2 == 200 and count == 1,
              f"{s1}/{s2} count={count} {str(n1)[:120]} {str(n2)[:120]}")

        # telling/briefing with due work
        st_t, task = A("/api/tasks", {"title": f"Due {MARK}",
                                      "due_at": "2020-01-01T09:00:00Z"})
        if st_t not in (200, 201):
            st_t, task = A("/api/goals", {"title": f"Due {MARK}"})
        st_br, briefing = A("/api/briefing/today")
        st_tc, _ = A("/api/telling/collect", {})
        st_tw, needs = A("/api/telling/what-needs-me")
        st_sp, spoken = A("/api/telling/spoken", {"event_ids": []})
        check("G11 briefing/telling/spoken answer plainly with due work present",
              st_br == 200 and st_tw == 200 and st_sp != 500
              and clean(json.dumps(briefing)) and clean(json.dumps(needs)),
              f"task={st_t} brief={st_br} needs={st_tw} spoken={st_sp} "
              f"{str(needs)[:200]}")

        # delete chat really deletes
        st_del, _ = A(f"/api/chats/{cid}", method="DELETE")
        st_gone2, _ = A(f"/api/chats/{cid}")
        check("G12 delete chat removes it (404 after)",
              st_del in (200, 204) and st_gone2 == 404,
              f"del={st_del} after={st_gone2}")
        check("G13 no-model leg log: no Traceback",
              "Traceback" not in be.log_text(), "")
        be.stop()

        # ===== Leg B: mock Jarvis =====
        mock = f8.Backend(snap, tmp, "fix12mock",
                          {"ALLOWED_ORIGINS": json.dumps([furl]),
                           "TEST_MODE": "1", "SANGAM_MOCK_PROVIDER": "1"})
        mock.start()
        api2(mock.url, "/api/auth/register", {"username": USER, "password": PW})
        st, reg = api2(mock.url, "/api/auth/login", {"username": USER, "password": PW})
        mtok, mcsrf = reg.get("access_token"), reg.get("csrf_token")

        def M(path, data=None, method=None, raw=False, **kw):
            return api2(mock.url, path, data, token=mtok, csrf=mcsrf,
                        method=method, raw=raw, **kw)

        # temporary chat streams, persists nothing
        st_before, before = M("/api/chats")
        st_tmp, streamed = M("/api/chat/temporary/stream",
                             {"model": "mock::smoke-test", "messages": [
                                 {"role": "user", "content": f"Temp {MARK} hello"}]},
                             raw=True)
        st_after, after = M("/api/chats")
        check("G14 temporary chat replies and is NOT saved to history",
              st_tmp == 200 and b"Smoke test reply" in streamed
              and MARK not in json.dumps(after),
              f"tmp={st_tmp} len={len(streamed)} {streamed[:200]!r}")

        # agent creates calendar/task/note/email-draft via UI directives
        directives = [
            ("Please create a calendar event. ", "calendar_create_event",
             {"title": f"Demo {MARK}", "starts_at": "2027-01-10T10:00:00Z",
              "ends_at": "2027-01-10T11:00:00Z"}),
            ("Please create a task. ", "create_task",
             {"title": f"Task {MARK}"}),
            ("Please create a note. ", "create_note",
             {"title": f"Note {MARK}", "body": "from agent"}),
            ("Please draft an email. ", "email_create_draft",
             {"to": "friend@example.com", "subject": f"Hi {MARK}",
              "body": "draft only, never send"}),
        ]
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, mock.url, 1280)
            f8.sign_in_ui(page, furl)
            for sentence, tool, args in directives:
                with suppress(Exception):
                    page.locator("#newChatBtn").click(timeout=4000)
                page.wait_for_timeout(1100)
                d = json.dumps({"tool": tool, "arguments": args})
                txt = f8.send_chat(page, sentence + d, 12000)
                check(f"G15 agent from prompt: {tool} answered, no errors",
                      clean(txt) and not page._errs, txt[-240:])
                page._errs = []
            ctx.close()
            browser.close()
        st, reg = api2(mock.url, "/api/auth/login", {"username": USER, "password": PW})
        mtok, mcsrf = reg.get("access_token"), reg.get("csrf_token")
        st_cal, cal = M("/api/calendar/events?q=" + MARK)
        st_drafts, drafts = M("/api/email/drafts")
        st_notes, notes = M("/api/quick-notes?q=" + MARK)
        check("G16 agent work really stored: calendar event + note; "
              "email is a DRAFT only (never auto-sent)",
              MARK in json.dumps(cal) and MARK in json.dumps(notes)
              and MARK in json.dumps(drafts),
              f"cal={st_cal} drafts={st_drafts} notes={st_notes} "
              f"{str(drafts)[:200]}")

        # approval APPROVE path: agent delete -> Allow in UI -> gone
        st, doc = M("/api/artifacts", {"title": f"DeleteMe {MARK}", "type": "doc",
                                       "content": "bye"})
        doc_id = doc.get("id")
        allow_seen = voice_hint = False
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, mock.url, 1280)
            f8.sign_in_ui(page, furl)
            d = json.dumps({"tool": "delete_artifact",
                            "arguments": {"artifact_id": doc_id}})
            box = page.locator("#messageInput").first
            box.click()
            box.fill("Please delete that document artifact. " + d)
            page.wait_for_timeout(500)
            page.locator("#sendBtn").click()
            allow = page.locator('[data-strip-decide="allow"]')
            for _ in range(40):
                page.wait_for_timeout(1000)
                if allow.count() and allow.first.is_visible():
                    allow_seen = True
                    break
            if allow_seen:
                voice_btn = page.locator("[data-strip-voice]")
                if voice_btn.count():
                    voice_btn.first.click()
                    page.wait_for_timeout(1200)
                    voice_hint = "voice alone cannot" in f8.body_text(page).lower() \
                        or "needs your tap" in f8.body_text(page).lower()
                check("G17 agent delete asks approval; voice button says "
                      "tap needed for sensitive delete",
                      allow_seen and voice_hint,
                      f"allow={allow_seen} voice_hint={voice_hint} "
                      f"{f8.body_text(page)[-300:]}")
                allow.first.click()
                page.wait_for_timeout(8000)
            else:
                check("G17 agent delete asks approval in UI", False,
                      f8.body_text(page)[-300:])
            ctx.close()
            browser.close()
        st, reg = api2(mock.url, "/api/auth/login", {"username": USER, "password": PW})
        mtok, mcsrf = reg.get("access_token"), reg.get("csrf_token")
        st_a, arts = M("/api/artifacts")
        check("G18/G19 owner taps Allow: doc actually deleted",
              allow_seen and f"DeleteMe {MARK}" not in json.dumps(arts),
              f"allow={allow_seen} arts={st_a}")

        # undo twice: second is plain, no crash / no double effect
        st_u, undo_list = M("/api/undo")
        entries = undo_list.get("entries") or undo_list.get("items") or []
        note_entry = next((e for e in entries if f"Note {MARK}" in json.dumps(e)), None)
        eid = (note_entry or {}).get("id")
        st_u1, _ = M(f"/api/undo/{eid}", {}) if eid else (0, {})
        st_u2, u2 = M(f"/api/undo/{eid}", {}) if eid else (0, {})
        check("G20 undo note entry once; undoing same entry again plain, no 500",
              bool(eid) and st_u1 == 200 and st_u2 != 500
              and clean(json.dumps(u2)),
              f"entries={len(entries)} undo={st_u1}/{st_u2} {str(u2)[:140]}")
        check("G21 mock leg log: no Traceback",
              "Traceback" not in mock.log_text(), "")
        mock.stop()

        # ===== Leg C: real mini model =====
        ollama = os.environ.get("SANGAM_OLLAMA_URL", "http://127.0.0.1:11499")
        st, tags = api2(ollama, "/api/tags")
        names = [m.get("name", "") for m in tags.get("models", [])] \
            if isinstance(tags, dict) else []
        if st == 200 and any(n.startswith("qwen2.5:0.5b") for n in names):
            local = f8.Backend(snap, tmp, "fix12local",
                               {"ALLOWED_ORIGINS": json.dumps([furl]),
                                "OLLAMA_BASE_URL": ollama})
            local.start()
            st, reg = api2(local.url, "/api/auth/register",
                           {"username": USER, "password": PW})
            ltok, lcsrf = reg.get("access_token"), reg.get("csrf_token")
            # branch with real model + double-tap same idempotency key
            def L(path, data=None, method=None, raw=False, **kw):
                return api2(local.url, path, data, token=ltok, csrf=lcsrf,
                            method=method, raw=raw, **kw)
            st, chat = L("/api/chats", {"title": f"Branch {MARK}",
                                        "model": "ollama::qwen2.5:0.5b"})
            lcid = chat.get("id")
            L(f"/api/chats/{lcid}/append-exchange",
              {"question": "First question?", "answer": "First answer.",
               "model": "ollama::qwen2.5:0.5b"})
            st_g, got = L(f"/api/chats/{lcid}")
            msgs = got.get("messages") or []
            umid = next((m.get("id") for m in msgs if m.get("role") == "user"), None)
            payload = {"message_id": umid, "model": "ollama::qwen2.5:0.5b",
                       "content": "Edited question instead?",
                       "idempotency_key": "fix12-branch-real-1"}
            st_b1, b1 = L(f"/api/chats/{lcid}/branches", payload)
            st_b2, b2 = L(f"/api/chats/{lcid}/branches", payload)
            st_list, chats = L("/api/chats")
            branch_count = 1 if b1.get("id") and b1.get("id") == b2.get("id") else 0
            st_orig, orig = L(f"/api/chats/{lcid}")
            check("G22 branch/edit with real model: double-tap forks ONCE, "
                  "original path kept",
                  st_b1 in (200, 201) and branch_count == 1
                  and b2.get("deduplicated") is True
                  and "First question?" in json.dumps(orig),
                  f"b={st_b1}/{st_b2} branches={branch_count} "
                  f"{str(b1)[:140]} {str(b2)[:140]}")
            t0 = time.monotonic()
            st_s, streamed = L("/api/chat/stream",
                               {"model": "ollama::qwen2.5:0.5b", "messages": [
                                   {"role": "user",
                                    "content": "Say hello in one short sentence."}]},
                               raw=True)
            text = streamed.decode(errors="replace")
            check("G23 mini model qwen2.5:0.5b reply via Sangam stream",
                  st_s == 200 and len(text) > 40 and "Traceback" not in text,
                  f"{st_s} {round(time.monotonic()-t0,1)}s {text[:160]!r}")
            check("G24 mini-model leg log: no Traceback",
                  "Traceback" not in local.log_text(), "")
            local.stop()
        else:
            check("G22/G23 mini model SKIPPED (ollama not reachable)", False,
                  f"status={st} models={names[:5]}")
        frontend.shutdown()

    failed = [c for c in CHECKS if not c["ok"]]
    Path("/tmp/fix12-e2e.json").write_text(json.dumps(CHECKS, indent=1), encoding="utf-8")
    print(f"\n{len(CHECKS)-len(failed)}/{len(CHECKS)} checks passed; "
          f"failed={[c['name'] for c in failed]}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
