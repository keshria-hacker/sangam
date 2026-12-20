"""P51B16-C probe: measured design/customization, next surfaces.

Accent presets x themes contrast, shortcuts modal, command palette,
profile/mode/tune/tools popovers, many tabs, rendered markdown
extremes (wide table, long code, long URL), toast, forced-colors,
reduced-motion, placeholder/disabled contrast, settings sections.
Run:
TMPDIR=/dev/shm/p51b16c CB_SHOTS=/dev/shm/p51b16c \
  ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b16_c_ui.py
"""
from __future__ import annotations
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
import probe_fix8_uiux as base
import probe_p51b15_c_ui as b15
from playwright.sync_api import sync_playwright

CHECKS = []
def check(name, ok, detail=""):
    CHECKS.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}", flush=True)

SET, AUDIT, DEFAULT = b15.SET, b15.AUDIT, b15.DEFAULT

PAIRS = r"""() => {
 const el = document.createElement('div'); el.style.display='none';
 document.body.appendChild(el);
 const parse = c => { const m = String(c).match(/[\d.]+/g);
   return m ? m.map(Number) : null; };
 const tok = n => { el.style.color=''; el.style.color=`var(${n})`;
   return parse(getComputedStyle(el).color); };
 const lum = rgb => { const f = v => { v/=255;
   return v<=0.03928 ? v/12.92 : Math.pow((v+0.055)/1.055,2.4); };
   return 0.2126*f(rgb[0])+0.7152*f(rgb[1])+0.0722*f(rgb[2]); };
 const comp=(fg,bg)=>{const a=fg.length>3?fg[3]:1;
   return [0,1,2].map(i=>fg[i]*a+bg[i]*(1-a));};
 const ratio=(fg,bg)=>{ if(!fg||!bg) return null;
   const l1=lum(comp(fg,bg)), l2=lum(bg);
   return Math.round((Math.max(l1,l2)+0.05)/(Math.min(l1,l2)+0.05)*100)/100; };
 const bg=tok('--bg-base'), surf=tok('--bg-surface')||bg;
 const inp=document.querySelector('#messageInput');
 const ph=inp?getComputedStyle(inp,'::placeholder').color:null;
 const send=document.querySelector('#sendBtn');
 const scs=send?getComputedStyle(send):null;
 return {
  text1: ratio(tok('--text-primary'),bg),
  text2: ratio(tok('--text-secondary'),bg),
  text3: ratio(tok('--text-tertiary'),bg),
  text2surf: ratio(tok('--text-secondary'),surf),
  text3surf: ratio(tok('--text-tertiary'),surf),
  disabled: ratio(tok('--text-disabled'),bg),
  accent: ratio(tok('--accent'),bg),
  accentSurf: ratio(tok('--accent'),surf),
  onAccent: ratio(tok('--on-accent'),tok('--accent')),
  focus: ratio(tok('--focus-ring'),bg),
  placeholder: ph?ratio(parse(ph),bg):null,
  sendFgBg: scs?ratio(parse(scs.color),parse(scs.backgroundColor)):null,
  sendDisabled: send?send.disabled:null};
}"""

