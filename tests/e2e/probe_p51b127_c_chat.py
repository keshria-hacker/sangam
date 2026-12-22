"""P51B127-C probe: chat/composer final pass (1280x900 + 390x844).

Real backend + Chromium, push-controlled SSE. Measures: composer
focus, draft preserved on send failure + reload, mic/Speak visible,
Send states (empty/typed/generating-queue/sending), Thinking expand
real steps, Continue, message actions keyboard reach, phone
targets >=44px, overflow 0, no page errors.
Run: TMPDIR=/dev/shm/s127c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b127_c_chat.py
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
window.__streamCtl = null; window.__failNext = false; window.__copied = null;
Object.defineProperty(navigator, 'clipboard', {configurable: true, value: {
  writeText: async t => { window.__copied = t; }}});
class FakeSR {
  start() { setTimeout(() => this.onresult && this.onresult(
    {resultIndex: 0, results: [Object.assign([{transcript: 'hello sangam'}],
      {isFinal: true})]}), 200); }
  stop() { setTimeout(() => this.onend && this.onend(), 40); }
  abort() { setTimeout(() => this.onend && this.onend(), 40); }
}
window.SpeechRecognition = FakeSR; window.webkitSpeechRecognition = FakeSR;
window.__synth = {spoken: []};
try { Object.defineProperty(window, 'speechSynthesis', {value: {
  speak(u) { window.__synth.spoken.push(u.text);
    setTimeout(() => u.onend && u.onend(), 200); },
  cancel() {}, resume() {}, pause() {}, getVoices: () => [],
  paused: false, speaking: false}, configurable: true}); } catch (e) {}
const _fetch = window.fetch.bind(window);
window.fetch = async (url, opts = {}) => {
  const u = String(url);
  if (u.includes('/chat/stream')) {
    if (window.__failNext) { window.__failNext = false;
      throw new TypeError('network down'); }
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
    p.wait_for_timeout(1500)

M = r"""()=>{const q=s=>document.querySelector(s),qa=s=>[...document.querySelectorAll(s)];
 const vis=e=>{try{return e.checkVisibility({checkVisibilityCSS:true,checkOpacity:true})}catch(_){return false}};
 const box=e=>{if(!e||!vis(e))return null;const r=e.getBoundingClientRect();
  return [Math.round(r.x),Math.round(r.y),Math.round(r.width),Math.round(r.height)]};
 const a=qa('.msg.assistant').filter(vis).at(-1), th=a?.querySelector('.msg-thinking');
 const send=q('#sendBtn');
 return {ov:document.documentElement.scrollWidth-innerWidth,
  active:document.activeElement?.id||document.activeElement?.className||'BODY',
  activeAria:document.activeElement?.getAttribute?.('aria-label'),
  val:q('#messageInput')?.value,
  ph:q('#messageInput')?.placeholder,
  hint:q('#messageInput')?.getAttribute('aria-description'),
  enterkeyhint:q('#messageInput')?.getAttribute('enterkeyhint'),
  send:{aria:send?.getAttribute('aria-label'),title:send?.title,
        empty:send?.dataset.empty,sending:send?.dataset.sending,
        dis:send?.disabled,box:box(send)},
  stopVis:q('#stopBtn')?vis(q('#stopBtn')):false,
  stopBox:box(q('#stopBtn')),
  mic:{aria:q('#micBtn')?.getAttribute('aria-label'),
       pressed:q('#micBtn')?.getAttribute('aria-pressed'),box:box(q('#micBtn'))},
  compBtns:qa('#composer button').filter(vis).map(e=>[
    e.id||e.getAttribute('aria-label'),box(e)]),
  reply:a?.querySelector('.assistant-response')?.innerText||'',
  bg:a?getComputedStyle(a).backgroundColor+'|'+getComputedStyle(a).borderTopWidth:null,
  thinkOpen:th?.querySelector('details')?.open,
  label:th?.querySelector('.thinking-label')?.textContent,
  steps:qa('.msg.assistant .thinking-step-text').filter(vis).map(e=>e.textContent),
  cont:qa('.continue-reply-btn').filter(vis).map(e=>[e.innerText,box(e)]),
  notice:a?.querySelector('.msg-truncated-notice')?.innerText||null,
  actions:[...(a?.querySelectorAll('.msg-actions > button')||[])].filter(vis).map(e=>[
    e.getAttribute('aria-label')||e.innerText.trim(),box(e),e.tabIndex]),
  speak:(()=>{const e=a?.querySelector('.speak-msg-btn');
    return e?{aria:e.getAttribute('aria-label'),box:box(e),
              pressed:e.getAttribute('aria-pressed')}:null})(),
  userMsgs:qa('.msg.user').filter(vis).map(e=>e.innerText.trim().slice(0,60)),
  toasts:qa('.toast.visible').map(e=>e.innerText.replace(/\s+/g,' ').slice(0,140)),
  copied:window.__copied, synth:window.__synth.spoken,
  body:document.body.innerText.replace(/\s+/g,' ').slice(-600),
  moreExp:qa('.msg-more-btn').filter(vis).at(-1)?.getAttribute('aria-expanded'),
  userActions:qa('.msg.user .msg-actions > button').filter(vis).map(e=>[
    e.getAttribute('aria-label')||e.innerText.trim(),box(e)]),
  compH:Math.round(q('#composer')?.getBoundingClientRect().height||0),
  ta:{h:Math.round(q('#messageInput')?.getBoundingClientRect().height||0),
      sh:q('#messageInput')?.scrollHeight, ch:q('#messageInput')?.clientHeight}}}"""

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p127cprobe", "password": "Probe-Test-Password-123"})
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
                              body=json.dumps({"suggestions": []}))
                elif "/voice/tts" in u:
                    r.fulfill(status=503, content_type="application/json",
                              body='{"detail":"no tts"}')
                else:
                    r.continue_()
            p.route("**/api/**", route)
            base.login_ui(p, furl, "p127cprobe"); p.wait_for_timeout(1600)
            m = p.evaluate(M)
            small = [b for b in m["compBtns"] if b[1] and b[1][3] < floor]
            check(f"{w} empty: Send quiet+truthful, mic visible, targets, ov0",
                  m["send"]["empty"] == "true"
                  and "type something first" in (m["send"]["aria"] or "")
                  and m["send"]["box"] and m["mic"]["box"]
                  and m["mic"]["pressed"] == "false"
                  and not small and m["ov"] == 0,
                  f"send={m['send']} mic={m['mic']} small={small}")
            side = p.evaluate("""()=>{const vis=e=>{try{return e.checkVisibility()}catch(_){return false}};
              const q=s=>document.querySelector(s);
              return {newChat:!!q('#newChatBtn') && (innerWidth>900 ? vis(q('#newChatBtn')) : true),
                search:!![...document.querySelectorAll('button,input')].find(e=>
                  (innerWidth>900?vis(e):true)&&/search/i.test(e.getAttribute('aria-label')||e.placeholder||'')),
                nav:[...document.querySelectorAll('.sidebar nav button, .sidebar .nav-item')]
                  .filter(vis).map(e=>e.innerText.trim().slice(0,30))}}""")
            check(f"{w} sidebar law: New chat + Search present, no nav wall",
                  side["newChat"] and side["search"] and len(side["nav"]) <= 3
                  and m["ov"] == 0, f"side={side}")
            check(f"{w} hint truth: aria-description + enterkeyhint",
                  bool(m["hint"]) and (("Tap Send" in m["hint"]
                    and m["enterkeyhint"] == "enter") if mob else
                    ("Enter to send" in m["hint"]
                     and m["enterkeyhint"] == "send")),
                  f"hint={m['hint']!r} ekh={m['enterkeyhint']}")

            # Quiet Send click focuses box, sends nothing.
            p.locator("#sendBtn").click(); p.wait_for_timeout(400); m = p.evaluate(M)
            check(f"{w} empty Send click: focus in box, nothing sent",
                  m["active"] == "messageInput" and m["userMsgs"] == []
                  and m["ov"] == 0, f"active={m['active']}")

            # Spaces only stays quiet; real words light Send.
            p.locator("#messageInput").fill("   "); p.wait_for_timeout(300)
            m = p.evaluate(M)
            spaces_quiet = m["send"]["empty"] == "true"
            p.locator("#messageInput").fill("hello sangam plan my day")
            p.wait_for_timeout(300); m = p.evaluate(M)
            check(f"{w} Send states: spaces quiet, words lit+Send name",
                  spaces_quiet and m["send"]["empty"] == "false"
                  and m["send"]["aria"] == "Send message" and m["ov"] == 0,
                  f"send={m['send']}")

            # Draft survives reload (debounced save, then reload).
            p.wait_for_timeout(1200)
            p.reload(); p.wait_for_timeout(2200); m = p.evaluate(M)
            check(f"{w} draft survives reload",
                  m["val"] == "hello sangam plan my day" and m["ov"] == 0,
                  f"val={m['val']!r}")

            # Send failure: draft restored, plain error, focus usable.
            p.evaluate("()=>{window.__failNext=true;}")
            p.locator("#messageInput").focus()
            if mob:
                p.locator("#sendBtn").click()
            else:
                p.keyboard.press("Enter")
            p.wait_for_timeout(1300); m = p.evaluate(M)
            check(f"{w} send failure: draft kept, error named, Send back",
                  m["val"] == "hello sangam plan my day"
                  and m["send"]["box"] is not None and not m["stopVis"]
                  and any(t in m["body"] for t in
                          ("No reply", "could not", "failed", "try again",
                           "Try again", "network"))
                  and m["ov"] == 0,
                  f"val={m['val']!r} toasts={m['toasts']} body={m['body'][-220:]!r}")

            # Newline key truth: Shift+Enter desktop / Enter phone.
            p.locator("#messageInput").focus()
            p.keyboard.press("End")
            p.keyboard.press("Shift+Enter" if not mob else "Enter")
            p.keyboard.type("second line"); p.wait_for_timeout(400); m = p.evaluate(M)
            check(f"{w} newline key: draft grows, nothing sent",
                  m["val"] == "hello sangam plan my day\nsecond line"
                  and not m["stopVis"] and m["ov"] == 0, f"val={m['val']!r}")
            p.locator("#messageInput").fill("hello sangam plan my day")

            # Successful send with Thinking; queue state while generating.
            p.locator("#sendBtn").click(); p.wait_for_timeout(600)
            push(p, frames([
                {"_status": "Reading your files to be sure…"},
                {"type": "message_start"}, {"type": "reasoning_start"},
                {"type": "reasoning_delta",
                 "content": "First I check the day, then plan it."}], chat=True))
            p.wait_for_timeout(600); m = p.evaluate(M)
            check(f"{w} generating: Stop visible, Thinking open real steps, transparent",
                  m["stopVis"] and m["thinkOpen"] is True
                  and any("Reading your files" in s for s in m["steps"])
                  and m["bg"] == "rgba(0, 0, 0, 0)|0px" and m["ov"] == 0,
                  f"steps={m['steps']} bg={m['bg']}")
            p.locator("#messageInput").fill("one more thing")
            p.wait_for_timeout(400); m = p.evaluate(M)
            check(f"{w} generating+words: Send is Queue beside Stop, targets",
                  "Queue message" in (m["send"]["aria"] or "")
                  and m["send"]["box"] and m["stopBox"]
                  and m["send"]["box"][3] >= floor
                  and m["stopBox"][3] >= floor and m["ov"] == 0,
                  f"send={m['send']} stop={m['stopBox']}")
            p.locator("#sendBtn").click(); p.wait_for_timeout(500); m = p.evaluate(M)
            check(f"{w} Queue click: words held, still generating, box clear",
                  m["val"] == "" and m["stopVis"] and m["ov"] == 0,
                  f"val={m['val']!r} body={m['body'][-160:]!r}")
            # Collapse then expand Thinking by keyboard.
            summ = p.locator(".msg.assistant .msg-thinking summary").last
            summ.scroll_into_view_if_needed(); summ.focus()
            p.keyboard.press("Space"); p.wait_for_timeout(350)
            collapsed = p.evaluate(M)["thinkOpen"]
            p.keyboard.press("Space"); p.wait_for_timeout(350); m = p.evaluate(M)
            check(f"{w} Thinking keyboard collapse+expand, steps still real",
                  collapsed is False and m["thinkOpen"] is True
                  and any("Reading your files" in s for s in m["steps"]),
                  f"collapsed={collapsed} open={m['thinkOpen']}")
            push(p, frames([{"type": "reasoning_end"}, {"type": "text_start"},
                            {"type": "text_delta",
                             "content": "Here is your calm plan for today."},
                            {"type": "text_end"},
                            {"type": "message_end", "finish_reason": "stop"}],
                           final=True), end=True)
            p.wait_for_timeout(1700)
            reply(p, "Queued answer arrives after the first reply.")
            m = p.evaluate(M)
            check(f"{w} queued message auto-sent and answered",
                  "Queued answer" in m["reply"]
                  and any("one more thing" in u for u in m["userMsgs"])
                  and m["ov"] == 0,
                  f"users={m['userMsgs']} reply={m['reply'][:60]!r}")
            small_a = [a for a in m["actions"] if a[1] and a[1][3] < floor]
            check(f"{w} done: Thought-for, Speak visible, actions named+targets, ov0",
                  m["label"] is None or (m["label"] or "").startswith("Thought for")
                  and m["speak"] and m["speak"]["box"]
                  and m["speak"]["box"][3] >= floor
                  and len(m["actions"]) >= 3 and not small_a
                  and all(a[0] for a in m["actions"]) and m["ov"] == 0,
                  f"actions={m['actions']} speak={m['speak']}")

            # Message actions keyboard reach: focus first, arrow/Home/End, Copy.
            first = p.locator(".msg.assistant .msg-actions > button").first
            first.scroll_into_view_if_needed(); first.focus()
            p.keyboard.press("ArrowRight"); p.wait_for_timeout(250)
            m1 = p.evaluate(M)
            p.keyboard.press("End"); p.wait_for_timeout(250); m2 = p.evaluate(M)
            p.keyboard.press("Home"); p.wait_for_timeout(250); m3 = p.evaluate(M)
            check(f"{w} actions keyboard: arrows/Home/End move within row",
                  m1["activeAria"] and m1["activeAria"] != m3["activeAria"]
                  and m2["activeAria"] and m2["activeAria"] != m1["activeAria"]
                  and m3["activeAria"] == m["actions"][0][0],
                  f"r={m1['activeAria']} end={m2['activeAria']} home={m3['activeAria']}")
            # Speak by keyboard.
            sp = p.locator(".speak-msg-btn").last
            sp.scroll_into_view_if_needed(); sp.focus()
            p.keyboard.press("Enter"); p.wait_for_timeout(1400); m = p.evaluate(M)
            check(f"{w} Speak keyboard: reply spoken, pressed back false",
                  m["synth"] and "Queued answer" in m["synth"][-1]
                  and m["speak"]["pressed"] == "false",
                  f"synth={m['synth']}")

            # Truncated -> Continue by keyboard, draft kept.
            p.keyboard.press("Control+k"); p.wait_for_timeout(900)
            p.locator("#messageInput").fill("long answer please")
            p.locator("#sendBtn").click(); p.wait_for_timeout(500)
            reply(p, "First part of a long answer cut off here",
                  finish="length", gen={"truncated": True, "max_tokens": 100})
            m = p.evaluate(M)
            check(f"{w} truncated: plain notice + Continue target",
                  "Stopped at the length limit" in (m["notice"] or "")
                  and len(m["cont"]) == 1 and m["cont"][0][1][3] >= floor
                  and m["ov"] == 0, f"cont={m['cont']} notice={m['notice']}")
            p.locator("#messageInput").fill("draft before continue")
            cont = p.locator(".continue-reply-btn").last
            cont.scroll_into_view_if_needed(); cont.focus()
            p.keyboard.press("Enter"); p.wait_for_timeout(700); m = p.evaluate(M)
            check(f"{w} Continue keyboard: draft kept, focus in box",
                  m["val"] == "draft before continue"
                  and m["active"] == "messageInput" and m["cont"] == []
                  and m["ov"] == 0, f"active={m['active']} val={m['val']!r}")
            reply(p, " and the rest of the answer arrives here now.")
            m = p.evaluate(M)
            check(f"{w} Continue done: full reply, draft still kept, ov0",
                  "rest of the answer" in m["reply"]
                  and m["val"] == "draft before continue" and m["ov"] == 0,
                  f"reply={m['reply'][:90]!r} val={m['val']!r}")


            # Copy message by keyboard: exact reply text.
            cp = p.locator(".msg.assistant .msg-actions > button").last
            # first action of last message: use evaluate focus by name
            p.evaluate("""()=>{const a=[...document.querySelectorAll('.msg.assistant')]
              .at(-1); a.querySelector('.msg-actions > button').focus();}""")
            p.keyboard.press("Enter"); p.wait_for_timeout(700); m = p.evaluate(M)
            check(f"{w} Copy keyboard: exact reply copied",
                  "rest of the answer" in (m["copied"] or "") and m["ov"] == 0,
                  f"copied={str(m['copied'])[:80]!r}")
            # Composer More panel: Escape returns focus to its button.
            p.locator("#composerMoreBtn").click(); p.wait_for_timeout(600)
            opened = p.evaluate("""()=>{const e=document.querySelector('#composerMore');
              return e && e.checkVisibility()}""")
            p.keyboard.press("Escape"); p.wait_for_timeout(500); m = p.evaluate(M)
            check(f"{w} composer More: opens, Escape focus back to More",
                  opened and m["active"] == "composerMoreBtn" and m["ov"] == 0,
                  f"opened={opened} active={m['active']}")
            # Tab from composer reaches a named control, never body.
            p.locator("#messageInput").focus()
            p.keyboard.press("Tab"); p.wait_for_timeout(300); m = p.evaluate(M)
            check(f"{w} Tab from box: named control, not body",
                  m["active"] != "BODY" and bool(m["activeAria"] or m["active"])
                  and m["ov"] == 0,
                  f"active={m['active']} aria={m['activeAria']}")
            # More menu keyboard: open, Escape returns focus to More.
            more = p.locator(".msg.assistant .msg-actions > button").last
            more.scroll_into_view_if_needed(); more.focus()
            p.keyboard.press("Enter"); p.wait_for_timeout(600)
            menu = p.evaluate("""()=>{const vis=e=>{try{return e.checkVisibility()}catch(_){return false}};
              const items=[...document.querySelectorAll('[role=menu] [role=menuitem], .msg-more-menu button')]
                .filter(vis).map(e=>[e.getAttribute('aria-label')||e.innerText.trim(),Math.round(e.getBoundingClientRect().height)]);
              return {items, active:document.activeElement?.getAttribute?.('aria-label')
                ||document.activeElement?.innerText?.trim()?.slice(0,40)}}""")
            p.keyboard.press("ArrowDown"); p.wait_for_timeout(350)
            menu2 = p.evaluate(M)
            p.keyboard.press("Escape"); p.wait_for_timeout(500); m = p.evaluate(M)
            check(f"{w} More menu: items named, Escape focus back to More",
                  len(menu["items"]) >= 2 and all(i[0] for i in menu["items"])
                  and all(i[1] >= floor for i in menu["items"])
                  and menu2["activeAria"] == menu["items"][0][0]
                  and m["activeAria"] == "More message actions"
                  and m["moreExp"] == "false" and m["ov"] == 0,
                  f"menu={menu} arrow={menu2['activeAria']} active={m['activeAria']}")
            # Long draft: composer capped, textarea scrolls, Send reachable.
            p.locator("#messageInput").fill("\n".join(
                f"line {i} of a very long draft message" for i in range(30)))
            p.wait_for_timeout(500); m = p.evaluate(M)
            check(f"{w} long draft: composer capped, box scrolls, Send on-screen",
                  m["compH"] <= (420 if mob else 380) and m["ta"]["sh"] > m["ta"]["ch"]
                  and m["send"]["box"] and m["send"]["box"][1] + m["send"]["box"][3] <= h
                  and m["ov"] == 0,
                  f"compH={m['compH']} ta={m['ta']} send={m['send']['box']}")
            p.locator("#messageInput").fill("")

            # Edit own message by keyboard; Escape cancels, focus back.
            p.evaluate("""()=>{const b=[...document.querySelectorAll('.msg.user .msg-edit-btn')].at(-1);
              b.scrollIntoView({block:'center'}); b.focus();}""")
            p.keyboard.press("Enter"); p.wait_for_timeout(600)
            ed = p.evaluate("""()=>{const ta=document.querySelector('.msg-edit-textarea');
              const btns=[...document.querySelectorAll('.msg-edit-actions button')]
                .map(e=>[e.innerText.trim(),Math.round(e.getBoundingClientRect().height)]);
              return {val:ta?.value, focused:document.activeElement===ta, btns}}""")
            p.keyboard.press("Escape"); p.wait_for_timeout(600); m = p.evaluate(M)
            check(f"{w} Edit message: editor focused+targets, Escape focus back",
                  ed["focused"] and ed["val"] and ed["btns"]
                  and all(b[1] >= floor for b in ed["btns"])
                  and m["activeAria"] == "Edit message" and m["ov"] == 0,
                  f"ed={ed} active={m['activeAria']}")
            # Regenerate by keyboard: streams, focus never body.
            p.evaluate("""()=>{const a=[...document.querySelectorAll('.msg.assistant')].at(-1);
              const b=a.querySelector('.regenerate-btn'); b.scrollIntoView({block:'center'}); b.focus();}""")
            p.keyboard.press("Enter"); p.wait_for_timeout(700); m = p.evaluate(M)
            regen_focus = m["active"]
            reply(p, "Regenerated answer, fresh and complete.")
            m = p.evaluate(M)
            check(f"{w} Regenerate keyboard: new reply, focus in box not body",
                  "Regenerated answer" in m["reply"]
                  and regen_focus == "messageInput"
                  and m["active"] == "messageInput" and m["ov"] == 0,
                  f"during={regen_focus} after={m['active']} reply={m['reply'][:60]!r}")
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
