"""P51B113-C probe: composer + More panel + mic/Speak states.

Audit at base d0802e031 (1280x900 + 390x844, real backend + Chromium,
fake SpeechRecognition/speechSynthesis, in-page stream/TTS delays):
clean at base — draft survives reload/New chat, IME Enter never
sends, Shift+Enter matches the hint at both widths, More floats
above the composer with Arrow/Home/End, queue-while-generating,
transparent assistant output, sidebar law, overflow 0.
Measured defects at base, fixed here:
- Opening Mode (Chat aria-pressed) or Tune (Auto) lit the More dot:
  "some are on" lied forever after merely looking.
- Phone recording pushed Send off-screen (right 415 at 390px), and
  Queue+Stop while generating to 415/459 — Stop unreachable.
- Keyboard Stop disabled itself and dropped focus to <body> for good.
- Speak showed "Stop" while its name/title still said Speak, and
  aria-pressed was absent at rest; mic tooltip taught "Dictate"
  while recording.
- A late recognition result after stop resurrected the "Hearing:"
  caption over an idle mic.

Run: TMPDIR=/tmp/s113c CB_SHOTS=/tmp/s113c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b113_c_composer.py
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

FAKE = r"""
window.__fakeSR={mode:'result'};
class FakeSR{
 start(){const m=window.__fakeSR.mode; setTimeout(()=>{
   if(m!=='result'&&this.onerror) this.onerror({error:m});
   else if(this.onresult){const r=[{transcript:'namaste sangam'}];r.isFinal=false;
     this.onresult({resultIndex:0,results:[r]});
     setTimeout(()=>{const r2=[{transcript:'namaste sangam dost'}];r2.isFinal=true;
       this.onresult({resultIndex:0,results:[r2]});},1400);}
 },150);}
 stop(){setTimeout(()=>this.onend&&this.onend(),40);}
 abort(){setTimeout(()=>this.onend&&this.onend(),40);}
}
window.SpeechRecognition=FakeSR; window.webkitSpeechRecognition=FakeSR;
window.__synth={spoken:[],speaking:false};
try{Object.defineProperty(window,'speechSynthesis',{value:{
 speak(u){window.__synth.spoken.push(u.text);window.__synth.speaking=true;},
 cancel(){window.__synth.speaking=false;},
 resume(){},pause(){},getVoices:()=>[],paused:false,
 get speaking(){return window.__synth.speaking}},configurable:true});}catch(e){}
window.__delayStream=0; window.__delayTts=0;
const __of=window.fetch.bind(window);
window.fetch=async(...a)=>{const u=String(a[0]?.url||a[0]||'');
 if(u.includes('/chat/stream')&&window.__delayStream)
   await new Promise(r=>setTimeout(r,window.__delayStream));
 if(u.includes('/voice/tts')&&window.__delayTts)
   await new Promise(r=>setTimeout(r,window.__delayTts));
 return __of(...a);};
