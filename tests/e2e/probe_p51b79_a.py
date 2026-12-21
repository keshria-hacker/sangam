"""P51B79-A chat journeys: mic beside Send (4 widths), UI
streaming growth + Thinking real steps + transparent output,
suggestion chips (draft kept on chip click), draft across
reload, snake x3 complete fence/compiles/finish=stop (real
qwen2.5:0.5b via Ollama 127.0.0.1:11499), length-limited
Continue reply grows, first-load budget, no page errors.

Run: TMPDIR=/dev/shm/b79a ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b79_a.py
Writes /dev/shm/b79a/h.json. Exit 1 if any check fails.
"""
import functools
import gzip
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
SCRATCH = Path("/dev/shm/b79a")


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok),
                   "detail": str(detail)[:4000]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:600]}",
          flush=True)
    SCRATCH.mkdir(parents=True, exist_ok=True)
    (SCRATCH / "h.json").write_text(
        json.dumps(CHECKS, indent=1), encoding="utf-8")
    return ok


def generating(page):
    return page.evaluate(
        """() => [...document.querySelectorAll('#stopBtn,.chat-stop-btn')]
          .some(e => e.offsetParent !== null
                     && !e.classList.contains('hidden'))""")


def parse_stream(text):
    content, finish, events = "", "", 0
    for line in text.splitlines():
        if not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if payload in ("", "[DONE]"):
            continue
        with suppress(Exception):
            obj = json.loads(payload)
            events += 1
            stack = [obj]
            while stack:
                cur = stack.pop()
                if isinstance(cur, dict):
                    for k, v in cur.items():
                        if k in ("content", "text", "delta_text") \
                                and isinstance(v, str):
                            content += v
                        elif k == "finish_reason" and v:
                            finish = str(v)
                        elif isinstance(v, (dict, list)):
                            stack.append(v)
                elif isinstance(cur, list):
                    stack.extend(cur)
    return content, finish, events


