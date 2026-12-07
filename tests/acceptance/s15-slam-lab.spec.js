// S15 - SLAM Lab panel and the experiment API behind it.
// The panel (services/experiment/server.py, proxied at /experiment/) starts and
// stops TB3 + Nav2 + SLAM Toolbox runs inside the ROS container. This spec
// verifies the panel is registered in the window manager, renders the
// experiment UI from the single proxy ingress, and that the API answers with a
// well-formed lifecycle document. Starting a real experiment is deliberately
// out of scope for acceptance: it is CPU-heavy and covered by the offline
// bag_eval / slam_experiment verification instead.
import { test, expect } from '@playwright/test';

const panelFrame = (page) => page.locator('iframe.panel-frame[src*="/experiment/"]');

test.describe('S15 - SLAM Lab panel and experiment API', () => {
  test.beforeEach(async ({ page }) => {
    // Start from a known layout so panel counts are deterministic.
    await page.addInitScript(() => window.localStorage.removeItem('uberos.layout.v1'));
    await page.goto('/');
    await expect(page.locator('iframe.panel-frame').first()).toBeAttached({ timeout: 20_000 });
  });

  test('opens from the Panels menu and renders the experiment UI', async ({ page }) => {
    await page.getByRole('button', { name: /Panels/ }).click();
    await page.getByRole('menuitemcheckbox', { name: /SLAM Lab/ }).click();

    await expect(panelFrame(page)).toBeAttached();
    const frame = page.frameLocator('iframe.panel-frame[src*="/experiment/"]');
    await expect(frame.getByRole('heading', { name: 'SLAM Lab' })).toBeVisible();
    // The UI polls /api/status; the placeholder disappears once it answers.
    await expect(frame.locator('#status')).toContainText(/idle|running|finished/, {
      timeout: 20_000,
    });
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
});
