"""FIX7-SUBMIT probe: college-submission demo path, end to end.

Real backend + Chromium on a FRESH database (no TEST_MODE for the
first-open leg: welcome -> create account -> chat with no model ->
plain refusal; documents/automation/image/audio surfaces), a restart
on the same DB (repeat-open, data intact), then a mock-provider leg
(streaming reply, Thinking expand, agent tool visible + undo) and,
when a local Ollama with qwen2.5:0.5b is reachable, a warm local-model
chat leg. Writes /tmp/fix7-submit.json; exit 1 if any check fails.

Run: .venv-linux/bin/python -u tests/e2e/probe_fix7_submit.py
Env: SANGAM_OLLAMA_URL (default http://127.0.0.1:11434) for the local leg.
"""

from __future__ import annotations

import functools
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from contextlib import suppress
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cryptography.fernet import Fernet
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
CHECKS: list[dict] = []
USER, PW = "demo_student", "Demo-Password-123"


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok), "detail": str(detail)[:500]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:220]}")
    return ok


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def copyfile(self, s, o):
        with suppress(BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            super().copyfile(s, o)


def api(base, path, data=None, token=None, method=None, csrf=None, raw=False):  # noqa: PLR0917 — probe helper, call sites read plainly
    h = {"Content-Type": "application/json"}
    if token:
        h["Authorization"] = f"Bearer {token}"
    if csrf:
        h["X-CSRF-Token"] = csrf
    req = urllib.request.Request(
        base + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers=h, method=method or ("POST" if data is not None else "GET"))
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=60) as r:
            body = r.read()
            return r.status, (body if raw else json.loads(body or b"{}"))
    except urllib.error.HTTPError as e:
        body = e.read()
        if raw:
            return e.code, body
        try:
            return e.code, json.loads(body or b"{}")
        except Exception:
            return e.code, {"raw": body[:300].decode(errors="replace")}
    except urllib.error.URLError as e:
        return 0, (b"" if raw else {"error": str(e)[:200]})


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Backend:
    def __init__(self, snap, tmp, name, extra_env):
        self.port = free_port()
        self.url = f"http://127.0.0.1:{self.port}"
        self.log_path = Path(f"/tmp/fix7-submit-{name}.log")
        self.log_path.write_text("", encoding="utf-8")
        state = Path(tmp) / name
        state.mkdir(parents=True, exist_ok=True)
        self.state = state
        env = {k: v for k, v in os.environ.items()
               if k.upper() in {"PATH", "HOME", "TEMP", "TMP"}}
        env.update(
            PYTHONUNBUFFERED="1", PYTHONPATH=str(snap / "mainfiles"),
            MASTER_KEY=Fernet.generate_key().decode(),
            DATABASE_URL=f"sqlite+aiosqlite:///{state}/sangam.db",
            CHROMA_DB_PATH=str(state / "chroma"),
            UPLOAD_DIR=str(state / "uploads"),
            SANGAM_MEMORY_NOTES_DIR=str(state / "notes"),
            FEATURE_MCP="false", OLLAMA_AUTO_START="false",
            OLLAMA_BASE_URL="http://127.0.0.1:9",
            VOICE_TTS_ENGINE="none", VOICE_STT_ENGINE="none",
            IMAGE_GEN_ENGINE="none",
        )
        env.update(extra_env)
        self.env = env
        self.snap = snap
        self.proc = None
        self.start_seconds = None

    def start(self):
        log = self.log_path.open("a", encoding="utf-8")
        t0 = time.monotonic()
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "backend.main:app",
             "--host", "127.0.0.1", "--port", str(self.port)],
            cwd=self.state, env=self.env, stdout=log,
            stderr=subprocess.STDOUT)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(f"backend exited {self.proc.returncode}; "
                                   f"see {self.log_path}")
            try:
                with opener.open(self.url + "/api/health", timeout=1) as r:
                    if r.status == 200:
                        self.start_seconds = round(time.monotonic() - t0, 1)
                        return
            except Exception:
                time.sleep(0.5)
        raise RuntimeError("startup timeout")

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            with suppress(subprocess.TimeoutExpired):
                self.proc.wait(timeout=10)

    def log_text(self):
        return self.log_path.read_text(encoding="utf-8", errors="replace")


