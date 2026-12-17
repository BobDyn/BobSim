/* Static standard-result fixtures. No application state, API calls or jobs. */
(() => {
  const definitions={},presentation={},results=[];
  for(const [name,label,units,values] of [
    ['accel','Sampled acceleration limit','m/s²',[5,4]],
    ['brake','Sampled braking limit (signed)','m/s²',[-10,-11]],
    ['lateral','Maximum sampled lateral acceleration','m/s²',[12,null]],
  ]) {
    definitions[name]={id:name,kind:'scalar',units,description:'Extremum of accepted samples at the recorded speed; not a straight-line trim.',version:1,calculation:'recorded boundary samples'};
    presentation[name]={label,group:'Acceleration envelope',priority:results.length,primary:true};
    values.forEach((value,i)=>results.push({id:name+i,name,definition:name,value,units,scope:'sampled_slice',conditions:{speed_mps:10+i*10},validation:value===null?'rejected':'source_feasibility',frame:'unrecorded',reference_point:'unrecorded',method:'recorded boundary samples',reason:value===null?'No accepted samples':'',source:'fixture.csv'}));
  }
  const document={schema:'bobsim.study-results.v1',definitions,presentation,results,method:{basis:'QSS estimate',model:{fidelity:'Fixture'},interpretation:'Combined acceleration and braking capability versus speed.',assumptions:'Equilibrium approximation; transient response is not established.',correlation:{label:'Measured correlation not recorded',observable:'Speed-binned longitudinal and lateral acceleration.',match_conditions:['Tires and road grip','Speed','Sensor frame']}}};
  BobSimResultSummary.mount(window.document.getElementById('summary-preview'),[{vehicle_id:'base',label:'Baseline',results:document}],'base');
})();
