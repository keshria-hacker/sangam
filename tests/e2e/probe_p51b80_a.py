"""P51B80-A chat defect hunt: core journeys (mic 4 widths, streaming
growth, Thinking real, transparent, snake x3, Continue, Stop, Hindi,
empty/unknown, first-load) + NEW hunt: Shift+Enter newline, user-msg
XSS escaping, double-send, per-chat drafts, switch chat mid-stream,
send while generating, edit last prompt, regenerate, copy button.
Real qwen2.5:0.5b via Ollama 127.0.0.1:11499.
Run: TMPDIR=/dev/shm/b80a ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b80_a.py
Writes /dev/shm/b80a/h.json. Exit 1 if any check fails.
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
SCRATCH = Path("/dev/shm/b80a")


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok),
                   "detail": str(detail)[:4000]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:700]}",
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


def wait_done(page, timeout=150, min_assistant=1):
    t0 = time.monotonic()
    last, stable = -1, 0
    while time.monotonic() - t0 < timeout:
        page.wait_for_timeout(700)
        n = page.locator(".msg.assistant").count()
        ln = page.evaluate(
            "() => { const e=document.querySelectorAll("
            "'.msg.assistant .msg-body'); return e.length"
            " ? e[e.length-1].innerText.length : 0; }")
        if n >= min_assistant and not generating(page) and ln > 0:
            if ln == last:
                stable += 1
                if stable >= 2:
                    return True, ln
            else:
                stable, last = 0, ln
    return False, last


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
    check("B00 ollama qwen2.5:0.5b reachable on 11499", ollama_up)
    with tempfile.TemporaryDirectory(prefix="sangam-b80a-") as tmp:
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
        be = f8.Backend(snap, tmp, "b80a", env)
        be.start()
        check("B01 backend healthy, no Traceback",
              "Traceback" not in be.log_text(), f"{be.start_seconds}s")
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch()
                ctx, page = f8.new_page(browser, furl, be.url, 1280)
                with suppress(Exception):
                    ctx.grant_permissions(
                        ["clipboard-read", "clipboard-write"],
                        origin=furl)
                f8.sign_in_ui(page, furl, create=True)
                page.wait_for_timeout(2500)
                check("B02 composer visible after create account",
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
                    check(f"B03 mic beside Send @{width}, overflow 0",
                          beside and m["overflow"] <= 0, m)
                page.set_viewport_size({"width": 1280, "height": 850})
                page.wait_for_timeout(500)

                # NEW: Shift+Enter = newline, not send (desktop).
                box = page.locator("#messageInput").first
                box.click(); box.fill("line one 80")
                page.keyboard.press("Shift+Enter")
                page.keyboard.type("line two 80")
                page.wait_for_timeout(600)
                val = box.input_value()
                check("B04 Shift+Enter inserts newline, sends nothing",
                      "\n" in val and "line two" in val
                      and page.locator(".msg.user").count() == 0,
                      f"val={val!r} users="
                      f"{page.locator('.msg.user').count()}")
                box.fill(""); page.wait_for_timeout(800)

                # NEW: user message HTML/script must not execute.
                xss = ("<script>window.__b80xss=1</script>"
                       "<img src=x onerror=\"window.__b80xss=2\"> "
                       "Say hello in one short sentence.")
                box.click(); box.fill(xss)
                page.wait_for_timeout(300)
                page.keyboard.press("Enter")
                done, ln = wait_done(page)
                x = page.evaluate("""() => ({
                  flag: window.__b80xss || 0,
                  scripts: document.querySelectorAll(
                    '.msg.user script,.msg.assistant script').length,
                  imgs: [...document.querySelectorAll('.msg.user img')]
                    .filter(i => i.getAttribute('onerror')).length,
                  userText: (document.querySelector('.msg.user')
                    ?.innerText || '').slice(0,200)})""")
                check("B05 user HTML/script escaped, not executed, "
                      "reply still arrives",
                      done and x["flag"] == 0 and x["scripts"] == 0
                      and x["imgs"] == 0 and ln > 0, f"{x} len={ln}")

                # Double-send + streaming/Thinking/transparent.
                page.locator("#newChatBtn").first.click()
                page.wait_for_timeout(1500)
                box = page.locator("#messageInput").first
                box.click()
                box.fill("Explain why the sky is blue in "
                         "3 sentences for a school student. "
                         "Marker SKY80.")
                page.wait_for_timeout(300)
                page.keyboard.press("Enter")
                page.keyboard.press("Enter")
                with suppress(Exception):
                    page.locator("#sendBtn").first.click(timeout=1500)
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
                growth = sorted({n for n in lens if 0 < n < lens[-1]}) \
                    if lens else []
                users_sky = page.evaluate(
                    "() => [...document.querySelectorAll('.msg.user')]"
                    ".filter(e => e.innerText.includes('SKY80')).length")
                check("B06 double Enter+click sends exactly once; "
                      "streaming grows in steps",
                      users_sky == 1 and bool(growth)
                      and lens and lens[-1] > 80,
                      f"users_sky={users_sky} lens={lens} "
                      f"growth={growth[:8]}")
                check("B07 Thinking real steps, never undefined",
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
                check("B08 assistant output transparent",
                      transparent.count("rgba(0, 0, 0, 0)") >= 2,
                      transparent)
                # Chips + draft kept (b79 regression guard).
                chip_text = ""
                for _ in range(30):
                    page.wait_for_timeout(1500)
                    chips = page.locator(".chat-followup-chip")
                    if chips.count() and chips.first.is_visible():
                        chip_text = chips.first.inner_text().strip()
                        break
                draft_a = "Draft for sky chat 80A"
                users_before = page.locator(".msg.user").count()
                kept = ""
                if chip_text:
                    box = page.locator("#messageInput").first
                    box.click(); box.fill(draft_a)
                    page.wait_for_timeout(600)
                    page.locator(".chat-followup-chip").first.click()
                    page.wait_for_timeout(1200)
                    kept = box.input_value()
                check("B09 chip click keeps typed draft, sends nothing",
                      bool(chip_text) and kept == draft_a
                      and page.locator(".msg.user").count()
                      == users_before,
                      f"chip={chip_text!r} kept={kept!r}")

                # NEW: per-chat drafts do not leak across chats.
                sky_id = page.evaluate(
                    "() => document.querySelector('.chat-item.active')"
                    "?.dataset.chatId || ''")
                box = page.locator("#messageInput").first
                if not kept:
                    box.click(); box.fill(draft_a)
                    page.wait_for_timeout(1200)
                page.locator("#newChatBtn").first.click()
                page.wait_for_timeout(1800)
                box = page.locator("#messageInput").first
                new_val = box.input_value()
                draft_b = "Draft for fresh chat 80B"
                box.click(); box.fill(draft_b)
                page.wait_for_timeout(1200)
                back_a = ""
                if sky_id:
                    page.locator(
                        f".chat-item[data-chat-id='{sky_id}']"
                    ).first.click()
                    page.wait_for_timeout(2500)
                    back_a = page.locator(
                        "#messageInput").first.input_value()
                page.locator("#newChatBtn").first.click()
                page.wait_for_timeout(1800)
                back_b = page.locator(
                    "#messageInput").first.input_value()
                check("B10 per-chat drafts: no leak, each chat "
                      "restores its own draft",
                      new_val == "" and back_a == draft_a
                      and back_b == draft_b,
                      f"sky_id={sky_id!r} new={new_val!r} "
                      f"back_a={back_a!r} back_b={back_b!r}")
                # Return to sky chat, clear its draft.
                if sky_id:
                    page.locator(
                        f".chat-item[data-chat-id='{sky_id}']"
                    ).first.click()
                    page.wait_for_timeout(2500)
                box = page.locator("#messageInput").first
                box.fill(""); page.wait_for_timeout(1000)

                # NEW: switch away mid-stream and back.
                box.click(); box.fill(
                    "Write a story about a lighthouse keeper in "
                    "about 300 words. Marker LIGHT80.")
                page.wait_for_timeout(300)
                page.keyboard.press("Enter")
                t1 = time.monotonic(); saw = False
                while time.monotonic() - t1 < 60:
                    page.wait_for_timeout(400)
                    if generating(page):
                        saw = True
                        break
                # Leaving mid-reply is refused plainly (FIX34-A);
                # clicking the ACTIVE chat must refuse too — it
                # used to fall through and abort the reply, losing
                # the unsaved turn (P51B80-A defect).
                page.locator("#newChatBtn").first.click()
                page.wait_for_timeout(2000)
                refused_new = "Wait for this reply to finish" \
                    in f8.body_text(page)
                still = page.evaluate(
                    "() => ({users: document.querySelectorAll("
                    "'.msg.user').length, light: document.body"
                    ".innerText.includes('LIGHT80')})")
                if sky_id:
                    page.locator(
                        f".chat-item[data-chat-id='{sky_id}']"
                    ).first.click()
                    page.wait_for_timeout(2000)
                done, ln = wait_done(page, timeout=180,
                                     min_assistant=2)
                light_users = page.evaluate(
                    "() => [...document.querySelectorAll('.msg.user')]"
                    ".filter(e => e.innerText.includes('LIGHT80'))"
                    ".length")
                check("B11 New chat + active-chat click mid-stream "
                      "refused plainly, reply completes, turn kept",
                      saw and refused_new and still["light"]
                      and done and light_users == 1 and ln > 40,
                      f"saw={saw} refused_new={refused_new} "
                      f"still={still} done={done} len={ln} "
                      f"light_users={light_users}")

                # NEW: send while generating must not lose/duplicate.
                box = page.locator("#messageInput").first
                box.click(); box.fill(
                    "Write a story about a desert caravan in "
                    "about 300 words. DESERT80")
                page.wait_for_timeout(300)
                page.keyboard.press("Enter")
                t1 = time.monotonic(); saw = False
                while time.monotonic() - t1 < 60:
                    page.wait_for_timeout(400)
                    if generating(page):
                        saw = True
                        break
                second = "Second question while busy SECOND80: "
                second += "what is 2+2? Answer briefly."
                box = page.locator("#messageInput").first
                state_mid = {}
                with suppress(Exception):
                    box.click(timeout=3000)
                    box.fill(second, timeout=3000)
                    page.wait_for_timeout(400)
                    page.keyboard.press("Enter")
                    page.wait_for_timeout(1200)
                    state_mid = {
                        "composer": box.input_value(),
                        "users_second": page.evaluate(
                            "() => [...document.querySelectorAll("
                            "'.msg.user')].filter(e => e.innerText"
                            ".includes('SECOND80')).length"),
                        "gen": generating(page)}
                done, ln = wait_done(page, timeout=240,
                                     min_assistant=3)
                page.wait_for_timeout(3000)
                # Queued second now generates; under swarm load
                # both replies can take minutes — wait for idle
                # so the edit test never clicks mid-generation.
                t_idle = time.monotonic()
                while generating(page) \
                        and time.monotonic() - t_idle < 240:
                    page.wait_for_timeout(1000)
                done = not generating(page)
                final = page.evaluate(
                    "() => ({users_second: [...document"
                    ".querySelectorAll('.msg.user')].filter(e => "
                    "e.innerText.includes('SECOND80')).length, "
                    "composer: document.getElementById('messageInput')"
                    "?.value || ''})")
                not_lost = (final["users_second"] == 1
                            or final["composer"] == second)
                check("B12 send while generating: second prompt "
                      "queued/sent once or kept as draft, never "
                      "lost or duplicated",
                      saw and done and not_lost
                      and final["users_second"] <= 1,
                      f"saw={saw} mid={state_mid} final={final}")
                # Clean any kept second draft before edit tests.
                box = page.locator("#messageInput").first
                if box.input_value() == second:
                    box.fill(""); page.wait_for_timeout(800)

                # NEW hunt: queue-full must not eat typed words.
                # Queue 10 follow-ups behind a long reply, then an
                # 11th: it cannot queue, so it must stay in the
                # composer (draft law), not vanish with the toast.
                qinfo = {}
                eleventh = "Eleventh follow-up ELEVENTH80 keep me"
                box.click(); box.fill(
                    "Write a very long detailed story about a river "
                    "delta, at least ten paragraphs. QUEUE80")
                page.wait_for_timeout(300)
                page.keyboard.press("Enter")
                t1 = time.monotonic(); saw = False
                while time.monotonic() - t1 < 60:
                    page.wait_for_timeout(400)
                    if generating(page):
                        saw = True
                        break
                if saw:
                    for i in range(10):
                        box = page.locator("#messageInput").first
                        box.click()
                        box.fill(f"Queued follow-up {i + 1} Q80")
                        page.wait_for_timeout(250)
                        page.keyboard.press("Enter")
                        page.wait_for_timeout(450)
                    box = page.locator("#messageInput").first
                    box.click(); box.fill(eleventh)
                    page.wait_for_timeout(250)
                    page.keyboard.press("Enter")
                    page.wait_for_timeout(1500)
                    qinfo = {
                        "saw": saw, "gen": generating(page),
                        "composer": box.input_value(),
                        "queue_rows": page.locator(
                            ".chat-queue-item").count(),
                        "toast": "Queue is full" in f8.body_text(page)}
                    # Stop the long reply (the kept eleventh in
                    # the composer blocks queue drain), then switch
                    # away: queued words return as this chat's
                    # draft instead of sending. Clear on return.
                    sbtn = page.locator("#stopBtn").first
                    if sbtn.count() and sbtn.is_visible():
                        sbtn.click()
                    t2 = time.monotonic()
                    while generating(page) \
                            and time.monotonic() - t2 < 30:
                        page.wait_for_timeout(500)
                    page.wait_for_timeout(1000)
                    page.locator("#newChatBtn").first.click()
                    page.wait_for_timeout(2500)
                    if sky_id:
                        page.locator(
                            f".chat-item[data-chat-id='{sky_id}']"
                        ).first.click()
                        page.wait_for_timeout(3000)
                    nbox = page.locator("#messageInput").first
                    qinfo["restored_len"] = len(nbox.input_value())
                    qinfo["restored_has_q1"] = \
                        "Queued follow-up 1" in nbox.input_value()
                    qinfo["done"] = not generating(page)
                    nbox.fill(""); page.wait_for_timeout(1200)
                check("B12b queue full (11th follow-up): typed words "
                      "kept in composer, 10 queued rows shown",
                      qinfo.get("composer") == eleventh
                      and qinfo.get("queue_rows", 0) >= 10
                      and qinfo.get("done"),
                      qinfo)
                box = page.locator("#messageInput").first
                if box.input_value() == eleventh:
                    box.fill(""); page.wait_for_timeout(800)

                # NEW: edit last user prompt.
                users_n = page.locator(".msg.user").count()
                asst_n = page.locator(".msg.assistant").count()
                edited = {}
                edit_btn = page.locator(
                    ".msg.user .msg-edit-btn").last
                if edit_btn.count():
                    edit_btn.scroll_into_view_if_needed()
                    edit_btn.click()
                    page.wait_for_timeout(1000)
                    ta = page.locator(".msg-edit-textarea, "
                                      ".msg.user textarea").last
                    if ta.count():
                        ta.fill("Say only the word BANANA80 and "
                                "nothing else.")
                        save = page.locator(".msg-edit-save").last
                        if save.count():
                            save.click()
                            done, ln = wait_done(
                                page, min_assistant=asst_n)
                            page.wait_for_timeout(1500)
                            edited = {
                                "done": done, "len": ln,
                                "users": page.locator(
                                    ".msg.user").count(),
                                "asst": page.locator(
                                    ".msg.assistant").count(),
                                "user_tail": page.evaluate(
                                    "() => [...document"
                                    ".querySelectorAll('.msg.user')]"
                                    ".map(e => e.innerText.slice(0,80))"),
                                "banana_user": page.evaluate(
                                    "() => [...document"
                                    ".querySelectorAll('.msg.user')]"
                                    ".filter(e => e.innerText"
                                    ".includes('BANANA80')).length")}
                check("B13 edit last prompt: prompt replaced once, "
                      "new reply, no duplicate turn",
                      edited.get("done")
                      and edited.get("banana_user") == 1
                      and edited.get("users") == users_n
                      and edited.get("asst", 0) >= asst_n,
                      f"before users={users_n} asst={asst_n} {edited}")

                # NEW: regenerate replaces, user count unchanged.
                users_n = page.locator(".msg.user").count()
                asst_n = page.locator(".msg.assistant").count()
                regen = {}
                rbtn = page.locator(
                    "[data-test-id='regenerate-btn']").last
                if rbtn.count():
                    rbtn.scroll_into_view_if_needed()
                    rbtn.click()
                    page.wait_for_timeout(1500)
                    done, ln = wait_done(page, min_assistant=asst_n)
                    regen = {"done": done, "len": ln,
                             "users": page.locator(
                                 ".msg.user").count(),
                             "asst": page.locator(
                                 ".msg.assistant").count()}
                check("B14 regenerate: completes, no extra user/"
                      "assistant turn stacked",
                      regen.get("done") and regen.get("len", 0) > 0
                      and regen.get("users") == users_n
                      and regen.get("asst") == asst_n,
                      f"before users={users_n} asst={asst_n} {regen}")

                # NEW: copy button puts assistant text on clipboard.
                copy_info = {}
                cbtn = page.locator(
                    ".msg.assistant [data-test-id='copy-msg-btn']").last
                if cbtn.count():
                    cbtn.scroll_into_view_if_needed()
                    cbtn.click()
                    page.wait_for_timeout(1200)
                    with suppress(Exception):
                        clip = page.evaluate(
                            "() => navigator.clipboard.readText()")
                        copy_info = {"clip_len": len(clip or ""),
                                     "clip_head": (clip or "")[:120]}
                check("B15 copy message: clipboard gets reply text",
                      copy_info.get("clip_len", 0) > 0, copy_info)

                tok = page.evaluate(
                    "() => localStorage.getItem('sangam-access-token')")

                def A(path, data=None, method=None, raw=False, **kw):
                    return f8.api2(be.url, path, data, token=tok,
                                   method=method, raw=raw, **kw)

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
                        check(f"B16 snake run{run_i + 1}: complete "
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
                    check("B16 snake (ollama down, not claimed)",
                          False, "ollama_up=False")

                # Length-limited Continue.
                cont = {}
                if ollama_up:
                    s_new, new_chat = A(
                        "/api/chats",
                        {"title": "P51B80 length story",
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
                    page.reload(wait_until="domcontentloaded")
                    page.wait_for_timeout(3500)
                    if page.locator("#authOverlay").is_visible():
                        f8.sign_in_ui(page, furl)
                        page.wait_for_timeout(2500)
                    opened = page.evaluate(
                        """(title) => { const els=[...document
                          .querySelectorAll('.chat-item')];
                          const el=els.find(e =>
                            (e.textContent||'').includes(title));
                          if (el) { el.click(); return true; }
                          return false; }""",
                        "P51B80 length story")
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
                    cont = {"create": s_new, "stream": st,
                            "trunc": "truncated" in text,
                            "opened": opened,
                            "continue_seen": seen_btn, "grew": grew}
                check("B17 length-limited Continue grows reply",
                      bool(cont.get("continue_seen")
                           and cont.get("grew")), cont)

                # Stop mid-stream.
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
                    stop_info = {
                        "saw_gen": saw_gen, "clicked": clicked,
                        "still_gen": generating(page),
                        "partial": partial, "partial2": partial2,
                        "composer_enabled": not page.locator(
                            "#messageInput").first.is_disabled()}
                check("B18 Stop mid-stream: partial kept stable, "
                      "composer usable",
                      bool(stop_info.get("clicked")
                           and not stop_info.get("still_gen")
                           and stop_info.get("partial", 0) > 0
                           and stop_info.get("partial")
                           == stop_info.get("partial2")
                           and stop_info.get("composer_enabled")),
                      stop_info)

                hindi = {}
                if ollama_up:
                    st, raw = A("/api/chat/stream",
                                {"model": MODEL, "messages": [
                                    {"role": "user", "content":
                                     "नमस्ते, आप कैसे हैं? एक "
                                     "वाक्य में जवाब दें।"}],
                                 "allow_tools": False}, raw=True)
                    text = raw.decode(errors="replace") \
                        if isinstance(raw, (bytes, bytearray)) else str(raw)
                    content, finish, events = parse_stream(text)
                    hindi = {"status": st, "finish": finish,
                             "events": events, "len": len(content),
                             "head": content[:120]}
                check("B19 Hindi prompt: streamed reply, finish=stop",
                      hindi.get("status") == 200
                      and hindi.get("len", 0) > 5
                      and hindi.get("finish") == "stop", hindi)

                edge = {}
                st, raw = A("/api/chat/stream",
                            {"model": MODEL, "messages": [
                                {"role": "user", "content": "   "}],
                             "allow_tools": False}, raw=True)
                txt = raw.decode(errors="replace") \
                    if isinstance(raw, (bytes, bytearray)) else str(raw)
                edge["empty"] = [st, txt[:200]]
                st2, raw2 = A("/api/chat/stream",
                              {"model": "ollama::no-such-model-80",
                               "messages": [{"role": "user",
                                             "content": "hi"}],
                               "allow_tools": False}, raw=True)
                txt2 = raw2.decode(errors="replace") \
                    if isinstance(raw2, (bytes, bytearray)) else str(raw2)
                edge["unknown"] = [st2, txt2[-600:]]
                check("B20 empty + unknown model: clean error, "
                      "no 500/Traceback",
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
                check("B21 first-load gzip under 455000 budget",
                      total < 455000,
                      f"first_load_gz={total} files={len(files)} "
                      f"headroom={455000 - total}")
                blog = be.log_text()
                btb = blog[blog.rfind("Traceback"):] \
                    if "Traceback" in blog else ""
                check("B22 no page errors during probe",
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
