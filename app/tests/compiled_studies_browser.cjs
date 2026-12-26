// Live smoke test for an isolated app with a qualified Michigan lap and saved maps.
const assert = require('node:assert/strict');
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright-core');
const base = process.env.BOBSIM_URL || 'http://127.0.0.1:8768';

(async () => {
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM_EXECUTABLE});
  try {
    const page = await browser.newPage({viewport: {width: 1430, height: 940}});
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(base);
    await page.getByRole('button', {name: 'Open vehicle', exact: true}).click();
    await page.click('[data-view="study"]');
    await page.click('#open-lite');
    const field = name => page.locator('#lite-form [name=' + name + ']');
    await page.waitForSelector('#lite-form [name=vehicle] option', {state: 'attached'});
    const option = process.env.BOBSIM_TEST_EXAMPLE ? 'option[value^="setup-"]'
      : 'option:not([value^="setup-"]):not([value^="variant-"])';
    const original = await field('vehicle').locator(option).first().getAttribute('value');
    await field('vehicle').selectOption(original);
    await field('study').selectOption('ggv');
    await page.waitForSelector('#lite-plot .trace');
    for (const [study, count] of [['ggv', 2], ['ymd', 22], ['lap', 1]]) {
      await field('study').selectOption(study);
      await page.waitForFunction(n => document.querySelectorAll('#lite-plot .trace').length === n, count);
      const url = await page.locator('#lite-download').getAttribute('href');
      const table = await page.request.get(base + url);
      assert.equal(table.status(), 200);
      const header = (await table.text()).split('\n')[0];
      assert.ok(header.includes({ggv: 'ax_accel_mps2', ymd: 'yaw_moment_Nm', lap: 'station_m'}[study]));
    }
    assert.equal(await field('directions').inputValue(), '8');
    assert.equal(await field('track').inputValue(), 'endurance_michigan_2019');
    if (!process.env.BOBSIM_TEST_EXAMPLE) await field('width').fill('1.42');
    await field('validation').selectOption('qualified');
    const previous = await page.locator('#lite-history').inputValue();
    await page.click('#lite-run');
    await page.waitForFunction(() => document.querySelector('#lite-status').innerText === 'Run complete'
      || document.querySelector('#lite-status').hasAttribute('data-error'));
    assert.equal(await page.locator('#lite-status').innerText(), 'Run complete');
    await page.waitForFunction(id => document.querySelector('#lite-history').value !== id, previous);
    await page.waitForSelector('#lite-plot .trace');
    assert.match(await page.locator('#lite-metrics').innerText(), /Prior qualification/);
    console.log(await page.locator('#lite-metrics').innerText());
    if (process.env.BOBSIM_TEST_SETUP === '1') {
      const setup = await field('vehicle').locator('option[value^="setup-"]').first().getAttribute('value');
      await field('vehicle').selectOption(setup);
      assert.ok(Number(await field('width').inputValue()) > 0);
      await field('study').selectOption('ymd');
      await field('speeds').fill('15');
      const before = await page.locator('#lite-history').inputValue();
      await page.click('#lite-run');
      await page.waitForFunction(id => document.querySelector('#lite-status').hasAttribute('data-error')
        || (document.querySelector('#lite-status').innerText === 'Run complete'
        && document.querySelector('#lite-history').value !== id), before);
      assert.equal(await page.locator('#lite-status').innerText(), 'Run complete');
      assert.equal(await field('vehicle').inputValue(), setup);
      await page.waitForFunction(() => document.querySelectorAll('#lite-plot .trace').length === 22);
      assert.match(await page.locator('#lite-metrics').innerText(), /Prior qualification/);
      console.log(await page.locator('#lite-metrics').innerText());
    }
    if (process.env.BOBSIM_TEST_DRIVER) {
      await field('study').selectOption('driver');
      assert.equal(await field('speeds').isVisible(), false);
      assert.equal(await field('year').inputValue(), '2019');
      await page.waitForFunction(() => document.querySelector('#lite-metrics').innerText.includes('Exact repeat'));
      await page.waitForSelector('#lite-plot .trace');
      assert.match(await page.locator('#lite-metrics').innerText(), /estimated gap/);
      const xs = await page.locator('#lite-plot').evaluate(plot => plot.data[0].x);
      assert.ok(xs.length > 10000 && xs.every(Number.isFinite));
      console.log(await page.locator('#lite-metrics').innerText());
    }
    await page.click('#lite-close');
    assert.equal(await page.locator('#lite-studies').isVisible(), false);
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
})().catch(error => {console.error(error); process.exitCode = 1;});
