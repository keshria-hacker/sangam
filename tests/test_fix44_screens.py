"""FIX44-C screens/content/buttons/a11y (probe_fix44_screens.py).
Fresh angles vs fix43: heading order/landmarks/skip-link,
placeholder-only + visible required cues, vague button verbs,
color-only status, svg/canvas/img naming, range/progress/meter
semantics, infinite animation, title-only info, target
spacing/overlap (clip-aware), same-row button height variance,
full text contrast AA, tiny text/line-height, truncation without
full text, implicit-submit buttons. Modes: all 30 tools
1440+390, tablet 1024+768, dark, WCAG text-spacing override,
pseudo-localisation +40%, RTL, forced-colors, reduced-motion,
focus tab-walk, 12 Settings categories.

Measured before -> after (real backend + Chromium, overflow 0
everywhere incl. RTL/tablet/dark/spacing/pseudo):
1. Required fields with only an aria-label had no visible required
   cue (Files web address; Calendar subscription/title/value/from/
   to/QR/people/habit/amount/start-date; Settings search test) —
   screen readers heard "(required)", sighted users learned only
   on submit. fixRequiredMarks now appends "(required)" to the
   placeholder, or a visible star when there is no placeholder
   (date fields). Zero layout shift for placeholder fields.
2. Plain .btn had no min-height floor: measured 36px at 768
   (Security Enable/Disable tool buttons) vs 40px for
   btn-primary/secondary/danger in the same rows, and no coarse
   44px rule; root cause was a Phase-1 <=900px
   `.library ul li .btn{min-height:36px}` rule outranking the
   floors. Now .btn joins both floors and that rule is 40px
   (measured 83x40 at 768, 83x44 coarse at 390 after).
3. Vague verbs with no context in a button list: Studio
   "Generate", Saved outputs "Search", Life "Convert", Settings
   "Search", search-overlay "Search". Each now carries an
   aria-label naming the job (visible word stays first).
4. Image ops jargon: Vary/Upscale/Inpaint/Outpaint/Image prompt/
   Describe now say in plain words what they do to the photo.
5. Image engine select disabled with no reason while checking
   availability: now aria-describedby the availability note plus
   a title that clears when it enables. Settings web-search test
   button likewise starts with a checking title (sync overwrites).

Verified not defects: heading order, landmarks (one main, named
navs), skip link target, placeholder-only labels (none),
color-only status (lib-status On/Off text; first-pass hits were
content-visibility skipped cards reporting empty innerText —
probe now forces content-visibility visible), svg/canvas/img
naming, widget semantics, infinite animation under
reduced-motion, title-only info, target overlap/cramped (poster
canvas at 768/1024 and Settings segmented at 390 were
scroll-clip artifacts — probe is clip-aware now; skills pin vs
New skill likewise a content-visibility artifact), row button
height variance, text contrast AA light+dark (poster "YOU ARE
INVITED" is canvas artwork text), tiny text except deliberate
11px uppercase group labels (--text-label token), truncation,
implicit-submit buttons, form inputs without name (SPA forms are
JS-handled; name only matters for native submission, and adding
names would change FormData payloads), 11px group labels.
Chat/composer/sidebar findings noted only (batch A): 36px
composer/tab rows desktop, composer + search-chats + resize
handle focus indicator, toast dismiss overlapping header.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_required_visible_cue_for_aria_only_fields():
    surface = _read("js/shared/surface.js")
    assert "field.setAttribute('placeholder', `${placeholder} (required)`);" in surface
    assert "mark.className = 'sg-required-mark';" in surface
    assert "field.after(mark);" in surface


def test_plain_btn_target_floor():
    css = _read("css/style.css")
    assert ".btn-primary,.btn-secondary,.btn-danger,.btn{min-height:40px;}" in css
    assert ".btn-primary.btn-sm,.btn-secondary.btn-sm,.btn-danger.btn-sm,.btn{min-height:44px;}" in css
    # the <=900px library rule that actually capped them at 36px
    assert ".library ul li .btn {\n    flex: 1 1 auto;" in css
    assert "min-height: 36px;\n  }\n  .library pre" not in css


def test_vague_verbs_name_the_job():
    assert 'aria-label="Generate video or music">Generate</button>' in _read(
        "js/features/media/studio.js")
    assert 'aria-label="Search saved outputs">Search</button>' in _read(
        "js/features/runs/runs.js")
    assert 'aria-label="Convert units">Convert</button>' in _read(
        "js/features/calendar/life.js")
    assert 'aria-label="Search the web (test)"' in _read(
        "js/features/settings/sections.js")
    assert 'data-search-go aria-label="Search again">Search</button>' in _read(
        "js/features/polish/polish.js")


def test_image_ops_plain_words():
    image = _read("js/features/image/image.js")
    for label in ("Vary — make a similar version of this photo",
                  "Make bigger: this photo",  # P51B89-C jargon dropped; P51B96-G label-in-name
                  "Inpaint — repaint the masked area",
                  "Outpaint — extend the photo edges",
                  "Image prompt — write a prompt from this photo",
                  "Describe this photo"):
        assert f'aria-label="{label}"' in image, label


def test_disabled_reasons_image_engine_and_search_test():
    image = _read("js/features/image/image.js")
    assert 'aria-describedby="studioAvailability" title="Checking if image making is ready…"' in image
    assert "engineEl.title = studioEnabled ? '' : 'Image making is not ready yet" in image
    assert 'aria-busy="true" title="Loading styles…"' in image
    assert image.count("styleEl.title = '';") == 2
    assert 'title="Checking web search first…">Search</button>' in _read(
        "js/features/settings/sections.js")
