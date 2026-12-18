"""FIX13-E2E probe: customer journeys round 13 (worker E).

Fresh angles vs FIX7-12: register validation, forgot/reset honesty,
change-password, welcome-language vs saved account language on
re-login, chat archive/unarchive + message labels, artifact
duplicate/versions, sheet formula-error export, automation invalid
trigger + run history, everyday tools, task/goal/calendar lifecycle,
memory/note edit+delete, telling ack twice, spoken word-number
instant commands, settings/profile, API token create/revoke, backup
verify + corrupt import, mobile welcome->login->composer, mock
streaming/Thinking, agent create + undo after backend restart,
agent automation draft undo, email draft duplicate/delete, real
mini model. Writes /tmp/fix13-e2e.json; exit 1 if any check fails.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix13_e2e.py
"""
import functools
import json
import os
import sys
import tempfile
import threading
import time
from contextlib import suppress
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote as _q

sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_customer as f8  # noqa: E402
import probe_fix9_e2e as f9  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

CHECKS = []
USER, PW = f8.USER, f8.PW
MARK = "SangamFix13Marker"
api2, clean, multipart = f8.api2, f8.clean, f8.multipart


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok), "detail": str(detail)[:700]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:320]}", flush=True)
    Path("/tmp/fix13-e2e.json").write_text(json.dumps(CHECKS, indent=1), encoding="utf-8")
    return ok


def settings_of(body):
    if isinstance(body, dict):
        s = body.get("settings")
        if isinstance(s, dict):
            return s
        return body
    return {}


