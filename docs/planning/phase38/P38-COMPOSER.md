# P38-COMPOSER — chat box fix + update + refine + customizable

Abhishek (2026-12-16 19:01 IST): "And the chat box also need fix
update refine and customizable". Base `b960da7f`, branch
`p38-composer`. Counts stay 729/4/0. No push, no packaging,
language held. Draft-never-lost law untouched.

## Defects found in audit and fixed (root causes)

1. **Cancelling a queued message threw the words away.** The queue
   row's Cancel discarded the text; clearing the queue for a
   new/temporary chat did the same. Now the row says **Put back**
   and returns the words to the message box (merged under any
   current draft, focused for editing), and leaving a chat merges
   queued words into that chat's remembered draft first.
2. **Double-send window while a send was starting.** During routing
   evaluation, the upload wait, or a confirm dialog, a second
   click/Enter bumped `sendAttempt` and silently cancelled the
   first send; a double-clicked suggestion card could send twice.
   One `sendStarting` guard now covers the starting window and
   releases the moment generation begins, so queueing follow-ups
   while a reply streams still works.
3. **Focus dropped to the page body on Send↔Stop swap.** Hiding the
   focused button lost focus; it now hands focus to the message
   box in both directions.
4. **Send-key hint lied.** The textarea title always claimed
   Ctrl+Enter (workspace chats had no hint at all), whatever the
   `composerSendKey` setting and screen width. The hint and the
   mobile keyboard's `enterkeyhint` now match the real behaviour
   live (Enter / Shift+Enter / Ctrl+Enter).
5. **Send looked ready when empty.** It was always accent-lit and
   clicking it did nothing silently. It is now quiet while the box
   is empty and nothing is attached, named "Send message — type
   something first", and a click puts the cursor in the box. It
   stays clickable (not `aria-disabled`, which automation and some
   assistive tech treat as unclickable — found by the probe), so
   the no-model plain explanation (Q1-CALM) still works.
6. **Custom placeholder erased on reload** (found by probe):
   `data-i18n-placeholder` let any later `applyI18n()` pass
   overwrite the user's words. The composer owns its placeholder
   now (custom words, else the translated default, reapplied on
   language change via settings-changed).
7. Small honesty/ergonomics: queued text was ellipsised unreadable
   (now wraps, Put back is a 32px/44px-coarse target); token
   counter painted as an empty pill (now "~0 tokens"); pinned
   composer buttons lacked `type="button"`; textareas gained
   `autocapitalize="sentences"` + `spellcheck`.

## Customizable (Settings → Chat & Composer, per user, persisted
server-side, per-setting Reset, live apply)

Defaults reproduce the Phase 23 compact composer exactly
(130.6px desktop measured, the 131px law).

- **Message box size** `composerSize`: Compact (default) /
  Comfortable / Roomy — starting height and growth cap.
- **Send message with** `composerSendKey` (existing): Automatic /
  Enter / Ctrl+Enter, now with a truthful hint.
- **Message box words** `composerPlaceholder`: your own placeholder
  (≤80 chars, so it cannot grow the box); empty = normal words.
- **Message box see-through** `composerTransparency`: Solid /
  Soft (default, today's 0.95) / Clearer (0.82 alpha, harmonized
  with the transparent tab bar). AA measured: ink ≥8.1:1 and
  secondary ≥6.7:1 at Clearer in both themes, even composited
  over opposite-tone artwork patches.
- **Message box tint** `composerTint`: None / Warm paper / Accent.
- **Message box spacing** `composerDensity`: Compact /
  Comfortable (default) / Roomy; 44px coarse-pointer floor holds
  at every choice.
- **Message box corners** `composerRadius`: Soft (default) /
  Round / Squarer.
- **Buttons shown/hidden**: Attach, Knowledge sources, Mode,
  Tools, Tune, Background, Temporary, Activity, size counter
  (`composerShow*`, default shown). `display:none` also removes
  keyboard stops. Send/Stop/model are never offered for hiding —
  they carry the truth of the next reply. Hiding Attach never
  removes attached files; paste/drop still work.

Mechanism: schema keys in `settings_schema.js` mirrored in
`backend/schema_migration.py` (drift-tested); `appearance.js`
already applies every key as `body[data-pref-composer-*]`, so CSS
does size/transparency/tint/density/radius/buttons live with no
new JS; placeholder + hint sync in `chat.js syncComposerPrefs()`.

## Evidence

- Chromium probe (isolated backend, mock provider, text-only):
  desktop 1280×900 default composer 130.6px, placeholder/title/
  enterkeyhint truthful, quiet-Send click focuses box, typing
  lights Send; roomy+clear+accent+round+hidden Tools/counter+
  custom words+Ctrl+Enter all applied live (202px), draft kept
  through every change; reset restored 130.6px and defaults;
  queued message Put back restored exact words + focus; real send
  cleared box and returned focus; comfortable size + custom
  placeholder persisted across reload (144.6px); mobile 390×844
  composer 208.6px, no horizontal overflow, Shift+Enter hint,
  Send 40px; **0 page errors** throughout.
- Tests: `tests/test_p38_composer.py` (9 pins) plus p23-compact,
  q1-calm, q2-access, settings API, export/import drift, draft
  recovery, frontend perf — 72 passed in the combined run
  (1 pin updated for the compacted CSS form, then 9/9).
- First-load: frontend gzip-9 delta +3,246 B (css +607, chat.js
  +1,662, schema +912, index +65) on the 448,751 B baseline =
  **451,997 B gz < 455,000**. style.css tripwire bound moved
  75,000 → 76,000 per its own recorded precedent.

## Leftovers / honest notes

- Mobile composer is still tall (208.6px at 390px) because every
  control wraps visibly (D-P4-A1-4: nothing hidden behind an
  invisible scroll). Hiding buttons in Settings is now the user's
  own lever; no control was hidden by default.
- Dictate/image buttons keep their existing capability gating;
  they were not added to the show/hide list (they already appear
  only when real).
- Real Windows laptop + phone keyboard retest remains Abhishek's;
  `enterkeyhint` behaviour is browser-dependent.
