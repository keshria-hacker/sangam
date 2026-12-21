"""P51B74-G verification probe: mic beside Send geometry at
1280/900/390/320 (overflow 0), Thinking real steps, transparent
output, snake code complete fence + compiles + finish stop with
real local qwen2.5:0.5b via Ollama on 127.0.0.1:11499.

Run: TMPDIR=/dev/shm/p51b74g ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b74_g.py
Writes /dev/shm/p51b74g/h.json. Exit 1 if any check fails.
"""
import functools
import json
import re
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
MODEL = "ollama::qwen2.5:0.5b"


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok),
                   "detail": str(detail)[:4000]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:600]}",
          flush=True)
    Path("/dev/shm/p51b74g/h.json").write_text(
        json.dumps(CHECKS, indent=1), encoding="utf-8")
    return ok


def main():
    ollama_up = False
    with suppress(Exception):
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}))
        with opener.open("http://127.0.0.1:11499/api/tags",
                         timeout=3) as r:
            ollama_up = "qwen2.5:0.5b" in r.read().decode()
    check("H00 ollama qwen2.5:0.5b reachable on 11499", ollama_up)
    with tempfile.TemporaryDirectory(prefix="sangam-p51b74g-") as tmp:
        snap = f9.snapshot(tmp)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(f8.Quiet,
                              directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever,
                         daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"
        env = {"ALLOWED_ORIGINS": json.dumps([furl]),
               "OLLAMA_BASE_URL": "http://127.0.0.1:11499",
               "OLLAMA_AUTO_START": "false"}
        be = f8.Backend(snap, tmp, "p51b74g", env)
        be.start()
        check("H01 backend healthy, no Traceback",
              "Traceback" not in be.log_text(),
              f"{be.start_seconds}s")
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch()
                ctx, page = f8.new_page(browser, furl, be.url, 1280)
                f8.sign_in_ui(page, furl, create=True)
                page.wait_for_timeout(2500)
                check("H02 composer visible after create account",
                      page.locator("#messageInput").first.is_visible(),
                      f"errs={page._errs[:3]}")
                # Mic beside Send geometry, 4 widths.
                for width in (1280, 900, 390, 320):
                    page.set_viewport_size(
                        {"width": width, "height": 850})
                    page.wait_for_timeout(700)
                    m = page.evaluate("""() => {
                      const r = id => { const e=document.getElementById(id);
                        if(!e) return null; const b=e.getBoundingClientRect();
                        const cs=getComputedStyle(e);
                        return {x:Math.round(b.x),y:Math.round(b.y),
                          w:Math.round(b.width),h:Math.round(b.height),
                          right:Math.round(b.right),
                          disp:cs.display,vis:cs.visibility}; };
                      return {mic:r('micBtn'), send:r('sendBtn'),
                        overflow:document.documentElement.scrollWidth
                          - window.innerWidth,
                        iw:window.innerWidth}; }""")
                    mic, send = m["mic"], m["send"]
                    beside = bool(mic and send
                                  and mic["w"] >= 24 and mic["h"] >= 24
                                  and mic["disp"] != "none"
                                  and mic["vis"] != "hidden"
                                  and mic["right"] <= send["x"] + 2
                                  and abs(mic["y"] - send["y"]) <= 8
                                  and send["right"] <= m["iw"] + 1)
                    check(f"H03 mic beside Send @{width}, overflow 0",
                          beside and m["overflow"] <= 0, m)
                page.set_viewport_size({"width": 1280, "height": 850})
                page.wait_for_timeout(500)
                tok = page.evaluate(
                    "() => localStorage.getItem('sangam-access-token')")

                def A(path, data=None, method=None, raw=False, **kw):
                    return f8.api2(be.url, path, data, token=tok,
                                   method=method, raw=raw, **kw)

                # Snake via API stream: finish reason + complete fence.
                if ollama_up:
                  for run_i in range(3):
                    status, raw = A(
                        "/api/chat/stream",
                        {"model": MODEL,
                         "messages": [{"role": "user", "content":
                                       "Write a complete Python snake "
                                       "game using only the standard "
                                       "library. Give the full code in "
                                       "one python code block."}],
                         "allow_tools": False},
                        raw=True)
                    text = raw.decode(errors="replace") \
                        if isinstance(raw, bytes) else str(raw)
                    content, finish = "", ""
                    for line in text.splitlines():
                        if not line.startswith("data:"):
                            continue
                        payload = line[5:].strip()
                        if payload in ("", "[DONE]"):
                            continue
                        with suppress(Exception):
                            obj = json.loads(payload)
                            stack = [obj]
                            while stack:
                                cur = stack.pop()
                                if isinstance(cur, dict):
                                    for k, v in cur.items():
                                        if k in ("content", "text",
                                                 "delta_text") \
                                                and isinstance(v, str):
                                            content += v
                                        elif k == "finish_reason" and v:
                                            finish = str(v)
                                        elif isinstance(
                                                v, (dict, list)):
                                            stack.append(v)
                                elif isinstance(cur, list):
                                    stack.extend(cur)
                    fences = re.findall(r"```(?:python)?\n(.*?)```",
                                        content, re.S)
                    code = max(fences, key=len) if fences else ""
                    compiles, cerr = False, "no fence"
                    if code:
                        try:
                            compile(code, "snake.py", "exec")
                            compiles, cerr = True, ""
                        except SyntaxError as e:
                            cerr = str(e)[:200]
                    check(f"H04 snake run{run_i+1}: complete fence, compiles, "
                          "finish=stop (no length stop)",
                          status == 200 and bool(fences) and compiles
                          and finish == "stop",
                          f"status={status} finish={finish!r} "
                          f"content_len={len(content)} "
                          f"code_len={len(code)} compiles={compiles} "
                          f"err={cerr} tail={content[-160:]!r}")
                    Path(f"/dev/shm/p51b74g/snake{run_i+1}.txt").write_text(
                        content, encoding="utf-8")
                else:
                    check("H04 snake (ollama down, not claimed)",
                          False, "ollama_up=False")

                # Thinking real steps + transparent output in UI.
                box = page.locator("#messageInput").first
                box.click()
                box.fill("Explain why the sky is blue in "
                         "2 sentences.")
                page.wait_for_timeout(300)
                page.keyboard.press("Enter")
                seen = []
                t0 = time.monotonic()
                while time.monotonic() - t0 < 150:
                    page.wait_for_timeout(700)
                    snap_txt = page.evaluate("""() => {
                      const els=[...document.querySelectorAll(
                        '.thinking, .msg-thinking, [class*=thinking],'
                        + ' details')];
                      return els.map(e=>e.innerText||'').join(' | ')
                        .slice(0,1500); }""")
                    if snap_txt and snap_txt not in seen:
                        seen.append(snap_txt)
                    gen = page.evaluate(
                        """() => [...document.querySelectorAll(
                          '#stopBtn,.chat-stop-btn')].some(
                          e => e.offsetParent !== null
                            && !e.classList.contains('hidden'))""")
                    n = page.locator(".msg.assistant").count()
                    if n >= 1 and not gen and time.monotonic() - t0 > 8:
                        break
                body = f8.body_text(page)
                joined = " || ".join(seen)
                has_connecting = "connect" in joined.lower() \
                    or "connect" in body.lower()
                has_thinking = "thinking" in joined.lower() \
                    or "thinking" in body.lower()
                fake = "undefined" in joined.lower()
                check("H05 Thinking shows real steps "
                      "(Connecting/Thinking, never undefined)",
                      has_thinking and not fake,
                      f"connecting={has_connecting} "
                      f"thinking={has_thinking} seen={joined[:500]!r}")
                transparent = page.evaluate("""() => {
                  const els=document.querySelectorAll('.msg.assistant');
                  if(!els.length) return 'none';
                  const el=els[els.length-1];
                  const b=el.querySelector('.msg-body');
                  return [getComputedStyle(el).backgroundColor,
                    b?getComputedStyle(b).backgroundColor:'',
                    getComputedStyle(el).boxShadow].join('|'); }""")
                check("H06 assistant output transparent "
                      "(no white/black box)",
                      transparent.count("rgba(0, 0, 0, 0)") >= 2,
                      transparent)
                # First-load gzip walk (same method as test_p51_perf_mobile)
                import gzip as _gz
                _fe = Path(__file__).resolve().parents[2] / "mainfiles/frontend"
                _re = re.compile(r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
                _seen=set(); _stack=[_fe/"js/app.js"]
                while _stack:
                    _p=_stack.pop()
                    if _p in _seen or not _p.is_file(): continue
                    _seen.add(_p)
                    for _m in _re.finditer(_p.read_text(errors="ignore",encoding="utf-8")):
                        _stack.append((_p.parent/(_m.group(1) or _m.group(2))).resolve())
                _files=list(_seen)+[_fe/r for r in ("index.html","css/style.css","assets/fonts/fonts.css","assets/fontawesome/css-subset.min.css","js/vendor/marked.min.js","js/vendor/purify.min.js","js/vendor/highlight/github-dark.min.css","manifest.json")]
                _total=sum(len(_gz.compress(_p.read_bytes(),compresslevel=9,mtime=0)) for _p in _files)
                check("H08 first-load gzip under 455000 budget", _total < 455000, f"first_load_gz={_total} files={len(_files)} headroom={455000-_total}")
                # P51B74-G run 1: one console error, WS
                # /api/runs/events/ws closed before handshake.
                # Keep the backend log tail + full traceback (if
                # any) in the detail so a recurrence names its
                # cause instead of only the browser symptom.
                _blog = be.log_text()
                _btb = _blog[_blog.rfind("Traceback"):] \
                    if "Traceback" in _blog else ""
                check("H07 no page errors during probe",
                      not page._errs and "Traceback" not in _blog,
                      f"errs={page._errs[:5]} tb={_btb[-1500:]!r} "
                      f"log_tail={_blog[-800:]!r}")
                browser.close()
        finally:
            be.stop()
    failed = [c for c in CHECKS if not c["ok"]]
    print(f"TOTAL {len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
