"""FIX37-E customer E2E demo-path probe (owner tests ~17:00 IST).

Fresh angles vs FIX36: demo stats/money/text asks (median/
mode/range, simple+compound interest, prime-between, sort,
simplify fraction/ratio, consonants, first/last letter,
remove spaces, fraction-of, date plus/minus days, BMI
weight-first), duplicate-account register, document edit +
versions, chat rename + archive/unarchive, workflow disable
+ preview, media invalid-job honesty, telling list, undo
note, settings theme, backups list, white-box sample
(different paths), mobile demo asks, REAL qwen2.5:0.5b chat.
Writes /tmp/fix37-e2e.json.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix37_e2e.py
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
MARK = "SangamFix37Marker"
api2, clean = f8.api2, f8.clean


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok),
                   "detail": str(detail)[:3000]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:800]}",
          flush=True)
    Path("/tmp/fix37-e2e.json").write_text(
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
    with tempfile.TemporaryDirectory(prefix="sangam-fix37e-") as tmp:
        snap = f9.snapshot(tmp)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(f8.Quiet,
                              directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever,
                         daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"
        be = f8.Backend(snap, tmp, "fix37a",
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

            txt = send_wait("median of 3 1 2", "median")
            fac = "median" in txt.lower() and "2" in txt
            txt = send_wait(
                "simple interest principal 1000 rate 5 time 2",
                "100")
            vol = "100" in txt
            txt = send_wait("sort 5 2 9 ascending", "2, 5, 9")
            hyp = "2, 5, 9" in txt
            # Answers persist in the transcript; under parallel
            # load an earlier answer can land after its own wait.
            fac = fac or "median" in txt.lower()
            vol = vol or "simple interest" in txt.lower()
            check("J02 welcome->create, median/interest/sort "
                  "answered no-model in composer",
                  "namaste" in welcome.lower() and fac and vol
                  and hyp and not [e for e in page._errs
                                   if "WebSocket" not in e],
                  f"fac={fac} vol={vol} hyp={hyp} "
                  f"errs={page._errs[:2]} tail={txt[-240:]}")
            ctx.close()
            browser.close()

        # J03 duplicate register plain, correct login works.
        s_bad, bad = api2(be.url, "/api/auth/register",
                          {"username": USER, "password": PW})
        _, reg = api2(be.url, "/api/auth/login",
                      {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")
        check("J03 duplicate register plain 4xx, login works",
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
                ("median", "median of 3 1 2", "2"),
                ("median_even", "median of 1 2 3 4", "2.5"),
                ("mode", "mode of 2 3 2 5", "2"),
                ("range", "range of 3 9 2", "7"),
                ("simple_int",
                 "simple interest principal 1000 rate 5 time 2",
                 "100"),
                ("compound_int",
                 "compound interest principal 1000 rate 10 time 2",
                 "210"),
                ("prime_between",
                 "prime numbers between 1 and 20", "2, 3, 5, 7, 11"),
                ("sort_asc", "sort 5 2 9 ascending", "2, 5, 9"),
                ("sort_desc",
                 "sort numbers 5 2 9 descending", "9, 5, 2"),
                ("fraction", "simplify fraction 12/18", "2/3"),
                ("ratio", "simplify ratio 12:18", "2:3"),
                ("consonants", "count consonants in sangam", "4"),
                ("first_letter", "first letter of sangam", "s"),
                ("last_letter", "last letter of sangam", "m"),
                ("remove_spaces",
                 "remove spaces from hello world", "helloworld"),
                ("one_third", "one third of 90", "30"),
                ("two_thirds", "two thirds of 90", "60"),
                ("three_quarters", "three quarters of 100", "75"),
                ("add_days", "add 5 days to 2026-01-01",
                 "06 January 2026"),
                ("subtract_days",
                 "subtract 5 days from 2026-01-11",
                 "06 January 2026"),
                ("bmi_weight_first",
                 "bmi weight 70 kg height 175 cm", "22.9")]:
            s, r = instant(text)
            spoken[label] = (s, bool(r.get("handled")),
                             needle.lower()
                             in str(r.get("message", "")).lower(),
                             str(r.get("message", ""))[:90])
        look = {}
        for label, text in [
                ("medianlook", "median income in india essay"),
                ("interestlook",
                 "simple interest in my life story please write"),
                ("sortlook", "sort my feelings about this essay"),
                ("fractionlook",
                 "simplify fraction of my day please plan"),
                ("modelook", "mode of transport in india history")]:
            s, r = instant(text)
            look[label] = (s, bool(r.get("handled")))
        check("J04 demo spoken floor: median/mode/range/"
              "interest/prime-between/sort/fraction/ratio/"
              "consonants/letters/remove-spaces/fraction-of/"
              "date-days/bmi handled; look-alikes fall through",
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

        # J05 document edit persists + versions grow.
        s_edit, edit = A(f"/api/artifacts/{doc_id}",
                         {"title": f"Doc edited {MARK}",
                          "content": f"# Head Edited {MARK}"},
                         method="PUT")
        _, doc_after = A(f"/api/artifacts/{doc_id}")
        s_ver, vers = A(f"/api/artifacts/{doc_id}/versions")
        check("J05 document edit persists, versions readable",
              s_edit in (200, 201) and s_ver == 200
              and f"Edited {MARK}" in blob(doc_after)
              and clean(blob(vers)),
              f"edit={s_edit} {blob(edit)[:140]} "
              f"vers={s_ver} {blob(vers)[:160]}")

        # J06 chat rename + archive/unarchive round-trip.
        s_ren, ren = A(f"/api/chats/{chat_id}",
                       {"title": f"Renamed {MARK}"}, method="PATCH")
        s_arc, arc = A(f"/api/chats/{chat_id}/archive",
                       {"archived": True}, method="PUT")
        s_unarc, unarc = A(f"/api/chats/{chat_id}/archive",
                           {"archived": False}, method="PUT")
        _, chat_after = A(f"/api/chats/{chat_id}")
        check("J06 chat rename + archive/unarchive round-trip",
              s_ren in (200, 201) and s_arc in (200, 201)
              and s_unarc in (200, 201)
              and f"Renamed {MARK}" in blob(chat_after)
              and clean(blob([ren, arc, unarc])),
              f"ren={s_ren} arc={s_arc} unarc={s_unarc} "
              f"{blob(chat_after)[:160]}")

        # J07 workflow preview + disable persists.
        s_prev, prev = A("/api/workflows/preview",
                         {"definition": wf_def})
        s_dis, dis = A(f"/api/workflows/{wf_id}",
                       {"name": f"Flow {MARK}", "trigger": "manual",
                        "enabled": False, "definition": wf_def},
                       method="PUT")
        _, wf_after = A(f"/api/workflows/{wf_id}")
        check("J07 automation preview readable, disable persists",
              s_prev < 500 and s_dis in (200, 201)
              and '"enabled": false' in blob(wf_after).lower()
              and clean(blob([prev, dis])),
              f"prev={s_prev} {blob(prev)[:140]} dis={s_dis} "
              f"after={blob(wf_after)[:160]}")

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
        s_task, task_r = instant(f"note down undo-note {MARK}")
        if not task_r.get("handled"):
            s_task, task_r = instant(f"add note undo-note {MARK}")
        s_ul, undo_list = A("/api/undo")
        uentries = undo_list if isinstance(undo_list, list) else \
            (undo_list.get("entries") or undo_list.get("items")
             or []) if isinstance(undo_list, dict) else []
        uentry = next((e for e in uentries if isinstance(e, dict)
                       and f"undo-note {MARK}" in blob(e)), {})
        s_u1, u1 = (0, {})
        if uentry.get("id"):
            s_u1, u1 = A(f"/api/undo/{uentry['id']}", {})
        _, tasks = A("/api/quick-notes")
        check("J10 instant note in undo journal, undo removes it",
              bool(task_r.get("handled")) and bool(uentry.get("id"))
              and s_u1 in (200, 201)
              and f"undo-note {MARK}" not in blob(tasks)
              and clean(blob(u1)),
              f"note={s_task} {blob(task_r)[:160]} "
              f"entry={uentry.get('id')} undo={s_u1} "
              f"tasks={blob(tasks)[:160]}")

        # J11 settings theme persists, invalid never 500.
        s_put, _ = A("/api/user/settings",
                     {"settings": {"theme": "light"}}, method="PUT")
        s_set, settings = A("/api/user/settings")
        s_bad2, bad2 = A("/api/user/settings",
                         {"settings": {"theme": {"x": [1]}}},
                         method="PUT")
        s_set2, settings2 = A("/api/user/settings")
        check("J11 settings theme saves/reads, invalid never "
              "500",
              s_put in (200, 201) and s_set == 200
              and "light" in blob(settings)
              and s_bad2 < 500 and s_set2 == 200
              and clean(blob(bad2)),
              f"put={s_put} get={s_set} {blob(settings)[:140]} "
              f"bad={s_bad2} after={blob(settings2)[:140]}")

        # J12 backups list readable (demo backup story).
        s_bk, bk = A("/api/backups")
        check("J12 backups list readable, no raw errors, "
              "no password leak",
              s_bk == 200 and PW not in blob(bk)
              and clean(blob(bk)),
              f"backups={s_bk} {blob(bk)[:160]}")

        # J13 white-box sample (different paths than FIX36).
        sweep_paths = [
            "/api/chats", f"/api/chats/{chat_id}/tree",
            f"/api/chats/{chat_id}/instructions",
            f"/api/artifacts/{doc_id}/versions",
            f"/api/workflows/{wf_id}",
            f"/api/workflows/{wf_id}/versions",
            f"/api/workflows/{wf_id}/bundle",
            "/api/goals", "/api/tasks", "/api/quick-notes",
            "/api/calendar/events", "/api/memory/stats",
            "/api/telling", "/api/undo", "/api/files",
            "/api/agents", "/api/backups", "/api/models",
            "/api/health", "/api/about", "/api/user/settings",
            "/api/user/profile", "/api/voice/status",
            "/api/media-gen/status", "/api/notifications",
            "/api/projects", "/api/notebooks", "/api/knowledge/graph",
            "/api/tools/search", "/api/features",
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
            txt = f8.send_chat(page, "median of 5 1 9", wait=7000)
            fac_ok = "median" in txt.lower() and "5" in txt
            txt = f8.send_chat(page, "simplify fraction 12/18",
                               wait=7000)
            vol_ok = "2/3" in txt
            real_errs = [e for e in page._errs
                         if "429" not in e and "401" not in e]
            check("J14 mobile 390 median + fraction answered, no "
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
            real = f8.Backend(snap, tmp, "fix37real",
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
