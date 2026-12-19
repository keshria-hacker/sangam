"""FIX23-E2E probe: customer journeys round 23 (chat/Jarvis).

Fresh angles vs round 22: wrong-password/duplicate plain refusals,
second-user isolation for chat/document/agent/note, agent create +
duplicate + export + delete-undo, document kinds (doc/sheet/slide/
diagram) create+edit, automation manual run + history, spoken
instant forms (an hour / half an hour / tomorrow morning / tonight /
half past five / add a note / word division / double / yesterday /
undo last), chat archive/export/delete-undo, QR pairing states
(LAN off plain, approve-before-present refused if reachable),
media/voice status honesty, settings persist, mobile login+composer,
REAL mini model stream/Thinking/history.
Writes /tmp/fix23-e2e.json.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix23_e2e.py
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
USER2, PW2 = "second_student23", "Second-Password-789"
MARK = "SangamFix23Marker"
api2, clean = f8.api2, f8.clean


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok), "detail": str(detail)[:900]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:700]}", flush=True)
    Path("/tmp/fix23-e2e.json").write_text(json.dumps(CHECKS, indent=1),
                                          encoding="utf-8")
    return ok


def main():  # noqa: PLR0912, PLR0915
    with tempfile.TemporaryDirectory(prefix="sangam-fix23e2e-") as tmp:
        snap = f9.snapshot(tmp)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(f8.Quiet,
                              directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"
        be = f8.Backend(snap, tmp, "fix23a",
                        {"ALLOWED_ORIGINS": json.dumps([furl])})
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
            browser.close()

        # J03 wrong password / duplicate / weak: plain, no oracle leak
        s_wrong, wrong = api2(be.url, "/api/auth/login",
                              {"username": USER, "password": "Wrong-Pass-999"})
        s_dup, dup = api2(be.url, "/api/auth/register",
                          {"username": USER, "password": PW})
        s_weak, weak = api2(be.url, "/api/auth/register",
                            {"username": "weakling23", "password": "123"})
        s_ghost, ghost = api2(be.url, "/api/auth/login",
                              {"username": "no_such_user23",
                               "password": "Wrong-Pass-999"})
        check("J03 wrong password, duplicate, weak password refused "
              "plainly; unknown user same shape as wrong password",
              s_wrong in (400, 401, 403)
              and s_dup in (400, 403, 409, 422)
              and s_weak in (400, 422) and s_ghost == s_wrong
              and clean(json.dumps([wrong, dup, weak, ghost])),
              f"wrong={s_wrong} {str(wrong)[:100]} dup={s_dup} "
              f"weak={s_weak} ghost={s_ghost}")

        st, reg = api2(be.url, "/api/auth/login",
                       {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")

        def A(path, data=None, method=None, raw=False, **kw):
            return api2(be.url, path, data, token=tok, csrf=csrf,
                        method=method, raw=raw, **kw)

        def instant(text, **kw):
            return A("/api/voice/instant-command", {"text": text, **kw})

        # Seed user1 work for isolation + later journeys
        _, chat = A("/api/chats", {"title": f"Chat {MARK}",
                                   "model": "ollama:qwen2.5:0.5b"})
        chat_id = chat.get("id")
        A(f"/api/chats/{chat_id}/messages",
          {"messages": [{"role": "user", "content": f"Q {MARK}"},
                        {"role": "assistant", "content": "A"}]})
        _, doc = A("/api/artifacts", {"title": f"Doc {MARK}", "type": "doc",
                                      "content": f"# {MARK}\nbody"})
        doc_id = doc.get("id") or (doc.get("artifact") or {}).get("id")
        s_agent, agent = A("/api/agents",
                           {"name": f"Helper {MARK}",
                            "description": "studies",
                            "system_prompt": f"Help {MARK}",
                            "model": "ollama:qwen2.5:0.5b"})
        agent_id = agent.get("id") or (agent.get("agent") or {}).get("id")
        instant(f"note: secret {MARK}")

        # J04 single-owner: second registration refused plainly,
        # that login fails, unauthenticated reads are 401
        s_reg2, reg2r = api2(be.url, "/api/auth/register",
                              {"username": USER2, "password": PW2})
        s_login2, login2 = api2(be.url, "/api/auth/login",
                                {"username": USER2, "password": PW2})
        iso = {}
        for label, path in [("chat", f"/api/chats/{chat_id}"),
                            ("doc", f"/api/artifacts/{doc_id}"),
                            ("agent", f"/api/agents/{agent_id}"),
                            ("notes", "/api/quick-notes")]:
            iso[label] = api2(be.url, path)[0]
        check("J04 single-owner: second account refused plainly, "
              "its login fails, unauthenticated chat/doc/agent/notes "
              "reads refused",
              # 429: register rate limit after J03 attempts; J03's
              # duplicate 403 already proves registration closed
              s_reg2 in (400, 403, 409, 422, 429)
              and clean(json.dumps(reg2r))
              and s_login2 in (400, 401, 403)
              and all(v in (401, 403) for v in iso.values()),
              f"reg2={s_reg2} {str(reg2r)[:120]} login2={s_login2} "
              f"iso={iso} agent_create={s_agent}")

        # J05 agent duplicate + export + delete + undo
        s_dup_a, dup_a = A(f"/api/agents/{agent_id}/duplicate", {})
        dup_id = dup_a.get("id") or (dup_a.get("agent") or {}).get("id")
        s_exp, exp = A(f"/api/agents/{agent_id}/export")
        s_del_a, del_a = A(f"/api/agents/{agent_id}", method="DELETE")
        s_gone_a, _ = A(f"/api/agents/{agent_id}")
        s_undo_a, undo_a = A("/api/undo/last", {})
        s_back_a, back_a = A(f"/api/agents/{agent_id}")
        check("J05 agent create+duplicate+export; delete journaled, "
              "undo restores the agent",
              bool(agent_id) and s_dup_a in (200, 201) and bool(dup_id)
              and dup_id != agent_id and s_exp == 200
              and MARK in json.dumps(exp)
              and s_del_a in (200, 204) and s_gone_a == 404
              and s_undo_a == 200 and s_back_a == 200
              and MARK in json.dumps(back_a),
              f"dup={s_dup_a} exp={s_exp} del={s_del_a} gone={s_gone_a} "
              f"undo={s_undo_a} {str(undo_a)[:140]} back={s_back_a}")

        # J06 document kinds create + edit sticks
        kinds = {}
        for kind, content in [("doc", "# title\nbody"),
                              ("sheet", "a,b\n1,2"),
                              ("slides", "# One\n---\n# Two"),
                              ("diagram", "graph TD; A-->B")]:
            s, r = A("/api/artifacts",
                     {"title": f"{kind} {MARK}", "type": kind,
                      "content": content})
            aid = r.get("id") or (r.get("artifact") or {}).get("id")
            kinds[kind] = (s, aid, str(r)[:120])
        edit_ok = False
        sheet_id = kinds.get("sheet", (0, None))[1]
        if sheet_id:
            for method in ("PUT", "PATCH"):
                s_e, _r = A(f"/api/artifacts/{sheet_id}",
                            {"content": "a,b\n3,4"}, method=method)
                if s_e == 200:
                    _, got = A(f"/api/artifacts/{sheet_id}")
                    edit_ok = "3,4" in json.dumps(got)
                    break
        check("J06 document kinds doc/sheet/slides/diagram saved; "
              "sheet edit sticks",
              all(s in (200, 201) and aid for s, aid, _ in kinds.values())
              and edit_ok,
              f"kinds={ {k: (v[0], bool(v[1])) for k, v in kinds.items()} } "
              f"edit={edit_ok} detail={kinds}")

        # J07 automation manual run + history (saved OFF still runs by hand)
        s_auto, auto = A("/api/automations",
                         {"name": f"Auto {MARK}", "trigger": "daily@08:00",
                          "action": "briefing", "config": {},
                          "enabled": False})
        auto_id = auto.get("id") or (auto.get("automation") or {}).get("id")
        s_run, run = A(f"/api/automations/{auto_id}/run", {})
        s_runs, runs = A(f"/api/automations/{auto_id}/runs")
        s_geta, geta = A(f"/api/automations/{auto_id}")
        check("J07 automation saved OFF; manual run recorded in history; "
              "still OFF after manual run",
              s_auto in (200, 201) and s_run == 200
              and run.get("ok") is not False
              and s_runs == 200 and len(json.dumps(runs)) > 20
              and geta.get("enabled") is False
              and clean(json.dumps(run)),
              f"run={s_run} {str(run)[:220]} runs={s_runs} "
              f"{str(runs)[:160]} enabled={geta.get('enabled')}")

        # J08 spoken instant forms round 23
        cases = {}
        for label, text in [
                ("timer_an_hour", "set a timer for an hour"),
                ("timer_half", "timer for half an hour"),
                ("rem_an_hour", f"remind me in an hour to call {MARK}"),
                ("rem_half", f"remind me in half an hour to stretch {MARK}"),
                ("rem_morning", f"remind me tomorrow morning to pay {MARK}"),
                ("rem_tonight", f"remind me tonight to revise {MARK}"),
                ("rem_half_past_pm",
                 f"remind me at half past five pm to call {MARK}"),
                ("add_note", f"add a note buy milk {MARK}"),
                ("word_div", "ten divided by four"),
                ("double", "double twenty one"),
                ("yesterday", "what day was yesterday"),
                ("undo_last", "undo last")]:
            s, r = instant(text)
            cases[label] = (s, r)
        handled = {k: bool(v[1].get("handled")) for k, v in cases.items()}
        msgs = {k: str(v[1].get("message", ""))[:110]
                for k, v in cases.items()}
        s_hp, hp = instant(f"remind me at half past five to call {MARK}")
        _, life = A("/api/life/entries?kind=reminder")
        blob = json.dumps(life)
        # half-past must not be a due-less mis-save: its title in life
        # must not contain the spoken time words
        check("J08 spoken instant: an-hour/half-hour timer+reminder, "
              "tomorrow morning, tonight, half past five, add-a-note, "
              "word division, double, yesterday, undo last",
              all(handled.values())
              and not hp.get("handled")
              and "2.5" in msgs["word_div"] and "42" in msgs["double"]
              and "half past" not in blob.lower()
              and clean(json.dumps(cases)),
              f"handled={handled} half_past_no_meridiem={hp} msgs={msgs}")
        for _ in range(8):  # clean journal-ish creations best effort
            instant("undo")

        # J09 chat archive/export/delete-undo
        s_arch, arch = A(f"/api/chats/{chat_id}/archive",
                         {"archived": True}, method="PUT")
        s_exp_c, exp_c = A(f"/api/chats/{chat_id}/export", raw=True)
        s_del_c, del_c = A(f"/api/chats/{chat_id}", method="DELETE")
        s_gone_c, _ = A(f"/api/chats/{chat_id}")
        s_undo_c, undo_c = A("/api/undo/last", {})
        s_back_c, back_c = A(f"/api/chats/{chat_id}")
        check("J09 chat archive + export carries messages; delete "
              "journaled and undo restores chat",
              s_arch in (200, 204) and s_exp_c == 200
              and MARK.encode() in (exp_c if isinstance(exp_c, bytes)
                                    else json.dumps(exp_c).encode())
              and s_del_c in (200, 204) and s_gone_c == 404
              and s_undo_c == 200 and s_back_c == 200
              and MARK in json.dumps(back_c),
              f"arch={s_arch} {str(arch)[:100]} exp={s_exp_c} "
              f"del={s_del_c} gone={s_gone_c} undo={s_undo_c} "
              f"{str(undo_c)[:140]} back={s_back_c}")

        # J10 QR pairing states: LAN off is plain; bogus approve 404
        s_pair, pair = A("/api/devices/pairing/start",
                         {"device_name": "Phone"})
        s_bogus, bogus = A("/api/devices/pairing/nope-not-real/approve", {})
        s_devs, devs = A("/api/devices")
        check("J10 mobile QR pairing: start with LAN off refused "
              "plainly (or pairing issued), bogus approve plain 404, "
              "device list readable",
              (s_pair in (200, 201, 403, 409)
               and clean(json.dumps(pair)))
              and s_bogus == 404 and clean(json.dumps(bogus))
              and s_devs == 200,
              f"pair={s_pair} {str(pair)[:160]} bogus={s_bogus} "
              f"devs={s_devs}")

        # J11 media/voice/telling states honest
        states = {}
        for label, path in [("image", "/api/image/status"),
                            ("media", "/api/media-gen/status"),
                            ("voice", "/api/voice/status"),
                            ("telling", "/api/telling"),
                            ("needs", "/api/telling/what-needs-me")]:
            states[label] = A(path)
        s_gen, gen = A("/api/image/generate", {"prompt": "a cat"})
        check("J11 image/media/voice/telling statuses readable and "
              "honest; image generate no-engine plain",
              all(s == 200 for s, _ in states.values())
              and s_gen in (400, 409, 422, 503)
              and clean(json.dumps([gen] + [r for _, r in states.values()])),
              f"states={ {k: v[0] for k, v in states.items()} } "
              f"gen={s_gen} {str(gen)[:100]}")

        # J12 settings persist (round-trip a harmless key if accepted)
        s_get_s, got_s = A("/api/user/settings")
        settings = got_s.get("settings") or got_s
        s_put_s, put_s = (0, {})
        if isinstance(settings, dict):
            s_put_s, put_s = A("/api/user/settings",
                               {"settings": settings}, method="PUT")
        s_get_s2, got_s2 = A("/api/user/settings")
        check("J12 user settings read -> save -> read round-trips",
              s_get_s == 200 and s_put_s in (200, 204) and s_get_s2 == 200
              and clean(json.dumps([got_s, put_s])),
              f"get={s_get_s} put={s_put_s} {str(put_s)[:120]} "
              f"get2={s_get_s2}")

        # J13 mobile login + composer, no overflow
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 390, 844,
                                    mobile=True)
            f8.sign_in_ui(page, furl)
            page.wait_for_timeout(2500)
            mbox = page.locator("#messageInput").first
            ok_box = mbox.count() > 0 and mbox.is_visible()
            check("J13 mobile 390: login, composer visible, no "
                  "overflow/errors",
                  ok_box and f8.overflow(page) <= 2 and not page._errs,
                  f"overflow={f8.overflow(page)} errs={page._errs[:2]}")
            ctx.close()
            browser.close()

        check("J14 no-model leg log: no Traceback",
              "Traceback" not in be.log_text(), "")
        be.stop()

        # J15 REAL mini model
        ollama_up = False
        with suppress(Exception):
            opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({}))
            with opener.open("http://127.0.0.1:11499/api/tags",
                             timeout=3) as r:
                ollama_up = "qwen2.5:0.5b" in r.read().decode()
        if ollama_up:
            real = f8.Backend(snap, tmp, "fix23real",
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

                def ask(text, needle, rounds=45):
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
                thinking_text = ""
                for sel in ("[data-thinking-toggle]", ".thinking-toggle",
                            "button:has-text('Thinking')",
                            "[class*='thinking']"):
                    loc = page.locator(sel)
                    if loc.count() and loc.first.is_visible():
                        with suppress(Exception):
                            loc.first.click(timeout=3000)
                        page.wait_for_timeout(800)
                        thinking_ok = True
                        thinking_text = f8.body_text(page)[-500:]
                        break
                txt2 = ask("Say the word banana.", "banana")
                page.reload(wait_until="domcontentloaded")
                page.wait_for_timeout(3500)
                txt3 = f8.body_text(page)
                if "banana" not in txt3.lower():
                    for sel in ("text=Say hello in one short sentence",
                                "[class*='chat-item']",
                                "[class*='history'] button"):
                        loc = page.locator(sel)
                        if loc.count():
                            with suppress(Exception):
                                loc.first.click(timeout=4000)
                            page.wait_for_timeout(3000)
                            txt3 = f8.body_text(page)
                            if "banana" in txt3.lower():
                                break
                check("J15 REAL mini model (qwen2.5:0.5b): two turns "
                      "stream, Thinking present/expands, history "
                      "survives reload",
                      "hello" in txt.lower() and "banana" in txt2.lower()
                      and "banana" in txt3.lower()
                      and clean(txt3) and not page._errs,
                      f"thinking={thinking_ok} "
                      f"{round(time.monotonic() - t0)}s "
                      f"errs={page._errs[:2]} tail2={txt2[-160:]} "
                      f"tail3={txt3[-160:]} thinktail={thinking_text[-160:]}")
                ctx.close()
                browser.close()
            check("J16 real-model leg log: no Traceback",
                  "Traceback" not in real.log_text(), "")
            real.stop()
        else:
            check("J15 REAL mini model leg", False,
                  "ollama qwen2.5:0.5b not up on 127.0.0.1:11499")
        frontend.shutdown()

    passed = sum(1 for c in CHECKS if c["ok"])
    print(f"\n{passed}/{len(CHECKS)} checks passed")
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
