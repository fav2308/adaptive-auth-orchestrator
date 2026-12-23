// Fails if an orchestrator (`aao_`) or operator (`aaop_`) key appears in the given files or
// folders, including the exported bundle (Hermes bytecode keeps strings as bytes). ADR-0052 §1:
// no key ships in the app.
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

const hits = [];
let scanned = 0;
for (const target of process.argv.slice(2)) {
  for (const file of files(target)) {
    scanned += 1;
    if (PATTERN.test(fs.readFileSync(file).toString('latin1'))) hits.push(file);
  }
}
if (hits.length > 0) {
  console.error(`API key pattern found in:\n${hits.join('\n')}`);
  process.exit(1);
}
console.warn(`no API key in ${scanned} files`);
