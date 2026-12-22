"""P51B97-C probe: first-open journey, perfect existing only.

Audit at base 643df4018 (1280x900 + 390x844): pure welcome (empty
chalk scene, framed Krishna, Namaste/shloka, language, Begin, no
form fields) -> click -> create account -> chat empty with first-run
setup (no model) -> skip/banner/dismiss -> onboarding card; login on
mobile; draft survives reload, suggestion, no-model send and an
aborted send; Thinking shows real steps then "Thought for Xs",
assistant output transparent, Speak on the reply; overflow 0,
unnamed 0, mobile targets >=44, desktop auth/setup >=40 (composer/
tab 36px aligned mouse row, 44 coarse, is the documented rhythm).

Measured defects at base, fixed here:
- Picking Hindi on the welcome screen changed nothing visible: the
  pack loads on demand and the welcome/auth words were painted
  before it landed, with no repaint on arrival (reload fixed it).
- A failed sign-in error greeted the person again after Back to
  welcome -> Begin, before any new attempt.
- Dismissing the setup banner dropped keyboard focus to <body>.

Run: TMPDIR=/dev/shm/s97c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b97_c_firstopen.py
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

MEASURE = """(rootSel)=>{const root=rootSel?document.querySelector(rootSel):document.body;
 const els=[...root.querySelectorAll('button,input,select,textarea,a[href],summary,[role=button],[role=tab]')];
 const vis=e=>{try{const r=e.getBoundingClientRect();
   return e.checkVisibility({checkVisibilityCSS:true,checkOpacity:true})
     &&r.width>0&&r.height>0&&!e.closest('[aria-hidden=true],.sr-only')}catch(_){return false}};
 const name=e=>(e.getAttribute('aria-label')||e.innerText||e.placeholder||e.title||'')
   .trim().replace(/\\s+/g,' ').slice(0,45);
 const small=[],noname=[];
 for(const e of els){if(!vis(e)||e.disabled)continue;
  const t=(e.type==='checkbox'||e.type==='radio')?(e.closest('label')||e):e;
  const r=t.getBoundingClientRect();
  if(r.height<39.5||r.width<39.5)
    small.push([e.id||e.className.toString().slice(0,30),name(e),Math.round(r.width),Math.round(r.height)]);
  const lab=e.getAttribute('aria-label')||e.getAttribute('aria-labelledby')
    ||(e.id&&document.querySelector(`label[for="${e.id}"]`))||e.closest('label')
    ||(e.innerText||'').trim();
  if(!lab)noname.push([e.tagName,e.id,e.className.toString().slice(0,40)]);}
 return {overflow:document.documentElement.scrollWidth-innerWidth,small,noname,
  active:document.activeElement?.id||document.activeElement?.tagName}}"""

STATE = """()=>{const q=s=>document.querySelector(s);
 const vis=s=>{const e=q(s);return !!(e&&e.checkVisibility({checkVisibilityCSS:true,checkOpacity:true}))};
 const txt=s=>(q(s)?.innerText||'').trim().replace(/\\s+/g,' ').slice(0,400);
 const rect=s=>{const e=q(s);if(!e)return null;const r=e.getBoundingClientRect();
   return [Math.round(r.y),Math.round(r.width),Math.round(r.height),Math.round(r.bottom)]};
 const am=q('.msg.assistant');
 return {stage:q('#authForm')?.dataset.stage,mode:q('#authForm')?.dataset.mode,
  welcomeStage:vis('#authWelcomeStage'),signinStage:vis('#authSigninStage'),
  greeting:txt('#authWelcomeGreeting'),caption:txt('#authWelcomeCaption'),
  shloka:txt('#authWelcomeShloka'),tagline:txt('#authWelcomeTagline'),
  hint:txt('#authWelcomeHint'),begin:txt('#authBegin'),
  art:q('#authWelcomeFrame img')?.getAttribute('src')||'',
  authInputs:[...document.querySelectorAll('#authOverlay input')].filter(e=>e.checkVisibility({checkVisibilityCSS:true})).length,
  authTitle:txt('#authTitle'),submit:txt('#authSubmit'),confirm:vis('#authConfirmWrap'),
  authErr:txt('#authError'),authErrVis:vis('#authError'),username:q('#authUsername')?.value,
  active:document.activeElement?.id||document.activeElement?.tagName,
  setup:vis('#firstRunSetup'),banner:vis('#setupBanner'),onboarding:vis('#onboardingHint'),
  chatWelcome:vis('#welcomeScreen'),modelBtn:txt('#modelSelectorBtn'),
  mic:rect('#micBtn'),send:rect('#sendBtn'),micVis:vis('#micBtn'),sendVis:vis('#sendBtn'),
  draft:q('#messageInput')?.value,messages:(q('#messages')?.innerText||'').replace(/\s+/g,' ').slice(0,1600),toast:txt('.toast-container'),
  thinking:txt('.msg-thinking'),thinkingOpen:q('.msg-thinking details')?.open,
  speak:[...document.querySelectorAll('.speak-msg-btn')].some(e=>e.checkVisibility({checkVisibilityCSS:true,checkOpacity:true})),errorState:vis('#errorState'),errorTxt:txt('#errorState'),
  assistantBg:am?getComputedStyle(am).backgroundColor:'',
  assistantBodyBg:am?.querySelector('.msg-body')?getComputedStyle(am.querySelector('.msg-body')).backgroundColor:''}}"""

DESKTOP_SMALL_OK = {"mainTab", "tabAdd", "messageInput", "modelSelectorBtn",
                    "attachBtn", "sourcesBtn", "pill-control",
                    "composerMoreBtn", "micBtn", "sendBtn", "tokenCounter",
                    "setupBannerBtn"}


def nomodel_route(route):
    if "/models" in route.request.url and route.request.method == "GET":
        route.fulfill(status=200, content_type="application/json",
                      body=json.dumps({"models": [], "providers": []}))
    else:
        route.continue_()


def new_page(browser, burl, w, h, errors, nomodel=False):
    ctx = browser.new_context(viewport={"width": w, "height": h},
                              has_touch=w < 500, is_mobile=w < 500,
                              service_workers="block")
    ctx.add_init_script(
        f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
    p = ctx.new_page()
    p.set_default_timeout(20000)
    p.on("pageerror", lambda e: errors.append(str(e)))
    if nomodel:
        p.route("**/api/**", nomodel_route)
    return ctx, p


def run(furl, burl):
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])

        # ---- Desktop 1280: pure welcome -> create -> no-model chat ----
        ctx, p = new_page(browser, burl, 1280, 900, errors, nomodel=True)
        p.goto(furl, wait_until="domcontentloaded"); p.wait_for_timeout(1800)
        s = p.evaluate(STATE); m = p.evaluate(MEASURE, "#authOverlay")
        check("1280 pure welcome: chalk Krishna, Namaste/shloka, no form fields, Begin focused",
              s["stage"] == "welcome" and s["mode"] == "register"
              and s["welcomeStage"] and not s["signinStage"]
              and "welcome-krishna-chalk" in s["art"]
              and "Namaste" in s["greeting"] and "Krishna" in s["caption"]
              and len(s["shloka"]) > 20 and s["authInputs"] == 0
              and s["active"] == "authBegin", str(s)[:300])
        check("1280 welcome overflow0 targets>=40 named",
              m["overflow"] == 0 and not m["small"] and not m["noname"], str(m))
        seen = []
        for _ in range(4):
            p.keyboard.press("Tab"); p.wait_for_timeout(70)
            seen.append(p.evaluate("""()=>{const e=document.activeElement,cs=getComputedStyle(e);
              return [e.id,cs.outlineStyle+' '+cs.outlineWidth]}"""))
        check("1280 welcome Tab cycles language/Begin with visible focus",
              [x[0] for x in seen] == ["authWelcomeLang", "authBegin"] * 2
              and all(x[1].startswith("solid") for x in seen), str(seen))
        # Language pick repaints once the pack lands (defect 1).
        p.locator("#authWelcomeLang").select_option("hi"); p.wait_for_timeout(1500)
        s = p.evaluate(STATE)
        check("1280 Hindi pick repaints welcome words without reload",
              "संगम का अर्थ" in s["tagline"] and s["begin"] == "शुरू करें"
              and "आगे बढ़ने" in s["hint"], str(s)[:240])
        p.locator("#authWelcomeLang").select_option("en"); p.wait_for_timeout(800)
        s = p.evaluate(STATE)
        check("1280 English pick repaints back",
              s["begin"] == "Begin" and "confluence" in s["tagline"], str(s)[:160])
        # Click anywhere (tagline) -> create account.
        p.locator("#authWelcomeTagline").click(); p.wait_for_timeout(700)
        s = p.evaluate(STATE); m = p.evaluate(MEASURE, "#authOverlay")
        check("1280 click anywhere -> create account, username focused, targets>=40 named overflow0",
              s["stage"] == "auth" and s["authTitle"] == "Create your Sangam account"
              and s["submit"] == "Create account" and s["confirm"]
              and s["active"] == "authUsername"
              and m["overflow"] == 0 and not m["small"] and not m["noname"],
              str(s)[:200] + str(m))
        p.locator("#authUsername").fill("p51b97probe")
        p.locator("#authPassword").fill("Probe-Test-Password-123")
        p.locator("#authConfirmPassword").fill("Different-Password-123")
        p.locator("#authSubmit").click(); p.wait_for_timeout(1200)
        s = p.evaluate(STATE)
        check("1280 password mismatch: plain error, focus on confirm",
              s["authErrVis"] and "do not match" in s["authErr"]
              and s["active"] == "authConfirmPassword", str(s)[:200])
        p.locator("#authConfirmPassword").fill("Probe-Test-Password-123")
        p.locator("#authSubmit").click(); p.wait_for_timeout(4000)
        s = p.evaluate(STATE); m = p.evaluate(MEASURE, None)
        ms = p.evaluate(MEASURE, "#firstRunSetup")
        check("1280 created -> empty chat + first-run setup, mic/Send visible in viewport, composer focused",
              s["setup"] and s["chatWelcome"] and s["modelBtn"] == "No model yet"
              and s["micVis"] and s["sendVis"] and s["mic"][3] <= 900 and s["send"][3] <= 900
              and s["active"] == "messageInput", str(s)[:300])
        check("1280 chat overflow0 named; small targets only documented 36px mouse row",
              m["overflow"] == 0 and not m["noname"]
              and all(x[0] in DESKTOP_SMALL_OK for x in m["small"])
              and not ms["small"] and not ms["noname"], str(m) + str(ms))
        # Draft through skip -> banner -> dismiss (defect 3 focus).
        p.locator("#messageInput").fill("draft before skip 97c"); p.wait_for_timeout(500)
        p.locator("#setupSkipLink").click(); p.wait_for_timeout(900)
        s = p.evaluate(STATE)
        check("1280 skip setup -> banner, draft kept, focus on welcome heading",
              s["banner"] and not s["setup"] and s["draft"] == "draft before skip 97c"
              and s["active"] == "H1", str(s)[:220])
        p.locator("#setupBannerDismiss").focus()
        p.keyboard.press("Enter"); p.wait_for_timeout(900)
        s = p.evaluate(STATE)
        check("1280 banner dismiss -> onboarding card, draft kept, focus not body",
              s["onboarding"] and not s["banner"]
              and s["draft"] == "draft before skip 97c" and s["active"] == "H1",
              str(s)[:220])
        p.reload(wait_until="domcontentloaded"); p.wait_for_timeout(3500)
        s = p.evaluate(STATE)
        check("1280 reload: onboarding stays, setup/banner gone, draft restored",
              s["onboarding"] and not s["setup"] and not s["banner"]
              and s["draft"] == "draft before skip 97c", str(s)[:220])
        # Suggestion must not replace the draft; no-model send plain + kept.
        p.locator(".suggestion-card").first.click(); p.wait_for_timeout(800)
        s = p.evaluate(STATE)
        check("1280 suggestion over draft keeps draft with plain toast",
              s["draft"] == "draft before skip 97c" and "draft was kept" in s["toast"],
              str(s)[:240])
        p.locator("#messageInput").fill("Hello Sangam, plan my day please")
        p.wait_for_timeout(400)
        p.locator("#sendBtn").click(); p.wait_for_timeout(2000)
        s = p.evaluate(STATE)
        check("1280 no-model send: plain Connect-a-model, draft kept, nothing sent",
              "Connect a model first" in s["toast"] and "draft is saved" in s["toast"]
              and s["draft"] == "Hello Sangam, plan my day please" and not s["messages"],
              str(s)[:300])
        p.reload(wait_until="domcontentloaded"); p.wait_for_timeout(3500)
        s = p.evaluate(STATE)
        check("1280 reload after no-model send: draft restored",
              s["draft"] == "Hello Sangam, plan my day please", str(s)[:160])
        # More + model menus: named, Escape returns focus.
        p.locator("#composerMoreBtn").click(); p.wait_for_timeout(600)
        mm = p.evaluate(MEASURE, "#composerMore")
        p.keyboard.press("Escape"); p.wait_for_timeout(400)
        s = p.evaluate(STATE)
        check("1280 More menu named overflow0, Escape focus back to More",
              mm["overflow"] == 0 and not mm["noname"] and s["active"] == "composerMoreBtn",
              str(mm) + s["active"])
        p.locator("#modelSelectorBtn").click(); p.wait_for_timeout(700)
        mm = p.evaluate(MEASURE, "#modelDropdown")
        p.keyboard.press("Escape"); p.wait_for_timeout(400)
        s = p.evaluate(STATE)
        check("1280 model menu named overflow0, Escape focus back to model button",
              mm["overflow"] == 0 and not mm["noname"] and s["active"] == "modelSelectorBtn",
              str(mm) + s["active"])
        ctx.close()

        # ---- Mobile 390: welcome -> wrong password -> back -> login ----
        ctx, p = new_page(browser, burl, 390, 844, errors, nomodel=True)
        p.goto(furl, wait_until="domcontentloaded"); p.wait_for_timeout(1800)
        s = p.evaluate(STATE); m = p.evaluate(MEASURE, "#authOverlay")
        check("390 pure welcome, targets>=40 named overflow0",
              s["stage"] == "welcome" and s["mode"] == "login" and s["authInputs"] == 0
              and m["overflow"] == 0 and not m["small"] and not m["noname"],
              str(s)[:200] + str(m))
        p.locator("#authWelcomeTagline").click(); p.wait_for_timeout(700)
        p.locator("#authUsername").fill("p51b97probe")
        p.locator("#authPassword").fill("Wrong-Password-123")
        p.locator("#authSubmit").click(); p.wait_for_timeout(1600)
        s = p.evaluate(STATE)
        check("390 wrong password: plain error, username kept, focus password",
              s["authErrVis"] and "Invalid username or password" in s["authErr"]
              and s["username"] == "p51b97probe" and s["active"] == "authPassword",
              str(s)[:220])
        p.locator("#authBackToWelcome").click(); p.wait_for_timeout(600)
        p.locator("#authBegin").click(); p.wait_for_timeout(600)
        s = p.evaluate(STATE)
        check("390 back -> Begin: stale error gone before new attempt (defect 2)",
              s["stage"] == "auth" and not s["authErrVis"] and not s["authErr"]
              and s["username"] == "p51b97probe", str(s)[:220])
        p.locator("#authPassword").fill("Probe-Test-Password-123")
        p.locator("#authSubmit").click(); p.wait_for_timeout(4000)
        s = p.evaluate(STATE); m = p.evaluate(MEASURE, None)
        check("390 login -> setup + empty chat, mic/Send in viewport, all targets>=40 named overflow0",
              s["setup"] and s["chatWelcome"] and s["micVis"] and s["sendVis"]
              and s["mic"][3] <= 844 and s["send"][3] <= 844
              and m["overflow"] == 0 and not m["small"] and not m["noname"],
              str(s)[:260] + str(m))
        p.locator("#messageInput").focus()
        focus_ok, seen = True, []
        for _ in range(7):
            p.keyboard.press("Tab"); p.wait_for_timeout(70)
            f = p.evaluate("""()=>{const e=document.activeElement,cs=getComputedStyle(e);
              return [e.id||e.className.toString().slice(0,24),
                cs.outlineStyle!=='none'||cs.boxShadow!=='none']}""")
            seen.append(f); focus_ok = focus_ok and f[1] and f[0] != "BODY"
        check("390 Tab from composer: 7 stops, focus always visible",
              focus_ok, str(seen))
        # Mobile draft + no-model send.
        p.locator("#messageInput").fill("mobile draft 97c"); p.wait_for_timeout(500)
        p.reload(wait_until="domcontentloaded"); p.wait_for_timeout(3500)
        s = p.evaluate(STATE)
        check("390 reload draft restored", s["draft"] == "mobile draft 97c", str(s)[:160])
        p.locator("#sendBtn").click(); p.wait_for_timeout(2000)
        s = p.evaluate(STATE)
        check("390 no-model send plain + draft kept",
              "Connect a model first" in s["toast"] and s["draft"] == "mobile draft 97c",
              str(s)[:260])
        ctx.close()

        # ---- Desktop mock model: Thinking/transparent/Speak + failure ----
        ctx, p = new_page(browser, burl, 1280, 900, errors)
        base.login_ui(p, furl, "p51b97probe"); p.wait_for_timeout(1800)
        p.locator("#messageInput").fill("Say hello in one short line")
        p.locator("#sendBtn").click()
        thinking_seen = ""
        for _ in range(20):
            p.wait_for_timeout(300)
            s = p.evaluate(STATE)
            if "Thinking" in s["thinking"]:
                thinking_seen = s["thinking"]; break
            if "Thought for" in s["thinking"]:
                break
        p.wait_for_timeout(3500)
        s = p.evaluate(STATE)
        check("1280 Thinking real steps while streaming, then Thought-for collapsed",
              ("Connecting" in thinking_seen or "Thinking" in thinking_seen)
              and "Thought for" in s["thinking"] and s["thinkingOpen"] is False
              and "undefined" not in s["messages"],
              thinking_seen[:160] + " | " + s["thinking"][:120])
        check("1280 assistant output transparent, Speak visible on reply",
              s["assistantBg"] == "rgba(0, 0, 0, 0)"
              and s["assistantBodyBg"] in ("rgba(0, 0, 0, 0)", "")
              and s["speak"], str(s)[:260])
        p.locator(".msg-thinking summary").first.click(); p.wait_for_timeout(600)
        s = p.evaluate(STATE)
        check("1280 Thinking expand shows real steps",
              s["thinkingOpen"] is True and "Connecting" in s["thinking"], s["thinking"][:200])
        p.locator(".msg-thinking summary").first.click(); p.wait_for_timeout(500)
        s = p.evaluate(STATE)
        check("1280 Thinking collapse hides steps, reply back",
              s["thinkingOpen"] is False and "Smoke test reply" in s["messages"],
              s["thinking"][:120])
        p.locator("#messageInput").fill("what is 2 + 2")
        p.locator("#sendBtn").click(); p.wait_for_timeout(2500)
        s = p.evaluate(STATE)
        check("1280 instant command answers, Speak present, draft cleared on success",
              "2 + 2 = 4" in s["messages"] and s["speak"] and s["draft"] == "",
              s["messages"][-300:] + " draft=" + repr(s["draft"]))
        # Send failure: abort chat POST, draft restored + survives reload.
        def abort_chat(route):
            if "/chat" in route.request.url and route.request.method == "POST":
                route.abort()
            else:
                route.continue_()
        p.route("**/api/**", abort_chat)
        p.locator("#messageInput").fill("A prompt whose send will fail 97c")
        p.wait_for_timeout(400)
        p.locator("#sendBtn").click(); p.wait_for_timeout(4000)
        s = p.evaluate(STATE)
        check("1280 aborted send: plain error, draft restored in composer",
              s["errorState"] and "kept below" in s["errorTxt"]
              and s["draft"] == "A prompt whose send will fail 97c", str(s)[:320])
        p.reload(wait_until="domcontentloaded"); p.wait_for_timeout(3500)
        s = p.evaluate(STATE)
        check("1280 reload after failure: draft still kept",
              s["draft"] == "A prompt whose send will fail 97c", str(s)[:160])
        ctx.close()
        browser.close()

    # First-load gzip (same walk as test_p51_perf_mobile).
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
          f"first_load_gz={total} files={len(files)} headroom={455000-total}")
    check("no page errors", not errors, "; ".join(errors[:3]))
    failed = [n for n, ok in CHECKS if not ok]
    print(f"RESULT {len(CHECKS)-len(failed)}/{len(CHECKS)} pass", flush=True)
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    harness.run = run
    harness.main()
