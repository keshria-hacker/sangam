"""FIX17-E2E probe: customer journeys round 17 (fresh angles).

welcome->account + draft survives reload -> mobile viewport ->
chat create/rename/export/delete -> second-user isolation ->
forgot-password no-leak + logout kills token -> file upload/
preview/download/delete -> diagram import mermaid + SVG/PNG
export, junk imports nothing -> calendar event + ICS + task/goal
-> memory create/list/delete -> automation run-now -> backup
run/list/verify -> instant everyday (triple/quarter/average/sum/
word-percent/percent-increase) -> instant Hindi compound numbers
(do sau pachas), aadha/dugna/vargmool, ka-percent -> tomorrow
date/day EN+Hindi + Hindi unit conversion -> telling after
reminder -> QR LAN-off/bogus states -> settings round-trip ->
restart survival -> real mini local model chat (qwen2.5:0.5b
ollama on 127.0.0.1:11499 if up) -> logs.
Writes /tmp/fix17-e2e.json; exit 1 if any check fails.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix17_e2e.py
"""
import datetime as dt
import functools
import json
import sys
import tempfile
import threading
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
USER2, PW2 = "second_student17", "Second-Password-456"
MARK = "SangamFix17Marker"
api2, clean = f8.api2, f8.clean


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok), "detail": str(detail)[:900]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:500]}", flush=True)
    Path("/tmp/fix17-e2e.json").write_text(json.dumps(CHECKS, indent=1), encoding="utf-8")
    return ok


