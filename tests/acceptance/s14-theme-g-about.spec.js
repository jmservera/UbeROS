// S14 - The Help ▸ About dialog surfaces the running UbeROS version (Theme G,
// FR-G1/FR-G2/FR-G3). The menubar exposes an About entry; opening it shows a
// modal whose version field reflects GET /control/version. Machine-testable: the
// control endpoint returns a version and the About modal renders that same value.
import { test, expect } from '@playwright/test';

test.describe('S14 - About dialog shows the version', () => {
  test.beforeEach(async ({ page }) => {
    await page.addInitScript(() => window.localStorage.removeItem('uberos.layout.v1'));
    await page.goto('/');
    await expect(page.locator('.uberos-menubar')).toBeVisible({ timeout: 20_000 });
  });

  test('control /version returns a version string (FR-G2)', async ({ request }) => {
    const res = await request.get('/control/version');
    expect(res.status()).toBe(200);
    const body = await res.json();
    expect(typeof body.version).toBe('string');
    expect(body.version.length).toBeGreaterThan(0);
  });

  test('menubar exposes an About entry', async ({ page }) => {
    await expect(page.getByRole('button', { name: /^About$/ })).toBeVisible();
  });

  test('About dialog renders the control-plane version (FR-G3)', async ({ page, request }) => {
    const expected = (await (await request.get('/control/version')).json()).version;

    await page.getByRole('button', { name: /^About$/ }).click();

    const dialog = page.getByRole('dialog', { name: /About UbeROS/ });
    await expect(dialog).toBeVisible();

    const shown = dialog.getByTestId('about-version');
    await expect(shown).toBeVisible();
    await expect(shown).toHaveText(expected);
  });

  test('running ROS and Gazebo report their actual versions', async ({ request }) => {
    const res = await request.get('/control/versions');
    expect(res.status()).toBe(200);
    const body = await res.json();
    expect(body.ros.status).toBe('available');
    expect(body.ros.distro).toBeTruthy();
    expect(body.ros.packageVersion).toBeTruthy();
    expect(body.gazebo.status).toBe('available');
    expect(body.gazebo.simVersion).toMatch(/^\d+\.\d+\.\d+/);
    expect(body.services.find((service) => service.name === 'gazebo')?.imageId).toBeTruthy();
  });

  test('refreshes version details while the dialog stays open', async ({ page }) => {
    let requests = 0;
    await page.route('**/control/versions', async (route) => {
      requests += 1;
      await route.fulfill({ json: {
        ros: { distro: 'jazzy', packageVersion: '1.0' },
        gazebo: { rosDistro: 'jazzy', simVersion: requests === 1 ? '8.0.0' : '9.0.0', releaseFamily: requests === 1 ? 'Harmonic' : 'Ionic' },
        services: [],
      } });
    });
    await page.getByRole('button', { name: /^About$/ }).click();
    const dialog = page.getByRole('dialog', { name: /About UbeROS/ });
    await expect(dialog.getByTestId('about-gazebo-version')).toHaveText('8.0.0');
    await expect(dialog.getByTestId('about-gazebo-version')).toHaveText('9.0.0', { timeout: 12_000 });
    await expect(dialog.getByTestId('about-gazebo-family')).toHaveText('Ionic (inferred)');
  });

  test('reports a Docker version lookup error without hiding the UbeROS version', async ({ page }) => {
    await page.route('**/control/versions', (route) => route.fulfill({ status: 500, body: 'error' }));
    await page.getByRole('button', { name: /^About$/ }).click();
    const dialog = page.getByRole('dialog', { name: /About UbeROS/ });
    await expect(dialog.getByRole('status')).toContainText('unavailable');
    await expect(dialog.getByTestId('about-version')).not.toHaveText('Unavailable');
  });
});
