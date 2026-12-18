# FIX11-CHATBOX — deep chat-box + UI perfection

Branch `fix11-chatbox` from `67f9199a` (FIX11 seam, phases STOPPED,
no new features, no push/ZIP). Owner 2026-12-18 21:04 IST: speed
fast now, UI/UX/design and especially the chat box too bad, much
more perfection, think deep. Mobile is okay for him — protected;
desktop chat box is the focus. Counts unchanged **729/4/0**.
RESUME/CODEX heads are the coordinator's — not edited here.

## Benchmark (honest)

ChatGPT / Claude / Muse composers share: one calm surface (no
inner box), ~15–16px message text, quiet icon/pill row, model
picker calm at one end, Send alone in the bottom-right corner,
menus anchored on-screen. They differ in radius (~20–28px) and
whether the model picker sits inside (Claude) or above (ChatGPT).
Sangam carries more in the row (model, attach, sources, mic,
More, Format, token estimate) — that power stays, in the same
calm grammar. Sangam does **not** match their single-row height:
two rows (text + controls) is the price of visible model/sources,
~90px desktop vs ChatGPT's ~56px single row. That is a deliberate
trade, not claimed away.

## Measured before (real backend + Chromium, internal shots only)

Probe: `tests/e2e/probe_fix11_chatbox.py` (1280/390/360/320,
empty/typed/multiline/More/model, light/dark/oled).

- Desktop 820×88, radius 26, pad 6/10/4 — with a **second bordered
  box inside**: the global textarea `:focus-visible` outline
  outranked the composer rule (specificity), so the focused box
  read as box-in-a-box in every theme.
- Message text **13.1px** (14 × 0.933 font scale), controls 32px,
  Send 34px stranded **mid-row** (right edge x777 of composer
  1190) with "Sends to …", tokens and Format to its right.
- Attach was a file-arrow icon, More was ellipsis+word+chevron,
  model button carried two dots (provider + status).
- Phone model menu **clipped off-screen**: x=−84 at 390/360,
  x=−60 at 320 (centred on the button). More menu flush to the
  right edge at 320 (right=320). 320px Send wrapped alone onto
  row two (composer 150px). OLED composer kept ink-brown ground.
- Placeholder contrast already AA: 7.19 light / 6.18 dark /
  8.13 oled. CLS 0–0.001, overflow 0. Speed untouched (CSS/DOM
  order only, no new requests or JS work per keystroke).

## Fix

- One surface: composer ring is the focus indicator (forced-colors
  outline kept), textarea outline/border removed with a winning
  selector; radius 20, even 8/12 padding, soft shadow, hover lift.
- Text 14px at default setting (`--text-base` × scale), 1.55
  line-height, multiline cap 140→200px desktop (phone unchanged).
- DOM order = visual = tab order: model, attach (+ icon), sources,
  mic/image, More (word+chevron), Format (inserted before meta,
  never appended after Send), quiet meta, **Send last in the
  corner**. Desktop controls 36px quiet pills/circles, one status
  dot, unified focus ring.
- Menus on-screen: model menu left-anchored desktop, anchored to
  the composer row on phones; More width capped with edge margin
  and flips only when truly clipped (<4px).
- Phone protected: same rows/heights/targets (44px), Send back on
  row one's right end; only 320px changes — model pill yields
  (96px) so Send stays on row one. OLED composer token follows
  the black ground (probe theme-flip keeps inline tokens, so the
  OLED background change is CSS-verified, not screenshot-proven).

## Measured after

| Width | Composer | Send | Model menu | More menu |
|---|---|---|---|---|
| 1280 | 820×90 r20 | 36px, right=1177 (corner) | x383 w380 | x777 w400 right=1177 |
| 390 | 374×134 (unchanged) | 44px right=371 row 1 | x19 w352 | x13 w358 right=371 |
| 360 | 344×134 (unchanged) | 44px right=341 row 1 | x19 w322 | x13 w328 right=341 |
| 320 | 304×**134** (was 150) | 44px right=299 row 1 | x19 w282 | x13 w288 right=301 |

Text 14px desktop / 16px phone, controls 36px desktop / 44px
phone, CLS 0–0.001, overflow 0, no page errors. First-load
448,661 B gz (merged 447,259; budget 455,000).

## Verification

- Probe before/after (above); screenshots internal only, never
  sent to the owner.
- `tests/test_fix11_chatbox.py` (9 pins) + fix11-ui, fix3-wb
  composer, p38 composer, p39 chatfix (one slice updated for the
  new DOM order, intent kept), p46 chat experience, fix3 screens,
  fix7 uiux, fix4/fix5 chat-voice, p23 compact:
  **165 passed** isolated
  (`/dev/shm/sangam-fix11chatbox`). `test_design_tokens` ×3 fail
  identically on the clean base (recorded in FIX11-UI; FIX10
  code-theme blocks, not this batch's lines).
- JS syntax checked (`node --check`) on both edited files.

## Remaining / honest leftovers

- Two-row composer stays taller than ChatGPT's single row (see
  benchmark trade). Meta line ("Sends to … ~N tokens") stays
  visible by design — it carries project/memory/charge warnings;
  it is quieter and right-aligned now, not removed.
- Desktop controls are 36px (mouse), below the 44px touch floor;
  coarse pointers keep 44px. Owner's density call, carried.
- Mic/image buttons were hidden in the probe (no STT/image engine
  configured); their geometry follows the same 36/44px rules but
  was not screenshot-verified live.
- Workspace (split-chat) composer shares the surface/text/icon
  rules; its inline attach+Send row was not separately probed.
- Owner laptop retest still pending; nothing here is claimed
  fixed on his devices until he retests after a push he instructs.