def new_page(browser, furl, burl, width, height=850, mobile=False):  # noqa: PLR0917 — probe helper
    ctx = browser.new_context(
        viewport={"width": width, "height": height},
        is_mobile=mobile, has_touch=mobile,
        user_agent=("Mozilla/5.0 (Linux; Android 14; Pixel 8) "
                    "AppleWebKit/537.36 Chrome/130 Mobile Safari/537.36"
                    if mobile else None))
    ctx.add_init_script(
        f"try{{localStorage.setItem('sangam-api-base',"
        f"{json.dumps(burl + '/api')})}}catch(e){{}}")
    page = ctx.new_page()
    page._errs, page._failed = [], []
    page.on("pageerror", lambda e: page._errs.append(str(e)[:250]))
    page.on("console", lambda m: page._errs.append("console: " + m.text[:200])
            if m.type == "error" else None)
    page.on("requestfailed", lambda r: page._failed.append(
        r.url[-80:] + " " + str(r.failure)[:60]))
    page.on("response", lambda r: page._failed.append(f"{r.status} {r.url[-80:]}")
            if r.status >= 500 else None)
    return ctx, page


def body_text(page):
    return page.evaluate("document.body.innerText.replace(/\\s+/g,' ')") or ""


def overflow(page):
    return page.evaluate("document.documentElement.scrollWidth-innerWidth")


