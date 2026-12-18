# FIX8-UIUX — screens / UI / UX / visual / usability / accessibility

Branch `fix8-ui` from `2b3c8559` (FIX7 final, phases STOPPED,
Abhishek: fix UI/UX/design/visual/usability/accessibility —
everything; college submission must look perfect; no push).
No new features/tools/settings, counts unchanged **729/4/0**, no push.
RESUME/CODEX heads are the coordinator's — not edited here.

## Method (real backend + Chromium, text-only, no screenshots)

New angles vs fix2–7 (which covered contrast both themes, overflow
360–1280, targets, landmarks, Tab walk, palette trap, reduced
motion, text-spacing): **320px** (split-screen/smallest Android) all
36 screens touch; **CLS measured per screen open** (PerformanceObserver,
320 + 1280); tiny text; truncated text with no way to read the rest;
duplicate accessible names; hover-only (opacity≈0) controls;
scrollable regions a keyboard cannot scroll; input semantics
(type/inputmode/autocapitalise/spellcheck/enterkeyhint); colour-only
status dots; switch/slider/progress/tab semantics; prose-link
underlines; **filled** state (14 long-title chats); menu keyboard
journeys (Filters/profile/new-tab: open, arrow, Escape, focus
return); confirm dialog; **error + slow API states** (500 / abort /
4s delay on Agents, Files, Skills, Email, Documents); forced-colors
emulation; text-only 200% zoom; document title per tab.
Probe: `tests/e2e/probe_fix8_uiux.py`.

Clean before and after: **zero overflow and zero sub-44px targets on
all 36 screens at 320px touch**; CLS worst **0.026 at 320 /
0.031 at 1280** (Diagrams both; boot 0.0004; most screens 0);
no tiny text (<11px) anywhere; no colour-only dots; no broken
switch/slider/progress/tab semantics; prose links underlined;
text-200% zero overflow/clipping on the subset; forced-colors every
sampled button keeps a border/outline (54 home + 60 settings, 0
bare); profile and new-tab dialogs trap focus, arrow-move, and
Escape returns focus to the opener; filled sidebar rows 44px with
full-title tooltips and visible touch actions; Agents/Files/Skills
error states are plain words + Try again under both 500 and abort,
and Documents' landing is static templates (no fake-empty list).
False positives chased out: switch checkbox inputs (opacity 0 by
design, visible switch beside), sr-only duplicate titles, tab-list
and poster-stage scrollers (roving tabs / focusable canvas inside),
generated-password readonly field (meant to be read and copied).

## Defects found and fixed (11 groups)

1. **Skip link pointed at a hidden pane (P2, a11y, every tool
   screen).** It always targeted `#messages`; on Settings/Work/etc.
   the conversation is hidden, so Enter dropped focus to `<body>`.
   It now skips to whichever pane is showing ("Skip to main
   content" → tool title on tool screens, "Skip to conversation"
   on chat, i18n key restored on chat). `#messages` is
   programmatically focusable.
2. **Email drafts stranded on "Loading drafts…" forever (P2).**
   `loadAccounts()` had no catch, so one failed accounts request
   aborted the whole refresh — folders/messages never loaded and
   Drafts (which work without an account) never arrived, under both
   500 and abort. Accounts failure now says so plainly and the rest
   loads; drafts load alongside the account requests instead of
   after three in a row. Verified: drafts error + Try again shown.
3. **Confirm dialog message not announced (P3, SR).** The
   alertdialog had `aria-labelledby` (title) but no
   `aria-describedby`, so "permanently removed" was not part of the
   announcement. Message now describedby; focus still starts on
   Cancel, Tab traps, Escape returns focus (all measured).
4. **Calendar colour picker 6px wide on desktop (P3).** The FIX2
   squeeze fix applied only under 760px; at 1280 the well measured
   **6×44**. Now min 44×44 at every width (measured 44×44).
