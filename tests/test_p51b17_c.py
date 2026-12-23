"""P51B17-C: focus-ring bypasses closed, multi-ground ring guard.

Measured before (probe_p51b17_c_ui, 46/58): the B15/B16 guarded
--focus-ring token measured 3.51-3.77:1 under custom accents, but
15 focus outlines still painted raw var(--accent) at 1.0-1.69:1
(table-scroll, math, mermaid, citation, art preview, chart,
team/cmp cards, learn deck, poster, slide thumb, stream code,
design preview), the pill focus shadow sat at 1.0-1.27:1, the
stop shadow at 2.87:1 (light), six fields (auth, message edit,
teams, learn, code-agent) suppressed the keyboard outline
entirely via later :focus{outline:none} rules, and a custom
--bg-surface/--bg-elevated menu ground alone left the ring at
1.75-2.2:1 on menus. After: probe 58/58, every indicator >=3:1.
"""
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8") + (ROOT / "mainfiles/frontend/css/surfaces.css").read_text(encoding="utf-8")  # Suite Y1: rules moved to deferred sheet
SURFACES = (ROOT / "mainfiles/frontend/css/surfaces.css").read_text(
    encoding="utf-8")
TOKENS_URL = (ROOT / "mainfiles/frontend/js/shared/theme_tokens.js").as_uri()


def test_no_raw_accent_focus_outline():
    for css in (CSS, SURFACES):
        for line in css.splitlines():
            if "outline:2px solid var(--accent)" in line:
                # Slide-block selection on the slide canvas is the
                # one deliberate non-focus state outline left.
                assert ".slide-block.selected" in line, line
            if (":focus-visible" in line
                    and ":not(:focus-visible)" not in line
                    and "box-shadow" in line):
                assert "accent-rgb" not in line, line
                assert "danger-rgb" not in line, line
    assert ".kn-node:focus-visible{stroke:var(--focus-ring);" in SURFACES


def test_keyboard_outline_not_suppressed_on_fields():
    for sel in (".auth-card input:focus:not(:focus-visible){",
                ".auth-alt-form input:focus:not(:focus-visible){",
                ".auth-welcome-langrow select:focus:not(:focus-visible){",
                ".msg.user .msg-edit-textarea:focus:not(:focus-visible){",
                ".teams-controls textarea:focus:not(:focus-visible){",
                ".learn-answer textarea:focus:not(:focus-visible){",
                ".ca-input-row textarea:focus:not(:focus-visible){"):
        assert sel in CSS, sel
    # Empty-composer Send keeps its focus shadow.
    assert '.send-btn[data-empty="true"]:not(:focus-visible){' in CSS


def _node(body):
    script = (
        "import { deriveFocusRingForGrounds, applyThemeTokens,"
        f" contrastRatio, parseColorToRgb }} from {json.dumps(TOKENS_URL)};\n"
        + body)
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=ROOT, capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


def test_multi_ground_ring_clears_floor_on_divergent_grounds():
    out = _node("""
        const sets = [
          [[243,237,224],[17,17,17],[17,17,17]],   // light, dark menus
          [[28,26,23],[255,255,255],[255,255,255]], // dark, white menus
          [[0,0,0],[255,235,0],[255,235,0]],
          [[255,255,255],[0,0,0],[128,128,128]],
        ];
        const accents = ['#8A4B12','#DFA66B','#FFEB00','#000000',
                         '#FFFFFF','#123B8F','#00FF00'];
        const rows = [];
        for (const grounds of sets)
          for (const hex of accents) {
            const ring = parseColorToRgb(deriveFocusRingForGrounds(
              parseColorToRgb(hex).slice(0, 3), grounds)).slice(0, 3);
            rows.push(Math.min(...grounds.map(
              g => contrastRatio(ring, g))));
          }
        console.log(JSON.stringify(rows));
    """)
    assert len(out) == 28
    # Three mutually spread grounds (white/black/mid-grey) cannot
    # all clear 3:1 with any single colour; derivation maximises
    # the worst ratio there (>=2.2 measured) instead of collapsing.
    assert all(r >= 3.0 for r in out[:21]), out
    assert all(r >= 2.2 for r in out[21:]), out


def test_custom_menu_ground_alone_derives_ring_explicit_wins():
    out = _node("""
        const props = new Map();
        let theme = 'light';
        globalThis.document = { documentElement: {
          getAttribute: (n) => n === 'data-theme' ? theme : null,
          style: {
            setProperty: (k, v) => props.set(k, v),
            removeProperty: (k) => props.delete(k),
            getPropertyValue: (k) => props.get(k) ?? '',
          },
        }};
        globalThis.getComputedStyle = () => ({
          getPropertyValue: () => '#8A4B12' });
        applyThemeTokens(JSON.stringify(
          {'--bg-surface': '#111111', '--bg-elevated': '#111111'}));
        const surf = Object.fromEntries(props);
        applyThemeTokens(JSON.stringify(
          {'--bg-surface': '#111111', '--focus-ring': '#123456'}));
        const explicit = Object.fromEntries(props);
        applyThemeTokens(JSON.stringify({}));
        const none = Object.fromEntries(props);
        console.log(JSON.stringify({surf, explicit, none}));
    """)
    ring = out["surf"]["--focus-ring"]
    assert ring != "#123456"
    # Derived ring is a mid tone: visible on paper and dark menus.
    assert out["explicit"]["--focus-ring"] == "#123456"
    assert "--focus-ring" not in out["none"]
