const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const read = name => fs.readFileSync(`app/ui/static/${name}.js`, 'utf8');

(async () => {
  for (const saved of ['light', 'dark', null, 'unavailable']) {
    let stored = saved, bodyDark;
    const document = {documentElement: {dataset: {}}, body: null};
    const context = vm.createContext({document, Event, window: {dispatchEvent: event => assert.equal(event.type, 'bobsim-palette')}, localStorage: {
      getItem() { if (saved === 'unavailable') throw Error('blocked'); return stored; },
      setItem(key, value) { if (saved === 'unavailable') throw Error('blocked'); stored = value; },
    }});
    vm.runInContext(read('theme'), context);
    assert.equal(document.documentElement.dataset.theme, saved === 'light' ? 'light' : 'dark', 'palette is ready before body exists');
    document.body = {classList: {toggle: (name, value) => { bodyDark = value; }}};
    context.window.BobSimTheme.apply(false);
    assert.equal(bodyDark, false);
    assert.equal(document.documentElement.dataset.theme, 'light');
    if (saved !== 'unavailable') assert.equal(stored, 'light');
  }

  // Switching must redraw all painted surfaces without rebuilding forms.
  const calls = [];
  const context = vm.createContext({state: {dark: true}, window: {BobSimTheme: {apply: value => {context.window.BobSimTheme.dark = value; context.refreshTheme();}}},
    document: {dispatchEvent: event => calls.push(event.type)}, CustomEvent: class {constructor(type) {this.type = type;}}});
  for (const name of ['renderThemeButton', 'drawVehicleFromForm', 'drawSuspensionPlotModal', 'drawGeometryPlotPanel', 'drawArchitectureConnectionCanvas', 'drawResultPlotCanvas']) context[name] = () => calls.push(name);
  const source = read('app');
  vm.runInContext(source.slice(source.indexOf('function toggleTheme()'), source.indexOf('function renderVehiclePreview(')), context);
  context.toggleTheme();
  assert.equal(context.state.dark, false);
  assert.ok(calls.includes('drawResultPlotCanvas'));
  assert.ok(calls.includes('drawArchitectureConnectionCanvas'));
  assert.ok(calls.includes('bobsim-theme-change'));

  // A late response for the previous palette must not restore its image.
  const pendingRequests = [];
  const picture = {hidden: false, src: 'old'}, note = {}, targets = {};
  const card = {isConnected: true, querySelector: key => ({'[data-page-image]': picture, '[data-page-status]': note, '[data-plot-targets]': targets})[key]};
  Object.assign(context, {editor: {context: {}, has_results: true, plots: {page: {}}}, previews: new Map(), pending: new Map(),
    clone: value => value, pagePreviewKey: () => String(context.state.dark),
    api: () => new Promise(resolve => pendingRequests.push(resolve))});
  const report = read('report_editor');
  vm.runInContext(report.slice(report.indexOf('  function previewPage('), report.indexOf('  function renderPages(')), context);
  context.state.dark = true;context.previewPage('page', card);
  context.state.dark = false;context.previewPage('page', card);
  assert.equal(picture.hidden, true);
  pendingRequests[1]({image: 'light'});await new Promise(setImmediate);
  pendingRequests[0]({image: 'dark'});await new Promise(setImmediate);
  assert.equal(picture.src, 'light');assert.equal(picture.hidden, false);
  console.log('Saved theme, unavailable storage, redraws and stale report previews passed');
})().catch(error => {console.error(error);process.exitCode = 1;});
