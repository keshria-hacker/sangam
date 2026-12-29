# Sangam web refinement prompt

Use this prompt for a focused pass on an existing Sangam workflow. Replace
the bracketed fields with a task a person can finish in the app.

> On the development branch, improve how someone goes from **[starting
> screen]** to **[finished task]** and back to their work. Keep Sangam's
> existing architecture, navigation and visual identity. Work on the web
> app. Leave advanced 3D and desktop packaging outside this pass.
>
> Read AGENTS.md, DESIGN.md and docs/DESIGN.md. Walk the flow with a mouse,
> a keyboard and a narrow touch screen before editing. Find where people
> have to guess, where the interface shifts and where it loses their place.
> Capture the starting view and reproduce any functional failure.
>
> Put the everyday action in plain sight. Keep advanced options searchable.
> Use short labels that describe the result of a click. Remove repeated
> information. Give each control a clear name, a visible focus state and
> predictable hover, press, busy and disabled states. Use existing spacing,
> type, surface and color tokens. Keep the chat centered when the sidebar
> changes. Respect the user's language, direction, contrast and motion choices.
>
> Follow each control through to its actual destination. Preserve unsent text,
> attachments and the selected model. Make empty states helpful, let people
> recover from errors and return focus when an overlay closes. Avoid rebuilding
> lists during selection changes or refetching data that is already available.
>
> Check the changed flow at 320, 390, 768 and 1440 CSS pixels in light and
> dark themes. Check touch targets, keyboard order, text enlargement,
> right-to-left layout, long labels, an empty search and interrupted input.
> Add a browser regression for the most important failure. Compare before and
> after using a repeatable measurement and check the compressed startup budget.
> Report the visible changes, the evidence and any untested paths separately.

## Example journey

Start with an unsent chat draft. Find Image from the new-tab menu using
the keyboard. Open the image tool, return to Chat and verify the original
draft. Repeat on a phone, clear a search with no results and dismiss the
menu. Check that the focus returns to the button that opened it.