"""

def sse(text):
    frames = [{"type": "message_start"}, {"type": "text_start"},
              {"type": "text_delta", "content": text}, {"type": "text_end"},
              {"type": "message_end", "finish_reason": "stop"}]
    return "".join("event: response_event\ndata: " + json.dumps(
        {**e, "sequence": i, "message_id": "0000000000ee"}) + "\n\n"
        for i, e in enumerate(frames)) + \
        "event: generation_details\ndata: {}\n\ndata: [DONE]\n\n"

M = r"""()=>{const q=s=>document.querySelector(s),qa=s=>[...document.querySelectorAll(s)];
 const vis=e=>{try{const r=e.getBoundingClientRect();
   return e.checkVisibility({checkVisibilityCSS:true,checkOpacity:true})
     &&r.width>0&&r.height>0}catch(_){return false}};
 const box=e=>{if(!e||!vis(e))return null;const r=e.getBoundingClientRect();
   return [Math.round(r.x),Math.round(r.y),Math.round(r.width),
     Math.round(r.height),Math.round(r.bottom),Math.round(r.right)]};
 const info=e=>e?{box:box(e),txt:(e.innerText||'').replace(/\s+/g,' ').trim().slice(0,40),
   aria:e.getAttribute('aria-label'),title:e.title,
   pressed:e.getAttribute('aria-pressed'),exp:e.getAttribute('aria-expanded'),
   dis:e.disabled}:null;
 const lastA=qa('.msg.assistant').at(-1);
 return {ov:document.documentElement.scrollWidth-innerWidth,iw:innerWidth,
  active:document.activeElement?.id||document.activeElement?.tagName,
  val:q('#messageInput')?.value,taTitle:q('#messageInput')?.title,
  comp:box(q('#composer')),send:info(q('#sendBtn')),stop:info(q('#stopBtn')),
  mic:info(q('#micBtn')),moreBtn:info(q('#composerMoreBtn')),
  dotHidden:q('.composer-more-dot')?.hidden,
  more:box(q('#composerMore:not([hidden])')),
  moreHeights:qa('#composerMore>button,#composerMore>.composer-popover-wrap>button')
    .filter(vis).map(e=>Math.round(e.getBoundingClientRect().height)),
  caption:box(q('#dictCaption')),captionTxt:q('#dictCaption')?.textContent||'',
  cancel:info(q('#dictCancelBtn')),
  speak:info(qa('.speak-msg-btn').at(-1)),msgs:qa('.msg').length,
  asstBg:lastA?getComputedStyle(lastA).backgroundColor:null,
  queue:q('[data-chat-field="chatQueue"]')?.innerText?.replace(/\s+/g,' ').slice(0,80),
  sidebar:qa('#sidebar button,.sidebar button').filter(vis)
    .map(e=>(e.innerText||e.getAttribute('aria-label')||'').replace(/\s+/g,' ').trim().slice(0,24)),
  synth:window.__synth}}"""

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b113probe", "password": "Probe-Test-Password-123"})
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in [(1280, 900), (390, 844)]:
            mobile = w < 500
            floor = 44 if mobile else 36
            ctx = browser.new_context(viewport={"width": w, "height": h},
                                      has_touch=mobile, is_mobile=mobile,
                                      service_workers="block")
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
            ctx.add_init_script(FAKE)
            p = ctx.new_page(); p.set_default_timeout(20000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            def route(r, _req=None):
                u = r.request.url
                if "/voice/tts" in u:
                    r.fulfill(status=503, content_type="application/json",
                              body=json.dumps({"detail": "no tts"}))
                elif "/chat/stream" in u and r.request.method == "POST":
                    r.fulfill(status=200, content_type="text/event-stream",
                              body=sse("Hello from Sangam spoken reply."))
                elif "follow-up-suggestions" in u:
                    r.fulfill(status=200, content_type="application/json",
                              body=json.dumps({"suggestions": []}))
                else:
                    r.continue_()
            p.route("**/api/**", route)
            base.login_ui(p, furl, "p51b113probe"); p.wait_for_timeout(1800)
            m = p.evaluate(M)
            check(f"{w} empty: mic/Send/More {floor}px, dot off, sidebar law, overflow0",
                  m["mic"]["box"][3] >= floor and m["send"]["box"][3] >= floor
                  and m["moreBtn"]["box"][3] >= floor and m["dotHidden"] is True
                  and (mobile or any("New chat" in s for s in m["sidebar"])) and m["ov"] == 0,
                  f"mic={m['mic']['box']} send={m['send']['box']} side={m['sidebar'][:4]}")

            # More panel + dot truth: looking at Mode/Tune lights nothing.
            p.locator("#messageInput").fill("draft stays")
            for btn in ("#modeBtn", "#tuneBtn"):
                p.locator("#composerMoreBtn").click(); p.wait_for_timeout(350)
                if btn == "#modeBtn":
                    m = p.evaluate(M)
                    check(f"{w} More above composer, rows >={floor}px, draft kept",
                          m["more"] is not None and m["more"][4] <= m["comp"][1] - 4
                          and min(m["moreHeights"]) >= floor
                          and m["val"] == "draft stays" and m["ov"] == 0,
                          f"more={m['more']} comp={m['comp']} heights={m['moreHeights']}")
                p.locator(btn).click(); p.wait_for_timeout(450)
                p.keyboard.press("Escape"); p.wait_for_timeout(300)
                p.keyboard.press("Escape"); p.wait_for_timeout(300)
                m = p.evaluate(M)
                check(f"{w} {btn} looked-at only: dot off, plain name, focus More",
                      m["dotHidden"] is True
                      and m["moreBtn"]["aria"] == "More message options"
                      and m["more"] is None and m["active"] == "composerMoreBtn",
                      f"dotHidden={m['dotHidden']} aria={m['moreBtn']['aria']}")
            # A real opt-in lights it; turning it off clears it.
            p.locator("#composerMoreBtn").click(); p.wait_for_timeout(300)
            p.locator("#toolsBtn").click(); p.wait_for_timeout(450)
            p.locator('[data-tool="web_search"]').click(); p.wait_for_timeout(400)
            m = p.evaluate(M)
            check(f"{w} web search on: dot on, some-are-on name",
                  m["dotHidden"] is False
                  and m["moreBtn"]["aria"] == "More message options (some are on)",
                  f"dotHidden={m['dotHidden']}")
            p.locator('[data-tool="web_search"]').click(); p.wait_for_timeout(400)
            p.keyboard.press("Escape"); p.wait_for_timeout(250)
            p.keyboard.press("Escape"); p.wait_for_timeout(250)
            m = p.evaluate(M)
            check(f"{w} web search off again: dot off",
                  m["dotHidden"] is True and m["val"] == "draft stays",
                  f"dotHidden={m['dotHidden']} val={m['val']!r}")
            # Arrow journey from the trigger.
            p.locator("#composerMoreBtn").focus()
            p.keyboard.press("ArrowDown"); p.wait_for_timeout(350)
            a1 = p.evaluate(M)["active"]
            p.keyboard.press("End"); p.wait_for_timeout(200)
            a2 = p.evaluate(M)["active"]
            p.keyboard.press("ArrowDown"); p.wait_for_timeout(200)
            a3 = p.evaluate(M)["active"]
            p.keyboard.press("Escape"); p.wait_for_timeout(300)
            check(f"{w} More arrows: enter first, End last, wrap first",
                  (a1, a2, a3) == ("modeBtn", "runsBtn", "modeBtn"),
                  f"{a1}/{a2}/{a3}")

            # IME Enter never sends.
            p.locator("#messageInput").fill("ime draft")
            p.evaluate("""()=>{const ta=document.querySelector('#messageInput');ta.focus();
              ta.dispatchEvent(new CompositionEvent('compositionstart',{bubbles:true,data:'na'}));
              ta.dispatchEvent(new KeyboardEvent('keydown',
                {key:'Enter',bubbles:true,cancelable:true,isComposing:true}));
              ta.dispatchEvent(new CompositionEvent('compositionend',{bubbles:true,data:'na'}));}""")
            p.wait_for_timeout(600)
            m = p.evaluate(M)
            check(f"{w} IME Enter: not sent, draft kept",
                  m["msgs"] == 0 and m["val"] == "ime draft", f"msgs={m['msgs']}")

            # Generating: Stop, Queue, mic on-screen, Stop focus.
            p.evaluate("()=>{window.__delayStream=7000}")
            p.locator("#messageInput").fill("slow question")
            p.locator("#sendBtn").click(); p.wait_for_timeout(1500)
            m = p.evaluate(M)
            check(f"{w} generating: Stop visible, Send hidden",
                  m["stop"]["box"] is not None and m["send"]["box"] is None
                  and m["stop"]["aria"] == "Stop generating", str(m["stop"]))
            p.locator("#messageInput").fill("follow up draft"); p.wait_for_timeout(350)
            m = p.evaluate(M)
            check(f"{w} typed while generating: Queue beside Stop, both on-screen",
                  m["send"]["aria"].startswith("Queue message")
                  and m["send"]["box"][5] <= w and m["stop"]["box"][5] <= w,
                  f"send={m['send']} stop={m['stop']}")
            p.evaluate("()=>{window.__sangamServerStt=false;window.__fakeSR.mode='result';}")
            p.locator("#micBtn").click(); p.wait_for_timeout(500)
            m = p.evaluate(M)
            check(f"{w} recording+generating: mic title plain, Send/Stop on-screen",
                  m["mic"]["title"] == "Stop dictation and keep the words"
                  and m["mic"]["pressed"] == "true"
                  and m["send"]["box"][5] <= w and m["stop"]["box"][5] <= w
                  and m["cancel"]["box"] is not None and m["ov"] == 0,
                  f"mic={m['mic']} send={m['send']['box']} stop={m['stop']['box']}")
            p.locator("#dictCancelBtn").click(); p.wait_for_timeout(500)
            m = p.evaluate(M)
            check(f"{w} mic cancel: focus mic, draft kept, still generating",
                  m["active"] == "micBtn" and m["val"] == "follow up draft"
                  and m["stop"]["box"] is not None, f"active={m['active']}")
            p.locator("#sendBtn").click(); p.wait_for_timeout(600)
            m = p.evaluate(M)
            check(f"{w} queued via Send, queue named",
                  "Queued 1: follow up draft" in (m["queue"] or "")
                  and m["val"] == "", f"queue={m['queue']!r}")
            if mobile:
                p.locator("#stopBtn").click(); p.wait_for_timeout(700)
            else:
                p.locator("#stopBtn").focus()
                p.keyboard.press("Enter"); p.wait_for_timeout(700)
            m = p.evaluate(M)
            check(f"{w} Stop: Stopping state, queued words back in box"
                  + ("" if mobile else ", focus in box not body"),
                  m["stop"]["aria"] == "Stopping…" and m["stop"]["dis"] is True
                  and m["val"] == "follow up draft"
                  and (mobile or m["active"] == "messageInput"),
                  f"stop={m['stop']} active={m['active']} val={m['val']!r}")
            p.wait_for_function(
                "()=>document.querySelector('#stopBtn').classList.contains('hidden')",
                timeout=9000)
            p.wait_for_timeout(400)
            m = p.evaluate(M)
            check(f"{w} settled after Stop: Send back, draft kept, overflow0",
                  m["send"]["box"] is not None and m["stop"]["box"] is None
                  and m["val"] == "follow up draft" and m["ov"] == 0,
                  f"active={m['active']}")
            p.evaluate("()=>{window.__delayStream=0}")

            # Speak states.
            p.locator("#messageInput").fill("speak question")
            p.locator("#sendBtn").click(); p.wait_for_timeout(2500)
            m = p.evaluate(M)
            check(f"{w} reply transparent, Speak pressed=false at rest",
                  m["asstBg"] == "rgba(0, 0, 0, 0)"
                  and m["speak"]["pressed"] == "false"
                  and m["speak"]["aria"] == "Speak: read this message aloud",
                  f"speak={m['speak']}")
            p.evaluate("()=>{window.__delayTts=4000}")
            p.locator(".speak-msg-btn").last.scroll_into_view_if_needed()
            p.locator(".speak-msg-btn").last.click(); p.wait_for_timeout(900)
            m = p.evaluate(M)
            check(f"{w} Speak fetching: Stop words, Stop name/title, pressed",
                  m["speak"]["txt"] == "Stop"
                  and m["speak"]["aria"] == "Stop reading aloud"
                  and m["speak"]["title"] == "Stop reading aloud"
                  and m["speak"]["pressed"] == "true", f"speak={m['speak']}")
            p.locator(".speak-msg-btn").last.click(); p.wait_for_timeout(700)
            p.wait_for_timeout(4000)
            m = p.evaluate(M)
            check(f"{w} Speak stopped in fetching: no late speech, name back",
                  m["synth"]["spoken"] == [] and m["speak"]["pressed"] == "false"
                  and m["speak"]["aria"] == "Speak: read this message aloud",
                  f"synth={m['synth']} speak={m['speak']}")
            p.evaluate("()=>{window.__delayTts=0}")

            # Recording with a draft: Send stays on-screen; late result
            # after an early stop must not resurrect the caption.
            p.locator("#messageInput").fill("draft words here")
            p.evaluate("()=>{window.__sangamServerStt=false;window.__fakeSR.mode='result';}")
            p.locator("#micBtn").click(); p.wait_for_timeout(500)
            m = p.evaluate(M)
            check(f"{w} recording with draft: Send on-screen, caption hearing",
                  m["send"]["box"][5] <= w and "Hearing:" in m["captionTxt"]
                  and m["ov"] == 0,
                  f"send={m['send']['box']} caption={m['captionTxt']!r}")
            p.locator("#micBtn").click(); p.wait_for_timeout(2200)
            m = p.evaluate(M)
            check(f"{w} mic stopped early: caption gone, draft kept, mic idle",
                  m["caption"] is None and m["val"] == "draft words here"
                  and m["mic"]["pressed"] == "false"
                  and m["mic"]["aria"] == "Dictate message",
                  f"caption={m['captionTxt']!r} val={m['val']!r}")

            # Draft survives reload.
            p.wait_for_timeout(1200)
            p.reload(wait_until="domcontentloaded"); p.wait_for_timeout(3000)
            m = p.evaluate(M)
            check(f"{w} draft survives reload, overflow0",
                  m["val"] == "draft words here" and m["ov"] == 0,
                  f"val={m['val']!r}")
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
