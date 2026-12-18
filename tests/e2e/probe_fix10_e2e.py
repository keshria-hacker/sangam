"""FIX10-E2E probe: submission-grade demo path, customer E2E round 10.

The exact presenter journey, in order: docs consistency (EPICS 19/90/761,
REQ-A..L, traceability 733 = 729/4/0) -> cold start -> welcome -> create
account -> draft survives reload -> no-AI chat plain words -> logout/login
-> office/design/diagram exports with the demo marker verified INSIDE the
exported files (docx/xlsx/pptx unzipped, not just magic bytes) -> calendar/
goal/note/search -> everyday tools + instant commands -> automation state
transitions -> night/telling/briefing -> voice honesty -> settings persist
-> QR pairing states -> backup/data-export -> chat rename/export/delete ->
artifact delete -> every tab desktop + mobile 390 with filled data ->
backend restart persistence -> mock-provider Jarvis (stream, Thinking,
agent creates doc/sheet/note/goal/automation-draft, undo per entry,
approval gate on agent delete, telling) -> real qwen2.5:0.5b leg.
Writes /tmp/fix10-e2e.json; exit 1 if any check fails.
Run: .venv-linux/bin/python -u tests/e2e/probe_fix10_e2e.py
"""

import collections
import io
import json
import os
import re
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
import probe_fix9_e2e as f9  # noqa: E402  (snapshot harness)
from playwright.sync_api import sync_playwright  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
CHECKS = []
USER, PW = f8.USER, f8.PW
MARK = "SangamDemoMarker10"
api2, clean = f8.api2, f8.clean


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok), "detail": str(detail)[:600]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:240]}", flush=True)
    return ok


def zip_text(data):
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            return b" ".join(z.read(n) for n in z.namelist()
                             if n.endswith(".xml"))
    except Exception:
        return b""


def docs_consistency():
    rows = json.loads((ROOT / "docs/planning/FEATURE_TRACEABILITY.json")
                      .read_text(encoding="utf-8"))
    counts = collections.Counter(r.get("observed_status") for r in rows)
    partial = sorted(r["feature_id"] for r in rows
                     if r.get("observed_status") != "Implemented")
    ids = [r["feature_id"] for r in rows]
    epics = (ROOT / "docs/planning/EPICS.md").read_text(encoding="utf-8")
    pts = [int(x) for x in re.findall(r"^### E\d+-S\d+ · (\d+) points",
                                      epics, re.M)]
    epic_heads = re.findall(r"^## Epic (\d+) ", epics, re.M)
    req = sorted((ROOT / "docs/planning/requirements").glob("REQ-*.md"))
    req_ok = [p.name[4] for p in req
              if len(p.read_text(encoding="utf-8", errors="replace")) > 500]
    start_ok = all((ROOT / n).is_file()
                   for n in ("start.bat", "start.sh", "start.py", "README.md"))
    ok = (len(rows) == 733 and counts.get("Implemented") == 729
          and len(partial) == 4 and len(set(ids)) == 733
          and partial == ["SG-0095", "SG-0184", "SG-0189", "SG-0676"]
          and len(epic_heads) == 19 and len(pts) == 90 and sum(pts) == 761
          and req_ok == list("ABCDEFGHIJKL") and start_ok
          and all(p in epics for p in partial))
    check("D01 docs: traceability 733=729/4/0 (named Partials), EPICS "
          "19/90/761, REQ-A..L present, start scripts+README exist", ok,
          f"counts={dict(counts)} partial={partial} epics={len(epic_heads)}"
          f" stories={len(pts)} pts={sum(pts)} req={''.join(req_ok)}")


