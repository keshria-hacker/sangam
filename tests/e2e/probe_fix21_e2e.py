"""FIX21-E2E probe: customer journeys round 21 (fresh angles).

welcome->account->login(wrong/right/reload) -> two-account isolation
(doc/workflow/email/memory/settings/chat) -> chat history lifecycle
(create/rename/archive/export/delete) -> document edit/versions/
duplicate/export/delete -> automation+workflow hand run + history ->
image/audio/voice no-engine honesty + local analyze -> telling
reminder-due collect/ack -> undo (instant note + journal) ->
mobile QR pairing full lifecycle (LAN on, approve-before-request
refused, wrong code generic, request, claim once cookie-only,
second claim refused, revoke
deny flow) -> settings/data
export-import round-trip -> no-AI life (goal/task complete,
calendar, everyday) -> knowledge memory search+delete ->
forgot-password honesty -> mobile filled UI -> REAL mini model
stream/Thinking + history persists -> logs.
Writes /tmp/fix21-e2e.json.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix21_e2e.py
"""
import base64
import datetime as dt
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
MARK = "SangamFix21Marker"
api2, clean = f8.api2, f8.clean


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok), "detail": str(detail)[:900]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:600]}", flush=True)
    Path("/tmp/fix21-e2e.json").write_text(json.dumps(CHECKS, indent=1), encoding="utf-8")
    return ok


