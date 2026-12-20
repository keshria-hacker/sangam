"""P51B17-C probe: measured design/customization, next depth.

Focus-ring bypasses (raw-accent outlines/shadows under custom accent),
selection/code/link contrast per theme, bubble text, max/min look at
fold width, RTL popovers, ultrawide/split/short/keyboard heights,
zoom-reflow widths, composer growth, long titles, contrast/print media.
Run:
TMPDIR=/dev/shm/p51b17c CB_SHOTS=/dev/shm/p51b17c \
  ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b17_c_ui.py
"""
from __future__ import annotations
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
import probe_p51b15_c_ui as b15
from playwright.sync_api import sync_playwright

CHECKS = []
def check(name, ok, detail=""):
    CHECKS.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}", flush=True)

SET, AUDIT, DEFAULT = b15.SET, b15.AUDIT, b15.DEFAULT

# Contrast helpers + rendered-element pairs, all in-page.
PAIRS = r"""() => {
 const parse = c => { const m = String(c).match(/-?[\d.]+/g);
   return m ? m.map(Number) : null; };
 const lum = rgb => { const f = v => { v/=255;
   return v<=0.03928 ? v/12.92 : Math.pow((v+0.055)/1.055,2.4); };
   return 0.2126*f(rgb[0])+0.7152*f(rgb[1])+0.0722*f(rgb[2]); };
 const comp=(fg,bg)=>{const a=fg.length>3?fg[3]:1;
   return [0,1,2].map(i=>fg[i]*a+bg[i]*(1-a));};
 const ratio=(fg,bg)=>{ if(!fg||!bg) return null;
   const l1=lum(comp(fg,bg)), l2=lum(bg);
   return Math.round((Math.max(l1,l2)+0.05)/(Math.min(l1,l2)+0.05)*100)/100; };
 const el=document.createElement('div'); el.style.display='none';
 document.body.appendChild(el);
 const tok=n=>{el.style.color='';el.style.color=`var(${n})`;
   return parse(getComputedStyle(el).color);};
 const bg=tok('--bg-base'), surf=tok('--bg-surface'),
       elev=tok('--bg-elevated'), codeBg=tok('--code-block-bg');
 const sel=getComputedStyle(document.body,'::selection');
 const selBg=parse(sel.backgroundColor);
 const out={bg, focus:ratio(tok('--focus-ring'),bg),
   focusSurf:ratio(tok('--focus-ring'),surf),
   focusElev:ratio(tok('--focus-ring'),elev),
   accent:ratio(tok('--accent'),bg),
   selection:ratio(tok('--text-primary'),comp(selBg,bg)),
   link:ratio(tok('--accent'),bg),
   inlineCode:ratio(tok('--text-primary'),tok('--bg-elevated-3')),
   userBubble:ratio(tok('--text-primary'),tok('--user-bubble')),
   danger:ratio(tok('--danger'),bg),
   success:ratio(tok('--success'),bg),
   warning:ratio(tok('--warning'),bg),
   info:ratio(tok('--info'),bg),
   reasoning:ratio(tok('--reasoning'),bg)};
 for (const n of ['color','keyword','string','number','comment',
                  'title','type','attr','variable'])
   out['hljs-'+n]=ratio(tok('--hljs-'+n),codeBg);
 el.remove(); return out;
}"""

FOCUS_INJECT = r"""() => {
 const host=document.querySelector('#messages'); if(!host) return false;
 if(!document.querySelector('#p51b17-no-trans')){
   const st=document.createElement('style'); st.id='p51b17-no-trans';
   st.textContent='*{transition:none!important}'; document.head.appendChild(st);}
 host.innerHTML=`<div class="msg assistant"><div class="msg-body">
  <div class="assistant-response">
   <div class="table-scroll" tabindex="0" data-f="table-scroll"><table><tr><td>x</td></tr></table></div>
   <span class="math-inline" tabindex="0" data-f="math-inline">x+y</span>
   <span class="math-display" tabindex="0" data-f="math-display">x+y</span>
   <pre data-stream-code tabindex="0" data-f="stream-code">code</pre>
   <div class="mermaid-diagram"><div class="diagrams-preview" tabindex="0" data-f="mermaid">d</div>
    <details open><summary>s</summary><pre tabindex="0" data-f="mermaid-pre">p</pre></details></div>
   <div class="citation-item" tabindex="0" data-f="citation">cite</div>
   <div data-art-preview tabindex="0" data-f="art-preview">art</div>
   <div class="chart-line-scroll" tabindex="0" data-f="chart">chart</div>
  </div></div></div>
  <div class="ds-preview-viewport" tabindex="0" data-f="ds-preview">ds</div>
  <div class="team-card-body" tabindex="0" data-f="team-card">team</div>
  <div class="cmp-card-body" tabindex="0" data-f="cmp-card">cmp</div>
  <div class="learn-deck" tabindex="0" data-f="learn-deck">deck</div>
  <div class="poster-stage" tabindex="0" data-f="poster">poster</div>
  <button class="slide-thumb-main" data-f="slide-thumb">slide</button>
  <button class="pill-control" data-f="pill">pill</button>
  <div class="auth-card"><input data-f="auth-input" value="x"></div>
  <input class="provider-key-input" data-f="provider-key" value="x">
  <div class="msg user"><textarea class="msg-edit-textarea" data-f="msg-edit">x</textarea></div>
  <div class="teams-controls"><textarea data-f="teams-ta">x</textarea></div>
  <div class="learn-answer"><textarea data-f="learn-ta">x</textarea></div>
  <div class="ca-input-row"><textarea data-f="ca-ta">x</textarea></div>
  <button class="chat-stop-btn" data-f="stop">Stop</button>`;
 return true;
}"""