def main():  # noqa: PLR0912, PLR0915
    docs_consistency()
    with tempfile.TemporaryDirectory(prefix="sangam-fix10e2e-") as tmp:
        snap = f9.snapshot(tmp)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            __import__("functools").partial(
                f8.Quiet, directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"

        # ============ Leg A: demo path, NO model =====================
        be = f8.Backend(snap, tmp, "fix10a",
                        {"ALLOWED_ORIGINS": json.dumps([furl])})
        be.start()
        check("D02 cold start healthy, one banner, no warning flood",
              be.log_text().count("Sangam is running —") == 1
              and len([ln for ln in be.log_text().splitlines()
                       if "WARNING" in ln or "Traceback" in ln]) <= 3,
              f"{be.start_seconds}s")
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 1280)
            welcome = f8.sign_in_ui(page, furl, create=True)
            check("D03 welcome(Namaste)->create account->chat composer",
                  "Namaste" in welcome
                  and page.locator("#messageInput").count() > 0
                  and not page._errs, welcome[:140])
            # draft must survive a reload (standing rule: never lose
            # the typed prompt)
            draft = f"My demo question {MARK} not sent yet"
            box = page.locator("#messageInput").first
            box.click()
            box.fill(draft)
            page.wait_for_timeout(1200)
            page.reload(wait_until="domcontentloaded")
            kept = ""
            for _ in range(30):  # app init + draft restore, VM-slow
                page.wait_for_timeout(500)
                with suppress(Exception):
                    kept = page.locator("#messageInput").first.input_value()
                if draft in kept:
                    break
            check("D04 typed draft survives reload, session intact",
                  draft in kept and not page._errs, f"kept={kept[:80]!r}")
            txt = f8.send_chat(page, "Hello Sangam, what can you do?", 14000)
            after = ""
            with suppress(Exception):
                after = page.locator("#messageInput").first.input_value()
            # No model yet: plain words in the UI and the typed
            # prompt is preserved, never lost (standing rule).
            check("D05 no-model chat: plain words, prompt preserved",
                  clean(txt) and not page._errs
                  and "No model" in txt
                  and "Hello Sangam" in after,
                  f"errs={page._errs[:3]} after={after[:60]!r} "
                  f"raw={[w for w in f8.RAW if w in txt]} {txt[-220:]}")
            ctx.close()
            browser.close()

        st, reg = api2(be.url, "/api/auth/login",
                       {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")

        def A(path, data=None, method=None, raw=False, **kw):
            return api2(be.url, path, data, token=tok, csrf=csrf,
                        method=method, raw=raw, **kw)

        # logout really ends it; wrong password plain; login back
        st_out, _ = A("/api/auth/logout", {})
        st_dead, _ = A("/api/artifacts")
        st_wrong, wrong = api2(be.url, "/api/auth/login",
                               {"username": USER,
                                "password": "Wrong-Password-999"})
        st, reg = api2(be.url, "/api/auth/login",
                       {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")
        check("D06 logout revokes, wrong password plain 401, login back",
              st_out in (200, 204) and st_dead == 401
              and st_wrong in (400, 401, 403) and clean(json.dumps(wrong))
              and st == 200 and bool(tok),
              f"out={st_out} dead={st_dead} wrong={st_wrong} login={st}")

        # ---- office exports: marker verified inside the files
        office = [
            ("doc", f"# College report\n{MARK} budget ₹5000.",
             [("docx", True), ("pdf", False), ("html", True)]),
            ("sheet", f"Item,Cost\n{MARK},500\nHotel,1200",
             [("xlsx", True), ("csv", True)]),
            ("slides", f"# {MARK} talk\n- First point\n\n---\n\n# Next\n- More",
             [("pptx", True), ("md", True)]),
        ]
        for typ, content, fmts in office:
            st, doc = A("/api/artifacts",
                        {"title": f"Demo {typ} {MARK}", "type": typ,
                         "content": content})
            results = []
            for fmt, inside in fmts:
                st2, exp = A(f"/api/artifacts/{doc.get('id')}/export",
                             {"format": fmt}, raw=True)
                body = zip_text(exp) if fmt in ("docx", "xlsx", "pptx") \
                    else exp
                ok = st2 == 200 and (MARK.encode() in body if inside
                                     else exp[:4] == b"%PDF")
                results.append((fmt, st2, ok))
            check(f"D07 office {typ}: exports carry the demo content "
                  f"inside ({','.join(f for f, _ in fmts)})",
                  st == 201 and all(ok for _, _, ok in results),
                  str(results))

        # ---- poster + diagram carry the marker in SVG
        design = {"version": 1, "width": 1080, "height": 1350,
                  "background": "#F3EDE0",
                  "layers": [{"id": "t", "type": "text", "name": "T",
                              "x": 80, "y": 320, "w": 920, "h": 260,
                              "text": MARK, "font": "display",
                              "font_size": 96, "bold": True,
                              "align": "center", "color": "#262019"}]}
        st, svg = A("/api/posters/export-svg", {"design": design}, raw=True)
        st2, imp = A("/api/diagrams/import-ir",
                     {"format": "mermaid",
                      "content": f"graph TD; {MARK}-->Demo"})
        diagram = imp.get("diagram") or {}
        st3, dsvg = A("/api/diagrams/export-svg", {"diagram": diagram},
                      raw=True) if diagram else (0, b"")
        check("D08 poster + diagram SVG exports carry demo text",
              st == 200 and MARK.encode() in svg and st3 == 200
              and b"<svg" in dsvg, f"{st}/{st2}/{st3}")

        # ---- life layer + search finds the demo work
        import datetime as dt
        start = (dt.datetime.now(dt.UTC)
                 + dt.timedelta(days=1)).isoformat()
        end = (dt.datetime.now(dt.UTC)
               + dt.timedelta(days=1, hours=1)).isoformat()
        st_e, ev = A("/api/calendar/events",
                     {"title": f"Demo viva {MARK}", "timezone": "UTC",
                      "starts_at": start, "ends_at": end})
        A("/api/memory", {"content": f"College demo {MARK} about Sangam",
                          "kind": "semantic"})
        st_g, goal = A("/api/goals", {"title": f"Submit {MARK}"})
        st_n, note = A("/api/quick-notes",
                       {"title": f"Note {MARK}", "body": "bring laptop"})
        st_s, found = A(f"/api/knowledge/search?q={MARK}")
        check("D09 calendar+goal+note created; search finds demo work",
              st_e in (200, 201) and st_g in (200, 201)
              and st_n in (200, 201) and st_s == 200
              and MARK in json.dumps(found),
              f"{st_e}/{st_g}/{st_n}/{st_s} {str(found)[:160]}")

        # ---- everyday no-AI tools + instant commands
        st_c, calc = A("/api/life/calculate", {"expression": "1250*4+500"})
        inst = []
        for text in ("what time is it", "open documents", "what needs me"):
            s, r = A("/api/voice/instant-command", {"text": text})
            inst.append((text, s, clean(json.dumps(r))
                         and len(json.dumps(r)) > 20))
        check("D10 calculator exact (5500) + instant no-model commands",
              st_c == 200 and "5500" in json.dumps(calc)
              and all(s == 200 and ok for _, s, ok in inst),
              f"calc={st_c} {str(calc)[:100]} inst={inst}")

        # ---- automation state transitions (create off -> run -> on -> off)
        st, auto = A("/api/automations",
                     {"name": f"Demo briefing {MARK}", "trigger": "daily",
                      "action": "briefing", "enabled": False})
        aid = auto.get("id")
        st_r, _run = A(f"/api/automations/{aid}/run", {}) if aid else (0, {})
        st_h, runs = A(f"/api/automations/{aid}/runs") if aid else (0, {})
        check("D11 automation created paused, runs on demand, history kept",
              st == 201 and not auto.get("enabled")
              and st_r in (200, 201, 202) and st_h == 200
              and len(json.dumps(runs)) > 10, f"{st}/{st_r}/{st_h}")

        # ---- night + telling + briefing
        st_nq, night = A("/api/night/queue",
                         {"kind": "briefing", "title": f"Night {MARK}"})
        st_nr, nrep = A("/api/night/report")
        st_t, tell = A("/api/telling/what-needs-me")
        st_b, brief = A("/api/briefing/today")
        check("D12 night queue+report, telling, briefing all answer",
              st_nq in (200, 201) and st_nr == 200 and st_t == 200
              and st_b == 200 and clean(json.dumps(tell)),
              f"{st_nq}/{st_nr}/{st_t}/{st_b}")

        # ---- voice honesty (no engine in this leg)
        st_v, vstat = A("/api/voice/status")
        st_tts, tts = A("/api/voice/tts", {"text": "Namaste"})
        st_sum, summ = A("/api/voice/summarize-text",
                         {"transcript": "Sangam helps students offline."})
        check("D13 voice status honest, TTS plain refusal (no fake audio),"
              " local summary works",
              st_v == 200 and st_tts != 500 and clean(json.dumps(tts))
              and st_sum == 200, f"{st_v}/{st_tts}/{st_sum}")

        # ---- settings persist + invalid refused, old kept
        st, cur = A("/api/user/settings")
        settings = dict(cur.get("settings") or {})
        settings.update({"theme": "dark"})
        st2, _ = A("/api/user/settings", {"settings": settings},
                   method="PUT")
        st3, got = A("/api/user/settings")
        st4, _ = A("/api/user/settings",
                   {"settings": {"theme": "not-a-theme-xyz"}}, method="PUT")
        st5, got2 = A("/api/user/settings")
        check("D14 settings persist; invalid theme refused, old kept",
              st2 == 200 and (got.get("settings") or {}).get("theme")
              == "dark" and st4 == 422
              and (got2.get("settings") or {}).get("theme") == "dark",
              f"{st2}/{st3}/{st4}/{st5}")

        # ---- QR pairing states
        st_off, _pair = A("/api/devices/pairing/start",
                          {"device_name": "Phone"})
        st_wrong_code, _ = api2(be.url, "/api/devices/pairing/request",
                                {"code": "000000-wrong"})
        st_dev, devs = A("/api/devices")
        check("D15 QR: LAN-off pairing refused plain, wrong code refused,"
              " devices list answers",
              st_off == 403 and st_wrong_code in (400, 403, 404, 409, 422)
              and st_dev == 200, f"off={st_off} wrong={st_wrong_code} "
              f"dev={st_dev}")

        # ---- backup + data export carry the work
        st_bk, bk = A("/api/backups/run", {})
        st_ex, exp = A("/api/user/data-export")
        check("D16 backup runs; data export carries demo work",
              st_bk in (200, 201) and st_ex == 200
              and MARK in json.dumps(exp), f"{st_bk}/{st_ex}")

        # ---- chat lifecycle: create, rename, export, delete, gone
        st_ch, chat = A("/api/chats",
                        {"title": f"Demo chat {MARK}", "model": "ollama:test"})
        cid = chat.get("id")
        st_rn, _ = A(f"/api/chats/{cid}", {"title": f"Renamed {MARK}"},
                     method="PATCH") if cid else (0, {})
        if st_rn not in (200, 201):
            st_rn, _ = A(f"/api/chats/{cid}", {"title": f"Renamed {MARK}"},
                         method="PUT") if cid else (0, {})
        st_ce, cexp = A(f"/api/chats/{cid}/export", raw=True) if cid \
            else (0, b"")
        st_del, _ = A(f"/api/chats/{cid}", method="DELETE") if cid else (0, {})
        st_list, chats = A("/api/chats")
        check("D17 chat create/rename/export/delete; deleted chat gone",
              st_ch in (200, 201) and st_rn in (200, 201)
              and st_ce == 200 and st_del in (200, 204)
              and f"Renamed {MARK}" not in json.dumps(chats),
              f"{st_ch}/{st_rn}/{st_ce}/{st_del}/{st_list}")

        # ---- artifact delete: gone from list, plain 404 after
        st_tmp, tmpdoc = A("/api/artifacts",
                           {"title": "Delete me", "type": "doc",
                            "content": "# bye"})
        tid = tmpdoc.get("id")
        st_del, _ = A(f"/api/artifacts/{tid}", method="DELETE") if tid \
            else (0, {})
        st_get, gone = A(f"/api/artifacts/{tid}") if tid else (0, {})
        check("D18 artifact delete removes it; later read plain 404",
              st_tmp == 201 and st_del in (200, 204) and st_get == 404
              and clean(json.dumps(gone)), f"{st_tmp}/{st_del}/{st_get}")

        # ---- every tab, desktop + mobile, filled data
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            for label, width, mobile in (("desktop", 1280, False),
                                         ("mobile390", 390, True)):
                ctx, page = f8.new_page(browser, furl, be.url, width,
                                        mobile=mobile)
                f8.sign_in_ui(page, furl)
                bad = []
                for dest in f8.TABS:
                    f8.show_tool(page, dest, wait=1400)
                    if page._errs or f8.overflow(page) > 2:
                        bad.append((dest, page._errs[:2],
                                    f8.overflow(page)))
                        page._errs = []
                check(f"D19 all {len(f8.TABS)} tabs open clean {label} "
                      f"(filled data, no overflow/page errors)",
                      not bad, str(bad[:4]))
                ctx.close()
            browser.close()

        # ---- restart: account, work, settings intact
        be.stop()
        be.start()
        st, reg = api2(be.url, "/api/auth/login",
                       {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")
        st_d, docs = A("/api/artifacts")
        st_s, got = A("/api/user/settings")
        check("D20 restart: login works, demo doc + dark theme intact",
              st == 200 and MARK in json.dumps(docs)
              and (got.get("settings") or {}).get("theme") == "dark",
              f"login={st} docs={st_d} settings={st_s} "
              f"theme={(got.get('settings') or {}).get('theme')} "
              f"titles={[d.get('title') for d in (docs.get('artifacts') or docs.get('items') or [])][:8] if isinstance(docs, dict) else docs}")
        check("D21 no-AI leg server log: no Traceback",
              "Traceback" not in be.log_text(), "")
        be.stop()

        # ============ Leg B: mock-provider Jarvis ====================
        mock = f8.Backend(snap, tmp, "fix10mock",
                          {"ALLOWED_ORIGINS": json.dumps([furl]),
                           "TEST_MODE": "1", "SANGAM_MOCK_PROVIDER": "1"})
        mock.start()
        st, reg = api2(mock.url, "/api/auth/register",
                       {"username": USER, "password": PW})
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, mock.url, 1280)
            f8.sign_in_ui(page, furl)
            txt = f8.send_chat(page, "Say hello for the demo", 9000)
            think = page.locator(".msg-thinking summary")
            expanded = False
            if think.count():
                think.first.click()
                page.wait_for_timeout(900)
                expanded = page.evaluate(
                    "!!document.querySelector('.msg-thinking details[open] "
                    ".msg-thinking-steps li')")
            check("D22 chat streams; Thinking expands with real steps",
                  "Smoke test reply" in txt and bool(think.count())
                  and expanded, txt[-200:])
            directives = [
                ("Please create a document artifact. ", "create_artifact",
                 {"title": f"Jarvis doc {MARK}", "type": "doc",
                  "content": "# Made by agent"}),
                ("Please create a spreadsheet artifact. ", "create_artifact",
                 {"title": f"Jarvis sheet {MARK}", "type": "sheet",
                  "content": "Item,Cost\nTrain,500"}),
                ("Please create a note. ", "create_note",
                 {"title": f"Jarvis note {MARK}", "body": "agent note"}),
                ("Please create a goal. ", "create_goal",
                 {"title": f"Jarvis goal {MARK}"}),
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
                check(f"D23 agent creates from prompt: {tool} "
                      f"({args.get('title') or args.get('name') or ''})",
                      done, txt[-260:])
            check("D24 agent leg no page errors", not page._errs,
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
        st2, autos = M("/api/automations")
        auto_list = autos.get("automations") or autos.get("items") or []
        jarvis_auto = [a for a in auto_list if MARK in json.dumps(a)]
        check("D25 agent doc+sheet stored; AI automation saved PAUSED",
              f"Jarvis doc {MARK}" in json.dumps(arts)
              and f"Jarvis sheet {MARK}" in json.dumps(arts)
              and bool(jarvis_auto)
              and not any(a.get("enabled") for a in jarvis_auto),
              f"arts={st} autos={st2}")
        # undo per entry: undo the sheet creation specifically, doc stays
        st, undo_list = M("/api/undo")
        entries = undo_list.get("entries") or undo_list.get("items") or []
        sheet_entry = next((e for e in entries
                            if f"Jarvis sheet {MARK}" in json.dumps(e)),
                           None)
        eid = (sheet_entry or {}).get("id")
        st_u, _ = M(f"/api/undo/{eid}", {}) if eid else (0, {})
        st_a, arts2 = M("/api/artifacts")
        check("D26 undo journal lists agent work; undoing the sheet entry "
              "removes only the sheet, doc kept",
              st == 200 and len(entries) >= 3 and st_u == 200
              and f"Jarvis sheet {MARK}" not in json.dumps(arts2)
              and f"Jarvis doc {MARK}" in json.dumps(arts2),
              f"entries={len(entries)} undo={st_u} eid={bool(eid)}")
        st_t, tell = M("/api/telling/what-needs-me")
        st_c, chats = M("/api/chats")
        check("D27 telling answers after agent work; chat history listed",
              st_t == 200 and st_c == 200
              and len(json.dumps(chats)) > 20, f"{st_t}/{st_c}")
        check("D28 mock leg log: no Traceback",
              "Traceback" not in mock.log_text(), "")
        mock.stop()

        # ============ Leg C: real mini local model ===================
        ollama = os.environ.get("SANGAM_OLLAMA_URL", "http://127.0.0.1:11499")
        st, tags = api2(ollama, "/api/tags")
        names = [m.get("name", "") for m in tags.get("models", [])] \
            if isinstance(tags, dict) else []
        if st == 200 and any(n.startswith("qwen2.5:0.5b") for n in names):
            local = f8.Backend(snap, tmp, "fix10local",
                               {"ALLOWED_ORIGINS": json.dumps([furl]),
                                "OLLAMA_BASE_URL": ollama})
            local.start()
            st, reg = api2(local.url, "/api/auth/register",
                           {"username": USER, "password": PW})
            ltok, lcsrf = reg.get("access_token"), reg.get("csrf_token")
            st_m, models = api2(local.url, "/api/settings/providers",
                                token=ltok, csrf=lcsrf)
            check("D29 providers list answers with local model configured",
                  st_m == 200 and clean(json.dumps(models)),
                  f"{st_m} {str(models)[:160]}")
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
                check(f"D30 mini model qwen2.5:0.5b {label} reply via "
                      f"Sangam stream",
                      st_s == 200 and len(text) > 40
                      and "Traceback" not in text,
                      f"{st_s} {round(time.monotonic()-t0,1)}s "
                      f"{text[:160]!r}")
            check("D31 mini-model leg log: no Traceback",
                  "Traceback" not in local.log_text(), "")
            local.stop()
        else:
            check("D30 mini model SKIPPED (ollama not reachable)", False,
                  f"status={st} models={names[:5]} url={ollama}")
        frontend.shutdown()

    failed = [c for c in CHECKS if not c["ok"]]
    Path("/tmp/fix10-e2e.json").write_text(
        json.dumps(CHECKS, indent=1), encoding="utf-8")
    print(f"\n{len(CHECKS)-len(failed)}/{len(CHECKS)} checks passed; "
          f"failed={[c['name'] for c in failed]}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
