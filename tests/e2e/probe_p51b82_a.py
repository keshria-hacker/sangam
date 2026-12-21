"""P51B82-A chat defect hunt: core (mic 4 widths, streaming/Thinking/
transparent, snake x3, Continue, Hindi, empty/unknown, first-load) +
NEW hunt beyond b81: Shift+Enter/whitespace, XSS rendering, copy-msg,
edit-save resend, regenerate idle, pin/unpin, context-menu keyboard,
search Esc, delete-cancel, group-cancel, share Esc, attachment
reject/duplicate/remove/send, double-send, offline (route-abort) send,
shortcuts Ctrl+//Ctrl+Shift+K/Alt+E, new-chat/switch/open-tab/
delete-other/rename mid-stream, draft-delete reload.
Real qwen2.5:0.5b via Ollama 127.0.0.1:11499.
Run: TMPDIR=/dev/shm/b82a ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b82_a.py
Writes /dev/shm/b82a/h.json. Exit 1 if any check fails.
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
SCRATCH = Path("/dev/shm/b82a")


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


def users_with(page, marker):
    return page.evaluate(
        """(m) => [...document.querySelectorAll('.msg.user')]
          .filter(e => e.innerText.includes(m)).length""", marker)


def main():  # noqa: PLR0912, PLR0915
    ollama_up = False
    with suppress(Exception):
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}))
        with opener.open("http://127.0.0.1:11499/api/tags",
                         timeout=3) as r:
            ollama_up = "qwen2.5:0.5b" in r.read().decode()
    check("C00 ollama qwen2.5:0.5b reachable on 11499", ollama_up)
    with tempfile.TemporaryDirectory(prefix="sangam-b82a-") as tmp:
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
        be = f8.Backend(snap, tmp, "b82a", env)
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

                # NEW: Shift+Enter newline; whitespace Enter no send.
                box = page.locator("#messageInput").first
                box.click(); box.fill("line one")
                page.keyboard.press("Shift+Enter")
                page.keyboard.type("line two SHIFT82")
                page.wait_for_timeout(600)
                shift_val = box.input_value()
                shift_users = page.locator(".msg.user").count()
                box.fill("   ")
                page.wait_for_timeout(400)
                page.keyboard.press("Enter")
                page.wait_for_timeout(900)
                check("C04 Shift+Enter newline no send; whitespace "
                      "Enter sends nothing",
                      "\n" in shift_val and "SHIFT82" in shift_val
                      and shift_users == 0
                      and page.locator(".msg.user").count() == 0,
                      f"shift_val={shift_val!r} "
                      f"ws_val={box.input_value()!r}")
                box.fill(""); page.wait_for_timeout(700)

                # First real turn: streaming/Thinking/transparent.
                send(page, "Reply with a python code block containing "
                           "print('CODE82') and a markdown table "
                           "Name|City with row Ravi|Pune. FIRST82")
                seen, lens = [], []
                t0 = time.monotonic()
                while time.monotonic() - t0 < 300:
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

                # NEW: copy whole message to clipboard.
                copy_info = {}
                cbtn = page.locator(
                    ".msg.assistant [data-test-id='copy-msg-btn']").last
                if cbtn.count():
                    cbtn.evaluate("e => e.click()")
                    page.wait_for_timeout(1000)
                    with suppress(Exception):
                        clip = page.evaluate(
                            "() => navigator.clipboard.readText()")
                        copy_info = {"clip": (clip or "")[:300],
                                     "len": len(clip or "")}
                check("C08 copy-message copies reply text",
                      copy_info.get("len", 0) > 10
                      and ("CODE82" in copy_info.get("clip", "")
                           or "Ravi" in copy_info.get("clip", "")
                           or "print" in copy_info.get("clip", "")),
                      copy_info)

                # NEW: XSS in user prompt must render inert.
                send(page, "Check XSS82 "
                           "<img src=x onerror=\"window.__xss82=1\"> "
                           "<script>window.__xss82=2</script> "
                           "[click](javascript:window.__xss82=3) "
                           "Say ok.")
                page.wait_for_timeout(4000)
                xss = page.evaluate("""() => ({
                  flag: window.__xss82 || 0,
                  bad_img: document.querySelectorAll(
                    '.msg img[onerror]').length,
                  scripts: document.querySelectorAll(
                    '.msg script').length,
                  js_links: [...document.querySelectorAll('.msg a')]
                    .filter(a => (a.getAttribute('href')||'')
                      .toLowerCase().startsWith('javascript:')).length
                })""")
                idle9 = wait_idle(page, timeout=300)
                if not idle9:
                    sb = page.locator("#stopBtn").first
                    if sb.count() and sb.is_visible():
                        sb.click()
                    idle9 = wait_idle(page, timeout=60)
                check("C09 XSS prompt inert: no exec, no onerror/"
                      "script/javascript: link in messages",
                      xss["flag"] == 0
                      and xss["bad_img"] == 0 and xss["scripts"] == 0
                      and xss["js_links"] == 0 and idle9,
                      f"idle={idle9} {xss}")

                # NEW: edit-save actually resends edited words once.
                edit_info = {}
                ebtn = page.locator(".msg.user .msg-edit-btn").last
                if ebtn.count():
                    ebtn.scroll_into_view_if_needed(); ebtn.click()
                    page.wait_for_timeout(800)
                    ta = page.locator(".msg-edit-textarea").last
                    if ta.count():
                        ta.fill("Say only the word EDITED82")
                        page.locator(".msg-edit-save").last.click()
                        wait_generating(page, timeout=30)
                        wait_idle(page, timeout=300)
                        page.wait_for_timeout(1500)
                        edit_info = {
                            "edited_users": users_with(page, "EDITED82"),
                            "xss_users": users_with(page, "XSS82"),
                            "users": page.locator(".msg.user").count(),
                            "asst": page.locator(
                                ".msg.assistant").count(),
                            "gen": generating(page)}
                check("C10 edit-save resends edited prompt exactly "
                      "once, reply completes, idle",
                      edit_info.get("edited_users") == 1
                      and not edit_info.get("gen"), edit_info)

                # NEW: regenerate while idle.
                regen_info = {}
                ub = page.locator(".msg.user").count()
                ab = page.locator(".msg.assistant").count()
                rbtn = page.locator(
                    "[data-test-id='regenerate-btn']").last
                if rbtn.count():
                    rbtn.evaluate("e => e.click()")
                    saw_r = wait_generating(page, timeout=30)
                    wait_idle(page, timeout=300)
                    page.wait_for_timeout(1200)
                    regen_info = {
                        "saw": saw_r,
                        "users_before": ub,
                        "users": page.locator(".msg.user").count(),
                        "asst_before": ab,
                        "asst": page.locator(".msg.assistant").count(),
                        "last_len": page.evaluate(
                            "() => { const e=document.querySelectorAll("
                            "'.msg.assistant .msg-body'); return "
                            "e.length ? e[e.length-1].innerText"
                            ".length : 0; }"),
                        "gen": generating(page)}
                check("C11 regenerate idle: no new user turn, "
                      "reply present, idle after",
                      regen_info.get("users") == ub
                      and regen_info.get("last_len", 0) > 0
                      and not regen_info.get("gen"), regen_info)

                # NEW: pin then unpin.
                pin_info = {}
                if chat_id:
                    menu_action(page, chat_id, "pin")
                    page.wait_for_timeout(800)
                    pin_info["pinned_label"] = "Pinned" in \
                        page.evaluate(
                            "() => document.getElementById("
                            "'chatHistory')?.textContent || ''")
                    pin_info["pinned_class"] = page.locator(
                        ".chat-item.pinned").count()
                    pin_info["stored"] = page.evaluate(
                        "() => localStorage.getItem("
                        "'sangam-pinned-chats') || ''")
                    menu_action(page, chat_id, "pin")
                    page.wait_for_timeout(800)
                    pin_info["after_unpin_label"] = "Pinned" in \
                        page.evaluate(
                            "() => document.getElementById("
                            "'chatHistory')?.textContent || ''")
                    pin_info["still_listed"] = page.locator(
                        f".chat-item[data-chat-id='{chat_id}']").count()
                check("C12 pin shows Pinned section, unpin removes "
                      "it, chat kept",
                      pin_info.get("pinned_label")
                      and pin_info.get("pinned_class") == 1
                      and chat_id in pin_info.get("stored", "")
                      and not pin_info.get("after_unpin_label")
                      and pin_info.get("still_listed") == 1, pin_info)

                # NEW: context-menu keyboard Home/End/Arrow/Esc.
                kb = {}
                if chat_id:
                    page.evaluate(
                        """(id) => document.querySelector(
                          `.chat-item[data-chat-id="${id}"] `
                          + `.chat-item-menu-btn`)?.click()""", chat_id)
                    page.wait_for_timeout(700)
                    kb["first_focus"] = page.evaluate(
                        "() => document.activeElement?.dataset"
                        "?.action || ''")
                    page.keyboard.press("End")
                    page.wait_for_timeout(400)
                    kb["end_focus"] = page.evaluate(
                        "() => document.activeElement?.dataset"
                        "?.action || ''")
                    page.keyboard.press("Home")
                    page.wait_for_timeout(400)
                    kb["home_focus"] = page.evaluate(
                        "() => document.activeElement?.dataset"
                        "?.action || ''")
                    page.keyboard.press("ArrowDown")
                    page.wait_for_timeout(400)
                    kb["down_focus"] = page.evaluate(
                        "() => document.activeElement?.dataset"
                        "?.action || ''")
                    page.keyboard.press("Escape")
                    page.wait_for_timeout(600)
                    kb["menu_open_after_esc"] = page.evaluate(
                        "() => document.querySelector("
                        "'.chat-context-menu')?.classList"
                        ".contains('show') || false")
                    kb["focus_after_esc"] = page.evaluate(
                        "() => document.activeElement?.className || ''")
                check("C13 context menu keyboard: Home/End/Arrow "
                      "move, Esc closes + focus returns",
                      kb.get("end_focus") == "delete"
                      and kb.get("home_focus") == "open-tab"
                      and kb.get("down_focus") == "rename"
                      and not kb.get("menu_open_after_esc")
                      and "chat-item-menu-btn"
                      in kb.get("focus_after_esc", ""), kb)

                # NEW: search Esc clears + restores.
                search_info = {}
                sbox = page.locator("#searchChats").first
                if sbox.count():
                    sbox.click(); sbox.fill("FIRST82")
                    page.wait_for_timeout(2200)
                    search_info["hit"] = page.locator(
                        ".chat-item").count()
                    page.keyboard.press("Escape")
                    page.wait_for_timeout(1200)
                    search_info["val_after_esc"] = sbox.input_value()
                    search_info["items_after"] = page.locator(
                        ".chat-item").count()
                check("C14 search hit, Esc clears box + restores list",
                      search_info.get("hit", 0) >= 1
                      and search_info.get("val_after_esc") == ""
                      and search_info.get("items_after", 0) >= 1,
                      search_info)

                # NEW: delete dialog cancel/Esc keeps chat.
                del_info = {}
                if chat_id:
                    menu_action(page, chat_id, "delete")
                    page.wait_for_timeout(1000)
                    del_info["dialog_text"] = page.evaluate(
                        "() => [...document.querySelectorAll("
                        "'dialog[open], [role=alertdialog], "
                        ".confirm-overlay, [class*=confirm]')]"
                        ".filter(e => e.offsetParent !== null)"
                        ".map(e => e.innerText).join(' | ')"
                        ".slice(0,400)")
                    page.keyboard.press("Escape")
                    page.wait_for_timeout(1200)
                    del_info["still_listed"] = page.locator(
                        f".chat-item[data-chat-id='{chat_id}']").count()
                    del_info["first_visible"] = page.evaluate(
                        "() => [...document.querySelectorAll("
                        "'.msg.user')].some(e => e.textContent"
                        ".includes('FIRST82'))")
                check("C15 delete dialog shows, Esc cancels, chat "
                      "+ messages kept",
                      "Delete" in del_info.get("dialog_text", "")
                      and del_info.get("still_listed") == 1
                      and del_info.get("first_visible"), del_info)

                # NEW: group dialog cancel makes no group.
                grp = {}
                if chat_id:
                    menu_action(page, chat_id, "group")
                    page.wait_for_timeout(1000)
                    gin = page.locator(
                        "dialog[open] input").first
                    if gin.count():
                        gin.fill("GROUP82")
                        page.evaluate(
                            "() => document.querySelector("
                            "'dialog[open] [data-cancel]')?.click()")
                        page.wait_for_timeout(1000)
                    grp["group_label"] = page.evaluate(
                        "() => document.querySelectorAll("
                        "'.chat-group-label').length")
                    grp["dialog_open"] = page.locator(
                        "dialog[open]").count()
                check("C16 group dialog Cancel: no group created, "
                      "dialog closed",
                      grp.get("group_label") == 0
                      and grp.get("dialog_open") == 0, grp)

                # NEW: share/export dialog opens, Esc closes.
                share = {}
                if chat_id:
                    menu_action(page, chat_id, "share")
                    page.wait_for_timeout(1800)
                    share["open_text"] = page.evaluate(
                        "() => [...document.querySelectorAll("
                        "'dialog[open]')]"
                        ".map(e => e.textContent).join(' | ')"
                        ".slice(0,500)")
                    page.keyboard.press("Escape")
                    page.wait_for_timeout(1000)
                    share["dialogs_after_esc"] = page.locator(
                        "dialog[open]").count()
                    share["chat_kept"] = page.locator(
                        f".chat-item[data-chat-id='{chat_id}']").count()
                check("C17 share/export dialog opens, Esc closes, "
                      "chat kept",
                      len(share.get("open_text", "")) > 5
                      and share.get("dialogs_after_esc") == 0
                      and share.get("chat_kept") == 1, share)

                # NEW: attachment reject/empty/duplicate/remove/send.
                att = {}
                note_path = SCRATCH / "note82.txt"
                note_path.write_text(
                    "The marker word is BANANA82.\n", encoding="utf-8")
                (SCRATCH / "evil82.exe").write_bytes(b"MZ82")
                (SCRATCH / "empty82.txt").write_bytes(b"")
                fin = page.locator("#fileInput").first
                if fin.count():
                    fin.set_input_files([
                        str(SCRATCH / "evil82.exe"),
                        str(SCRATCH / "empty82.txt"),
                        str(note_path),
                    ])
                    page.wait_for_timeout(3500)
                    att["chips_after_mixed"] = page.locator(
                        ".file-chip").count()
                    att["chip_text"] = page.evaluate(
                        "() => document.querySelector('.file-chips')"
                        "?.innerText || ''")
                    att["toast"] = f8.body_text(page)[-800:]
                    fin.set_input_files([str(note_path)])
                    page.wait_for_timeout(2500)
                    att["chips_after_dup"] = page.locator(
                        ".file-chip").count()
                    rm = page.locator(".file-chip-remove").first
                    if rm.count():
                        rm.click()
                        page.wait_for_timeout(1000)
                    att["chips_after_remove"] = page.locator(
                        ".file-chip").count()
                    fin.set_input_files([str(note_path)])
                    page.wait_for_timeout(3500)
                    att["chips_reattached"] = page.locator(
                        ".file-chip").count()
                    asst_b = page.locator(".msg.assistant").count()
                    send(page, "Read the attached file and say the "
                               "marker word. ATTACH82")
                    done_a, _ln = wait_done(
                        page, timeout=300, min_assistant=asst_b + 1)
                    att["done"] = done_a
                    att["user_shows_file"] = \
                        "note82.txt" in f8.body_text(page)
                    att["chips_after_send"] = page.locator(
                        ".file-chip").count()
                check("C18 attachment: exe/empty rejected, dup not "
                      "added, remove works, send shows file + "
                      "chips clear",
                      att.get("chips_after_mixed") == 1
                      and att.get("chips_after_dup") == 1
                      and att.get("chips_after_remove") == 0
                      and att.get("chips_reattached") == 1
                      and att.get("done")
                      and att.get("user_shows_file")
                      and att.get("chips_after_send") == 0, att)

                # NEW: double Enter / double send = one turn.
                box = page.locator("#messageInput").first
                box.click(); box.fill("Say only the word DOUBLE82")
                page.wait_for_timeout(300)
                page.keyboard.press("Enter")
                page.keyboard.press("Enter")
                with suppress(Exception):
                    page.evaluate(
                        "() => document.getElementById('sendBtn')"
                        "?.click()")
                wait_generating(page, timeout=30)
                wait_idle(page, timeout=300)
                page.wait_for_timeout(2000)
                check("C19 double Enter+Send: exactly one user turn",
                      users_with(page, "DOUBLE82") == 1
                      and not generating(page),
                      f"double_users={users_with(page, 'DOUBLE82')} "
                      f"queue={page.locator('.chat-queue-item').count()}")

                # NEW: offline send (stream route aborted once):
                # words preserved, plain error, not stuck.
                off = {}
                page.route("**/api/chat/stream**",
                           lambda r: r.abort())
                send(page, "Say only OFFLINE82 please")
                page.wait_for_timeout(6000)
                off["composer"] = page.locator(
                    "#messageInput").first.input_value()
                off["user_turns"] = users_with(page, "OFFLINE82")
                off["gen"] = generating(page)
                off["body_tail"] = f8.body_text(page)[-1200:]
                page.unroute("**/api/chat/stream**")
                # Retry path: resend from composer if restored,
                # else regenerate/retry button if present.
                if "OFFLINE82" in off["composer"]:
                    page.locator("#messageInput").first.click()
                    page.keyboard.press("Enter")
                    wait_generating(page, timeout=30)
                    wait_idle(page, timeout=300)
                page.wait_for_timeout(1500)
                off["users_after_retry"] = users_with(page, "OFFLINE82")
                off["gen_after"] = generating(page)
                check("C20 offline send: not stuck, words kept "
                      "(composer or turn+error), retry sends once",
                      not off.get("gen")
                      and ("OFFLINE82" in off.get("composer", "")
                           or off.get("user_turns", 0) >= 1)
                      and off.get("users_after_retry", 99) <= 1
                      and not off.get("gen_after"), off)

                # NEW: shortcuts dialog + search focus + edit-last.
                sc = {}
                page.locator("#messageInput").first.click()
                page.keyboard.press("Control+/")
                page.wait_for_timeout(1200)
                sc["shortcuts_visible"] = page.evaluate(
                    "() => [...document.querySelectorAll("
                    "'[class*=shortcut], dialog[open]')]"
                    ".some(e => e.offsetParent !== null "
                    "&& (e.innerText||'').includes('Send message'))")
                page.keyboard.press("Escape")
                page.wait_for_timeout(800)
                page.keyboard.press("Control+Shift+K")
                page.wait_for_timeout(800)
                sc["focus_after_ctrl_shift_k"] = page.evaluate(
                    "() => document.activeElement?.id || ''")
                page.locator("#messageInput").first.click()
                page.keyboard.press("Alt+e")
                page.wait_for_timeout(1000)
                sc["edit_open_alt_e"] = page.locator(
                    ".msg-edit-textarea").count()
                page.keyboard.press("Escape")
                page.wait_for_timeout(800)
                sc["edit_closed_esc"] = page.locator(
                    ".msg-edit-textarea").count() == 0
                check("C21 shortcuts: Ctrl+/ help, Ctrl+Shift+K "
                      "search focus, Alt+E edit-last + Esc",
                      sc.get("shortcuts_visible")
                      and sc.get("focus_after_ctrl_shift_k")
                      == "searchChats"
                      and sc.get("edit_open_alt_e", 0) >= 1
                      and sc.get("edit_closed_esc"), sc)

                # Second chat, then back to first for mid-stream.
                other_id = ""
                wait_idle(page, timeout=120)
                page.locator("#newChatBtn").first.click()
                page.wait_for_timeout(1800)
                send(page, "Say only the word OTHER82")
                wait_done(page, timeout=300, min_assistant=1)
                page.wait_for_timeout(1200)
                other_id = page.evaluate(
                    "() => document.querySelector('.chat-item.active')"
                    "?.dataset.chatId || ''")
                if chat_id:
                    page.evaluate(
                        """(id) => document.querySelector(
                          `.chat-item[data-chat-id="${id}"]`)?.click()""",
                        chat_id)
                    page.wait_for_timeout(2500)
                back_info = {
                    "other_id_differs": bool(other_id)
                    and other_id != chat_id,
                    "other_id": other_id, "chat_id": chat_id,
                    "items": page.locator(".chat-item").count(),
                    "first_visible": "FIRST82" in f8.body_text(page)}
                check("C22 second chat created, switching back "
                      "shows first chat intact",
                      back_info["other_id_differs"]
                      and back_info["first_visible"], back_info)

                # Long stream: new-chat / switch / open-tab /
                # rename / delete-other mid-stream.
                send(page, "Write a very long detailed story about "
                           "a lighthouse, at least twelve "
                           "paragraphs. LIGHT82")
                saw = wait_generating(page)
                page.wait_for_timeout(3500)
                page.locator("#newChatBtn").first.click()
                page.wait_for_timeout(1500)
                nc = {"saw": saw, "gen": generating(page),
                      "light_visible": "LIGHT82" in f8.body_text(page),
                      "toast": ("Wait for this reply"
                                in f8.body_text(page)
                                or "Press Stop" in f8.body_text(page))}
                check("C23 New chat mid-stream refused, reply kept",
                      saw and nc["light_visible"] and nc["toast"]
                      and nc["gen"], nc)

                sw = {}
                if other_id and generating(page):
                    page.evaluate(
                        """(id) => document.querySelector(
                          `.chat-item[data-chat-id="${id}"]`)?.click()""",
                        other_id)
                    page.wait_for_timeout(1800)
                    sw = {"gen": generating(page),
                          "light_visible": "LIGHT82"
                          in f8.body_text(page),
                          "other_visible": "OTHER82"
                          in f8.body_text(page)
                          and "LIGHT82" not in f8.body_text(page),
                          "toast": "Press Stop" in f8.body_text(page)
                          or "Wait for this reply"
                          in f8.body_text(page)}
                check("C24 switch to other chat mid-stream refused, "
                      "reply kept in place",
                      sw.get("light_visible") and sw.get("toast")
                      and not sw.get("other_visible"), sw)

                ot = {}
                if chat_id and generating(page):
                    tabs_before = page.evaluate(
                        "() => document.querySelectorAll("
                        "'[role=tab], .tab-item, .workspace-tab')"
                        ".length")
                    with suppress(Exception):
                        menu_action(page, chat_id, "open-tab")
                    page.wait_for_timeout(3000)
                    ot = {
                        "tabs_before": tabs_before,
                        "tabs_after": page.evaluate(
                            "() => document.querySelectorAll("
                            "'[role=tab], .tab-item, .workspace-tab')"
                            ".length"),
                        "light_visible": "LIGHT82"
                        in f8.body_text(page),
                        "gen_visible": generating(page),
                        "toast": "Press Stop" in f8.body_text(page)
                        or "Wait for this reply"
                        in f8.body_text(page),
                        "composers_visible": page.evaluate(
                            "() => [...document.querySelectorAll("
                            "'textarea')].filter(e => "
                            "e.offsetParent !== null).length"),
                        "body_head": f8.body_text(page)[:600]}
                check("C25 open same chat in new tab mid-stream "
                      "refused: no new tab, reply still live here",
                      ot.get("tabs_after") == ot.get("tabs_before")
                      and ot.get("light_visible")
                      and ot.get("gen_visible"), ot)
                # Return to main tab if a workspace tab opened.
                with suppress(Exception):
                    page.evaluate(
                        "() => document.getElementById('tab-main')"
                        "?.click()")
                page.wait_for_timeout(1500)

                rn = {}
                if chat_id and generating(page):
                    with suppress(Exception):
                        menu_action(page, chat_id, "rename")
                    rin = page.locator(".chat-rename-input").first
                    if rin.count():
                        rin.fill("Lighthouse renamed RENAME82")
                        page.keyboard.press("Enter")
                        page.wait_for_timeout(1500)
                    rn = {"gen": generating(page),
                          "title": page.evaluate(
                              f"() => document.querySelector("
                              f"'.chat-item[data-chat-id=\"{chat_id}\"] "
                              f".chat-item-title')?.textContent || ''"),
                          "light_visible": "LIGHT82"
                          in f8.body_text(page)}
                check("C26 rename active chat mid-stream: title "
                      "changes, reply continues in place",
                      "RENAME82" in rn.get("title", "")
                      and rn.get("light_visible"), rn)

                do = {}
                if other_id and generating(page):
                    with suppress(Exception):
                        menu_action(page, other_id, "delete")
                    page.wait_for_timeout(1200)
                    # Confirm delete of the OTHER chat.
                    page.evaluate(
                        "() => [...document.querySelectorAll("
                        "'dialog[open] button, [role=alertdialog] "
                        "button, [class*=confirm] button')]"
                        ".find(b => b.offsetParent !== null && "
                        "b.innerText.trim() === 'Delete')?.click()")
                    page.wait_for_timeout(2000)
                    do = {"other_listed": page.locator(
                              f".chat-item[data-chat-id='{other_id}']"
                          ).count(),
                          "gen": generating(page),
                          "light_visible": "LIGHT82"
                          in f8.body_text(page)}
                check("C27 delete OTHER chat mid-stream: other "
                      "gone, streaming reply untouched",
                      do.get("other_listed") == 0
                      and do.get("light_visible"), do)

                # Stop the long reply; draft-delete must not
                # resurrect after reload.
                sbtn = page.locator("#stopBtn").first
                if sbtn.count() and sbtn.is_visible():
                    sbtn.click()
                wait_idle(page, timeout=60)
                page.wait_for_timeout(1200)
                box = page.locator("#messageInput").first
                box.click(); box.fill("DRAFTDEL82 delete me")
                page.wait_for_timeout(1800)
                box.fill("")
                page.wait_for_timeout(1800)
                page.reload(wait_until="domcontentloaded")
                page.wait_for_timeout(4000)
                if page.locator("#authOverlay").is_visible():
                    f8.sign_in_ui(page, furl)
                    page.wait_for_timeout(3000)
                restored = page.locator(
                    "#messageInput").first.input_value()
                check("C28 deleted draft does not resurrect "
                      "after reload",
                      "DRAFTDEL82" not in restored,
                      f"restored={restored!r}")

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
                        check(f"C29 snake run{run_i + 1}: complete "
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
                    check("C29 snake (ollama down, not claimed)",
                          False, "ollama_up=False")

                cont = {}
                if ollama_up:
                    s_new, new_chat = A(
                        "/api/chats",
                        {"title": "P51B82 length story",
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
                        "P51B82 length story")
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
                check("C30 length-limited Continue grows reply",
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
                check("C31 Hindi prompt: streamed reply, finish=stop",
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
                              {"model": "ollama::no-such-model-82",
                               "messages": [{"role": "user",
                                             "content": "hi"}],
                               "allow_tools": False}, raw=True)
                txt2 = raw2.decode(errors="replace") \
                    if isinstance(raw2, (bytes, bytearray)) else str(raw2)
                edge["unknown"] = [st2, txt2[-600:]]
                check("C32 empty + unknown model: clean error, "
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
                check("C33 first-load gzip under 455000 budget",
                      total < 455000,
                      f"first_load_gz={total} files={len(files)} "
                      f"headroom={455000 - total}")
                blog = be.log_text()
                btb = blog[blog.rfind("Traceback"):] \
                    if "Traceback" in blog else ""
                # ERR_FAILED is the deliberate C20 route abort.
                real_errs = [e for e in page._errs
                             if "ERR_FAILED" not in e]
                check("C34 no page errors during probe "
                      "(except deliberate offline abort)",
                      not real_errs and "Traceback" not in blog,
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