FOCUS_MEASURE = r"""() => {
 const parse=c=>{const m=String(c).match(/-?[\d.]+/g);
   return m?m.map(Number):null;};
 const lum=rgb=>{const f=v=>{v/=255;
   return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4);};
   return 0.2126*f(rgb[0])+0.7152*f(rgb[1])+0.0722*f(rgb[2]);};
 const comp=(fg,bg)=>{const a=fg.length>3?fg[3]:1;
   return [0,1,2].map(i=>fg[i]*a+bg[i]*(1-a));};
 const ratio=(fg,bg)=>{const l1=lum(comp(fg,bg)),l2=lum(bg);
   return Math.round((Math.max(l1,l2)+0.05)/(Math.min(l1,l2)+0.05)*100)/100;};
 const probe=document.createElement('div');probe.style.display='none';
 document.body.appendChild(probe);
 probe.style.color='var(--bg-base)';
 const bg=parse(getComputedStyle(probe).color); probe.remove();
 const out={};
 for (const e of document.querySelectorAll('[data-f]')) {
   e.focus();
   const cs=getComputedStyle(e);
   out[e.dataset.f]={fv:e.matches(':focus-visible'),
     ow:cs.outlineWidth, os:cs.outlineStyle, oc:cs.outlineColor,
     ratio:cs.outlineStyle==='none'?0:ratio(parse(cs.outlineColor),bg),
     border:ratio(parse(cs.borderTopColor),bg),
     shadow:cs.boxShadow};
 }
 const send=document.querySelector('#sendBtn');
 if (send){ const t=document.querySelector('#messageInput');
   if(t){t.value='hello'; t.dispatchEvent(new Event('input',{bubbles:true}));}
   send.disabled=false; send.focus(); const cs=getComputedStyle(send);
   out['send']={fv:send.matches(':focus-visible'),shadow:cs.boxShadow,disabled:send.disabled,empty:send.dataset.empty,os:cs.outlineStyle,ow:cs.outlineWidth,oc:cs.outlineColor,cls:send.className}; }
 return out;
}"""

def shadow_ratio(shadow, bg):
    # Ring segment: colour + 0 0 0 <spread>px (spread >= 2px).
    import re
    segs = re.findall(
        r'rgba?\(([^)]+)\)\s+-?[\d.]+px\s+-?[\d.]+px\s+'
        r'-?[\d.]+px\s+([\d.]+)px', shadow or "")
    segs = [c for c, spread in segs if float(spread) >= 2]
    if not segs or not bg:
        return None
    vals = [float(x) for x in segs[-1].split(",")]
    def lum(rgb):
        f = lambda v: (v/255)/12.92 if v/255 <= 0.03928 else ((v/255+0.055)/1.055)**2.4
        return 0.2126*f(rgb[0])+0.7152*f(rgb[1])+0.0722*f(rgb[2])
    a = vals[3] if len(vals) > 3 else 1
    comp = [vals[i]*a + bg[i]*(1-a) for i in range(3)]
    l1, l2 = lum(comp), lum(bg)
    return round((max(l1,l2)+0.05)/(min(l1,l2)+0.05), 2)

