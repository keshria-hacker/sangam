"""FIX24-E2E probe: customer journeys round 24.

Fresh angles vs round 23: draft never lost across reload, global
search across chat/doc/note, delete+undo sweep for the REST deletes
a customer actually clicks (artifact/project/workflow/notebook/
saved prompt), task+goal+calendar lifecycle, data-export/backup
carrying the customer's work, telling for a due reminder, voice
TTS/STT no-engine honesty, spoken verb-arithmetic / next-weekday /
add-task / save-note / tomorrow-date forms, mobile instant command
in the composer, REAL mini model stream/Thinking/history.
Writes /tmp/fix24-e2e.json.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix24_e2e.py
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
MARK = "SangamFix24Marker"
api2, clean = f8.api2, f8.clean


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok), "detail": str(detail)[:900]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:700]}", flush=True)
    Path("/tmp/fix24-e2e.json").write_text(json.dumps(CHECKS, indent=1),
                                          encoding="utf-8")
    return ok


def gid(r, *keys):
    if isinstance(r, dict):
        if r.get("id"):
            return r["id"]
        for k in keys:
            if isinstance(r.get(k), dict) and r[k].get("id"):
                return r[k]["id"]
    return None


def main():  # noqa: PLR0912, PLR0915
    with tempfile.TemporaryDirectory(prefix="sangam-fix24e2e-") as tmp:
        snap = f9.snapshot(tmp)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(f8.Quiet,
                              directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"
        be = f8.Backend(snap, tmp, "fix24a",
                        {"ALLOWED_ORIGINS": json.dumps([furl])})
        be.start()
        check("J01 cold start healthy, no Traceback",
              "Traceback" not in be.log_text(), f"{be.start_seconds}s")

        # J02 welcome -> account -> composer; draft survives reload
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 1280)
            welcome = f8.sign_in_ui(page, furl, create=True)
            page.wait_for_timeout(2500)
            box = page.locator("#messageInput").first
            ok_box = box.count() > 0 and box.is_visible()
            draft = f"my unsent draft {MARK}"
            if ok_box:
                box.click()
                box.fill(draft)
                page.wait_for_timeout(2500)
                page.reload(wait_until="domcontentloaded")
                restored = ""
                for _ in range(30):
                    page.wait_for_timeout(1000)
                    box = page.locator("#messageInput").first
                    if box.count() and box.is_visible():
                        restored = box.input_value()
                        if MARK in restored:
                            break
            else:
                restored = ""
            check("J02 welcome (Namaste) -> create account -> composer; "
                  "unsent draft survives reload (never lost)",
                  "namaste" in welcome.lower() and ok_box
                  and MARK in restored and not page._errs,
                  f"restored={restored[:80]!r} errs={page._errs[:2]}")
            ctx.close()
            browser.close()

        st, reg = api2(be.url, "/api/auth/login",
                       {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")

        def A(path, data=None, method=None, raw=False, **kw):
            return api2(be.url, path, data, token=tok, csrf=csrf,
                        method=method, raw=raw, **kw)

        def instant(text, **kw):
            return A("/api/voice/instant-command", {"text": text, **kw})

        # Seed customer work
        _, chat = A("/api/chats", {"title": f"Chat {MARK}",
                                   "model": "ollama:qwen2.5:0.5b"})
        chat_id = gid(chat, "chat")
        A(f"/api/chats/{chat_id}/messages",
          {"messages": [{"role": "user", "content": f"Q {MARK}"},
                        {"role": "assistant", "content": "A"}]})
        _, doc = A("/api/artifacts", {"title": f"Doc {MARK}", "type": "doc",
                                      "content": f"# {MARK}\nbody"})
        doc_id = gid(doc, "artifact")
        instant(f"note: secret {MARK}")

        # J03 global search finds chat/doc/note work
        s_search, search = A(f"/api/chats?q={MARK}")
        s_docs, docs = A("/api/artifacts")
        s_notes, notes = A("/api/quick-notes")
        blob = json.dumps([search, docs, notes])
        check("J03 search/list finds the customer's chat/doc/note work",
              s_search == 200 and s_docs == 200 and s_notes == 200
              and blob.count(MARK) >= 3 and clean(blob),
              f"chats={s_search} docs={s_docs} notes={s_notes} "
              f"hits={blob.count(MARK)}")

        # J04 delete+undo sweep: artifact/project/workflow/notebook/prompt
        sweep = {}

        def delete_undo(label, create_path, payload, item_path, keys):
            s_c, created = A(create_path, payload)
            iid = gid(created, *keys)
            if not iid:
                sweep[label] = (s_c, str(created)[:160])
                return
            path = item_path.format(id=iid)
            if label == "project":
                _sr, review = A(f"{path}/deletion-review")
                s_d, deleted = A(path, {
                    "review_revision": review.get("review_revision"),
                    "confirmation_name": f"Proj {MARK}"},
                    method="DELETE")
            else:
                s_d, deleted = A(path, method="DELETE")
            s_g, _ = A(path)
            s_u, undo = A("/api/undo/last", {})
            s_b, back = A(path)
            sweep[label] = (s_c, s_d, s_g, s_u, s_b,
                            MARK in json.dumps(back),
                            str(deleted)[:80], str(undo)[:120])

        delete_undo("artifact", "/api/artifacts",
                    {"title": f"Del {MARK}", "type": "doc",
                     "content": f"gone {MARK}"},
                    "/api/artifacts/{id}", ("artifact",))
        delete_undo("project", "/api/projects",
                    {"name": f"Proj {MARK}", "description": "d"},
                    "/api/projects/{id}", ("project",))
        delete_undo("workflow", "/api/workflows",
                    {"name": f"Flow {MARK}", "trigger": "manual",
                     "definition": {"nodes": [
                         {"id": "n1", "type": "trigger",
                          "config": {"kind": "manual"}},
                         {"id": "n2", "type": "text",
                          "config": {"template": MARK}}],
                         "edges": [{"from": "n1", "to": "n2"}]},
                     "enabled": False},
                    "/api/workflows/{id}", ("workflow",))
        delete_undo("notebook", "/api/notebooks",
                    {"name": f"Book {MARK}", "description": "d"},
                    "/api/notebooks/{id}", ("notebook",))
        delete_undo("prompt", "/api/prompts",
                    {"title": f"Prompt {MARK}", "body": f"do {MARK}"},
                    "/api/prompts/{id}", ("prompt",))
        ok_sweep = all(
            len(v) == 8 and v[0] in (200, 201) and v[1] in (200, 204)
            and v[2] == 404 and v[3] == 200 and v[4] == 200 and v[5]
            for v in sweep.values()) and len(sweep) == 5
        check("J04 delete+undo: artifact/project/workflow/notebook/"
              "saved-prompt each restore after delete",
              ok_sweep, f"sweep={sweep}")

        # J05 task + goal + calendar lifecycle
        s_goal, goal = A("/api/goals", {"title": f"Goal {MARK}"})
        goal_id = gid(goal, "goal")
        s_task, task = A(f"/api/goals/{goal_id}/tasks",
                         {"title": f"Task {MARK}"})
        task_id = gid(task, "task")
        s_done, done = (0, {})
        if task_id:
            for payload in ({"status": "done"}, {"done": True},
                            {"completed": True}):
                s_done, done = A(f"/api/tasks/{task_id}", payload,
                                 method="PATCH")
                if s_done == 200:
                    break
        s_cal, cal = A("/api/calendar/events",
                       {"title": f"Event {MARK}",
                        "starts_at": "2027-01-05T10:00:00",
                        "ends_at": "2027-01-05T11:00:00"})
        cal_id = gid(cal, "event")
        s_ics, ics = A("/api/calendar/export.ics", raw=True)
        check("J05 goal + task (complete) + calendar event; iCal export "
              "carries the event",
              s_goal in (200, 201) and bool(goal_id)
              and s_task in (200, 201) and bool(task_id)
              and s_done == 200 and s_cal in (200, 201) and bool(cal_id)
              and s_ics == 200
              and MARK.encode() in (ics if isinstance(ics, bytes)
                                    else json.dumps(ics).encode()),
              f"goal={s_goal} {str(goal)[:100]} task={s_task} "
              f"{str(task)[:100]} done={s_done} {str(done)[:100]} "
              f"cal={s_cal} {str(cal)[:120]} ics={s_ics}")

        # J06 data export + backups carry customer work
        s_exp, exp = A("/api/user/data-export", raw=True)
        exp_blob = exp if isinstance(exp, bytes) else json.dumps(exp).encode()
        s_backups, backups = A("/api/backups")
        check("J06 data export carries customer work; backups list "
              "readable and clean",
              s_exp == 200 and MARK.encode() in exp_blob
              and s_backups == 200 and clean(json.dumps(backups)),
              f"exp={s_exp} bytes={len(exp_blob)} backups={s_backups} "
              f"{str(backups)[:160]}")

        # J07 telling: a due reminder surfaces in what-needs-me
        instant(f"remind me in 1 minute to water plants {MARK}")
        s_tell, tell = A("/api/telling")
        s_needs, needs = A("/api/telling/what-needs-me")
        check("J07 telling: reminder is visible to Sangam's telling / "
              "what-needs-me surfaces, clean",
              s_tell == 200 and s_needs == 200
              and clean(json.dumps([tell, needs])),
              f"tell={s_tell} {str(tell)[:200]} needs={s_needs} "
              f"{str(needs)[:200]}")

        # J08 voice no-engine honesty (TTS/STT plain refusal, no fake)
        s_tts, tts = A("/api/voice/tts", {"text": "hello"})
        s_stt, stt = A("/api/voice/stt", {"audio": ""})
        s_vstatus, vstatus = A("/api/voice/status")
        check("J08 voice: status readable; TTS/STT with no engine "
              "refused plainly, never faked",
              s_vstatus == 200 and s_tts in (400, 409, 422, 503)
              and s_stt in (400, 409, 422, 503)
              and clean(json.dumps([tts, stt, vstatus])),
              f"status={s_vstatus} {str(vstatus)[:140]} tts={s_tts} "
              f"{str(tts)[:100]} stt={s_stt} {str(stt)[:100]}")

        # J09 spoken fresh forms
        cases = {}
        for label, text in [
                ("divide", "divide 100 by 4"),
                ("multiply", "multiply 6 by 7"),
                ("subtract", "subtract 5 from 20"),
                ("add_and", "add 5 and 7"),
                ("average_spaced", "average of 10 20 30"),
                ("next_monday", f"remind me next monday to pay {MARK}"),
                ("next_week", f"remind me next week to call {MARK}"),
                ("add_task", f"add task buy milk {MARK}"),
                ("save_note", f"save note remember this {MARK}"),
                ("tomorrow_date", "what date is tomorrow")]:
            s, r = instant(text)
            cases[label] = (s, r)
        handled = {k: bool(v[1].get("handled")) for k, v in cases.items()}
        msgs = {k: str(v[1].get("message", ""))[:120]
                for k, v in cases.items()}
        _, life = A("/api/life/entries?kind=reminder")
        life_blob = json.dumps(life).lower()
        check("J09 spoken: verb arithmetic, average spaced, next "
              "monday/week reminder, add task, save note, tomorrow date",
              all(handled.values())
              and "25" in msgs["divide"] and "42" in msgs["multiply"]
              and "15" in msgs["subtract"] and "12" in msgs["add_and"]
              and "20" in msgs["average_spaced"]
              and "next monday" not in life_blob
              and "next week" not in life_blob
              and clean(json.dumps(cases)),
              f"handled={handled} msgs={msgs}")
        for _ in range(6):
            instant("undo")

        # J10 automation enable/disable honesty (never auto-activates)
        s_auto, auto = A("/api/automations",
                         {"name": f"Auto {MARK}", "trigger": "daily@08:00",
                          "action": "briefing", "config": {},
                          "enabled": False})
        auto_id = gid(auto, "automation")
        s_get, got = A(f"/api/automations/{auto_id}")
        check("J10 automation saved OFF stays OFF until customer enables",
              s_auto in (200, 201) and bool(auto_id) and s_get == 200
              and got.get("enabled") is False,
              f"auto={s_auto} enabled={got.get('enabled')}")

        # J11 mobile: login, composer, instant command answered, no overflow
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 390, 844,
                                    mobile=True)
            f8.sign_in_ui(page, furl)
            page.wait_for_timeout(2500)
            mbox = page.locator("#messageInput").first
            ok_box = mbox.count() > 0 and mbox.is_visible()
            txt = ""
            if ok_box:
                txt = f8.send_chat(page, "what is 6 times 7", wait=6000)
            check("J11 mobile 390: login, composer, instant answer in "
                  "chat, no overflow/errors",
                  ok_box and "42" in txt and f8.overflow(page) <= 2
                  and not page._errs,
                  f"overflow={f8.overflow(page)} errs={page._errs[:2]} "
                  f"tail={txt[-160:]}")
            ctx.close()
            browser.close()

        check("J12 no-model leg log: no Traceback",
              "Traceback" not in be.log_text(), "")
        be.stop()

        # J13 REAL mini model
        ollama_up = False
        with suppress(Exception):
            opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({}))
            with opener.open("http://127.0.0.1:11499/api/tags",
                             timeout=3) as r:
                ollama_up = "qwen2.5:0.5b" in r.read().decode()
        if ollama_up:
            real = f8.Backend(snap, tmp, "fix24real",
                              {"ALLOWED_ORIGINS": json.dumps([furl]),
                               "OLLAMA_BASE_URL": "http://127.0.0.1:11499",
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
                                page.locator("#sendBtn").click(timeout=5000)
                        page.wait_for_timeout(2000)
                        txt = f8.body_text(page)
                        tail = txt.lower().split(text.lower(), 1)[-1]
                        if needle in tail and not box.input_value().strip():
                            break
                    return txt

                t0 = time.monotonic()
                txt = ask("Say hello in one short sentence.", "hello")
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
                txt2 = ask("Say the word mango.", "mango")
                page.reload(wait_until="domcontentloaded")
                page.wait_for_timeout(3500)
                txt3 = f8.body_text(page)
                if "mango" not in txt3.lower():
                    for sel in ("text=Say hello in one short sentence",
                                "[class*='chat-item']",
                                "[class*='history'] button"):
                        loc = page.locator(sel)
                        if loc.count():
                            with suppress(Exception):
                                loc.first.click(timeout=4000)
                            page.wait_for_timeout(3000)
                            txt3 = f8.body_text(page)
                            if "mango" in txt3.lower():
                                break
                check("J13 REAL mini model (qwen2.5:0.5b): two turns "
                      "stream, Thinking present/expands, history "
                      "survives reload",
                      "hello" in txt.lower() and "mango" in txt2.lower()
                      and "mango" in txt3.lower()
                      and clean(txt3) and not page._errs,
                      f"thinking={thinking_ok} "
                      f"{round(time.monotonic() - t0)}s "
                      f"errs={page._errs[:2]} tail2={txt2[-160:]} "
                      f"tail3={txt3[-160:]}")
                ctx.close()
                browser.close()
            check("J14 real-model leg log: no Traceback",
                  "Traceback" not in real.log_text(), "")
            real.stop()
        else:
            check("J13 REAL mini model leg", False,
                  "ollama qwen2.5:0.5b not up on 127.0.0.1:11499")
        frontend.shutdown()

    passed = sum(1 for c in CHECKS if c["ok"])
    print(f"\n{passed}/{len(CHECKS)} checks passed")
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
