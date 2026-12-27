"""Round AG lane D: create/research journeys (documents/slides/
poster/motion/diagrams/data/media/research), desktop + 390px.

Defects reproduced by reading the journeys end to end (the same
shapes RAF-D measured in Chromium, on the surfaces it did not
reach):
- Empty/error downloads saved as success: the tracked-changes
  Word download, a stored gallery image download (an error body
  saved as a .png), and a generated video/music file shown as a
  player + download link even when the file reply was an error
  or empty.
- Picks beside kept words reset on reload: motion template,
  document page size/margins, past-research search and media
  history search (diagram saved-search already survives).
- Poster custom width/height fields kept showing 1080x1350
  after opening/restoring a poster of a different custom size,
  so Apply would resize the page to numbers nobody chose.
- Research plan edits over 500 characters were kept whole but
  silently cut to 500 on restore, instead of coming back whole
  for the plain too-long refusal at Approve.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_empty_or_error_download_is_never_a_success():
    revision = _read("js/features/create/revision_diff.js")
    word = revision.split("[data-review-word]")[1].split(
        "loadVersions")[0]
    assert "blob.size === 0" in word
    assert word.index("blob.size === 0") < word.index(
        "createObjectURL")
    # A malformed filename must not throw raw URI jargon.
    assert "catch" in word.split("decodeURIComponent")[1][:120]

    image = _read("js/features/image/image.js")
    download = image.split('[data-act="download"]')[1].split(
        "recipeRows")[0]
    assert "res.ok" in download
    assert "blob.size === 0" in download

    studio = _read("js/features/media/studio.js")
    generated = studio.split("succeeded' && r.media_id")[1].split(
        "['failed', 'cancelled']")[0]
    assert "blob.size === 0" in generated
    assert ".ok" in generated


def test_picks_beside_kept_words_survive_reload():
    motion = _read("js/features/create/motion.js")
    only = motion.split("wireFormDraft(bodyEl, 'motion'")[1] \
        .split("});")[0]
    assert "[data-motion-template]" in only
    # Template options load later: re-apply the kept pick, and
    # remember it as the current pick for the replace guard.
    assert "retryFormDraft(bodyEl)" in motion
    assert "templateValue = templateSelect.value" in motion

    hub = _read("js/features/create/hub.js")
    assert "document-page" in hub
    assert "saveExtraDraft" in hub
    assert "wireExtraDraft" in hub
    # The editor re-renders its selects; the kept pick must be
    # rendered back as the selected option, not the default.
    assert "pagePicks.size" in hub
    assert "pagePicks.margin" in hub

    research = _read("js/features/knowledge/research.js")
    assert "research-jobs-search" in research
    assert "[data-jobs-search]" in research.split(
        "research-jobs-search")[1].split("});")[0]

    media = _read("js/features/media/media.js")
    assert "media-history-search" in media
    assert "[data-media-history-q]" in media.split(
        "media-history-search")[1].split("});")[0]
    # Clearing the search must clear the kept words too, or the
    # cleared filter resurrects on reload.
    clear = media.split("data-mj-clear-search")[1].split("});")[0]
    assert "dispatchEvent" in clear or "forgetFormDraft" in clear


def test_poster_custom_size_fields_match_the_page():
    poster = _read("js/features/design/poster-canvas.js")
    assert "syncCustomSizeFields" in poster
    helper = poster.split("function syncCustomSizeFields")[1] \
        .split("\n  }")[0]
    assert "data-poster-custom-w" in helper
    assert "design.width" in helper
    assert "data-poster-custom-h" in helper
    assert "design.height" in helper
    # Opening a saved poster and restoring the kept draft both
    # replace the design, so both must re-sync the fields.
    assert poster.count("syncCustomSizeFields()") >= 3


def test_research_plan_restore_never_cuts_words():
    research = _read("js/features/knowledge/research.js")
    restore = research.split("const keptPlan")[1].split(
        "const cardStatus")[0]
    assert "slice(0, 500)" not in restore
    assert "row.text.value = kept.text" in restore
    assert "row.comment.value = kept.comment" in restore
    # The plain too-long refusal at Approve still guards length.
    assert "is too long" in research
