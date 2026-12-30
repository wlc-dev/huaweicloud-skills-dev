#!/usr/bin/env node
import fs from 'node:fs';
import path from 'node:path';

const root = process.cwd();
const srcRoot = path.join(root, 'skills');
const distRoot = path.join(root, 'dist');
const outRoot = path.join(distRoot, 'skills');

if (!fs.existsSync(srcRoot)) {
  console.error('build-dist: missing skills/ directory');
  process.exit(1);
}

fs.rmSync(distRoot, { recursive: true, force: true });
fs.mkdirSync(outRoot, { recursive: true });

const skillDirs = [];
(function walk(dir) {
  for (const ent of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, ent.name);
    if (ent.isDirectory()) walk(p);
    else if (ent.isFile() && ent.name === 'SKILL.md') skillDirs.push(path.dirname(p));
  }
})(srcRoot);

const seen = new Set();
for (const dir of skillDirs) {
  const name = path.basename(dir);
  if (seen.has(name)) {
    console.error(`build-dist: duplicate skill name "${name}" (${path.relative(root, dir)})`);
    process.exit(1);
  }
  seen.add(name);
  fs.cpSync(dir, path.join(outRoot, name), { recursive: true });
}

console.error(`build-dist: flattened ${skillDirs.length} skill(s) into dist/skills/`);
for (const name of [...seen].sort()) console.error(`  - ${name}`);