def main():  # noqa: PLR0912, PLR0915
    ollama_up = False
    with suppress(Exception):
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}))
        with opener.open("http://127.0.0.1:11499/api/tags",
                         timeout=3) as r:
            ollama_up = "qwen2.5:0.5b" in r.read().decode()
    check("A00 ollama qwen2.5:0.5b reachable on 11499", ollama_up)
    with tempfile.TemporaryDirectory(prefix="sangam-b79a-") as tmp:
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
        be = f8.Backend(snap, tmp, "b79a", env)
        be.start()
        check("A01 backend healthy, no Traceback",
              "Traceback" not in be.log_text(),
              f"{be.start_seconds}s")
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch()
                ctx, page = f8.new_page(browser, furl, be.url, 1280)
                f8.sign_in_ui(page, furl, create=True)
                page.wait_for_timeout(2500)
                check("A02 composer visible after create account",
                      page.locator("#messageInput").first.is_visible(),
                      f"errs={page._errs[:3]}")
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
                    check(f"A03 mic beside Send @{width}, overflow 0",
                          beside and m["overflow"] <= 0, m)
                page.set_viewport_size({"width": 1280, "height": 850})
                page.wait_for_timeout(500)

                # UI reply: sample growth + Thinking while streaming.
                box = page.locator("#messageInput").first
                box.click()
                box.fill("Explain why the sky is blue in "
                         "3 sentences for a school student.")
                page.wait_for_timeout(300)
                page.keyboard.press("Enter")
                seen, lens = [], []
                t0 = time.monotonic()
                while time.monotonic() - t0 < 150:
                    page.wait_for_timeout(500)
                    snap_txt = page.evaluate("""() => {
                      const els=[...document.querySelectorAll(
                        '.thinking, .msg-thinking, [class*=thinking],'
                        + ' details')];
                      return els.map(e=>e.innerText||'').join(' | ')
                        .slice(0,1500); }""")
                    if snap_txt and snap_txt not in seen:
                        seen.append(snap_txt)
                    lens.append(page.evaluate(
                        """() => { const els=document.querySelectorAll(
                          '.msg.assistant .msg-body');
                          return els.length
                            ? els[els.length-1].innerText.length : 0; }"""))
                    if (page.locator(".msg.assistant").count() >= 1
                            and not generating(page)
                            and time.monotonic() - t0 > 8
                            and len(lens) > 2
                            and lens[-1] == lens[-2] > 80):
                        break
                joined = " || ".join(seen)
                body = f8.body_text(page)
                growth = sorted({n for n in lens if 0 < n < lens[-1]})
                check("A04 UI streaming: reply text grows in steps, "
                      "not one dump",
                      bool(growth) and lens[-1] > 80,
                      f"lens={lens} growth_steps={growth[:8]}")
                check("A05 Thinking shows real steps "
                      "(Connecting/Thinking, never undefined)",
                      ("thinking" in joined.lower()
                       or "thinking" in body.lower())
                      and "undefined" not in joined.lower(),
                      f"seen={joined[:500]!r}")
                transparent = page.evaluate("""() => {
                  const els=document.querySelectorAll('.msg.assistant');
                  if(!els.length) return 'none';
                  const el=els[els.length-1];
                  const b=el.querySelector('.msg-body');
                  return [getComputedStyle(el).backgroundColor,
                    b?getComputedStyle(b).backgroundColor:'',
                    getComputedStyle(el).boxShadow].join('|'); }""")
                check("A06 assistant output transparent "
                      "(no white/black box)",
                      transparent.count("rgba(0, 0, 0, 0)") >= 2,
                      transparent)

                # Suggestion chips + draft kept on chip click.
                chip_text = ""
                for _ in range(40):
                    page.wait_for_timeout(1500)
                    chips = page.locator(".chat-followup-chip")
                    if chips.count() and chips.first.is_visible():
                        chip_text = chips.first.inner_text().strip()
                        break
                draft = "My unsent draft about Pune trains 79"
                users_before = page.locator(".msg.user").count()
                kept = ""
                if chip_text:
                    box = page.locator("#messageInput").first
                    box.click(); box.fill(draft)
                    page.wait_for_timeout(600)
                    page.locator(".chat-followup-chip").first.click()
                    page.wait_for_timeout(1500)
                    kept = page.locator("#messageInput").first.input_value()
                check("A07 suggestion chip shown; click with a typed "
                      "draft keeps the draft, sends nothing",
                      bool(chip_text) and kept == draft
                      and page.locator(".msg.user").count()
                      == users_before,
                      f"chip={chip_text!r} kept={kept!r} "
                      f"users={users_before}->"
                      f"{page.locator('.msg.user').count()}")
                # Reload with NO unsent draft: the sent prompt must
                # not resurrect in the composer (draft cleared on
                # success). Then type a draft and reload again.
                box = page.locator("#messageInput").first
                if box.count():
                    box.fill(""); page.wait_for_timeout(1500)
                page.reload(wait_until="domcontentloaded")
                page.wait_for_timeout(3500)
                if page.locator("#authOverlay").is_visible():
                    f8.sign_in_ui(page, furl)
                    page.wait_for_timeout(2500)
                box = page.locator("#messageInput").first
                resurrected = box.input_value() if box.count() else "?"
                check("A08a reload after completed reply: composer "
                      "empty, sent prompt not resurrected, chat kept",
                      resurrected == ""
                      and "why the sky" in f8.body_text(page).lower(),
                      f"composer={resurrected!r}")
                if box.count():
                    box.click(); box.fill(draft)
                    page.wait_for_timeout(1500)
                page.reload(wait_until="domcontentloaded")
                page.wait_for_timeout(3500)
                if page.locator("#authOverlay").is_visible():
                    f8.sign_in_ui(page, furl)
                    page.wait_for_timeout(2500)
                box = page.locator("#messageInput").first
                restored = box.input_value() if box.count() else ""
                check("A08 draft preserved across reload, chat restored",
                      restored == draft
                      and "why the sky" in f8.body_text(page).lower(),
                      f"draft={restored!r}")
                if box.count():
                    box.fill("")
                    page.wait_for_timeout(600)
                tok = page.evaluate(
                    "() => localStorage.getItem('sangam-access-token')")

                def A(path, data=None, method=None, raw=False, **kw):
                    return f8.api2(be.url, path, data, token=tok,
                                   method=method, raw=raw, **kw)

                # Snake x3 via API stream.
                if ollama_up:
                    for run_i in range(3):
                        status, raw = A(
                            "/api/chat/stream",
                            {"model": MODEL,
                             "messages": [{"role": "user", "content":
                                           "Write a complete Python "
                                           "snake game using only the "
                                           "standard library. Give "
                                           "the full code in one "
                                           "python code block."}],
                             "allow_tools": False},
                            raw=True)
                        text = raw.decode(errors="replace") \
                            if isinstance(raw, bytes) else str(raw)
                        content, finish, events = parse_stream(text)
                        fences = re.findall(
                            r"```(?:python)?\n(.*?)```", content, re.S)
                        code = max(fences, key=len) if fences else ""
                        compiles, cerr = False, "no fence"
                        if code:
                            try:
                                compile(code, "snake.py", "exec")
                                compiles, cerr = True, ""
                            except SyntaxError as e:
                                cerr = str(e)[:200]
                        check(f"A09 snake run{run_i + 1}: complete "
                              "fence, compiles, finish=stop",
                              status == 200 and bool(fences)
                              and compiles and finish == "stop",
                              f"status={status} finish={finish!r} "
                              f"events={events} "
                              f"content_len={len(content)} "
                              f"code_len={len(code)} "
                              f"compiles={compiles} err={cerr} "
                              f"tail={content[-160:]!r}")
                        (SCRATCH / f"snake{run_i + 1}.txt").write_text(
                            content, encoding="utf-8")
                else:
                    check("A09 snake (ollama down, not claimed)",
                          False, "ollama_up=False")

                # Length-limited reply + Continue in UI.
                cont = {}
                if ollama_up:
                    s_new, new_chat = A(
                        "/api/chats",
                        {"title": "P51B79 length story",
                         "model": MODEL})
                    cid = new_chat.get("id")
                    st, raw = A("/api/chat/stream",
                                {"model": MODEL, "chat_id": cid,
                                 "messages": [{"role": "user",
                                               "content":
                                               "Write a long story "
                                               "about a river, many "
                                               "paragraphs."}],
                                 "max_tokens": 24,
                                 "allow_tools": False}, raw=True)
                    text = raw.decode(errors="replace") \
                        if isinstance(raw, (bytes, bytearray)) \
                        else str(raw)
                    _, hist = A(f"/api/chats/{cid}")
                    msgs = hist.get("messages", []) \
                        if isinstance(hist, dict) else []
                    cont = {"create": s_new, "stream": st,
                            "trunc_in_stream": "truncated" in text,
                            "gen": [m.get("generation") for m in msgs
                                    if m.get("role") == "assistant"]}
                    page.reload(wait_until="domcontentloaded")
                    page.wait_for_timeout(3500)
                    if page.locator("#authOverlay").is_visible():
                        f8.sign_in_ui(page, furl)
                        page.wait_for_timeout(2500)
                    opened = page.evaluate(
                        """(title) => { const els=[...document
                          .querySelectorAll('a,button,li,div')];
                          const el=els.find(e =>
                            (e.textContent||'').trim() === title);
                          if (el) { el.click(); return true; }
                          return false; }""",
                        "P51B79 length story")
                    page.wait_for_timeout(3000)
                    btn = page.locator(
                        "[data-test-id='continue-reply-btn']").first
                    seen_btn = bool(btn.count() and btn.is_visible())
                    before = len(f8.body_text(page))
                    grew = False
                    if seen_btn:
                        btn.click()
                        t1 = time.monotonic()
                        last, stable = "", 0
                        while time.monotonic() - t1 < 150:
                            page.wait_for_timeout(1500)
                            txt = f8.body_text(page)
                            if not generating(page) and txt == last:
                                stable += 1
                                if stable >= 2:
                                    break
                            else:
                                stable, last = 0, txt
                        grew = len(f8.body_text(page)) > before + 40
                    cont.update({"opened": opened,
                                 "continue_seen": seen_btn,
                                 "grew": grew, "before": before})
                check("A10 length-limited reply shows Continue; "
                      "clicking continues (text grows)",
                      bool(cont.get("continue_seen")
                           and cont.get("grew")),
                      cont)


                # NEW b79: Stop mid-stream keeps partial, composer recovers.
                stop_info = {}
                if ollama_up:
                    box = page.locator("#messageInput").first
                    box.click(); box.fill(
                        "Write a very long detailed story about a "
                        "mountain village, at least ten paragraphs.")
                    page.wait_for_timeout(300)
                    page.keyboard.press("Enter")
                    t1 = time.monotonic(); saw_gen = False
                    while time.monotonic() - t1 < 60:
                        page.wait_for_timeout(400)
                        if generating(page):
                            saw_gen = True
                            ln = page.evaluate(
                                "() => { const e=document.querySelectorAll("
                                "'.msg.assistant .msg-body'); return e.length"
                                " ? e[e.length-1].innerText.length : 0; }")
                            if ln > 30:
                                break
                    btn = page.locator("#stopBtn").first
                    clicked = bool(btn.count() and btn.is_visible())
                    if clicked:
                        btn.click()
                    t2 = time.monotonic()
                    while generating(page) and time.monotonic() - t2 < 30:
                        page.wait_for_timeout(500)
                    partial = page.evaluate(
                        "() => { const e=document.querySelectorAll("
                        "'.msg.assistant .msg-body'); return e.length"
                        " ? e[e.length-1].innerText.length : 0; }")
                    page.wait_for_timeout(1500)
                    partial2 = page.evaluate(
                        "() => { const e=document.querySelectorAll("
                        "'.msg.assistant .msg-body'); return e.length"
                        " ? e[e.length-1].innerText.length : 0; }")
                    enabled = not page.locator(
                        "#messageInput").first.is_disabled()
                    stop_info = {"saw_gen": saw_gen, "clicked": clicked,
                                 "still_gen": generating(page),
                                 "partial": partial, "partial2": partial2,
                                 "composer_enabled": enabled}
                check("A13 Stop mid-stream: generation ends, partial "
                      "kept and stable, composer usable",
                      bool(stop_info.get("clicked")
                           and not stop_info.get("still_gen")
                           and stop_info.get("partial", 0) > 0
                           and stop_info.get("partial")
                           == stop_info.get("partial2")
                           and stop_info.get("composer_enabled")),
                      stop_info)
                # NEW b79: Hindi prompt streams a real reply.
                hindi = {}
                if ollama_up:
                    st, raw = A("/api/chat/stream",
                                {"model": MODEL, "messages": [
                                    {"role": "user", "content":
                                     "\u0928\u092e\u0938\u094d\u0924\u0947, "
                                     "\u0906\u092a \u0915\u0948\u0938\u0947 "
                                     "\u0939\u0948\u0902? \u090f\u0915 "
                                     "\u0935\u093e\u0915\u094d\u092f "
                                     "\u092e\u0947\u0902 \u091c\u0935\u093e\u092c "
                                     "\u0926\u0947\u0902\u0964"}],
                                 "allow_tools": False}, raw=True)
                    text = raw.decode(errors="replace") \
                        if isinstance(raw, (bytes, bytearray)) else str(raw)
                    content, finish, events = parse_stream(text)
                    hindi = {"status": st, "finish": finish,
                             "events": events, "len": len(content),
                             "head": content[:120]}
                check("A14 Hindi prompt: streamed reply, finish=stop",
                      hindi.get("status") == 200
                      and hindi.get("len", 0) > 5
                      and hindi.get("finish") == "stop", hindi)
                # NEW b79: empty message + unknown model fail cleanly.
                edge = {}
                st, raw = A("/api/chat/stream",
                            {"model": MODEL, "messages": [
                                {"role": "user", "content": "   "}],
                             "allow_tools": False}, raw=True)
                txt = raw.decode(errors="replace") \
                    if isinstance(raw, (bytes, bytearray)) else str(raw)
                edge["empty"] = [st, txt[:200]]
                st2, raw2 = A("/api/chat/stream",
                              {"model": "ollama::no-such-model-79",
                               "messages": [{"role": "user",
                                             "content": "hi"}],
                               "allow_tools": False}, raw=True)
                txt2 = raw2.decode(errors="replace") \
                    if isinstance(raw2, (bytes, bytearray)) else str(raw2)
                edge["unknown"] = [st2, txt2[-600:]]
                check("A15 empty message + unknown model: clean error, "
                      "no 500/Traceback/hang",
                      edge["empty"][0] != 500
                      and edge["unknown"][0] != 500
                      and "Traceback" not in edge["empty"][1]
                      and "Traceback" not in edge["unknown"][1]
                      and (edge["empty"][0] >= 400
                           or "error" in edge["empty"][1].lower())
                      and (edge["unknown"][0] >= 400
                           or "error" in edge["unknown"][1].lower()
                           or "not downloaded" in edge["unknown"][1]),
                      edge)

                fe = Path(__file__).resolve().parents[2] \
                    / "mainfiles/frontend"
                imp = re.compile(
                    r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?"
                    r"['\"](\.[^'\"]+)['\"]|export\s+[^'\"]*?\sfrom\s*"
                    r"['\"](\.[^'\"]+)['\"]")
                seen_files, stack = set(), [fe / "js/app.js"]
                while stack:
                    p = stack.pop()
                    if p in seen_files or not p.is_file():
                        continue
                    seen_files.add(p)
                    for m in imp.finditer(p.read_text(
                            errors="ignore", encoding="utf-8")):
                        stack.append(
                            (p.parent / (m.group(1) or m.group(2))
                             ).resolve())
                files = list(seen_files) + [fe / r for r in (
                    "index.html", "css/style.css",
                    "assets/fonts/fonts.css",
                    "assets/fontawesome/css-subset.min.css",
                    "js/vendor/marked.min.js",
                    "js/vendor/purify.min.js",
                    "js/vendor/highlight/github-dark.min.css",
                    "manifest.json")]
                total = sum(len(gzip.compress(
                    p.read_bytes(), compresslevel=9, mtime=0))
                    for p in files)
                check("A11 first-load gzip under 455000 budget",
                      total < 455000,
                      f"first_load_gz={total} files={len(files)} "
                      f"headroom={455000 - total}")
                blog = be.log_text()
                btb = blog[blog.rfind("Traceback"):] \
                    if "Traceback" in blog else ""
                check("A12 no page errors during probe",
                      not page._errs and "Traceback" not in blog,
                      f"errs={page._errs[:5]} tb={btb[-1200:]!r} "
                      f"log_tail={blog[-600:]!r}")
                browser.close()
        finally:
            be.stop()
    failed = [c for c in CHECKS if not c["ok"]]
    print(f"TOTAL {len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
