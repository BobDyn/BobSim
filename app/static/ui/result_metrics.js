/* Shared archive metric table. Values retain their source units and definitions. */
(function(root) {
  const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const numeric=value=>typeof value!=='boolean'&&value!==null&&value!==undefined&&String(value).trim()!==''&&Number.isFinite(Number(value))?Number(value):null;
  const format=value=>numeric(value)!==null?Number(numeric(value).toPrecision(7)).toLocaleString(undefined,{maximumSignificantDigits:7}):
    value===null||value===undefined||/^(nan|none|null)?$/i.test(String(value).trim())?'Unavailable':String(value);
  const title=key=>key.replace(/_(Nm_per_rad|rad_per_mps2|deg_per_g|rad_per_rad|rad_per_m|m_per_rad|m_per_m|g2_mps|mps2|mps|pct|frac|Nm|g2|hz|deg|rad|n|m|s|g)$/, '')
    .replaceAll('_',' ').replace(':',' · ').replace(/\bggv\b/gi,'GGV').replace(/\bymd\b/gi,'YMD')
    .replace(/\blltd\b/gi,'LLTD').replace(/^./,c=>c.toUpperCase());
  function rows(cases) {
    const keys=[...new Set(cases.flatMap(c=>[...Object.keys(c.metrics||{}),...Object.keys(c.metric_details||{})]))];
    return keys.map(key=>({key,values:cases.map(c=>({vehicle:c.vehicle_id,label:c.name||c.label,
      ...(c.metric_details?.[key]||{value:c.metrics?.[key],units:'',description:'',unit_source:'unrecorded'})}))}));
  }
  function mount(host,cases,reference) {
    const all=rows(cases);
    host.innerHTML=`<div class="result-metrics-controls"><input type="search" aria-label="Search metrics" placeholder="Search metrics, units, descriptions"><label><input type="checkbox" data-delta> Δ reference</label><button type="button" data-export>Metrics CSV</button><span data-count class="study-hint"></span></div><div class="study-table-scroll result-metrics-table"></div>`;
    const search=host.querySelector('[type=search]'),delta=host.querySelector('[data-delta]');
    const selected=()=>all.filter(row=>JSON.stringify(row).toLowerCase().includes(search.value.toLowerCase()));
    function draw(){
      const filtered=selected();host.querySelector('[data-count]').textContent=`${filtered.length} / ${all.length} metrics`;
      host.querySelector('.result-metrics-table').innerHTML=`<table><thead><tr><th scope="col">Metric</th>${cases.map(c=>`<th scope="col">${esc(c.name||c.label)}</th>`).join('')}</tr></thead><tbody>${filtered.map(row=>{
        const base=row.values.find(v=>v.vehicle===reference);
        const descriptions=[...new Set(row.values.map(v=>v.description).filter(Boolean))];
        return `<tr><td>${esc(title(row.key))}<small><code>${esc(row.key)}</code></small>${descriptions.map(d=>`<small>${esc(d)}</small>`).join('')}</td>${row.values.map(v=>{
          const sameUnits=base&&v.units===base.units&&numeric(v.value)!==null&&numeric(base.value)!==null;
          const difference=sameUnits?numeric(v.value)-numeric(base.value):null;
          return `<td class="metric-value">${esc(format(v.value))}${v.units?' '+esc(v.units):''}<small>${v.unit_source==='metric identifier'?'Unit from metric identifier':v.unit_source==='unrecorded'?'Unit not recorded':''}</small>${delta.checked?`<small>Δ ${difference===null?'Unavailable':esc(format(difference))+' '+esc(v.units)}</small>`:''}</td>`;
        }).join('')}</tr>`;
      }).join('')}</tbody></table>${filtered.length?'':'<p>No matching metrics.</p>'}`;
    }
    search.oninput=draw;delta.onchange=draw;
    host.querySelector('[data-export]').onclick=()=>{
      const csvCell=value=>'"'+String(typeof value==='string'&&/^[\s]*[=+@-]/.test(value)?"'"+value:value??'').replaceAll('"','""')+'"';
      const csv=[['Metric','Vehicle','Value','Units','Description','Unit source'],...selected().flatMap(r=>r.values.map(v=>[r.key,v.label,numeric(v.value)??v.value,v.units,v.description,v.unit_source]))]
        .map(r=>r.map(csvCell).join(',')).join('\r\n');
      root.BobSimResultChart.download(csv,'study-metrics.csv');
    };
    draw();
  }
  root.BobSimResultMetrics={mount,rows};
})(globalThis);
