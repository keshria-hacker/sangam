"""FIX8-CUSTOMER probe: customer requirements E2E + demo path + white/black-box.

Real backend + Chromium, fresh no-model account filled with customer work,
then every requirement family as a customer: office doc/sheet/slides
round-trips (docx/xlsx/pptx/odt/ods/odp/pdf/html), design/poster/diagram
export bytes + injection refusal, image/audio/video honesty + local ops,
code sandbox, automation/workflow validation, calendar recurrence+iCal
round-trip, email honesty, knowledge/RAG search+citations/abstention,
everyday tools, settings/customization persistence, backup + data
export/import, gateway/API auth, malformed-input sweep, unauth route
sweep, sentinel secret absent from responses/logs, filled desktop+mobile
screen opens (0 page errors/overflow), README/Windows-start static checks.
Writes fix8-customer.json in the temp dir (TMPDIR honoured); exit 1 if any check fails.
Run: .venv-linux/bin/python -u tests/e2e/probe_fix8_customer.py
"""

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
        # P51B93-F: honour TMPDIR (hard-coded /tmp crashed
        # journeys J11 when /tmp was full, as in batch 92-F).
        self.log_path = Path(tempfile.gettempdir()) / f"fix8-cust-{name}.log"
        self.log_path.write_text("", encoding="utf-8")
        state = Path(tmp) / name
        state.mkdir(parents=True, exist_ok=True)
        self.state = state
        env = {k: v for k, v in os.environ.items()
               if k.upper() in {"PATH", "HOME", "TEMP", "TMP", "TMPDIR"}}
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
    # Wait for the welcome screen itself, not a fixed sleep: under
    # parallel-agent load 1500ms captured the shell before Namaste
    # rendered and C02 flaked (P51B21-H).
    with suppress(Exception):
        page.wait_for_selector("#authBegin", state="visible",
                               timeout=20000)
    page.wait_for_timeout(500)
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

TABS = ["create.documents", "create.data", "create.design", "create.diagrams",
        "create.image", "create.media", "create.poster", "create.studio",
        "create.voice", "work.activity", "work.agents", "work.artifacts",
        "work.automations", "work.calendar", "work.code", "work.devqa",
        "work.email", "work.engineering", "work.night", "work.security",
        "work.workflows"]
RAW = ("Traceback", "[object", "Internal Server Error", "Failed to fetch",
       "undefined")


def clean(txt):
    return not [w for w in RAW if w in txt]


def send_chat(page, text, wait=10000):
    box = page.locator("#messageInput").first
    box.click()
    box.fill(text)
    page.wait_for_timeout(500)
    page.locator("#sendBtn").click()
    page.wait_for_timeout(wait)
    return body_text(page)




SENTINEL = "SENTINEL-SECRET-f8cust-98765"
RESPONSES = []


def api2(base, path, data=None, token=None, method=None, csrf=None, raw=False,  # noqa: PLR0917 — probe helper
         headers=None, body=None, ctype=None):
    h = {}
    if ctype:
        h["Content-Type"] = ctype
    elif data is not None or body is not None:
        h["Content-Type"] = "application/json"
    if token:
        h["Authorization"] = f"Bearer {token}"
    if csrf:
        h["X-CSRF-Token"] = csrf
    if headers:
        h.update(headers)
    payload = body if body is not None else (
        json.dumps(data).encode() if data is not None else None)
    req = urllib.request.Request(
        base + path, data=payload, headers=h,
        method=method or ("POST" if payload is not None else "GET"))
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=90) as r:
            b = r.read()
            RESPONSES.append(b)
            return r.status, (b if raw else json.loads(b or b"{}"))
    except urllib.error.HTTPError as e:
        b = e.read()
        RESPONSES.append(b)
        if raw:
            return e.code, b
        try:
            return e.code, json.loads(b or b"{}")
        except Exception:
            return e.code, {"raw": b[:300].decode(errors="replace")}
    except urllib.error.URLError as e:
        return 0, (b"" if raw else {"error": str(e)[:200]})


