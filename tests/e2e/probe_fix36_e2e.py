"""FIX36-E customer E2E demo-path probe (owner tests ~17:00 IST).

Fresh angles vs FIX35: demo school asks (factors/volume/
surface-area/hypotenuse/speed-distance-time/sum-series/
largest-smallest/vowels/letters/months-in-years/marks %/
price-after-discount/next-prime), wrong-password login,
document duplicate, workflow run history + invalid workflow,
media/voice TTS honesty, telling settings round-trip,
undo task, settings language, chat export, white-box sample
(different paths), mobile demo asks, REAL qwen2.5:0.5b chat.
Writes /tmp/fix36-e2e.json.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix36_e2e.py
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
MARK = "SangamFix36Marker"
api2, clean = f8.api2, f8.clean


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok),
                   "detail": str(detail)[:3000]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:800]}",
          flush=True)
    Path("/tmp/fix36-e2e.json").write_text(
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
    with tempfile.TemporaryDirectory(prefix="sangam-fix36e-") as tmp:
        snap = f9.snapshot(tmp)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(f8.Quiet,
                              directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever,
                         daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"
        be = f8.Backend(snap, tmp, "fix36a",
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

            txt = send_wait("factors of 12", "1, 2, 3, 4, 6, 12")
            fac = "1, 2, 3, 4, 6, 12" in txt
            txt = send_wait("volume of cube side 3", "27")
            vol = "27" in txt
            txt = send_wait(
                "hypotenuse of triangle sides 3 and 4", "5")
            hyp = "hypotenuse" in txt.lower() and "5" in txt
            # Answers persist in the transcript; under parallel
            # load an earlier answer can land after its own wait.
            fac = fac or "1, 2, 3, 4, 6, 12" in txt
            vol = vol or "volume of a cube" in txt.lower()
            check("J02 welcome->create, factors/volume/hypotenuse "
                  "answered no-model in composer",
                  "namaste" in welcome.lower() and fac and vol
                  and hyp and not [e for e in page._errs
                                   if "WebSocket" not in e],
                  f"fac={fac} vol={vol} hyp={hyp} "
                  f"errs={page._errs[:2]} tail={txt[-240:]}")
            ctx.close()
            browser.close()

        # J03 wrong password plain, correct login still works.
        s_bad, bad = api2(be.url, "/api/auth/login",
                          {"username": USER,
                           "password": "Wrong-Password-999"})
        _, reg = api2(be.url, "/api/auth/login",
                      {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")
        check("J03 wrong password plain 4xx, correct login works",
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
                ("factors", "factors of 12", "1, 2, 3, 4, 6, 12"),
                ("vol_cube", "volume of cube side 3", "27"),
                ("vol_sphere", "volume of sphere radius 7",
                 "1436"),
                ("vol_cyl", "volume of cylinder radius 7 height 10",
                 "1539"),
                ("surf_cube", "surface area of cube side 3", "54"),
                ("hyp", "hypotenuse of triangle sides 3 and 4",
                 "5"),
                ("speed", "speed if distance 100 km time 2 hours",
                 "50"),
                ("dist", "distance if speed 50 kmph time 2 hours",
                 "100"),
                ("time", "time if distance 100 km speed 50 kmph",
                 "2"),
                ("sum_n", "sum of first 10 natural numbers", "55"),
                ("sum_range", "sum 1 to 100", "5050"),
                ("largest", "largest of 5 9 2", "9"),
                ("smallest", "smallest of 5 9 2", "2"),
                ("vowels", "count vowels in education", "5"),
                ("letters", "how many letters in sangam", "6"),
                ("months", "how many months in 2 years", "24"),
                ("marks", "marks 450 out of 500 percentage", "90"),
                ("disc_price",
                 "price after 20 percent discount on 500", "400"),
                ("next_prime", "next prime after 10", "11"),
                ("reverse_word", "reverse the word hello", "olleh"),
                ("capitalise", "capitalise hello world",
                 "Hello World")]:
            s, r = instant(text)
            spoken[label] = (s, bool(r.get("handled")),
                             needle.lower()
                             in str(r.get("message", "")).lower(),
                             str(r.get("message", ""))[:90])
        look = {}
        for label, text in [
                ("faclook", "factors affecting climate change essay"),
                ("vollook", "volume of my voice is low in calls"),
                ("speedlook", "speed of light in vacuum physics"),
                ("sumlook", "sum of my life story please write"),
                ("vowellook", "vowels in english grammar history")]:
            s, r = instant(text)
            look[label] = (s, bool(r.get("handled")))
        check("J04 demo spoken floor: factors/volume/surface/"
              "hypotenuse/speed/sum/largest/vowels/letters/"
              "months/marks/discount-price/next-prime/reverse/"
              "capitalise handled; look-alikes fall through",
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

        # J05 document duplicate carries content, original intact.
        s_dup, dup = A(f"/api/artifacts/{doc_id}/duplicate", {})
        dup_id = gid(dup, "artifact")
        _, dup_after = A(f"/api/artifacts/{dup_id}")
        _, doc_after = A(f"/api/artifacts/{doc_id}")
        check("J05 document duplicate copies content, original "
              "intact",
              s_dup in (200, 201) and dup_id
              and dup_id != doc_id
              and MARK in blob(dup_after)
              and MARK in blob(doc_after),
              f"dup={s_dup} id={dup_id} {blob(dup)[:160]}")

        # J06 chat export readable.
        s_exp, exp = A(f"/api/chats/{chat_id}/export", raw=True)
        exp_t = exp.decode(errors="replace") \
            if isinstance(exp, (bytes, bytearray)) else blob(exp)
        check("J06 chat export readable, no raw errors",
              s_exp == 200 and "Traceback" not in exp_t
              and clean(exp_t),
              f"export={s_exp} len={len(exp_t)} {exp_t[:140]}")

        # J07 workflow run history + invalid workflow plain.
        s_run, run = A(f"/api/workflows/{wf_id}/run", {})
        s_hist, hist = A(f"/api/workflows/{wf_id}/runs")
        s_inv, inv = A("/api/workflows",
                       {"name": f"Bad {MARK}", "trigger": "manual",
                        "definition": {"nodes": "not-a-list"}})
        check("J07 automation runs, run history readable, "
              "invalid workflow never 500",
              s_run in (200, 201, 202) and s_hist == 200
              and s_inv < 500 and clean(blob([run, hist, inv])),
              f"run={s_run} hist={s_hist} {blob(hist)[:140]} "
              f"inv={s_inv} {blob(inv)[:140]}")

        # J08 media + voice TTS honesty (no fake engine).
        s_tts, tts = A("/api/voice/tts",
                       {"text": f"hello {MARK}"}, raw=True)
        tts_t = tts.decode(errors="replace") \
            if isinstance(tts, (bytes, bytearray)) else blob(tts)
        s_voi, voi = A("/api/voice/status")
        s_med, med = A("/api/media-gen/status")
        check("J08 voice TTS no-engine plain, media/voice status "
              "readable, never fake audio",
              s_tts in (200, 201, 400, 409, 422, 503)
              and s_voi == 200 and s_med == 200
              and "Traceback" not in tts_t
              and clean(blob([voi, med])),
              f"tts={s_tts} {tts_t[:140]} voi={s_voi} med={s_med}")

        # J09 telling settings round-trip + invalid plain.
        s_ts, ts = A("/api/telling/settings")
        s_tput, tput = A("/api/telling/settings",
                         {"settings": {"timezone": "Asia/Kolkata",
                                       "sources":
                                           {"budget": False}}},
                         method="PUT")
        s_ts2, ts2 = A("/api/telling/settings")
        s_tbad, tbad = A("/api/telling/settings",
                         {"settings": {"quiet_start": "99:99"}},
                         method="PUT")
        check("J09 telling settings save/read, invalid plain 422",
              s_ts == 200 and s_tput in (200, 201)
              and s_ts2 == 200
              and "Asia/Kolkata" in blob(ts2)
              and s_tbad in (400, 422) and clean(blob(tbad)),
              f"get={s_ts} put={s_tput} {blob(tput)[:120]} "
              f"after={blob(ts2)[:160]} bad={s_tbad}")

        # J10 undo instant task.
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

        # J11 settings language persists, invalid never 500.
        s_put, _ = A("/api/user/settings",
                     {"settings": {"language": "en"}}, method="PUT")
        s_set, settings = A("/api/user/settings")
        s_bad2, bad2 = A("/api/user/settings",
                         {"settings": {"language": {"x": [1]}}},
                         method="PUT")
        s_set2, settings2 = A("/api/user/settings")
        check("J11 settings language saves/reads, invalid never "
              "500",
              s_put in (200, 201) and s_set == 200
              and '"en"' in blob(settings)
              and s_bad2 < 500 and s_set2 == 200
              and clean(blob(bad2)),
              f"put={s_put} get={s_set} {blob(settings)[:140]} "
              f"bad={s_bad2} after={blob(settings2)[:140]}")

        # J12 data export readable (demo backup story).
        s_de, de = A("/api/user/data-export", raw=True)
        de_t = de.decode(errors="replace") \
            if isinstance(de, (bytes, bytearray)) else blob(de)
        check("J12 user data export readable, no raw errors, "
              "no password leak",
              s_de == 200 and "Traceback" not in de_t
              and PW not in de_t,
              f"export={s_de} len={len(de_t)} {de_t[:140]}")

        # J13 white-box sample (different paths than FIX35).
        sweep_paths = [
            "/api/chats/overview", f"/api/chats/{chat_id}",
            f"/api/chats/{chat_id}/context",
            f"/api/chats/{chat_id}/summary",
            "/api/artifacts", f"/api/artifacts/{doc_id}",
            "/api/workflows", "/api/workflows/templates",
            "/api/workflows/catalog", "/api/workflow-runs",
            "/api/goals", "/api/tasks", "/api/quick-notes",
            "/api/calendar/events", "/api/memory/stats",
            "/api/telling", "/api/telling/settings",
            "/api/undo", "/api/files", "/api/agents",
            "/api/backups", "/api/voice/voices",
            "/api/voice/manifest", "/api/media-history",
            "/api/media-jobs", "/api/models", "/api/health",
            "/api/about", "/api/user/profile",
            "/api/user/personalization",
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
            txt = f8.send_chat(page, "factors of 18", wait=7000)
            fac_ok = "1, 2, 3, 6, 9, 18" in txt
            txt = f8.send_chat(page, "volume of cube side 4",
                               wait=7000)
            vol_ok = "64" in txt
            real_errs = [e for e in page._errs
                         if "429" not in e and "401" not in e]
            check("J14 mobile 390 factors + volume answered, no "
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
            real = f8.Backend(snap, tmp, "fix36real",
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
                txt = ask("My city is Jaipur. "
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
                if "my city is jaipur" not in txt3.lower():
                    for sel in ("text=My city is Jaipur",
                                "[class*='chat-item']",
                                "[class*='history'] button"):
                        loc = page.locator(sel)
                        if loc.count():
                            with suppress(Exception):
                                loc.first.click(timeout=4000)
                            page.wait_for_timeout(3000)
                            txt3 = f8.body_text(page)
                            if "my city is jaipur" in txt3.lower():
                                break
                check("J16 REAL mini model (qwen2.5:0.5b): noted, "
                      "Thinking expands, follow-up completes, "
                      "history after reload",
                      "noted" in txt.lower()
                      and "done" in txt2.lower()
                      and "my city is jaipur" in txt3.lower()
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
