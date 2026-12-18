// Uses real saved setup for navigation; every execution request is intercepted.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright-core');
const base=process.env.BOBSIM_URL||'http://127.0.0.1:8768';
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_EXECUTABLE,args:['--no-sandbox','--enable-unsafe-swiftshader']});
 try{
  const page=await browser.newPage({viewport:{width:1500,height:1100}}),errors=[],starts=[];
  page.on('pageerror',error=>errors.push(error.message));
  if(process.env.BOBSIM_STATIC_ROOT)await page.route('**/*',async route=>{
    const url=new URL(route.request().url());
    const relative=url.pathname==='/'?'index.html':url.pathname.startsWith('/static/')?url.pathname.slice(8):null;
    if(relative===null||route.request().method()!=='GET')return route.continue();
    const root=path.resolve(process.env.BOBSIM_STATIC_ROOT),file=path.resolve(root,relative);
    if(!file.startsWith(root+path.sep)||!fs.existsSync(file))throw Error('Missing migration asset: '+relative);
    return route.fulfill({path:file});
  });
  const catalog=await (await page.request.get(base+'/api/studies')).json();
  const study=await (await page.request.get(base+'/api/studies?id='+catalog.studies[0].id)).json();
  assert(study.run_plan.cases.length,'A configured fixture study is required');
  const planned=structuredClone(study.run_plan.cases);
  const native={id:'review-test-native',label:'Test compiled vehicle',speeds:study.operating_points?.speeds||[10],cells:{},created:Date.now()/1000,status:'running'};
  const json=(route,value)=>route.fulfill({contentType:'application/json',body:JSON.stringify(value)});
  await page.route('**/api/**',async route=>{
    const request=route.request(),url=new URL(request.url()),path=url.pathname;
    if(request.method()==='GET'&&path==='/api/studies'&&url.searchParams.has('id'))return json(route,study);
    if(path==='/api/operating-points/status'&&url.searchParams.get('id')===native.id)return json(route,native);
    if(request.method()!=='POST')return route.continue();
    const body=request.postDataJSON();
    if(path==='/api/studies/run'){
      starts.push({path,body});
      study.batches.push({id:'review-test-batch',status:'running',job_id:'review-test-job',created_at:Date.now()/1000,
        analyses:study.analyses,vehicles:study.vehicles,cases:body.cases.map(c=>({...c,status:'queued'}))});
      return json(route,{id:'review-test-job'});
    }
    if(path==='/api/operating-points/start'){
      starts.push({path,body});study.result_sets.push({id:native.id,kind:'native',status:'running'});
      return json(route,{id:native.id});
    }
    if(path==='/api/jobs/review-test-job/cancel'){
      study.batches.at(-1).status='cancelled';return json(route,{});
    }
    if(path==='/api/operating-points/cancel'&&body.id===native.id){
      native.status='cancelled';study.result_sets.at(-1).status='cancelled';return json(route,{});
    }
    // Read-only result actions are allowed; every other mutation fails closed.
    if(path==='/api/studies/report')return route.continue();
    throw Error('Unexpected mutation in run review test: '+path);
  });
  await page.goto(base+'/');await page.locator('#start-active-btn').click();await page.evaluate(()=>setView('study'));
  await page.locator('.study-dashboard').waitFor();
  assert.equal(await page.locator('#study-run').innerText(),'Run');
  await page.locator('#study-run').click();
  await page.locator('.study-run-review').waitFor();
  assert.equal(starts.length,0,'Review must not launch');
  assert.equal(await page.locator('#study-run').getAttribute('aria-current'),'page');
  assert.match(await page.locator('[data-run-total]').innerText(),new RegExp((planned.length+(study.operating_points?.speeds.length||0))+' cases'));
  await page.locator('[data-study-tab="vehicles"]').first().click();
  await page.locator('.study-dashboard').waitFor();await page.locator('#study-run').click();
  await page.locator('.study-run-review').waitFor();
  for(const checkbox of await page.locator('[data-run-analysis]:not([data-run-analysis="native-ymd"])').all())await checkbox.locator('..').click();
  if(study.operating_points)await page.getByText('YMD',{exact:true}).filter({has:page.locator('input[type="checkbox"]')}).click();
  assert(await page.locator('[data-study-action="launch-study"]').isDisabled());
  for(const checkbox of await page.locator('[data-run-analysis]:not([data-run-analysis="native-ymd"])').all())await checkbox.locator('..').click();
  if(study.operating_points)await page.getByText('YMD',{exact:true}).filter({has:page.locator('input[type="checkbox"]')}).click();
  for(const dark of [false,true]){
    await page.evaluate(dark=>{if(state.dark!==dark)toggleTheme();},dark);
    await page.screenshot({path:`/tmp/bobsim-run-review-${dark?'dark':'light'}.png`});
  }
  await page.setViewportSize({width:800,height:1000});
  assert(await page.evaluate(()=>document.querySelector('.study-run-review').scrollWidth<=document.querySelector('.study-run-review').clientWidth));
  await page.setViewportSize({width:1500,height:1100});
  await page.locator('[data-study-action="launch-study"]').evaluate(button=>{button.click();button.click();});
  await page.waitForFunction(()=>document.querySelector('[data-study-action="cancel-study"]')?.hidden===false);
  assert.deepEqual(starts.filter(s=>s.path==='/api/studies/run').map(s=>s.body.cases),[planned]);
  assert.equal(starts.filter(s=>s.path==='/api/operating-points/start').length,study.operating_points?1:0);
  if(study.operating_points)assert.equal(starts[0].path,'/api/operating-points/start');
  assert.match(await page.locator('#study-execution-progress').innerText(),/Running/);
  await page.locator('[data-study-action="cancel-study"]').click();
  await page.locator('[data-study-action="launch-study"]').waitFor({state:'visible'});
  assert(!/ · Running/.test(await page.locator('#study-execution-progress').innerText()));
  // Selecting one simulation dispatches only its cases, not the whole study.
  for(const checkbox of await page.locator('[data-run-analysis]').all()) {
    if(await checkbox.isChecked())await checkbox.locator('..').click();
  }
  const one=study.analyses.find(a=>!a.parent_analysis_id && a.workflow_id!=='lap-qss');
  await page.locator(`[data-run-analysis="${one.id}"]`).locator('..').click();
  await page.locator('[data-study-action="launch-study"]').click();
  await page.locator('[data-study-action="cancel-study"]').waitFor();
  assert.deepEqual(starts.filter(s=>s.path==='/api/studies/run').at(-1).body.cases,planned.filter(c=>c.analysis_id===one.id));
  await page.locator('[data-study-action="cancel-study"]').click();
  await page.locator('[data-study-action="launch-study"]').waitFor();
  // A changed setup must return to review without sending any launch request.
  const before=starts.length;
  study.analyses[0].name+=' revised';
  await page.locator('[data-study-action="launch-study"]').click();
  await page.waitForFunction(()=>document.querySelector('#study-message')?.textContent.includes('Study setup changed'));
  assert.equal(starts.length,before);
  await page.goto(base+'/static/ui/workbench.html');
  for(const checkbox of await page.locator('#run-preview [data-run-analysis]').all())await checkbox.locator('..').click();
  assert(await page.locator('#run-preview [data-study-action="launch-study"]').isDisabled());
  assert.deepEqual(errors,[]);
  console.log('PASS: review-only navigation, exact scope, empty selection, themes, layout, duplicate launch guard and cancellation; no simulations executed.');
 }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
