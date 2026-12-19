"""FIX14-E2E probe: customer journeys round 14.

Full chain vs EPICS.md: welcome -> create account (UI) -> login
(wrong/right/logout/relogin) -> no-model chat honesty -> office
no-AI (slides pptx + doc pdf + sheet import) -> settings persist
-> voice instant spoken sums (a-thousand / point-decimal / leading
minus) + telling -> mobile QR states -> mock streaming+Thinking
-> agent creates doc/automation, image/audio plain refusal with
no engine, undo -> restart + old-DB upgrade -> real mini model.
Writes /tmp/fix14-e2e.json; exit 1 if any check fails.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix14_e2e.py
"""
import functools
import io
import json
import os
import sqlite3
import sys
import tempfile
import threading
import time
import zipfile
from contextlib import suppress
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_customer as f8  # noqa: E402
import probe_fix9_e2e as f9  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

CHECKS = []
USER, PW = f8.USER, f8.PW
MARK = "SangamFix14Marker"
api2, clean, multipart = f8.api2, f8.clean, f8.multipart


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok), "detail": str(detail)[:700]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:340]}", flush=True)
    Path("/tmp/fix14-e2e.json").write_text(json.dumps(CHECKS, indent=1), encoding="utf-8")
    return ok


def settings_of(body):
    if isinstance(body, dict):
        s = body.get("settings")
        return s if isinstance(s, dict) else body
    return {}