def _rgb_ratio(color, bg):
    import re
    m = re.findall(r'[\d.]+', color or "")
    if len(m) < 3 or not bg:
        return 0
    vals = [float(x) for x in m[:4]]
    def lum(rgb):
        f = lambda v: (v/255)/12.92 if v/255 <= 0.03928 else ((v/255+0.055)/1.055)**2.4
        return 0.2126*f(rgb[0])+0.7152*f(rgb[1])+0.0722*f(rgb[2])
    a = vals[3] if len(vals) > 3 else 1
    comp = [vals[i]*a + bg[i]*(1-a) for i in range(3)]
    l1, l2 = lum(comp), lum(bg)
    return round((max(l1,l2)+0.05)/(min(l1,l2)+0.05), 2)

def run(furl, burl):
    import probe_fix8_uiux as base
    base.api(burl, "/api/auth/register",
             {"username": "p51b17cprobe",
              "password": "Probe-Test-Password-123"})
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        ctx = browser.new_context(viewport={"width": 1280, "height": 900},
                                  service_workers="block",
                                  has_touch=True, is_mobile=True)
        ctx.add_init_script(
            f"localStorage.setItem('sangam-api-base',"
            f"{json.dumps(burl + '/api')});")
        p = ctx.new_page(); p.set_default_timeout(15000)
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.goto(furl); p.wait_for_timeout(1500)
        f29.login(p, furl, "p51b17cprobe"); p.wait_for_timeout(1500)
        p.evaluate(SET, DEFAULT)

        # 1. Focus bypasses under custom-accent extremes.
        p.keyboard.press("Tab"); p.wait_for_timeout(200)
        for theme, accent in [("light", "#FFEB00"), ("light", "#FFFFFF"),
                              ("dark", "#000000"), ("dark", "#123B8F"),
                              ("oled", "#000000")]:
            p.evaluate(SET, {"theme": theme, "customThemeTokens":
                             json.dumps({"--accent": accent})})
            p.evaluate(FOCUS_INJECT); p.wait_for_timeout(300)
            m = p.evaluate(FOCUS_MEASURE)
            pairs = p.evaluate(PAIRS)
            for k, v in m.items():
                v["ring"] = max(v.get("ratio") or 0,
                                shadow_ratio(v.get("shadow"),
                                             pairs["bg"]) or 0)
            bad = {k: v for k, v in m.items()
                   if k not in ("send", "pill") and v["fv"]
                   and v["ring"] < 3}
            send_m = m.get("send", {})
            send_r = max(shadow_ratio(send_m.get("shadow"), pairs["bg"]) or 0,
                         _rgb_ratio(send_m.get("oc"), pairs["bg"])
                         if send_m.get("os") == "solid" else 0)
            pill_r = shadow_ratio(m.get("pill", {}).get("shadow"), pairs["bg"])
            print(f"SENDSHADOW {theme} {accent} "
                  f"{m.get('send', {})}", flush=True)
            print(f"FOCUS {theme} {accent} focusTok={pairs['focus']} "
                  f"accent={pairs['accent']} sendShadow={send_r} "
                  f"pillShadow={pill_r} bad={bad}", flush=True)
            print("  all=" + json.dumps(
                {k: [v.get('fv'), v.get('ratio'), v.get('ring'),
                     v.get('os'), v.get('border')] for k, v in m.items()}),
                flush=True)
            check(f"focus outlines {theme}/{accent}: all >=3 vs ground",
                  not bad, str(bad))
            check(f"send/pill focus shadow {theme}/{accent} >=3",
                  (send_r or 0) >= 3 and (pill_r or 0) >= 3,
                  f"send={send_r} pill={pill_r}")
        p.reload(); p.wait_for_timeout(1800)
        p.evaluate(SET, DEFAULT)

        # 2. Custom bg-base: ring vs menu surfaces (divergent grounds).
        for theme, bgv in [("light", "#000000"), ("dark", "#FFFFFF"),
                           ("light", "#FFEB00"), ("dark", "#FFEB00")]:
            p.evaluate(SET, {"theme": theme, "customThemeTokens":
                             json.dumps({"--bg-base": bgv})})
            m = p.evaluate(PAIRS)
            print(f"CUSTOMBG-SURF {theme} {bgv} focus={m['focus']} "
                  f"surf={m['focusSurf']} elev={m['focusElev']}", flush=True)
            check(f"custom bg {theme}/{bgv}: focus>=3 on base+surface+elevated",
                  m["focus"] >= 3 and m["focusSurf"] >= 3
                  and m["focusElev"] >= 3, str(m))
        # Custom surface/elevated alone (menus dark in light theme).
        for theme, toks in [("light", {"--bg-surface": "#111111",
                                       "--bg-elevated": "#111111"}),
                            ("dark", {"--bg-surface": "#FFFFFF",
                                      "--bg-elevated": "#FFFFFF"})]:
            p.evaluate(SET, {"theme": theme, "customThemeTokens":
                             json.dumps(toks)})
            m = p.evaluate(PAIRS)
            print(f"CUSTOMSURF {theme} focus={m['focus']} "
                  f"surf={m['focusSurf']} elev={m['focusElev']}", flush=True)
            check(f"custom surface {theme}: focus>=3 everywhere",
                  m["focus"] >= 3 and m["focusSurf"] >= 3
                  and m["focusElev"] >= 3, str(m))
        p.evaluate(SET, DEFAULT)

        # 3. Selection / code / semantic contrast per theme.
        for theme in ["light", "dark", "oled", "contrast"]:
            p.evaluate(SET, {"theme": theme, "customThemeTokens": "{}"})
            m = p.evaluate(PAIRS)
            print(f"PAIRS {theme} " + json.dumps(m), flush=True)
            hljs = [v for k, v in m.items() if k.startswith("hljs-")]
            check(f"pairs {theme}: selection>=4.5 code>=4.5 bubble>=4.5",
                  m["selection"] >= 4.5 and min(hljs) >= 4.5
                  and m["inlineCode"] >= 4.5 and m["userBubble"] >= 4.5,
                  str(m))
            check(f"pairs {theme}: semantic text >=4.5",
                  min(m["danger"], m["success"], m["warning"],
                      m["info"], m["reasoning"]) >= 4.5, str(m))
        for theme, accent in [("light", "#FFEB00"), ("dark", "#000000"),
                              ("light", "#000000"), ("dark", "#FFFFFF")]:
            p.evaluate(SET, {"theme": theme, "customThemeTokens":
                             json.dumps({"--accent": accent})})
            m = p.evaluate(PAIRS)
            print(f"SEL-CUSTOM {theme} {accent} sel={m['selection']} "
                  f"bubble={m['userBubble']}", flush=True)
            check(f"selection+bubble {theme}/{accent} >=4.5",
                  m["selection"] >= 4.5 and m["userBubble"] >= 4.5, str(m))
        p.evaluate(SET, DEFAULT)

        # 4. Geometry: fold max/min look, ultrawide, split, short,
        #    keyboard height, zoom-reflow widths.
        for label, kv, w, h in [
                ("maxlook-fold", b15.MAXLOOK, 280, 653),
                ("minlook-fold", b15.MINLOOK, 280, 653),
                ("default-ultrawide", DEFAULT, 2560, 1080),
                ("default-split600", DEFAULT, 600, 900),
                ("default-split500", DEFAULT, 500, 900),
                ("default-short", DEFAULT, 1280, 500),
                ("default-keyboard", DEFAULT, 390, 450),
                ("maxlook-keyboard", b15.MAXLOOK, 390, 450),
                ("default-zoom200", DEFAULT, 640, 450),
                ("default-zoom400", DEFAULT, 320, 450),
                ("maxlook-zoom400", b15.MAXLOOK, 320, 450)]:
            p.evaluate(SET, kv)
            p.set_viewport_size({"width": w, "height": h})
            p.wait_for_timeout(500)
            m = p.evaluate(AUDIT)
            print(f"GEO {label} {w}x{h} overflow={m['overflow']} "
                  f"off={m['off'][:4]} send={m['send']} mic={m['mic']}",
                  flush=True)
            check(f"geometry {label} {w}x{h}: overflow 0, send+mic on-screen",
                  m["overflow"] <= 1 and not m["off"] and m["send"]
                  and m["send"][1] <= w and m["send"][3] <= h
                  and m["mic"] and m["mic"][1] <= w, str(m["off"][:4]))
        p.evaluate(SET, DEFAULT)
        p.set_viewport_size({"width": 1280, "height": 900})
        p.wait_for_timeout(400)

        # 5. RTL popovers + drawer at phone/fold (max look too).
        for label, kv in [("rtl", {"chatDirection": "rtl"}),
                          ("rtl-max", dict(b15.MAXLOOK,
                                           chatDirection="rtl"))]:
            p.evaluate(SET, dict(DEFAULT, **kv) if label == "rtl" else kv)
            for w, h in [(390, 844), (280, 653)]:
                p.set_viewport_size({"width": w, "height": h})
                p.wait_for_timeout(400)
                for sel, nm in [("#modeBtn", "mode"), ("#toolsBtn", "tools"),
                                ("#tabAdd", "tab-picker")]:
                    p.evaluate(f"document.querySelector('{sel}')?.click()")
                    p.wait_for_timeout(600)
                    m = p.evaluate(AUDIT)
                    print(f"RTL {label} {w} {nm} off={m['off'][:3]} "
                          f"overflow={m['overflow']}", flush=True)
                    check(f"{label} {nm} {w}: overflow 0, nothing clipped",
                          m["overflow"] <= 1 and not m["off"],
                          str(m["off"][:3]))
                    p.keyboard.press("Escape"); p.wait_for_timeout(250)
                    p.mouse.click(5, 5); p.wait_for_timeout(250)
        p.evaluate(SET, DEFAULT)

        # 6. Composer growth: 100 lines at phone + keyboard height.
        for w, h in [(390, 844), (390, 450), (280, 653)]:
            p.set_viewport_size({"width": w, "height": h})
            p.wait_for_timeout(400)
            p.evaluate("""() => { const t =
              document.querySelector('#messageInput');
              t.focus(); t.value = Array.from({length:100},
                (_,i)=>'line '+i+' with some words to wrap around').join('\\n');
              t.dispatchEvent(new Event('input',{bubbles:true})); }""")
            p.wait_for_timeout(600)
            m = p.evaluate(AUDIT)
            print(f"GROW {w}x{h} composer={m['composer']} send={m['send']} "
                  f"mic={m['mic']} overflow={m['overflow']} off={m['off'][:3]}",
                  flush=True)
            check(f"composer 100 lines {w}x{h}: send on-screen, overflow 0",
                  m["overflow"] <= 1 and m["send"]
                  and m["send"][3] <= h and m["send"][2] >= 0
                  and m["mic"] and m["mic"][3] <= h, str(m["send"]))
            p.evaluate("""() => { const t =
              document.querySelector('#messageInput');
              t.value=''; t.dispatchEvent(new Event('input',{bubbles:true})); }""")
            p.wait_for_timeout(400)

        # 7. Long sidebar titles / username / suggestion chips.
        p.set_viewport_size({"width": 390, "height": 844})
        p.wait_for_timeout(400)
        p.evaluate("""() => {
          const list=document.querySelector('#chatList, .chat-list');
          if (list) list.innerHTML = Array.from({length:5},(_,i)=>
            `<div class="chat-item"><button class="chat-item-main">`+
            `${'A very long conversation title about everything '.repeat(4)}${i}</button>`+
            `<button class="chat-item-menu-btn" aria-label="More">…</button></div>`).join('');
          const prof=document.querySelector('#profileSection');
          if (prof) { const s=prof.querySelector('span,div');
            if (s) s.textContent='averylongusernamewithoutspaces'.repeat(3); }
        }""")
        p.wait_for_timeout(400)
        try:
            p.locator("#mobileSidebarToggle").click(timeout=3000)
            p.wait_for_timeout(600)
        except Exception as e:
            print(f"DRAWER open failed {e!s:.70}", flush=True)
        m = p.evaluate(AUDIT)
        print(f"LONGTITLES off={m['off'][:4]} overflow={m['overflow']}",
              flush=True)
        check("long titles+username drawer 390: overflow 0, nothing clipped",
              m["overflow"] <= 1 and not m["off"], str(m["off"][:4]))
        p.keyboard.press("Escape"); p.wait_for_timeout(300)
        p.reload(); p.wait_for_timeout(1800)
        p.evaluate(SET, DEFAULT)

        # 8. prefers-contrast + print emulation.
        p.set_viewport_size({"width": 390, "height": 844})
        p.emulate_media(contrast="more")
        p.wait_for_timeout(500)
        m = p.evaluate(AUDIT)
        print(f"CONTRAST-MORE off={m['off'][:3]} overflow={m['overflow']}",
              flush=True)
        check("prefers-contrast more: overflow 0, nothing clipped",
              m["overflow"] <= 1 and not m["off"], str(m["off"][:3]))
        p.emulate_media(media="print", contrast="no-preference")
        p.wait_for_timeout(500)
        pr = p.evaluate("""() => ({sw: document.documentElement.scrollWidth,
          iw: innerWidth,
          composer: !!document.querySelector('#composer')?.checkVisibility(),
          sidebar: !!document.querySelector('#sidebar')?.checkVisibility()})""")
        print(f"PRINT {pr}", flush=True)
        check("print: no horizontal overflow", pr["sw"] <= pr["iw"] + 1,
              str(pr))
        p.emulate_media(media="screen")

        browser.close()
    real = [e for e in errors if "localStorage" not in e]
    check("zero page errors", not real, "; ".join(real[:3]))
    failed = [c for c in CHECKS if not c[1]]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0

if __name__ == "__main__":
    harness.run = run
    harness.main()
