/* Shared plot navigation; result adapters own selection, data and rendering. */
(() => {
  'use strict';
  const esc = BobSimForms.escape;
  function navigation({prefix, selectId, labelId = prefix + '-label', label = 'View'}) {
    return `<div class="study-plot-navigation" id="${esc(prefix)}-navigation">
      <button type="button" id="${esc(prefix)}-prev" aria-label="Previous plot" disabled>←</button>
      <label id="${esc(labelId)}">${esc(label)}<select id="${esc(selectId)}" disabled><option>Loading results…</option></select></label>
      <button type="button" id="${esc(prefix)}-next" aria-label="Next plot" disabled>→</button>
      <span id="${esc(prefix)}-position"></span></div>`;
  }
  function position(root, prefix, index, count) {
    root.querySelector('#' + prefix + '-prev').disabled = index <= 0;
    root.querySelector('#' + prefix + '-next').disabled = index < 0 || index >= count - 1;
    root.querySelector('#' + prefix + '-position').textContent = count ? `${index + 1} / ${count}` : '';
  }
  function definition(view) {
    if(!view?.definition?.description)return '';
    return `<details class="result-view-definition"><summary>Quantity definition</summary><p>${esc(view.definition.description)}</p></details>`;
  }
  function fitHeight(element) {
    const scrollHost=element.closest?.('[data-results-scroll]');
    if(!scrollHost || !element.isConnected)return;
    const expanded=document.fullscreenElement?.contains(element);
    const top=element.getBoundingClientRect().top+(expanded?0:scrollHost.scrollTop);
    const height=Math.max(220,Math.min(expanded?innerHeight:600,innerHeight-top-40));
    if(Math.abs(parseFloat(element.style.height)-height)>0.5 || !element.style.height)element.style.height=height+'px';
  }
  window.BobSimResultPlot = Object.freeze({navigation, position, definition, fitHeight});
})();
