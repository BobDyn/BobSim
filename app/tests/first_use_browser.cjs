// Run only against a disposable copy of the desktop example. This creates library vehicles and studies.
const assert = require('node:assert/strict');
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright-core');
const {execFileSync} = require('node:child_process');
const path = require('node:path');
const url = process.env.BOBSIM_URL;
const out = process.env.BOBSIM_TEST_OUTPUT;
assert.ok(url && out && process.env.BOBSIM_TEST_DISPOSABLE === '1');
const started = Date.now();
const log = (...args) => console.log(((Date.now()-started)/1000).toFixed(2), ...args);

(async () => {
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM_EXECUTABLE});
  const page = await browser.newPage({viewport:{width:1366,height:768}});
  page.setDefaultTimeout(8500);
  const errors = [];
  page.on('pageerror', e=>errors.push(e.message));
  page.on('response', async res=>{if(res.status()>=400) log(res.url(), (await res.text()).slice(-340));});
  const l = selector=>page.locator(selector);
  const text = name=>page.getByText(name,{exact:true}).filter({visible:true}).first();
  const button = name=>page.getByRole('button',{name,exact:true});
  const wait = ms=>page.waitForTimeout(ms);
  const go = async (item,ms=300)=>{
    await (typeof item==='string'?text(item):item).click();
    await wait(ms);
  };
  const shot = name=>page.screenshot({path:path.join(out,name+'.png')});
  const edit = async (input,value)=>{
    await input.fill(value);
    await input.press('Tab');
    await wait(400);
  };
  const newStudy = async name=>{
    await go('Study options');
    await go('New study');
    await page.getByPlaceholder('e.g. Roll stiffness study').fill(name);
    await go('Create study',750);
    await go('Add simulation');
    const choices = l('#workflow-grid [data-configure-workflow]');
    await choices.first().waitFor();
    const expected = require('../../tests/fixtures/practice_ev_catalog.json');
    const actual = await choices.evaluateAll(items=>items.map(item=>[
      item.dataset.configureWorkflow,item.getAttribute('aria-label')
    ]));
    assert.equal(actual.length,Object.keys(expected).length);
    for (const [id,label] of Object.entries(expected)) {
      assert.deepEqual(actual.filter(([key])=>key===id),[[id,'Add '+label]]);
    }
    assert.doesNotMatch(await l('#simulation-catalog').textContent(), /(?:3|6|10|14)[ -]?DOF|DynPy|KinPy|LiteDirect/i);
  };
  const run = async n=>{
    await go(button('Run').first(),500);
    const bounds = await text('Run simulation').boundingBox();
    assert.ok(bounds && bounds.y + bounds.height <= 768, 'Run button outside viewport');
    await go('Run simulation',480);
    await page.waitForFunction(()=>document.querySelector('.study-execution > summary')?.innerText.includes('Last run'),null,{timeout:240000});
    const summary = await l('.study-execution > summary').innerText();
    log(summary);
    assert.ok(summary.includes(n+' / '+n),summary);
    await go('View results',1000);
  };
  const report = async name=>{
    await go('Export');
    const download = page.waitForEvent('download',{timeout:90000});
    await go('Report PDF');
    const target = path.join(out,name+'.pdf');
    await (await download).saveAs(target);
    return execFileSync('pdftotext',[target,'-'],{encoding:'utf8'});
  };
  try {
    await page.goto(url);
    await go('Create from a template');
    assert.equal(await l('#start-template-picker').inputValue(),'PracticeEV');
    await page.getByPlaceholder('New vehicle name').fill('Club EV');
    await go('Create Vehicle',1300);
    const title = l('#vehicle-name-input');
    assert.equal(await title.inputValue(),'Club EV');
    assert.equal(await l('[data-field-path*="damper"]:visible').count(),0);
    await shot('architecture');
    await go('Files');
    await page.getByPlaceholder('Save as name').fill('Club Copy');
    await go('Save As',1300);
    assert.equal(await title.inputValue(),'Club Copy');
    log('Vehicle and copy created');
    await go(button('Setup').first());
    await go('Suspension');
    await go('Damper');
    for(const axle of ['front','rear']) {
      await l('[data-suspension-axle]:visible').selectOption(axle);
      await wait(340);
      assert.equal(await l('[data-field-path^="'+axle+'.actuation.shock.damper."]:visible input').count(),4);
      await shot(axle);
    }
    await go('Mass');
    const mass = l('[data-field-path="sprung_mass.mass_kg"]:visible input');
    assert.equal(await mass.inputValue(),'160.64');
    await edit(mass,'165.64');
    await go('Save Vehicle',1250);
    await go('Study',800);
    await newStudy('Mass sensitivity');
    await go(button('Add Maneuver'),800);
    await l('select:visible').last().selectOption({label:'Step'});
    await wait(540);
    await edit(l('input:visible').nth(4),'1.5');
    await go(button('Setup').last());
    await go('Create parameter sweep');
    await go('Add parameter');
    await edit(l('input:visible').last(),'160.64');
    await go('Preview sweep');
    await go('Create 1 variant',600);
    log('Two vehicle configurations');
    await run(2);
    await shot('results');
    assert.equal(await l('#study-compared-count').textContent(),'2');
    const pdf = await report('comparison');
    log(pdf.slice(0,340));
    assert.match(pdf,/165\.64/);
    assert.match(pdf,/160\.64/);
    log('Comparison exported');
    await newStudy('Four Post');
    await go(button('Add Four Post'),800);
    await run(1);
    await shot('four-post');
    await page.reload();
    await go('Open Michigan example',900);
    await text('Linked GGV').waitFor();
    assert.doesNotMatch(await l('body').innerText(), /LiteDirect|DynPy|KinPy/);
    await go('Results',900);
    await l('#study-result-type').selectOption('lap-qss');
    await wait(1200);
    await page.getByText('110.989',{exact:false}).first().waitFor();
    await shot('lap');
    assert.match(await report('michigan'),/110\.989 s/);
    await newStudy('Yaw balance');
    await go(button('Add YMD'));
    await text('BobLib · Lite').waitFor({timeout:30000});
    assert.doesNotMatch(await l('body').innerText(), /Save this vehicle to your library first|LiteDirect/);
    await run(1);
    await text('Diagnostics').waitFor();
    const yaw = await report('yaw');
    assert.match(yaw, /Club Copy · Sprung mass 165\.64 kg/);
    assert.match(yaw, /Yaw moment.*15 m\/s/);
    assert.deepEqual(errors,[]);
    log('Passed');
  } catch (error) {
    await shot('failure');
    log(errors,(await l('body').innerText()).slice(-1300));
    throw error;
  } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
