// S3 - A ROS command runs in a browser terminal and produces output.
// Machine-testable version: terminal output arrives within 5s and the ROS graph
// exposes /rosout. The browser terminal (ttyd) and rosbridge share the ROS
// container, so we verify (a) the terminal endpoint serves and (b) the ROS graph
// is live by querying it over the same proxy-routed rosbridge WebSocket a
// browser terminal would drive.
import { test, expect } from '@playwright/test';

test.describe('S3 - ROS command in a browser terminal', () => {
  test('terminal (ttyd) endpoint serves through the proxy', async ({ request }) => {
    const res = await request.get('/terminal/');
    expect(res.status()).toBe(200);
  });

  test.describe('Terminal environments', () => {
    test.setTimeout(120_000);
    const streams = new WeakMap();
    const paths = {
      '/terminal/ws': 'ROS',
      '/terminal/gazebo/ws': 'Gazebo',
      '/terminal/turtlesim/ws': 'Turtlesim',
    };

    function watchTerminalStreams(page) {
      const byTarget = new Map();
      streams.set(page, byTarget);
      page.on('websocket', (socket) => {
        const label = paths[new URL(socket.url()).pathname];
        if (!label) return;
        const stream = { text: '' };
        byTarget.set(label, stream);
        socket.on('framereceived', ({ payload }) => {
          stream.text += Buffer.isBuffer(payload) ? payload.toString() : payload;
        });
      });
    }

    test.beforeEach(async ({ page, context }) => {
      watchTerminalStreams(page);
      context.on('page', watchTerminalStreams);
    });

    async function openTerminal(page, label) {
      await page.goto('/');
      await page.getByRole('button', { name: /Panels/ }).click();
      const item = page.getByRole('menuitem', { name: `Add ${label} terminal` });
      await expect(item).toBeVisible();
      await item.focus();
      await page.keyboard.press('Enter');
      const iframe = page.locator(`iframe[title="${label} terminal"]`);
      await expect(iframe).toBeVisible();
      return iframe;
    }

    async function runCommand(page, label, command, expected) {
      const frame = page.frameLocator(`iframe[title="${label} terminal"]`);
      const input = frame.locator('.xterm-helper-textarea');
      await expect(input).toBeAttached();
      await expect.poll(() => streams.get(page)?.get(label)?.text ?? '', { timeout: 30_000 }).toContain('root@');
      const stream = streams.get(page).get(label);
      const offset = stream.text.length;
      await input.focus();
      await page.keyboard.type(command);
      await page.keyboard.press('Enter');
      const output = expect.poll(() => stream.text.slice(offset), { timeout: 30_000 });
      if (expected instanceof RegExp) await output.toMatch(expected);
      else await output.toContain(expected);
    }

    test('ROS terminal starts with the ROS environment', async ({ page }) => {
      await page.goto('/');
      const iframe = page.locator('iframe[title="ROS terminal"]');
      await expect(iframe).toBeVisible();
      const url = await iframe.getAttribute('src');
      await runCommand(page, 'ROS', 'export UBEROS_TERMINAL_TEST=preserved; echo "ENV_${UBEROS_TERMINAL_ENV}_${ROS_DISTRO}"', /ENV_ros_[a-z]+/);
      await runCommand(page, 'ROS', 'command -v ros2', '/bin/ros2');
      const previousStream = streams.get(page).get('ROS');
      await page.reload();
      await expect(page.locator('iframe[title="ROS terminal"]')).toHaveAttribute('src', url);
      await expect.poll(() => streams.get(page)?.get('ROS')).not.toBe(previousStream);
      await runCommand(page, 'ROS', 'echo "LEGACY_${UBEROS_TERMINAL_TEST}"', 'LEGACY_preserved');
    });

    for (const [label, target] of [['Gazebo', 'gazebo'], ['Turtlesim', 'turtlesim']]) {
      test(`${label} terminal uses its own sourced environment and reconnects`, async ({ page, context }) => {
        const iframe = await openTerminal(page, label);
        const url = await iframe.getAttribute('src');
        await runCommand(
          page,
          label,
          'export UBEROS_TERMINAL_TEST=preserved; echo "ENV_${UBEROS_TERMINAL_ENV}_${ROS_DISTRO}"',
          new RegExp(`ENV_${target}_[a-z]+`)
        );
        await runCommand(page, label, 'command -v ros2', '/bin/ros2');
        if (target === 'gazebo') {
          await runCommand(page, label, 'gz service -l | grep -Fx "/world/$(printf uberos_default)/create"', '/world/uberos_default/create');
        }

        const previousStream = streams.get(page).get(label);
        await page.reload();
        await expect(page.locator(`iframe[title="${label} terminal"]`)).toHaveAttribute('src', url);
        await expect.poll(() => streams.get(page)?.get(label)).not.toBe(previousStream);
        await runCommand(page, label, 'echo "SESSION_${UBEROS_TERMINAL_TEST}"', 'SESSION_preserved');

        if (target === 'gazebo') {
          const header = page.locator('.lm_header', {
            has: page.locator('.lm_title', { hasText: '(Gazebo)' }),
          });
          const [popup] = await Promise.all([
            context.waitForEvent('page'),
            header.locator('.lm_popout').click(),
          ]);
          await expect(popup.locator('iframe[title="Gazebo terminal"]')).toHaveAttribute('src', url);
          await runCommand(popup, label, 'echo "POPOUT_${UBEROS_TERMINAL_TEST}"', 'POPOUT_preserved');
          await popup.locator('.lm_popin').click();
          await expect(page.locator('iframe[title="Gazebo terminal"]')).toHaveAttribute('src', url);
        }
      });
    }

    test('unavailable simulator explains recovery and retries', async ({ page }) => {
      const unavailable = '**/terminal/gazebo/';
      await page.route(unavailable, (route) => route.fulfill({ status: 503, body: 'unavailable' }));
      await page.goto('/');
      await page.getByRole('button', { name: /Panels/ }).click();
      await page.getByRole('menuitem', { name: 'Add Gazebo terminal' }).click();
      await expect(page.locator('.panel-body[role="status"]')).toContainText('Start Gazebo from the Simulators menu');
      await page.unroute(unavailable);
      await page.getByRole('button', { name: 'Retry' }).click();
      await expect(page.locator('iframe[title="Gazebo terminal"]')).toBeVisible();
    });

    test('terminal stack plus uses the active environment', async ({ page }) => {
      await openTerminal(page, 'Gazebo');
      const header = page.locator('.lm_header', {
        has: page.locator('.lm_title', { hasText: '(Gazebo)' }),
      });
      await header.locator('.uberos-add-terminal').click();
      await expect(page.locator('iframe[title="Gazebo terminal"]')).toHaveCount(2);
    });
  });

  test('ROS graph stream is reachable via rosbridge', async ({ page }) => {
    // Load a same-origin page so the browser WebSocket can reach ws://host/ros.
    await page.goto('/');

    const found = await page.evaluate(async () => {
      return await new Promise((resolve) => {
        const ws = new WebSocket(`ws://${location.host}/ros`);
        let settled = false;
        const done = (v) => {
          if (settled) return;
          settled = true;
          try { ws.close(); } catch { /* ignore */ }
          resolve(v);
        };
        const timer = setTimeout(() => done(false), 5000);

        ws.onopen = () => {
          // Subscribing to /rosout verifies the browser can stream ROS graph
          // data through rosbridge over the proxy-routed websocket.
          ws.send(JSON.stringify({ op: 'subscribe', topic: '/rosout', id: 's3' }));
        };
        ws.onmessage = (event) => {
          try {
            const msg = JSON.parse(event.data);
            if (msg?.op === 'publish' && msg?.topic === '/rosout') {
              clearTimeout(timer);
              done(true);
            }
          } catch { /* ignore non-JSON frames */ }
        };
        ws.onerror = () => { clearTimeout(timer); done(false); };
      });
    });

    expect(found, 'rosbridge should stream /rosout messages from the ROS graph').toBe(true);
  });
});
