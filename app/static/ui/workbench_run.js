/* Run-review fixture: selection only; no application state, requests or jobs. */
import '/static/study_plan.js';
import {mount} from '/static/dist/study.js';
(() => {
  const study={name:'Response comparison',vehicles:[{id:'base',name:'Baseline'},{id:'variant',name:'Variant 1'}],
    analyses:[{id:'step',name:'Step steer',model:{fidelity:'MBD'}}],
    run_plan:{cases:[{vehicle_id:'base',analysis_id:'step'},{vehicle_id:'variant',analysis_id:'step'}],error:''}};
  mount(document.querySelector('#run-preview'),{study:BobSimStudyPlan.present(study),selection:{analyses:study.analyses.map(a=>a.id)}});
})();
