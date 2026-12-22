"""P51B123-C probe: chat/Thinking/mic/Speak/draft/Continue/chips/code.

Retry of blocked 122-C at base 73f413649 (1280x900 + 390x844,
real backend + Chromium, push-controlled SSE, fake mic/synth).
Clean at base: transparent output light+dark, Thinking real
steps + collapsed step spoken, draft kept vs card/chip, Continue
keeps draft, chips plain-filtered, Speak omits code, code Copy
exact + honest Copy failed, Run error plain in a status.
Measured defects at base, fixed here: keyboard focus dropped to
<body> — code Run (both widths, disabled itself, never restored),
and on phones (fine-pointer-only hand-offs) follow-up chip,
suggestion card keyboard activation.
Run: TMPDIR=/tmp/s123c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b123_c_chat.py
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

INIT = r"""
window.__streamCtl = null; window.__copied = null; window.__copyFail = false;
window.__delayTts = 0;
Object.defineProperty(navigator, 'clipboard', {configurable: true, value: {
  writeText: async t => { if (window.__copyFail) throw new Error('denied');
    window.__copied = t; }}});
const _exec = document.execCommand.bind(document);
document.execCommand = c => window.__copyFail && c === 'copy' ? false : _exec(c);
class FakeSR {
  start() { setTimeout(() => { if (this.onresult) {
    const r = [{transcript: 'namaste sangam'}]; r.isFinal = false;
    this.onresult({resultIndex: 0, results: [r]});
    setTimeout(() => { const r2 = [{transcript: 'namaste sangam dost'}];
      r2.isFinal = true; this.onresult({resultIndex: 0, results: [r2]}); }, 900);
  } }, 150); }
  stop() { setTimeout(() => this.onend && this.onend(), 40); }
  abort() { setTimeout(() => this.onend && this.onend(), 40); }
}
window.SpeechRecognition = FakeSR; window.webkitSpeechRecognition = FakeSR;
window.__synth = {spoken: [], speaking: false};
try { Object.defineProperty(window, 'speechSynthesis', {value: {
  speak(u) { window.__synth.spoken.push(u.text); window.__synth.speaking = true;
    setTimeout(() => { window.__synth.speaking = false; u.onend && u.onend(); }, 300); },
  cancel() { window.__synth.speaking = false; }, resume() {}, pause() {},
  getVoices: () => [], paused: false,
  get speaking() { return window.__synth.speaking; }}, configurable: true}); } catch (e) {}
