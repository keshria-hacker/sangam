/**
 * Workspace presets change a group of settings and optionally enable features.
 */
import { getSettingsAccount, setSetting } from '../../shared/settings_store.js';
import { showToast } from '../../shared/toast.js';
import { apiFetch } from '../../shared/http.js';
import { updateFeaturesCache } from '../../shared/features.js';

console.log('[Module] presets.js loaded');

export const PRESETS = {
  minimal: {
    label: 'Minimal', icon: 'fa-minus', desc: 'Use compact spacing and keep replies silent.',
    settings: { density: 'compact', voiceAutoSpeak: false },
    features: {},
  },
  standard: {
    label: 'Standard', icon: 'fa-circle', desc: 'Use comfortable spacing and the model’s usual writing style.',
    settings: { density: 'comfortable', outputStyle: 'normal' },
    features: {},
  },
  studio: {
    label: 'Studio', icon: 'fa-table-columns', desc: 'Enable voice, images, teams, learning and usage totals.',
    settings: { density: 'comfortable', notifyOnDone: true },
    features: { voice: true, image_gen: true, multi_agent: true, learning: true, analytics: true },
  },
  focus: {
    label: 'Focus', icon: 'fa-crosshairs', desc: 'Request concise replies and turn off task notifications.',
    settings: { density: 'comfortable', notifyOnDone: false, outputStyle: 'concise' },
    features: {},
  },
  developer: {
    label: 'Developer', icon: 'fa-code', desc: 'Use a dark code theme and enable Teams.',
    settings: { codeTheme: 'github-dark' },
    features: { multi_agent: true },
  },
  student: {
    label: 'Student', icon: 'fa-graduation-cap', desc: 'Use teaching-style replies and enable interactive lessons.',
    settings: { outputStyle: 'teacher' },
    features: { learning: true },
  },
};

export async function applyPreset(presetId, { reportError } = {}) {
  const account = getSettingsAccount();
  if (!account || !Object.hasOwn(PRESETS, presetId)) return false;
  const preset = PRESETS[presetId];
  let features;
  let confirmedFeatures = 0;
  try {
    for (const [name, enabled] of Object.entries(preset.features)) {
      if (account.signal.aborted) return false;
      const response = await apiFetch(`/features/${encodeURIComponent(name)}`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled }), signal: account.signal,
      });
      const result = await response.json();
      features = result.features || features;
      if (result.enabled !== enabled) throw new Error(`The server did not update ${name}.`);
      confirmedFeatures++;
    }
  } catch (error) {
    if (!account.signal.aborted) {
      const message = confirmedFeatures ? `${error.message} Earlier feature changes were saved.` : error.message;
      if (reportError) reportError(message);
      else showToast({ type: 'error', title: 'Could not apply preset', message });
    }
    return false;
  } finally {
    if (features && !account.signal.aborted) {
      // OPT-8: seed the shared cache from the toggle responses.
      updateFeaturesCache(features);
      document.dispatchEvent(new CustomEvent('sangam:features-changed', { detail: { features } }));
    }
  }
  if (account.signal.aborted) return false;
  for (const [key, value] of Object.entries(preset.settings)) setSetting(key, value);
  try { localStorage.setItem(`${account.cacheKey}:last-preset`, presetId); } catch {}
  if (!reportError) showToast({ type: 'success', title: `Preset applied: ${preset.label}` });
  document.dispatchEvent(new CustomEvent('sangam:preset-applied', { detail: { preset: presetId } }));
  return true;
}

export function getLastAppliedPreset() {
  const account = getSettingsAccount();
  if (!account) return null;
  try { return localStorage.getItem(`${account.cacheKey}:last-preset`); } catch { return null; }
}
