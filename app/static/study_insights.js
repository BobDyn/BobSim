/* Study outputs and comparisons use saved inputs and measured outputs. */
(function(root) {
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const number = value => Number.isFinite(value) ? Number(value.toPrecision(6)).toLocaleString(undefined,{maximumSignificantDigits:6}) : '—';
  const metricNames = {
    avg_equilibrium_lltd_front_pct:'Front load-transfer share · derived equilibrium (%)',
    avg_lltd_front_pct:'Front load-transfer share · unloaded rig (%)',
    avg_roll_rate_distribution_front_pct:'Front elastic roll-stiffness share (%)',
    avg_antiroll_geometry_lltd_delta_pct:'Unloaded rig minus roll-stiffness share (percentage points)',
    elastic_roll_stiffness_front_Nm_per_rad:'Front elastic roll stiffness (N·m/rad)',
    elastic_roll_stiffness_rear_Nm_per_rad:'Rear elastic roll stiffness (N·m/rad)',
    avg_motion_ratio_front:'Front motion ratio (wheel/spring)',
    avg_motion_ratio_rear:'Rear motion ratio (wheel/spring)',
  };
  const title = value => metricNames[value] || String(value).replaceAll('_',' ').replace(/^./, c => c.toUpperCase());
  const guides = {
    'four-post': {heading:'Suspension kinematics and load transfer',outputs:['Camber and toe','Motion ratios and roll stiffness','Load transfer and anti-geometry']},
    'ramp-steer': {heading:'Ramp-steer response',outputs:['Lateral acceleration','Yaw response and understeer','Roll and load transfer']},
    'mbd-step-steer': {heading:'Step-steer response',outputs:['Time histories','Yaw and lateral acceleration','Transient metrics']},
    transient: {heading:'Transient and frequency response',outputs:['Time histories','Gain and phase','Transient metrics']},
    'mbd-maneuver': {heading:'Steering maneuver response',outputs:['Time histories','Yaw and sideslip','Lateral acceleration']},
    'steady-state': {heading:'Settled cornering',outputs:['Settled operating points','Cornering and load transfer','Settling diagnostics']},
    ggv: {heading:'Combined acceleration envelope',outputs:['Acceleration envelope','Braking and cornering limits']},
    ymd: {heading:'YMD',outputs:['Yaw moment and lateral acceleration','Steering and sideslip grid']},
    'racing-line': {heading:'Racing-line generation',outputs:['Racing line','Track clearance']},
    'lap-qss': {heading:'Quasistatic lap simulation',outputs:['Lap time','Speed profile','Acceleration and braking']},
  };
  const guide = id => guides[id] || {heading:'Simulation outputs',outputs:['Reports','Signals']};
  function outputsHtml(id) {
    return `<div class="study-output-tags" aria-label="Outputs">${guide(id).outputs.map(value=>`<span>${esc(value)}</span>`).join('')}</div>`;
  }
  const modes = {
    'one-at-a-time':'One parameter varies per variant; all other parameters retain their source values.',
    paired:'Parameters vary together, row by row. Individual parameter effects cannot be separated.',
    combinations:'Every combination of parameter values is included, allowing parameter interactions to be evaluated.'
  };
  function rows(data, cases, parameter, metric, reference, isolated=true) {
    const base=cases.find(c=>c.vehicle_id===reference && c.status==='succeeded');
    const baseline=base?.metrics?.[metric];
    return cases.map(c=>{
      const x=parameter?.values?.[c.vehicle_id], y=c.status==='succeeded'?c.metrics?.[metric]:null;
      const other=Object.entries(data.inputs || {}).filter(([key, values])=>key!==parameter?.key &&
        JSON.stringify(values[c.vehicle_id])!==JSON.stringify(values[reference])).length;
      const valid=Number.isFinite(x)&&Number.isFinite(y);
      const delta=valid&&Number.isFinite(baseline)?y-baseline:null;
      return {id:c.vehicle_id,label:data.vehicles.find(v=>v.id===c.vehicle_id)?.name || c.label,x,y,
        status:c.status,other,accepted:valid&&(!isolated||other===0),delta,
        percent:delta!==null&&baseline!==0?100*delta/Math.abs(baseline):null};
    });
  }
  function csv(rows, context={}) {
    const cell=value=>{
      const text=String(value??'');
      const safe=typeof value==='string' && /^[\s]*[=+@-]/.test(text)?"'"+text:text;
      return '"'+safe.replaceAll('"','""')+'"';
    };
    return [['Vehicle','Parameter','Input unit','Parameter value','Output metric','Metric value','Reference vehicle','Delta from reference','Delta (%)','Other changed inputs','Status','Included in plot'],
      ...rows.map(r=>[r.label,context.parameter?.label,context.parameter?.unit,r.x,context.metric,r.y,context.reference,r.delta,r.percent,r.other,r.status,r.accepted])]
      .map(row=>row.map(cell).join(',')).join('\r\n');
  }
  function mount(host, data, cases, settings={}) {
    if(!host)return;
    const parameters=data?.parameters || [], metrics=[...new Set(cases.filter(c=>c.status==='succeeded').flatMap(c=>Object.keys(c.metrics)))];
    if(!parameters.length || !metrics.length) {
      host.innerHTML=`<div class="study-insight-empty"><h3>Parameter response</h3><p>${!parameters.length?'No numeric parameter variation available for comparison.':'No scalar metrics available from successful cases.'}</p></div>`;return;
    }
    const ids=new Set(cases.map(c=>c.vehicle_id)), vehicles=data.vehicles.filter(v=>ids.has(v.id));
    const options=items=>items.map(([key,label])=>`<option value="${esc(key)}">${esc(label)}</option>`).join('');
    host.innerHTML=`<section class="study-sensitivity"><div class="study-section-head"><div><h3>Sensitivity analysis</h3></div><button type="button" data-sensitivity-export>Export comparison CSV</button></div>
      <div class="study-sensitivity-controls"><label>Parameter<select data-sensitivity="parameter">${options(parameters.map(p=>[p.key,p.label+(p.unit?' ('+p.unit+')':'')]))}</select></label><label>Output metric<select data-sensitivity="metric">${options(metrics.map(m=>[m,title(m)]))}</select></label>${settings.externalReference?'':`<label>Reference vehicle<select data-sensitivity="reference">${options(vehicles.map(v=>[v.id,v.name]))}</select></label>`}</div>
      <label class="study-isolate"><input type="checkbox" data-sensitivity="isolated" checked>Isolate parameter</label>
      <p class="study-hint" data-sensitivity-note aria-live="polite"></p><div data-sensitivity-chart class="study-sensitivity-chart"></div>
      <details><summary>Values and baseline differences</summary><div class="study-table-scroll" data-sensitivity-table></div></details></section>`;
    const field=name=>name==='reference'&&settings.externalReference?{value:settings.reference}:host.querySelector(`[data-sensitivity="${name}"]`);
    const preferred=metrics.find(m=>m==='avg_equilibrium_lltd_front_pct') || metrics.find(m=>/understeer_gradient|avg_lltd_front_pct|ay_gain|lap_time/.test(m));
    if(preferred)field('metric').value=preferred;
    for(const key of ['parameter','metric','reference']) {
      const input=field(key), value=settings[key];
      if(value && input.options && [...input.options].some(o=>o.value===value))input.value=value;
    }
    field('isolated').checked=settings.isolated!==false;
    const selected=()=>({parameter:parameters.find(p=>p.key===field('parameter').value), metric:field('metric').value,
      reference:field('reference').value, isolated:field('isolated').checked});
    function draw() {
      const selection=selected(), values=rows(data,cases,selection.parameter,selection.metric,selection.reference,selection.isolated);
      const points=values.filter(r=>r.accepted).sort((a,b)=>a.x-b.x);
      settings.onChange?.({...selection,parameter:selection.parameter.key},values.filter(r=>!selection.isolated||r.other===0).map(r=>r.id));
      const excluded=values.filter(r=>r.other>0).length;
      const base=values.find(r=>r.id===selection.reference);
      host.querySelector('[data-sensitivity-note]').textContent=`${points.length} of ${values.length} cases plotted. `+
        (selection.isolated?`${excluded} cases change other inputs and are excluded. `:'Combined parameter changes included. ')+
        (!Number.isFinite(base?.y)?'Reference metric unavailable; deltas undefined.':base.y===0?'Zero reference; percentage delta undefined.':'Deltas relative to reference.');
      host.querySelector('[data-sensitivity-table]').innerHTML=`<table><thead><tr><th>Vehicle</th><th>Input</th><th>Output</th><th>Δ reference</th><th>Δ %</th><th>Status</th></tr></thead><tbody>${values.map(r=>`<tr><td>${esc(r.label)}</td><td>${number(r.x)}</td><td>${number(r.y)}</td><td>${number(r.delta)}</td><td>${number(r.percent)}</td><td>${esc(r.status)}${r.other?' · '+r.other+' other inputs changed':''}</td></tr>`).join('')}</tbody></table>`;
      const chart=host.querySelector('[data-sensitivity-chart]');
      if(!points.length){chart.innerHTML='<p>No comparable cases for the selected parameter and filter.</p>';return;}
      const xmin=Math.min(...points.map(p=>p.x)), xmax=Math.max(...points.map(p=>p.x));
      const ymin=Math.min(...points.map(p=>p.y)), ymax=Math.max(...points.map(p=>p.y));
      const dx=xmax-xmin || Math.max(Math.abs(xmin)*.1,1),dy=ymax-ymin || Math.max(Math.abs(ymin)*.1,1);
      const lowx=xmin-.06*dx,lowy=ymin-.12*dy,spanx=(xmax-xmin)+.12*dx,spany=(ymax-ymin)+.24*dy;
      const x=v=>85+790*(v-lowx)/spanx,y=v=>290-245*(v-lowy)/spany;
      chart.innerHTML=`<svg viewBox="0 0 940 370" role="img" aria-label="${esc(title(selection.metric))} versus ${esc(selection.parameter.label)}">
        ${[0,.25,.5,.75,1].map(t=>`<path d="M85 ${290-t*245}H875" stroke="var(--line)"/><text x="76" y="${294-t*245}" text-anchor="end">${number(lowy+t*spany)}</text><text x="${85+t*790}" y="314" text-anchor="middle">${number(lowx+t*spanx)}</text>`).join('')}
        ${selection.isolated&&points.length>1?`<path d="${points.map((p,i)=>(i?'L':'M')+x(p.x)+' '+y(p.y)).join(' ')}" stroke="var(--blue)" fill="none" stroke-width="2"/>`:''}
        ${points.map(p=>`<circle cx="${x(p.x)}" cy="${y(p.y)}" r="${p.id===selection.reference?6:4}" fill="${p.id===selection.reference?'var(--ink)':'var(--blue)'}" tabindex="0"><title>${esc(p.label)} · ${number(p.x)} → ${number(p.y)} · Δ ${number(p.delta)}</title></circle>`).join('')}
        <text x="480" y="351" text-anchor="middle">${esc(selection.parameter.label)}${selection.parameter.unit?' ('+esc(selection.parameter.unit)+')':''}</text><text x="85" y="21">${esc(title(selection.metric))}</text></svg>`;
    }
    host.querySelectorAll('select,input').forEach(input=>input.onchange=draw);
    host.querySelector('[data-sensitivity-export]').onclick=()=>{
      const s=selected(), content=`${csv(rows(data,cases,s.parameter,s.metric,s.reference,s.isolated),{...s,reference:data.vehicles.find(v=>v.id===s.reference)?.name})}\r\n`;
      const url=URL.createObjectURL(new Blob([content],{type:'text/csv;charset=utf-8'}));
      const a=document.createElement('a');a.href=url;a.download='parameter-response.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
    };
    draw();
  }
  root.BobSimStudyInsights={guide,outputsHtml,modes,rows,csv,mount,number,title};
})(globalThis);
