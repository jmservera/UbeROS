// S11 - Theme C deterministic turtlesim evidence.
// Verifies the noVNC route, ROS topic visibility, and actual command delivery
// and pose changes from the ros service container.
import { test, expect } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { execInService, getSimulators, REPO_ROOT } from '../helpers/stack.js';

const FR_C3_SIGNAL_POLICY = Object.freeze({
  requiredNode: '/turtlesim',
  requiredTopics: ['/turtle1/cmd_vel', '/turtle1/pose'],
});

async function ensureTurtlesimRunning(request) {
  const simulators = await getSimulators(request);
  const turtlesim = simulators.find((s) => s.id === 'turtlesim');
  test.skip(!turtlesim, 'turtlesim simulator is not installed in this build');

  if (turtlesim.state !== 'running') {
    const launch = await request.post('/control/simulators/turtlesim/launch');
    // The registry-missing case is already handled by the test.skip above, so
    // reaching here means turtlesim IS installed. A 404 now means the registry
    // advertises the simulator but its container was never created — a stack
    // misconfiguration that must fail fast rather than hide behind a skip or
    // an opaque readiness timeout. Require the documented 200.
    expect(launch.status()).toBe(200);
  }

  await expect
    .poll(() => rosNodeList(), { timeout: 120_000 })
    .toEqual(expect.arrayContaining([FR_C3_SIGNAL_POLICY.requiredNode]));
}

function assertFrC3DeterministicSignal() {
  const topics = rosTopicList();
  expect(topics).toEqual(expect.arrayContaining(FR_C3_SIGNAL_POLICY.requiredTopics));
}

function rosTopicList() {
  try {
    return execInService('ros', `bash -lc '${rosShell("ros2 topic list --no-daemon --spin-time 5")}'`)
      .split(/\r?\n/)
      .map((line) => line.trim())
      .filter(Boolean);
  } catch {
    return [];
  }
}

function rosNodeList() {
  try {
    return execInService('ros', `bash -lc '${rosShell("ros2 node list --no-daemon --spin-time 5")}'`)
      .split(/\r?\n/)
      .map((line) => line.trim())
      .filter(Boolean);
  } catch {
    return [];
  }
}

function rosShell(command) {
  return `source /opt/ros/"$ROS_DISTRO"/setup.bash && ${command}`;
}

test.describe('S11 - Theme C turtlesim deterministic evidence', () => {
  test('Fast DDS starts without invalid IPv4 locator errors', async ({ request }) => {
    const simulators = await getSimulators(request);
    const services = ['ros', ...simulators.filter((sim) => sim.state === 'running').map((sim) => sim.service)];
    for (const service of services) {
      const options = { cwd: REPO_ROOT, encoding: 'utf8' };
      const id = execFileSync('docker', ['compose', 'ps', '-q', service], options).trim();
      expect(id, `${service} container exists`).not.toBe('');
      const started = execFileSync('docker', ['inspect', '--format', '{{.State.StartedAt}}', id], options).trim();
      const logs = execFileSync('docker', ['compose', 'logs', '--no-color', '--since', started, service], options);
      expect(logs, `${service} DDS logs`).not.toMatch(/IP_LOCATOR Error.*Expected X\.X\.X\.X/);
    }
  });

  test('FR-C2/FR-C3: noVNC route is reachable and turtlesim node joins ROS graph', async ({ request }) => {
    test.setTimeout(180_000);
    await ensureTurtlesimRunning(request);
    // FR-C2: the turtlesim noVNC route must serve (200) once the container is up.
    await expect
      .poll(async () => (await request.get('/sim/turtlesim/novnc/')).status(), {
        timeout: 30_000,
      })
      .toBe(200);
    assertFrC3DeterministicSignal();
  });

  test('FR-C4: turtlesim is drivable from ROS command path', async ({ request }) => {
    test.setTimeout(180_000);
    await ensureTurtlesimRunning(request);
    assertFrC3DeterministicSignal();

    execInService('ros', `bash -lc '${rosShell("timeout 30s ros2 service call /reset std_srvs/srv/Empty \"{}\"")}'`);
    const readX = () => {
      const pose = execInService('ros', `bash -lc '${rosShell("timeout 25s ros2 topic echo --no-daemon --spin-time 5 --once /turtle1/pose")}'`);
      const match = pose.match(/^x: ([\d.]+)/m);
      expect(match).not.toBeNull();
      return Number(match[1]);
    };
    const before = readX();
    const publishOutput = execInService(
      'ros',
      `bash -lc '${rosShell("timeout 35s ros2 topic pub --times 5 -r 5 --wait-matching-subscriptions 1 --max-wait-time-secs 20 /turtle1/cmd_vel geometry_msgs/msg/Twist \"{linear: {x: 2.0, y: 0.0, z: 0.0}, angular: {x: 0.0, y: 0.0, z: 0.0}}\"")}'`
    );
    expect(publishOutput).toContain('publishing #5:');
    expect(readX()).toBeGreaterThan(before + 0.1);

    await expect
      .poll(async () => (await request.get('/sim/turtlesim/novnc/')).status(), {
        timeout: 30_000,
      })
      .toBe(200);
  });

  test('FR-E3: Gazebo clock reaches the ROS service through discovery', async ({ request }) => {
    test.setTimeout(120_000);
    const gazebo = (await getSimulators(request)).find((sim) => sim.id === 'gazebo');
    test.skip(!gazebo, 'Gazebo is not installed');
    expect(gazebo.state, 'installed Gazebo must be running to test its clock').toBe('running');

    const clock = execInService(
      'ros',
      `bash -lc '${rosShell("timeout 30s ros2 topic echo --no-daemon --spin-time 5 --once --qos-reliability best_effort /clock rosgraph_msgs/msg/Clock")}'`
    );
    expect(clock).toMatch(/clock:\s*\n\s*sec: \d+/);
  });
});
