"""FIX45-A probe: meta/code/table/composer measured. Internal only.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix45_a.py
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import wait_done
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F45_SHOTS", "/tmp/s45a")); SHOTS.mkdir(parents=True, exist_ok=True)

MEASURE = r"""() => {
 const r=e=>{if(!e)return null;const b=e.getBoundingClientRect(),s=getComputedStyle(e);
  return{x:Math.round(b.x),y:Math.round(b.y),w:Math.round(b.width),h:Math.round(b.height),
   bg:s.backgroundColor,op:s.opacity,font:s.fontSize,
   t:(e.innerText||e.getAttribute('aria-label')||'').trim().replace(/\s+/g,' ').slice(0,70)}};
 const vis=e=>e&&e.getBoundingClientRect().height>0&&getComputedStyle(e).display!=='none';
 return{vw:innerWidth,overflow:document.documentElement.scrollWidth-innerWidth,
  composer:r(document.querySelector('#composer')),
  controls:[...document.querySelectorAll('#composer .composer-controls > *')].filter(vis).map(r),
  controlBtns:[...document.querySelectorAll('#composer .composer-controls button')].filter(vis).map(r),
  msgs:[...document.querySelectorAll('.msg')].map(m=>({...r(m),cls:m.className})),
  metas:[...document.querySelectorAll('.msg.assistant .msg-meta')].map(m=>({...r(m),vis:vis(m)})),
  actions:[...document.querySelectorAll('.msg .msg-actions')].map(r),
  thinking:[...document.querySelectorAll('.msg-thinking')].filter(vis).map(r),
  codeHeads:[...document.querySelectorAll('.code-block-controls')].map(c=>({
    head:r(c),btns:[...c.querySelectorAll('button')].filter(vis).map(r),
    lang:c.querySelector('.code-lang')?.textContent})),
  codePres:[...document.querySelectorAll('.code-block pre')].map(p=>({
    ...r(p),scrollH:p.scrollHeight,clientH:p.clientHeight,
    lines:p.textContent.replace(/\n$/,'').split('\n').length})),
  tableHeads:[...document.querySelectorAll('.table-controls')].map(c=>({
    head:r(c),btns:[...c.querySelectorAll('button')].filter(vis).map(r)})),
  tables:[...document.querySelectorAll('.assistant-response table')].map(r),
  quotes:[...document.querySelectorAll('.assistant-response blockquote')].map(r),
  chips:[...document.querySelectorAll('.chat-followup-chip')].map(c=>c.textContent),
  followups:r(document.querySelector('.chat-followups:not([hidden])')),
  scrollBtn:r(document.querySelector('#scrollBottomBtn:not(.hidden)'))};
}"""

RICH = ("\n\n## Plan for today\n\nSome text with `inline_code()` and a "
        "[link](https://example.com) inside a normal paragraph that "
        "keeps going so the reply is long enough to read properly.\n\n"
        "> A quoted line from the notes.\n\n"
        "| Item | Cost | Note |\n| --- | --- | --- |\n"
        "| Books | 500 | Term start |\n| Travel | 200 | Bus pass |\n\n"
        "- First point\n- Second point\n")

def send(p, text):
    inp = p.locator("#messageInput"); inp.click(); inp.fill(text)
    p.locator("#sendBtn").click(); wait_done(p); p.wait_for_timeout(1800)

def dump(p, label):
    print(f"\n-- {label}"); print(json.dumps(p.evaluate(MEASURE)), flush=True)

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix45a", "password": "Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in [(1440, 900), (390, 844), (320, 640)]:
            touch = w <= 390
            c = browser.new_context(viewport={"width": w, "height": h},
                has_touch=touch, is_mobile=touch, service_workers="block",
                permissions=["clipboard-read", "clipboard-write"])
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p = c.new_page(); errs = []
            p.on("pageerror", lambda e: errs.append(str(e)[:140]))
            f26.login(p, furl, user="fix45a"); p.wait_for_timeout(1500)
            if w == 1440:
                send(p, RICH)
                send(p, "Long code:\n\n```python\n" +
                     "".join(f"print('line {i}')\n" for i in range(30)) + "```")
                send(p, "Short code:\n\n```python\n" +
                     "".join(f"x{i} = {i}\n" for i in range(15)) + "```")
            else:
                p.evaluate("document.querySelector('.chat-item')?.click()")
                p.wait_for_timeout(3000)
            dump(p, f"chat {w}")
            p.screenshot(path=str(SHOTS / f"chat-{w}.png"))
            print("pageerrors", errs); c.close()
        browser.close()

if __name__ == "__main__":
    harness.SHOTS = SHOTS; harness.run = run; harness.main()