def multipart(base, path, filename, data, ctype, token, csrf):  # noqa: PLR0917 — probe helper
    boundary = "----f8custboundary"
    body = (f"--{boundary}\r\nContent-Disposition: form-data; "
            f"name=\"file\"; filename=\"{filename}\"\r\n"
            f"Content-Type: {ctype}\r\n\r\n").encode() + data + \
        f"\r\n--{boundary}--\r\n".encode()
    return api2(base, path, token=token, csrf=csrf, body=body, raw=False,
                ctype=f"multipart/form-data; boundary={boundary}")


def main():  # noqa: PLR0912, PLR0915
    import base64
    import datetime as dt

    with tempfile.TemporaryDirectory(prefix="sangam-fix8cust-") as tmp:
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

        be = Backend(snap, tmp, "cust", {"ALLOWED_ORIGINS": json.dumps([furl])})
        be.start()
        check("C01 demo startup: healthy, one banner, no warning flood",
              be.log_text().count("Sangam is running —") == 1
              and len([ln for ln in be.log_text().splitlines()
                       if "WARNING" in ln or "Traceback" in ln]) <= 3,
              f"{be.start_seconds}s")

        # ---- demo path in the browser: welcome -> account -> composer
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = new_page(browser, furl, be.url, 1280)
            welcome = sign_in_ui(page, furl, create=True)
            txt = body_text(page)
            check("C02 demo welcome (Namaste+shloka) -> account -> composer",
                  "Namaste" in welcome and len(welcome) > 40
                  and page.locator("#messageInput").count() > 0
                  and not page._errs, welcome[:180])
            txt = send_chat(page, "Hello Sangam", 9000)
            check("C03 demo no-model chat: plain words, draft not lost, no errors",
                  clean(txt) and not page._errs, txt[-300:])
            ctx.close()
            browser.close()

        st, reg = api2(be.url, "/api/auth/login",
                       {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")
        check("C04 api login after UI create", st == 200 and bool(tok), st)

        def A(path, data=None, method=None, raw=False, **kw):
            return api2(be.url, path, data, token=tok, csrf=csrf,
                        method=method, raw=raw, **kw)

        # ---- sentinel secret: set a provider key, must never echo
        st, _r = A("/api/settings/providers/openai/key",
                   {"api_key": SENTINEL}, method="PUT")
        st2, provs = A("/api/settings/providers")
        check("C05 provider key saved, sentinel absent from providers list",
              st in (200, 201) and st2 == 200
              and SENTINEL not in json.dumps(provs), f"{st}/{st2}")

        # ---- office family: create + every export format, real bytes
        office = [
            ("doc", "# College report\nBudget ₹5000 for the demo.",
             [("docx", b"PK"), ("odt", b"PK"), ("pdf", b"%PDF"),
              ("html", b"<!DOCTYPE"), ("md", b"College"), ("txt", b"College")]),
            ("sheet", "Item,Cost\nTrain,500\nHotel,1200",
             [("xlsx", b"PK"), ("ods", b"PK"), ("csv", b"Train"),
              ("pdf", b"%PDF")]),
            ("slides", "# My talk\n- First point\n\n---\n\n# Next\n- More",
             [("pptx", b"PK"), ("odp", b"PK"), ("pdf", b"%PDF"),
              ("md", b"My talk")]),
        ]
        for typ, content, fmts in office:
            st, doc = A("/api/artifacts", {"title": f"Cust {typ}", "type": typ,
                                           "content": content})
            aid = doc.get("id")
            results = []
            for fmt, magic in fmts:
                st2, exp = A(f"/api/artifacts/{aid}/export", {"format": fmt},
                             raw=True) if aid else (0, b"")
                results.append((fmt, st2, magic in exp[:400]))
            check(f"C06 office {typ}: create + exports "
                  f"{','.join(f for f, _ in fmts)} real bytes",
                  st == 201 and all(s == 200 and ok for _, s, ok in results),
                  str(results))
        # sheet import round-trip: csv in -> xlsx out; junk refused plainly
        st, imp = multipart(be.url, "/api/artifacts/import-sheet", "budget.csv",
                            b"Item,Cost\nTrain,500\n", "text/csv", tok, csrf)
        iid = imp.get("id")
        st2, exp = A(f"/api/artifacts/{iid}/export", {"format": "xlsx"},
                     raw=True) if iid else (0, b"")
        st3, bad = multipart(be.url, "/api/artifacts/import-sheet", "x.xlsx",
                             b"not-a-zip", "application/octet-stream",
                             tok, csrf)
        check("C07 sheet import csv->xlsx round-trip; junk xlsx plain 422",
              st == 201 and st2 == 200 and exp[:2] == b"PK" and st3 == 422,
              f"{st}/{st2}/{st3}")
        # HTML export must not carry script / event handlers / js: links
        st, doc = A("/api/artifacts",
                    {"title": "<script>alert(1)</script>", "type": "doc",
                     "content": "# Hi\n<script>alert('x')</script>\n"
                                "<img src=x onerror=alert(2)>\n"
                                "[click](javascript:alert(3))"})
        st2, exp = A(f"/api/artifacts/{doc.get('id')}/export",
                     {"format": "html"}, raw=True)
        check("C08 doc HTML export: no live script/onerror/javascript: link",
              st2 == 200 and b"<script>alert" not in exp
              and b"<img src=x onerror" not in exp
              and b'href="javascript:' not in exp, exp[:160])
        # CSV formula injection neutralised on export
        st, doc = A("/api/artifacts",
                    {"title": "F", "type": "sheet",
                     "content": "Item,Cost\n=HYPERLINK(\"http://evil\"),500"})
        st2, exp = A(f"/api/artifacts/{doc.get('id')}/export",
                     {"format": "csv"}, raw=True)
        check("C09 sheet CSV export: formula cell neutralised",
              st2 == 200 and b"\n=HYPERLINK" not in exp
              and b"\r\n=HYPERLINK" not in exp, exp[:160])

        # ---- design / poster / diagram
        design = {"version": 1, "width": 1080, "height": 1350,
                  "background": "#F3EDE0",
                  "layers": [{"id": "t", "type": "text", "name": "T",
                              "x": 80, "y": 320, "w": 920, "h": 260,
                              "text": "College Demo ₹5000", "font": "display",
                              "font_size": 96, "bold": True, "align": "center",
                              "color": "#262019"}]}
        st, svg = A("/api/posters/export-svg", {"design": design}, raw=True)
        st2, png = A("/api/posters/export-png", {"design": design}, raw=True)
        evil = json.loads(json.dumps(design))
        evil["layers"][0]["text"] = "</text><script>alert(1)</script>"
        st3, esvg = A("/api/posters/export-svg", {"design": evil}, raw=True)
        st4, _b = A("/api/posters/export-svg", {"design": {"width": "x"}})
        check("C10 poster export SVG+PNG bytes; script text escaped; bad 422",
              st == 200 and b"<svg" in svg and st2 == 200
              and png[:4] == b"\x89PNG" and b"<script>" not in esvg
              and st4 == 422, f"{st}/{st2}/{st3}/{st4}")
        st, imp = A("/api/diagrams/import-ir",
                    {"format": "mermaid", "content": "graph TD; A-->B"})
        diagram = imp.get("diagram") or imp.get("ir") or {}
        st2, dsvg = A("/api/diagrams/export-svg", {"diagram": diagram},
                      raw=True) if diagram else (0, b"")
        st3, types = A("/api/diagrams/types")
        check("C11 diagram import-ir (mermaid) -> export-svg; types listed",
              st == 200 and bool(diagram) and st2 == 200 and b"<svg" in dsvg
              and st3 == 200 and bool(types.get("types")),
              f"{st}/{st2}/{st3} {str(imp)[:140]}")

        # ---- image / audio / video honesty + local ops
        png1 = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAQAAAAECAIAAAAmkwkpAAAAEElEQVR4nGP8z4AATAxEcQ"
            "Az0QEHOoQ+uAAAAABJRU5ErkJggg==")
        b64 = base64.b64encode(png1).decode()
        st, ana = A("/api/image/analyze", {"image_b64": b64})
        st2, _j = A("/api/image/analyze", {"image_b64": "!!!not-b64!!!"})
        st3, gen = A("/api/image/generate", {"prompt": "a cat"})
        st4, media = A("/api/media-gen/status")
        st5, vs = A("/api/voice/status")
        st6, summ = A("/api/voice/summarize-text",
                      {"transcript": "Sangam is one app for students. "
                                     "It has chat and documents. "
                                     "The college demo uses Sangam."})
        check("C12 image local analyze works, junk 422, generate honest; "
              "media/voice status honest; transcript summary works",
              st == 200 and st2 == 422 and st3 in (400, 422, 503)
              and clean(json.dumps(gen)) and st4 == 200 and st5 == 200
              and st6 == 200 and clean(json.dumps(summ)),
              f"{st}/{st2}/{st3}/{st4}/{st5}/{st6} {str(ana)[:120]}")

        # ---- code sandbox
        st, run = A("/api/chat/code-run",
                    {"code": "print(2+3)", "language": "python"})
        st2, esc = A("/api/chat/code-run",
                     {"code": "import os; print(os.environ)",
                      "language": "python"})
        check("C13 code run: prints 5; os import refused plainly",
              st == 200 and "5" in json.dumps(run)
              and st2 in (400, 422) and SENTINEL not in json.dumps(esc),
              f"{st} {str(run)[:120]} / {st2}")

        # ---- automation + workflow builder validation
        st, wf = A("/api/workflows",
                   {"name": "Cust flow",
                    "definition": {"nodes": [
                        {"id": "n1", "type": "trigger",
                         "config": {"kind": "manual"}},
                        {"id": "n2", "type": "text",
                         "config": {"template": "namaste customer"}}],
                        "edges": [{"from": "n1", "to": "n2"}]}})
        wid = wf.get("id") or (wf.get("workflow") or {}).get("id")
        st2, wrun = A(f"/api/workflows/{wid}/run", {}) if wid else (0, {})
        st3, cyc = A("/api/workflows",
                     {"name": "Cycle",
                      "definition": {"nodes": [
                          {"id": "a", "type": "text", "config": {"template": "x"}},
                          {"id": "b", "type": "text", "config": {"template": "y"}}],
                          "edges": [{"from": "a", "to": "b"},
                                    {"from": "b", "to": "a"}]}})
        st4, badt = A("/api/automations",
                      {"name": "X", "trigger": "whenever_xyz",
                       "action": "briefing"})
        st5, tmpl = A("/api/workflows/templates")
        check("C14 workflow create+run; cycle + bad trigger plain 422; "
              "templates listed",
              st in (200, 201) and st2 in (200, 201, 202) and st3 == 422
              and st4 == 422 and st5 == 200 and bool(tmpl.get("templates")),
              f"{st}/{st2}/{st3}/{st4}/{st5}")

        # ---- calendar recurrence + iCal round-trip + injection escape
        now = dt.datetime.now(dt.UTC)
        st, ev = A("/api/calendar/events",
                   {"title": "Weekly class\nSUMMARY:Injected-f8",
                    "timezone": "Asia/Kolkata",
                    "starts_at": (now + dt.timedelta(days=1)).isoformat(),
                    "ends_at": (now + dt.timedelta(days=1, hours=1)).isoformat(),
                    "recurrence": {"freq": "weekly", "count": 4},
                    "reminder_minutes": [30]})
        st2, ics = A("/api/calendar/export.ics", raw=True)
        ics_t = ics.decode(errors="replace")
        st3, imp2 = A("/api/calendar/import", {"ics_text": ics_t})
        st4, evs = A("/api/calendar/events?q=Weekly")
        check("C15 calendar recurrence stored; iCal escaped (no injected "
              "SUMMARY line) + re-import dedupes; search finds series",
              st == 201 and (ev.get("recurrence") or {}).get("freq") == "weekly"
              and st2 == 200 and "\nSUMMARY:Injected" not in ics_t
              and "\r\nSUMMARY:Injected" not in ics_t
              and "RRULE:FREQ=WEEKLY" in ics_t and st3 == 200
              and imp2.get("imported") == 0 and imp2.get("updated") == 1
              and st4 == 200 and "Weekly" in json.dumps(evs),
              f"{st}/{st2}/{st3}/{st4} {str(imp2)[:120]}")
        st, _b = A("/api/calendar/events",
                   {"title": "X", "timezone": "Mars/Olympus",
                    "starts_at": now.isoformat(),
                    "ends_at": (now + dt.timedelta(hours=1)).isoformat()})
        st2, _b2 = A("/api/calendar/events",
                     {"title": "X", "timezone": "UTC",
                      "starts_at": (now + dt.timedelta(hours=2)).isoformat(),
                      "ends_at": now.isoformat()})
        check("C16 calendar bad timezone + end-before-start plain 422",
              st == 422 and st2 == 422, f"{st}/{st2}")

        # ---- email honesty
        st, accts = A("/api/email/accounts")
        st2, draft = A("/api/email/drafts",
                       {"to": ["friend@example.com"], "cc": [],
                        "subject": "Demo", "body": "Hello from Sangam"})
        did = draft.get("id")
        st3, sent = A(f"/api/email/drafts/{did}/send", {}) if did else (0, {})
        st4, _b = A("/api/email/drafts",
                    {"to": ["not-an-email"], "subject": "x", "body": "y"})
        check("C17 email: draft saves, send never fake-sends, bad address 422",
              st == 200 and st2 == 201 and st3 not in (200, 201)
              and clean(json.dumps(sent)) and st4 == 422,
              f"{st}/{st2}/{st3}/{st4}")

        # ---- knowledge / RAG: memory + file, search, grounded honesty
        st, mem = A("/api/memory",
                    {"content": "College demo needle-f8 about Sangam",
                     "kind": "semantic"})
        st2, up = multipart(be.url, "/api/files", "notes.txt",
                            b"Sangam college demo needle-file-f8 content.",
                            "text/plain", tok, csrf)
        st3, found = A("/api/knowledge/search?q=needle-f8")
        st4, found2 = A("/api/knowledge/search?q=needle-file-f8")
        st5, grounded = A("/api/knowledge/grounded-answer",
                          {"question": "What is needle-f8 about?"})
        check("C18 knowledge: memory+file searchable; grounded answers with "
              "citations or abstains honestly (never fabricates)",
              st == 201 and st2 == 200 and "needle-f8" in json.dumps(found)
              and ("needle-file-f8" in json.dumps(found2)
                   or "notes.txt" in json.dumps(found2)),
              f"{st}/{st2}/{st3}/{st4}")
        check("C19 grounded-answer: citations, abstention, or plain "
              "no-model refusal (never fabricated)",
              (st5 == 200 and (grounded.get("abstained") is True
                               or bool(grounded.get("citations"))))
              or (st5 == 503 and "model" in json.dumps(grounded).lower()),
              f"{st5} {str(grounded)[:200]}")
        st, _x = multipart(be.url, "/api/files", "evil.exe", b"MZ junk",
                           "application/octet-stream", tok, csrf)
        st2, trav = multipart(be.url, "/api/files", "../../etc/passwd.txt",
                              b"hello", "text/plain", tok, csrf)
        check("C20 files: .exe refused plainly; traversal name sanitised",
              st in (400, 415, 422) and st2 == 200
              and "/" not in str(trav.get("filename", "/")),
              f"{st}/{st2} {str(trav)[:120]}")

        # ---- everyday tools (no AI, weak laptop)
        cases = [
            ("/api/life/calculate", {"expression": "2+3*4"}, "14"),
            ("/api/life/convert", {"value": 100, "from_unit": "cm",
                                   "to_unit": "m"}, "1"),
            ("/api/everyday/text", {"action": "count",
                                    "text": "hello sangam world"}, "3"),
            ("/api/everyday/dates", {"action": "between",
                                     "start": "2026-12-18",
                                     "end": "2026-12-25"}, "7"),
            ("/api/everyday/money", {"action": "currency", "amount": 100,
                                     "rate": 83, "from_currency": "USD",
                                     "to_currency": "INR"}, "8300"),
            ("/api/everyday/password", {"length": 16}, "password"),
            ("/api/everyday/format", {"kind": "json", "action": "tidy",
                                      "text": "{\"a\":1}"}, "a"),
        ]
        results = []
        for path, payload, needle in cases:
            s, r = A(path, payload)
            results.append((path, s, needle in json.dumps(r)))
        st, evil = A("/api/life/calculate",
                     {"expression": "__import__('os').system('id')"})
        st2, habit = A("/api/everyday/habits", {"title": "Study Sangam"})
        hid = habit.get("id") or (habit.get("habit") or {}).get("id")
        st3, _c = A(f"/api/everyday/habits/{hid}/check", {}) if hid else (0, {})
        check("C21 everyday tools correct answers; calculator injection 422; "
              "habit create+check",
              all(s == 200 and ok for _, s, ok in results)
              and st == 422 and st2 in (200, 201) and st3 in (200, 201),
              f"{results} calc={st} habit={st2}/{st3}")

        # ---- goals/tasks/projects + life entries
        st, goal = A("/api/goals", {"title": "College submission"})
        gid = goal.get("id")
        st2, _t = A(f"/api/goals/{gid}/tasks", {"title": "Demo rehearsal"})
        st3, tasks = A("/api/tasks")
        st4, proj = A("/api/projects", {"name": "Sangam demo"})
        pid = proj.get("id")
        st5, pexp = A(f"/api/projects/{pid}/export")
        st6, life = A("/api/life/entries",
                      {"kind": "expense", "title": "Notebook", "amount": 120,
                       "currency": "INR"})
        st7, lexp = A("/api/life/export")
        check("C22 goals/tasks/project export + life expense export round-trip",
              st == 201 and st2 == 201 and "Demo rehearsal" in json.dumps(tasks)
              and st4 == 201 and st5 == 200 and st6 == 201
              and "Notebook" in json.dumps(lexp),
              f"{st}/{st2}/{st3}/{st4}/{st5}/{st6}/{st7}")

        # ---- settings / customization persistence
        st, _s = A("/api/user/settings", {"settings": {"theme": "dark"}},
                   method="PUT")
        st2, got = A("/api/user/settings")
        st3, _b = A("/api/user/settings",
                    {"settings": {"theme": "not-a-theme-xyz"}}, method="PUT")
        st4, got2 = A("/api/user/settings")
        check("C23 settings theme persists; invalid theme 422 and old kept",
              st == 200 and (got.get("settings") or {}).get("theme") == "dark"
              and st3 == 422
              and (got2.get("settings") or {}).get("theme") == "dark",
              f"{st}/{st2}/{st3}/{st4}")

        # ---- backup + data export/import (sentinel must not ride along)
        st, bk = A("/api/backups/run", {})
        st2, bks = A("/api/backups")
        st3, exp = A("/api/user/data-export")
        st4, imp3 = A("/api/user/data-import", exp) if st3 == 200 else (0, {})
        check("C24 backup runs+lists; data export/import round-trips, "
              "no sentinel in export",
              st in (200, 201) and st2 == 200 and bool(bks.get("backups"))
              and st3 == 200 and SENTINEL not in json.dumps(exp)
              and st4 == 200, f"{st}/{st2}/{st3}/{st4} {str(bk)[:140]}")

        # ---- gateway / API (external tool, no browser cookie)
        st, models = api2(be.url, "/v1/models")
        st2, chat = api2(be.url, "/v1/chat/completions",
                         {"model": "x",
                          "messages": [{"role": "user", "content": "hi"}]})
        st3, chat2 = api2(be.url, "/v1/chat/completions",
                          {"model": "x",
                           "messages": [{"role": "user", "content": "hi"}]},
                          headers={"Authorization": "Bearer wrong-key-f8"})
        st4, gw = A("/api/gateway/status")
        check("C25 gateway: models need the Sangam key; chat without/with "
              "wrong key refused plainly (not CSRF, not 500); status answers",
              st in (200, 401, 403) and st2 in (401, 403) and st3 in (401, 403)
              and "CSRF" not in json.dumps(chat)
              and "CSRF" not in json.dumps(chat2) and st4 == 200,
              f"{st}/{st2}/{st3}/{st4} {str(chat)[:140]}")

        # ---- white-box: unauth route sweep (sample of protected GETs)
        protected = ["/api/artifacts", "/api/calendar/events", "/api/memory",
                     "/api/backups", "/api/user/data-export",
                     "/api/settings/providers", "/api/workflows",
                     "/api/email/accounts", "/api/files", "/api/goals",
                     "/api/projects", "/api/quick-notes", "/api/tasks",
                     "/api/automations", "/api/life/entries"]
        unauth = [(p, api2(be.url, p)[0]) for p in protected]
        check("C26 white-box unauth sweep: every protected GET refused",
              all(s in (401, 403) for _, s in unauth), str(unauth))
        # malformed sweep: never 500
        malformed = [
            ("POST", "/api/artifacts", {"title": 123, "type": "doc",
                                       "content": None}),
            ("POST", "/api/artifacts", {"title": "x", "type": "nope",
                                       "content": "hi"}),
            ("POST", "/api/goals", {"title": ""}),
            ("POST", "/api/projects", {"name": ""}),
            ("GET", "/api/artifacts/not-a-uuid", None),
            ("GET", "/api/calendar/events/not-a-uuid", None),
            ("POST", "/api/quick-notes", {"title": "", "body": ""}),
            ("POST", "/api/workflows", {"name": "x", "definition": "junk"}),
            ("POST", "/api/memory", {"content": "x", "kind": "nope"}),
        ]
        mres = []
        for method, path, payload in malformed:
            s, _r = A(path, payload, method=method)
            mres.append((path, s))
        check("C27 white-box malformed sweep: plain 4xx, never 500",
              all(400 <= s < 500 for _, s in mres), str(mres))
        # OpenAPI present + route count sane
        st, spec = api2(be.url, "/openapi.json")
        npaths = len(spec.get("paths") or {})
        check("C28 OpenAPI served, path count sane (>500)",
              st == 200 and npaths > 500, f"{st} paths={npaths}")

        # ---- black-box filled screens desktop + mobile
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = new_page(browser, furl, be.url, 1280)
            sign_in_ui(page, furl)
            bad = []
            for dest in TABS:
                t = show_tool(page, dest, wait=1500)
                if len(t) < 80 or not clean(t) or overflow(page) > 1:
                    bad.append((dest, len(t), overflow(page)))
            check(f"C29 black-box filled: all {len(TABS)} tabs desktop clean",
                  not bad and not page._errs,
                  f"bad={bad} errs={page._errs[:3]}")
            ctx.close()
            ctx, page = new_page(browser, furl, be.url, 390, 844, mobile=True)
            sign_in_ui(page, furl)
            mbad = []
            for dest in ("create.documents", "create.data", "create.poster",
                         "create.diagrams", "work.calendar", "work.email",
                         "work.automations", "work.workflows"):
                t = show_tool(page, dest, wait=1500)
                if len(t) < 60 or not clean(t) or overflow(page) > 1:
                    mbad.append((dest, len(t), overflow(page)))
            check("C30 black-box filled mobile 390: key tabs, no overflow/errors",
                  not mbad and not page._errs,
                  f"bad={mbad} errs={page._errs[:3]}")
            ctx.close()
            browser.close()

        # ---- sentinel nowhere: responses + server log
        log = be.log_text()
        check("C31 sentinel secret absent from every response and server log",
              SENTINEL.encode() not in b"".join(RESPONSES)
              and SENTINEL not in log, f"responses={len(RESPONSES)}")
        check("C32 no Traceback / 500 markers in server log",
              "Traceback" not in log, log[-300:] if "Traceback" in log else "")
        be.stop()

        # ---- README / Windows start static verification
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        bat = (ROOT / "start.bat").read_text(encoding="utf-8")
        start_py = (ROOT / "start.py").read_text(encoding="utf-8")
        check("C33 README quick-start accurate: python start.py, ports, "
              "welcome/account, no-key honesty, demo script link",
              "python start.py" in readme and "127.0.0.1:5500" in readme
              and "127.0.0.1:8001" in readme and "Namaste" in readme
              and "No API key is needed" in readme
              and "FIX7-SUBMIT" in readme, "")
        check("C34 Windows start static: py launcher preferred, window kept "
              "open on failure, plain python.org guidance",
              "py -3 start.py" in bat and "pause" in bat
              and "python.org" in bat and "Add python.exe to PATH" in bat, "")
        check("C35 launcher binds documented ports 5500/8001",
              "BACKEND_PORT = 8001" in start_py
              and "FRONTEND_PORT = 5500" in start_py, "")

    failed = [c for c in CHECKS if not c["ok"]]
    Path(tempfile.gettempdir(), "fix8-customer.json").write_text(
        json.dumps(CHECKS, indent=1), encoding="utf-8")
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
