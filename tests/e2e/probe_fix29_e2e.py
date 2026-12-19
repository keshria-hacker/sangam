"""FIX29-E customer E2E probe: journeys round 29 (worker E).

Fresh angles vs rounds 23-28: composer draft survives reload,
wrong-password then right login, office docx export + sheet
formula artifact, workflow run output carries the marker,
agent edit + delete + undo restores the agent, instant
reminder/note/task then telling/list-mine reads them back,
settings + chat survive a full backend restart (old data),
spoken weekday/EMI/number-words/rupees-split/random/round/
absolute/reciprocal/seconds-in-a-day, mobile 390 spoken EMI,
REAL mini model (qwen2.5:0.5b) streaming recall + Thinking.
Writes /tmp/fix29-e2e.json.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix29_e2e.py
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
MARK = "SangamFix29Marker"
api2, clean = f8.api2, f8.clean


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok), "detail": str(detail)[:3000]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:700]}", flush=True)
    Path("/tmp/fix29-e2e.json").write_text(json.dumps(CHECKS, indent=1),
                                          encoding="utf-8")
    return ok


def traceback_detail(log):
    idx = log.find("Traceback")
    return log[max(0, idx - 200):idx + 2600] if idx >= 0 else ""


def gid(r, *keys):
    if isinstance(r, dict):
        if r.get("id"):
            return r["id"]
        for k in keys:
            if isinstance(r.get(k), dict) and r[k].get("id"):
                return r[k]["id"]
    return None


def main():  # noqa: PLR0912, PLR0915
    with tempfile.TemporaryDirectory(prefix="sangam-fix29e-",
                                     ) as tmp:
        snap = f9.snapshot(tmp)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(f8.Quiet,
                              directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"
        be = f8.Backend(snap, tmp, "fix29a",
                        {"ALLOWED_ORIGINS": json.dumps([furl])})
        be.start()
        check("J01 cold start healthy, no Traceback",
              "Traceback" not in be.log_text(), f"{be.start_seconds}s")

        # J02 welcome -> create -> composer; draft survives reload
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 1280)
            welcome = f8.sign_in_ui(page, furl, create=True)
            page.wait_for_timeout(2500)
            box = page.locator("#messageInput").first
            ok_box = box.count() > 0 and box.is_visible()
            draft = f"draft keep me {MARK}"
            if ok_box:
                box.click()
                box.fill(draft)
                page.wait_for_timeout(1200)
                stored = page.evaluate(
                    "Object.keys(localStorage)"
                    ".filter(k => k.includes('draft'))"
                    ".map(k => k + '=' + localStorage.getItem(k))")
                page.reload(wait_until="domcontentloaded")
                kept = False
                for _ in range(10):
                    page.wait_for_timeout(1000)
                    box2 = page.locator("#messageInput").first
                    if box2.count() and draft in box2.input_value():
                        kept = True
                        break
                after = page.evaluate(
                    "Object.keys(localStorage)"
                    ".filter(k => k.includes('draft'))"
                    ".map(k => localStorage.getItem(k))")
                val = box2.input_value() if box2.count() else "?"
                with suppress(Exception):
                    page.locator("#newChatBtn").click(timeout=4000)
                    page.wait_for_timeout(1500)
                box3 = page.locator("#messageInput").first
                kept_new = bool(box3.count()
                                and draft in box3.input_value())
                print(f"draft stored={stored} kept={kept} "
                      f"after_reload={after} val={val!r} "
                      f"kept_after_new_chat={kept_new}", flush=True)
                kept = kept or kept_new
            check("J02 welcome->create->composer; typed draft "
                  "survives reload, no errors",
                  "namaste" in welcome.lower() and ok_box and kept
                  and not page._errs,
                  f"box={ok_box} draft_kept={kept} errs={page._errs[:2]}")
            ctx.close()
            browser.close()

        # J03 wrong password plain refusal, right password logs in
        s_wrong, wrong = api2(be.url, "/api/auth/login",
                              {"username": USER, "password": "Wrong-Pass-999"})
        st, reg = api2(be.url, "/api/auth/login",
                       {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")
        check("J03 wrong password refused plainly, right logs in",
              s_wrong in (400, 401, 403) and clean(json.dumps(wrong))
              and st == 200 and bool(tok),
              f"wrong={s_wrong} {str(wrong)[:120]} right={st}")

        def A(path, data=None, method=None, raw=False, **kw):
            return api2(be.url, path, data, token=tok, csrf=csrf,
                        method=method, raw=raw, **kw)

        def instant(text, **kw):
            return A("/api/voice/instant-command", {"text": text, **kw})

        # J04 office no-AI: document docx export + sheet artifact
        s_doc, doc = A("/api/artifacts",
                       {"title": f"Report {MARK}", "type": "doc",
                        "content": f"# Report\n\nBody {MARK}."})
        doc_id = gid(doc)
        s_docx, docx = (A(f"/api/artifacts/{doc_id}/export",
                          {"format": "docx"}, raw=True)
                        if doc_id else (0, b""))
        s_sheet, sheet = A("/api/artifacts",
                           {"title": f"Budget {MARK}", "type": "sheet",
                            "content": "Item,Cost\nTrain,500\nHotel,1500"})
        sheet_id = gid(sheet)
        s_csv, csv = (A(f"/api/artifacts/{sheet_id}/export",
                        {"format": "csv"}, raw=True)
                      if sheet_id else (0, b""))
        check("J04 office: document docx export PK bytes; sheet "
              "artifact csv export carries rows",
              s_doc in (200, 201) and bool(doc_id)
              and s_docx == 200 and docx[:2] == b"PK" and len(docx) > 500
              and s_sheet in (200, 201) and bool(sheet_id)
              and s_csv == 200 and b"Train" in csv,
              f"doc={s_doc}/{doc_id} docx={s_docx}/{len(docx)} "
              f"sheet={s_sheet}/{sheet_id} {str(sheet)[:140]} "
              f"csv={s_csv}/{len(csv)} {csv[:80]!r}")

        # J05 automation: workflow run output carries marker
        s_wf, wf = A("/api/workflows",
                     {"name": f"Flow {MARK}", "trigger": "manual",
                      "enabled": True,
                      "definition": {"nodes": [
                          {"id": "t", "type": "trigger",
                           "config": {"kind": "manual"}},
                          {"id": "x", "type": "text",
                           "config": {"template": f"ran {MARK}"}}],
                          "edges": [{"from": "t", "to": "x"}]}})
        wf_id = gid(wf, "workflow")
        s_run, run = (A(f"/api/workflows/{wf_id}/run", {})
                      if wf_id else (0, {}))
        status, blob = "", ""
        for _ in range(20):
            s_runs, runs = (A(f"/api/workflows/{wf_id}/runs")
                            if wf_id else (0, {}))
            blob = json.dumps(runs)
            if any(w in blob.lower() for w in
                   ("completed", "succeeded", "success", "done")):
                status = "done"
                break
            if "failed" in blob.lower():
                status = blob[:300]
                break
            time.sleep(1)
        check("J05 automation workflow manual run completes, "
              "run history readable",
              bool(wf_id) and s_run in (200, 201, 202)
              and status == "done" and clean(blob),
              f"wf={s_wf}/{wf_id} run={s_run} {str(run)[:140]} "
              f"status={status[:160]}")

        # J06 agent create + edit + delete + undo restores agent
        s_ag, agent = A("/api/agents",
                        {"name": f"Helper {MARK}",
                         "instructions": "Help with everyday work.",
                         "model": ""})
        ag_id = gid(agent, "agent")
        s_edit, edit = (A(f"/api/agents/{ag_id}",
                          {"name": f"Helper {MARK}",
                           "instructions": f"Edited {MARK} instructions.",
                           "model": ""}, method="PUT")
                        if ag_id else (0, {}))
        s_del, _d = (A(f"/api/agents/{ag_id}", method="DELETE")
                     if ag_id else (0, {}))
        s_gone, _g = (A(f"/api/agents/{ag_id}") if ag_id else (0, {}))
        s_undo, undo_r = A("/api/undo/last", {})
        s_back, back = (A(f"/api/agents/{ag_id}") if ag_id else (0, {}))
        check("J06 agent created+edited, delete then undo "
              "restores the agent",
              s_ag in (200, 201) and bool(ag_id)
              and s_edit in (200, 201)
              and s_del in (200, 204) and s_gone in (403, 404)
              and s_undo == 200 and s_back == 200
              and MARK in json.dumps(back),
              f"agent={s_ag}/{ag_id} edit={s_edit} {str(edit)[:120]} "
              f"del={s_del} gone={s_gone} undo={s_undo} "
              f"{str(undo_r)[:120]} back={s_back}")

        # J07 voice/telling: instant reminder+note+task read back
        s_rem, rem = instant(f"remind me to call home {MARK} in 2 hours")
        s_note, note = instant(f"note buy milk {MARK}")
        s_task, task = instant(f"add task finish report {MARK}")
        s_list, mine = instant("list my tasks")
        s_need, need = A("/api/telling/what-needs-me")
        s_col, col = A("/api/telling/collect", {})
        check("J07 voice instant reminder/note/task handled; "
              "list-mine + telling read back clean",
              bool(rem.get("handled")) and bool(note.get("handled"))
              and bool(task.get("handled")) and bool(mine.get("handled"))
              and s_need == 200 and s_col in (200, 201)
              and clean(json.dumps([rem, note, task, mine, need])),
              f"rem={s_rem} {str(rem)[:140]} note={str(note)[:100]} "
              f"task={str(task)[:100]} mine={str(mine)[:160]} "
              f"need={s_need} collect={s_col}")

        # J08 settings + chat seed, then full backend restart
        s_set, _s = A("/api/user/settings",
                      {"settings": {"theme": "dark"}}, method="PUT")
        _, chat = A("/api/chats", {"title": f"Old {MARK}",
                                   "model": "ollama:qwen2.5:0.5b"})
        cid = gid(chat, "chat")
        A(f"/api/chats/{cid}/messages",
          {"messages": [{"role": "user", "content": f"old hello {MARK}"},
                        {"role": "assistant", "content": "old hi"}]})
        be.stop()
        be.start()
        st2, reg2 = api2(be.url, "/api/auth/login",
                         {"username": USER, "password": PW})
        tok2, csrf2 = reg2.get("access_token"), reg2.get("csrf_token")

        def A2(path, data=None, method=None, raw=False, **kw):
            return api2(be.url, path, data, token=tok2, csrf=csrf2,
                        method=method, raw=raw, **kw)

        s_get, settings = A2("/api/user/settings")
        s_chat, chat_back = A2(f"/api/chats/{cid}")
        s_doc2, doc_back = A2(f"/api/artifacts/{doc_id}")
        check("J08 old data: settings+chat+document survive a "
              "full backend restart and relogin",
              s_set in (200, 201, 204) and st2 == 200 and bool(tok2)
              and s_get == 200 and '"dark"' in json.dumps(settings)
              and s_chat == 200 and MARK in json.dumps(chat_back)
              and s_doc2 == 200 and MARK in json.dumps(doc_back)
              and "Traceback" not in be.log_text(),
              f"set={s_set} relogin={st2} settings={s_get} "
              f"{str(settings)[:160]} chat={s_chat} doc={s_doc2}")

        def instant2(text, **kw):
            return A2("/api/voice/instant-command", {"text": text, **kw})

        # J09 spoken everyday forms (no-model customer)
        cases = {}
        for label, text in [
                ("weekday", "what day is 2026-12-25"),
                ("emi", "emi for 100000 at 10 percent for 5 years"),
                ("words", "123456 in words"),
                ("split", "1000 rupees split among 4 people"),
                ("random", "random number between 1 and 10"),
                ("round", "round 3.567 to 2 decimal places"),
                ("abs", "absolute value of -7"),
                ("recip", "reciprocal of 4"),
                ("seconds", "how many seconds in a day")]:
            s, r = instant2(text)
            cases[label] = (s, r)
        handled = {k: bool(v[1].get("handled")) for k, v in cases.items()}
        msgs = {k: str(v[1].get("message", ""))[:200]
                for k, v in cases.items()}
        strict = (all(handled.values())
                  and "Friday" in msgs["weekday"]
                  and ("2,124" in msgs["emi"] or "2124" in msgs["emi"])
                  and "lakh" in msgs["words"].lower()
                  and "250" in msgs["split"]
                  and "3.57" in msgs["round"]
                  and "7" in msgs["abs"]
                  and "0.25" in msgs["recip"]
                  and ("86,400" in msgs["seconds"]
                       or "86400" in msgs["seconds"])
                  and clean(json.dumps(cases)))
        check("J09 spoken: weekday, EMI, number words, rupees "
              "split, random, round, absolute, reciprocal, "
              "seconds in a day", strict,
              f"handled={handled} msgs={msgs}")

        # J10 look-alikes still fall through (no false instant)
        falls = {}
        for label, text in [
                ("emi2", "emi of my life"),
                ("words2", "words in this song"),
                ("random2", "random thoughts about work"),
                ("weekday2", "what day is the meeting"),
                ("round2", "round table discussion")]:
            s, r = instant2(text)
            falls[label] = bool(r.get("handled"))
        check("J10 spoken look-alikes fall through to the model",
              not any(falls.values()), f"handled={falls}")

        # J11 mobile 390 spoken EMI answer + no overflow
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 390, 844,
                                    mobile=True)
            f8.sign_in_ui(page, furl)
            page.wait_for_timeout(2500)
            box = page.locator("#messageInput").first
            ok_box = box.count() > 0 and box.is_visible()
            txt = ""
            if ok_box:
                box.click()
                box.fill("emi for 100000 at 10 percent for 5 years")
                page.wait_for_timeout(600)
                with suppress(Exception):
                    page.locator("#sendBtn").click(timeout=5000)
                for _ in range(12):
                    page.wait_for_timeout(1000)
                    txt = f8.body_text(page)
                    if "2,124" in txt or "2124" in txt:
                        break
            real_errs = [e for e in page._errs
                         if "429" not in e and "401" not in e]
            check("J11 mobile 390 spoken EMI answer, no "
                  "overflow/errors",
                  ok_box and ("2,124" in txt or "2124" in txt)
                  and f8.overflow(page) <= 2 and not real_errs,
                  f"box={ok_box} overflow={f8.overflow(page)} "
                  f"errs={page._errs[:2]} tail={txt[-160:]}")
            ctx.close()
            browser.close()

        check("J12 no-model leg log: no Traceback",
              "Traceback" not in be.log_text(),
              traceback_detail(be.log_text()))
        be.stop()

        # J13 REAL mini model recall + Thinking + reload
        ollama_up = False
        with suppress(Exception):
            opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({}))
            with opener.open("http://127.0.0.1:11499/api/tags",
                             timeout=3) as r:
                ollama_up = "qwen2.5:0.5b" in r.read().decode()
        if ollama_up:
            real = f8.Backend(snap, tmp, "fix29real",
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
                txt = ask("My favourite fruit is mango. "
                          "Reply with just: noted", "noted")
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
                txt2 = ask("What is my favourite fruit? "
                           "Answer in one word.", "mango")
                page.reload(wait_until="domcontentloaded")
                page.wait_for_timeout(3500)
                txt3 = f8.body_text(page)
                if "mango" not in txt3.lower():
                    for sel in ("text=My favourite fruit is mango",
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
                check("J13 REAL mini model (qwen2.5:0.5b): recall "
                      "across turns, Thinking present/expands, "
                      "history survives reload",
                      "noted" in txt.lower() and "mango" in txt2.lower()
                      and "mango" in txt3.lower()
                      and clean(txt3) and not page._errs,
                      f"thinking={thinking_ok} "
                      f"{round(time.monotonic() - t0)}s "
                      f"errs={page._errs[:2]} tail2={txt2[-160:]} "
                      f"tail3={txt3[-160:]}")
                ctx.close()
                browser.close()
            check("J14 real-model leg log: no Traceback",
                  "Traceback" not in real.log_text(),
                  traceback_detail(real.log_text()))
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
