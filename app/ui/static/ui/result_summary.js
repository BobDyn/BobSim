/* Scientific result presentation. Callers own data loading, selection and persistence. */
(() => {
  'use strict';
  const esc = BobSimForms.escape;
  const format = value => value === null || value === undefined ? 'Unavailable' :
    typeof value === 'number' ? value.toLocaleString(undefined, {maximumSignificantDigits:4}) : String(value);
  const quantity = row => row.units==='s' && typeof row.value==='number' && /lap.time/i.test(row.display?.label||'')
    ? row.value.toFixed(3) : format(row.value);
  const displayObservation = row => row.units==='g' && typeof row.value==='number'
    ? {...row,value:row.value*9.80665,units:'m/s²'} : row;
  const condition = values => Object.entries(values || {}).map(([key,value]) => {
    const labels = {speed_mps:'Speed', frequency_hz:'Frequency', sideslip_deg:'Sideslip', steering_deg:'Steering'};
    const units = {speed_mps:'m/s', frequency_hz:'Hz', sideslip_deg:'°', steering_deg:'°'};
    return `${labels[key] || key}: ${format(value)}${units[key] ? ' ' + units[key] : ''}`;
  }).join(' · ');
  const acceptance = row => ({source_acceptance:'Solver acceptance passed', source_feasibility:'Source feasibility passed',
    unassessed:'Acceptance not assessed', rejected:'Rejected'})[row.validation] || 'Acceptance not recorded';

  const catalog=BobSimResultCatalog;
  const observations=catalog.observations;
  const contextLabel=value=>value==='summary'?'Report summary':value==='other'?'Other recorded conditions':format(Number(value))+' m/s';

  function mount(host, cases, reference, options = {}) {
    const base = cases.find(c => c.vehicle_id === reference) || cases[0];
    if (!base) {host.textContent='No recorded results.';return;}
    cases=[base,...cases.filter(c=>c!==base)];
    const all = observations(cases).filter(r=>r.scope!=='operating_point');
    const primary = all.filter(r=>r.display.primary);
    const contexts = catalog.conditions(all);
    let selected = contexts.includes(String(options.condition)) ? String(options.condition) : contexts[0] || 'summary';
    let views=options.views||base.results.views||[],group=options.group||'',tablePage=0;
    const pageSize=25;
    const models = [...new Set(cases.map(c => {
      const {basis,model}=c.results.method;
      const fidelity=globalThis.BobSimStudyPlan?.displayModel(model,c.workflow_id)?.fidelity ?? model.fidelity;
      return fidelity&&!basis.toLowerCase().includes(fidelity.toLowerCase())?`${basis} · ${fidelity}`:basis;
    }))];
    host.classList.add('result-summary');
    host.innerHTML = `<div class="result-basis"><span>${esc(models.join(' / '))}</span></div>
      <nav class="result-groups" data-groups aria-label="Result groups"></nav>
      <div class="result-summary-heading"><strong>${cases.length>1?esc(cases.length+' vehicles · '+base.label+' reference'):esc(base.label)}</strong><label ${options.externalCondition||contexts.length<2?'hidden':''}>Operating condition<select data-condition aria-label="Result operating condition">${contexts.map(s=>`<option value="${esc(s)}">${esc(contextLabel(s))}</option>`).join('') || '<option value="summary">Report summary</option>'}</select></label></div>
      <div class="result-key-values" data-values></div><section class="result-definition" data-inspect hidden></section>
      <details data-method><summary>Method &amp; correlation</summary>${cases.map(c=>{
        const m=c.results.method;
        return `<section><strong>${esc(c.label)} · ${esc(m.basis)}</strong><p>${esc(m.interpretation)}</p><p>${esc(m.assumptions)}</p>
          <dl><dt>Measured counterpart</dt><dd>${esc(m.correlation.observable)}</dd><dt>Matched conditions</dt><dd>${esc(m.correlation.match_conditions.join(' · '))}</dd><dt>Correlation</dt><dd>${esc(m.correlation.label)}</dd></dl></section>`;
      }).join('')}</details>
      <details data-all><summary>Result values <span data-count></span></summary><div class="result-metrics-controls"><input type="search" data-search aria-label="Search result quantities" placeholder="Find quantity…"><label><input type="checkbox" data-additional ${primary.length?'':'checked'}> Additional outputs</label><button type="button" data-download>Summary JSON</button></div><div data-table class="study-table-scroll result-metrics-table"></div><div class="result-table-pages"><button type="button" data-prev aria-label="Previous result values">←</button><span data-range role="status"></span><button type="button" data-next aria-label="Next result values">→</button></div></details>`;
    const detailsHost=options.detailsHost;
    if(detailsHost){detailsHost.classList.add('result-summary');detailsHost.replaceChildren(host.querySelector('[data-method]'),host.querySelector('[data-all]'));}
    const find=selector=>host.querySelector(selector)||detailsHost?.querySelector(selector);
    const selector=find('[data-condition]');selector.value=selected;selector.disabled=contexts.length<2;
    const matches = row => catalog.matches(row,selected)&&(!group||row.display.group===group);
    function drawGroups() {
      const families=catalog.groups(all,views);
      if(group&&!families.some(g=>g.label===group))group='';
      const target=find('[data-groups]');
      const totals={label:'Overview',quantities:new Set(primary.map(r=>r.definition)).size,views:views.length};
      target.innerHTML=[totals,...families].map((item,index)=>{
        const value=index?item.label:'';
        const count=[item.quantities?`${item.quantities} quantities`:'',item.views?`${item.views} views`:''].filter(Boolean).join(' · ');
        return `<button type="button" data-group="${esc(value)}" aria-pressed="${String(value===group)}"><span>${esc(item.label)}</span></button>`;
      }).join('');
      target.hidden=families.length<2;
    }
    function inspect(row) {
      const trigger=document.activeElement;
      const target=host.querySelector('[data-inspect]');target.hidden=false;
      target.innerHTML=`<div class="result-definition-heading"><strong>${esc(row.display.label)}</strong><button type="button" aria-label="Close result definition">×</button></div><p>${esc(row.spec.description)}</p>
        <dl><dt>Stored units</dt><dd>${esc(row.units)}</dd><dt>Condition</dt><dd>${esc(condition(row.conditions) || 'Report summary; see archived procedure')}</dd><dt>Acceptance</dt><dd>${esc(acceptance(row))}</dd>
        <dt>Frame / reference point</dt><dd>${esc(row.frame)} · ${esc(row.reference_point)}</dd><dt>Calculation</dt><dd>${esc(row.method)} · definition v${esc(row.spec.version)}</dd></dl>
        ${row.reason?`<p>${esc(row.reason)}</p>`:''}<details><summary>Definition &amp; provenance</summary><pre>${esc(JSON.stringify({definition:row.spec, calculation:row.calculation, source:row.source, sign_convention:row.sign_convention},null,2))}</pre></details>`;
      target.tabIndex=-1;target.setAttribute('aria-label','Result definition');target.focus();
      target.querySelector('button').onclick=()=>{target.hidden=true;if(trigger?.isConnected)trigger.focus();};
    }
    function drawTable() {
      const query=find('[data-search]').value.toLowerCase();
      const extra=find('[data-additional]').checked;
      const filtered=all.filter(r=>matches(r)&&(extra||r.display.primary)&&
        `${r.display.label} ${r.display.group} ${r.spec.description} ${r.units}`.toLowerCase().includes(query));
      find('[data-count]').textContent=`· ${filtered.length} observations`;
      if(!find('[data-all]').open)return;
      tablePage=Math.max(0,Math.min(tablePage,Math.ceil(filtered.length/pageSize)-1));
      const start=tablePage*pageSize,rows=filtered.slice(start,start+pageSize);
      find('[data-prev]').disabled=tablePage===0;
      find('[data-next]').disabled=start+pageSize>=filtered.length;
      find('[data-range]').textContent=filtered.length?`${start+1}–${start+rows.length} of ${filtered.length}`:'0 results';
      // Explicit case rows preserve different conditions/units/methods. No implicit
      // averaging, interpolation or subtraction between incompatible results.
      find('[data-table]').innerHTML=`<table><thead><tr><th>Quantity</th>${cases.length>1?'<th>Vehicle</th>':''}<th>Condition</th><th>Value</th><th>Acceptance</th></tr></thead><tbody>${rows.map((r,i)=>`<tr><th scope="row"><button type="button" class="result-quantity-link" data-result="${i}">${esc(r.display.label)}</button></th>${cases.length>1?`<td>${esc(r.vehicle)}</td>`:''}<td>${esc(condition(r.conditions)||'Report summary')}</td><td>${esc(quantity(displayObservation(r)))}${r.value!==null?' '+esc(displayObservation(r).units):''}</td><td>${esc(acceptance(r))}</td></tr>`).join('')}</tbody></table>${rows.length?'':'<p>No matching results at this condition.</p>'}`;
      find('[data-table]').onclick=e=>{const button=e.target.closest('[data-result]');if(button)inspect(rows[Number(button.dataset.result)]);};
    }
    function draw() {
      const cards=catalog.headlines(all,cases,selected,group),inspectRows=[];
      const valueHtml=stored=>{const row=displayObservation(stored);return `${esc(quantity(row))}${row.value!==null?` <small>${esc(row.units)}</small>`:''}`;};
      host.querySelector('[data-values]').innerHTML=cards.map(card=>{
        if(cases.length===1){
          const row=card.values[0].row,index=inspectRows.push(row)-1;
          return `<button type="button" class="result-key-value" data-card="${index}"><span>${esc(card.display.label)}</span><strong>${valueHtml(row)}</strong><small>${esc(condition(row.conditions)||'Report summary')}</small></button>`;
        }
        return `<article class="result-key-value result-comparison-card"><span>${esc(card.display.label)}</span>${card.values.map(value=>{
          const row=value.row,index=row?inspectRows.push(row)-1:-1;
          return `<button class="result-comparison-value" type="button" data-card="${index}" ${row?'':'disabled'}><span>${esc(value.vehicle)}</span><strong>${row?valueHtml(row):'Not recorded'}</strong><small>${row?esc(condition(row.conditions)||'Report summary'):'At this condition'}</small></button>`;
        }).join('')}</article>`;
      }).join('') || '<p class="study-hint">No single-value summary at this condition. Curves and recorded values retain the operating-point detail.</p>';
      host.querySelector('[data-values]').onclick=e=>{const button=e.target.closest('[data-card]');if(button&&!button.disabled)inspect(inspectRows[Number(button.dataset.card)]);};
      host.querySelector('[data-inspect]').hidden=true;drawTable();
    }
    selector.onchange=()=>{selected=selector.value;tablePage=0;options.onCondition?.(selected);draw();};
    find('[data-groups]').onclick=event=>{
      const button=event.target.closest('[data-group]');if(!button)return;
      group=button.dataset.group;tablePage=0;drawGroups();draw();options.onGroup?.(group);
      find('[data-groups]').querySelectorAll('[data-group]').forEach(b=>{if(b.dataset.group===group)b.focus();});
    };
    find('[data-all]').ontoggle=drawTable;
    find('[data-search]').oninput=()=>{tablePage=0;drawTable();};
    find('[data-additional]').onchange=()=>{tablePage=0;drawTable();};
    find('[data-prev]').onclick=()=>{tablePage--;drawTable();};
    find('[data-next]').onclick=()=>{tablePage++;drawTable();};
    find('[data-download]').onclick=()=>BobSimResultChart.download(JSON.stringify({cases},null,2),'study-results.json','application/json');
    drawGroups();draw();
    return {
      setCondition(value){if(contexts.includes(String(value))){selected=String(value);selector.value=selected;tablePage=0;draw();}},
      setViews(value){views=value;drawGroups();draw();},
      setGroup(value){group=value;tablePage=0;drawGroups();draw();},
      getGroup(){return group;},
    };
  }
  globalThis.BobSimResultSummary=Object.freeze({mount,observations,condition,displayObservation});
})();
