"""FIX46-C screens/UI premium (probe_fix46_screens.py).

Fresh angles vs fix45: touch-target size, iOS-zoom input font,
multiple primaries, danger-next-to-primary, label case/jargon,
icon-text centering, clipped controls, descender clipping,
broken/distorted images, font families, button radii, placeholder
contrast, label-colon mix, tiny checks, active-nav clipping,
same-row height misalignment, panel edges, icon-only titles,
disabled-without-reason, summary height, word/ellipsis overflow,
disabled-looks-enabled, empty-state action, checkbox alignment.
Modes: 30 tools 1440/1024/768/390, Settings 12 categories,
interact (opened disclosures) 390, dark 390/1440, seeded long +
unbroken names (notebooks/prompts/agents landed; projects name
max 80, workflow nodes, automation trigger 422 by design),
welcome/login/forgot/palette/home chrome, focus walk subset.

Measured before -> after (real backend + Chromium, overflow 0
every mode):
1. Disabled form controls had no system look: only .btn classes
   dimmed, so disabled Search mail / Pages inputs and the Email
   unread-only checkbox (cursor:pointer via its label) looked
   fully usable at 1440/1024/768/390. One disabled field state
   (opacity .75 like FIX37-C buttons, not-allowed, sunken ground;
   label row stops inviting a tap). After: disabledLooksEnabled 0
   on Email/Calendar both widths. Form-state mechanism after
   Origin UI / Kibo UI component patterns (credit, no branding,
   no React — plain CSS in surfaces.css).
2. "Caps" jargon beside plain field labels: Night "Your caps" /
   "Save caps" / "Caps saved", Budgets "Daily soft/hard cap",
   "hard caps (JSON)", settings-search entries, Workflows
   "Submit to my server". Now limits in plain words ("Your
   limits", "Save limits", "Daily warning/stopping limit",
   "Send to my server"); ids, API fields and search keywords
   unchanged (cap/hard kept as search keywords).
3. Phone action rows ragged: Voice transcript buttons 50px
   beside 44px siblings at 390 (flex 1 1 8rem, two-line labels,
   align-items:end). Button-only action rows now stretch +
   centre + tighter inline padding at <=680px, and the Voice
   strip is a uniform 2-column grid (all 50px, one deliberate
   strip); rows containing labels/selects are excluded (first
   attempt stretched a button to 79px beside a labelled select
   — measured and corrected). Desktop unchanged (40px system).

Verified not defects: multiple primaries are per-form/per-subhead
(Media, Calendar, Night, Studio, Code); clipped controls at 390
are the scrollable subnav strip with the active item fully
visible; clamped card text carries Show more; sg-dup-title is
the deliberate visually-hidden duplicate heading; panel left
edges 315 vs card 334 is panel padding; TitleCase buttons are
proper-noun destinations (Skills/Knowledge/Analytics); empty
states name where the action lives (mic in composer, Compose);
checkbox/icon-text alignment, placeholder contrast (light+dark),
iOS-zoom font, radii, font families (Inter/Sora/JetBrains Mono
roles), image distortion, ellipsis-without-title — all clean.
Chat/composer/model-picker chrome (36px pills, 32px provider
filter chips at 390) is batch A's — noted only.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_disabled_form_controls_look_disabled():
    css = _read("css/surfaces.css")
    assert ".tool-tab-body :is(input,select,textarea):disabled{" in css
    assert "opacity:.75;cursor:not-allowed;background:var(--surface-sunken);}" in css
    assert ".tool-tab-body label:has(> input:disabled){" in css


def test_limits_plain_words_not_caps():
    night = _read("js/features/night/night.js")
    assert "'Save limits'" in night
    assert "<h4>Your limits</h4>" in night
    assert "Save caps" not in night and "Caps saved" not in night
    budgets = _read("js/features/settings/budgets.js")
    assert "'Daily warning limit (USD)'" in budgets
    assert "'Daily stopping limit (USD)'" in budgets
    assert "soft cap" not in budgets and "hard cap" not in budgets
    page = _read("js/features/settings/settings_page.js")
    assert "Daily stopping limit:" in page
    assert "budget cap spend spending cost limit hard stopping daily" in page  # search keywords kept
    wf = _read("js/features/workflows/workflows.js")
    assert ">Send to my server</button>" in wf


def test_phone_action_rows_uniform():
    css = _read("css/surfaces.css")
    assert (".tool-tab-body :is(.vs-controls,.sg-prompt-row,.motion-actions)"
            ":not(:has(> label,> select,> input,> textarea))") in css
    assert "align-self:stretch;text-align:center;" in css
    assert ("display:grid;grid-template-columns:1fr 1fr;"
            "grid-auto-rows:1fr;}") in css
