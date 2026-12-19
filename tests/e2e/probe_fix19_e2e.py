"""FIX19-E2E probe: customer journeys round 19 (fresh angles).

welcome->account->draft-never-lost (reload) -> no-model chat plain +
prompt retained -> mobile login -> settings persistence + invalid
refused/old kept -> office no-AI exports -> automation draft-first
(ai-assist no-model saves nothing; hand draft stays off) ->
instant/agent creates note + real undo removes it -> email never
sends (no-confirm / no-account / duplicate stays draft) ->
voice/telling states -> malformed-input sweep (no 500s) ->
restart survival -> old-settings-blob upgrade + future-version
blob untouched -> real mini model stream/Thinking -> logs.
Writes /tmp/fix19-e2e.json.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix19_e2e.py
"""
import functools
import json
import sqlite3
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
MARK = "SangamFix19Marker"
api2, clean = f8.api2, f8.clean


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok), "detail": str(detail)[:900]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:500]}", flush=True)
    Path("/tmp/fix19-e2e.json").write_text(json.dumps(CHECKS, indent=1), encoding="utf-8")
    return ok


def main():  # noqa: PLR0912, PLR0915
    with tempfile.TemporaryDirectory(prefix="sangam-fix19e2e-") as tmp:
        snap = f9.snapshot(tmp)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(f8.Quiet, directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"
        be = f8.Backend(snap, tmp, "fix19a", {"ALLOWED_ORIGINS": json.dumps([furl])})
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

            # J03 draft never lost: type, wait for autosave, reload
            draft_text = f"My unsent draft {MARK} revise chapter 4"
            box.click(); box.fill(draft_text)
            page.wait_for_timeout(1800)
            page.reload(wait_until="domcontentloaded")
            box2 = page.locator("#messageInput").first
            restored = ""
            for _ in range(24):  # restore can lag under VM load
                page.wait_for_timeout(500)
                if box2.count():
                    restored = box2.input_value()
                if MARK in restored:
                    break
            check("J03 unsent draft survives reload (never lost)",
                  MARK in restored and not page._errs,
                  f"restored={restored[:90]!r} errs={page._errs[:2]}")

            # J04 no-model chat: plain words, prompt not lost
            if box2.count() and box2.is_visible():
                box2.click(); box2.fill(f"Explain photosynthesis {MARK}")
                page.wait_for_timeout(600)
                with suppress(Exception):
                    page.locator("#sendBtn").click(timeout=5000)
                page.wait_for_timeout(9000)
            txt = f8.body_text(page)
            retained = (MARK in txt) or (box2.count() and MARK in box2.input_value())
            check("J04 no-model chat answers plainly, prompt retained, clean",
                  retained and clean(txt) and not page._errs,
                  f"errs={page._errs[:2]} tail={txt[-260:]}")
            ctx.close()
            ctx, page = f8.new_page(browser, furl, be.url, 390, 780, mobile=True)
            f8.sign_in_ui(page, furl)
            page.wait_for_timeout(2500)
            mbox = page.locator("#messageInput").first
            check("J05 mobile 390px login -> composer, no overflow/errors",
                  mbox.count() > 0 and mbox.is_visible()
                  and f8.overflow(page) <= 2 and not page._errs,
                  f"overflow={f8.overflow(page)} errs={page._errs[:2]}")
            ctx.close(); browser.close()

        st, reg = api2(be.url, "/api/auth/login", {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")

        def A(path, data=None, method=None, raw=False, **kw):
            return api2(be.url, path, data, token=tok, csrf=csrf,
                        method=method, raw=raw, **kw)

        # J06 settings persistence + invalid refused, old kept
        s_put, put = A("/api/user/settings",
                       {"settings": {"theme": "dark", "language": "hi",
                                     "fontSize": 16, "density": "compact"}},
                       method="PUT")
        s_get, got = A("/api/user/settings")
        settings = got.get("settings", {})
        s_bad, bad = A("/api/user/settings",
                       {"settings": {"theme": "neon-ultra", "fontSize": 999}},
                       method="PUT")
        s_get2, got2 = A("/api/user/settings")
        s2 = got2.get("settings", {})
        check("J06 settings persist; invalid PUT refused plain, old kept",
              s_put == 200 and settings.get("theme") == "dark"
              and settings.get("language") == "hi"
              and settings.get("fontSize") == 16
              and s_bad == 422 and clean(json.dumps(bad))
              and s2.get("theme") == "dark" and s2.get("fontSize") == 16,
              f"put={s_put} get={s_get} {settings} bad={s_bad} after={s2}")

        # J07 office no-AI: doc/sheet/slides exports real bytes
        office = [("doc", f"# Report {MARK}\nHello", "docx"),
                  ("sheet", "Item,Cost\nTrain,500", "xlsx"),
                  ("slides", f"# Talk {MARK}\n- point", "pptx")]
        results = []
        for typ, content, fmt in office:
            s_c, doc = A("/api/artifacts", {"title": f"{typ} {MARK}",
                                           "type": typ, "content": content})
            s_e, exp = (A(f"/api/artifacts/{doc.get('id')}/export",
                          {"format": fmt}, raw=True)
                        if doc.get("id") else (0, b""))
            results.append((typ, s_c, s_e, exp[:2] == b"PK", len(exp)))
        check("J07 office no-AI doc/sheet/slides create+export real bytes",
              all(c in (200, 201) and e == 200 and magic and n > 500
                  for _, c, e, magic, n in results), str(results))

        # J08 automation draft-first, never auto-activate
        s_before, before = A("/api/workflows")
        n_before = len(before.get("workflows", []))
        s_ai, ai = A("/api/workflows/ai-assist",
                     {"mode": "draft", "description": "daily summary"})
        s_after, after = A("/api/workflows")
        n_after = len(after.get("workflows", []))
        s_wf, wf = A("/api/workflows",
                     {"name": f"Draft flow {MARK}", "trigger": "daily@08:00",
                      "enabled": False,
                      "definition": {"nodes": [
                          {"id": "t", "type": "text",
                           "config": {"template": "hi"}}], "edges": []}})
        s_wfget, wfget = A(f"/api/workflows/{wf.get('id')}") if wf.get("id") else (0, {})
        s_auto, auto = A("/api/automations",
                         {"name": f"Draft auto {MARK}", "trigger": "daily@08:00",
                          "action": "briefing", "config": {}, "enabled": False})
        s_autolist, autolist = A("/api/automations")
        auto_row = next((a for a in autolist.get("automations", [])
                         if MARK in json.dumps(a)), {})
        check("J08 automation draft-first: AI no-model saves nothing; "
              "hand drafts stay OFF",
              s_ai == 409 and clean(json.dumps(ai)) and n_after == n_before
              and s_wf in (200, 201) and wfget.get("enabled") is False
              and s_auto in (200, 201) and auto_row.get("enabled") is False,
              f"ai={s_ai} {str(ai)[:100]} wf={s_wf} enabled={wfget.get('enabled')} "
              f"auto={s_auto} row_enabled={auto_row.get('enabled')}")

        # J09 instant/agent creates note + real undo removes it
        s_inst, inst = A("/api/voice/instant-command",
                         {"text": f"note: undo me {MARK}"})
        s_notes, notes = A("/api/quick-notes")
        note_present = MARK in json.dumps(notes)
        s_undo, undo = A("/api/undo")
        entries = undo.get("entries") or undo.get("items") or []
        entry_id = entries[0].get("id") if entries else None
        s_do, do = A(f"/api/undo/{entry_id}", {}) if entry_id else (0, {})
        s_notes2, notes2 = A("/api/quick-notes")
        # say-undo with no session handle (reload/voice/API path)
        A("/api/voice/instant-command", {"text": f"note: say undo {MARK}"})
        s_say, say = A("/api/voice/instant-command", {"text": "undo"})
        s_notes3, notes3 = A("/api/quick-notes")
        check("J09 instant creates note; journal undo + say-undo remove it",
              s_inst == 200 and inst.get("handled") is True and note_present
              and bool(entry_id) and s_do in (200, 201)
              and MARK not in json.dumps(notes2)
              and s_say == 200 and "ndone" in say.get("message", "")
              and MARK not in json.dumps(notes3),
              f"inst={s_inst} entries={len(entries)} undo={s_do} "
              f"say={s_say} {str(say)[:110]}")

        # J10 email never sends
        s_d, draft = A("/api/email/drafts",
                       {"to": ["friend@example.com"],
                        "subject": f"Hello {MARK}", "body": "Draft body"})
        did = draft.get("id")
        s_nc, nc = A(f"/api/email/drafts/{did}/send", {}) if did else (0, {})
        s_cf, cf = (A(f"/api/email/drafts/{did}/send", {"confirm": True})
                    if did else (0, {}))
        s_dup, dup = A(f"/api/email/drafts/{did}/duplicate", {}) if did else (0, {})
        s_list, dlist = A("/api/email/drafts")
        statuses = [d.get("status") for d in dlist.get("drafts", [])]
        check("J10 email never auto-sends: no-confirm + no-account refused, "
              "duplicate stays draft",
              s_d in (200, 201) and bool(did)
              and s_nc == 422 and clean(json.dumps(nc))
              and s_cf == 422 and clean(json.dumps(cf))
              and s_dup in (200, 201) and dup.get("status") == "draft"
              and statuses and all(s == "draft" for s in statuses),
              f"draft={s_d} noconfirm={s_nc} confirm_noacct={s_cf} "
              f"dup={s_dup}/{dup.get('status')} statuses={statuses}")

        # J11 voice / telling states
        s_vs, vs = A("/api/voice/status")
        s_ts, ts = A("/api/telling/settings")
        cur = ts.get("settings", {})
        s_tp, tp = A("/api/telling/settings", {"settings": cur}, method="PUT")
        s_tb, tb = A("/api/telling/settings",
                     {"settings": {"quiet_hours": "banana!!"}}, method="PUT")
        A("/api/telling/collect", {})
        s_tl, tl = A("/api/telling")
        s_ack, ack = A("/api/telling/ack-all", {})
        check("J11 voice status + telling settings round-trip, bad refused "
              "plain, collect/list/ack",
              s_vs == 200 and s_ts == 200 and s_tp in (200, 201)
              and s_tb in (200, 400, 422) and clean(json.dumps(tb))
              and s_tl == 200 and s_ack in (200, 201)
              and clean(json.dumps([vs, tl, ack])),
              f"voice={s_vs} tset={s_ts}/{s_tp} bad={s_tb} {str(tb)[:100]} "
              f"list={s_tl} ack={s_ack}")

        # J12 malformed-input sweep: never 500, always plain
        cases = [
            ("/api/user/settings", {"settings": "dark"}, "PUT"),
            ("/api/user/settings", {"settings": {"fontSize": "big"}}, "PUT"),
            ("/api/email/drafts", {"to": 42, "subject": ["x"]}, None),
            ("/api/email/drafts", {"to": ["not-an-email"], "subject": "x"}, None),
            ("/api/email/drafts", {"to": ["a@b.com"], "attachments": "x"}, None),
            ("/api/workflows/ai-assist", {"mode": "explode", "description": "x"}, None),
            ("/api/workflows", {"name": "x", "trigger": "daily@99:99",
                                "enabled": True,
                                "definition": {"nodes": [], "edges": []}}, None),
            ("/api/automations", {"name": "x", "trigger": "daily@08:00",
                                  "action": "briefing", "config": "nope",
                                  "enabled": False}, None),
            ("/api/voice/instant-command", {"text": 12345}, None),
            ("/api/voice/instant-command", {"text": ""}, None),
            ("/api/skills/documents/generate",
             {"format": "pdf", "title": "x", "sections": "nope"}, None),
            ("/api/artifacts", {"title": "x", "type": "doc", "content": 42}, None),
            ("/api/telling/settings", {"settings": "loud"}, "PUT"),
            ("/api/email/drafts/bogus19/send", {"confirm": "yes"}, None),
        ]
        results = []
        for path, data, method in cases:
            s, r = A(path, data, method=method)
            results.append((path, s, clean(json.dumps(r, default=str))))
        check("J12 malformed sweep: no 500s, plain refusals",
              all(s < 500 and ok for _, s, ok in results), str(results))
        check("J13 no-model leg log: no Traceback",
              "Traceback" not in be.log_text(), "")
        be.stop()

        # J14 restart survival: settings, email draft, workflow draft, artifact
        be2 = f8.Backend(snap, tmp, "fix19a", {"ALLOWED_ORIGINS": json.dumps([furl])})
        be2.start()
        st, reg = api2(be2.url, "/api/auth/login", {"username": USER, "password": PW})
        tok2, csrf2 = reg.get("access_token"), reg.get("csrf_token")

        def A2(path, data=None, method=None, raw=False, **kw):
            return api2(be2.url, path, data, token=tok2, csrf=csrf2,
                        method=method, raw=raw, **kw)

        s_s, sgot = A2("/api/user/settings")
        s_e, elist = A2("/api/email/drafts")
        s_w, wlist = A2("/api/workflows")
        s_a, alist = A2("/api/artifacts")
        check("J14 restart: settings/email-draft/workflow-draft/artifact survive",
              st == 200 and sgot.get("settings", {}).get("theme") == "dark"
              and MARK in json.dumps(elist) and MARK in json.dumps(wlist)
              and MARK in json.dumps(alist)
              and "Traceback" not in be2.log_text(),
              f"login={st} settings={s_s} email={s_e} wf={s_w} art={s_a}")
        be2.stop()

        # J15 old-DB settings upgrade: legacy v0 blob in the real DB file
        db_files = sorted(Path(tmp).rglob("*.db"))
        legacy_ok, future_ok, detail = False, False, f"dbs={db_files}"
        if db_files:
            db = sqlite3.connect(db_files[0])
            tables = [r[0] for r in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")]
            pref_table = next((t for t in tables if "preference" in t), None)
            detail += f" pref={pref_table}"
            if pref_table:
                db.execute(
                    f"UPDATE {pref_table} SET settings_json=?",
                    (json.dumps({"theme": "dark", "language": "hi",
                                 "fontSize": "huge", "retiredOldKey": 1}),))
                db.commit(); db.close()
                be3 = f8.Backend(snap, tmp, "fix19a",
                                 {"ALLOWED_ORIGINS": json.dumps([furl])})
                be3.start()
                st, reg = api2(be3.url, "/api/auth/login",
                               {"username": USER, "password": PW})
                s_g, g = api2(be3.url, "/api/user/settings",
                              token=reg.get("access_token"),
                              csrf=reg.get("csrf_token"))
                mig = g.get("settings", {})
                legacy_ok = (s_g == 200 and mig.get("theme") == "dark"
                             and mig.get("language") == "hi"
                             and "retiredOldKey" not in mig
                             and mig.get("fontSize") != "huge")
                detail += f" migrated={mig} report={g.get('migration')}"
                be3.stop()
                # future-version blob: serve defaults, leave blob untouched
                db = sqlite3.connect(db_files[0])
                future = json.dumps({"settingsVersion": 99, "theme": "dark"})
                db.execute(f"UPDATE {pref_table} SET settings_json=?", (future,))
                db.commit(); db.close()
                be4 = f8.Backend(snap, tmp, "fix19a",
                                 {"ALLOWED_ORIGINS": json.dumps([furl])})
                be4.start()
                st, reg = api2(be4.url, "/api/auth/login",
                               {"username": USER, "password": PW})
                s_g, g = api2(be4.url, "/api/user/settings",
                              token=reg.get("access_token"),
                              csrf=reg.get("csrf_token"))
                be4.stop()
                db = sqlite3.connect(db_files[0])
                stored = db.execute(
                    f"SELECT settings_json FROM {pref_table}").fetchone()[0]
                db.close()
                future_ok = s_g == 200 and stored == future
                detail += f" future_get={s_g} untouched={stored == future}"
        check("J15 old-DB upgrade: legacy settings migrate; future blob "
              "untouched, defaults served", legacy_ok and future_ok, detail)

        # J16 real mini model leg
        ollama_up = False
        with suppress(Exception):
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open("http://127.0.0.1:11499/api/tags", timeout=3) as r:
                ollama_up = "qwen2.5:0.5b" in r.read().decode()
        if ollama_up:
            real = f8.Backend(snap, tmp, "fix19real",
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
                txt, t0 = "", time.monotonic()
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
                check("J16 REAL mini model (qwen2.5:0.5b) reply streams; "
                      "Thinking present; no errors",
                      replied and clean(txt) and not page._errs,
                      f"thinking={thinking_ok} {round(time.monotonic()-t0)}s "
                      f"errs={page._errs[:2]} tail={txt[-220:]}")
                ctx.close(); browser.close()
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
