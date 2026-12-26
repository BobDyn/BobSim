/* Pure discovery and selection of result quantities. No DOM, networking or app state. */
(() => {
  'use strict';
  const identity = row => row.definition;
  function observations(cases) {
    return cases.flatMap(c=>c.results.results.map(row=>({...row,vehicle:c.label,vehicle_id:c.vehicle_id,
      spec:c.results.definitions[row.definition],display:c.results.presentation[row.definition]})));
  }
  function conditions(rows) {
    const speeds=[...new Set(rows.filter(r=>r.scope!=='summary').map(r=>r.conditions.speed_mps).filter(Number.isFinite))].sort((a,b)=>a-b);
    return [...(rows.some(r=>r.scope==='summary')?['summary']:[]),...speeds.map(String),
      ...(rows.some(r=>r.scope!=='summary'&&!Number.isFinite(r.conditions.speed_mps))?['other']:[])];
  }
  function matches(row, condition) {
    if(condition==='summary')return row.scope==='summary';
    if(condition==='other')return row.scope!=='summary'&&!Number.isFinite(row.conditions.speed_mps);
    return row.scope!=='summary'&&row.conditions.speed_mps===Number(condition);
  }
  function groups(rows, views=[]) {
    const result=new Map();
    const ensure=label=>{if(!result.has(label))result.set(label,{label,quantities:new Set(),views:0});return result.get(label);};
    for(const row of rows)if(row.display.primary && row.display.group!=='Operating conditions')ensure(row.display.group).quantities.add(identity(row));
    for(const view of views)ensure(view.presentation.group).views++;
    return [...result.values()].map(g=>({...g,quantities:g.quantities.size})).sort((a,b)=>a.label.localeCompare(b.label));
  }
  function headlines(rows,cases,condition,group='') {
    const selected=rows.filter(r=>matches(r,condition)&&r.display.primary&&(!group||r.display.group===group));
    const byDefinition=new Map();
    for(const row of selected)if(!byDefinition.has(identity(row)))byDefinition.set(identity(row),row);
    return [...byDefinition.values()].sort((a,b)=>a.display.priority-b.display.priority||a.display.label.localeCompare(b.display.label))
      .filter(row=>cases.every(c=>selected.filter(r=>identity(r)===identity(row)&&r.vehicle_id===c.vehicle_id).length<=1))
      .slice(0,4).map(row=>({display:row.display,definition:row.definition,values:cases.map(c=>({
        vehicle:c.label,vehicle_id:c.vehicle_id,row:selected.find(r=>identity(r)===identity(row)&&r.vehicle_id===c.vehicle_id)||null}))}));
  }
  globalThis.BobSimResultCatalog=Object.freeze({observations,conditions,matches,groups,headlines});
})();
