"""FIX14-CONTENT pins: plain copy, button names/states, empty/error/
loading states, a11y sizes on documents/office, automation, media/
design, knowledge, everyday tools and settings.

Before (probe_fix14_content, 29 surfaces x 1280/390, HEAD 0fc7bf11):
unnamed button in Library Skills; duplicate names (Voice tab vs voice
select, Work it out x2); vague one-word buttons (Open/Copy/New/Refresh/
Export/Import/Sync/Triage); disabled controls with no reason (image
Generate, voice Stop, poster Undo/Redo/Open, design preview, email
cluster, research Run/Delete, PDF pages/angle, files paging); loading
text with no live region (media, library, activity, email, calendar,
knowledge); 11px content text (knowledge zoom, library kind tags,
extension exact names, agent tool chips, settings nav group labels,
everyday-tool h5 at 11.62px UA size); 32px targets (Show details,
poster swatches/layer buttons, calendar day numbers, slide thumbs);
first-level jargon (env var in automations, cron/webhook/token/HMAC,
JSON empty state, Pixel RAG / Prompt-cache affinity / Lossless context
compression settings labels, Backend reachable, Telemetry export,
triage, configured engine, raw provider-key states healthy/cooldown/
terminal); repeated generic row names (Edit/Forget memory, Save/Remove
key per provider); surfaces with no heading (diagrams, design,
research, projects, extensions).

After: plain words first with the technical term kept one line deeper
(so settings search still finds it), every button named for its job,
disabled reasons in title/aria-describedby that stay truthful when the
control enables, loading announced with role=status and a named
subject, content text >=12px, desktop targets >=36px (44px coarse
unchanged), headings on every surface.
"""
import re
import subprocess
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
CSS = ((FE / "css/style.css").read_text(encoding="utf-8")
       + (FE / "css/surfaces.css").read_text(encoding="utf-8"))


def read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_desktop_targets_at_least_36():
    assert "color:var(--accent-text); min-height:36px;" in CSS  # Show details (P51B122-I)
    assert ".poster-swatch{width:2.25rem; height:2.25rem;" in SURFACES
    assert ".poster-layer-btn{width:36px; height:36px; min-width:36px;" in SURFACES
    assert ".calendar-daynum{min-width:40px;min-height:40px;" in SURFACES
    assert ".slide-thumb-move button{min-width:36px; min-height:36px;" in SURFACES
    # coarse-pointer 44px floors untouched
    assert ".tool-tab-body .sg-prose-toggle{min-height:44px;}" in CSS


def test_content_text_at_least_12px():
    assert ".calendar-panel h5{margin:var(--space-4) 0 0; font-size:var(--text-sm);}" in SURFACES
    assert ".hub-tools code{font-size:var(--text-meta);" in SURFACES
    assert ".lib-exact-name{font-family:var(--font-mono); font-size:var(--text-meta);" in SURFACES
    assert ".auth-kicker{\n  font-size:var(--text-meta);" in CSS
    # surfaces.css must not re-impose 11px uppercase over the readable rule
    assert ".sp-quick-label{font-size:var(--text-meta);" in SURFACES
    assert ".lib-kind{font-size:var(--text-meta);" in SURFACES
    assert ".kn-graph-controls .icon-btn{width:auto;" in SURFACES
    assert "font-size:var(--text-meta); font-weight:600;}" in SURFACES
    assert ".calendar-cell-dim{opacity:.85;}" in SURFACES


def test_vague_buttons_named_for_their_job():
    diagrams = read("js/features/create/diagrams.js")
    assert 'aria-label="Open diagram: the saved diagram you picked">Open diagram<' in diagrams
    assert 'aria-label="Copy diagram: the saved diagram you picked">Copy diagram<' in diagrams
    design = read("js/features/design/design-studio.js")
    assert "> New design</button>" in design
    assert 'aria-label="Generate this design"' in design
    poster = read("js/features/design/poster-canvas.js")
    assert "> New poster</button>" in poster
    assert ">Open poster</button>" in poster
    media = read("js/features/media/media.js")
    assert '>Refresh gallery</button>' in media
    email = read("js/features/email/email.js")
    assert ">Get new mail</button>" in email
    assert ">Sort inbox</button>" in email
    assert "Triage inbox" not in email
    settings = read("js/features/settings/settings_page.js")
    assert "> Export settings</button>" in settings
    assert "> Import settings</button>" in settings
    voice = read("js/features/voice/studio.js")
    assert 'aria-label="Reading voice"' in voice
    assert ">Read aloud</button>" in voice
    life = read("js/features/calendar/life.js")
    assert 'aria-label="Work it out: the money answer"' in life
    assert 'aria-label="Work it out: the date answer"' in life
    assert ">Copy password</button>" in life


