# P39-MOBILE — phone layout + latency (Phase 39, high priority)

Branch `p39-mobile` from `2c18b3ed`. Counts unchanged **729/4/0**.
Composer / model-picker / background-theme files were not edited
(chatfix owns them); needed changes there are noted at the end.

## Real-phone evidence (recorded, not claimed beyond it)

**2026-12-16 23:09 IST: QR phone pairing WORKS on Abhishek's real
phone — first success.** Mobile quality was still bad and latency
too high, so mobile is **not** claimed perfect; this batch fixes
what was reproduced here, and his retest decides.

## Method

Chromium mobile emulation (Playwright, touch, DPR 2–3) at
360/390/430px against the backend same-origin path (the phone/LAN
entry point), empty account, every destination tab (Overview,
Work, Create, Knowledge, Library, Settings) plus Documents, Email,
Calendar, Automations, Artifacts, Image, Files, Models, chat,
sidebar drawer. Per surface: horizontal overflow, tap targets
<44px, input font-size, tiny text; screenshots eyeballed.
Latency: request count + wire bytes (Content-Length / CDP encoded),
warm reload, idle polling count, Slow-4G throttle
(1.6 Mbps, 150 ms RTT).

## Audit table (390px unless noted; docSW = document scrollWidth)

| Surface | Overflow | Small targets | Inputs <16px | Verdict |
|---|---|---|---|---|
| Welcome/auth | none (docSW=390) | chrome 40px | 13–14px | artwork triple-fetch (below) |
| Chat | none | 17 (all 40px chrome/composer) | search 13px | composer huge — chatfix |
| Sidebar drawer | none | 40px close/filter | 13px | ok; duplicate brand under topbar |
| Overview | none | ≥15 | 12–14px | notes Export/Import crowd empty text |
| Work / Email / Calendar / Automations / Artifacts | none | ≥19 | 12px | section tabs cut mid-word, no cue |
| Create / Documents / Image | none | ≥15 | 12–14px | documents extra left indent |
| Knowledge / Files | none | ≥18 | 12–13px | ok otherwise |
| Library | none | ≥25 | 12px | ok otherwise |
| Settings / Models | none | ≥25 | 12px | category nav ragged 2-col jumble, labels inline |
| Tab strip (all) | labels clipped ("rary") | tab/add/close 40px | — | fixed below |
| 360 / 430px | none (docSW = width) | same 40px pattern | same | same fixes apply |

No sideways page scroll anywhere; no text under 11px. The
"broken" feel was: 40px targets, 12–14px form text (focus zoom),
clipped tab labels, ragged Settings nav, cut-off section tabs,
and the latency below.

## Latency — measured before → after

First load (390px, DPR 3, unauthenticated):

- Before: 66 requests, **2,289,209 B decoded**; artwork alone
  **426 KB in 3 files** before login — scene 1280 (185,244 B,
  DPR-3 background variant at 35% opacity) + scene 768 (89,712 B,
  auth-scene CSS) + Krishna 960 (151,032 B, srcset at DPR 3).
- After: 65 requests, **769,318 B wire** (Content-Length sum);
  artwork **196 KB in 2 files** (scene 768 once — same URL as the
  auth scene, browser dedupes — + Krishna 768). Artwork −230 KB
  (−54%); first-load wire ≈ −23% vs the computed before-wire
  (~999 KB). Slow-4G first load after: **11.1 s** (before not
  throttled-measured; the −230 KB is ≈1.2 s of transfer at
  1.6 Mbps, stated as arithmetic, not a measurement).

Warm reload (authenticated, service worker active):

- Before: 93 requests, **all 200**, ~2.35 MB decoded re-downloaded
  every reload. Root cause: SW fetched `cache:'no-cache'` and
  never sent the ETag it had cached; binary assets also ignored
  conditionals in `frontend_static`.
- After: static assets revalidate conditionally — server log
  shows **304s** for CSS/JS/artwork/fonts (94× 304 across two
  warm reloads; remaining 200s are API/dynamic). Freshness is
  unchanged: a changed file still arrives fresh in the same load.
  Two traps found by measurement: `If-None-Match` is a forbidden
  fetch header (browser strips it), so the ETag travels as
  `X-Sangam-If-None-Match`, read by both static paths
  (`lan_pairing`, `main`). Note: over LAN HTTP there is no secure
  context, so no SW on the phone — the phone path relies on HTTP
  cache revalidation, which now also gets binary-asset 304s.
- Warm reload wall time locally stayed ~3.6 s (93 revalidations +
  app init APIs); bytes, not request count, were fixed here.

Idle polling (11 s window): approvals strip 3× (5 s poll),
settings 1× (30 s, visible-only already), plan-usage 1× (60 s).
Approval fallback poll 5 s → **15 s** (live events push instantly;
poll is fallback only) and plan-usage now skips hidden tabs:
idle ≈ 12 → 4 approval requests/min.

Eager JS graph: 45 modules, 1,188,704 B raw (chat.js 247,604;
i18n catalogue 149,647 for all languages; message_view 107,367;
markdown 106,844). Not restructured in this batch — see leftovers.

## Defects fixed (9)

1. Warm reload re-downloaded everything (SW conditional revalidation + custom header + binary-asset ETag/304).
2. Phone artwork triple-fetch / desktop-size variants (cap ≤480px at 768, DPR counted ≤2, welcome srcset cap).
3. Approval-strip 5 s heartbeat → 15 s fallback; plan pill hidden-tab guard.
4. Touch targets 40px → 44px on coarse pointers (chrome, tab, tab-add, drawer close, filter, settings rows, small buttons).
5. Form text 12–14px → 16px on coarse pointers (no focus zoom).
6. Tab strip clipped inactive labels → narrower tabs (34vw/44vw active), tighter padding; transparent tab bar kept.
7. Settings category nav ragged wrap → one calm full-width column, group labels on own line (verified by screenshot).
8. Section tab rows cut mid-word → sideways scroll + fade cue (`.library-tabs`).
9. Settings control rows squeezing inputs → wrap + full-width control on phones; media/table max-width guard.

## Tests

`tests/test_p39_mobile.py` (new pins) + updated
`test_wb_startup.py` SW pin (mechanism changed, guarantee same).
Isolated run (scratch `/dev/shm/s39mob`): p39_mobile, wb_startup,
p11/p16 artwork, p9_perf, p20_ui13, p23_ui_compact — **60 passed**.
`test_p7_2b_mobile_qr.py` 6 failed in this VM only: pairing start
returns 409 "only virtual network adapters" (no real LAN adapter
here) — environmental, untouched by this diff, and pairing itself
is proven on the real phone (above).

## Leftovers / for chatfix + coordinator

- Composer on phone is very tall/cluttered (chatfix owns it);
  send button 40px, scroll-bottom 36px, sidebar hint link 36px
  remain under 44px in chat-owned CSS.
- Background/theme showing everywhere (not only chat) is chatfix.
- Request count (65 first / 93 warm) still high: `max-age` +
  stale-while-revalidate would cut revalidations but reopens the
  WB-STARTUP stale-module window — needs a coordinator decision,
  not a silent trade. Lazy i18n catalogue (−150 KB raw) and
  eager chat graph are the next byte wins.
- Overview notes buttons crowd the empty-state text; Documents
  extra indent; drawer duplicates the topbar brand. Cosmetic,
  recorded, not fixed here.
- Real-phone retest still required; do not claim mobile perfect.
