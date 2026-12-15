# P29-LINK-DEVICE — "I can't see any QR code" (Phase 29)

Branch `p29-link`, base `7fc43bcd`. Counts unchanged: 729 / 4 / 0.
Language held, flagged untouched, no push/packaging/white-box/black-box.
Real defect #2 (Abhishek laptop, 2026-12-15 21:47 IST): **"I can't see
any QR code in phone link device setting."** His copy Phase 23 or 27
unconfirmed; server running https :8001. Pairing is **not** claimed
working — that still needs his real-phone retest.

## Why he saw no QR (reproduced in code)

P23-LINK made dead QRs impossible, but left no QR-shaped place on the
screen in most states:

1. **QR hidden by design, buried in text.** The pair form rendered
   only when LAN mode was on AND the bind was reachable, far below
   the toggles, LAN address list and two banners. In every other
   state there was a banner/hint and *no QR area at all* — to a
   beginner that reads as "the QR is missing/broken", not "do this
   step". Even when pairing was ready, no QR existed until he found
   and clicked "Pair a new device" under a name input.
2. **Stale gating bug.** Reachability was captured once at render
   (`lanReachable` closure). Turning LAN mode on in-page — the exact
   step the hint told him to do — never un-hid the form; the hint
   then said "Pairing is paused until the step above is done" even
   when the server was already listening on Wi-Fi. Same for the
   TLS-requirement toggle.
3. **Dead ends without a button.** Loopback/no-address/TLS banners
   said "above/below" and offered no action in place: no enable-LAN
   button, no check-again after restart/Wi-Fi fix, no in-place way
   to drop the TLS requirement. A failed pairing start was a toast
   only, leaving a blank card.
4. **Virtual-adapter-only machines still got a dead QR.** Ranking put
   VirtualBox/WSL/VPN addresses last, but if they were the *only*
   addresses the QR encoded one a Wi-Fi phone cannot reach.
5. **Expired/linked QR stayed up.** After 5 minutes the countdown
   text changed but the scannable-looking dead QR remained, with no
   fresh-QR button; after a successful claim the stale QR also
   remained instead of a "Phone linked" state.

## Fixes

- **"Link your phone" card first, in every state** (devices.js):
  the card sits at the top of the Devices section, above addresses/
  certificate/threat-model detail. When pairing can work, the QR
  lives there; when it cannot, the card says why in plain words and
  carries the one next step as a button right there.
- **QR auto-shows when provably reachable** (known Wi-Fi bind,
  loaded on the laptop): opening Devices shows the QR + 6-digit
  code + exact URL + same-Wi-Fi/firewall checklist immediately.
  Unknown bind keeps one explicit "Pair a new device" click (never
  guessed reachable); a paired phone opening Settings does not mint
  codes. Reopening within the code's 5 minutes re-shows the same QR
  from memory instead of minting a new pairing (starts are
  rate-limited 10/15 min); a manual click always makes a fresh code.
- **Enable LAN from the card, end to end:** "Turn on phone linking"
  writes the real setting, syncs the schema toggle above, polls
  `/devices/lan` until the server itself confirms, then re-renders
  into the true next state (QR, or the one-restart card). The TLS
  card likewise offers "Turn off encrypted-LAN requirement" in
  place (same confirm-then-rerender) and "Generate a certificate
  instead" (scrolls to the certificate block). Loopback / no-Wi-Fi /
  virtual-only cards carry numbered/plain steps + "Check again",
  which re-reads server state and re-renders on change or says
  honestly "still the same".
- **No stale gating:** LAN settings changes re-read `/devices/lan`
  and re-render the section (typed device name and a still-valid QR
  survive). `syncPairAvailability` and its render-time snapshot are
  gone.
- **Virtual-only is a named problem** (`lan_pairing.
  only_virtual_lan_addresses` / `lan_only_virtual`, pure +
  simulated-Windows pinned): every usable address on a known
  virtual/VPN adapter → state `virtual_only`, `reachable: false`,
  pairing start 409 in plain words. Unknown adapter names are never
  guessed virtual; no usable address stays `no_lan_address`.
