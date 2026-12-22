"""P51B119-C probe: code block toolbar Run/copy, snake, Analyze plain.

Audit at base c5b8ae14f (1280x900 + 390x844, real backend +
Chromium, push-controlled SSE stream). A complete Python snake
game reply, Copy/Run/More toolbar, line-numbers then Run/Copy,
Edit code then Copy/Run/Open-in-Documents, an incomplete snake
(unclosed fence), and the Analyze mode wording/selection.

Measured defects at base, fixed here:
- Copy was icon-only (no visible word for a beginner).
- Run output had no status role/label (screen reader heard
  nothing), Run had no aria-label naming the code, and its
  title used sandbox jargon.
Clean at base: numbered Copy/Run exact (hidden newlines keep
the code whole), Edit-save reloads edited code, More menu
targets/Escape, incomplete-snake notice.
- Analyze said "Examine evidence, assumptions and uncertainty"
  (jargon, not plain words).
Run: TMPDIR=/tmp/s119c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b119_c_code.py
"""
from __future__ import annotations
import gzip, json, re, sys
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
window.__streamCtl = null; window.__sentBodies = [];
window.__copied = null;
Object.defineProperty(navigator, 'clipboard', {configurable: true,
  value: {writeText: async t => { window.__copied = t; }}});
const _fetch = window.fetch.bind(window);
window.fetch = (url, opts = {}) => {
  if (String(url).includes('/chat/stream')) {
    window.__sentBodies.push(String(opts.body || ''));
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

SNAKE = '''# Snake game - complete and runnable
WIDTH, HEIGHT = 20, 12
snake = [(5, 5), (4, 5), (3, 5)]
direction = (1, 0)
food = (10, 5)
score = 0

def step():
    global food, score
    head = (snake[0][0] + direction[0], snake[0][1] + direction[1])
    if head[0] < 0 or head[1] < 0 or head[0] >= WIDTH or head[1] >= HEIGHT:
        return False
    if head in snake:
        return False
    snake.insert(0, head)
    if head == food:
        score += 10
        food = (15, 8)
    else:
        snake.pop()
    return True

def draw():
    for y in range(HEIGHT):
        row = ""
        for x in range(WIDTH):
            if (x, y) == snake[0]:
                row += "@"
            elif (x, y) in snake:
                row += "o"
            elif (x, y) == food:
                row += "*"
            else:
                row += "."
        print(row)

alive = True
while alive and score < 10:
    alive = step()
draw()
print("Snake ready, score:", score)
print("Game over" if not alive else "You ate the food")
'''
REPLY = ("Here is a complete snake game you can run:\n\n```python\n"
         + SNAKE + "```\n\nPress Run to try it.")
INCOMPLETE = ("Here is the snake game:\n\n```python\n"
              "snake = [(5, 5), (4, 5)]\n"
              "def step():\n    head = (snake[0][0] + 1, snake[0][1])\n"
              "    snake.insert(0, head)\n    # cut off here")

SEQ = [0]
def frames(events, final=False, chat=False):
    out = "event: chat_id\ndata: abcdef012345\n\n" if chat else ""
    for e in events:
        SEQ[0] += 1
        out += "event: response_event\ndata: " + json.dumps(
            {**e, "sequence": SEQ[0], "message_id": "0000000000ee"}) + "\n\n"
    if final:
        out += ("event: generation_details\ndata: {}\n\n"
                "data: [DONE]\n\n")
    return out

def push(p, text, end=False):
    p.wait_for_function("()=>window.__streamCtl!==null", timeout=15000)
    p.evaluate("([t,e])=>{window.__streamCtl.push(t);"
               "if(e)window.__streamCtl.end();}", [text, end])

def reply(p, text):
    push(p, frames([{"type": "message_start"}, {"type": "text_start"},
                    {"type": "text_delta", "content": text},
                    {"type": "text_end"},
                    {"type": "message_end", "finish_reason": "stop"}],
                   final=True, chat=True), end=True)
    p.wait_for_timeout(1600)

M = r"""()=>{const q=s=>document.querySelector(s),qa=s=>[...document.querySelectorAll(s)];
 const vis=e=>{try{return e.checkVisibility({checkVisibilityCSS:true,checkOpacity:true})}catch(_){return false}};
 const box=e=>{if(!e||!vis(e))return null;const r=e.getBoundingClientRect();
  return [Math.round(r.x),Math.round(r.y),Math.round(r.width),Math.round(r.height)]};
 const blocks=qa('.msg.assistant .code-block').filter(vis), b=blocks.at(-1);
 const btn=s=>{const e=b?.querySelector(s);return e?{text:e.innerText.trim(),
   aria:e.getAttribute('aria-label'),title:e.title,box:box(e),
   pressed:e.getAttribute('aria-pressed'),disabled:e.disabled}:null};
 const pre=b?.querySelector('pre'), out=b?.querySelector('.code-run-output');
 return {ov:document.documentElement.scrollWidth-innerWidth,
  active:document.activeElement?.id||document.activeElement?.className||'BODY',
  val:q('#messageInput')?.value, mode:q('#modeBtn')?.innerText.trim(),
  modeData:q('#modeBtn')?.dataset.mode,
  analyze:qa('#modePopover [data-mode]').filter(vis)
    .map(e=>[e.dataset.mode,e.innerText.replace(/\s+/g,' '),box(e)]),
  lang:b?.querySelector('.code-lang')?.textContent,
  controls:box(b?.querySelector('.code-block-controls')),
  copy:btn('.code-block-controls > .copy-code-btn:not(.run-code-btn)'),
  run:btn('.run-code-btn'), more:btn('.code-more-btn'),
  menu:qa('.code-more-menu button').filter(vis)
    .map(e=>[e.innerText.trim(),box(e),e.getAttribute('aria-pressed')]),
  menuOpen:!!b?.querySelector('.code-more-menu:not([hidden])'),
  codeLines:(b?.querySelector('pre > code')?.textContent||'').split('\n').length,
  codeTail:(b?.querySelector('pre > code')?.textContent||'').trim().slice(-60),
  preScroll:pre?[pre.scrollHeight,pre.clientHeight,pre.scrollWidth,pre.clientWidth]:null,
  expanded:b?.classList.contains('code-expanded'),
  wrapped:b?.classList.contains('code-wrapped'),
  numbered:!!b?.querySelector('.code-line'),
  output:out&&vis(out)?{text:out.innerText,role:out.getAttribute('role'),
    aria:out.getAttribute('aria-label'),box:box(out)}:null,
  notice:q('.msg-code-incomplete-notice')?.innerText||null,
  cont:qa('.continue-reply-btn').filter(vis).map(e=>[e.innerText,box(e)]),
  copied:window.__copied, sent:window.__sentBodies.at(-1)||'',
  toasts:qa('.toast.visible').map(e=>e.innerText.replace(/\s+/g,' ').slice(0,120))}}"""

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p119cprobe", "password": "Probe-Test-Password-123"})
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
            captured = {"patch": None, "doc": None, "code": SNAKE}
            def route(r, _req=None, captured=captured):
                u = r.request.url
                if "follow-up-suggestions" in u:
                    r.fulfill(status=200, content_type="application/json",
                              body='{"suggestions":[]}')
                elif "/code-document" in u:
                    captured["doc"] = r.request.post_data
                    r.fulfill(status=200, content_type="application/json",
                              body=json.dumps({"id": "abcdef012345",
                                               "completeness": {"complete": True}}))
                elif r.request.method == "PATCH" and "/messages/" in u:
                    captured["patch"] = r.request.post_data
                    captured["code"] = json.loads(captured["patch"])["code"]
                    r.fulfill(status=200, content_type="application/json", body="{}")
                elif r.request.method == "GET" and u.rstrip("/").endswith("/chats/abcdef012345"):
                    edited_reply = ("Here is a complete snake game:\n\n```python\n"
                                    + captured["code"] + "```")
                    r.fulfill(status=200, content_type="application/json",
                              body=json.dumps({"id": "abcdef012345", "title": "Snake",
                                "messages": [
                                  {"id": "0000000000dd", "role": "user",
                                   "content": "write a snake game in python"},
                                  {"id": "0000000000ee", "role": "assistant",
                                   "content": edited_reply}]}))
                else:
                    r.continue_()
            p.route("**/api/**", route)
            base.login_ui(p, furl, "p119cprobe"); p.wait_for_timeout(1600)

            # Analyze plain + draft kept + sent as analyze.
            p.locator("#messageInput").fill("check my numbers please")
            p.locator("#composerMoreBtn").click(); p.wait_for_timeout(600)
            p.locator("#modeBtn").click(); p.wait_for_timeout(600)
            m = p.evaluate(M)
            an = [a for a in m["analyze"] if a[0] == "analyze"]
            check(f"{w} analyze: plain words, target, no jargon",
                  len(an) == 1 and "evidence" not in an[0][1]
                  and "assumptions" not in an[0][1]
                  and "uncertainty" not in an[0][1]
                  and "facts" in an[0][1] and an[0][2][3] >= floor
                  and m["ov"] == 0, str(an)[:180])
            p.locator('#modePopover [data-mode="analyze"]').click()
            p.wait_for_timeout(500); m = p.evaluate(M)
            check(f"{w} analyze picked: button says Analyze, draft kept",
                  m["modeData"] == "analyze"
                  and m["val"] == "check my numbers please", str(m["mode"]))

            # Complete snake reply.
            p.locator("#messageInput").fill("write a snake game in python")
            p.locator("#sendBtn").click(); p.wait_for_timeout(500)
            reply(p, REPLY); m = p.evaluate(M)
            check(f"{w} snake complete: python toolbar Copy word + Run + More, targets, no notice",
                  m["lang"] == "python" and m["notice"] is None
                  and m["copy"]["text"] == "Copy"
                  and m["copy"]["aria"] == "Copy code"
                  and m["run"]["text"] == "Run"
                  and "sandbox" not in (m["run"]["title"] or "")
                  and "Python" in (m["run"]["aria"] or "")
                  and m["more"]["aria"] == "More code actions"
                  and m["copy"]["box"][2] >= 64
                  and all(m[k]["box"][3] >= floor for k in ("copy", "run", "more"))
                  and m["controls"][2] <= w and m["ov"] == 0,
                  f"copy={m['copy']} run={m['run']} controls={m['controls']}")
            check(f"{w} snake whole: last lines present, code scrolls inside block",
                  "You ate the food" in m["codeTail"]
                  and m["codeLines"] >= 40
                  and m["preScroll"][0] > m["preScroll"][1]
                  and ('"task_mode": "analyze"' in m["sent"]
                       or '"task_mode":"analyze"' in m["sent"]),
                  f"lines={m['codeLines']} pre={m['preScroll']} sent={m['sent'][:120]}")

            # Copy exact.
            p.locator(".code-block-controls > .copy-code-btn:not(.run-code-btn)").last.scroll_into_view_if_needed()
            p.locator(".code-block-controls > .copy-code-btn:not(.run-code-btn)").last.click()
            p.wait_for_timeout(500); m = p.evaluate(M)
            check(f"{w} copy: exact full snake copied, Copied word shown",
                  (m["copied"] or "").strip() == SNAKE.strip()
                  and m["copy"]["text"] == "Copied"
                  and m["copy"]["aria"] == "Copied!", str(m["copy"]))

            # Run real backend.
            p.locator(".run-code-btn").last.click(); p.wait_for_timeout(2500)
            m = p.evaluate(M)
            check(f"{w} run: snake runs, plain result spoken (status+label), Run back on",
                  m["output"] and "Snake ready, score: 10" in m["output"]["text"]
                  and "You ate the food" in m["output"]["text"]
                  and m["output"]["role"] == "status"
                  and "result" in (m["output"]["aria"] or "")
                  and m["run"]["disabled"] is False and m["ov"] == 0,
                  str(m["output"])[:200])

            # More menu: items, line numbers, then Run/Copy still exact.
            p.locator(".code-more-btn").last.scroll_into_view_if_needed()
            p.locator(".code-more-btn").last.click(); p.wait_for_timeout(500)
            m = p.evaluate(M)
            names = [x[0] for x in m["menu"]]
            check(f"{w} more menu: plain items, targets, inside screen",
                  m["menuOpen"] and "Wrap" in names and "Line numbers" in names
                  and "Download code" in names and "Open code in Documents" in names
                  and all(x[1][3] >= (44 if mob else 36) for x in m["menu"])
                  and all(x[1][0] + x[1][2] <= w for x in m["menu"])
                  and m["ov"] == 0, str(m["menu"])[:220])
            p.locator(".code-more-menu button", has_text="Expand code").last.click()
            p.wait_for_timeout(500); m = p.evaluate(M)
            check(f"{w} expand: whole snake shown without inner scroll, menu closes",
                  m["expanded"] and not m["menuOpen"]
                  and m["preScroll"][0] <= m["preScroll"][1] + 2
                  and "You ate the food" in m["codeTail"] and m["ov"] == 0,
                  f"pre={m['preScroll']}")
            p.locator(".code-more-btn").last.scroll_into_view_if_needed()
            p.locator(".code-more-btn").last.click(); p.wait_for_timeout(400)
            p.locator(".code-more-menu button", has_text="Line numbers").last.click()
            p.wait_for_timeout(500); m = p.evaluate(M)
            check(f"{w} line numbers on: pressed, menu stays, numbers shown",
                  m["numbered"] and m["menuOpen"]
                  and [x for x in m["menu"] if x[0] == "Line numbers"][0][2] == "true",
                  str(m["menu"])[:160])
            p.keyboard.press("Escape"); p.wait_for_timeout(400); m = p.evaluate(M)
            check(f"{w} more Escape: menu closes, focus back on More",
                  not m["menuOpen"] and "code-more-btn" in str(m["active"]),
                  str(m["active"]))
            p.evaluate("window.__copied=null")
            p.locator(".code-block-controls > .copy-code-btn:not(.run-code-btn)").last.click()
            p.wait_for_timeout(400)
            p.locator(".run-code-btn").last.click(); p.wait_for_timeout(2500)
            m = p.evaluate(M)
            check(f"{w} numbered copy+run: exact code, snake still runs",
                  (m["copied"] or "").strip() == SNAKE.strip()
                  and m["output"] and "Snake ready, score: 10" in m["output"]["text"],
                  f"copied={(m['copied'] or '')[:60]!r} out={str(m['output'])[:120]}")

            # Edit code -> Copy/Run/Open must use edited code, not stale.
            p.locator(".code-more-btn").last.scroll_into_view_if_needed()
            p.locator(".code-more-btn").last.click(); p.wait_for_timeout(400)
            edit = p.locator(".code-more-menu button", has_text="Edit code").last
            if edit.count():
                edit.click(); p.wait_for_timeout(500)
                area = p.locator(".code-edit-area").last
                edited = SNAKE.replace("Snake ready, score:", "Edited snake, score:")
                area.fill(edited)
                p.locator("button", has_text="Save code").last.click()
                p.wait_for_timeout(1800)
                p.evaluate("window.__copied=null")
                p.locator(".code-block-controls > .copy-code-btn:not(.run-code-btn)").last.scroll_into_view_if_needed()
                p.locator(".code-block-controls > .copy-code-btn:not(.run-code-btn)").last.click()
                p.wait_for_timeout(400)
                p.locator(".run-code-btn").last.click(); p.wait_for_timeout(2500)
                m = p.evaluate(M)
                check(f"{w} edit saved: Copy+Run use edited code (not stale)",
                      captured["patch"] and "Edited snake" in captured["patch"]
                      and "Edited snake" in (m["copied"] or "")
                      and m["output"] and "Edited snake, score: 10" in m["output"]["text"],
                      f"copied={(m['copied'] or '')[-80:]!r} out={str(m['output'])[:140]}")
                p.locator(".code-more-btn").last.scroll_into_view_if_needed()
                p.locator(".code-more-btn").last.click(); p.wait_for_timeout(400)
                p.locator(".code-more-menu button",
                          has_text="Open code in Documents").last.click()
                p.wait_for_timeout(900); m = p.evaluate(M)
                check(f"{w} open in Documents: edited code sent, no error words",
                      captured["doc"] and "Edited snake" in captured["doc"]
                      and m["ov"] == 0, str(captured["doc"])[:120])
            else:
                check(f"{w} edit saved: Copy+Run use edited code (not stale)",
                      False, "no Edit code button")
                check(f"{w} open in Documents: edited code sent, no error words",
                      False, "no Edit code button")

            # Incomplete snake: plain notice + Continue.
            p.keyboard.press("Control+k"); p.wait_for_timeout(900)
            p.locator("#messageInput").fill("snake game again")
            p.locator("#sendBtn").click(); p.wait_for_timeout(500)
            reply(p, INCOMPLETE); m = p.evaluate(M)
            check(f"{w} incomplete snake: plain notice + Continue target, overflow0",
                  m["notice"] and "This code looks incomplete" in m["notice"]
                  and "may not run" in m["notice"]
                  and len(m["cont"]) == 1
                  and m["cont"][0][1][3] >= (44 if mob else 36)
                  and m["ov"] == 0, str(m["notice"])[:160])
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
          f"first_load_gz={total} headroom={455000 - total}")
    check("no page errors", not errors, "; ".join(errors[:3]))
    failed = [n for n, ok in CHECKS if not ok]
    print(f"RESULT {len(CHECKS) - len(failed)}/{len(CHECKS)} pass", flush=True)
    if failed:
        raise SystemExit(1)

if __name__ == "__main__":
    harness.run = run
    harness.main()
