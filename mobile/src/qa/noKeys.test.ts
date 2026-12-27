/**
 * @jest-environment node
 *
 * The no-keys check (scripts/no-keys.js, ADR-0052 §1): it finds a key pattern, passes a clean
 * folder, and fails when it scans no file (no argument, a missing path, an empty folder).
 * The key-like strings are built at run time so this file never holds one.
 */
import { spawnSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';

const SCRIPT = resolve(__dirname, '../../scripts/no-keys.js');
const check = (...args: string[]) =>
  spawnSync(process.execPath, [SCRIPT, ...args], { encoding: 'utf8' });

describe('no-keys.js', () => {
  let dir: string;
  beforeEach(() => {
    dir = mkdtempSync(join(tmpdir(), 'no-keys-'));
  });
  afterEach(() => rmSync(dir, { recursive: true, force: true }));

  it('passes a folder with files and no key, and says how many it scanned', () => {
    writeFileSync(join(dir, 'a.js'), 'const x = 1;');
    mkdirSync(join(dir, 'sub'));
    writeFileSync(join(dir, 'sub', 'b.txt'), 'nothing here');
    const r = check(dir);
    expect(r.status).toBe(0);
    expect(r.stderr).toContain('no API key in 2 files');
  });

  it.each([['aao'], ['aaop']])('fails on a %s_ key pattern', (prefix) => {
    writeFileSync(join(dir, 'bundle.hbc'), `x${prefix}_${'Z'.repeat(8)}x`);
    const r = check(dir);
    expect(r.status).toBe(1);
    expect(r.stderr).toContain('bundle.hbc');
  });

  it('fails with no argument', () => {
    const r = check();
    expect(r.status).toBe(2);
    expect(r.stderr).toContain('usage');
  });

  it('fails on an empty folder (0 files scanned)', () => {
    const r = check(dir);
    expect(r.status).toBe(2);
    expect(r.stderr).toContain('no file scanned');
  });

  it('fails on an empty folder even next to a folder with files', () => {
    mkdirSync(join(dir, 'full'));
    writeFileSync(join(dir, 'full', 'a.js'), 'const x = 1;');
    mkdirSync(join(dir, 'empty'));
    const r = check(join(dir, 'full'), join(dir, 'empty'));
    expect(r.status).toBe(2);
    expect(r.stderr).toContain('no file scanned');
  });

  it('fails on a missing path', () => {
    const r = check(join(dir, 'missing'));
    expect(r.status).toBe(2);
    expect(r.stderr).toContain('no such file or folder');
  });
});
