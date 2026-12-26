/* Resolve the browser or saved preference before first paint. */
(() => {
  const media = window.matchMedia?.('(prefers-color-scheme: dark)');
  const key = 'bobsim-theme';
  let preference = 'browser';
  try {
    const saved = localStorage.getItem(key);
    if (saved === 'light' || saved === 'dark') preference = saved;
  } catch { /* Storage may be unavailable. */ }

  function render() {
    const dark = preference === 'browser' ? (media?.matches ?? true) : preference === 'dark';
    document.documentElement.dataset.theme = dark ? 'dark' : 'light';
    document.body?.classList.toggle('dark', dark);
    window.dispatchEvent(new Event('bobsim-palette'));
  }

  function setPreference(value) {
    preference = value;
    try {
      if (value === 'browser') localStorage.removeItem(key);
      else localStorage.setItem(key, value);
    } catch { /* Keep the session preference. */ }
    render();
  }

  window.BobSimTheme = {
    get dark() { return document.documentElement.dataset.theme === 'dark'; },
    get preference() { return preference; },
    apply(dark) { setPreference(dark ? 'dark' : 'light'); },
    followBrowser() { setPreference('browser'); },
  };
  media?.addEventListener('change', () => {
    if (preference === 'browser') render();
  });
  render();
})();
