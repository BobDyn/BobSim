// Read-only setup walkthrough; requires current front/rear KnC binaries.
const assert = require('node:assert/strict');
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright-core');
const base = process.env.BOBSIM_URL || 'http://127.0.0.1:8768';
(async () => {
  const browser = await chromium.launch({headless:true,
    executablePath:process.env.CHROMIUM_EXECUTABLE, args:['--no-sandbox']});
  try {
    const page = await browser.newPage({viewport:{width:1440,height:1000}});
    const errors = [], requests = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.route('**/api/**', route => {
      const request = route.request(), path = new URL(request.url()).pathname;
      if (request.method() === 'POST' && path !== '/api/kinematics/travel'
          && path !== '/api/kinematics/curves' && path !== '/api/native/status') return route.abort();
      if (path === '/api/kinematics/travel') requests.push(request.postDataJSON());
      return route.continue();
    });
    await page.goto(base);
    await page.locator('#start-active-btn').click();
    await page.evaluate(() => setView('setup'));
    await page.locator('#travel-toggle').click();
    await page.waitForFunction(() => state.travelResult, {timeout:20000});
    await page.waitForFunction(() => state.travelPaths?.size === 3);
    const neutral = await page.evaluate(() => JSON.stringify(state.travelResult.points));
    const timing = await page.evaluate(() => {
      const slider = document.getElementById('travel-heave_mm');
      const before = performance.now();
      slider.value = 20;
      slider.dispatchEvent(new Event('input', {bubbles:true}));
      return {ms:performance.now()-before, preview:state.travelPreviewKey === state.travelDesiredKey,
        points:JSON.stringify(state.travelDisplayPoints)};
    });
    assert(timing.preview, 'drag must display a cached native preview synchronously');
    assert.notEqual(timing.points, neutral, 'geometry must actually move');
    assert(timing.ms < 100, `cached drag took ${timing.ms} ms`);
    const beforeRelease = requests.length;
    await page.locator('#travel-heave_mm').dispatchEvent('change');
    await page.waitForFunction(() => state.travelResult?.pose.heave_mm === 20);
    assert(requests.length > beforeRelease, 'release must verify the exact native pose');
    await page.locator('#travel-reset').click();
    await page.waitForFunction(() => state.travelResult?.pose.heave_mm === 0);
    await page.locator('#travel-toggle').click();
    assert(await page.locator('#travel-controls').isHidden());
    // Missing binaries must produce visible feedback, with no endless spinner.
    await page.route('**/api/kinematics/travel', route => route.fulfill({status:400,
      contentType:'application/json', body:JSON.stringify({error:'Build Front KnC in Architecture first'})}));
    await page.locator('#travel-toggle').click();
    await page.waitForFunction(() => document.querySelector('#travel-status.travel-error'));
    assert.match(await page.locator('#travel-status').innerText(), /Travel unavailable.*Build Front KnC/);
    assert.deepEqual(errors, []);
    console.log(JSON.stringify({drag_ms:timing.ms, native_requests:requests.length,
      verified:'native motion, synchronous preview, exact release, reset, close and visible missing-binary error'}));
  } finally { await browser.close(); }
})().catch(error => {console.error(error); process.exitCode=1;});
