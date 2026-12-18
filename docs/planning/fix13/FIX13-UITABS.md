# FIX13-UITABS — sidebar / tabs / artifact panel placement perfection

Owner order (2026-12-18 night): nothing random — every button/box in
its perfect deliberate place; premium feel like Claude/ChatGPT;
actually study the references, document measured specs, rebuild to
that standard in Sangam's paper+chalk identity, prove before/after.
No branding or code copied. Sidebar law kept (brand, New chat,
Search, history, profile only). Mobile protected (44px touch floors
kept; drawer made opaque). No new features, no push.

## Reference standard for this surface (pattern, measured)

Claude/ChatGPT/Muse-class chrome converges on the same geometry;
Sangam adopts the geometry, not the look (paper ground, marigold
accent, chalk artwork stay):

| Element | Reference pattern | Sangam target |
|---|---|---|
| Sidebar width | 260–280px, one inset column | 280px, 10px inset axis |
| Sidebar rows | 36–40px, radius 8–10px, 14px titles | 36.8px rows, radius 8, 14px |
| Section labels | 11–12px semibold muted, on the row icon axis | 11px, icon axis |
| Primary action | 38–40px, one filled button, quiet shadow | 40px, 14px, 0 1px 2px |
| Search field | 40–44px field, icon+text on row axis | 42px desktop / 50px touch |
| Top chrome | brand, toggle, tabs, "+" on ONE centre line | one axis, see below |
| Tabs | 32–36px tall, 13–14px, flush with hairline, close centred | 36px, 13px, flush |
| Closed sidebar | toggle stays in the top chrome row | in tab-strip row |
| Menus | radius 12px, 36px rows, aligned to trigger edge, 6–8px gap | same |
| Profile row | 48–56px, avatar 28–32px, ONE hairline above | 53px, 30px, one hairline |
| Motion | 150–200ms ease, no bounce | existing tokens |
| Shadows | floating menus only | menus only |

## Defects measured before (probe_fix13_uitabs.py, real backend)

1. **False unsaved dot on every tool tab.** Overview/Settings/
   Library/Work/Create/Knowledge all wore the ● unsaved marker,
   inflating each tab by 14px and pushing "+" off sooner. Root
   cause: `hasRestorableChatDraft` returns `undefined` for ordinary
   tabs and `toggleAttribute(name, undefined)` *toggles* the
   attribute on. Aria-label (correctly) said nothing — the visual
   lied. Fixed with `Boolean(...)` in `updateTabLabel`.
2. **Toggle off-axis.** Centre 2px above brand centre, right edge
   2px past the column (272 vs 270). Closed: floating chip over the
   conversation at (8,56), below the strip. RTL: toggle stranded
   mid-content at x364 while the sidebar moved right (physical
   `left`). Now: logical inset, right edge = column edge, centre =
   brand centre; closed it joins the tab-strip row and the strip
   reserves 56px for it.
3. **"+" set the strip height.** 36px "+" + 2px margin made the
   strip 43px; 32–33px tabs floated 9px from the top, "+" centre
   4px above tab centre. Now tabs 36px/13px, "+" margin 0 — one
   centre line, bottoms flush, strip 41px.
4. **History rows 10px short.** Scrollbar gutter ate the right
   edge (rows ended at 260, column at 270). Scrollbar now lives at
   the sidebar edge; rows end on the column edge.
5. **Two profile hairlines** 19px apart (footer border + profile
   border). One hairline now; footer 72px → ~59px.
6. **Search taller than the primary action** (50px vs 38px; 58px
   on phones). Now 42px desktop / 50px touch, New chat 40px
   (44px touch — it was 38px on phones, under the floor).
7. **Summary beside title.** Rolling summary sat in the flex row
   next to the title, truncating both to fragments (52px each
   measured). Title+summary now stack in one text column.
8. **Duplicate thumbtack.** Pinned rows showed two thumbtacks
   (row icon + pin span); unpinned rows showed a hover thumbtack
   promising an action that is not there. Pin span removed.
9. **Profile popup at a random offset.** Centred with a hard-coded
   130px for a 232px card (14px off-centre). Now left edge aligns
   with the profile row, width = column width (260px), 36px rows
   (was 31px).
10. **Chat menu guessed width.** Caller subtracted a hard-coded
    160px; the real menu is wider, so it landed offset from its
    trigger. Now right-aligned by real width, 6px gap. Tab menu
    likewise gets the 6px gap + 8px viewport margin (was flush).
11. **Phone drawer translucent.** Background-everywhere tint made
    the drawer 84% opaque; page text bled through. Drawer is
    opaque paper now; close button on the column edge (was 6px
    short).
12. **Menu row rhythm** 31px (profile/chat) vs 40px (picker).
    One rhythm: 36px rows, 13px, radius 12px cards.

## Before → after (1280×900 unless noted)

Filled from the after-probe run; see probe logs
`/tmp/fix13ut-probe1.log` (before) and
`/tmp/fix13ut-probe-after.log` (after). Screenshots internal only.

| Measure | Before | After |
|---|---|---|
| Unsaved dot on clean tabs | every tool tab | none |
| Toggle centre vs brand centre | −2px | 0 |
| Toggle right edge vs column | +2px | 0 |
| Closed toggle | floats at (8,56) over chat | in strip row, tabs offset 56px |
| RTL toggle | x364 mid-content | mirrored to sidebar edge |
| Strip height / tab height | 43 / 32–33px | 41 / 36px |
| "+" centre vs tab centre | −4px | 0 |
| Tab label size | 12px | 13px |
| History row right edge | 260 (column 270) | 270 |
| Profile hairlines | 2, 19px apart | 1 |
| Search / New chat height | 50 / 38px | 42 / 40px |
| Phone search / New chat | 58 / 38px | 50 / 44px |
| Profile popup left / width / rows | x10* / 232 / 31px | x10 aligned / 260 / 36px |
| Phone drawer | 84% opaque, bleed-through | opaque |

*before popup x was 10 only by clamp luck at 280px sidebar; at
other widths it drifted off the column edge.

## Honest remaining

- Beside/artifact panel still closes via a floating "Close split"
  chip over the panel (refined to the inset axis, quieter shadow);
  a true panel header row is a bigger restructure for a later round.
- History section labels scroll away (no sticky headers) — calm,
  but long histories lose context; deliberate for now.
- Search has no clear (×) button; clearing is select-all/delete.
  Adding one is a new control — owner's call.
- Tab overflow is scroll+fade only (no ‹ › buttons, despite an old
  docs line claiming them); keyboard/Home/End and active-tab
  scroll-into-view work.
- Owner's laptop/phone retest is the real proof; nothing here is
  claimed perfect for him yet.
