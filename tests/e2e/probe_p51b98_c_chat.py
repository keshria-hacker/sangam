"""P51B98-C probe: chat surface, perfect existing only.

Audit at base 756aa264e (1280x900 + 390x844, real backend + mock
model, plus an intercepted length-limit stream): composer controls
one row with mic beside Send, Speak once per reply, 4 clean empty
suggestions, follow-up chips filtered clean, user bubble single
fit-content right-aligned, assistant transparent, code toolbar
(language left, Copy/Run/More), long code scrolls inside its block,
Thinking expands to real steps, length-limit notice + Continue,
overflow 0, unnamed 0, no page errors. Desktop 32/36px mouse
rhythm is documented design; mobile targets must keep 44px.

Measured defects at base, fixed here:
- Phone: the code-incomplete Continue was 36px and the
  "Open in Code Agent" suggestion 32px, under the 44px touch
  floor every neighbouring chat target keeps (a later CSS block
  re-set the Continue height after the coarse-pointer rule, and
  the suggestion sits outside .msg-actions so it missed that rule).
- Keyboard: activating Continue (or Regenerate) dropped focus to
  <body> for the whole reply — generation hides both buttons, and
  nothing handed focus to the composer (Retry already did).

Run: TMPDIR=/dev/shm/s98c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b98_c_chat.py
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

MEASURE = r"""()=>{const q=s=>document.querySelector(s),qa=s=>[...document.querySelectorAll(s)];
 const vis=e=>{try{const r=e.getBoundingClientRect();return e.checkVisibility({checkVisibilityCSS:true,checkOpacity:true})&&r.width>0&&r.height>0&&!e.closest('[aria-hidden=true],.sr-only')}catch(_){return false}};
 const box=e=>{if(!e||!vis(e))return null;const r=e.getBoundingClientRect(),cs=getComputedStyle(e);
  return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),right:Math.round(r.right),bottom:Math.round(r.bottom),bg:cs.backgroundColor,border:cs.borderTopWidth,shadow:cs.boxShadow,text:(e.innerText||e.getAttribute('aria-label')||'').trim().replace(/\s+/g,' ').slice(0,140)}};
 const all=qa('button,input,select,textarea,a[href],summary,[role=button],[role=tab]').filter(e=>vis(e)&&!e.disabled);
 const small=all.map(e=>{const t=(e.type==='checkbox'||e.type==='radio')?(e.closest('label')||e):e;const r=t.getBoundingClientRect();
  return [e.id||e.className.toString().slice(0,34),(e.getAttribute('aria-label')||e.innerText||'').trim().replace(/\s+/g,' ').slice(0,36),Math.round(r.width),Math.round(r.height)]}).filter(x=>x[2]<39.5||x[3]<39.5);
 const noname=all.filter(e=>!(e.getAttribute('aria-label')||e.getAttribute('aria-labelledby')||(e.id&&document.querySelector(`label[for="${e.id}"]`))||e.closest('label')||(e.innerText||'').trim())).map(e=>[e.tagName,e.id,e.className.toString().slice(0,40)]);
 const ctrls=qa('#composer .composer-controls button').filter(vis).map(e=>({id:e.id||e.className.toString().slice(0,24),...box(e)}));
 const lastA=qa('.msg.assistant').at(-1);
 return {vw:innerWidth,overflow:document.documentElement.scrollWidth-innerWidth,small,noname,ctrls,
  mic:box(q('#micBtn')),send:box(q('#sendBtn')),micN:qa('#micBtn').filter(vis).length,sendN:qa('#sendBtn').filter(vis).length,
  suggestions:qa('.suggestion-card').filter(vis).map(e=>box(e)),
  followups:qa('.chat-followup-chip').filter(vis).map(e=>({...box(e),aria:e.getAttribute('aria-label')})),
  followLabel:q('.chat-followups-label')?.textContent||'',
  bubbles:qa('.msg.user .msg-content').map(e=>box(e)),userMsgs:qa('.msg.user').map(e=>box(e)),
  asst:lastA?{box:box(lastA),resp:box(lastA.querySelector('.assistant-response')),
   thinking:(lastA.querySelector('.msg-thinking')?.innerText||'').replace(/\s+/g,' ').slice(0,300),
   open:lastA.querySelector('.msg-thinking details')?.open,
   steps:[...lastA.querySelectorAll('.thinking-step-text')].map(s=>s.textContent),
   trunc:(lastA.querySelector('.msg-truncated-notice')?.innerText||'').replace(/\s+/g,' '),
   codeInc:(lastA.querySelector('.msg-code-incomplete-notice')?.innerText||'').replace(/\s+/g,' '),
   cont:[...lastA.querySelectorAll('.continue-reply-btn')].filter(vis).map(b=>box(b)),
   speak:[...lastA.querySelectorAll('.speak-msg-btn')].filter(vis).map(b=>box(b)),
   suggBtn:[...lastA.querySelectorAll('.chat-suggestion-btn')].filter(vis).map(b=>box(b))}:null,
  code:qa('.code-block').map(cb=>{const pre=cb.querySelector('pre');
   return {box:box(cb),lang:cb.querySelector('.code-lang')?.textContent,
    langX:Math.round(cb.querySelector('.code-lang')?.getBoundingClientRect().x||0),
    btns:[...cb.querySelectorAll('button')].filter(vis).map(b=>({name:b.getAttribute('aria-label')||b.innerText.trim(),...box(b)})),
    pre:pre?{clientW:pre.clientWidth,scrollW:pre.scrollWidth,clientH:pre.clientHeight,scrollH:pre.scrollHeight,tab:pre.tabIndex,aria:pre.getAttribute('aria-label'),
     codeClientW:cb.querySelector('code')?.clientWidth,codeScrollW:cb.querySelector('code')?.scrollWidth,
     ws:getComputedStyle(cb.querySelector('code')).whiteSpace,ow:getComputedStyle(cb.querySelector('code')).overflowWrap,
     wb:getComputedStyle(cb.querySelector('code')).wordBreak,wrapped:cb.classList.contains('code-wrapped')}:null}}),
  active:document.activeElement?.id||document.activeElement?.className?.toString().slice(0,40)||document.activeElement?.tagName,
  draft:q('#messageInput')?.value}}"""

DESKTOP_SMALL_OK = {"mainTab", "tabAdd", "messageInput", "modelSelectorBtn",
                    "attachBtn", "sourcesBtn", "pill-control",
                    "composerMoreBtn", "micBtn", "sendBtn", "tokenCounter",
                    "chatToolsBtn", "msg-phase-status done", "copy-code-btn",
                    "copy-code-btn run-code-btn", "copy-code-btn code-more-btn",
                    "continue-reply-btn", "msg-action-btn copy-msg-btn",
                    "msg-action-btn regenerate-btn",
                    "msg-action-btn speak-msg-btn",
                    "msg-action-btn msg-more-btn",
                    "msg-action-btn chat-suggestion-btn"}

LONG_CODE = ("Here is the code, with a very long line:\n\n```python\n"
             + "\n".join(f"def step_{i}(value): return value + {i}  # {'x' * 160}"
                         for i in range(30))
             + "\n```\n\nThat is the start of the answer.")

def sse(text, truncated=False):
    frames = [{"type": "message_start"}, {"type": "text_start"},
              {"type": "text_delta", "content": text}, {"type": "text_end"},
              {"type": "message_end",
               "finish_reason": "length" if truncated else "stop"}]
    out = "".join("event: response_event\ndata: " + json.dumps(
        {**e, "sequence": i, "message_id": "0000000000aa"}) + "\n\n"
        for i, e in enumerate(frames))
    gen = {"truncated": True, "max_tokens": 512} if truncated else {}
    return out + "event: generation_details\ndata: " + json.dumps(gen) \
        + "\n\ndata: [DONE]\n\n"

def wait_text(p, text, timeout=25000):
    p.wait_for_function(
        "t => document.querySelector('#messages')?.innerText.includes(t)",
        arg=text, timeout=timeout)

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b98probe", "password": "Probe-Test-Password-123"})
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in [(1280, 900), (390, 844)]:
            mobile = w < 500
            ctx = browser.new_context(
                viewport={"width": w, "height": h}, has_touch=mobile,
                is_mobile=mobile, service_workers="block")
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
            p = ctx.new_page(); p.set_default_timeout(25000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            state = {"intercept": False, "n": 0}
            def route(r, _req=None, state=state):
                u = r.request.url
                if "follow-up-suggestions" in u:
                    r.fulfill(status=200, content_type="application/json",
                              body=json.dumps({"suggestions": [
                                  "Explain step 3 in plain words",
                                  "Show a shorter version of this code",
                                  "Tell me more",
                                  "Explain step 3 in plain words"]}))
                elif state["intercept"] and "/chat/stream" in u \
                        and r.request.method == "POST":
                    state["n"] += 1
                    body = sse(LONG_CODE, truncated=True) if state["n"] == 1 \
                        else sse("Continued part. " + "More detail here. " * 10)
                    r.fulfill(status=200, content_type="text/event-stream", body=body)
                else:
                    r.continue_()
            p.route("**/api/**", route)
            base.login_ui(p, furl, "p51b98probe"); p.wait_for_timeout(1500)

            m = p.evaluate(MEASURE)
            rows = {c["y"] for c in m["ctrls"]}
            check(f"{w} empty: 4 clean suggestions, composer one row, mic beside Send once each, overflow0 named",
                  len(m["suggestions"]) == 4
                  and len({s["w"] for s in m["suggestions"]}) <= 2
                  and all(s["h"] >= 44 for s in m["suggestions"])
                  and len(rows) == 1 and m["micN"] == 1 and m["sendN"] == 1
                  and m["mic"]["y"] == m["send"]["y"]
                  and m["mic"]["right"] <= m["send"]["x"]
                  and m["send"]["bottom"] <= h
                  and m["overflow"] == 0 and not m["noname"]
                  and (not m["small"] if mobile else
                       all(x[0] in DESKTOP_SMALL_OK for x in m["small"])),
                  f"sugg={[(s['w'], s['h']) for s in m['suggestions']]} rows={rows} small={m['small']}")

            # Normal reply (real mock): bubble/transparent/Speak/Thinking/chips.
            p.locator("#messageInput").fill(
                "Please explain how a snake game works, step by step, in plain words for a beginner")
            p.locator("#sendBtn").click()
            wait_text(p, "Smoke test reply"); p.wait_for_timeout(2500)
            m = p.evaluate(MEASURE); a = m["asst"]; b = m["bubbles"][-1]; um = m["userMsgs"][-1]
            check(f"{w} reply: single fit bubble right-aligned, assistant transparent, Speak once, Thinking collapsed real",
                  b["right"] == um["right"] and b["w"] <= um["w"]
                  and (b["w"] < um["w"] if not mobile else True)
                  and a["box"]["bg"] == "rgba(0, 0, 0, 0)"
                  and a["resp"]["bg"] == "rgba(0, 0, 0, 0)"
                  and a["box"]["shadow"] == "none" and len(a["speak"]) == 1
                  and a["thinking"].startswith("Thought for") and a["open"] is False
                  and m["overflow"] == 0 and not m["noname"],
                  f"bubble={b} asstBg={a['box']['bg']} think={a['thinking'][:60]}")
            check(f"{w} follow-up chips clean: generic/dupe dropped, labelled, named, touch height",
                  m["followLabel"] == "You could ask:"
                  and [f["text"] for f in m["followups"]] ==
                      ["Explain step 3 in plain words",
                       "Show a shorter version of this code"]
                  and all(f["aria"].startswith("Ask: ") for f in m["followups"])
                  and all(f["h"] >= (44 if mobile else 32) for f in m["followups"]),
                  f"{m['followLabel']} {[(f['text'], f['h']) for f in m['followups']]}")
            p.locator(".msg.assistant .msg-thinking summary").last.scroll_into_view_if_needed()
            p.locator(".msg.assistant .msg-thinking summary").last.click()
            p.wait_for_timeout(600); m = p.evaluate(MEASURE); a = m["asst"]
            check(f"{w} Thinking expand shows real steps, no invented reasoning",
                  a["open"] is True and len(a["steps"]) >= 2
                  and any("Connecting" in s for s in a["steps"])
                  and all("undefined" not in s for s in a["steps"]),
                  f"steps={a['steps']}")
            p.locator(".msg.assistant .msg-thinking summary").last.click()
            p.wait_for_timeout(400)

            # Code echo (unclosed fence): incomplete notice + suggestion.
            p.locator("#messageInput").fill(
                "Show code:\n```python\ndef snake(x):\n    return x + 1\n```")
            p.locator("#sendBtn").click()
            wait_text(p, "This code looks incomplete"); p.wait_for_timeout(1200)
            m = p.evaluate(MEASURE); a = m["asst"]
            check(f"{w} incomplete code: plain notice, Continue + Code-Agent suggestion heights, no chips",
                  "Continue reply" in a["codeInc"] and len(a["cont"]) == 1
                  and a["cont"][0]["h"] >= (44 if mobile else 36)
                  and len(a["suggBtn"]) == 1
                  and a["suggBtn"][0]["h"] >= (44 if mobile else 32)
                  and not m["followups"] and m["overflow"] == 0,
                  f"cont={a['cont']} sugg={a['suggBtn']}")

            # Length-limit reply with long closed code (intercepted stream).
            state["intercept"] = True
            p.locator("#messageInput").fill("Write the long code please")
            p.locator("#sendBtn").click()
            wait_text(p, "Stopped at the length limit"); p.wait_for_timeout(1500)
            m = p.evaluate(MEASURE); a = m["asst"]; c = m["code"][-1]
            check(f"{w} length limit: plain notice + Continue, no chips, overflow0 named",
                  "Stopped at the length limit" in a["trunc"]
                  and len(a["cont"]) == 1
                  and a["cont"][0]["h"] >= (44 if mobile else 36)
                  and not m["followups"] and m["overflow"] == 0 and not m["noname"]
                  and (not m["small"] if mobile else
                       all(x[0] in DESKTOP_SMALL_OK for x in m["small"])),
                  f"trunc={a['trunc'][:100]} cont={a['cont']} small={m['small']}")
            check(f"{w} code block: language left, Copy/Run/More named, long lines scroll inside block",
                  c["lang"] == "python" and c["langX"] <= c["box"]["x"] + 16
                  and [x["name"] for x in c["btns"]] ==
                      ["Copy code", "Run", "More code actions"]
                  and all(x["h"] >= (44 if mobile else 32) for x in c["btns"])
                  and c["pre"]["scrollW"] > c["pre"]["clientW"]
                  and c["pre"]["scrollH"] > c["pre"]["clientH"]
                  and c["pre"]["tab"] == 0 and c["pre"]["aria"]
                  and c["box"]["right"] <= w,
                  f"lang={c['lang']} btns={[(x['name'], x['h']) for x in c['btns']]} pre={c['pre']}")
            # Code More menu: named items, Escape returns focus.
            more = p.locator(".code-more-btn").last
            more.scroll_into_view_if_needed(); more.click(); p.wait_for_timeout(600)
            m = p.evaluate(MEASURE); c = m["code"][-1]
            names = [x["name"] for x in c["btns"]]
            check(f"{w} code More menu: Wrap/Line numbers/Expand/Download named, heights, overflow0",
                  all(n in names for n in
                      ["Wrap", "Line numbers", "Expand code", "Download code"])
                  and all(x["h"] >= (44 if mobile else 32) for x in c["btns"])
                  and m["overflow"] == 0 and not m["noname"],
                  f"{[(x['name'], x['h']) for x in c['btns']]}")
            # Wrap toggle: long lines wrap inside the block, then back.
            p.locator(".code-more-menu button", has_text="Wrap").last.click()
            p.wait_for_timeout(500); m = p.evaluate(MEASURE); c = m["code"][-1]
            wrapped_ok = c["pre"]["wrapped"] and c["pre"]["scrollW"] <= c["pre"]["clientW"] + 1
            p.locator(".code-more-menu button", has_text="Wrap").last.click()
            p.wait_for_timeout(500); m = p.evaluate(MEASURE); c = m["code"][-1]
            check(f"{w} code Wrap toggles wrap/scroll inside block, page overflow0",
                  wrapped_ok and not c["pre"]["wrapped"]
                  and c["pre"]["scrollW"] > c["pre"]["clientW"]
                  and m["overflow"] == 0,
                  f"wrapped_ok={wrapped_ok} pre={c['pre']}")
            p.keyboard.press("Escape"); p.wait_for_timeout(400)
            m = p.evaluate(MEASURE)
            check(f"{w} code More Escape: menu closed, focus back on More",
                  "Wrap" not in [x["name"] for x in m["code"][-1]["btns"]]
                  and "code-more-btn" in m["active"], f"active={m['active']}")

            # Continue: keyboard on desktop (focus must land in composer),
            # tap on mobile.
            cont = p.locator(".continue-reply-btn").last
            cont.scroll_into_view_if_needed()
            if mobile:
                cont.click()
            else:
                cont.focus(); p.keyboard.press("Enter")
            wait_text(p, "Continued part"); p.wait_for_timeout(2000)
            m = p.evaluate(MEASURE); a = m["asst"]
            check(f"{w} Continue grows reply, notice gone, focus not lost to body (desktop)",
                  not a["trunc"] and not a["cont"]
                  and (mobile or m["active"] == "messageInput")
                  and m["overflow"] == 0,
                  f"active={m['active']} trunc={a['trunc'][:60]}")
            if not mobile:
                regen = p.locator(".regenerate-btn").last
                regen.scroll_into_view_if_needed(); regen.focus()
                p.keyboard.press("Enter"); p.wait_for_timeout(3000)
                m = p.evaluate(MEASURE)
                check("1280 Regenerate keyboard: focus lands in composer, not body",
                      m["active"] == "messageInput", f"active={m['active']}")
                # Tab from composer: focus always visible.
                p.locator("#messageInput").focus()
                seen, ok = [], True
                for _ in range(7):
                    p.keyboard.press("Tab"); p.wait_for_timeout(70)
                    f = p.evaluate("""()=>{const e=document.activeElement,cs=getComputedStyle(e);
                      return [e.id||e.className.toString().slice(0,24),
                        cs.outlineStyle!=='none'||cs.boxShadow!=='none']}""")
                    seen.append(f); ok = ok and f[1] and f[0] != "BODY"
                check("1280 Tab from composer: 7 stops, focus always visible", ok, str(seen))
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
