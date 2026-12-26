/* A fixture-only preview of the production form renderer. Never calls app APIs. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const field = (name, label, kind, value, group, unit) => ({
    key: JSON.stringify([name]), path: [name], label, kind, value, group, unit,
    ...(kind === 'list' ? {array_shape: [value.length], array_element_kind: 'number', coordinate: false} : {}),
  });
  const fixtures = {
    'four-post': {title: 'Four Post', fields: [
      field('heave_amplitude', 'Heave amplitude', 'number', 0.025, 'Simulation', 'm'),
      field('roll_amplitude', 'Roll amplitude', 'number', 3, 'Simulation', 'deg'),
      field('lateral_force', 'Lateral force', 'number', 1000, 'Loads', 'N'),
      field('brake_share', 'Front brake share', 'number', 0.6, 'Loads'),
      field('workers', 'Workers', 'integer', 2, 'Execution'),
    ]},
    response: {title: 'Transient response', fields: [
      {...field('maneuver', 'Input', 'select', 'sine', 'Simulation'), choices: ['ramp', 'step', 'sine']},
      field('speed', 'Velocity', 'number', 15, 'Simulation', 'm/s'),
      field('amplitude', 'Handwheel amplitude', 'number', 10, 'Steering', 'deg'),
      field('frequency', 'Frequency', 'number', 1, 'Steering', 'Hz'),
      field('tolerance', 'Relative tolerance', 'number', 1e-6, 'Numerics'),
    ]},
    ggv: {title: 'GGV', fields: [
      field('speeds', 'Velocities', 'list', [5, 10, 15, 20, 25], 'Simulation', 'm/s'),
      field('points', 'Angular samples', 'integer', 32, 'Simulation'),
      field('residual', 'Residual tolerance', 'number', 1e-6, 'Numerics'),
      field('report', 'Generate report', 'boolean', true, 'Report'),
    ]},
    ymd: {title: 'YMD', fields: BobSimNativeYmd.fields(
      {source_id: 'fixture'}, [{id: 'fixture', label: 'Compiled MBD vehicle'}],
    )},
  };

  function render() {
    const fixture = fixtures[$('example').value];
    const disabled = $('preview-state').value === 'disabled';
    $('title').textContent = fixture.title;
    $('preview').innerHTML = BobSimForms.analysis(fixture.fields, {disabled});
    $('definitions').textContent = JSON.stringify(fixture.fields, null, 2);
    $('validate').disabled = disabled;
    BobSimStudyProgress.render($('progress-preview'),{batch:{id:'fixture',created_at:0,status:'running',
      analyses:[{id:'rig',workflow_id:'four-post',name:'FourPostEval'},{id:'ggv',workflow_id:'ggv',name:'GGV'}],
      vehicles:[{id:'baseline',name:'Baseline'},{id:'variant',name:'Variant 1'}],cases:[
        {analysis_id:'rig',vehicle_id:'baseline',status:'succeeded',duration_s:8},
        {analysis_id:'rig',vehicle_id:'variant',status:'running',duration_s:4},
        {analysis_id:'ggv',vehicle_id:'baseline',status:'queued'},
        {analysis_id:'ggv',vehicle_id:'variant',status:'queued'},
      ]}});

    $('results-preview').innerHTML = BobSimResultHeader.render({
      types:[[$('example').value,fixture.title]],type:$('example').value,
      savedRuns:[{id:'fixture',selector_label:'Front stiffness study'}],analyses:[],analysis:'',runs:[{id:'baseline',selector_label:'Baseline'}],
      selected:{id:'fixture',kind:'batch',selector_label:fixture.title,status:disabled?'running':'succeeded'},
      selectedResult:'baseline',status:disabled?'Running':'Succeeded',
    }) + BobSimResultPlot.navigation({prefix:'fixture-plot',selectId:'fixture-page'});
    const choices=$('fixture-page');
    choices.innerHTML=['10','15','20'].map(v=>`<option>${fixture.title} · ${v} m/s</option>`).join('');
    choices.disabled=disabled;
    const change=()=>BobSimResultPlot.position($('results-preview'),'fixture-plot',choices.selectedIndex,choices.options.length);
    choices.onchange=change;change();
    for(const [id,delta] of [['fixture-plot-prev',-1],['fixture-plot-next',1]])$(id).onclick=()=>{choices.selectedIndex+=delta;change();};
    if(disabled)for(const id of ['fixture-plot-prev','fixture-plot-next'])$(id).disabled=true;

    $('status').textContent = '';
    $('status').dataset.error = 'false';
    if ($('preview-state').value === 'invalid') {
      const input = $('preview').querySelector('input[type="number"]');
      input.value = '';
      input.closest('details')?.setAttribute('open', '');
      validate();
    }
  }

  function validate() {
    try {
      const values = BobSimForms.values($('preview'), {reportInvalid: true});
      if ($('example').value === 'ymd') BobSimNativeYmd.settings(values);
      $('status').textContent = 'Inputs valid';
      $('status').dataset.error = 'false';
    } catch (error) {
      $('status').textContent = error.message;
      $('status').dataset.error = 'true';
    }
  }

  $('example').onchange = render;
  $('preview-state').onchange = render;
  $('validate').onclick = validate;
  $('preview').onclick = event => { BobSimForms.editList(event); };
  $('preview').onsubmit = event => {event.preventDefault();validate();};
  $('theme').onclick = () => {
    BobSimTheme.apply(!BobSimTheme.dark);
    $('theme').textContent = BobSimTheme.dark ? 'Light mode' : 'Dark mode';
  };
  $('theme').textContent = BobSimTheme.dark ? 'Light mode' : 'Dark mode';
  render();
})();

// Resolved fixtures only; no result API or simulation requests.
(() => {
let chart, mode, request=0;
const fixture={
  title:'GGV envelope', spatial:true, panels:[{title:'GGV envelope',x_label:'Lateral acceleration (m/s²)',
    y_label:'Longitudinal acceleration (m/s²)', traces:[10,20,30].flatMap((speed,i)=>[
      {label:speed+' m/s · Acceleration',speed_mps:speed,envelope:{branch:'accel',slice:i,slices:3,samples:3,complete:true},x:[-10,0,10],y:[0,5-i,0],lines:true,markers:true},
      {label:speed+' m/s · Braking',speed_mps:speed,envelope:{branch:'brake',slice:i,slices:3,samples:3,complete:true},x:[-10,0,10],y:[0,-10-i,0],lines:true,markers:true,dash:'--'}])}]
};
async function draw(){const token=++request;const Plotly=await loadResultCharts();if(token!==request)return;chart?.dispose();chart=BobSimResultChart.mount(document.getElementById('chart-preview'),fixture,Plotly,{mode,onMode:value=>{mode=value;}});}
document.getElementById('theme').addEventListener('click',draw);draw();
})();
BobSimResultMetrics.mount(document.getElementById('metrics-preview'),[
  {vehicle_id:'base',label:'Baseline',metric_details:{ggv_volume_g2_mps:{value:334.8,units:'g²·m/s',unit_source:'recorded',description:'Integrated envelope area over the sampled velocity range.'}}},
  {vehicle_id:'variant',label:'Variant 1',metric_details:{ggv_volume_g2_mps:{value:349.1,units:'g²·m/s',unit_source:'recorded',description:'Integrated envelope area over the sampled velocity range.'}}}
],'base');
