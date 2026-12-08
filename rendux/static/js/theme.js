/* RendUX Theme Manager
   Reads/writes data-theme on <html> and persists preference to localStorage.
   theme-init.js (loaded in <head>) applies the initial theme before first paint.
   Buttons opt in with data-rx-action="theme" data-rx-theme="<id>"; rendux.js
   delegates the click to RendUX.setTheme. */

(function () {
  var STORAGE_KEY = 'rx-theme';

  function systemDark() {
    try { return window.matchMedia('(prefers-color-scheme: dark)').matches; } catch (e) { return false; }
  }

  function resolve(preference) {
    if (preference === 'system') {
      return systemDark() ? 'dark' : 'light';
    }
    return preference;
  }

  function applyTheme(preference) {
    var theme = resolve(preference);
    document.documentElement.dataset.theme = theme;
    document.documentElement.dataset.themePreference = preference;
    updateSwitcherUI(preference);
  }

  function updateSwitcherUI(preference) {
    document.querySelectorAll('[data-theme-btn]').forEach(function (btn) {
      btn.classList.toggle('active', btn.dataset.themeBtn === preference);
      btn.setAttribute('aria-pressed', btn.dataset.themeBtn === preference ? 'true' : 'false');
    });
  }

  window.RendUX = window.RendUX || {};

  window.RendUX.setTheme = function (preference) {
    try { localStorage.setItem(STORAGE_KEY, preference); } catch (e) { /* storage blocked */ }
    applyTheme(preference);
  };

  window.RendUX.getTheme = function () {
    try { return localStorage.getItem(STORAGE_KEY) || 'system'; } catch (e) { return 'system'; }
  };

  window.RendUX.resolveTheme = resolve;

  /* Sync UI once DOM is ready */
  document.addEventListener('DOMContentLoaded', function () {
    updateSwitcherUI(window.RendUX.getTheme());
  });

  /* Follow system changes when preference is "system" */
  try {
    window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', function () {
      if (window.RendUX.getTheme() === 'system') {
        applyTheme('system');
      }
    });
  } catch (e) { /* old browser */ }
})();
