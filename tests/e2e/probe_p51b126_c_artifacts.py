"""P51B126-C probe: artifacts panel resize/close focus + code
Copy/Run/Analyze plain words (perfect existing, no redesign).

Audit at base 5ae14d9fd (1280x900 + 390x844, real backend +
Chromium, push-controlled SSE stream): Analyze slash words/pick,
Copy exact, Run error plain + focus back, double-click Run once,
panel open/tab truth, second artifact, close keeping composer
focus+draft, and the code toolbar at 70% panel / on phone were
clean. Measured defects, fixed here:
- pointercancel mid-drag jumped the panel 57% -> 70% and saved
  it (a cancelled drag carries no usable position).
- Shrinking past the wide breakpoint with the divider focused
  dropped focus to <body> and Tab stayed there.
- Divider PageUp/PageDown did nothing.
- Copy failed named no next step; a silent Run said "(no output)".
Run: TMPDIR=/tmp/s126c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b126_c_artifacts.py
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
window.__streamCtl=null;window.__copied=null;window.__copyFail=false;
Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async t=>{
  if(window.__copyFail) throw new Error('denied'); window.__copied=t;}}});
const _exec=document.execCommand.bind(document);
document.execCommand=(c,...a)=>window.__copyFail&&c==='copy'?false:_exec(c,...a);
const _fetch=window.fetch.bind(window);
window.fetch=(url,opts={})=>{
 if(String(url).includes('/chat/stream')){
  let ctl;const stream=new ReadableStream({start(c){ctl=c;}});
  const enc=new TextEncoder();
  window.__streamCtl={push:t=>ctl.enqueue(enc.encode(t)),
    end:()=>{try{ctl.close();}catch(e){}window.__streamCtl=null;}};
  return Promise.resolve(new Response(stream,
    {status:200,headers:{'Content-Type':'text/event-stream'}}));
 }
 return _fetch(url,opts);};"""

REPLY = """Three blocks:

```python
print("before")
raise ValueError("bad number 42")
```

```python
x = 1 + 1
```

```javascript
console.log("hi from js")
```
"""
SEQ = [0]
def frames(text):
    out = "event: chat_id\ndata: abcdef012345\n\n"
    for e in [{"type": "message_start"}, {"type": "text_start"},
              {"type": "text_delta", "content": text}, {"type": "text_end"},
              {"type": "message_end", "finish_reason": "stop"}]:
        SEQ[0] += 1
        out += "event: response_event\ndata: " + json.dumps(
            {**e, "sequence": SEQ[0], "message_id": "0000000000ee"}) + "\n\n"
    return out + "event: generation_details\ndata: {}\n\ndata: [DONE]\n\n"

M = r"""()=>{const q=s=>document.querySelector(s),qa=s=>[...document.querySelectorAll(s)];
 const vis=e=>{try{return e.checkVisibility({checkVisibilityCSS:true,checkOpacity:true})}catch(_){return false}};
 const box=e=>{if(!e||!vis(e))return null;const r=e.getBoundingClientRect();
  return [Math.round(r.x),Math.round(r.y),Math.round(r.width),Math.round(r.height),Math.round(r.right)]};
 const ws=q('#workspaceViews');
 return {ov:document.documentElement.scrollWidth-innerWidth,
  active:document.activeElement?.id||document.activeElement?.className||'BODY',
  open:ws?.hasAttribute('data-panel-open'),
  divVal:q('#panelDivider')?.getAttribute('aria-valuenow'),divBox:box(q('#panelDivider')),
  chatInert:q('#chatView')?.inert,tool:box(q('#toolView')),chat:box(q('#chatView')),
  close:box(q('#toolViewSplitClose')),mode:q('#modeBtn')?.dataset.mode,
  val:q('#messageInput')?.value,copied:window.__copied,
  slash:qa('[class*=slash] button').filter(vis).map(e=>e.innerText.replace(/\s+/g,' ')),
  tabs:qa('#tabStrip [role=tab]').map(e=>[e.id,e.getAttribute('aria-selected'),e.hasAttribute('data-beside')]),
  blocks:qa('.msg.assistant .code-block').filter(vis).map(b=>({
    lang:b.querySelector('.code-lang')?.textContent,box:box(b),
    btns:[...b.querySelectorAll('.code-block-controls > button')].filter(vis)
      .map(e=>[e.innerText.trim(),e.getAttribute('aria-label'),e.title,box(e)]),
    out:(()=>{const o=b.querySelector('.code-run-output');
      return o&&vis(o)?o.innerText.slice(0,300):null})()}))}}"""

