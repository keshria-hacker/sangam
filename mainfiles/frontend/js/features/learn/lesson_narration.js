import { apiFetch } from '../../shared/http.js';
import { getSettingsAccount } from '../../shared/settings_store.js';

async function prepareNarration(text, options) {
  const status = await apiFetch('/voice/status', options, false);
  if (status.status === 404) {
    return { message: 'Voice narration is disabled. You can still read this lesson.' };
  }
  if (!status.ok) throw new Error('Voice status unavailable');
  const voice = await status.json();
  if (!voice.tts_engine) return { message: 'Voice narration is unavailable. You can still read this lesson.' };
  if ([...text].length > voice.max_tts_chars) {
    return { message: 'This passage is too long to narrate. Break it into scenes and open a shorter scene.' };
  }

  const creation = await apiFetch('/lessons/player', {
    ...options,
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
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

export function mountLessonNarration(lesson, text) {
  text = text.trim();
  if (!text) return undefined;
  const panel = document.createElement('div');
  panel.className = 'lesson-narration';
  panel.innerHTML = '<button class="btn-secondary btn-sm" type="button" data-narration-prepare>Prepare narration</button>'
    + ' <button class="btn-secondary btn-sm hidden" type="button" data-narration-stop>Stop narration</button>'
    + '<p class="settings-hint">The configured voice engine may send the visible lesson text to a remote service.</p>'
    + '<p class="settings-hint" data-narration-status aria-live="polite"></p>';
  lesson.append(panel);
  const prepare = panel.querySelector('[data-narration-prepare]');
  const stop = panel.querySelector('[data-narration-stop]');
  const status = panel.querySelector('[data-narration-status]');
  const isVisible = () => panel.isConnected && panel.getClientRects().length > 0;
  let active;
  let prepared;

  const release = () => {
    if (!active) return;
    const { controller, audio, url } = active;
    active = undefined;
    controller.abort();
    audio?.pause();
    audio?.remove();
    if (url) URL.revokeObjectURL(url);
    prepare.classList.remove('hidden');
    prepare.removeAttribute('aria-disabled');
    stop.classList.add('hidden');
    status.textContent = '';
  };

  stop.addEventListener('click', () => {
    release();
    prepare.focus();
  });
  prepare.addEventListener('click', async () => {
    if (active || !isVisible()) return;
    const account = getSettingsAccount()?.signal;
    if (account?.aborted) return;
    const controller = new AbortController();
    const { signal } = controller;
    const job = { controller };
    active = job;
    const options = { signal, cache: 'no-store' };
    const showFailure = (message) => {
      const hadPlayerFocus = document.activeElement === job.audio || document.activeElement === stop;
      release();
      status.textContent = message;
      if (hadPlayerFocus && isVisible()) prepare.focus();
    };

    account?.addEventListener('abort', release, { once: true, signal });
    document.addEventListener('sangam:workspace-visibility-changed', () => {
      if (!isVisible()) release();
    }, { signal });
    status.textContent = 'Preparing narration…';
    prepare.setAttribute('aria-disabled', 'true');
    stop.classList.remove('hidden');

    try {
      const result = prepared?.account === account && prepared?.mediaId
        ? prepared
        : await prepareNarration(text, options);
      if (signal.aborted || !isVisible()) return;
      if (!result.mediaId) {
        showFailure(result.message);
        return;
      }
      prepared = { account, mediaId: result.mediaId };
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
      stop.after(audio);
      const moveFocus = document.activeElement === prepare;
      prepare.classList.add('hidden');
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
  });

  return release;
}
