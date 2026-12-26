const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const source = fs.readFileSync('app/ui/static/studies.js', 'utf8');
const start = source.indexOf('  function wireStudySplitter()');
const end = source.indexOf('  wireStudySplitter();', start);
const listeners = {}, attributes = {}, storage = new Map();
const classes = () => { const values = new Set(); return {add: x => values.add(x), remove: x => values.delete(x), contains: x => values.has(x)}; };
let captured = null, resize;
const splitter = {
  classList: classes(), setAttribute: (k,v) => attributes[k] = v,
  addEventListener: (name, fn) => listeners[name] = fn,
  setPointerCapture: id => captured = id, hasPointerCapture: id => captured === id,
  releasePointerCapture: () => { captured = null; },
};
const body = {classList: classes()};
const workspace = {clientWidth: 1200, style: {setProperty: (_, value) => workspace.width = value}};
const context = vm.createContext({
  dialog: {querySelector: () => workspace}, document: {getElementById: () => splitter, body},
  localStorage: {getItem: k => storage.get(k), setItem: (k,v) => storage.set(k,v)},
  ResizeObserver: class {constructor(fn) {resize = fn;} observe() {}},
});
vm.runInContext(source.slice(start, end) + '\nwireStudySplitter();', context);
const fire = (name, props = {}) => listeners[name]({button: 0, pointerId: 1, preventDefault() {}, ...props});
assert.equal(workspace.width, '250px');
fire('pointerdown', {clientX: 300});
fire('pointermove', {clientX: 450});
assert.equal(workspace.width, '400px');
fire('pointerup');
assert.equal(storage.get('bobsim-study-pane-width'), '400');
assert.equal(captured, null);
assert.equal(body.classList.contains('resizing-panes'), false);
fire('keydown', {key: 'End'});
assert.equal(workspace.width, '640px');
workspace.clientWidth = 800; resize();
assert.equal(workspace.width, '430px');
assert.equal(attributes['aria-valuemax'], '430');
workspace.clientWidth = 1200; resize();
assert.equal(workspace.width, '640px', 'temporary window shrink preserves preferred width');
fire('keydown', {key: 'Home'});
assert.equal(workspace.width, '180px');
fire('pointerdown', {clientX: 200});
fire('pointermove', {clientX: 240});
fire('pointercancel');
assert.equal(body.classList.contains('resizing-panes'), false);
assert.equal(storage.get('bobsim-study-pane-width'), '220');
vm.runInContext('wireStudySplitter();', context);
assert.equal(workspace.width, '220px', 'saved width is restored');
console.log('Study splitter: drag, bounds, keyboard, cancellation, and saved width pass.');
