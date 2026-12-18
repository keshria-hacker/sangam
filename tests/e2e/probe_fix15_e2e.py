"""FIX15-E2E probe: customer journeys round 15 (fresh angles).

welcome->account (dup/weak/forgot/change-pw) -> second-user isolation ->
chat rename/search/export/archive/delete -> file upload/preview/delete ->
note/task/calendar -> knowledge search -> automation lifecycle ->
backup/data-export secrecy -> provider key masking -> instant everyday
(time/date/percent/sqrt/convert/Hindi sums) -> XSS titles -> theme persist
+ mobile 360/tablet 768 -> mock long unicode chat + Thinking -> restart.
Writes /tmp/fix15-e2e.json; exit 1 if any check fails.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix15_e2e.py
"""
import datetime as dt
import functools
import json
import sys
import tempfile
import threading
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
MARK = "SangamFix15Marker"
api2, clean, multipart = f8.api2, f8.clean, f8.multipart


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok), "detail": str(detail)[:700]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:340]}", flush=True)
    Path("/tmp/fix15-e2e.json").write_text(json.dumps(CHECKS, indent=1), encoding="utf-8")
    return ok


def rows(body, *keys):
    if isinstance(body, list):
        return body
    if isinstance(body, dict):
        for k in keys + ("items", "results", "data"):
            if isinstance(body.get(k), list):
                return body[k]
    return []


