# P11-ART — New God chalk images in the Devotional set

Branch `p11/art`, base `b4aeebdd`. Counts unchanged: 729 / 4 / 0.
No push. Coordinator consolidates RESUME/CODEX/ARCHITECTURE/CHANGELOG.

## What landed

Five God chalk images added to the Devotional secondary theme set via
the existing Phase 9 responsive artwork pipeline
(`scripts/prepare_artwork.py` → generated `shared/artwork.js` manifest
→ lazy Settings picker + background applier):

| id | label | source (`~/workspace/sangam-welcome/`) |
|---|---|---|
| `god-shiv` | Shiv ji | `god-shiv-chalk.webp` |
| `god-ganesh` | Ganesh ji | `god-ganesh-chalk.webp` |
| `god-durga` | Maa Durga | `god-durga-chalk.webp` |
| `god-lakshmi` | Maa Lakshmi | `god-lakshmi-chalk.webp` |
| `god-vishnu` | Vishnu Bhagawan | `god-vishnu-chalk.webp` |

**Vishnu was NOT already integrated** (made in Phase 9, source +
mobile variant existed, but no manifest entry, no variants, no setting
option) — added here too, as the task allowed.

- Variants: each source is 1376×1824 portrait, so the pipeline emits
  320 / 768 / 1280 px WebP (1920 skipped, same rule as Maa Kali):
  15 new files, artwork total 49 → 64 variants. Sizes: 320px 17–25 KB,
  768px 80–106 KB, 1280px 157–199 KB. Re-running the pipeline left
  all 49 existing variant files byte-identical (deterministic).
- Focal point `[50, 40]` for all five (same as the other portrait
  devotional images), so cover crops keep the subject.
- Empty chalk scenes stay the default theme
  (`DEFAULT_BACKGROUND = 'scene-lotus-dawn'`, backend + frontend
  `chatBackground` default unchanged); Devotional stays the second
  picker group, chosen only if wanted.
- Lazy loading preserved: picker/poster thumbnails are 320px
  `loading="lazy"`; the full background variant is fetched only when
  chosen, after sign-in (`appearance.js` `backgroundVariant`). No
  devotional artwork is referenced in `index.html`, so first-load
  weight is unchanged (0 new bytes in the first-load path).
- Alt text: picker and poster thumbnails now carry
  `alt="<label> — hand-drawn chalk artwork"` (was `alt=""` for all
  artwork; applies to scenes too, same template).
- Settings search terms extended: vishnu, shiv, ganesh, durga, lakshmi.

## Files

- `scripts/prepare_artwork.py` — 5 ARTWORK entries; docstring now
  lists the mirror lists a future image must update.
- `mainfiles/frontend/js/shared/artwork.js` — regenerated manifest.
- `mainfiles/frontend/assets/welcome/god-{vishnu,shiv,ganesh,durga,lakshmi}-{320,768,1280}.webp` — 15 new variants.
- `mainfiles/frontend/js/shared/settings_schema.js` — `chatBackground` options +5.
- `mainfiles/backend/schema_migration.py` — `chatBackground` options +5 (mirror).
- `mainfiles/backend/poster_design.py` — `ARTWORK_IDS` +5 (poster canvas can use them; its grid is manifest-driven).
- `mainfiles/frontend/js/features/settings/artwork_section.js`,
  `mainfiles/frontend/js/features/design/poster-canvas.js` — alt text.
- `mainfiles/frontend/js/features/settings/settings_page.js` — search terms.
- `tests/test_p11_artwork.py` — new pins (4 tests): manifest
  entries/labels/group/order/default, variant files/dimensions/aspect/
  size caps + exact 64-file manifest↔disk match, four-list sync
  (prepare script, manifest, FE+BE `chatBackground`, poster
  `ARTWORK_IDS == manifest ids`), lazy/alt/first-load/search terms.
  WebP dimensions are parsed from the header because `conftest.py`
  mocks PIL.
- `tests/test_p9_welcome.py` — devotional id tuple extended with the 5.

No CSS change needed: the background rule already matches
`data-pref-chat-background^="god-"`, and the applier is manifest-driven.

## Evidence

- `run_isolated_tests.py --cached-embeddings --scratch-dir /dev/shm/p11-art
  -- tests/test_p11_artwork.py tests/test_p9_welcome.py
  tests/test_p10_poster_design.py` → **25 passed** (4 new + 7 welcome
  + 14 poster), exit 0. (First run failed only because the isolated
  runner copies tracked/staged files and the new WebPs were still
  untracked; staging them fixed it — worth remembering for new assets.)
- Same runner, `tests/test_settings_api.py
  tests/test_extensibility_settings.py` → **116 passed**, exit 0.
- `node --experimental-vm-modules scripts/check_frontend_modules.mjs`
  → **ALL 155 MODULES PARSE + LINK**.
- Targeted tests only (RAM tight); no full-suite run.

## Honest leftovers

- No browser/Chromium visual probe in this batch: picker rendering is
  data-driven from the manifest and pinned statically, but nobody has
  eyeballed the five thumbnails/backgrounds in the real UI yet.
  Coordinator milestone sweep should cover Settings → Background
  artwork once.
- The `-mobile` source variants in `~/workspace/sangam-welcome/` are
  not used by the pipeline (it derives the 768px mobile variant from
  the full source, exactly as Phase 9 did for every other image).
- Focal `[50, 40]` follows the existing portrait devotional images;
  if a subject sits higher/lower in a specific painting, adjust that
  one entry in `prepare_artwork.py` and re-run.
