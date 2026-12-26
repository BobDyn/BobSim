import { expect, test } from '@playwright/test';

declare global {
  interface Window {
    BobSimTheme: { apply(dark: boolean): void; followBrowser(): void };
  }
}

test.beforeEach(async ({ page }) => {
  await page.route('**/theme-test', route => route.fulfill({
    contentType: 'text/html',
    body: `<!doctype html><script src="/static/theme.js"></script>
      <link rel="stylesheet" href="/static/styles.css"><body></body>`,
  }));
});

for (const initial of ['light', 'dark'] as const) {
  test(`browser starts in ${initial} and follows live changes unless overridden`, async ({ page }) => {
    const other = initial === 'light' ? 'dark' : 'light';
    const root = page.locator('html');
    await page.emulateMedia({ colorScheme: initial });
    await page.goto('/theme-test');
    await expect(root).toHaveCSS('color-scheme', initial);
    await page.emulateMedia({ colorScheme: other });
    await expect(root).toHaveCSS('color-scheme', other);
    await page.evaluate(dark => window.BobSimTheme.apply(dark), initial === 'dark');
    await page.reload();
    await expect(root).toHaveCSS('color-scheme', initial);
    await page.emulateMedia({ colorScheme: initial });
    await page.emulateMedia({ colorScheme: other });
    await expect(root).toHaveCSS('color-scheme', initial);
    await page.evaluate(() => window.BobSimTheme.followBrowser());
    await expect(root).toHaveCSS('color-scheme', other);
    expect(await page.evaluate(() => localStorage.getItem('bobsim-theme'))).toBeNull();
    await page.emulateMedia({ colorScheme: initial });
    await expect(root).toHaveCSS('color-scheme', initial);
  });
}
