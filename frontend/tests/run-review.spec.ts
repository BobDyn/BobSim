import { expect, test } from '@playwright/test';

declare global {
  interface Window {
    fixture: {
      mount(patch?: Record<string, unknown>, available?: { id: string; label: string }[]): void;
      update(status: { active?: boolean; submitting?: boolean }): void;
      dispose(): void;
    };
  }
}

test.beforeEach(async ({ page }) => {
  page.on('pageerror', error => { throw error; });
  await page.route('**/api/**', () => { throw new Error('A shared component must not call an API'); });
  await page.goto('/');
  await page.evaluate(() => document.fonts.ready);
});

for (const theme of ['light', 'dark']) {
  for (const width of [1280, 800]) {
    test(`${theme} run review at ${width}px`, async ({ page }) => {
      await page.setViewportSize({ width, height: 1000 });
      await page.evaluate(value => { document.documentElement.dataset.theme = value; }, theme);
      await expect(page.locator('#preview')).toHaveScreenshot(`run-review-${theme}-${width}.png`);
      await expect(page.getByRole('button', { name: 'Run simulation' })).toBeEnabled();
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
    });
  }
}

test('scope, pending and active execution have distinct controls', async ({ page }) => {
  await expect(page.locator('[data-run-total]')).toHaveText('9 cases');
  await page.getByText('Step steer', {exact:true}).click();
  await page.getByText('Sine steer', {exact:true}).click();
  await page.getByText('YMD (registered vehicle)', { exact: true }).click();
  await expect(page.getByRole('button', { name: 'Run simulation' })).toBeDisabled();
  await page.getByText('Step steer', {exact:true}).click();
  await page.getByText('Sine steer', {exact:true}).click();
  await page.evaluate(() => window.fixture.update({ submitting: true }));
  await expect(page.getByRole('button', { name: 'Run simulation' })).toBeDisabled();
  await expect(page.getByRole('checkbox', { name: 'Step steer' })).toBeDisabled();
  await page.evaluate(() => window.fixture.update({ submitting: false, active: true }));
  await expect(page.getByRole('button', { name: 'Run simulation' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Cancel run' })).toBeEnabled();
  await expect(page.locator('#preview')).toHaveScreenshot('run-review-active.png');
  await page.evaluate(() => window.fixture.update({ active: false }));
  await expect(page.getByRole('checkbox', { name: 'YMD (registered vehicle)', exact: true })).not.toBeChecked();
});

test('missing calibration and broken references block execution', async ({ page }) => {
  await page.evaluate(() => window.fixture.mount({}, []));
  await expect(page.getByRole('alert')).toContainText('Select an available compiled vehicle');
  await expect(page.getByRole('button', { name: 'Run simulation' })).toBeDisabled();
  await expect(page.locator('#preview')).toHaveScreenshot('run-review-invalid.png');
  await page.getByText('YMD (registered vehicle)', { exact: true }).click();
  await expect(page.getByRole('button', { name: 'Run simulation' })).toBeEnabled();
  await page.evaluate(() => window.fixture.mount({ vehicles: [] }));
  await expect(page.getByRole('alert').first()).toContainText('unavailable vehicle or simulation');
  await expect(page.getByRole('button', { name: 'Run simulation' })).toBeDisabled();
});

test('keyboard focus survives status updates and roots can be replaced', async ({ page }) => {
  const scope = page.getByRole('checkbox', { name: 'Step steer' });
  await scope.focus();
  await page.keyboard.press('Space');
  await expect(scope).not.toBeChecked();
  await page.evaluate(() => window.fixture.update({ active: false }));
  await expect(scope).toBeFocused();
  for (let i = 0; i < 3; i++) await page.evaluate(() => window.fixture.mount());
  await expect(page.getByRole('heading', { name: 'Run study' })).toHaveCount(1);
  await page.evaluate(() => window.fixture.dispose());
  await expect(page.locator('#preview')).toBeEmpty();
});

test('component styles leave the surrounding application controls unchanged', async ({ page }) => {
  const properties = ['color', 'background-color', 'font-family', 'font-size', 'padding', 'border-radius', 'display'];
  const styled = await page.locator('#outside').evaluate((element, names) => {
    const style = getComputedStyle(element);
    return names.map(name => style.getPropertyValue(name));
  }, properties);
  await page.evaluate(() => {
    (document.querySelector('link[href="/static/dist/study.css"]') as HTMLLinkElement).disabled = true;
  });
  const original = await page.locator('#outside').evaluate((element, names) => {
    const style = getComputedStyle(element);
    return names.map(name => style.getPropertyValue(name));
  }, properties);
  expect(styled).toEqual(original);
});


test('selecting a consumer includes its inputs and removing an input deselects the consumer', async ({ page }) => {
  await page.evaluate(() => window.fixture.mount({
    analyses: [{id:'step',name:'GGV'}, {id:'sine',name:'Lap',ggv_source_id:'step'}],
    operating_points: undefined,
  }));
  await page.getByText('GGV', {exact:true}).click();
  await expect(page.getByRole('checkbox', {name:'GGV',exact:true})).not.toBeChecked();
  await expect(page.getByRole('checkbox', {name:'Lap',exact:true})).not.toBeChecked();
  await page.getByText('Lap', {exact:true}).click();
  await expect(page.getByRole('checkbox', {name:'GGV',exact:true})).toBeChecked();
  await expect(page.getByRole('checkbox', {name:'Lap',exact:true})).toBeChecked();
});
