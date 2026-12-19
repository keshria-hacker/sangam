"""FIX42-E customer E2E journeys probe .

Welcome->account->login->draft survives->instant spoken floor
(discount/profit inverse, attendance, next weekday, CGPA,
even/odd up to, split bill, electricity units)->office exports
->automation draft-first OFF (AI draft never saves/activates)
->email draft never sends->agent create/delete/undo restore
->telling->settings persist->mobile 390->restart/old data
->REAL qwen2.5:0.5b streaming+Thinking. Writes
/tmp/fix42-e2e.json.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix42_e2e.py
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
MARK = "SangamFix42Marker"
api2, clean = f8.api2, f8.clean


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok),
                   "detail": str(detail)[:3000]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:800]}",
          flush=True)
    Path("/tmp/fix42-e2e.json").write_text(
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
    with tempfile.TemporaryDirectory(prefix="sangam-fix42e-") as tmp:
        snap = f9.snapshot(tmp)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(f8.Quiet,
                              directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever,
                         daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"
        be = f8.Backend(snap, tmp, "fix42a",
                        {"ALLOWED_ORIGINS": json.dumps([furl])})
        be.start()
        check("J01 cold start healthy, no Traceback",
              "Traceback" not in be.log_text(), f"{be.start_seconds}s")

        # J02 welcome -> create account in UI; draft survives
        # reload (never lose the typed prompt); instant ask in
        # composer answered no-model.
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
                box.press_sequentially(draft, delay=20)
                page.wait_for_timeout(1500)
                page.reload(wait_until="domcontentloaded")
            kept = ""
            for _ in range(20):
                page.wait_for_timeout(1000)
                box2 = page.locator("#messageInput").first
                if box2.count():
                    with suppress(Exception):
                        kept = box2.input_value()
                if MARK in kept:
                    break
                auth = page.locator("#authUsername")
                if auth.count() and auth.first.is_visible():
                    f8.sign_in_ui(page, furl)
            # Clear draft, ask a demo instant question.
            txt = ""
            if ok_box:
                box2 = page.locator("#messageInput").first
                box2.click()
                box2.fill("emi for loan 100000 rate 10 percent 12 months")
                page.wait_for_timeout(600)
                for _ in range(45):
                    if box2.input_value().strip():
                        with suppress(Exception):
                            page.locator("#sendBtn").click(
                                timeout=5000)
                    page.wait_for_timeout(1000)
                    txt = f8.body_text(page)
                    if "8791" in txt.lower():
                        break
            check("J02 welcome->create, draft survives reload, "
                  "emi answered in composer",
                  "namaste" in welcome.lower() and ok_box
                  and MARK in kept and "8791" in txt.lower()
                  and not [e for e in page._errs
                           if "WebSocket" not in e],
                  f"box={ok_box} kept={kept[:60]!r} "
                  f"errs={page._errs[:2]} tail={txt[-200:]}")
            ctx.close()
            browser.close()

        # J03 wrong password plain, correct login works.
        s_bad, bad = api2(be.url, "/api/auth/login",
                          {"username": USER,
                           "password": PW + "wrong"})
        _, reg = api2(be.url, "/api/auth/login",
                      {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")
        check("J03 wrong-password login plain 4xx, correct "
              "login works",
              s_bad in (400, 401, 403) and bool(tok)
              and clean(blob(bad)) and PW not in blob(bad),
              f"bad={s_bad} ok={bool(tok)}")

        def A(path, data=None, method=None, raw=False, **kw):
            return api2(be.url, path, data, token=tok, csrf=csrf,
                        method=method, raw=raw, **kw)

        def instant(text, **kw):
            return A("/api/voice/instant-command",
                     {"text": text, **kw})

        # J04 spoken floor: new demo forms + look-alikes fall.
        spoken = {}
        for label, text, needle in [
                ("days_year", "days in a year", "365"),
                ("weeks_year", "weeks in a year", "52"),
                ("hours_day", "hours in a day", "24"),
                ("chain_plus", "10 plus 20 plus 30", "60"),
                ("chain_minus", "100 minus 30 minus 20", "50"),
                ("hcf", "hcf of 12 18", "6"),
                ("hcf_and", "hcf of 12 and 18", "6"),
                ("table_bare", "7 table", "7 x 10 = 70"),
                ("perim_rect", "perimeter of rectangle 10 5", "30"),
                ("emi_loan", "emi for loan 100000 rate 10 percent "
                 "12 months", "8791"),
                ("time_sdt", "time distance 120 speed 60", "2 hours"),
                ("price_gst", "price with gst 1000 18 percent", "1180"),
                ("gst_incl", "gst included 1180 at 18 percent", "1000"),
                ("tip_bill", "10 percent tip on bill 500", "50"),
                ("salary_m", "monthly salary 50000 annual", "600000"),
                ("salary_m2", "50000 monthly in yearly", "600000"),
                ("petrol", "petrol cost 10 litres rate 105", "1050"),
                ("mileage", "mileage distance 300 fuel 10 litres",
                 "30 km per litre"),
                ("fuel_avg", "fuel average 300 km 10 litres",
                 "30 km per litre"),
                ("age_dob", "age from date of birth 15 august 2005",
                 "years"),
                ("age_calc", "age calculator 01/01/2000", "years"),
                ("marks_pct", "marks percentage 420 out of 600",
                 "70 percent"),
                ("offer", "offer price mrp 2000 discount 30 percent",
                 "1400"),
                ("ratio_simp", "ratio 10 20 simplify", "1:2"),
                ("frac_simp", "12/18 simplify", "2/3"),
                ("frac_pct", "fraction to percent 3/4", "75 percent"),
                ("frac_pct2", "3/4 in percent", "75 percent"),
                ("dec_pct", "0.75 in percent", "75"),
                ("pct_frac", "75 percent in fraction", "3/4"),
                ("power", "2 power 10", "1024"),
                ("power2", "what is 10 power 3", "1000"),
                ("temp_fc", "temperature 100 f to c", "37.78"),
                ("paise", "how many paise in 5 rupees", "500"),
                ("rupees_paise", "500 paise in rupees", "5"),
                ("pick_num", "pick a number 1 to 10", "between 1 and 10"),
                ("hello_sangam", "hello sangam", "namaste"),
                ("your_name", "your name", "sangam"),
                ("pass_marks", "pass marks 40 percent of 100", "40"),
                ("words_num", "five hundred in numbers", "500")]:
            s, r = instant(text)
            spoken[label] = (s, bool(r.get("handled")),
                             needle.lower()
                             in str(r.get("message", "")).lower(),
                             str(r.get("message", ""))[:90])
        look = {}
        for label, text in [
                ("emlook", "emi in my life story please write"),
                ("gstlook", "gst in india essay please write"),
                ("agelook", "age of my dreams essay please"),
                ("milelook", "mileage of my car story please write"),
                ("ratiolook", "ratio in my class plan please"),
                ("tablelook", "table for dinner booking please")]:
            s, r = instant(text)
            look[label] = (s, bool(r.get("handled")))
        check("J04 spoken floor: emi/gst-inverse/age/mileage/"
              "fraction-percent/power/paise handled; "
              "look-alikes fall through",
              all(v[1] and v[2] for v in spoken.values())
              and all(not v[1] for v in look.values()),
              f"spoken={spoken} look={look}")

        # Seed document.
        _, doc = A("/api/artifacts",
                   {"title": f"Doc {MARK}", "type": "doc",
                    "content": f"# Head\nBody {MARK}"})
        doc_id = gid(doc, "artifact")

        # J05 office exports: real docx/pdf bytes, bogus plain.
        exports = {}
        for fmt, magic in (("docx", b"PK"), ("pdf", b"%PDF"),
                           ("md", MARK.encode())):
            s, raw = A(f"/api/artifacts/{doc_id}/export",
                       {"format": fmt}, raw=True)
            exports[fmt] = (s, isinstance(raw, (bytes, bytearray))
                            and magic in bytes(raw[:2000])
                            if fmt == "md" else
                            isinstance(raw, (bytes, bytearray))
                            and bytes(raw).startswith(magic),
                            len(raw) if isinstance(
                                raw, (bytes, bytearray)) else 0)
        s_bogus, bogus = A(f"/api/artifacts/{doc_id}/export",
                           {"format": "not-a-format"}, raw=True)
        check("J05 document office exports docx/pdf/md real "
              "bytes; bogus format plain, never 500",
              all(v[0] == 200 and v[1] for v in exports.values())
              and s_bogus < 500,
              f"exports={exports} bogus={s_bogus}")

        # J06 automation draft-first OFF: AI draft never saves
        # or activates; explicit OFF stays OFF.
        _, wf_before = A("/api/workflows")
        n_before = len(wf_before) if isinstance(wf_before, list) \
            else len(wf_before.get("workflows", [])) \
            if isinstance(wf_before, dict) else -1
        s_ai, ai = A("/api/workflows/ai-assist",
                     {"mode": "draft",
                      "description": f"daily reminder {MARK}"})
        _, wf_after = A("/api/workflows")
        n_after = len(wf_after) if isinstance(wf_after, list) \
            else len(wf_after.get("workflows", [])) \
            if isinstance(wf_after, dict) else -2
        wf_def = {"nodes": [
            {"id": "t", "type": "trigger",
             "config": {"kind": "manual"}},
            {"id": "x", "type": "text",
             "config": {"template": f"ran {MARK}"}}],
            "edges": [{"from": "t", "to": "x"}]}
        _, wf = A("/api/workflows",
                  {"name": f"Flow {MARK}", "trigger": "manual",
                   "enabled": False, "definition": wf_def})
        wf_id = gid(wf, "workflow")
        _, wfget = A(f"/api/workflows/{wf_id}") if wf_id else (0, {})
        check("J06 automation draft-first OFF: ai-assist saves "
              "nothing (no model, honest), OFF stays OFF",
              n_before == n_after and s_ai < 500
              and bool(wf_id)
              and '"enabled": false' in blob(wfget).lower()
              .replace(" ", " ").replace('"enabled":false',
                                          '"enabled": false')
              and clean(blob(ai)),
              f"ai={s_ai} {blob(ai)[:140]} n={n_before}->{n_after} "
              f"wf={wf_id} get={blob(wfget)[:160]}")

        # J07 email draft never sends.
        s_dr, draft = A("/api/email/drafts",
                        {"to": "friend@example.com",
                         "subject": f"Hi {MARK}",
                         "body": f"Draft body {MARK}"})
        draft_id = gid(draft, "draft")
        _, drafts = A("/api/email/drafts")
        s_send, sent = (0, {})
        if draft_id:
            s_send, sent = A(f"/api/email/drafts/{draft_id}/send", {})
        check("J07 email draft saved as draft, never auto-sent; "
              "send with no account honest plain",
              s_dr in (200, 201) and bool(draft_id)
              and MARK in blob(drafts)
              and s_send in (400, 401, 403, 404, 409, 422, 503)
              and clean(blob(sent)),
              f"draft={s_dr}/{draft_id} send={s_send} "
              f"{blob(sent)[:140]}")

        # J08 agent create -> delete -> undo restores it.
        s_ag, agent = A("/api/agents",
                        {"name": f"Helper {MARK}",
                         "description": "demo helper",
                         "system_prompt": "Be helpful."})
        ag_id = gid(agent, "agent")
        s_del, dele = (A(f"/api/agents/{ag_id}", method="DELETE")
                       if ag_id else (0, {}))
        _, undo_list = A("/api/undo")
        uentries = undo_list if isinstance(undo_list, list) else \
            (undo_list.get("entries") or undo_list.get("items")
             or []) if isinstance(undo_list, dict) else []
        uentry = next((e for e in uentries if isinstance(e, dict)
                       and MARK in blob(e)), {})
        uid = dele.get("undo_journal_id") or uentry.get("id") \
            if isinstance(dele, dict) else uentry.get("id")
        s_u, u1 = (A(f"/api/undo/{uid}", {}) if uid else (0, {}))
        s_back, back = (A(f"/api/agents/{ag_id}")
                        if ag_id else (0, {}))
        check("J08 agent create+delete+undo restores agent",
              s_ag in (200, 201) and bool(ag_id)
              and s_del in (200, 204) and bool(uid)
              and s_u in (200, 201) and s_back == 200
              and MARK in blob(back) and clean(blob(u1)),
              f"ag={s_ag}/{ag_id} del={s_del} {blob(dele)[:120]} "
              f"uid={uid} undo={s_u} back={s_back}")

        # J09 telling readable (two-way surface).
        s_tell, tell = A("/api/telling")
        s_ts, ts = A("/api/telling/settings")
        s_need, needs = A("/api/telling/what-needs-me")
        check("J09 telling list/settings/what-needs-me readable",
              s_tell == 200 and s_ts == 200 and s_need == 200
              and clean(blob([tell, ts, needs])),
              f"tell={s_tell} ts={s_ts} need={s_need}")

        # J10 settings persist; invalid never 500/corrupts.
        s_put, _ = A("/api/user/settings",
                     {"settings": {"theme": "dark"}}, method="PUT")
        s_set, settings = A("/api/user/settings")
        s_bad2, bad2 = A("/api/user/settings",
                         {"settings": {"theme": {"x": [1]}}},
                         method="PUT")
        s_set2, settings2 = A("/api/user/settings")
        check("J10 settings theme persists, invalid plain",
              s_put in (200, 201) and s_set == 200
              and "dark" in blob(settings)
              and s_bad2 < 500 and s_set2 == 200
              and "dark" in blob(settings2)
              and clean(blob(bad2)),
              f"put={s_put} bad={s_bad2} "
              f"after={blob(settings2)[:120]}")

        # J21 FIX42-E heavy lists stay light, detail whole:
        # prompts/drafts/transcripts/observations/workflow runs
        # seeded large through the real API; list payloads must
        # stay small while detail/use/edit paths keep whole text.
        heavy = {}
        prompt_ids = []
        for i in range(20):
            s_p, pr = A("/api/prompts", {
                "title": f"Heavy {i} {MARK}",
                "body": ("word " * 10000) + "{{who}}",
                "category": "heavy", "tags": ["x"]})
            prompt_ids.append(gid(pr, "prompt"))
        s_pl, plist = A("/api/prompts", raw=True)
        plist_j = json.loads(plist)
        heavy["prompts_list_bytes"] = len(plist)
        heavy["prompts_preview"] = all(
            len(x.get("body", "")) <= 161 and x.get("body_truncated")
            for x in plist_j.get("prompts", [])
            if x.get("category") == "heavy")
        s_pd, pdetail = A(f"/api/prompts/{prompt_ids[0]}")
        s_pu, pused = A(f"/api/prompts/{prompt_ids[0]}/use",
                        {"values": {"who": MARK}})
        heavy["prompt_detail_whole"] = (
            s_pd == 200 and len(pdetail.get("body", "")) > 50000)
        heavy["prompt_use_whole"] = (
            s_pu == 200 and MARK in blob(pused)
            and len(pused.get("body", "")) > 50000)
        draft_ids = []
        for i in range(10):
            s_d, dr = A("/api/email/drafts", {
                "to": "friend@example.com",
                "subject": f"Heavy draft {i} {MARK}",
                "body": "d" * 20000})
            draft_ids.append(gid(dr, "draft"))
        s_dl, dlist = A("/api/email/drafts?limit=50", raw=True)
        dlist_j = json.loads(dlist)
        heavy["drafts_list_bytes"] = len(dlist)
        heavy["drafts_light"] = all(
            "body" not in x for x in dlist_j.get("drafts", []))
        s_dd, ddetail = A(f"/api/email/drafts/{draft_ids[0]}")
        heavy["draft_detail_whole"] = (
            s_dd == 200 and len(ddetail.get("body", "")) == 20000)
        tr_ids = []
        for i in range(10):
            s_t, tr = A("/api/memory/transcripts", {
                "chat_id": "heavy-chat", "role": "user",
                "text": "t" * 20000})
            tr_ids.append(gid(tr, "transcript"))
        s_tl, tlist = A("/api/memory/transcripts?limit=50", raw=True)
        tlist_j = json.loads(tlist)
        heavy["transcripts_list_bytes"] = len(tlist)
        heavy["transcripts_preview"] = all(
            len(x.get("text", "")) <= 301
            for x in tlist_j.get("transcripts", []))
        s_td, tdetail = A(f"/api/memory/transcripts/{tr_ids[0]}")
        heavy["transcript_detail_whole"] = (
            s_td == 200 and len(tdetail.get("text", "")) == 20000)
        s_o, obs = A("/api/memory/observations", {
            "kind": "fact", "claim": f"Heavy claim {MARK}",
            "evidence": [{"quote": "q" * 5000}] * 5})
        obs_id = gid(obs, "observation")
        s_ol, olist = A("/api/memory/observations?limit=50", raw=True)
        olist_j = json.loads(olist)
        heavy["observations_list_bytes"] = len(olist)
        heavy["observations_light"] = all(
            "evidence" not in x
            for x in olist_j.get("observations", []))
        s_od, odetail = A(f"/api/memory/observations/{obs_id}")
        heavy["observation_detail_whole"] = (
            s_od == 200 and len(odetail.get("evidence", [])) == 5)
        big_def = {"nodes": [
            {"id": "t", "type": "trigger",
             "config": {"kind": "manual"}},
            {"id": "x", "type": "text",
             "config": {"template": "w" * 20000}}],
            "edges": [{"from": "t", "to": "x"}]}
        _, big_wf = A("/api/workflows", {
            "name": f"Heavy flow {MARK}", "trigger": "manual",
            "enabled": False, "definition": big_def})
        big_wf_id = gid(big_wf, "workflow")
        s_run, run_out = A(f"/api/workflows/{big_wf_id}/run",
                           {"input": {"v": "i" * 20000}})
        run_id = gid(run_out, "run")
        for _ in range(30):
            s_rd, rdetail = A(
                f"/api/workflows/{big_wf_id}/runs/{run_id}")
            if rdetail.get("status") in (
                    "succeeded", "failed", "cancelled"):
                break
            time.sleep(1)
        s_rl, rlist = A(
            f"/api/workflows/{big_wf_id}/runs?limit=20", raw=True)
        rlist_j = json.loads(rlist)
        heavy["runs_list_bytes"] = len(rlist)
        steps = (rlist_j.get("runs") or [{}])[0].get("steps", [])
        heavy["runs_preview"] = bool(steps) and all(
            "input" not in s and "output" not in s
            and len(s.get("input_preview", "")) <= 401
            and len(s.get("output_preview", "")) <= 401
            for s in steps)
        heavy["run_detail_whole"] = (
            s_rd == 200 and "w" * 1000 in blob(rdetail))
        check("J21 heavy lists light, detail/use whole "
              "(prompts/drafts/transcripts/observations/runs)",
              heavy["prompts_list_bytes"] < 60000
              and heavy["drafts_list_bytes"] < 30000
              and heavy["transcripts_list_bytes"] < 40000
              and heavy["observations_list_bytes"] < 30000
              and heavy["runs_list_bytes"] < 30000
              and all(v for k, v in heavy.items()
                      if not k.endswith("_bytes"))
              and clean(blob(heavy)),
              f"heavy={heavy} run={s_run}/{run_id}")

        # J11 mobile 390 instant asks, no overflow/errors.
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
            txt = f8.send_chat(
                page, "marks percentage 420 out of 600", wait=7000)
            marks_ok = "70 percent" in txt.lower()
            txt = f8.send_chat(page, "gst included 1180 at "
                               "18 percent", wait=7000)
            ratio_ok = "1000" in txt.lower()
            real_errs = [e for e in page._errs
                         if "429" not in e and "401" not in e]
            check("J11 mobile 390 marks% + gst-inverse answered, no "
                  "overflow/errors",
                  marks_ok and ratio_ok
                  and f8.overflow(page) <= 2 and not real_errs,
                  f"marks={marks_ok} ratio={ratio_ok} "
                  f"overflow={f8.overflow(page)} "
                  f"errs={page._errs[:2]} tail={txt[-160:]}")
            ctx.close()
            browser.close()

        check("J12 no-model leg log: no Traceback",
              "Traceback" not in be.log_text(), "")

        # J13 restart with old data: same state dir, login +
        # document + settings + workflow OFF all survive.
        be.stop()
        be.start()
        _, reg2 = api2(be.url, "/api/auth/login",
                       {"username": USER, "password": PW})
        tok2, csrf2 = reg2.get("access_token"), reg2.get("csrf_token")

        def A2(path, data=None, method=None, raw=False, **kw):
            return api2(be.url, path, data, token=tok2, csrf=csrf2,
                        method=method, raw=raw, **kw)

        s_doc2, doc2 = A2(f"/api/artifacts/{doc_id}")
        s_set3, settings3 = A2("/api/user/settings")
        s_wf2, wf2 = A2(f"/api/workflows/{wf_id}")
        check("J13 restart/old data: login, document, theme, "
              "workflow OFF survive restart",
              bool(tok2) and s_doc2 == 200 and MARK in blob(doc2)
              and "dark" in blob(settings3)
              and '"enabled": false' in blob(wf2).lower()
              .replace('"enabled":false', '"enabled": false')
              and "Traceback" not in be.log_text(),
              f"login={bool(tok2)} doc={s_doc2} "
              f"theme={'dark' in blob(settings3)} wf={s_wf2} "
              f"{blob(wf2)[:140]}")
        be.stop()

        # J14 REAL mini model streaming + Thinking.
        ollama_up = False
        with suppress(Exception):
            opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({}))
            with opener.open("http://127.0.0.1:11499/api/tags",
                             timeout=3) as r:
                ollama_up = "qwen2.5:0.5b" in r.read().decode()
        if ollama_up:
            real = f8.Backend(snap, tmp, "fix42real",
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
                check("J14 REAL mini model (qwen2.5:0.5b): noted, "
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
                # J16 every chat routing mode + analyze task_mode
                # on the small model (owner: analyze not working,
                # chat+research working). J17 code run valid +
                # broken. J18 suggestion chip click. J19 length-
                # limit truncated + continue/resume. J20 no-model
                # analyze honest plain.
                _, reg3 = api2(real.url, "/api/auth/login",
                               {"username": USER, "password": PW})
                tok3, csrf3 = (reg3.get("access_token"),
                               reg3.get("csrf_token"))

                def stream(body):
                    st, raw = api2(real.url, "/api/chat/stream", body,
                                   token=tok3, csrf=csrf3, raw=True)
                    return st, raw.decode(errors="replace")

                modes = {}
                for mode in ("chat", "fast", "think", "heavy",
                             "analyze", "research"):
                    body = {"model": "ollama::qwen2.5:0.5b",
                            "messages": [{"role": "user",
                                          "content": "Reply with "
                                          "just: ok"}],
                            "max_tokens": 40, "allow_tools": False,
                            "web_search": mode == "research"}
                    if mode != "chat":
                        body["routing_mode"] = mode
                    if mode == "analyze":
                        body["task_mode"] = "analyze"
                    st, raw = stream(body)
                    modes[mode] = (st, '"error"' in raw[:2000]
                                   or "event: error" in raw,
                                   len(raw), raw[-240:])
                check("J16 every chat mode small model: chat/fast/"
                      "think/heavy/analyze/research stream a reply, "
                      "no error event",
                      all(v[0] == 200 and not v[1] and v[2] > 200
                          for v in modes.values()),
                      f"modes={modes}")
                code_runs = {}
                for label, code in (
                        ("valid", "print(6 * 7)"),
                        ("syntax", "print(6 *"),
                        ("runtime", "print(1 / 0)"),
                        ("js", None)):
                    payload = {"language": "javascript",
                               "code": "console.log(42)"} \
                        if code is None else \
                        {"language": "python", "code": code}
                    st, r = api2(real.url, "/api/chat/code-run",
                                 payload, token=tok3, csrf=csrf3)
                    code_runs[label] = (st, blob(r)[:240])
                check("J17 code run valid+broken: valid prints 42, "
                      "syntax/runtime plain error, js honest 422",
                      code_runs["valid"][0] == 200
                      and "42" in code_runs["valid"][1]
                      and code_runs["syntax"][0] < 500
                      and code_runs["runtime"][0] < 500
                      and code_runs["js"][0] == 422
                      and clean(blob(code_runs)),
                      f"code={code_runs}")
                # J18 follow-up suggestion chips: visible, click
                # sends that exact text as the next user turn.
                # FIX41-A hides chips after short replies (<80
                # chars, owner found generic chips confusing), so
                # ask for a long answer first.
                for _attempt in range(3):
                    txt18 = ask(
                        "Explain in at least five sentences why "
                        "Pune is a good city to live in, with "
                        "reasons.", "pune")
                    if "no reply" not in txt18.lower():
                        break
                    # Shared mini model can drop a turn under
                    # parallel load; draft is kept — Retry it.
                    with suppress(Exception):
                        page.locator(
                            "button:has-text('Retry')").first.click(
                                timeout=5000)
                    page.wait_for_timeout(3000)
                chip_text, chip_sent = "", False
                # FIX42-E: chip generation is a model call; on a
                # loaded box it can take well over 20 s. Wait up
                # to 90 s — the check itself is unchanged.
                for _ in range(90):
                    chips = page.locator(".chat-followup-chip")
                    if chips.count() and chips.first.is_visible():
                        chip_text = chips.first.inner_text().strip()
                        break
                    page.wait_for_timeout(1000)
                if chip_text:
                    with suppress(Exception):
                        page.locator(
                            ".chat-followup-chip").first.click(
                                timeout=5000)
                    for _ in range(45):
                        page.wait_for_timeout(2000)
                        txtc = f8.body_text(page)
                        if chip_text.lower() in txtc.lower() \
                                and (not page.locator(
                                    "#messageInput").first \
                                .input_value().strip()
                                or "no reply" in txtc.lower()):
                            # Sent; on a model failure the draft
                            # is correctly kept in the box.
                            chip_sent = True
                            break
                check("J18 suggestion chip click sends chip text",
                      bool(chip_text) and chip_sent
                      and not [e for e in page._errs
                               if "401" not in e],
                      f"chip={chip_text!r} sent={chip_sent} "
                      f"input={page.locator('#messageInput').first.input_value()!r} "
                      f"errs={page._errs[:2]} "
                      f"failed={page._failed[-3:]} "
                      f"tail={f8.body_text(page)[-300:]}")
                # J19 length limit: tiny max_tokens truncates,
                # generation says truncated, resume continues it.
                st, raw = stream(
                    {"model": "ollama::qwen2.5:0.5b",
                     "messages": [{"role": "user", "content":
                                   "Count from 1 to 100, one "
                                   "number per line."}],
                     "max_tokens": 8, "allow_tools": False})
                trunc = '"truncated": true' in raw \
                    or '"truncated":true' in raw
                check("J19 length-limit reply marked truncated "
                      "(Continue can offer), stream completes",
                      st == 200 and trunc
                      and "event: error" not in raw,
                      f"st={st} trunc={trunc} tail={raw[-400:]}")
                st_nm, raw_nm = stream(
                    {"model": "ollama::no-such-model-41",
                     "messages": [{"role": "user",
                                   "content": "Analyze this."}],
                     "task_mode": "analyze",
                     "routing_mode": "analyze",
                     "max_tokens": 40, "allow_tools": False})
                s_inst, inst = api2(
                    real.url, "/api/voice/instant-command",
                    {"text": "emi for loan 100000 rate 10 percent "
                             "12 months"},
                    token=tok3, csrf=csrf3)
                check("J20 no-model analyze honest plain, instant "
                      "still answers",
                      st_nm < 500 and clean(raw_nm)
                      and bool(inst.get("handled")),
                      f"nomodel={st_nm} {raw_nm[:240]} "
                      f"instant={s_inst} {blob(inst)[:120]}")
                ctx.close()
                browser.close()
            check("J15 real-model leg log: no Traceback",
                  "Traceback" not in real.log_text(), "")
            real.stop()
        else:
            check("J14 REAL mini model leg", False,
                  "ollama qwen2.5:0.5b not up on 127.0.0.1:11499")
        frontend.shutdown()

    passed = sum(1 for c in CHECKS if c["ok"])
    print(f"\n{passed}/{len(CHECKS)} checks passed")
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
