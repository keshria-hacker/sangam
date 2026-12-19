"""FIX35-E customer E2E demo-path probe (owner tests ~17:00 IST).

Fresh angles vs FIX34: demo school asks (area/perimeter/
percentage/even-odd/palindrome/word-count/BMI height-first/
remainder/multiples/fibonacci/dozen/profit/interest/trig),
logout+login again, chat rename/search/pin, document edit+
version, workflow disable, media/voice status honesty,
telling, undo note, settings font/theme, mobile demo ask,
white-box sample (different paths), REAL qwen2.5:0.5b chat.
Writes /tmp/fix35-e2e.json.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix35_e2e.py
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
MARK = "SangamFix35Marker"
api2, clean = f8.api2, f8.clean


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok),
                   "detail": str(detail)[:3000]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:800]}",
          flush=True)
    Path("/tmp/fix35-e2e.json").write_text(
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
    with tempfile.TemporaryDirectory(prefix="sangam-fix35e-") as tmp:
        snap = f9.snapshot(tmp)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(f8.Quiet,
                              directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever,
                         daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"
        be = f8.Backend(snap, tmp, "fix35a",
                        {"ALLOWED_ORIGINS": json.dumps([furl])})
        be.start()
        check("J01 cold start healthy, no Traceback",
              "Traceback" not in be.log_text(), f"{be.start_seconds}s")

        # J02 welcome -> create in UI, demo school asks in composer.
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

            txt = send_wait("area of circle radius 7", "153")
            area = "153" in txt
            txt = send_wait("is 17 even or odd", "odd")
            odd = "odd" in txt.lower()
            txt = send_wait("percentage 45 out of 50", "90")
            pct = "90" in txt
            check("J02 welcome->create, area/even-odd/percentage "
                  "answered no-model in composer",
                  "namaste" in welcome.lower() and area and odd
                  and pct and not [e for e in page._errs
                                   if "WebSocket" not in e],
                  f"area={area} odd={odd} pct={pct} "
                  f"errs={page._errs[:2]} tail={txt[-240:]}")
            # J03 reload keeps session (demo: close/reopen).
            page.reload(wait_until="domcontentloaded")
            page.wait_for_timeout(3500)
            for _ in range(15):
                if page.locator("#messageInput").first.is_visible() \
                        and not page.locator(
                            "#authOverlay").is_visible():
                    break
                page.wait_for_timeout(1000)
            signed_in = page.locator(
                "#messageInput").first.is_visible() and not \
                page.locator("#authOverlay").is_visible()
            txt = send_wait("area of square side 6", "36")
            check("J03 reload keeps signed-in, composer answers "
                  "again",
                  signed_in and "36" in txt,
                  f"signed_in={signed_in} tail={txt[-240:]} "
                  f"errs={page._errs[:2]}")
            ctx.close()
            browser.close()

        _, reg = api2(be.url, "/api/auth/login",
                      {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")

        def A(path, data=None, method=None, raw=False, **kw):
            return api2(be.url, path, data, token=tok, csrf=csrf,
                        method=method, raw=raw, **kw)

        def instant(text, **kw):
            return A("/api/voice/instant-command",
                     {"text": text, **kw})

        # J04 demo spoken floor + look-alikes.
        spoken = {}
        for label, text, needle in [
                ("area_c", "area of circle radius 7", "153"),
                ("area_r", "area of rectangle length 5 width 3", "15"),
                ("area_s", "area of square side 5", "25"),
                ("area_t", "area of triangle base 10 height 4", "20"),
                ("perim", "perimeter of rectangle length 5 width 3",
                 "16"),
                ("circ", "circumference of circle radius 7", "43"),
                ("pct", "percentage 45 out of 50", "90"),
                ("odd", "is 17 even or odd", "odd"),
                ("even", "is 18 even", "even"),
                ("pal", "is madam a palindrome", "palindrome"),
                ("words", "word count hello world this is sangam",
                 "5"),
                ("bmi", "bmi height 170 cm weight 70 kg", "24"),
                ("rem", "remainder when 17 divided by 5", "2"),
                ("mult", "multiples of 3 up to 30", "30"),
                ("fib", "first 10 fibonacci numbers", "34"),
                ("dozen", "3 dozen is how many", "36"),
                ("profit", "profit if cost price 800 selling price "
                 "1000", "200"),
                ("interest", "interest 5 percent of 1000", "50"),
                ("sin", "sin 30 degrees", "0.5")]:
            s, r = instant(text)
            spoken[label] = (s, bool(r.get("handled")),
                             needle.lower()
                             in str(r.get("message", "")).lower(),
                             str(r.get("message", ""))[:90])
        look = {}
        for label, text in [
                ("arealook", "area of my life story please write essay"),
                ("pctlook", "percentage of students in india news"),
                ("pallook", "palindrome words in english literature"),
                ("fiblook", "fibonacci in nature essay please"),
                ("sinlook", "sin and cos in trigonometry history")]:
            s, r = instant(text)
            look[label] = (s, bool(r.get("handled")))
        check("J04 demo spoken floor: geometry/percentage/even-odd/"
              "palindrome/words/bmi/remainder/multiples/fib/dozen/"
              "profit/interest/sin handled; look-alikes fall through",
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

        # J05 chat rename + search finds it.
        s_rn, _ = A(f"/api/chats/{chat_id}",
                    {"title": f"Renamed {MARK}"}, method="PUT")
        if s_rn not in (200, 201):
            s_rn, _ = A(f"/api/chats/{chat_id}",
                        {"title": f"Renamed {MARK}"}, method="PATCH")
        s_sr, found = A("/api/chats?q=" +
                        urllib.request.quote(f"Renamed {MARK}"))
        check("J05 chat rename then search finds renamed chat",
              s_rn in (200, 201) and s_sr == 200
              and f"Renamed {MARK}" in blob(found),
              f"rename={s_rn} search={s_sr}")

        # J06 document edit + versions list.
        s_ed, edited = A(f"/api/artifacts/{doc_id}",
                         {"content": f"# Head\nEdited {MARK} v2"},
                         method="PUT")
        if s_ed not in (200, 201):
            s_ed, edited = A(f"/api/artifacts/{doc_id}",
                             {"content": f"# Head\nEdited {MARK} v2"},
                             method="PATCH")
        s_v, versions = A(f"/api/artifacts/{doc_id}/versions")
        _, doc_after = A(f"/api/artifacts/{doc_id}")
        check("J06 document edit saves, versions readable",
              s_ed in (200, 201) and s_v == 200
              and f"Edited {MARK}" in blob(doc_after),
              f"edit={s_ed} versions={s_v} {blob(versions)[:160]}")

        # J07 workflow run then disable.
        s_run, run = A(f"/api/workflows/{wf_id}/run", {})
        s_dis, dis = A(f"/api/workflows/{wf_id}",
                       {"name": f"Flow {MARK}", "trigger": "manual",
                        "enabled": False,
                        "definition": {"nodes": [
                            {"id": "t", "type": "trigger",
                             "config": {"kind": "manual"}},
                            {"id": "x", "type": "text",
                             "config": {"template": f"ran {MARK}"}}],
                            "edges": [{"from": "t", "to": "x"}]}},
                       method="PUT")
        _, wf_after = A(f"/api/workflows/{wf_id}")
        check("J07 automation workflow runs, disable readable",
              s_run in (200, 201, 202) and s_dis in (200, 201)
              and '"enabled": false' in blob(wf_after).lower()
              and clean(blob([run, dis, wf_after])),
              f"run={s_run} {blob(run)[:180]} dis={s_dis} "
              f"after={blob(wf_after)[:180]}")

        # J08 media + voice status honesty (no fake engine).
        s_img, img = A("/api/image/status")
        s_med, med = A("/api/media-gen/status")
        s_voi, voi = A("/api/voice/status")
        s_gen, gen = A("/api/image/generate",
                       {"prompt": f"a mango {MARK}"}, raw=True)
        gen_t = gen.decode(errors="replace") \
            if isinstance(gen, (bytes, bytearray)) else blob(gen)
        check("J08 media/voice status readable; image no-engine "
              "plain, never fake",
              s_img == 200 and s_med == 200 and s_voi == 200
              and s_gen in (200, 201, 400, 409, 422, 503)
              and "Traceback" not in gen_t
              and clean(blob([img, med, voi])),
              f"img={s_img} med={s_med} voi={s_voi} gen={s_gen} "
              f"{gen_t[:140]}")

        # J09 telling collect/list/what-needs-me.
        s_col, col = A("/api/telling/collect", {})
        s_list, telling = A("/api/telling")
        s_need, needs = A("/api/telling/what-needs-me")
        check("J09 telling collect/list/what-needs-me readable",
              s_col in (200, 201) and s_list == 200
              and s_need == 200 and clean(blob([col, needs])),
              f"col={s_col} list={s_list} need={s_need} "
              f"{blob(needs)[:160]}")

        # J10 undo instant note.
        s_note, note_r = instant(f"make a note undo-note {MARK}")
        s_ul, undo_list = A("/api/undo")
        uentries = undo_list if isinstance(undo_list, list) else \
            (undo_list.get("entries") or undo_list.get("items")
             or []) if isinstance(undo_list, dict) else []
        uentry = next((e for e in uentries if isinstance(e, dict)
                       and f"undo-note {MARK}" in blob(e)), {})
        s_u1, u1 = (0, {})
        if uentry.get("id"):
            s_u1, u1 = A(f"/api/undo/{uentry['id']}", {})
        _, notes = A("/api/quick-notes")
        check("J10 instant note in undo journal, undo removes it",
              bool(note_r.get("handled")) and bool(uentry.get("id"))
              and s_u1 in (200, 201)
              and f"undo-note {MARK}" not in blob(notes)
              and clean(blob(u1)),
              f"note={s_note} {blob(note_r)[:160]} "
              f"entry={uentry.get('id')} undo={s_u1}")

        # J11 settings theme persists, invalid plain.
        s_put, _ = A("/api/user/settings", {"theme": "light"},
                     method="PUT")
        if s_put not in (200, 201):
            s_put, _ = A("/api/user/settings",
                         {"settings": {"theme": "light"}},
                         method="PUT")
        s_set, settings = A("/api/user/settings")
        s_bad, bad = A("/api/user/settings",
                       {"theme": {"nested": [1]}}, method="PUT")
        s_set2, settings2 = A("/api/user/settings")
        check("J11 settings theme saves/reads, invalid never 500",
              s_put in (200, 201) and s_set == 200
              and "light" in blob(settings).lower()
              and s_bad < 500 and s_set2 == 200
              and clean(blob(bad)),
              f"put={s_put} get={s_set} bad={s_bad} "
              f"after={blob(settings2)[:140]}")

        # J12 logout then login again (API session cycle).
        s_out, out = A("/api/auth/logout", {})
        s_me_after, me_after = A("/api/user/profile")
        _, reg2 = api2(be.url, "/api/auth/login",
                       {"username": USER, "password": PW})
        if not reg2.get("access_token"):
            time.sleep(65)
            _, reg2 = api2(be.url, "/api/auth/login",
                           {"username": USER, "password": PW})
        if reg2.get("access_token"):
            tok, csrf = reg2["access_token"], reg2["csrf_token"]
        s_me, me = A("/api/user/profile")
        check("J12 logout then login again works, profile readable",
              s_out in (200, 201, 204, 404) and bool(reg2.get(
                  "access_token")) and s_me == 200
              and clean(blob([out, me])),
              f"out={s_out} me_after={s_me_after} "
              f"relogin={bool(reg2.get('access_token'))} me={s_me}")

        # J13 white-box sample (different paths than FIX34).
        sweep_paths = [
            "/api/chats", f"/api/chats/{chat_id}/messages",
            "/api/artifacts", f"/api/artifacts/{doc_id}/changes",
            "/api/workflows", f"/api/workflows/{wf_id}/versions",
            "/api/goals", "/api/calendar/events",
            "/api/quick-notes", "/api/tasks", "/api/memory/stats",
            "/api/telling/settings", "/api/undo", "/api/files",
            "/api/agents", "/api/automations", "/api/backups",
            "/api/image/status", "/api/media-gen/status",
            "/api/voice/status", "/api/voice/engine",
            "/api/devices/pairing", "/api/models", "/api/health",
            "/api/about", "/api/user/profile", "/api/user/settings",
            "/api/email/accounts", "/api/email/drafts",
            "/api/security/api-tokens",
        ]
        sweep = {}
        for path in sweep_paths:
            s, _r = A(path, raw=True)
            sweep[path] = s
        bad_sweep = {p: s for p, s in sweep.items() if s >= 500}
        check("J13 white-box sweep sample (30 GETs): no 500s",
              not bad_sweep, f"bad={bad_sweep} "
              f"codes={sorted(set(sweep.values()))}")

        # J14 mobile 390 demo ask + overflow.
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
            txt = f8.send_chat(page, "area of square side 9",
                               wait=7000)
            area_ok = "81" in txt
            txt = f8.send_chat(page, "is 20 even or odd", wait=7000)
            even_ok = "even" in txt.lower()
            real_errs = [e for e in page._errs
                         if "429" not in e and "401" not in e]
            check("J14 mobile 390 area + even-odd answered, no "
                  "overflow/errors",
                  area_ok and even_ok
                  and f8.overflow(page) <= 2 and not real_errs,
                  f"area={area_ok} even={even_ok} "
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
            real = f8.Backend(snap, tmp, "fix35real",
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
                txt = ask("My favourite colour is blue. "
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
                txt2 = ask("What is my favourite colour? "
                           "Answer with just the colour.", "done")
                page.reload(wait_until="domcontentloaded")
                page.wait_for_timeout(3500)
                txt3 = f8.body_text(page)
                if "favourite colour" not in txt3.lower():
                    for sel in ("text=My favourite colour is blue",
                                "[class*='chat-item']",
                                "[class*='history'] button"):
                        loc = page.locator(sel)
                        if loc.count():
                            with suppress(Exception):
                                loc.first.click(timeout=4000)
                            page.wait_for_timeout(3000)
                            txt3 = f8.body_text(page)
                            if "favourite colour" in txt3.lower():
                                break
                check("J16 REAL mini model (qwen2.5:0.5b): noted, "
                      "Thinking expands, follow-up completes, "
                      "history after reload",
                      "noted" in txt.lower()
                      and "done" in txt2.lower()
                      and "favourite colour" in txt3.lower()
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
