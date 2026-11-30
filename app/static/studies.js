/* Vehicle studies own snapshots; the ordinary Setup editor remains independent. */
(() => {
  const dialog = document.getElementById('vehicle-studies');
  document.addEventListener('bobsim-theme-change', () => {
    if (state.view === 'study' && tab === 'results' && $('#study-report-pages')) perform(renderReport);
  });
  function wireStudySplitter() {
    const splitter = document.getElementById('study-splitter');
    const workspace = dialog.querySelector('.study-docked-workspace');
    if (!splitter || !workspace) return;
    const storageKey = 'bobsim-study-pane-width';
    let preferred = 250, width = 250, pointer = null, startX = 0, startWidth = 0;
    try {
      const saved = Number(localStorage.getItem(storageKey));
      if (Number.isFinite(saved) && saved > 0) preferred = saved;
    } catch (_) { /* Resizing remains available without persistent storage. */ }
    const apply = value => {
      if (!workspace.clientWidth) return;
      const maximum = Math.max(180, Math.min(640, workspace.clientWidth - 370));
      width = Math.max(180, Math.min(maximum, value));
      workspace.style.setProperty('--study-pane-width', `${width}px`);
      splitter.setAttribute('aria-valuenow', String(Math.round(width)));
      splitter.setAttribute('aria-valuemax', String(Math.round(maximum)));
    };
    const save = () => {
      preferred = width;
      try { localStorage.setItem(storageKey, String(width)); } catch (_) { /* Optional preference. */ }
    };
    const finish = event => {
      if (event.pointerId !== pointer) return;
      pointer = null;
      splitter.classList.remove('active');
      document.body.classList.remove('resizing-panes');
      if (splitter.hasPointerCapture(event.pointerId)) splitter.releasePointerCapture(event.pointerId);
      save();
    };
    splitter.addEventListener('pointerdown', event => {
      if (event.button !== 0 || pointer !== null) return;
      apply(preferred);
      startX = event.clientX; startWidth = width; pointer = event.pointerId;
      splitter.setPointerCapture(pointer);
      splitter.classList.add('active');
      document.body.classList.add('resizing-panes');
      event.preventDefault();
    });
    splitter.addEventListener('pointermove', event => {
      if (event.pointerId === pointer) apply(startWidth + event.clientX - startX);
    });
    for (const name of ['pointerup', 'pointercancel', 'lostpointercapture']) splitter.addEventListener(name, finish);
    splitter.addEventListener('keydown', event => {
      if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
      event.preventDefault();
      const step = event.shiftKey ? 48 : 16;
      apply(event.key === 'Home' ? 180 : event.key === 'End' ? 640 : width + (event.key === 'ArrowLeft' ? -step : step));
      save();
    });
    new ResizeObserver(() => apply(preferred)).observe(workspace);
    apply(preferred);
  }
  wireStudySplitter();

  let catalog, study, vehicleId, tab = 'vehicles', preview = null, comparison = null, polling = null;
  let resultSummary = null, resultBrowser = null;
  let dimensions = [], dirty = new Map(), selectedBatch = null, detailRequest = 0, reportRequest = 0, creating = false;
  let editingVehicle = null, simulationScope = null, docked = false, switchingEditor = false;
  const homes = new Map(), collapsedVehicles = new Set(), collapsedBranches = new Set();
  let resultChart=null;
  const disposeResultChart=()=>{resultChart?.dispose();resultChart=null;};
  const resultPreferences = new Map(), reportPreviews = new Map();
  let comparisonVehicles = [], resultType = '', resultAnalysis = '', resultView = 'plot';
  let resultTabs = null;
  let nativeProgress = null;
  let runReview=null,launchPending=false;
  const disposeRunReview=()=>{runReview?.dispose();runReview=null;};
  const runSelections=new Map();
  const nativeActive=()=>study?.result_sets?.find(r=>r.kind==='native'&&['queued','running'].includes(r.status));
  const executionActive=()=>Boolean(busy()||nativeActive());
  function runSelection(){
    if(!runSelections.has(study.id))runSelections.set(study.id,{vehicles:runCount()>0,native:Boolean(study.operating_points)});
    return runSelections.get(study.id);
  }
  const planIdentity=value=>JSON.stringify({analyses:value.analyses,vehicles:value.vehicles.map(v=>({id:v.id,name:v.name,changes:v.changes})),
    cases:value.run_plan,native:value.operating_points&&{source_id:value.operating_points.source_id,speeds:value.operating_points.speeds,workers:value.operating_points.workers}});
  function resultAnalyses() {
    const entries=new Map();
    for(const batch of study.batches)for(const analysis of batch.analyses)entries.set(analysis.id,analysis);
    if(study.operating_points)entries.set('native-ymd',{id:'native-ymd',name:'YMD',workflow_id:'ymd'});
    return [...entries.values()];
  }
  function resultsPreference() {
    const key='bobsim-results:'+study.id;
    if(!resultPreferences.has(key)) {
      let saved={};try {saved=JSON.parse(sessionStorage.getItem(key)||'{}')||{};}catch(_) {}
      resultPreferences.set(key,saved);
    }
    return resultPreferences.get(key);
  }
  function saveResultsPreference() {
    try {sessionStorage.setItem('bobsim-results:'+study.id,JSON.stringify(resultsPreference()));}catch(_) {}
  }
  function analysisPreference() {
    const prefs=resultsPreference();prefs.analyses ||= {};
    return prefs.analyses[selectedBatch+':'+resultAnalysis] ||= {}; // References belong to a run snapshot.
  }
  function nativeResults() {return tab==='results' && resultAnalysis==='native-ymd';}
  function mountWorkspace() {
    if(docked)return;
    docked=true;document.body.classList.add('study-docked');
    for(const id of ['setup-view','standard-view','run-log-menu']) {
      const node=document.getElementById(id), marker=document.createComment(id+' home');
      node.before(marker);homes.set(id,marker);
      (id==='run-log-menu'?$('#study-title').closest('.study-toolbar'):$('#study-editor')).append(node);
    }
  }
  async function saveEditors() {
    if(editingVehicle && state.dirtyVehicle && !await saveVehicleEdits({successMessage:'Study vehicle saved'}))throw Error('Check the vehicle inputs before continuing.');
    await saveSimulationEdits();
    await window.BobSimOperatingPoints?.save();
  }
  function editorView(view) {
    window.BobSimOperatingPoints?.hide();
    switchingEditor=true;
    try {setView(view);} finally {switchingEditor=false;}
    $('#study-body').hidden=view!=='study';
    if(view==='study')render();
  }
  async function leaveWorkspace(view) {
    if(launchPending)throw Error('Wait for the run request to finish before leaving Study.');
    await saveEditors();
    disposeRunReview();
    for(const [id,marker] of homes){marker.replaceWith(document.getElementById(id));}
    window.BobSimOperatingPoints?.hide();
    homes.clear();docked=false;editingVehicle=null;simulationScope=null;
    document.body.classList.remove('study-docked','study-library-open');
    state.selectedSimulationId=null;state.simModalOpen=false;
    state.simulationWorkspace=await savedSimulationWorkspace();
    setView(view);
  }
  async function showVehicle(id) {
    await saveEditors();
    if(state.dirtyVehicle)throw Error('Save your current vehicle before opening a study vehicle.');
    const payload=await api('/api/studies',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:study.id,vehicle_id:id,action:'load-setup'})});
    state.vehiclePayload=payload;acceptCleanVehiclePayload();state.vehiclePreviewFit=null;state.selectedVehicleSource='active';
    state.vehicleReadinessPending=true;
    refreshStatus().then(() => {
      if(state.vehiclePayload===payload) {renderTopbar();renderRunState();}
    }).catch(error=>{if(state.vehiclePayload===payload)$('#study-message').textContent=`Could not check vehicle readiness: ${error.message}`;});
    editingVehicle={studyId:study.id,vehicleId:id,name:study.vehicles.find(v=>v.id===id).name};
    vehicleId=id;tab='vehicles';renderSetup();editorView('setup');renderOutline();renderRunState();
  }
  const $ = selector => dialog.querySelector(selector);
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const options = (items, selected) => items.map(([id, name]) => `<option value="${esc(id)}" ${id === selected ? 'selected' : ''}>${esc(name)}</option>`).join('');
  const current = () => study?.vehicles.find(v => v.id === vehicleId) || study?.vehicles[0];
  const runCount = () => study?.run_count ?? 0;
  const busy = () => study?.batches.some(b => ['queued', 'running'].includes(b.status));
  async function post(action, extra = {}) {
    study = await api('/api/studies', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({id:study?.id, vehicle_id:vehicleId, action, ...extra})});
    preview = null; dirty.clear(); render();
  }
  async function selectVehicle(id) {
    vehicleId = id;
    study = await api('/api/studies?id=' + study.id + '&vehicle_id=' + id);
  }
  let sweepRequest = 0;
  let navigationPending = false;
  async function navigate(action) {
    if(navigationPending||launchPending) return;
    navigationPending=true;
    $('#study-editor').setAttribute('aria-busy','true');
    try {await perform(action);}
    finally {navigationPending=false;$('#study-editor').removeAttribute('aria-busy');}
  }
  async function perform(action) {
    const finish = window.BobSimActivity.begin('Updating study…');
    $('#study-message').textContent = 'Working…';
    try {await action(); $('#study-message').textContent = '';}
    catch (error) {$('#study-message').textContent = error.message;}
    finally {finish();}
  }
  function safeToLeave() {
    if (!dirty.size) return true;
    $('#study-message').textContent = 'Apply or discard your edits first.';
    return false;
  }
  async function open() {
    mountWorkspace();
    $('#study-message').textContent = 'Loading studies…';
    catalog = await api('/api/studies');
    if (study) study = await api('/api/studies?id=' + study.id + (vehicleId ? '&vehicle_id=' + vehicleId : ''));
    else if (catalog.studies.length) study = await api('/api/studies?id=' + catalog.studies[0].id);
    render(); $('#study-message').textContent = '';
    clearInterval(polling);
    polling = setInterval(pollStudy, 2500);
  }
  let refreshingStudy = false;
  async function pollStudy() {
    const nativeActive=study?.result_sets?.find(r=>r.kind==='native'&&['queued','running'].includes(r.status));
    if (!docked || (!busy()&&!nativeActive) || refreshingStudy) return;
    const identity = study.id;
    refreshingStudy = true;
    try {
      const updated = await api('/api/studies?id=' + identity + (vehicleId ? '&vehicle_id=' + vehicleId : ''), {activity:false});
      if (!docked || study.id !== identity) return;
      study = updated;
      if(nativeActive){
        const run=await api('/api/operating-points/status?id='+encodeURIComponent(nativeActive.id),{activity:false});
        if(study.id!==identity)return;
        nativeProgress={studyId:identity,run};
      }
      const jobs=await api('/api/jobs',{activity:false});
      state.status.jobs=jobs.jobs;renderRunLog();
      renderRunState();
      if (tab === 'results' && !$('#study-body').hidden) await renderResults(false);
    } catch (error) {$('#study-message').textContent = error.message;}
    finally {refreshingStudy = false;}
  }
  async function showStudyTab(nextTab) {
    await saveEditors();
    if(study) study=await api('/api/studies?id='+study.id);
    disposeRunReview();
    creating=false;tab=nextTab;preview=null;
    if(nextTab==='results'){resultView='plot';}
    document.body.classList.remove('study-library-open');
    editorView('study');
  }

  function render() {
    if(tab!=='run'||creating||!study)disposeRunReview();
    $('#study-picker').innerHTML = options(catalog.studies.map((s,i) => [s.id,catalog.studies.filter(v=>v.name===s.name).length>1?`${s.name} · ${catalog.studies.slice(0,i+1).filter(v=>v.name===s.name).length} (${s.vehicles} ${s.vehicles===1?'vehicle':'vehicles'})`:s.name]), study?.id);
    if (study && !catalog.studies.some(s => s.id === study.id)) {
      catalog.studies.push({id:study.id,name:study.name});
      $('#study-picker').innerHTML = options(catalog.studies.map(s => [s.id,s.name]), study.id);
    }
    $('#study-title').textContent = study?.name || 'Study';
    $('#study-subtitle').textContent = study ? `${study.vehicles.length} vehicles · ${study.analyses.length + (study.operating_points ? 1 : 0)} simulations · ${runCount()} configured cases` : 'No study selected.';
    renderRunState();renderOutline();
    dialog.querySelectorAll('[data-study-tab]').forEach(button => {button.classList.toggle('active', button.dataset.studyTab === tab || tab==='simulation' && button.dataset.studyTab==='analyses' || ['sweep','vehicle'].includes(tab) && button.dataset.studyTab==='vehicles'); button.disabled = !study;});
    if(tab !== 'operating' || creating || !study) window.BobSimOperatingPoints?.hide();
    if (creating || !study) {renderCreate(); return;}
    if(tab === 'operating') {
      $('#study-body').hidden=true;
      window.BobSimOperatingPoints.mount(study,{view:'settings'}).catch(e => {$('#study-message').textContent=e.message;});
    }
    if (!current()) vehicleId = null; else vehicleId = current().id;
    if (tab === 'vehicles') renderVehicles();
    if (tab === 'run') perform(renderRunReview);
    if (tab === 'sweep') renderSweep();
    if (tab === 'results') perform(() => renderResults());
  }
  async function renderRunReview(){
    const host=$('#study-body'),identity=study.id;
    disposeRunReview();host.innerHTML='<p role="status">Loading run plan…</p>';
    let sources=[];
    if(study.operating_points){const data=await api('/api/operating-points',{activity:false});sources=data.sources;}
    const {mount}=await import('/static/dist/study.js');
    if(tab!=='run'||study.id!==identity||host.hidden)return;
    runReview=mount(host,{study,selection:runSelection(),sources});
    renderRunState();
  }
  async function cancelBatch() {
    const batch=study.batches.find(b=>['queued','running'].includes(b.status));
    if(batch)await api(`/api/jobs/${batch.job_id}/cancel`,{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
  }
  async function launchStudy(){
    if(launchPending||executionActive()||tab!=='run')return;
    const selection={...runSelection()},reviewed=planIdentity(study),identity=study.id,started=[];
    if(!selection.vehicles&&!selection.native)return;
    launchPending=true;renderRunState();
    try{
      await saveEditors();
      const latest=await api('/api/studies?id='+identity);
      if(planIdentity(latest)!==reviewed){study=latest;await renderRunReview();throw Error('Study setup changed. Review the updated run plan before starting.');}
      study=latest;
      const send=(path,body)=>api(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
      if(selection.vehicles&&(study.run_plan.error||!study.run_plan.cases.length))throw Error(study.run_plan.error||'No vehicle cases are configured.');
      // Register the independent compiled sweep before the vehicle batch reserves
      // the shared workspace. Both keep their existing worker budgets and archives.
      if(selection.native){
        const {source_id,speeds,workers}=study.operating_points;
        const result=await send('/api/operating-points/start',{study_id:identity,source_id,speeds,workers});
        started.push('YMD');
        nativeProgress={studyId:identity,run:await api('/api/operating-points/status?id='+encodeURIComponent(result.id),{activity:false})};
      }
      if(selection.vehicles){
        const job=await send('/api/studies/run',{id:identity,cases:study.run_plan.cases});
        state.selectedJobId=job.id;started.push('Vehicle simulations');
      }
    }catch(error){throw Error((started.length?started.join(' and ')+' started. Run request error: ':'')+error.message);}
    finally{
      launchPending=false;
      study=await api('/api/studies?id='+identity);
      const jobs=await api('/api/jobs',{activity:false});state.status.jobs=jobs.jobs;renderRunLog();renderRunState();
    }
  }
  function renderRunState() {
    const button=$('#study-run');
    button.hidden=creating||!study||tab==='run';button.disabled=!study||launchPending;
    button.textContent=executionActive()?'View run progress':'Review study';
    $('#study-picker').disabled=launchPending;
    if(study){
      const analysis=study.analyses.find(a=>a.id===state.selectedSimulationId);
      $('#study-subtitle').textContent=tab==='run'?'Run study':tab==='results'?'Study results':tab==='operating'?'YMD · Simulation setup':
        tab==='simulation'&&analysis?analysis.name+' · Simulation setup':state.view==='setup'&&editingVehicle?editingVehicle.name+' · Vehicle setup':
        `${study.vehicles.length} vehicles · ${study.analyses.length+(study.operating_points?1:0)} simulations`;
    }
    if(tab==='run')runReview?.update({active:executionActive(),submitting:launchPending});
    const batch=study?.batches.find(b=>['queued','running'].includes(b.status)) || study?.batches.at(-1);
    const mounted=window.BobSimOperatingPoints?.progressState(study?.id);
    const tracked=nativeProgress?.studyId===study?.id?nativeProgress.run:null;
    const native=tracked && (tracked.status==='running' || tracked.id===mounted?.id)?tracked:mounted || tracked;
    BobSimStudyProgress.render($('#study-execution-progress'),{
      batch:creating||(!executionActive()&&tab!=='run')?null:batch,native:creating||(!executionActive()&&tab!=='run')?null:native,
      workflows:catalog?.workflows,
      job:state.status?.jobs?.find(j=>j.id===batch?.job_id),
    });
  }
  function renderCreate() {
    $('#study-body').innerHTML = `<section class="study-create"><h2>New study</h2>
      <label>Study name<input id="study-new-name" placeholder="e.g. Roll stiffness study"></label>
      <label>Source vehicle<select id="study-create-source">${options(catalog.sources.map(v => [v.id,v.label]),'active')}</select></label>
      <div class="study-toolbar"><button type="button" data-study-action="create">Create study</button>${study ? '<button type="button" data-study-action="cancel-create">Cancel</button>' : ''}</div></section>`;
  }
  let outlineQuery = '';
  function filterOutline() {
    const query = outlineQuery.trim().toLowerCase(), outline = $('#study-outline');
    outline.querySelectorAll('[data-filter-was-hidden]').forEach(node => {
      node.hidden = node.dataset.filterWasHidden === 'true';
      delete node.dataset.filterWasHidden;
    });
    if(query) outline.querySelectorAll('ul, .study-simulation-items').forEach(node => {
      node.dataset.filterWasHidden = String(node.hidden); node.hidden = false;
    });
    const visit = (node, ancestorMatches = false) => {
      const own = node.querySelector(':scope > .simulation-tree-item, :scope > .study-outline-row > .simulation-tree-item');
      const matches = !query || ancestorMatches || (own?.textContent || '').toLowerCase().includes(query)
        || (own?.title || '').toLowerCase().includes(query);
      let childMatches = false;
      node.querySelectorAll(':scope > ul > li').forEach(child => {if(visit(child, matches)) childMatches=true;});
      node.hidden = !matches && !childMatches;
      return !node.hidden;
    };
    let count = 0;
    outline.querySelectorAll('.study-outline-branch').forEach(branch => {
      let matches = false;
      branch.querySelectorAll(':scope > ul > li, :scope > .study-simulation-items > ul > li').forEach(node => {
        if(visit(node)) {matches=true;count++;}
      });
      branch.hidden = Boolean(query) && !matches;
    });
    $('#study-filter-empty').hidden = !query || count > 0;
  }
  function renderOutline() {
    if(!study || creating){$('#study-outline').innerHTML='';return;}
    const ids=new Set(study.vehicles.map(v=>v.id)),visited=new Set();
    const node=vehicle=>{
      if(visited.has(vehicle.id))return '';visited.add(vehicle.id);
      const children=study.vehicles.filter(v=>v.parent_id===vehicle.id && !visited.has(v.id));
      const parent=study.vehicles.find(v=>v.id===vehicle.parent_id);
      const label=parent && vehicle.name.startsWith(parent.name+' · ') ? vehicle.name.slice(parent.name.length+3) : vehicle.name;
      const expanded=!collapsedVehicles.has(vehicle.id);
      return `<li class="study-outline-node"><div class="study-outline-row">
        ${children.length?`<button type="button" class="study-tree-chevron" data-toggle-vehicle="${vehicle.id}" aria-expanded="${expanded}" aria-label="${expanded?'Collapse':'Expand'} ${esc(vehicle.name)}">${simulationTreeIcon('chevron')}</button>`:'<span class="study-tree-spacer"></span>'}
        <button type="button" class="simulation-tree-item ${vehicle.id===vehicleId && state.view==='setup'?'active':''}" data-variant="${vehicle.id}" title="${esc(BobSimVariantSummary.label(vehicle))}">${simulationTreeIcon('vehicle')}<span class="simulation-tree-label">${esc(label)}${vehicle.changes?.length?`<small>${esc(BobSimVariantSummary.parameter(vehicle.changes[0].path))}: ${esc(BobSimVariantSummary.value(vehicle.changes[0].after))}</small>`:''}</span></button>
        <details class="study-row-menu"><summary aria-label="Actions for ${esc(vehicle.name)}" title="Vehicle actions">⋯</summary><div><button type="button" data-sweep-vehicle="${vehicle.id}">Create parameter sweep</button><button type="button" class="danger-button" data-remove-vehicle="${vehicle.id}" ${busy()?'disabled':''}>Remove vehicle</button>${vehicle.sweep?.id?`<button type="button" class="danger-button" data-remove-sweep="${vehicle.sweep.id}" ${busy()?'disabled':''}>Remove sweep (${study.vehicles.filter(v=>v.sweep?.id===vehicle.sweep.id).length} vehicles)</button>`:''}</div></details>
        </div>${children.length?`<ul class="study-outline-children" ${expanded?'':'hidden'}>${children.map(node).join('')}</ul>`:''}</li>`;
    };
    let tree=study.vehicles.filter(v=>!ids.has(v.parent_id)).map(node).join('');
    tree+=study.vehicles.filter(v=>!visited.has(v.id)).map(node).join('');
    const analysisIds=new Set(study.analyses.map(a=>a.id)),seenAnalyses=new Set();
    const analysisNode=a=>{
      if(seenAnalyses.has(a.id))return '';seenAnalyses.add(a.id);
      const children=study.analyses.filter(child=>child.parent_analysis_id===a.id);
      return `<li class="study-outline-node"><button type="button" class="simulation-tree-item ${state.selectedSimulationId===a.id && state.view==='standard'?'active':''}" data-open-analysis="${a.id}" title="Shared setup · ${a.vehicle_ids==null?'all vehicles':'selected vehicles'}">${simulationTreeIcon('response')}<span class="simulation-tree-label">${esc(a.name)}</span></button>${children.length?`<ul class="study-outline-children">${children.map(analysisNode).join('')}</ul>`:''}</li>`;
    };
    let analysisTree=study.analyses.filter(a=>!analysisIds.has(a.parent_analysis_id)).map(analysisNode).join('');
    analysisTree+=study.analyses.filter(a=>!seenAnalyses.has(a.id)).map(analysisNode).join('');
    analysisTree += `<li class="study-outline-node"><button type="button" class="simulation-tree-item ${tab==='operating' && state.view==='study'?'active':''}" data-study-tab="operating">${simulationTreeIcon('response')}<span class="simulation-tree-label">YMD<small>Separate compiled vehicle</small></span></button></li>`;
    const heading=(key,label,action)=>`<div class="study-branch-heading"><button type="button" data-toggle-branch="${key}" aria-expanded="${!collapsedBranches.has(key)}">${simulationTreeIcon('chevron')}<span>${label}</span></button>${action}</div>`;
    $('#study-outline').innerHTML=`<div class="study-outline-search"><input id="study-outline-filter" type="search" placeholder="Find vehicle or analysis…" aria-label="Find a vehicle or analysis" value="${esc(outlineQuery)}"></div><p id="study-filter-empty" hidden role="status">No matching vehicles or analyses.</p><section class="study-outline-branch" data-outline-branch="vehicles">
      ${heading('vehicles','Vehicles',`<details class="study-row-menu"><summary aria-label="Add vehicle" title="Add vehicle">+</summary><div><label>Vehicle<select id="study-source">${options(catalog.sources.map(v=>[v.id,v.label]))}</select></label><button type="button" data-study-action="add-vehicle">Add vehicle</button></div></details>`)}
      <ul class="study-outline-tree" ${collapsedBranches.has('vehicles')?'hidden':''}>${tree}</ul></section>
      <section class="study-outline-branch" data-outline-branch="simulations">
      ${heading('simulations','Simulations','<button type="button" class="study-section-add" data-add-simulation aria-label="Add simulation" title="Add simulation">+</button>')}
      <div class="study-simulation-items" ${collapsedBranches.has('simulations')?'hidden':''}><ul class="study-outline-tree">${analysisTree}</ul></div></section>
      <button type="button" class="simulation-tree-item" data-study-tab="vehicles">${simulationTreeIcon('overview')}Study overview</button>
      <button type="button" class="simulation-tree-item" data-study-tab="run">${simulationTreeIcon('response')}Run study</button>
      <button type="button" class="simulation-tree-item" data-study-tab="results">${simulationTreeIcon('report')}Study Results</button>`;
    $('#study-outline-filter').oninput = event => {outlineQuery=event.target.value;filterOutline();};
    $('#study-outline-filter').onkeydown = event => {
      if(event.key === 'Escape') {event.preventDefault();event.stopPropagation();outlineQuery='';event.target.value='';filterOutline();}
    };
    filterOutline();
  }
  async function removeVehicles(action, selection) {
    await saveEditors();
    const updated=await api('/api/studies',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:study.id,action,...selection})});
    study=updated;
    const remaining=new Set(study.vehicles.map(v=>v.id));
    if(editingVehicle&&!remaining.has(editingVehicle.vehicleId))editingVehicle=null;
    if(!remaining.has(vehicleId))vehicleId=study.vehicles[0]?.id||null;
    tab='vehicles';preview=null;dimensions=[];dirty.clear();editorView('study');
  }
  function renderVehicles() {
    const baseline=study.vehicles.find(v=>!v.parent_id)||study.vehicles[0], coverage=study.input_coverage;
    const coverageLabel={matching:'Matching saved inputs',changed:'Inputs changed',not_run:'Not run',unavailable:'Saved inputs unavailable',failed:'Failed',cancelled:'Cancelled',interrupted:'Interrupted',queued:'Queued',running:'Running'};
    const vehicleStatus=id=>(coverage?.cases||[]).filter(c=>c.vehicle_id===id).map(c=>`${study.analyses.find(a=>a.id===c.analysis_id)?.name}: ${coverageLabel[c.status]||c.status}`).join(' · ')||'No simulations assigned';
    const sweeps=[...new Set(study.vehicles.map(v=>v.sweep?.id).filter(Boolean))];
    $('#study-body').innerHTML=`<div class="study-dashboard"><header class="study-section-head"><div><h2>Study overview</h2></div><button type="button" data-sweep-vehicle="${baseline?.id}" ${!baseline||busy()?'disabled':''}>Create parameter sweep</button></header>
      <dl class="study-summary"><div><dt>Vehicles</dt><dd>${study.vehicles.length}</dd></div><div><dt>Simulations</dt><dd>${study.analyses.length+(study.operating_points?1:0)}</dd></div><div><dt>Vehicle cases</dt><dd>${runCount()}</dd></div><div><dt>Matching saved inputs</dt><dd>${coverage?coverage.matching+' / '+coverage.total:'—'}</dd></div></dl>
      <section class="study-vehicle-list"><div class="study-section-head"><h3>Vehicles</h3><div class="study-toolbar"><label>Selection<select id="study-vehicle-selection" ${busy()?'disabled':''}><option value="custom">Custom</option><option value="variants">All variants</option>${sweeps.map((id,i)=>`<option value="${id}">Sweep ${i+1} · ${study.vehicles.filter(v=>v.sweep?.id===id).length} vehicles</option>`).join('')}</select></label><button type="button" class="danger-button" id="study-remove-selected" disabled>Remove selected</button></div></div>
      <div class="study-table-scroll"><table class="study-analysis-table"><thead><tr><th><input type="checkbox" id="study-select-all-vehicles" aria-label="Select all vehicles" ${busy()||!study.vehicles.length?'disabled':''}></th><th>Variant</th><th>Configuration</th><th>Saved-input status</th><th>Sweep</th><th></th></tr></thead><tbody>${study.vehicles.map(v=>`<tr><td><input type="checkbox" data-select-vehicle="${v.id}" aria-label="Select ${esc(v.name)}" ${busy()?'disabled':''}></td><td><button type="button" data-variant="${v.id}">${esc(v.name)}</button></td><td>${v.changes.length?BobSimVariantSummary.changes(v.changes):esc(v.source_name||'Captured vehicle')}</td><td>${esc(vehicleStatus(v.id))}</td><td>${v.sweep?.id?'Sweep '+(sweeps.indexOf(v.sweep.id)+1):'—'}</td><td><button type="button" class="danger-button" data-remove-vehicle="${v.id}" aria-label="Remove ${esc(v.name)}" ${busy()?'disabled':''}>Remove</button></td></tr>`).join('')}</tbody></table></div><p class="study-hint">Saved-input status compares vehicle and simulation settings; model source changes and physical validation are separate.</p></section>
      <div class="study-section-head"><h3>Analyses</h3><button type="button" data-add-simulation ${busy()?'disabled':''}>Add simulation</button></div>
      <div class="study-table-scroll"><table class="study-analysis-table"><thead><tr><th>Analysis</th><th>Type</th><th>Vehicles</th><th>Cases</th></tr></thead><tbody>${study.analyses.map(a=>{
        const guide=window.BobSimStudyInsights.guide(a.workflow_id), count=a.vehicle_ids==null?study.vehicles.length:a.vehicle_ids.length;
        return `<tr><td><button type="button" data-open-analysis="${a.id}">${esc(a.name)}</button></td><td>${esc(guide.heading)}</td><td>${a.vehicle_ids==null?'All vehicles':count+' selected'}</td><td>${count}</td></tr>`;
      }).join('')}${study.operating_points?`<tr><td><button type="button" data-study-tab="operating">YMD</button></td><td>MBD · Separate calibration</td><td>Independent compiled vehicle<br><small>Study variants excluded</small></td><td>${study.operating_points.speeds.length} speed slices</td></tr>`:''}</tbody></table></div>
      ${!study.analyses.length&&!study.operating_points?'<p class="study-empty">No analyses configured.</p>':''}
      </div>`;
    const selected=()=>[...dialog.querySelectorAll('[data-select-vehicle]:checked')].map(input=>input.dataset.selectVehicle);
    const updateSelection=()=>{
      const count=selected().length, button=$('#study-remove-selected'),all=$('#study-select-all-vehicles');
      button.textContent=count?`Remove selected (${count})`:'Remove selected';button.disabled=busy()||!count;
      all.checked=Boolean(count)&&count===study.vehicles.length;all.indeterminate=count>0&&count<study.vehicles.length;
    };
    $('#study-vehicle-selection').onchange=()=>{
      const selection=$('#study-vehicle-selection').value;
      dialog.querySelectorAll('[data-select-vehicle]').forEach(input=>{
        const v=study.vehicles.find(v=>v.id===input.dataset.selectVehicle);
        input.checked=selection==='variants'?Boolean(v.parent_id||v.sweep):v.sweep?.id===selection;
      });updateSelection();
    };
    $('#study-select-all-vehicles').onchange=()=>{
      dialog.querySelectorAll('[data-select-vehicle]').forEach(input=>{input.checked=$('#study-select-all-vehicles').checked;});
      $('#study-vehicle-selection').value='custom';updateSelection();
    };
    dialog.querySelectorAll('[data-select-vehicle]').forEach(input=>input.onchange=()=>{$('#study-vehicle-selection').value='custom';updateSelection();});
    $('#study-remove-selected').onclick=()=>navigate(()=>removeVehicles('remove-vehicles',{vehicle_ids:selected()}));
  }
  function renderSweep() {
    $('#study-body').innerHTML = `<div class="study-sweep"><header class="study-section-head"><div><h2>Parameter sweep</h2></div></header><div class="study-toolbar"><button type="button" data-study-tab="vehicles">← Study</button><label>Source vehicle<select id="study-sweep-source">${options(study.vehicles.map(v => [v.id,v.name]),vehicleId)}</select></label>
      <label>Combine parameters<select id="study-sweep-mode"><option value="one-at-a-time">One at a time</option><option value="paired">Paired values</option><option value="combinations">All combinations</option></select></label></div>
      <details class="study-sweep-method"><summary>Method</summary><p id="study-sweep-method">${esc(window.BobSimStudyInsights.modes['one-at-a-time'])}</p><p>Native suspension: neutral spring support recalibrated per configuration.</p></details>
      <div class="study-toolbar"><input id="study-sweep-search" type="search" placeholder="Find a parameter…" aria-label="Find sweep parameter"><select id="study-sweep-field" aria-label="Sweep parameter"></select><label class="study-advanced-parameters"><input id="study-sweep-advanced" type="checkbox">All configuration fields</label><button type="button" data-study-action="dimension">Add parameter</button></div>
      <div id="study-dimensions"></div><div class="study-toolbar"><button type="button" data-study-action="preview">Preview sweep</button><button type="button" data-study-action="generate" disabled>Generate variants</button></div><div id="study-sweep-preview" class="study-empty">Sweep preview pending.</div></div>`;
    const refresh = () => {
      const query = $('#study-sweep-search').value.toLowerCase();
      const vehicle = study.vehicles.find(v => v.id === $('#study-sweep-source').value);
      $('#study-sweep-field').innerHTML = options((vehicle?.fields || []).filter(f => !f.readonly && !['vehicle','schema','paths'].includes(f.path[0]) && ($('#study-sweep-advanced').checked || (f.numeric && !f.path.some(p=>typeof p==='number'))) && query.split(/\s+/).every(word=>`${BobSimVariantSummary.fieldLabel(f)} ${f.label} ${f.path.join('.')}`.toLowerCase().includes(word))).map(f => [f.key,`${BobSimVariantSummary.fieldLabel(f)} ${f.unit ? '(' + f.unit + ')' : ''}`]));
    };
    $('#study-sweep-search').oninput = refresh;$('#study-sweep-advanced').onchange=refresh;
    $('#study-sweep-source').onchange = () => perform(async () => {await selectVehicle($('#study-sweep-source').value); dimensions = []; renderDimensions(); refresh(); invalidatePreview();});
    $('#study-sweep-mode').onchange = () => {$('#study-sweep-method').textContent=window.BobSimStudyInsights.modes[$('#study-sweep-mode').value];invalidatePreview();};
    refresh(); renderDimensions();
  }
  function invalidatePreview() {
    ++sweepRequest;
    preview = null;
    $('[data-study-action="generate"]').disabled = true;
    $('#study-sweep-preview').textContent = 'Sweep preview out of date.';
  }
  function renderDimensions() {
    $('#study-dimensions').innerHTML = dimensions.length ? dimensions.map((d,i) => `<div class="study-dimension" data-dimension="${i}"><div class="study-dimension-label"><strong>${esc(d.label)}</strong><small>Reference: ${esc(BobSimVariantSummary.value(d.value))} ${esc(d.unit)}</small><details><summary>Parameter details</summary><code>${esc(d.path.join('.'))}</code>${d.help?`<p>${esc(d.help)}</p>`:''}</details></div>
      <select data-dim="kind" aria-label="Value specification"><option value="values">Explicit values</option>${d.numeric ? '<option value="range">Start / end / count</option>' : ''}</select>
      <input data-dim="values" placeholder='${d.numeric ? '30, 40, 50' : 'JSON values, e.g. true, false'}' value="${esc(d.values)}" aria-label="Explicit values">
      <input data-dim="start" type="number" step="any" placeholder="Start" aria-label="Start" value="${esc(d.start)}" hidden><input data-dim="end" type="number" step="any" placeholder="End" aria-label="End" value="${esc(d.end)}" hidden><input data-dim="count" type="number" min="2" max="200" value="${d.count}" aria-label="Count" hidden>
      <button type="button" data-remove-dimension="${i}" aria-label="Remove sweep parameter">×</button></div>`).join('') : '<div class="study-insight-empty"><h3>No parameters selected</h3></div>';
    dialog.querySelectorAll('[data-dimension]').forEach(row => {
      const d = dimensions[Number(row.dataset.dimension)];
      row.querySelector('[data-dim="kind"]').value = d.kind;
      const visibility = () => row.querySelectorAll('input').forEach(input => {input.hidden = (input.dataset.dim === 'values') !== (d.kind === 'values');});
      visibility();
      row.oninput = event => {if (event.target.dataset.dim) {d[event.target.dataset.dim] = event.target.value; visibility(); invalidatePreview();}};
    });
  }
  function sweepPayload() {
    return {vehicle_id:$('#study-sweep-source').value, mode:$('#study-sweep-mode').value,
      dimensions:dimensions.map(d => {
        if(d.kind==='values') {
          let values;
          try {values=JSON.parse('['+d.values+']');} catch {throw Error(d.label+': enter comma-separated values. Quote text values, for example "Outboard".');}
          if(!values.length)throw Error(d.label+': enter at least one value.');
          return {path:d.path,values};
        }
        if(['start','end','count'].some(key=>String(d[key]).trim()===''||!Number.isFinite(Number(d[key]))))
          throw Error(d.label+': enter a start, end, and count.');
        return {path:d.path,start:Number(d.start),end:Number(d.end),count:Number(d.count)};
      })};
  }
  async function openLibrary(id = null) {
    await saveEditors();
    window.BobSimOperatingPoints?.hide();tab='simulation';renderRunState();
    simulationScope=study.id;document.body.classList.add('study-library-open');
    state.selectedSimulationId=null;state.simulationOverview=null;
    state.simModalOpen=false;state.simulationCatalogOpen=false;
    if(!id) state.simulationWorkspace=await savedSimulationWorkspace();
    switchingEditor=true;
    try {if(id)await loadSimulationSetup(id);else setView('standard');}finally{switchingEditor=false;}
    $('#study-body').hidden=true;renderOutline();renderRunState();
  }
  async function returnFromLibrary() {
    await saveEditors();
    tab='vehicles';editorView('study');
  }
  async function renderResults(showActivity = true) {
    if(showActivity){reportPreviews.clear();++reportRequest;disposeResultChart();window.BobSimOperatingPoints?.hide();}
    if(showActivity && $('#study-comparison'))$('#study-comparison').textContent='Loading results…';
    const prefs=resultsPreference(), analyses=resultAnalyses();
    const types=[...new Set(analyses.map(a=>a.workflow_id))];
    const label=id=>catalog.workflows?.find(w=>w.id===id)?.label || window.BobSimStudyInsights.guide(id).heading;
    const resolved=BobSimResultHeader.selection(study.result_sets,{runId:selectedBatch,type:resultType,fallbackRunId:prefs.batch});
    const selected=resolved.selected;resultType=resolved.type;
    prefs.sets ||= {};
    const batch=selected?.kind==='batch'?study.batches.find(b=>b.id===selected.id):null;
    const matching=(batch?.analyses||analyses.filter(a=>a.id==='native-ymd')).filter(a=>a.workflow_id===resultType);
    if(!matching.some(a=>a.id===resultAnalysis))resultAnalysis=matching[0]?.id||'';
    if(selected){selectedBatch=selected.id;prefs.batch=selected.id;prefs.sets[resultType]=selected.id;saveResultsPreference();}
    if(!showActivity && nativeResults())return;
    const variants=batch?(selected.variants||[]).filter(v=>batch.cases.some(c=>c.vehicle_id===v.id&&c.analysis_id===resultAnalysis&&c.status==='succeeded')):[];
    const variantPrefs=batch?analysisPreference():null;
    if(batch&&!variants.some(v=>v.id===variantPrefs.reference))variantPrefs.reference=variants[0]?.id;
    const toolbar=()=>BobSimResultHeader.render({types:types.map(id=>[id,label(id)]),type:resultType,
      analyses:matching,analysis:resultAnalysis,savedRuns:study.result_sets,reportAvailable:resolved.available,
      runs:batch?variants.map(v=>({id:v.id,selector_label:BobSimVariantSummary.label(v)})):selected?.vehicles.map((name,i)=>({id:String(i),selector_label:name}))||[],selected,
      selectedResult:batch?variantPrefs.reference:'0',
      status:selected?`${selected.status} · ${runtimeLabel(selected)}`:''});
    const wire=()=>{
      $('#study-result-run').onchange=()=>{
        selectedBatch=$('#study-result-run').value;resultAnalysis='';resultView='plot';
        perform(()=>renderResults());
      };
      if($('#study-result-variant'))$('#study-result-variant').onchange=()=>{
        const id=$('#study-result-variant').value;
        if(batch){const prefs=analysisPreference();prefs.reference=id;prefs.vehicles=[id];saveResultsPreference();renderComparison();}
      };
      $('#study-result-type').onchange=()=>{resultType=$('#study-result-type').value;resultAnalysis='';resultView='plot';perform(()=>renderResults());};
      if($('#study-compare-analysis'))$('#study-compare-analysis').onchange=()=>{
        resultAnalysis=$('#study-compare-analysis').value;resultView='plot';
        prefs.analysis=resultAnalysis;saveResultsPreference();perform(()=>renderResults());
      };
      renderRunState();
    };
    if(!resolved.available || !resultType || resultAnalysis==='native-ymd' || !batch) {
      ++detailRequest;++reportRequest;disposeResultChart();window.BobSimOperatingPoints?.hide();
      $('#study-body').innerHTML=`<div class="study-results">${toolbar()}${!selected?'<p class="study-empty">No saved results. Configure simulations and review the study to run them.</p>':!resolved.available?`<section class="study-empty"><h3>${esc(label(resultType))} is not included in this saved run</h3><p>The selected run is unchanged.</p>${study.result_sets.some(r=>r.workflow_ids.includes(resultType))?'<button type="button" data-study-action="matching-run">View latest '+esc(label(resultType))+' run</button>':''}</section>`:''}</div>`;
      wire();
      if(resolved.available && resultAnalysis==='native-ymd')await renderNativeResults();
      return;
    }
    selectedBatch = batch.id;prefs.batch=batch.id;saveResultsPreference();
    if (!showActivity && $('#study-case-status') && ['queued','running'].includes(batch.status)) {
      $('#study-case-status').innerHTML = statusRows(batch);
      $('#study-case-summary').textContent = `Cases · ${batch.cases.filter(c=>c.status==='succeeded').length} / ${batch.cases.length} completed`;
      $('#study-batch-status').textContent = batch.status + (batch.compute ? ` · up to ${batch.compute.workers} at once` : '');
      $('#study-batch-runtime').textContent = runtimeLabel(batch);
      $('#study-result-status').textContent = `${batch.status} · ${runtimeLabel(batch)}`;
      await updateRunLog(batch); return;
    }
    const request=++detailRequest, identity=study.id;
    const loaded = await api(`/api/studies/comparison?id=${identity}&batch=${batch.id}`, {activity:showActivity});
    if(request!==detailRequest || tab!=='results' || study.id!==identity || selectedBatch!==batch.id)return;
    comparison=loaded;
    $('#study-body').innerHTML = `<div class="study-results">
      ${toolbar()}
      <details id="study-run-history" ${['queued','running','failed'].includes(batch.status)?'open':''}><summary>Run details</summary><div class="study-toolbar"><strong id="study-batch-status">${esc(batch.status)}${batch.compute ? ` · up to ${batch.compute.workers} at once` : ''}</strong><span id="study-batch-runtime">${runtimeLabel(batch)}</span>${['queued','running'].includes(batch.status) ? '<button type="button" data-study-action="cancel">Cancel run</button>' : ''}</div>
      ${batch.error ? `<p class="study-error">${esc(batch.error)}</p>` : ''}<details id="study-batch-details" ${['queued','running','failed'].includes(batch.status) || batch.cases.some(c=>c.status==='failed') ? 'open' : ''}><summary id="study-case-summary">Cases · ${batch.cases.filter(c=>c.status==='succeeded').length} / ${batch.cases.length} completed</summary><div id="study-case-status">${statusRows(batch)}</div></details>
      <details id="study-log-details" ${['queued','running'].includes(batch.status) ? 'open' : ''}><summary>Run progress</summary><pre id="study-run-log" style="white-space:pre-wrap;max-height:220px;overflow:auto">Loading run log…</pre></details></details><div id="study-comparison"></div></div>`;
    wire();renderComparison();
    $('.study-results').append($('#study-run-history'));
    await updateRunLog(batch);
  }
  async function updateRunLog(batch) {
    const target=$('#study-run-log');
    if(!target)return;
    try {
      const job=await api('/api/jobs/'+encodeURIComponent(batch.job_id),{activity:false});
      if(selectedBatch!==batch.id || !target.isConnected)return;
      const atEnd=target.scrollTop+target.clientHeight>=target.scrollHeight-20;
      target.textContent=job.log?.slice(-12000)||'Starting simulation…';
      if(atEnd)target.scrollTop=target.scrollHeight;
    } catch (_) {if(target.isConnected)target.textContent='Live log unavailable. Saved failures are listed above.';}
  }
  function runtimeLabel(entry) {
    let seconds = entry.duration_s;
    if (seconds == null && entry.started_at != null) {
      if (entry.ended_at != null) seconds = entry.ended_at - entry.started_at;
      else if (entry.status === 'running') seconds = Date.now() / 1000 - entry.started_at;
    }
    if (seconds == null || !Number.isFinite(seconds)) return '—';
    seconds = Math.max(0, Math.floor(seconds));
    const hours = Math.floor(seconds / 3600), minutes = Math.floor(seconds % 3600 / 60);
    return hours ? `${hours}h ${minutes}m ${seconds % 60}s` : minutes ? `${minutes}m ${seconds % 60}s` : `${seconds}s`;
  }
  function statusRows(batch) {
    return `<div class="study-case-list">${batch.cases.map(c => `<div><span>${esc(c.label)}</span><strong class="study-status-${c.status}">${esc(c.status)}</strong><span title="Elapsed runtime">${runtimeLabel(c)}</span>${c.error ? `<details><summary>Failure details</summary><pre style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(c.error)}</pre></details>` : ''}${(c.result?.files || []).filter(f => f.kind === 'pdf').map(f => `<a href="/files/${encodeURIComponent(f.path)}" target="_blank" rel="noreferrer">Report ↗</a>`).join('')}</div>`).join('')}</div>`;
  }
  async function renderNativeResults() {
    ++reportRequest;disposeResultChart();
    const comparisonHost=$('#study-comparison');if(comparisonHost)comparisonHost.hidden=true;
    for(const id of ['study-run-history'])if($('#'+id))$('#'+id).hidden=true;
    await window.BobSimOperatingPoints.mount(study,{view:'results',runId:selectedBatch});
    renderRunState();
  }
  function renderComparison() {
    ++reportRequest;disposeResultChart();
    resultSummary=null;resultBrowser=null;
    window.BobSimOperatingPoints?.hide();
    $('#study-comparison').hidden=false;
    for(const id of ['study-run-history'])if($('#'+id))$('#'+id).hidden=false;
    $('[data-study-action="report-export"]').hidden=false;renderRunState();
    const prefs=analysisPreference(), cases=comparison.cases.filter(c=>c.analysis_id===resultAnalysis);
    const successful=cases.filter(c=>c.status==='succeeded'), ids=successful.map(c=>c.vehicle_id);
    $('[data-study-action="report-export"]').disabled=!successful.length;
    const names=new Map(comparison.sensitivity.vehicles.map(v=>[v.id,v.name]));
    if(!ids.includes(prefs.reference))prefs.reference=ids[0];
    prefs.vehicles=(prefs.vehicles||[prefs.reference]).filter(id=>ids.includes(id));
    if(prefs.reference&&!prefs.vehicles.includes(prefs.reference))prefs.vehicles=[prefs.reference,...prefs.vehicles].slice(0,12);
    $('#study-result-variant').value=prefs.reference||'';
    const sourceLabels=[...new Set(cases.flatMap(c=>c.sources.map(s=>s.label)))];
    $('#study-comparison').innerHTML=`<details id="study-visible-vehicles" class="study-comparison-options" ${prefs.comparisonOpen?'open':''} ${successful.length<2?'hidden':''}>
      <summary>Compare vehicles · <span id="study-compared-count">${prefs.vehicles.length}</span> shown</summary>
      <div class="study-comparison-controls"><label>Reference vehicle<select id="study-reference">${options(successful.map(c=>[c.vehicle_id,names.get(c.vehicle_id)||c.label]),prefs.reference)}</select></label>
      <div class="study-case-options">${successful.map(c=>`<label><input type="checkbox" data-report-case="${c.vehicle_id}" ${prefs.vehicles.includes(c.vehicle_id)?'checked':''} ${c.vehicle_id===prefs.reference?'disabled':''}>${esc(BobSimVariantSummary.label(comparison.sensitivity.vehicles.find(v=>v.id===c.vehicle_id)||{name:c.label}))}</label>`).join('')}</div></div>
      <p class="study-hint">Maximum 12 vehicles · Reference included</p></details>
      <details class="study-result-diagnostics" ${cases.some(c=>c.status==='failed')?'open':''}><summary>Diagnostics${cases.some(c=>c.status==='failed')?` · ${cases.filter(c=>c.status==='failed').length} failed`:''}</summary><p>${successful.length}/${cases.length} completed · ${esc([...new Set(successful.map(c=>[c.model?.engine,c.model?.fidelity].filter(Boolean).join(' · ')).filter(Boolean))].join(' / '))}<span id="study-acceptance-status"></span></p><div id="study-validation-summary"></div><details ${cases.some(c=>c.status==='failed')?'open':''}><summary>Case diagnostics and archived reports</summary>${cases.map(c=>{
        const diagnostics=Object.entries(c.metrics).filter(([key])=>/settled|converg|residual|accept|reject|fail|contact|valid/i.test(key));
        return `<div class="study-case-diagnostic"><strong>${esc(names.get(c.vehicle_id)||c.label)} · ${esc(c.status)}</strong><p>${esc([c.model?.engine,c.model?.fidelity].filter(Boolean).join(' · '))}</p>${c.error?`<p class="study-error">${esc(c.error)}</p>`:''}${diagnostics.length?`<dl>${diagnostics.map(([key,value])=>`<dt>${esc(window.BobSimStudyInsights.title(key))}</dt><dd>${window.BobSimStudyInsights.number(value)}</dd>`).join('')}</dl>`:'<p class="study-hint">No acceptance metrics recorded.</p>'}${c.reports.map(f=>`<a href="/files/${encodeURIComponent(f.path)}" target="_blank" rel="noreferrer">Archived report ↗</a>`).join('')}</div>`;
      }).join('')}</details></details>
      <div id="study-result-views"><div class="ui-tabs" role="tablist" aria-label="Result view">
        <button type="button" role="tab" id="study-tab-plot" data-tab="plot" aria-controls="study-report-details">Results</button>
        <button type="button" role="tab" id="study-tab-sensitivity" data-tab="sensitivity" aria-controls="study-sensitivity">Sensitivity</button>
      </div>
      <section id="study-report-details" role="tabpanel" aria-labelledby="study-tab-plot" tabindex="0"><div class="result-workspace"><div class="result-main">${BobSimResultPlot.navigation({prefix:'study-plot',selectId:'study-report-plot'})}<div id="study-report-pages" class="study-report-pages"></div><div id="study-report-notices" role="status"></div></div><aside id="study-result-summary" role="region" aria-label="Vehicle results"></aside></div><div id="study-result-details"></div></section>
      <section id="study-sensitivity" role="tabpanel" aria-labelledby="study-tab-sensitivity" tabindex="0" hidden></section>
      <details id="study-raw-details"><summary>Raw signals</summary>
      <div class="study-toolbar"><label>Data<select id="study-compare-source">${options(sourceLabels.map(s=>[s,s]),prefs.source)}</select></label><label>Horizontal axis<select id="study-compare-x"></select></label><label>Signal<select id="study-compare-y"></select></label><button type="button" data-study-action="overlay">Plot comparison</button></div>
      <div id="study-overlay" class="study-overlay"><p>No signal plotted.</p></div><button type="button" data-study-action="export">Export raw comparison PDF</button></details></div>`;
    const sourcesChanged=()=>{
      prefs.source=$('#study-compare-source').value;
      const sources=cases.filter(c=>prefs.vehicles.includes(c.vehicle_id)).map(c=>c.sources.find(s=>s.label===prefs.source)).filter(Boolean);
      const columns=sources.length?sources[0].numeric_columns.filter(c=>sources.every(s=>s.numeric_columns.includes(c))):[];
      $('#study-compare-x').innerHTML=options([['__index__','Sample index'],...columns.map(c=>[c,c])],columns.includes(prefs.x)?prefs.x:columns.find(c=>/^(time|time_s|speed|velocity)/.test(c))||'__index__');
      $('#study-compare-y').innerHTML=options(columns.map(c=>[c,c]),columns.includes(prefs.y)?prefs.y:columns.find(c=>c!==$('#study-compare-x').value));
      prefs.x=$('#study-compare-x').value;prefs.y=$('#study-compare-y').value;saveResultsPreference();
    };
    $('#study-compare-source').onchange=sourcesChanged;sourcesChanged();
    for(const [id,key] of [['study-compare-x','x'],['study-compare-y','y']])$('#'+id).onchange=()=>{prefs[key]=$('#'+id).value;saveResultsPreference();};
    $('#study-visible-vehicles').ontoggle=()=>{prefs.comparisonOpen=$('#study-visible-vehicles').open;saveResultsPreference();};
    $('#study-reference').onchange=()=>{prefs.reference=$('#study-reference').value;saveResultsPreference();renderComparison();};
    dialog.querySelectorAll('[data-report-case]').forEach(input=>{
      input.disabled=input.checked?input.dataset.reportCase===prefs.reference:prefs.vehicles.length>=12;
      input.onchange=()=>{prefs.vehicles=[...dialog.querySelectorAll('[data-report-case]:checked')].map(el=>el.dataset.reportCase);saveResultsPreference();renderComparison();};
    });
    $('#study-comparison').append($('.study-result-diagnostics'));
    $('.study-result-diagnostics').append($('#study-raw-details'));
    resultTabs=BobSimTabs.mount($('#study-result-views'), {selected:resultView,onChange:value=>{resultView=value;}});
    comparisonVehicles=[prefs.reference,...prefs.vehicles.filter(id=>id!==prefs.reference)].filter(Boolean);
    const renderMetrics=()=>perform(renderSummary);
    let mounting=true;
    window.BobSimStudyInsights.mount($('#study-sensitivity'),comparison.sensitivity,cases.filter(c=>prefs.vehicles.includes(c.vehicle_id)),{
      ...prefs,externalReference:true,onChange:(selection,visible)=>{
        const before=JSON.stringify(comparisonVehicles);Object.assign(prefs,selection);saveResultsPreference();
        comparisonVehicles=[prefs.reference,...visible.filter(id=>id!==prefs.reference)].filter(Boolean);
        $('#study-compared-count').textContent=comparisonVehicles.length;
        dialog.querySelectorAll('[data-metric-vehicle]').forEach(cell=>{cell.hidden=!comparisonVehicles.includes(cell.dataset.metricVehicle);});
        if(!mounting&&before!==JSON.stringify(comparisonVehicles)){renderMetrics();perform(renderReport);$('#study-overlay').innerHTML='<p>Overlay out of date.</p>';}
      }
    });
    mounting=false;renderMetrics();saveResultsPreference();perform(renderReport);
  }
  function reportPayload() {
    if(nativeResults())return {id:study.id,batch:selectedBatch,run_kind:'native',theme:state.dark?'dark':'light'};
    return {id:study.id,batch:selectedBatch,theme:state.dark?'dark':'light',analysis_id:resultAnalysis,
      vehicles:comparisonVehicles,reference:analysisPreference().reference};
  }
  async function renderSummary() {
    const host=$('#study-result-summary');if(!host)return;
    const payload={...reportPayload(),action:'results',scope:'summary'},key=JSON.stringify(payload),prefs=analysisPreference();
    host.textContent='Loading result values…';
    if(!payload.vehicles?.length){host.textContent='No completed results.';return;}
    try {
      let loaded=reportPreviews.get(key);
      if(!loaded){loaded=await api('/api/studies/report',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload),activity:false});reportPreviews.set(key,loaded);}
      if(!host.isConnected||JSON.stringify({...reportPayload(),action:'results',scope:'summary'})!==key)return;
      const names=new Map(comparison.sensitivity.vehicles.map(v=>[v.id,v.name]));
      const activeSpeed=$('#study-report-plot')?.selectedOptions[0]?.dataset.speed;
      resultSummary=BobSimResultSummary.mount(host,loaded.cases.map(c=>({...c,label:names.get(c.vehicle_id)||c.label})),prefs.reference,
        {detailsHost:$('#study-result-details'),condition:activeSpeed||prefs.resultCondition,
         views:resultBrowser?.views,group:prefs.resultGroup||'',onGroup:value=>{
          prefs.resultGroup=value;saveResultsPreference();if(resultBrowser)perform(()=>resultBrowser.selectGroup(value));
         },onCondition:value=>{
          prefs.resultCondition=value;saveResultsPreference();
          const selector=$('#study-report-plot');
          const match=[...(selector?.options||[])].find(o=>value==='summary'?o.dataset.surface==='true':o.dataset.speed!==undefined&&Number(o.dataset.speed)===Number(value));
          if(match&&selector.value!==match.value){selector.value=match.value;selector.dispatchEvent(new Event('change'));}
        }});
      if(resultBrowser && resultSummary.getGroup()!==(prefs.resultGroup||'')){
        prefs.resultGroup=resultSummary.getGroup();saveResultsPreference();perform(()=>resultBrowser.selectGroup(prefs.resultGroup));
      }
    } catch(error){if(host.isConnected)host.textContent='Result values unavailable: '+error.message;}
  }
  async function renderReport() {
    if(nativeResults()||!$('#study-report-pages'))return;
    const request=++reportRequest,payload=reportPayload(),host=$('#study-report-pages'),notices=$('#study-report-notices'),prefs=analysisPreference();
    resultBrowser=null;
    const valid=()=>request===reportRequest&&host.isConnected&&tab==='results';
    disposeResultChart();host.innerHTML='';notices.textContent='Loading plots…';
    const selector=$('#study-report-plot');selector.disabled=true;
    for(const id of ['study-plot-prev','study-plot-next'])$('#'+id).disabled=true;
    if(!payload.vehicles.length){selector.innerHTML='<option>No completed results</option>';notices.textContent='No completed results available.';return;}
    let loaded;
    try {loaded=await api('/api/studies/report',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...payload,action:'load'}),activity:false});}
    catch(error){if(valid()){selector.innerHTML='<option>Plots unavailable</option>';notices.textContent=error.message;}return;}
    if(!valid())return;
    const diagnosticCount=(loaded.diagnostics||[]).filter(d=>d.metrics.length).length;
    $('#study-acceptance-status').textContent=diagnosticCount?` · acceptance diagnostics ${diagnosticCount}/${payload.vehicles.length}`:' · acceptance not recorded';
    $('#study-validation-summary').textContent=`Acceptance diagnostics recorded for ${diagnosticCount}/${payload.vehicles.length} compared vehicles. Execution status is reported separately.`;
    const diagnosticHost=document.createElement('details');diagnosticHost.innerHTML='<summary>Method and acceptance criteria</summary>';
    for(const d of loaded.diagnostics||[]) {
      const section=document.createElement('div');section.className='study-case-diagnostic';
      section.innerHTML=`<strong>${esc(d.vehicle)}</strong>${d.notes.map(n=>`<p>${esc(n)}</p>`).join('')}${d.metrics.length?`<dl>${d.metrics.map(([k,v])=>`<dt>${esc(window.BobSimStudyInsights.title(k))}</dt><dd>${esc(v)}</dd>`).join('')}</dl>`:''}${Object.keys(d.criteria).length?`<p>Configured acceptance criteria</p><pre>${esc(JSON.stringify(d.criteria,null,2))}</pre>`:''}`;
      diagnosticHost.append(section);
    }
    $('#study-validation-summary').append(diagnosticHost);
    if(!loaded.pages.length){
      $('[data-study-action="report-export"]').disabled=true;
      selector.innerHTML='<option>No recorded plots</option>';
      notices.textContent='No structured curves recorded. Result values remain above; original documents and raw signals are under Diagnostics.';
      return;
    }
    let visiblePages=loaded.pages;
    const preferred=loaded.pages.find(p=>/lltd/i.test(p.id)&&/lltd/i.test(prefs.metric||''));
    function selectPages(group){
      visiblePages=loaded.pages.filter(p=>!group||p.quantity?.presentation.group===group);
      selector.disabled=!visiblePages.length;
      $('#study-plot-navigation').hidden=!visiblePages.length;
      selector.innerHTML=options(visiblePages.map(p=>[p.id,p.title]),visiblePages.some(p=>p.id===prefs.page)?prefs.page:preferred?.id||visiblePages[0]?.id);
      for(const option of selector.options){
        const page=visiblePages.find(p=>p.id===option.value);
        if(Number.isFinite(page.conditions?.speed_mps))option.dataset.speed=page.conditions.speed_mps;
        option.dataset.surface=String(page.quantity?.definition.kind==='surface');
      }
    }
    selectPages(prefs.resultGroup||'');
    const showNotices=messages=>{
      const unique=[...new Set(messages)];
      const page=visiblePages.find(p=>p.id===selector.value);
      notices.innerHTML=BobSimResultPlot.definition(page?.quantity)+(unique.length?`<details ${unique.some(m=>/unavailable|no finite/i.test(m))?'open':''}><summary>Method notes · ${unique.length}</summary><ul>${unique.map(m=>`<li>${esc(m)}</li>`).join('')}</ul></details>`:'');
    };
    let pageRequest=0;
    const draw=async()=>{
      const drawId=++pageRequest,page=visiblePages.find(p=>p.id===selector.value),index=visiblePages.indexOf(page);
      if(!page){disposeResultChart();host.innerHTML='<p class="study-hint">Scalar results · no curve recorded in this group.</p>';notices.textContent='';return;}
      prefs.page=page.id;saveResultsPreference();
      if(Number.isFinite(page.conditions?.speed_mps)){
        prefs.resultCondition=String(page.conditions.speed_mps);resultSummary?.setCondition(prefs.resultCondition);
      }
      BobSimResultPlot.position(dialog,'study-plot',index,visiblePages.length);
      disposeResultChart();host.innerHTML='<p role="status">Loading plot…</p>';
      showNotices(loaded.warnings||[]);
      const body={...payload,action:'data',page:page.id},key=JSON.stringify(body);
      try {
        let result=reportPreviews.get(key);
        if(!result) {
          result=await api('/api/studies/report',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),activity:false});
          reportPreviews.set(key,result);if(reportPreviews.size>24)reportPreviews.delete(reportPreviews.keys().next().value);
        }
        if(!valid()||drawId!==pageRequest)return;
        const Plotly=result.spatial?null:await loadResultCharts();
        if(!valid()||drawId!==pageRequest)return;
        resultChart=BobSimResultChart.mount(host,result,Plotly,{mode:result.spatial?prefs.plotMode:'2d',onMode:mode=>{if(result.spatial){prefs.plotMode=mode;saveResultsPreference();}}});
        await resultChart.ready;
        if(!valid()||drawId!==pageRequest)return;
        showNotices([...(loaded.warnings||[]),...(result.warnings||[])]);
      } catch(error) {if(valid()&&drawId===pageRequest)host.textContent=error.message;}
    };
    resultBrowser={views:loaded.pages.map(p=>p.quantity),selectGroup:async group=>{
      if(!valid())return;selectPages(group);await draw();
    }};
    resultSummary?.setViews(resultBrowser.views);
    if(resultSummary && resultSummary.getGroup()!==(prefs.resultGroup||'')){
      prefs.resultGroup=resultSummary.getGroup();saveResultsPreference();selectPages(prefs.resultGroup);
    }
    selector.onchange=()=>perform(async()=>{
      const chosen=visiblePages.find(p=>p.id===selector.value);
      if(chosen){prefs.page=chosen.id;prefs.resultGroup=chosen.quantity.presentation.group;saveResultsPreference();resultSummary?.setGroup(prefs.resultGroup);selectPages(prefs.resultGroup);}
      await draw();
    });
    for(const [id,delta] of [['study-plot-prev',-1],['study-plot-next',1]])$('#'+id).onclick=()=>{selector.selectedIndex+=delta;perform(draw);};
    await draw();
  }
  function overlayPayload() {
    return {...reportPayload(),source:$('#study-compare-source').value,
      x_axis:$('#study-compare-x').value,signal:$('#study-compare-y').value};
  }
  function plotOverlay(payload) {
    const colors = Array.from({length:6}, (_, i) => `var(--plot-series-${i})`);
    const points = payload.traces.flatMap(t => t.x.map((x,i) => [x,t.y[i]]).filter(p => p.every(Number.isFinite)));
    if (!points.length) {$('#study-overlay').textContent = 'No finite samples for these axes.'; return;}
    let xmin = Infinity,xmax = -Infinity,ymin = Infinity,ymax = -Infinity;
    for (const [x,y] of points) {xmin=Math.min(xmin,x);xmax=Math.max(xmax,x);ymin=Math.min(ymin,y);ymax=Math.max(ymax,y);}
    const dx=xmax-xmin || 1,dy=ymax-ymin || 1;
    const x=v=>70+820*(v-xmin)/dx,y=v=>350-310*(v-ymin)/dy;
    $('#study-overlay').innerHTML = `<svg viewBox="0 0 960 420" role="img" aria-label="Vehicle comparison"><path d="M70 30V350H900" fill="none" stroke="currentColor" opacity=".4"/>
      ${[0,.25,.5,.75,1].map(t => `<text x="60" y="${350-t*310}" text-anchor="end">${(ymin+t*dy).toPrecision(3)}</text><text x="${70+t*820}" y="373" text-anchor="middle">${(xmin+t*dx).toPrecision(3)}</text>`).join('')}
      ${payload.traces.map((trace,i) => {let pen=false; const d=trace.x.map((v,j)=>{if(!Number.isFinite(v)||!Number.isFinite(trace.y[j])) {pen=false;return '';} const command=pen?'L':'M';pen=true;return `${command}${x(v).toFixed(2)},${y(trace.y[j]).toFixed(2)}`;}).join(' ');return `<path d="${d}" fill="none" stroke="${colors[i%colors.length]}" stroke-width="2"/>`;}).join('')}
      <text x="480" y="405" text-anchor="middle">${esc(payload.x_label)}</text><text x="16" y="195" transform="rotate(-90 16 195)" text-anchor="middle">${esc(payload.y_label)}</text></svg>
      <div class="study-legend">${payload.traces.map((t,i)=>`<span><i style="background:${colors[i%colors.length]}"></i>${esc(t.label)}</span>`).join('')}</div>`;
  }
  dialog.addEventListener('toggle',event=>{
    const branch=event.target.dataset.outlineBranch;
    if(branch){if(event.target.open)collapsedBranches.delete(branch);else collapsedBranches.add(branch);}
    const id=event.target.dataset.outlineVehicle;
    if(id){if(event.target.open)collapsedVehicles.delete(id);else collapsedVehicles.add(id);}
  },true);
  dialog.addEventListener('click', event => {
    const toggle=event.target.closest('[data-toggle-vehicle], [data-toggle-branch]');
    if(toggle){
      const isVehicle=toggle.hasAttribute('data-toggle-vehicle'),id=isVehicle?toggle.dataset.toggleVehicle:toggle.dataset.toggleBranch;
      const collapsed=isVehicle?collapsedVehicles:collapsedBranches;
      if(collapsed.has(id))collapsed.delete(id);else collapsed.add(id);
      renderOutline();
      dialog.querySelector(`[${isVehicle?'data-toggle-vehicle':'data-toggle-branch'}="${id}"]`)?.focus();return;
    }
    const menu=event.target.closest('.study-row-menu');
    if(menu && event.target.closest('button'))menu.removeAttribute('open');

    const removeVehicle=event.target.closest('[data-remove-vehicle]');
    if(removeVehicle&&!removeVehicle.disabled&&safeToLeave()){navigate(()=>removeVehicles('remove-vehicle',{vehicle_id:removeVehicle.dataset.removeVehicle}));return;}
    const removeSweep=event.target.closest('[data-remove-sweep]');
    if(removeSweep&&!removeSweep.disabled&&safeToLeave()){navigate(()=>removeVehicles('remove-sweep',{sweep_id:removeSweep.dataset.removeSweep}));return;}
    const addSimulation=event.target.closest('[data-add-simulation]');
    if(addSimulation){navigate(()=>openLibrary());return;}
    const sweep = event.target.closest('[data-sweep-vehicle]');
    if(sweep && safeToLeave()){perform(async()=>{await saveEditors();await selectVehicle(sweep.dataset.sweepVehicle);dimensions=[];tab='sweep';editorView('study');render();});return;}
    const variant = event.target.closest('[data-variant]');
    if(variant && safeToLeave()){event.preventDefault();navigate(()=>showVehicle(variant.dataset.variant));return;}
    const tabButton = event.target.closest('[data-study-tab]');
    if (tabButton && safeToLeave()) {navigate(()=>showStudyTab(tabButton.dataset.studyTab)); return;}
    const remove = event.target.closest('[data-remove-dimension]');
    if (remove) {dimensions.splice(Number(remove.dataset.removeDimension),1); renderDimensions();invalidatePreview();return;}
    const openAnalysis = event.target.closest('[data-open-analysis]');
    if (openAnalysis && safeToLeave()) {navigate(()=>openLibrary(openAnalysis.dataset.openAnalysis));return;}
    const removeAnalysis = event.target.closest('[data-remove-analysis]');
    if (removeAnalysis) {perform(()=>post('remove-analysis',{analysis_id:removeAnalysis.dataset.removeAnalysis}));return;}
    const button=event.target.closest('[data-study-action]');
    if (!button) return;
    const action=button.dataset.studyAction;
    button.closest('.study-menu')?.removeAttribute('open');
    if (!['apply','discard'].includes(action) && !safeToLeave()) return;
    perform(async()=> {
      if(action==='launch-study'){await launchStudy();return;}
      if(action==='cancel-study'){
        await cancelBatch();const native=nativeActive();
        if(native){
          await api('/api/operating-points/cancel',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:native.id})});
          nativeProgress={studyId:study.id,run:await api('/api/operating-points/status?id='+encodeURIComponent(native.id),{activity:false})};
        }
        study=await api('/api/studies?id='+study.id);renderRunState();return;
      }
      if(action==='matching-run'){selectedBatch=study.result_sets.filter(r=>r.workflow_ids.includes(resultType)).at(-1)?.id;await renderResults();return;}
      if(action==='result-library') {
        await BobSimStudyRuns.open(study.id, {selected:(study.result_sets.find(r=>r.id===selectedBatch)?.kind||'batch')+':'+selectedBatch,
          onChange:async()=>{study=await api('/api/studies?id='+study.id);await renderResults();},
          onOpen:async run=>{
            study=await api('/api/studies?id='+study.id);tab='results';resultView='plot';
            if(run.kind==='native'){selectedBatch=run.id;resultType='ymd';resultAnalysis='native-ymd';}
            else {selectedBatch=run.id;const batch=study.batches.find(b=>b.id===run.id);if(!batch.analyses.some(a=>a.workflow_id===resultType))resultType=batch.analyses[0].workflow_id;resultAnalysis='';}
            await renderResults();
            if(run.kind==='native')await window.BobSimOperatingPoints.selectRun(run.id);
          }});
        return;
      }
      if(action==='analysis-results'){await showStudyTab('results');selectedBatch=window.BobSimOperatingPoints.selectedRun();resultType='ymd';resultAnalysis='native-ymd';await renderResults();return;}
      if(action==='library'){await openLibrary();return;}
      if(action==='log'){document.getElementById('run-log-menu').open=true;return;}
      if(action==='rename'){
        const name=window.prompt('Study name',study.name);
        if(name!==null && name.trim()){await post('rename',{name:name.trim()});catalog=await api('/api/studies');render();}
        return;
      }
      if(action==='new'){await saveEditors();creating=true;editorView('study');render();return;}
      if(action==='cancel-create'){creating=false;render();return;}
      if(action==='sweep'){tab='sweep';render();return;}
      if (action==='create') {const source=$('#study-create-source').value;if(source==='active'&&state.dirtyVehicle)throw Error('Save the active vehicle in Setup before taking its snapshot.');const name=$('#study-new-name').value;vehicleId=null;dimensions=[];selectedBatch=null;tab='vehicles';await post('create',{name:name||'Vehicle study',source_id:source});creating=false;render();return;}
      if (action==='duplicate') {await post('duplicate',{vehicle_id:vehicleId});await selectVehicle(study.vehicles.at(-1).id);render();}
      if (action==='add-vehicle') {if($('#study-source').value==='active'&&state.dirtyVehicle)throw Error('Save the active vehicle in Setup before taking its snapshot.');await post('add-vehicle',{source_id:$('#study-source').value});await selectVehicle(study.vehicles.at(-1).id);render();}
      if (action==='remove') await removeVehicles('remove-vehicle',{vehicle_id:vehicleId});
      if (action==='promote') await post('promote',{vehicle_id:vehicleId,name:$('#study-vehicle-name').value});
      if (action==='dimension') {
        const vehicle=study.vehicles.find(v=>v.id===$('#study-sweep-source').value),field=vehicle?.fields?.find(f=>f.key===$('#study-sweep-field').value);
        if(!field) throw new Error('Choose a parameter.');
        if(dimensions.some(d=>d.key===field.key))throw Error('This parameter is already in the sweep. Edit its existing values.');
        dimensions.push({...field,label:BobSimVariantSummary.fieldLabel(field),kind:'values',values:JSON.stringify(field.value),start:field.value,end:field.value,count:3});renderDimensions();invalidatePreview();
      }
      if (action==='preview') {
        const payload=sweepPayload();
        if(!payload.dimensions.length)throw Error('Add at least one parameter before previewing.');
        const request=++sweepRequest, identity=study.id;
        const result=await api('/api/studies',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:identity,action:'preview',...payload})});
        if(request!==sweepRequest||tab!=='sweep'||study.id!==identity)return;
        preview=result;preview.payload=payload;
        $('#study-sweep-preview').innerHTML=`<div class="study-preview-summary"><strong>${preview.generated} new variants</strong><span>${preview.additional_runs ?? '—'} additional cases</span><span>${preview.total_runs} total cases</span></div>
          ${preview.excluded_analyses?.length?`<p class="study-hint">New variants excluded from: ${esc(preview.excluded_analyses.join(', '))}.</p>`:''}
          ${!preview.total_runs?'<p class="study-hint">No simulations assigned.</p>':''}
          <details><summary>Generated configurations</summary><ol>${preview.vehicles.map(v=>`<li><strong>${esc(v.name)}</strong> · ${v.changes.map(c=>{const d=dimensions.find(d=>JSON.stringify(d.path)===JSON.stringify(c.path));return esc(`${d?.label||c.path.join('.')} = ${c.value} ${d?.unit||''}`);}).join(' · ')}</li>`).join('')}</ol></details>`;
        $('[data-study-action="generate"]').disabled=false;
      }
      if (action==='generate'&&preview) {const payload=preview.payload;tab='vehicles';await post('generate',payload);}
      if (action==='run'||action==='run-selected') {
        await showStudyTab('run');
      }
      if (action==='cancel') await api(`/api/jobs/${study.batches.find(b=>b.id===selectedBatch).job_id}/cancel`,{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
      if(action==='result-export') {
        const file=await api('/api/packages/export',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({kind:'run',id:study.id,run_id:selectedBatch,run_kind:study.result_sets.find(r=>r.id===selectedBatch)?.kind||'batch'})});
        const link=document.createElement('a');link.href='/files/'+encodeURIComponent(file.path);link.download=file.filename;link.click();return;
      }
      if(action==='report-preview')await renderReport();
      if(action==='report-export') {
        const result=await api('/api/studies/report',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...reportPayload(),action:'export'})});
        const link=document.createElement('a');link.href='/files/'+encodeURIComponent(result.path);link.download='study-report.pdf';link.click();
        if(result.warnings?.length)$('#study-message').textContent=result.warnings.join(' ');
      }
      if(action==='overlay') plotOverlay(await api('/api/studies/series',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(overlayPayload())}));
      if(action==='export') {
        const result=await api('/api/studies/export',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(overlayPayload())});
        const link=document.createElement('a');link.href='/files/'+encodeURIComponent(result.path);link.download='study-comparison.pdf';link.click();
      }
    });
  });
  $('#study-picker').onchange=()=>{if(safeToLeave())perform(async()=>{await saveEditors();editorView('study');study=await api('/api/studies?id='+$('#study-picker').value);creating=false;tab='vehicles';vehicleId=null;dimensions=[];selectedBatch=null;render();});};
  document.getElementById('back-to-study').onclick=()=>perform(returnFromLibrary);
  window.BobSimStudies = {
    open, safeToLeave,
    updateRunState: renderRunState,
    openOperatingRun: async runId => {
      await open();
      if(!study) await post('create',{name:'Vehicle analysis',source_id:'active'});
      await post('attach-operating-run',{run_id:runId});
      await showStudyTab('results');selectedBatch=runId;resultType='ymd';resultAnalysis='native-ymd';await renderResults();
    },
    docked: () => docked,
    switchingEditor: () => switchingEditor,
    leaveWorkspace: view => perform(()=>leaveWorkspace(view)),
    refreshOutline: async () => {
      if(!docked || !study)return;
      study=await api('/api/studies?id='+study.id,{activity:false});renderOutline();renderRunState();
    },
    simulationScope: () => simulationScope,
    setupContext: () => {
      if(!docked || !study)return [];
      const analysis=study.analyses.find(a=>a.id===state.selectedSimulationId);
      const vehicles=study.vehicles.filter(v=>analysis?.vehicle_ids==null||analysis.vehicle_ids.includes(v.id));
      return [['Vehicles',vehicles.map(v=>v.name).join(', ')||'None assigned'],...(analysis?.workflow_id==='ggv'?(analysis.specification||[]).filter(([label])=>label!=='Reference speed'):[])];
    },
    returnFromLibrary,
    editingVehicle: () => editingVehicle,
    clearVehicle: () => {editingVehicle=null;},
    saveVehicle: async body => {
      if(!editingVehicle)throw Error('No study vehicle is open.');
      return api('/api/studies',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'save-loaded-setup',id:editingVehicle.studyId,vehicle_id:editingVehicle.vehicleId,...body})});
    },
    identity: () => study?.id,
    imported: async id => {
      dirty.clear(); creating=false; vehicleId=null; selectedBatch=null; dimensions=[]; tab='vehicles';
      catalog=await api('/api/studies');
      study=await api('/api/studies?id='+id);
      render();
    },
  };
})();
