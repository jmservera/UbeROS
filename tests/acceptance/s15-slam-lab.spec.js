// S15 - SLAM Lab panel and the experiment API behind it.
// The panel is a native Svelte component that talks to the experiment API
// (services/experiment/server.py, proxied at /experiment/). This spec verifies
// the panel is registered in the window manager, renders live status from the
// API, and that the API answers with a well-formed lifecycle document.
// Starting a real experiment is deliberately out of scope for acceptance: it is
// CPU-heavy and covered by the slam_experiment / bag_eval verification instead.
import { test, expect } from '@playwright/test';

const panel = (page) => page.locator('.slam-lab');

test.describe('S15 - SLAM Lab panel and experiment API', () => {
  test.beforeEach(async ({ page }) => {
    // Start from a known layout so panel counts are deterministic.
    await page.addInitScript(() => window.localStorage.removeItem('uberos.layout.v1'));
    await page.goto('/');
    await expect(page.locator('iframe.panel-frame').first()).toBeAttached({ timeout: 20_000 });
  });

  test('opens from the Panels menu and renders live status', async ({ page }) => {
    await page.getByRole('button', { name: /Panels/ }).click();
    await page.getByRole('menuitemcheckbox', { name: /SLAM Lab/ }).click();

    await expect(panel(page)).toBeVisible();
    await expect(panel(page).getByRole('heading', { name: 'SLAM Lab' })).toBeVisible();
    // The component polls /api/status; the badge reflects the lifecycle.
    await expect(panel(page).locator('.slam-status')).toContainText(
      /idle|running|finished/,
      { timeout: 20_000 }
    );
    await expect(panel(page).getByRole('button', { name: 'Start' })).toBeVisible();
  });

  test('experiment API answers through the proxy with a valid lifecycle', async ({ page }) => {
    const response = await page.request.get('/experiment/api/status');
    expect(response.ok()).toBeTruthy();
    const status = await response.json();
    expect(['idle', 'running', 'finished']).toContain(status.state);
    expect(status).toHaveProperty('run_id');
    expect(status).toHaveProperty('metrics');

    // Stopping when nothing runs is rejected with 409 (never silently accepted).
    if (status.state !== 'running') {
      const stop = await page.request.post('/experiment/api/stop');
      expect(stop.status()).toBe(409);
    }
  });

  test('bag re-evaluation rejects an unknown run id', async ({ page }) => {
    const response = await page.request.post('/experiment/api/runs/20200101-000000/evaluate', {
      data: {},
    });
    expect(response.status()).toBe(409);
  });
});
