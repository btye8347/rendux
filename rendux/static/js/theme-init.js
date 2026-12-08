/* RendUX anti-FOUC theme bootstrap.
   Loaded synchronously in <head> (no inline script, so a strict CSP with
   script-src 'self' works). Applies the stored theme before first paint. */
(function () {
  var pref = 'system';
  try { pref = localStorage.getItem('rx-theme') || 'system'; } catch (e) { /* storage blocked */ }
  var dark = false;
  try { dark = window.matchMedia('(prefers-color-scheme: dark)').matches; } catch (e) { /* old browser */ }
  var theme = pref === 'system' ? (dark ? 'dark' : 'light') : pref;
  document.documentElement.dataset.theme = theme;
  document.documentElement.dataset.themePreference = pref;
})();
