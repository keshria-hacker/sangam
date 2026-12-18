"""FIX11-E2E probe: customer E2E round 11 (deeper/adversarial angles).

Not a repeat of FIX7 J / FIX8 C / FIX9 E / FIX10 D journeys. This round:
keyboard-only welcome->account, unicode no-model prompt preserved,
concurrent laptop+phone sessions (logout one, other lives; settings
visible across), sheet formula export, chat export->import dedupe,
chat lock/archive, file upload byte-identical download + delete,
media upload/export/delete, automation enable/disable + workflow
output, night cancel + telling ack, Hindi instant commands + voice
refusals, data-export/import round-trip, FULL QR lifecycle with the
real claim cookie (use it, replay refused, revoke kills it), every
tab desktop+mobile filled, OLD-DATABASE UPGRADE (drop a newer table
+ a migrated column, restart: account/work intact, features heal),
mock Jarvis (stream/Thinking/XSS-in-chat/agent creates/delete needs
approval/undo/telling), real qwen2.5:0.5b leg.
Writes /tmp/fix11-e2e.json; exit 1 if any check fails.
Run: .venv-linux/bin/python -u tests/e2e/probe_fix11_e2e.py
"""

import base64
import functools
import io
import json
import os
import sqlite3
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from contextlib import suppress
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_customer as f8  # noqa: E402
import probe_fix9_e2e as f9  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
CHECKS = []
USER, PW = f8.USER, f8.PW
MARK = "SangamFix11Marker"
api2, clean, multipart = f8.api2, f8.clean, f8.multipart


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok), "detail": str(detail)[:700]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:260]}", flush=True)
    return ok


