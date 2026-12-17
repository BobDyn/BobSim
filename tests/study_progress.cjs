const assert=require('node:assert/strict');
require('../app/static/ui/study_progress.js');
const {groups,nativeGroup}=globalThis.BobSimStudyProgress;
const batch={analyses:[{id:'a',workflow_id:'four-post',name:'FourPostEval'},{id:'b',workflow_id:'ggv',name:'GGV'}],
  vehicles:[{id:'v0',name:'Baseline'},{id:'v1',name:'Variant 1'}],cases:[
    {vehicle_id:'v0',analysis_id:'a',status:'succeeded',duration_s:12},
    {vehicle_id:'v1',analysis_id:'a',status:'failed',error:'Solver failed'},
    {vehicle_id:'v0',analysis_id:'b',status:'running',started_at:90},
    {vehicle_id:'v1',analysis_id:'b',status:'queued'},
  ]};
const result=groups(batch,100);
assert.equal(result.length,2);
assert.equal(result[0].completed,1);
assert.equal(result[0].finished,2); // A failed case is finished, but never successful.
assert.equal(result[0].failed,1);
assert.equal(result[0].rows[1].error,'Solver failed');
assert.equal(result[1].running,1);
assert.equal(result[1].rows[0].elapsed,'10 s');
assert.equal(result[1].rows[1].elapsed,'');
assert.equal(result[1].rows[0].name,'Baseline');
assert.equal(result[1].rows[1].name,'Variant 1');
const native=nativeGroup({status:'complete',speeds:[10,15],cells:{
 a:{speed:10,accepted:true},b:{speed:10,accepted:false,percent:95},c:{speed:15,accepted:true},
}});
assert.equal(native.completed,2);assert.equal(native.total,234);
assert.equal(native.rows[0].status,'unresolved'); // Terminal run status does not certify rejected points.
assert.equal(native.rows[0].detail,'1 / 117 accepted');
console.log('Progress groups retain case identity, failure states, elapsed time, and accepted-point counts.');
