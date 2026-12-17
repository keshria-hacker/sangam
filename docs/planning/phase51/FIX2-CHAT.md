# FIX2-CHAT — fix-and-perfect round 2, batch A (chat experience)

Branch `fix2-chat` from `58997da3` (Phase 51 COMPLETE). Phases
STOPPED: no new features/tools/functions/settings/routes; counts
stay **729/4/0**; language held; flagged untouched; no push.
Method: code audit of composer/Thinking/streaming/actions/edit/
regenerate/branch/continue/model picker/Auto fallback/telling/
voice/undo + live Chromium probes (desktop 1280×800, mobile
390×844, scratch DB) with the real local model qwen2.5:0.5b via
Ollama. Owner laptop/phone retest still pending — nothing here is
claimed fixed for Abhishek until he retests.

## Probe baseline (before fixes)

- Desktop: model auto-picked `qwen2.5:0.5b`, More menu opened,
  **Escape with focus inside More did NOT close it** (defect 1,
  live-confirmed). Draft survived reload. First reply text at
  7.6 s, done 15.7 s (cold-ish local model, long answer), Thinking
  panel present with 2 real steps, expand worked, 12 message
  actions present, 0 page errors. Mobile: 0 horizontal overflow,
  0 page errors.

## Defects found and fixed

1. **More menu Escape dead with focus inside** (the normal case
   after toggling an option): the handler required focus OUTSIDE
   the menu. Now only an open sub-popover owns Escape first;
   focus returns to the More button. Probe-verified after fix.
2. **Sending closed every workspace's More menu** (document-wide
   selector): now scoped to the sending workspace's own menu.
3. **Honest waiting notes could never appear**: exact-second
   checks (8/25/60 s) skipped when a background-tab interval was
   throttled past that second. Now `>=` with once-flags.
4. **Auto/fallback Thinking steps leaked raw model ids**
   (`ollama::ollama/qwen2.5:0.5b`): plain names now, matching the
   final fallback note.
5. **Workspace-tab model picker never warmed a local model**
   (47 s cold-load class in tab chats; only the pinned picker
   warmed): shared `warmLocalModel`, called on workspace select.
6. **Expanded Thinking re-rendered full reasoning markdown per
   token delta**: coalesced to one paint per animation frame,
   like the reply stream.
7. **Ghost completion**: Tab accepted during IME composition and
   spliced the end-of-draft completion mid-text when the caret
   was elsewhere; Escape also stopped a running reply. All three
   guarded.
8. **Trigger menus poisoned forever**: `$` skills / `#` knowledge
   caches never expired and a transient failure cached empty
   until reload. 60 s TTL; failures never cached.
9. **Unsaved message edit lost** on re-render/chat switch/reload:
   edit draft kept (sessionStorage, per message id) and restored
   on reopening Edit; Save/Cancel/Escape clear it.
10. **Ending a voice session left the mic recording** (caption
    bar hidden; transcript landed in the composer later):
    session stop now stops all voice (recording/transcribing).
11. **Mic-start race**: while the permission prompt was pending,
    a second tap started a second recorder (first stream leaked,
    mic stuck on) and Stop did nothing, then recording began
    anyway. One start at a time; stop cancels the pending start
    and releases the stream.
12. **Dictating into another field fired chat Send** (auto-send
    clicked Send regardless of target, sending the sitting
    draft): auto-send only when the target is the composer.
13. **Telling strip**: re-enabling with an unchanged digest
    stayed hidden forever (signature shortcut); "Got it" during
    an in-flight poll was dropped until the next minute; a
    failed mark-spoken repeated the same spoken sentence every
    poll; returning to a hidden tab showed a stale strip up to
    a minute. All fixed (signature reset, queued refresh,
    session spoken-set, visibility refresh).
14. **Undo list**: a slow earlier load could overwrite the list
    after an undo (undone entry reappeared, clickable); keyboard
    focus fell to `<body>` after undo. Sequenced loads + focus
    kept in the panel.
15. **Image compression**: `ImageBitmap` never closed; extreme
    panorama rounded canvas height to 0 and silently skipped.
    Closed in `finally`; height floored at 1.

## Verification

- New `tests/test_fix2_chat.py`: **14 failed on baseline,
  14 passed after fixes** (failing-first, isolated runner).
- Neighbours: fix2 + UI44/UI43/UI42 chat + telling + voice +
  undo coverage = **92 passed**; wider chat/composer/draft/
  models/voice set = **155 passed + 1** (the memory-recall test
  needs `--cached-embeddings`; with it, 1 passed — environment
  flag, not a defect).
- Frontend modules: **186 parse + link**.
- Live probe after fixes (desktop): More Escape closes with
  focus inside and focus returns to More; large paste (9,000
  chars) attaches as `pasted-text.txt` chip, composer empty;
  IME Enter keeps the draft (no send); real qwen2.5:0.5b reply
  "ok" with Thinking; 0 page errors. Mobile 390×844: 0 overflow,
  composer input 16 px, 0 page errors.
- Smoke: **exit 0, 154 PASS lines** (full verify_app_smoke).
- Tabs: chat/tool-selection sections pass after the Escape
  fix (first run caught the sub-popover Escape being stolen —
  fixed by checking the event target); full run reached
  219–220 PASS then failed twice in the unrelated
  `verify_ui_polish_lazy_mounts` timing section under load
  (reshow 129 ms vs 100 ms budget; Retry Agents click detached
  timeout). Not claimed green; coordinator re-runs on a quiet
  machine.

## Honest remaining

- Owner laptop/phone retest pending (chat speed/feel on his
  hardware is the real proof; local-model first reply here was
  still seconds-scale cold).
- Realtime spoken conversation still needs a live voice engine
  (SG-0676 Partial); voice fixes here are state/race honesty,
  not a new engine.
- Mobile composer measured 154 px tall at 390×844 in probe
  (controls wrap; 44 px floors + 16 px text hold). Not changed
  in this batch — needs a design decision against the compact
  law, recorded here rather than silently redesigned.
- Edit-draft preservation is per-tab sessionStorage (reload
  same tab); closing the tab discards an unsaved edit, like
  other session drafts.
