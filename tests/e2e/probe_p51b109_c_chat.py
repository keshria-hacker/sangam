"""P51B109-C probe: chat/composer/Thinking/mic, perfect existing only.

Audit at base 1a7f1dbab (1280x900 + 390x844, real backend + Chromium,
fake SpeechRecognition, intercepted rich reply, delayed chat list):
clean at base — desktop Enter sends / phone Enter newline, composer
growth cap + draft reload, Thinking expand/collapse with real steps,
rich table scrolls inside a labelled region, long word/link/code
overflow 0, message More menu scrolls with ArrowDown/End + fade cue,
Copy toast, edit Escape focus restore, slash/model menus, queue while
generating, Send-while-recording guard, short heights 390x500 /
1280x600 / 320x568.

Measured defects at base, fixed here:
- Phone composer More panel covered the textarea/draft (panel bottom
  777, composer top 734 at 390px); desktop anchored above the whole
  composer, phones only above the controls row.
- Composer dictation showed a timer and a red dot but never the
  words being heard (interim text only showed in a voice
  conversation); a new take briefly showed the last take's timer.
- Every browser voice-typing error said "tap to try again" — a
  refused microphone permission failed the same way forever.
- Cancelling dictation hid the cancel button and dropped focus to
  <body> at both widths.
- The mic toggle had no aria-pressed until the first dictation.
- Words typed while boot was still loading vanished from view when
  boot reopened the draft chat over them (390px: " FRESH" lost).

Run: TMPDIR=/tmp/s109c CB_SHOTS=/tmp/s109c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b109_c_chat.py
"""
from __future__ import annotations
import gzip, json, re, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix8_uiux as base
from playwright.sync_api import sync_playwright

CHECKS = []
def check(name, ok, detail=""):
    CHECKS.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}", flush=True)

FAKE_SR = r"""
window.__fakeSR = {mode:'result'};
class FakeSR {
  start(){ const mode = window.__fakeSR.mode;
    setTimeout(()=>{
      if(mode==='not-allowed' && this.onerror) this.onerror({error:'not-allowed'});
      else if(mode==='network' && this.onerror) this.onerror({error:'network'});
      else if(mode==='result' && this.onresult){
        const r1=[{transcript:'hello sangam please explain'}]; r1.isFinal=false;
        this.onresult({resultIndex:0, results:[r1]});
        setTimeout(()=>{ const r2=[{transcript:'hello sangam please explain photosynthesis'}]; r2.isFinal=true;
          this.onresult({resultIndex:0, results:[r2]}); }, 300);
      }
    }, 200);
  }
  stop(){ setTimeout(()=>{ if(this.onend) this.onend(); }, 50); }
  abort(){ setTimeout(()=>{ if(this.onend) this.onend(); }, 50); }
}
window.SpeechRecognition = FakeSR;
window.webkitSpeechRecognition = FakeSR;
"""

RICH = ("# Big heading\n\nIntro verylongword" + "x" * 120
        + " [long link text here](https://example.com/" + "a" * 80
        + ") `code_" + "y" * 80 + "` end.\n\n"
        "| Col one | Col two | Col three | Col four | Col five | Col six |\n"
        "|---|---|---|---|---|---|\n"
        "| aaaaaaaaaaaaaaaaaaaa | bbbbbbbbbbbbbbbbbbbb | cccccccccccccccccccc "
        "| dddddddddddddddddddd | eeeeeeeeeeeeeeeeeeee | ffffffffffffffffffff |\n\nDone.")

def sse(text):
    frames = [{"type": "message_start"}, {"type": "text_start"},
              {"type": "text_delta", "content": text}, {"type": "text_end"},
              {"type": "message_end", "finish_reason": "stop"}]
    out = "".join("event: response_event\ndata: " + json.dumps(
        {**e, "sequence": i, "message_id": "0000000000ee"}) + "\n\n"
        for i, e in enumerate(frames))
    return out + "event: generation_details\ndata: {}\n\ndata: [DONE]\n\n"

