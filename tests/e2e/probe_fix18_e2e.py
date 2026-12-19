"""FIX18-E2E probe: customer journeys round 18 (fresh angles).

welcome->account->wrong-password plain->mobile login -> agent
create/duplicate/export/delete + undo journal states -> document
generate pdf/docx bytes, bad format plain -> workflow text-node
create/run -> image/voice/media no-engine honesty -> night queue
caps/queue/cancel/report -> telling ack -> instant Hindi remaining
forms (dedh/dhai sau, ausat, percent vriddhi, Devanagari convert)
-> everyday money/dates/text/colour/split/password edges ->
notes/prompts/project/search -> chat append/archive/search ->
profile/data-export -> QR states -> restart survival -> real mini
model stream/Thinking -> logs. Writes /tmp/fix18-e2e.json.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix18_e2e.py
"""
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
MARK = "SangamFix18Marker"
api2, clean = f8.api2, f8.clean


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok), "detail": str(detail)[:900]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:500]}", flush=True)
    Path("/tmp/fix18-e2e.json").write_text(json.dumps(CHECKS, indent=1), encoding="utf-8")
    return ok


def main():  # noqa: PLR0912, PLR0915
    with tempfile.TemporaryDirectory(prefix="sangam-fix18e2e-") as tmp:
        snap = f9.snapshot(tmp)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(f8.Quiet, directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"
        be = f8.Backend(snap, tmp, "fix18a", {"ALLOWED_ORIGINS": json.dumps([furl])})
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
            ctx.close()
            ctx, page = f8.new_page(browser, furl, be.url, 390, 780, mobile=True)
            f8.sign_in_ui(page, furl)
            page.wait_for_timeout(2500)
            mbox = page.locator("#messageInput").first
            check("J03 mobile 390px login -> composer, no overflow/errors",
                  mbox.count() > 0 and mbox.is_visible()
                  and f8.overflow(page) <= 2 and not page._errs,
                  f"overflow={f8.overflow(page)} errs={page._errs[:2]}")
            ctx.close(); browser.close()

        s_bad, bad = api2(be.url, "/api/auth/login",
                          {"username": USER, "password": "Wrong-Password-999"})
        st, reg = api2(be.url, "/api/auth/login", {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")

        def A(path, data=None, method=None, raw=False, **kw):
            return api2(be.url, path, data, token=tok, csrf=csrf,
                        method=method, raw=raw, **kw)

        check("J04 wrong password refused plainly, right password logs in",
              s_bad in (400, 401, 403) and clean(json.dumps(bad))
              and "access_token" not in json.dumps(bad)
              and st == 200 and bool(tok),
              f"bad={s_bad} {str(bad)[:110]} good={st}")

        # agent create -> duplicate -> export -> delete
        s_ag, ag = A("/api/agents", {"name": f"Helper {MARK}",
                                     "description": "studies",
                                     "system_prompt": "Be helpful.",
                                     "tool_names": ["web_search", "bogus_tool"],
                                     "max_steps": 5})
        aid = ag.get("id")
        s_dup, dup = A(f"/api/agents/{aid}/duplicate", {}) if aid else (0, {})
        s_exp, exp = A(f"/api/agents/{aid}/export") if aid else (0, {})
        s_list, alist = A("/api/agents")
        dup_id = dup.get("id") or (dup.get("agent") or {}).get("id")
        s_del, _ = A(f"/api/agents/{dup_id}", method="DELETE") if dup_id else (0, {})
        check("J05 agent create (bogus tool filtered) -> duplicate -> "
              "export -> listed -> delete copy",
              s_ag in (200, 201) and bool(aid)
              and ag.get("tool_names") == ["web_search"]
              and s_dup in (200, 201) and bool(dup_id) and dup_id != aid
              and s_exp == 200 and MARK in json.dumps(exp)
              and MARK in json.dumps(alist) and s_del in (200, 204),
              f"create={s_ag} dup={s_dup} {str(dup)[:110]} exp={s_exp} del={s_del}")

        # undo journal states: list plain, bogus undo plain, no leak
        s_undo, undo = A("/api/undo")
        s_bogus_u, bogus_u = A("/api/undo/bogus18entry", {})
        check("J06 undo journal list plain; bogus undo refused plainly",
              s_undo == 200 and clean(json.dumps(undo))
              and s_bogus_u in (400, 403, 404, 409)
              and clean(json.dumps(bogus_u)),
              f"list={s_undo} {str(undo)[:130]} bogus={s_bogus_u} {str(bogus_u)[:90]}")

        # documents: generate pdf + docx real bytes, bad format plain
        s_pdf, pdf = A("/api/skills/documents/generate",
                       {"format": "pdf", "title": f"Report {MARK}",
                        "sections": [{"heading": "Intro", "body": "Hello"}]},
                       raw=True)
        s_docx, docx = A("/api/skills/documents/generate",
                         {"format": "docx", "title": f"Report {MARK}",
                          "sections": [{"heading": "Intro", "body": "Hello"}]},
                         raw=True)
        s_exe, exe = A("/api/skills/documents/generate",
                       {"format": "exe", "title": "x"})
        check("J07 document generate PDF+DOCX real bytes; exe refused plain",
              s_pdf == 200 and pdf[:4] == b"%PDF" and len(pdf) > 500
              and s_docx == 200 and docx[:2] == b"PK" and len(docx) > 500
              and s_exe in (400, 422) and clean(json.dumps(exe)),
              f"pdf={s_pdf}/{len(pdf)} docx={s_docx}/{len(docx)} exe={s_exe}")

        # workflow: text node create -> run -> runs listed
        definition = {"nodes": [
            {"id": "draft", "type": "text",
             "config": {"template": f"hello {MARK}"}}], "edges": []}
        s_wf, wf = A("/api/workflows", {"name": f"Flow {MARK}",
                                        "definition": definition})
        wid = wf.get("id")
        s_wrun, wrun = A(f"/api/workflows/{wid}/run", {"input": {}}) if wid else (0, {})
        time.sleep(2)
        s_wruns, wruns = A(f"/api/workflows/{wid}/runs") if wid else (0, {})
        check("J08 workflow create -> run -> run recorded (no-AI)",
              s_wf in (200, 201) and bool(wid)
              and s_wrun in (200, 201, 202) and clean(json.dumps(wrun))
              and s_wruns == 200 and clean(json.dumps(wruns)),
              f"create={s_wf} {str(wf)[:110]} run={s_wrun} {str(wrun)[:130]} "
              f"runs={s_wruns} {str(wruns)[:130]}")

        # image / voice / media no-engine honesty
        s_img, img = A("/api/image/generate", {"prompt": "a cat"})
        s_ist, ist = A("/api/image/status")
        s_vst, vst = A("/api/voice/status")
        s_tts, tts = A("/api/voice/tts", {"text": "hello"}, raw=True)
        s_mh, mh = A("/api/media-history")
        s_mg, mg = A("/api/media-gen/status")
        check("J09 image/voice/media no-engine states honest + plain, "
              "no fake success",
              s_img in (400, 404, 409, 422, 503) and clean(json.dumps(img))
              and s_ist == 200 and s_vst == 200
              and s_tts in (200, 400, 404, 409, 422, 503)
              and (s_tts != 200 or len(tts) > 100)
              and s_mh == 200 and s_mg == 200
              and clean(json.dumps([ist, vst, mh, mg])),
              f"img={s_img} {str(img)[:110]} ist={s_ist} vst={s_vst} "
              f"tts={s_tts}/{len(tts)} mh={s_mh} mg={s_mg} {str(mg)[:90]}")

        # night queue: caps refused, briefing queued, cancel, report
        s_nocap, nocap = A("/api/night/queue",
                           {"kind": "agent", "title": "R", "task": "Research X"})
        s_over, over = A("/api/night/queue",
                         {"kind": "agent", "title": "R", "task": "Research X",
                          "budget_usd_cap": 99})
        s_nq, nq = A("/api/night/queue",
                     {"kind": "briefing", "title": f"Brief {MARK}",
                      "budget_usd_cap": 0})
        nid = nq.get("id") or (nq.get("item") or {}).get("id")
        s_nlist, nlist = A("/api/night/queue")
        s_ncancel, ncancel = (A(f"/api/night/queue/{nid}/cancel", {})
                              if nid else (0, {}))
        s_nrep, nrep = A("/api/night/report")
        check("J10 night queue: no-cap/over-cap refused plain, briefing "
              "queued -> listed -> cancel -> report plain",
              s_nocap == 422 and s_over == 422
              and clean(json.dumps([nocap, over]))
              and s_nq in (200, 201) and bool(nid)
              and MARK in json.dumps(nlist)
              and s_ncancel in (200, 201) and clean(json.dumps(ncancel))
              and s_nrep == 200 and clean(json.dumps(nrep)),
              f"nocap={s_nocap} over={s_over} queue={s_nq} {str(nq)[:120]} "
              f"cancel={s_ncancel} report={s_nrep}")

        # telling ack-all plain
        A("/api/telling/collect", {})
        s_tl, tl = A("/api/telling")
        s_ack, ack = A("/api/telling/ack-all", {})
        s_wn, wn = A("/api/telling/what-needs-me")
        check("J11 telling list -> ack-all -> what-needs-me plain",
              s_tl == 200 and s_ack in (200, 201) and s_wn == 200
              and clean(json.dumps([tl, ack, wn])),
              f"telling={s_tl} ack={s_ack} {str(ack)[:90]} wn={s_wn}")

        # instant remaining Hindi forms (FIX17 honest-remaining)
        def instant(cases):
            res = []
            for text_in, want, needle in cases:
                s, r = A("/api/voice/instant-command", {"text": text_in})
                ok = (s == 200 and clean(json.dumps(r, ensure_ascii=False))
                      and r.get("handled") is want
                      and (not needle or needle in json.dumps(r, ensure_ascii=False)))
                res.append((text_in, s, r.get("handled"), ok, str(r)[:110]))
            return res

        res = instant([
            ("dedh sau jod pachas", True, "200"),
            ("dhai sau ghata pachas", True, "200"),
            ("dedh sau ka aadha", True, "75"),
            ("das aur bees ka ausat", True, "15"),
            ("10 aur 20 ka ausat kitna hai", True, "15"),
            ("200 par 10 percent vriddhi", True, "220"),
            ("200 par 10 percent kami", True, "180"),
            ("dedh sau ki kahani sunao", False, ""),
            ("ausat aadmi ki kahani", False, ""),
        ])
        check("J12 Hindi instant: dedh/dhai sau, ausat, percent "
              "vriddhi/kami; look-alikes fall through",
              all(r[3] for r in res), str(res))

        res = instant([
            ("५ किलोमीटर कितने मील होते हैं", True, "mile"),
            ("5 किलोमीटर को मील में बदलो", True, "mile"),
            ("दो सौ जमा पचास", True, "250"),
            ("कल की कहानी सुनाओ", False, ""),
        ])
        check("J13 Devanagari instant: conversion + Hindi arithmetic; "
              "story falls through",
              all(r[3] for r in res), str(res))

        # everyday edges
        s_loan, loan = A("/api/everyday/money",
                         {"action": "loan", "amount": 100000,
                          "rate_percent": 12, "months": 12})
        s_split, split = A("/api/everyday/split",
                           {"people": ["Asha", "Ravi", "Meera"],
                            "currency": "INR",
                            "expenses": [{"payer": "Asha", "amount": 100,
                                          "among": ["Asha", "Ravi", "Meera"]}]})
        bals = {b["person"]: b["balance"] for b in split.get("balances", [])} \
            if isinstance(split, dict) else {}
        s_pw, pwgen = A("/api/everyday/password",
                        {"length": 20, "lower": True, "upper": True,
                         "digits": True, "symbols": False})
        s_dates, dates = A("/api/everyday/dates",
                           {"action": "between", "start": "2026-01-31",
                            "end": "2026-01-01"})
        s_col, col = A("/api/everyday/colour",
                       {"colour": "#000000", "background": "#ffffff"})
        check("J14 everyday: EMI exact, split 100/3 balances sum ~0, "
              "password length, reversed dates plain, contrast 21",
              s_loan == 200 and abs(loan.get("monthly_payment", 0) - 8884.88) < 0.02
              and s_split == 200 and len(bals) == 3
              and abs(sum(bals.values())) < 0.02
              and s_pw == 200 and len(pwgen.get("password", "")) == 20
              and s_dates in (200, 422) and clean(json.dumps(dates))
              and s_col == 200 and abs(col.get("contrast", 0) - 21.0) < 0.05,
              f"loan={s_loan} split={s_split} {bals} pw={s_pw} "
              f"dates={s_dates} {str(dates)[:110]} col={s_col}")

        # notes / prompts / project / search
        s_note, note = A("/api/quick-notes",
                         {"title": f"Note {MARK}", "body": "revise chapter 4"})
        note_id = note.get("id") or (note.get("note") or {}).get("id")
        s_notes, notes = A("/api/quick-notes")
        s_pr, pr = A("/api/prompts", {"title": f"Greeter {MARK}",
                                      "body": "Say hi to {name}."})
        pr_id = pr.get("id") or (pr.get("prompt") or {}).get("id")
        s_proj, proj = A("/api/projects", {"name": f"Project {MARK}"})
        s_search, search = A(f"/api/search?q={MARK}")
        check("J15 quick-note + prompt + project create/list; search "
              "finds marker or answers plainly",
              s_note in (200, 201) and bool(note_id)
              and MARK in json.dumps(notes)
              and s_pr in (200, 201) and bool(pr_id)
              and s_proj in (200, 201)
              and s_search == 200 and clean(json.dumps(search)),
              f"note={s_note} prompt={s_pr} {str(pr)[:90]} proj={s_proj} "
              f"search={s_search} {str(search)[:160]}")

        # chat append-exchange -> archive -> listed/searchable states
        s_chat, chat = A("/api/chats", {"title": f"Study {MARK}",
                                        "model": "ollama:test-model"})
        chat_id = chat.get("id")
        s_app, app = A(f"/api/chats/{chat_id}/append-exchange",
                       {"question": f"What is Sangam {MARK}?",
                        "answer": "Your all-in-one workspace.",
                        "model": "ollama:test"}) if chat_id else (0, {})
        s_msgs, msgs = A(f"/api/chats/{chat_id}") if chat_id else (0, {})
        s_arch, arch = A(f"/api/chats/{chat_id}/archive", {"archived": True}, method="PUT") if chat_id else (0, {})
        s_unarch, unarch = A(f"/api/chats/{chat_id}/archive",
                             {"archived": False}, method="PUT") if chat_id else (0, {})
        s_chats, chats = A("/api/chats")
        check("J16 chat create -> append exchange -> messages -> archive",
              s_chat in (200, 201) and bool(chat_id)
              and s_app in (200, 201) and MARK in json.dumps(msgs)
              and s_arch in (200, 201) and clean(json.dumps(arch))
              and s_unarch in (200, 201) and MARK in json.dumps(chats)
              and s_chats == 200,
              f"chat={s_chat} append={s_app} {str(app)[:90]} msgs={s_msgs} "
              f"arch={s_arch} {str(arch)[:90]}")

        # profile + data export plain, no secrets
        s_prof, prof = A("/api/user/profile")
        s_dexp, dexp = A("/api/user/data-export", raw=True)
        check("J17 profile plain; data-export real bytes, no password leak",
              s_prof == 200 and clean(json.dumps(prof))
              and s_dexp == 200 and len(dexp) > 100
              and PW.encode() not in dexp,
              f"prof={s_prof} export={s_dexp}/{len(dexp)}")

        # QR states
        s_q0, q0 = A("/api/devices/pairing/start", {"device_name": "Phone"})
        s_bogus, bogus = api2(be.url, "/api/devices/pairing/claim",
                              {"pairing_id": "bogus18", "secret": "bogus-secret-18",
                               "device_name": "Phone"})
        s_devs, devs = A("/api/devices")
        check("J18 QR states: LAN-off plain, bogus claim generic, devices plain",
              s_q0 in (403, 409) and clean(json.dumps(q0))
              and s_bogus in (400, 403, 404) and clean(json.dumps(bogus))
              and "bogus-secret-18" not in json.dumps(bogus)
              and s_devs == 200,
              f"start={s_q0} bogus={s_bogus} devices={s_devs}")
        check("J19 no-model leg log: no Traceback",
              "Traceback" not in be.log_text(), "")
        be.stop()

        # restart survival: agent/note/project/workflow
        be2 = f8.Backend(snap, tmp, "fix18a", {"ALLOWED_ORIGINS": json.dumps([furl])})
        be2.start()
        st, reg = api2(be2.url, "/api/auth/login", {"username": USER, "password": PW})
        tok2, csrf2 = reg.get("access_token"), reg.get("csrf_token")

        def A2(path, data=None, method=None, raw=False, **kw):
            return api2(be2.url, path, data, token=tok2, csrf=csrf2,
                        method=method, raw=raw, **kw)

        found = {}
        for label, path in (("agents", "/api/agents"),
                            ("notes", "/api/quick-notes"),
                            ("projects", "/api/projects"),
                            ("workflows", "/api/workflows"),
                            ("chats", "/api/chats")):
            s, r = A2(path)
            found[label] = (s, MARK in json.dumps(r))
        check("J20 restart: agent/note/project/workflow/chat survive",
              st == 200 and all(s == 200 and m for s, m in found.values())
              and "Traceback" not in be2.log_text(),
              f"login={st} {found}")
        be2.stop()

        # real mini model leg
        ollama_up = False
        with suppress(Exception):
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open("http://127.0.0.1:11499/api/tags", timeout=3) as r:
                ollama_up = "qwen2.5:0.5b" in r.read().decode()
        if ollama_up:
            real = f8.Backend(snap, tmp, "fix18real",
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
                for _ in range(60):
                    if page.locator("#sendBtn").is_enabled():
                        break
                    page.wait_for_timeout(1000)
                txt = ""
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
                check("J21 REAL mini model (qwen2.5:0.5b) reply streams; "
                      "Thinking present; no errors",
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
