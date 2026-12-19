"""FIX13-UIAUTO probe: automation/workflow placement + premium audit.

Real backend + Chromium. Seeds workflows/automations/triggers/
integrations, opens canvas + forms at 1280/768/390/320 and measures
geometry (alignment, target size, overflow, canvas fold position),
typed-word survival across canvas re-renders, focus after actions,
keyboard node journey, duplicate accessible names.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix13_uiauto.py
"""
from __future__ import annotations

import functools
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from contextlib import suppress
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base  # noqa: E402
from cryptography.fernet import Fernet  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
CHECKS = []


def check(name, ok, detail=""):
    CHECKS.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}")


GEOM = r"""(sel) => {
  const root = document.querySelector(sel) || document.body;
  const vis = el => { try { const r=el.getBoundingClientRect();
    return el.checkVisibility({checkOpacity:false,checkVisibilityCSS:true}) && r.width>0 && r.height>0; }
    catch(e){ return false; } };
  const nm = el => (el.getAttribute('aria-label')||el.innerText||el.placeholder
    ||el.id||el.tagName).trim().replace(/\s+/g,' ').slice(0,40);
  const ctrls=[...root.querySelectorAll('button,input,select,textarea,summary,[tabindex="0"]')]
    .filter(vis);
  const small=ctrls.map(el=>{const r=el.getBoundingClientRect();
      return {n:nm(el),w:Math.round(r.width),h:Math.round(r.height),
        cls:(el.className||'').toString().slice(0,28)};})
    .filter(c=>c.h<36||c.w<24);
  const counts={};
  for(const el of root.querySelectorAll('button,input,select,textarea')){
    if(!vis(el)) continue;
    const n=(el.getAttribute('aria-label')||el.innerText||'').trim()
      .replace(/\s+/g,' ').toLowerCase();
    if(n.length>1) counts[n]=(counts[n]||0)+1; }
  const dup=Object.entries(counts).filter(([,c])=>c>1)
    .map(([n,c])=>n+' x'+c);
  // rows: control heights + top alignment inside each controls row
  const rows=[...root.querySelectorAll('.kn-mem-controls,.hub-actions,.wf-list-row')]
    .filter(vis).map(row=>{
      const kids=[...row.querySelectorAll(':scope > button,:scope > input,:scope > select,:scope > label')]
        .filter(vis).map(el=>{const r=el.getBoundingClientRect();
          return {n:nm(el),x:Math.round(r.x),y:Math.round(r.y),
            w:Math.round(r.width),h:Math.round(r.height)};});
      const hs=[...new Set(kids.map(k=>k.h))];
      return {cls:(row.className||'').toString().slice(0,24),
        kids:kids.length, heights:hs,
        overflow: row.scrollWidth-row.clientWidth,
        first:kids[0], last:kids[kids.length-1]};});
  const cards=[...root.querySelectorAll('.hub-card,.wf-template-card')]
    .filter(vis).map(c=>{const r=c.getBoundingClientRect();
      return {w:Math.round(r.width),h:Math.round(r.height),
        overflowX:c.scrollWidth-c.clientWidth};});
  const canvas=document.querySelector('#wfCanvasArea');
  const palette=document.querySelector('.wf-palette');
  const save=document.querySelector('#wfCanvasSaveBtn');
  const rect=el=>el?(()=>{const r=el.getBoundingClientRect();
    return {x:Math.round(r.x),y:Math.round(r.y+scrollY),
      w:Math.round(r.width),h:Math.round(r.height)};})():null;
  return {overflow:document.documentElement.scrollWidth-innerWidth,
    ctrls:ctrls.length, small:small.slice(0,10), smallN:small.length,
    dup:dup.slice(0,12), rows:rows.slice(0,14),
    cards:cards.slice(0,8),
    canvas:rect(canvas), palette:rect(palette), save:rect(save),
    vh:innerHeight, vw:innerWidth};
}"""