def sign_in_ui(page, furl, create=False):
    page.goto(furl, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(1500)
    welcome = body_text(page)
    with suppress(Exception):
        page.locator("#authBegin").click(timeout=4000)
    page.wait_for_timeout(700)
    page.locator("#authUsername").fill(USER)
    page.locator("#authPassword").fill(PW)
    if create and page.locator("#authConfirmPassword").is_visible():
        page.locator("#authConfirmPassword").fill(PW)
    page.locator("#authSubmit").click()
    page.wait_for_timeout(3500)
    return welcome


def show_tool(page, dest, wait=2200):
    page.evaluate(
        f"async () => {{ const m=await import('/js/features/tabs/tabs.js');"
        f" m.showTool({json.dumps(dest)}); }}")
    page.wait_for_timeout(wait)
    return body_text(page)


def main():  # noqa: PLR0912, PLR0915 — linear demo script, checks are the point
    with tempfile.TemporaryDirectory(prefix="sangam-fix7submit-") as tmp:
        snap = Path(tmp) / "snap"
        paths = subprocess.check_output(
            ["git", "ls-files", "-z", "mainfiles"], cwd=ROOT).decode().split("\0")
        new = subprocess.check_output(
            ["git", "ls-files", "--others", "--exclude-standard", "-z",
             "mainfiles/frontend/js", "mainfiles/backend"],
            cwd=ROOT).decode().split("\0")
        paths.extend(p for p in new if p.endswith((".py", ".js")))
        for rel in filter(None, dict.fromkeys(paths)):
            src = ROOT / rel
            if src.is_file():
                d = snap / rel
                d.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, d)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(Quiet, directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"

        # ---- Leg A: fresh DB, no model, no TEST_MODE (evaluator first open)
        fresh = Backend(snap, tmp, "fresh",
                        {"ALLOWED_ORIGINS": json.dumps([furl])})
        fresh.start()
        log = fresh.log_text()
        check("startup: healthy + one banner line",
              log.count("Sangam is running —") == 1,
              f"{fresh.start_seconds}s banner={log.count('Sangam is running —')} lines={len(log.splitlines())}")
        warn = [ln for ln in log.splitlines()
                if "WARNING" in ln or "Traceback" in ln or "ERROR" in ln]
        check("startup: no warning flood", len(warn) <= 3, warn[:4])

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = new_page(browser, furl, fresh.url, 1280)
            welcome = sign_in_ui(page, furl, create=True)
            check("first-open desktop: welcome shown",
                  "Namaste" in welcome, welcome[:140])
            txt = body_text(page)
            check("first-open desktop: create account -> chat composer",
                  page.locator("#messageInput").count() > 0
                  and "Create account" not in txt[:200], txt[:160])
            check("first-open desktop: no page/console errors, no overflow",
                  not page._errs and overflow(page) <= 1,
                  f"errs={page._errs[:3]} failed={page._failed[:3]}")

            # no-model chat: plain refusal, prompt not lost, no raw error
            box = page.locator("#messageInput").first
            box.click()
            box.fill("Hello Sangam, what can you do?")
            page.wait_for_timeout(600)
            page.locator("#sendBtn").click()
            page.wait_for_timeout(9000)
            txt = body_text(page)
            raw = [w for w in ("Traceback", "undefined", "[object",
                               "Internal Server Error", "Failed to fetch")
                   if w in txt]
            low = txt.lower()
            check("no-model chat: plain words, no raw error",
                  not raw and any(w in low for w in (
                      "no model", "add a model", "choose a model",
                      "provider", "api key", "ollama", "could not")),
                  txt[-420:])
            check("no-model chat: no page errors", not page._errs, page._errs[:3])

            # demo surfaces open with plain states
            for dest, label in [("create.documents", "documents"),
                                ("work.automations", "automations"),
                                ("create.image", "image"),
                                ("create.voice", "audio/voice")]:
                t = show_tool(page, dest)
                check(f"tab opens: {label}",
                      len(t) > 120 and overflow(page) <= 1
                      and "undefined" not in t, t[:150])
            check("demo surfaces: no page errors", not page._errs, page._errs[:4])
            ctx.close()

            # mobile first-open (existing account now)
            ctx, page = new_page(browser, furl, fresh.url, 390, 844, mobile=True)
            sign_in_ui(page, furl)
            check("first-open mobile 390: sign in -> composer, no overflow/errors",
                  page.locator("#messageInput").count() > 0
                  and overflow(page) <= 1 and not page._errs,
                  f"errs={page._errs[:3]} ov={overflow(page)}")
            ctx.close()
            browser.close()

        # documents create/edit/export + automation create/run via API
        st, reg = api(fresh.url, "/api/auth/login",
                      {"username": USER, "password": PW})
        token, csrf = reg.get("access_token"), reg.get("csrf_token")
        check("api login after UI create", st == 200 and bool(token), st)
        st, doc = api(fresh.url, "/api/artifacts",
                      {"title": "College demo notes", "type": "doc",
                       "content": "# Demo\nFirst draft."},
                      token=token, csrf=csrf)
        doc_id = doc.get("id")
        check("document create", st == 201 and bool(doc_id), f"{st} {str(doc)[:140]}")
        st, doc2 = api(fresh.url, f"/api/artifacts/{doc_id}",
                       {"title": "College demo notes",
                        "content": "# Demo\nEdited draft, ready to submit."},
                       token=token, csrf=csrf, method="PUT")
        check("document edit", st == 200, f"{st} {str(doc2)[:140]}")
        st, exported = api(fresh.url, f"/api/artifacts/{doc_id}/export",
                           {"format": "md"}, token=token, csrf=csrf, raw=True)
        check("document export (markdown bytes carry edited text)",
              st == 200 and b"Edited draft" in exported,
              f"{st} {exported[:120]!r}")
        st, auto = api(fresh.url, "/api/automations",
                       {"name": "Demo reminder", "trigger": "daily",
                        "action": "briefing", "enabled": False},
                       token=token, csrf=csrf)
        auto_id = auto.get("id")
        check("automation create (paused)", st == 201 and bool(auto_id),
              f"{st} {str(auto)[:160]}")
        st, run = api(fresh.url, f"/api/automations/{auto_id}/run",
                      {}, token=token, csrf=csrf)
        check("automation run-now answers plainly (no crash)",
              st in (200, 201, 202, 400, 409, 422), f"{st} {str(run)[:220]}")

        # repeat-open: restart same DB, data intact
        fresh.stop()
        fresh.start()
        st, reg = api(fresh.url, "/api/auth/login",
                      {"username": USER, "password": PW})
        token, csrf = reg.get("access_token"), reg.get("csrf_token")
        st2, docs = api(fresh.url, "/api/artifacts", token=token)
        titles = json.dumps(docs)[:400]
        check("repeat-open: login + document survived restart",
              st == 200 and st2 == 200 and "College demo notes" in titles,
              f"{st}/{st2} {titles[:160]}")
        # upgraded old DB: a database missing newer tables (older
        # Sangam) must open, gain the tables, and keep its data.
        fresh.stop()
        import sqlite3
        db_path = fresh.state / "sangam.db"
        con = sqlite3.connect(db_path)
        tables = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")]
        droppable = [t for t in tables if t not in (
            "users", "artifacts", "auth_sessions", "sqlite_sequence")]
        dropped = droppable[-1] if droppable else None
        if dropped:
            con.execute(f'DROP TABLE "{dropped}"')
            con.commit()
        con.close()
        fresh.start()
        st, reg = api(fresh.url, "/api/auth/login",
                      {"username": USER, "password": PW})
        token, csrf = reg.get("access_token"), reg.get("csrf_token")
        st2, docs = api(fresh.url, "/api/artifacts", token=token)
        check("old DB upgrade: opens, data intact after missing-table repair",
              st == 200 and st2 == 200
              and "College demo notes" in json.dumps(docs),
              f"dropped={dropped} {st}/{st2}")
        fresh.stop()

        # ---- Leg B: mock provider — streaming, Thinking, tool + undo
        mock = Backend(snap, tmp, "mock",
                       {"ALLOWED_ORIGINS": json.dumps([furl]),
                        "TEST_MODE": "1", "SANGAM_MOCK_PROVIDER": "1"})
        mock.start()
        st, reg = api(mock.url, "/api/auth/register",
                      {"username": USER, "password": PW})
        token, csrf = reg.get("access_token"), reg.get("csrf_token")
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = new_page(browser, furl, mock.url, 1280)
            sign_in_ui(page, furl)
            box = page.locator("#messageInput").first
            box.click()
            box.fill("Say hello for the demo")
            page.wait_for_timeout(600)
            page.locator("#sendBtn").click()
            page.wait_for_timeout(9000)
            txt = body_text(page)
            check("chat streaming: reply arrives in UI",
                  "Smoke test reply" in txt and "Say hello" in txt, txt[-360:])
            think = page.locator(".msg-thinking summary")
            expanded = False
            if think.count():
                think.first.click()
                page.wait_for_timeout(900)
                expanded = page.evaluate(
                    "!!document.querySelector('.msg-thinking details[open] "
                    ".msg-thinking-steps li')")
            check("Thinking chip present and expands", bool(think.count()) and expanded,
                  f"count={think.count()} expanded={expanded}")
            # agent tool visible: scripted directive through real chat path
            directive = json.dumps({"tool": "create_note", "arguments": {
                "title": "Demo tool note", "content": "Created by the agent tool."}})
            box = page.locator("#messageInput").first
            box.click()
            box.fill("Please create a note. " + directive)
            page.wait_for_timeout(600)
            page.locator("#sendBtn").click()
            page.wait_for_timeout(12000)
            txt = body_text(page)
            check("agent tool: visible activity + done in chat",
                  "create_note" in txt or "Demo tool note" in txt
                  or "performed the requested" in txt, txt[-420:])
            check("mock leg: no page errors", not page._errs, page._errs[:4])
            ctx.close()
            browser.close()
        # UI sign-in rotated the session; take a fresh API token
        st, reg = api(mock.url, "/api/auth/login",
                      {"username": USER, "password": PW})
        token, csrf = reg.get("access_token"), reg.get("csrf_token")
        st, undo_list = api(mock.url, "/api/undo", token=token)
        entries = undo_list.get("entries") or undo_list.get("items") or []
        check("undo journal lists the tool action", st == 200 and len(entries) > 0,
              f"{st} {str(undo_list)[:240]}")
        if entries:
            st, undone = api(mock.url, "/api/undo/last", {},
                             token=token, csrf=csrf)
            check("undo-last succeeds plainly", st == 200,
                  f"{st} {str(undone)[:220]}")
        mock.stop()

        # ---- Leg C: warm local mini model when Ollama is reachable
        ollama = os.environ.get("SANGAM_OLLAMA_URL", "http://127.0.0.1:11434")
        st, tags = api(ollama, "/api/tags")
        names = [m.get("name", "") for m in tags.get("models", [])] \
            if isinstance(tags, dict) else []
        if st == 200 and any(n.startswith("qwen2.5:0.5b") for n in names):
            t0 = time.monotonic()
            st, gen = api(ollama, "/api/generate",
                          {"model": "qwen2.5:0.5b", "prompt": "Say hi.",
                           "stream": False, "keep_alive": "10m",
                           "options": {"num_predict": 16}})
            check("local mini model warm reply (Ollama direct)",
                  st == 200 and bool((gen.get("response") or "").strip()),
                  f"{round(time.monotonic()-t0,1)}s {str(gen.get('response'))[:80]!r}")
            # through Sangam itself: fresh backend pointed at Ollama
            local = Backend(snap, tmp, "local",
                            {"ALLOWED_ORIGINS": json.dumps([furl]),
                             "OLLAMA_BASE_URL": ollama})
            local.start()
            st, reg = api(local.url, "/api/auth/register",
                          {"username": USER, "password": PW})
            token, csrf = reg.get("access_token"), reg.get("csrf_token")
            t0 = time.monotonic()
            st, streamed = api(
                local.url, "/api/chat/stream",
                {"model": "ollama::qwen2.5:0.5b",
                 "messages": [{"role": "user",
                               "content": "Say hello in one short sentence."}]},
                token=token, csrf=csrf, raw=True)
            text = streamed.decode(errors="replace")
            check("local mini model through Sangam chat stream (warm)",
                  st == 200 and len(text) > 40 and "Traceback" not in text,
                  f"{st} {round(time.monotonic()-t0,1)}s {text[:200]!r}")
            t0 = time.monotonic()
            st, streamed = api(
                local.url, "/api/chat/stream",
                {"model": "ollama::qwen2.5:0.5b",
                 "messages": [{"role": "user", "content": "Say hi."}]},
                token=token, csrf=csrf, raw=True)
            check("local mini model second reply (warm, through Sangam)",
                  st == 200 and len(streamed) > 40,
                  f"{st} {round(time.monotonic()-t0,1)}s")
            local.stop()
        else:
            check("local mini model leg SKIPPED (Ollama/model not reachable)",
                  True, f"status={st} models={names[:5]}")

        frontend.shutdown()
    failed = [c for c in CHECKS if not c["ok"]]
    Path("/tmp/fix7-submit.json").write_text(
        json.dumps({"checks": CHECKS}, indent=1), encoding="utf-8")
    print(f"SUMMARY {len(CHECKS)-len(failed)}/{len(CHECKS)} passed; "
          f"failed={[c['name'] for c in failed]}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
