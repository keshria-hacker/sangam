// Artifact id validators, light on purpose (P38 seam): first-load
// modules (chat message view, tabs) need only these two checks, so
// they must not drag artifact_preview.js — and its tweaks.js
// diagram manifests — into the first-load graph. artifact_preview
// re-exports these identical functions for its lazy callers.
export function validArtifactId(id) {
  return typeof id === 'string' && /^art-[a-f0-9]{12}$/.test(id);
}

export function validArtifactRevisionId(id) {
  return typeof id === 'string' && /^ver-[a-zA-Z0-9-]{1,60}$/.test(id);
}