def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix13au", "password": "Probe-Test-Password-123"})
    _, tok = base.api(burl, "/api/auth/login",
                      {"username": "fix13au",
                       "password": "Probe-Test-Password-123"})
    token = tok.get("access_token") or tok.get("token")
    print(f"token={'yes' if token else 'NO'}")
    nodes = [
        {"id": "start", "type": "trigger", "config": {"kind": "manual"},
         "x": 20, "y": 20},
        {"id": "fetch_the_morning_calendar_events", "type": "calendar_list",
         "config": {"days_ahead": 1, "limit": 20}, "x": 260, "y": 20},
        {"id": "decide", "type": "condition",
         "config": {"left": "{{input.n}}", "op": ">", "right": "5"},
         "x": 500, "y": 20},
        {"id": "tell_me", "type": "notify",
         "config": {"channel": "inbox", "title": "Morning",
                    "message": "{{input.text}}"}, "x": 260, "y": 180},
        {"id": "wait_a_bit", "type": "wait", "config": {"seconds": 5},
         "x": 500, "y": 180},
        {"id": "note", "type": "note_create",
         "config": {"title": "t", "body": "b"}, "x": 20, "y": 180},
    ]
    edges = [{"from": "start", "to": "fetch_the_morning_calendar_events"},
             {"from": "fetch_the_morning_calendar_events", "to": "decide"},
             {"from": "decide", "to": "tell_me"},
             {"from": "decide", "to": "wait_a_bit"},
             {"from": "tell_me", "to": "note"}]
    for i in range(3):
        st, body = base.api(burl, "/api/workflows", {
            "name": f"Morning flow {i} with a fairly long name",
            "definition": {"nodes": nodes, "edges": edges},
            "trigger": "manual", "enabled": False}, token)
        print(f"seed workflow {i}: {st} {str(body)[:120]}")
    for name, action, cfg in [
            ("Morning briefing", "briefing", {"include": ["calendar"]}),
            ("Agent research", "agent", {"task": "Research things"})]:
        st, body = base.api(burl, "/api/automations", {
            "name": name, "trigger": "daily@09:00", "action": action,
            "config": cfg, "enabled": True}, token)
        print(f"seed automation {name}: {st} {str(body)[:120]}")
    st, body = base.api(burl, "/api/run-triggers", {
        "name": "Weekday trigger", "kind": "cron",
        "cron_expr": "0 9 * * 1-5", "target_kind": "agent_task",
        "config": {"task": "Do the thing"}, "enabled": False}, token)
    print(f"seed trigger: {st} {str(body)[:120]}")
    st, body = base.api(burl, "/api/automation-integrations", {
        "type": "webhook_out", "name": "Results webhook",
        "target": "https://example.com/a/very/long/results/endpoint/path",
        "enabled": True}, token)
    print(f"seed integration: {st} {str(body)[:120]}")

    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])

        def new_ctx(w, h, touch=False):
            ctx = browser.new_context(
                viewport={"width": w, "height": h}, has_touch=touch,
                is_mobile=touch, service_workers="block")
            ctx.add_init_script(
                "localStorage.setItem('sangam-api-base',"
                f"{json.dumps(burl + '/api')});")
            return ctx

        widths = [int(x) for x in os.environ.get("F13_WIDTHS", "").split(",") if x]
        for w, h, touch in [(1280, 900, False), (768, 900, False),
                            (390, 844, True), (320, 640, True)]:
            if widths and w not in widths:
                continue
            ctx = new_ctx(w, h, touch)
            page = ctx.new_page()
            errs = []
            page.on("pageerror", lambda e: errs.append(str(e)[:140]))
            base.login_ui(page, furl, "fix13au")
            base.show(page, "work.workflows", 1800)
            g = page.evaluate(GEOM, ".workflows-canvas-first")
            print(f"[{w} workflows] overflow={g['overflow']} "
                  f"ctrls={g['ctrls']} small={g['smallN']} {g['small'][:5]}")
            print(f"    dup={g['dup']}")
            print(f"    rows={json.dumps(g['rows'][:4])}")
            print(f"    cards={g['cards'][:3]} errs={errs[:2]}")
            # open canvas
            page.locator(".wf-canvas-btn").first.click()
            page.wait_for_selector("#wfCanvasSaveBtn", timeout=20000)
            page.wait_for_timeout(600)
            g = page.evaluate(GEOM, "#wfCanvas")
            print(f"[{w} canvas] overflow={g['overflow']} ctrls={g['ctrls']} "
                  f"small={g['smallN']} {g['small'][:6]}")
            print(f"    palette={g['palette']} save={g['save']} "
                  f"canvas={g['canvas']} vh={g['vh']}")
            print(f"    dup={g['dup']}")
            print(f"    rows={json.dumps(g['rows'])}")
            if w == 1280:
                check("palette rail sits left of canvas, save above canvas",
                      bool(g["palette"] and g["canvas"] and g["save"]
                           and g["palette"]["x"] < g["canvas"]["x"]
                           and g["save"]["y"] < g["canvas"]["y"]),
                      f"palette={g['palette']} canvas={g['canvas']} save={g['save']}")
                # typed words vs re-render (zoom / select / add)
                page.fill("#wfAiAsk", "make it send email instead")
                page.fill("#wfGroupName", "morning_group")
                page.fill("#wfPlayInput", '{"name": "Ada"}')
                page.locator("#wfCanvasZoomIn").click()
                page.wait_for_timeout(400)
                vals = page.evaluate("""() => ({
                  ai: document.querySelector('#wfAiAsk')?.value,
                  group: document.querySelector('#wfGroupName')?.value,
                  play: document.querySelector('#wfPlayInput')?.value,
                  focus: document.activeElement?.id || document.activeElement?.tagName,
                  zoomLabel: document.querySelector('#wfCanvasZoomIn')?.textContent})""")
                print(f"    after zoom-in: {vals}")
                check("canvas re-render keeps typed AI/group/play words",
                      vals["ai"] == "make it send email instead"
                      and vals["group"] == "morning_group"
                      and vals["play"] == '{"name": "Ada"}', str(vals))
                check("zoom click keeps focus on zoom control",
                      vals["focus"] == "wfCanvasZoomIn", str(vals))
                # node keyboard: focus outline, arrows, escape-connect
                page.evaluate("""() => document.querySelector(
                  '[data-port-out="decide"]')?.focus()""")
                page.keyboard.press("Shift+Tab")
                page.wait_for_timeout(200)
                foc = page.evaluate("""() => { const el=document.activeElement;
                  const s=getComputedStyle(el);
                  return {id:el.dataset?.node, outline:s.outlineWidth+' '+s.outlineStyle,
                    shadow:s.boxShadow.slice(0,40)}; }""")
                print(f"    node focus style: {foc}")
                before = page.evaluate("""() => { const el=document.querySelector(
                  '[data-node="decide"]'); return [el.style.left, el.style.top]; }""")
                page.keyboard.press("ArrowRight")
                page.keyboard.press("ArrowDown")
                page.wait_for_timeout(300)
                after = page.evaluate("""() => { const el=document.querySelector(
                  '[data-node="decide"]'); return [el.style.left, el.style.top]; }""")
                print(f"    node arrow move: {before} -> {after}")
                check("arrow keys move focused node", before != after,
                      f"{before}->{after}")
                # connect mode + Escape
                page.evaluate("""() => document.querySelector(
                  '[data-port-out="decide"]')?.click()""")
                page.wait_for_timeout(300)
                conn = page.evaluate("""() => ({
                  status: document.querySelector('#wfCanvasStatus')?.textContent,
                  pressed: document.querySelector('[data-port-out="decide"]')
                    ?.getAttribute('aria-pressed')})""")
                page.keyboard.press("Escape")
                page.wait_for_timeout(300)
                conn2 = page.evaluate("""() => ({
                  status: document.querySelector('#wfCanvasStatus')?.textContent,
                  connecting: document.querySelectorAll('.wf-node-connecting').length})""")
                print(f"    connect: {conn} after Escape: {conn2}")
                check("connect port exposes aria-pressed",
                      conn["pressed"] == "true", str(conn))
                check("Escape cancels connect mode",
                      conn2["connecting"] == 0, str(conn2))
                # describe Enter
                page.evaluate("window.scrollTo(0,0)")
                page.fill("#wfDescribe", "Every morning tell me my calendar")
                page.locator("#wfDescribe").press("Enter")
                page.wait_for_timeout(1200)
                desc = page.evaluate(
                    "() => document.querySelector('#wfDescribeOut')?.textContent")
                print(f"    describe Enter out: {str(desc)[:160]}")
                check("Enter in describe box drafts",
                      bool(desc and ("Draft" in desc or "model" in desc)),
                      str(desc)[:120])  # no model: honest error proves Enter fired
            base.show(page, "work.automations", 1800)
            g = page.evaluate(GEOM, ".automations")
            print(f"[{w} automations] overflow={g['overflow']} "
                  f"ctrls={g['ctrls']} small={g['smallN']} {g['small'][:5]}")
            print(f"    dup={g['dup']} cards={g['cards']}")
            print(f"    rows={json.dumps(g['rows'])}")
            check(f"{w} automation cards contain their actions",
                  all(c["overflowX"] <= 0 and c["w"] <= w for c in g["cards"]),
                  str(g["cards"]))
            if w == 1280:
                page.locator("#autoNew").click()
                page.wait_for_timeout(600)
                page.select_option("#autoCheckKind", "url")
                page.wait_for_timeout(300)
                chk = page.evaluate("""() => [...document.querySelectorAll(
                  '#autoCheckFields label')].filter(el=>el.checkVisibility({checkOpacity:false,checkVisibilityCSS:true}))
                  .map(el=>el.innerText.trim().split('\\n')[0].slice(0,34))""")
                print(f"    check=url visible fields: {chk}")
                check("check form shows only URL-relevant fields",
                      not any("File path" in c or c == "Count" for c in chk),
                      str(chk))
                page.keyboard.press("Escape")
                page.locator("#trgNew").click()
                page.wait_for_timeout(900)
                trg = page.evaluate("""() => ({
                  focus: document.activeElement?.name || document.activeElement?.id
                    || document.activeElement?.tagName,
                  visible: [...document.querySelectorAll('#trgForm label')]
                    .filter(el=>el.checkVisibility({checkOpacity:false,checkVisibilityCSS:true}))
                    .map(el=>el.innerText.trim().split('\\n')[0].slice(0,30))})""")
                print(f"    trigger form: {trg}")
                check("trigger form focuses first field",
                      trg["focus"] == "name", str(trg))
                check("trigger form hides irrelevant target fields",
                      not (any(v.startswith("Agent task") for v in trg["visible"])
                           and "Automation" in trg["visible"]), str(trg))
            ctx.close()
        browser.close()
    bad = [n for n, ok in CHECKS if not ok]
    print(f"\n{len(CHECKS) - len(bad)}/{len(CHECKS)} checks pass; fails={bad}")


