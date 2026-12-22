"""P51B118-C probe: chat Thinking/streaming/Continue/suggestions.

Audit at base d3df27855 (1280x900 + 390x844, real backend +
Chromium, push-controlled SSE stream so mid-stream states are
measured, not raced). Clean at base: Thinking opens with real
steps (Connecting/Connected/status/reasoning/Writing), reasoning
paints only expanded, user collapse survives done, Thought-for
settles, hide pref never paints reasoning, expand pref stays
open, output/Thinking/notice transparent (rgba(0,0,0,0), 0 border),
suggestion chips plain-filtered (vague/duplicate/markdown/long
dropped), draft kept on chip tap, truncated notice plain with
Continue and no chips, Stop keeps partial + Continue, overflow 0.

Measured defects at base, fixed here:
- Collapsed Thinking's current real step was aria-hidden: the
  aria-live summary spoke only "Thinking…" (aria snapshot), never
  what Sangam was actually doing.
- Continue/Regenerate streamed beside the old reply, not in
  place: .msg display overrode [hidden], so previousReplyNode
  stayed visible with its Continue button clickable mid-stream
  (the generating-hide rule also lost on specificity to the
  older-reply rule).
- Phone keyboard Continue dropped focus to <body> after done
  (focus hand-off was fine-pointer only).
Run: TMPDIR=/tmp/s118c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b118_c_thinking.py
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
window.__streamCtl = null;
const _fetch = window.fetch.bind(window);
window.fetch = (url, opts = {}) => {
  if (String(url).includes('/chat/stream')) {
    let ctl; const stream = new ReadableStream({start(c){ ctl = c; }});
    const enc = new TextEncoder();
    window.__streamCtl = {push: t => ctl.enqueue(enc.encode(t)),
      end: () => { try { ctl.close(); } catch (e) {} window.__streamCtl = null; }};
    if (opts.signal) opts.signal.addEventListener('abort', () => {
      try { ctl.error(new DOMException('aborted', 'AbortError')); } catch (e) {} window.__streamCtl = null; });
    return Promise.resolve(new Response(stream,
      {status: 200, headers: {'Content-Type': 'text/event-stream'}}));
  }
  return _fetch(url, opts);
};"""

LONG = ("Photosynthesis is how green plants make their own food from "
        "sunlight, water and air, releasing oxygen for us to breathe.")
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

