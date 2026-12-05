/* Native operating points: live acceptance grid and immutable captured states. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id), dialog = $('operating-points-panel');
  $('op-plot-navigation-host').innerHTML = BobSimResultPlot.navigation({prefix:'op-plot',selectId:'op-speed',labelId:'op-speed-label',label:'Speed'});
  let run = null, speed = null, selected = null, viewer = null, request = 0, poll = null, mode = '2d';
  let context = null, epoch = 0, view = 'results', sources = [], loading = false;
  let summary = null, summaryRun = null, summaryRequest = 0;
  const esc = value => String(value).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const number = value => Number.isFinite(value) ? value.toLocaleString(undefined, {maximumSignificantDigits: 4}) : '—';
  async function api(path, body) {
    const response = await fetch(`/api/operating-points${path}`, body === undefined ? {} : {
      method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});
    const data = await response.json();
    if (!response.ok || data.error) throw new Error(data.error || response.statusText);
    return data;
  }
  function error(e) { $(view === 'settings' ? 'op-settings-status' : 'op-status').textContent = e.message; }
  function options(id, items, value) {
    $(id).innerHTML = items.map(x => `<option value="${esc(x.id)}">${esc(x.label)}</option>`).join('');
    if (items.some(x => String(x.id) === String(value))) $(id).value = value;
  }
  function preference() {
    try {return JSON.parse(sessionStorage.getItem('bobsim-ymd-results:'+context?.id)||'{}')||{};}catch(_) {return {};}
  }
  function remember() {
    if(!context)return;
    try {sessionStorage.setItem('bobsim-ymd-results:'+context.id,JSON.stringify({run:run?.id,speed,mode}));}catch(_) {}
  }
  async function catalog() {
    const version = epoch;
    const data = await api('');
    if(version !== epoch) return {sources:[], runs:[]};
    sources = data.sources;
    data.runs = data.runs.filter(r => context?.operating_points?.run_ids?.includes(r.id));
    if (!data.sources.length) error(new Error('No compiled DAE model registered.'));
    return data;
  }
  const plot = new window.BobSimOperatingPlot.Plot($('op-plot'), point => {
    speed = point.speed;summary?.setCondition(speed);remember();
    select(point.beta_deg, point.steering_deg).catch(error);
  });
  function render() {
    if (!run?.cells) return;
    const active = run.status === 'running';
    const settingsFields = $('op-settings-form').querySelector('fieldset');
    if (settingsFields) settingsFields.disabled = active;
    const accepted = Object.values(run.cells).filter(c => c.accepted).length;
    $('op-status').textContent = `${accepted}/${run.speeds.length * 117} points · ${run.status}${run.wall_s ? ` · ${run.wall_s.toFixed(1)} s` : ''}${run.error ? ` · ${run.error}` : ''}`;
    if(view==='results' && $('study-result-status'))$('study-result-status').textContent=$('op-status').textContent;
    $('op-validation').textContent = `${run.label}. ${run.validation} Acceptance: DAE residual and physical constraints. Transient validation is separate.`;
    $('op-plot-navigation-host').hidden = view === 'settings' || mode === '3d';
    const exportButton=document.querySelector('[data-study-action="report-export"]');
    if(exportButton && view==='results')exportButton.disabled=active || !BobSimOperatingPlot.accepted(run.cells).length;
    $('op-plot-home').hidden = mode !== '3d';
    $('op-view-2d').setAttribute('aria-pressed', String(mode === '2d'));
    $('op-view-3d').setAttribute('aria-pressed', String(mode === '3d'));
    if (active) $('op-progress').open = true;
    else if (render.wasActive) $('op-progress').open = false;
    render.wasActive = active;
    options('op-speed', run.speeds.map(v => ({id:v, label:`${v} m/s`})), speed);
    speed = Number($('op-speed').value);
    $('op-speed').disabled = !run.speeds.length;
    BobSimResultPlot.position(dialog,'op-plot',run.speeds.indexOf(speed),run.speeds.length);
    let html = '<table class="op-grid"><caption>Sideslip β (rows) × steering command (columns), degrees</caption><thead><tr><th scope="col">β / δ</th>';
    for(let d=-30; d<=30; d+=5) html += `<th scope="col">${d}°</th>`;
    html += '</tr></thead><tbody>';
    for(let b=-4; b<=4; b++) {
      html += `<tr><th scope="row">${b}°</th>`;
      for(let d=-30; d<=30; d+=5) {
        const c = run.cells[`${speed}/${b}/${d}`], ok = c?.accepted === true;
        const percent = ok ? 100 : Math.min(95, Math.max(0, Math.round(c?.percent || 0)));
        const label = ok ? 'accepted' : active ? c ? 'solving / retry pending' : 'queued' : 'unresolved';
        const chosen = selected && selected.speed === speed && selected.beta === b && selected.steering === d;
        html += `<td><button type="button" data-beta="${b}" data-steering="${d}" class="op-cell ${ok?'accepted':''} ${chosen?'selected':''}" ${ok?'':'disabled'} aria-pressed="${Boolean(chosen)}" title="β ${b}°, steering ${d}°: ${label}" aria-label="β ${b}°, steering ${d}°: ${percent}% ${label}">${percent}%<small>${ok?'✓':active?'':'×'}</small></button></td>`;
      }
      html += '</tr>';
    }
    $('op-grid').innerHTML = html + '</tbody></table>';
    plot.draw({cells:run.cells, speed, mode, selected});
    $('op-plot-hint').textContent = mode === '2d'
      ? 'Dashed: constant steering · Solid: constant sideslip.'
      : 'Color: velocity.';
  }
  async function refresh(id) {
    const version = epoch;
    const data = await api(`/status?id=${encodeURIComponent(id)}`);
    if (version !== epoch || (run && id !== run.id)) return;
    run = data; render();
    if(view==='results' && !['queued','running'].includes(run.status) && summaryRun!==id)await loadSummary(id);
    window.BobSimStudies?.updateRunState();
    if (run.status === 'running' && !dialog.hidden) poll = setTimeout(() => refresh(id).catch(error), 400);
  }
  async function loadSummary(id) {
    const version=epoch,request=++summaryRequest,host=$('op-result-summary');summaryRun=id;host.textContent='Loading result values…';
    try {
      const response=await fetch('/api/studies/report',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:context.id,batch:id,run_kind:'native',action:'results',scope:'summary'})});
      const data=await response.json();if(!response.ok||data.error)throw Error(data.error||response.statusText);
      if(version!==epoch||request!==summaryRequest||run?.id!==id||dialog.hidden)return;
      summary=BobSimResultSummary.mount(host,data.cases,id,{detailsHost:$('op-result-details'),condition:speed,externalCondition:true,onCondition:value=>{
        if(run.speeds.includes(Number(value))){speed=Number(value);resetPoint();render();remember();}
      }});
      $('op-result-details').insertAdjacentHTML('afterbegin',BobSimResultPlot.definition(data.cases[0]?.results.views[0]));
    } catch(e){if(version===epoch&&request===summaryRequest&&run?.id===id){host.textContent='Result values unavailable: '+e.message;summaryRun=null;}}
  }
  function resetPoint() {
    ++request; selected = null;
    dialog.querySelector('.op-inspector').hidden = true;
    dialog.querySelector('.op-workspace').classList.remove('has-selection');
    $('op-point-title').textContent = 'Vehicle state'; $('op-metrics').textContent = 'No point selected.';
    $('op-state').textContent = ''; $('op-download').disabled = true;
    $('op-geometry-note').textContent = '';
    if (viewer) { viewer.scene = null; viewer.gl.clear(viewer.gl.COLOR_BUFFER_BIT | viewer.gl.DEPTH_BUFFER_BIT); }
  }
  async function load(id) {
    const saved=preference();
    clearTimeout(poll); resetPoint();summary=null;summaryRun=null;$('op-result-summary').textContent='';$('op-result-details').textContent='';
    run = {id}; speed = saved.run===id?saved.speed:null; await refresh(id);remember();
  }
  function stateTable() {
    if (!selected?.payload) return;
    const query = $('op-filter').value.toLowerCase(), payload = selected.payload;
    let html = '';
    for (const [key, label] of [['state','States'],['derivatives','State derivatives'],['algebraic','Algebraic variables'],['inputs','Controls'],['signals','Captured geometry']]) {
      const entries = Object.entries(payload[key]).filter(([name]) => name.toLowerCase().includes(query));
      if (!entries.length) continue;
      html += `<details ${key === 'state' || query ? 'open' : ''}><summary>${label} (${entries.length})</summary><table><tbody>`;
      for(const [name,value] of entries) html += `<tr><th scope="row">${esc(name)}</th><td>${number(value)}</td></tr>`;
      html += '</tbody></table></details>';
    }
    $('op-state').innerHTML = html || 'No matching variables.';
  }
  async function select(beta, steering) {
    resetPoint();
    const version = ++request, id = run.id, chosenSpeed = speed;
    dialog.querySelector('.op-inspector').hidden = false;
    dialog.querySelector('.op-workspace').classList.add('has-selection');
    $('op-point-title').textContent = 'Loading vehicle state…';
    let payload;
    try {
      payload = await api(`/point?id=${encodeURIComponent(id)}&speed=${speed}&beta=${beta}&steering=${steering}`);
    } catch(e) {
      if(version !== request) return;
      resetPoint(); render(); throw e;
    }
    if (version !== request || id !== run.id || chosenSpeed !== speed) return;
    selected = {speed, beta, steering, payload};
    const r = payload.row;
    const differential=typeof r.locked==='boolean'?(r.locked?'Locked':'Sliding'):'Not recorded';
    const residual=Number.isFinite(r.residual_max)?r.residual_max.toExponential(2):'Not recorded';
    $('op-point-title').textContent = `${speed} m/s · β ${beta}° · steering ${steering}°`;
    $('op-metrics').innerHTML = `<dl><dt>Lateral acceleration</dt><dd>${number(r.ay)} m/s²</dd><dt>Yaw moment demand</dt><dd>${number(r.yaw_moment_Nm)} N·m</dd><dt>Differential</dt><dd>${differential}</dd>${['FL','FR','RL','RR'].map(c=>`<dt>${c} tire load</dt><dd>${number(r.outputs['Fz_'+c])} N</dd>`).join('')}</dl><details><summary>Solver diagnostics</summary><dl><dt>DAE residual</dt><dd>${residual}</dd></dl></details>`;
    stateTable(); render(); $('op-download').disabled = false;
    try {
      viewer ||= new window.BobVis.Viewer($('op-canvas'));
      const bytes = Uint8Array.from(atob(payload.scene.buffer), c => c.charCodeAt(0));
      viewer.load(new window.BobVis.Scene(payload.scene.header, bytes.buffer)); viewer.playing = false;
      $('op-geometry-note').textContent = `Exact captured MBD frames · ${payload.scene.header.points.length} points · ${payload.missing_geometry.length ? `unavailable geometry omitted: ${payload.missing_geometry.join(', ')}` : 'all requested geometry available'}. This is a held operating point, not a playback trajectory.`;
    } catch(e) { $('op-geometry-note').textContent = `State loaded; geometry viewer unavailable: ${e.message}`; }
    if (innerWidth < 900) dialog.querySelector('.op-inspector').scrollIntoView({behavior:'smooth', block:'start'});
  }
  async function mount(study, presentation = {}) {
    view=presentation.view || 'results';
    dialog.hidden = false;
    dialog.classList.toggle('analysis-shell', view === 'settings');
    $('op-title').hidden = view === 'results';
    $('op-title').textContent = 'YMD';
    $('op-status').hidden=view==='settings';
    dialog.querySelector('.op-provenance').hidden=view==='settings';
    for(const selector of ['#op-result-summary','#op-result-details','#op-plot-navigation-host','.op-results-toolbar','.op-workspace','#op-progress','#op-status'])dialog.querySelector(selector).hidden=view==='settings';
    dialog.querySelector('.op-head').hidden=view==='results';
    dialog.querySelector('.op-result-workspace').hidden=view==='settings';
    $('op-generation').hidden=view!=='settings';
    $('op-results-link').hidden=true;
    if (view !== 'settings' && context?.id === study.id && !loading && $('op-settings-form').hasChildNodes()) {
      context = study;
      await catalog();
      if(presentation.runId && presentation.runId!==run?.id)await load(presentation.runId);
      else if (run?.id) { clearTimeout(poll); await refresh(run.id); }
      window.BobSimStudies?.updateRunState();
      return;
    }
    const version = ++epoch;
    clearTimeout(poll); resetPoint(); run = null; context = study; loading = true;
    window.BobSimStudies?.updateRunState();
    $('op-grid').textContent = ''; plot.draw({cells:{}, speed:null, mode, selected:null});
    $('op-status').textContent = 'No saved results.';
    $('op-validation').textContent = 'Uses a registered compiled vehicle. Editing a study vehicle does not change this calibration.';
    let data;
    try { data = await catalog(); }
    finally { if (version === epoch) loading = false; }
    if(version !== epoch) return;
    const saved=preference();
    mode=saved.mode==='3d'?'3d':'2d';
    $('op-settings-form').innerHTML = BobSimForms.context([['Vehicle scope','Registered compiled vehicle · Study variants not applied']])+BobSimForms.analysis(BobSimNativeYmd.fields(study.operating_points, sources));
    if(view!=='settings' && data.runs.length) await load(data.runs.some(r=>r.id===presentation.runId)?presentation.runId:data.runs.some(r=>r.id===saved.run)?saved.run:data.runs[0].id);
    window.BobSimStudies?.updateRunState();
  }
  let saving = Promise.resolve();
  function save() {
    saving = saving.catch(() => {}).then(saveNow);
    return saving;
  }
  async function saveNow() {
    if(!context || dialog.hidden || view!=='settings' || run?.status==='running' || !$('op-source')?.value) return;
    const settings = BobSimNativeYmd.settings(BobSimForms.values($('op-settings-form'), {reportInvalid: true}));
    $('op-settings-status').textContent = 'Saved';
    if(context.operating_points && Object.keys(settings).every(k => JSON.stringify(settings[k]) === JSON.stringify(context.operating_points[k]))) return;
    const response = await fetch('/api/studies', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({
      action:'operating-settings', id:context.id, ...settings})});
    const data = await response.json();
    if(!response.ok || data.error) throw Error(data.error || response.statusText);
    context = data;
    $('op-settings-status').textContent = 'Saved';
  }
  window.BobSimOperatingPoints = {
    mount, save,
    selectedRun: () => run?.id,
    progressState: studyId => context?.id===studyId && run?.cells ? run : null,
    selectRun: async id => {await catalog();await load(id);},
    hide: () => {dialog.hidden = true; clearTimeout(poll); ++request;++summaryRequest;summaryRun=null;},
    active: () => !dialog.hidden,
    running: () => run?.status === 'running',
  };
  const linkedRun = new URLSearchParams(location.search).get('operating_points');
  if(linkedRun) window.addEventListener('load', () => {
    const timer = setInterval(() => {
      const start = $('start-active-btn');
      if(start && !start.disabled && window.BobSimStudies) {
        clearInterval(timer); start.click();
        window.BobSimStudies.openOperatingRun(linkedRun).catch(error);
      }
    }, 200);
    setTimeout(() => clearInterval(timer), 30000);
  });
  $('op-settings-form').onclick = event => { BobSimForms.editList(event); };
  $('op-settings-form').onchange = () => save().catch(error);
  $('op-settings-form').onsubmit = event => {event.preventDefault();save().catch(error);};
  $('op-speed').onchange = () => {speed = Number($('op-speed').value); summary?.setCondition(speed);resetPoint(); render();remember();};
  for(const [id,delta] of [['op-plot-prev',-1],['op-plot-next',1]])$(id).onclick=()=>{
    $('op-speed').selectedIndex+=delta;$('op-speed').onchange();
  };
  $('op-grid').onclick = e => {const cell = e.target.closest('[data-beta]'); if(cell && !cell.disabled) select(Number(cell.dataset.beta),Number(cell.dataset.steering)).catch(error);};
  $('op-view-2d').onclick = () => {mode = '2d'; render();remember();};
  $('op-view-3d').onclick = () => {mode = '3d'; render();remember();};
  $('op-plot-home').onclick = () => plot.reset();
  $('op-inspector-close').onclick = () => {resetPoint(); render();remember();};
  $('op-filter').oninput = stateTable;
  dialog.querySelectorAll('[data-op-camera]').forEach(b => b.onclick = () => viewer?.resetView(b.dataset.opCamera));
  $('op-download').onclick = () => {
    if(!selected?.payload) return;
    const payload = {...selected.payload}; delete payload.scene;
    const url = URL.createObjectURL(new Blob([JSON.stringify(payload,null,2)],{type:'application/json'}));
    const a = document.createElement('a'); a.href = url; a.download = `ymd-v${selected.speed}-b${selected.beta}-d${selected.steering}.json`; a.click(); setTimeout(()=>URL.revokeObjectURL(url),1000);
  };
  function frame(t) {if(!dialog.hidden && viewer?.scene) viewer.tick(t); requestAnimationFrame(frame);}
  requestAnimationFrame(frame);
})();
