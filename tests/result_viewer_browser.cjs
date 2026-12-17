// Optional browser regression: use a running app; --live also checks existing GGV/Four Post/YMD archives.
// Fixture mode never writes settings or runs simulations. Dependencies are supplied by the caller.
const assert=require('node:assert/strict');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE || 'playwright-core');
const base=process.env.BOBSIM_URL || 'http://127.0.0.1:8768';
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_EXECUTABLE,args:['--no-sandbox','--enable-unsafe-swiftshader']});
 try{
 const page=await browser.newPage({viewport:{width:1600,height:1100}});const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.goto(base+'/static/ui/workbench.html');
 await page.locator('#summary-preview [data-card]').first().waitFor();
 await page.locator('#summary-preview [data-condition]').selectOption('20');
 assert.match(await page.locator('#summary-preview [data-values]').innerText(),/Unavailable/);
 await page.locator('#summary-preview [data-all] summary').click();
 await page.waitForFunction(()=>document.querySelectorAll('#summary-preview tbody tr').length===3);
 await page.locator('#summary-preview [data-card]').first().focus();await page.keyboard.press('Enter');
 await page.locator('#summary-preview [aria-label="Close result definition"]').click();
 assert.equal(await page.evaluate(()=>document.activeElement.dataset.card),'0');
 await page.locator('#summary-preview [data-search]').fill('braking');
 assert.equal(await page.locator('#summary-preview tbody tr').count(),1);
 const [download]=await Promise.all([page.waitForEvent('download'),page.locator('#summary-preview [data-download]').click()]);
 assert.equal(download.suggestedFilename(),'study-results.json');
 const exported=JSON.parse(require('node:fs').readFileSync(await download.path(),'utf8'));
 assert.equal(exported.cases[0].results.results[0].value,5);
 assert.equal(exported.cases[0].results.results.at(-1).value,null);
 await page.setViewportSize({width:480,height:900});
 assert(await page.evaluate(()=>document.querySelector('#summary-preview').scrollWidth<=document.querySelector('#summary-preview').clientWidth));
 await page.setViewportSize({width:1600,height:1100});
 // Unequal condition coverage and long frequency sweeps must remain navigable.
 await page.evaluate(cases=>{
  const baseline=cases[0],variant=structuredClone(baseline);
  variant.vehicle_id='variant';variant.label='Variant 1';
  variant.results.results=variant.results.results.map(r=>({...r,conditions:{speed_mps:30}}));
  // One value per definition/case for headline comparison; frequency series in the table.
  variant.results.results=variant.results.results.slice(0,1);
  baseline.results.results.push(...Array.from({length:61},(_,i)=>({...baseline.results.results[0],
    id:'frequency'+i,scope:'frequency',conditions:{frequency_hz:i+1},value:i+1})));
  window.fixtureSummary=BobSimResultSummary.mount(document.querySelector('#summary-preview'),[baseline,variant],'base',
    {views:[{presentation:{group:'Kinematics'}}]});
 },exported.cases);
 await page.locator('#summary-preview [data-condition]').selectOption('30');
 assert.match(await page.locator('#summary-preview [data-values]').innerText(),/Baseline\s+Not recorded/);
 assert.match(await page.locator('#summary-preview [data-values]').innerText(),/Variant 1\s+5/);
 await page.locator('#summary-preview [data-condition]').selectOption('other');
 assert.equal(await page.locator('#summary-preview [data-card]').count(),0);
 await page.locator('#summary-preview [data-all] summary').click();
 await page.waitForFunction(()=>document.querySelectorAll('#summary-preview tbody tr').length===25);
 assert.equal(await page.locator('#summary-preview [data-range]').innerText(),'1–25 of 61');
 await page.locator('#summary-preview [data-next]').click();
 assert.equal(await page.locator('#summary-preview [data-range]').innerText(),'26–50 of 61');
 await page.locator('#summary-preview [data-search]').fill('missing');
 assert.equal(await page.locator('#summary-preview tbody tr').count(),0);
 await page.locator('#summary-preview [data-search]').fill('');
 assert.equal(await page.locator('#summary-preview [data-range]').innerText(),'1–25 of 61');
 await page.locator('#summary-preview [data-group="Kinematics"]').click();
 assert.equal(await page.locator('#summary-preview tbody tr').count(),0);
 await page.locator('#summary-preview [data-group=""]').click();
 assert.equal(await page.locator('#summary-preview tbody tr').count(),25);
 if(!process.argv.includes('--live')){assert.deepEqual(errors,[]);console.log('PASS: fixture conditions, rejection, search, keyboard focus and responsive layout.');return;}
 await page.goto(base+'/');await page.locator('#start-active-btn').click();await page.evaluate(()=>setView('study'));
 await page.locator('.study-dashboard').waitFor();await page.locator('[data-study-tab="results"]').click();
 await page.locator('#study-result-type').selectOption('ggv');await page.locator('#study-result-summary [data-card]').first().waitFor({timeout:30000});
 await page.locator('#study-report-pages svg').waitFor({timeout:30000});
 assert.deepEqual(await page.locator('#study-result-views [role=tab]').allTextContents(),['Results','Sensitivity']);
 const conditionValues=await page.locator('#study-result-summary [data-condition] option').evaluateAll(es=>es.map(e=>e.value));
 assert(!conditionValues.includes('15'));
 await page.locator('#study-result-summary [data-condition]').selectOption(conditionValues[1]);
 await page.waitForFunction(speed=>Number(document.querySelector('#study-report-plot')?.selectedOptions[0]?.dataset.speed)===Number(speed),conditionValues[1]);
 assert.match(await page.locator('#study-result-summary [data-values]').innerText(),/Sampled acceleration/);
 await page.locator('#study-result-details [data-all] summary').click();
 await page.waitForFunction(()=>document.querySelectorAll('#study-result-details tbody tr').length>0);
 await page.locator('#study-result-details [data-search]').fill('braking');
 assert.equal(await page.locator('#study-result-details tbody tr').count(),1);
 await page.locator('#study-result-details [data-search]').fill('');
 for(const dark of [false,true]){
  await page.evaluate(dark=>{if(state.dark!==dark)toggleTheme();},dark);
  await page.locator('#study-report-pages svg').waitFor();
  await page.locator('#study-result-summary').scrollIntoViewIfNeeded();
  assert.equal(await page.evaluate(()=>state.dark),dark);
 }
 await page.locator('#study-result-type').selectOption('four-post');
 await page.waitForFunction(()=>document.querySelector('#study-result-summary')?.textContent.includes('elastic roll stiffness'),{timeout:30000});
 assert.match(await page.locator('#study-result-summary').innerText(),/roll stiffness/);
 await page.locator('#study-result-summary [data-group="Motion ratios"]').click();
 await page.waitForFunction(()=>document.querySelector('#study-report-plot')?.options.length===2);
 assert.deepEqual(await page.locator('#study-report-plot option').evaluateAll(es=>es.map(e=>e.value)),['motion_ratio','stabar_motion_ratio']);
 assert.match(await page.locator('#study-result-summary [data-values]').innerText(),/motion ratio/);
 await page.locator('#study-result-summary [data-group="Roll stiffness"]').click();
 await page.waitForFunction(()=>document.querySelector('#study-report-pages')?.textContent.includes('no curve recorded'));
 assert(await page.locator('#study-plot-navigation').isHidden());
 assert.match(await page.locator('#study-result-summary [data-values]').innerText(),/roll stiffness/);
 await page.locator('#study-result-summary [data-group="Kinematics"]').click();
 await page.waitForFunction(()=>document.querySelector('#study-report-plot')?.options.length>=12);
 const kinematicsCount=await page.locator('#study-report-plot option').count();
 assert(await page.locator('#study-plot-navigation').isVisible());
 await page.locator('#study-result-summary [data-group=""]').click();
 await page.waitForFunction(count=>document.querySelector('#study-report-plot')?.options.length>=count+2,kinematicsCount);
 await page.locator('#study-result-summary').scrollIntoViewIfNeeded();
 await page.screenshot({path:'/tmp/bobsim-results-groups.png'});
 await page.locator('#study-result-type').selectOption('ymd');
 await page.locator('[data-study-action="matching-run"]').click();
 await page.locator('#op-result-summary [data-card]').first().waitFor({timeout:30000});
 const speeds=await page.locator('#op-result-summary [data-condition] option').evaluateAll(es=>es.map(e=>e.value));
 await page.locator('#op-speed').selectOption(speeds.at(-1));
 assert.equal(await page.locator('#op-speed').inputValue(),speeds.at(-1));
 await page.locator('#op-view-2d').click();await page.locator('#op-plot [data-point]').first().focus();await page.keyboard.press('Enter');
 await page.waitForFunction(()=>document.querySelector('#op-metrics').textContent.includes('DAE residual'));
 await page.locator('#op-inspector-close').click();
 await page.locator('#study-result-type').selectOption('ggv');
 await page.locator('[data-study-action="matching-run"]').click();
 await page.locator('#study-result-summary [data-card]').first().waitFor();
 await page.locator('#study-result-type').selectOption('ymd');
 await page.locator('[data-study-action="matching-run"]').click();
 await page.locator('#op-result-summary [data-card]').first().waitFor();
 assert.deepEqual(errors,[]);
 console.log('PASS: condition selection, rejection display, search, keyboard focus, mobile fixture, light/dark themes, GGV/Four Post/YMD navigation and native captured-state selection.');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
