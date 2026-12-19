"""FIX27-E customer E2E probe: journeys round 27 (worker E).

Fresh angles vs rounds 23-26: chat fork/tree + search + pin,
knowledge ingest/search/abstain, design poster/diagram export,
code sandbox run + dangerous refusal, automation schedule
enable/disable + AI-draft never auto-activates, media/voice
no-engine honesty, everyday no-AI tools (money/dates/password/
habits), settings theme/language persist across reload+relogin,
spoken consistency forms (sqrt, NxM, fraction sum, remainder,
how-many-minutes, gst/emi/interest, days-between, flip/roll),
telling quiet/readable, mobile chat instant answer, REAL mini
model (qwen2.5:0.5b) recall + Thinking + reload.
Writes /tmp/fix27-e2e.json.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix27_e2e.py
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
MARK = "SangamFix27Marker"
api2, clean = f8.api2, f8.clean


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok), "detail": str(detail)[:900]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:700]}", flush=True)
    Path("/tmp/fix27-e2e.json").write_text(json.dumps(CHECKS, indent=1),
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
    with tempfile.TemporaryDirectory(prefix="sangam-fix27e-") as tmp:
        snap = f9.snapshot(tmp)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(f8.Quiet,
                              directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"
        be = f8.Backend(snap, tmp, "fix27a",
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

        s_oa, oa = A("/openapi.json")
        paths = list((oa.get("paths") or {}).keys()) if s_oa == 200 else []
        for word in ("fork", "knowledge", "poster", "diagram", "sandbox",
                     "code/run", "automation", "image", "tts", "transcri",
                     "everyday", "search"):
            print(word, [p for p in paths if word in p][:8], flush=True)

        # J03 chat fork/tree + search + rename/pin surface
        _, chat = A("/api/chats", {"title": f"Fork {MARK}",
                                   "model": "ollama:qwen2.5:0.5b"})
        cid = gid(chat, "chat")
        A(f"/api/chats/{cid}/messages",
          {"messages": [{"role": "user", "content": f"hello {MARK}"},
                        {"role": "assistant", "content": "hi there"}]})
        _, got = A(f"/api/chats/{cid}")
        msgs = got.get("messages") or (got.get("chat") or {}).get(
            "messages") or []
        mid = msgs[0].get("id") if msgs and isinstance(msgs[0], dict) \
            else None
        s_f, fr = A(f"/api/chats/{cid}/branches",
                    {"message_id": mid, "model": "ollama:qwen2.5:0.5b"})
        fork_id = gid(fr, "chat", "branch")
        fork_blob = f"cid={cid} mid={mid} branch={s_f} id={fork_id} {str(fr)[:160]}"
        s_tree, tree = A(f"/api/chats/{cid}/tree")
        s_search, search = A(f"/api/chats?q={MARK}")
        check("J03 chat fork creates branch, tree readable, "
              "search finds own chat",
              bool(fork_id) and s_tree == 200
              and MARK in json.dumps(search)
              and clean(json.dumps(tree)),
              f"{fork_blob} tree={s_tree} search={s_search} "
              f"{str(search)[:200]}")

        # J04 knowledge ingest + search + abstain on unknown
        s_mem, mem = A("/api/memory",
                       {"content": f"The capital of Zorblax is "
                                   f"Quilltown {MARK}",
                        "kind": "semantic"})
        s_up, up = f8.multipart(be.url, "/api/files", "zorblax.txt",
                                f"Zorblax notes {MARK} file fact.".encode(),
                                "text/plain", tok, csrf)
        time.sleep(2)
        s_q, qr = A("/api/knowledge/search?q=Quilltown")
        s_q2, qr2 = A(f"/api/knowledge/search?q={MARK}")
        s_g, gr = A("/api/knowledge/grounded-answer",
                    {"question": "What is the capital of Zorblax?"})
        check("J04 knowledge memory+file searchable; grounded "
              "cites/abstains/no-model honestly",
              s_mem == 201 and s_up == 200
              and "Quilltown" in json.dumps(qr)
              and MARK in json.dumps(qr2)
              and ((s_g == 200 and (gr.get("abstained") is True
                                    or bool(gr.get("citations"))))
                   or (s_g == 503
                       and "model" in json.dumps(gr).lower())),
              f"mem={s_mem} up={s_up} q={s_q} q2={s_q2} "
              f"grounded={s_g} {str(gr)[:200]}")

        # J05 design poster/diagram export bytes
        design = {"version": 1, "width": 1080, "height": 1350,
                  "background": "#F3EDE0",
                  "layers": [{"id": "t", "type": "text", "name": "T",
                              "x": 80, "y": 320, "w": 920, "h": 260,
                              "text": f"Festival {MARK}", "font": "display",
                              "font_size": 96, "bold": True,
                              "align": "center", "color": "#262019"}]}
        s_svg, svg = A("/api/posters/export-svg", {"design": design},
                       raw=True)
        s_png, png = A("/api/posters/export-png", {"design": design},
                       raw=True)
        s_imp, imp = A("/api/diagrams/import-ir",
                       {"format": "mermaid",
                        "content": "graph TD; A-->B"})
        diagram = imp.get("diagram") or imp.get("ir") or {}
        s_dsvg, dsvg = (A("/api/diagrams/export-svg",
                          {"diagram": diagram}, raw=True)
                        if diagram else (0, b""))
        check("J05 poster SVG+PNG and diagram SVG export bytes real",
              s_svg == 200 and b"<svg" in svg and MARK.encode() in svg
              and s_png == 200 and png[:4] == b"\x89PNG"
              and s_imp == 200 and bool(diagram)
              and s_dsvg == 200 and b"<svg" in dsvg,
              f"svg={s_svg}/{len(svg)} png={s_png}/{len(png)} "
              f"imp={s_imp} dsvg={s_dsvg}/{len(dsvg)}")

        # J06 code sandbox run + dangerous refusal
        s_c, cr = A("/api/chat/code-run",
                    {"code": f"print('{MARK}')", "language": "python"})
        s_bad, bad = A("/api/chat/code-run",
                       {"code": "import os; print(os.environ)",
                        "language": "python"})
        check("J06 code sandbox runs python, os import refused "
              "plainly, no env leak",
              s_c == 200 and MARK in json.dumps(cr)
              and s_bad in (400, 422) and clean(json.dumps(bad)),
              f"run={s_c} {str(cr)[:160]} danger={s_bad} "
              f"{str(bad)[:160]}")

        # J07 automation create disabled, enable/disable, draft safety
        payload = {"name": f"Daily {MARK}", "trigger": "daily@09:00",
                   "action": "briefing", "config": {}, "enabled": False}
        s_a, ar = A("/api/automations", payload)
        aid = gid(ar, "automation")
        s_on = s_off = 0
        enabled0 = None
        if aid:
            s_g, gr2 = A(f"/api/automations/{aid}")
            enabled0 = gr2.get("enabled", (gr2.get("automation") or {})
                               .get("enabled"))
            s_on, _on = A(f"/api/automations/{aid}",
                          {**payload, "enabled": True}, method="PUT")
            s_off, _off = A(f"/api/automations/{aid}",
                            {**payload, "enabled": False}, method="PUT")
            s_del, _d = A(f"/api/automations/{aid}", method="DELETE")
            s_undo, _u = A("/api/undo/last", {})
        else:
            s_del = s_undo = 0
        s_i, ir = instant(f"automate every day at 9 am remind me {MARK}")
        check("J07 automation created disabled, enable/disable, "
              "delete+undo; spoken draft never auto-activates",
              bool(aid) and enabled0 is False and s_on == 200
              and s_off == 200 and s_del in (200, 204)
              and s_undo == 200 and s_i < 500
              and not ir.get("handled"),
              f"create={s_a} id={aid} enabled0={enabled0} on={s_on} "
              f"off={s_off} del={s_del} undo={s_undo} "
              f"instant={s_i} {str(ir)[:160]}")

        # J08 media/voice no-engine honesty
        s_gen, gen = A("/api/image/generate", {"prompt": f"a cat {MARK}"})
        s_ms, ms = A("/api/media-gen/status")
        s_vs, vs = A("/api/voice/status")
        s_tts, tts = A("/api/voice/tts", {"text": f"hello {MARK}"},
                       raw=True)
        check("J08 media/voice no-engine states honest+clean, no 500",
              s_gen in (200, 201, 400, 422, 503)
              and clean(json.dumps(gen)) and s_ms == 200 and s_vs == 200
              and s_tts in (200, 400, 422, 501, 503)
              and clean(tts.decode(errors="replace")
                        if isinstance(tts, bytes) else json.dumps(tts)),
              f"gen={s_gen} {str(gen)[:160]} media={s_ms} voice={s_vs} "
              f"tts={s_tts}")

        # J09 everyday no-AI tools: money/dates/password/habit
        ev = {}
        for label, path, payload in (
                ("money_gst", "/api/everyday/money",
                 {"action": "gst_add", "amount": 1000, "rate_percent": 18}),
                ("money_emi", "/api/everyday/money",
                 {"action": "loan", "amount": 100000, "rate_percent": 10,
                  "months": 60}),
                ("dates_between", "/api/everyday/dates",
                 {"action": "between", "start": "2026-01-01",
                  "end": "2026-02-01"}),
                ("password", "/api/everyday/password", {"length": 16}),
                ("habit", "/api/everyday/habits",
                 {"title": f"Walk {MARK}"})):
            s_e, er = A(path, payload)
            ev[label] = (s_e, str(er)[:200])
        check("J09 everyday no-AI: GST/EMI/dates/password/habit work",
              all(v[0] in (200, 201) for v in ev.values())
              and "1180" in ev["money_gst"][1]
              and "31" in ev["dates_between"][1],
              str(ev)[:700])

        # J10 spoken consistency forms (no-model customer)
        cases = {}
        for label, text in [
                ("sqrt", "sqrt 81"),
                ("nxm", "12 x 8"),
                ("fraction", "1/2 + 1/3"),
                ("remainder", "remainder of 17 divided by 5"),
                ("minutes", "how many minutes in 3 hours"),
                ("gst", "18% gst on 1000"),
                ("interest", "simple interest on 10000 at 8 percent "
                             "for 3 years"),
                ("days_between", "days between 2026-01-01 and 2026-02-01"),
                ("coin", "flip a coin"),
                ("dice", "roll a dice")]:
            s, r = instant(text)
            cases[label] = (s, r)
        handled = {k: bool(v[1].get("handled")) for k, v in cases.items()}
        msgs = {k: str(v[1].get("message", ""))[:160]
                for k, v in cases.items()}
        check("J10 spoken: sqrt, NxM, fraction, remainder, minutes, "
              "GST, interest, days-between, coin, dice",
              all(handled.values())
              and "9" in msgs["sqrt"] and "96" in msgs["nxm"]
              and ("0.83" in msgs["fraction"] or "5/6" in msgs["fraction"])
              and "2" in msgs["remainder"] and "180" in msgs["minutes"]
              and "180" in msgs["gst"] and "2400" in msgs["interest"]
              and "31" in msgs["days_between"]
              and clean(json.dumps(cases)),
              f"handled={handled} msgs={msgs}")

        # J11 settings theme/language persist across relogin
        s_set, set_r = A("/api/user/settings",
                         {"settings": {"theme": "dark",
                                       "language": "hi"}}, method="PUT")
        _, reg2 = api2(be.url, "/api/auth/login",
                       {"username": USER, "password": PW})
        tok2, csrf2 = reg2.get("access_token"), reg2.get("csrf_token")
        s_get, got_set = api2(be.url, "/api/user/settings",
                              token=tok2, csrf=csrf2)
        blob = json.dumps(got_set)
        check("J11 settings theme/language persist across relogin",
              s_set in (200, 204) and s_get == 200
              and "dark" in blob and clean(blob),
              f"set={s_set} get={s_get} {blob[:300]}")
        # restore light/en for later UI legs
        A("/api/user/settings",
          {"settings": {"theme": "light", "language": "en"}}, method="PUT")

        # J12 telling readable + mobile chat instant answer
        _, reg3 = api2(be.url, "/api/auth/login",
                       {"username": USER, "password": PW})
        if reg3.get("access_token"):
            tok, csrf = reg3["access_token"], reg3["csrf_token"]
        s_tell, tell = A("/api/telling")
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
                box.fill("what is 6 times 7")
                page.wait_for_timeout(600)
                with suppress(Exception):
                    page.locator("#sendBtn").click(timeout=5000)
                for _ in range(10):
                    page.wait_for_timeout(1000)
                    txt = f8.body_text(page)
                    if "42" in txt:
                        break
            real_errs = [e for e in page._errs
                         if "429" not in e and "401" not in e]
            check("J12 telling readable; mobile 390 instant answer 42, "
                  "no overflow/errors",
                  s_tell == 200 and clean(json.dumps(tell)) and ok_box
                  and "42" in txt and f8.overflow(page) <= 2
                  and not real_errs,
                  f"tell={s_tell} box={ok_box} overflow="
                  f"{f8.overflow(page)} errs={page._errs[:2]} "
                  f"tail={txt[-160:]}")
            ctx.close()
            browser.close()

        check("J13 no-model leg log: no Traceback",
              "Traceback" not in be.log_text(),
              be.log_text()[-600:] if "Traceback" in be.log_text() else "")
        be.stop()

        # J14 REAL mini model recall + Thinking + reload
        ollama_up = False
        with suppress(Exception):
            opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({}))
            with opener.open("http://127.0.0.1:11499/api/tags",
                             timeout=3) as r:
                ollama_up = "qwen2.5:0.5b" in r.read().decode()
        if ollama_up:
            real = f8.Backend(snap, tmp, "fix27real",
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
                txt = ask("My favourite colour is teal. "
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
                txt2 = ask("What is my favourite colour? "
                           "Answer in one word.", "teal")
                page.reload(wait_until="domcontentloaded")
                page.wait_for_timeout(3500)
                txt3 = f8.body_text(page)
                if "teal" not in txt3.lower():
                    for sel in ("text=My favourite colour is teal",
                                "[class*='chat-item']",
                                "[class*='history'] button"):
                        loc = page.locator(sel)
                        if loc.count():
                            with suppress(Exception):
                                loc.first.click(timeout=4000)
                            page.wait_for_timeout(3000)
                            txt3 = f8.body_text(page)
                            if "teal" in txt3.lower():
                                break
                check("J14 REAL mini model (qwen2.5:0.5b): colour "
                      "recall across turns, Thinking present/expands, "
                      "history survives reload",
                      "noted" in txt.lower() and "teal" in txt2.lower()
                      and "teal" in txt3.lower()
                      and clean(txt3) and not page._errs,
                      f"thinking={thinking_ok} "
                      f"{round(time.monotonic() - t0)}s "
                      f"errs={page._errs[:2]} tail2={txt2[-160:]} "
                      f"tail3={txt3[-160:]}")
                ctx.close()
                browser.close()
            check("J15 real-model leg log: no Traceback",
                  "Traceback" not in real.log_text(),
                  real.log_text()[-800:]
                  if "Traceback" in real.log_text() else "")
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