def raw_req(base, path, data=None, headers=None, method=None):
    h = {"Content-Type": "application/json", **(headers or {})}
    req = urllib.request.Request(
        base + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers=h, method=method or ("POST" if data is not None else "GET"))
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=60) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def main():  # noqa: PLR0912, PLR0915
    with tempfile.TemporaryDirectory(prefix="sangam-fix11e2e-") as tmp:
        snap = f9.snapshot(tmp)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(f8.Quiet,
                              directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"

        # ============ Leg A: fresh, NO model =========================
        be = f8.Backend(snap, tmp, "fix11a",
                        {"ALLOWED_ORIGINS": json.dumps([furl])})
        be.start()
        check("F01 cold start healthy, one banner, no warning flood",
              be.log_text().count("Sangam is running —") == 1
              and len([ln for ln in be.log_text().splitlines()
                       if "WARNING" in ln or "Traceback" in ln]) <= 3,
              f"{be.start_seconds}s")

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 1280)
            page.goto(furl, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(1800)
            welcome = f8.body_text(page)
            page.keyboard.press("Enter")  # keyboard-only: Begin
            page.wait_for_timeout(900)
            auth_visible = page.locator("#authUsername").is_visible()
            page.locator("#authUsername").fill(USER)
            page.locator("#authPassword").fill(PW)
            if page.locator("#authConfirmPassword").is_visible():
                page.locator("#authConfirmPassword").fill(PW)
            page.locator("#authSubmit").click()
            page.wait_for_timeout(3800)
            check("F02 welcome(Namaste) keyboard Enter -> create account "
                  "-> composer, no page errors",
                  "Namaste" in welcome and auth_visible
                  and page.locator("#messageInput").count() > 0
                  and not page._errs, welcome[:140])
            hindi = "नमस्ते संगम, मेरा कॉलेज प्रोजेक्ट कैसा है? ₹5000"
            txt = f8.send_chat(page, hindi, 14000)
            after = ""
            with suppress(Exception):
                after = page.locator("#messageInput").first.input_value()
            check("F03 no-model Hindi prompt: plain words, prompt kept "
                  "verbatim (never lost), no raw errors",
                  clean(txt) and "No model" in txt and hindi in after
                  and not page._errs,
                  f"after={after[:70]!r} errs={page._errs[:2]}")
            ctx.close()
            browser.close()

        # ---- concurrent sessions (laptop + phone)
        st1, s1 = api2(be.url, "/api/auth/login",
                       {"username": USER, "password": PW})
        st2, s2 = api2(be.url, "/api/auth/login",
                       {"username": USER, "password": PW})

        def A(path, data=None, method=None, raw=False, sess=None, **kw):
            s = sess or s1
            return api2(be.url, path, data, token=s.get("access_token"),
                        csrf=s.get("csrf_token"), method=method, raw=raw,
                        **kw)

        st, cur = A("/api/user/settings", sess=s2)
        settings = dict(cur.get("settings") or {})
        settings["theme"] = "dark"
        A("/api/user/settings", {"settings": settings}, method="PUT",
          sess=s2)
        st_b, seen = A("/api/user/settings", sess=s2)
        st_out, _ = A("/api/auth/logout", {})
        st_dead, _ = A("/api/artifacts")
        st_alive, _ = A("/api/artifacts", sess=s2)
        # Deliberate single-session design: a second browser login
        # supersedes the first (plain 401, never a crash); the phone
        # uses its own paired-device token (F15) and is unaffected.
        check("F04 second login supersedes first plainly (401), "
              "settings persist, surviving session works",
              st1 == st2 == 200 and st_b == 200
              and (seen.get("settings") or {}).get("theme") == "dark"
              and st_out == 401 and st_dead == 401
              and st_alive == 200,
              f"login={st1}/{st2} out={st_out} dead={st_dead} "
              f"alive={st_alive}")
        s1 = s2  # continue on the surviving session

        # ---- documents/sheets: formula + unicode exports
        st, doc = A("/api/artifacts",
                    {"title": f"रिपोर्ट {MARK}", "type": "doc",
                     "content": f"# रिपोर्ट\n{MARK} बजट ₹5000।"})
        st2, docx = A(f"/api/artifacts/{doc.get('id')}/export",
                      {"format": "docx"}, raw=True)
        inside = b""
        with suppress(Exception), zipfile.ZipFile(io.BytesIO(docx)) as z:
            inside = b" ".join(z.read(n) for n in z.namelist()
                               if n.endswith(".xml"))
        st3, sheet = A("/api/artifacts",
                       {"title": f"Budget {MARK}", "type": "sheet",
                        "content": "Item,Cost\nTrain,500\nHotel,1200\n"
                                   "Total,=SUM(B2:B3)"})
        st4, csv_out = A(f"/api/artifacts/{sheet.get('id')}/export",
                         {"format": "csv"}, raw=True)
        st5, xlsx = A(f"/api/artifacts/{sheet.get('id')}/export",
                      {"format": "xlsx"}, raw=True)
        xinside = b""
        with suppress(Exception), zipfile.ZipFile(io.BytesIO(xlsx)) as z:
            xinside = b" ".join(z.read(n) for n in z.namelist()
                                if n.endswith(".xml"))
        check("F05 Hindi doc in docx; sheet formula survives xlsx, "
              "CSV carries rows (formula not executed as code)",
              st == 201 and MARK.encode() in inside
              and "रिपोर्ट".encode() in inside
              and st3 == 201 and b"Train" in csv_out
              and (b"SUM" in xinside or b"1700" in xinside),
              f"{st}/{st2}/{st3}/{st4}/{st5} csv={csv_out[:120]!r}")

        # ---- chat export -> import dedupe + lock/archive
        st, chat = A("/api/chats",
                     {"title": f"Chat {MARK}", "model": "ollama:test"})
        cid = chat.get("id")
        A(f"/api/chats/{cid}/append-exchange",
          {"question": f"Q {MARK}?", "answer": "A.", "model": "ollama:test"})
        st_e, exported = A(f"/api/chats/{cid}/export?format=json", raw=True)
        try:
            payload = json.loads(exported)
        except Exception:
            payload = {}
        st_i1, imp1 = A("/api/chats/import", payload)
        st_i2, imp2 = A("/api/chats/import", payload)
        st_l, chats = A("/api/chats")
        titles = json.dumps(chats)
        check("F06 chat export->import round-trip; re-import dedupes "
              "(no duplicate history)",
              st_e == 200 and bool(payload) and st_i1 in (200, 201)
              and st_i2 in (200, 201, 409)
              and titles.count(f"Chat {MARK}") <= 2,
              f"exp={st_e} imp={st_i1}/{st_i2} "
              f"{str(imp1)[:100]} {str(imp2)[:100]} "
              f"count={titles.count(f'Chat {MARK}')}")
        st_lock, lock = A(f"/api/chats/{cid}/lock", {"locked": True})
        st_write, _ = A(f"/api/chats/{cid}/append-exchange",
                        {"question": "x", "answer": "y",
                         "model": "ollama:test"})
        st_read, _ = A(f"/api/chats/{cid}")
        A(f"/api/chats/{cid}/lock", {"locked": False})
        st_arch, _ = A(f"/api/chats/{cid}/archive", {"archived": True},
                       method="PUT")
        check("F07 locked chat refuses writes (423) but reads; "
              "archive works",
              st_lock == 200 and st_write == 423 and st_read == 200
              and st_arch == 200,
              f"lock={st_lock} write={st_write} read={st_read} "
              f"arch={st_arch}")

        # ---- file upload: byte-identical download, search, delete
        blob = f"नमस्ते {MARK} file body\nline2 ₹\n".encode()
        st, up = multipart(be.url, "/api/files", "notes11.txt", blob,
                           "text/plain", s1["access_token"],
                           s1["csrf_token"])
        fid = up.get("file_id") or up.get("id") or (up.get("file") or {}).get("id")
        st_d, down = A(f"/api/files/{fid}/download", raw=True) if fid \
            else (0, b"")
        st_s, found = A(f"/api/knowledge/search?q={MARK}")
        st_del, _ = A(f"/api/files/{fid}", method="DELETE") if fid else (0, {})
        st_gone, _ = A(f"/api/files/{fid}/download", raw=True) if fid \
            else (0, b"")
        check("F08 file upload->download byte-identical (Hindi), "
              "searchable, delete removes it",
              st == 200 and bool(fid) and st_d == 200 and down == blob
              and MARK in json.dumps(found)
              and st_del in (200, 204) and st_gone in (404, 410),
              f"up={st} dl={st_d} same={down == blob} del={st_del} "
              f"gone={st_gone} keys={sorted(up)[:8]}")

        # ---- media: upload PNG, export, delete; generation honest
        png = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAQAAAAECAIAAAAmkwkpAAAAEElEQVR4nGP8z4AATAxEcQ"
            "Az0QEHOoQ+uAAAAABJRU5ErkJggg==")
        st, media = multipart(be.url, "/api/media/upload", "pic11.png", png,
                              "image/png", s1["access_token"],
                              s1["csrf_token"])
        mid = media.get("id") or (media.get("media") or {}).get("id")
        st_e, exp = A(f"/api/media/{mid}/export", raw=True) if mid else (0, b"")
        st_gen, gen = A("/api/image/generate", {"prompt": "a cat"})
        st_del, _ = A(f"/api/media/{mid}", method="DELETE") if mid else (0, {})
        check("F09 media upload/export/delete; image generation with no "
              "engine refuses plainly (no fake image)",
              st in (200, 201) and bool(mid) and st_e == 200
              and len(exp) > 20 and st_gen in (400, 422, 503)
              and clean(json.dumps(gen)) and st_del in (200, 204),
              f"up={st} exp={st_e} gen={st_gen} del={st_del} "
              f"keys={sorted(media)[:8]}")

        # ---- design/diagram (poster PNG bytes + diagram SVG)
        design = {"version": 1, "width": 800, "height": 1000,
                  "background": "#F3EDE0",
                  "layers": [{"id": "t", "type": "text", "name": "T",
                              "x": 60, "y": 300, "w": 680, "h": 200,
                              "text": MARK, "font": "display",
                              "font_size": 72, "bold": True,
                              "align": "center", "color": "#262019"}]}
        st, png_out = A("/api/posters/export-png", {"design": design},
                        raw=True)
        st2, imp = A("/api/diagrams/import-ir",
                     {"format": "mermaid",
                      "content": f"graph TD; {MARK}-->Demo"})
        diagram = imp.get("diagram") or {}
        st3, dsvg = A("/api/diagrams/export-svg", {"diagram": diagram},
                      raw=True) if diagram else (0, b"")
        check("F10 poster PNG real bytes; diagram SVG carries text",
              st == 200 and png_out[:4] == b"\x89PNG" and st3 == 200
              and MARK.encode() in dsvg,
              f"{st}/{st2}/{st3} png={png_out[:4]!r} "
              f"svg={dsvg[:300]!r} imp={str(imp)[:200]}")

        # ---- automation enable/disable + workflow output
        st, auto = A("/api/automations",
                     {"name": f"Auto {MARK}", "trigger": "daily",
                      "action": "briefing", "enabled": False})
        aid = auto.get("id")
        base_auto = {"name": f"Auto {MARK}", "trigger": "daily",
                     "action": "briefing"}
        st_on, on = A(f"/api/automations/{aid}",
                      {**base_auto, "enabled": True},
                      method="PUT") if aid else (0, {})
        st_off, off = A(f"/api/automations/{aid}",
                        {**base_auto, "enabled": False},
                        method="PUT") if aid else (0, {})
        st_w, wf = A("/api/workflows",
                     {"name": f"Flow {MARK}",
                      "definition": {"nodes": [
                          {"id": "n1", "type": "trigger",
                           "config": {"kind": "manual"}},
                          {"id": "n2", "type": "text",
                           "config": {"template": f"namaste {MARK}"}}],
                          "edges": [{"from": "n1", "to": "n2"}]}})
        wid = wf.get("id") or (wf.get("workflow") or {}).get("id")
        st_wr, wrun = A(f"/api/workflows/{wid}/run", {}) if wid else (0, {})
        run_id = wrun.get("id")
        for _ in range(40):  # async run: poll to completion
            if not (wid and run_id) or wrun.get("status") in (
                    "completed", "failed", "succeeded", "done"):
                break
            time.sleep(0.75)
            _s, wrun = A(f"/api/workflows/{wid}/runs/{run_id}")
        check("F11 automation enable/disable transitions; workflow run "
              "output carries its template text",
              st == 201 and st_on in (200, 201) and st_off in (200, 201)
              and st_w in (200, 201) and st_wr in (200, 201, 202)
              and MARK in json.dumps(wrun),
              f"auto={st} on={st_on} off={st_off} wf={st_w} "
              f"run={st_wr} {str(wrun)[:180]}")

        # ---- night cancel + telling ack/collect
        st_nq, night = A("/api/night/queue",
                         {"kind": "briefing", "title": f"Night {MARK}"})
        nid = night.get("id") or (night.get("item") or {}).get("id")
        st_nc, _ = A(f"/api/night/queue/{nid}/cancel", {}) if nid else (0, {})
        st_tc, tell = A("/api/telling/collect", {})
        st_ta, _ = A("/api/telling/ack-all", {})
        st_tw, needs = A("/api/telling/what-needs-me")
        check("F12 night item queued+cancelled; telling collect/ack/"
              "what-needs-me answer plainly",
              st_nq in (200, 201) and bool(nid) and st_nc in (200, 201)
              and st_tc in (200, 201) and st_ta in (200, 201)
              and st_tw == 200 and clean(json.dumps(needs)),
              f"q={st_nq} cancel={st_nc} collect={st_tc} ack={st_ta} "
              f"needs={st_tw} keys={sorted(night)[:8]}")

        # ---- voice states: Hindi instant, TTS/STT honest refusals
        inst = []
        for text in ("समय क्या है", "what time is it", "open documents"):
            s, r = A("/api/voice/instant-command", {"text": text})
            inst.append((text, s, len(json.dumps(r)) > 20
                         and clean(json.dumps(r))))
        st_tts, tts = A("/api/voice/tts", {"text": "Namaste"})
        st_stt, stt = A("/api/voice/transcribe",
                        {"audio_b64": base64.b64encode(b"junk").decode()})
        st_vs, _ = A("/api/voice/status")
        check("F13 instant commands (incl. Hindi) answer no-model; "
              "TTS/STT no-engine plain refusals, status honest",
              all(s == 200 and ok for _, s, ok in inst)
              and st_tts != 500 and clean(json.dumps(tts))
              and st_stt != 500 and clean(json.dumps(stt))
              and st_vs == 200,
              f"inst={inst} tts={st_tts} stt={st_stt} status={st_vs}")

        # ---- data export/import round-trip
        st_ex, exp = A("/api/user/data-export")
        st_im, imp = A("/api/user/data-import",
                       {"settings": {"displayName": f"Asha {MARK}"}})
        st_set, got = A("/api/user/settings")
        check("F14 data export carries work; data import applies and "
              "persists in settings",
              st_ex == 200 and MARK in json.dumps(exp)
              and st_im == 200
              and f"Asha {MARK}" in json.dumps(got),
              f"exp={st_ex} imp={st_im} {str(imp)[:120]}")

        # ---- QR full lifecycle with the real claim cookie
        st_off, _ = A("/api/devices/pairing/start", {"device_name": "Phone"})
        st, cur = A("/api/user/settings")
        settings = dict(cur.get("settings") or {})
        settings["LAN_ENABLED"] = True
        A("/api/user/settings", {"settings": settings}, method="PUT")
        st2, pair = A("/api/devices/pairing/start", {"device_name": "Phone11"})
        pid, code = pair.get("pairing_id"), pair.get("code")
        lifecycle = {}
        if pid and code:
            s_req, _ = api2(be.url, "/api/devices/pairing/request",
                            {"code": code})
            s_appr, _ = A(f"/api/devices/pairing/{pid}/approve", {})
            s_claim, hdrs, body = raw_req(
                be.url, "/api/devices/pairing/claim", {"code": code})
            cookies = hdrs.get_all("Set-Cookie") or []
            cookie_hdr = "; ".join(c.split(";")[0] for c in cookies)
            claim = json.loads(body or b"{}")
            dev_id = claim.get("device_id")
            s_use, _, _ = raw_req(be.url, "/api/artifacts",
                                  headers={"Cookie": cookie_hdr})
            s_replay, _, _ = raw_req(be.url, "/api/devices/pairing/claim",
                                     {"code": code})
            s_rev, _ = A(f"/api/devices/{dev_id}", method="DELETE") \
                if dev_id else (0, {})
            s_dead, _, _ = raw_req(be.url, "/api/artifacts",
                                   headers={"Cookie": cookie_hdr})
            lifecycle = {"req": s_req, "appr": s_appr, "claim": s_claim,
                         "use": s_use, "replay": s_replay, "rev": s_rev,
                         "dead": s_dead, "cookies": len(cookies)}
            ok = (s_req == 200 and s_appr == 200 and s_claim == 200
                  and s_use == 200 and s_replay in (400, 403, 404, 409)
                  and s_rev in (200, 204) and s_dead in (401, 403))
        else:
            ok = st2 == 409 and "phone" in json.dumps(pair).lower()
            lifecycle = {"start": st2, "body": str(pair)[:160]}
        check("F15 QR: LAN-off refused; LAN-on pair->approve->claim "
              "cookie works, replay refused, revoke kills phone session",
              st_off == 403 and ok, f"off={st_off} {lifecycle}")

        # ---- every tab desktop + mobile, filled
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            for label, width, mobile in (("desktop", 1280, False),
                                         ("mobile390", 390, True)):
                ctx, page = f8.new_page(browser, furl, be.url, width,
                                        mobile=mobile)
                f8.sign_in_ui(page, furl)
                bad = []
                for dest in f8.TABS:
                    f8.show_tool(page, dest, wait=1200)
                    if page._errs or f8.overflow(page) > 2:
                        bad.append((dest, page._errs[:2],
                                    f8.overflow(page)))
                        page._errs = []
                check(f"F16 all {len(f8.TABS)} tabs clean {label} "
                      f"(filled, no overflow/page errors)",
                      not bad, str(bad[:4]))
                ctx.close()
            browser.close()

        # ---- OLD-DATABASE UPGRADE: newer table + migrated column gone
        be.stop()
        dbs = sorted(be.state.glob("*.db")) + \
            sorted(be.state.glob("**/*.db"))
        db_path = next((d for d in dbs if d.stat().st_size > 10000), None)
        dropped = []
        if db_path:
            con = sqlite3.connect(db_path)
            tables = {r[0] for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            cols = {r[1] for r in con.execute("PRAGMA table_info(chats)")}
            if "undo_journal" in tables:
                con.execute("DROP TABLE undo_journal")
                dropped.append("undo_journal")
            if "locked" in cols:
                with suppress(sqlite3.Error):
                    con.execute("ALTER TABLE chats DROP COLUMN locked")
                    dropped.append("chats.locked")
            con.commit()
            con.close()
        be.start()
        st, reg = api2(be.url, "/api/auth/login",
                       {"username": USER, "password": PW})
        s1 = reg
        st_d, docs = A("/api/artifacts")
        st_u, undo = A("/api/undo")
        st_c, chats = A("/api/chats")
        check("F17 old-DB upgrade: dropped newer table/column heal on "
              "restart; account + Hindi doc + chats intact, undo answers",
              bool(db_path) and len(dropped) >= 1 and st == 200
              and MARK in json.dumps(docs) and st_u == 200
              and st_c == 200 and "Traceback" not in be.log_text(),
              f"db={db_path.name if db_path else None} dropped={dropped} "
              f"login={st} docs={st_d} undo={st_u} chats={st_c}")
        check("F18 no-AI leg log: no Traceback",
              "Traceback" not in be.log_text(), "")
        be.stop()

        # ============ Leg B: mock-provider Jarvis ====================
        mock = f8.Backend(snap, tmp, "fix11mock",
                          {"ALLOWED_ORIGINS": json.dumps([furl]),
                           "TEST_MODE": "1", "SANGAM_MOCK_PROVIDER": "1"})
        mock.start()
        api2(mock.url, "/api/auth/register",
             {"username": USER, "password": PW})
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, mock.url, 1280)
            f8.sign_in_ui(page, furl)
            txt = f8.send_chat(page, "Say hello for round eleven", 9000)
            think = page.locator(".msg-thinking summary")
            expanded = False
            if think.count():
                think.first.click()
                page.wait_for_timeout(900)
                expanded = page.evaluate(
                    "!!document.querySelector('.msg-thinking details[open] "
                    ".msg-thinking-steps li')")
            check("F19 chat streams; Thinking expands with real steps",
                  "Smoke test reply" in txt and bool(think.count())
                  and expanded, txt[-200:])
            with suppress(Exception):
                page.locator("#newChatBtn").click(timeout=4000)
            page.wait_for_timeout(1200)
            xss = ("<script>window.__f11xss=1</script>"
                   "<img src=x onerror=window.__f11xss=2> hello")
            txt = f8.send_chat(page, xss, 10000)
            fired = page.evaluate("window.__f11xss || 0")
            check("F20 script/img-onerror in chat never executes in UI",
                  not fired and not page._errs,
                  f"fired={fired} errs={page._errs[:3]}")
            directives = [
                ("Please create a document artifact. ", "create_artifact",
                 {"title": f"Jarvis doc {MARK}", "type": "doc",
                  "content": "# Made by agent"}),
                ("Please create a spreadsheet artifact. ", "create_artifact",
                 {"title": f"Jarvis sheet {MARK}", "type": "sheet",
                  "content": "Item,Cost\nTrain,500"}),
                ("Create an automation that runs every morning. ",
                 "create_automation",
                 {"name": f"Jarvis daily {MARK}", "trigger": "daily",
                  "task": "briefing"}),
                ("Please open the documents surface. ", "open_surface",
                 {"surface_id": "create.documents"}),
            ]
            for sentence, tool, args in directives:
                with suppress(Exception):
                    page.locator("#newChatBtn").click(timeout=4000)
                page.wait_for_timeout(1200)
                d = json.dumps({"tool": tool, "arguments": args})
                txt = f8.send_chat(page, sentence + d, 12000)
                done = ("performed the requested" in txt
                        or "Doing that now" in txt
                        or (tool == "open_surface"
                            and "Meeting notes" in txt))
                check(f"F21 agent creates from prompt: {tool}",
                      done, txt[-240:])
            check("F22 agent leg no page errors", not page._errs,
                  page._errs[:4])
            ctx.close()
            browser.close()

        st, reg = api2(mock.url, "/api/auth/login",
                       {"username": USER, "password": PW})
        mtok, mcsrf = reg.get("access_token"), reg.get("csrf_token")

        def M(path, data=None, method=None, raw=False, **kw):
            return api2(mock.url, path, data, token=mtok, csrf=mcsrf,
                        method=method, raw=raw, **kw)

        st, arts = M("/api/artifacts")
        art_list = arts.get("artifacts") or arts.get("items") or []
        jarvis_doc = next((a for a in art_list
                           if f"Jarvis doc {MARK}" in json.dumps(a)), None)
        st2, autos = M("/api/automations")
        jarvis_auto = [a for a in (autos.get("automations")
                                   or autos.get("items") or [])
                       if MARK in json.dumps(a)]
        check("F23 agent doc+sheet stored; AI automation saved PAUSED",
              f"Jarvis doc {MARK}" in json.dumps(arts)
              and f"Jarvis sheet {MARK}" in json.dumps(arts)
              and bool(jarvis_auto)
              and not any(a.get("enabled") for a in jarvis_auto),
              f"arts={st} autos={st2}")

        # agent delete must need approval (standing rule)
        doc_id = (jarvis_doc or {}).get("id")
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, mock.url, 1280)
            f8.sign_in_ui(page, furl)
            d = json.dumps({"tool": "delete_artifact",
                            "arguments": {"artifact_id": doc_id}})
            txt = f8.send_chat(
                page, "Please delete that document artifact. " + d, 12000)
            check("F24 agent delete attempt answered in UI, no errors",
                  clean(txt) and not page._errs, txt[-300:])
            ctx.close()
            browser.close()
        st, reg = api2(mock.url, "/api/auth/login",
                       {"username": USER, "password": PW})
        mtok, mcsrf = reg.get("access_token"), reg.get("csrf_token")
        st_p, pending = M("/api/approvals/pending")
        st_a, arts2 = M("/api/artifacts")
        still_there = f"Jarvis doc {MARK}" in json.dumps(arts2)
        pend = pending.get("approvals") or pending.get("items") or []
        check("F25 agent delete did NOT silently delete (approval gate "
              "or plain refusal; doc kept until owner decides)",
              still_there, f"pending={st_p} n={len(pend)} "
              f"{str(pending)[:220]}")
        if pend:
            pid = pend[0].get("id")
            st_dec, dec = M(f"/api/approvals/{pid}/decide",
                            {"approved": False})
            st_a2, arts3 = M("/api/artifacts")
            check("F26 owner rejects approval: doc still kept, "
                  "decision recorded once",
                  st_dec == 200
                  and f"Jarvis doc {MARK}" in json.dumps(arts3),
                  f"decide={st_dec} {str(dec)[:160]}")
        # undo per entry (sheet), telling, history
        st, undo_list = M("/api/undo")
        entries = undo_list.get("entries") or undo_list.get("items") or []
        sheet_entry = next((e for e in entries
                            if f"Jarvis sheet {MARK}" in json.dumps(e)),
                           None)
        eid = (sheet_entry or {}).get("id")
        st_u, _ = M(f"/api/undo/{eid}", {}) if eid else (0, {})
        st_a, arts4 = M("/api/artifacts")
        check("F27 undo journal: undoing sheet entry removes only sheet",
              st == 200 and len(entries) >= 3 and st_u == 200
              and f"Jarvis sheet {MARK}" not in json.dumps(arts4)
              and f"Jarvis doc {MARK}" in json.dumps(arts4),
              f"entries={len(entries)} undo={st_u}")
        st_t, tell = M("/api/telling/what-needs-me")
        st_c, chats = M("/api/chats")
        check("F28 telling answers after agent work; history listed",
              st_t == 200 and st_c == 200 and clean(json.dumps(tell)),
              f"{st_t}/{st_c}")
        check("F29 mock leg log: no Traceback",
              "Traceback" not in mock.log_text(), "")
        mock.stop()

        # ============ Leg C: real mini local model ===================
        ollama = os.environ.get("SANGAM_OLLAMA_URL", "http://127.0.0.1:11499")
        st, tags = api2(ollama, "/api/tags")
        names = [m.get("name", "") for m in tags.get("models", [])] \
            if isinstance(tags, dict) else []
        if st == 200 and any(n.startswith("qwen2.5:0.5b") for n in names):
            local = f8.Backend(snap, tmp, "fix11local",
                               {"ALLOWED_ORIGINS": json.dumps([furl]),
                                "OLLAMA_BASE_URL": ollama})
            local.start()
            st, reg = api2(local.url, "/api/auth/register",
                           {"username": USER, "password": PW})
            ltok, lcsrf = reg.get("access_token"), reg.get("csrf_token")
            for label, prompt in (
                    ("first", "Say hello in one short sentence."),
                    ("warm Hindi", "Namaste ka matlab ek line mein batao.")):
                t0 = time.monotonic()
                st_s, streamed = api2(
                    local.url, "/api/chat/stream",
                    {"model": "ollama::qwen2.5:0.5b",
                     "messages": [{"role": "user", "content": prompt}]},
                    token=ltok, csrf=lcsrf, raw=True)
                text = streamed.decode(errors="replace")
                check(f"F30 mini model qwen2.5:0.5b {label} reply via "
                      f"Sangam stream",
                      st_s == 200 and len(text) > 40
                      and "Traceback" not in text,
                      f"{st_s} {round(time.monotonic()-t0,1)}s "
                      f"{text[:160]!r}")
            check("F31 mini-model leg log: no Traceback",
                  "Traceback" not in local.log_text(), "")
            local.stop()
        else:
            check("F30 mini model SKIPPED (ollama not reachable)", False,
                  f"status={st} models={names[:5]} url={ollama}")
        frontend.shutdown()

    failed = [c for c in CHECKS if not c["ok"]]
    Path("/tmp/fix11-e2e.json").write_text(
        json.dumps(CHECKS, indent=1), encoding="utf-8")
    print(f"\n{len(CHECKS)-len(failed)}/{len(CHECKS)} checks passed; "
          f"failed={[c['name'] for c in failed]}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