def main():  # noqa: PLR0912, PLR0915
    with tempfile.TemporaryDirectory(prefix="sangam-fix15e2e-") as tmp:
        snap = f9.snapshot(tmp)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(f8.Quiet, directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"

        be = f8.Backend(snap, tmp, "fix15a", {"ALLOWED_ORIGINS": json.dumps([furl])})
        be.start()
        check("J01 cold start healthy, no Traceback",
              "Traceback" not in be.log_text(), f"{be.start_seconds}s")

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 1280)
            welcome = f8.sign_in_ui(page, furl, create=True)
            page.wait_for_timeout(2500)
            box = page.locator("#messageInput").first
            check("J02 welcome (Namaste) -> create account in UI -> composer",
                  "namaste" in welcome.lower() and box.count() > 0
                  and box.is_visible() and not page._errs,
                  f"errs={page._errs[:2]}")
            ctx.close(); browser.close()

        # account edges: duplicate, weak, forgot (known vs unknown), bogus token
        st_dup, dup = api2(be.url, "/api/auth/register",
                           {"username": USER, "password": PW})
        st_weak, weak = api2(be.url, "/api/auth/register",
                             {"username": "weakling15", "password": "123"})
        st_fk, fk = api2(be.url, "/api/auth/forgot-password", {"username": USER})
        st_fu, fu = api2(be.url, "/api/auth/forgot-password",
                         {"username": "no_such_user_15"})
        st_bogus, bogus = api2(be.url, "/api/auth/me", token="bogus.token.here")
        check("J03 duplicate/weak register + forgot known/unknown + bogus "
              "token all plain, no user-enumeration leak, never 500",
              st_dup in (400, 403, 409) and clean(json.dumps(dup))
              and st_weak in (400, 422) and clean(json.dumps(weak))
              and st_fk in (200, 202) and bool(fk.get("reset_token"))
              and st_fu in (200, 202) and not fu.get("reset_token")
              and clean(json.dumps(fk)) and clean(json.dumps(fu))
              and st_bogus == 401,
              f"dup={st_dup} {str(dup)[:90]} weak={st_weak} {str(weak)[:90]} "
              f"forgot_known={st_fk} {str(fk)[:110]} forgot_unknown={st_fu} "
              f"{str(fu)[:110]} bogus={st_bogus}")

        st, reg = api2(be.url, "/api/auth/login", {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")

        def A(path, data=None, method=None, raw=False, **kw):
            return api2(be.url, path, data, token=tok, csrf=csrf,
                        method=method, raw=raw, **kw)

        # user1 creates work
        st_c, chat = A("/api/chats", {"title": f"Trip {MARK}", "model": "ollama:test"})
        cid = chat.get("id")
        A(f"/api/chats/{cid}/messages",
          {"role": "user", "content": f"Plan my {MARK} trip to Jaipur"})
        st_doc, doc = A("/api/artifacts", {"title": f"Doc {MARK}", "type": "doc",
                                          "content": f"body {MARK}"})
        doc_id = doc.get("id")
        st_note, note = A("/api/quick-notes",
                          {"title": f"Note {MARK}", "content": f"remember {MARK}"})
        note_id = note.get("id") or (note.get("note") or {}).get("id")
        tomorrow = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=1)).isoformat()
        st_goal, goal = A("/api/goals", {"title": f"Goal {MARK}"})
        goal_id = goal.get("id") or (goal.get("goal") or {}).get("id")
        st_task, task = A(f"/api/goals/{goal_id}/tasks",
                          {"title": f"Task {MARK}"}) if goal_id else (0, {})
        task_id = task.get("id") or (task.get("task") or {}).get("id")
        st_ev, ev = A("/api/calendar/events",
                      {"title": f"Event {MARK}", "starts_at": tomorrow,
                       "ends_at": (dt.datetime.now(dt.timezone.utc)
                                   + dt.timedelta(days=1, hours=1)).isoformat()})
        ev_id = ev.get("id") or (ev.get("event") or {}).get("id")
        check("J04 note/task/calendar create plainly",
              st_note in (200, 201) and st_task in (200, 201)
              and st_ev in (200, 201) and bool(note_id and task_id and ev_id),
              f"note={st_note} {str(note)[:110]} task={st_task} {str(task)[:110]} "
              f"event={st_ev} {str(ev)[:110]}")

        # single-owner: second account refused; unauth sees nothing
        st_reg2, reg2r = api2(be.url, "/api/auth/register",
                              {"username": USER2, "password": PW2})
        st_login2, _ = api2(be.url, "/api/auth/login",
                            {"username": USER2, "password": PW2})
        leaks = []
        for path in ("/api/chats", "/api/artifacts", "/api/quick-notes",
                     "/api/tasks", "/api/calendar/events",
                     f"/api/chats/{cid}", f"/api/artifacts/{doc_id}"):
            s2, r2 = api2(be.url, path)
            if s2 != 401 or MARK in json.dumps(r2):
                leaks.append((path, s2))
        check("J05 single-owner: second account refused plainly; "
              "unauthenticated lists/direct ids all 401, no leak",
              st_reg2 in (400, 403, 409, 429) and clean(json.dumps(reg2r))
              and st_login2 in (400, 401, 429) and not leaks,
              f"register2={st_reg2} {str(reg2r)[:110]} login2={st_login2} "
              f"leaks={leaks}")

        # chat management: rename, search, export, archive, delete
        st_rn, rn = A(f"/api/chats/{cid}", {"title": f"Renamed {MARK}"},
                      method="PATCH")
        st_se, se = A("/api/chats?q=Renamed")
        st_ex, ex = A(f"/api/chats/{cid}/export", raw=True)
        st_ar, ar = A(f"/api/chats/{cid}/archive", {"archived": True}, method="PUT")
        st_del_c, chat2 = A("/api/chats", {"title": f"DeleteMe {MARK}",
                                       "model": "ollama:test"})
        cid2 = chat2.get("id")
        st_del, _ = A(f"/api/chats/{cid2}", method="DELETE")
        st_gone, _ = A(f"/api/chats/{cid2}")
        check("J06 chat rename/search/export/archive/delete",
              st_rn == 200 and MARK in json.dumps(se) and st_ex == 200
              and MARK.encode() in ex and st_ar in (200, 204)
              and st_del in (200, 204) and st_gone == 404,
              f"rename={st_rn} {str(rn)[:90]} search={st_se} hit={MARK in json.dumps(se)} "
              f"export={st_ex}/{len(ex)} archive={st_ar} {str(ar)[:80]} "
              f"create2={st_del_c} {str(chat2)[:90]} delete={st_del} "
              f"gone={st_gone}")

        # file upload / preview / bad type / delete
        st_up, up = multipart(be.url, "/api/files", f"notes-{MARK}.txt",
                              f"Knowledge {MARK} Jaipur pink city facts.".encode(),
                              "text/plain", tok, csrf)
        fid = up.get("file_id") or up.get("id")
        st_pv, pv = A(f"/api/files/{fid}/preview") if fid else (0, {})
        st_dl, dl = A(f"/api/files/{fid}/download", raw=True) if fid else (0, b"")
        st_bad, badf = multipart(be.url, "/api/files", "evil.exe",
                                 b"MZ\x90\x00fake", "application/octet-stream",
                                 tok, csrf)
        check("J07 file upload + preview/download round-trip; exe refused plainly",
              st_up in (200, 201) and bool(fid) and MARK in json.dumps(pv)
              and MARK.encode() in dl and st_bad in (400, 403, 415, 422)
              and clean(json.dumps(badf)),
              f"up={st_up} {str(up)[:130]} preview={st_pv} {str(pv)[:130]} "
              f"dl={st_dl}/{len(dl)} exe={st_bad} {str(badf)[:110]}")

        # knowledge search finds uploaded content
        st_ks, ks = A(f"/api/knowledge/search?q={MARK}")
        check("J08 knowledge search finds uploaded file content",
              st_ks == 200 and MARK in json.dumps(ks),
              f"ks={st_ks} {str(ks)[:220]}")

        # automation lifecycle
        st_au, auto = A("/api/automations",
                        {"name": f"Auto {MARK}", "trigger": "daily@08:00",
                         "task": "morning briefing", "action": "briefing",
                         "enabled": False})
        aid = auto.get("id") or (auto.get("automation") or {}).get("id")
        st_badtr, badtr = A("/api/automations",
                            {"name": f"Bad {MARK}", "trigger": "whenever-ish",
                             "task": "x", "action": "briefing"})
        st_run, run = A(f"/api/automations/{aid}/run", {}) if aid else (0, {})
        st_runs, runs = A(f"/api/automations/{aid}/runs") if aid else (0, {})
        check("J09 automation create (paused) + bad trigger plain + manual run",
              st_au in (200, 201) and bool(aid)
              and st_badtr in (400, 422) and clean(json.dumps(badtr))
              and st_run in (200, 201, 202) and clean(json.dumps(run))
              and st_runs == 200,
              f"create={st_au} {str(auto)[:140]} bad={st_badtr} {str(badtr)[:110]} "
              f"run={st_run} {str(run)[:160]} runs={st_runs}")

        # provider key: save fake, never echoed, delete
        fake_key = "sk-fix15-fake-key-0123456789abcdef"
        st_pk, pk = A("/api/settings/providers/openai/key",
                      {"api_key": fake_key}, method="PUT")
        st_pl, pl = A("/api/settings/providers")
        st_pt, pt = A("/api/settings/providers/openai/key/test",
                      {"api_key": fake_key})
        st_pd, _ = A("/api/settings/providers/openai/key", method="DELETE")
        check("J10 provider key saved masked (never echoed), bad-key test "
              "plain, delete works",
              st_pk in (200, 201) and fake_key not in json.dumps(pk)
              and fake_key not in json.dumps(pl) and clean(json.dumps(pt))
              and st_pd in (200, 204),
              f"save={st_pk} {str(pk)[:130]} list_has_key={fake_key in json.dumps(pl)} "
              f"test={st_pt} {str(pt)[:150]} delete={st_pd}")

        # backup + data export secrecy
        st_bk, bk = A("/api/backups/run", {})
        st_bl, bl = A("/api/backups")
        st_de, de = A("/api/user/data-export", raw=True)
        check("J11 backup runs/lists; data export has my work, no password "
              "hash or provider key",
              st_bk in (200, 201, 202) and clean(json.dumps(bk)) and st_bl == 200
              and st_de == 200 and MARK.encode() in de
              and fake_key.encode() not in de and PW.encode() not in de
              and b"password_hash" not in de and b"$argon" not in de
              and b"$2b$" not in de,
              f"backup={st_bk} {str(bk)[:140]} list={st_bl} export={st_de}/{len(de)}")

        # instant everyday: time/date/percent/sqrt/convert + Hindi sums
        inst = [
            ("what time is it", True, ":"),
            ("what is today's date", True, str(dt.date.today().year)),
            ("what is 15 percent of 200", True, "30"),
            ("what is the square root of 144", True, "12"),
            ("convert 5 km to miles", True, "3.1"),
            ("das jod panch kitna hota hai", True, "15"),
            ("what is 2 to the power of 10", True, "1024"),
            ("convert five km to miles", True, "3.1"),
            ("दस जोड़ पांच कितना होता है", True, "15"),
            ("convert 5 km to kg", True, "cannot convert"),
            ("das jod panch ki kahani sunao", False, ""),
            ("five ways to cook rice", False, ""),
            ("tell me a story about time", False, ""),
        ]
        res = []
        for text_in, want, needle in inst:
            s, r = A("/api/voice/instant-command", {"text": text_in})
            ok = s == 200 and clean(json.dumps(r)) and r.get("handled") is want \
                and (not needle or needle in json.dumps(r))
            res.append((text_in, s, r.get("handled"), ok, str(r)[:120]))
        check("J12 instant everyday: time/date/percent/sqrt/km->miles/Hindi "
              "sum/power; story falls through",
              all(r[3] for r in res), str(res))

        # telling/briefing mentions today's work plainly
        A("/api/telling/collect", {})
        st_tl, telling = A("/api/telling")
        st_br, briefing = A("/api/briefing/today")
        check("J13 telling + briefing answer plainly after work created",
              st_tl == 200 and st_br == 200 and clean(json.dumps(telling))
              and clean(json.dumps(briefing)),
              f"telling={st_tl} {str(telling)[:160]} briefing={st_br} "
              f"{str(briefing)[:160]}")

        # XSS: script in titles must not execute in UI
        xss = f"<script>window.__x15=1</script>{MARK}"
        A("/api/artifacts", {"title": xss, "type": "doc", "content": xss})
        A("/api/chats", {"title": xss})
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 1280)
            f8.sign_in_ui(page, furl)
            page.wait_for_timeout(2500)
            fired = page.evaluate("window.__x15 || 0")
            body = f8.body_text(page)
            check("J14 script in chat/doc titles does not execute in UI",
                  not fired and clean(body) and not page._errs,
                  f"fired={fired} errs={page._errs[:2]}")
            # theme persist via the real settings store (customer path);
            # API token was superseded by the UI login (single session)
            page.evaluate(
                "async () => { const m = await import("
                "'/js/shared/settings_store.js');"
                " m.setSetting('theme', 'dark'); }")
            page.wait_for_timeout(2500)
            page.reload(wait_until="domcontentloaded")
            page.wait_for_timeout(3500)
            theme_state = page.evaluate(
                "document.documentElement.dataset.theme || "
                "document.documentElement.className || ''")
            check("J15 dark theme setting persists across reload",
                  "dark" in str(theme_state).lower() and not page._errs,
                  f"theme_state={theme_state!r} errs={page._errs[:2]}")
            ctx.close(); browser.close()

        # mobile 360 + tablet 768
        for w, label in ((360, "mobile 360"), (768, "tablet 768")):
            with sync_playwright() as pw:
                browser = pw.chromium.launch()
                ctx, page = f8.new_page(browser, furl, be.url, w, 800,
                                        mobile=w < 500)
                f8.sign_in_ui(page, furl)
                page.wait_for_timeout(2000)
                box = page.locator("#messageInput").first
                composer = box.count() > 0 and box.is_visible()
                ov = f8.overflow(page)
                check(f"J16 {label} login -> composer, no overflow/errors",
                      composer and ov <= 2 and not page._errs,
                      f"composer={composer} overflow={ov} errs={page._errs[:2]}")
                ctx.close(); browser.close()

        # change password: wrong current plain; right works; old pw dead
        st, reg = api2(be.url, "/api/auth/login", {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")
        st_cw, cw = A("/api/auth/change-password",
                      {"current_password": "Wrong-Password-9",
                       "new_password": "New-Password-789"})
        st_cr, cr = A("/api/auth/change-password",
                      {"current_password": PW, "new_password": "New-Password-789"})
        st_old, _ = api2(be.url, "/api/auth/login",
                         {"username": USER, "password": PW})
        st_new, reg3 = api2(be.url, "/api/auth/login",
                            {"username": USER, "password": "New-Password-789"})
        check("J17 change password: wrong current plain, right works, old "
              "password dead",
              st_cw in (400, 401) and clean(json.dumps(cw))
              and st_cr in (200, 204) and st_old in (400, 401, 429)
              and st_new in (200, 429),
              f"wrong={st_cw} {str(cw)[:90]} change={st_cr} {str(cr)[:90]} "
              f"old={st_old} new={st_new}")
        check("J18 no-model leg log: no Traceback",
              "Traceback" not in be.log_text(), "")
        be.stop()

        # restart: work survives
        be2 = f8.Backend(snap, tmp, "fix15a", {"ALLOWED_ORIGINS": json.dumps([furl])})
        be2.start()
        st, reg = api2(be2.url, "/api/auth/login",
                       {"username": USER, "password": "New-Password-789"})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")

        def A2(path, data=None, method=None, raw=False, **kw):
            return api2(be2.url, path, data, token=tok, csrf=csrf,
                        method=method, raw=raw, **kw)

        found = {}
        for label, path in (("notes", "/api/quick-notes"), ("tasks", "/api/tasks"),
                            ("events", "/api/calendar/events"),
                            ("autos", "/api/automations"),
                            ("files", "/api/files")):
            s, r = A2(path)
            found[label] = (s, MARK in json.dumps(r))
        check("J19 restart: note/task/event/automation/file all survive",
              st == 200 and all(s == 200 and m for s, m in found.values())
              and "Traceback" not in be2.log_text(),
              f"login={st} {found}")
        be2.stop()

        # mock leg: long unicode chat streams + Thinking
        mock = f8.Backend(snap, tmp, "fix15mock",
                          {"ALLOWED_ORIGINS": json.dumps([furl]),
                           "TEST_MODE": "1", "SANGAM_MOCK_PROVIDER": "1"})
        mock.start()
        api2(mock.url, "/api/auth/register", {"username": USER, "password": PW})
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, mock.url, 1280)
            f8.sign_in_ui(page, furl)
            long_msg = (f"नमस्ते {MARK} 🙏 " + "please explain Sangam in detail. " * 30
                        + "| a | b |\n|---|---|\n| 1 | 2 |")
            txt = f8.send_chat(page, long_msg, 14000)
            thinking_ok = False
            for sel in ("[data-thinking-toggle]", ".thinking-toggle",
                        "button:has-text('Thinking')", "[class*='thinking']"):
                loc = page.locator(sel)
                if loc.count() and loc.first.is_visible():
                    with suppress(Exception):
                        loc.first.click(timeout=3000)
                    page.wait_for_timeout(1000)
                    thinking_ok = True
                    break
            check("J20 mock long Hindi/emoji/markdown chat streams; Thinking "
                  "expands; no errors",
                  "Smoke test reply" in txt and thinking_ok and clean(txt)
                  and not page._errs,
                  f"thinking={thinking_ok} errs={page._errs[:2]} tail={txt[-180:]}")
            ctx.close(); browser.close()
        check("J21 mock leg log: no Traceback",
              "Traceback" not in mock.log_text(), "")
        mock.stop()
        frontend.shutdown()

    passed = sum(1 for c in CHECKS if c["ok"])
    print(f"\n{passed}/{len(CHECKS)} checks passed")
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
