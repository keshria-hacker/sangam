# FIX38-A — chat/composer: format toggles, message-More outside press

Base `5ea7ef65`, branch `fix38-a`, worktree
`~/workspace/sangam-fix38-a`. Phases stopped, no new features,
no push/ZIP. Reference: Claude/ChatGPT composer manners (format
buttons toggle, never destroy neighbouring formatting; popovers
dismiss on outside press) + `DESIGN.md`.

Probes: `tests/e2e/probe_fix38_chat.py` + `38b` + `38c` before,
`probe_fix38d_chat.py` + `38e` after — real backend + Chromium,
internal screenshots only (`/dev/shm/fix38a`), no page errors,
overflow 0. Owner guards: desktop composer **788x100 before and
after**, phone 390 composer **374x134 before and after**. Clean
as measured (no change): whitespace-only Enter/Send click,
Shift+Enter newline / Ctrl+Enter send, double-Enter single
send, auto-grow cap (textarea 200px, composer 264px at 20
lines) + shrink back to 100px, copy message + clipboard
content, edit Escape cancel / Ctrl+Enter + Enter save focus,
draft preserved across new-chat and back, slash/@ mouse select,
model-menu type-ahead, Alt+E edit-last, regenerate focus +
version pager walk/focus, suggestion card keeps typed draft,
follow-up chip send, palette Escape focus return, copy-last
shortcut keeps draft, markdown code/table/link rendering
(`_blank` + `noopener noreferrer`), phone send + message
actions. Ctrl+K opening a new chat is the rebindable shortcut
by design, not a defect.

## Defect groups fixed (3, measured before -> after)

1. **Ctrl+I on bold text stripped the bold.** Italic's single
   `*` is a prefix of bold's `**`, so the wrap toggle read
   `**bold me**` as italic-wrapped: whole-selection and
   inner-word Ctrl+I both produced `*bold me*` — bold gone, no
   italic added. Star-run parity now decides (odd run carries
   italic and toggles off, even run is bold only and gains
   italic): `**bold me**` -> `***bold me***` -> back to
   `**bold me**`; `*ital*` -> `ital`; `***both***` -> `**both**`
   -> `***both***`, all measured live both directions.
2. **Link format never toggled off; a second press broke the
   link.** Whole-selection gave `[[click here](url)](url)`;
   with the `url` span Link itself selects, it gave
   `[click here]([url](url))`. Link now unwraps when the
   selection is the whole link, its label, its url, or a caret
   inside it, returning the plain label selected; first-press
   and selected-URL-becomes-target behaviour unchanged.
3. **Message More menu ignored presses on its own message.**
   Outside-press close meant outside the whole message node, so
   clicking the same message's text left the menu hanging open
   over the conversation. The boundary is now menu + trigger:
   same-message press closes, trigger still toggles, pressing
   another action (Copy) closes and runs, Escape unchanged.

## Tests

- `tests/test_fix38_chatui.py` (3 pins). Neighbouring
  chat/composer suites isolated (`/dev/shm/fix38a`):
  **78 passed** (fix26–38 chat/chatui), exit 0.
- Probe after-runs: every state above verified live at
  1440x900 and 390x844, composer 788x100 / 374x134,
  overflow 0, no page errors. Changed-file gzip delta
  ~+855 B. Honest note: a real mouse click on the message
  body crashed the Chromium target twice in this VM, so the
  same-message press was re-verified with a dispatched
  pointerdown plus a real click on the neighbouring Copy
  action (same handler path); not claimed as a real-click pass
  for that one press.

## Honest remaining

- ArrowUp in an empty composer does not edit the last message
  (Alt+E does); left as-is — parity feature, not a defect fix.
- Sidebar search Escape keeps focus in the search box;
  sidebar lane, not touched here.
- Composer still two-row, cold local first reply unchanged.
- Owner's laptop/phone retest is the real proof; not claimed
  perfect.
