import { test, expect } from '@playwright/test';

const idle = { state: 'idle', run_id: null, metrics: {}, exit_code: null, timed_out: false };

test.describe('SLAM Lab language selection (mocked backends)', () => {
  test.beforeEach(async ({ page }) => {
    await page.route('**/control/**', async (route) => {
      const path = new URL(route.request().url()).pathname;
      const payload = path === '/control/config' ? { auth: 'off', services: [] } :
        path === '/control/config/settings' ? { settings: {} } :
        path === '/control/simulators' ? { simulators: [] } : { version: 'test' };
      await route.fulfill({ json: payload });
    });
    await page.route(/\/(terminal|editor|sim)\//, (route) =>
      route.fulfill({ contentType: 'text/html', body: '<!doctype html><title>Test panel</title>' }));
    await page.route('**/experiment/api/**', (route) => {
      const path = new URL(route.request().url()).pathname;
      return route.fulfill({ json: path.endsWith('/results') ? { runs: [] } : idle });
    });
  });

  test('switches native UI languages and retains the choice after reload', async ({ page }) => {
    await page.goto('/');
    await page.getByRole('button', { name: /Panels/ }).click();
    await page.getByRole('menuitemcheckbox', { name: /SLAM Lab/ }).click();
    const panel = page.locator('.slam-lab');
    await expect(panel.getByRole('heading', { name: 'Run history' })).toBeVisible();
    await panel.getByRole('combobox', { name: 'Language' }).selectOption('ko');
    await expect(panel).toHaveAttribute('lang', 'ko');
    await expect(panel.getByRole('heading', { name: '실행 이력' })).toBeVisible();
    await page.reload();
    await expect(panel.getByRole('combobox', { name: 'Language' })).toHaveValue('ko');
    await expect(panel.getByRole('heading', { name: '실행 이력' })).toBeVisible();
    await panel.getByRole('combobox', { name: 'Language' }).selectOption('en');
    await expect(panel.getByRole('heading', { name: 'Run history' })).toBeVisible();
  });

  test('uses the browser language before any explicit choice', async ({ browser, baseURL }) => {
    const context = await browser.newContext({ locale: 'ko-KR' });
    const page = await context.newPage();
    try {
      await page.route('**/control/**', (route) => route.fulfill({ json: { settings: {}, simulators: [] } }));
      await page.route(/\/(terminal|editor|sim)\//, (route) =>
        route.fulfill({ contentType: 'text/html', body: '<!doctype html><title>Test panel</title>' }));
      await page.route('**/experiment/api/**', (route) =>
        route.fulfill({ json: route.request().url().endsWith('/results') ? { runs: [] } : idle }));
      await page.goto(baseURL);
      await page.getByRole('button', { name: /Panels/ }).click();
      await page.getByRole('menuitemcheckbox', { name: /SLAM Lab/ }).click();
      await expect(page.locator('.slam-lab')).toHaveAttribute('lang', 'ko');
      await expect(page.getByRole('heading', { name: '실행 이력' })).toBeVisible();
    } finally {
      await context.close();
    }
  });
});