5. **Phones mangled exact-value fields (P3, usability).** Code,
   test command, file name/path, scope target, service/subscribe/
   provider URLs, model id, web-page address shipped with
   autocapitalise + autocorrect + spellcheck on ("hello.py" →
   "Hello.py"). One shared surface pass opts exact-value fields out
   (`autocapitalize="none"` — "off" is not a valid value and
   reflects as empty, caught by re-sweep), prose fields untouched.
   Wi-Fi password was a plain text field — now a password field;
   service URL is `type=url`.
6. **Search fields without search semantics (P3).** Tool catalog,
   command palette, memories and model search were plain text (no
   clear button / search return key). Now `type=search` +
   `enterkeyhint=search`; the surface pass adds the return key to
   every search field.
7. **Identical row-action names (P3, SR/voice).** "More actions"
   ×14 (chat rows), "Show details" ×4, "Copy definition" ×3 and
   repeated "Starter graph (JSON)" summaries were indistinguishable
   in a button list. Each now names its row (visible words first,
   so voice control still works). Disabled Filters button put its
   reason only in `title`, unreachable when disabled — the reason
   is now in its accessible name.
8. **Clamped card text with no way to read the rest (P3).** Card
   descriptions clamp to 3 lines; many had no title and the card
   action does something else (agents templates, skills, reference,
   tools, presets, engineering goals…). Templates now carry the
   full text in `title`, plus a shared pass titles any card text
   that is actually cut off; poster layer rows likewise. Re-sweep:
   zero truncated-without-title on the affected screens.
9. **Main scrollers not keyboard-scrollable (P3, a11y).** Tool
   body, chat scroll, chat history and diagram preview could not
   be focused to scroll reading content. They are now focusable
   regions with names and an inset focus ring, matching the
   existing analytics/code-preview pattern.
10. **9px badge text (P3).** Inventory badges used `--text-micro`
    (9px) for words; now 11px label size. 9px remains only for
    decorative icon glyphs (9 uses, pinned).
11. **Plain words / consistency (P3).** Email account failure
    toast: "Your mail account could not be loaded … Drafts below
    still work." Skip link: "Skip to main content".

## Verification

- `tests/e2e/probe_fix8_uiux.py`: baseline sweeps found the defects
  above; final full run **7/7 checks PASS** (CLS 320/1280, skip
  link, colour target, confirm describedby, email 500 + abort
  drafts), then a targeted re-sweep of the 11 affected screens:
  zero input-semantics, duplicate-name, hover-only, tiny,
  overflow or clipped flags (remaining scroll flags are the two
  documented false positives above).
- `tests/test_fix8_uiux.py` (10 static pins) + fix7 uiux/screens +
  surface/tabbar/email/sidebar/slop: **71 passed** (isolated,
  `/dev/shm/f8ui`). Design-slop gate 0 FAIL / 1 WARN (pre-existing).
  JS syntax checked on every edited file.
- Full tabs 406 + smoke 155 not re-run in this batch — coordinator
  seam should re-run them.

## Remaining / honest leftovers

- Desktop (mouse) density unchanged: New chat 260×38 and other
  32–40px controls remain above WCAG AA's 24px floor, below the
  44px touch floor; coarse pointers get 44px (measured 0 small at
  320 touch). Raising desktop density is the owner's design call.
- Chat rows are still `role=button` containing a menu button
  (nested interactive). The keyboard model is deliberate
  (arrows + ArrowRight to the menu) and now every action is named,
  but restructuring the row is a bigger change than a fix hunk —
  named here for the coordinator.
- Settings list/category scrollers contain focusable rows and were
  left as-is; grouped section strips still scroll horizontally on
  phones with no visible cue (carried from FIX7, design call).
- Syntax-highlight comment colours ~4.1–4.4:1 on code ground
  (carried from FIX7, recognised palette, developer depth).
- Owner laptop/phone retest still pending for everything; nothing
  here is claimed fixed on his devices until he retests after a
  push he instructs.
