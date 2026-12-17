/* Shared feedback for foreground requests; background polling opts out. */
(() => {
  const pending = new Map();
  let ticker = null;
  function render() {
    const panel = document.getElementById('app-activity');
    if (!panel) return;
    panel.hidden = pending.size === 0;
    if (!pending.size) return;
    const task = [...pending.values()].at(-1);
    const seconds = Math.floor((Date.now() - task.started) / 1000);
    panel.querySelector('[data-activity-label]').textContent = task.label;
    panel.querySelector('[data-activity-detail]').textContent = seconds >= 5
      ? `Still working · ${seconds}s` : pending.size > 1 ? `${pending.size} operations in progress` : '';
  }
  function begin(label = 'Working…') {
    const token = Symbol();
    pending.set(token, {label, started: Date.now()});
    if (!ticker) ticker = setInterval(render, 1000);
    render();
    return () => {
      pending.delete(token);
      if (!pending.size) { clearInterval(ticker); ticker = null; }
      render();
    };
  }
  function requestLabel(path, options) {
    let action = '';
    try { action = JSON.parse(options.body || '{}').action || ''; } catch {}
    if (/export/.test(action + path)) return 'Exporting report…';
    if (/save|patch|rename|settings/.test(action + path) || options.method === 'PATCH') return 'Saving changes…';
    if (/delete|remove/.test(action + path)) return 'Removing item…';
    if (/jobs|run|build/.test(path) && options.method === 'POST') return 'Starting job…';
    if (/reports|results|csv/.test(path)) return 'Loading results…';
    if (/config|simulations/.test(path)) return 'Loading workspace…';
    if (/visual/.test(path)) return 'Loading animation…';
    return options.method && options.method !== 'GET' ? 'Applying changes…' : 'Loading…';
  }
  window.BobSimActivity = {begin, requestLabel};
})();
