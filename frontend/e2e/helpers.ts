/**
 * E2E harness helpers (slice 1f decision 8): ports, pidfiles, env, and the
 * spawn/wait primitives shared by globalSetup and the specs. globalSetup
 * owns the lifecycle; the specs manage processes only where the design
 * names it (the crash spec kills + restarts the backend, the model-error
 * spec kills + restarts the stub).
 *
 * Ports: the backend binds 8000 because 0d's client.ts hardcodes the DEV
 * API base to http://127.0.0.1:8000 (the archived design's 8213 proposal
 * is recorded as a deviation in the slice doc); the frontend uses vite's
 * 5173 default (the CORS default origin); the stub takes the fixed
 * uncommon port 8213 — its URL flows through 0e's settings PATCH, so no
 * client constant depends on it.
 */

import { spawn, type ChildProcess } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, rmSync } from 'node:fs';
import path from 'node:path';

export const BACKEND_PORT = 8000;
export const FRONTEND_PORT = 5173;
export const STUB_PORT = 8213;

export const REPO_ROOT = path.resolve(import.meta.dirname, '../..');
export const RUN_DIR = path.join(REPO_ROOT, 'frontend', 'e2e', 'run');
export const E2E_DB = path.join(REPO_ROOT, 'backend', 'e2e.sqlite3');

export const BACKEND_BASE = `http://127.0.0.1:${BACKEND_PORT}`;
export const FRONTEND_BASE = `http://localhost:${FRONTEND_PORT}`;
export const STUB_BASE = `http://127.0.0.1:${STUB_PORT}`;

/** Overridden VALUES of 0a's reserved env names — never new names. */
export const BACKEND_ENV: Record<string, string> = {
  DJANGO_SETTINGS_MODULE: 'config.settings.dev',
  DATABASE_PATH: 'e2e.sqlite3', // relative → resolves under backend/ (0b decision 5)
  BACKEND_PORT: String(BACKEND_PORT),
  CORS_ALLOWED_ORIGINS: FRONTEND_BASE,
  DJANGO_ALLOWED_HOSTS: 'localhost,127.0.0.1',
};

export function pidfile(name: string): string {
  return path.join(RUN_DIR, `${name}.pid`);
}

export function readPid(name: string): number | null {
  const file = pidfile(name);
  if (!existsSync(file)) return null;
  const pid = Number.parseInt(readFileSync(file, 'utf8').trim(), 10);
  return Number.isFinite(pid) ? pid : null;
}

export function killPid(name: string, signal: NodeJS.Signals = 'SIGTERM'): void {
  const pid = readPid(name);
  if (pid !== null) {
    // detached:true makes the wrapper the process-group leader, and the
    // real server (uvicorn/python/node) runs as a CHILD of the uv/pnpm
    // wrapper — signalling the wrapper pid alone leaves the server alive
    // (uv does not forward SIGKILL). Signal the whole group.
    try {
      process.kill(-pid, signal);
    } catch {
      try {
        process.kill(pid, signal);
      } catch {
        // already gone
      }
    }
  }
  rmSync(pidfile(name), { force: true });
}

/** Spawn with a pidfile wrapper (`exec` keeps one pid per service) so any
 *  process can kill it by pid — the archived design's wrapper. */
export function spawnTracked(
  name: string,
  command: string[],
  args: string[],
  env: Record<string, string>,
): ChildProcess {
  mkdirSync(RUN_DIR, { recursive: true });
  rmSync(pidfile(name), { force: true });
  const quoted = [...command, ...args].map((part) => JSON.stringify(part)).join(' ');
  const script = `echo $$ > ${JSON.stringify(pidfile(name))}; exec ${quoted}`;
  const child = spawn('sh', ['-c', script], {
    cwd: REPO_ROOT,
    env: { ...process.env, ...env },
    detached: true,
    stdio: 'ignore',
  });
  child.unref();
  return child;
}

export function spawnBackend(): ChildProcess {
  return spawnTracked(
    'backend',
    ['uv', '--directory', 'backend', 'run', 'uvicorn', 'config.asgi:application'],
    ['--host', '127.0.0.1', '--port', String(BACKEND_PORT)],
    BACKEND_ENV,
  );
}

export function spawnStub(): ChildProcess {
  return spawnTracked(
    'stub',
    ['uv', '--directory', 'backend', 'run', 'python', '../frontend/e2e/stub_model.py'],
    ['--port', String(STUB_PORT)],
    {},
  );
}

export function spawnFrontend(): ChildProcess {
  return spawnTracked(
    'frontend',
    ['pnpm', '--dir', 'frontend', 'exec', 'vite'],
    ['--port', String(FRONTEND_PORT), '--strictPort'],
    {},
  );
}

export async function waitForUrl(url: string, timeoutMs = 30_000): Promise<void> {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const response = await fetch(url);
      if (response.ok) return;
    } catch {
      // not up yet
    }
    await new Promise((resolve) => setTimeout(resolve, 200));
  }
  throw new Error(`timed out waiting for ${url}`);
}

/** Drive the stub's knobs from a spec (not process management). */
export async function stubControl(knobs: Record<string, number | boolean | string>): Promise<void> {
  const response = await fetch(`${STUB_BASE}/control`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(knobs),
  });
  if (!response.ok) throw new Error(`stub control failed: ${response.status}`);
}

/** The slow-mode knobs: a wide mid-stream window with discriminating text. */
export const SLOW_KNOBS = { tokens: 4, delta_delay: 0.4, partial_chunks: true };
export const FAST_KNOBS = { tokens: 1, delta_delay: 0, partial_chunks: false };
