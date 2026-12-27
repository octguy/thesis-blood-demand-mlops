import { spawn, type ChildProcess } from 'node:child_process';
import { once } from 'node:events';
import { join, resolve } from 'node:path';
import { expect, test } from '@playwright/test';

const root = resolve(__dirname, '../..');

/** The forecast page for the tests of one describe block; the arguments are those of tour_server.py. */
export function serve(...args: string[]) {
  const at = { page: '', api: '' };
  let server: ChildProcess;
  test.beforeAll(async () => {
    server = spawn(process.env.PYTHON || 'python', [join(__dirname, 'tour_server.py'), ...args],
      { cwd: root, env: { ...process.env, PYTHONPATH: join(root, 'src') }, stdio: ['pipe', 'pipe', 'inherit'] });
    const [line] = await once(server.stdout!, 'data');
    const ports = JSON.parse(String(line));
    at.page = `http://127.0.0.1:${ports.page}`;
    at.api = `http://127.0.0.1:${ports.api}`;
    await expect.poll(() => fetch(at.page + '/_stcore/health').then(r => r.ok, () => false), { timeout: 30_000 }).toBe(true);
  });
  test.afterAll(async () => {
    server.stdin!.end();
    await once(server, 'exit');
  });
  return at;
}
