// Fails if an orchestrator (`aao_`) or operator (`aaop_`) key appears in the given files or
// folders, including the exported bundle (Hermes bytecode keeps strings as bytes). ADR-0052 §1:
// no key ships in the app. It also fails when it scans no file (no argument, a missing path or
// an empty folder): a check that saw nothing proves nothing.
const fs = require('node:fs');
const path = require('node:path');

const PATTERN = /aaop?_[A-Za-z0-9]/;

function* files(target) {
  const stat = fs.statSync(target);
  if (stat.isFile()) {
    yield target;
    return;
  }
  for (const entry of fs.readdirSync(target)) yield* files(path.join(target, entry));
}

const targets = process.argv.slice(2);
if (targets.length === 0) {
  console.error('usage: no-keys.js <file or folder>...');
  process.exit(2);
}
const hits = [];
let scanned = 0;
for (const target of targets) {
  if (!fs.existsSync(target)) {
    console.error(`no such file or folder: ${target}`);
    process.exit(2);
  }
  for (const file of files(target)) {
    scanned += 1;
    if (PATTERN.test(fs.readFileSync(file).toString('latin1'))) hits.push(file);
  }
}
if (hits.length > 0) {
  console.error(`API key pattern found in:\n${hits.join('\n')}`);
  process.exit(1);
}
if (scanned === 0) {
  console.error(`no file scanned in: ${targets.join(' ')}`);
  process.exit(2);
}
console.warn(`no API key in ${scanned} files`);
