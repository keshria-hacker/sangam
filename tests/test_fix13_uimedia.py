"""FIX13-UIMEDIA pins: deliberate placement + premium rhythm on the
media/design surfaces (image, voice, design, poster, media, studio,
motion). Measured before/after in docs/planning/fix13/FIX13-UIMEDIA.md
(real backend + Chromium, internal screenshots only)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
# FIX13 seam: surface styles ship in css/surfaces.css (async);
# read shipped CSS in cascade order.
CSS = ((FE / "css/style.css").read_text(encoding="utf-8")
       + (FE / "css/surfaces.css").read_text(encoding="utf-8"))
SECTION = CSS[CSS.index("/* ---------- FIX13-UIMEDIA"):]
IMAGE = (FE / "js/features/image/image.js").read_text(encoding="utf-8")
VOICE = (FE / "js/features/voice/studio.js").read_text(encoding="utf-8")
DESIGN = (FE / "js/features/design/design-studio.js").read_text(encoding="utf-8")
POSTER = (FE / "js/features/design/poster-canvas.js").read_text(encoding="utf-8")
MEDIA = (FE / "js/features/media/media.js").read_text(encoding="utf-8")
STUDIO = (FE / "js/features/media/studio.js").read_text(encoding="utf-8")
MOTION = (FE / "js/features/create/motion.js").read_text(encoding="utf-8")
SURFACE = (FE / "js/shared/surface.js").read_text(encoding="utf-8")


def test_one_left_edge_and_panel_rhythm():
    # Image sat 900px wide with 140px dead right; voice panels inset
    # 20px further than media/studio; media panels 4px right of studio.
    assert ".image-studio{max-width:none;gap:var(--panel-gap);}" in SECTION
    assert ".voice-studio{padding:0;max-width:none;}" in SECTION
    assert '<div class="sg-lane">' in MEDIA
    assert "library sg-lane" not in MEDIA
    for cls in (".image-studio-form{", ".vs-section{"):
        assert cls in SECTION
    assert SECTION.count("border-radius:var(--panel-radius)") >= 4
    assert "box-shadow:var(--panel-shadow)" in SECTION


def test_image_engine_in_control_row_and_ops_grouped():
    # Engine was a full-width select alone on its own row; the 32 local
    # edit buttons were one ungrouped wall; "Check again" floated
    # disabled while the engine check was still running.
    controls = IMAGE[IMAGE.index("image-gen-controls"):]
    assert controls.index('id="studioEngine"') < controls.index('id="studioStyle"')
    assert controls.index('id="studioStyle"') < controls.index('id="studioGenerate"')
    assert 'id="studioHosted"' in controls  # key panel under its chooser
    for group in ("Turn, size and finish", "Colour and light",
                  "Looks and patterns"):
        assert f'aria-label="{group}"' in IMAGE
    assert IMAGE.count('class="image-ops-group"') == 3
    assert '<h3 class="gallery-title">Edit a photo</h3>' not in IMAGE
    assert "checkingStatus" in IMAGE
    assert "retryStatus.hidden = hosted || available || checkingStatus" in IMAGE


def test_design_brief_actions_and_no_duplicate_generate():
    # Generate stretched 72px tall beside the brief, New orphaned on
    # its own row, and a second cloned Generate sat inside the preview
    # empty box (surface.js empty-state action).
    assert 'class="ds-brief-actions"' in DESIGN
    brief = DESIGN[DESIGN.index("ds-brief-actions"):]
    assert brief.index('id="dsNew"') < brief.index('id="dsGenerate"')
    assert ".ds-brief-row{flex-direction:column" in SECTION
    assert ".ds-brief-actions .btn-primary{margin-inline-start:auto;}" in SECTION
    assert "'.ds-preview-empty'" not in SURFACE
    assert 'class="ds-preview-actions"' in DESIGN


def test_poster_topbar_buttons_not_stretched():
    # Download-size label stretched every topbar button to 63px;
    # the title input had no visible label while Size did.
    assert ".poster-top-actions{align-items:end;}" in SECTION
    assert 'class="poster-field poster-title-field">Poster name' in POSTER
    assert ".poster-layer-btn{width:36px;height:36px;}" in SECTION


def test_voice_configure_then_act_stop_honest():
    # Speak sat mid-row with Stop/Clean after it; Stop was live with
    # nothing playing; the download row reserved empty space.
    row = VOICE[VOICE.index('id="vsVoice"'):]
    assert row.index('id="vsClean"') < row.index('id="vsStop"')
    assert row.index('id="vsStop"') < row.index('id="vsSpeak"')
    assert 'id="vsStop" type="button" disabled' in VOICE
    assert "stopBtn.disabled = false" in VOICE
    assert "vs-download-row hidden" in VOICE
    assert ".vs-controls .btn-primary{margin-inline-start:auto;}" in SECTION
    assert ".vs-controls label{display:flex;flex-direction:column" in SECTION


def test_media_studio_primary_and_honest_fields():
    # Studio Generate was secondary while every sibling primary led;
    # lyrics showed for video; ref2's two jobs had no subheads.
    assert '<button class="btn-primary" id="genCreate" aria-label="Generate video or music">Generate</button>' in STUDIO
    assert 'placeholder="Lyrics (music only, optional)" hidden' in STUDIO
    assert "select('#genLyrics').hidden = event.target.value !== 'music'" in STUDIO
    assert MEDIA.count('class="sg-subhead"') == 2
    assert 'style="max-width:100%"' not in MEDIA
    assert 'style="max-width:100%"' not in STUDIO
    assert ".media-result-video,.media-result-audio{display:block" in SECTION


def test_motion_fields_steps_and_primary():
    # Motion labels/steps had no layout CSS at all; Render was plain
    # .btn (secondary look) beside a disabled secondary.
    assert MOTION.count('class="motion-field') == 4
    assert '<button class="btn-primary" type="button" data-motion-render>' in MOTION
    assert 'class="motion-actions"' in MOTION
    assert ".motion-step-row{display:flex" in SECTION
    assert ".motion-field{display:flex;flex-direction:column" in SECTION


def test_type_and_focus_rhythm():
    # Controls inherited the UA font (13.333px on poster x28); prompt
    # textareas dropped the focus ring for a border colour alone.
    assert ".tool-tab-body :is(button,input,select,textarea)" \
           "{font-family:inherit;}" in SECTION
    assert "outline:2px solid var(--focus-ring)" in SECTION
    assert "border-radius:var(--radius-md);line-height:1.55;" in SECTION