const _fetch = window.fetch.bind(window);
window.fetch = async (url, opts = {}) => {
  const u = String(url);
  if (u.includes('/voice/tts') && window.__delayTts)
    await new Promise(r => setTimeout(r, window.__delayTts));
  if (u.includes('/chat/stream')) {
    let ctl; const stream = new ReadableStream({start(c) { ctl = c; }});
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

SEQ = [0]
def frames(events, final=False, gen=None, chat=False):
    out = "event: chat_id\ndata: abcdef012345\n\n" if chat else ""
    for e in events:
        if e.get("_status"):
            out += "event: status\ndata: " + json.dumps(
                {"message": e["_status"]}) + "\n\n"; continue
        SEQ[0] += 1
        out += "event: response_event\ndata: " + json.dumps(
            {**e, "sequence": SEQ[0], "message_id": "0000000000ee"}) + "\n\n"
    if final:
        out += ("event: generation_details\ndata: " + json.dumps(gen or {})
                + "\n\ndata: [DONE]\n\n")
    return out

def push(p, text, end=False):
    p.wait_for_function("()=>window.__streamCtl!==null", timeout=15000)
    p.evaluate("([t,e])=>{window.__streamCtl.push(t);"
               "if(e)window.__streamCtl.end();}", [text, end])

def reply(p, text, finish="stop", gen=None):
    push(p, frames([{"type": "message_start"}, {"type": "text_start"},
                    {"type": "text_delta", "content": text},
                    {"type": "text_end"},
                    {"type": "message_end", "finish_reason": finish}],
                   final=True, gen=gen, chat=True), end=True)
    p.wait_for_timeout(1600)

M = r"""()=>{const q=s=>document.querySelector(s),qa=s=>[...document.querySelectorAll(s)];
 const vis=e=>{try{return e.checkVisibility({checkVisibilityCSS:true,checkOpacity:true})}catch(_){return false}};
 const box=e=>{if(!e||!vis(e))return null;const r=e.getBoundingClientRect();
  return [Math.round(r.x),Math.round(r.y),Math.round(r.width),Math.round(r.height)]};
 const a=qa('.msg.assistant').filter(vis).at(-1), th=a?.querySelector('.msg-thinking');
 const btn=s=>{const e=a?.querySelector(s);return e?{t:e.innerText.trim(),
   aria:e.getAttribute('aria-label'),title:e.title,box:box(e),
   pressed:e.getAttribute('aria-pressed'),dis:e.disabled}:null};
 return {ov:document.documentElement.scrollWidth-innerWidth,
  active:document.activeElement?.id||document.activeElement?.className||'BODY',
  val:q('#messageInput')?.value,
  reply:a?.querySelector('.assistant-response')?.innerText||'',
  bg:[a,a?.querySelector('.assistant-response'),th?.querySelector('details')]
     .map(e=>e?getComputedStyle(e).backgroundColor+'|'+getComputedStyle(e).borderTopWidth:null),
  thinkOpen:th?.querySelector('details')?.open,
  label:th?.querySelector('.thinking-label')?.textContent,
  current:th?.querySelector('.thinking-current')?.textContent,
  steps:qa('.msg.assistant .thinking-step-text').filter(vis).map(e=>e.textContent),
  chips:qa('.chat-followup-chip').filter(vis).map(e=>[e.innerText,box(e)]),
  cards:qa('.suggestion-card').filter(vis).map(e=>[e.innerText.replace(/\s+/g,' '),box(e)]),
  cont:qa('.continue-reply-btn').filter(vis).map(e=>[e.innerText,box(e)]),
  notice:a?.querySelector('.msg-truncated-notice')?.innerText||null,
  codeCopy:btn('.code-block .copy-code-btn:not(.run-code-btn)'),
  run:btn('.run-code-btn'),
  runOut:(()=>{const e=a?.querySelector('.code-run-output');
    return e&&vis(e)?{t:e.innerText,role:e.getAttribute('role')}:null})(),
  speak:btn('.speak-msg-btn'),
  mic:{aria:q('#micBtn')?.getAttribute('aria-label'),
       pressed:q('#micBtn')?.getAttribute('aria-pressed'),box:box(q('#micBtn'))},
  caption:q('#dictCaption')?.textContent||'',
  stopVis:q('#stopBtn')?vis(q('#stopBtn')):false,
  toasts:qa('.toast.visible').map(e=>e.innerText.replace(/\s+/g,' ').slice(0,140)),
  copied:window.__copied, synth:window.__synth.spoken}}"""

CODE = "print('hello run')"
REPLY = ("Here is code to try at home today:\n\n```python\n" + CODE +
         "\n```\n\nThat prints one line for you to see.")

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p123cprobe", "password": "Probe-Test-Password-123"})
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
            ctx.add_init_script(INIT)
            p = ctx.new_page(); p.set_default_timeout(20000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            def route(r, _q=None):
                u = r.request.url
                if "follow-up-suggestions" in u:
                    r.fulfill(status=200, content_type="application/json",
                              body=json.dumps({"suggestions": [
                                  "Tell me more",
                                  "What next should I try at home today?",
                                  "Why does it work so well?"]}))
                elif "/voice/tts" in u:
                    r.fulfill(status=503, content_type="application/json",
                              body='{"detail":"no tts"}')
                else:
                    r.continue_()
            p.route("**/api/**", route)
            base.login_ui(p, furl, "p123cprobe"); p.wait_for_timeout(1600)
            m = p.evaluate(M)
            check(f"{w} empty: cards+mic targets, overflow0",
                  len(m["cards"]) == 4 and m["mic"]["box"][3] >= floor
                  and m["mic"]["pressed"] == "false" and m["ov"] == 0,
                  f"mic={m['mic']}")

            # Draft vs suggestion card, then card by keyboard.
            p.locator("#messageInput").fill("my precious draft")
            card = p.locator(".suggestion-card").first
            card.scroll_into_view_if_needed(); card.click(); p.wait_for_timeout(700)
            m = p.evaluate(M)
            check(f"{w} card with draft: draft kept + plain toast, nothing sent",
                  m["val"] == "my precious draft" and m["reply"] == ""
                  and any("draft was kept" in t for t in m["toasts"]),
                  str(m["toasts"])[:120])
            p.locator("#messageInput").fill("")
            card.scroll_into_view_if_needed(); card.focus()
            p.keyboard.press("Enter"); p.wait_for_timeout(700); m = p.evaluate(M)
            check(f"{w} card keyboard: sends, focus in box not body",
                  m["active"] == "messageInput" and m["stopVis"] and m["ov"] == 0,
                  f"active={m['active']}")

            # Thinking real steps, collapse mid-stream, code reply.
            push(p, frames([
                {"_status": "Reading your files to be sure the answer is right…"},
                {"type": "message_start"}, {"type": "reasoning_start"},
                {"type": "reasoning_delta",
                 "content": "First I check the question, then write code."}],
                chat=True))
            p.wait_for_timeout(600); m = p.evaluate(M)
            check(f"{w} live: Thinking open, real steps, transparent, Stop",
                  m["thinkOpen"] is True and m["stopVis"] and m["ov"] == 0
                  and any("Connecting" in s for s in m["steps"])
                  and any("Reading your files" in s for s in m["steps"])
                  and m["bg"] == ["rgba(0, 0, 0, 0)|0px"] * 3,
                  str(m["steps"])[:160])
            summ = p.locator(".msg.assistant .msg-thinking summary").last
            summ.focus(); p.keyboard.press("Space"); p.wait_for_timeout(400)
            aria = summ.aria_snapshot(); m = p.evaluate(M)
            check(f"{w} collapsed: current real step visible+spoken",
                  m["thinkOpen"] is False and "reasoning" in m["current"]
                  and "reasoning" in aria and m["ov"] == 0,
                  f"aria={aria[:120]}")
            push(p, frames([{"type": "reasoning_end"}, {"type": "text_start"},
                            {"type": "text_delta", "content": REPLY},
                            {"type": "text_end"},
                            {"type": "message_end", "finish_reason": "stop"}],
                           final=True), end=True)
            p.wait_for_timeout(1800); m = p.evaluate(M)
            check(f"{w} done: Thought-for, plain chips, Copy/Run words+targets, transparent",
                  m["label"].startswith("Thought for")
                  and [c[0] for c in m["chips"]] == [
                      "What next should I try at home today?",
                      "Why does it work so well?"]
                  and m["codeCopy"]["t"] == "Copy" and m["run"]["t"] == "Run"
                  and m["codeCopy"]["box"][3] >= floor
                  and m["run"]["box"][3] >= floor
                  and m["bg"][0] == "rgba(0, 0, 0, 0)|0px" and m["ov"] == 0,
                  f"chips={m['chips']} copy={m['codeCopy']}")
            p.evaluate("()=>{document.documentElement.dataset.theme='dark';}")
            p.wait_for_timeout(350); m = p.evaluate(M)
            check(f"{w} dark: output still transparent, overflow0",
                  m["bg"][0] == "rgba(0, 0, 0, 0)|0px" and m["ov"] == 0, str(m["bg"]))
            p.evaluate("()=>{document.documentElement.dataset.theme='light';}")

            # Speak: fetching Stop state, stop it, then speak whole.
            p.evaluate("()=>{window.__delayTts=4000;}")
            sp = p.locator(".speak-msg-btn").last
            sp.scroll_into_view_if_needed(); sp.click(); p.wait_for_timeout(900)
            m = p.evaluate(M)
            check(f"{w} Speak fetching: Stop name/title/pressed",
                  m["speak"]["aria"] == "Stop reading aloud"
                  and m["speak"]["title"] == "Stop reading aloud"
                  and m["speak"]["pressed"] == "true", str(m["speak"]))
            sp.click(); p.wait_for_timeout(500)
            p.evaluate("()=>{window.__delayTts=0;}")
            sp.click(); p.wait_for_timeout(1800); m = p.evaluate(M)
            check(f"{w} Speak done: words spoken, code not read aloud, name back",
                  m["synth"] and "Here is code" in m["synth"][-1]
                  and "hello run" not in m["synth"][-1]
                  and "print(" not in m["synth"][-1]
                  and m["speak"]["pressed"] == "false"
                  and m["speak"]["aria"] == "Speak: read this message aloud",
                  str(m["synth"])[-160:])

            # Code Copy honest failure, then exact success.
            p.evaluate("()=>{window.__copyFail=true;window.__copied=null;}")
            cc = p.locator(".code-block .copy-code-btn:not(.run-code-btn)").first
            cc.scroll_into_view_if_needed(); cc.click(); p.wait_for_timeout(700)
            m = p.evaluate(M)
            check(f"{w} code Copy failed: honest word, nothing copied",
                  m["codeCopy"]["t"] == "Copy failed"
                  and m["codeCopy"]["aria"] == "Copy failed"
                  and m["copied"] is None, str(m["codeCopy"]))
            p.wait_for_timeout(1800)
            p.evaluate("()=>{window.__copyFail=false;}")
            cc.click(); p.wait_for_timeout(700); m = p.evaluate(M)
            check(f"{w} code Copy ok: exact code, Copied word",
                  (m["copied"] or "").strip() == CODE
                  and m["codeCopy"]["t"] == "Copied", str(m["codeCopy"]))

            # Run by keyboard: output + focus restored to Run.
            rn = p.locator(".run-code-btn").first
            rn.scroll_into_view_if_needed(); rn.focus()
            p.keyboard.press("Enter"); p.wait_for_timeout(2800); m = p.evaluate(M)
            check(f"{w} Run keyboard: hello run in status, focus back on Run",
                  m["runOut"] and "hello run" in m["runOut"]["t"]
                  and m["runOut"]["role"] == "status"
                  and m["run"]["dis"] is False
                  and "run-code-btn" in str(m["active"]) and m["ov"] == 0,
                  f"active={m['active']} out={m['runOut']}")

            # Chip by keyboard.
            chip = p.locator(".chat-followup-chip").first
            chip.scroll_into_view_if_needed(); chip.focus()
            p.keyboard.press("Enter"); p.wait_for_timeout(700); m = p.evaluate(M)
            check(f"{w} chip keyboard: sends, focus in box not body",
                  m["active"] == "messageInput" and m["stopVis"] and m["ov"] == 0,
                  f"active={m['active']}")
            reply(p, "Chip answer that is long enough to read at home today.")
            m = p.evaluate(M)
            check(f"{w} chip answer done: focus still in box",
                  m["active"] == "messageInput" and "Chip answer" in m["reply"],
                  f"active={m['active']}")

            # Mic dictation appends to a draft; caption + pressed truth.
            p.locator("#messageInput").fill("hello")
            p.evaluate("()=>{window.__sangamServerStt=false;}")
            p.locator("#micBtn").click(); p.wait_for_timeout(600); m = p.evaluate(M)
            check(f"{w} dictating: caption hearing, mic pressed+Stop name",
                  "Hearing:" in m["caption"] and m["mic"]["pressed"] == "true"
                  and m["mic"]["aria"] == "Stop dictation and keep the words"
                  and m["ov"] == 0, f"caption={m['caption']!r} mic={m['mic']}")
            p.wait_for_timeout(1200)
            p.locator("#micBtn").click(); p.wait_for_timeout(700); m = p.evaluate(M)
            check(f"{w} dictation kept: words appended to draft, caption gone",
                  m["val"].startswith("hello") and "namaste sangam dost" in m["val"].lower()
                  and m["caption"] == "" and m["mic"]["pressed"] == "false",
                  f"val={m['val']!r}")
            p.locator("#messageInput").fill("")

            # Truncated -> Continue keeps a typed draft; Stop by keyboard.
            p.keyboard.press("Control+k"); p.wait_for_timeout(900)
            p.locator("#messageInput").fill("long one")
            p.locator("#sendBtn").click(); p.wait_for_timeout(500)
            reply(p, "First part of a long answer cut off here",
                  finish="length", gen={"truncated": True, "max_tokens": 100})
            m = p.evaluate(M)
            check(f"{w} truncated: plain notice + Continue target, no chips",
                  "Stopped at the length limit" in (m["notice"] or "")
                  and len(m["cont"]) == 1 and m["cont"][0][1][3] >= (44 if mob else 36)
                  and m["chips"] == [] and m["ov"] == 0, str(m["cont"]))
            p.locator("#messageInput").fill("draft before continue")
            cont = p.locator(".continue-reply-btn").last
            cont.scroll_into_view_if_needed(); cont.focus()
            p.keyboard.press("Enter"); p.wait_for_timeout(700); m = p.evaluate(M)
            check(f"{w} Continue keyboard: draft kept, focus in box, one reply",
                  m["val"] == "draft before continue"
                  and m["active"] == "messageInput" and m["cont"] == []
                  and "First part" in m["reply"] and m["ov"] == 0,
                  f"active={m['active']} val={m['val']!r}")
            stop = p.locator("#stopBtn"); stop.focus()
            p.keyboard.press("Enter"); p.wait_for_timeout(900); m = p.evaluate(M)
            check(f"{w} Stop keyboard: focus in box not body, draft kept",
                  m["active"] == "messageInput"
                  and m["val"] == "draft before continue" and m["ov"] == 0,
                  f"active={m['active']} val={m['val']!r}")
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
