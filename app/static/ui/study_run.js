/* Review of configured execution. Controllers own settings, requests and jobs. */
(() => {
  'use strict';
  const esc=BobSimForms.escape;
  function mount(host,{study,selection,sources=[],onChange}) {
    const cases=study.run_plan?.cases||[],error=study.run_plan?.error||'';
    const native=study.operating_points;
    const source=sources.find(s=>s.id===native?.source_id);
    const groups=study.analyses.map(a=>({...a,vehicles:cases.filter(c=>c.analysis_id===a.id)
      .map(c=>study.vehicles.find(v=>v.id===c.vehicle_id))}));
    const validNative=Boolean(source&&native?.speeds?.length);
    host.innerHTML=`<section class="study-run-review"><header class="study-section-head"><div><h2>Run study</h2><p>${esc(study.name)}</p></div><button type="button" data-study-tab="results">View results</button></header>
      <section class="study-run-section"><header><label><input type="checkbox" data-run-scope="vehicles" ${selection.vehicles?'checked':''} ${!cases.length?'disabled':''}> Vehicle simulations</label><span>${cases.length} cases</span></header>
        ${error?`<p class="study-error" role="alert">${esc(error)}</p>`:''}
        ${groups.length?`<div class="study-table-scroll"><table class="study-analysis-table"><thead><tr><th>Simulation</th><th>Vehicles / specification</th><th>Cases</th><th></th></tr></thead><tbody>${groups.map(a=>`<tr><td><strong>${esc(a.name)}</strong><small>${esc(a.model?.fidelity||'')}${a.parent_analysis_id?' · Required input':''}</small></td><td>${a.vehicles.length<=4?a.vehicles.map(v=>`<button class="result-quantity-link" type="button" data-variant="${esc(v.id)}">${esc(v.name)}</button>`).join(', '):`<details><summary>${a.vehicles.length} vehicles</summary>${a.vehicles.map(v=>esc(v.name)).join(', ')}</details>`}${a.specification?.length?`<dl class="run-specification">${a.specification.map(([label,value])=>`<div><dt>${esc(label)}</dt><dd>${esc(value)}</dd></div>`).join('')}</dl>`:''}</td><td>${a.vehicles.length||'Not assigned'}</td><td><button type="button" data-open-analysis="${esc(a.id)}" aria-label="Edit ${esc(a.name)}">Edit</button></td></tr>`).join('')}</tbody></table></div>`:'<p>No vehicle simulations configured.</p>'}
        <button type="button" data-add-simulation>Add simulation</button></section>
      ${native?`<section class="study-run-section"><header><label><input type="checkbox" data-run-scope="native" ${selection.native?'checked':''}> YMD</label><span>${native.speeds.length} speed slices</span></header><p><strong>${esc(source?.label||'Compiled vehicle unavailable')}</strong></p><p>${native.speeds.map(esc).join(', ')} m/s · ${native.workers} workers</p><p>Separate calibration · Study variants excluded.</p>${validNative?'':'<p class="study-error">Select an available compiled vehicle in YMD setup.</p>'}<button type="button" data-study-tab="operating">Edit YMD</button></section>`:''}
      <footer class="study-run-launch"><div><strong data-run-total></strong><p data-run-readiness role="status"></p></div><button class="study-primary" type="button" data-study-action="launch-study">Run simulation</button><button type="button" class="danger-button" data-study-action="cancel-study" hidden>Cancel run</button></footer></section>`;
    let active=false,submitting=false;
    function update(state={}) {
      active=state.active??active;submitting=state.submitting??submitting;
      const count=selection.vehicles?cases.length:0, slices=selection.native?native?.speeds.length||0:0;
      const blocked=selection.vehicles&&error||selection.native&&!validNative;
      host.querySelector('[data-run-total]').textContent=[count?`${count} vehicle cases`:'',slices?`${slices} YMD speed slices`:''].filter(Boolean).join(' · ')||'No simulations selected';
      host.querySelector('[data-run-readiness]').textContent=submitting?'Starting simulations…':active?'Study running · progress above':blocked?'Resolve the setup items above.':count||slices?'Ready to run':'Select a configured simulation.';
      const launch=host.querySelector('[data-study-action="launch-study"]');
      launch.hidden=active;launch.disabled=submitting||Boolean(blocked)||!(count||slices);
      host.querySelector('[data-study-action="cancel-study"]').hidden=!active;
      host.querySelectorAll('[data-run-scope]').forEach(input=>{
        const scope=input.dataset.runScope;
        input.disabled=active||submitting||(scope==='vehicles'&&!cases.length);
        input.closest('header').querySelector('span').textContent=(selection[scope]?'':'Not included · ')+
          (scope==='vehicles'?`${cases.length} cases`:`${native.speeds.length} speed slices`);
      });
    }
    host.querySelectorAll('[data-run-scope]').forEach(input=>{input.onchange=()=>{selection[input.dataset.runScope]=input.checked;update();onChange?.(selection);};});
    update();return {update};
  }
  globalThis.BobSimStudyRun=Object.freeze({mount});
})();
