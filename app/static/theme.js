/* Apply the saved palette before the first paint, including native controls. */
(() => {
  let dark = true;
  try { dark = localStorage.getItem('bobsim-theme') !== 'light'; } catch { /* Storage may be unavailable. */ }
  function apply(value, persist = true) {
    dark = Boolean(value);
    document.documentElement.dataset.theme = dark ? 'dark' : 'light';
    document.body?.classList.toggle('dark', dark);
    if (persist) {
      try { localStorage.setItem('bobsim-theme', dark ? 'dark' : 'light'); } catch { /* Keep the session preference. */ }
    }
  }
  window.BobSimTheme = {apply, get dark() { return dark; }};
  apply(dark, false);
})();
