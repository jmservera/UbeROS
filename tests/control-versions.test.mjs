import { test, after } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createServer } from 'node:http';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { collectVersions } from '../services/control/versions.js';

const directory = await mkdtemp(join(tmpdir(), 'uberos-versions-test-'));
after(() => rm(directory, { recursive: true, force: true }));

const container = (name, id, state = 'running') => ({
  Id: id,
  State: state,
  Image: `example/${name}:test`,
  ImageID: 'sha256:0123456789abcdef',
  Labels: { 'com.docker.compose.service': name, 'org.opencontainers.image.version': '1.2.3' },
});
const rosId = 'a'.repeat(64);
const gazeboId = 'b'.repeat(64);

test('reports actual service versions for current containers', async () => {
  await writeFile(join(directory, 'ros.info'), `${rosId.slice(0, 12)}\njazzy\n0.11.0-1noble\n`);
  await writeFile(join(directory, 'gazebo.info'), `${gazeboId.slice(0, 12)}\njazzy\n8.15.0\n`);
  const result = await collectVersions([container('ros', rosId), container('gazebo', gazeboId)], directory);
  assert.deepEqual(result.ros, { status: 'available', distro: 'jazzy', packageVersion: '0.11.0-1noble' });
  assert.deepEqual(result.gazebo, { status: 'available', rosDistro: 'jazzy', simVersion: '8.15.0', releaseFamily: 'Harmonic' });
  assert.equal(result.services[0].image, 'example/gazebo:test');
  assert.equal(result.services[0].version, '1.2.3');
});

test('does not use a report from a replaced, stopped or ambiguous container', async () => {
  await writeFile(join(directory, 'ros.info'), `${rosId.slice(0, 12)}\njazzy\n0.11.0\n`);
  const replaced = await collectVersions([container('ros', 'c'.repeat(64))], directory);
  const stopped = await collectVersions([container('ros', rosId, 'exited')], directory);
  const ambiguous = await collectVersions([container('ros', rosId), container('ros', 'c'.repeat(64))], directory);
  assert.equal(replaced.ros.status, 'unavailable');
  assert.equal(replaced.ros.distro, null);
  assert.equal(stopped.ros.status, 'unavailable');
  assert.equal(ambiguous.ros.status, 'ambiguous');
});

test('rejects malformed or missing reports and does not invent unknown releases', async () => {
  await writeFile(join(directory, 'ros.info'), 'custom-hostname\njazzy\n0.11.0\n');
  await writeFile(join(directory, 'gazebo.info'), `${gazeboId.slice(0, 12)}\njazzy\n99.0.0\n`);
  const result = await collectVersions([container('ros', rosId), container('gazebo', gazeboId)], directory);
  assert.equal(result.ros.status, 'unavailable');
  assert.equal(result.gazebo.simVersion, '99.0.0');
  assert.equal(result.gazebo.releaseFamily, null);
  await rm(join(directory, 'gazebo.info'));
  const missing = await collectVersions([container('gazebo', gazeboId)], directory);
  assert.equal(missing.gazebo.status, 'unavailable');
});

test('marks failed or invalid version probes unavailable while retaining reported distributions', async () => {
  await writeFile(join(directory, 'ros.info'), `${rosId.slice(0, 12)}\njazzy\n\n`);
  await writeFile(join(directory, 'gazebo.info'), `${gazeboId.slice(0, 12)}\njazzy\ninvalid\n`);
  const result = await collectVersions([container('ros', rosId), container('gazebo', gazeboId)], directory);
  assert.deepEqual(result.ros, { status: 'unavailable', distro: 'jazzy', packageVersion: null });
  assert.deepEqual(result.gazebo, { status: 'unavailable', rosDistro: 'jazzy', simVersion: null, releaseFamily: null });
});

test('the versions endpoint surfaces Docker errors and scopes its query', async () => {
  const socket = join(directory, 'docker.sock');
  let filter;
  const docker = createServer((req, res) => {
    const url = new URL(req.url, 'http://docker');
    filter = JSON.parse(url.searchParams.get('filters'));
    res.writeHead(503).end('unavailable');
  });
  await new Promise((resolve) => docker.listen(socket, resolve));
  const portReservation = createServer();
  await new Promise((resolve) => portReservation.listen(0, '127.0.0.1', resolve));
  const port = portReservation.address().port;
  await new Promise((resolve, reject) => portReservation.close((error) => error ? reject(error) : resolve()));

  const child = spawn(process.execPath, ['services/control/server.js'], {
    env: { ...process.env, CONTROL_PORT: String(port), DOCKER_SOCKET: socket, UBEROS_PROJECT: 'version-test', UBEROS_AUTOSTART_DELAY_MS: '60000' },
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  try {
    await Promise.race([
      once(child.stdout, 'data', { signal: AbortSignal.timeout(10000) }),
      once(child, 'exit').then(() => { throw new Error('Control service exited before starting'); }),
    ]);
    const response = await fetch(`http://127.0.0.1:${port}/versions`);
    assert.equal(response.status, 500);
    assert.match((await response.json()).error, /docker list failed \(503\)/);
    assert.deepEqual(filter, { label: ['com.docker.compose.project=version-test'] });
  } finally {
    if (child.exitCode === null && child.signalCode === null) {
      child.kill('SIGTERM');
      await once(child, 'exit');
    }
    await new Promise((resolve, reject) => docker.close((error) => error ? reject(error) : resolve()));
  }
});
