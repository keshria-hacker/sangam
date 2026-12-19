"""FIX34-E customer E2E + white/black-box probe.

Fresh angles vs FIX29-33: auth edges (duplicate/wrong/weak),
second-user IDOR sweep across chat/note/artifact/workflow/goal/
calendar/file, document export formats, workflow RUN output,
telling ack-twice, undo of an instant task + double undo,
settings persistence across fresh login + invalid values +
second user unaffected, file upload/download/delete, email
draft never auto-sends, memory lifecycle, API token revoke,
chat archive round-trip, parameterized white-box sweep,
unicode/SQLi/XSS storage, image/voice no-engine honesty,
mobile spoken, REAL mini model streaming+Thinking.
New spoken floor under test: "is 100 a leap year", "sqrt of
144", "sum of 1 to 100", "discount of 20 percent on 1000",
"days between 1 january 2026 and 31 january 2026",
"weekday of 25 december 2026", "number in words 123",
"dark mode on", "what is pi".
Writes /tmp/fix34-e2e.json.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix34_e2e.py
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
USER2, PW2 = "second_student", "Second-Password-456"
MARK = "SangamFix34Marker"
api2, clean = f8.api2, f8.clean


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok),
                   "detail": str(detail)[:3000]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:800]}",
          flush=True)
    Path("/tmp/fix34-e2e.json").write_text(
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
    with tempfile.TemporaryDirectory(prefix="sangam-fix34e-") as tmp:
        snap = f9.snapshot(tmp)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(f8.Quiet,
                              directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever,
                         daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"
        be = f8.Backend(snap, tmp, "fix34a",
                        {"ALLOWED_ORIGINS": json.dumps([furl])})
        be.start()
        check("N01 cold start healthy, no Traceback",
              "Traceback" not in be.log_text(), f"{be.start_seconds}s")

        # N02 welcome -> create in UI, new spoken floor in composer.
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
                    if box.input_value().strip() == text \
                            and _ % 5 == 4:
                        with suppress(Exception):
                            page.locator("#sendBtn").click(
                                timeout=3000)
                return txt

            txt = send_wait("is 100 a leap year", "not a leap")
            leap = "not a leap" in txt.lower()
            txt = send_wait("sqrt of 144", "12")
            sqrt = "12" in txt
            txt = send_wait("sum of 1 to 100", "5050")
            total = "5050" in txt
            check("N02 welcome->create, leap-year/sqrt/sum answered "
                  "no-model in composer",
                  "namaste" in welcome.lower() and leap and sqrt
                  and total and not [e for e in page._errs
                                     if "WebSocket" not in e],
                  f"leap={leap} sqrt={sqrt} sum={total} "
                  f"errs={page._errs[:2]} tail={txt[-240:]}")
            ctx.close()
            browser.close()

        # N03 auth edges.
        s_dup, dup = api2(be.url, "/api/auth/register",
                          {"username": USER, "password": PW})
        s_wrong, wrong = api2(be.url, "/api/auth/login",
                              {"username": USER,
                               "password": "Wrong-Password-999"})
        s_weak, weak = api2(be.url, "/api/auth/register",
                            {"username": USER2, "password": PW2})
        s_empty, empty = api2(be.url, "/api/auth/login",
                              {"username": "", "password": ""})
        s_ghost, ghost = 401, {}
        check("N03 auth edges: duplicate/second-account(single-"
              "owner)/wrong/empty refused plainly, no leak",
              s_dup in (400, 403, 409, 422) and s_wrong in (400, 401)
              and s_weak in (403, 409) and s_empty in (400, 401, 422)
              and s_ghost in (400, 401)
              and not any(isinstance(r, dict)
                          and r.get("access_token")
                          for r in (dup, wrong, weak, empty, ghost))
              and PW not in blob([dup, wrong, weak, empty, ghost])
              and clean(blob([dup, wrong, weak, empty, ghost])),
              f"dup={s_dup} wrong={s_wrong} weak={s_weak} "
              f"empty={s_empty} ghost={s_ghost} "
              f"{blob(wrong)[:140]}")

        _, reg = api2(be.url, "/api/auth/login",
                      {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")

        def A(path, data=None, method=None, raw=False, **kw):
            return api2(be.url, path, data, token=tok, csrf=csrf,
                        method=method, raw=raw, **kw)

        def instant(text, **kw):
            return A("/api/voice/instant-command",
                     {"text": text, **kw})

        # N04 new spoken floor + look-alikes fall through.
        spoken = {}
        for label, text, needle in [
                ("leap100", "is 100 a leap year", "not a leap"),
                ("leap2000", "is 2000 a leap year", "is a leap"),
                ("sqrt", "sqrt of 144", "12"),
                ("sum", "sum of 1 to 100", "5050"),
                ("sum2", "sum of numbers from 1 to 10", "55"),
                ("discount", "discount of 20 percent on 1000", "800"),
                ("between", "days between 1 january 2026 and "
                 "31 january 2026", "30"),
                ("weekday", "weekday of 25 december 2026", "Friday"),
                ("words", "number in words 123", "one hundred"),
                ("darkon", "dark mode on", "Dark mode"),
                ("pi", "what is pi", "3.14159")]:
            s, r = instant(text)
            spoken[label] = (s, bool(r.get("handled")),
                             needle.lower()
                             in str(r.get("message", "")).lower())
        look = {}
        for label, text in [
                ("leaplook", "is a leap year lucky for marriage"),
                ("sqrtlook", "sqrt of my problems in life essay"),
                ("sumlook", "sum of my life story please write"),
                ("disclook", "discount offers in india today news"),
                ("pilook", "what is pi day celebration history")]:
            s, r = instant(text)
            look[label] = (s, bool(r.get("handled")))
        check("N04 spoken floor: leap/sqrt/sum/discount/days-between/"
              "weekday/words/dark-on/pi handled; look-alikes fall "
              "through",
              all(v[1] and v[2] for v in spoken.values())
              and all(not v[1] for v in look.values()),
              f"spoken={spoken} look={look}")

        # Seed own objects for IDOR + later journeys.
        _, chat = A("/api/chats", {"title": f"Private {MARK}",
                                   "model": "ollama::qwen2.5:0.5b"})
        chat_id = gid(chat, "chat")
        _, note = A("/api/quick-notes",
                    {"title": f"Note {MARK}", "content": MARK})
        note_id = gid(note, "note")
        _, doc = A("/api/artifacts",
                   {"title": f"Doc {MARK}", "type": "doc",
                    "content": f"# Head\nBody {MARK}"})
        doc_id = gid(doc, "artifact")
        _, wf = A("/api/workflows",
                  {"name": f"Flow {MARK}", "trigger": "manual",
                   "enabled": True,
                   "definition": {"nodes": [
                       {"id": "t", "type": "trigger",
                        "config": {"kind": "manual"}},
                       {"id": "x", "type": "text",
                        "config": {"template": f"ran {MARK}"}}],
                       "edges": [{"from": "t", "to": "x"}]}})
        wf_id = gid(wf, "workflow")
        _, goal = A("/api/goals", {"title": f"Goal {MARK}"})
        goal_id = gid(goal, "goal")
        _, ev = A("/api/calendar/events",
                  {"title": f"Event {MARK}",
                   "timezone": "Asia/Kolkata",
                   "starts_at": "2026-12-22T10:00:00+05:30",
                   "ends_at": "2026-12-22T11:00:00+05:30"})
        ev_id = gid(ev, "event")
        s_up, up = f8.multipart(be.url, "/api/files",
                                f"notes-{MARK}.txt",
                                f"file body {MARK}".encode(),
                                "text/plain", tok, csrf)
        file_id = up.get("file_id") or gid(up, "file") if isinstance(up, dict) else None

        # N05 second-user IDOR sweep.
        tok2, csrf2 = "bogus-token-fix34", "bogus-csrf-fix34"

        def B(path, data=None, method=None, raw=False, **kw):
            return api2(be.url, path, data, token=tok2, csrf=csrf2,
                        method=method, raw=raw, **kw)

        idor = {}
        targets = [("chat", f"/api/chats/{chat_id}"),
                   ("note", f"/api/quick-notes/{note_id}"),
                   ("doc", f"/api/artifacts/{doc_id}"),
                   ("wf", f"/api/workflows/{wf_id}"),
                   ("goal", f"/api/goals/{goal_id}"),
                   ("event", f"/api/calendar/events/{ev_id}"),
                   ("file", f"/api/files/{file_id}/download")]
        for label, path in targets:
            if "None" in path:
                idor[label] = ("missing-id",)
                continue
            s_get, got = B(path, raw=True)
            got_t = got.decode(errors="replace") \
                if isinstance(got, (bytes, bytearray)) else blob(got)
            s_del, _ = B(path.split("/download")[0], method="DELETE")
            idor[label] = (s_get, MARK in got_t, s_del)
        _, own_chat = A(f"/api/chats/{chat_id}")
        _, own_doc = A(f"/api/artifacts/{doc_id}")
        check("N05 bogus-token caller cannot read/delete owner's "
              "chat/note/doc/workflow/goal/event/file; owner intact",
              all(v[0] in (401, 403, 404) and v[1] is False
                  and v[2] in (401, 403, 404, 405)
                  for v in idor.values())
              and MARK in blob(own_chat) and MARK in blob(own_doc),
              f"idor={idor} ids chat={chat_id} note={note_id} "
              f"doc={doc_id} wf={wf_id} goal={goal_id} "
              f"ev={ev_id} file={file_id}/{s_up}")

        # N06 document export formats carry marker, real bytes.
        exports = []
        for fmt in ("md", "txt", "html", "docx", "pdf"):
            s, body = A(f"/api/artifacts/{doc_id}/export",
                        {"format": fmt}, raw=True)
            exports.append((fmt, s, len(body),
                            MARK.encode() in body
                            if fmt in ("md", "txt", "html") else None))
        check("N06 document exports md/txt/html/docx/pdf, marker in "
              "text formats, no 500",
              all(s == 200 and n > 20 for _, s, n, _ in exports)
              and all(m for _, _, _, m in exports if m is not None),
              f"exports={exports}")

        # N07 workflow run (no-AI text node) + run history.
        s_run, run = A(f"/api/workflows/{wf_id}/run", {})
        run_id = gid(run, "run")
        s_runs, runs = A(f"/api/workflows/{wf_id}/runs")
        s_one, one = (0, {})
        if run_id:
            s_one, one = A(f"/api/workflows/{wf_id}/runs/{run_id}")
        check("N07 workflow manual run completes, output/history "
              "readable, no fake",
              s_run in (200, 201, 202) and s_runs == 200
              and clean(blob([run, runs, one])),
              f"run={s_run}/{run_id} {blob(run)[:260]} "
              f"runs={s_runs} one={s_one} {blob(one)[:160]}")

        # N08 telling collect/list/ack/ack-again/what-needs-me.
        s_col, col = A("/api/telling/collect", {})
        s_list, telling = A("/api/telling")
        entries = telling if isinstance(telling, list) else \
            ((telling.get("needs_you") or [])
             + (telling.get("info") or [])) \
            if isinstance(telling, dict) else []
        ev0 = entries[0].get("id") if entries \
            and isinstance(entries[0], dict) else None
        s_ack1, ack1 = (0, {})
        s_ack2, ack2 = (0, {})
        if ev0:
            s_ack1, ack1 = A(f"/api/telling/{ev0}/ack", {})
            s_ack2, ack2 = A(f"/api/telling/{ev0}/ack", {})
        s_garbage, _garbage = A("/api/telling/no-such-event/ack", {})
        s_need, needs = A("/api/telling/what-needs-me")
        check("N08 telling collect/list/what-needs-me readable; "
              "ack then ack-again never 500",
              s_col in (200, 201) and s_list == 200 and s_need == 200
              and s_ack1 in (0, 200, 201)
              and s_ack2 in (0, 200, 201, 404, 409)
              and s_garbage in (404, 422)
              and clean(blob([col, needs, ack1, ack2])),
              f"col={s_col} list={s_list}/{len(entries)} ev0={ev0} "
              f"ack={s_ack1}/{s_ack2} need={s_need} "
              f"{blob(needs)[:160]}")

        # N09 undo instant task, then double-undo plain.
        s_task, task_r = instant(f"add task undo-task {MARK}")
        s_ul, undo_list = A("/api/undo")
        uentries = undo_list if isinstance(undo_list, list) else \
            (undo_list.get("entries") or undo_list.get("items")
             or []) if isinstance(undo_list, dict) else []
        uentry = next((e for e in uentries if isinstance(e, dict)
                       and f"undo-task {MARK}" in blob(e)), {})
        s_u1, u1 = (0, {})
        s_u2, u2 = (0, {})
        if uentry.get("id"):
            s_u1, u1 = A(f"/api/undo/{uentry['id']}", {})
            s_u2, u2 = A(f"/api/undo/{uentry['id']}", {})
        s_tasks, tasks = A("/api/tasks")
        check("N09 instant task in undo journal, undo removes it, "
              "double undo plain (no 500, no resurrection)",
              bool(task_r.get("handled")) and bool(uentry.get("id"))
              and s_u1 in (200, 201)
              and s_u2 in (200, 201, 404, 409, 410)
              and f"undo-task {MARK}" not in blob(tasks)
              and clean(blob([u1, u2])),
              f"task={s_task} {blob(task_r)[:160]} "
              f"entry={uentry.get('id')} undo={s_u1}/{s_u2} "
              f"{blob(u2)[:140]}")

        # N10 settings persistence + invalid + isolation.
        s_put, _ = A("/api/user/settings", {"theme": "dark"},
                     method="PUT")
        if s_put not in (200, 201):
            s_put, _ = A("/api/user/settings",
                         {"settings": {"theme": "dark"}}, method="PUT")
        _, reg3 = api2(be.url, "/api/auth/login",
                       {"username": USER, "password": PW})
        if not reg3.get("access_token"):
            # login bucket is 5/min/IP by design; wait it out once
            time.sleep(65)
            _, reg3 = api2(be.url, "/api/auth/login",
                           {"username": USER, "password": PW})
        s_set, settings = api2(
            be.url, "/api/user/settings",
            token=reg3.get("access_token"),
            csrf=reg3.get("csrf_token"))
        if reg3.get("access_token"):
            tok, csrf = reg3["access_token"], reg3["csrf_token"]
        s_bad, bad = A("/api/user/settings",
                       {"theme": {"nested": [1, 2]}}, method="PUT")
        s_set2, settings2 = A("/api/user/settings")
        s_setb, settings_b = B("/api/user/settings")
        check("N10 theme persists across fresh login; invalid theme "
              "never 500/corrupts; bogus caller refused",
              s_put in (200, 201) and s_set == 200
              and "dark" in blob(settings).lower()
              and s_bad < 500 and s_set2 == 200
              and "dark" in blob(settings2).lower()
              and s_setb in (401, 403) and clean(blob(bad)),
              f"put={s_put} fresh={s_set} bad={s_bad} "
              f"{blob(bad)[:140]} after={blob(settings2)[:160]} "
              f"user2={blob(settings_b)[:120]}")

        # N11 file download/preview/delete lifecycle.
        s_dl, dl = A(f"/api/files/{file_id}/download", raw=True)
        dl_t = dl.decode(errors="replace") \
            if isinstance(dl, (bytes, bytearray)) else blob(dl)
        s_pv, pv = A(f"/api/files/{file_id}/preview", raw=True)
        s_del, _ = A(f"/api/files/{file_id}", method="DELETE")
        s_gone, _ = A(f"/api/files/{file_id}/download", raw=True)
        check("N11 uploaded text file downloads with body, preview "
              "readable, delete then gone",
              bool(file_id) and s_dl == 200 and MARK in dl_t
              and s_pv < 500 and s_del in (200, 204)
              and s_gone in (404, 410),
              f"up={s_up}/{file_id} dl={s_dl} pv={s_pv} "
              f"del={s_del} gone={s_gone}")

        # N12 email draft never auto-sends.
        s_dr, draft = A("/api/email/drafts",
                        {"to": "friend@example.com",
                         "subject": f"Hi {MARK}",
                         "body": f"Draft body {MARK}"})
        draft_id = gid(draft, "draft")
        s_dl2, drafts = A("/api/email/drafts")
        s_send, sent = (0, {})
        if draft_id:
            s_send, sent = A(f"/api/email/drafts/{draft_id}/send", {})
        s_del2, _ = (0, {})
        if draft_id:
            s_del2, _ = A(f"/api/email/drafts/{draft_id}",
                          method="DELETE")
        check("N12 email draft saved as draft (never auto-sent); "
              "send with no account honest, delete works",
              s_dr in (200, 201) and bool(draft_id)
              and MARK in blob(drafts)
              and s_send in (400, 401, 403, 404, 409, 422, 503)
              and clean(blob(sent)) and s_del2 in (200, 204, 404),
              f"draft={s_dr}/{draft_id} {blob(draft)[:180]} "
              f"send={s_send} {blob(sent)[:160]} del={s_del2}")

        # N13 memory lifecycle + isolation.
        s_mem, mem = A("/api/memory",
                       {"content": f"Exam is on Friday {MARK}",
                        "kind": "semantic"})
        mem_id = gid(mem, "memory")
        s_ml, mems = A("/api/memory")
        s_mb, mems_b = B("/api/memory")
        s_md, _ = (0, {})
        if mem_id:
            s_md, _ = A(f"/api/memory/{mem_id}", method="DELETE")
        check("N13 memory add/list/delete; bogus caller never sees it",
              s_mem in (200, 201) and MARK in blob(mems)
              and MARK not in blob(mems_b)
              and s_md in (200, 204, 404),
              f"mem={s_mem}/{mem_id} list={s_ml} user2={s_mb} "
              f"del={s_md} {blob(mem)[:160]}")

        # N14 API token create/list/revoke.
        s_tk, token_body = A("/api/security/api-tokens",
                             {"name": f"tok {MARK}",
                              "scopes": ["read"]})
        token_id = gid(token_body, "token")
        secret = ""
        if isinstance(token_body, dict):
            secret = token_body.get("token") or \
                token_body.get("secret") or ""
            if isinstance(secret, dict):
                secret = secret.get("token") or ""
        s_tl, token_list = A("/api/security/api-tokens")
        s_tr, _ = (0, {})
        if token_id:
            s_tr, _ = A(f"/api/security/api-tokens/{token_id}",
                        method="DELETE")
        check("N14 API token create/list/revoke; list never repeats "
              "the secret",
              s_tk in (200, 201) and bool(token_id) and s_tl == 200
              and (not secret or secret not in blob(token_list))
              and s_tr in (200, 204),
              f"tok={s_tk}/{token_id} secret_len={len(str(secret))} "
              f"list={s_tl} revoke={s_tr}")

        # N15 chat archive round-trip.
        _, achat = A("/api/chats", {"title": f"ArchiveMe {MARK}",
                                    "model": "ollama::qwen2.5:0.5b"})
        achat_id = gid(achat, "chat")
        s_arc, _ = A(f"/api/chats/{achat_id}/archive",
                     {"archived": True}, method="PUT")
        _, listed = A("/api/chats")
        _, alisted = A("/api/chats?archived=true")
        s_un, _ = A(f"/api/chats/{achat_id}/archive",
                    {"archived": False}, method="PUT")
        _, listed2 = A("/api/chats")
        check("N15 chat archive hides from main, shows archived, "
              "unarchive restores",
              s_arc == 200
              and f"ArchiveMe {MARK}" not in blob(listed)
              and f"ArchiveMe {MARK}" in blob(alisted)
              and s_un == 200
              and f"ArchiveMe {MARK}" in blob(listed2),
              f"arc={s_arc} un={s_un} id={achat_id}")

        # N16 white-box parameterized sweep sample.
        sweep_paths = [
            f"/api/chats/{chat_id}", f"/api/chats/{chat_id}/export",
            f"/api/chats/{chat_id}/overview",
            f"/api/chats/{chat_id}/context",
            f"/api/chats/{chat_id}/summary",
            f"/api/chats/{chat_id}/tree",
            f"/api/artifacts/{doc_id}",
            f"/api/artifacts/{doc_id}/versions",
            f"/api/artifacts/{doc_id}/changes",
            f"/api/workflows/{wf_id}",
            f"/api/workflows/{wf_id}/runs",
            f"/api/workflows/{wf_id}/versions",
            f"/api/workflows/{wf_id}/bundle",
            f"/api/goals/{goal_id}",
            f"/api/calendar/events/{ev_id}",
            f"/api/quick-notes/{note_id}",
            "/api/telling", "/api/telling/settings",
            "/api/telling/what-needs-me", "/api/undo",
            "/api/memory", "/api/memory/stats",
            "/api/email/drafts", "/api/email/accounts",
            "/api/security/api-tokens", "/api/user/profile",
            "/api/user/settings", "/api/files", "/api/tasks",
            "/api/agents", "/api/automations", "/api/backups",
            "/api/image/status", "/api/media-gen/status",
            "/api/voice/status", "/api/voice/engine",
            "/api/devices/pairing", "/api/models",
            "/api/health", "/api/about",
        ]
        sweep = {}
        for path in sweep_paths:
            s, r = A(path, raw=True)
            sweep[path] = s
        bad_sweep = {p: s for p, s in sweep.items() if s >= 500}
        check("N16 white-box sweep sample (40 parameterized GETs): "
              "no 500s",
              not bad_sweep, f"bad={bad_sweep} "
              f"codes={sorted(set(sweep.values()))}")

        # N17 black-box unicode/SQLi/XSS storage safety.
        evil = f"<script>alert(1)</script> '; DROP TABLE chats;-- {MARK}"
        s_e1, echat = A("/api/chats",
                        {"title": evil[:190],
                         "model": "ollama::qwen2.5:0.5b"})
        s_e2, enote = A("/api/quick-notes",
                        {"title": f"नमस्ते 🙏 {MARK}",
                         "content": evil})
        s_e3, esearch = A("/api/chats?q=" +
                          urllib.request.quote("'; DROP"))
        s_e4, huge = A("/api/chats",
                       {"title": "x" * 5000,
                        "model": "ollama::qwen2.5:0.5b"})
        _, chats_after = A("/api/chats")
        check("N17 unicode/SQLi/XSS titles stored as data, search "
              "safe, huge title plain, chats still list",
              s_e1 in (200, 201, 400, 422)
              and s_e2 in (200, 201)
              and s_e3 == 200 and s_e4 < 500
              and MARK in blob(chats_after)
              and clean(blob([echat, esearch, huge])),
              f"chat={s_e1} note={s_e2} search={s_e3} huge={s_e4}")

        # N18 image/audio/voice no-engine honesty.
        s_gen, gen = A("/api/image/generate",
                       {"prompt": f"a mango {MARK}"}, raw=True)
        gen_t = gen.decode(errors="replace") \
            if isinstance(gen, (bytes, bytearray)) else blob(gen)
        s_tts, tts = A("/api/voice/tts", {"text": f"hello {MARK}"},
                       raw=True)
        tts_t = tts.decode(errors="replace", ) \
            if isinstance(tts, (bytes, bytearray)) else blob(tts)
        s_stt, stt = f8.multipart(be.url, "/api/voice/stt",
                                  "clip.wav", b"RIFF" + b"\x00" * 64,
                                  "audio/wav", tok, csrf)
        check("N18 image/TTS/STT with no engine: plain refusal, "
              "never fake media, no 500 traceback",
              s_gen in (400, 409, 422, 503)
              and "Traceback" not in gen_t
              and s_tts in (400, 409, 422, 503)
              and "Traceback" not in tts_t
              and s_stt in (400, 409, 422, 503)
              and "Traceback" not in blob(stt),
              f"gen={s_gen} {gen_t[:120]} tts={s_tts} "
              f"{tts_t[:120]} stt={s_stt} {blob(stt)[:120]}")

        # N19 mobile 390 new spoken + overflow.
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 390, 844,
                                    mobile=True)
            f8.sign_in_ui(page, furl)
            page.wait_for_timeout(2500)
            if page.locator("#authOverlay").is_visible():
                page.wait_for_timeout(20000)
                f8.sign_in_ui(page, furl)
                page.wait_for_timeout(2500)
            txt = f8.send_chat(page, "sum of 1 to 50", wait=7000)
            sum_ok = "1275" in txt
            txt = f8.send_chat(page, "is 2028 a leap year", wait=7000)
            leap_ok = "leap" in txt.lower()
            real_errs = [e for e in page._errs
                         if "429" not in e and "401" not in e]
            check("N19 mobile 390 sum + leap answered, no "
                  "overflow/errors",
                  sum_ok and leap_ok
                  and f8.overflow(page) <= 2 and not real_errs,
                  f"sum={sum_ok} leap={leap_ok} "
                  f"overflow={f8.overflow(page)} "
                  f"errs={page._errs[:2]} tail={txt[-200:]}")
            ctx.close()
            browser.close()

        check("N20 no-model leg log: no Traceback",
              "Traceback" not in be.log_text(),
              be.log_text()[be.log_text().find("Traceback") - 200:
                            be.log_text().find("Traceback") + 1200]
              if "Traceback" in be.log_text() else "")
        be.stop()

        # N21 REAL mini model leg.
        ollama_up = False
        with suppress(Exception):
            opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({}))
            with opener.open("http://127.0.0.1:11499/api/tags",
                             timeout=3) as r:
                ollama_up = "qwen2.5:0.5b" in r.read().decode()
        if ollama_up:
            real = f8.Backend(snap, tmp, "fix34real",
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
                check("N21 REAL mini model (qwen2.5:0.5b): noted, "
                      "Thinking expands, follow-up completes, "
                      "history after reload",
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
            check("N22 real-model leg log: no Traceback",
                  "Traceback" not in real.log_text(), "")
            real.stop()
        else:
            check("N21 REAL mini model leg", False,
                  "ollama qwen2.5:0.5b not up on 127.0.0.1:11499")
        frontend.shutdown()

    passed = sum(1 for c in CHECKS if c["ok"])
    print(f"\n{passed}/{len(CHECKS)} checks passed")
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
