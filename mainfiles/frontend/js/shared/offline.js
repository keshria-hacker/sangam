/**
 * SG-0150: shell-wide offline indicator.
 *
 * The banner lives in the app shell (index.html #offlineBanner) so it is
 * visible on every tab, not just Chat. It reflects the browser's own
 * connectivity (online/offline events + initial state); per-workspace
 * provider/routing labels (Chat picker, Models, Research) are unchanged.
 */
export function initOfflineBanner() {
  const updateOfflineBanner = () => {
    const banner = document.getElementById('offlineBanner');
    if (!banner) return;
    banner.hidden = navigator.onLine !== false;
  };
  window.addEventListener('online', updateOfflineBanner);
  window.addEventListener('offline', updateOfflineBanner);
  updateOfflineBanner();
  return updateOfflineBanner;
}
