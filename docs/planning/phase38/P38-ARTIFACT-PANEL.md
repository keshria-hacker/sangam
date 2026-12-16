# P38-ARTIFACT-PANEL — the side panel beside chat (2026-12-16)

Abhishek, 2026-12-16 19:07 IST: "where is the artifacts like
claude,chatgpt,muse which is open in right side files, browser others
think and research about it".

## Research: what the big apps do (mechanism only, no branding inside)

The shared pattern across the large AI chat apps is one mechanism with
small variations:

- **A work object opens beside the conversation, not instead of it.**
  A generated document/app/file appears as a card in the reply; opening
  it slides in a right-hand panel while the chat stays visible and
  usable on the left, so the user can keep prompting about the thing
  they are looking at. Closing the panel returns the full width to chat.
- **The panel is a container, not one feature.** Documents, code, file
  previews, web pages/sources and run details all take turns in the
  same right-hand space, usually with tabs or a title + close control
  at the top of the panel. Opening a second object replaces or tabs
  beside the first; it never stacks modals.
- **The divider drags.** Panel width is user-adjustable by dragging the
  seam, and the chosen width is remembered. Some apps also let the
  panel expand to full width ("focus mode") and collapse back.
- **On phones the panel becomes a sheet.** There is no room for two
  columns, so the panel covers most of the screen as an overlay with
  an obvious close control; the conversation is underneath, untouched,
  and closing returns to exactly where the user was.
- **It opens by default for generated work.** When the assistant makes
  a substantial artifact, the panel opens on its own (desktop); small
  replies stay inline. The user can turn that off.
- **Keyboard and focus are first-class.** Esc closes the sheet/panel,
  focus moves into the panel on open and back to the card on close.

What Sangam should *not* copy: brand names, their exact chrome, or a
second competing panel system. Sangam already has the bones (below);
the job is to make the existing split behave like this pattern and be
discoverable, resizable, customizable and phone-safe.

## Audit: what Sangam already had (base b960da7f)

- **Split view exists (P8-BIG-1 canvas).** `features/tabs/tabs.js`
  has `besideTabId`: one tab can be shown beside the active tab in a
  50/50 grid (`#workspaceViews[data-main-split]`, CSS in style.css).
  `openArtifactBesideChat()` opens a document beside the pinned chat;
  chat artifact cards carry an "Open beside chat" button
  (`message_view.js` wireArtifactActions). Split state persists in the
  workspace session; the tab strip marks the beside tab
  (`data-beside`); "Close split" floats in the tool view; right-click
  tab actions offer "Show beside current tab" / "Swap panes"; tabs can
  be dragged to a drop zone. Documents-vs-documents split works too
  (`data-split-documents`).
- **But it was hard to find and rigid:**
  1. Only on windows ≥1120px (`wideWorkspace`); on narrower windows
     and phones "Open beside chat" silently fell back to a full tab
     that replaces the chat — exactly the complaint.
  2. Fixed 50/50; no divider, no resize, no remembered width.
  3. Always panel-on-right / chat-on-left (swap exists but only via
     right-click menu); no side preference.
  4. The primary "Open saved artifact" button still replaced the
     chat with a full tab; beside was the secondary button. Default
     behaviour was the opposite of the big-app pattern.
  5. Chat file attachments (`openChatAttachmentWorkspace`) always
     opened as a full tab replacing chat.
  6. No settings for any of it (side / width / default open mode).
  7. No Esc-to-close; resizing the window below 1120px killed the
     split outright (`closeSplit` on media change).
- **Inspector** (`features/inspector/inspector.js`, lazy) is already a
  right-side contextual panel (300px, Ctrl+Shift+I, message/run
  details; bottom strip on phones). It is a different job (details
  about the conversation) and stays as is; it does not host artifacts.
- **File preview** exists in Knowledge → Files (PDF iframe / image /
  extracted text, inline in the list) and the chat attachment view
  (image/audio/text + download). Knowledge destinations are already
  split-capable, so files can sit beside chat via the tab menu.
