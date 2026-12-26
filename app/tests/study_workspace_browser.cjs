// Real controller walkthrough. Simulation creation is intercepted; no solvers run.
const assert = require('node:assert/strict');
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright-core');
const base = process.env.BOBSIM_URL || 'http://127.0.0.1:8769';
(async () => {
  const browser = await chromium.launch({headless:true, args:['--no-sandbox','--enable-unsafe-swiftshader']});
  const page = await browser.newPage({viewport:{width:1366,height:900}});
  page.setDefaultTimeout(15000);
  const errors=[], rejected=[];
  page.on('pageerror', error => errors.push(error.message));
  try {
    const catalog = await (await page.request.get(base+'/api/studies')).json();
    const first = await (await page.request.get(base+'/api/studies?id='+catalog.studies[0].id)).json();
    const second = await (await page.request.get(base+'/api/studies?id='+catalog.studies[1].id)).json();
    const analysis = first.analyses.find(item=>item.workflow_id==='four-post');
    assert(analysis && second.id!==first.id, 'Two saved studies and a Four Post configuration required');
    let loaded, created, fakeStudy, failSwitch=false;
    const json=(route,body)=>route.fulfill({contentType:'application/json',body:JSON.stringify(body)});
    await page.route('**/api/**', async route => {
      const request=route.request(),url=new URL(request.url()),path=url.pathname;
      if(request.method()==='GET') {
        if(path==='/api/studies' && url.searchParams.get('id')===second.id && failSwitch) {
          failSwitch=false;return route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({error:'Study temporarily unavailable'})});
        }
        if(path==='/api/studies' && url.searchParams.get('id')===first.id && fakeStudy)return json(route,fakeStudy);
        return route.continue();
      }
      const body=request.postDataJSON();
      if(path==='/api/simulations' && body.action==='list')return route.continue();
      if(path==='/api/simulations' && body.action==='load' && body.id===analysis.id) {
        // Same operation as opening a saved setup; does not edit its saved values.
        const response=await route.fetch();loaded=await response.json();return json(route,loaded);
      }
      if(path==='/api/simulations' && body.action==='create') {
        assert.equal(body.study_id,first.id);
        created={...structuredClone(loaded.simulation),id:'browser-audit-simulation',name:'Audit Four Post'};
        fakeStudy={...structuredClone(first),analyses:[...first.analyses,created]};
        return json(route,{...loaded,simulations:[...loaded.simulations,created],simulation:created});
      }
      if(path==='/api/simulations' && body.action==='load' && body.id===created?.id)
        return json(route,{...loaded,simulations:[...loaded.simulations,created],simulation:created});
      if(path==='/api/studies' && ['add-operating-analysis','remove-operating-analysis'].includes(body.action)) {
        fakeStudy.operating_points.enabled=body.action==='add-operating-analysis';
        return json(route,fakeStudy);
      }
      if(path==='/api/studies' && body.action==='preview')return route.continue();
      if(path==='/api/studies/report')return route.continue();
      rejected.push({path,action:body.action});return route.abort('blockedbyclient');
    });
    await page.goto(base+'/');await page.locator('#start-active-btn').click();
    await page.getByRole('button',{name:'Study',exact:true}).click();
    await page.locator('.bs-study-overview').waitFor();
    // The old selector read its value after rendering, which reselected the old study.
    await page.locator('#study-picker').selectOption(second.id);
    await page.waitForFunction(id=>document.querySelector('#study-picker').value===id && !document.querySelector('#study-picker').disabled,second.id);
    assert.equal(await page.evaluate(()=>BobSimStudies.identity()),second.id);
    if(second.vehicles.length>1)assert(await page.locator('.bs-variant-details').isVisible());
    await page.locator('#study-picker').selectOption(first.id);
    await page.waitForFunction(id=>BobSimStudies.identity()===id,first.id);
    failSwitch=true;await page.locator('#study-picker').selectOption(second.id);
    await page.waitForFunction(()=>document.querySelector('#study-message').textContent.includes('unavailable'));
    assert.equal(await page.locator('#study-picker').inputValue(),first.id);
    assert.equal(await page.evaluate(()=>BobSimStudies.identity()),first.id);
    await page.getByRole('button',{name:'Create parameter sweep'}).click();
    await page.locator('#study-sweep-search').fill('front anti-roll');
    assert(await page.locator('[data-study-action="generate"]').isHidden());
    await page.locator('[data-study-action="dimension"]').click();
    await page.locator('[data-dim="values"]').fill('1000, 1500, 2000');
    await page.locator('[data-study-action="preview"]').click();
    await page.getByRole('button',{name:'Create 3 variants'}).waitFor();
    assert.equal(await page.locator('#study-sweep-combination').isHidden(),true);
    await page.locator('.study-workflow-nav [data-study-tab="vehicles"]').click();
    await page.getByRole('button',{name:'Configure '+analysis.name,exact:true}).click();
    await page.locator('#sim-config-form input').first().waitFor();
    await page.locator('.study-workflow-nav [data-study-tab="vehicles"]').click();
    await page.getByRole('button',{name:'Add simulation',exact:true}).click();
    await page.locator('#simulation-catalog').waitFor({state:'visible'});
    assert(await page.locator('#workflow-grid').evaluate(el=>el.classList.contains('workflow-list-compact')));
    assert.equal(await page.locator('#simulation-catalog .simulation-details').count(),0);
    await page.locator('[data-configure-workflow="four-post"]').click();
    await page.waitForFunction(()=>document.querySelector('#simulation-modal-title').textContent.includes('Audit Four Post'));
    assert(await page.locator('#sim-config-form').isVisible(),'New simulation opens settings directly');
    assert.equal(await page.evaluate(()=>BobSimStudies.simulationScope()),first.id);
    for(const dark of [true,false]) {
      await page.evaluate(dark=>{if(state.dark!==dark)toggleTheme();},dark);
      await page.locator('.study-workflow-nav [data-study-tab="vehicles"]').click();
      await page.locator('.bs-study-overview').waitFor();
      await page.screenshot({path:`/tmp/bobsim-minimal-study-${dark?'dark':'light'}.png`});
    }
    // Native YMD is added and configured through the same picker and row.
    const retained=structuredClone(fakeStudy.operating_points.run_ids);
    await page.getByRole('button',{name:'Configure YMD (registered vehicle)',exact:true}).click();
    await page.locator('#op-source').waitFor();
    page.once('dialog',dialog=>dialog.accept());
    await page.getByRole('button',{name:'Delete simulation',exact:true}).click();
    await page.locator('.bs-study-overview').waitFor();
    assert.equal(await page.getByRole('button',{name:'Configure YMD (registered vehicle)',exact:true}).count(),0);
    assert.deepEqual(fakeStudy.operating_points.run_ids,retained);
    await page.getByRole('button',{name:'Add simulation',exact:true}).click();
    // A registered solver and the calibration-aware Study YMD coexist.
    await page.locator('[data-configure-workflow="ymd"]').waitFor();
    await page.locator('[data-configure-workflow="native-ymd"]').click();
    await page.locator('#op-source').waitFor();
    await page.locator('.study-workflow-nav [data-study-tab="vehicles"]').click();
    await page.getByRole('button',{name:'Configure YMD (registered vehicle)',exact:true}).waitFor();
    assert.equal(await page.getByRole('button',{name:'Configure YMD (registered vehicle)',exact:true}).count(),1);
    assert.deepEqual(rejected,[]);assert.deepEqual(errors,[]);
    console.log('PASS: study switch/recovery, sweep preview, direct picker, intercepted creation into settings, both themes. No simulations or persistent variants created.');
  } catch(error) {
    console.error(JSON.stringify({errors,rejected,text:await page.locator('body').innerText()}));
    await page.screenshot({path:'/tmp/bobsim-workspace-integration-failure.png'});throw error;
  } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
