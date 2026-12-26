const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const source = fs.readFileSync('app/ui/static/app.js', 'utf8');
const start = source.indexOf('let simulationSetupPending = null;');
const end = source.indexOf('async function loadSimulationSetup(', start);
const loading = {hidden: true, querySelector: () => label};
const label = {textContent: ''};
const detail = {setAttribute: (key, value) => {detail[key] = value;}, removeAttribute: key => {delete detail[key];}};
let resolve, reject, calls = 0;
const context = vm.createContext({
  state: {simulationWorkspace: {simulations: [{id:'four-post', name:'Four Post'}]}},
  document: {getElementById: id => id === 'simulation-detail' ? detail : loading},
  loadSimulationSetup: () => {calls++; return new Promise((ok, fail) => {resolve = ok; reject = fail;});},
});
vm.runInContext(source.slice(start, end), context);
(async () => {
  const first = vm.runInContext("openSimulation('four-post')", context);
  assert.equal(loading.hidden, false, 'feedback appears before the request finishes');
  assert.equal(label.textContent, 'Opening Four Post setup…');
  assert.equal(detail['aria-busy'], 'true');
  assert.equal(vm.runInContext("openSimulation('four-post')", context), first);
  assert.equal(calls, 1);
  resolve(); await first;
  assert.equal(loading.hidden, true);
  assert.equal(detail['aria-busy'], undefined);
  const second = vm.runInContext("openSimulation('four-post')", context);
  reject(new Error('Loading failed'));
  await assert.rejects(second, /Loading failed/);
  assert.equal(loading.hidden, true, 'failure cannot leave a blocking spinner');
  assert.equal(detail['aria-busy'], undefined);
  console.log('Setup acknowledges slow requests, deduplicates clicks, and clears feedback on success or error.');
})().catch(error => {console.error(error); process.exitCode = 1;});
