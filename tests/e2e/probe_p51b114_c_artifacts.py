"""P51B114-C probe: artifacts right (side) panel.

Audit at base 31bcd7742 (1280x900 + 390x844, real backend + Chromium):
clean at base — open beside chat focuses the panel, divider keyboard
Arrows/Home/End/Enter + drag clamp 30-70%, Escape/Close split return
focus to the Chat tab from inside the panel, strip truth (both panes
aria-selected, beside tab labelled), deleted artifact plain toast,
overflow 0, no page errors.
Measured defects at base, fixed here:
- Close split floated over the panel's Delete button (798px2 overlap
  at 30% share).
- Escape while typing (composer or document editor) closed the panel.
- Escape on the divider dropped focus to <body>.
- pointercancel left the divider drag live: hovering afterwards
  resized the panel to 70% with no button pressed.
- Phone sheet: Tab walked into the chat hidden under the sheet.
- aria-multiselectable (invalid on a tablist); divider had no % text.

Run: TMPDIR=/tmp/s114c CB_SHOTS=/tmp/s114c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b114_c_artifacts.py
"""
from __future__ import annotations
import gzip, json, re, sys, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix8_uiux as base
from playwright.sync_api import sync_playwright

CHECKS = []
def check(name, ok, detail=""):
    CHECKS.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}", flush=True)

M = r"""()=>{const q=s=>document.querySelector(s),qa=s=>[...document.querySelectorAll(s)];
 const vis=e=>{try{const r=e.getBoundingClientRect();
   return e.checkVisibility({checkVisibilityCSS:true,checkOpacity:true})
     &&r.width>0&&r.height>0}catch(_){return false}};
 const box=e=>{if(!e||!vis(e))return null;const r=e.getBoundingClientRect();
   return [Math.round(r.x),Math.round(r.y),Math.round(r.width),
     Math.round(r.height),Math.round(r.bottom),Math.round(r.right)]};
 const ws=q('#workspaceViews'),close=q('#toolViewSplitClose'),div=q('#panelDivider');
 const overlap=close&&vis(close)?qa('#toolView button,#toolView input,#toolView select,#chatView button')
   .filter(e=>e!==close&&vis(e)).reduce((n,e)=>{const a=close.getBoundingClientRect(),
     b=e.getBoundingClientRect();
     return n+Math.max(0,Math.min(a.right,b.right)-Math.max(a.left,b.left))
       *Math.max(0,Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top))},0):0;
 return {ov:document.documentElement.scrollWidth-innerWidth,
  active:document.activeElement?.id||document.activeElement?.tagName,
  open:ws?.hasAttribute('data-panel-open'),share:ws?.style.getPropertyValue('--panel-share'),
  tool:box(q('#toolView')),chat:box(q('#chatView')),close:box(close),
  closeTitle:close?.title,overlap:Math.round(overlap),
  divVal:div?.getAttribute('aria-valuenow'),divText:div?.getAttribute('aria-valuetext'),
  divBox:box(div),chatInert:q('#chatView')?.inert,toolInert:q('#toolView')?.inert,
  multi:q('#tabStrip')?.getAttribute('aria-multiselectable'),
  tabs:qa('#tabStrip [role=tab]').map(e=>({id:e.id,sel:e.getAttribute('aria-selected'),
    label:e.getAttribute('aria-label'),beside:e.hasAttribute('data-beside')})),
  toast:q('#toastContainer')?.innerText||'',
  toolTxt:(q('#toolView')?.innerText||'').replace(/\s+/g,' ').slice(0,500)}}"""