- **Browser/web:** research sources open in the user's real browser
  (`target="_blank"`, message_view.js); there is no embedded web
  browser panel, and arbitrary sites refuse framing
  (X-Frame-Options/CSP), so an embedded browser would be a broken
  promise for most pages. Knowledge → Research is split-capable and
  can sit beside chat. Honest leftover, recorded below.
- **Rendering reuse:** artifact/document rendering lives in Create →
  Documents (`create.documents` feature tab, version history, edit);
  the panel hosts that same tab body — no second renderer.
- **First-load budget:** 448,751 B gz measured on base (<455,000);
  ~6.2 KB headroom, so the panel code must stay lean and lazy where
  possible (tabs.js + style.css + settings_schema.js are first-load).

## Decision

Refine the existing split into the side panel, do not build a second
system:

1. **Panel at any width.** Beside works everywhere: ≥1120px a true
   split beside chat (chat fully usable); <1120px the beside pane
   becomes an overlay sheet on the panel side over the still-mounted
   chat, with the same Close control and Esc to close, focus restored.
   Resizing across the breakpoint keeps the panel (split ⇄ sheet).
2. **Default open = beside.** Opening a saved artifact, code document
   or chat attachment *from the chat* opens in the side panel by
   default; the explicit "Open beside chat" button stays. Opens from
   Library/Create/palette keep today's full-tab behaviour (they are
   not "beside the conversation" moments).
3. **Resizable.** A divider seam (pointer drag + keyboard arrows /
   Home / End / double-click reset) with `role="separator"` and
   aria value; width share 30–70% of the workspace.
4. **Customizable, plain settings** (Appearance, persisted server-side
   + local cache, resettable like every setting):
   - `artifactOpenMode`: "Beside the chat (side panel)" (default) /
     "Full tab".
   - `panelSide`: Right (default) / Left.
   - `panelWidth`: panel share percent, default 50, 30–70; dragging
     the divider writes this same setting.
   Settings apply live to an open panel.
5. **Panel tabs** are the existing top tab strip: the beside tab is
   marked, clicking another split-capable tab's "Show beside" swaps
   panel content, "Swap panes" exchanges sides. No duplicate tab bar
   inside the panel (Phase 23 no-duplicate-title-bar law); the panel
   keeps its floating "Close split" control, moved into whichever
   pane is the panel so it is reachable in sheet mode too.
6. **AA/keyboard:** divider is one Tab stop with visible focus ring
   and aria-valuenow; Esc closes sheet (and split) when no dialog is
   open; focus moves into the panel on open and back on close
   (existing closeSplit behaviour kept); colours are existing tokens
   (AA already measured), no new colour pairs.
7. **Lazy/budget:** no new first-load module; small additions to
   tabs.js/style.css/settings only, measured against 455,000 B gz.

## Leftovers (honest)

- No embedded web-browser panel: arbitrary sites refuse framing;
  sources keep opening in the real browser, Research can sit beside
  chat. Revisit only with a proxied reader view, as its own batch.
- Inspector remains its own 300px panel (not merged into the side
  panel, not resizable) — different job; merging would lose the
  message-details context while editing.
- Panel does not auto-open when an artifact is first generated
  (card appears in reply; one click opens beside). Auto-open can
  yank focus mid-stream; the default-open setting governs clicks.

## Evidence (2026-12-16)

- `tests/test_p38_artifact_panel.py` (6) + neighbours p23-ui-compact,
  bb-tabs, p12/p26 perf, settings-table drift: 26 passed.
- First-load 451,052 B gz (<455,000 budget; p26 tripwire re-based
  449,000 → 452,000 with the reason recorded in the test).
- Chromium probe (isolated backend, real frontend): desktop 1440px
  panel right of chat (chat 580px + panel 580px, draft intact),
  divider arrows 50→54% persisted to panelWidth, panelSide=left
  moves panel live; mobile 390px sheet (359px, divider hidden),
  Esc closes with draft intact, reopen + Close split works;
  settings search shows the three plain controls. 0 page errors.
- Frontend modules: 155/155 parse + link.
