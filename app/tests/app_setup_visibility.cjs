const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const source = fs.readFileSync('app/ui/static/vendor/katex/katex.min.js', 'utf8') + '\n'
  + fs.readFileSync('app/ui/static/app.js', 'utf8').split('\nwireEvents();')[0];
const ctx = vm.createContext({assert, console, localStorage:{getItem:()=>null},
  document:{compatMode:'CSS1Compat',body:{classList:{toggle(){}}}}});
vm.runInContext(source,ctx);
vm.runInContext(`
for (const side of ['front','rear']) {
  for (const key of ['vertical_stiffness_n_per_m','vertical_damping_n_s_per_m']) {
    assert.equal(parameterAreaForField({path:[side,'tire',key]}),'suspension');
  }
}
const vehicle={architecture:{front:'bellcrank',rear:'bellcrank_stabar'},
  front:{actuation:{shock:{spring_table:{table:[[0,0],[1,1]]},damper_table:{table:[[0,0],[1,1]]}},stabar:{rate_n_m_per_rad:100}}},
  rear:{actuation:{stabar:{rate_n_m_per_rad:100}}}};
currentVehicleFormData=()=>vehicle;
state.suspensionAxle='front';state.suspensionComponent='stabar';
let html=suspensionFieldSections({});
assert.match(html,/data-suspension-component="stabar" hidden/);
assert.equal(state.suspensionComponent,'spring');
assert.equal(suspensionComponentAvailable('rear','stabar',vehicle),true);
assert.equal(suspensionComponentAvailable('rear','damper',vehicle),false);
vehicle.architecture.front='bellcrank_stabar';
assert.doesNotMatch(suspensionFieldSections({}),/data-suspension-component="stabar" hidden/);
vehicle.front.wheel_compliance={enabled:true,translation_tables:{x:[[-.001,-10000],[0,0],[.001,10000]]},rotation_tables:{x:[[-.01,-1000],[0,0],[.01,1000]]}};
assert.equal(parameterAreaForField({path:['front','wheel_compliance','translation_tables','x']}),'suspension');
assert.equal(suspensionComponentAvailable('front','bearing-translation',vehicle),true);
assert.equal(suspensionComponentAvailable('front','bearing-rotation',vehicle),true);
assert.equal(suspensionComponentForField({path:['front','wheel_compliance','rotation_tables','z']}),'bearing-rotation');
assert.ok(Math.abs(bearingCurve(vehicle,'front','translation','x').at(-1)[1]-13000)<1e-8);
assert.ok(Math.abs(bearingCurve(vehicle,'front','rotation','x').at(-1)[1]-1300)<1e-8);
assert.equal(bearingCellScale('front.wheel_compliance.translation_tables.x',0),1000);
assert.equal(bearingCellScale('front.wheel_compliance.translation_tables.x',1),1);
assert.equal(bearingCellScale('front.wheel_compliance.rotation_tables.x',0),180/Math.PI);
vehicle.front.wheel_compliance.translation_tables.x=[[-.002,-2100],[-.001,-100],[0,0],[.001,100],[.002,2100]];
const nonlinear=bearingCurve(vehicle,'front','translation','x');
assert.ok(nonlinear.some(p=>p[0]===1 && p[1]===100));
assert.ok(nonlinear.some(p=>p[0]===2 && p[1]===2100));
assert.match(suspensionFieldSections({}),/Wheel translation/);
assert.match(suspensionFieldSections({}),/Wheel rotation/);
fieldControl=field=>'<input data-path="'+field.path.join('.')+'">';
fieldGroupSections=()=>'';
html=parameterAreaFields({id:'suspension',fields:[
 {path:['body','torsional_stiff_n_m_per_rad']},
 {path:['front','tire','vertical_stiffness_n_per_m']},
 {path:['rear','tire','vertical_damping_n_s_per_m']}]});
assert.match(html,/Chassis torsion/);
assert.doesNotMatch(html,/<details/);
html=powertrainSubsystemFieldsHtml({id:'pDriveline',fields:[{path:['powertrain','pDriveline','halfshaftLeftC']}]});
assert.match(html,/halfshaftLeftC/);assert.doesNotMatch(html,/<details/);
`,ctx);
console.log('Setup routing, initial component visibility, and exposed rate fields pass.');
