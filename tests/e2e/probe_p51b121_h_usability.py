"""P51B121-H probe: usability round 2, deeper tasks, measured.

Base 4faeaf439 audit (real backend + Chromium, 1280x900 + 390x844):
find/open a feature (+ menu, Ctrl+P; Ctrl+K is New chat), create a
document, code Copy/Run, artifact side panel open/resize/close,
automation list/create draft, search an old chat, rename/delete
with undo/confirm, model picker plain words. Clicks, time, target
sizes, focus and plain labels measured at both sizes.
Defects measured at base, fixed here:
- Ctrl+P "Automations" ranked Open Workflows first (description
  keyword), so Enter opened the wrong feature; exact names now rank
  first. Opening a feature from the palette also left focus on
  <body>; it now lands on the active tab.
- A new automation started Enabled and ran on schedule by itself;
  it now starts switched off, says so in plain words, and the
  created toast says it will not run until switched on.
- Delete-chat undo hid in Notifications (no bell on desktop); the
  toast after deleting now carries an Undo button, and the confirm
  names where undo lives.
- The artifact panel close said jargon "Close split"; now
  "Close side panel".
Clean at base: + menu search focus/Escape, model picker plain lines
+ Escape focus, document editor title focus, code Copy/Run words
and phone targets, panel divider keys, chat search/rename focus,
delete confirm focus on Cancel.
The code reply is push-controlled SSE (119-C pattern) so Copy is
exact; Run, documents, automations, delete/undo all hit the real
backend. No live model/keys are claimed.
Run: TMPDIR=/tmp/s121h CB_SHOTS=/tmp/s121h ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b121_h_usability.py
"""
from __future__ import annotations
import gzip, json, re, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix8_uiux as base
from playwright.sync_api import sync_playwright

CHECKS = []
def check(name, ok, detail=""):
    CHECKS.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}", flush=True)

STREAM_JS = r"""
window.__streamCtl = null; window.__copied = null;
Object.defineProperty(navigator, 'clipboard', {configurable: true,
  value: {writeText: async t => { window.__copied = t; }}});
const _fetch = window.fetch.bind(window);
window.fetch = (url, opts = {}) => {
  if (String(url).includes('/chat/stream')) {
    let ctl; const stream = new ReadableStream({start(c){ ctl = c; }});
    const enc = new TextEncoder();
    window.__streamCtl = {push: t => ctl.enqueue(enc.encode(t)),
      end: () => { try { ctl.close(); } catch (e) {} window.__streamCtl = null; }};
    if (opts.signal) opts.signal.addEventListener('abort', () => {
      try { ctl.error(new DOMException('aborted', 'AbortError')); } catch (e) {}
      window.__streamCtl = null; });
    return Promise.resolve(new Response(stream,
      {status: 200, headers: {'Content-Type': 'text/event-stream'}}));
  }
  return _fetch(url, opts);
};"""

CODE = "print(121 + 1)"
REPLY = f"Here is the code:\n\n```python\n{CODE}\n```\n\nPress Run to try it."
SEQ = [0]

def reply(p, text):
    out = ""
    for e in [{"type": "message_start"}, {"type": "text_start"},
              {"type": "text_delta", "content": text},
              {"type": "text_end"},
              {"type": "message_end", "finish_reason": "stop"}]:
        SEQ[0] += 1
        out += "event: response_event\ndata: " + json.dumps(
            {**e, "sequence": SEQ[0], "message_id": "0000000000ee"}) + "\n\n"
    out += "event: generation_details\ndata: {}\n\ndata: [DONE]\n\n"
    p.wait_for_function("()=>window.__streamCtl!==null", timeout=15000)
    p.evaluate("t=>{window.__streamCtl.push(t);window.__streamCtl.end();}", out)
    p.wait_for_timeout(1800)

def vt(p, sel="body"):
    return p.evaluate(
        f"()=>{{const e=document.querySelector({json.dumps(sel)});"
        "return e?e.innerText.replace(/\\s+/g,' '):''}")

