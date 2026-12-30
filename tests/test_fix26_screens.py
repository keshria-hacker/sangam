"""FIX26-C pins: non-chat screens measured defects.

Probes: probe_fix26_screens.py (welcome/login/error, sidebar/tabs,
tab picker, 12 tools, profile/settings at 1440; phone 390/320 —
overflow 0, phone 44px-clean, placeholder/label/aria clean apart
from the filter button), probe_fix26b_screens.py (settled states:
Activity panels 272/129/182 tall near-empty, Files summaries with
no disclosure cue + pager shown while loading, Design preview
sandbox pageerror), probe_fix26c_screens.py (after-geometry).
Measured before -> after (1440 unless noted):
- Sidebar filter 32x32, aria-haspopup with no aria-expanded ->
  40x40 (44 coarse), aria-expanded false/true/false across the
  dialog; search input 34 -> 40 tall; empty-state link 36 -> 40.
- Profile menu items, media segments, settings subnav chips,
  Show-details toggles, disclosure summaries 36 -> 40 (44 coarse);
  phone calendar steppers 36x44 -> 44x44.
- Agents carried a second Automations screen (Work strip +
  Agents sub-strip, both 40 tall, same renderer) -> one home in
  Work; the notifications briefings link lands there directly.
- Activity Live runs panel 272px with one empty line (9rem
  loading reserve kept after settling) -> reserve only while
  the role=status loading line shows; Needs-you/crew likewise.
- Files "Upload files" / "How files are prepared" summaries
  looked like headings (no marker) -> chevron + weight + 44px
  row; Previous/Next pager showed disabled while loading ->
  hidden until the first load settles.
- Saved outputs Refresh sat alone on its own row under the
  filter form -> in the filter row beside Search/Clear.
- Automations intro repeated the strip description word for
  word; Media told people to paste an "ID from the gallery"
  that the gallery never showed -> plain code wording, and the
  gallery card now shows its code.
Clean as measured, unchanged: welcome/login (44px+, focus rings,
error role=alert + aria-invalid + describedby + autocomplete),
tab picker (Escape restores focus), settings (Most used/All
settings groups, Reset hover/changed-only by design), Documents
template wall, phone 390/320 (overflow 0, targets 44).
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SURF = (ROOT / "mainfiles/frontend/css/surfaces.css").read_text(
    encoding="utf-8")
STYLE = (ROOT / "mainfiles/frontend/css/style.css").read_text(
    encoding="utf-8")
INDEX = (ROOT / "mainfiles/frontend/index.html").read_text(
    encoding="utf-8")
SIDEBAR = (ROOT / "mainfiles/frontend/js/features/sidebar/sidebar.js"
           ).read_text(encoding="utf-8")
HUB = (ROOT / "mainfiles/frontend/js/features/agents/hub.js"
       ).read_text(encoding="utf-8")
NOTIF = (ROOT / "mainfiles/frontend/js/features/notifications"
         "/notifications.js").read_text(encoding="utf-8")
RUNS = (ROOT / "mainfiles/frontend/js/features/runs/runs.js"
        ).read_text(encoding="utf-8")
FILES = (ROOT / "mainfiles/frontend/js/features/knowledge/files.js"
         ).read_text(encoding="utf-8")
AUTO = (ROOT / "mainfiles/frontend/js/features/automations/ui.js"
        ).read_text(encoding="utf-8")
MEDIA = (ROOT / "mainfiles/frontend/js/features/media/media.js"
         ).read_text(encoding="utf-8")


def test_brace_balanced():
    for css in (SURF, STYLE):
        clean = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
        assert clean.count("{") == clean.count("}")


def test_filter_button_expanded_state_and_size():
    assert 'aria-haspopup="dialog" aria-expanded="false"' in INDEX
    assert "trigger.setAttribute('aria-expanded', 'true');" in SIDEBAR
    assert SIDEBAR.count(
        "trigger.setAttribute('aria-expanded', 'false');") == 2
    assert ".sidebar-search-filter{min-width:40px;height:40px;}" in SURF
    assert ".sidebar-search input{min-height:40px;}" in SURF


def test_desktop_outliers_reach_40_coarse_44():
    assert ".profile-popup-item{min-height:40px;}" in SURF
    assert ".sg-segment,.sp-subnav-chip,.sg-prose-toggle" \
        "{min-height:40px;}" in SURF
    assert ".advanced-section > summary," in SURF
    assert ".sidebar-empty-hint-link{display:inline-flex;" \
        "align-items:center;min-height:40px;}" in SURF
    assert '[data-cal="prev"],[data-cal="next"]{min-width:44px;}' in SURF


def test_one_automations_home():
    assert "{ id: 'automations', label: 'Automations'" not in HUB
    assert "renderAutomations" not in HUB
    assert "showToolSection('work', 'automations')" in NOTIF
    assert "data-agentsub', 'automations'" not in NOTIF


def test_activity_reserve_only_while_loading():
    assert '#liveRuns:has(>p[role="status"]:only-child)' \
        "{min-height:9rem;}" in SURF
    assert '#liveRuns:has(>p:not([role="status"]):only-child)' \
        "{min-height:0;}" in SURF
    assert '#needsYou:has(>p:not([role="status"]):only-child)' \
        "{min-height:0;}" in SURF
    assert "[data-crew-list]:not(:empty){min-height:0;}" in SURF


def test_files_disclosure_cue_and_pager_hidden_until_settled():
    assert ".files-workspace > details > summary{" in SURF
    assert ".files-workspace > details[open] > summary::before" \
        "{transform:rotate(90deg);}" in SURF
    assert '<nav class="artifact-pages" aria-label="File pages" hidden>' \
        in FILES


def test_artifacts_refresh_in_filter_row():
    form = RUNS.split('aria-label="Filter saved outputs"', 1)[1]
    form = form.split("</form>", 1)[0]
    assert "data-refresh" in form
    assert "Refresh list" in form


def test_plain_words_automations_and_media():
    assert "Briefings, messages and backups work without AI; " \
        "agent tasks need a model." not in AUTO
    assert "Only agent tasks need a model." in AUTO
    assert "Paste its ID from the gallery" not in MEDIA
    assert "audio media id" not in MEDIA
    assert "Copy the code shown under it in the gallery below" in MEDIA
    # the gallery card really shows the code the words point at
    assert "Code: <code>${escapeHtml(j.id)}</code>" in MEDIA