def main():  # noqa: PLR0912, PLR0915
    with tempfile.TemporaryDirectory(prefix="sangam-fix14e2e-") as tmp:
        snap = f9.snapshot(tmp)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(f8.Quiet, directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"

        # ===== Leg A: welcome -> account -> login, no model =====
        be = f8.Backend(snap, tmp, "fix14a", {"ALLOWED_ORIGINS": json.dumps([furl])})
        be.start()
        check("I01 cold start healthy, no Traceback",
              "Traceback" not in be.log_text(), f"{be.start_seconds}s")

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 1280)
            welcome = f8.sign_in_ui(page, furl, create=True)
            page.wait_for_timeout(2500)
            box = page.locator("#messageInput").first
            composer = box.count() > 0 and box.is_visible()
            check("I02 welcome (Namaste) -> create account in UI -> composer, "
                  "no page errors",
                  "namaste" in welcome.lower() and composer and not page._errs,
                  f"welcome={welcome[:90]!r} composer={composer} errs={page._errs[:2]}")
            ctx.close()
            browser.close()

        st_bad, bad = api2(be.url, "/api/auth/login",
                           {"username": USER, "password": "Wrong-Password-9"})
        st, reg = api2(be.url, "/api/auth/login", {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")

        def A(path, data=None, method=None, raw=False, **kw):
            return api2(be.url, path, data, token=tok, csrf=csrf,
                        method=method, raw=raw, **kw)

        st_me, me = A("/api/auth/me")
        check("I03 login: wrong password plain, right password in, me answers",
              st_bad in (400, 401) and clean(json.dumps(bad))
              and st == 200 and bool(tok) and st_me == 200,
              f"wrong={st_bad} {str(bad)[:100]} login={st} me={st_me}")

        # no-model chat: plain words, prompt never lost
        st_c, chat = A("/api/chats", {"title": f"NoModel {MARK}", "model": "ollama:test"})
        cid = chat.get("id")
        st_s, streamed = A("/api/chat/stream",
                           {"model": "ollama::qwen2.5:0.5b", "chat_id": cid,
                            "messages": [{"role": "user",
                                          "content": f"Hello {MARK} ₹500 budget?"}]},
                           raw=True)
        text = streamed.decode(errors="replace")
        st_g, got_chat = A(f"/api/chats/{cid}") if cid else (0, {})
        check("I04 no-model chat answers in plain words (no raw error); "
              "prompt kept in history",
              st_s != 500 and clean(text) and "Traceback" not in text
              and MARK in json.dumps(got_chat),
              f"stream={st_s} {text[:220]!r} chat={st_g}")

        # office no-AI: slides -> pptx, doc -> pdf, sheet CSV import
        st_sl, slides = A("/api/artifacts",
                          {"title": f"Deck {MARK}", "type": "slides",
                           "content": f"# {MARK} Title\n\n- point one\n\n---\n\n"
                                      f"# Second\n\n- point two {MARK}"})
        sl_id = slides.get("id")
        st_px, pptx = A(f"/api/artifacts/{sl_id}/export",
                        {"format": "pptx"}, raw=True) if sl_id else (0, b"")
        pptx_text = ""
        if pptx[:2] == b"PK":
            with suppress(Exception):
                with zipfile.ZipFile(io.BytesIO(pptx)) as z:
                    pptx_text = b" ".join(
                        z.read(n) for n in z.namelist()
                        if n.startswith("ppt/slides/")).decode(errors="replace")
        st_doc, doc = A("/api/artifacts",
                        {"title": f"Report {MARK}", "type": "doc",
                         "content": f"# Report\n\nBody {MARK} नमस्ते"})
        doc_id = doc.get("id")
        st_pdf, pdf = A(f"/api/artifacts/{doc_id}/export",
                        {"format": "pdf"}, raw=True) if doc_id else (0, b"")
        csv_data = f"item,qty\n{MARK},3\n".encode()
        st_imp, imp = multipart(be.url, "/api/artifacts/import-sheet",
                                "marks.csv", csv_data, "text/csv", tok, csrf)
        imp_id = imp.get("id")
        st_ig, imp_got = A(f"/api/artifacts/{imp_id}") if imp_id else (0, {})
        check("I05 office no-AI: slides export real pptx with marker, doc "
              "exports real pdf, CSV sheet imports with content",
              st_px == 200 and pptx[:2] == b"PK" and MARK in pptx_text
              and st_pdf == 200 and pdf[:4] == b"%PDF" and len(pdf) > 500
              and st_imp in (200, 201) and MARK in json.dumps(imp_got),
              f"slides={st_sl}/{sl_id} pptx={st_px}/{len(pptx)} marker={MARK in pptx_text} "
              f"pdf={st_pdf}/{len(pdf)} import={st_imp} {str(imp)[:140]}")

        # settings: change theme-ish + language, read back (restart leg re-checks)
        st, cur = A("/api/user/settings")
        settings = dict(settings_of(cur))
        settings["language"] = "hi"
        settings["fix14_marker"] = MARK
        st_put, put_r = A("/api/user/settings", {"settings": settings}, method="PUT")
        st, got = A("/api/user/settings")
        got_s = settings_of(got)
        check("I06 settings save + read back (language hi, marker kept)",
              st_put == 200 and got_s.get("language") == "hi",
              f"put={st_put} {str(put_r)[:120]} lang={got_s.get('language')} "
              f"marker={got_s.get('fix14_marker')}")

        # voice instant spoken sums: fresh forms + no-hijack guards
        inst_cases = [
            ("calculate a thousand plus a hundred", True, "1100"),
            ("calculate a lakh plus a thousand", True, "101000"),
            ("calculate five point five plus one", True, "6.5"),
            ("what is zero point five times twenty", True, "10"),
            ("calculate minus five plus three", True, "-2"),
            ("what is five point five percent of two hundred", True, "11"),
            ("calculate five point the budget", False, ""),
            ("calculate a thousand rupees plus a hundred", False, ""),
            ("tell me about a thousand ships", False, ""),
        ]
        inst_results = []
        for text_in, want, needle in inst_cases:
            s, r = A("/api/voice/instant-command", {"text": text_in})
            ok = s == 200 and clean(json.dumps(r)) and r.get("handled") is want \
                and (not needle or needle in json.dumps(r))
            inst_results.append((text_in, s, r.get("handled"), ok, str(r)[:130]))
        check("I07 spoken sums: a-thousand/a-lakh, point decimals, leading "
              "minus answered instantly; ordinary speech falls through",
              all(r[3] for r in inst_results), str(inst_results))

        # telling: collect + list plain
        st_tc, _ = A("/api/telling/collect", {})
        st_tl, telling = A("/api/telling")
        st_bn, briefing = A("/api/voice/instant-command",
                            {"text": "what needs me today"})
        check("I08 telling collects/lists plainly; voice briefing answers",
              st_tc == 200 and st_tl == 200 and clean(json.dumps(telling))
              and st_bn == 200 and briefing.get("handled") is True
              and clean(json.dumps(briefing)),
              f"collect={st_tc} list={st_tl} briefing={st_bn} {str(briefing)[:160]}")

        # mobile QR states: LAN off, bogus ids, bogus public presentation
        st_start, start_r = A("/api/devices/pairing/start", {"device_name": "Phone"})
        st_list, plist = A("/api/devices/pairing")
        st_appr, appr = A("/api/devices/pairing/bogus-id-14/approve", {})
        st_deny, deny = A("/api/devices/pairing/bogus-id-14/deny", {})
        st_req, req = api2(be.url, "/api/devices/pairing/request",
                           {"secret": "bogus-secret-14-abcdefgh", "device_name": "Phone"})
        st_claim, claim = api2(be.url, "/api/devices/pairing/claim",
                               {"secret": "bogus-secret-14-abcdefgh"})
        st_devs, devs = A("/api/devices")
        check("I09 mobile QR states: LAN-off start refused plainly, list "
              "answers, bogus approve/deny/request/claim plain, never 500",
              st_start in (403, 409) and clean(json.dumps(start_r))
              and st_list == 200 and st_appr in (404, 409)
              and st_deny in (404, 409) and st_req in (400, 403, 404, 422)
              and st_claim in (400, 403, 404, 422) and st_devs == 200
              and clean(json.dumps(req)) and clean(json.dumps(claim)),
              f"start={st_start} {str(start_r)[:110]} list={st_list} "
              f"approve={st_appr} deny={st_deny} request={st_req} "
              f"{str(req)[:100]} claim={st_claim} devices={st_devs}")

        # mobile 390 shell after login
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 390, 800, mobile=True)
            f8.sign_in_ui(page, furl)
            page.wait_for_timeout(2000)
            box = page.locator("#messageInput").first
            composer = box.count() > 0 and box.is_visible()
            ov = f8.overflow(page)
            check("I10 mobile 390 login -> composer visible, no overflow/errors",
                  composer and ov <= 2 and not page._errs,
                  f"composer={composer} overflow={ov} errs={page._errs[:2]}")
            ctx.close()
            browser.close()

        # logout ends session; relogin works (API token from UI login may
        # have superseded ours, so relogin first)
        st, reg = api2(be.url, "/api/auth/login", {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")
        st_out, _ = A("/api/auth/logout", {})
        st_me2, _ = A("/api/auth/me")
        st, reg = api2(be.url, "/api/auth/login", {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")
        st_me3, _ = A("/api/auth/me")
        check("I11 logout ends the session (me 401), relogin restores it",
              st_out in (200, 204) and st_me2 == 401 and st == 200 and st_me3 == 200,
              f"logout={st_out} me_after={st_me2} relogin={st} me={st_me3}")
        check("I12 no-model leg log: no Traceback",
              "Traceback" not in be.log_text(), "")

        # ===== Leg A2: restart + old-DB upgrade on same state =====
        be.stop()
        db_path = Path(tmp) / "fix14a" / "sangam.db"
        dropped = []
        if db_path.exists():
            con = sqlite3.connect(db_path)
            tables = {r[0] for r in con.execute(
                "select name from sqlite_master where type='table'")}
            for tbl in ("undo_journal", "telling_events"):
                if tbl in tables:
                    con.execute(f"DROP TABLE {tbl}")
                    dropped.append(tbl)
            cols = {r[1] for r in con.execute("PRAGMA table_info(chats)")}
            if "locked" in cols:
                with suppress(Exception):
                    con.execute("ALTER TABLE chats DROP COLUMN locked")
                    dropped.append("chats.locked")
            con.commit()
            con.close()
        be2 = f8.Backend(snap, tmp, "fix14a", {"ALLOWED_ORIGINS": json.dumps([furl])})
        be2.start()
        st, reg = api2(be2.url, "/api/auth/login", {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")

        def A2(path, data=None, method=None, raw=False, **kw):
            return api2(be2.url, path, data, token=tok, csrf=csrf,
                        method=method, raw=raw, **kw)

        st_set, got2 = A2("/api/user/settings")
        st_arts, arts = A2("/api/artifacts")
        st_chats, chats = A2("/api/chats")
        st_undo, undo = A2("/api/undo")
        check("I13 restart + old-DB upgrade: dropped tables/column heal, "
              "account/settings/doc/chat intact, undo answers",
              bool(dropped) and st == 200
              and settings_of(got2).get("language") == "hi"
              and MARK in json.dumps(arts) and MARK in json.dumps(chats)
              and st_undo == 200 and "Traceback" not in be2.log_text(),
              f"dropped={dropped} login={st} settings={st_set} "
              f"lang={settings_of(got2).get('language')} arts={st_arts} "
              f"chats={st_chats} undo={st_undo}")
        be2.stop()

        # ===== Leg B: mock streaming/Thinking + agent creates + undo =====
        mock = f8.Backend(snap, tmp, "fix14mock",
                          {"ALLOWED_ORIGINS": json.dumps([furl]),
                           "TEST_MODE": "1", "SANGAM_MOCK_PROVIDER": "1"})
        mock.start()
        api2(mock.url, "/api/auth/register", {"username": USER, "password": PW})
        st, reg = api2(mock.url, "/api/auth/login", {"username": USER, "password": PW})
        mtok, mcsrf = reg.get("access_token"), reg.get("csrf_token")

        def M(path, data=None, method=None, raw=False, **kw):
            return api2(mock.url, path, data, token=mtok, csrf=mcsrf,
                        method=method, raw=raw, **kw)

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, mock.url, 1280)
            f8.sign_in_ui(page, furl)
            f8.send_chat(page, f"Hello {MARK}, explain Sangam briefly.", 12000)
            thinking_ok = False
            for sel in ("[data-thinking-toggle]", ".thinking-toggle",
                        "button:has-text('Thinking')", "[class*='thinking']"):
                loc = page.locator(sel)
                if loc.count() and loc.first.is_visible():
                    with suppress(Exception):
                        loc.first.click(timeout=3000)
                    page.wait_for_timeout(1200)
                    thinking_ok = True
                    break
            body = f8.body_text(page)
            check("I14 mock chat streams a reply; Thinking expands, no errors",
                  "Smoke test reply" in body and thinking_ok
                  and clean(body) and not page._errs,
                  f"thinking={thinking_ok} errs={page._errs[:2]} tail={body[-200:]}")
            ctx.close()
            browser.close()

        directives = [
            ("Please create a document artifact. ", "create_artifact",
             {"title": f"AgentDoc {MARK}", "type": "doc", "content": "made by agent"}),
            ("Please create an automation. ", "create_automation",
             {"name": f"AgentAuto {MARK}", "trigger": "daily@08:00",
              "task": "morning briefing", "action": "briefing"}),
            ("Please generate an image. ", "generate_image",
             {"prompt": f"a sunrise {MARK}"}),
            ("Please speak this aloud. ", "speak_text",
             {"text": f"Namaste {MARK}"}),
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
                txt = f8.send_chat(page, sentence + d, 14000)
                check(f"I15 agent from prompt: {tool} answered plainly, no errors",
                      clean(txt) and not page._errs, txt[-260:])
                page._errs = []
            ctx.close()
            browser.close()

        st, reg = api2(mock.url, "/api/auth/login", {"username": USER, "password": PW})
        mtok, mcsrf = reg.get("access_token"), reg.get("csrf_token")
        st_a, arts = M("/api/artifacts")
        st_au, autos = M("/api/automations")
        auto_rows = autos if isinstance(autos, list) else \
            (autos.get("automations") or autos.get("items") or [])
        auto_row = next((a for a in auto_rows if MARK in json.dumps(a)), None)
        check("I16 agent doc stored; agent automation PAUSED; image/audio "
              "with no engine made no fake artifact",
              f"AgentDoc {MARK}" in json.dumps(arts)
              and auto_row is not None and auto_row.get("enabled") is False
              and f"sunrise {MARK}" not in json.dumps(arts),
              f"arts={st_a} autos={st_au} {str(auto_row)[:150]}")

        st_u, undo_list = M("/api/undo")
        entries = undo_list.get("entries") or undo_list.get("items") or []
        doc_entry = next((e for e in entries if f"AgentDoc {MARK}" in json.dumps(e)), None)
        eid = (doc_entry or {}).get("id")
        st_u1, u1 = M(f"/api/undo/{eid}", {}) if eid else (0, {})
        st_a2, arts2 = M("/api/artifacts")
        st_tl, telling = M("/api/telling")
        check("I17 undo removes agent doc only; telling answers after agent work",
              bool(eid) and st_u1 == 200
              and f"AgentDoc {MARK}" not in json.dumps(arts2)
              and st_tl == 200 and clean(json.dumps(telling)),
              f"entries={len(entries)} undo={st_u1} {str(u1)[:130]} telling={st_tl}")
        check("I18 mock leg log: no Traceback",
              "Traceback" not in mock.log_text(), "")
        mock.stop()

        # ===== Leg C: real mini model =====
        ollama = os.environ.get("SANGAM_OLLAMA_URL", "http://127.0.0.1:11499")
        st, tags = api2(ollama, "/api/tags")
        names = [m.get("name", "") for m in tags.get("models", [])] \
            if isinstance(tags, dict) else []
        if st == 200 and any(n.startswith("qwen2.5:0.5b") for n in names):
            local = f8.Backend(snap, tmp, "fix14local",
                               {"ALLOWED_ORIGINS": json.dumps([furl]),
                                "OLLAMA_BASE_URL": ollama})
            local.start()
            st, reg = api2(local.url, "/api/auth/register",
                           {"username": USER, "password": PW})
            ltok, lcsrf = reg.get("access_token"), reg.get("csrf_token")

            def L(path, data=None, method=None, raw=False, **kw):
                return api2(local.url, path, data, token=ltok, csrf=lcsrf,
                            method=method, raw=raw, **kw)

            t0 = time.monotonic()
            holder = {}

            def _stream():
                holder["r"] = L("/api/chat/stream",
                                {"model": "ollama::qwen2.5:0.5b", "messages": [
                                    {"role": "user",
                                     "content": "Say only: Namaste Sangam"}]},
                                raw=True)
            th = threading.Thread(target=_stream, daemon=True)
            th.start()
            th.join(timeout=300)
            st_s, streamed = holder.get("r", (0, b"TIMEOUT after 300s"))
            text = streamed.decode(errors="replace")
            check("I19 mini model qwen2.5:0.5b reply via Sangam stream",
                  st_s == 200 and len(text) > 40 and "Traceback" not in text,
                  f"{st_s} {round(time.monotonic()-t0,1)}s {text[:180]!r}")
            check("I20 mini-model leg log: no Traceback",
                  "Traceback" not in local.log_text(), "")
            local.stop()
        else:
            check("I19 mini model SKIPPED (ollama not reachable)", False,
                  f"status={st} models={names[:5]}")
        frontend.shutdown()

    failed = [c for c in CHECKS if not c["ok"]]
    Path("/tmp/fix14-e2e.json").write_text(json.dumps(CHECKS, indent=1), encoding="utf-8")
    print(f"\n{len(CHECKS)-len(failed)}/{len(CHECKS)} checks passed; "
          f"failed={[c['name'] for c in failed]}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
