"""Round AJ lane D: create journeys — downloads whole + honest,
picks/drafts survive reload, keys never stored.

Defects reproduced before fixing:
- Media gallery + studio "Download result / picture" were plain
  anchors to /api/media/<id>: a gone file or ended sign-in saved
  the server's error reply as the result file (the data-analysis
  and generated-media downloads already refuse this in-page).
- Podcast render showed a player and "Episode rendered." even
  when the audio reply was empty.
- Podcast studio words/picks (title, topic, source, profile,
  length, speakers, script model, music bed, format) and unsaved
  script edits vanished on reload, unlike every other create
  surface; nothing here is a key, so nothing secret is kept.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_media_result_downloads_refuse_error_or_empty():
    downloads = _read("js/shared/downloads.js")
    guard = downloads.split("wireGuardedDownloadLinks")[1]
    # Error and empty replies are refused before any file saves,
    # in plain words through the caller's toast.
    assert "response.ok" in guard
    assert "blob.size === 0" in guard
    assert guard.index("blob.size === 0") < guard.index("downloadBlob(")
    assert "Nothing was downloaded" in guard
    # Right-click / new-tab keeps the real href.
    assert "metaKey" in guard and "ctrlKey" in guard
    for rel in ("js/features/media/media.js",
                "js/features/media/studio.js"):
        src = _read(rel)
        assert "wireGuardedDownloadLinks" in src, rel
        # Both result and picture anchors stay (roundx pins counts).
        assert src.count('class="media-download-link"') >= 2, rel


def test_podcast_render_empty_audio_refused_plainly():
    polish = _read("js/features/polish/polish.js")
    render = polish.split("[data-pod-render]")[1].split(
        "data-pod-tts")[0]
    assert "blob.size === 0" in render
    assert render.index("blob.size === 0") < render.index(
        "createObjectURL")
    assert "nothing was rendered" in render.lower()
    assert "Episode rendered." in render


def test_podcast_words_picks_and_script_survive_reload():
    polish = _read("js/features/polish/polish.js")
    draft = polish.split("wireFormDraft(wrap, 'podcast'")[1].split(
        "});")[0]
    for field in ("data-pod-title", "data-pod-topic",
                  "data-pod-source", "data-pod-profile",
                  "data-pod-length", "data-pod-speakers",
                  "data-pod-model", "data-pod-bed",
                  "data-pod-format"):
        assert field in draft, field
    # The episode list and the script box are not form-draft
    # fields: the list loads from Sangam, and script edits ride
    # the extra draft keyed to their episode (below).
    assert "data-pod-list" not in draft
    assert "data-pod-script" not in draft
    # Unsaved script edits are kept against their episode only,
    # restored over that episode's saved script, and forgotten
    # once saved — never resurrected over another episode.
    assert "podcast-script" in polish
    assert "saveExtraDraft" in polish
    show = polish.split("function showEpisode")[1].split(
        "async function loadEpisode")[0]
    assert "readExtraDraft" in show
    assert "kept.episodeId === ep.id" in show
    save = polish.split("[data-pod-save-script]")[1].split(
        "[data-pod-render]")[0]
    assert "saveExtraDraft('podcast-script', null)" in save
