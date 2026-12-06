/**
 * Built-in palette contributions (SG-0175, D-EXT-6).
 *
 * Commands contributed to the palette through the extension point
 * (`features/palette/contributions.js`) rather than hard-coded in
 * `features/palette/palette.js`. Imported for its side effect by
 * `app.js` so the commands exist from startup, before the palette is
 * ever opened. Adding a command means adding a `registerPaletteCommand`
 * call here — never editing `palette.js`.
 */
import { registerPaletteCommand } from './contributions.js';
import { showToolSub } from '../tabs/tabs.js';

registerPaletteCommand({
  id: 'open-extensions',
  label: 'Open Extensions',
  hint: 'Library',
  run: () => showToolSub('library', 'data-libtab', 'extensions'),
});