def box(p, sel):
    return p.evaluate(
        f"()=>{{const e=document.querySelector({json.dumps(sel)});"
        "if(!e)return null;const r=e.getBoundingClientRect();"
        "return[Math.round(r.width),Math.round(r.height)]}")

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "u121h", "password": "Probe-Test-Password-123"})
    _, tok = base.api(burl, "/api/auth/login",
                      {"username": "u121h", "password": "Probe-Test-Password-123"})
    token = tok["access_token"]
    for w in (1280, 390):
        base.api(burl, "/api/chats",
                 {"title": f"Alpha old chat zebra{w}", "model": "mock::smoke-test"}, token)
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in [(1280, 900), (390, 844)]:
            mob = w < 500
            floor = 44 if mob else 32
            ctx = browser.new_context(viewport={"width": w, "height": h},
                                      has_touch=mob, is_mobile=mob,
                                      service_workers="block")
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
            ctx.add_init_script(STREAM_JS)
            p = ctx.new_page(); p.set_default_timeout(20000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            base.login_ui(p, furl, "u121h"); p.wait_for_timeout(2000)

            # Model picker: 1 click, plain lines, search focused, Escape.
            t0 = time.time(); p.locator("#modelSelectorBtn").click()
            p.wait_for_timeout(900)
            mtxt = vt(p, "#modelDropdown").lower()
            check(f"{w} model picker 1 click: plain lines, search focused, target",
                  "sangam picks for you" in mtxt and "on this computer" in mtxt
                  and "best balance for each message" in mtxt
                  and p.evaluate("()=>document.activeElement.id") == "modelSearch"
                  and box(p, "#modelSelectorBtn")[1] >= floor
                  and p.evaluate("()=>document.documentElement.scrollWidth-innerWidth") == 0,
                  f"{time.time()-t0:.1f}s btn={box(p, '#modelSelectorBtn')}")
            p.keyboard.press("Escape"); p.wait_for_timeout(600)
            check(f"{w} model Escape: closed, focus back on model button",
                  p.evaluate("()=>getComputedStyle(document.querySelector('#modelDropdown')).visibility") == "hidden"
                  and p.evaluate("()=>document.querySelector('#modelSelectorBtn').getAttribute('aria-expanded')") == "false"
                  and p.evaluate("()=>document.activeElement.id") == "modelSelectorBtn")

            # + menu: find a feature by typing, Escape returns focus.
            p.locator("#tabAdd").click(); p.wait_for_timeout(1100)
            check(f"{w} + menu 1 click: search focused, plain feature names",
                  p.evaluate("()=>document.activeElement.placeholder") == "Search all features…"
                  and "Automations" in vt(p, "#tabPicker")
                  and "Documents" in vt(p, "#tabPicker")
                  and box(p, "#tabAdd")[1] >= floor, f"tabAdd={box(p, '#tabAdd')}")
            p.locator("[data-picker-search-input]").fill("automation")
            p.wait_for_timeout(700)
            check(f"{w} + menu search 'automation' shows Automations",
                  "Automations" in vt(p, "#tabPicker"), vt(p, "#tabPicker")[:160])
            p.keyboard.press("Escape"); p.wait_for_timeout(500)
            check(f"{w} + menu Escape: closed, focus back on +",
                  p.locator("#tabPicker").count() == 0
                  and p.evaluate("()=>document.activeElement.id") == "tabAdd")

            # Ctrl+P exact name first; Enter opens Automations, focus lands.
            t0 = time.time(); p.keyboard.press("Control+p"); p.wait_for_timeout(900)
            p.locator("#paletteInput").fill("Automations"); p.wait_for_timeout(800)
            order = p.evaluate(
                "()=>[...document.querySelectorAll('.palette-item')]"
                ".map(e=>e.innerText.trim().split('\\n')[0])")
            check(f"{w} Ctrl+P 'Automations': exact feature first",
                  order[:1] == ["Open Automations"], str(order))
            p.keyboard.press("Enter"); p.wait_for_timeout(3000)
            check(f"{w} Ctrl+P Enter: Automations open, focus not lost, overflow 0",
                  p.locator("#autoNew").is_visible()
                  and p.evaluate("()=>document.activeElement.tagName") != "BODY"
                  and p.evaluate("()=>document.documentElement.scrollWidth-innerWidth") == 0,
                  f"{time.time()-t0:.1f}s focus={p.evaluate('()=>document.activeElement.id')}")

            # Automation draft: starts switched off, never auto-runs.
            p.locator("#autoNew").click(); p.wait_for_timeout(1000)
            check(f"{w} new automation: name focused, starts switched off, plain words",
                  p.evaluate("()=>document.activeElement.name") == "name"
                  and p.evaluate("()=>document.querySelector('#autoForm [name=enabled]').checked") is False
                  and "Switched on" in vt(p, "#autoFormWrap")
                  and "saved but not running" in vt(p, "#autoFormWrap")
                  and box(p, "#autoNew")[1] >= floor)
            p.locator("#autoForm [name=name]").fill(f"Draft check {w}")
            p.locator("#autoForm [type=submit]").click(); p.wait_for_timeout(2800)
            toggles = p.evaluate(
                "()=>[...document.querySelectorAll('#autoList input[type=checkbox]')]"
                ".map(e=>[e.getAttribute('aria-label'),e.checked])")
            mine = [t for t in toggles if f"Draft check {w}" in (t[0] or "")]
            check(f"{w} automation created as draft: off, Paused, toast says so",
                  mine == [[f"Automation Draft check {w} on", False]]
                  and "Paused" in vt(p, "#autoList")
                  and "switched off" in vt(p, "#toastContainer"),
                  f"toggles={mine} toast={vt(p, '#toastContainer')[:160]}")

            # Ctrl+P Documents, create a note/document, save it.
            p.keyboard.press("Control+p"); p.wait_for_timeout(900)
            p.locator("#paletteInput").fill("Documents"); p.wait_for_timeout(800)
            p.keyboard.press("Enter"); p.wait_for_timeout(2800)
            check(f"{w} Ctrl+P Documents: open, focus not lost",
                  p.locator("#createNewBtn").is_visible()
                  and p.evaluate("()=>document.activeElement.tagName") != "BODY",
                  f"focus={p.evaluate('()=>document.activeElement.id')}")
            p.locator("#createNewBtn").click(); p.wait_for_timeout(700)
            p.locator("[data-newtype='doc']").first.click(); p.wait_for_timeout(2600)
            check(f"{w} New blank -> Document (2 clicks): title focused, Save explained",
                  p.evaluate("()=>document.activeElement.id") == "ceTitle"
                  and p.evaluate("()=>document.querySelector('#ceSave').disabled") is True
                  and "after you make a change" in p.evaluate(
                      "()=>document.querySelector('#ceSave').title"))
            p.locator("#ceTitle").fill(f"Usability note {w}")
            p.locator("#ceContent").fill(f"# Note {w}\n\nWritten in the usability test.")
            p.wait_for_timeout(600)
            p.locator("#ceSave").click(); p.wait_for_timeout(2600)
            check(f"{w} document saved: Save off again, no overflow",
                  p.evaluate("()=>document.querySelector('#ceSave').disabled") is True
                  and p.evaluate("()=>document.documentElement.scrollWidth-innerWidth") == 0,
                  vt(p, "#toastContainer")[:140])

            # Ctrl+K is New chat (welcome hint truth), focus message box.
            if p.locator("#mainTab").count():
                p.locator("#mainTab").click(); p.wait_for_timeout(900)
            p.keyboard.press("Control+k"); p.wait_for_timeout(1000)
            check(f"{w} Ctrl+K: new chat, message box focused",
                  p.evaluate("()=>document.activeElement.id") == "messageInput"
                  and "Where should we start?" in vt(p, "#chatScroll"))

            # Code block Copy exact + Run real backend.
            p.locator("#messageInput").fill("show me python code")
            if mob:
                p.locator("#sendBtn").click()
            else:
                p.keyboard.press("Enter")
            p.wait_for_timeout(600); reply(p, REPLY)
            btns = p.evaluate(
                "()=>[...document.querySelectorAll('.code-block button')]"
                ".filter(e=>e.checkVisibility()).map(e=>{const r=e.getBoundingClientRect();"
                "return[e.innerText.trim(),e.getAttribute('aria-label'),"
                "Math.round(r.width),Math.round(r.height)]})")
            check(f"{w} code block: Copy/Run words, plain labels, targets",
                  ["Copy", "Copy code"] in [b[:2] for b in btns]
                  and ["Run", "Run this Python code"] in [b[:2] for b in btns]
                  and all(b[3] >= floor for b in btns), str(btns))
            p.locator(".copy-code-word-btn").last.scroll_into_view_if_needed()
            p.locator(".copy-code-word-btn").last.click(); p.wait_for_timeout(600)
            check(f"{w} Copy: exact code copied, Copied shown",
                  (p.evaluate("()=>window.__copied") or "").strip() == CODE
                  and p.evaluate("()=>document.querySelector('.copy-code-word-btn').innerText").strip() == "Copied")
            p.locator(".run-code-btn").last.click(); p.wait_for_timeout(2800)
            check(f"{w} Run: real result 122, spoken status",
                  "122" in (p.evaluate(
                      "()=>document.querySelector('.code-run-output')?.innerText") or "")
                  and p.evaluate(
                      "()=>document.querySelector('.code-run-output')?.getAttribute('role')") == "status")

            # Artifact side panel: open via More, resize, close plainly.
            p.locator(".code-more-btn").last.click(); p.wait_for_timeout(600)
            p.get_by_role("button", name="Open code in Documents").first.click()
            p.wait_for_timeout(3000)
            close = p.evaluate(
                "()=>{const e=document.querySelector('#toolViewSplitClose');"
                "const r=e.getBoundingClientRect();return[e.innerText.trim(),"
                "Math.round(r.width),Math.round(r.height),e.checkVisibility()]}")
            check(f"{w} artifact panel open beside chat: plain Close, overflow 0",
                  p.evaluate("()=>document.querySelector('#workspaceViews').hasAttribute('data-panel-open')")
                  and close[0] == "Close side panel" and close[2] >= floor and close[3]
                  and p.evaluate("()=>document.documentElement.scrollWidth-innerWidth") == 0,
                  f"close={close} focus={p.evaluate('()=>document.activeElement.id')}")
            if not mob:
                p.locator("#panelDivider").focus()
                p.keyboard.press("ArrowLeft"); p.wait_for_timeout(500)
                val = p.evaluate(
                    "()=>document.querySelector('#panelDivider').getAttribute('aria-valuenow')")
                p.keyboard.press("Enter"); p.wait_for_timeout(500)
                check(f"{w} panel resize keys: Arrow 50->52, Enter resets 50, labelled",
                      val == "52" and p.evaluate(
                          "()=>document.querySelector('#panelDivider').getAttribute('aria-valuenow')") == "50"
                      and p.evaluate(
                          "()=>document.querySelector('#panelDivider').getAttribute('aria-label')") == "Resize side panel")
            p.locator("#toolViewSplitClose").click(); p.wait_for_timeout(700)
            check(f"{w} Close side panel: closed, focus Chat tab",
                  not p.evaluate(
                      "()=>document.querySelector('#workspaceViews').hasAttribute('data-panel-open')")
                  and p.evaluate("()=>document.activeElement.id") == "mainTab")

            # Search old chat, rename, delete with confirm + Undo toast.
            if mob and not p.evaluate(
                    "()=>document.querySelector('#sidebar').classList.contains('mobile-open')"):
                p.locator("#mobileSidebarToggle").click(); p.wait_for_timeout(800)
            t0 = time.time()
            p.locator("#searchChats").fill(f"zebra{w}")
            found = False
            for _ in range(24):
                p.wait_for_timeout(500)
                if f"Alpha old chat zebra{w}" in vt(p, "#sidebar") \
                        and "Searching" not in vt(p, "#sidebar"):
                    found = True; break
            menu_box = p.evaluate(
                "()=>{const b=document.querySelector('.chat-item .chat-item-menu-btn');"
                "if(!b)return null;const r=b.getBoundingClientRect();"
                "return[Math.round(r.width),Math.round(r.height),b.getAttribute('aria-label')]}")
            check(f"{w} search old chat: found, menu target + plain label",
                  found and menu_box and menu_box[1] >= floor
                  and "More actions for Alpha" in (menu_box[2] or ""),
                  f"{time.time()-t0:.1f}s menu={menu_box}")
            p.locator(".chat-item", has_text=f"zebra{w}").first.locator(".chat-item-menu-btn").click(force=True)
            p.wait_for_timeout(700)
            check(f"{w} chat menu: plain actions, first focused",
                  all(s in vt(p, ".chat-context-menu")
                      for s in ("Rename", "Archive", "Delete"))
                  and p.evaluate("()=>document.activeElement.innerText").strip()
                  == "Open in new Chat tab")
            p.locator(".chat-context-menu [data-action=rename]").click()
            p.wait_for_timeout(700)
            check(f"{w} rename: box focused with old name, plain label",
                  p.evaluate("()=>document.querySelector('.chat-rename-input')?.value")
                  == f"Alpha old chat zebra{w}"
                  and p.evaluate("()=>document.activeElement.className") == "chat-rename-input")
            p.locator(".chat-rename-input").fill(f"Renamed zebra{w}")
            p.keyboard.press("Enter"); p.wait_for_timeout(2000)
            check(f"{w} renamed: sidebar + toast say so, focus on row",
                  f"Renamed zebra{w}" in vt(p, "#sidebar")
                  and "Chat renamed." in vt(p, "#toastContainer")
                  and "chat-item" in p.evaluate("()=>document.activeElement.className"))
            p.locator("#searchChats").fill(f"Renamed zebra{w}"); p.wait_for_timeout(2200)
            p.locator(".chat-item").first.locator(".chat-item-menu-btn").click(force=True)
            p.wait_for_timeout(700)
            p.locator(".chat-context-menu [data-action=delete]").click()
            p.wait_for_timeout(1000)
            confirm = p.evaluate(
                "()=>[...document.querySelectorAll('[role=dialog],[role=alertdialog],dialog')]"
                ".filter(e=>e.checkVisibility()).map(e=>e.innerText.replace(/\\s+/g,' '))")
            check(f"{w} delete confirm: plain undo words, focus Cancel (safe)",
                  any("Undo straight after deleting" in c for c in confirm)
                  and p.evaluate("()=>document.activeElement.innerText").strip() == "Cancel",
                  str(confirm)[:200])
            p.keyboard.press("Escape"); p.wait_for_timeout(800)
            check(f"{w} Escape on confirm: chat kept",
                  f"Renamed zebra{w}" in vt(p, "#sidebar"))
            p.locator(".chat-item").first.locator(".chat-item-menu-btn").click(force=True)
            p.wait_for_timeout(700)
            p.locator(".chat-context-menu [data-action=delete]").click()
            p.wait_for_timeout(1000)
            p.get_by_role("button", name="Delete", exact=True).last.click()
            p.wait_for_timeout(3000)
            undo_box = box(p, ".toast-action")
            check(f"{w} deleted: toast carries Undo button, target ok",
                  "Chat deleted." in vt(p, "#toastContainer")
                  and p.locator(".toast-action").inner_text().strip() == "Undo"
                  and undo_box and undo_box[1] >= 36,
                  f"undo={undo_box} toast={vt(p, '#toastContainer')[:160]}")
            p.locator(".toast-action").click(); p.wait_for_timeout(2200)
            back_toast = vt(p, "#toastContainer")
            p.locator("#searchChats").fill(f"Renamed zebra{w}"); p.wait_for_timeout(2600)
            check(f"{w} Undo: chat is back and findable, overflow 0",
                  "Chat is back." in back_toast
                  and f"Renamed zebra{w}" in vt(p, "#sidebar")
                  and p.evaluate("()=>document.documentElement.scrollWidth-innerWidth") == 0,
                  vt(p, "#sidebar")[:200])
            ctx.close()
        browser.close()
    fe = Path(__file__).resolve().parents[2] / "mainfiles/frontend"
    rx = re.compile(r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
                    r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [fe / "js/app.js"]
    while stack:
        cur = stack.pop()
        if cur in seen or not cur.is_file():
            continue
        seen.add(cur)
        for mo in rx.finditer(cur.read_text(errors="ignore", encoding="utf-8")):
            stack.append((cur.parent / (mo.group(1) or mo.group(2))).resolve())
    files = list(seen) + [fe / r for r in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js", "js/vendor/highlight/github-dark.min.css",
        "manifest.json")]
    total = sum(len(gzip.compress(f.read_bytes(), compresslevel=9, mtime=0))
                for f in files)
    check("first-load gzip <=455000", total <= 455000,
          f"first_load_gz={total} headroom={455000-total}")
    check("no page errors", not errors, "; ".join(errors[:3]))
    failed = [n for n, ok in CHECKS if not ok]
    print(f"RESULT {len(CHECKS)-len(failed)}/{len(CHECKS)} pass", flush=True)
    if failed:
        raise SystemExit(1)

if __name__ == "__main__":
    harness.run = run
    harness.main()
