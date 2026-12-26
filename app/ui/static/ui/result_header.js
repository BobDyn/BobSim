/* Shared result selection and document actions; callers own state and events. */
(() => {
  'use strict';
  const esc = BobSimForms.escape;
  const choices = (items, value) => items.map(([id, label]) =>
    `<option value="${esc(id)}" ${id === value ? 'selected' : ''}>${esc(label)}</option>`).join('');
  // A simulation change must never choose a different experiment implicitly.
  function selection(entries, {runId, type, fallbackRunId} = {}) {
    const chronological=[...entries].sort((a,b)=>(a.created||0)-(b.created||0));
    const selected = entries.find(r=>r.id === runId) || entries.find(r=>r.id === fallbackRunId)
      || chronological.filter(r=>!type || r.workflow_ids.includes(type)).at(-1) || chronological.at(-1);
    return {selected, type:type || selected?.workflow_ids[0] || '',
      available:Boolean(selected && (!type || selected.workflow_ids.includes(type)))};
  }
  function render({types, type, analyses, analysis, runs, savedRuns = [], selected, selectedResult, status, reportAvailable=true}) {
    return `<header class="study-result-header"><div class="study-results-heading"><h2>Results</h2><div class="study-results-actions">
      <button type="button" data-study-action="result-library">Manage runs</button>
      ${selected ? `<details class="study-menu study-result-export"><summary>Export</summary><div>
        <button type="button" data-study-action="result-export" ${['queued','running'].includes(selected.status)?'disabled':''}>Archive package</button>
        <button type="button" data-study-action="report-export" ${!reportAvailable || ['queued','running'].includes(selected.status)?'disabled':''}>Report PDF</button></div></details>` : ''}</div></div>
      <div class="study-toolbar study-result-selection ${analyses.length > 1 ? 'has-analysis' : ''}">
        <label>Result set<select id="study-result-run" ${savedRuns.length?'':'disabled'}>${choices(savedRuns.map(r=>[r.id,r.selector_label+(r.created?' · '+new Date(r.created*1000).toLocaleString():'')]),selected?.id)||'<option>No saved runs</option>'}</select></label>
        <label>Simulation<select id="study-result-type">${choices(types.length?types:[['','No simulations']],type)}</select></label>
        ${selected ? `<label ${runs.length===1?'class="study-single-result"':''}>Vehicle${runs.length===1?`<span class="study-result-value">${esc(runs[0].selector_label)}</span>`:''}<select ${runs.length===1?'hidden':''} id="study-result-variant" ${runs.length>1?'':'disabled'}>${runs.length?choices(runs.map(r=>[r.id,r.selector_label]),selectedResult):'<option>No completed results</option>'}</select></label>` : ''}
        ${analyses.length ? `<label ${analyses.length === 1 ? 'hidden' : ''}>Analysis<select id="study-compare-analysis">${choices(analyses.map(a=>[a.id,a.name]),analysis)}</select></label>` : ''}
      </div><div class="study-result-context"><span>Archived configuration${selected?.kind==='native'?' · Separate compiled vehicle':''}</span>${selected ? `<span id="study-result-status" role="status" class="study-result-status ${selected.status==='failed'?'study-error':''}">${esc(status)}</span>` : ''}</div>${selected?.description ? `<p class="study-result-description">${esc(selected.description)}</p>` : ''}</header>`;
  }
  window.BobSimResultHeader = Object.freeze({render, selection});
})();
