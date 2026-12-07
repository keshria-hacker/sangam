/**
 * Shared /features access (OPT-8, D-OPT8-4).
 *
 * Before this module, every startup caller fetched `GET /api/features`
 * independently — the rail, the voice/image/teams/learn/palette inits and
 * the analytics availability check fired 7 duplicate requests within ~10 ms
 * at startup (survey S5). All of them now share one request:
 *
 * - Concurrent callers share a single in-flight request; the resolved map
 *   is cached until invalidated.
 * - `getFeatures()` never rejects: an unreachable backend resolves to `{}`
 *   (the same fallback every caller used to write by hand in try/catch).
 * - The returned map must not be mutated — every caller shares the object.
 * - A caller may pass an `AbortSignal` (the analytics availability check
 *   aborts when the account switches). The race rejects for that caller
 *   without aborting the shared fetch for everyone else.
 * - A generation counter guards the cache: invalidating while a fetch is in
 *   flight keeps the stale result out of the cache.
 * - Feature-toggle POSTs carry the fresh full map in their response, so
 *   callers update the cache from it (`updateFeaturesCache`) instead of
 *   refetching. (The old `tabs.js` cache was never invalidated at all —
 *   `invalidateFeatureCache` had zero callers — so toggling a feature needed
 *   a reload before tab gating saw it; this module's POST-site invalidation
 *   fixes that as a side effect.)
 */
import { apiFetch } from './http.js';

let cachedFeatures = null;
let inflightFeatures = null;
let featuresGeneration = 0;

async function loadFeatures() {
  const generation = featuresGeneration;
  try {
    const data = await (await apiFetch('/features')).json();
    const features = (data && data.features) || {};
    if (generation === featuresGeneration) cachedFeatures = features;
    return features;
  } catch {
    if (generation === featuresGeneration) cachedFeatures = {};
    return {};
  }
}

/** The effective feature-flag map (shared request + cache, never rejects). */
export function getFeatures(signal) {
  if (cachedFeatures) return Promise.resolve(cachedFeatures);
  if (!inflightFeatures) {
    inflightFeatures = loadFeatures();
    const clear = () => { inflightFeatures = null; };
    inflightFeatures.then(clear, clear);
  }
  if (signal) {
    if (signal.aborted) {
      return Promise.reject(signal.reason
        ?? new DOMException('The operation was aborted.', 'AbortError'));
    }
    return Promise.race([
      inflightFeatures,
      new Promise((_, reject) => {
        signal.addEventListener('abort', () => reject(signal.reason
          ?? new DOMException('The operation was aborted.', 'AbortError')),
        { once: true });
      }),
    ]);
  }
  return inflightFeatures;
}

/** Drop the cached flags (call after a toggle POST that returns no map). */
export function invalidateFeatureCache() {
  cachedFeatures = null;
  featuresGeneration += 1;
}

/** Seed the cache from a toggle POST's fresh map (avoids a refetch). */
export function updateFeaturesCache(features) {
  if (features && typeof features === 'object') {
    cachedFeatures = features;
    featuresGeneration += 1;
  } else {
    invalidateFeatureCache();
  }
}
