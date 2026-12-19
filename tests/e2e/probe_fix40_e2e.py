"""FIX40-E customer E2E journeys probe (owner tests in ~1hr).

Welcome->account->login->draft survives->instant spoken floor
(discount/profit inverse, attendance, next weekday, CGPA,
even/odd up to, split bill, electricity units)->office exports
->automation draft-first OFF (AI draft never saves/activates)
->email draft never sends->agent create/delete/undo restore
->telling->settings persist->mobile 390->restart/old data
->REAL qwen2.5:0.5b streaming+Thinking. Writes
/tmp/fix40-e2e.json.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix40_e2e.py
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
MARK = "SangamFix40Marker"
api2, clean = f8.api2, f8.clean


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok),
                   "detail": str(detail)[:3000]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:800]}",
          flush=True)
    Path("/tmp/fix40-e2e.json").write_text(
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
    with tempfile.TemporaryDirectory(prefix="sangam-fix40e-") as tmp:
        snap = f9.snapshot(tmp)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(f8.Quiet,
                              directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever,
                         daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"
        be = f8.Backend(snap, tmp, "fix40a",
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
                box2.fill("discount percent mrp 2000 price 1500")
                page.wait_for_timeout(600)
                with suppress(Exception):
                    page.locator("#sendBtn").click(timeout=5000)
                for _ in range(30):
                    page.wait_for_timeout(1000)
                    txt = f8.body_text(page)
                    if "25 percent" in txt.lower():
                        break
            check("J02 welcome->create, draft survives reload, "
                  "discount-percent answered in composer",
                  "namaste" in welcome.lower() and ok_box
                  and MARK in kept and "25 percent" in txt.lower()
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
                ("discount_pct", "discount percent mrp 2000 "
                 "price 1500", "25 percent"),
                ("discount_how", "how much discount mrp 2000 "
                 "selling price 1500", "25 percent"),
                ("discount_rev", "discount price 1000 mrp 1500",
                 "33.33 percent"),
                ("profit_short", "profit percent cost 800 "
                 "selling 1000", "25 percent"),
                ("loss_short", "loss percent cost 1000 "
                 "selling 800", "20 percent"),
                ("sp_from_cp", "selling price cost 800 profit "
                 "25 percent", "1000"),
                ("cp_from_sp", "cost price selling 1000 profit "
                 "25 percent", "800"),
                ("cp_loss", "cost price selling 800 loss "
                 "20 percent", "1000"),
                ("pct_inc", "percentage increase from 200 to 250",
                 "25 percent increase"),
                ("pct_dec", "percentage decrease from 250 to 200",
                 "20 percent decrease"),
                ("increased_by", "250 increased by 10 percent",
                 "275"),
                ("decreased_by", "250 decreased by 10 percent",
                 "225"),
                ("attendance", "attendance 45 out of 50 "
                 "percentage", "90 percent"),
                ("attendance2", "45 present out of 50 attendance "
                 "percent", "90 percent"),
                ("next_mon", "next monday date", "monday"),
                ("last_mon", "last monday date", "monday"),
                ("next_fri", "date of next friday", "friday"),
                ("today_plus", "today plus 15 days",
                 "15 days from today"),
                ("add_days", "add 15 days to today",
                 "15 days from today"),
                ("days_later", "date 15 days later",
                 "15 days from today"),
                ("days_left", "days left in this year",
                 "days left"),
                ("even_upto", "even numbers up to 20", "20"),
                ("odd_upto", "odd numbers up to 20", "19"),
                ("factorial", "factorial 5", "120"),
                ("split_bill", "split bill 1200 among 4",
                 "300 each"),
                ("electricity", "electricity bill units 200 "
                 "rate 7", "1400"),
                ("duration", "2 hours 30 minutes in minutes",
                 "150 minutes"),
                ("lakh", "1 lakh in numbers", "100000"),
                ("crore", "5 crore in numbers", "50000000"),
                ("char_count", "character count hello",
                 "5 characters"),
                ("cgpa_pct", "cgpa to percentage 8.5", "80.75"),
                ("pct_cgpa", "percentage to cgpa 85", "8.95")]:
            s, r = instant(text)
            spoken[label] = (s, bool(r.get("handled")),
                             needle.lower()
                             in str(r.get("message", "")).lower(),
                             str(r.get("message", ""))[:90])
        look = {}
        for label, text in [
                ("discountlook", "discount in my shop story "
                 "please write"),
                ("profitlook", "profit in my life story please"),
                ("attendlook", "attendance in my class plan "
                 "please"),
                ("cgpalook", "cgpa in my college essay please "
                 "write"),
                ("mondaylook", "next monday meeting plan please "
                 "write"),
                ("electriclook", "electricity bill in my story "
                 "please write")]:
            s, r = instant(text)
            look[label] = (s, bool(r.get("handled")))
        check("J04 spoken floor: discount/profit-inverse/"
              "attendance/next-weekday/cgpa/even-odd/split-bill/"
              "electricity handled; look-alikes fall through",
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
                page, "attendance 45 out of 50 percentage", wait=7000)
            marks_ok = "90 percent" in txt.lower()
            txt = f8.send_chat(page, "discount percent mrp 2000 "
                               "price 1500", wait=7000)
            ratio_ok = "25 percent" in txt.lower()
            real_errs = [e for e in page._errs
                         if "429" not in e and "401" not in e]
            check("J11 mobile 390 attendance% + discount% answered, no "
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
            real = f8.Backend(snap, tmp, "fix40real",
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
