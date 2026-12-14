/**
 * SG-0150: shell-wide offline indicator.
 *
 * The banner lives in the app shell (index.html #offlineBanner) so it is
 * visible on every tab, not just Chat. It reflects the browser's own
 * connectivity (online/offline events + initial state); per-workspace
 * provider/routing labels (Chat picker, Models, Research) are unchanged.
 *
 * P12-UI5: when Sangam is served from this computer (localhost), losing
 * the internet does NOT make the server unreachable — documents,
 * posters, spreadsheets and local models still work; only online
 * providers pause. Say that plainly instead of alarming the user. The
 * translated catalogue copy stays for the phone/LAN case, where losing
 * Wi-Fi really does cut the connection to Sangam.
 */
export function initOfflineBanner() {
  const onThisComputer = ['localhost', '127.0.0.1', '::1'].includes(location.hostname);
  const updateOfflineBanner = () => {
    const banner = document.getElementById('offlineBanner');
    if (!banner) return;
    if (onThisComputer && !banner.dataset.localCopy) {
      banner.dataset.localCopy = '1';
      banner.removeAttribute('data-i18n');
      banner.textContent = 'You are offline — online AI providers cannot be reached. '
        + 'Everything on this computer still works.';
    }
    banner.hidden = navigator.onLine !== false;
  };
  window.addEventListener('online', updateOfflineBanner);
  window.addEventListener('offline', updateOfflineBanner);
  updateOfflineBanner();
  return updateOfflineBanner;
}