M = r"""()=>{const q=s=>document.querySelector(s),qa=s=>[...document.querySelectorAll(s)];
 const vis=e=>{try{return e.checkVisibility({checkVisibilityCSS:true,checkOpacity:true})}catch(_){return false}};
 const box=e=>{if(!e||!vis(e))return null;const r=e.getBoundingClientRect();
  return [Math.round(r.x),Math.round(r.y),Math.round(r.width),Math.round(r.height)]};
 const as=qa('.msg.assistant').filter(vis), a=as.at(-1), th=a?.querySelector('.msg-thinking');
 return {ov:document.documentElement.scrollWidth-innerWidth,
  active:document.activeElement?.id||document.activeElement?.className||'BODY',
  val:q('#messageInput')?.value, asstVisible:as.length,
  asstHidden:qa('.msg.assistant[hidden]').map(e=>getComputedStyle(e).display),
  thinkOpen:th?.querySelector('details')?.open, phase:th?.dataset.phase,
  label:th?.querySelector('.thinking-label')?.textContent,
  current:th?.querySelector('.thinking-current')?.textContent,
  curHidden:th?.querySelector('.thinking-current')?.getAttribute('aria-hidden'),
  sum:box(th?.querySelector('summary')),
  steps:qa('.msg.assistant .thinking-step-text').filter(vis).map(e=>e.textContent),
  reasoning:a?.querySelector('.msg-reasoning-content')?.innerText||'',
  reply:a?.querySelector('.assistant-response')?.innerText||'',
  bg:[a,a?.querySelector('.assistant-response'),th?.querySelector('details'),
      a?.querySelector('.msg-truncated-notice')]
     .map(e=>e?getComputedStyle(e).backgroundColor+'|'+getComputedStyle(e).borderTopWidth:null),
  notice:a?.querySelector('.msg-truncated-notice')?.innerText||null,
  cont:qa('.continue-reply-btn').filter(vis).map(e=>[e.innerText,box(e)]),
  chips:qa('.chat-followup-chip').filter(vis).map(e=>[e.innerText,box(e),e.scrollWidth<=e.clientWidth+1]),
  chipLabel:q('.chat-followups-label')?.textContent,
  cards:qa('.suggestion-card').filter(vis).map(e=>[e.innerText.replace(/\s+/g,' '),box(e)]),
  toasts:qa('.toast.visible').map(e=>e.innerText.replace(/\s+/g,' ').slice(0,140)),
  stopVis:q('#stopBtn')?vis(q('#stopBtn')):false,
  remembered:localStorage.getItem('sangam-thinking-open')}}"""

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p118cprobe", "password": "Probe-Test-Password-123"})
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in [(1280, 900), (390, 844)]:
            mob = w < 500
            ctx = browser.new_context(viewport={"width": w, "height": h},
                                      has_touch=mob, is_mobile=mob,
                                      service_workers="block")
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
            ctx.add_init_script(STREAM_JS)
            p = ctx.new_page(); p.set_default_timeout(20000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            sugg = {"n": 0}
            def route(r, _req=None, sugg=sugg):
                if "follow-up-suggestions" in r.request.url:
                    sugg["n"] += 1
                    r.fulfill(status=200, content_type="application/json",
                              body=json.dumps({"suggestions": [
                                  "Tell me more",
                                  "What does a plant need to grow well at home?",
                                  "What does a plant need to grow well at home?",
                                  "**Explain** the `chlorophyll` part simply",
                                  "Can you give one easy example I can try with a "
                                  "small plant on my balcony this week please?",
                                  "Why are leaves green and not blue?"]}))
                else:
                    r.continue_()
            p.route("**/api/**", route)
            base.login_ui(p, furl, "p118cprobe"); p.wait_for_timeout(1600)
            m = p.evaluate(M)
            check(f"{w} empty: 4 plain suggestion cards >=44px, overflow0",
                  len(m["cards"]) == 4 and m["ov"] == 0
                  and all(c[1][3] >= 44 for c in m["cards"]), str(m["cards"])[:160])

            p.locator("#messageInput").fill("explain photosynthesis plainly")
            p.locator("#sendBtn").click(); p.wait_for_timeout(600)
            push(p, frames([
                {"_status": "Reading your files to be sure the answer is right…"},
                {"type": "message_start"}, {"type": "reasoning_start"},
                {"type": "reasoning_delta",
                 "content": "First I check the question, then explain plainly."}],
                chat=True))
            p.wait_for_timeout(600); m = p.evaluate(M)
            check(f"{w} live: Thinking open, real steps + reasoning, transparent, Stop",
                  m["thinkOpen"] is True and m["stopVis"] and m["ov"] == 0
                  and any("Connecting" in s for s in m["steps"])
                  and any("Reading your files" in s for s in m["steps"])
                  and "check the question" in m["reasoning"]
                  and m["bg"][:3] == ["rgba(0, 0, 0, 0)|0px"] * 3,
                  str(m["steps"])[:180])
            summ = p.locator(".msg.assistant .msg-thinking summary").last
            summ.focus(); p.keyboard.press("Space"); p.wait_for_timeout(400)
            m = p.evaluate(M)
            aria = summ.aria_snapshot()
            check(f"{w} collapsed mid-stream: current step visible+spoken, reasoning hidden, target",
                  m["thinkOpen"] is False and "reasoning" in m["current"]
                  and m["curHidden"] is None and "reasoning" in aria
                  and m["reasoning"] == "" and m["remembered"] == "0"
                  and m["sum"][3] >= (44 if mob else 32) and m["ov"] == 0,
                  f"aria={aria[:120]} sum={m['sum']}")
            push(p, frames([{"type": "reasoning_end"}, {"type": "text_start"},
                            {"type": "text_delta",
                             "content": "Photosynthesis is how plants make food. "}]))
            p.wait_for_timeout(600); m = p.evaluate(M)
            check(f"{w} streaming text while collapsed: reply paints, Writing step",
                  m["phase"] == "writing" and m["current"] == "Writing the reply"
                  and "make food" in m["reply"] and m["ov"] == 0, m["reply"][:80])
            push(p, frames([{"type": "text_delta", "content": LONG},
                            {"type": "text_end"},
                            {"type": "message_end", "finish_reason": "stop"}],
                           final=True), end=True)
            p.wait_for_timeout(1600); m = p.evaluate(M)
            check(f"{w} done: user collapse kept, Thought-for, plain chips only, no truncation",
                  m["thinkOpen"] is False and m["label"].startswith("Thought for")
                  and m["chipLabel"] == "You could ask:" and sugg["n"] == 1
                  and [c[0] for c in m["chips"]] == [
                      "What does a plant need to grow well at home?",
                      "Why are leaves green and not blue?"]
                  and all(c[1][3] >= (44 if mob else 36) and c[2]
                          for c in m["chips"]) and m["ov"] == 0,
                  str(m["chips"])[:200])
            summ = p.locator(".msg.assistant .msg-thinking summary").last
            summ.scroll_into_view_if_needed(); summ.click(); p.wait_for_timeout(400)
            m = p.evaluate(M)
            check(f"{w} expand after done: steps + reasoning back, focus kept",
                  m["thinkOpen"] is True and "check the question" in m["reasoning"]
                  and len(m["steps"]) >= 5
                  and "msg-phase-status" in str(m["active"]), str(m["active"]))
            p.locator("#messageInput").fill("my own draft words")
            chip = p.locator(".chat-followup-chip").first
            chip.scroll_into_view_if_needed(); chip.click(); p.wait_for_timeout(600)
            m = p.evaluate(M)
            check(f"{w} chip with draft: draft kept + plain toast, nothing sent",
                  m["val"] == "my own draft words" and m["asstVisible"] == 1
                  and any("draft was kept" in t for t in m["toasts"]),
                  str(m["toasts"])[:140])
            p.locator("#messageInput").fill("")

            # Truncated -> Continue in place.
            p.keyboard.press("Control+k"); p.wait_for_timeout(900)
            sugg["n"] = 0
            p.locator("#messageInput").fill("long answer please")
            p.locator("#sendBtn").click(); p.wait_for_timeout(500)
            push(p, frames([{"type": "message_start"}, {"type": "text_start"},
                            {"type": "text_delta", "content":
                             "Here is the first part of a long answer that was "
                             "cut off before it could finish in detail"},
                            {"type": "text_end"},
                            {"type": "message_end", "finish_reason": "length"}],
                           final=True, gen={"truncated": True, "max_tokens": 100},
                           chat=True), end=True)
            p.wait_for_timeout(1600); m = p.evaluate(M)
            check(f"{w} truncated: plain notice, Continue target, no chips, transparent",
                  "Stopped at the length limit" in (m["notice"] or "")
                  and len(m["cont"]) == 1
                  and m["cont"][0][1][3] >= (44 if mob else 36)
                  and m["chips"] == [] and sugg["n"] == 0
                  and m["bg"][3] == "rgba(0, 0, 0, 0)|0px" and m["ov"] == 0,
                  str(m["cont"])[:120])
            cont = p.locator(".continue-reply-btn").last
            cont.scroll_into_view_if_needed(); cont.focus()
            p.keyboard.press("Enter"); p.wait_for_timeout(700)
            m = p.evaluate(M)
            check(f"{w} continuing: one visible reply (old hidden), no Continue, seed kept, focus box",
                  m["asstVisible"] == 1 and m["asstHidden"] == ["none"]
                  and m["cont"] == [] and "first part" in m["reply"]
                  and m["active"] == "messageInput" and m["stopVis"]
                  and m["ov"] == 0,
                  f"vis={m['asstVisible']} hidden={m['asstHidden']} active={m['active']}")
            push(p, frames([{"type": "message_start"}, {"type": "text_start"},
                            {"type": "text_delta",
                             "content": " and here is the rest, now complete."},
                            {"type": "text_end"},
                            {"type": "message_end", "finish_reason": "stop"}],
                           final=True, chat=True), end=True)
            p.wait_for_timeout(1600); m = p.evaluate(M)
            check(f"{w} continued done: single complete reply, notice gone, focus not body",
                  m["asstVisible"] == 1 and "now complete" in m["reply"]
                  and m["notice"] is None and m["cont"] == []
                  and m["active"] == "messageInput" and m["ov"] == 0,
                  f"active={m['active']} reply={m['reply'][-60:]}")

            # Stop mid-text.
            p.keyboard.press("Control+k"); p.wait_for_timeout(900)
            p.locator("#messageInput").fill("stop mid reply")
            p.locator("#sendBtn").click(); p.wait_for_timeout(500)
            push(p, frames([{"type": "message_start"}, {"type": "text_start"},
                            {"type": "text_delta",
                             "content": "Partial words before stopping here."}],
                           chat=True))
            p.wait_for_timeout(600)
            p.locator("#stopBtn").click(); p.wait_for_timeout(1600)
            m = p.evaluate(M)
            check(f"{w} stopped: Stopped label, partial kept, Continue offered, no chips",
                  m["phase"] == "stopped" and m["label"].startswith("Stopped")
                  and "Partial words" in m["reply"] and len(m["cont"]) == 1
                  and m["chips"] == [] and m["ov"] == 0,
                  f"label={m['label']} cont={m['cont']}")
            ctx.close()

        for pref in ("hide", "expand"):
            ctx = browser.new_context(viewport={"width": 390, "height": 844},
                                      has_touch=True, is_mobile=True,
                                      service_workers="block")
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});"
                f"localStorage.setItem('sangam:thinking-display','{pref}');")
            ctx.add_init_script(STREAM_JS)
            p = ctx.new_page(); p.set_default_timeout(20000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            p.route("**/api/**", lambda r, _q=None:
                    r.fulfill(status=200, content_type="application/json",
                              body='{"suggestions":[]}')
                    if "follow-up-suggestions" in r.request.url
                    else r.continue_())
            base.login_ui(p, furl, "p118cprobe"); p.wait_for_timeout(1500)
            p.locator("#messageInput").fill("explain again")
            p.locator("#sendBtn").click(); p.wait_for_timeout(500)
            push(p, frames([{"type": "message_start"},
                            {"type": "reasoning_start"},
                            {"type": "reasoning_delta",
                             "content": "Secret reasoning words here."},
                            {"type": "reasoning_end"}, {"type": "text_start"},
                            {"type": "text_delta", "content": LONG},
                            {"type": "text_end"},
                            {"type": "message_end", "finish_reason": "stop"}],
                           final=True, chat=True), end=True)
            p.wait_for_timeout(1600)
            summ = p.locator(".msg.assistant .msg-thinking summary").last
            before = p.evaluate(M)
            summ.scroll_into_view_if_needed(); summ.click(); p.wait_for_timeout(400)
            m = p.evaluate(M)
            if pref == "hide":
                check("390 hide pref: expanded steps, reasoning never paints",
                      m["thinkOpen"] is True and len(m["steps"]) >= 3
                      and "Secret reasoning" not in m["reasoning"]
                      and m["ov"] == 0, str(m["steps"])[:140])
            else:
                check("390 expand pref: stays open after done, reasoning shown, click collapses",
                      before["thinkOpen"] is True
                      and "Secret reasoning" in before["reasoning"]
                      and m["thinkOpen"] is False
                      and m["remembered"] == "0", str(before["label"]))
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
