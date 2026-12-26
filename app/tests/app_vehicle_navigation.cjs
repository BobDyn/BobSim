const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
(async()=>{
 const app=fs.readFileSync('app/ui/static/app.js','utf8'), studies=fs.readFileSync('app/ui/static/studies.js','utf8');
 let finishStatus,setupDraws=0;
 const payload={data:{},vehicle_workspace:{key:'new-vehicle',config:{exists:true}}};
 const context=vm.createContext({workspaceVehicle:null,state:{status:{vehicle_workspace:{key:'old-vehicle'}}},study:{id:'study',vehicles:[{id:'new',name:'New vehicle'}]},
  saveEditors:async()=>{},acceptCleanVehiclePayload:()=>{},renderSetup:()=>setupDraws++,editorView:()=>{},renderOutline:()=>{},renderRunState:()=>{},renderTopbar:()=>{},
  api:path=>path==='/api/status'?new Promise(resolve=>{finishStatus=resolve;}):Promise.resolve(payload), $:()=>({})});
 vm.runInContext(app.slice(app.indexOf('let statusRefreshVersion'),app.indexOf('function render()')),context);
 vm.runInContext(app.slice(app.indexOf('function activeVehicleWorkspace()'),app.indexOf('function studyWorkflows()')),context);
 vm.runInContext(studies.slice(studies.indexOf('  async function showVehicle('),studies.indexOf('  const $ =')),context);
 await context.showVehicle('new');
 assert.equal(context.state.vehiclePayload,payload);
 assert.equal(context.activeVehicleKey(),'new-vehicle','workspace identity must not wait for readiness');
 assert.equal(context.state.vehicleReadinessPending,true);
 assert.equal(setupDraws,1,'editor opens before the status response');
 context.state.dirtyVehicle=true;
 finishStatus({vehicle_workspace:{key:'new-vehicle'}});await new Promise(setImmediate);
 assert.equal(context.state.vehicleReadinessPending,false);
 assert.equal(context.state.dirtyVehicle,true);
 assert.equal(setupDraws,1,'readiness does not rebuild edited forms');
 console.log('Vehicle navigation opens immediately with the correct identity and preserves edits');
})().catch(error=>{console.error(error);process.exitCode=1;});