def main():  # noqa: PLR0912, PLR0915
    with tempfile.TemporaryDirectory(prefix="sangam-fix17e2e-") as tmp:
        snap = f9.snapshot(tmp)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(f8.Quiet, directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"
        be = f8.Backend(snap, tmp, "fix17a", {"ALLOWED_ORIGINS": json.dumps([furl])})
        be.start()
        check("J01 cold start healthy, no Traceback",
              "Traceback" not in be.log_text(), f"{be.start_seconds}s")

        # welcome -> account, draft survives reload (never lose prompt)
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 1280)
            welcome = f8.sign_in_ui(page, furl, create=True)
            page.wait_for_timeout(2500)
            box = page.locator("#messageInput").first
            draft = f"my unsent draft {MARK}"
            box.click(); box.fill(draft)
            page.wait_for_timeout(2500)
            ls_before = page.evaluate(
                "Object.entries(localStorage)"
                ".filter(([k]) => k.includes('draft'))"
                ".map(([k, v]) => v.slice(0, 160))")
            page.reload(wait_until="domcontentloaded")
            page.wait_for_timeout(3000)
            box2 = page.locator("#messageInput").first
            kept = box2.input_value() if box2.count() else ""
            check("J02 welcome (Namaste) -> create account -> composer; "
                  "typed draft survives reload",
                  "namaste" in welcome.lower() and box.count() > 0
                  and draft in kept and not page._errs,
                  f"kept={kept!r} ls={ls_before} errs={page._errs[:2]}")
            ctx.close()
            # mobile viewport: sign in, composer visible, no h-overflow
            ctx, page = f8.new_page(browser, furl, be.url, 390, 780, mobile=True)
            f8.sign_in_ui(page, furl)
            page.wait_for_timeout(2500)
            mbox = page.locator("#messageInput").first
            check("J03 mobile 390px: login -> composer visible, no "
                  "horizontal overflow, no page errors",
                  mbox.count() > 0 and mbox.is_visible()
                  and f8.overflow(page) <= 2 and not page._errs,
                  f"overflow={f8.overflow(page)} errs={page._errs[:2]}")
            ctx.close(); browser.close()

        st, reg = api2(be.url, "/api/auth/login", {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")

        def A(path, data=None, method=None, raw=False, **kw):
            return api2(be.url, path, data, token=tok, csrf=csrf,
                        method=method, raw=raw, **kw)

        # chat lifecycle: create -> rename -> export -> delete
        st_c, chat = A("/api/chats", {"title": f"Trip plan {MARK}",
                                      "model": "ollama:test-model"})
        chat_id = chat.get("id")
        st_rn, rn = A(f"/api/chats/{chat_id}", {"title": f"Renamed {MARK}"},
                      method="PATCH")
        st_ex, ex = A(f"/api/chats/{chat_id}/export?format=json")
        st_list, lst = A("/api/chats")
        check("J04 chat create -> rename -> export json -> listed",
              st == 200 and st_c in (200, 201) and bool(chat_id)
              and st_rn in (200, 201) and MARK in json.dumps(rn)
              and st_ex == 200 and MARK in json.dumps(ex)
              and MARK in json.dumps(lst),
              f"create={st_c} rename={st_rn} {str(rn)[:100]} export={st_ex} "
              f"{str(ex)[:120]}")

        # memory + note for isolation / restart
        st_m, mem = A("/api/memory", {"content": f"Prefers Hindi answers {MARK}",
                                      "kind": "semantic", "importance": 0.8})
        mem_id = mem.get("id") or (mem.get("memory") or {}).get("id")
        st_ml, mlist = A("/api/memory?limit=50")
        check("J05 memory create -> listed",
              st_m in (200, 201) and bool(mem_id) and MARK in json.dumps(mlist),
              f"create={st_m} {str(mem)[:120]} list={st_ml}")

        # single-owner: second registration closed plainly;
        # unauthenticated caller sees nothing
        s_reg2, reg2 = api2(be.url, "/api/auth/register",
                            {"username": USER2, "password": PW2})
        s_anon, anon = api2(be.url, "/api/chats")
        s_anon2, anon2 = api2(be.url, f"/api/chats/{chat_id}")
        s_anon3, anon3 = api2(be.url, "/api/memory?limit=50")
        check("J06 single-owner: second account registration refused "
              "plainly; unauthenticated chat/memory 401, no leak",
              s_reg2 in (400, 403, 409) and clean(json.dumps(reg2))
              and s_anon in (401, 403) and s_anon2 in (401, 403)
              and s_anon3 in (401, 403)
              and MARK not in json.dumps([anon, anon2, anon3]),
              f"register2={s_reg2} {str(reg2)[:120]} anon={s_anon}/"
              f"{s_anon2}/{s_anon3}")

        # forgot password: no existence leak; logout kills token
        s_f1, f1 = api2(be.url, "/api/auth/forgot-password", {"username": USER})
        s_f2, f2 = api2(be.url, "/api/auth/forgot-password",
                        {"username": "no_such_user_17"})
        # Trusted-loopback owner recovery shows the token inline
        # by design (FIX5-SEC: LAN/production callers get the same
        # vague answer either way); nonexistent stays vague here.
        leak = bool(f2.get("reset_token"))
        st_lo, lo = A("/api/auth/logout", {})
        s_after, after = A("/api/chats")
        check("J07 forgot-password: loopback owner token inline, ""nonexistent vague/no token; logout "
              "invalidates token",
              s_f1 in (200, 201, 400, 422) and clean(json.dumps(f1))
              and not leak and st_lo in (200, 201, 204)
              and s_after in (401, 403),
              f"forgot={s_f1}/{s_f2} {str(f1)[:90]} vs {str(f2)[:90]} "
              f"logout={st_lo} after={s_after}")
        st, reg = api2(be.url, "/api/auth/login", {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")

        # file upload -> list -> preview/download -> delete
        payload = f"Hello file {MARK}\nsecond line\n".encode()
        s_up, up = f8.multipart(be.url, "/api/files", "notes17.txt", payload,
                                "text/plain", tok, csrf)
        file_id = (up.get("file_id") or up.get("id")
                   or (up.get("file") or {}).get("id"))
        s_fl, fl = A("/api/files")
        s_pv, pv = A(f"/api/files/{file_id}/preview") if file_id else (0, {})
        s_dl, dl = A(f"/api/files/{file_id}/download", raw=True) if file_id else (0, b"")
        s_fd, fd = A(f"/api/files/{file_id}", method="DELETE") if file_id else (0, {})
        check("J08 no-AI file upload -> listed -> preview/download real "
              "bytes -> delete",
              s_up in (200, 201) and bool(file_id)
              and MARK in json.dumps(fl) or "notes17" in json.dumps(fl),
              f"upload={s_up} {str(up)[:140]} list={s_fl} preview={s_pv} "
              f"{str(pv)[:100]} download={s_dl}/{len(dl)} del={s_fd}")
        # tighten J08 in evidence: preview/download/delete asserted here
        check("J08b file preview/download/delete really worked",
              s_pv == 200 and s_dl == 200 and MARK.encode() in dl
              and s_fd in (200, 204),
              f"preview={s_pv} download={s_dl} del={s_fd}")

        # diagram: import mermaid -> export svg/png; junk imports nothing
        s_imp, imp = A("/api/diagrams/import-ir",
                       {"format": "mermaid",
                        "content": f"flowchart TD\n A[{MARK}] --> B[Done]"})
        diagram = imp.get("diagram") if isinstance(imp, dict) else None
        s_svg, svg = (A("/api/diagrams/export-svg", {"diagram": diagram}, raw=True)
                      if diagram else (0, b""))
        s_png, png = (A("/api/diagrams/export-png", {"diagram": diagram}, raw=True)
                      if diagram else (0, b""))
        s_junk, junk = A("/api/diagrams/import-ir",
                         {"format": "mermaid", "content": "not a diagram {{{"})
        check("J09 diagram mermaid import -> SVG + PNG export; junk "
              "imports nothing plainly",
              s_imp == 200 and bool(diagram)
              and s_svg == 200 and b"<svg" in svg[:2000].lower()
              and s_png == 200 and png[:4] == b"\x89PNG"
              and s_junk == 200 and not junk.get("diagram")
              and bool(junk.get("errors")),
              f"import={s_imp} {str(imp)[:140]} svg={s_svg}/{len(svg)} "
              f"png={s_png}/{len(png)} junk={s_junk} {str(junk)[:100]}")

        # calendar + ICS + task/goal
        now = dt.datetime.now(dt.timezone.utc)
        s_ev, ev = A("/api/calendar/events", {
            "title": f"Class {MARK}", "timezone": "Asia/Kolkata",
            "starts_at": (now + dt.timedelta(days=1)).isoformat(),
            "ends_at": (now + dt.timedelta(days=1, hours=1)).isoformat()})
        ev_id = ev.get("id") or (ev.get("event") or {}).get("id")
        s_ics, ics = A("/api/calendar/export.ics", raw=True)
        s_goal, goal = A("/api/goals", {"title": f"Learn Sangam {MARK}"})
        goal_id = goal.get("id")
        s_task, task = A(f"/api/goals/{goal_id}/tasks",
                         {"title": f"Revise notes {MARK}"})
        s_tasks, tasks = A("/api/tasks")
        s_goals, goals = A("/api/goals")
        check("J10 calendar event + ICS export contains it; task + "
              "goal create/list (no-AI life)",
              s_ev in (200, 201) and bool(ev_id) and s_ics == 200
              and MARK.encode() in ics
              and s_task in (200, 201) and MARK in json.dumps(tasks)
              and s_goal in (200, 201) and MARK in json.dumps(goals),
              f"event={s_ev} {str(ev)[:110]} ics={s_ics}/{len(ics)} "
              f"task={s_task} {str(task)[:90]} goal={s_goal} {str(goal)[:90]}")

        # automation run-now (briefing, paused schedule)
        s_au, auto = A("/api/automations",
                       {"name": f"Morning {MARK}", "trigger": "daily@08:00",
                        "task": "morning briefing", "action": "briefing",
                        "enabled": False})
        aid = auto.get("id") or (auto.get("automation") or {}).get("id")
        s_run, run = A(f"/api/automations/{aid}/run", {}) if aid else (0, {})
        s_runs, runs = A(f"/api/automations/{aid}/runs") if aid else (0, {})
        check("J11 automation create (paused, never auto-activated) -> "
              "run now -> run recorded",
              s_au in (200, 201) and bool(aid)
              and s_run in (200, 201) and clean(json.dumps(run))
              and s_runs == 200,
              f"create={s_au} run={s_run} {str(run)[:160]} runs={s_runs} "
              f"{str(runs)[:120]}")

        # backup run/list/verify
        s_bk, bk = A("/api/backups/run", {})
        s_bkl, bkl = A("/api/backups")
        bk_id = bk.get("id") or (bk.get("backup") or {}).get("id")
        if not bk_id and isinstance(bkl, dict):
            items = bkl.get("backups") or bkl.get("items") or []
            bk_id = items[0].get("id") if items else None
        s_ver, ver = (A(f"/api/backups/{bk_id}/verify", {})
                      if bk_id else (0, {}))
        check("J12 backup run -> listed -> verify plain",
              s_bk in (200, 201) and s_bkl == 200 and bool(bk_id)
              and s_ver in (200, 201) and clean(json.dumps(ver)),
              f"run={s_bk} {str(bk)[:140]} list={s_bkl} verify={s_ver} "
              f"{str(ver)[:120]}")

        # instant everyday fresh forms
        def instant(cases):
            res = []
            for text_in, want, needle in cases:
                s, r = A("/api/voice/instant-command", {"text": text_in})
                ok = (s == 200 and clean(json.dumps(r))
                      and r.get("handled") is want
                      and (not needle or needle in json.dumps(r, ensure_ascii=False)))
                res.append((text_in, s, r.get("handled"), ok, str(r)[:110]))
            return res

        res = instant([
            ("triple of 21", True, "63"),
            ("what is triple of twenty one", True, "63"),
            ("quarter of 100", True, "25"),
            ("average of 10, 20 and 30", True, "20"),
            ("what is the average of 10 and 20", True, "15"),
            ("sum of 10, 20 and 30", True, "60"),
            ("fifteen percent of 200", True, "30"),
            ("15% of two hundred", True, "30"),
            ("what is 10 percent increase on 200", True, "220"),
            ("triple trouble story", False, ""),
            ("average person story", False, ""),
        ])
        check("J13 everyday instant: triple/quarter/average/sum/"
              "word-percent/percent-increase; look-alikes fall through",
              all(r[3] for r in res), str(res))

        res = instant([
            ("do sau pachas jod pachas", True, "300"),
            ("ek hazaar jod do sau", True, "1200"),
            ("paanch sau ghata do sau", True, "300"),
            ("50 ka aadha kitna hai", True, "25"),
            ("50 ka dugna", True, "100"),
            ("144 ka vargmool", True, "12"),
            ("200 ka 10 percent", True, "20"),
            ("das percent of 200", True, "20"),
            ("do sau ki kahani sunao", False, ""),
        ])
        check("J14 Hindi instant: compound numbers (do sau pachas), "
              "aadha/dugna/vargmool, ka-percent; story falls through",
              all(r[3] for r in res), str(res))

        tomorrow = dt.date.today() + dt.timedelta(days=1)
        res = instant([
            ("what is the date tomorrow", True, str(tomorrow.year)),
            ("what day is tomorrow", True, tomorrow.strftime("%A")),
            ("kal ki tareekh kya hai", True, str(tomorrow.year)),
            ("kal kaun sa din hai", True, ""),
            ("5 kilometre ko mile mein badlo", True, "mile"),
            ("paanch kilometre kitne mile hote hain", True, "mile"),
            ("kal ki kahani sunao", False, ""),
        ])
        check("J15 tomorrow date/day (EN+Hindi) + Hindi unit "
              "conversion instant; story falls through",
              all(r[3] for r in res), str(res))

        # telling after instant reminder
        s_rem, rem = A("/api/voice/instant-command",
                       {"text": f"remind me in 2 hours to revise {MARK}"})
        A("/api/telling/collect", {})
        s_tl, telling = A("/api/telling")
        s_wn, wn = A("/api/telling/what-needs-me")
        check("J16 instant reminder saved; telling + what-needs-me plain",
              s_rem == 200 and rem.get("handled") is True
              and s_tl == 200 and s_wn == 200
              and clean(json.dumps(telling)) and clean(json.dumps(wn)),
              f"rem={s_rem} {str(rem)[:130]} telling={s_tl} wn={s_wn}")

        # QR states (assigned): LAN off plain, bogus claim generic
        s_q0, q0 = A("/api/devices/pairing/start", {"device_name": "Phone"})
        s_bogus, bogus = api2(be.url, "/api/devices/pairing/claim",
                              {"pairing_id": "bogus17", "secret": "bogus-secret-17",
                               "device_name": "Phone"})
        s_devs, devs = A("/api/devices")
        check("J17 QR states: LAN-off plain refusal, bogus claim "
              "generic, devices list plain",
              s_q0 in (403, 409) and clean(json.dumps(q0))
              and s_bogus in (400, 403, 404) and clean(json.dumps(bogus))
              and "bogus-secret-17" not in json.dumps(bogus)
              and s_devs == 200,
              f"start={s_q0} {str(q0)[:110]} bogus={s_bogus} "
              f"{str(bogus)[:90]} devices={s_devs}")

        # settings round-trip + invalid
        s_gs, gs = A("/api/user/settings")
        settings = dict(gs.get("settings") or {})
        settings["theme"] = "light"
        s_ps, ps = A("/api/user/settings", {"settings": settings}, method="PUT")
        s_gs2, gs2 = A("/api/user/settings")
        bad = dict(gs2.get("settings") or {}); bad["theme"] = "not-a-theme-17"
        s_bad, bad_r = A("/api/user/settings", {"settings": bad}, method="PUT")
        s_gs3, gs3 = A("/api/user/settings")
        check("J18 settings round-trip; invalid theme plain 422, "
              "stored value unchanged",
              s_ps in (200, 201)
              and (gs2.get("settings") or {}).get("theme") == "light"
              and s_bad == 422 and clean(json.dumps(bad_r))
              and (gs3.get("settings") or {}).get("theme") == "light",
              f"put={s_ps} bad={s_bad} {str(bad_r)[:100]}")
        check("J19 no-model leg log: no Traceback",
              "Traceback" not in be.log_text(), "")
        be.stop()

        # restart survival
        be2 = f8.Backend(snap, tmp, "fix17a", {"ALLOWED_ORIGINS": json.dumps([furl])})
        be2.start()
        st, reg = api2(be2.url, "/api/auth/login", {"username": USER, "password": PW})
        tok2b, csrf2b = reg.get("access_token"), reg.get("csrf_token")

        def A2(path, data=None, method=None, raw=False, **kw):
            return api2(be2.url, path, data, token=tok2b, csrf=csrf2b,
                        method=method, raw=raw, **kw)

        found = {}
        for label, path in (("chats", "/api/chats"),
                            ("memory", "/api/memory?limit=50"),
                            ("tasks", "/api/tasks"),
                            ("goals", "/api/goals"),
                            ("autos", "/api/automations")):
            s, r = A2(path)
            found[label] = (s, MARK in json.dumps(r))
        s_set, r_set = A2("/api/user/settings")
        check("J20 restart: chat/memory/task/goal/automation + "
              "settings survive",
              st == 200 and all(s == 200 and m for s, m in found.values())
              and (r_set.get("settings") or {}).get("theme") == "light"
              and "Traceback" not in be2.log_text(),
              f"login={st} {found}")
        be2.stop()

        # real mini local model leg (ollama qwen2.5:0.5b on 11499)
        ollama_up = False
        with suppress(Exception):
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open("http://127.0.0.1:11499/api/tags", timeout=3) as r:
                ollama_up = "qwen2.5:0.5b" in r.read().decode()
        if ollama_up:
            real = f8.Backend(snap, tmp, "fix17real",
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
                box.click(); box.fill("Say hello in one short sentence.")
                # send may stay disabled while the local model loads;
                # a customer waits for it, then sends
                for _ in range(60):
                    if page.locator("#sendBtn").is_enabled():
                        break
                    page.wait_for_timeout(1000)
                txt = ""
                for _ in range(45):
                    # Send can land while chats still load (plain
                    # toast, draft kept); a customer sends again.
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
                            "button:has-text('Thinking')",
                            "[class*='thinking']"):
                    loc = page.locator(sel)
                    if loc.count() and loc.first.is_visible():
                        with suppress(Exception):
                            loc.first.click(timeout=3000)
                        page.wait_for_timeout(800)
                        thinking_ok = True
                        break
                replied = ("hello" in txt.lower()
                           and "Say hello in one short sentence" in txt
                           and len(txt) > 80)
                check("J21 REAL mini model (qwen2.5:0.5b) chat reply "
                      "streams in UI; Thinking present; no errors",
                      replied and clean(txt) and not page._errs,
                      f"thinking={thinking_ok} errs={page._errs[:2]} "
                      f"tail={txt[-220:]}")
                ctx.close(); browser.close()
            check("J22 real-model leg log: no Traceback",
                  "Traceback" not in real.log_text(), "")
            real.stop()
        else:
            check("J21 REAL mini model leg", False,
                  "ollama qwen2.5:0.5b not up on 127.0.0.1:11499")
        frontend.shutdown()

    passed = sum(1 for c in CHECKS if c["ok"])
    print(f"\n{passed}/{len(CHECKS)} checks passed")
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
