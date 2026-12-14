# P15-CREATIVE — local creative finishing (2026-12-13)

Branch `p15-creative`, base `d799a663` (Phase 14 COMPLETE). Counts
729/4/0 unchanged; no new route, tool, table or Alembic revision;
language held; flagged decisions (voice cloning / FaceSwap /
own-app analytics / OS tweaking) untouched; local only, no push,
no packaging, no white-box/black-box.

## Audit verdicts

- **Design/poster** — already daily-driver: undo/redo (60 steps),
  templates, place left/centre/right/top/middle/bottom, duplicate +
  delete layer, snap guides, arrow nudge, `[`/`]` reorder, save as
  versioned `poster` artifact, SVG/PNG/JPG export. Gap: duplicate
  had no keyboard twin. Closed (Ctrl+D).
- **Photo** — local ops were rotate/flip/grayscale/centre-crop/
  resize only; no everyday adjustments, no format conversion/
  compression, EXIF orientation ignored (phone photos edited
  sideways), transparency flattened to black, resize unbounded
  (memory bomb on a weak laptop). All closed locally (below).
- **Video** — generation is provider-key bound and honestly
  unavailable unconfigured (not faked). The closable gap: the
  subtitles panel promised "exports SRT, VTT and ASS" but only
  displayed text and hid ASS entirely. Closed with downloads.
- **Voice studio (no cloning)** — TTS audio could be played but not
  downloaded, despite copy promising "downloadable audio";
  transcript was read-only with no copy/download. Closed.
- **Human coding/IDE** — dirty/truncated guards, Ctrl+S/Enter, Tab
  indent already present (P12). Gap: saving silently overwrote a
  file changed since opening (another tab, agent, external editor).
  Closed with a sha256 stale-save guard.
- **Diagrams** — save-as-new/copy/open (P14), SVG/PNG export, lint,
  brands, import all present; no closable gap found this batch.

## Fixes

1. **Photo local finishing** (`backend/image_ops.py`, same
   `POST /image/edit` route): instruction vocabulary gains
   brighter/darker, more/less contrast, vivid/more/less colour,
   sharpen/softer, blur [a little|radius], brightness/contrast/
   colour/sharpness ±N% (bounded -90..+200, out-of-range 422),
   crop to square / W:H aspect, convert to jpg/png/webp
   [quality N]. JPG flattens clear areas on white (stated in the
   method string); PNG/WebP keep transparency. EXIF orientation
   applied before every local op; alpha flattened on white, not
   black. Source and resize bounded at 40 megapixels with a plain
   message. Saved derived file extension now follows the mime type
   (webp was saved as `.jpg`). Plain buttons: Brighter, More
   contrast, Vivid colour, Sharpen, Blur a little, Square crop,
   Smaller JPG.
2. **Voice studio**: Download audio link appears with the spoken
   audio, extension from the returned content type; transcript is
   editable, with Copy transcript and Download transcript (.txt).
3. **Subtitles**: Download .srt / .vtt / .ass buttons (disabled
   until built); ASS now shown too.
4. **Poster**: Ctrl+D duplicates the selected layer (offset copy,
   selected, undo removes it); hint line updated.
5. **Human coding**: `file_preview`/`write_workspace_file` carry
   `sha256`; the editor sends `expected_sha256` for the opened
   path, and a changed-on-disk file refuses the save with plain
   recovery copy ("changed since you opened it… copy it, re-open…")
   leaving both versions intact. No expectation (new file, older
   caller, >2 MB preview) keeps prior behaviour. Route payload
   gains optional `expected_sha256` (max 64 chars).

Licence/credit: no external code copied; Pillow ImageEnhance/
ImageFilter/ImageOps (HPND, already a dependency) used as documented.

## Evidence

- Failing-first: `tests/test_p15_creative.py` 7 tests, 7 failed
  pre-fix, 7 passed post-fix (isolated runner, scratch
  `/tmp/p15-creative`).
- Neighbours: vision + p9-exist + p8-media1 = 45 passed;
  p12-poster + batch7 diagrams/images + batch11 media/design =
  49 passed.
- Frontend modules 155/155 parse + link
  (`node --experimental-vm-modules scripts/check_frontend_modules.mjs`).
- Ruff: new tests clean; touched backend files 18 findings vs 20
  at base (no new findings; import-sort backlog item fixed).

## Honest leftovers

- No agent tool for local photo edits (62-tool shape pinned);
  vocabulary is route/UI-drivable, a tool is a coordinator shape
  decision.
- Adjustments are one-op-per-instruction; chained edits re-run on
  the derived image from the gallery.
- Video trim/concat and voice-engine quality remain
  provider/device-bound; nothing faked.
- Stale-save guard covers the human editor path; agent/other
  writers without an expectation still overwrite as before.
