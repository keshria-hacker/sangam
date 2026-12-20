"""P51B19-C: saved look really paints first; artwork/pattern/selection
grounds; RTL composer cluster.

Measured before (probe_p51b19_c_ui, 24/51): the B18 pre-paint painted
the saved look, then initAppearance applied DEFAULTS over it because
the settings store held defaults until loadSettings — under a slow
settings fetch every look variable (theme, line height, radius, fonts,
inspector/tab/background vars, custom tokens, chat column) sat at its
default, exotic-look reload CLS 0.62. Scene/god artwork in chat scope
had no scrim (its comment promised one): worst-case secondary text
3.56-3.75:1 at strength 1; everywhere scope scrim 58% at .8 opacity
was worse (2.46-2.81). Dots at strength 1 put secondary text at
1.47-3.64:1 on the dot colour, grid 4.35 in high contrast, and the
30% accent selection wash put secondary text at 3.58-4.16:1. In RTL
(Urdu) at 280px max look the physical margin-left:auto cluster pushed
the mic off-screen (right edge 352 in a 280 viewport). After: probe
53/53, CLS 0.0001, early paint equals settled on every variable.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
STORE = (ROOT / "mainfiles/frontend/js/shared/settings_store.js").read_text(
    encoding="utf-8")


def test_store_hydrates_saved_look_before_first_apply():
    # Hydration runs at module init (before initAppearance can apply
    # defaults) and again for the real account in initSettingsAccount.
    assert "function hydrateCache(key)" in STORE
    assert "if (first) hydrateCache(first);" in STORE
    assert "if (cacheKey) hydrateCache(cacheKey);" in STORE
    # Only validated values hydrate; junk in cache cannot paint.
    assert "if (validate(k, v)) settings[k] = v;" in STORE


def test_artwork_scrim_both_scopes():
    # 78% base scrim (P51B22-C; was 72%) at a .55 opacity cap: worst-case (pure black /
    # white artwork) secondary text >=4.5 in light and dark, measured
    # rendered in the probe. Chat scope scene/god and everywhere
    # scope share the maths; P51B20-C put the user image on it too.
    assert CSS.count("color-mix(in srgb,var(--bg-base) 78%,transparent)") == 4
    assert "opacity:calc(var(--chat-bg-opacity) * .55)" in CSS
    assert "opacity:calc(var(--chat-bg-opacity) * .8)" not in CSS


def test_pattern_and_selection_grounds_softened():
    # Dots/grid pattern colours and the selection wash are tints now:
    # primary+secondary >=4.5 on them at strength 1, every theme and
    # accent (probe, rendered colours).
    assert CSS.count(
        "radial-gradient(color-mix(in srgb,var(--border-strong) "
        "45%,transparent) 1px,transparent 1px)") == 2
    assert CSS.count(
        "color-mix(in srgb,var(--border-soft) 70%,transparent) 1px") == 4
    assert "::selection{background:rgba(var(--accent-rgb),.16);}" in CSS


def test_composer_cluster_margins_are_logical():
    # Physical margin-left:auto pushed the mic off-screen in RTL at
    # fold width; logical margins mirror the cluster, LTR unchanged.
    for rule in (".composer-controls .send-btn{margin-inline-start:auto;",
                 ".composer-controls #micBtn{margin-inline-start:auto}",
                 ".composer-meta{flex:0 1 auto;margin-inline-start:auto;"):
        assert rule in CSS, rule
    assert ".composer-controls #micBtn{margin-left:auto}" not in CSS
    # At fold width the mic's auto margin carries the cluster; Send's
    # own auto margin split the free space and separated mic/send.
    assert ".composer-controls .send-btn{margin-inline-start:0}" in CSS