MD_INJECT = r"""() => {
 const host = document.querySelector('#messages');
 if (!host) return false;
 const longUrl = 'https://example.com/' + 'segment/'.repeat(30) + 'end';
 const cells = Array.from({length:8},(_,i)=>`<th>Column ${i} heading</th>`).join('');
 const row = Array.from({length:8},(_,i)=>`<td>value-${i}-with-long-content</td>`).join('');
 host.innerHTML = `
 <div class="msg assistant"><div class="msg-body">
  <div class="assistant-response">
   <p>See <a href="${longUrl}">${longUrl}</a> and
      ${'supercalifragilisticexpialidocious'.repeat(4)} done.</p>
   <div class="table-scroll" tabindex="0"><table><thead><tr>${cells}</tr></thead><tbody><tr>${row}</tr></tbody></table></div>
   <div class="code-block"><pre><code>${'x = compute_something(argument_one, argument_two)  # '.repeat(6)}</code></pre></div>
   <img alt="wide" style="width:2000px;height:40px" src="data:image/gif;base64,R0lGODlhAQABAAAAACw=">
   <details><summary>${'long summary '.repeat(20)}</summary><p>body</p></details>
   <blockquote><p>${'quoted words '.repeat(20)}</p></blockquote>
   <h1>${'Very long heading '.repeat(8)}</h1>
  </div></div></div>
 <div class="msg user"><div class="msg-body">
  <div class="user-text">${'userlongword'.repeat(30)}</div></div></div>`;
 return true;
}"""

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b16cprobe",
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
        f29.login(p, furl, "p51b16cprobe"); p.wait_for_timeout(1500)
        p.evaluate(SET, DEFAULT)

        # 1. Accent presets x themes: AA pairs.
        for theme in ["light", "dark", "oled"]:
            for accent in ["amber", "blue", "teal", "leaf", "plum", "clay"]:
                p.evaluate(SET, {"theme": theme, "accentColor": accent,
                                 "customThemeTokens": "{}"})
                m = p.evaluate(PAIRS)
                print(f"PRESET {theme} {accent} " + json.dumps(m),
                      flush=True)
                check(f"preset {theme}/{accent}: text AA, on-accent AA, "
                      "focus>=3",
                      m["text1"] >= 4.5 and m["text2"] >= 4.5
                      and m["onAccent"] >= 4.5 and m["focus"] >= 3,
                      str(m))
        p.evaluate(SET, DEFAULT)

        # 2. Shortcuts modal + command palette + popovers at widths.
        for w, h in [(390, 844), (320, 700), (280, 653), (844, 390)]:
            p.set_viewport_size({"width": w, "height": h})
            p.wait_for_timeout(400)
            p.evaluate("document.querySelector('#shortcutsBtn')?.click()")
            p.wait_for_timeout(1300)
            m = p.evaluate(AUDIT)
            vis = p.evaluate("""() => { const e =
              document.querySelector('#shortcutsOverlay .modal');
              if (!e || !e.checkVisibility()) return null;
              const r = e.getBoundingClientRect();
              const cs = getComputedStyle(e);
              const ov = e.parentElement.getBoundingClientRect();
              return [Math.round(r.left),Math.round(r.right),
                      Math.round(r.top),Math.round(r.bottom),
                      e.scrollHeight, e.clientHeight, innerWidth,
                      cs.transform, cs.width, cs.maxWidth,
                      Math.round(ov.left), Math.round(ov.right),
                      getComputedStyle(e.parentElement).padding]; }""")
            print(f"SHORTCUTS {w}x{h} box={vis} off={m['off']}", flush=True)
            check(f"shortcuts {w}x{h}: modal in viewport, overflow 0",
                  vis and vis[0] >= 0 and vis[1] <= m["vw"]
                  and vis[3] <= m["vh"]
                  and m["overflow"] <= 1 and not m["off"], str(vis))
            p.keyboard.press("Escape"); p.wait_for_timeout(300)

            p.keyboard.press("Control+p"); p.wait_for_timeout(1300)
            m = p.evaluate(AUDIT)
            pal = p.evaluate("""() => {
              const e = document.querySelector(
                '.command-palette, [class*=palette], [role=dialog]');
              const all = [...document.querySelectorAll(
                '.command-palette, [class*=palette]')]
                .filter(x => x.checkVisibility());
              const t = all[0]; if (!t) return null;
              const r = t.getBoundingClientRect();
              return [t.className.toString().slice(0,40),
                Math.round(r.left),Math.round(r.right),
                Math.round(r.top),Math.round(r.bottom)]; }""")
            print(f"PALETTE {w}x{h} box={pal} off={m['off']}", flush=True)
            check(f"palette {w}x{h}: in viewport, overflow 0",
                  pal and pal[1] >= 0 and pal[2] <= m["vw"]
                  and pal[4] <= m["vh"]
                  and m["overflow"] <= 1 and not m["off"], str(pal))
            p.keyboard.press("Escape"); p.wait_for_timeout(300)

        # Popovers: profile, mode, tune, tools at 390/280.
        for w, h in [(390, 844), (280, 653)]:
            p.set_viewport_size({"width": w, "height": h})
            p.wait_for_timeout(400)
            for sel, nm in [("#profileSection", "profile"),
                            ("#modeBtn", "mode"), ("#tuneBtn", "tune"),
                            ("#toolsBtn", "tools")]:
                try:
                    p.evaluate(f"document.querySelector('{sel}')?.click()")
                except Exception as e:
                    print(f"POP {w} {nm} click-failed {e!s:.70}",
                          flush=True)
                    continue
                p.wait_for_timeout(500)
                m = p.evaluate(AUDIT)
                print(f"POP {w}x{h} {nm} off={m['off']} "
                      f"overflow={m['overflow']}", flush=True)
                check(f"popover {nm} {w}: overflow 0, nothing clipped",
                      m["overflow"] <= 1 and not m["off"], str(m["off"]))
                p.keyboard.press("Escape"); p.wait_for_timeout(250)
                p.mouse.click(w - 5, 5); p.wait_for_timeout(250)

        # 3. Rendered markdown extremes.
        for w, h in [(1280, 900), (390, 844), (320, 700), (280, 653)]:
            p.set_viewport_size({"width": w, "height": h})
            p.wait_for_timeout(350)
            ok = p.evaluate(MD_INJECT); p.wait_for_timeout(400)
            m = p.evaluate(AUDIT)
            wide = p.evaluate("""() => [...document.querySelectorAll(
              '#messages *')].filter(e => e.checkVisibility() &&
                e.getBoundingClientRect().right > innerWidth + 1)
              .slice(0,8).map(e => { const r=e.getBoundingClientRect();
                let sc=false,n=e.parentElement;
                while(n&&n!==document.body){const c=getComputedStyle(n);
                  if(['auto','scroll'].includes(c.overflowX)&&
                     n.scrollWidth>n.clientWidth+1) sc=true;
                  n=n.parentElement;}
                return [e.tagName, e.className.toString().slice(0,30),
                  Math.round(r.right), sc]; })""")
            print(f"MD {w}x{h} overflow={m['overflow']} wide={wide}",
                  flush=True)
            check(f"markdown {w}: overflow 0, wide only in scrollers",
                  ok and m["overflow"] <= 1
                  and all(x[3] for x in wide), str(wide))
        p.reload(); p.wait_for_timeout(1800)
        p.evaluate(SET, DEFAULT)

        # 4. Many tabs: open via picker repeatedly (desktop + phone).
        p.set_viewport_size({"width": 1280, "height": 900})
        p.wait_for_timeout(400)
        for i in range(10):
            try:
                p.locator("#tabAdd").click(timeout=3000)
                p.wait_for_timeout(450)
                items = p.locator(".tab-picker-item, .tab-picker-list button")
                items.nth(i % max(1, items.count())).click(timeout=3000)
                p.wait_for_timeout(550)
            except Exception as e:
                print(f"TABS open {i} failed {e!s:.70}", flush=True)
                break
        for w, h in [(1280, 900), (768, 1024), (390, 844), (280, 653)]:
            p.set_viewport_size({"width": w, "height": h})
            p.wait_for_timeout(450)
            m = p.evaluate(AUDIT)
            tabs = p.evaluate("""() => {
              const strip = document.querySelector('#tabStrip');
              const ts = [...document.querySelectorAll(
                '#tabStrip [role=tab], #tabStrip .tab')]
                .filter(e => e.checkVisibility());
              const add = document.querySelector('#tabAdd');
              const ar = add ? add.getBoundingClientRect() : null;
              return {n: ts.length,
                strip: strip && [strip.scrollWidth, strip.clientWidth],
                add: ar && [Math.round(ar.left), Math.round(ar.right)],
                minTabW: ts.length ? Math.round(Math.min(
                  ...ts.map(e => e.getBoundingClientRect().width))) : null};
            }""")
            print(f"TABS {w}x{h} {tabs} off={m['off']} "
                  f"overflow={m['overflow']}", flush=True)
            check(f"many tabs {w}: overflow 0, + reachable, tabs >=40 wide",
                  m["overflow"] <= 1 and tabs["add"]
                  and tabs["add"][1] <= w
                  and (tabs["minTabW"] is None or tabs["minTabW"] >= 40),
                  str(tabs))

        # 5. Toast with long text at phone/fold.
        for w, h in [(390, 844), (280, 653)]:
            p.set_viewport_size({"width": w, "height": h})
            p.wait_for_timeout(350)
            p.evaluate("""async () => { const t = await import(
              '/js/shared/toast.js');
              t.showToast({type:'error', title:'Something went wrong',
                message:'A very long explanation '.repeat(12)}); }""")
            p.wait_for_timeout(600)
            m = p.evaluate(AUDIT)
            toast = p.evaluate("""() => { const e = document.querySelector(
              '#toastContainer > *'); if (!e) return null;
              const r = e.getBoundingClientRect();
              return [Math.round(r.left),Math.round(r.right),
                      Math.round(r.top),Math.round(r.bottom)]; }""")
            print(f"TOAST {w} box={toast} off={m['off']}", flush=True)
            check(f"toast {w}: in viewport, overflow 0",
                  toast and toast[0] >= 0 and toast[1] <= w
                  and toast[3] <= h and m["overflow"] <= 1, str(toast))
            p.wait_for_timeout(4500)

        # 6. Forced colors + reduced motion emulation.
        p.set_viewport_size({"width": 390, "height": 844})
        p.emulate_media(forced_colors="active")
        p.wait_for_timeout(500)
        m = p.evaluate(AUDIT)
        fc = p.evaluate("""() => { const s = document.querySelector(
          '#sendBtn'); const cs = getComputedStyle(s);
          return [cs.backgroundColor, cs.color, cs.borderTopWidth,
                  cs.forcedColorAdjust]; }""")
        print(f"FORCED off={m['off']} send={fc}", flush=True)
        check("forced-colors: overflow 0, nothing clipped",
              m["overflow"] <= 1 and not m["off"], str(m["off"]))
        p.emulate_media(forced_colors="none", reduced_motion="reduce")
        p.wait_for_timeout(500)
        rm = p.evaluate("""() => { const e = document.querySelector(
          '#composer'); const cs = getComputedStyle(e);
          return [cs.transitionDuration, cs.animationDuration]; }""")
        print(f"REDUCED-MOTION composer={rm}", flush=True)
        check("reduced-motion: composer transitions near-zero",
              all(float(x.rstrip('s').split(',')[0] or 0) <= 0.01
                  for x in rm), str(rm))
        p.emulate_media(reduced_motion="no-preference")

        # 7. Settings sections at 320: every nav destination.
        p.reload(); p.wait_for_timeout(1800)
        p.evaluate(SET, DEFAULT)
        p.set_viewport_size({"width": 320, "height": 700})
        p.wait_for_timeout(400)
        try:
            p.locator("#mobileSidebarToggle").click(timeout=3000)
            p.wait_for_timeout(500)
            p.locator("#profileSection").click(timeout=3000)
            p.wait_for_timeout(500)
            p.locator("#preferencesBtn").click(timeout=3000)
            p.wait_for_timeout(1800)
        except Exception as e:
            print(f"SETTINGS open failed {e!s:.90}", flush=True)
        nav = p.evaluate("""() => {
          window.__setBtns = [...document.querySelectorAll('.sp-cat')]
            .filter(e => e.checkVisibility() &&
              (e.textContent||'').trim());
          return window.__setBtns.map(e =>
            (e.className.toString().slice(0,28)+'|'+
             (e.textContent||'').trim().slice(0,26))); }""")
        print(f"SETTINGS nav={nav[:20]}", flush=True)
        seen = []
        for i in range(min(len(nav), 14)):
            try:
                p.evaluate("(i) => { if (window.__setBtns?.[i]) "
                           "window.__setBtns[i].click(); }", i)
                p.wait_for_timeout(650)
            except Exception:
                continue
            m = p.evaluate(AUDIT)
            seen.append((nav[i], m["overflow"], m["off"][:3]))
            print(f"SETTINGS[{i}] {nav[i]} overflow={m['overflow']} "
                  f"off={m['off'][:3]}", flush=True)
        check("settings sections 320: overflow 0, nothing clipped",
              bool(seen) and all(s[1] <= 1 and not s[2] for s in seen),
              str([s for s in seen if s[1] > 1 or s[2]]))
        p.keyboard.press("Escape"); p.wait_for_timeout(400)

        # 8b. Max look + modal/palette/inspector/chips; custom bg.
        p.reload(); p.wait_for_timeout(1800)
        p.evaluate(SET, b15.MAXLOOK)
        for w, h in [(390, 844), (320, 700), (1280, 900)]:
            p.set_viewport_size({"width": w, "height": h})
            p.wait_for_timeout(400)
            p.evaluate("document.querySelector('#shortcutsBtn')?.click()")
            p.wait_for_timeout(1300)
            m = p.evaluate(AUDIT)
            print(f"MAXSHORT {w} off={m['off'][:4]} overflow={m['overflow']}",
                  flush=True)
            check(f"max-look shortcuts {w}: overflow 0, nothing clipped",
                  m["overflow"] <= 1 and not m["off"], str(m["off"][:4]))
            p.keyboard.press("Escape"); p.wait_for_timeout(300)
            p.keyboard.press("Control+p"); p.wait_for_timeout(1300)
            m = p.evaluate(AUDIT)
            print(f"MAXPAL {w} off={m['off'][:4]} overflow={m['overflow']}",
                  flush=True)
            check(f"max-look palette {w}: overflow 0, nothing clipped",
                  m["overflow"] <= 1 and not m["off"], str(m["off"][:4]))
            p.keyboard.press("Escape"); p.wait_for_timeout(300)
        p.evaluate(SET, DEFAULT)
        # Inspector panel forced open with long content, phone/fold.
        for w, h in [(390, 844), (280, 653), (768, 1024)]:
            p.set_viewport_size({"width": w, "height": h})
            p.wait_for_timeout(350)
            p.evaluate("""() => { const e =
              document.querySelector('#inspectorPanel');
              e.classList.remove('hidden');
              e.innerHTML = '<h2>' + 'Inspector heading '.repeat(6) +
                '</h2><p>' + 'detail words '.repeat(60) + '</p>' +
                '<button>Action</button>'; }""")
            p.wait_for_timeout(400)
            m = p.evaluate(AUDIT)
            box = p.evaluate("""() => { const e =
              document.querySelector('#inspectorPanel');
              const r = e.getBoundingClientRect();
              return [Math.round(r.left), Math.round(r.right),
                      Math.round(r.width)]; }""")
            print(f"INSPECTOR {w} box={box} off={m['off'][:4]} "
                  f"overflow={m['overflow']}", flush=True)
            check(f"inspector {w}: in viewport, overflow 0",
                  box[0] >= 0 and box[1] <= w and m["overflow"] <= 1
                  and not m["off"], str(box))
            p.evaluate("""() => document.querySelector(
              '#inspectorPanel').classList.add('hidden')""")
        # Attachment chips: many, long names, in composer.
        p.set_viewport_size({"width": 390, "height": 844})
        p.wait_for_timeout(400)
        print("SEND-BEFORE-CHIPS " + json.dumps(p.evaluate(AUDIT)["send"]),
              flush=True)
        p.evaluate("""() => { const host =
          document.querySelector('#fileChips');
          if (!host) return;
          host.innerHTML = Array.from({length:6}, (_,i) =>
            `<span class="file-chip"><span class="file-chip-icon">F</span>` +
            `<span class="file-chip-info"><span class="file-chip-name">` +
            `very-long-file-name-${i}-` + 'x'.repeat(40) +
            `.pdf</span><span class="file-chip-size">1 MB</span></span>` +
            `<button class="file-chip-remove" aria-label="Remove">x</button></span>`
          ).join(''); }""")
        p.wait_for_timeout(450)
        m = p.evaluate(AUDIT)
        print(f"CHIPS390 off={m['off'][:4]} overflow={m['overflow']} "
              f"send={m['send']}", flush=True)
        check("attachment chips 390: overflow 0, Send on-screen >=40",
              m["overflow"] <= 1 and not m["off"] and m["send"]
              and m["send"][3] <= 844 and m["send"][4] >= 40
              and m["send"][5] >= 40, str(m["send"]))
        p.reload(); p.wait_for_timeout(1800)
        p.evaluate(SET, DEFAULT)
        # Custom --bg-base extremes: text pairs.
        for theme, bgv in [("light", "#000000"), ("dark", "#FFFFFF"),
                           ("light", "#FFEB00"), ("dark", "#FFEB00")]:
            p.evaluate(SET, {"theme": theme, "customThemeTokens":
                             json.dumps({"--bg-base": bgv})})
            m = p.evaluate(PAIRS)
            print(f"CUSTOMBG {theme} {bgv} " + json.dumps(m), flush=True)
            # bg+text are explicit picks, AA-warned in Theme Studio;
            # the derived focus ring is not picked and must hold.
            check(f"custom bg {theme}/{bgv}: derived focus>=3",
                  m["focus"] >= 3, str(m))
        p.evaluate(SET, DEFAULT)

        # 8. High-contrast setting + long announcement banner at fold.
        p.set_viewport_size({"width": 280, "height": 653})
        p.evaluate(SET, {"theme": "contrast"})
        p.wait_for_timeout(500)
        m = p.evaluate(PAIRS)
        print("HIGHCONTRAST " + json.dumps(m), flush=True)
        check("high-contrast: text>=7 on-accent>=4.5 focus>=3",
              m["text1"] >= 7 and m["onAccent"] >= 4.5
              and m["focus"] >= 3, str(m))
        p.evaluate(SET, {"theme": "light",
                         "announcementBanner": "Maintenance tonight: " +
                         "please save your work before ten in the evening. " * 4,
                         "announcementBannerType": "warning"})
        p.wait_for_timeout(600)
        m = p.evaluate(AUDIT)
        print(f"BANNER280 off={m['off']} overflow={m['overflow']} "
              f"send={m['send']}", flush=True)
        check("long banner 280: overflow 0, Send on-screen",
              m["overflow"] <= 1 and not m["off"] and m["send"]
              and m["send"][3] <= 653, str(m["off"]))
        p.evaluate(SET, DEFAULT)

        browser.close()
    real = [e for e in errors if "localStorage" not in e]
    check("zero page errors", not real, "; ".join(real[:3]))
    failed = [c for c in CHECKS if not c[1]]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0

if __name__ == "__main__":
    harness.run = run
    harness.main()
