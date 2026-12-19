"""FIX13-UIWELCOME probe: welcome/login/account placement+premium audit.

Real backend + Chromium, fresh DB (registration open = first account),
then returning sign-in, forgot/reset, error states, account popup.
Measured geometry: every visible control's box, left/right edges vs the
card content edge, vertical gaps between stacked siblings, radii,
font sizes. Screenshots internal only (/tmp/fix13w).
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix13_uiwelcome.py
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
from playwright.sync_api import sync_playwright

SHOTS = Path(os.environ.get("W_SHOTS", "/tmp/fix13w")); SHOTS.mkdir(parents=True, exist_ok=True)

MEASURE = r"""() => {
 const q=s=>document.querySelector(s), qa=s=>[...document.querySelectorAll(s)];
 const vis=el=>{if(!el)return false;const r=el.getBoundingClientRect(),s=getComputedStyle(el);
  return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden'&&!el.classList.contains('hidden');};
 const box=el=>{if(!vis(el))return null;const r=el.getBoundingClientRect(),s=getComputedStyle(el);
  return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
   right:Math.round(r.right),bottom:Math.round(r.bottom),font:s.fontSize,lh:s.lineHeight,
   radius:s.borderRadius,align:s.textAlign,bg:s.backgroundColor,color:s.color,
   text:(el.innerText||el.value||el.getAttribute('aria-label')||'').trim().replace(/\s+/g,' ').slice(0,44)};};
 const card=q('#authForm:not(.hidden)')||q('#authForgotForm:not(.hidden)')
   ||q('#authResetForm:not(.hidden)')||q('#authLoading:not(.hidden)');
 const kids=card?qa('#'+card.id+' *').filter(el=>vis(el)
   &&el.matches('h1,p,label,input,select,button,a,figure,code,.auth-welcome-frame,.auth-logo-mark,.auth-loading-spinner'))
   .map(el=>({id:el.id||el.className.toString().slice(0,26),...box(el)})):[];
 // vertical gaps between consecutive visible direct-flow items in card order
 const gaps=[]; for(let i=1;i<kids.length;i++){const g=kids[i].y-kids[i-1].bottom;
   if(g>=-2&&g<120) gaps.push(kids[i-1].id+'->'+kids[i].id+':'+g);}
 return {vw:innerWidth,vh:innerHeight,overflow:document.documentElement.scrollWidth-innerWidth,
  stage:q('#authForm')?.dataset.stage,mode:q('#authForm')?.dataset.mode,
  card:box(card),kids,gaps,
  overlayScroll:q('#authOverlay')?{sh:q('#authOverlay').scrollHeight,ch:q('#authOverlay').clientHeight}:null,
  active:document.activeElement?.id||document.activeElement?.tagName,
  cls:Math.round((window.__cls||0)*1000)/1000,
  title:document.title, lang:document.documentElement.lang, dir:document.documentElement.dir};
}"""

def show(p, label):
    m = p.evaluate(MEASURE)
    print(f"\n=== {label} {m['vw']}x{m['vh']} stage={m['stage']} mode={m['mode']} "
          f"overflow={m['overflow']} cls={m['cls']} active={m['active']} "
          f"lang={m['lang']}/{m['dir']} scroll={m['overlayScroll']}")
    print(" card", m['card'])
    for k in m['kids']:
        print(f"  {k['id']:28s} x={k['x']:4d} y={k['y']:4d} w={k['w']:4d} h={k['h']:3d} "
              f"right={k['right']:4d} font={k['font']} lh={k['lh']} r={k['radius']} "
              f"align={k['align']} {k['text']!r}")
    print(" gaps", m['gaps'])
    return m

def run(furl, burl):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w, h, touch=False, **kw):
            c = browser.new_context(viewport={"width": w, "height": h},
                has_touch=touch, is_mobile=touch, service_workers="block", **kw)
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            c.add_init_script(base.CLS_INIT); return c

        # --- FIRST OPEN (fresh DB: registration open), desktop widths ---
        for w, h in [(1440, 900), (1280, 800), (1024, 768), (800, 700), (1280, 520)]:
            c = ctx(w, h); p = c.new_page(); errs = []
            p.on("pageerror", lambda e: errs.append(str(e)[:100]))
            p.goto(furl, wait_until="domcontentloaded"); p.wait_for_timeout(1600)
            show(p, f"first-open welcome {w}x{h} errs={errs[:2]}")
            p.screenshot(path=str(SHOTS / f"w-{w}x{h}-welcome.png"))
            # tab order on welcome
            order = []
            for _ in range(5):
                p.keyboard.press("Tab"); p.wait_for_timeout(150)
                order.append(p.evaluate("()=>document.activeElement?.id||document.activeElement?.tagName"))
            print(" TAB welcome:", order)
            p.locator("#authBegin").click(); p.wait_for_timeout(600)
            show(p, f"first-open register {w}x{h}")
            p.screenshot(path=str(SHOTS / f"w-{w}x{h}-register.png"))
            c.close()

        # --- phone first open (protected: measure, don't break) ---
        for w, h in [(390, 844), (360, 740), (320, 640)]:
            c = ctx(w, h, touch=True); p = c.new_page()
            p.goto(furl, wait_until="domcontentloaded"); p.wait_for_timeout(1600)
            m = show(p, f"phone welcome {w}x{h}")
            begin = [k for k in m['kids'] if k['id'] == 'authBegin']
            print("  Begin in first viewport:", bool(begin and begin[0]['bottom'] <= h), begin)
            p.screenshot(path=str(SHOTS / f"w-{w}x{h}-welcome.png"))
            p.locator("#authBegin").scroll_into_view_if_needed(); p.locator("#authBegin").click()
            p.wait_for_timeout(600); show(p, f"phone register {w}x{h}")
            p.screenshot(path=str(SHOTS / f"w-{w}x{h}-register.png"))
            c.close()

        # --- register for real, wrong-password, forgot/reset, account ---
        c = ctx(1280, 900); p = c.new_page(); errs = []
        p.on("pageerror", lambda e: errs.append(str(e)[:120]))
        p.goto(furl, wait_until="domcontentloaded"); p.wait_for_timeout(1500)
        # language change carries + RTL
        p.locator("#authWelcomeLang").select_option("ur"); p.wait_for_timeout(500)
        show(p, "welcome Urdu RTL")
        p.screenshot(path=str(SHOTS / "w-urdu.png"))
        p.locator("#authWelcomeLang").select_option("hi"); p.wait_for_timeout(400)
        show(p, "welcome Hindi")
        p.locator("#authWelcomeLang").select_option("en"); p.wait_for_timeout(300)
        p.locator("#authBegin").click(); p.wait_for_timeout(500)
        # mismatched passwords
        p.locator("#authUsername").fill("abhishek")
        p.locator("#authPassword").fill("Probe-Test-Password-123")
        p.locator("#authConfirmPassword").fill("Probe-Test-Password-999")
        p.locator("#authSubmit").click(); p.wait_for_timeout(600)
        show(p, "register mismatch error")
        p.screenshot(path=str(SHOTS / "w-mismatch.png"))
        # weak password (native minlength vs rules)
        p.locator("#authPassword").fill("alllowercase1")
        p.locator("#authConfirmPassword").fill("alllowercase1")
        p.locator("#authSubmit").click(); p.wait_for_timeout(900)
        show(p, "register weak-password error")
        # good register
        p.locator("#authPassword").fill("Probe-Test-Password-123")
        p.locator("#authConfirmPassword").fill("Probe-Test-Password-123")
        p.locator("#authSubmit").click(); p.wait_for_timeout(3000)
        print("\nAFTER REGISTER overlay hidden:",
              p.evaluate("()=>document.querySelector('#authOverlay').classList.contains('hidden')"),
              "errs", errs[:3])
        # account popup placement
        p.locator("#profileSection").click(); p.wait_for_timeout(600)
        print("PROFILE POPUP", p.evaluate(r"""()=>{const q=s=>document.querySelector(s);
          const b=el=>{if(!el)return null;const r=el.getBoundingClientRect(),s=getComputedStyle(el);
           return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
            right:Math.round(r.right),bottom:Math.round(r.bottom),radius:s.borderRadius,
            shadow:s.boxShadow.slice(0,50),pad:s.padding};};
          return {popup:b(q('#profilePopup')),card:b(q('.profile-popup-card')),
           header:b(q('.profile-popup-header')),
           items:[...document.querySelectorAll('.profile-popup-item')].map(el=>({id:el.id,...b(el)})),
           section:b(q('#profileSection')),active:document.activeElement?.id};}"""))
        p.screenshot(path=str(SHOTS / "w-profile-popup.png"))
        p.keyboard.press("Escape"); p.wait_for_timeout(300)
        print(" after Escape active:", p.evaluate("()=>document.activeElement?.id"))
        c.close()

        # --- returning sign-in: wrong password, forgot, reset ---
        c = ctx(1280, 900); p = c.new_page()
        p.add_init_script("localStorage.setItem('sangam:welcome-known-user','1')")
        p.goto(furl, wait_until="domcontentloaded"); p.wait_for_timeout(1500)
        show(p, "returning welcome")
        p.screenshot(path=str(SHOTS / "w-returning.png"))
        p.locator("#authBegin").click(); p.wait_for_timeout(500)
        show(p, "returning sign-in")
        p.screenshot(path=str(SHOTS / "w-signin.png"))
        p.locator("#authUsername").fill("abhishek")
        p.locator("#authPassword").fill("Wrong-Password-123")
        p.locator("#authSubmit").click(); p.wait_for_timeout(1500)
        show(p, "wrong-password error")
        p.screenshot(path=str(SHOTS / "w-wrongpw.png"))
        print(" error focus/aria:", p.evaluate(r"""()=>({active:document.activeElement?.id,
          err:document.querySelector('#authError')?.textContent,
          uInv:document.querySelector('#authUsername')?.getAttribute('aria-invalid'),
          pInv:document.querySelector('#authPassword')?.getAttribute('aria-invalid'),
          pwVal:document.querySelector('#authPassword')?.value})"""))
        # caps-lock / empty native validation
        p.locator("#authPassword").fill("")
        p.locator("#authSubmit").click(); p.wait_for_timeout(500)
        print(" empty-submit validity:", p.evaluate(
            "()=>({msg:document.querySelector('#authPassword').validationMessage,"
            "active:document.activeElement?.id})"))
        # forgot -> token -> reset (bad token first via continue edit)
        p.locator("#authForgotBtn").click(); p.wait_for_timeout(500)
        show(p, "forgot form")
        p.screenshot(path=str(SHOTS / "w-forgot.png"))
        p.locator("#authForgotUsername").fill("abhishek")
        p.locator("#authForgotSubmit").click(); p.wait_for_timeout(1200)
        show(p, "forgot token shown")
        p.screenshot(path=str(SHOTS / "w-token.png"))
        p.locator("#authContinueReset").click(); p.wait_for_timeout(500)
        show(p, "reset form")
        p.screenshot(path=str(SHOTS / "w-reset.png"))
        p.locator("#authResetPassword").fill("New-Probe-Password-456")
        p.locator("#authResetConfirm").fill("New-Probe-Password-456")
        # corrupt token -> plain error, fields stay usable?
        good = p.locator("#authResetToken").input_value()
        p.locator("#authResetToken").fill("bogus-token-value")
        p.locator("#authResetSubmit").click(); p.wait_for_timeout(1200)
        show(p, "reset bad-token error")
        print(" reset bad-token state:", p.evaluate(r"""()=>({
          err:document.querySelector('#authResetError')?.textContent,
          success:document.querySelector('#authResetSuccess')?.textContent,
          successHidden:document.querySelector('#authResetSuccess')?.classList.contains('hidden'),
          submitHidden:document.querySelector('#authResetSubmit')?.classList.contains('hidden'),
          tokenDisabled:document.querySelector('#authResetToken')?.disabled,
          active:document.activeElement?.id})"""))
        p.locator("#authResetToken").fill(good)
        p.locator("#authResetSubmit").click(); p.wait_for_timeout(1200)
        show(p, "reset success")
        print(" reset success state:", p.evaluate(r"""()=>({
          success:document.querySelector('#authResetSuccess')?.textContent,
          active:document.activeElement?.id})"""))
        p.locator("#authResetBack").click(); p.wait_for_timeout(500)
        show(p, "back to sign-in after reset")
        c.close()

        # --- greeting off = plain sign-in; dark theme; reduced motion ---
        c = ctx(1280, 900); p = c.new_page()
        p.add_init_script("localStorage.setItem('sangam:welcome-greeting','off')")
        p.goto(furl, wait_until="domcontentloaded"); p.wait_for_timeout(1500)
        show(p, "greeting-off plain sign-in")
        p.screenshot(path=str(SHOTS / "w-plain.png"))
        c.close()
        c = ctx(1280, 900, color_scheme="dark"); p = c.new_page()
        p.goto(furl, wait_until="domcontentloaded"); p.wait_for_timeout(1500)
        show(p, "dark welcome (prefers-color-scheme)")
        p.screenshot(path=str(SHOTS / "w-dark.png"))
        c.close()
        # zoom 200% equivalent: 640 CSS px at desktop + text spacing
        c = ctx(640, 450); p = c.new_page()
        p.goto(furl, wait_until="domcontentloaded"); p.wait_for_timeout(1500)
        show(p, "200%-zoom-equivalent welcome 640x450")
        p.screenshot(path=str(SHOTS / "w-zoom.png"))
        c.close()
        browser.close()

if __name__ == "__main__":
    harness.SHOTS = SHOTS; harness.run = run; harness.main()
