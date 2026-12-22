/**
 * Built-in palette contributions (SG-0175, D-EXT-6).
 *
 * Commands contributed to the palette through the extension point
 * (`features/palette/contributions.js`) rather than hard-coded in
 * `features/palette/palette.js`. Imported for its side effect by
 * `app.js` so the commands exist from startup, before the palette is
 * ever opened. Adding a command means adding a `registerPaletteCommand`
 * call here — never editing `palette.js`.
 *
 * D-REF-21 (REF-15): the "Open Extensions" command that used to live
 * here is gone — REF-10 (D-REF-16-H) generates "Open <title>" actions
 * for every feature tab from the registry, including Extensions, so
 * the builtin was a second palette entry for the same destination
 * (the id-based dedup in palette.js never fired: `open-extensions`
 * vs `open-feature-library.extensions`). One entry per destination.
 */
