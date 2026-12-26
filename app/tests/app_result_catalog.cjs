// Scientific selection: conditions and identities must survive comparison.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
vm.runInThisContext(fs.readFileSync('app/ui/static/ui/result_catalog.js','utf8'));
const catalog=globalThis.BobSimResultCatalog;
const row=(definition,speed,value,extra={})=>({definition,scope:'velocity',conditions:{speed_mps:speed},value,
  vehicle_id:'base',display:{primary:true,group:'Response',priority:0,label:definition},...extra});
const cases=[{vehicle_id:'base',label:'Baseline'},{vehicle_id:'variant',label:'Variant'}];
const rows=[row('gain',10,2),row('gain',10,3,{vehicle_id:'variant'}),row('gain',20,4,{vehicle_id:'variant'}),
  row('gain',30,null,{vehicle_id:'variant',validation:'rejected'}),
  row('other',40,9,{display:{primary:false,group:'Additional',label:'Other'}}),
  row('frequency',undefined,5,{conditions:{frequency_hz:2}})];
assert.deepEqual(catalog.conditions(rows),['10','20','30','40','other']);
assert.equal(catalog.headlines(rows,cases,'10')[0].values[1].row.value,3);
assert.equal(catalog.headlines(rows,cases,'20')[0].values[0].row,null);
assert.equal(catalog.headlines(rows,cases,'30')[0].values[1].row.validation,'rejected');
assert.equal(catalog.headlines(rows,cases,'other')[0].values[0].row.value,5);
const frequency=[row('gain',10,2,{conditions:{speed_mps:10,frequency_hz:1}}),
  row('gain',10,3,{conditions:{speed_mps:10,frequency_hz:2}})];
assert.deepEqual(catalog.headlines(frequency,cases,'10'),[],'Repeated measurements must not become one scalar');
const differentUnits=[row('gain.rad',10,1),row('gain.deg',10,0.017,{vehicle_id:'variant'})];
assert.equal(catalog.headlines(differentUnits,cases,'10').length,2);
assert.equal(catalog.headlines(differentUnits,cases,'10')[0].values.filter(v=>v.row).length,1);
const groups=catalog.groups(rows,[{presentation:{group:'Response'}},{presentation:{group:'Kinematics'}}]);
assert.deepEqual(groups,[{label:'Kinematics',quantities:0,views:1},{label:'Response',quantities:2,views:1}]);
assert.deepEqual(catalog.headlines(rows,cases,'10','Kinematics'),[]);
assert.deepEqual(catalog.conditions([]),[]);
console.log('PASS: comparison identities, union of conditions, unavailable values, repeated frequencies and result groups.');
