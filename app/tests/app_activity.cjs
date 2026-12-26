const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const label = {}, detail = {};
const panel = {hidden: true, querySelector: selector => selector.includes('label') ? label : detail};
let now = 0, tick, resolveBody;
const context = vm.createContext({
  window: {}, document: {getElementById: () => panel},
  Date: {now: () => now}, setInterval: callback => {tick = callback; return 1;}, clearInterval: () => {},
  fetch: async () => ({ok: true, json: () => new Promise(resolve => {resolveBody = resolve;})}),
});
vm.runInContext(fs.readFileSync('app/ui/static/activity.js', 'utf8'), context);
const activity = context.window.BobSimActivity;
const first = activity.begin('First');
const second = activity.begin('Second');
first(); first();
assert.equal(panel.hidden, false);
assert.equal(label.textContent, 'Second');
now = 6000; tick();
assert.match(detail.textContent, /Still working/);
second(); assert.equal(panel.hidden, true);
const source = fs.readFileSync('app/ui/static/app.js', 'utf8');
vm.runInContext(source.slice(source.indexOf('async function api('), source.indexOf('async function refreshTirePayload(')), context);
(async () => {
  const request = context.api('/api/results');
  assert.equal(panel.hidden, false);
  await new Promise(setImmediate);
  assert.equal(panel.hidden, false, 'loading includes response decoding');
  resolveBody({}); await request;
  assert.equal(panel.hidden, true);
  context.fetch = async () => {throw new Error('offline');};
  await assert.rejects(context.api('/api/results'), /offline/);
  assert.equal(panel.hidden, true);
  context.fetch = async () => ({ok: false, statusText: 'Failed', json: async () => ({error: 'bad request'})});
  await assert.rejects(context.api('/api/results'), /bad request/);
  assert.equal(panel.hidden, true);
  let starts = 0;
  context.window.BobSimActivity.begin = () => {starts++; return () => {};};
  context.fetch = async (_path, options) => {
    assert.equal('activity' in options, false);
    return {ok: true, json: async () => ({})};
  };
  await context.api('/api/status');
  await context.api('/api/jobs/123');
  await context.api('/api/results', {activity: false});
  assert.equal(starts, 0, 'background polls stay quiet');
  await context.api('/api/results');
  assert.equal(starts, 1);
  const tree = source.slice(source.indexOf('document.getElementById("simulation-tree").addEventListener("click", event => {'));
  let opens = 0;
  vm.runInNewContext('const handler = event => {' + tree.slice(tree.indexOf('\n'), tree.indexOf('    const ggv =')) + '\n}; handler(event);', {
    event: {detail: 2, target: {closest: () => true}}, workspaceAction: () => {opens++;}, openSimulationHome: () => {},
  });
  assert.equal(opens, 0, 'second click cannot trigger navigation twice');
  assert.equal(source.includes('overviewClickTimer'), false);
  console.log('Activity handles overlapping requests, decoding, failures, and silent polling; double-click is ignored.');
})().catch(error => {console.error(error); process.exitCode = 1;});