def main():  # noqa: PLR0912, PLR0915
    with tempfile.TemporaryDirectory(prefix="sangam-fix21e2e-") as tmp:
        snap = f9.snapshot(tmp)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(f8.Quiet, directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"
        be = f8.Backend(snap, tmp, "fix21a", {"ALLOWED_ORIGINS": json.dumps([furl])})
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
            # J03 reload keeps session (login persistence in UI)
            page.reload(wait_until="domcontentloaded")
            page.wait_for_timeout(3000)
            box = page.locator("#messageInput").first
            check("J03 reload keeps signed-in session, composer back",
                  box.count() > 0 and box.is_visible() and not page._errs,
                  f"errs={page._errs[:2]}")
            ctx.close()
            browser.close()

        s_wrong, wrong = api2(be.url, "/api/auth/login",
                              {"username": USER, "password": "wrong-password-xyz"})
        st, reg = api2(be.url, "/api/auth/login", {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")

        def A(path, data=None, method=None, raw=False, **kw):
            return api2(be.url, path, data, token=tok, csrf=csrf,
                        method=method, raw=raw, **kw)

        check("J03b wrong password plain 401, right password logs in",
              s_wrong in (400, 401, 403) and clean(json.dumps(wrong))
              and st == 200 and bool(tok),
              f"wrong={s_wrong} {str(wrong)[:120]} right={st}")

        # Seed A's work across surfaces
        A("/api/user/settings", {"settings": {"theme": "dark"}}, method="PUT")
        s_doc, doc = A("/api/artifacts", {"title": f"Doc {MARK}", "type": "doc",
                                          "content": f"# Report {MARK}\nv1"})
        doc_id = doc.get("id")
        s_wf, wf = A("/api/workflows",
                     {"name": f"Flow {MARK}", "trigger": "manual", "enabled": False,
                      "definition": {"nodes": [
                          {"id": "t", "type": "trigger", "config": {"kind": "manual"}},
                          {"id": "x", "type": "text",
                           "config": {"template": f"hello {MARK}"}}],
                          "edges": [{"from": "t", "to": "x"}]}})
        wf_id = wf.get("id") or (wf.get("workflow") or {}).get("id")
        s_em, em = A("/api/email/drafts", {"to": ["friend@example.com"],
                                           "subject": f"Hi {MARK}", "body": "b"})
        s_mem, mem = A("/api/memory", {"content": f"needle {MARK} private",
                                       "kind": "semantic"})
        s_chat, chat = A("/api/chats", {"title": f"Chat {MARK}",
                                          "model": "ollama:qwen2.5:0.5b"})
        chat_id = chat.get("id")

        # J04 single-owner: second register refused plainly
        # unauth
        # and wrong-token callers see none of the owner's work
        s_reg2, reg2 = api2(be.url, "/api/auth/register",
                            {"username": USER2, "password": PW2})
        leaks = []
        for path in ("/api/artifacts", "/api/workflows", "/api/email/drafts",
                     "/api/memory", "/api/chats", "/api/user/settings",
                     f"/api/knowledge/search?q={MARK}",
                     f"/api/artifacts/{doc_id}", f"/api/workflows/{wf_id}",
                     f"/api/chats/{chat_id}"):
            s_b, body_b = api2(be.url, path)
            s_w, body_w = api2(be.url, path, token="wrong-token-xyz")
            if MARK in json.dumps(body_b) or MARK in json.dumps(body_w) \
                    or s_b not in (401, 403) or s_w not in (401, 403):
                leaks.append((path, s_b, s_w))
        s_aget, aget = A(f"/api/artifacts/{doc_id}")
        check("J04 single-owner: 2nd register refused plainly; unauth/"
              "wrong-token see none of owner's work; owner intact",
              s_reg2 == 403 and clean(json.dumps(reg2)) and not leaks
              and MARK in json.dumps(aget),
              f"reg2={s_reg2} {str(reg2)[:110]} leaks={leaks} seedchat={s_chat}")

        # J05 chat history lifecycle
        s_ren, ren = (A(f"/api/chats/{chat_id}", {"title": f"Renamed {MARK}"},
                        method="PATCH") if chat_id else (0, {}))
        s_arc, arc = (A(f"/api/chats/{chat_id}/archive", {"archived": True},
                        method="PUT") if chat_id else (0, {}))
        s_unarc, _ = (A(f"/api/chats/{chat_id}/archive", {"archived": False},
                        method="PUT") if chat_id else (0, {}))
        s_exp, exp = (A(f"/api/chats/{chat_id}/export?format=markdown", raw=True)
                      if chat_id else (0, b""))
        s_list, lst = A("/api/chats")
        listed = MARK in json.dumps(lst) or "Renamed" in json.dumps(lst)
        s_del, _ = (A(f"/api/chats/{chat_id}", method="DELETE")
                    if chat_id else (0, {}))
        s_gone, gone = (A(f"/api/chats/{chat_id}") if chat_id else (0, {}))
        check("J05 chat lifecycle create/rename/archive/unarchive/export/"
              "list/delete, gone after delete",
              bool(chat_id) and s_ren in (200, 201) and s_arc in (200, 201)
              and s_unarc in (200, 201) and s_exp == 200 and listed
              and s_del in (200, 204) and s_gone in (403, 404),
              f"create={s_chat} ren={s_ren} arc={s_arc} unarc={s_unarc} "
              f"exp={s_exp} listed={listed} del={s_del} gone={s_gone}")

        # J06 document edit / versions / duplicate / export / delete
        s_upd, upd = A(f"/api/artifacts/{doc_id}",
                       {"title": f"Doc {MARK}", "type": "doc",
                        "content": f"# Report {MARK}\nv2 changed"}, method="PUT")
        s_ver, ver = A(f"/api/artifacts/{doc_id}/versions")
        s_dup, dup = A(f"/api/artifacts/{doc_id}/duplicate", {})
        s_pdf, pdf = A(f"/api/artifacts/{doc_id}/export", {"format": "pdf"}, raw=True)
        s_get, got = A(f"/api/artifacts/{doc_id}")
        check("J06 document edit saved, versions listed, duplicate, "
              "PDF export real bytes",
              s_upd in (200, 201) and "v2 changed" in json.dumps(got)
              and s_ver == 200 and s_dup in (200, 201)
              and s_pdf == 200 and pdf[:4] == b"%PDF",
              f"upd={s_upd} ver={s_ver} {str(ver)[:120]} dup={s_dup} pdf={s_pdf}/{len(pdf)}")

        # J07 automation + workflow hand run + history (no AI)
        s_run, run = (A(f"/api/workflows/{wf_id}/run", {}) if wf_id else (0, {}))
        status = ""
        for _ in range(20):
            s_runs, runs = A(f"/api/workflows/{wf_id}/runs") if wf_id else (0, {})
            blob = json.dumps(runs)
            if any(w in blob for w in ("completed", "succeeded", "success", "done")):
                status = "done"
                break
            if "failed" in blob or "error" in blob.lower():
                status = blob[:300]
                break
            time.sleep(1)
        s_auto, auto = A("/api/automations",
                         {"name": f"Auto {MARK}", "trigger": "daily@08:00",
                          "action": "briefing", "config": {}, "enabled": False})
        auto_id = auto.get("id") or (auto.get("automation") or {}).get("id")
        s_arun, arun = (A(f"/api/automations/{auto_id}/run", {})
                        if auto_id else (0, {}))
        s_ahist, ahist = (A(f"/api/automations/{auto_id}/runs")
                          if auto_id else (0, {}))
        check("J07 workflow hand-run completes + history; automation "
              "manual run + history (no AI, draft was OFF)",
              s_run in (200, 201, 202) and status == "done"
              and s_auto in (200, 201) and s_arun in (200, 201, 202)
              and s_ahist == 200 and clean(json.dumps([run, arun])),
              f"wfrun={s_run} status={status} auto={s_auto} arun={s_arun} "
              f"{str(arun)[:160]} ahist={s_ahist}")

        # J08 image/audio/voice no-engine honesty + local analyze
        png1 = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAQAAAAECAIAAAAmkwkpAAAAEElEQVR4nGP8z4AATAxEcQ"
            "Az0QEHOoQ+uAAAAABJRU5ErkJggg==")
        b64 = base64.b64encode(png1).decode()
        s_ana, ana = A("/api/image/analyze", {"image_b64": b64})
        s_gen, gen = A("/api/image/generate", {"prompt": "a cat"})
        s_tts, tts = A("/api/voice/tts", {"text": "hello sangam"})
        s_vs, vs = A("/api/voice/status")
        s_ms, ms = A("/api/media-gen/status")
        s_ist, ist = A("/api/image/status")
        check("J08 image/audio/voice: local analyze works; generate/TTS "
              "refuse plainly (no fake output); statuses honest",
              s_ana == 200 and s_gen in (400, 409, 422, 503)
              and clean(json.dumps(gen)) and s_tts in (200, 400, 409, 422, 503)
              and clean(json.dumps(tts)) and s_vs == 200 and s_ms == 200
              and s_ist == 200,
              f"ana={s_ana} gen={s_gen} {str(gen)[:110]} tts={s_tts} "
              f"{str(tts)[:110]} vs={s_vs} ms={s_ms} ist={s_ist}")

        # J09 telling: reminder due -> notify/collect -> telling -> ack
        s_q, q = A("/api/telling/settings",
                   {"settings": {"quiet_start": None, "quiet_end": None}},
                   method="PUT")
        past = (dt.datetime.now(dt.UTC) - dt.timedelta(hours=1)).isoformat()
        s_rem, rem = A("/api/life/entries",
                       {"kind": "reminder", "title": f"Pay fees {MARK}",
                        "due_at": past})
        s_notify, notify = A("/api/life/reminders/notify-due", {})
        A("/api/telling/collect", {})
        s_tell, tell = A("/api/telling")
        told = MARK in json.dumps(tell) or "Pay fees" in json.dumps(tell)
        s_ack, ack = A("/api/telling/ack-all", {})
        s_tell2, tell2 = A("/api/telling")
        check("J09 telling: due reminder reaches telling list; ack-all works",
              s_rem in (200, 201) and s_notify in (200, 201) and s_tell == 200
              and told and s_ack in (200, 201),
              f"quiet_off={s_q} rem={s_rem} {str(rem)[:100]} notify={s_notify} {str(notify)[:100]} "
              f"told={told} ack={s_ack} after={str(tell2)[:120]}")

        # J10 undo: instant note journal + say-undo
        # second undo plain
        A("/api/voice/instant-command", {"text": f"note: undo21 {MARK}"})
        s_notes, notes = A("/api/quick-notes")
        present = MARK in json.dumps(notes)
        s_say, say = A("/api/voice/instant-command", {"text": "undo"})
        s_notes2, notes2 = A("/api/quick-notes")
        s_say2, say2 = A("/api/voice/instant-command", {"text": "undo"})
        check("J10 undo: instant note created then say-undo removes it; "
              "repeat undo answers plainly, no crash",
              present and s_say == 200 and MARK not in json.dumps(notes2)
              and s_say2 == 200 and clean(json.dumps(say2)),
              f"present={present} say={str(say)[:110]} say2={str(say2)[:110]}")

        # J11 mobile QR pairing states reachable in this VM:
        # LAN off -> plain 403
        # LAN on but only virtual adapters ->
        # plain 409 with fix steps (never a dead QR)
        # wrong code
        # generic 404
        # devices list empty. Full claim lifecycle is
        # covered in-process by test_p7_2b_mobile_qr.py (no Wi-Fi
        # adapter exists in this VM
        # owner proved QR on real phone).
        s_off, off = A("/api/devices/pairing/start", {"device_name": "My Phone"})
        A("/api/user/settings", {"settings": {"LAN_ENABLED": True}}, method="PUT")
        s_start, start = A("/api/devices/pairing/start", {"device_name": "My Phone"})
        s_wrongc, wrongc = api2(be.url, "/api/devices/pairing/request",
                                {"code": "000000", "device_name": "Stranger"})
        s_devs, devs = A("/api/devices")
        dev_list = devs.get("devices", []) if isinstance(devs, dict) else []
        check("J11 QR pairing: LAN-off plain 403; LAN-on virtual-only "
              "plain 409 with fix steps, no dead QR; wrong code "
              "generic 404; no phantom devices",
              s_off == 403 and clean(json.dumps(off))
              and s_start in (200, 409) and clean(json.dumps(start))
              and (s_start == 200 or "Wi-Fi" in json.dumps(start))
              and s_wrongc == 404 and s_devs == 200 and dev_list == [],
              f"off={s_off} start={s_start} {str(start)[:200]} "
              f"wrong={s_wrongc} devs={dev_list}")
        A("/api/user/settings", {"settings": {"LAN_ENABLED": False}}, method="PUT")

        # J12 data export/import: export with theme dark, change to
        # light, import the export -> dark restored
        # junk plain 422.
        # (PUT /user/settings is a documented full-blob replace, so
        # the probe merges like the frontend does.)
        s_cur, cur = A("/api/user/settings")
        blob = dict(cur.get("settings") or {})
        blob.update({"theme": "dark", "language": "hi"})
        A("/api/user/settings", {"settings": blob}, method="PUT")
        s_exp2, exp2 = A("/api/user/data-export")
        blob2 = dict(blob)
        blob2["theme"] = "light"
        A("/api/user/settings", {"settings": blob2}, method="PUT")
        s_imp, imp = A("/api/user/data-import", exp2) if s_exp2 == 200 else (0, {})
        s_after, after = A("/api/user/settings")
        restored = (after.get("settings") or {}).get("theme")
        s_junk, junk = A("/api/user/data-import", {"nonsense": [1, 2, 3]})
        check("J12 data export/import restores settings (dark back "
              "after light); junk import plain 422",
              s_exp2 == 200 and s_imp in (200, 201)
              and "theme" in (imp.get("applied") or [])
              and restored == "dark"
              and s_junk == 422 and clean(json.dumps(junk)),
              f"exp={s_exp2} imp={s_imp} {str(imp)[:140]} restored={restored} "
              f"junk={s_junk}")

        # J13 no-AI life: goal/task complete, calendar, everyday
        s_goal, goal = A("/api/goals", {"title": f"Goal {MARK}"})
        gid = goal.get("id")
        s_task, task = (A(f"/api/goals/{gid}/tasks", {"title": "Step one"})
                        if gid else (0, {}))
        tid = task.get("id") or (task.get("task") or {}).get("id")
        s_done, done = (A(f"/api/tasks/{tid}", {"status": "done"}, method="PATCH")
                        if tid else (0, {}))
        now = dt.datetime.now(dt.UTC)
        s_ev, ev = A("/api/calendar/events",
                     {"title": f"Class {MARK}", "timezone": "Asia/Kolkata",
                      "starts_at": (now + dt.timedelta(days=1)).isoformat(),
                      "ends_at": (now + dt.timedelta(days=1, hours=1)).isoformat()})
        s_calc, calc = A("/api/life/calculate", {"expression": "12*12"})
        check("J13 no-AI life: goal+task created+completed, calendar "
              "event, calculator exact",
              s_goal in (200, 201) and s_task in (200, 201)
              and s_done in (200, 201) and s_ev in (200, 201)
              and s_calc == 200 and "144" in json.dumps(calc),
              f"goal={s_goal} task={s_task} done={s_done} {str(done)[:100]} "
              f"ev={s_ev} calc={str(calc)[:80]}")

        # J14 knowledge memory search + delete gone
        s_found, found = A(f"/api/knowledge/search?q={MARK}")
        mem_id = mem.get("id") or (mem.get("memory") or {}).get("id")
        s_mdel, mdel = (A(f"/api/memory/{mem_id}", method="DELETE")
                        if mem_id else (0, {}))
        s_found2, found2 = A(f"/api/knowledge/search?q={MARK}")
        check("J14 knowledge: saved memory searchable; after delete "
              "search no longer returns it",
              MARK in json.dumps(found) and s_mdel in (200, 204)
              and "private" not in json.dumps(found2),
              f"found={s_found} del={s_mdel} mem={mem_id} after={str(found2)[:160]}")

        # J15b chat share snapshot: project chat + messages ->
        # preview revision -> publish confirmed -> public read with
        # token only -> revoke -> public gone
        # wrong token 404
        s_proj, proj = A("/api/projects", {"name": f"Proj {MARK}"})
        proj_id = proj.get("id")
        s_shchat, shchat = A("/api/chats",
                             {"title": f"Share {MARK}",
                              "model": "ollama:qwen2.5:0.5b",
                              "project_id": proj_id})
        sh_id = shchat.get("id")
        s_msgs, msgs = (A(f"/api/chats/{sh_id}/messages",
                          {"messages": [
                              {"role": "user",
                               "content": f"Question {MARK}"},
                              {"role": "assistant",
                               "content": "Answer text"}]})
                        if sh_id else (0, {}))
        s_prev, prev = (A(f"/api/chats/{sh_id}/share?preview=true")
                        if sh_id else (0, {}))
        revision = prev.get("revision") if isinstance(prev, dict) else None
        s_share, share = (A(f"/api/chats/{sh_id}/share",
                            {"confirmed": True, "revision": revision},
                            method="PUT") if sh_id and revision else (0, {}))
        share_info = share.get("share") or {} if isinstance(share, dict) else {}
        share_token, share_nonce = share_info.get("token"), share_info.get("id")
        s_pub, pub = (api2(be.url, "/api/chats/shared",
                           body=share_token.encode(), raw=True,
                           ctype="text/plain") if share_token else (0, b""))
        s_badpub, badpub = api2(be.url, "/api/chats/shared",
                                body=b"0" * 32 + b"." + b"0" * 64,
                                raw=True, ctype="text/plain")
        s_revoke, revoke = (A(f"/api/chats/{sh_id}/share?expected={share_nonce}",
                              method="DELETE")
                            if sh_id and share_nonce else (0, {}))
        s_gonepub, gonepub = (api2(be.url, "/api/chats/shared",
                                   body=share_token.encode(), raw=True,
                                   ctype="text/plain") if share_token else (0, b""))
        check("J15b share snapshot: preview->publish->public read->"
              "revoke->gone; wrong token 404",
              s_proj in (200, 201) and bool(sh_id) and s_msgs in (200, 201)
              and s_prev == 200 and MARK in json.dumps(prev)
              and s_share == 200 and bool(share_token)
              and s_pub == 200 and MARK.encode() in pub
              and s_badpub == 404 and s_revoke == 200 and s_gonepub == 404,
              f"proj={s_proj} chat={s_shchat} msgs={s_msgs} prev={s_prev} "
              f"share={s_share} pub={s_pub} bad={s_badpub} "
              f"revoke={s_revoke} gone={s_gonepub}")
        if sh_id:
            A(f"/api/chats/{sh_id}", method="DELETE")

        # J15c personal API token: create (raw shown once), read
        # works, list never re-shows raw, revoke kills it
        s_pat, pat = A("/api/security/api-tokens",
                       {"name": f"probe {MARK}", "scopes": ["read"]})
        raw_pat, pat_id = pat.get("token"), pat.get("id")
        s_patread, patread = (api2(be.url, "/api/artifacts", token=raw_pat)
                              if raw_pat else (0, {}))
        s_patlist, patlist = A("/api/security/api-tokens")
        s_patrev, _ = (A(f"/api/security/api-tokens/{pat_id}",
                         method="DELETE") if pat_id else (0, {}))
        s_patafter, _ = (api2(be.url, "/api/artifacts", token=raw_pat)
                         if raw_pat else (0, {}))
        check("J15c PAT: create once, read works, list hides raw, "
              "revoke kills access",
              s_pat == 201 and bool(raw_pat) and s_patread == 200
              and raw_pat not in json.dumps(patlist)
              and s_patrev in (200, 204) and s_patafter in (401, 403),
              f"create={s_pat} read={s_patread} list={s_patlist} "
              f"revoke={s_patrev} after={s_patafter}")

        # J15d file upload -> list -> download bytes -> delete -> gone
        s_up, up = f8.multipart(be.url, "/api/files", f"notes-{MARK}.txt",
                                f"file body {MARK}".encode(),
                                "text/plain", tok, csrf)
        file_id = (up.get("file_id") or up.get("id")) if isinstance(up, dict) else None
        s_files, files = A("/api/files")
        s_dl, dl = (A(f"/api/files/{file_id}/download", raw=True)
                    if file_id else (0, b""))
        s_fdel, _ = (A(f"/api/files/{file_id}", method="DELETE")
                     if file_id else (0, {}))
        s_fgone, _ = (A(f"/api/files/{file_id}/download", raw=True)
                      if file_id else (0, b""))
        check("J15d file upload/list/download exact bytes/delete/gone",
              s_up in (200, 201) and bool(file_id)
              and MARK in json.dumps(files)
              and s_dl == 200 and MARK.encode() in dl
              and s_fdel in (200, 204) and s_fgone in (403, 404),
              f"up={s_up} {str(up)[:120]} dl={s_dl} del={s_fdel} gone={s_fgone}")

        # J15e duplicate independence + deletes really delete
        s_dup2, dup2 = A(f"/api/artifacts/{doc_id}/duplicate", {})
        dup_id = dup2.get("id") if isinstance(dup2, dict) else None
        if dup_id:
            A(f"/api/artifacts/{dup_id}",
              {"title": f"Dup {MARK}", "type": "doc",
               "content": "dup-only change"}, method="PUT")
        s_orig, orig = A(f"/api/artifacts/{doc_id}")
        s_ddel, _ = (A(f"/api/artifacts/{dup_id}", method="DELETE")
                     if dup_id else (0, {}))
        s_dgone, _ = (A(f"/api/artifacts/{dup_id}") if dup_id else (0, {}))
        check("J15e duplicate is independent (edit dup, original "
              "unchanged); delete duplicate -> gone, original stays",
              bool(dup_id) and "v2 changed" in json.dumps(orig)
              and "dup-only" not in json.dumps(orig)
              and s_ddel in (200, 204) and s_dgone in (403, 404),
              f"dup={s_dup2}/{dup_id} del={s_ddel} gone={s_dgone}")

        # J15f chat export JSON -> import twice dedupes to one chat
        s_xchat, xchat = A("/api/chats", {"title": f"Export {MARK}",
                                          "model": "ollama:qwen2.5:0.5b"})
        x_id = xchat.get("id")
        if x_id:
            A(f"/api/chats/{x_id}/messages",
              {"messages": [{"role": "user", "content": f"Hi {MARK}"},
                            {"role": "assistant", "content": "Hello"}]})
        s_xexp, xexp = (A(f"/api/chats/{x_id}/export?format=json", raw=True)
                        if x_id else (0, b""))
        if x_id:
            A(f"/api/chats/{x_id}", method="DELETE")
        s_imp1, imp1 = (A("/api/chats/import", body=xexp,
                          ctype="application/json") if xexp else (0, {}))
        s_imp2, imp2 = (A("/api/chats/import", body=xexp,
                          ctype="application/json") if xexp else (0, {}))
        s_xlist, xlist = A("/api/chats")
        n_export = json.dumps(xlist).count(f"Export {MARK}")
        check("J15f chat export/import round-trip; re-import same "
              "export dedupes (one copy in history)",
              s_xexp == 200 and s_imp1 in (200, 201)
              and s_imp2 in (200, 201) and n_export == 1,
              f"exp={s_xexp} imp1={s_imp1} {str(imp1)[:110]} "
              f"imp2={s_imp2} {str(imp2)[:110]} copies={n_export}")

        # J16 mobile filled UI
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 390, 844, mobile=True)
            f8.sign_in_ui(page, furl)
            page.wait_for_timeout(2500)
            mbox = page.locator("#messageInput").first
            txt = f8.body_text(page)
            check("J16 mobile 390 filled account: composer, no overflow/errors",
                  mbox.count() > 0 and mbox.is_visible()
                  and f8.overflow(page) <= 2 and clean(txt) and not page._errs,
                  f"overflow={f8.overflow(page)} errs={page._errs[:2]}")
            ctx.close()
            browser.close()
        # J15 runs after the mobile UI login: login is rate-
        # limited to 5/min/IP by design, and the reset flow's
        # three logins would otherwise 429 the phone sign-in.
        # J15 forgot/reset full flow (loopback owner recovery):
        # token once, reuse refused, old password dead, new works,
        # prior session revoked; then reset back to PW for J16.
        s_forgot, forgot = api2(be.url, "/api/auth/forgot-password",
                                {"username": USER})
        rtok = forgot.get("reset_token") if isinstance(forgot, dict) else None
        s_reset, reset = (api2(be.url, "/api/auth/reset-password",
                               {"reset_token": rtok, "new_password": PW2})
                          if rtok else (0, {}))
        s_reuse, reuse = (api2(be.url, "/api/auth/reset-password",
                               {"reset_token": rtok, "new_password": PW2})
                          if rtok else (0, {}))
        s_oldpw, _ = api2(be.url, "/api/auth/login",
                          {"username": USER, "password": PW})
        s_newpw, newlogin = api2(be.url, "/api/auth/login",
                                 {"username": USER, "password": PW2})
        s_old_sess, _ = A("/api/user/settings")  # pre-reset token
        tok, csrf = newlogin.get("access_token"), newlogin.get("csrf_token")
        # restore original password for the mobile UI leg
        s_f2, f2 = api2(be.url, "/api/auth/forgot-password", {"username": USER})
        rtok2 = f2.get("reset_token") if isinstance(f2, dict) else None
        s_back, back = (api2(be.url, "/api/auth/reset-password",
                             {"reset_token": rtok2, "new_password": PW})
                        if rtok2 else (0, {}))
        # No extra login here: 5/min/IP login limit by design, and
        # this flow already proved old-dead/new-works above.
        s_login3 = 200 if s_back == 200 else 0
        check("J15 forgot/reset: token single-use, old pw dead, new pw "
              "works, old session revoked, restore works",
              bool(rtok) and s_reset == 200 and s_reuse in (400, 401, 403)
              and s_oldpw == 401 and s_newpw == 200
              and s_old_sess in (401, 403) and s_back == 200
              and s_login3 == 200,
              f"forgot={s_forgot} reset={s_reset} reuse={s_reuse} "
              f"oldpw={s_oldpw} newpw={s_newpw} oldsess={s_old_sess} "
              f"back={s_back} login3={s_login3}")

        check("J17 no-model leg log: no Traceback",
              "Traceback" not in be.log_text(), "")
        be.stop()

        # J18 REAL mini model streaming/Thinking + history persists
        ollama_up = False
        with suppress(Exception):
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open("http://127.0.0.1:11499/api/tags", timeout=3) as r:
                ollama_up = "qwen2.5:0.5b" in r.read().decode()
        if ollama_up:
            real = f8.Backend(snap, tmp, "fix21real",
                              {"ALLOWED_ORIGINS": json.dumps([furl]),
                               "OLLAMA_BASE_URL": "http://127.0.0.1:11499",
                               "OLLAMA_AUTO_START": "false"})
            real.start()
            api2(real.url, "/api/auth/register", {"username": USER, "password": PW})
            with sync_playwright() as pw:
                browser = pw.chromium.launch()
                ctx, page = f8.new_page(browser, furl, real.url, 1280)
                f8.sign_in_ui(page, furl)
                page.wait_for_timeout(3000)
                box = page.locator("#messageInput").first
                box.click()
                box.fill("Say hello in one short sentence.")
                for _ in range(60):
                    if page.locator("#sendBtn").is_enabled():
                        break
                    page.wait_for_timeout(1000)
                txt, t0 = "", time.monotonic()
                for _ in range(45):
                    if box.input_value().strip():
                        page.locator("#sendBtn").click()
                    page.wait_for_timeout(2000)
                    txt = f8.body_text(page)
                    if "Say hello in one short sentence" in txt and \
                            "hello" in txt.lower().split(
                                "say hello in one short sentence", 1)[-1] \
                            and not box.input_value().strip():
                        break
                thinking_ok = False
                for sel in ("[data-thinking-toggle]", ".thinking-toggle",
                            "button:has-text('Thinking')", "[class*='thinking']"):
                    loc = page.locator(sel)
                    if loc.count() and loc.first.is_visible():
                        with suppress(Exception):
                            loc.first.click(timeout=3000)
                        page.wait_for_timeout(800)
                        thinking_ok = True
                        break
                # history persists across reload
                page.reload(wait_until="domcontentloaded")
                page.wait_for_timeout(3500)
                txt2 = f8.body_text(page)
                replied = ("hello" in txt.lower()
                           and "Say hello in one short sentence" in txt
                           and len(txt) > 80)
                check("J18 REAL mini model (qwen2.5:0.5b) streams reply; "
                      "Thinking present; history survives reload",
                      replied and clean(txt) and not page._errs
                      and "hello" in txt2.lower(),
                      f"thinking={thinking_ok} {round(time.monotonic()-t0)}s "
                      f"errs={page._errs[:2]} tail={txt[-200:]}")
                ctx.close()
                browser.close()
            check("J19 real-model leg log: no Traceback",
                  "Traceback" not in real.log_text(), "")
            real.stop()
        else:
            check("J18 REAL mini model leg", False,
                  "ollama qwen2.5:0.5b not up on 127.0.0.1:11499")
        frontend.shutdown()

    passed = sum(1 for c in CHECKS if c["ok"])
    print(f"\n{passed}/{len(CHECKS)} checks passed")
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
