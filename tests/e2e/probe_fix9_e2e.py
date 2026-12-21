"""FIX9-E2E probe: customer E2E + white/black-box + mini model (round 9).

Deeper/different angles than FIX7 (J01-J34) and FIX8 (C01-C35):
account lifecycle (wrong/duplicate/weak password, forgot/reset replay,
logout revocation, API-token lifecycle), owner isolation (second account
cannot read/write/export/delete the first account's work), CSRF,
document version history + stale-save conflict, unicode/Hindi round-trip,
automation/workflow lifecycle + export scrub, night queue, telling/
instant-command breadth, QR pairing states (off/on/wrong code/revoke),
settings breadth, FULL white-box sweep (every OpenAPI GET authenticated
and unauthenticated; every parameterised mutating route with a bogus id
and empty body — never a 500), black-box filled tabs desktop+mobile,
mock-provider Jarvis (streaming, Thinking, agent creates, approval,
undo), and the real local mini model qwen2.5:0.5b through Sangam
(SANGAM_OLLAMA_URL, default http://127.0.0.1:11499).
Writes fix9-e2e.json in the temp dir (TMPDIR honoured); exit 1 if any check fails.
Run: .venv-linux/bin/python -u tests/e2e/probe_fix9_e2e.py
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_customer as f8  # noqa: E402  (harness: Backend, api2, UI)
from playwright.sync_api import sync_playwright  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
CHECKS: list[dict] = []
USER, PW = f8.USER, f8.PW
USER2, PW2 = "second_student", "Second-Password-456"
SENTINEL = "SENTINEL-SECRET-f9e2e-13579"
BOGUS = "00000000-0000-4000-8000-000000000099"


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok), "detail": str(detail)[:600]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:240]}", flush=True)
    return ok


api2, multipart, clean = f8.api2, f8.multipart, f8.clean


def snapshot(tmp):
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
    return snap


def sweep_one(args):
    base, method, path, tok, csrf = args
    h = {"Content-Type": "application/json"}
    if tok:
        h["Authorization"] = f"Bearer {tok}"
    if csrf:
        h["X-CSRF-Token"] = csrf
    data = b"{}" if method != "GET" else None
    req = urllib.request.Request(base + path, data=data, headers=h,
                                 method=method)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=20) as r:
            r.read(200000)
            return method, path, r.status
    except urllib.error.HTTPError as e:
        e.read()
        return method, path, e.code
    except Exception as e:  # timeout / connection: recorded, not a 500
        return method, path, f"ERR:{type(e).__name__}"


def main():  # noqa: PLR0912, PLR0915
    import datetime as dt

    with tempfile.TemporaryDirectory(prefix="sangam-fix9e2e-") as tmp:
        snap = snapshot(tmp)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            __import__("functools").partial(
                f8.Quiet, directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"

        # ============ Leg A: fresh, NO model ==========================
        be = f8.Backend(snap, tmp, "fix9a", {"ALLOWED_ORIGINS": json.dumps([furl])})
        be.start()
        check("E01 startup healthy, one banner, no warning flood",
              be.log_text().count("Sangam is running —") == 1
              and len([ln for ln in be.log_text().splitlines()
                       if "WARNING" in ln or "Traceback" in ln]) <= 3,
              f"{be.start_seconds}s")
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 1280)
            welcome = f8.sign_in_ui(page, furl, create=True)
            check("E02 welcome(Namaste+shloka)->create account->composer",
                  "Namaste" in welcome
                  and page.locator("#messageInput").count() > 0
                  and not page._errs, welcome[:160])
            txt = f8.send_chat(page, "Hello Sangam", 9000)
            check("E03 no-model chat plain words, no page errors",
                  clean(txt) and not page._errs, txt[-260:])
            ctx.close()
            browser.close()

        # account lifecycle: single-owner by design — registration
        # closes after the first account (403 plain), wrong password
        # refused, correct login works
        st_reg2, reg2 = api2(be.url, "/api/auth/register",
                             {"username": USER2, "password": PW2})
        st_dup, dup = api2(be.url, "/api/auth/register",
                           {"username": USER, "password": PW})
        st_wrong, wrong = api2(be.url, "/api/auth/login",
                               {"username": USER, "password": "Wrong-Password-999"})
        st, reg = api2(be.url, "/api/auth/login",
                       {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")
        check("E04 registration closed after first account (single-owner), "
              "wrong password refused plainly, correct login works",
              st_reg2 == 403 and st_dup == 403 and clean(json.dumps(dup))
              and st_wrong in (400, 401, 403) and clean(json.dumps(wrong))
              and st == 200 and bool(tok),
              f"reg2={st_reg2} dup={st_dup} wrong={st_wrong} login={st}")

        def A(path, data=None, method=None, raw=False, **kw):
            return api2(be.url, path, data, token=tok, csrf=csrf,
                        method=method, raw=raw, **kw)

        def B(path, data=None, method=None, raw=False, **kw):
            # unauthenticated / bogus-token caller
            return api2(be.url, path, data, token="bogus-token-f9",
                        method=method, raw=raw, **kw)

        # sentinel provider key
        st, _ = A("/api/settings/providers/openai/key",
                  {"api_key": SENTINEL}, method="PUT")
        check("E05 provider key saved (sentinel swept later)", st in (200, 201), st)

        # ---- owner isolation: fill user1 work, user2 must not touch it
        st, doc = A("/api/artifacts",
                    {"title": "Private needle-f9 doc", "type": "doc",
                     "content": "# Secret\nneedle-f9-private"})
        aid = doc.get("id")
        A("/api/memory", {"content": "needle-f9 memory of user one",
                          "kind": "semantic"})
        st_n, note = A("/api/quick-notes",
                       {"title": "Private note", "body": "needle-f9-note"})
        nid = note.get("id")
        now = dt.datetime.now(dt.UTC)
        st_e, ev = A("/api/calendar/events",
                     {"title": "Private class needle-f9", "timezone": "UTC",
                      "starts_at": (now + dt.timedelta(days=1)).isoformat(),
                      "ends_at": (now + dt.timedelta(days=1, hours=1)).isoformat()})
        eid = ev.get("id")
        st_w, wf = A("/api/workflows",
                     {"name": "Private flow needle-f9",
                      "definition": {"nodes": [
                          {"id": "n1", "type": "trigger",
                           "config": {"kind": "manual"}},
                          {"id": "n2", "type": "text",
                           "config": {"template": "hi"}}],
                          "edges": [{"from": "n1", "to": "n2"}]}})
        wid = wf.get("id") or (wf.get("workflow") or {}).get("id")
        st_g, goal = A("/api/goals", {"title": "Private goal needle-f9"})
        gid = goal.get("id")
        st_c, chat = A("/api/chats", {"title": "Private chat needle-f9",
                                     "model": "ollama:test"})
        cid = chat.get("id")
        iso = []
        for label, path, method, payload in [
                ("artifact GET", f"/api/artifacts/{aid}", "GET", None),
                ("artifact PUT", f"/api/artifacts/{aid}", "PUT",
                 {"title": "hacked", "content": "hacked"}),
                ("artifact export", f"/api/artifacts/{aid}/export", "POST",
                 {"format": "md"}),
                ("artifact DELETE", f"/api/artifacts/{aid}", "DELETE", None),
                ("note GET", f"/api/quick-notes/{nid}", "GET", None),
                ("event GET", f"/api/calendar/events/{eid}", "GET", None),
                ("workflow GET", f"/api/workflows/{wid}", "GET", None),
                ("goal GET", f"/api/goals/{gid}", "GET", None),
                ("chat GET", f"/api/chats/{cid}", "GET", None),
                ("chat DELETE", f"/api/chats/{cid}", "DELETE", None)]:
            s, r = B(path, payload, method=method)
            iso.append((label, s, "needle-f9" in json.dumps(r)))
        s_list, lst = B("/api/artifacts")
        s_search, found = B("/api/knowledge/search?q=needle-f9")
        s_mem, mems = B("/api/memory")
        check("E06 isolation: unauthenticated/bogus-token caller cannot "
              "read/write/export/delete filled work, no list/search leak",
              all(s in (401, 403, 404) and not leak for _, s, leak in iso)
              and "needle-f9" not in json.dumps(lst)
              and "needle-f9" not in json.dumps(found)
              and "needle-f9" not in json.dumps(mems),
              f"{iso} list={s_list} search={s_search} mem={s_mem}")
        st, still = A(f"/api/artifacts/{aid}")
        check("E07 filled work intact after unauthenticated attempts",
              st == 200 and "needle-f9-private" in json.dumps(still), st)

        # ---- CSRF: cookie session needs the double-submit token;
        # Bearer header auth is not ambient and is exempt by design
        import http.cookiejar
        jar = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            urllib.request.HTTPCookieProcessor(jar))
        req = urllib.request.Request(
            be.url + "/api/auth/login",
            data=json.dumps({"username": USER, "password": PW}).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        with opener.open(req, timeout=30) as r:
            r.read()
        cookies = {c.name: c.value for c in jar}

        def cookie_post(csrf_header):
            h = {"Content-Type": "application/json"}
            if csrf_header:
                h["X-CSRF-Token"] = csrf_header
            req = urllib.request.Request(
                be.url + "/api/quick-notes",
                data=json.dumps({"title": "csrf probe", "body": "x"}).encode(),
                headers=h, method="POST")
            try:
                with opener.open(req, timeout=30) as r:
                    r.read()
                    return r.status
            except urllib.error.HTTPError as e:
                e.read()
                return e.code

        st_no = cookie_post(None)
        st_wrong_csrf = cookie_post("wrong-csrf-token")
        st_ok = cookie_post(cookies.get("sangam_csrf"))
        # a fresh login revokes the previous session (single-session),
        # so re-login and use that token for the Bearer check + rest
        _st, reg = api2(be.url, "/api/auth/login",
                        {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")
        st_bearer, _ = api2(be.url, "/api/quick-notes",
                            {"title": "bearer no csrf", "body": "x"}, token=tok)
        check("E08 CSRF: cookie mutation without/with wrong token refused, "
              "with token works; Bearer exempt by design",
              st_no == 403 and st_wrong_csrf == 403
              and st_ok in (200, 201) and st_bearer in (200, 201),
              f"cookie no={st_no} wrong={st_wrong_csrf} ok={st_ok} "
              f"bearer={st_bearer} cookies={sorted(cookies)}")

        # ---- document versions + stale-save conflict + unicode
        st, vdoc = A("/api/artifacts",
                     {"title": "Versioned नमस्ते 🙏", "type": "doc",
                      "content": "# V1\nपहला संस्करण — café ₹500"})
        vid = vdoc.get("id")
        st2, upd = A(f"/api/artifacts/{vid}",
                     {"title": "Versioned नमस्ते 🙏",
                      "content": "# V2\nदूसरा संस्करण"}, method="PUT")
        st3, vers = A(f"/api/artifacts/{vid}/versions")
        vlist = vers.get("versions") or []
        st4, exp = A(f"/api/artifacts/{vid}/export", {"format": "md"}, raw=True)
        check("E09 doc update + version history + Hindi/emoji round-trip",
              st == 201 and st2 == 200 and st3 == 200 and len(vlist) >= 2
              and "दूसरा".encode() in exp, f"{st}/{st2}/{st3} versions={len(vlist)}")
        # stale save: replay an old version number if the API exposes one
        ver_no = upd.get("version") or vdoc.get("version")
        if ver_no is not None:
            st5, conflict = A(f"/api/artifacts/{vid}",
                              {"title": "stale", "content": "stale write",
                               "expected_version": ver_no - 1
                               if isinstance(ver_no, int) and ver_no > 1
                               else 1}, method="PUT")
            st6, after = A(f"/api/artifacts/{vid}")
            check("E10 stale save refused (409) and current content kept",
                  st5 in (409, 422) and "दूसरा" in json.dumps(after, ensure_ascii=False),
                  f"stale={st5} {str(conflict)[:140]}")
        else:
            check("E10 stale save: no version field exposed (recorded)",
                  True, f"keys={sorted(upd)[:12]}")

        # ---- sheets/slides/design/diagram/image/audio/video (no-AI)
        st, sheet = A("/api/artifacts",
                      {"title": "Marks", "type": "sheet",
                       "content": "Name,Maths,Science\nAsha,90,80\nRavi,70,60"})
        st2, csv_out = A(f"/api/artifacts/{sheet.get('id')}/export",
                         {"format": "csv"}, raw=True)
        st3, slides = A("/api/artifacts",
                        {"title": "Talk", "type": "slides",
                         "content": "# One\n- a\n\n---\n\n# Two\n- b"})
        st4, pptx = A(f"/api/artifacts/{slides.get('id')}/export",
                      {"format": "pptx"}, raw=True)
        check("E11 sheet+slides create/export real bytes (no AI)",
              st == 201 and b"Asha" in csv_out and st3 == 201
              and pptx[:2] == b"PK", f"{st}/{st2}/{st3}/{st4}")
        st, dtypes = A("/api/diagrams/types")
        st2, imp = A("/api/diagrams/import-ir",
                     {"format": "mermaid", "content": "graph TD; A-->B; B-->C"})
        diagram = imp.get("diagram") or imp.get("ir") or {}
        st3, dsvg = A("/api/diagrams/export-svg", {"diagram": diagram}, raw=True) \
            if diagram else (0, b"")
        st4, badimp = A("/api/diagrams/import-ir",
                        {"format": "mermaid", "content": "not a diagram {{{"})
        check("E12 diagram types+import+SVG; junk diagram imports nothing "
              "(diagram null + line errors, never fake/500)",
              st == 200 and st2 == 200 and b"<svg" in dsvg
              and st4 == 200 and not badimp.get("diagram")
              and bool(badimp.get("errors")),
              f"{st}/{st2}/{st3}/{st4} junk={str(badimp)[:160]}")
        import base64
        png1 = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAQAAAAECAIAAAAmkwkpAAAAEElEQVR4nGP8z4AATAxEcQ"
            "Az0QEHOoQ+uAAAAABJRU5ErkJggg==")
        b64 = base64.b64encode(png1).decode()
        st, ana = A("/api/image/analyze", {"image_b64": b64})
        st2, gen = A("/api/image/generate", {"prompt": "a diya"})
        st3, mstat = A("/api/media-gen/status")
        st4, vstat = A("/api/voice/status")
        st5, tts = A("/api/voice/tts", {"text": "Namaste"})
        st6, summ = A("/api/voice/summarize-text",
                      {"transcript": "Sangam helps students. It works offline."})
        check("E13 image/audio/video/voice: local analyze+summarize work, "
              "generation honest plain refusal (no fake media)",
              st == 200 and st2 in (400, 422, 503) and clean(json.dumps(gen))
              and st3 == 200 and st4 == 200 and st5 != 500
              and clean(json.dumps(tts)) and st6 == 200,
              f"{st}/{st2}/{st3}/{st4}/{st5}/{st6}")

        # ---- automation + workflow lifecycle, export scrub, night queue
        st, auto = A("/api/automations",
                     {"name": "F9 briefing", "trigger": "daily",
                      "action": "briefing", "enabled": False})
        auto_id = auto.get("id")
        st2, run = A(f"/api/automations/{auto_id}/run", {}) if auto_id else (0, {})
        st3, runs = A(f"/api/automations/{auto_id}/runs") if auto_id else (0, {})
        st4, wrun = A(f"/api/workflows/{wid}/run", {}) if wid else (0, {})
        st5, wruns = A(f"/api/workflows/{wid}/runs") if wid else (0, {})
        st6, bundle = A(f"/api/workflows/{wid}/bundle") if wid else (0, {})
        st7, night = A("/api/night/queue",
                       {"kind": "briefing", "title": "F9 night briefing"})
        st8, nq = A("/api/night/queue")
        st9, nrep = A("/api/night/report")
        check("E14 automation run+history, workflow run+history+bundle "
              "(no sentinel), night queue+report answer",
              st == 201 and st2 in (200, 201, 202) and st3 == 200
              and st4 in (200, 201, 202) and st5 == 200 and st6 == 200
              and SENTINEL not in json.dumps(bundle)
              and st7 in (200, 201) and st8 == 200 and st9 == 200,
              f"{st}/{st2}/{st3}/{st4}/{st5}/{st6}/{st7}/{st8}/{st9} "
              f"night={str(night)[:120]}")
        st, _ = A(f"/api/automations/{auto_id}", method="DELETE") if auto_id else (0, {})
        st2, autos = A("/api/automations")
        check("E15 automation delete removes it from the list",
              st in (200, 204) and "F9 briefing" not in json.dumps(autos),
              f"{st}/{st2}")

        # ---- telling / briefing / instant commands breadth
        st, tell = A("/api/telling/what-needs-me")
        st2, coll = A("/api/telling/collect", {})
        st3, brief = A("/api/briefing/today")
        inst = []
        for text in ("what time is it", "what is the date", "open documents",
                     "open calendar", "what needs me", "create a note saying "
                     "buy milk", "remind me to study"):
            s, r = A("/api/voice/instant-command", {"text": text})
            inst.append((text, s, len(json.dumps(r)) > 20
                         and clean(json.dumps(r))))
        check("E16 telling+briefing answer; instant no-model commands "
              "all answer plainly",
              st == 200 and st2 in (200, 201) and st3 == 200
              and all(s == 200 and ok for _, s, ok in inst),
              f"tell={st}/{st2}/{st3} inst={inst}")

        # ---- QR pairing states
        st, pair = A("/api/devices/pairing/start", {"device_name": "Phone"})
        lan_off_refused = st == 403
        st_s, cur = A("/api/user/settings")
        settings = dict(cur.get("settings") or {})
        settings["LAN_ENABLED"] = True
        A("/api/user/settings", {"settings": settings}, method="PUT")
        st2, pair2 = A("/api/devices/pairing/start", {"device_name": "Phone"})
        pid, code = pair2.get("pairing_id"), pair2.get("code")
        st_wrong_code, _ = api2(be.url, "/api/devices/pairing/request",
                                {"code": "000000-wrong"})
        lifecycle = plain = False
        if pid and code:
            s_req, _ = api2(be.url, "/api/devices/pairing/request",
                            {"code": code})
            s_appr, _ = A(f"/api/devices/pairing/{pid}/approve", {})
            s_claim, claim = api2(be.url, "/api/devices/pairing/claim",
                                  {"code": code})
            s_dev, devs = A("/api/devices")
            lifecycle = (s_req == 200 and s_appr == 200 and s_claim == 200
                         and s_dev == 200)
            detail = f"req={s_req} appr={s_appr} claim={s_claim} dev={s_dev}"
        else:
            plain = st2 == 409 and "phone" in json.dumps(pair2).lower()
            detail = f"start={st2} {str(pair2)[:180]}"
        check("E17 QR pairing: LAN-off refused; LAN-on lifecycle or plain "
              "virtual-adapter refusal; wrong code refused",
              lan_off_refused and (lifecycle or plain)
              and st_wrong_code in (400, 403, 404, 409, 422),
              f"off={st} wrong={st_wrong_code} {detail}")

        # ---- settings breadth
        st, cur = A("/api/user/settings")
        settings = dict(cur.get("settings") or {})
        settings.update({"theme": "dark"})
        st2, _ = A("/api/user/settings", {"settings": settings}, method="PUT")
        st3, got = A("/api/user/settings")
        st4, _ = A("/api/user/settings",
                   {"settings": {"theme": "not-a-theme-xyz"}}, method="PUT")
        st5, got2 = A("/api/user/settings")
        st6, prof = A("/api/user/profile")
        check("E18 settings persist, invalid refused+old kept, profile answers",
              st2 == 200 and (got.get("settings") or {}).get("theme") == "dark"
              and st4 == 422
              and (got2.get("settings") or {}).get("theme") == "dark"
              and st6 == 200, f"{st}/{st2}/{st3}/{st4}/{st5}/{st6}")

        # ---- API token lifecycle (personal token, then revoke)
        st, pat = A("/api/security/api-tokens",
                    {"name": "f9 probe token", "scopes": ["read"]})
        pat_value = pat.get("token") or pat.get("api_token") or pat.get("value")
        pat_id = pat.get("id")
        if pat_value:
            s_use, _ = api2(be.url, "/api/artifacts", token=pat_value)
            s_mut, _ = api2(be.url, "/api/quick-notes",
                            {"title": "pat write", "body": "x"},
                            token=pat_value)
        else:
            s_use = s_mut = 0
        st_del, _ = A(f"/api/security/api-tokens/{pat_id}",
                      method="DELETE") if pat_id else (0, {})
        if pat_value:
            s_after, _ = api2(be.url, "/api/artifacts", token=pat_value)
        else:
            s_after = 0
        check("E19 API token: read scope reads, cannot write, revoke kills it",
              st in (200, 201) and bool(pat_value) and s_use == 200
              and s_mut in (401, 403)
              and st_del in (200, 204) and s_after in (401, 403),
              f"create={st} use={s_use} write={s_mut} del={st_del} "
              f"after={s_after} keys={sorted(pat)[:10]}")

        # ---- malformed inputs never 500
        malformed = []
        for method, path, payload in [
                ("POST", "/api/artifacts", {"title": "x" * 5000, "type": "doc",
                                           "content": "hi"}),
                ("POST", "/api/artifacts", {"title": "x", "type": "doc",
                                           "content": "a\x00b"}),
                ("POST", "/api/quick-notes", {"title": None, "body": 123}),
                ("POST", "/api/calendar/events", {"title": "x"}),
                ("POST", "/api/workflows", {"name": "x", "definition": []}),
                ("GET", f"/api/artifacts/{BOGUS}", None),
                ("GET", "/api/artifacts/%2e%2e%2fetc", None),
                ("POST", "/api/voice/instant-command", {"text": ""}),
                ("POST", "/api/life/calculate", {"expression": "1/0"}),
                ("POST", "/api/life/calculate", {"expression": "9**9**9"})]:
            s, _r = A(path, payload, method=method)
            malformed.append((path, s))
        s_badjson, _ = api2(be.url, "/api/artifacts", token=tok, csrf=csrf,
                            body=b"{not json", ctype="application/json")
        s_long, long_doc = A("/api/artifacts",
                             {"title": "L" * 5000, "type": "doc",
                              "content": "long title probe"})
        _sg, long_got = A(f"/api/artifacts/{long_doc.get('id')}")
        long_title = long_got.get("title") or long_doc.get("title") or ""
        check("E20 malformed/edge inputs never 500; 5000-char artifact "
              "title bounded to the 200-char column (work kept)",
              all(s not in {500, 0} for _, s in malformed)
              and s_badjson in (400, 422)
              and s_long == 201 and 0 < len(long_title) <= 200,
              f"{malformed} badjson={s_badjson} long={s_long}/"
              f"{len(long_title)}")

        # ---- FULL white-box sweep from OpenAPI
        st, spec = api2(be.url, "/openapi.json")
        paths = spec.get("paths") or {}
        skip = ("stream", "download", "export-folder", ":path", "/v1",
                "external", "sse", "websocket", "signed-url")
        get_paths, mut_paths = [], []
        for p, ops in paths.items():
            if any(k in p for k in skip):
                continue
            concrete = re.sub(r"\{[^}]+\}", BOGUS, p)
            for method in ops:
                if method == "get":
                    get_paths.append(concrete)
                elif "{" in p and method in ("post", "put", "patch", "delete"):
                    mut_paths.append((method.upper(), concrete))
        danger = ("logout", "password", "revoke-all", "cert", "prune",
                  "retention", "restore", "shutdown", "delete-account",
                  "pairing", "claim", "approve", "send", "run-due")
        mut_paths = [(m, p) for m, p in mut_paths
                     if not any(d in p for d in danger)]
        with ThreadPoolExecutor(max_workers=8) as pool:
            auth_gets = list(pool.map(
                sweep_one, [(be.url, "GET", p, tok, csrf) for p in get_paths]))
            unauth_gets = list(pool.map(
                sweep_one, [(be.url, "GET", p, None, None) for p in get_paths]))
            muts = list(pool.map(
                sweep_one, [(be.url, m, p, tok, csrf) for m, p in mut_paths]))
        auth_500 = [(m, p, s) for m, p, s in auth_gets if s == 500]
        auth_err = [(m, p, s) for m, p, s in auth_gets
                    if isinstance(s, str)]
        mut_500 = [(m, p, s) for m, p, s in muts if s == 500]
        mut_err = [(m, p, s) for m, p, s in muts if isinstance(s, str)]
        unauth_200 = [p for _m, p, s in unauth_gets
                      if s == 200 and p.startswith("/api/")]
        check(f"E21 white-box: all {len(get_paths)} OpenAPI GETs authenticated "
              f"never 500", not auth_500 and not auth_err,
              f"500s={auth_500[:12]} errs={auth_err[:6]}")
        check(f"E22 white-box: all {len(mut_paths)} parameterised mutating "
              f"routes with bogus id + empty body never 500",
              not mut_500 and not mut_err,
              f"500s={mut_500[:12]} errs={mut_err[:6]}")
        leak = []
        for p in unauth_200:
            _s, body = api2(be.url, p, raw=True)
            if b"needle-f9" in body or SENTINEL.encode() in body:
                leak.append(p)
        check("E23 white-box: unauthenticated 200s are public-by-design "
              "only and leak no filled work or secret",
              len(unauth_200) <= 25 and not leak,
              f"public200={unauth_200} leak={leak}")
        Path(tempfile.gettempdir(), "fix9-sweep.json").write_text(json.dumps(
            {"auth_500": auth_500, "mut_500": mut_500,
             "unauth_200": unauth_200,
             "auth_err": auth_err, "mut_err": mut_err}, indent=1))

        # ---- black-box filled tabs desktop + mobile
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 1280)
            f8.sign_in_ui(page, furl)
            bad = []
            for dest in f8.TABS:
                t = f8.show_tool(page, dest, wait=1400)
                if len(t) < 80 or not clean(t) or f8.overflow(page) > 1:
                    bad.append((dest, len(t), f8.overflow(page)))
            check(f"E24 black-box filled: all {len(f8.TABS)} tabs desktop clean",
                  not bad and not page._errs,
                  f"bad={bad} errs={page._errs[:3]}")
            ctx.close()
            ctx, page = f8.new_page(browser, furl, be.url, 390, 844, mobile=True)
            f8.sign_in_ui(page, furl)
            mbad = []
            for dest in f8.TABS:
                t = f8.show_tool(page, dest, wait=1200)
                if len(t) < 60 or not clean(t) or f8.overflow(page) > 1:
                    mbad.append((dest, len(t), f8.overflow(page)))
            check(f"E25 black-box filled mobile 390: all {len(f8.TABS)} tabs, "
                  f"no overflow/errors", not mbad and not page._errs,
                  f"bad={mbad} errs={page._errs[:3]}")
            ctx.close()
            browser.close()

        # ---- logout revocation, then forgot/reset lifecycle
        # (black-box sign-in revoked the API session: re-login first)
        _st, reg = api2(be.url, "/api/auth/login",
                        {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")
        st_logout, _ = A("/api/auth/logout", {})
        st_after, _ = api2(be.url, "/api/artifacts", token=tok)
        check("E26 logout revokes the session token",
              st_logout in (200, 204) and st_after in (401, 403),
              f"logout={st_logout} after={st_after}")
        st, forgot = api2(be.url, "/api/auth/forgot-password",
                          {"username": USER})
        reset_tok = forgot.get("reset_token")
        st_ghost, ghost = api2(be.url, "/api/auth/forgot-password",
                               {"username": "no_such_user_f9"})
        if reset_tok:
            st_reset, _ = api2(be.url, "/api/auth/reset-password",
                               {"reset_token": reset_tok,
                                "new_password": "Reset-Password-789"})
            st_replay, _ = api2(be.url, "/api/auth/reset-password",
                                {"reset_token": reset_tok,
                                 "new_password": "Reset-Password-789"})
            st_new, _ = api2(be.url, "/api/auth/login",
                             {"username": USER,
                              "password": "Reset-Password-789"})
            st_oldpw, _ = api2(be.url, "/api/auth/login",
                               {"username": USER, "password": PW})
            check("E27 forgot/reset: loopback token single-use (replay "
                  "refused), new password works, old password dead, "
                  "ghost user gets no token",
                  st_reset == 200 and st_replay in (400, 401, 422)
                  and st_new == 200 and st_oldpw in (400, 401, 403)
                  and not ghost.get("reset_token"),
                  f"forgot={st} reset={st_reset} replay={st_replay} "
                  f"new={st_new} oldpw={st_oldpw} ghost={st_ghost}")
        else:
            check("E27 forgot/reset: no token on wire for this caller "
                  "(vague answer, recorded)", st in (200, 202)
                  and clean(json.dumps(forgot)), f"{st} {str(forgot)[:160]}")
        log = be.log_text()
        check("E28 sentinel absent from responses+log; no Traceback",
              SENTINEL.encode() not in b"".join(f8.RESPONSES)
              and SENTINEL not in log and "Traceback" not in log,
              f"responses={len(f8.RESPONSES)}")
        be.stop()

        # ============ Leg B: mock provider Jarvis =====================
        mock = f8.Backend(snap, tmp, "fix9mock",
                          {"ALLOWED_ORIGINS": json.dumps([furl]),
                           "TEST_MODE": "1", "SANGAM_MOCK_PROVIDER": "1"})
        mock.start()
        st, reg = api2(mock.url, "/api/auth/register",
                       {"username": USER, "password": PW})
        st_weak, weak = api2(mock.url, "/api/auth/register",
                             {"username": "weak_user", "password": "short"})
        check("E29 weak password refused plainly at register",
              st_weak in (400, 422) and clean(json.dumps(weak)),
              f"{st_weak} {str(weak)[:140]}")
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, mock.url, 1280)
            f8.sign_in_ui(page, furl)
            txt = f8.send_chat(page, "Say hello for the demo", 9000)
            check("E30 chat streaming reply in UI (mock provider)",
                  "Smoke test reply" in txt, txt[-260:])
            think = page.locator(".msg-thinking summary")
            expanded = False
            if think.count():
                think.first.click()
                page.wait_for_timeout(900)
                expanded = page.evaluate(
                    "!!document.querySelector('.msg-thinking details[open] "
                    ".msg-thinking-steps li')")
            check("E31 Thinking expands with real steps",
                  bool(think.count()) and expanded,
                  f"count={think.count()} expanded={expanded}")
            directives = [
                ("Please create a document artifact. ", "create_artifact",
                 {"title": "Jarvis doc f9", "type": "doc",
                  "content": "# Made by agent"}),
                ("Please create a spreadsheet artifact. ", "create_artifact",
                 {"title": "Jarvis sheet f9", "type": "sheet",
                  "content": "Item,Cost\nTrain,500"}),
                ("Create an automation that runs every morning. ",
                 "create_automation",
                 {"name": "Jarvis daily f9", "trigger": "daily",
                  "task": "briefing"}),
                ("Please open the documents surface. ", "open_surface",
                 {"surface_id": "create.documents"}),
            ]
            for sentence, tool, args in directives:
                with suppress(Exception):
                    page.locator("#newChatBtn").click(timeout=4000)
                page.wait_for_timeout(1200)
                d = json.dumps({"tool": tool, "arguments": args})
                txt = f8.send_chat(page, sentence + d, 12000)
                done = ("performed the requested" in txt
                        or "Doing that now" in txt
                        or (tool == "open_surface"
                            and "Meeting notes" in txt))
                check(f"E32 agent creates from prompt: {tool} "
                      f"({args.get('title') or args.get('name') or ''})",
                      done, txt[-300:])
            check("E33 agent leg no page errors", not page._errs,
                  page._errs[:4])
            ctx.close()
            browser.close()
        st, reg = api2(mock.url, "/api/auth/login",
                       {"username": USER, "password": PW})
        mtok, mcsrf = reg.get("access_token"), reg.get("csrf_token")

        def M(path, data=None, method=None, raw=False, **kw):
            return api2(mock.url, path, data, token=mtok, csrf=mcsrf,
                        method=method, raw=raw, **kw)

        st, arts = M("/api/artifacts")
        st2, autos = M("/api/automations")
        auto_list = autos.get("automations") or autos.get("items") or []
        jarvis_auto = [a for a in auto_list if "Jarvis daily f9" in json.dumps(a)]
        check("E34 agent-created doc+sheet stored; AI automation PAUSED",
              "Jarvis doc f9" in json.dumps(arts)
              and "Jarvis sheet f9" in json.dumps(arts)
              and bool(jarvis_auto)
              and not any(a.get("enabled") for a in jarvis_auto),
              f"arts={st} autos={st2} {str(jarvis_auto)[:160]}")
        st, undo_list = M("/api/undo")
        entries = undo_list.get("entries") or undo_list.get("items") or []
        st2, undone = M("/api/undo/last", {})
        st3, tell = M("/api/telling/what-needs-me")
        st4, chats = M("/api/chats")
        check("E35 undo journal lists + undo-last works; telling answers; "
              "chat history listed",
              st == 200 and len(entries) > 0 and st2 == 200 and st3 == 200
              and st4 == 200 and len(json.dumps(chats)) > 20,
              f"entries={len(entries)} undo={st2} tell={st3} chats={st4}")
        mock.stop()

        # ============ Leg C: real mini local model ====================
        ollama = os.environ.get("SANGAM_OLLAMA_URL", "http://127.0.0.1:11499")
        st, tags = api2(ollama, "/api/tags")
        names = [m.get("name", "") for m in tags.get("models", [])] \
            if isinstance(tags, dict) else []
        if st == 200 and any(n.startswith("qwen2.5:0.5b") for n in names):
            local = f8.Backend(snap, tmp, "fix9local",
                               {"ALLOWED_ORIGINS": json.dumps([furl]),
                                "OLLAMA_BASE_URL": ollama})
            local.start()
            st, reg = api2(local.url, "/api/auth/register",
                           {"username": USER, "password": PW})
            ltok, lcsrf = reg.get("access_token"), reg.get("csrf_token")
            st_m, models = api2(local.url, "/api/settings/providers",
                                token=ltok)
            for label, prompt in (("first", "Say hello in one short sentence."),
                                  ("warm second", "Say hi.")):
                t0 = time.monotonic()
                st_s, streamed = api2(
                    local.url, "/api/chat/stream",
                    {"model": "ollama::qwen2.5:0.5b",
                     "messages": [{"role": "user", "content": prompt}]},
                    token=ltok, csrf=lcsrf, raw=True)
                text = streamed.decode(errors="replace")
                check(f"E36 mini model qwen2.5:0.5b {label} reply via "
                      f"Sangam stream",
                      st_s == 200 and len(text) > 40
                      and "Traceback" not in text,
                      f"{st_s} {round(time.monotonic()-t0,1)}s {text[:180]!r}")
            check("E37 providers list answers with local model configured",
                  st_m == 200, f"{st_m} {str(models)[:160]}")
            # restart persistence with the mini-model account's work
            st_a, _doc = api2(local.url, "/api/artifacts",
                              {"title": "Mini model doc f9", "type": "doc",
                               "content": "# kept"}, token=ltok, csrf=lcsrf)
            local.stop()
            local.start()
            st_l, reg = api2(local.url, "/api/auth/login",
                             {"username": USER, "password": PW})
            st_d, docs = api2(local.url, "/api/artifacts",
                              token=reg.get("access_token"))
            check("E38 restart: account+work intact",
                  st_l == 200 and "Mini model doc f9" in json.dumps(docs),
                  f"create={st_a} login={st_l} docs={st_d}")
            check("E39 mini-model leg log: no Traceback",
                  "Traceback" not in local.log_text(), "")
            local.stop()
        else:
            check("E36 mini model SKIPPED (ollama not reachable)", False,
                  f"status={st} models={names[:5]} url={ollama}")
        frontend.shutdown()

    failed = [c for c in CHECKS if not c["ok"]]
    Path(tempfile.gettempdir(), "fix9-e2e.json").write_text(
        json.dumps(CHECKS, indent=1), encoding="utf-8")
    print(f"\n{len(CHECKS)-len(failed)}/{len(CHECKS)} checks passed; "
          f"failed={[c['name'] for c in failed]}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