M = r"""()=>{const q=s=>document.querySelector(s),qa=s=>[...document.querySelectorAll(s)];
 const vis=e=>{try{const r=e.getBoundingClientRect();return e.checkVisibility({checkVisibilityCSS:true,checkOpacity:true})&&r.width>0&&r.height>0}catch(_){return false}};
 const box=e=>{if(!e||!vis(e))return null;const r=e.getBoundingClientRect();
  return [Math.round(r.x),Math.round(r.y),Math.round(r.width),Math.round(r.height),Math.round(r.bottom)]};
 const lastA=qa('.msg.assistant').at(-1), more=q('#composerMore:not([hidden])');
 return {ov:document.documentElement.scrollWidth-innerWidth,
  active:document.activeElement?.id||document.activeElement?.tagName,
  val:q('#messageInput')?.value, comp:box(q('#composer')), ta:box(q('#messageInput')),
  micPressed:q('#micBtn')?.getAttribute('aria-pressed'),
  micAria:q('#micBtn')?.getAttribute('aria-label'), mic:box(q('#micBtn')),
  send:box(q('#sendBtn')), cancel:box(q('#dictCancelBtn')),
  timer:q('#dictTimer')?.textContent, timerBox:box(q('#dictTimer')),
  caption:box(q('#dictCaption')), captionTxt:q('#dictCaption')?.textContent||'',
  more:more?box(more):null,
  toasts:qa('.toast.visible').map(e=>e.innerText.replace(/\s+/g,' ').slice(0,160)),
  thinkSummary:box(lastA?.querySelector('.msg-thinking summary')),
  thinkOpen:lastA?.querySelector('.msg-thinking details')?.open,
  thinkTxt:(lastA?.querySelector('.msg-thinking')?.innerText||'').replace(/\s+/g,' ').slice(0,160),
  asstBg:lastA?getComputedStyle(lastA).backgroundColor:null,
  table:lastA?.querySelector('table')?(()=>{const t=lastA.querySelector('table');
    return [box(t.parentElement),t.parentElement.scrollWidth,t.parentElement.clientWidth,
      t.parentElement.tabIndex,t.parentElement.getAttribute('aria-label')]})():null,
  msgs:qa('.msg').length}}"""

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b109probe", "password": "Probe-Test-Password-123"})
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
            ctx.add_init_script(FAKE_SR)
            p = ctx.new_page(); p.set_default_timeout(25000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            state = {"rich": False, "delayChats": False}
            def route(r, _req=None, state=state):
                u = r.request.url
                if state["delayChats"] and "/api/chats" in u and r.request.method == "GET":
                    time.sleep(4)
                if state["rich"] and "/chat/stream" in u and r.request.method == "POST":
                    r.fulfill(status=200, content_type="text/event-stream", body=sse(RICH))
                elif "follow-up-suggestions" in u:
                    r.fulfill(status=200, content_type="application/json",
                              body=json.dumps({"suggestions": []}))
                else:
                    r.continue_()
            p.route("**/api/**", route)
            base.login_ui(p, furl, "p51b109probe"); p.wait_for_timeout(1800)
            m = p.evaluate(M)
            check(f"{w} empty: mic pressed=false at rest, caption hidden, mic beside Send, overflow0",
                  m["micPressed"] == "false" and m["caption"] is None
                  and m["mic"][1] == m["send"][1] and m["mic"][4] <= h
                  and m["ov"] == 0, str(m)[:200])

            # Composer More floats above the whole composer (phone too).
            p.locator("#messageInput").fill("draft words stay visible")
            p.locator("#composerMoreBtn").click(); p.wait_for_timeout(700)
            m = p.evaluate(M)
            check(f"{w} composer More above composer, draft not covered",
                  m["more"] is not None and m["more"][4] <= m["comp"][1] - 4
                  and m["ov"] == 0, f"more={m['more']} comp={m['comp']}")
            p.keyboard.press("Escape"); p.wait_for_timeout(400)
            m = p.evaluate(M)
            check(f"{w} composer More Escape returns focus",
                  m["more"] is None and m["active"] == "composerMoreBtn", str(m["active"]))
            p.locator("#messageInput").fill("")

            # Mic dictation: hearing caption, stop keeps words in draft.
            p.evaluate("()=>{window.__sangamServerStt=false;window.__fakeSR.mode='result';}")
            p.locator("#micBtn").click(); p.wait_for_timeout(900)
            m = p.evaluate(M)
            check(f"{w} mic recording: Hearing caption shows interim words, pressed, cancel, timer fresh",
                  m["caption"] is not None
                  and "hello sangam please explain" in m["captionTxt"]
                  and m["micPressed"] == "true"
                  and m["micAria"] == "Stop dictation and keep the words"
                  and m["cancel"] is not None
                  and (not mobile or m["cancel"][3] >= 44)
                  and m["timer"] in ("0s", "1s") and m["ov"] == 0,
                  f"caption={m['captionTxt']!r} timer={m['timer']}")
            p.locator("#micBtn").click(); p.wait_for_timeout(900)
            m = p.evaluate(M)
            check(f"{w} mic stop: words in draft (not sent), caption hidden, focus composer",
                  m["val"] == "Hello sangam please explain photosynthesis"
                  and m["caption"] is None and m["micPressed"] == "false"
                  and m["active"] == "messageInput" and m["msgs"] == 0,
                  f"val={m['val']!r} active={m['active']}")

            # Cancel: focus back to mic, draft untouched, caption hidden.
            p.locator("#micBtn").click(); p.wait_for_timeout(700)
            p.locator("#dictCancelBtn").click(); p.wait_for_timeout(700)
            m = p.evaluate(M)
            check(f"{w} mic cancel: focus mic (not body), draft kept, caption hidden",
                  m["active"] == "micBtn"
                  and m["val"] == "Hello sangam please explain photosynthesis"
                  and m["caption"] is None and m["micPressed"] == "false",
                  f"active={m['active']} val={m['val']!r}")
            p.locator("#messageInput").fill("")

            # Plain per-error words.
            for mode, needle in [("not-allowed", "Allow the microphone"),
                                 ("network", "connection")]:
                p.evaluate(f"()=>{{window.__sangamServerStt=false;window.__fakeSR.mode='{mode}';}}")
                p.locator("#micBtn").click(); p.wait_for_timeout(1000)
                m = p.evaluate(M)
                check(f"{w} mic error {mode}: plain fix named, caption hidden",
                      any(needle in t for t in m["toasts"])
                      and m["caption"] is None and m["micPressed"] == "false",
                      str(m["toasts"])[:180])
                p.wait_for_timeout(600)

            # Rich reply + Thinking.
            state["rich"] = True
            p.locator("#messageInput").fill("rich please")
            p.locator("#sendBtn").click(); p.wait_for_timeout(3500)
            m = p.evaluate(M)
            check(f"{w} rich: overflow0, transparent, table labelled scroller, Thinking settled",
                  m["ov"] == 0 and m["asstBg"] == "rgba(0, 0, 0, 0)"
                  and m["table"] and m["table"][1] > m["table"][2]
                  and m["table"][3] == 0 and "table" in (m["table"][4] or "")
                  and m["thinkTxt"].startswith("Thought for")
                  and m["thinkOpen"] is False
                  and (not mobile or m["thinkSummary"][3] >= 44),
                  f"table={m['table']} think={m['thinkSummary']} {m['thinkTxt'][:50]}")
            summ = p.locator(".msg.assistant .msg-thinking summary").last
            summ.scroll_into_view_if_needed(); summ.click(); p.wait_for_timeout(500)
            m = p.evaluate(M)
            check(f"{w} Thinking expands to real steps",
                  m["thinkOpen"] is True and "Connecting" in m["thinkTxt"],
                  m["thinkTxt"][:120])
            summ.click(); p.wait_for_timeout(400)

            # Boot reopen must not hide words typed during load.
            state["rich"] = False
            p.locator("#messageInput").fill("saved draft words")
            p.wait_for_timeout(1500)
            state["delayChats"] = True
            p.reload(wait_until="domcontentloaded")
            p.locator("#messageInput").wait_for(state="visible", timeout=9000)
            p.wait_for_timeout(600)
            p.locator("#messageInput").click(timeout=3000)
            p.keyboard.type(" FRESH-TYPED")
            p.wait_for_timeout(6000)
            m = p.evaluate(M)
            check(f"{w} boot: words typed during load stay in view",
                  "FRESH-TYPED" in (m["val"] or "") and m["ov"] == 0,
                  f"val={m['val']!r}")
            state["delayChats"] = False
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
