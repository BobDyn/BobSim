/* Named result-set library. Archived data stays separate from editable study setup. */
(() => {
  'use strict';
  const esc = BobSimForms.escape;
  const dialog = document.createElement('dialog');
  dialog.className = 'simulation-picker study-run-library ui-controls';
  dialog.setAttribute('aria-labelledby', 'study-run-library-title');
  document.body.append(dialog);
  const picker = document.createElement('input');
  picker.type = 'file'; picker.accept = '.bobsim'; picker.hidden = true;
  document.body.append(picker);
  let studyId, entries = [], selected, onOpen, onChange, busy = false;
  const $ = selector => dialog.querySelector(selector);
  const current = () => entries.find(r => r.kind + ':' + r.id === selected);

  async function perform(task) {
    if (busy) return;
    busy = true; $('fieldset').disabled = true; $('[role="status"]').textContent = '';
    try { await task(); }
    catch (error) { $('[role="status"]').textContent = error.message; }
    finally { busy = false; $('fieldset').disabled = false; }
  }
  async function refresh() {
    entries = (await api('/api/studies/runs?id=' + studyId)).runs;
    if (!current()) selected = entries[0] ? entries[0].kind + ':' + entries[0].id : null;
    renderList();
  }
  function renderList() {
    const query = $('#study-run-search').value.toLowerCase();
    const visible = entries.filter(r =>
      [r.name, r.description, ...r.vehicles, ...r.analyses].join(' ').toLowerCase().includes(query)
    );
    if(!visible.some(r=>r.kind+':'+r.id===selected))selected=visible[0]?visible[0].kind+':'+visible[0].id:null;
    $('#study-run-list').innerHTML = visible.map(r => `<label class="study-run-choice"><input type="radio" name="result-set" value="${esc(r.kind + ':' + r.id)}" ${selected === r.kind + ':' + r.id ? 'checked' : ''}>
      <span><strong>${esc(r.selector_label)}</strong><small>${esc(r.vehicles.join(', '))} · ${esc(r.status)}</small>${r.description ? `<small>${esc(r.description)}</small>` : ''}</span></label>`).join('') || '<p>No matching saved runs.</p>';
    for (const input of dialog.querySelectorAll('[name="result-set"]')) input.onchange = () => {
      selected = input.value; renderDetails();
    };
    renderDetails();
  }
  function renderDetails() {
    const run = current();
    for (const action of ['open', 'save', 'export']) $(`[data-run-action="${action}"]`).disabled = !run ||
      (action !== 'open' && ['running', 'queued'].includes(run.status));
    $('#study-run-detail').innerHTML = run ? `${BobSimForms.field({key:'name', label:'Name', kind:'string', value:run.name, id:'study-run-name'})}
      ${BobSimForms.field({key:'description', label:'Description', kind:'string', value:run.description, id:'study-run-description'})}
      ${run.variants ? BobSimVariantSummary.table(run.variants) : `<dl><dt>Calibration</dt><dd>${esc(run.vehicles.join(' · '))}</dd></dl>`}
      <dl><dt>Analyses</dt><dd>${esc(run.analyses.join(' · '))}</dd></dl>
      <details><summary>Archived configuration</summary>${run.setups.map(s => `<h4>${esc(s.name)}</h4><pre>${esc(s.config)}</pre>`).join('')}
      <dl><dt>Configuration fingerprint</dt><dd><code>${esc(run.configuration)}</code></dd>${run.created ? `<dt>Recorded</dt><dd>${esc(new Date(run.created * 1000).toLocaleString())}</dd>` : ''}</dl></details>` : '<p>No saved runs in this study.</p>';
    if (run) { $('#study-run-name').maxLength = 180; $('#study-run-name').required = true; $('#study-run-description').maxLength = 4000; }
  }
  async function save() {
    const run = current();
    if (!run || ['queued', 'running'].includes(run.status)) return;
    if (!$('#study-run-name').reportValidity()) throw Error('Enter a run name.');
    const name = $('#study-run-name').value, description = $('#study-run-description').value;
    if (name === run.name && description === run.description) return;
    await api('/api/studies/runs', {method:'POST', headers:{'Content-Type':'application/json'},
      body:JSON.stringify({id:studyId, run_id:run.id, kind:run.kind, name, description})});
    await refresh();
    await onChange?.();
  }
  async function open(id, options = {}) {
    studyId = id; onOpen = options.onOpen; onChange = options.onChange; selected = options.selected;
    dialog.innerHTML = `<header class="simulation-picker-header"><h2 id="study-run-library-title">Saved runs</h2><button class="ghost-button" type="button" data-run-action="close" aria-label="Close saved runs">×</button></header>
      <fieldset><div class="study-run-tools"><input class="name-input" id="study-run-search" type="search" placeholder="Find configuration or run…" aria-label="Find saved runs"><button class="ghost-button" type="button" data-run-action="import">Import results</button></div>
      <div class="study-run-browser"><div id="study-run-list"></div><section id="study-run-detail"></section></div>
      <footer><button class="ghost-button" type="button" data-run-action="save">Save details</button><button class="ghost-button" type="button" data-run-action="export">Export results</button><button class="ghost-button" type="button" data-run-action="open">View results</button></footer></fieldset><p role="status"></p>`;
    $('#study-run-search').oninput = renderList;
    dialog.showModal(); await perform(refresh);
  }
  dialog.onclick = event => {
    const action = event.target.closest('[data-run-action]')?.dataset.runAction;
    if (action === 'close') { dialog.close(); return; }
    if (action === 'import') { picker.value = ''; picker.click(); return; }
    if (!action) return;
    perform(async () => {
      await save();
      const run = current();
      if (action === 'export') {
        const file = await api('/api/packages/export', {method:'POST', headers:{'Content-Type':'application/json'},
          body:JSON.stringify({kind:'run', id:studyId, run_id:run.id, run_kind:run.kind})});
        const link = document.createElement('a'); link.href = '/files/' + encodeURIComponent(file.path);
        link.download = file.filename; link.click();
      }
      if (action === 'open') { await onOpen(run); dialog.close(); }
    });
  };
  picker.onchange = () => {
    const file = picker.files[0]; if (!file) return;
    perform(async () => {
      const result = await api('/api/packages/import?study_id=' + studyId, {
        method:'POST', headers:{'Content-Type':'application/zip'}, body:file});
      selected = result.run_kind + ':' + result.run_id;
      $('#study-run-search').value='';
      await refresh();
      await onChange?.();
    });
  };
  window.BobSimStudyRuns = Object.freeze({open});
})();