def main():  # noqa: PLR0912, PLR0915
    with tempfile.TemporaryDirectory(prefix="sangam-fix13e2e-") as tmp:
        snap = f9.snapshot(tmp)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(f8.Quiet, directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"

        # ===== Leg A: no model =====
        be = f8.Backend(snap, tmp, "fix13a", {"ALLOWED_ORIGINS": json.dumps([furl])})
        be.start()
        check("H01 cold start healthy, no Traceback",
              "Traceback" not in be.log_text(), f"{be.start_seconds}s")

        # register validation: weak password, then good, then duplicate
        st_w, weak = api2(be.url, "/api/auth/register",
                          {"username": "weak_student", "password": "short"})
        st, reg = api2(be.url, "/api/auth/register", {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")
        st_d, dup = api2(be.url, "/api/auth/register",
                         {"username": USER, "password": PW})
        st_sp, spaced = api2(be.url, "/api/auth/register",
                             {"username": "  spaced name  ", "password": PW})
        check("H02 register: weak password + duplicate refused plainly, "
              "spaced username never 500",
              st_w in (400, 422) and clean(json.dumps(weak))
              and st in (200, 201) and st_d in (400, 403, 409, 422)
              and clean(json.dumps(dup)) and st_sp in (200,201,400,403,422,429)
              and clean(json.dumps(spaced)),
              f"weak={st_w} {str(weak)[:100]} dup={st_d} {str(dup)[:100]} "
              f"spaced={st_sp} {str(spaced)[:100]}")

        def A(path, data=None, method=None, raw=False, **kw):
            return api2(be.url, path, data, token=tok, csrf=csrf,
                        method=method, raw=raw, **kw)

        def relogin(pw=PW):
            nonlocal tok, csrf
            s, r = api2(be.url, "/api/auth/login", {"username": USER, "password": pw})
            if r.get("access_token"):
                tok, csrf = r["access_token"], r.get("csrf_token")
            return s, r

        # forgot/reset honesty (no enumeration, bad token plain)
        st_f1, f1 = api2(be.url, "/api/auth/forgot-password", {"username": USER})
        st_f2, f2 = api2(be.url, "/api/auth/forgot-password",
                         {"username": "no_such_user_13"})
        st_rb, rb = api2(be.url, "/api/auth/reset-password",
                         {"token": "bogus-token-13-abcdefghijklmnop", "new_password": "New-Password-789"})
        check("H03 forgot-password does not reveal account existence; "
              "bogus reset token refused plainly",
              st_f1 == st_f2 and st_f1 != 500 and clean(json.dumps(f1))
              and st_rb in (400, 401, 403, 404, 422) and clean(json.dumps(rb)),
              f"known={st_f1} {str(f1)[:120]} unknown={st_f2} {str(f2)[:120]} "
              f"reset={st_rb} {str(rb)[:120]}")

        # saved account language must survive a later login on a device
        # whose welcome language differs (customer set Hindi in settings)
        st, cur = A("/api/user/settings")
        settings = dict(settings_of(cur))
        settings["language"] = "hi"
        st_put, _ = A("/api/user/settings", {"settings": settings}, method="PUT")
        st, got = A("/api/user/settings")
        lang_before = settings_of(got).get("language")
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 1280)
            f8.sign_in_ui(page, furl)  # welcome default en on this device
            page.wait_for_timeout(2500)
            errs = list(page._errs)
            ctx.close()
            browser.close()
        relogin()
        st, got2 = A("/api/user/settings")
        lang_after = settings_of(got2).get("language")
        check("H04 saved account language (hi) survives re-login from an "
              "English-welcome device",
              st_put == 200 and lang_before == "hi" and lang_after == "hi"
              and not errs,
              f"put={st_put} before={lang_before} after={lang_after} errs={errs[:2]}")

        # chat archive/unarchive + message labels (pin/favourite/tags)
        st, c1 = A("/api/chats", {"title": f"ArchiveMe {MARK}", "model": "ollama:test"})
        cid = c1.get("id")
        A(f"/api/chats/{cid}/append-exchange",
          {"question": f"Pin this {MARK}?", "answer": "Pinned answer.",
           "model": "ollama:test"})
        st_g, chat = A(f"/api/chats/{cid}")
        msgs = chat.get("messages") or []
        amid = next((m.get("id") for m in msgs if m.get("role") == "assistant"), None)
        st_lab, lab = A(f"/api/messages/{amid}/labels",
                        {"pinned": True, "favorite": True, "tags": ["college"]},
                        method="PUT") if amid else (0, {})
        st_arc, _ = A(f"/api/chats/{cid}/archive", {"archived": True}, method="PUT")
        st_list, listed = A("/api/chats")
        st_alist, alisted = A("/api/chats?archived=true")
        st_un, _ = A(f"/api/chats/{cid}/archive", {"archived": False}, method="PUT")
        st_list2, listed2 = A("/api/chats")
        check("H05 chat archive hides from main list, shows in archived, "
              "unarchive restores; message pin/favourite/tags save",
              st_lab == 200 and st_arc == 200
              and f"ArchiveMe {MARK}" not in json.dumps(listed)
              and f"ArchiveMe {MARK}" in json.dumps(alisted)
              and st_un == 200 and f"ArchiveMe {MARK}" in json.dumps(listed2),
              f"labels={st_lab} {str(lab)[:120]} arc={st_arc}/{st_un} amid={amid}")

        # artifact duplicate + versions (office no-AI)
        st, doc = A("/api/artifacts", {"title": f"Doc {MARK}", "type": "doc",
                                       "content": f"# Title\nVersion one {MARK}"})
        doc_id = doc.get("id")
        st_up, _ = A(f"/api/artifacts/{doc_id}",
                     {"title": f"Doc {MARK}", "type": "doc",
                      "content": f"# Title\nVersion two {MARK}"}, method="PUT")
        st_v, versions = A(f"/api/artifacts/{doc_id}/versions")
        st_dup, dupdoc = A(f"/api/artifacts/{doc_id}/duplicate", {})
        dup_id = dupdoc.get("id") or (dupdoc.get("artifact") or {}).get("id")
        st_gd, gotdup = A(f"/api/artifacts/{dup_id}") if dup_id else (0, {})
        check("H06 document edit keeps version history; duplicate is an "
              "independent copy with the content",
              bool(doc_id) and st_up == 200 and st_v == 200
              and len(versions.get("versions") or []) >= 2
              and st_dup in (200, 201) and dup_id and dup_id != doc_id
              and "Version two" in json.dumps(gotdup),
              f"doc={doc_id} up={st_up} versions={st_v} {str(versions)[:160]} "
              f"dup={st_dup} {str(dupdoc)[:140]} gotdup={str(gotdup)[:160]}")

        # sheet with formula error exports plainly (no 500, marker kept)
        st, sheet = A("/api/artifacts", {"title": f"Sheet {MARK}", "type": "sheet",
                                         "content": json.dumps(
                                             {"rows": [["item", "qty"],
                                                       [MARK, "=1/0"],
                                                       ["total", "=SUM(B2:B2)"]]})})
        sheet_id = sheet.get("id")
        exp_results = []
        for fmt in ("csv", "xlsx"):
            s, body = A(f"/api/artifacts/{sheet_id}/export",
                        {"format": fmt}, raw=True) if sheet_id else (0, b"")
            exp_results.append((fmt, s, len(body), MARK.encode() in body))
        check("H07 sheet with =1/0 formula error exports csv+xlsx, "
              "marker inside, never 500",
              bool(sheet_id) and all(s == 200 and n > 20 for _, s, n, _ in exp_results)
              and exp_results[0][3],
              f"sheet={st}/{sheet_id} {exp_results}")

        # automation: invalid trigger plain, valid paused, run, history, delete
        st_bad, bad = A("/api/automations",
                        {"name": f"Bad {MARK}", "trigger": "cron:not-a-cron",
                         "action": "briefing", "config": {}, "enabled": False})
        st_ok, auto = A("/api/automations",
                        {"name": f"Daily {MARK}", "trigger": "daily@09:00",
                         "action": "briefing", "config": {}, "enabled": False})
        auto_id = auto.get("id")
        st_ga, auto_full = A(f"/api/automations/{auto_id}") if auto_id else (0, {})
        st_run, run = A(f"/api/automations/{auto_id}/run", {}) if auto_id else (0, {})
        st_runs, runs = A(f"/api/automations/{auto_id}/runs") if auto_id else (0, {})
        st_del, _ = A(f"/api/automations/{auto_id}", method="DELETE") if auto_id else (0, {})
        check("H08 automation invalid cron refused plainly; paused "
              "automation runs on demand, history kept, delete works",
              st_bad in (400, 422) and clean(json.dumps(bad))
              and st_ok in (200, 201) and auto_full.get("enabled") is False
              and st_run != 500 and clean(json.dumps(run))
              and st_runs == 200 and st_del in (200, 204),
              f"bad={st_bad} {str(bad)[:120]} ok={st_ok} auto={str(auto)[:160]} run={st_run} "
              f"{str(run)[:140]} runs={st_runs} del={st_del}")

        # everyday no-AI tools
        st_p1, p1 = A("/api/everyday/password", {"length": 16})
        st_p2, p2 = A("/api/everyday/password", {"length": 16})
        pw1 = p1.get("password") or p1.get("value") or ""
        pw2 = p2.get("password") or p2.get("value") or ""
        st_dt, dates = A("/api/everyday/dates",
                         {"action": "add", "start": "2026-12-18", "days": 10})
        st_tx, text = A("/api/everyday/text",
                        {"action": "count", "text": f"one two {MARK} four"})
        check("H09 everyday tools: two generated passwords differ (16 "
              "chars), date add + word count answer",
              st_p1 == 200 and len(pw1) == 16 and pw1 != pw2
              and st_dt == 200 and "2026-12-28" in json.dumps(dates)
              and st_tx == 200 and clean(json.dumps(text)),
              f"pw={st_p1}/{len(pw1)} dates={st_dt} {str(dates)[:140]} "
              f"text={st_tx} {str(text)[:140]}")

        # task complete/reopen, goal, calendar create/delete
        st_g0, goal0 = A("/api/goals", {"title": f"Parent {MARK}"})
        goal0_id = goal0.get("id")
        st_t, task = A(f"/api/goals/{goal0_id}/tasks",
                       {"title": f"Task {MARK}", "priority": "high"})
        task_id = task.get("id")
        st_c, _ = A(f"/api/tasks/{task_id}", {"status": "done"}, method="PATCH") \
            if task_id else (0, {})
        st_o, _ = A(f"/api/tasks/{task_id}", {"status": "backlog"}, method="PATCH") \
            if task_id else (0, {})
        st_g2, goal = A("/api/goals", {"title": f"Goal {MARK}"})
        st_ev, ev = A("/api/calendar/events",
                      {"title": f"Event {MARK}", "starts_at": "2027-02-01T10:00:00Z",
                       "ends_at": "2027-02-01T11:00:00Z"})
        ev_id = ev.get("id") or (ev.get("event") or {}).get("id")
        st_ed, _ = A(f"/api/calendar/events/{ev_id}", method="DELETE") if ev_id else (0, {})
        st_el, evlist = A("/api/calendar/events?q=" + MARK)
        check("H10 task complete+reopen, goal created, calendar event "
              "created then deleted (gone from list)",
              bool(task_id) and st_c == 200 and st_o == 200
              and st_g2 in (200, 201) and st_ev in (200, 201)
              and st_ed in (200, 204) and f"Event {MARK}" not in json.dumps(evlist),
              f"task={st_t}/{st_c}/{st_o} goal={st_g2} ev={st_ev}/{ev_id} del={st_ed}")

        # memory add/delete + quick-note edit
        st_m, mem = A("/api/memory", {"content": f"Remember {MARK} exam date",
                                      "kind": "semantic"})
        mem_id = mem.get("id") or (mem.get("memory") or {}).get("id")
        st_n, note = A("/api/quick-notes", {"title": f"Note {MARK}", "body": "first"})
        note_id = note.get("id") or (note.get("note") or {}).get("id")
        st_ne, _ = A(f"/api/quick-notes/{note_id}",
                     {"title": f"Note {MARK}", "body": "edited body"},
                     method="PATCH") if note_id else (0, {})
        st_nl, notes = A("/api/quick-notes?q=" + MARK)
        st_md, _ = A(f"/api/memory/{mem_id}", method="DELETE") if mem_id else (0, {})
        check("H11 memory saved then deleted; quick-note edit persists",
              st_m in (200, 201) and bool(mem_id) and st_md in (200, 204)
              and st_ne == 200 and "edited body" in json.dumps(notes),
              f"mem={st_m}/{mem_id} del={st_md} note={st_n}/{note_id} edit={st_ne}")

        # telling ack: collect, ack one, ack again plain
        st_g3, goal3 = A("/api/goals", {"title": f"DueGoal {MARK}"})
        A(f"/api/goals/{goal3.get('id')}/tasks",
          {"title": f"Overdue {MARK}", "due_at": "2020-01-01T09:00:00Z"})
        st_tc, _ = A("/api/telling/collect", {})
        st_tl, telling = A("/api/telling")
        events = (telling.get("events") or telling.get("items") or telling.get("needs_you") or telling.get("urgent") or telling.get("info") or [])
        ev0 = events[0].get("id") if events and isinstance(events[0], dict) else None
        st_a1, ack1 = A(f"/api/telling/{ev0}/ack", {}) if ev0 else (0, {})
        st_a2, ack2 = A(f"/api/telling/{ev0}/ack", {}) if ev0 else (0, {})
        check("H12 telling collects due work; ack works and double-ack "
              "is plain, never 500",
              st_tc == 200 and st_tl == 200 and bool(ev0)
              and st_a1 == 200 and st_a2 != 500 and clean(json.dumps(ack2)),
              f"collect={st_tc} list={st_tl} events={len(events)} "
              f"ack={st_a1}/{st_a2} {str(telling)[:180]}")

        # spoken word-number instant commands (voice user, no model)
        inst_cases = [
            ("calculate five plus three", True, "8"),
            ("what is ten percent of five hundred", True, "50"),
            ("calculate twenty times four", True, "80"),
            ("what is one hundred divided by four", True, "25"),
            ("calculate five plus the budget", False, ""),
        ]
        inst_results = []
        for text, want, needle in inst_cases:
            s, r = A("/api/voice/instant-command", {"text": text})
            ok = s == 200 and clean(json.dumps(r)) and r.get("handled") is want \
                and (not needle or needle in json.dumps(r))
            inst_results.append((text, s, r.get("handled"), ok, str(r)[:130]))
        check("H13 spoken word-number sums answered instantly; "
              "non-number phrase still falls through",
              all(r[3] for r in inst_results), str(inst_results))

        # API token create -> list (no secret echo) -> revoke
        st_tk, token_body = A("/api/security/api-tokens", {"name": f"tok {MARK}", "scopes": ["read"]})
        token_val = token_body.get("token") or token_body.get("value") or ""
        token_id = token_body.get("id") or (token_body.get("token_record") or {}).get("id")
        st_tl2, token_list = A("/api/security/api-tokens")
        st_tr, _ = A(f"/api/security/api-tokens/{token_id}", method="DELETE") \
            if token_id else (0, {})
        check("H14 API token created once, list never echoes the secret, "
              "revoke works",
              st_tk in (200, 201) and bool(token_val) and bool(token_id)
              and token_val not in json.dumps(token_list)
              and st_tr in (200, 204),
              f"create={st_tk} {str(token_body)[:140]} list={st_tl2} revoke={st_tr}")

        # backup run+verify; corrupt data import plain
        st_bk, backup = A("/api/backups/run", {})
        backup_id = backup.get("id") or (backup.get("backup") or {}).get("id")
        st_bv, verify = A(f"/api/backups/{backup_id}/verify", {}) if backup_id else (0, {})
        st_ci, corrupt = A("/api/user/data-import", {"settings": "not-a-dict",
                                                     "chats": [{"bogus": 1}]})
        check("H15 backup runs and verifies; corrupt import refused "
              "plainly, account still works",
              st_bk in (200, 201) and st_bv != 500 and clean(json.dumps(verify))
              and st_ci != 500 and clean(json.dumps(corrupt)),
              f"backup={st_bk} {str(backup)[:140]} verify={st_bv} "
              f"corrupt={st_ci} {str(corrupt)[:140]}")
        st_me, _me = A("/api/auth/me")
        check("H16 account healthy after corrupt import", st_me == 200, f"me={st_me}")

        # change password: wrong current plain, correct works, old fails
        st_cw, cw = A("/api/auth/change-password",
                      {"current_password": "Wrong-Password-1",
                       "new_password": "Changed-Password-456"})
        st_cc, cc = A("/api/auth/change-password",
                      {"current_password": PW,
                       "new_password": "Changed-Password-456"})
        st_old, _ = api2(be.url, "/api/auth/login",
                         {"username": USER, "password": PW})
        st_new, _r = relogin("Changed-Password-456")
        # change back for later legs
        A("/api/auth/change-password",
          {"current_password": "Changed-Password-456", "new_password": PW})
        relogin()
        check("H17 change-password: wrong current refused, new password "
              "works, old password rejected",
              st_cw in (400, 401, 403) and clean(json.dumps(cw))
              and st_cc == 200 and st_old in (400, 401) and st_new == 200,
              f"wrong={st_cw} change={st_cc} {str(cc)[:100]} old={st_old} new={st_new}")

        # mobile welcome -> login -> composer 390
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 390, 800, mobile=True)
            welcome = f8.sign_in_ui(page, furl)
            page.wait_for_timeout(2000)
            box = page.locator("#messageInput").first
            composer_ok = box.count() > 0 and box.is_visible()
            ov = f8.overflow(page)
            check("H18 mobile 390: welcome (Namaste) -> login -> composer "
                  "visible, no overflow/page errors",
                  "namaste" in welcome.lower() and composer_ok
                  and ov <= 2 and not page._errs,
                  f"welcome={welcome[:90]!r} composer={composer_ok} "
                  f"overflow={ov} errs={page._errs[:2]}")
            ctx.close()
            browser.close()
        check("H19 no-model leg log: no Traceback",
              "Traceback" not in be.log_text(), "")
        be.stop()

        # ===== Leg B: mock Jarvis + restart undo =====
        mock = f8.Backend(snap, tmp, "fix13mock",
                          {"ALLOWED_ORIGINS": json.dumps([furl]),
                           "TEST_MODE": "1", "SANGAM_MOCK_PROVIDER": "1"})
        mock.start()
        api2(mock.url, "/api/auth/register", {"username": USER, "password": PW})
        st, reg = api2(mock.url, "/api/auth/login", {"username": USER, "password": PW})
        mtok, mcsrf = reg.get("access_token"), reg.get("csrf_token")

        def M(path, data=None, method=None, raw=False, **kw):
            return api2(mock.url, path, data, token=mtok, csrf=mcsrf,
                        method=method, raw=raw, **kw)

        # streaming + Thinking in UI (fresh chat)
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, mock.url, 1280)
            f8.sign_in_ui(page, furl)
            txt = f8.send_chat(page, f"Hello {MARK}, explain Sangam briefly.", 12000)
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
            check("H20 mock chat streams a reply; Thinking expands with "
                  "real steps, no page errors",
                  "Smoke test reply" in body and thinking_ok
                  and clean(body) and not page._errs,
                  f"thinking={thinking_ok} errs={page._errs[:2]} tail={body[-240:]}")
            ctx.close()
            browser.close()
        st, reg = api2(mock.url, "/api/auth/login", {"username": USER, "password": PW})
        mtok, mcsrf = reg.get("access_token"), reg.get("csrf_token")

        # agent creates document + automation draft; undo after restart
        directives = [
            ("Please create a document artifact. ", "create_artifact",
             {"title": f"AgentDoc {MARK}", "type": "doc",
              "content": "made by agent"}),
            ("Please create an automation. ", "create_automation",
             {"name": f"AgentAuto {MARK}", "trigger": "daily@08:00",
              "task": "morning briefing", "action": "briefing"}),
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
                check(f"H21 agent from prompt: {tool} answered, no errors",
                      clean(txt) and not page._errs, txt[-220:])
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
        check("H22 agent document stored; agent automation saved PAUSED",
              f"AgentDoc {MARK}" in json.dumps(arts)
              and auto_row is not None and auto_row.get("enabled") is False,
              f"arts={st_a} autos={st_au} {str(auto_row)[:160]}")

        # email draft duplicate + delete (never sends)
        st_d, draft = M("/api/email/drafts",
                        {"to": "friend@example.com", "subject": f"Hi {MARK}",
                         "body": "draft only"})
        draft_id = draft.get("id") or (draft.get("draft") or {}).get("id")
        st_dd, ddup = M(f"/api/email/drafts/{draft_id}/duplicate", {}) if draft_id else (0, {})
        st_dl, _ = M(f"/api/email/drafts/{draft_id}", method="DELETE") if draft_id else (0, {})
        check("H23 email draft duplicates and deletes; nothing sent",
              st_d in (200, 201) and bool(draft_id)
              and st_dd in (200, 201) and st_dl in (200, 204),
              f"draft={st_d}/{draft_id} dup={st_dd} del={st_dl}")

        # restart same state: undo journal must still undo agent doc
        mock.stop()
        mock2 = f8.Backend(snap, tmp, "fix13mock",
                           {"ALLOWED_ORIGINS": json.dumps([furl]),
                            "TEST_MODE": "1", "SANGAM_MOCK_PROVIDER": "1"})
        mock2.start()
        st, reg = api2(mock2.url, "/api/auth/login", {"username": USER, "password": PW})
        mtok, mcsrf = reg.get("access_token"), reg.get("csrf_token")

        def M2(path, data=None, method=None, raw=False, **kw):
            return api2(mock2.url, path, data, token=mtok, csrf=mcsrf,
                        method=method, raw=raw, **kw)

        st_u, undo_list = M2("/api/undo")
        entries = undo_list.get("entries") or undo_list.get("items") or []
        doc_entry = next((e for e in entries if f"AgentDoc {MARK}" in json.dumps(e)), None)
        eid = (doc_entry or {}).get("id")
        st_u1, u1 = M2(f"/api/undo/{eid}", {}) if eid else (0, {})
        st_a2, arts2 = M2("/api/artifacts")
        check("H24 undo journal survives backend restart: undoing agent "
              "document after restart removes it",
              bool(eid) and st_u1 == 200
              and f"AgentDoc {MARK}" not in json.dumps(arts2),
              f"entries={len(entries)} undo={st_u1} {str(u1)[:140]}")
        check("H25 mock+restart leg logs: no Traceback",
              "Traceback" not in mock.log_text()
              and "Traceback" not in mock2.log_text(), "")
        mock2.stop()

        # ===== Leg C: real mini model =====
        ollama = os.environ.get("SANGAM_OLLAMA_URL", "http://127.0.0.1:11499")
        st, tags = api2(ollama, "/api/tags")
        names = [m.get("name", "") for m in tags.get("models", [])] \
            if isinstance(tags, dict) else []
        if st == 200 and any(n.startswith("qwen2.5:0.5b") for n in names):
            local = f8.Backend(snap, tmp, "fix13local",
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
                                     "content": "केवल नमस्ते बोलो।"}]},
                                raw=True)
            th = threading.Thread(target=_stream, daemon=True)
            th.start()
            th.join(timeout=300)
            st_s, streamed = holder.get("r", (0, b"TIMEOUT after 300s"))
            text = streamed.decode(errors="replace")
            check("H26 mini model qwen2.5:0.5b Hindi reply via Sangam stream",
                  st_s == 200 and len(text) > 40 and "Traceback" not in text,
                  f"{st_s} {round(time.monotonic()-t0,1)}s {text[:160]!r}")
            check("H27 mini-model leg log: no Traceback",
                  "Traceback" not in local.log_text(), "")
            local.stop()
        else:
            check("H26 mini model SKIPPED (ollama not reachable)", False,
                  f"status={st} models={names[:5]}")
        frontend.shutdown()

    failed = [c for c in CHECKS if not c["ok"]]
    Path("/tmp/fix13-e2e.json").write_text(json.dumps(CHECKS, indent=1), encoding="utf-8")
    print(f"\n{len(CHECKS)-len(failed)}/{len(CHECKS)} checks passed; "
          f"failed={[c['name'] for c in failed]}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
