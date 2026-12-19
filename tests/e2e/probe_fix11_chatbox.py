"""FIX11-CHATBOX probe: composer geometry/states vs ChatGPT/Claude/Muse.

Real backend + Chromium. Screenshots are internal only (CB_SHOTS dir,
default /tmp/fix11cb) — never sent to the owner.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix11_chatbox.py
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
import urllib.error
import urllib.request
from contextlib import suppress
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base  # noqa: E402
from cryptography.fernet import Fernet  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SHOTS = Path(os.environ.get("CB_SHOTS", "/tmp/fix11cb"))
SHOTS.mkdir(parents=True, exist_ok=True)

MEASURE = r"""() => {
  const q = s => document.querySelector(s);
  const vis = el => { if(!el) return false; const r=el.getBoundingClientRect();
    return r.width>0 && r.height>0 && getComputedStyle(el).display!=='none'
      && getComputedStyle(el).visibility!=='hidden' && !el.hidden
      && !el.classList.contains('hidden'); };
  const box = el => { if(!vis(el)) return null; const r=el.getBoundingClientRect();
    const s=getComputedStyle(el);
    return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),
      h:Math.round(r.height),right:Math.round(r.right),bottom:Math.round(r.bottom),
      font:s.fontSize,lh:s.lineHeight,radius:s.borderRadius,
      border:s.borderTopWidth+' '+s.borderTopColor,bg:s.backgroundColor,
      color:s.color,pad:s.padding,shadow:s.boxShadow.slice(0,60),
      text:(el.innerText||el.getAttribute('aria-label')||'').trim()
        .replace(/\s+/g,' ').slice(0,40)}; };
  const comp=q('#composer'), ta=q('#messageInput');
  const controls=[...document.querySelectorAll(
    '#composer .composer-controls > *')].filter(vis).map(el=>
    ({id:el.id||el.className.toString().slice(0,28),...box(el)}));
  const rows={}; controls.forEach(c=>{(rows[c.y]=rows[c.y]||[]).push(c.id);});
  const ts=getComputedStyle(ta);
  const ph=getComputedStyle(ta,'::placeholder');
  return {
    vw:innerWidth, vh:innerHeight, theme:document.documentElement.dataset.theme,
    overflow:document.documentElement.scrollWidth-innerWidth,
    composer:box(comp), row:box(q('#composer .composer-row')),
    textarea:{...box(ta),placeholder:ta.placeholder,phColor:ph.color,
      phFont:ph.fontSize,scrollH:ta.scrollHeight,clientH:ta.clientHeight,
      valueLen:ta.value.length},
    controls, controlRows:Object.entries(rows).map(([y,ids])=>({y:+y,ids})),
    attach:box(q('#attachBtn')), sources:box(q('#sourcesBtn')),
    mic:box(q('#micBtn')), image:box(q('#imageBtn')),
    model:box(q('#modelSelectorBtn')), more:box(q('#composerMoreBtn')),
    send:{...box(q('#sendBtn')),empty:q('#sendBtn')?.dataset.empty,
      disabled:q('#sendBtn')?.disabled},
    meta:box(q('#composer .composer-meta')),
    token:box(q('#tokenCounter')),
    moreMenu:box(q('#composerMore')), modelMenu:box(q('#modelDropdown')),
    active:document.activeElement?.id||document.activeElement?.tagName,
    focusWithin:comp?.matches(':focus-within'),
    compBorder:getComputedStyle(comp).borderTopColor,
    compShadow:getComputedStyle(comp).boxShadow.slice(0,80),
    welcome:box(q('.welcome-screen h1')),
    cls:Math.round((window.__cls||0)*1000)/1000,
  };
}"""


def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix11cb", "password": "Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])

        def ctx(w, h, touch=False, **kw):
            c = browser.new_context(viewport={"width": w, "height": h},
                                    has_touch=touch, is_mobile=touch,
                                    service_workers="block", **kw)
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',"
                f"{json.dumps(burl + '/api')});")
            c.add_init_script(base.CLS_INIT)
            return c

        for w, h, touch in [(1280, 900, False), (390, 844, True),
                            (360, 740, True), (320, 640, True)]:
            c = ctx(w, h, touch)
            page = c.new_page()
            errs = []
            page.on("pageerror", lambda e: errs.append(str(e)[:120]))
            base.login_ui(page, furl, "fix11cb")
            page.wait_for_timeout(1200)
            print(f"\n=== {w}x{h} empty errs={errs[:2]}")
            print(json.dumps(page.evaluate(MEASURE), indent=1))
            page.screenshot(path=str(SHOTS / f"cb-{w}-empty.png"))
            # focus + typed
            page.locator("#messageInput").click()
            page.keyboard.type("Hello Sangam, plan my day")
            page.wait_for_timeout(400)
            m = page.evaluate(MEASURE)
            print(f"--- {w} typed composer={m['composer']} ta={m['textarea']} "
                  f"send={m['send']} rows={m['controlRows']}")
            page.screenshot(path=str(SHOTS / f"cb-{w}-typed.png"))
            # multiline growth
            page.evaluate(
                "() => { const ta=document.querySelector('#messageInput');"
                " ta.value='Hello Sangam, plan my day\\nsecond line here\\n"
                "third line\\nfourth\\nfifth\\nsixth\\nseventh\\neighth\\n"
                "ninth\\ntenth line';"
                " ta.dispatchEvent(new Event('input',{bubbles:true})); }")
            page.wait_for_timeout(400)
            m = page.evaluate(MEASURE)
            print(f"--- {w} multiline composer={m['composer']} "
                  f"ta h={m['textarea']['h']} scrollH={m['textarea']['scrollH']} "
                  f"clientH={m['textarea']['clientH']}")
            page.screenshot(path=str(SHOTS / f"cb-{w}-multi.png"))
            page.locator("#messageInput").fill("")
            page.wait_for_timeout(300)
            m = page.evaluate(MEASURE)
            print(f"--- {w} cleared composer={m['composer']} ta h={m['textarea']['h']}")
            # More + model menus
            page.locator("#composerMoreBtn").click()
            page.wait_for_timeout(500)
            m = page.evaluate(MEASURE)
            print(f"--- {w} more-open menu={m['moreMenu']} composer={m['composer']}")
            page.screenshot(path=str(SHOTS / f"cb-{w}-more.png"))
            page.keyboard.press("Escape")
            page.wait_for_timeout(300)
            page.locator("#modelSelectorBtn").click()
            page.wait_for_timeout(600)
            m = page.evaluate(MEASURE)
            print(f"--- {w} model-open menu={m['modelMenu']} active={m['active']}")
            page.screenshot(path=str(SHOTS / f"cb-{w}-model.png"))
            page.keyboard.press("Escape")
            c.close()

        # themes at desktop + phone
        for theme in ["dark", "oled"]:
            for w, h, touch in [(1280, 900, False), (390, 844, True)]:
                c = ctx(w, h, touch)
                page = c.new_page()
                base.login_ui(page, furl, "fix11cb")
                page.wait_for_timeout(800)
                page.evaluate(
                    f"() => {{ document.documentElement.dataset.theme='{theme}';"
                    f" document.body.dataset.theme='{theme}'; }}")
                page.wait_for_timeout(500)
                m = page.evaluate(MEASURE)
                print(f"\n=== {theme} {w} composer={m['composer']} "
                      f"ta ph={m['textarea']['phColor']} send={m['send']}")
                page.screenshot(path=str(SHOTS / f"cb-{w}-{theme}.png"))
                c.close()
        browser.close()


def main():
    with tempfile.TemporaryDirectory(prefix="sangam-fix11cb-") as tmp:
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
        env.update(TEST_MODE="1", SANGAM_MOCK_PROVIDER="1", PYTHONUNBUFFERED="1",
                   PYTHONPATH=str(snap / "mainfiles"),
                   MASTER_KEY=Fernet.generate_key().decode(),
                   DATABASE_URL=f"sqlite+aiosqlite:///{snap}/probe.db",
                   ALLOWED_ORIGINS=json.dumps([furl, falias]),
                   FEATURE_MCP="false", OLLAMA_AUTO_START="false",
                   VOICE_TTS_ENGINE="none", VOICE_STT_ENGINE="none",
                   IMAGE_GEN_ENGINE="none")
        log_path = SHOTS / "backend.log"
        with log_path.open("w", encoding="utf-8") as log:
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
