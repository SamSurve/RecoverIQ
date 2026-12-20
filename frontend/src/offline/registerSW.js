export function registerServiceWorker() {
  if (!import.meta.env.PROD) return;
  if (typeof window === 'undefined' || typeof navigator === 'undefined') return;
  if (!('serviceWorker' in navigator)) return;

  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch((err) => {
      // Non-fatal: app stays usable online if service worker registration is blocked.
      console.warn('RecoverIQ service worker registration skipped:', err?.message || err);
    });
  });
}
