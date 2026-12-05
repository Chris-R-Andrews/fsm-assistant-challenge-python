#!/usr/bin/env node
// Run a command with a hard wall-clock cap: `node ~/.claude/scripts/capped.mjs <seconds> -- <command> [args…]`.
//
// macOS has no `timeout`, and a run that never ends (a hung test worker, a poll for output that
// never comes) stalls whoever is waiting on it. Past the cap this kills the command's whole
// process group — children too, which otherwise keep the pipe open — reports it on stderr and
// exits 124 (GNU timeout's code). Otherwise the command's own exit code passes through.
import { spawn } from 'child_process';

const argv = process.argv.slice(2);
const dash = argv.indexOf('--');
const seconds = Number(argv[0]);
const command = dash >= 0 ? argv.slice(dash + 1) : [];
if (dash !== 1 || !Number.isFinite(seconds) || seconds <= 0 || command.length === 0) {
  console.error('usage: node ~/.claude/scripts/capped.mjs <seconds> -- <command> [args…]');
  process.exit(2);
}

const child = spawn(command[0], command.slice(1), { stdio: 'inherit', detached: true, shell: process.platform === 'win32' });
let capped = false;
const killGroup = (signal) => {
  try {
    process.kill(-child.pid, signal);
  } catch {
    try {
      child.kill(signal);
    } catch {
      /* already gone */
    }
  }
};
const timer = setTimeout(() => {
  capped = true;
  console.error(`capped.mjs: stopped after ${seconds}s — ${command.join(' ')}`);
  killGroup('SIGTERM');
  setTimeout(() => killGroup('SIGKILL'), 3000).unref();
}, seconds * 1000);
for (const sig of ['SIGINT', 'SIGTERM']) process.on(sig, () => (killGroup(sig), process.exit(130)));
child.on('error', (err) => {
  clearTimeout(timer);
  console.error(`capped.mjs: could not start ${command[0]}: ${err.message}`);
  process.exit(127);
});
child.on('exit', (code, signal) => {
  clearTimeout(timer);
  if (capped) {
    killGroup('SIGKILL');
    process.exit(124);
  }
  process.exit(code ?? (signal ? 128 : 1));
});