- **Live QR states:** phone presented → "Phone found — approve
  below"; approved → signing-in note; claimed → QR comes down,
  "Phone linked." + "Link another phone"; denied/expired → QR comes
  down + "Show a new QR". Start failures render in-card with retry
  wording, not toast-only. Already-linked count is noted above the
  form. Exact URL under the QR and the calm checklist stay (P23).

Token behaviour unchanged: 128-bit fragment secret, hash-only
storage, 5-minute single-use code, host approval bound to the
requesting device, failure-only rate limits, HttpOnly cookie.

## State matrix (what the user sees now)

| State | Card | Next step |
| --- | --- | --- |
| LAN off | "Phone linking is off" + why | **Turn on phone linking** (in-card, confirmed by server) |
| LAN on, loopback bind (restart pending) | "One restart needed — then your QR appears here", 3 steps, firewall Private note | Restart usual way → QR; **Check again** |
| No Wi-Fi address | Plain words, same-Wi-Fi note | Connect Wi-Fi → **Check again** |
| Virtual-adapter only | Named, "no QR shown — it would not open" | Connect Wi-Fi → **Check again** |
| TLS required, not serving | Plain words | **Turn off requirement** (→ QR) or **Generate certificate** |
| Reachable (Wi-Fi bind) | QR auto-shown + code + exact URL + checklist | Scan, approve below |
| Unknown bind | Form + "tap Pair, QR appears here" | One click → QR |
| QR expired / denied | QR down, plain words | **Show a new QR** |
| Phone requested/approved | Live note in card | Approve below |
| Already paired / just linked | "Phone linked." + paired list; count noted | **Link another phone** |
| Start failure (409/429/…) | In-card error | Tap Pair to retry |

## Evidence

- New `tests/test_p29_link_device.py`: **9 passed** (failing-first:
  9 failed on base). Virtual-only detection on simulated Windows
  lists; route 409 + `virtual_only` state; enable-LAN end to end
  (off → 403 → settings PUT → reachable → QR URL) and loopback
  naming; frontend pins (card first, every state's button, auto-QR
  only when reachable, no stale gating, expired/linked states).
- Neighbours: P23 link + P7-2b mobile QR + Batch 6 LAN + P7-2
  account security + settings API — **71 passed** total with the new
  file (isolated runner, scratch `/dev/shm/s29link`).
- Browser probe (internal only, no screenshots sent): real uvicorn
  servers with scratch DBs, real module/API, **20/20 checks** —
  off → in-card enable → loopback restart card → honest recheck;
  reachable → QR auto-shown (8,624 dark modules) + code + exact URL,
  mobile 390px no overflow; phone secret → approve in UI → claim →
  "Phone linked" → link-another fresh QR; shortened-expiry QR comes
  down with fresh-QR button; TLS-required card → turn off in-card →
  QR; no-LAN/virtual/unknown states (frontend via `/devices/lan`
  interception; adapter reality pinned by backend tests); 0 page
  errors.
- Modules **155/155** parse+link; design-slop **0 FAIL / 1 WARN**
  (deliberate); ruff: new test file clean, touched backend +1
  TID252 relative-import entry matching the file's existing
  convention (57 → 58).

## Honest leftovers

- **Real-phone pairing still unproven.** No Windows machine or real
  phone here; his laptop retest (after this lands + one restart if
  LAN was just enabled) is the confirmation. Firewall prompt,
  guest-Wi-Fi isolation and phone certificate-warning flow remain
  live legs.
- Virtual-only blocking also blocks the niche "phone on the same
  VPN/Tailscale" route — deliberate: the card explains and the
  Wi-Fi route is the supported one; no force-QR escape hatch.
- Auto-QR mints a pairing when Devices is opened in the reachable
  state (approval still required; code shown only on the laptop).
  Reopen-reuse keeps this to at most one live code per 5 minutes
  per page session.
- Coordinator consolidates RESUME/CODEX_PROGRESS/traceability.
