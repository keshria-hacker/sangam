"""P51B101-A: first-load reclaim via lazy theme tokens.

Measured before (base dca1e77e6): first-load graph 454,222 B gz /
455,000 budget (778 B headroom), 44 files. shared/theme_tokens.js
(5,642 B gz) rode first load only through appearance.js, yet it is
only needed when the user saved custom theme tokens (default
'{}'); index.html pre-paint already paints saved raw tokens.
appearance.js now dynamic-imports it only when tokens exist (or
stale pre-paint inline vars need clearing), re-reading the setting
on resolve. After: 450,245 B gz (reclaim 5,140 B, headroom
5,918 B), 43 files. Final applied state is unchanged.
"""
import gzip
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"


def _first_load():
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [FE / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    files = list(seen) + [FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css",
        "js/vendor/marked.min.js", "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    total = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                for p in files)
    return total, {p.relative_to(FE).as_posix() for p in files}


def test_first_load_reclaim_at_least_3000():
    total, names = _first_load()
    assert "js/shared/theme_tokens.js" not in names
<<<<<<< HEAD
    assert total == 421_455, total  # RAU-B re-pin, shared Show/Hide helper eager (budget 455,000, headroom 33,545 B)
=======
    assert total == 420_096, total  # RAU-F re-pin, artifact/files/privacy CSS deferred (budget 455,000, headroom 34,904 B)
>>>>>>> rau/f
    assert total <= 455_000


def test_appearance_lazy_imports_theme_tokens():
    src = (FE / "js/features/settings/appearance.js").read_text(
        encoding="utf-8")
    assert "from '../../shared/theme_tokens.js'" not in src
    assert "import('../../shared/theme_tokens.js')" in src
    # Settings surface still reaches the module (lazy page import).
    settings = (FE / "js/features/settings/theme_tokens.js").read_text(
        encoding="utf-8")
    assert "shared/theme_tokens.js" in settings


_STUBS = {
    "settings_store.js": (
        "export const __s={theme:'light',customThemeTokens:'{}'};"
        "export const getSetting=k=>__s[k];"
        "export const setSetting=(k,v)=>{__s[k]=v};"
        "export const startSettingsSync=()=>{};"),
    "constants.js": "export const CODE_THEME_URLS={};"
                    "export const STORAGE_KEYS={};",
    "toast.js": "export const showToast=()=>{};",
    "http.js": "export const apiFetch=async()=>{};",
    "settings_core.js": "export const SETTING_KEYS=[];",
    "i18n.js": "export const applyI18n=()=>{};"
               "export const resolveInitialLang=()=>'en';"
               "export const setLang=()=>'en';"
               "export const setLabelOverrides=()=>{};",
    "artwork_core.js": "export const artworkById=()=>null;"
                       "export const backgroundVariant=()=>' ';",
}

_RUNNER = r"""
function styleStub(){const m=new Map();
 const o={setProperty:(k,v)=>m.set(k,String(v)),
  removeProperty:k=>m.delete(k),
  getPropertyValue:k=>m.get(k)||''};
 return new Proxy(o,{get(t,p){if(p==='length')return m.size;
  if(typeof p==='string'&&/^\d+$/.test(p))return [...m.keys()][+p];
  return t[p];}});}
const root={style:styleStub(),dataset:{},attrs:{},
 setAttribute(k,v){this.attrs[k]=v},toggleAttribute(){},
 getAttribute(k){return this.attrs[k]||null}};
const body={style:styleStub(),dataset:{},setAttribute(){},
 toggleAttribute(){}};
globalThis.document={documentElement:root,body,
 querySelector:()=>null,querySelectorAll:()=>[],
 getElementById:()=>null,addEventListener(){}};
globalThis.window={matchMedia:()=>({matches:false,
 addEventListener(){}}),addEventListener(){},innerWidth:1200,
 devicePixelRatio:1};
globalThis.localStorage={getItem:()=>null,setItem(){}};
globalThis.sessionStorage={getItem:()=>null,setItem(){}};
const store=await import('./js/shared/settings_store.js');
const {applyAppearance}=await import(
 './js/features/settings/appearance.js');
const tick=()=>new Promise(r=>setTimeout(r,30));
const sc=process.env.SC;
if(sc==='default'){
 root.style.setProperty('--ui-scale','1');
 root.style.setProperty('--chrome-bottom','40px');
 applyAppearance();await tick();
 console.log(JSON.stringify({loaded:!!globalThis.__tokensLoaded,
  accent:root.style.getPropertyValue('--accent')}));}
if(sc==='tokens'){
 store.__s.customThemeTokens='{"--accent":"#1E7D2D"}';
 applyAppearance();await tick();
 console.log(JSON.stringify({loaded:!!globalThis.__tokensLoaded,
  accent:root.style.getPropertyValue('--accent'),
  soft:root.style.getPropertyValue('--accent-soft'),
  on:root.style.getPropertyValue('--on-accent')}));}
if(sc==='stale'){
 root.style.setProperty('--accent','#ffffff');
 root.style.setProperty('--ui-scale','1');
 applyAppearance();await tick();
 console.log(JSON.stringify({loaded:!!globalThis.__tokensLoaded,
  accent:root.style.getPropertyValue('--accent'),
  scale:root.style.getPropertyValue('--ui-scale')}));}
if(sc==='clear-after'){
 store.__s.customThemeTokens='{"--accent":"#1E7D2D"}';
 applyAppearance();await tick();
 const before=root.style.getPropertyValue('--accent');
 store.__s.customThemeTokens='{}';applyAppearance();
 console.log(JSON.stringify({before,
  after:root.style.getPropertyValue('--accent'),
  soft:root.style.getPropertyValue('--accent-soft')}));}
if(sc==='invalid'){
 root.style.setProperty('--accent','#ffffff');
 store.__s.customThemeTokens='nope';
 applyAppearance();await tick();
 console.log(JSON.stringify({loaded:!!globalThis.__tokensLoaded,
  accent:root.style.getPropertyValue('--accent')}));}
"""


@pytest.fixture(scope="module")
def sandbox(tmp_path_factory):
    if not shutil.which("node"):
        pytest.skip("node unavailable")
    tmp = tmp_path_factory.mktemp("p51b101a")
    app = tmp / "js/features/settings"
    shared = tmp / "js/shared"
    app.mkdir(parents=True)
    shared.mkdir(parents=True)
    shutil.copy(FE / "js/features/settings/appearance.js",
                app / "appearance.js")
    tokens = (FE / "js/shared/theme_tokens.js").read_text(
        encoding="utf-8") + "\nglobalThis.__tokensLoaded=true;\n"
    (shared / "theme_tokens.js").write_text(tokens, encoding="utf-8")
    for name, code in _STUBS.items():
        (shared / name).write_text(code, encoding="utf-8")
    (tmp / "run.mjs").write_text(_RUNNER, encoding="utf-8")
    return tmp


def _run(sandbox, scenario):
    proc = subprocess.run(
        ["node", "run.mjs"], cwd=sandbox,
        env={**os.environ, "SC": scenario},
        capture_output=True, text=True, timeout=60, check=False)
    assert proc.returncode == 0, proc.stderr[-2000:]
    return json.loads(proc.stdout.strip())


def test_default_tokens_never_load_module(sandbox):
    out = _run(sandbox, "default")
    assert out == {"loaded": False, "accent": ""}


def test_saved_tokens_apply_and_derive(sandbox):
    out = _run(sandbox, "tokens")
    assert out["loaded"] is True
    assert out["accent"] == "#1E7D2D"
    assert out["soft"] and out["on"] == "#FFFFFF"


def test_stale_prepaint_vars_cleared(sandbox):
    out = _run(sandbox, "stale")
    assert out == {"loaded": True, "accent": "", "scale": "1"}


def test_clear_after_load_is_synchronous(sandbox):
    out = _run(sandbox, "clear-after")
    assert out == {"before": "#1E7D2D", "after": "", "soft": ""}


def test_invalid_tokens_clear_stale(sandbox):
    out = _run(sandbox, "invalid")
    assert out == {"loaded": True, "accent": ""}


def test_req_b_c_d_reaudit_pinned():
    req = (ROOT / "docs/planning/requirements"
           / "REQ-B-BIG-APPS.md").read_text(encoding="utf-8")
    for row in ("C1", "C2", "C3", "C4", "C5",
                "D1", "D2", "D3", "D4", "D5", "D6"):
        line = next(ln for ln in req.splitlines()
                    if ln.startswith(f"| {row} |"))
        assert "Re-audited 2026-12-22 (B101): partial stands" in line
