const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('app/ui/static/app.js', 'utf8');
(async () => {
  const pending = [];
  const ctx = vm.createContext({state:{}, console,
    api: () => new Promise(resolve=>pending.push(resolve)),
    renderTirActionState:()=>{}, syncTireCombinedFzFromPayload:()=>{}, syncTireLoadCamberFromPayload:()=>{},
  });
  vm.runInContext(source.slice(source.indexOf('let tirePayloadGeneration'), source.indexOf('function queueTirePayloadRefresh')), ctx);
  const old=ctx.refreshTirePayload({id:1}), latest=ctx.refreshTirePayload({id:2});
  pending[1]({id:2});await latest;pending[0]({id:1});await old;
  assert.equal(ctx.state.tirePayload.id,2,'an older response cannot replace newer tire data');
  let diagnostics=0;
  Object.assign(ctx,{window:{clearTimeout:()=>{}},isTirePreviewArea:()=>false,isKinematicPlotArea:()=>false,
    refreshKinematicsPayload:()=>{diagnostics++;},refreshTirePayload:()=>{diagnostics++;}});
  vm.runInContext(source.slice(source.indexOf('async function refreshVehicleDiagnostics'),source.indexOf('async function refreshTireTemplates')),ctx);
  await ctx.refreshVehicleDiagnostics({});assert.equal(diagnostics,0);
  ctx.isTirePreviewArea=()=>true;await ctx.refreshVehicleDiagnostics({});assert.equal(diagnostics,1);
  let calls=0, finish, redraws=0, resultLoads=0;
  Object.assign(ctx,{state:{status:{jobs:[{id:'job',status:'running'}]},view:'standard',dirtySimConfig:true},
    api:()=>{calls++;return new Promise(resolve=>{finish=resolve;});},
    refreshSavedResults:async()=>{resultLoads++;},renderTopbar:()=>{},renderRailActions:()=>{},renderStudies:()=>{},
    renderStandard:()=>{redraws++;},document:{getElementById:()=>({contains:()=>false})}});
  vm.runInContext(source.slice(source.indexOf('let jobPolling = false;'),source.indexOf('setInterval(pollActiveJobs')),ctx);
  const first=ctx.pollActiveJobs();await ctx.pollActiveJobs();assert.equal(calls,1,'polls never overlap');
  finish({jobs:[{id:'job',status:'running'}]});await first;
  assert.equal(resultLoads,0,'running jobs do not rescan all results');
  const last=ctx.pollActiveJobs();finish({jobs:[{id:'job',status:'succeeded'}]});await last;
  assert.equal(resultLoads,1);assert.equal(redraws,0,'completion preserves dirty forms');
  console.log('Latest diagnostics win; hidden plots stay lazy; polling preserves edits and never overlaps');
})().catch(error=>{console.error(error);process.exitCode=1;});
