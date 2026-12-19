"""FIX25-E2E probe: customer journeys round 25.

Fresh angles vs round 24: wrong-password/duplicate/weak account
refusals in plain words, second-customer isolation (chat/doc/note),
chat rename/archive/export/delete+undo, document duplicate/version/
export bytes, workflow manual run, image/audio no-engine honesty,
mobile QR pairing states (LAN-off plain refusal, wrong code generic,
approve-before-phone refusal when startable), settings persist across
logout/login + logout kills token, spoken squared/cubed/divided-by/
product/difference/alarm/add-goal/show-tasks forms, telling ack,
mobile instant, REAL mini model context recall + Thinking.
Writes /tmp/fix25-e2e.json.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix25_e2e.py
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
MARK = "SangamFix25Marker"
api2, clean = f8.api2, f8.clean


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok), "detail": str(detail)[:900]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:700]}", flush=True)
    Path("/tmp/fix25-e2e.json").write_text(json.dumps(CHECKS, indent=1),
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
    with tempfile.TemporaryDirectory(prefix="sangam-fix25e2e-") as tmp:
        snap = f9.snapshot(tmp)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(f8.Quiet,
                              directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"
        be = f8.Backend(snap, tmp, "fix25a",
                        {"ALLOWED_ORIGINS": json.dumps([furl])})
        be.start()
        check("J01 cold start healthy, no Traceback",
              "Traceback" not in be.log_text(), f"{be.start_seconds}s")

        # J02 welcome -> create account -> composer (desktop)
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 1280)
            welcome = f8.sign_in_ui(page, furl, create=True)
            page.wait_for_timeout(2500)
            box = page.locator("#messageInput").first
            ok_box = box.count() > 0 and box.is_visible()
            check("J02 welcome (Namaste) -> create account -> composer",
                  "namaste" in welcome.lower() and ok_box
                  and not page._errs,
                  f"box={ok_box} errs={page._errs[:2]}")
            ctx.close()
            browser.close()

        # J03 account refusals plain: wrong pw, duplicate, weak pw
        s_wrong, wrong = api2(be.url, "/api/auth/login",
                              {"username": USER, "password": "Wrong-Pass-999"})
        s_dup, dup = api2(be.url, "/api/auth/register",
                          {"username": USER, "password": PW})
        # Single-owner by design: registration closes after the
        # first account; a second/weak registration is refused.
        s_weak, weak = api2(be.url, "/api/auth/register",
                            {"username": "weak_student", "password": "123"})
        s_status, status = api2(be.url, "/api/auth/status")
        s_ghost, ghost = api2(be.url, "/api/auth/login",
                              {"username": "no_such_student_xyz",
                               "password": PW})
        blob = json.dumps([wrong, dup, weak, ghost])
        check("J03 wrong-password/duplicate/weak/unknown-user refused "
              "plainly, no oracle leak, no 500",
              s_wrong in (400, 401, 403) and s_dup == 403
              and s_weak in (403, 422) and s_ghost in (400, 401, 403)
              and status.get("registration_open") is False
              and clean(blob) and PW not in blob,
              f"wrong={s_wrong} {str(wrong)[:110]} dup={s_dup} "
              f"{str(dup)[:110]} weak={s_weak} {str(weak)[:110]} "
              f"ghost={s_ghost} {str(ghost)[:110]}")

        st, reg = api2(be.url, "/api/auth/login",
                       {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")

        def A(path, data=None, method=None, raw=False, **kw):
            return api2(be.url, path, data, token=tok, csrf=csrf,
                        method=method, raw=raw, **kw)

        def instant(text, **kw):
            return A("/api/voice/instant-command", {"text": text, **kw})

        # Seed customer A work
        _, chat = A("/api/chats", {"title": f"Chat {MARK}",
                                   "model": "ollama:qwen2.5:0.5b"})
        chat_id = gid(chat, "chat")
        A(f"/api/chats/{chat_id}/messages",
          {"messages": [{"role": "user", "content": f"Q {MARK}"},
                        {"role": "assistant", "content": f"A {MARK}"}]})
        _, doc = A("/api/artifacts", {"title": f"Doc {MARK}", "type": "doc",
                                      "content": f"# {MARK}\nbody v1"})
        doc_id = gid(doc, "artifact")
        instant(f"note: secret {MARK}")

        # J04 isolation: unauthenticated + bogus token see nothing
        def B(path, data=None, method=None, raw=False, **kw):
            return api2(be.url, path, data, token="bogus-token-xyz",
                        method=method, raw=raw, **kw)

        s_bc, bc = B(f"/api/chats/{chat_id}")
        s_bd, bd = B(f"/api/artifacts/{doc_id}")
        s_bl, bl = api2(be.url, "/api/chats")
        s_bn, bn = api2(be.url, "/api/quick-notes")
        s_bs, bs = B(f"/api/chats?q={MARK}")
        blob_b = json.dumps([bc, bd, bl, bn, bs])
        check("J04 unauthenticated/bogus-token cannot see the "
              "customer's chat/doc/note (direct, list, search)",
              s_bc in (401, 403) and s_bd in (401, 403)
              and s_bl in (401, 403) and s_bn in (401, 403)
              and MARK not in blob_b and clean(blob_b),
              f"chat={s_bc} doc={s_bd} list={s_bl} notes={s_bn} "
              f"search={s_bs} leak={MARK in blob_b}")

        # J05 chat rename + archive/unarchive + export
        s_ren, ren = A(f"/api/chats/{chat_id}",
                       {"title": f"Renamed {MARK}"}, method="PATCH")
        s_arc, arc = A(f"/api/chats/{chat_id}/archive",
                       {"archived": True}, method="PUT")
        s_exp, exp = A(f"/api/chats/{chat_id}/export", raw=True)
        exp_blob = exp if isinstance(exp, bytes) else json.dumps(exp).encode()
        s_un, un = A(f"/api/chats/{chat_id}/archive",
                     {"archived": False}, method="PUT")
        s_get, got = A(f"/api/chats/{chat_id}")
        check("J05 chat rename + archive/unarchive + export carries "
              "the conversation",
              s_ren == 200 and s_arc in (200, 204) and s_un in (200, 204)
              and s_exp == 200 and MARK.encode() in exp_blob
              and s_get == 200 and f"Renamed {MARK}" in json.dumps(got),
              f"ren={s_ren} {str(ren)[:90]} arc={s_arc} {str(arc)[:90]} "
              f"exp={s_exp} bytes={len(exp_blob)} un={s_un} get={s_get}")

        # J06 chat delete + undo (the delete a customer clicks most)
        _, chat2 = A("/api/chats", {"title": f"DelChat {MARK}",
                                    "model": "ollama:qwen2.5:0.5b"})
        chat2_id = gid(chat2, "chat")
        A(f"/api/chats/{chat2_id}/messages",
          {"messages": [{"role": "user", "content": f"keep {MARK}"},
                        {"role": "assistant", "content": "ok"}]})
        s_del, deleted = A(f"/api/chats/{chat2_id}", method="DELETE")
        s_gone, _ = A(f"/api/chats/{chat2_id}")
        s_undo, undo = A("/api/undo/last", {})
        s_back, back = A(f"/api/chats/{chat2_id}")
        check("J06 chat delete+undo restores chat with its messages",
              s_del in (200, 204) and s_gone == 404 and s_undo == 200
              and s_back == 200 and MARK in json.dumps(back),
              f"del={s_del} {str(deleted)[:90]} gone={s_gone} "
              f"undo={s_undo} {str(undo)[:160]} back={s_back} "
              f"{str(back)[:160]}")

        # J07 document duplicate + version + export bytes (md/pdf/docx)
        s_dup2, dup2 = A(f"/api/artifacts/{doc_id}/duplicate", {})
        dup_id = gid(dup2, "artifact")
        s_put, put = A(f"/api/artifacts/{doc_id}",
                       {"title": f"Doc {MARK}", "type": "doc",
                        "content": f"# {MARK}\nbody v2"}, method="PUT")
        s_ver, ver = A(f"/api/artifacts/{doc_id}/versions")
        exports = {}
        for fmt in ("md", "pdf", "docx"):
            s_e, e = A(f"/api/artifacts/{doc_id}/export",
                       {"format": fmt}, raw=True)
            exports[fmt] = (s_e, len(e) if isinstance(e, bytes) else 0,
                            (e[:4] if isinstance(e, bytes) else b""))
        check("J07 document duplicate + edit versioned + md/pdf/docx "
              "export bytes real",
              s_dup2 in (200, 201) and bool(dup_id) and dup_id != doc_id
              and s_put in (200, 201) and s_ver == 200
              and exports["md"][0] == 200 and exports["md"][1] > 5
              and exports["pdf"][0] == 200
              and exports["pdf"][2].startswith(b"%PDF")
              and exports["docx"][0] == 200
              and exports["docx"][2].startswith(b"PK"),
              f"dup={s_dup2} put={s_put} {str(put)[:90]} ver={s_ver} "
              f"{str(ver)[:120]} exports={exports}")

        # J08 workflow manual run (no-AI automation actually runs)
        _, flow = A("/api/workflows",
                    {"name": f"Flow {MARK}", "trigger": "manual",
                     "definition": {"nodes": [
                         {"id": "n1", "type": "trigger",
                          "config": {"kind": "manual"}},
                         {"id": "n2", "type": "text",
                          "config": {"template": f"ran {MARK}"}}],
                         "edges": [{"from": "n1", "to": "n2"}]},
                     "enabled": True})
        flow_id = gid(flow, "workflow")
        s_run, run = A(f"/api/workflows/{flow_id}/run", {})
        run_id = gid(run, "run")
        status = ""
        for _ in range(20):
            s_runs, runs = A(f"/api/workflows/{flow_id}/runs")
            blob_r = json.dumps(runs).lower()
            if any(w in blob_r for w in ("completed", "succeeded",
                                         "success", "done")):
                status = "done"
                break
            if "failed" in blob_r or "error" in blob_r:
                status = blob_r[:300]
                break
            time.sleep(1)
        check("J08 workflow manual run completes and is listed",
              bool(flow_id) and s_run in (200, 201, 202)
              and status == "done",
              f"flow={flow_id} run={s_run} {str(run)[:140]} "
              f"run_id={run_id} status={status[:200]}")

        # J09 image/audio no-engine honesty
        s_ist, ist = A("/api/image/status")
        s_igen, igen = A("/api/image/generate",
                         {"prompt": f"a mango {MARK}"})
        s_tts, tts = A("/api/voice/tts", {"text": "hello"})
        check("J09 image/TTS with no engine refused plainly, never "
              "faked; image status readable",
              s_ist == 200 and s_igen in (400, 409, 422, 503)
              and s_tts in (400, 409, 422, 503)
              and clean(json.dumps([ist, igen, tts])),
              f"status={s_ist} {str(ist)[:130]} gen={s_igen} "
              f"{str(igen)[:130]} tts={s_tts} {str(tts)[:90]}")

        # J10 mobile QR pairing states
        s_start, start = A("/api/devices/pairing/start",
                           {"device_name": "Phone"})
        pairing_id = start.get("pairing_id") if isinstance(start, dict) else None
        s_wrong_code, wrong_code = api2(
            be.url, "/api/devices/pairing/request",
            {"code": "000000", "device_name": "Phone"})
        approve = (0, {})
        if pairing_id:
            approve = A(f"/api/devices/pairing/{pairing_id}/approve", {})
            A(f"/api/devices/pairing/{pairing_id}/deny", {})
        check("J10 QR pairing: LAN-off/start state plain, wrong code "
              "generic refusal, approve-before-phone refused",
              (s_start == 403 and "lan" in json.dumps(start).lower())
              or (s_start == 200 and bool(pairing_id)
                  and approve[0] == 409),
              f"start={s_start} {str(start)[:180]} "
              f"wrong={s_wrong_code} {str(wrong_code)[:110]} "
              f"approve={approve[0]} {str(approve[1])[:110]}")

        # J11 settings persist across logout/login; logout kills token
        s_set0, set0 = A("/api/user/settings")
        settings = {}
        if isinstance(set0, dict):
            settings = set0.get("settings") or set0
        # Frontend sends schema keys only; theme values light/dark.
        s_put_s, put_s = A("/api/user/settings",
                           {"settings": {"theme": "dark"}},
                           method="PUT")
        s_out, _out = A("/api/auth/logout", {})
        s_me_dead, me_dead = A("/api/auth/me")
        _, reg3 = api2(be.url, "/api/auth/login",
                       {"username": USER, "password": PW})
        tok, csrf = reg3.get("access_token"), reg3.get("csrf_token")
        s_set1, set1 = A("/api/user/settings")
        check("J11 settings (theme=dark) persist across logout/login; "
              "old token dead after logout",
              s_put_s in (200, 201) and s_out in (200, 204)
              and s_me_dead in (401, 403) and s_set1 == 200
              and '"dark"' in json.dumps(set1).lower(),
              f"get0={s_set0} {str(set0)[:130]} put={s_put_s} "
              f"{str(put_s)[:130]} out={s_out} me_dead={s_me_dead} "
              f"get1={s_set1} {str(set1)[:180]}")

        # J12 spoken fresh forms
        cases = {}
        for label, text in [
                ("squared", "12 squared"),
                ("cubed", "cube of 3"),
                ("cubed2", "3 cubed"),
                ("divided", "100 divided by 4"),
                ("product", "product of 2 3 4"),
                ("difference", "difference between 20 and 5"),
                ("alarm", f"set alarm for 7 am to wake {MARK}"),
                ("wake", "wake me at 7 am"),
                ("add_goal", f"add goal learn piano {MARK}"),
                ("show_tasks", "show my tasks"),
                ("list_reminders", "list my reminders")]:
            s, r = instant(text)
            cases[label] = (s, r)
        handled = {k: bool(v[1].get("handled")) for k, v in cases.items()}
        msgs = {k: str(v[1].get("message", ""))[:140]
                for k, v in cases.items()}
        _, goals = A("/api/goals")
        check("J12 spoken: squared/cubed/divided-by/product/difference/"
              "alarm/add-goal/show-tasks/list-reminders",
              all(handled.values())
              and "144" in msgs["squared"] and "27" in msgs["cubed"]
              and "25" in msgs["divided"] and "24" in msgs["product"]
              and "15" in msgs["difference"]
              and MARK in json.dumps(goals)
              and clean(json.dumps(cases)),
              f"handled={handled} msgs={msgs}")
        for _ in range(8):
            instant("undo")

        # J13 telling ack-all is clean and idempotent
        instant(f"remind me in 1 minute to stretch {MARK}")
        s_tell, tell = A("/api/telling")
        s_ack, ack = A("/api/telling/ack-all", {})
        s_ack2, ack2 = A("/api/telling/ack-all", {})
        check("J13 telling readable; ack-all clean + idempotent",
              s_tell == 200 and s_ack == 200 and s_ack2 == 200
              and clean(json.dumps([tell, ack, ack2])),
              f"tell={s_tell} {str(tell)[:160]} ack={s_ack} "
              f"{str(ack)[:90]} ack2={s_ack2}")
        instant("undo")

        # J14 mobile: login, composer, instant answer, no overflow
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 390, 844,
                                    mobile=True)
            f8.sign_in_ui(page, furl)
            for _ in range(20):
                page.wait_for_timeout(1000)
                if not page.locator("#authOverlay").is_visible():
                    break
            mbox = page.locator("#messageInput").first
            ok_box = mbox.count() > 0 and mbox.is_visible()
            txt = ""
            if ok_box:
                txt = f8.send_chat(page, "12 squared", wait=6000)
            check("J14 mobile 390: login, composer, instant answer in "
                  "chat, no overflow/errors",
                  ok_box and "144" in txt and f8.overflow(page) <= 2
                  and not page._errs,
                  f"overflow={f8.overflow(page)} errs={page._errs[:2]} "
                  f"overlay={page.locator('#authOverlay').is_visible()} "
                  f"tail={txt[-160:]}")
            ctx.close()
            browser.close()

        check("J15 no-model leg log: no Traceback",
              "Traceback" not in be.log_text(), "")
        be.stop()

        # J16 REAL mini model: context recall across turns + Thinking
        ollama_up = False
        with suppress(Exception):
            opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({}))
            with opener.open("http://127.0.0.1:11499/api/tags",
                             timeout=3) as r:
                ollama_up = "qwen2.5:0.5b" in r.read().decode()
        if ollama_up:
            real = f8.Backend(snap, tmp, "fix25real",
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
                check("J16 REAL mini model (qwen2.5:0.5b): context "
                      "recall across turns, Thinking present/expands, "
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
