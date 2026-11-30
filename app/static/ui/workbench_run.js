/* Run-review fixture: selection only; no application state, requests or jobs. */
import {mount} from '/static/dist/study.js';
(() => {
  const study={name:'Response comparison',vehicles:[{id:'base',name:'Baseline'},{id:'variant',name:'Variant 1'}],
    analyses:[{id:'step',name:'Step steer',model:{fidelity:'MBD'}}],
    run_plan:{cases:[{vehicle_id:'base',analysis_id:'step'},{vehicle_id:'variant',analysis_id:'step'}],error:''}};
  mount(document.querySelector('#run-preview'),{study,selection:{vehicles:true,native:false}});
})();
