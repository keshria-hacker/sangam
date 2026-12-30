"""Round AK lane D: create journeys — downloads whole + honest,
drafts/picks survive reload, keys never stored.

Defects reproduced before fixing:
- A rendered motion video could be played and sent to chat but
  never downloaded from Motion (media/studio results already
  offer a guarded download); the only way out was the player's
  own right-click menu, which saves an error reply as the file.
- The writing-polish draft is deliberately not stored (that
  panel promises nothing is kept), but it also never marked the
  tab dirty or asked before leaving — a reload or close lost
  the words silently, unlike every kept draft beside it.
- Clean-pasted-text showed the cleaned words with no Copy,
  unlike the rewrite/citation/comments results beside it, so
  the result had to be selected by hand.
- Data report/dataset downloads had no in-flight guard, so a
  double-click downloaded the same file twice (the guarded
  media downloads already refuse the second click).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_motion_video_downloads_guarded():
    motion = _read("js/features/create/motion.js")
    assert "wireGuardedDownloadLinks" in motion
    result = motion.split("function renderResult")[1].split(
        "function renderHistory")[0]
    # A real download link beside the player, named for the
    # scene, fetched in-page so an error/empty reply is plain
    # words and nothing is downloaded (shared guard, RAJ-D).
    assert "media-download-link" in result
    assert "Download video" in result
    assert ".mp4" in result
    assert "wireGuardedDownloadLinks(container" in result
    assert "Download failed" in result
    # The scene title reaches the filename (RAT-D: captured at
    # pick time as pickedTitle, before the fetch).
    assert "const pickedTitle = job.title" in motion
    assert "renderResult(resultBox, result, pickedTitle" in motion


def test_writing_polish_words_ask_before_leaving_not_stored():
    writing = _read("js/features/create/writing_studio.js")
    # Still not a kept draft: the panel promises nothing stored.
    draft = writing.split("const draftFields =")[1].split(";")[0]
    assert "data-ws-polish-input" not in draft
    # But words there mark the tab dirty and warn on unload, so
    # a reload/close asks instead of losing them silently; the
    # kept drafts beside it still need no unload warning.
    sync = writing.split("const syncDraft =")[1].split(
        "bodyEl.addEventListener('input', syncDraft)")[0]
    assert "data-ws-polish-input" in sync
    assert "warnOnUnload: polishWords" in sync
    # The panel says so in plain words.
    assert "will ask before you leave" in writing


def test_cleaned_text_can_be_copied():
    writing = _read("js/features/create/writing_studio.js")
    assert "data-ws-purge-copy" in writing
    assert "Copy cleaned text" in writing
    purge = writing.split("[data-ws-purge-run]")[1].split(
        "// ---- 2. Rewrite")[0]
    # Shown only with a real cleaned result, copying exactly
    # the words on screen.
    assert "data-ws-purge-copy" in purge
    assert "cleaned_text" in purge


def test_data_downloads_refuse_second_click_while_running():
    data = _read("js/features/create/data_analysis.js")
    link = data.split("link.addEventListener('click'")[1].split(
        "const insertBtn")[0]
    assert "link.dataset.downloading" in link
    assert link.index("link.dataset.downloading") < link.index(
        "apiFetch(path)")
    assert "delete link.dataset.downloading" in link
    # Error/empty honesty from before stays.
    assert "blob.size === 0" in link
    assert "Nothing was downloaded" in link
