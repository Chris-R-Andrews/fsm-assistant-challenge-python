#!/usr/bin/env node
/*
 * check-guides — flags changes that touch a directory without touching its agent-guide.md.
 * Repo-agnostic (global rule 1, ~/.claude/CLAUDE.md). Copied into each repo by /repo-docs-setup.
 *
 * Usage (from anywhere in the repo):
 *   node scripts/check-guides.mjs            staged changes (falls back to the working tree)
 *   node scripts/check-guides.mjs --range=main..HEAD
 *   node scripts/check-guides.mjs --strict   exit 1 when anything is flagged (CI)
 *
 * ADVISORY by default: plenty of changes need no doc update; this makes the omission visible.
 * Optional `.agent-guides.json` at the repo root: {"ignore": ["^docs/", "\\.generated\\."]}.
 */
import { execSync } from 'child_process';
import { existsSync, readFileSync } from 'fs';
import { join, dirname } from 'path';

const REPO = execSync('git rev-parse --show-toplevel', { encoding: 'utf-8' }).trim();
const strict = process.argv.includes('--strict');
const ranged = process.argv.find((a) => a.startsWith('--range='));

const CODE = /\.(ts|tsx|js|jsx|mjs|cjs|vue|svelte|py|rb|go|rs|java|kt|swift|cs|php|sql|sh|ps1)$/;
const IGNORE = [/(^|\/)node_modules\//, /(^|\/)(dist|build|out|target|vendor|\.venv|venv)\//, /(^|\/)__tests__\//, /^design\/canonical\//];
try {
  const cfg = JSON.parse(readFileSync(join(REPO, '.agent-guides.json'), 'utf-8'));
  for (const p of cfg.ignore ?? []) IGNORE.push(new RegExp(p));
} catch {
  /* no config */
}

const git = (cmd) => execSync(cmd, { cwd: REPO, encoding: 'utf-8' }).split('\n').filter(Boolean);
function changedFiles() {
  if (ranged) return git(`git diff --name-only ${ranged.slice('--range='.length)}`);
  const staged = git('git diff --cached --name-only');
  return staged.length ? staged : [...git('git diff --name-only'), ...git('git ls-files --others --exclude-standard')];
}

/** The nearest guide at or above a file's directory — a subdirectory may be covered by its parent's. */
function guideFor(dir) {
  for (let d = dir; d && d !== '.' && d !== '/'; d = dirname(d)) {
    if (existsSync(join(REPO, d, 'agent-guide.md'))) return join(d, 'agent-guide.md');
  }
  return existsSync(join(REPO, 'agent-guide.md')) ? 'agent-guide.md' : null;
}

const files = changedFiles();
const touched = new Set(files.filter((f) => f.endsWith('agent-guide.md')));
const flagged = new Map();
for (const f of files) {
  if (!CODE.test(f) || IGNORE.some((re) => re.test(f))) continue;
  const guide = guideFor(dirname(f));
  const key = guide ?? `(no guide) ${dirname(f)}`;
  if (!guide || !touched.has(guide)) flagged.set(key, [...(flagged.get(key) ?? []), f]);
}

if (!flagged.size) {
  console.log('check-guides — OK: every changed directory had its agent-guide.md reviewed.');
  process.exit(0);
}
console.log('check-guides — these directories changed without their guide being updated:\n');
for (const [guide, fs] of flagged) {
  console.log(`  ${guide}`);
  for (const f of fs.slice(0, 6)) console.log(`      ${f}`);
  if (fs.length > 6) console.log(`      … and ${fs.length - 6} more`);
}
console.log('\nIf the change needs no doc update, that is fine — decide deliberately rather than by omission.');
if (!files.includes('CLAUDE.md')) console.log('Also consider whether the root CLAUDE.md needs a general rule or convention added.');
process.exit(strict ? 1 : 0);
