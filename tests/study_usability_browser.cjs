// Regression walkthrough of saved-run ownership and usable laptop result layout.
// Reads existing archives; rejects execution and all configuration mutations.
const assert=require('node:assert/strict');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright-core');
const base=process.env.BOBSIM_URL||'http://127.0.0.1:8768';
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_EXECUTABLE,args:['--no-sandbox','--enable-unsafe-swiftshader']});
 try{
  const page=await browser.newPage({viewport:{width:1366,height:768}}),errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  const catalog=await (await page.request.get(base+'/api/studies')).json();
  const study=await (await page.request.get(base+'/api/studies?id='+catalog.studies[0].id)).json();
  const archived=study.result_sets.filter(r=>r.kind==='batch'&&r.vehicles.length>1&&r.workflow_ids.includes('ggv')&&r.workflow_ids.includes('four-post')&&r.status==='succeeded').at(-1);
  const native=study.result_sets.find(r=>r.kind==='native'&&r.status==='complete');
  assert(archived&&native,'Existing multivehicle and YMD archives required');
  await page.route('**/api/**',route=>{
   const req=route.request(),path=new URL(req.url()).pathname;
   if(req.method()==='POST'&&path!=='/api/studies/report')return route.abort('blockedbyclient');
   return route.continue();
  });
  await page.goto(base+'/');await page.locator('#start-active-btn').click();await page.evaluate(()=>setView('study'));
  await page.locator('.study-dashboard').waitFor();
  assert.match(await page.locator('.study-dashboard').innerText(),/Matching saved inputs/);
  assert(await page.locator('#study-execution-progress').isHidden(),'Old completion must not occupy current setup header');
  await page.locator('[data-study-tab="results"]').click();
  await page.locator('#study-result-run').selectOption(archived.id);
  await page.locator('#study-result-type').selectOption('four-post');
  await page.locator('#study-result-summary [data-card]').first().waitFor();
  await page.locator('#study-result-type').selectOption('ggv');
  await page.locator('#study-report-pages svg').first().waitFor();
  assert.equal(await page.locator('#study-result-run').inputValue(),archived.id);
  assert((await page.locator('#study-result-variant option').count())>1,'Archive variants must survive simulation changes');
  await page.locator('#study-result-variant').selectOption({index:1});
  await page.locator('#study-report-pages svg').first().waitFor();
  const variant=await page.locator('#study-result-variant').inputValue();
  await page.locator('#study-result-type').selectOption('four-post');await page.locator('#study-result-summary [data-card]').first().waitFor();
  await page.locator('#study-result-type').selectOption('ggv');await page.locator('#study-report-pages svg').first().waitFor();
  assert.equal(await page.locator('#study-result-variant').inputValue(),variant);
  for(const dark of [true,false]){
   await page.evaluate(dark=>{if(state.dark!==dark)toggleTheme();},dark);
   await page.locator('#study-report-pages svg').first().waitFor();
   await page.waitForFunction(()=>{
    const svg=document.querySelector('#study-report-pages svg'),box=svg?.getBoundingClientRect();
    return box&&box.height>=200&&box.bottom<=innerHeight-20;
   });
   assert(await page.locator('#study-result-run').isVisible());
   await page.screenshot({path:`/tmp/bobsim-study-results-${dark?'dark':'light'}.png`});
  }
  await page.locator('#study-result-type').selectOption('ymd');
  await page.getByText('YMD is not included in this saved run',{exact:true}).waitFor();
  assert.equal(await page.locator('#study-result-run').inputValue(),archived.id);
  assert(await page.locator('[data-study-action="report-export"]').isDisabled());
  await page.locator('#study-result-run').selectOption(native.id);
  await page.locator('#op-result-summary [data-card]').first().waitFor();
  assert(await page.locator('#op-result-summary [data-condition]').isHidden(),'One speed selector');
  await page.locator('#op-speed').selectOption({index:1});
  await page.locator('#op-plot [data-point]').first().focus();await page.keyboard.press('Enter');
  await page.waitForFunction(()=>document.querySelector('#op-metrics').textContent.includes('tire load'));
  await page.waitForFunction(()=>{
   const box=document.querySelector('#op-plot svg').getBoundingClientRect();return box.bottom<=innerHeight-20;
  });
  assert.match(await page.locator('#op-point-title').innerText(),/m\/s.*β.*steering/);
  const title=await page.locator('#op-point-title').boundingBox();assert(title.y>0&&title.y<600);
  await page.screenshot({path:'/tmp/bobsim-study-ymd-inspector.png'});
  assert.deepEqual(errors,[]);
  console.log('PASS: archived run/variant identity, explicit missing simulation, laptop plot fit, both themes, one speed control and selected-point context. No mutations or simulations.');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
