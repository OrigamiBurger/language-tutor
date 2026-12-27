/**
 * E2E harness lifecycle (slice 1f decision 8): globalSetup owns everything
 * — fresh E2E DB, stub model server, 0e-settings configuration pointing the
 * app at the stub, backend/frontend spawns with overridden VALUES of 0a's
 * reserved env names, pidfiles for killing; teardown kills all three. The
 * specs use Chromium and never manage the lifecycle processes themselves
 * (except the two restart legs the design names: crash-resume's backend,
 * model-error's stub).
 */

import { spawnSync } from 'node:child_process';
import { createConnection, createServer } from 'node:net';
import { existsSync, rmSync } from 'node:fs';

import {
  BACKEND_BASE,
  BACKEND_ENV,
  BACKEND_PORT,
  E2E_DB,
  FRONTEND_BASE,
  FRONTEND_PORT,
  REPO_ROOT,
  STUB_BASE,
  STUB_PORT,
  killPid,
  spawnBackend,
  spawnFrontend,
  spawnStub,
  waitForUrl,
} from './helpers';

/** Fail loudly on a port collision (the failure table's row). */
function assertPortFree(port: number): Promise<void> {
  return new Promise((resolve, reject) => {
    const server = createServer();
    server.once('error', (err: NodeJS.ErrnoException) => {
      if (err.code === 'EADDRINUSE') {
        reject(new Error(`port ${port} is already in use — free it before \`make e2e\``));
      } else {
        reject(err);
      }
    });
    server.listen(port, '127.0.0.1', () => server.close(() => resolve()));
  });
}

export default async function globalSetup(): Promise<() => void> {
  // (0) Port preflight — loud, before anything spawns.
  await assertPortFree(BACKEND_PORT);
  await assertPortFree(FRONTEND_PORT);
  await assertPortFree(STUB_PORT);

  // (a) Fresh E2E database (deterministic state; WAL sidecars included).
  for (const suffix of ['', '-wal', '-shm']) {
    rmSync(E2E_DB + suffix, { force: true });
  }
  const migrate = spawnSync(
    'uv',
    ['--directory', 'backend', 'run', 'python', 'manage.py', 'migrate', '--noinput'],
    { cwd: REPO_ROOT, env: { ...process.env, ...BACKEND_ENV }, encoding: 'utf8' },
  );
  if (migrate.status !== 0) {
    throw new Error(`migrate failed: ${migrate.stderr || migrate.stdout}`);
  }
  if (!existsSync(E2E_DB)) {
    throw new Error(`the E2E DB override did not take effect: ${E2E_DB} missing`);
  }

  // (b) Stub model server.
  spawnStub();
  await waitForUrl(`${STUB_BASE}/v1/models`);

  // (c)+(d) Backend, then point the app at the stub through 0e's write
  // contract — and assert the override took effect (the failure table's
  // .env-precedence row: loud at startup, never silent).
  spawnBackend();
  await waitForUrl(`${BACKEND_BASE}/api/health`);
  const patch = await fetch(`${BACKEND_BASE}/api/settings/model`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      base_url: STUB_BASE,
      api_key: null,
      model: 'stub-model',
      temperature: 'balanced',
    }),
  });
  if (!patch.ok) throw new Error(`settings PATCH failed: ${patch.status}`);
  const group = (await (await fetch(`${BACKEND_BASE}/api/settings/model`)).json()) as {
    base_url: string | null;
  };
  if (group.base_url !== `${STUB_BASE}/v1`) {
    throw new Error(`model settings override did not take effect: ${JSON.stringify(group)}`);
  }

  // (e) Frontend (vite dev on the CORS-default origin).
  spawnFrontend();
  await waitForUrl(FRONTEND_BASE);

  // Teardown kills all three — unconditional, even if a spec failed — and
  // waits for the ports to release so the next run's preflight is clean.
  return async () => {
    killPid('frontend');
    killPid('backend');
    killPid('stub');
    const deadline = Date.now() + 5_000;
    while (Date.now() < deadline) {
      const busy = await Promise.all(
        [BACKEND_PORT, FRONTEND_PORT, STUB_PORT].map(
          (port) =>
            new Promise<boolean>((resolve) => {
              const socket = createConnection({ port, host: '127.0.0.1' });
              const done = (free: boolean) => {
                socket.destroy();
                resolve(!free);
              };
              socket.once('connect', () => done(true));
              socket.once('error', () => done(false));
            }),
        ),
      );
      if (busy.every((free) => free)) return;
      await new Promise((resolve) => setTimeout(resolve, 100));
    }
  };
}
