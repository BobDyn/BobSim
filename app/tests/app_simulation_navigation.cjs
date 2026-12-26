/* Saved configurations must become usable before background readiness resolves. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('app/ui/static/app.js', 'utf8');
const start = source.indexOf('let simulationReadinessPending = null;');
const end = source.indexOf('\nasync function showSimulationCatalog', start);
(async () => {
  let finishStatus, view, topbar = 0;
  const context = {
    state: {}, console,
    api: async () => ({jobs: []}),
    saveSimulationEdits: async () => {},
    simulationRequest: async () => ({simulation: {workflow_id: 'ggv'}, config: {data: {speed: 15}}}),
    document: {getElementById: () => ({open: false})},
    acceptCleanSimConfigPayload: () => {},
    setView: value => {view = value;},
    refreshStatus: () => new Promise(resolve => {finishStatus = resolve;}),
    renderTopbar: () => {topbar++;},
  };
  vm.createContext(context);
  vm.runInContext(source.slice(start, end), context);
  await context.loadSimulationSetup('ggv-id');
  assert.equal(view, 'standard');
  assert.equal(context.state.simConfigPayload.data.speed, 15);
  assert.equal(topbar, 0);
  context.state.simConfigPayload.data.speed = 22; // user edits during refresh
  finishStatus();
  await new Promise(setImmediate);
  assert.equal(topbar, 1);
  assert.equal(context.state.simConfigPayload.data.speed, 22);
  context.refreshSimulationReadiness('ggv-id');
  context.state.selectedSimulationId = 'other';
  finishStatus();
  await new Promise(setImmediate);
  assert.equal(topbar, 1);
  console.log('Simulation navigation does not wait for readiness or overwrite edits');
})().catch(error => {console.error(error); process.exitCode = 1;});