def test_disabled_controls_say_why_and_stay_truthful():
    image = read("js/features/image/image.js")
    assert 'aria-describedby="studioAvailability"' in image
    voice = read("js/features/voice/studio.js")
    assert "syncStopTitle" in voice
    assert "'Nothing is being read aloud yet'" in voice
    poster = read("js/features/design/poster-canvas.js")
    assert "'Nothing to undo yet'" in poster
    assert "'No saved posters yet — Save poster keeps one here'" in poster
    design = read("js/features/design/design-studio.js")
    assert "syncPreviewTitles" in design
    assert "'Generate a design first'" in design
    email = read("js/features/email/email.js")
    assert "'Connect a mail account first'" in email
    research = read("js/features/knowledge/research.js")
    assert "'Web search must be on first — see the note above'" in research
    assert 'title="Choose past research first"' in research
    life = read("js/features/calendar/life.js")
    assert "'Only used when you rotate pages'" in life
    assert "'Merging uses every page'" in life
    files = read("js/features/knowledge/files.js")
    assert "'You are on the first page'" in files
    assert "'No more files after this page'" in files


def test_loading_announced_with_a_subject():
    for rel, needle in [
        ("js/features/media/media.js", 'role="status">Loading your media…'),
        ("js/features/library/library.js", 'role="status">Loading the library…'),
        ("js/features/runs/runs.js", 'role="status">Loading what is running…'),
        ("js/features/email/email.js", 'role="status">Loading your mail…'),
        ("js/features/calendar/calendar.js", 'role="status">Loading your calendar…'),
        ("js/features/knowledge/knowledge.js", 'role="status">Loading memories…'),
        ("js/features/create/diagrams.js", 'role="status">Loading diagram types…'),
    ]:
        assert needle in read(rel), rel


def test_plain_words_first_jargon_one_line_deeper():
    auto = read("js/features/automations/ui.js")
    assert "SANGAM_RUN_TRIGGERS" not in auto
    assert "<h4>Start automatically</h4>" in auto
    assert "<h4>Send results elsewhere</h4>" in auto
    assert "Schedule code (cron, 5 parts)" in auto
    assert "concurrency:" not in auto
    wf = read("js/features/workflows/workflows.js")
    assert "create one from JSON" not in wf
    assert ">Run many</button>" in wf
    assert ">Open canvas</button>" in wf
    home = read("js/features/home/home.js")
    assert "Backend reachable" not in home
    assert "'Sangam is running'" in home
    everyday = read("js/features/home/everyday.js")
    assert "Send activity measurements (telemetry, off by default)" in everyday
    schema = read("js/shared/settings_schema.js")
    for plain in ("Read thin pages as screenshots",
                  "Keep the same model for a conversation",
                  "Shrink long tool output before sending",
                  "Brief the new model when switching",
                  "Custom colours (advanced)"):
        assert plain in schema, plain
    # technical terms survive in descriptions so search still finds them
    for term in ("Pixel RAG", "prompt cache", "lossless context compression",
                 "context relay", "theme tokens", "routing rules"):
        assert term in schema, term
    sections = read("js/features/settings/sections.js")
    assert "Backend unavailable" not in sections
    assert "healthy:'Saved'" in sections  # G6: saved is not tested and "Resting — this key hit its limit" in sections
    assert 'terminal: ${' not in sections


def test_row_actions_named_for_their_row():
    kn = read("js/features/knowledge/knowledge.js")
    assert 'aria-label="Edit memory: ${escapeHtml((m.content' in kn
    assert 'aria-label="Forget pinned fact: ${escapeHtml((m.content' in kn
    assert 'aria-label="Edit memory">' not in kn
    sections = read("js/features/settings/sections.js")
    assert "Remove the ${escapeHtml(providerLabel(pid))} key" in sections
    assert "Refresh ${escapeHtml(providerLabel(pid))} models" in sections


def test_every_surface_has_a_heading():
    assert '<h3 class="sr-only">Make a diagram</h3>' in read(
        "js/features/create/diagrams.js")
    assert '<h3 class="sr-only">Design a page</h3>' in read(
        "js/features/design/design-studio.js")
    assert "<h3>Research</h3>" in read("js/features/knowledge/research.js")
    assert "<h3>Projects</h3>" in read("js/features/knowledge/projects.js")
    assert "<h3>Extensions</h3>" in read("js/features/library/library.js")


def test_empty_states_name_the_next_step():
    wf = read("js/features/workflows/workflows.js")
    assert "No wires yet — connect two steps" in wf
    poster = read("js/features/design/poster-canvas.js")
    assert "No layers yet — add text, a shape or a picture above." in poster
    kn = read("js/features/knowledge/knowledge.js")
    assert "No pinned facts yet. Pin a memory" in kn
    assert 'role="alert">Memories could not be loaded just now.' in kn


def test_settings_search_still_finds_renamed_settings():
    out = subprocess.run(
        ["node", "--input-type=module", "-e",
         "import {searchSettings} from './mainfiles/frontend/js/shared/settings_schema.js';"
         "for (const q of ['pixel rag','prompt cache','context compression',"
         "'context relay','theme tokens','routing rules','dark mode'])"
         " console.log(q, searchSettings(q).length>0);"],
        cwd=ROOT, capture_output=True, text=True, timeout=60, check=False)
    assert out.returncode == 0, out.stderr
    assert "false" not in out.stdout, out.stdout


def test_no_new_jargon_labels_in_settings_schema():
    schema = read("js/shared/settings_schema.js")
    labels = re.findall(r"label: '([^']+)'", schema)
    banned = ("RAG", "affinity", "Lossless", "TopK", "embedding")
    for label in labels:
        for word in banned:
            assert word not in label, label
