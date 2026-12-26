// Exercise the real controller without creating studies or starting simulations.
const assert = require('node:assert/strict');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright-core');
const base = process.env.BOBSIM_URL || 'http://127.0.0.1:8765';

(async () => {
  const browser = await chromium.launch({ headless: true });
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    const catalog = await (await page.request.get(base + '/api/studies')).json();
    await page.route('**/api/studies', async route => {
      assert.equal(route.request().method(), 'GET', 'Navigation must not create a study');
      await route.fulfill({ json: { ...catalog, studies: [] } });
    });
    await page.goto(base + '/');
    await page.locator('#start-active-btn').click();
    for (const theme of ['light', 'dark']) {
      await page.evaluate(theme => {
        if (state.dark !== (theme === 'dark')) toggleTheme();
      }, theme);
      await page.getByRole('button', { name: 'Study', exact: true }).click();
      await page.locator('#study-new-name').waitFor();
      await page.waitForFunction(() => document.querySelector('#study-message').textContent === '');
      assert.equal(await page.locator('#study-message').innerText(), '');
      assert(await page.locator('#study-run').isDisabled());
      assert(await page.locator('#study-execution-progress').isHidden());
      await page.getByRole('button', { name: 'Setup', exact: true }).first().click();
    }
    assert.deepEqual(errors, []);
    console.log('PASS: empty Study opens in both themes without progress errors or starting a run.');
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
