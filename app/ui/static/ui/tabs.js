/* Native buttons with the standard ARIA tabs keyboard interaction. */
(() => {
  'use strict';

  function mount(root, {selected, onChange = () => {}} = {}) {
    const tabs = [...root.querySelectorAll('[role="tab"]')];
    function select(value, focus = false) {
      const chosen = tabs.find(tab => tab.dataset.tab === value) || tabs[0];
      if (!chosen) return;
      for (const tab of tabs) {
        const active = tab === chosen;
        tab.setAttribute('aria-selected', String(active));
        tab.tabIndex = active ? 0 : -1;
        const panel = root.querySelector(`#${tab.getAttribute('aria-controls')}`);
        if (panel) panel.hidden = !active;
      }
      if (focus) chosen.focus();
      onChange(chosen.dataset.tab);
    }
    for (const [index, tab] of tabs.entries()) {
      tab.onclick = () => select(tab.dataset.tab);
      tab.onkeydown = event => {
        const next = {ArrowRight: (index + 1) % tabs.length,
          ArrowLeft: (index + tabs.length - 1) % tabs.length,
          Home: 0, End: tabs.length - 1}[event.key];
        if (next === undefined) return;
        event.preventDefault();
        select(tabs[next].dataset.tab, true);
      };
    }
    select(selected);
    return {select};
  }

  globalThis.BobSimTabs = Object.freeze({mount});
})();
