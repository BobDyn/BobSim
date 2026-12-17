const assert=require('node:assert/strict');
require('../app/static/study_insights.js');
const {rows,csv}=globalThis.BobSimStudyInsights;
const data={vehicles:['base','single','combined','failed'].map(id=>({id,name:id})),
 inputs:{rate:{base:10,single:20,combined:20,failed:30},architecture:{base:'a',single:'a',combined:'b',failed:'a'}}};
const p={key:'rate',label:'Spring rate',unit:'N/m',values:data.inputs.rate};
const cases=[['base',-10,'succeeded'],['single',-8,'succeeded'],['combined',-5,'succeeded'],['failed',999,'failed']]
 .map(([vehicle_id,value,status])=>({vehicle_id,status,metrics:{value}}));
let result=rows(data,cases,p,'value','base');
assert.deepEqual(result.map(r=>r.accepted),[true,true,false,false]);
assert.equal(result[1].delta,2);assert.equal(result[1].percent,20);
assert.equal(result[2].other,1);assert.equal(result[3].y,null);
assert.equal(rows(data,cases,p,'value','base',false)[2].accepted,true);
cases[0].metrics.value=0;assert.equal(rows(data,cases,p,'value','base')[1].percent,null);
cases[0].status='failed';assert.equal(rows(data,cases,p,'value','base')[1].delta,null);
result[0].label='=HYPERLINK("example")';
const output=csv(result,{parameter:p,metric:'value',reference:'base'});
assert.match(output,/Spring rate/);assert.match(output,/N\/m/);assert.match(output,/'=HYPERLINK/);
assert.match(output,/"-10"/);assert.doesNotMatch(output,/"'-10"/);
console.log('Study sensitivity comparisons passed');