OPEN = """async(id)=>{const m=await import('/js/features/tabs/tabs.js');
  return m.openArtifactBesideChat(id)}"""
COPY = ".code-block-controls > .copy-code-btn:not(.run-code-btn)"

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b126probe", "password": "Probe-Test-Password-123"})
    _, tok = base.api(burl, "/api/auth/login",
                      {"username": "p51b126probe", "password": "Probe-Test-Password-123"})
    token = tok.get("access_token") or tok.get("token")
    _, a1 = base.api(burl, "/api/artifacts",
                     {"title": "Panel note one", "type": "doc",
                      "content": "# One\n\n" + "Words here. " * 40}, token)
    _, a2 = base.api(burl, "/api/artifacts",
                     {"title": "Panel note two", "type": "doc",
                      "content": "# Two\n\nSecond."}, token)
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
            runs = {"n": 0}
            def route(r, _req=None, runs=runs):
                if "follow-up-suggestions" in r.request.url:
                    r.fulfill(status=200, content_type="application/json",
                              body='{"suggestions":[]}')
                else:
                    if "/chat/code-run" in r.request.url:
                        runs["n"] += 1
                    r.continue_()
            p.route("**/api/**", route)
            base.login_ui(p, furl, "p51b126probe"); p.wait_for_timeout(1600)

            # Analyze: slash words plain, pick lands mode + focus.
            p.locator("#messageInput").fill("/analyze"); p.wait_for_timeout(700)
            m = p.evaluate(M)
            check(f"{w} analyze slash: plain words, no jargon",
                  any("Look closely at the facts" in s for s in m["slash"])
                  and not any(x in " ".join(m["slash"]) for x in
                              ("evidence", "assumptions", "uncertainty"))
                  and m["ov"] == 0, str(m["slash"])[:140])
            p.keyboard.press("Enter"); p.wait_for_timeout(500); m = p.evaluate(M)
            check(f"{w} analyze picked: mode set, focus composer",
                  m["mode"] == "analyze" and m["active"] == "messageInput",
                  f"mode={m['mode']} active={m['active']}")

            p.locator("#messageInput").fill("show code blocks")
            p.locator("#sendBtn").click(); p.wait_for_timeout(500)
            p.wait_for_function("()=>window.__streamCtl!==null", timeout=15000)
            p.evaluate("t=>{window.__streamCtl.push(t);window.__streamCtl.end();}",
                       frames(REPLY))
            p.wait_for_timeout(1800); m = p.evaluate(M)
            check(f"{w} code blocks: Copy+Run python, Copy-only js, targets, overflow0",
                  [b["lang"] for b in m["blocks"]] == ["python", "python", "javascript"]
                  and [b[0] for b in m["blocks"][0]["btns"]] == ["Copy", "Run"]
                  and [b[0] for b in m["blocks"][2]["btns"]] == ["Copy"]
                  and all(b[3][3] >= floor for blk in m["blocks"] for b in blk["btns"])
                  and all(b[3][4] <= w for blk in m["blocks"] for b in blk["btns"])
                  and m["ov"] == 0, str([b["btns"] for b in m["blocks"]])[:200])

            # Copy exact, then Copy failed names the next step.
            p.locator(COPY).nth(2).scroll_into_view_if_needed()
            p.locator(COPY).nth(2).click(); p.wait_for_timeout(500); m = p.evaluate(M)
            check(f"{w} copy exact js block, Copied word",
                  (m["copied"] or "").strip() == 'console.log("hi from js")'
                  and m["blocks"][2]["btns"][0][0] == "Copied", str(m["copied"]))
            p.evaluate("window.__copyFail=true")
            p.locator(COPY).first.scroll_into_view_if_needed()
            p.locator(COPY).first.click(); p.wait_for_timeout(500); m = p.evaluate(M)
            btn = m["blocks"][0]["btns"][0]
            check(f"{w} copy failed: plain next step in name+title, focus kept, inside screen",
                  btn[0] == "Copy failed" and "select the code" in (btn[1] or "")
                  and "copy it manually" in (btn[2] or "")
                  and "copy-code-btn" in str(m["active"]) and btn[3][4] <= w
                  and m["ov"] == 0, str(btn))
            p.evaluate("window.__copyFail=false"); p.wait_for_timeout(1800)
            m = p.evaluate(M)
            check(f"{w} copy label+title restore after failure",
                  m["blocks"][0]["btns"][0][:3] == ["Copy", "Copy code", "Copy code"],
                  str(m["blocks"][0]["btns"][0]))

            # Run error plain + focus back; silent Run plain, once.
            p.locator(".run-code-btn").first.focus(); p.keyboard.press("Enter")
            p.wait_for_timeout(2500); m = p.evaluate(M)
            check(f"{w} run error: plain words + next step, focus back on Run",
                  m["blocks"][0]["out"] and "before" in m["blocks"][0]["out"]
                  and "The code stopped because" in m["blocks"][0]["out"]
                  and "Traceback" not in m["blocks"][0]["out"]
                  and "run-code-btn" in str(m["active"]) and runs["n"] == 1,
                  str(m["blocks"][0]["out"])[:180])
            p.locator(".run-code-btn").nth(1).scroll_into_view_if_needed()
            p.locator(".run-code-btn").nth(1).dblclick()
            p.wait_for_timeout(2500); m = p.evaluate(M)
            check(f"{w} silent run: plain sentence, double-click ran once",
                  m["blocks"][1]["out"] == "It ran, but printed nothing."
                  and runs["n"] == 2, f"out={m['blocks'][1]['out']!r} runs={runs['n']}")

            # Panel open beside chat.
            p.evaluate(OPEN, a1["id"]); p.wait_for_timeout(2200); m = p.evaluate(M)
            beside = [t for t in m["tabs"] if t[2]]
            check(f"{w} panel open: focus panel, tab truth, Close inside, overflow0",
                  m["open"] and str(m["active"]).startswith("tabbody-")
                  and len(beside) == 1 and beside[0][1] == "true"
                  and m["close"][4] <= w and m["ov"] == 0,
                  f"active={m['active']} tabs={m['tabs']}")

            if not mob:
                p.locator("#panelDivider").focus()
                seen = {}
                for key in ["Shift+ArrowLeft", "PageDown", "PageUp"]:
                    p.keyboard.press(key); p.wait_for_timeout(300)
                    seen[key] = p.evaluate(M)["divVal"]
                check(f"{w} divider Shift+Arrow/Page keys resize 60/50/60",
                      list(seen.values()) == ["60", "50", "60"], str(seen))
                p.locator("#panelDivider").dblclick(); p.wait_for_timeout(400)
                check(f"{w} divider double-click resets 50",
                      p.evaluate(M)["divVal"] == "50")
                p.locator("#panelDivider").focus()
                p.keyboard.press("Shift+ArrowLeft"); p.wait_for_timeout(400)
                d = p.locator("#panelDivider").bounding_box()
                p.mouse.move(d["x"] + 6, d["y"] + 300); p.mouse.down()
                p.mouse.move(d["x"] - 60, d["y"] + 300, steps=5)
                p.wait_for_timeout(300)
                mid = p.evaluate(M)["divVal"]
                p.evaluate("()=>document.querySelector('#panelDivider')"
                           ".dispatchEvent(new PointerEvent('pointercancel',"
                           "{bubbles:true,clientX:0,clientY:0}))")
                p.wait_for_timeout(400); m = p.evaluate(M)
                saved = p.evaluate("""async()=>{const s=await import(
                  '/js/shared/settings_store.js');return s.getSetting('panelWidth')}""")
                p.mouse.move(300, d["y"] + 300, steps=5); p.mouse.up()
                p.wait_for_timeout(400)
                check(f"{w} pointercancel reverts to drag-start 60, saved 60, hover inert",
                      mid != "60" and m["divVal"] == "60" and saved == 60
                      and p.evaluate(M)["divVal"] == "60",
                      f"mid={mid} after={m['divVal']} saved={saved}")
                # Code toolbar in the narrow chat at 70% panel.
                p.locator("#panelDivider").focus(); p.keyboard.press("End")
                p.wait_for_timeout(600); m = p.evaluate(M)
                check(f"{w} panel 70%: code Copy/Run inside narrow chat, overflow0",
                      m["divVal"] == "70" and m["blocks"]
                      and all(b[3][4] <= m["chat"][4] for blk in m["blocks"]
                              for b in blk["btns"]) and m["ov"] == 0,
                      f"chat={m['chat']} blocks={[b['box'] for b in m['blocks']]}")
                # Width survives reload (saved setting; panel itself
                # reopens by hand — workspace memory is opt-in).
                p.keyboard.press("Home")
                for _ in range(3):
                    p.keyboard.press("Shift+ArrowLeft")
                p.wait_for_timeout(1800)
                p.reload(); p.wait_for_timeout(2500)
                p.evaluate(OPEN, a1["id"]); p.wait_for_timeout(2000); m = p.evaluate(M)
                check(f"{w} resized width 60 survives reload + reopen",
                      m["open"] and m["divVal"] == "60", f"div={m['divVal']}")
                # Shrink with divider focused: focus lands in panel.
                p.locator("#panelDivider").focus()
                p.set_viewport_size({"width": 390, "height": 844})
                p.wait_for_timeout(800); m = p.evaluate(M)
                seq = []
                for _ in range(12):
                    p.keyboard.press("Tab"); p.wait_for_timeout(90)
                    seq.append(p.evaluate(
                        "()=>[document.activeElement?.id||document.activeElement?.tagName,"
                        "!!document.activeElement?.closest('#chatView')]"))
                check(f"{w} shrink to phone: focus in panel (not body), chat inert, Tab safe",
                      m["open"] and str(m["active"]).startswith("tabbody-")
                      and m["chatInert"] is True and m["divBox"] is None
                      and all(a != "BODY" and not c for a, c in seq)
                      and m["ov"] == 0, f"active={m['active']} seq={seq[:4]}")
                p.set_viewport_size({"width": 1280, "height": 900})
                p.wait_for_timeout(800); m = p.evaluate(M)
                check(f"{w} grow back: divider back, inert cleared, focus visible",
                      m["open"] and m["divBox"] is not None
                      and m["chatInert"] is False and m["active"] != "BODY"
                      and m["ov"] == 0, f"active={m['active']}")
                # Escape from beside tab; close keeping composer.
                beside = [t[0] for t in m["tabs"] if t[2]][0]
                p.locator(f'[id="{beside}"]').focus(); p.keyboard.press("Escape")
                p.wait_for_timeout(600); m = p.evaluate(M)
                check(f"{w} Escape from beside tab: closed, focus stays on tab",
                      not m["open"] and m["active"] == beside,
                      f"active={m['active']}")
                p.evaluate(OPEN, a1["id"]); p.wait_for_timeout(1800)
                p.locator("#messageInput").click()
                p.locator("#messageInput").fill("keep me")
                p.evaluate("document.querySelector('#toolViewSplitClose').click()")
                p.wait_for_timeout(600); m = p.evaluate(M)
                check(f"{w} close with focus in composer: focus+draft kept",
                      not m["open"] and m["active"] == "messageInput"
                      and m["val"] == "keep me", f"active={m['active']} val={m['val']}")
            else:
                check(f"{w} sheet: chat inert under it, Close 44px, divider hidden",
                      m["chatInert"] is True and m["close"][3] >= 44
                      and m["divBox"] is None and m["tool"][4] == w,
                      f"tool={m['tool']} close={m['close']}")
                p.keyboard.press("Escape"); p.wait_for_timeout(600); m = p.evaluate(M)
                check(f"{w} Escape closes sheet: inert cleared, focus Chat tab",
                      not m["open"] and m["chatInert"] is False
                      and m["active"] == "mainTab", f"active={m['active']}")
                p.evaluate(OPEN, a2["id"]); p.wait_for_timeout(2000); m = p.evaluate(M)
                check(f"{w} second artifact opens in sheet, focus panel",
                      m["open"] and str(m["active"]).startswith("tabbody-")
                      and m["chatInert"] is True and m["ov"] == 0,
                      f"active={m['active']} tabs={m['tabs']}")
                p.set_viewport_size({"width": 1280, "height": 900})
                p.wait_for_timeout(800); m = p.evaluate(M)
                check(f"{w} grow to desktop: divider shows, inert cleared, focus kept",
                      m["open"] and m["divBox"] is not None
                      and m["chatInert"] is False and m["active"] != "BODY"
                      and m["ov"] == 0, f"active={m['active']} div={m['divVal']}")
                p.set_viewport_size({"width": 390, "height": 844})
                p.wait_for_timeout(800); m = p.evaluate(M)
                check(f"{w} shrink back: sheet inert again, focus in panel",
                      m["open"] and m["chatInert"] is True
                      and str(m["active"]).startswith("tabbody-")
                      and m["ov"] == 0, f"active={m['active']}")
                p.locator("#toolViewSplitClose").click(); p.wait_for_timeout(600)
                m = p.evaluate(M)
                check(f"{w} Close tap: closed, focus Chat tab",
                      not m["open"] and m["active"] == "mainTab",
                      f"active={m['active']}")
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
