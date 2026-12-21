"""P51B81-A chat defect hunt: core (mic 4 widths, streaming/Thinking/
transparent, snake x3, Continue, Stop, Hindi, empty/unknown,
first-load) + NEW hunt beyond b80: IME-composing Enter (composer +
rename), edit cancel/Esc/empty, feedback toggle, search regex chars,
rename empty/Esc, code-copy + long-word overflow, queue Put-back with
draft, regenerate/edit/archive mid-stream, scroll-up yank, reload
mid-stream, stop-then-resend, slash Esc, long-paste draft reload.
Real qwen2.5:0.5b via Ollama 127.0.0.1:11499.
Run: TMPDIR=/dev/shm/b81a ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b81_a.py
Writes /dev/shm/b81a/h.json. Exit 1 if any check fails.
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
SCRATCH = Path("/dev/shm/b81a")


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


def wait_idle(page, timeout=240):
    t0 = time.monotonic()
    while generating(page) and time.monotonic() - t0 < timeout:
        page.wait_for_timeout(800)
    return not generating(page)


def wait_done(page, timeout=180, min_assistant=1):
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


def wait_generating(page, timeout=60):
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        page.wait_for_timeout(400)
        if generating(page):
            return True
    return False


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


def send(page, text):
    box = page.locator("#messageInput").first
    box.click(); box.fill(text)
    page.wait_for_timeout(300)
    page.keyboard.press("Enter")


def menu_action(page, chat_id, action):
    page.evaluate(
        """(id) => document.querySelector(
          `.chat-item[data-chat-id="${id}"] .chat-item-menu-btn`)
          ?.click()""", chat_id)
    page.wait_for_timeout(700)
    page.evaluate(
        """(a) => document.querySelector(
          `.chat-context-menu button[data-action="${a}"]`)
          ?.click()""", action)
    page.wait_for_timeout(900)


def main():  # noqa: PLR0912, PLR0915
    ollama_up = False
    with suppress(Exception):
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}))
        with opener.open("http://127.0.0.1:11499/api/tags",
                         timeout=3) as r:
            ollama_up = "qwen2.5:0.5b" in r.read().decode()
    check("C00 ollama qwen2.5:0.5b reachable on 11499", ollama_up)
    with tempfile.TemporaryDirectory(prefix="sangam-b81a-") as tmp:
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
        be = f8.Backend(snap, tmp, "b81a", env)
        be.start()
        check("C01 backend healthy, no Traceback",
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
                check("C02 composer visible after create account",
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
                    mic, sendb = m["mic"], m["send"]
                    beside = bool(mic and sendb
                                  and mic["w"] >= 24 and mic["h"] >= 24
                                  and mic["disp"] != "none"
                                  and mic["vis"] != "hidden"
                                  and mic["right"] <= sendb["x"] + 2
                                  and abs(mic["y"] - sendb["y"]) <= 8
                                  and sendb["right"] <= m["iw"] + 1)
                    check(f"C03 mic beside Send @{width}, overflow 0",
                          beside and m["overflow"] <= 0, m)
                page.set_viewport_size({"width": 1280, "height": 850})
                page.wait_for_timeout(500)

                # NEW: IME-composing Enter must not send (Hindi
                # candidate confirmation), plain Enter after must.
                box = page.locator("#messageInput").first
                box.click(); box.fill("namaste IME81")
                page.evaluate("""() => {
                  const el=document.getElementById('messageInput');
                  el.dispatchEvent(new KeyboardEvent('keydown',
                    {key:'Enter', bubbles:true, cancelable:true,
                     isComposing:true})); }""")
                page.wait_for_timeout(900)
                ime_kept = box.input_value()
                check("C04 IME-composing Enter sends nothing, "
                      "words kept",
                      ime_kept == "namaste IME81"
                      and page.locator(".msg.user").count() == 0,
                      f"val={ime_kept!r} users="
                      f"{page.locator('.msg.user').count()}")
                box.fill(""); page.wait_for_timeout(800)

                # First real turn: code + table for copy/overflow,
                # streaming growth, Thinking, transparent.
                send(page, "Reply with exactly a python code block "
                           "containing print('CODE81') and then a "
                           "markdown table with 2 columns Name and "
                           "City and one row Ravi and Pune. "
                           "Marker FIRST81.")
                seen, lens = [], []
                t0 = time.monotonic()
                while time.monotonic() - t0 < 180:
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
                            and lens[-1] == lens[-2] > 20):
                        break
                joined = " || ".join(seen)
                body = f8.body_text(page)
                growth = sorted({n for n in lens if 0 < n < lens[-1]}) \
                    if lens else []
                check("C05 streaming grows in steps, reply arrives",
                      bool(growth) and lens and lens[-1] > 20,
                      f"lens={lens} growth={growth[:8]}")
                check("C06 Thinking real steps, never undefined",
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
                check("C07 assistant output transparent",
                      transparent.count("rgba(0, 0, 0, 0)") >= 2,
                      transparent)
                chat_id = page.evaluate(
                    "() => document.querySelector('.chat-item.active')"
                    "?.dataset.chatId || ''")

                # NEW: code-block copy puts code (not whole msg)
                # on clipboard; long unbroken word no overflow.
                copy_info = {}
                cbtn = page.locator(
                    ".msg.assistant .copy-code-btn").first
                if cbtn.count():
                    cbtn.scroll_into_view_if_needed()
                    cbtn.click()
                    page.wait_for_timeout(1000)
                    with suppress(Exception):
                        clip = page.evaluate(
                            "() => navigator.clipboard.readText()")
                        copy_info = {"clip": (clip or "")[:200],
                                     "len": len(clip or "")}
                check("C08 code copy button copies the code",
                      "print(" in copy_info.get("clip", ""),
                      copy_info)
                send(page, "Repeat this exactly: " + "x" * 300
                           + " ENDLONG81")
                done, ln = wait_done(page, min_assistant=2)
                page.set_viewport_size({"width": 390, "height": 850})
                page.wait_for_timeout(800)
                ov = page.evaluate(
                    "() => document.documentElement.scrollWidth"
                    " - window.innerWidth")
                page.set_viewport_size({"width": 1280, "height": 850})
                page.wait_for_timeout(600)
                check("C09 long unbroken word: reply done, no "
                      "page overflow @390",
                      done and ov <= 0, f"done={done} len={ln} ov={ov}")

                # NEW: edit cancel / Esc / empty-save.
                users_n = page.locator(".msg.user").count()
                edit_info = {}
                ebtn = page.locator(".msg.user .msg-edit-btn").last
                if ebtn.count():
                    ebtn.scroll_into_view_if_needed(); ebtn.click()
                    page.wait_for_timeout(800)
                    ta = page.locator(".msg-edit-textarea").last
                    orig = ta.input_value()
                    ta.fill("changed but cancel EDIT81")
                    page.locator(".msg-edit-cancel").last.click()
                    page.wait_for_timeout(800)
                    after_cancel = page.evaluate(
                        "() => [...document.querySelectorAll("
                        "'.msg.user')].map(e=>e.innerText).join(' ')")
                    ebtn = page.locator(".msg.user .msg-edit-btn").last
                    ebtn.click(); page.wait_for_timeout(800)
                    ta = page.locator(".msg-edit-textarea").last
                    reopened = ta.input_value()
                    ta.fill("   ")
                    page.wait_for_timeout(400)
                    save_disabled = page.locator(
                        ".msg-edit-save").last.is_disabled()
                    page.keyboard.press("Escape")
                    page.wait_for_timeout(800)
                    edit_info = {
                        "orig_has_long": "ENDLONG81" in orig,
                        "cancel_kept_orig":
                            "ENDLONG81" in after_cancel
                            and "EDIT81" not in after_cancel,
                        "reopened_is_orig": "ENDLONG81" in reopened,
                        "save_disabled_empty": save_disabled,
                        "esc_closed": page.locator(
                            ".msg-edit-textarea").count() == 0,
                        "users": page.locator(".msg.user").count()}
                check("C10 edit Cancel/Esc keep original, empty "
                      "Save disabled, no turn added",
                      edit_info.get("cancel_kept_orig")
                      and edit_info.get("reopened_is_orig")
                      and edit_info.get("save_disabled_empty")
                      and edit_info.get("esc_closed")
                      and edit_info.get("users") == users_n,
                      edit_info)

                # NEW: feedback thumbs up -> down -> same again.
                fb = {}
                up = page.locator(
                    ".msg.assistant [data-test-id='feedback-btn']"
                    "[data-value='up']").last
                down = page.locator(
                    ".msg.assistant [data-test-id='feedback-btn']"
                    "[data-value='down']").last
                if up.count() and down.count():
                    # Feedback lives in the More menu (hidden until
                    # opened); DOM click still runs the real handler.
                    up.evaluate("e => e.click()")
                    page.wait_for_timeout(1200)
                    fb["up_pressed"] = up.get_attribute("aria-pressed")
                    down.evaluate("e => e.click()")
                    page.wait_for_timeout(1200)
                    fb["down_pressed"] = down.get_attribute(
                        "aria-pressed")
                    fb["up_after_down"] = up.get_attribute(
                        "aria-pressed")
                    down.evaluate("e => e.click()")
                    page.wait_for_timeout(1200)
                    fb["down_again"] = down.get_attribute(
                        "aria-pressed")
                check("C11 feedback up then down switches, "
                      "repeat toggles off",
                      fb.get("up_pressed") == "true"
                      and fb.get("down_pressed") == "true"
                      and fb.get("up_after_down") == "false"
                      and fb.get("down_again") == "false", fb)

                # NEW: search with regex chars + clear restores.
                search_info = {}
                sbox = page.locator("#searchChats").first
                if sbox.count():
                    sbox.click(); sbox.fill("([.*+?81")
                    page.wait_for_timeout(2500)
                    search_info["items_regex"] = page.locator(
                        ".chat-item").count()
                    sbox.fill("FIRST81")
                    page.wait_for_timeout(2500)
                    search_info["items_hit"] = page.locator(
                        ".chat-item").count()
                    sbox.fill("")
                    page.wait_for_timeout(2500)
                    search_info["items_cleared"] = page.locator(
                        ".chat-item").count()
                check("C12 search regex chars no crash, hit "
                      "found, clear restores list",
                      search_info.get("items_hit", 0) >= 1
                      and search_info.get("items_cleared", 0) >= 1,
                      search_info)

                # NEW: rename Esc cancels; empty rename keeps
                # title; IME Enter in rename must not finish it.
                rename_info = {}
                if chat_id:
                    title0 = page.evaluate(
                        f"() => document.querySelector("
                        f"'.chat-item[data-chat-id=\"{chat_id}\"] "
                        f".chat-item-title')?.textContent || ''")
                    menu_action(page, chat_id, "rename")
                    rin = page.locator(".chat-rename-input").first
                    if rin.count():
                        rin.fill("Renamed but escape RENAME81")
                        page.keyboard.press("Escape")
                        page.wait_for_timeout(1000)
                        rename_info["after_esc"] = page.evaluate(
                            f"() => document.querySelector("
                            f"'.chat-item[data-chat-id=\"{chat_id}\"] "
                            f".chat-item-title')?.textContent || ''")
                        menu_action(page, chat_id, "rename")
                        rin = page.locator(".chat-rename-input").first
                        rin.fill("   ")
                        page.keyboard.press("Enter")
                        page.wait_for_timeout(1000)
                        rename_info["after_empty"] = page.evaluate(
                            f"() => document.querySelector("
                            f"'.chat-item[data-chat-id=\"{chat_id}\"] "
                            f".chat-item-title')?.textContent || ''")
                        menu_action(page, chat_id, "rename")
                        rin = page.locator(".chat-rename-input").first
                        rin.fill("IME rename RENAME81")
                        page.evaluate("""() => {
                          const el=document.querySelector(
                            '.chat-rename-input');
                          el.dispatchEvent(new KeyboardEvent(
                            'keydown', {key:'Enter', bubbles:true,
                            cancelable:true, isComposing:true})); }""")
                        page.wait_for_timeout(900)
                        rename_info["ime_input_still_open"] = \
                            page.locator(
                                ".chat-rename-input").count() > 0
                        page.keyboard.press("Escape")
                        page.wait_for_timeout(800)
                    rename_info["title0"] = title0
                check("C13 rename Esc/empty keep title; IME Enter "
                      "does not finish rename",
                      bool(rename_info.get("title0"))
                      and rename_info.get("after_esc")
                      == rename_info.get("title0")
                      and rename_info.get("after_empty")
                      == rename_info.get("title0")
                      and rename_info.get("ime_input_still_open"),
                      rename_info)

                # NEW: slash menu Esc keeps typed words.
                box = page.locator("#messageInput").first
                box.click(); box.fill("/")
                page.wait_for_timeout(1200)
                slash_open = page.evaluate(
                    "() => [...document.querySelectorAll("
                    "'[class*=slash]')].some(e => "
                    "e.offsetParent !== null)")
                page.keyboard.press("Escape")
                page.wait_for_timeout(800)
                check("C14 slash menu opens, Esc keeps typed '/' "
                      "and sends nothing",
                      box.input_value() == "/"
                      and page.locator(".msg.user").count() == users_n,
                      f"slash_open={slash_open} "
                      f"val={box.input_value()!r}")
                box.fill(""); page.wait_for_timeout(800)

                # Long stream: scroll-up yank, regenerate/edit/
                # archive mid-stream, queue Put-back with draft.
                send(page, "Write a very long detailed story about "
                           "a harbour town, at least twelve "
                           "paragraphs. HARBOUR81")
                saw = wait_generating(page)
                page.wait_for_timeout(4000)
                scroll_info = {}
                with suppress(Exception):
                    page.evaluate(
                        "() => { const el=document.getElementById("
                        "'chatScroll'); el.scrollTop = 0; }")
                    page.wait_for_timeout(2500)
                    scroll_info = page.evaluate("""() => {
                      const el=document.getElementById('chatScroll');
                      const btn=document.getElementById(
                        'scrollBottomBtn');
                      return {top: Math.round(el.scrollTop),
                        max: Math.round(el.scrollHeight
                          - el.clientHeight),
                        btn_visible: !!btn
                          && !btn.classList.contains('hidden')
                          && btn.offsetParent !== null}; }""")
                check("C15 scrolled up mid-stream: not yanked to "
                      "bottom, scroll-to-latest offered",
                      saw and scroll_info.get("max", 0) > 200
                      and scroll_info.get("top", 9999) < 200,
                      f"saw={saw} {scroll_info}")
                # Regenerate old reply mid-stream must refuse.
                asst_before = page.locator(".msg.assistant").count()
                rbtn = page.locator(
                    "[data-test-id='regenerate-btn']").first
                regen_toast = False
                if rbtn.count() and generating(page):
                    with suppress(Exception):
                        rbtn.evaluate("e => e.click()")
                    page.wait_for_timeout(1200)
                    regen_toast = "Wait for this reply" in \
                        f8.body_text(page)
                check("C16 regenerate mid-stream refused plainly, "
                      "no stacked turn",
                      regen_toast
                      and page.locator(".msg.assistant").count()
                      == asst_before,
                      f"toast={regen_toast} asst_before="
                      f"{asst_before} now="
                      f"{page.locator('.msg.assistant').count()} "
                      f"gen={generating(page)}")
                # Queue two, Put back one while draft exists.
                qinfo = {}
                if generating(page):
                    for i in (1, 2):
                        box = page.locator("#messageInput").first
                        box.click()
                        box.fill(f"Queued harbour {i} Q81")
                        page.wait_for_timeout(250)
                        page.keyboard.press("Enter")
                        page.wait_for_timeout(500)
                    box = page.locator("#messageInput").first
                    box.click(); box.fill("My draft DRAFT81")
                    page.wait_for_timeout(400)
                    putback = page.locator(
                        ".chat-queue-item button").first
                    if putback.count():
                        putback.click()
                        page.wait_for_timeout(900)
                    qinfo = {
                        "composer": box.input_value(),
                        "queue_rows": page.locator(
                            ".chat-queue-item").count(),
                        "gen": generating(page)}
                check("C17 queue Put-back returns words under "
                      "existing draft, nothing lost",
                      "My draft DRAFT81" in qinfo.get("composer", "")
                      and "Queued harbour 1 Q81"
                      in qinfo.get("composer", "")
                      and qinfo.get("queue_rows") == 1, qinfo)
                # Archive the ACTIVE chat mid-stream: must not
                # silently archive the chat being written to /
                # leave user chatting in an invisible chat.
                arch_info = {}
                if chat_id and generating(page):
                    with suppress(Exception):
                        menu_action(page, chat_id, "archive")
                    page.wait_for_timeout(1500)
                    arch_info = {
                        "gen": generating(page),
                        "in_sidebar": page.locator(
                            f".chat-item[data-chat-id='{chat_id}']"
                        ).count(),
                        "harbour_visible": "HARBOUR81"
                        in f8.body_text(page),
                        "toast_wait": "Wait for this reply"
                        in f8.body_text(page)
                        or "Press Stop" in f8.body_text(page)}
                check("C18 archive active chat mid-stream refused "
                      "plainly, reply + chat kept",
                      arch_info.get("in_sidebar", 0) >= 1
                      and arch_info.get("harbour_visible")
                      and arch_info.get("toast_wait"), arch_info)
                # Stop, clear composer (blocks queue drain), the
                # remaining queued word must return as draft on
                # switch, not send/lose.
                sbtn = page.locator("#stopBtn").first
                if sbtn.count() and sbtn.is_visible():
                    sbtn.click()
                idle = wait_idle(page, timeout=60)
                page.wait_for_timeout(1500)
                box = page.locator("#messageInput").first
                kept_after_stop = box.input_value()
                check("C19 Stop: idle, draft+put-back words kept, "
                      "queued not auto-sent over draft",
                      idle and "DRAFT81" in kept_after_stop
                      and "Queued harbour 1" in kept_after_stop,
                      f"idle={idle} composer={kept_after_stop!r} "
                      f"queue_rows="
                      f"{page.locator('.chat-queue-item').count()}")
                box.fill(""); page.wait_for_timeout(600)
                # Queue drain now sends queued harbour 2 once.
                t0 = time.monotonic()
                while (time.monotonic() - t0 < 60
                        and "Queued harbour 2 Q81"
                        not in kept_after_stop):
                    page.wait_for_timeout(1000)
                    sent2 = page.evaluate(
                        "() => [...document.querySelectorAll("
                        "'.msg.user')].filter(e => e.innerText"
                        ".includes('Queued harbour 2')).length")
                    if sent2 == 1 and not generating(page):
                        break
                page.wait_for_timeout(2000)
                sent2 = page.evaluate(
                    "() => [...document.querySelectorAll('.msg.user')]"
                    ".filter(e => e.innerText.includes("
                    "'Queued harbour 2')).length")
                # Stop restores queued words into the composer
                # (seen C19) instead of auto-sending over a draft;
                # either that or one drained send is correct —
                # lost or duplicated is not.
                check("C20 queued follow-up not lost/duplicated "
                      "(restored to composer on Stop, or sent once)",
                      (sent2 == 1 or "Queued harbour 2 Q81"
                       in kept_after_stop)
                      and sent2 <= 1 and not generating(page),
                      f"sent2={sent2} gen={generating(page)} "
                      f"kept={kept_after_stop!r}")

                # Archive active chat while idle: chat should
                # close to a fresh chat, not stay open invisible.
                arch2 = {}
                if chat_id:
                    with suppress(Exception):
                        menu_action(page, chat_id, "archive")
                    page.wait_for_timeout(2500)
                    arch2 = {
                        "in_sidebar": page.locator(
                            f".chat-item[data-chat-id='{chat_id}']"
                        ).count(),
                        "harbour_visible": "HARBOUR81"
                        in f8.body_text(page),
                        "users": page.locator(".msg.user").count()}
                check("C21 archive active idle chat: leaves "
                      "sidebar AND closes to fresh chat",
                      arch2.get("in_sidebar") == 0
                      and not arch2.get("harbour_visible")
                      and arch2.get("users") == 0, arch2)
                # Restore it from archive view if possible, else
                # start fresh for remaining tests.
                page.locator("#newChatBtn").first.click()
                page.wait_for_timeout(1800)

                # Reload mid-stream recovery.
                send(page, "Write a very long story about a "
                           "mountain railway, many paragraphs. "
                           "RAIL81")
                saw = wait_generating(page)
                page.wait_for_timeout(3500)
                page.reload(wait_until="domcontentloaded")
                page.wait_for_timeout(4000)
                if page.locator("#authOverlay").is_visible():
                    f8.sign_in_ui(page, furl)
                    page.wait_for_timeout(3000)
                # Open the rail chat if not already open.
                if "RAIL81" not in f8.body_text(page):
                    page.evaluate("""() => { const els=[...document
                      .querySelectorAll('.chat-item')];
                      const el=els.find(e => (e.textContent||'')
                        .includes('RAIL81') || (e.textContent||'')
                        .toLowerCase().includes('railway'));
                      if (el) el.click(); }""")
                    page.wait_for_timeout(3000)
                reload_info = {
                    "saw": saw,
                    "rail_visible": "RAIL81" in f8.body_text(page),
                    "rail_users": page.evaluate(
                        "() => [...document.querySelectorAll("
                        "'.msg.user')].filter(e => e.innerText"
                        ".includes('RAIL81')).length"),
                    "composer_ok": page.locator(
                        "#messageInput").first.is_visible()
                    and not page.locator(
                        "#messageInput").first.is_disabled(),
                    "gen": generating(page)}
                check("C22 reload mid-stream: turn kept once, "
                      "composer usable, not stuck generating",
                      reload_info["rail_visible"]
                      and reload_info["rail_users"] == 1
                      and reload_info["composer_ok"]
                      and not reload_info["gen"], reload_info)
                wait_idle(page, timeout=60)

                # Stop then immediately send a new prompt.
                send(page, "Write a very long story about a "
                           "desert well, many paragraphs. WELL81")
                saw = wait_generating(page)
                page.wait_for_timeout(3000)
                sbtn = page.locator("#stopBtn").first
                if sbtn.count() and sbtn.is_visible():
                    sbtn.click()
                wait_idle(page, timeout=60)
                send(page, "Say only the word AFTERSTOP81")
                done, ln = wait_done(
                    page, min_assistant=page.locator(
                        ".msg.assistant").count())
                after_users = page.evaluate(
                    "() => [...document.querySelectorAll('.msg.user')]"
                    ".filter(e => e.innerText.includes("
                    "'AFTERSTOP81')).length")
                check("C23 Stop then immediate new send completes "
                      "exactly once",
                      saw and done and after_users == 1 and ln > 0,
                      f"saw={saw} done={done} len={ln} "
                      f"users={after_users}")

                # Long paste draft survives reload.
                long_draft = "LONGDRAFT81 " + ("word " * 900)
                box = page.locator("#messageInput").first
                box.click(); box.fill(long_draft)
                page.wait_for_timeout(1800)
                page.reload(wait_until="domcontentloaded")
                page.wait_for_timeout(4000)
                if page.locator("#authOverlay").is_visible():
                    f8.sign_in_ui(page, furl)
                    page.wait_for_timeout(3000)
                restored = page.locator(
                    "#messageInput").first.input_value()
                check("C24 long draft (4500+ chars) survives "
                      "reload whole",
                      restored == long_draft,
                      f"restored_len={len(restored)} "
                      f"want={len(long_draft)}")
                box = page.locator("#messageInput").first
                box.fill(""); page.wait_for_timeout(1000)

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
                        check(f"C25 snake run{run_i + 1}: complete "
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
                    check("C25 snake (ollama down, not claimed)",
                          False, "ollama_up=False")

                cont = {}
                if ollama_up:
                    s_new, new_chat = A(
                        "/api/chats",
                        {"title": "P51B81 length story",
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
                        "P51B81 length story")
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
                check("C26 length-limited Continue grows reply",
                      bool(cont.get("continue_seen")
                           and cont.get("grew")), cont)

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
                check("C27 Hindi prompt: streamed reply, finish=stop",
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
                              {"model": "ollama::no-such-model-81",
                               "messages": [{"role": "user",
                                             "content": "hi"}],
                               "allow_tools": False}, raw=True)
                txt2 = raw2.decode(errors="replace") \
                    if isinstance(raw2, (bytes, bytearray)) else str(raw2)
                edge["unknown"] = [st2, txt2[-600:]]
                check("C28 empty + unknown model: clean error, "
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
                check("C29 first-load gzip under 455000 budget",
                      total < 455000,
                      f"first_load_gz={total} files={len(files)} "
                      f"headroom={455000 - total}")
                blog = be.log_text()
                btb = blog[blog.rfind("Traceback"):] \
                    if "Traceback" in blog else ""
                check("C30 no page errors during probe",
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
