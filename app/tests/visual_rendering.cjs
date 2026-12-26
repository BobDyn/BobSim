const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
let dark = false;
const context = vm.createContext({window: {devicePixelRatio: 1}, document: {body: {classList: {contains: () => dark}}}});
vm.runInContext(fs.readFileSync('app/ui/static/visual.js', 'utf8'), context);
const viewer = Object.create(context.window.BobVis.Viewer.prototype);
let draws = 0, notifications = 0;
Object.assign(viewer, {canvas: {clientWidth: 800, clientHeight: 600}, scene: {header: {speed: 1}, time: [0, 10]},
  pose: {position: [1, 2, 3], focal: [0, 0, 0], up: [0, 0, 1]}, layers: {grid: false}, follow: 'position',
  simTime: 0, playing: false, render: () => { draws++; }, onTick: () => { notifications++; }});
let wall = 100;
const tick = () => viewer.tick(wall += 16);
tick();for (let i = 0; i < 120; i++) tick();
assert.equal(draws, 1, 'Paused scenes do not keep redrawing');assert.equal(notifications, 1);
for (const change of [
  () => { viewer.pose.position[0]++; },
  () => { viewer.simTime = 2; },
  () => { viewer.layers.grid = true; },
  () => { viewer.follow = 'fixed'; },
  () => { viewer.canvas.clientWidth = 900; },
  () => { context.window.devicePixelRatio = 2; },
  () => { dark = true; },
  () => { viewer.scene = {...viewer.scene}; },
]) {
  const before = draws;change();tick();assert.equal(draws, before + 1);tick();assert.equal(draws, before + 1);
}
viewer.playing = true;
const before = draws;tick();tick();assert.equal(draws, before + 2);assert.ok(viewer.simTime > 2);
viewer.playing = false;tick();assert.equal(draws, before + 2);
console.log('Idle rendering sleeps; camera, seek, layers, resize, theme, scenes and playback redraw');