def main():
    scratch = Path("/dev/shm/sangam-f13au")
    scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-f13au-",
                                     dir=scratch) as tmp:
        snap = Path(tmp)
        paths = subprocess.check_output(
            ["git", "ls-files", "-z", "mainfiles"], cwd=ROOT).decode().split("\0")
        new = subprocess.check_output(
            ["git", "ls-files", "--others", "--exclude-standard", "-z",
             "mainfiles/frontend", "mainfiles/backend"],
            cwd=ROOT).decode().split("\0")
        paths.extend(p for p in new if p.endswith((".py", ".js", ".css", ".html")))
        for rel in filter(None, dict.fromkeys(paths)):
            src = ROOT / rel
            if src.is_file():
                d = snap / rel
                d.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, d)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(base.Quiet,
                              directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        furl = f"http://127.0.0.1:{frontend.server_port}"
        falias = f"http://localhost:{frontend.server_port}"
        burl = f"http://127.0.0.1:{port}"
        bcwd = snap / "backend-cwd"
        bcwd.mkdir()
        env = {k: v for k, v in os.environ.items()
               if k.upper() in {"PATH", "HOME", "TEMP", "TMP"}}
        env.update(TEST_MODE="1", SANGAM_MOCK_PROVIDER="1",
                   PYTHONUNBUFFERED="1", PYTHONPATH=str(snap / "mainfiles"),
                   MASTER_KEY=Fernet.generate_key().decode(),
                   DATABASE_URL=f"sqlite+aiosqlite:///{snap}/probe.db",
                   ALLOWED_ORIGINS=json.dumps([furl, falias]),
                   FEATURE_MCP="false", OLLAMA_AUTO_START="false",
                   VOICE_TTS_ENGINE="none", VOICE_STT_ENGINE="none",
                   IMAGE_GEN_ENGINE="none")
        with (scratch / "backend.log").open("w", encoding="utf-8") as log:
            proc = subprocess.Popen(
                [sys.executable, "-u", "-c", base.BOOT.format(port=port)],
                cwd=bcwd, env=env, stdout=log, stderr=subprocess.STDOUT)
            try:
                opener = urllib.request.build_opener(
                    urllib.request.ProxyHandler({}))
                deadline = time.monotonic() + 120
                while time.monotonic() < deadline:
                    if proc.poll() is not None:
                        raise RuntimeError(f"backend exited {proc.returncode}")
                    try:
                        with opener.open(burl + "/api/health", timeout=1) as r:
                            if r.status == 200:
                                break
                    except Exception:
                        time.sleep(0.5)
                else:
                    raise RuntimeError("startup timeout")
                run(furl, burl)
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    with suppress(subprocess.TimeoutExpired):
                        proc.wait(timeout=10)
                frontend.shutdown()


if __name__ == "__main__":
    main()
