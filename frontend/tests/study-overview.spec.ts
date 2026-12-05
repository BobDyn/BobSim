import { expect, test } from '@playwright/test';

declare global {
  interface Window {
    removed: string[][];
    overviewFixture: { mount(patch?: Record<string, unknown>): void; update(status: { active: boolean }): void; dispose(): void };
  }
}

test.beforeEach(async ({ page }) => {
  page.on('pageerror', error => { throw error; });
  await page.route('**/api/**', () => { throw new Error('Overview must not call APIs'); });
  await page.goto('/frontend/tests/fixtures/study-overview.html');
  await page.evaluate(() => document.fonts.ready);
});

for (const theme of ['light', 'dark']) for (const width of [1280, 800]) {
  test(`${theme} overview at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 1000 });
    await page.evaluate(value => { document.documentElement.dataset.theme = value; }, theme);
    await expect(page.locator('#preview')).toHaveScreenshot(`overview-${theme}-${width}.png`);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
    await expect(page.getByText(/Separate compiled vehicle; study variants excluded/)).toBeVisible();
    await expect(page.getByRole('button', { name: 'Remove Variant 1' })).toBeHidden();
    await expect(page.getByRole('button', { name: 'Configure Four Post' })).toBeVisible();
  });
}

test('variant management is disclosed, keyboard accessible and locked during execution', async ({ page }) => {
  await expect(page.getByRole('button', { name: 'Remove all variants' })).toBeHidden();
  const disclosure = page.locator('.bs-variant-details summary');
  await disclosure.focus(); await page.keyboard.press('Enter');
  await expect(page.getByRole('button', { name: 'Remove Variant 1' })).toBeVisible();
  await expect(page.getByText('1,400 N·m/rad', { exact: false })).toBeVisible();
  await page.getByRole('button', { name: 'Remove all variants' }).click();
  expect(await page.evaluate(() => window.removed)).toEqual([['v1', 'v2']]);
  await page.evaluate(() => window.overviewFixture.update({ active: true }));
  await expect(page.getByRole('button', { name: 'Remove all variants' })).toBeDisabled();
  await expect(page.getByRole('button', { name: 'Remove Variant 1' })).toBeDisabled();
  await expect(page.getByRole('button', { name: 'Create parameter sweep' })).toBeDisabled();
  await expect(page.locator('.bs-variant-details')).toHaveAttribute('open', '');
  await page.evaluate(() => window.overviewFixture.update({ active: false }));
  await expect(page.getByRole('button', { name: 'Remove all variants' })).toBeEnabled();
});

test('empty membership and invalid run plan remain explicit', async ({ page }) => {
  await page.evaluate(() => window.overviewFixture.mount({ vehicles: [], analyses: [], nativeSpeeds: undefined, error: 'Required GGV input is unavailable.' }));
  await expect(page.getByRole('alert')).toHaveText('Required GGV input is unavailable.');
  await expect(page.getByText('Not configured · Separate compiled vehicle')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Create parameter sweep' })).toBeDisabled();
  await expect(page.getByText('No vehicle selected.')).toBeVisible();
  await page.evaluate(() => window.overviewFixture.dispose());
  await expect(page.locator('#preview')).toBeEmpty();
});
