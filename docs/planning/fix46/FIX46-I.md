# FIX46-I — reference design MCPs (Design Skills Part 07)

Phases stopped, no new features, no push/ZIP. Base `c7de7e72`,
branch `fix46-i`, worktree `~/workspace/sangam-fix46-i`.
Verification record: `REFERENCES-DESIGN-SKILLS-07.md` (same folder)
— all 10 VERIFIED live as products; per-asset icon/font licences
and the two unevidenced output-rights/terms items recorded there.
Credit: register row A132 + `THIRD_PARTY_NOTICES.md` §5 FIX46-I row
(unslop CC BY 4.0 credit included).

## Adaptations (mechanism only, lazy CSS, Sangam tokens)

All in lazy `mainfiles/frontend/css/surfaces.css`: first load
untouched (no first-load file changed). No external
icon/font/animation service is called; no asset, code, name or
branding taken; Python/JS unchanged.

1. **Icon consistency** (Omakase/Iconify/SVG Repo one-family
   lesson): icon-only controls centre every glyph in the same 1em
   optical box — mixed advance widths no longer jitter icon rows.
   Colour/size still inherit (DESIGN.md Icons); `audit_icons.py`
   stays clean.
2. **Honest type** (Font Lab / Google Design font-role lesson):
   `font-synthesis:none` — each self-hosted family ships one real
   weight file, so the browser never fake-bolds/italics it into a
   smeared second weight; `font-optical-sizing:auto` for true cuts.
3. **Calm motion** (Lottie lesson): looping loading marks (chalk
   arc/flame, inline loader, welcome flame, stream cursor,
   recording pulse) stop outright under `prefers-reduced-motion`
   and the in-app reduce-motion setting, not merely shorten.
4. **Anti-slop pins** (unslop audit pass): regression tests pin
   DESIGN.md's law — no purple/indigo gradients, no gradient text,
   emoji never UI chrome (picker/avatar user content excepted),
   no reference branding or external asset hosts in frontend.

Record-only with reasons: Recraft + IcoGenie (paid external
generation; one-off icons would break the one-family law), FGD
(commercial font catalogue; Sangam fonts self-hosted OFL). Any
future asset reuse must capture its per-asset licence + credit at
the moment of use (SVG Repo/Iconify discipline).

## Pins

`tests/test_fix46i_reference_mcps.py` (6): icon box, honest type,
reduced-motion stop (both mechanisms), no branding/external hosts,
anti-slop gradient law, emoji-never-chrome. All pass;
`scripts/audit_icons.py` clean.

Pre-existing on base `c7de7e72` (verified by stash, NOT introduced
here, left for coordinator): `test_fix46f_reference_toolkit.py`
fails 2 — a FIX46-C comment in surfaces.css contains a kit name its
branding scan forbids, and the first-load pin reads ≠454,874.
