import { open } from 'node:fs/promises';
import { join } from 'node:path';

const SERVICES = new Set([
  'discovery-server', 'ros', 'gazebo', 'turtlesim', 'editor',
  'frontend', 'control', 'proxy', 'gzweb-client',
]);
const GAZEBO_FAMILIES = { 6: 'Fortress', 7: 'Garden', 8: 'Harmonic', 9: 'Ionic', 10: 'Jetty' };

function serviceName(container) {
  return container.Labels?.['com.docker.compose.service'];
}

async function readReport(directory, name, containers) {
  const running = containers.filter((container) => serviceName(container) === name && container.State === 'running');
  if (running.length !== 1) return { status: running.length ? 'ambiguous' : 'unavailable' };

  let file;
  try {
    file = await open(join(directory, `${name}.info`), 'r');
    const buffer = Buffer.alloc(4097);
    const { bytesRead } = await file.read(buffer, 0, buffer.length, 0);
    if (bytesRead > 4096) return { status: 'unavailable' };
    const lines = buffer.subarray(0, bytesRead).toString('utf8').split('\n');
    if (lines.length !== 4 || lines[3] !== '') return { status: 'unavailable' };
    const [hostname, distro, version] = lines;
    if (!/^[a-f0-9]{12,64}$/.test(hostname) ||
        typeof running[0].Id !== 'string' || !running[0].Id.startsWith(hostname) ||
        !/^[a-z][a-z0-9_]*$/.test(distro)) return { status: 'unavailable' };
    return { status: 'available', distro, version };
  } catch (error) {
    if (error.code !== 'ENOENT') console.error(`Unable to read ${name} version report:`, error.message);
    return { status: 'unavailable' };
  } finally {
    if (file) await file.close();
  }
}

export async function collectVersions(containers, directory) {
  const services = containers
    .filter((container) => SERVICES.has(serviceName(container)))
    .map((container) => ({
      name: serviceName(container),
      state: container.State || 'unknown',
      image: container.Image || null,
      imageId: container.ImageID || null,
      version: container.Labels?.['org.opencontainers.image.version'] || null,
    }))
    .sort((a, b) => a.name.localeCompare(b.name));

  const [rosReport, gazeboReport] = await Promise.all([
    readReport(directory, 'ros', containers),
    readReport(directory, 'gazebo', containers),
  ]);
  const packageVersion = /^[a-zA-Z0-9.+:~_-]+$/.test(rosReport.version || '') ? rosReport.version : null;
  const ros = {
    status: rosReport.status === 'available' && !packageVersion ? 'unavailable' : rosReport.status,
    distro: rosReport.distro || null,
    packageVersion,
  };
  const simVersion = /^\d+\.\d+\.\d+(?:[-+~.][a-zA-Z0-9.-]+)?$/.test(gazeboReport.version || '')
    ? gazeboReport.version : null;
  const gazebo = {
    status: gazeboReport.status === 'available' && !simVersion ? 'unavailable' : gazeboReport.status,
    rosDistro: gazeboReport.distro || null,
    simVersion,
    releaseFamily: simVersion ? GAZEBO_FAMILIES[Number(simVersion.split('.')[0])] || null : null,
  };
  return { services, ros, gazebo };
}
