import { registerStreamMetrics } from '../../core/state.js';
import { apiFetch, getApiBaseUrl } from '../../shared/http.js';
import { getFeatures } from '../../shared/features.js';
import { getSetting, getSettingsAccount } from '../../shared/settings_store.js';

const MAX_RENDER_UPDATES = 100_000;
const SLOW_RENDER_MS = 16;
const DELAYED_FRAME_MS = 33;
const MAX_FRAME_WAIT_MS = 250;
let enabledSession = null;
let consentRevision = 0;
let availabilityRevision = 0;
let visibilityRevision = 0;

document.addEventListener('visibilitychange', () => { visibilityRevision += 1; });

document.addEventListener('sangam:settings-changed', ({ detail }) => {
  if ((detail?.key === 'analyticsOptIn' || detail?.key === '*') && getSetting('analyticsOptIn') !== true) {
    consentRevision += 1;
  }
});

export async function refreshAnalyticsAvailability() {
  const account = getSettingsAccount();
  const apiBase = getApiBaseUrl();
  const revision = ++availabilityRevision;
  try {
    // OPT-8: shared getter (one /features request for the whole startup);
    // the account signal still aborts this caller via the race, without
    // cancelling the shared fetch for everyone else.
    const features = await getFeatures(account?.signal);
    const enabled = features?.analytics === true;
    if (revision === availabilityRevision && account && !account.signal.aborted && apiBase === getApiBaseUrl()) {
      enabledSession = enabled ? { signal: account.signal, apiBase } : null;
    }
    return enabled;
  } catch {
    return false;
  }
}

document.addEventListener('sangam:features-changed', ({ detail }) => {
  if (typeof detail?.features?.analytics !== 'boolean') return;
  availabilityRevision += 1;
  const account = getSettingsAccount();
  enabledSession = detail.features.analytics && account ? { signal: account.signal, apiBase: getApiBaseUrl() } : null;
  if (!enabledSession) consentRevision += 1;
});

export function startChatStreamMetrics() {
  const session = enabledSession;
  const revision = consentRevision;
  const canMeasure = () => session && !session.signal.aborted
    && session.signal === enabledSession?.signal && session.apiBase === getApiBaseUrl()
    && revision === consentRevision && getSetting('analyticsOptIn') === true;
  if (!canMeasure()) return null;
  let renderUpdates = 0;
  let slowRenderUpdates = 0;
  let frameSamples = 0;
  let delayedFrames = 0;
  let pendingFrame = null;
  let reportTimer;
  let submitAfterFrame;
  const isVisible = (element) => element.isConnected && document.visibilityState === 'visible'
    && !element.closest('.hidden, [hidden]');
  return {
    startRender(element) {
      if (renderUpdates >= MAX_RENDER_UPDATES || !canMeasure() || !isVisible(element)) return null;
      return performance.now();
    },
    finishRender(startedAt, element) {
      if (startedAt == null) return;
      renderUpdates += 1;
      if (performance.now() - startedAt >= SLOW_RENDER_MS) slowRenderUpdates += 1;
      if (pendingFrame !== null) return;
      const visibility = visibilityRevision;
      pendingFrame = requestAnimationFrame(() => {
        pendingFrame = null;
        if (visibility === visibilityRevision && canMeasure() && isVisible(element)) {
          frameSamples += 1;
          if (performance.now() - startedAt >= DELAYED_FRAME_MS) delayedFrames += 1;
        }
        submitAfterFrame?.();
      });
    },
    report(response, aborted) {
      const hasSequenceSample = response?.missingEventCount > 0
        || (!aborted && response?.terminal && response.sawNumberedEvent);
      const submit = () => {
        clearTimeout(reportTimer);
        if (pendingFrame !== null) cancelAnimationFrame(pendingFrame);
        pendingFrame = null;
        submitAfterFrame = null;
        if (!canMeasure() || (!hasSequenceSample && !renderUpdates)) return;
        void apiFetch('/analytics/chat-stream', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            missing_events: hasSequenceSample ? response.missingEventCount : null,
            render_updates: renderUpdates,
            slow_render_updates: slowRenderUpdates,
            frame_samples: frameSamples,
            delayed_frames: delayedFrames,
          }),
          signal: session.signal,
        }).catch(() => {});
      };
      if (pendingFrame !== null && canMeasure()) {
        submitAfterFrame = submit;
        reportTimer = setTimeout(submit, MAX_FRAME_WAIT_MS);
      } else submit();
    },
  };
}

registerStreamMetrics(startChatStreamMetrics);