OPEN = """async(id)=>{const m=await import('/js/features/tabs/tabs.js');
  return m.openArtifactBesideChat(id)}"""

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b114probe", "password": "Probe-Test-Password-123"})
    _, tok = base.api(burl, "/api/auth/login",
                      {"username": "p51b114probe", "password": "Probe-Test-Password-123"})
    token = tok.get("access_token") or tok.get("token")
    _, art = base.api(burl, "/api/artifacts",
                      {"title": "Panel audit note", "type": "doc",
                       "content": "# Hello panel\n\nSome words. " + "Long line. " * 30}, token)
    aid = art["id"]
    _, art2 = base.api(burl, "/api/artifacts",
                       {"title": "Doomed note", "type": "doc", "content": "bye"}, token)
    req = urllib.request.Request(burl + f"/api/artifacts/{art2['id']}", method="DELETE",
                                 headers={"Authorization": f"Bearer {token}"})
    urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=30)
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in [(1280, 900), (390, 844)]:
            mobile = w < 500
            ctx = browser.new_context(viewport={"width": w, "height": h},
                                      has_touch=mobile, is_mobile=mobile,
                                      service_workers="block")
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
            p = ctx.new_page(); p.set_default_timeout(20000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            base.login_ui(p, furl, "p51b114probe"); p.wait_for_timeout(1800)
            m = p.evaluate(M)
            check(f"{w} closed: no panel, overflow0", not m["open"] and m["ov"] == 0,
                  f"tabs={m['tabs']}")
            p.evaluate(OPEN, aid); p.wait_for_timeout(2500)
            m = p.evaluate(M)
            beside = [t for t in m["tabs"] if t["beside"]]
            check(f"{w} open beside: focus panel, tab truth, Close plain title, no overlap, overflow0",
                  m["open"] and m["active"].startswith("tabbody-")
                  and len(beside) == 1 and beside[0]["sel"] == "true"
                  and "shown beside" in (beside[0]["label"] or "")
                  and m["multi"] is None and "side panel" in (m["closeTitle"] or "")
                  and m["close"][5] <= w and m["overlap"] == 0 and m["ov"] == 0
                  and "Hello panel" in m["toolTxt"],
                  f"active={m['active']} close={m['close']} overlap={m['overlap']} tabs={m['tabs']}")
            if mobile:
                check(f"{w} sheet overlay: 92vw-ish, chat inert under it, Close 44px",
                      m["tool"][2] >= 340 and m["tool"][5] == w and m["chatInert"] is True
                      and m["close"][3] >= 44,
                      f"tool={m['tool']} inert={m['chatInert']} close={m['close']}")
                seq = []
                for _ in range(30):
                    p.keyboard.press("Tab"); p.wait_for_timeout(90)
                    seq.append(p.evaluate(
                        "()=>!!document.activeElement?.closest('#chatView')"))
                check(f"{w} Tab never enters chat under sheet", not any(seq),
                      f"chatHits={sum(seq)}")
                p.keyboard.press("Escape"); p.wait_for_timeout(500)
                m = p.evaluate(M)
                check(f"{w} Escape closes sheet, inert cleared",
                      not m["open"] and m["chatInert"] is False and m["ov"] == 0,
                      f"active={m['active']}")
                p.evaluate(OPEN, aid); p.wait_for_timeout(1500)
                p.locator("#toolViewSplitClose").click(); p.wait_for_timeout(500)
                m = p.evaluate(M)
                check(f"{w} Close split tap: closed, focus Chat tab",
                      not m["open"] and m["active"] == "mainTab", f"active={m['active']}")
            else:
                p.locator("#panelDivider").focus()
                seen = {}
                for key in ["ArrowLeft", "Home", "End", "Enter"]:
                    p.keyboard.press(key); p.wait_for_timeout(250)
                    seen[key] = p.evaluate(M)
                check(f"{w} divider keys 52/30/70/50 with % text",
                      [seen[k]["divVal"] for k in seen] == ["52", "30", "70", "50"]
                      and seen["End"]["divText"] == "70%",
                      f"{ {k: v['divVal'] for k, v in seen.items()} }")
                p.keyboard.press("Home"); p.wait_for_timeout(400)
                m = p.evaluate(M)
                check(f"{w} narrow 30%: Close overlaps nothing, overflow0",
                      m["overlap"] == 0 and m["ov"] == 0, f"overlap={m['overlap']}")
                d = p.locator("#panelDivider").bounding_box()
                p.mouse.move(d["x"] + 6, d["y"] + 300); p.mouse.down()
                p.mouse.move(60, d["y"] + 300, steps=8); p.mouse.up()
                p.wait_for_timeout(400); m = p.evaluate(M)
                check(f"{w} drag clamps at 70%", m["divVal"] == "70", f"share={m['share']}")
                d = p.locator("#panelDivider").bounding_box()
                p.mouse.move(d["x"] + 6, d["y"] + 300); p.mouse.down()
                p.mouse.move(d["x"] - 40, d["y"] + 300, steps=4)
                p.evaluate("()=>document.querySelector('#panelDivider')"
                           ".dispatchEvent(new PointerEvent('pointercancel',{bubbles:true}))")
                before = p.evaluate(M)["divVal"]
                p.mouse.move(300, d["y"] + 300, steps=5); p.mouse.up()
                p.wait_for_timeout(400); m = p.evaluate(M)
                check(f"{w} pointercancel ends drag: hover does not resize",
                      m["divVal"] == before, f"before={before} after={m['divVal']}")
                p.locator("#panelDivider").focus()
                p.keyboard.press("Escape"); p.wait_for_timeout(500)
                m = p.evaluate(M)
                check(f"{w} Escape on divider: closed, focus Chat tab (not body)",
                      not m["open"] and m["active"] == "mainTab", f"active={m['active']}")
                # Escape while typing must not close the panel.
                p.evaluate(OPEN, aid); p.wait_for_timeout(1500)
                p.locator("#messageInput").click()
                p.locator("#messageInput").fill("draft words")
                p.keyboard.press("Escape"); p.wait_for_timeout(400)
                m = p.evaluate(M)
                check(f"{w} Escape in composer: panel stays, draft kept",
                      m["open"] and p.evaluate(
                          "()=>document.querySelector('#messageInput').value") == "draft words",
                      f"open={m['open']}")
                p.locator("#ceContent").click()
                p.keyboard.press("Escape"); p.wait_for_timeout(400)
                m = p.evaluate(M)
                check(f"{w} Escape in document editor: panel stays", m["open"],
                      f"active={m['active']}")
                p.locator("#toolViewSplitClose").focus()
                p.keyboard.press("Enter"); p.wait_for_timeout(500)
                m = p.evaluate(M)
                check(f"{w} Close split Enter: closed, focus Chat tab",
                      not m["open"] and m["active"] == "mainTab", f"active={m['active']}")
                # Swap panes via strip: chat becomes the panel.
                p.evaluate(OPEN, aid); p.wait_for_timeout(1500)
                tid = [t["id"] for t in p.evaluate(M)["tabs"] if t["beside"]][0]
                p.locator(f'[id="{tid}"]').click(); p.wait_for_timeout(800)
                m = p.evaluate(M)
                check(f"{w} strip click swaps panes, Close overlaps nothing, overflow0",
                      m["open"] and m["chat"][0] > m["tool"][0]
                      and m["overlap"] == 0 and m["ov"] == 0,
                      f"tool={m['tool']} chat={m['chat']} overlap={m['overlap']}")
                p.keyboard.press("Escape"); p.wait_for_timeout(500)
                m = p.evaluate(M)
                check(f"{w} Escape after swap: closed, focus stays Documents tab",
                      not m["open"] and m["active"] == tid, f"active={m['active']}")
            # Deleted artifact: plain error, panel offers templates/New.
            p.evaluate(OPEN, art2["id"]); p.wait_for_timeout(2500)
            m = p.evaluate(M)
            check(f"{w} deleted artifact: plain toast, usable panel, overflow0",
                  m["open"] and "Could not open document" in m["toast"]
                  and "New blank" in m["toolTxt"] and m["ov"] == 0,
                  f"toast={m['toast']!r}")
            p.keyboard.press("Escape"); p.wait_for_timeout(400)
            r = p.evaluate(OPEN, "nope"); p.wait_for_timeout(400)
            m = p.evaluate(M)
            check(f"{w} invalid id: refused, no panel", r is None and not m["open"])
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
