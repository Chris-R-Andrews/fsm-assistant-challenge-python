#!/usr/bin/env node
/**
 * Make a fresh git worktree ready to work in, in seconds (global rule 5: helper agents).
 *
 *   node ~/.claude/scripts/worktree-setup.mjs        (run from anywhere inside the worktree)
 *
 * Helper agents work in their own worktrees. Reinstalling packages in each costs minutes and
 * hand-made symlinks break in odd ways. This, from any worktree:
 *   - finds every project with a package.json (repo root and up to 2 levels down, skipping
 *     node_modules) and links its node_modules to the main checkout's when the lockfile is
 *     identical (the normal case), else runs the matching install (npm ci / pnpm / yarn);
 *   - sets the git merge driver `merge=ours` that .gitattributes may use for generated files
 *     (e.g. a design canvas index you regenerate after a merge) — shared by every worktree.
 * Safe to run twice; never touches an existing, working node_modules.
 */
import { execFileSync, spawnSync } from 'node:child_process';
import { existsSync, lstatSync, readdirSync, readFileSync, realpathSync, symlinkSync, unlinkSync } from 'node:fs';
import path from 'node:path';

const git = (...args) => execFileSync('git', args, { encoding: 'utf8' }).trim();
const here = git('rev-parse', '--show-toplevel');
const main = git('worktree', 'list', '--porcelain').split('\n').find((l) => l.startsWith('worktree '))?.slice(9) ?? here;

git('config', 'merge.ours.driver', 'true');
console.log('git: merge.ours.driver set');
if (path.resolve(here) === path.resolve(main)) {
  console.log('this is the main checkout — nothing to link');
  process.exit(0);
}

const LOCKS = [
  ['package-lock.json', ['npm', ['ci', '--no-audit', '--no-fund']]],
  ['pnpm-lock.yaml', ['pnpm', ['install', '--frozen-lockfile']]],
  ['yarn.lock', ['yarn', ['install', '--frozen-lockfile']]],
];
function projects(dir, depth) {
  const out = existsSync(path.join(dir, 'package.json')) ? [dir] : [];
  if (depth === 0) return out;
  for (const e of readdirSync(dir, { withFileTypes: true })) {
    if (!e.isDirectory() || e.name === 'node_modules' || e.name.startsWith('.')) continue;
    out.push(...projects(path.join(dir, e.name), depth - 1));
  }
  return out;
}
const read = (p) => (existsSync(p) ? readFileSync(p, 'utf8') : null);

for (const dir of projects(here, 2)) {
  const rel = path.relative(here, dir) || '.';
  const target = path.join(dir, 'node_modules');
  const source = path.join(main, rel, 'node_modules');
  let state = 'missing';
  try {
    const st = lstatSync(target);
    state = st.isSymbolicLink() ? (existsSync(realpathSync(target)) ? 'linked' : 'broken') : 'installed';
  } catch {
    state = 'missing';
  }
  if (state === 'linked' || state === 'installed') {
    console.log(`${rel}: node_modules already ${state}`);
    continue;
  }
  if (state === 'broken') unlinkSync(target);
  const lock = LOCKS.find(([f]) => existsSync(path.join(dir, f)));
  const same = lock && read(path.join(dir, lock[0])) === read(path.join(main, rel, lock[0]));
  if (same && existsSync(source)) {
    symlinkSync(source, target, 'dir');
    console.log(`${rel}: linked node_modules → main checkout (same ${lock[0]})`);
  } else if (lock) {
    const [cmd, args] = lock[1];
    console.log(`${rel}: ${lock[0]} differs from main (or main has no node_modules) — ${cmd} ${args.join(' ')}`);
    const r = spawnSync(cmd, args, { cwd: dir, stdio: 'inherit' });
    if (r.status !== 0) process.exit(r.status ?? 1);
  } else {
    console.log(`${rel}: no lockfile — skipped (install it yourself if needed)`);
  }
}
console.log('ready');
