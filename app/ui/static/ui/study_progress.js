/* Execution summaries derived from recorded statuses; no estimated solver percentages. */
(function (root) {
  'use strict';
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const active = status => ['queued','running'].includes(status);
  const statusLabel = status => ({succeeded:'Completed',complete:'Completed',running:'Running',queued:'Queued',failed:'Failed',cancelled:'Cancelled',interrupted:'Interrupted',unresolved:'Unresolved'}[status] || status);
  const elapsed = seconds => !Number.isFinite(seconds) ? '' : seconds < 60 ? `${Math.floor(seconds)} s`
    : `${Math.floor(seconds / 60)}m ${Math.floor(seconds % 60)}s`;

  function failure(message) {
    const lines=message.trim().split(/\r?\n/);
    const reason=lines.filter(line=>/^\w+(Error|Exception):/.test(line)).at(-1) || lines.at(-1);
    const summary=reason.replace(/^\w+(Error|Exception):\s*/, '') || 'Simulation failed';
    const details=lines.length>1 ? `<details><summary>Diagnostics</summary><pre>${esc(message)}</pre></details>` : '';
    return `<small class="study-error">${esc(summary)}</small>${details}`;
  }
  function groups(batch, now = Date.now() / 1000, workflows = []) {
    const analyses = new Map((batch.analyses || []).map(a => [a.id,a]));
    const names = new Map((batch.vehicles || []).map(v => [v.id,v.name]));
    const result = new Map();
    for(const item of batch.cases || []) {
      const analysis = analyses.get(item.analysis_id) || {};
      const key = analysis.workflow_id || item.analysis_id;
      if(!result.has(key))result.set(key,{id:key,name:workflows.find(w=>w.id===key)?.label || (analysis.workflow_id==='ymd'?'YMD':analysis.name || key),rows:[]});
      const group=result.get(key);
      const name=names.get(item.vehicle_id) || item.label;
      const multiple=(batch.analyses || []).filter(a=>a.workflow_id===key).length>1;
      group.rows.push({name:multiple?`${name} · ${analysis.name}`:name,status:item.status,
        detail:item.phase || '',error:item.error || '',
        elapsed:elapsed(item.duration_s ?? (item.started_at == null ? null : (item.ended_at ?? now)-item.started_at))});
    }
    return [...result.values()].map(group=>({...group,total:group.rows.length,
      completed:group.rows.filter(r=>r.status==='succeeded').length,
      finished:group.rows.filter(r=>!active(r.status)).length,
      running:group.rows.filter(r=>r.status==='running').length,
      failed:group.rows.filter(r=>r.status==='failed').length,
      unit:'cases'}));
  }

  function nativeGroup(run) {
    const rows=run.speeds.map(speed=>{
      const cells=Object.values(run.cells || {}).filter(c=>c.speed===speed);
      const accepted=cells.filter(c=>c.accepted===true).length;
      const status=accepted===117?'succeeded':run.status==='running'?(cells.length?'running':'queued'):
        ['succeeded','complete'].includes(run.status)?'unresolved':run.status;
      return {name:`${speed} m/s`,status,detail:`${accepted} / 117 accepted`,elapsed:'',accepted};
    });
    const completed=rows.reduce((sum,row)=>sum+row.accepted,0);
    return {id:'native-ymd',name:'YMD',rows,total:rows.length*117,completed,finished:completed,
      running:rows.filter(r=>r.status==='running').length,failed:run.status==='failed'?1:0,unit:'points'};
  }

  function render(host, {batch, native, job, now, workflows} = {}) {
    if(native && !active(native.status) && (!batch || native.created < (batch.created_at || 0)))native=null;
    if(batch && !active(batch.status) && native && (active(native.status) || native.created > (batch.created_at || 0)))batch=null;
    if(!batch && !native){host.hidden=true;host.replaceChildren();return;}
    host.hidden=false;
    const entries=[...(batch?groups(batch,now,workflows):[]),...(native?[nativeGroup(native)]:[])];
    const running=(batch && active(batch.status)) || (native && active(native.status));
    const key=[batch?.id,native?.id].filter(Boolean).join('/');
    const previous=host.dataset.runKey===key;
    const wasOpen=previous?host.querySelector('details')?.open:running;
    const outputOpen=previous && host.querySelector('.study-execution-output')?.open;
    const scroll=previous?host.querySelector('.study-execution-groups')?.scrollTop || 0:0;
    const openGroups=new Set([...host.querySelectorAll('[data-progress-group][open]')].map(e=>e.dataset.progressGroup));
    const focused=host.contains(document.activeElement)?document.activeElement.closest('[data-progress-group]')?.dataset.progressGroup || 'summary':null;
    host.dataset.runKey=key;
    const totalCases=batch?.cases?.length || 0;
    const completedCases=batch?.cases?.filter(c=>c.status==='succeeded').length || 0;
    const caption=[batch?`${completedCases} / ${totalCases} cases completed`:'',native?`${entries.at(-1).completed} / ${entries.at(-1).total} points accepted`:''].filter(Boolean).join(' · ');
    host.innerHTML=`<details class="study-execution" ${wasOpen?'open':''}><summary>${running?'Run progress':'Last run'} <span>${esc(caption)}${running?' · Running':''}</span></summary>
      <div class="study-execution-groups">${entries.map(group=>`<details data-progress-group="${esc(group.id)}" data-complete="${group.completed===group.total}" data-failed="${Boolean(group.failed)}" ${previous?(openGroups.has(group.id)?'open':''):'open'}>
        <summary><strong>${esc(group.name)}</strong><span>${group.completed} / ${group.total} ${group.unit==='points'?'accepted':'completed'}${group.running?` · ${group.running} running`:''}${group.failed?` · ${group.failed} failed`:''}</span></summary>
        <progress max="${group.total}" value="${group.unit==='points'?group.completed:group.finished}" aria-label="${esc(group.name)} ${group.unit==='points'?'accepted points':'finished cases'}"></progress>
        <ul>${group.rows.map(row=>`<li data-status="${esc(row.status)}"><span>${esc(row.name)}</span><strong>${esc(statusLabel(row.status))}</strong><span>${esc(row.elapsed)}</span>${row.detail?`<small>${esc(row.detail)}</small>`:''}${row.error?failure(row.error):''}</li>`).join('')}</ul>
      </details>`).join('')}</div>
      ${running && job?.log?`<details class="study-execution-output" ${outputOpen?'open':''}><summary>Latest solver output</summary><pre>${esc(job.log.trim().split('\n').slice(-5).join('\n'))}</pre></details>`:''}</details>`;
    host.querySelector('.study-execution-groups').scrollTop=scroll;
    if(focused==='summary')host.querySelector('summary')?.focus({preventScroll:true});
    else if(focused) [...host.querySelectorAll('[data-progress-group]')].find(e=>e.dataset.progressGroup===focused)?.querySelector('summary')?.focus({preventScroll:true});
  }
  root.BobSimStudyProgress={groups,nativeGroup,render};
})(typeof window==='undefined'?globalThis:window);
