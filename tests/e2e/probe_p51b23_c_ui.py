"""P51B23-C probe: cross code-theme design depth (FINAL batch).

App theme x explicit code theme (dark app + light code, light app +
dark code): every syntax token, line number, copy button (normal +
copied), code controls, document status, Theme Studio code preview
and the focus ring inside the code ground must clear AA / non-text
3:1. Owner laws re-checked. Run:
TMPDIR=/dev/shm/p51b23c CB_SHOTS=/dev/shm/p51b23c \\
  ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b23_c_ui.py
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

SET, DEFAULT = b15.SET, b15.DEFAULT

PLANT = r"""() => {
 document.getElementById('probeCodeWrap')?.remove();
 const w = document.createElement('div'); w.id = 'probeCodeWrap';
 w.innerHTML = `<div class="code-block" id="probeCode">
  <div class="code-block-controls">
   <button class="copy-code-btn" id="probeCopy">Copy</button>
   <button class="copy-code-btn copied" id="probeCopied">Copied</button>
   <button class="copy-code-btn run-code-btn" id="probeRun">Run</button>
   <span class="code-lang" id="probeLang">python</span>
  </div>
  <div class="code-document-status" id="probeDocStatus">Saved</div>
  <pre><code class="hljs"><span class="code-line" data-line="1">`
  + `<span class="code-line-number" data-line="1"></span>`
  + ['hljs-keyword','hljs-string','hljs-number','hljs-comment',
     'hljs-title','hljs-type','hljs-attr','hljs-variable']
     .map(c => `<span class="${c}">x</span>`).join(' ')
  + ` plain</span></code></pre></div>
  <pre class="studio-preview-code" id="probeStudio">code block</pre>`;
 document.body.appendChild(w);
 return true;
}"""

MEASURE = r"""() => {
 const parse = c => { const m = String(c).match(/-?[\d.]+/g);
   if (!m) return null; const n = m.map(Number);
   // color-mix resolves to color(srgb r g b) floats, not rgb() ints.
   return String(c).startsWith('color(')
     ? n.map((v, i) => i < 3 ? v * 255 : v) : n; };
 const lum = rgb => { const f = v => { v /= 255;
   return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
   return 0.2126*f(rgb[0]) + 0.7152*f(rgb[1]) + 0.0722*f(rgb[2]); };
 const comp = (fg, bg) => { const a = fg.length > 3 ? fg[3] : 1;
   return [0,1,2].map(i => fg[i]*a + bg[i]*(1-a)); };
 const ratio = (fg, bg) => { const l1 = lum(comp(fg, bg)), l2 = lum(bg);
   return Math.round((Math.max(l1,l2)+0.05)/(Math.min(l1,l2)+0.05)*100)/100; };
 const code = document.getElementById('probeCode');
 const bg = parse(getComputedStyle(code).backgroundColor).slice(0,3);
 const col = el => ratio(parse(getComputedStyle(el).color), bg);
 const out = {bg, codeTheme: document.body.dataset.codeTheme || '',
   theme: document.documentElement.dataset.theme,
   hc: document.documentElement.hasAttribute('data-high-contrast')};
 out.plain = col(code.querySelector('code.hljs'));
 for (const c of ['keyword','string','number','comment','title',
                  'type','attr','variable'])
   out[c] = col(code.querySelector('.hljs-' + c));
 out.lineNumber = col(code.querySelector('.code-line-number'));
 out.copy = col(document.getElementById('probeCopy'));
 out.copied = col(document.getElementById('probeCopied'));
 out.copiedBorder = ratio(parse(getComputedStyle(
   document.getElementById('probeCopied')).borderTopColor), bg);
 out.docStatus = col(document.getElementById('probeDocStatus'));
 out.run = col(document.getElementById('probeRun'));
 out.lang = col(document.getElementById('probeLang'));
 out.copiedColor = getComputedStyle(
   document.getElementById('probeCopied')).color;
 const studio = document.getElementById('probeStudio');
 const sbg = parse(getComputedStyle(studio).backgroundColor).slice(0,3);
 out.studio = ratio(parse(getComputedStyle(studio).color), sbg);
 // Focus ring token as resolved inside the code ground.
 const probe = document.createElement('div');
 probe.style.display = 'none'; code.appendChild(probe);
 probe.style.color = 'var(--focus-ring)';
 out.focusRing = ratio(parse(getComputedStyle(probe).color), bg);
 probe.style.color = 'var(--success)';
 out.successTok = ratio(parse(getComputedStyle(probe).color), bg);
 out.successColor = getComputedStyle(probe).color;
 probe.remove();
 return out;
}"""

TEXT_KEYS = ["plain", "keyword", "string", "number", "comment", "title",
             "type", "attr", "variable", "lineNumber", "copy", "copied",
             "docStatus", "studio", "run", "lang"]

def run(furl, burl):
    import probe_fix8_uiux as base
    base.api(burl, "/api/auth/register",
             {"username": "p51b23cprobe",
              "password": "Probe-Test-Password-123"})
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        ctx = browser.new_context(viewport={"width": 1280, "height": 900},
                                  service_workers="block",
                                  has_touch=True, is_mobile=True)
        ctx.add_init_script(
            "localStorage.setItem('sangam-api-base',"
            + json.dumps(burl + '/api') + ");")
        p = ctx.new_page(); p.set_default_timeout(15000)
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.goto(furl); p.wait_for_timeout(1500)
        f29.login(p, furl, "p51b23cprobe"); p.wait_for_timeout(1500)
        p.evaluate(SET, DEFAULT)
        # Contrast forces github-dark in appearance.js, so it is only
        # paired with that; every other theme x both code themes x
        # every accent (focus ring follows the accent).
        combos = [(t, c) for t in ("light", "dark", "oled")
                  for c in ("github", "github-dark")]
        combos.append(("contrast", "github-dark"))
        for theme, code_theme in combos:
            for accent in ("amber", "blue", "teal", "leaf", "plum",
                           "clay"):
                p.evaluate(SET, dict(DEFAULT, theme=theme,
                                     accentColor=accent,
                                     codeTheme=code_theme))
                p.evaluate(PLANT)
                p.wait_for_timeout(200)
                m = p.evaluate(MEASURE)
                worst = min(m[k] for k in TEXT_KEYS)
                print(f"CODE {theme}/{code_theme}/{accent} "
                      f"worstText={worst} copied={m['copied']} "
                      f"studio={m['studio']} focus={m['focusRing']} "
                      f"bg={m['bg']}", flush=True)
                check(f"{theme}/{code_theme}/{accent} code theme applied",
                      m["codeTheme"] == code_theme, m["codeTheme"])
                for k in TEXT_KEYS:
                    check(f"{theme}/{code_theme}/{accent} {k} >=4.5",
                          m[k] >= 4.5, str(m[k]))
                check(f"{theme}/{code_theme}/{accent} copied shows "
                      f"success colour",
                      m["copiedColor"] == m["successColor"],
                      f"{m['copiedColor']} vs {m['successColor']}")
                check(f"{theme}/{code_theme}/{accent} focus ring >=3 "
                      f"on code ground", m["focusRing"] >= 3,
                      str(m["focusRing"]))
        p.evaluate(SET, dict(DEFAULT, codeTheme="auto"))
        p.wait_for_timeout(500)
        laws = p.evaluate("""() => {
          const q=s=>document.querySelector(s);
          const box=e=>{if(!e)return null;const r=e.getBoundingClientRect();
            return [Math.round(r.left),Math.round(r.right),
                    Math.round(r.top),Math.round(r.bottom)];};
          const tabStrip=q('#tabStrip');
          return {send:box(q('#sendBtn')), mic:box(q('#micBtn')),
            tabBg:tabStrip?getComputedStyle(tabStrip).backgroundColor:null,
            tabText:(tabStrip?.textContent||'').slice(0,80),
            logo:box(q('#sidebar img, .sidebar-logo img, .brand-logo img'))};}""")
        print(f"LAWS {json.dumps(laws)}", flush=True)
        check("owner laws: mic beside send (same row, left of send)",
              laws["mic"] and laws["send"]
              and laws["mic"][1] <= laws["send"][0] + 2
              and abs(laws["mic"][2] - laws["send"][2]) <= 12, str(laws))
        check("owner laws: no 'Sangam' text in top tab row",
              "Sangam" not in (laws["tabText"] or ""), laws["tabText"])
        check("owner laws: transparent tab strip",
              laws["tabBg"] in ("rgba(0, 0, 0, 0)", "transparent"),
              str(laws["tabBg"]))
        check("owner laws: sidebar logo 40x40 box",
              laws["logo"] and laws["logo"][1] - laws["logo"][0] == 40
              and laws["logo"][3] - laws["logo"][2] == 40, str(laws["logo"]))
        browser.close()
    real = [e for e in errors if "localStorage" not in e]
    check("zero page errors", not real, "; ".join(real[:3]))
    failed = [c for c in CHECKS if not c[1]]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0

if __name__ == "__main__":
    harness.run = run
    harness.main()
