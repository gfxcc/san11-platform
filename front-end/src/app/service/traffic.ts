// Keep queries, fragments, account names and private identifiers off the wire.
export function publicPage(url: string): string {
  const path = url.split(/[?#;]/, 1)[0];
  if (/^\/categories\/[1-4](\/packages\/[1-9]\d{0,6})?$/.test(path)) return path;
  if (path === '/search') return path;
  if (path === '/discussion' || path.includes('/threads/')) return '/discussion';
  if (path === '/articles' || path.startsWith('/articles/')) return '/articles';
  return '/other';
}

export function countNavigation(url: string): void {
  try {
    if (location.origin !== 'https://san11pk.org' || navigator.doNotTrack === '1'
      || (navigator as Navigator & {globalPrivacyControl?: boolean}).globalPrivacyControl
      || localStorage.getItem('san11-traffic-off') === '1') return;
    void fetch('/_traffic/view', {
      method: 'POST', body: publicPage(url), credentials: 'omit', referrerPolicy: 'no-referrer',
      keepalive: true, redirect: 'error'
    }).catch(() => {});
  } catch {
    // Storage and network restrictions must never interrupt navigation.
  }
}
