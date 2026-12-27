/* Round X lane B: phone Back is an opened inline editor's
   Cancel/close — the agent/prompt/Work pattern (RW-E/RV-E),
   shared by the research/documents/design/media editors that
   were never Back-registered. Back used to switch tab
   underneath and leave the editor open unseen (measured in
   real Chromium, desktop 1280 + phone 390: document editor,
   research plan card, studio Diagram/Subtitles, design
   guide, poster groups).

   One closer per editor element, re-armed in place when the
   editor re-renders, so nested editors (menu/dialog/details/
   cell edit inside the document editor) close top-first via
   the overlay stack. An editor the person already navigated
   away from does not swallow Back: the press continues to
   the previous tab. A close that refuses (dirty words kept,
   a save/decision in flight) re-arms with the closer it is
   handed. Manual closes disarm, so no dead Back remains.
   This module is imported only by lazy feature modules, so
   it costs no first load. */
import { popOverlayHistory, pushOverlayHistory } from './focus_trap.js';

const records = new WeakMap();

export function armInlineEditorBack(element, { visible, close }) {
  let rec = records.get(element);
  if (!rec) {
    rec = {};
    rec.closer = async () => {
      if (!rec.visible()) { history.back(); return; }
      await rec.close(rec.closer);
    };
    records.set(element, rec);
  }
  rec.visible = visible;
  rec.close = close;
  pushOverlayHistory(rec.closer);
  return () => popOverlayHistory(rec.closer);
}

export function disarmInlineEditorBack(element) {
  const rec = records.get(element);
  if (rec) popOverlayHistory(rec.closer);
}

export const editorVisible = (element) => Boolean(
  element?.isConnected && element.getClientRects().length);

/* A <details> editor (diagram check, subtitles, design
   guide, poster groups): Back closes only the opened
   section and returns focus to its summary; the typed words
   stay inside for reopening. Manual close disarms. */
export function wireDetailsBack(details) {
  if (!details || details.dataset.backWired) return;
  details.dataset.backWired = '1';
  const sync = () => {
    if (details.open) {
      armInlineEditorBack(details, {
        visible: () => editorVisible(details),
        close: () => {
          details.open = false;
          details.querySelector(':scope > summary')
            ?.focus({ preventScroll: true });
        },
      });
    } else {
      disarmInlineEditorBack(details);
    }
  };
  details.addEventListener('toggle', sync);
  sync();
}

export function wireAllDetailsBack(root) {
  root?.querySelectorAll('details').forEach(wireDetailsBack);
}
