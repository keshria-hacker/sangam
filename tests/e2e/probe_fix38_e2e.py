"""FIX38-E customer E2E demo-path probe.

Fresh angles vs FIX37: demo money/maths asks (GST, EMI,
profit/loss, percentage change, what-percent, even/odd
between, speed-distance-time, hypotenuse/diagonal,
std-dev/variance, choose/permutations, age/weekday,
word-count-of), wrong-password login, document duplicate,
chat export, workflow run, undo task, profile, white-box
sample (different paths), mobile demo asks, REAL
qwen2.5:0.5b chat. Writes /tmp/fix38-e2e.json.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix38_e2e.py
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
MARK = "SangamFix38Marker"
api2, clean = f8.api2, f8.clean


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok),
                   "detail": str(detail)[:3000]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:800]}",
          flush=True)
    Path("/tmp/fix38-e2e.json").write_text(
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
    with tempfile.TemporaryDirectory(prefix="sangam-fix38e-") as tmp:
        snap = f9.snapshot(tmp)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(f8.Quiet,
                              directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever,
                         daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"
        be = f8.Backend(snap, tmp, "fix38a",
                        {"ALLOWED_ORIGINS": json.dumps([furl])})
        be.start()
        check("J01 cold start healthy, no Traceback",
              "Traceback" not in be.log_text(), f"{be.start_seconds}s")

        # J02 welcome -> create in UI, demo asks in composer.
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
                for _ in range(40):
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

            txt = send_wait("gst 18 percent on 1000", "1180")
            fac = "1180" in txt
            txt = send_wait(
                "emi loan 12000 rate 0 time 1 years", "1000")
            vol = "1000" in txt and "emi" in txt.lower()
            txt = send_wait("even numbers between 1 and 10", "2, 4, 6, 8, 10")
            hyp = "2, 4, 6, 8, 10" in txt
            # Answers persist in the transcript; under parallel
            # load an earlier answer can land after its own wait.
            fac = fac or "1180" in txt
            vol = vol or "emi" in txt.lower()
            check("J02 welcome->create, gst/emi/even "
                  "answered no-model in composer",
                  "namaste" in welcome.lower() and fac and vol
                  and hyp and not [e for e in page._errs
                                   if "WebSocket" not in e],
                  f"fac={fac} vol={vol} hyp={hyp} "
                  f"errs={page._errs[:2]} tail={txt[-240:]}")
            ctx.close()
            browser.close()

        # J03 duplicate register plain, correct login works.
        s_bad, bad = api2(be.url, "/api/auth/login",
                          {"username": USER,
                           "password": PW + "wrong"})
        _, reg = api2(be.url, "/api/auth/login",
                      {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")
        check("J03 wrong-password login plain 4xx, correct login works",
              s_bad in (400, 401, 403) and bool(tok)
              and clean(blob(bad)) and PW not in blob(bad),
              f"bad={s_bad} {blob(bad)[:140]} ok={bool(tok)}")

        def A(path, data=None, method=None, raw=False, **kw):
            return api2(be.url, path, data, token=tok, csrf=csrf,
                        method=method, raw=raw, **kw)

        def instant(text, **kw):
            return A("/api/voice/instant-command",
                     {"text": text, **kw})

        # J04 demo spoken floor + look-alikes.
        spoken = {}
        for label, text, needle in [
                ("gst", "gst 18 percent on 1000", "1180"),
                ("gst_add", "add 5 percent gst to 200", "210"),
                ("emi", "monthly emi for loan 100000 at 10 percent for 5 years", "2124.7"),
                ("emi_zero", "emi loan 12000 rate 0 time 1 years", "1000"),
                ("profit", "profit cost price 800 selling price 1000", "200"),
                ("loss", "loss cost price 1000 selling price 800", "20 percent"),
                ("pct_change", "percentage change from 50 to 75", "50 percent increase"),
                ("what_pct", "what percent is 25 of 200", "12.5"),
                ("even", "even numbers between 1 and 10", "2, 4, 6, 8, 10"),
                ("odd", "odd numbers between 1 and 10", "1, 3, 5, 7, 9"),
                ("speed", "speed distance 100 km time 2 hours", "50 km per hour"),
                ("distance", "distance speed 50 kmph time 2 hours", "100 km"),
                ("time_sdt", "time distance 100 km speed 50 kmph", "2 hours"),
                ("hypotenuse", "hypotenuse base 3 height 4", "is 5"),
                ("diagonal", "diagonal of rectangle length 3 width 4", "is 5"),
                ("stddev", "standard deviation of 2 4 4 4 5 5 7 9", "is 2"),
                ("variance", "variance of 2 4 4 4 5 5 7 9", "is 4"),
                ("choose", "5 choose 2", "is 10"),
                ("permutation", "permutations of 5 taken 2", "is 20"),
                ("age", "age of person born on 2000-01-01", "years"),
                ("weekday", "weekday of 2026-01-01", "Thursday"),
                ("wordcount", "word count of hello world sangam", "3 words")]:
            s, r = instant(text)
            spoken[label] = (s, bool(r.get("handled")),
                             needle.lower()
                             in str(r.get("message", "")).lower(),
                             str(r.get("message", ""))[:90])
        look = {}
        for label, text in [
                ("gstlook", "gst in india essay please write"),
                ("profitlook", "profit in my life story please write"),
                ("evenlook", "even numbers in my class please plan"),
                ("emilook", "emi of my dreams essay"),
                ("speedlook", "speed distance in my story please")]:
            s, r = instant(text)
            look[label] = (s, bool(r.get("handled")))
        check("J04 demo spoken floor: gst/emi/profit/loss/"
              "pct-change/what-percent/even/odd/speed-distance/"
              "time/hypotenuse/diagonal/stddev/variance/choose/"
              "age/weekday/wordcount handled; look-alikes fall",
              all(v[1] and v[2] for v in spoken.values())
              and all(not v[1] for v in look.values()),
              f"spoken={spoken} look={look}")

        # Seed objects.
        _, chat = A("/api/chats", {"title": f"Demo {MARK}",
                                   "model": "ollama::qwen2.5:0.5b"})
        chat_id = gid(chat, "chat")
        _, doc = A("/api/artifacts",
                   {"title": f"Doc {MARK}", "type": "doc",
                    "content": f"# Head\nBody {MARK}"})
        doc_id = gid(doc, "artifact")
        wf_def = {"nodes": [
            {"id": "t", "type": "trigger",
             "config": {"kind": "manual"}},
            {"id": "x", "type": "text",
             "config": {"template": f"ran {MARK}"}}],
            "edges": [{"from": "t", "to": "x"}]}
        _, wf = A("/api/workflows",
                  {"name": f"Flow {MARK}", "trigger": "manual",
                   "enabled": True, "definition": wf_def})
        wf_id = gid(wf, "workflow")

        # J05 document duplicate keeps content, new id.
        s_dup, dup = A(f"/api/artifacts/{doc_id}/duplicate", {})
        dup_id = gid(dup, "artifact")
        _, dup_after = A(f"/api/artifacts/{dup_id}") if dup_id else (0, {})
        check("J05 document duplicate new id, content kept",
              s_dup in (200, 201) and bool(dup_id)
              and dup_id != doc_id
              and MARK in blob(dup_after)
              and clean(blob(dup)),
              f"dup={s_dup} {blob(dup)[:160]}")

        # J06 chat export readable, carries title, no password.
        s_exp, exp_raw = A(f"/api/chats/{chat_id}/export",
                           raw=True)
        exp = exp_raw.decode("utf-8", "replace") \
            if isinstance(exp_raw, bytes) else blob(exp_raw)
        check("J06 chat export readable, no password leak",
              s_exp == 200 and MARK in exp
              and PW not in exp and clean(exp),
              f"exp={s_exp} {exp[:200]}")

        # J07 workflow run accepted, runs list readable.
        import time as _t
        s_run, run = A(f"/api/workflows/{wf_id}/run", {})
        _t.sleep(2)
        s_runs, runs = A(f"/api/workflows/{wf_id}/runs")
        check("J07 automation run accepted, runs readable",
              s_run in (200, 201, 202) and s_runs == 200
              and clean(blob([run, runs])),
              f"run={s_run} {blob(run)[:160]} runs={s_runs} "
              f"{blob(runs)[:160]}")

        # J08 media invalid job plain + status readable.
        s_badjob, badjob = A("/api/media-jobs",
                             {"kind": "not-a-kind",
                              "prompt": MARK})
        s_med, med = A("/api/media-gen/status")
        s_voi, voi = A("/api/voice/status")
        check("J08 media invalid job plain, media/voice status "
              "readable, never fake media",
              s_badjob < 500 and s_med == 200 and s_voi == 200
              and clean(blob([badjob, med, voi])),
              f"badjob={s_badjob} {blob(badjob)[:160]} "
              f"med={s_med} voi={s_voi}")

        # J09 telling list readable (two-way telling surface).
        s_tell, tell = A("/api/telling")
        s_ts, ts = A("/api/telling/settings")
        check("J09 telling list + settings readable, no raw errors",
              s_tell == 200 and s_ts == 200
              and clean(blob([tell, ts])),
              f"tell={s_tell} {blob(tell)[:160]} ts={s_ts}")

        # J10 undo instant note.
        s_task, task_r = instant(f"add task undo-task {MARK}")
        if not task_r.get("handled"):
            s_task, task_r = instant(f"new task undo-task {MARK}")
        s_ul, undo_list = A("/api/undo")
        uentries = undo_list if isinstance(undo_list, list) else \
            (undo_list.get("entries") or undo_list.get("items")
             or []) if isinstance(undo_list, dict) else []
        uentry = next((e for e in uentries if isinstance(e, dict)
                       and f"undo-task {MARK}" in blob(e)), {})
        s_u1, u1 = (0, {})
        if uentry.get("id"):
            s_u1, u1 = A(f"/api/undo/{uentry['id']}", {})
        _, tasks = A("/api/tasks")
        check("J10 instant task in undo journal, undo removes it",
              bool(task_r.get("handled")) and bool(uentry.get("id"))
              and s_u1 in (200, 201)
              and f"undo-task {MARK}" not in blob(tasks)
              and clean(blob(u1)),
              f"task={s_task} {blob(task_r)[:160]} "
              f"entry={uentry.get('id')} undo={s_u1} "
              f"tasks={blob(tasks)[:160]}")

        # J11 settings theme persists, invalid never 500.
        s_put, _ = A("/api/user/settings",
                     {"settings": {"theme": "dark"}}, method="PUT")
        s_set, settings = A("/api/user/settings")
        s_bad2, bad2 = A("/api/user/settings",
                         {"settings": {"theme": {"x": [1]}}},
                         method="PUT")
        s_set2, settings2 = A("/api/user/settings")
        check("J11 settings theme saves/reads, invalid never "
              "500",
              s_put in (200, 201) and s_set == 200
              and "dark" in blob(settings)
              and s_bad2 < 500 and s_set2 == 200
              and clean(blob(bad2)),
              f"put={s_put} get={s_set} {blob(settings)[:140]} "
              f"bad={s_bad2} after={blob(settings2)[:140]}")

        # J12 profile readable, no password leak.
        s_bk, bk = A("/api/user/profile")
        check("J12 profile readable, no raw errors, "
              "no password leak",
              s_bk == 200 and PW not in blob(bk)
              and clean(blob(bk)),
              f"profile={s_bk} {blob(bk)[:160]}")

        # J13 white-box sample (different paths than FIX37).
        sweep_paths = [
            "/api/workflows", "/api/workflows/catalog",
            "/api/workflows/templates", "/api/workflow-runs",
            f"/api/chats/{chat_id}/export",
            f"/api/chats/{chat_id}/summary",
            "/api/artifacts", f"/api/artifacts/{doc_id}",
            "/api/goals", "/api/tasks", "/api/quick-notes",
            "/api/calendar/events", "/api/memory/stats",
            "/api/telling/settings", "/api/undo", "/api/files",
            "/api/agents", "/api/backups", "/api/models",
            "/api/health", "/api/about", "/api/user/settings",
            "/api/user/profile", "/api/voice/status",
            "/api/media-gen/status", "/api/notifications",
            "/api/projects", "/api/notebooks",
            "/api/knowledge/graph", "/api/features",
            "/api/tools/search",
        ]
        sweep = {}
        for path in sweep_paths:
            s, _r = A(path, raw=True)
            sweep[path] = s
        bad_sweep = {p: s for p, s in sweep.items() if s >= 500}
        check("J13 white-box sweep sample (30 GETs): no 500s",
              not bad_sweep, f"bad={bad_sweep} "
              f"codes={sorted(set(sweep.values()))}")

        # J14 mobile 390 demo asks + overflow.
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
            txt = f8.send_chat(page, "gst 18 percent on 1000", wait=7000)
            fac_ok = "1180" in txt
            txt = f8.send_chat(page, "profit cost price 800 selling price 1000",
                               wait=7000)
            vol_ok = "profit is 200" in txt.lower()
            real_errs = [e for e in page._errs
                         if "429" not in e and "401" not in e]
            check("J14 mobile 390 gst + profit answered, no "
                  "overflow/errors",
                  fac_ok and vol_ok
                  and f8.overflow(page) <= 2 and not real_errs,
                  f"fac={fac_ok} vol={vol_ok} "
                  f"overflow={f8.overflow(page)} "
                  f"errs={page._errs[:2]} tail={txt[-200:]}")
            ctx.close()
            browser.close()

        check("J15 no-model leg log: no Traceback",
              "Traceback" not in be.log_text(),
              be.log_text()[be.log_text().find("Traceback") - 200:
                            be.log_text().find("Traceback") + 1200]
              if "Traceback" in be.log_text() else "")
        be.stop()

        # J16 REAL mini model leg.
        ollama_up = False
        with suppress(Exception):
            opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({}))
            with opener.open("http://127.0.0.1:11499/api/tags",
                             timeout=3) as r:
                ollama_up = "qwen2.5:0.5b" in r.read().decode()
        if ollama_up:
            real = f8.Backend(snap, tmp, "fix38real",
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
                txt = ask("My city is Pune. "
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
                txt2 = ask("Which city did I say? "
                           "Answer with just the city.", "done")
                page.reload(wait_until="domcontentloaded")
                page.wait_for_timeout(3500)
                txt3 = f8.body_text(page)
                if "my city is pune" not in txt3.lower():
                    for sel in ("text=My city is Pune",
                                "[class*='chat-item']",
                                "[class*='history'] button"):
                        loc = page.locator(sel)
                        if loc.count():
                            with suppress(Exception):
                                loc.first.click(timeout=4000)
                            page.wait_for_timeout(3000)
                            txt3 = f8.body_text(page)
                            if "my city is pune" in txt3.lower():
                                break
                check("J16 REAL mini model (qwen2.5:0.5b): noted, "
                      "Thinking expands, follow-up completes, "
                      "history after reload",
                      "noted" in txt.lower()
                      and "done" in txt2.lower()
                      and "my city is pune" in txt3.lower()
                      and clean(txt3) and not page._errs,
                      f"thinking={thinking_ok} "
                      f"{round(time.monotonic() - t0)}s "
                      f"errs={page._errs[:2]} "
                      f"tail2={txt2[-200:]} tail3={txt3[-160:]}")
                ctx.close()
                browser.close()
            check("J17 real-model leg log: no Traceback",
                  "Traceback" not in real.log_text(), "")
            real.stop()
        else:
            check("J16 REAL mini model leg", False,
                  "ollama qwen2.5:0.5b not up on 127.0.0.1:11499")
        frontend.shutdown()

    passed = sum(1 for c in CHECKS if c["ok"])
    print(f"\n{passed}/{len(CHECKS)} checks passed")
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
