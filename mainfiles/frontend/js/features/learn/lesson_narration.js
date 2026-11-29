import { apiFetch } from '../../shared/http.js';
import { getSettingsAccount } from '../../shared/settings_store.js';

async function prepareNarration(text, options, onSubmit) {
  const status = await apiFetch('/voice/status', options, false);
  if (status.status === 404) {
    return { message: 'Voice narration is disabled. You can still read this lesson.' };
  }
  if (!status.ok) throw new Error('Voice status unavailable');
  const voice = await status.json();
  if (!voice.tts_engine) return { message: 'Voice narration is unavailable. You can still read this lesson.' };
  if ([...text].length > voice.max_tts_chars) {
    return { message: 'This passage is too long to narrate. Break it into scenes or select a shorter passage and choose Prepare selected text.' };
  }

  if (options.signal.aborted) return {};
  onSubmit();
  const creation = await apiFetch('/lessons/player', {
    ...options,
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      transient: true,
      scenes: [{
        index: 0,
        kind: 'slide',
        title: 'Study narration',
        actions: [{ type: 'speech', text }],
      }],
    }),
  });
  const { player_id: playerId } = await creation.json();
  if (!/^les-[0-9a-f]{12}$/.test(playerId)) throw new Error('Invalid lesson player');
  const path = '/lessons/player/' + playerId;
  await apiFetch(path + '/start', { ...options, method: 'POST' });
  const response = await apiFetch(path + '/play-step', { ...options, method: 'POST' });
  const { audio } = await response.json();
  if (!audio) return { message: 'Voice narration could not be prepared. You can still read this lesson.' };
  if (!/^[0-9a-f]{12}$/.test(audio.media_id)) throw new Error('Invalid narration attachment');
  return { mediaId: audio.media_id };
}

function selectedPassageText(passage) {
  const selection = window.getSelection();
  if (!passage || selection?.rangeCount !== 1 || selection.isCollapsed) return '';
  const range = selection.getRangeAt(0);
  if (!passage.contains(range.startContainer) || !passage.contains(range.endContainer)) return '';
  return selection.toString().trim();
}

export function mountLessonNarration(lesson, text) {
  text = text.trim();
  if (!text) return undefined;
  const panel = document.createElement('div');
  panel.className = 'lesson-narration';
  panel.innerHTML = `<div class="learn-lesson-actions">
    <button class="btn-secondary btn-sm" type="button" data-narration-prepare>Prepare narration</button>
    <button class="btn-secondary btn-sm" type="button" data-narration-selection>Prepare selected text</button>
    <button class="btn-secondary btn-sm hidden" type="button" data-narration-stop>Stop narration</button>
  </div>
  <p class="settings-hint">The configured voice engine may send the selected passage or visible lesson text to a remote service.</p>
  <p class="settings-hint" data-narration-status aria-live="polite"></p>`;
  lesson.append(panel);
  const prepare = panel.querySelector('[data-narration-prepare]');
  const prepareSelection = panel.querySelector('[data-narration-selection]');
  const passage = lesson.querySelector('[data-lesson-content]');
  const prepareButtons = [prepare, prepareSelection];
  const stop = panel.querySelector('[data-narration-stop]');
  const status = panel.querySelector('[data-narration-status]');
  const isVisible = () => panel.isConnected && panel.getClientRects().length > 0;
  let active;
  let prepared;
  let pointerSelection = '';

  const release = () => {
    if (!active) return;
    const { controller, audio, url } = active;
    active = undefined;
    controller.abort();
    audio?.pause();
    audio?.remove();
    if (url) URL.revokeObjectURL(url);
    panel.removeAttribute('data-workspace-pending-action');
    for (const button of prepareButtons) {
      button.classList.remove('hidden');
      button.removeAttribute('aria-disabled');
    }
    stop.classList.add('hidden');
    status.textContent = '';
  };

  stop.addEventListener('click', () => {
    const trigger = active?.trigger;
    release();
    trigger?.focus();
  });
  prepare.addEventListener('click', () => void requestNarration(prepare, text));
  prepareSelection.addEventListener('pointerdown', () => {
    pointerSelection = selectedPassageText(passage);
  });
  prepareSelection.addEventListener('pointercancel', () => { pointerSelection = ''; });
  prepareSelection.addEventListener('click', (event) => {
    const choice = (event.detail > 0 && pointerSelection) || selectedPassageText(passage);
    pointerSelection = '';
    if (active || !isVisible()) return;
    if (!choice) {
      status.textContent = 'Select text within the visible lesson to prepare selected narration.';
      return;
    }
    void requestNarration(prepareSelection, choice);
  });

  async function requestNarration(trigger, narrationText) {
    if (active || !isVisible()) return;
    const account = getSettingsAccount()?.signal;
    if (account?.aborted) return;
    const controller = new AbortController();
    const { signal } = controller;
    const job = { controller, trigger };
    active = job;
    const options = { signal, cache: 'no-store' };
    const showFailure = (message) => {
      const hadPlayerFocus = document.activeElement === job.audio || document.activeElement === stop;
      release();
      status.textContent = message;
      if (hadPlayerFocus && isVisible()) trigger.focus();
    };

    account?.addEventListener('abort', release, { once: true, signal });
    document.addEventListener('sangam:workspace-visibility-changed', () => {
      if (!isVisible()) release();
    }, { signal });
    status.textContent = 'Preparing narration…';
    for (const button of prepareButtons) button.setAttribute('aria-disabled', 'true');
    stop.classList.remove('hidden');

    try {
      const result = prepared?.account === account && prepared?.text === narrationText
        ? prepared
        : await prepareNarration(narrationText, options, () => {
          panel.setAttribute('data-workspace-pending-action', '');
        });
      if (signal.aborted || !isVisible()) return;
      panel.removeAttribute('data-workspace-pending-action');
      if (!result.mediaId) {
        showFailure(result.message);
        return;
      }
      prepared = { account, text: narrationText, mediaId: result.mediaId };
      const blob = await (await apiFetch('/media/' + result.mediaId, options)).blob();
      if (signal.aborted || !isVisible()) return;
      if (!blob.type.startsWith('audio/')) throw new Error('Invalid narration audio');
      const audio = document.createElement('audio');
      audio.controls = true;
      audio.preload = 'metadata';
      audio.tabIndex = 0;
      audio.setAttribute('aria-label', 'Lesson narration');
      audio.addEventListener('error', () => {
        prepared = undefined;
        showFailure('Could not play the narration. Try preparing it again.');
      }, { once: true, signal });
      job.audio = audio;
      job.url = URL.createObjectURL(blob);
      audio.src = job.url;
      status.before(audio);
      const moveFocus = document.activeElement === trigger;
      for (const button of prepareButtons) button.classList.add('hidden');
      status.textContent = 'Narration is ready. Use the player to listen.';
      if (moveFocus) audio.focus();
    } catch (err) {
      if (!signal.aborted && isVisible()) {
        if (err.status === 404) prepared = undefined;
        showFailure('Could not load the narration. Try again or continue reading.');
      }
    } finally {
      if (active === job && !job.audio) release();
    }
  }

  return release;
}
