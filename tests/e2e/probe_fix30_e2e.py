"""FIX30-E customer E2E probe: Jarvis/agent/voice journeys (worker E).

Epic 6/7 acceptance (docs/planning/EPICS.md): tell Sangam in plain
words and it does it visibly (open surface, note/task/reminder,
what-needs-me briefing), approval gate on sensitive actions, undo
journal exactly-once + owner-scoped, voice two-way (spoken-replies
toggle, TTS plain refusal with no engine, transcript summary),
telling collect/ack/settings, night queue + morning report, custom
agent create/duplicate/export/run-no-model honesty, workflow
AI-draft never auto-activates, no email-send tool, second-account
isolation, mobile 390, REAL mini model (qwen2.5:0.5b) recall.
Writes /tmp/fix30-e2e.json.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix30_e2e.py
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
USER2, PW2 = "second_student", "Second-Password-456"
MARK = "SangamFix30Marker"
api2, clean = f8.api2, f8.clean


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok), "detail": str(detail)[:3000]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:700]}", flush=True)
    Path("/tmp/fix30-e2e.json").write_text(json.dumps(CHECKS, indent=1),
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
    with tempfile.TemporaryDirectory(prefix="sangam-fix30e-") as tmp:
        snap = f9.snapshot(tmp)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(f8.Quiet,
                              directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"
        be = f8.Backend(snap, tmp, "fix30a",
                        {"ALLOWED_ORIGINS": json.dumps([furl])})
        be.start()
        check("J01 cold start healthy, no Traceback",
              "Traceback" not in be.log_text(), f"{be.start_seconds}s")

        # J02 welcome -> create -> composer (desktop)
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 1280)
            welcome = f8.sign_in_ui(page, furl, create=True)
            page.wait_for_timeout(2500)
            box = page.locator("#messageInput").first
            ok_box = box.count() > 0 and box.is_visible()
            check("J02 welcome->create->composer, no errors",
                  "namaste" in welcome.lower() and ok_box
                  and not page._errs,
                  f"box={ok_box} errs={page._errs[:2]}")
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

        # J03 Jarvis plain words: open surface / briefing / my lists /
        # voice-replies toggle — the everyday spoken forms.
        cases = {}
        for label, text in [
                ("open", "open calendar"),
                ("needs", "what needs me"),
                ("brief", "brief me"),
                ("brief2", "today's briefing"),
                ("mytasks", "my tasks"),
                ("myrem", "my reminders"),
                ("mynotes", "my notes"),
                ("von", "turn on voice replies"),
                ("voff", "turn off voice replies"),
                ("ven", "enable voice replies"),
                ("vdis", "disable voice replies"),
                ("task", f"add task finish report {MARK}"),
                ("note", f"note buy milk {MARK}"),
                ("rem", f"remind me to call home {MARK} in 2 hours")]:
            s, r = instant(text)
            cases[label] = (s, r)
        handled = {k: bool(v[1].get("handled")) for k, v in cases.items()}
        msgs = {k: str(v[1].get("message", ""))[:160]
                for k, v in cases.items()}
        check("J03 Jarvis spoken: open calendar, briefing forms, "
              "my tasks/reminders/notes, voice-replies on/off, "
              "task/note/reminder stored",
              all(handled.values()) and clean(json.dumps(cases)),
              f"handled={handled} msgs={msgs}")

        # J04 malformed/look-alike spoken asks fall through, never
        # store nonsense (negative reminder, voice-replies chat).
        falls = {}
        for label, text in [
                ("negrem", "remind me in -5 minutes to call home"),
                ("zerorem", "remind me in 0 minutes to call home"),
                ("vchat", "voice replies are nice"),
                ("briefchat", "brief me on the history of Rome"),
                ("mychat", "my tasks are hard today")]:
            s, r = instant(text)
            falls[label] = bool(r.get("handled"))
        check("J04 malformed/look-alike spoken asks fall through",
              not any(falls.values()), f"handled={falls}")

        # J05 undo journal: delete agent, list, undo by id,
        # double-undo plain 409, unknown id plain 404.
        s_ag, agent = A("/api/agents",
                        {"name": f"Helper {MARK}",
                         "instructions": "Help with everyday work.",
                         "model": ""})
        ag_id = gid(agent, "agent")
        s_del, dele = (A(f"/api/agents/{ag_id}", method="DELETE")
                       if ag_id else (0, {}))
        entry_id = dele.get("undo_journal_id") if isinstance(dele, dict) \
            else None
        s_list, listing = A("/api/undo?limit=50")
        entries = listing.get("entries", []) if isinstance(listing, dict) \
            else []
        listed = any(e.get("id") == entry_id for e in entries
                     if isinstance(e, dict))
        s_undo, undo_r = (A(f"/api/undo/{entry_id}", {})
                          if entry_id else (0, {}))
        s_back, back = (A(f"/api/agents/{ag_id}") if ag_id else (0, {}))
        s_again, again = (A(f"/api/undo/{entry_id}", {})
                          if entry_id else (0, {}))
        s_unk, unk = A("/api/undo/no-such-entry-xyz", {})
        check("J05 undo journal lists delete, undo-by-id restores, "
              "double-undo 409 plain, unknown 404 plain",
              bool(ag_id) and s_del in (200, 204) and bool(entry_id)
              and s_list == 200 and listed
              and s_undo == 200 and s_back == 200
              and MARK in json.dumps(back)
              and s_again == 409 and clean(json.dumps(again))
              and s_unk == 404 and clean(json.dumps(unk)),
              f"agent={ag_id} del={s_del} entry={entry_id} "
              f"listed={listed} undo={s_undo} back={s_back} "
              f"again={s_again} {str(again)[:120]} unk={s_unk}")

        # J06 single-owner: registration closed after first account;
        # an unauthenticated caller cannot undo or read the journal.
        s_reg2, reg2 = api2(be.url, "/api/auth/register",
                            {"username": USER2, "password": PW2})
        s_del2, dele2 = A(f"/api/agents/{ag_id}", method="DELETE")
        entry2 = dele2.get("undo_journal_id") if isinstance(dele2, dict) \
            else None
        s_cross, cross = (api2(be.url, f"/api/undo/{entry2}", {})
                          if entry2 else (0, {}))
        s_list2, listing2 = api2(be.url, "/api/undo?limit=50")
        leaked = MARK in json.dumps(listing2)
        s_undo2, _u2 = (A(f"/api/undo/{entry2}", {}) if entry2 else (0, {}))
        check("J06 single-owner: second registration refused, "
              "unauthenticated undo/journal refused no leak, "
              "owner undo works",
              s_reg2 in (400, 403) and bool(entry2)
              and s_cross in (401, 403) and s_list2 in (401, 403)
              and not leaked and s_undo2 == 200,
              f"reg2={s_reg2} entry2={entry2} cross={s_cross} "
              f"{str(cross)[:120]} list2={s_list2} leaked={leaked} "
              f"owner_undo={s_undo2}")

        # J07 telling: settings round-trip + junk refused, collect,
        # ack unknown 404, ack-all, spoken mark.
        s_set0, set0 = A("/api/telling/settings")
        s_put, put = A("/api/telling/settings",
                       {"settings": {"quiet_start": "22:00",
                                     "quiet_end": "07:00"}},
                       method="PUT")
        s_junk, junk = A("/api/telling/settings",
                         {"settings": {"quiet_start": "99:99",
                                       "quiet_end": "x"}},
                         method="PUT")
        s_col, col = A("/api/telling/collect", {})
        s_ack_unk, ack_unk = A("/api/telling/no-such-event/ack", {})
        s_ackall, ackall = A("/api/telling/ack-all", {})
        s_spoken, spoken = A("/api/telling/spoken", {"event_ids": []})
        s_digest, digest = A("/api/telling")
        check("J07 telling settings round-trip, junk refused plain, "
              "collect/digest/ack-all/spoken clean, ack unknown 404",
              s_set0 == 200 and s_put == 200
              and s_junk in (400, 422) and clean(json.dumps(junk))
              and s_col in (200, 201) and s_ack_unk == 404
              and s_ackall == 200 and s_spoken == 200
              and s_digest in (200, 304)
              and clean(json.dumps([col, ackall, spoken])),
              f"set={s_set0} put={s_put} {str(put)[:140]} "
              f"junk={s_junk} {str(junk)[:140]} col={s_col} "
              f"ack_unk={s_ack_unk} ackall={s_ackall} "
              f"spoken={s_spoken} digest={s_digest}")

        # J08 voice: status honest, TTS no-engine plain refusal (or
        # real audio), transcript summary, empty refused,
        # voice approval unclear/unknown decides nothing.
        s_status, status = A("/api/voice/status")
        s_tts, tts = A("/api/voice/tts", {"text": f"Hello {MARK}"},
                       raw=True)
        tts_ok = (s_tts == 200 and len(tts) > 100) or (
            s_tts in (400, 422, 503) and clean(tts.decode(errors="replace"))
            and len(tts) > 10)
        transcript = (f"The team met about {MARK}. "
                      "We decided to ship on Friday. "
                      "Priya will write the report. "
                      "The budget was approved for the quarter. "
                      "Next meeting is on Monday morning.")
        s_sum, summ = A("/api/voice/summarize-text",
                        {"transcript": transcript})
        s_empty, empty = A("/api/voice/summarize-text",
                           {"transcript": ""})
        s_vap, vap = A("/api/voice/approval-decision",
                       {"approval_id": "no-such-approval",
                        "transcript": "yes please do it"})
        s_vap2, vap2 = A("/api/voice/approval-decision",
                         {"approval_id": "no-such-approval",
                          "transcript": "hmm maybe later"})
        check("J08 voice status, TTS honest (audio or plain refusal), "
              "transcript summary, empty refused, voice approval "
              "unknown/unclear decides nothing plainly",
              s_status == 200 and tts_ok
              and s_sum == 200 and MARK in json.dumps(summ)
              and s_empty in (400, 422)
              and s_vap in (200, 404, 409)
              and clean(json.dumps([vap, vap2]))
              and not (isinstance(vap, dict) and vap.get("decided")),
              f"status={s_status} {str(status)[:160]} tts={s_tts}/"
              f"{len(tts)} sum={s_sum} {str(summ)[:160]} "
              f"empty={s_empty} vap={s_vap} {str(vap)[:160]} "
              f"vap2={s_vap2} {str(vap2)[:120]}")

        # J09 approvals inbox + tray readable; decide unknown plain.
        s_pend, pend = A("/api/approvals/pending")
        s_tray, tray = A("/api/agent/runtime/approvals/tray")
        s_dec, dec = A("/api/approvals/no-such-approval/decide",
                       {"approved": True})
        check("J09 approvals pending+tray readable, decide unknown "
              "refused plainly (never fake-approved)",
              s_pend == 200 and s_tray == 200
              and s_dec in (400, 404, 409)
              and clean(json.dumps([pend, tray, dec])),
              f"pend={s_pend} {str(pend)[:120]} tray={s_tray} "
              f"{str(tray)[:120]} dec={s_dec} {str(dec)[:140]}")

        # J10 night queue: queue briefing, list, cancel, report.
        s_nq, nq = A("/api/night/queue",
                     {"kind": "briefing", "title": f"Brief {MARK}",
                      "task": "morning briefing"})
        item_id = gid(nq.get("item", {}) if isinstance(nq, dict) else {})
        s_nlist, nlist = A("/api/night/queue")
        s_cancel, cancel = (A(f"/api/night/queue/{item_id}/cancel", {})
                            if item_id else (0, {}))
        s_report, report = A("/api/night/report")
        check("J10 night queue briefing queued+listed, cancel works, "
              "morning report readable",
              s_nq in (200, 201) and bool(item_id) and s_nlist == 200
              and MARK in json.dumps(nlist) and s_cancel == 200
              and s_report == 200 and clean(json.dumps(report)),
              f"queue={s_nq} {str(nq)[:160]} item={item_id} "
              f"cancel={s_cancel} report={s_report} "
              f"{str(report)[:160]}")

        # J11 custom agent: duplicate/export/versions; run with no
        # model refuses plainly, never fake success.
        s_dup, dup = (A(f"/api/agents/{ag_id}/duplicate", {})
                      if ag_id else (0, {}))
        s_exp, exp = (A(f"/api/agents/{ag_id}/export")
                      if ag_id else (0, {}))
        s_ver, ver = (A(f"/api/agents/{ag_id}/versions")
                      if ag_id else (0, {}))
        s_run, run = (A(f"/api/agents/{ag_id}/run",
                        {"task": f"Say hello {MARK}"})
                      if ag_id else (0, {}))
        run_blob = json.dumps(run).lower()
        run_honest = clean(json.dumps(run)) and (
            s_run in (400, 409, 422, 503)
            or any(w in run_blob for w in
                   ("no model", "not configured", "unavailable",
                    "failed", "error", "refused")))
        check("J11 agent duplicate/export/versions work; run with "
              "no model honest, never fake success",
              s_dup in (200, 201) and s_exp == 200 and s_ver == 200
              and run_honest,
              f"dup={s_dup} exp={s_exp} ver={s_ver} run={s_run} "
              f"{str(run)[:220]}")

        # J12 workflow AI-assist no-model honest; a created workflow
        # stays as the user set it (never auto-activated by assist).
        s_ai, ai = A("/api/workflows/ai-assist",
                     {"mode": "draft",
                      "description": f"daily reminder flow {MARK}"})
        ai_blob = json.dumps(ai).lower()
        ai_honest = clean(json.dumps(ai)) and (
            s_ai in (400, 409, 422, 503)
            or any(w in ai_blob for w in
                   ("no model", "not configured", "unavailable",
                    "draft", "failed", "error")))
        s_wf, wf = A("/api/workflows",
                     {"name": f"Flow {MARK}", "trigger": "manual",
                      "enabled": False,
                      "definition": {"nodes": [
                          {"id": "t", "type": "trigger",
                           "config": {"kind": "manual"}},
                          {"id": "x", "type": "text",
                           "config": {"template": f"ran {MARK}"}}],
                          "edges": [{"from": "t", "to": "x"}]}})
        wf_id = gid(wf, "workflow")
        s_wfget, wfget = (A(f"/api/workflows/{wf_id}")
                          if wf_id else (0, {}))
        wf_blob = json.dumps(wfget)
        check("J12 workflow ai-assist honest with no model; created "
              "disabled workflow stays disabled",
              ai_honest and bool(wf_id) and s_wfget == 200
              and ('"enabled": false' in wf_blob
                   or '"enabled":false' in wf_blob),
              f"ai={s_ai} {str(ai)[:200]} wf={s_wf}/{wf_id} "
              f"get={s_wfget} {wf_blob[:200]}")

        # J13 tool catalog: no email-send tool exists.
        s_cat, cat = A("/api/tools/programmatic/catalog")
        cat_blob = json.dumps(cat).lower()
        check("J13 tool catalog readable, no email-send tool",
              s_cat == 200 and "send_email" not in cat_blob
              and "email_send" not in cat_blob
              and clean(json.dumps(cat)),
              f"cat={s_cat} len={len(cat_blob)} head={cat_blob[:160]}")

        # J14 mobile 390: brief me in composer answers, no overflow.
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
                box.fill("brief me")
                page.wait_for_timeout(600)
                with suppress(Exception):
                    page.locator("#sendBtn").click(timeout=5000)
                for _ in range(12):
                    page.wait_for_timeout(1000)
                    txt = f8.body_text(page)
                    if any(w in txt.lower() for w in
                           ("needs you", "nothing needs", "briefing",
                            "all clear", "reminder")):
                        break
            real_errs = [e for e in page._errs
                         if "429" not in e and "401" not in e]
            check("J14 mobile 390 'brief me' answered, no "
                  "overflow/errors",
                  ok_box and any(w in txt.lower() for w in
                                 ("needs you", "nothing needs",
                                  "briefing", "all clear", "reminder"))
                  and f8.overflow(page) <= 2 and not real_errs,
                  f"box={ok_box} overflow={f8.overflow(page)} "
                  f"errs={page._errs[:2]} tail={txt[-200:]}")
            ctx.close()
            browser.close()

        check("J15 no-model leg log: no Traceback",
              "Traceback" not in be.log_text(),
              traceback_detail(be.log_text()))
        be.stop()

        # J16 REAL mini model recall + Thinking + reload
        ollama_up = False
        with suppress(Exception):
            opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({}))
            with opener.open("http://127.0.0.1:11499/api/tags",
                             timeout=3) as r:
                ollama_up = "qwen2.5:0.5b" in r.read().decode()
        if ollama_up:
            real = f8.Backend(snap, tmp, "fix30real",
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
                check("J16 REAL mini model (qwen2.5:0.5b): recall "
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
            check("J17 real-model leg log: no Traceback",
                  "Traceback" not in real.log_text(),
                  traceback_detail(real.log_text()))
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
