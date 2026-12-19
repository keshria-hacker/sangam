#!/usr/bin/env node
/**
 * P51-PERF-MOBILE: regenerate the eager i18n catalogue's derived
 * parts (PACK_META; CATALOGUE_KEYS is derived from EN at load —
 * FIX19-SPEED: the literal key list duplicated every EN key in
 * first load, ~495 B gz) from EN and the lazy packs in
 * js/shared/i18n_packs/. English stays eager as the universal
 * fallback; the other 24 packs load on demand, so first load no
 * longer ships every language. PACK_META (translated-key count +
 * greeting per pack) keeps coverage and the language picker honest
 * without loading every pack. EN and the pack files are the source
 * of truth; editing one without regenerating fails --check loudly.
 *
 * Usage: node scripts/generate_i18n_meta.mjs [--check]
 */
import { readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const shared = join(root, 'mainfiles', 'frontend', 'js', 'shared');
const cataloguePath = join(shared, 'i18n_catalogue.js');
const { EN } = await import(cataloguePath);

const keys = Object.keys(EN);
const meta = { en: { translated: keys.length, greeting: EN.greeting || '' } };
for (const file of readdirSync(join(shared, 'i18n_packs')).sort()) {
  if (!file.endsWith('.js')) continue;
  const code = file.slice(0, -3);
  const pack = (await import(join(shared, 'i18n_packs', file))).default;
  meta[code] = {
    translated: keys.filter((k) => pack[k]).length,
    greeting: pack.greeting || '',
  };
}
// Registry order (en, full scheduled, core scheduled, ar, es) is the
// picker's order; keep PACK_META in that order, not alphabetical.
const ORDER = ['en', 'hi', 'bn', 'ta', 'te', 'mr', 'gu', 'kn', 'ml', 'pa',
  'or', 'as', 'ur', 'sa', 'ne', 'sd', 'kok', 'mai', 'doi', 'sat', 'ks',
  'mni', 'brx', 'ar', 'es'];
const ordered = {};
for (const code of ORDER) {
  if (!meta[code]) throw new Error(`missing pack: ${code}`);
  ordered[code] = meta[code];
}
for (const code of Object.keys(meta)) {
  if (!ordered[code]) throw new Error(`pack not in registry order: ${code}`);
}

const header = `/**
 * Sangam string catalogue, eager part (P9-I18N; P51-PERF-MOBILE
 * lazy split). English is the source catalogue and the universal
 * fallback, so it stays in the first-load graph; every other pack
 * (hi/bn/ta/te/mr/gu/kn/ml/pa/or/as/ur full; sa/ne/sd/kok/mai/doi/
 * sat/ks/mni/brx core; ar/es legacy core) lives in
 * ./i18n_packs/<code>.js and loads on demand when that language is
 * chosen — first load no longer ships 24 packs nobody picked.
 * PACK_META carries each pack's translated-key count and greeting
 * so coverage and the language picker stay honest without loading
 * every pack; regenerate with scripts/generate_i18n_meta.mjs after
 * editing any pack (its --check pins this file to the packs).
 */`;
const enBody = Object.entries(EN)
  .map(([k, v]) => `  ${JSON.stringify(k)}: ${JSON.stringify(v)},`).join('\n');
const body = `${header}
export const EN = {
${enBody}
};

export const CATALOGUE_KEYS = Object.keys(EN);

export const PACK_META = ${JSON.stringify(ordered, null, 2)};
`;

if (process.argv.includes('--check')) {
  if (readFileSync(cataloguePath, 'utf8') !== body) {
    console.error('i18n_catalogue.js is stale; run scripts/generate_i18n_meta.mjs');
    process.exit(1);
  }
  console.log('i18n catalogue meta up to date');
} else {
  writeFileSync(cataloguePath, body);
  console.log(`wrote ${cataloguePath}`);
}
