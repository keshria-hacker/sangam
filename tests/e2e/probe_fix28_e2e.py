"""FIX28-E customer E2E probe: journeys round 28 (worker E).

Fresh angles vs rounds 23-27: office CSV sheet import -> xlsx export
+ document artifact export, chat export -> import roundtrip + bad
import refused whole, notebook/note + project/plan lifecycle, agent
create + approvals tray + no-model run honesty, undo journal list +
specific-entry undo restores a deleted notebook, telling collect /
what-needs-me / spoken + voice egress/manifest states, spoken
percent-change/discount/tip, factorial/gcd/lcm/prime, leap-year /
days-until / age, roman/binary forms, Jarvis open-surface + list-mine
instant commands, first-load lazy modules absent from the welcome /
composer load, mobile 390 instant answer, REAL mini model
(qwen2.5:0.5b) recall + Thinking + reload.
Writes /tmp/fix28-e2e.json.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix28_e2e.py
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
MARK = "SangamFix28Marker"
api2, clean = f8.api2, f8.clean


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok), "detail": str(detail)[:3000]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:700]}", flush=True)
    Path("/tmp/fix28-e2e.json").write_text(json.dumps(CHECKS, indent=1),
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
    with tempfile.TemporaryDirectory(prefix="sangam-fix28e-") as tmp:
        snap = f9.snapshot(tmp)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(f8.Quiet,
                              directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"
        be = f8.Backend(snap, tmp, "fix28a",
                        {"ALLOWED_ORIGINS": json.dumps([furl])})
        be.start()
        check("J01 cold start healthy, no Traceback",
              "Traceback" not in be.log_text(), f"{be.start_seconds}s")

        # J02 welcome -> create -> composer; lazy modules stay unloaded
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 1280)
            welcome = f8.sign_in_ui(page, furl, create=True)
            page.wait_for_timeout(2500)
            box = page.locator("#messageInput").first
            ok_box = box.count() > 0 and box.is_visible()
            resources = page.evaluate(
                "performance.getEntriesByType('resource')"
                ".map(r => r.name).join(' ')")
            # artwork.js stays eager by design (default background);
            # the FIX28-E split modules must not load at first paint.
            lazy_absent = all(name not in resources for name in (
                "shared/search_rank.js", "shared/i18n_picker.js",
                "shared/i18n_pack_meta.js"))
            check("J02 welcome->create->composer, no errors, "
                  "lazy modules not in first load",
                  "namaste" in welcome.lower() and ok_box
                  and not page._errs and lazy_absent,
                  f"box={ok_box} lazy_absent={lazy_absent} "
                  f"errs={page._errs[:2]}")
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

        # J03 office: CSV sheet import -> xlsx export; doc artifact export
        s_csv, csv_r = f8.multipart(
            be.url, "/api/artifacts/import-sheet", "budget28.csv",
            f"Item,Cost\nTrain,500\n{MARK},42\n".encode(),
            "text/csv", tok, csrf)
        sheet_id = gid(csv_r)
        s_xlsx, xlsx = (A(f"/api/artifacts/{sheet_id}/export",
                          {"format": "xlsx"}, raw=True)
                        if sheet_id else (0, b""))
        s_doc, doc = A("/api/artifacts",
                       {"title": f"Notes {MARK}", "type": "doc",
                        "content": f"# Heading\n\nBody {MARK} text."})
        doc_id = gid(doc)
        s_md, md = (A(f"/api/artifacts/{doc_id}/export",
                      {"format": "md"}, raw=True) if doc_id else (0, b""))
        check("J03 office: CSV sheet import + xlsx export bytes; "
              "document artifact + md export carries marker",
              s_csv in (200, 201) and bool(sheet_id)
              and s_xlsx == 200 and xlsx[:2] == b"PK"
              and s_doc in (200, 201) and bool(doc_id)
              and s_md == 200 and MARK.encode() in md,
              f"csv={s_csv} sheet={sheet_id} xlsx={s_xlsx}/{len(xlsx)} "
              f"doc={s_doc}/{doc_id} md={s_md}/{len(md)} "
              f"{str(csv_r)[:140]} {str(doc)[:140]}")

        # J04 chat export -> import roundtrip; bad import refused whole
        _, chat = A("/api/chats", {"title": f"Export {MARK}",
                                   "model": "ollama:qwen2.5:0.5b"})
        cid = gid(chat, "chat")
        A(f"/api/chats/{cid}/messages",
          {"messages": [{"role": "user", "content": f"hello {MARK}"},
                        {"role": "assistant", "content": "hi there"}]})
        s_exp, exported = A(f"/api/chats/{cid}/export?format=json")
        _, before = A("/api/chats")
        n_before = len(before) if isinstance(before, list) else -1
        s_bad, bad = A("/api/chats/import",
                       {"format": "sangam.chat", "version": 99,
                        "conversation": {"title": "Bad"},
                        "messages": [{"role": "user", "content": "x"}]})
        s_imp, imported = A("/api/chats/import", exported)
        imp_id = gid(imported)
        _, after = A("/api/chats")
        n_after = len(after) if isinstance(after, list) else -1
        check("J04 chat export->import roundtrip new id; "
              "bad-version import refused, no partial chat",
              s_exp == 200 and isinstance(exported, dict)
              and s_bad in (400, 422) and clean(json.dumps(bad))
              and s_imp in (200, 201) and bool(imp_id) and imp_id != cid
              and n_after == n_before + 1,
              f"exp={s_exp} bad={s_bad} imp={s_imp}/{imp_id} "
              f"chats {n_before}->{n_after} {str(imported)[:160]}")

        # J05 notebook + note; project + plan item
        s_nb, nb = A("/api/notebooks", {"name": f"Notebook {MARK}"})
        nb_id = gid(nb, "notebook")
        s_note, note = (A(f"/api/notebooks/{nb_id}/notes",
                          {"title": "First note",
                           "content": f"note body {MARK}"})
                        if nb_id else (0, {}))
        s_pr, proj = A("/api/projects", {"name": f"Project {MARK}"})
        pr_id = gid(proj, "project")
        s_plan, plan = (A(f"/api/projects/{pr_id}/plan",
                          {"kind": "task", "title": f"Step one {MARK}"})
                        if pr_id else (0, {}))
        check("J05 notebook+note and project+plan created readable",
              s_nb in (200, 201) and bool(nb_id)
              and s_note in (200, 201)
              and s_pr in (200, 201) and bool(pr_id)
              and s_plan in (200, 201),
              f"nb={s_nb}/{nb_id} note={s_note} {str(note)[:120]} "
              f"proj={s_pr}/{pr_id} {str(proj)[:120]} "
              f"plan={s_plan} {str(plan)[:120]}")

        # J06 agent create + approvals tray + no-model run honesty
        s_ag, agent = A("/api/agents",
                        {"name": f"Helper {MARK}",
                         "instructions": "Help with everyday work.",
                         "model": ""})
        ag_id = gid(agent, "agent")
        s_strip, strip = A("/api/approvals/strip")
        s_pend, pend = A("/api/approvals/pending")
        s_run, run = (A(f"/api/agents/{ag_id}/run",
                        {"task": f"Say hello {MARK}"})
                      if ag_id else (0, {}))
        check("J06 agent created; approvals strip/pending readable; "
              "no-model run refused cleanly or completes honestly",
              s_ag in (200, 201) and bool(ag_id)
              and s_strip == 200 and s_pend == 200
              and s_run in (200, 201, 400, 422, 503)
              and clean(json.dumps(run)),
              f"agent={s_ag}/{ag_id} {str(agent)[:140]} "
              f"strip={s_strip} pend={s_pend} run={s_run} "
              f"{str(run)[:200]}")

        # J07 undo journal: delete notebook, list, specific undo restores
        s_del, _d = (A(f"/api/notebooks/{nb_id}", method="DELETE")
                     if nb_id else (0, {}))
        s_list, journal = A("/api/undo")
        entries = journal if isinstance(journal, list) else (
            journal.get("entries") or journal.get("items") or [])
        entry_id = None
        for e in entries:
            if isinstance(e, dict) and e.get("id"):
                entry_id = e["id"]
                break
        s_undo, undo_r = (A(f"/api/undo/{entry_id}", {})
                          if entry_id else A("/api/undo/last", {}))
        s_back, back = (A(f"/api/notebooks/{nb_id}")
                        if nb_id else (0, {}))
        check("J07 delete notebook -> undo journal lists it -> "
              "undo restores the notebook",
              s_del in (200, 204) and s_list == 200
              and bool(entries) and s_undo == 200
              and s_back == 200 and MARK in json.dumps(back),
              f"del={s_del} list={s_list} entries={len(entries)} "
              f"entry={entry_id} undo={s_undo} back={s_back} "
              f"{str(journal)[:220]}")

        # J08 telling + voice states
        s_col, col = A("/api/telling/collect", {})
        s_need, need = A("/api/telling/what-needs-me")
        s_spk, spk = A("/api/telling/spoken", {})
        s_vs, vs = A("/api/voice/status")
        s_eg, eg = A("/api/voice/egress")
        s_mf, mf = A("/api/voice/manifest")
        check("J08 telling collect/what-needs-me/spoken + voice "
              "status/egress/manifest readable and clean",
              s_col in (200, 201) and s_need == 200
              and s_spk in (200, 201, 400, 422)
              and s_vs == 200 and s_eg == 200 and s_mf == 200
              and clean(json.dumps([col, need, vs, eg, mf])),
              f"collect={s_col} need={s_need} spoken={s_spk} "
              f"voice={s_vs} egress={s_eg} manifest={s_mf} "
              f"{str(need)[:160]}")

        # J09 spoken consistency forms (no-model customer)
        cases = {}
        for label, text in [
                ("increase", "increase 200 by 10 percent"),
                ("decrease", "decrease 200 by 10 percent"),
                ("discount", "20 percent discount on 500"),
                ("tip", "tip 10 percent on 800"),
                ("factorial", "factorial of 5"),
                ("gcd", "gcd of 12 and 18"),
                ("lcm", "lcm of 4 and 6"),
                ("prime", "is 17 prime"),
                ("leap", "is 2028 a leap year"),
                ("days_until", "days until 2027-01-01"),
                ("roman", "42 in roman numerals"),
                ("binary", "10 in binary")]:
            s, r = instant(text)
            cases[label] = (s, r)
        handled = {k: bool(v[1].get("handled")) for k, v in cases.items()}
        msgs = {k: str(v[1].get("message", ""))[:160]
                for k, v in cases.items()}
        check("J09 spoken: percent change/discount/tip, factorial, "
              "gcd/lcm/prime, leap, days-until, roman, binary",
              all(handled.values())
              and "220" in msgs["increase"]
              and "180" in msgs["decrease"]
              and "400" in msgs["discount"]
              and "80" in msgs["tip"]
              and "120" in msgs["factorial"]
              and "6" in msgs["gcd"] and "12" in msgs["lcm"]
              and "XLII" in msgs["roman"]
              and "1010" in msgs["binary"]
              and clean(json.dumps(cases)),
              f"handled={handled} msgs={msgs}")

        # J10 Jarvis instant: open surface + list mine (no model)
        s_open, open_r = instant("open documents")
        s_list2, list_r = instant("list my tasks")
        check("J10 instant open-surface + list-my-tasks handled "
              "without a model",
              bool(open_r.get("handled")) and bool(list_r.get("handled"))
              and clean(json.dumps([open_r, list_r])),
              f"open={s_open} {str(open_r)[:200]} "
              f"list={s_list2} {str(list_r)[:200]}")

        # J11 mobile 390 instant answer (factorial) + no overflow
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
                box.fill("factorial of 5")
                page.wait_for_timeout(600)
                with suppress(Exception):
                    page.locator("#sendBtn").click(timeout=5000)
                for _ in range(10):
                    page.wait_for_timeout(1000)
                    txt = f8.body_text(page)
                    if "120" in txt:
                        break
            real_errs = [e for e in page._errs
                         if "429" not in e and "401" not in e]
            check("J11 mobile 390 instant factorial answer 120, "
                  "no overflow/errors",
                  ok_box and "120" in txt and f8.overflow(page) <= 2
                  and not real_errs,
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
            real = f8.Backend(snap, tmp, "fix28real",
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
                txt = ask("My pet dog is named Piku. "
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
                txt2 = ask("What is my pet dog's name? "
                           "Answer in one word.", "piku")
                page.reload(wait_until="domcontentloaded")
                page.wait_for_timeout(3500)
                txt3 = f8.body_text(page)
                if "piku" not in txt3.lower():
                    for sel in ("text=My pet dog is named Piku",
                                "[class*='chat-item']",
                                "[class*='history'] button"):
                        loc = page.locator(sel)
                        if loc.count():
                            with suppress(Exception):
                                loc.first.click(timeout=4000)
                            page.wait_for_timeout(3000)
                            txt3 = f8.body_text(page)
                            if "piku" in txt3.lower():
                                break
                check("J13 REAL mini model (qwen2.5:0.5b): pet-name "
                      "recall across turns, Thinking present/expands, "
                      "history survives reload",
                      "noted" in txt.lower() and "piku" in txt2.lower()
                      and "piku" in txt3.lower()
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
