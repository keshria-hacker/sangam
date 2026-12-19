"""FIX49-C screens/a11y/plain words (probe_fix49_screens.py).

Fresh angles: disabled-without-reason, duplicate accessible names,
label-in-name, truncated control text, title-only labels, clickable
non-controls, required markers, input type/spellcheck mismatches,
status areas without live regions, heading skips, jargon in visible
labels, tiny text, target overlap, 200% text zoom — all 30 tools at
320px, every Settings category at 320, sub-tabs of Documents/Media/
Automations/Workflows (83 rows), zoom on 5 screens at 390.

Fixed (measured before -> after in Chromium):
1. Calendar day buttons 44px wide inside 37px cells at 320,
   overlapping both neighbours (a tap near an edge opened the wrong
   day) -> whole-cell width, 36x44 at 320, 46x44 at 390, overlap 0,
   weekday strip gap aligned with the grid.
2. Connection-check fix buttons ran off-screen at 320 ("Open
   Settings" right edge 335, "Copy start command" 384) because
   .doc-check never wrapped -> rows wrap, button on its own line,
   nothing clipped.
3. Design "Comfortable" segments truncated at 320 (80px box, 91px
   text) in four rows -> segments size to their word and wrap.
4. Plain words: Studio "pipeline job" family -> "Make voice, image
   or audiobook" / "Start creating" / "Your creations"; provider
   fields -> service address / your API key; podcast "extractive
   fallback" -> "Sangam writes a simple script itself".
5. Password maker showed the new password in plain text with no way
   to hide it -> hidden by default, Show/Hide toggle (aria-pressed),
   a fresh password starts hidden again, copy unchanged.
6. Subtitle download buttons were disabled with the reason only in
   a title (invisible on touch) -> visible hint, aria-describedby,
   hint updates when built / when words change.
7. Label-in-name: saved-diagram/poster pickers and Email
   account/folder selects now carry the visible words in their
   accessible name ("Open a saved diagram", "Folder: INBOX").

Verified not defects: "no name" inputs all have wrapping labels;
"no cap" inputs are labelled; On/Off segments sit in labelled
groups; statusNoLive hits are static empty states; 200% text zoom
overflow 0; clipped hits are the scrolling section strips.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_phone_calendar_doccheck_and_segments_wrap():
    css = _read("css/surfaces.css")
    assert ".calendar-grid,.calendar-weekdays{gap:var(--space-1);}" in css
    assert ".calendar-daynum{min-width:0;width:calc(100% + 2*var(--space-1));" in css
    assert ".doc-check{flex-wrap:wrap;}" in css
    assert ".doc-fix{margin-inline-start:auto;}" in css
    assert (".design-control .sg-segment{flex:1 1 auto;"
            "padding-inline:var(--space-3);}") in css


def test_studio_and_podcast_plain_words():
    studio = _read("js/features/media/studio.js")
    assert "Make voice, image or audiobook" in studio
    assert "Start creating" in studio
    # visible words only; code comments may keep the old term
    for gone in ("New pipeline job", "Create pipeline job",
                 "Loading pipeline jobs", "No pipeline jobs"):
        assert gone not in studio
    assert "Provider base URL" not in studio
    polish = _read("js/features/polish/polish.js")
    assert "extractive fallback" not in polish
    assert "Sangam writes a simple script itself" in polish


def test_password_maker_hidden_with_show_toggle():
    life = _read("js/features/calendar/life.js")
    assert 'type="password" data-ev-password-out' in life
    assert 'data-ev-password-show aria-pressed="false">Show<' in life
    assert "out.type = 'password';" in life  # fresh password re-hides


def test_subtitle_downloads_visible_disabled_reason():
    studio = _read("js/features/media/studio.js")
    assert 'id="studioDubHint">Build subtitles first' in studio
    assert studio.count('aria-describedby="studioDubHint"') == 3
    assert "build again to turn downloads back on" in studio


def test_select_names_carry_visible_words():
    assert 'aria-label="Open a saved diagram"' in _read(
        "js/features/create/diagrams.js")
    poster = _read("js/features/design/poster-canvas.js")
    assert 'data-poster-open-list disabled aria-busy="true"' in poster
    email = _read("js/features/email/email.js")
    assert 'aria-label="Folder: INBOX"' in email
    assert "`Folder: ${state.folder}`" in email
    assert "`Account: ${accountSel.selectedOptions[0]?.textContent" in email
