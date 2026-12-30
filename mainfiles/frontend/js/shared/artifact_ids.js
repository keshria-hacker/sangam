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

// SAFE-0 blind-approval: a preview frame must not silently become
// another site inside Sangam's chrome. CSP kills form/base/frame
// navigation, the guard script blocks link/form/open navigation,
// and guardArtifactFrame replaces the frame with a plain notice if
// it ever loads a second document.
export const ARTIFACT_FRAME_CSP =
  "form-action 'none'; base-uri 'none'; frame-src 'none'; object-src 'none'";
export function artifactGuardScript() {
  return `<script>(function(){var b=function(){try{parent.postMessage(`
    + `{__sangam_artifact_nav_blocked:true},'*')}catch(e){}};`
    + `document.addEventListener('click',function(e){var a=e.target.closest`
    + `&&e.target.closest('a[href]');if(a&&!(a.getAttribute('href')||'')`
    + `.startsWith('#')){e.preventDefault();b()}},true);`
    + `document.addEventListener('submit',function(e){e.preventDefault();b()},true);`
    + `window.open=function(){b();return null}})();<\/script>`;
}
