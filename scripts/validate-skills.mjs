#!/usr/bin/env node
import fs from 'node:fs';
import path from 'node:path';

const root = process.cwd();
const skillsDir = path.join(root, 'skills');
const errors = [];
const skills = [];

const NAME_RE = /^[a-z0-9][a-z0-9._-]*$/;
const FORBIDDEN_NAMES = ['.env', '.pem', '.key', 'terraform.tfvars', '.pyc', '.DS_Store', '.log'];

function walk(dir) {
  for (const ent of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, ent.name);
    if (ent.isDirectory()) {
      if (ent.name === '__pycache__' || ent.name === '.terraform') {
        errors.push(`forbidden dir: ${path.relative(root, p)}`);
      } else {
        walk(p);
      }
    } else if (ent.isFile()) {
      if (ent.name === 'SKILL.md') skills.push(path.dirname(p));
      for (const f of FORBIDDEN_NAMES) {
        if (ent.name === f || ent.name.endsWith(f)) {
          errors.push(`forbidden file: ${path.relative(root, p)}`);
        }
      }
    }
  }
}

if (!fs.existsSync(skillsDir)) {
  console.error('validation failed: missing skills/ directory');
  process.exit(1);
}
walk(skillsDir);

const seen = new Set();
for (const dir of skills) {
  const rel = path.relative(root, dir).split(path.sep).join('/');
  const dirName = path.basename(dir);
  const md = fs.readFileSync(path.join(dir, 'SKILL.md'), 'utf8');
  const fm = md.match(/^---\r?\n([\s\S]*?)\r?\n---/);
  if (!fm) {
    errors.push(`${rel}: missing YAML frontmatter`);
    continue;
  }
  const body = fm[1];
  const nameMatch = body.match(/^name:[ \t]*(.+)$/m);
  const name = nameMatch ? nameMatch[1].trim().replace(/^["']|["']$/g, '') : '';
  if (!name) {
    errors.push(`${rel}: missing frontmatter "name"`);
  } else if (name !== dirName) {
    errors.push(`${rel}: name "${name}" does not match directory "${dirName}"`);
  }
  if (name && !NAME_RE.test(name)) errors.push(`${rel}: invalid skill name "${name}"`);
  if (name && seen.has(name)) errors.push(`${rel}: duplicate skill name "${name}"`);
  if (name) seen.add(name);
  if (!/^description:[ \t]*\S/m.test(body)) {
    errors.push(`${rel}: missing frontmatter "description"`);
  }
}

if (errors.length > 0) {
  console.error(`validation failed (${errors.length} error(s)):`);
  for (const e of errors) console.error(`  - ${e}`);
  process.exit(1);
}

console.log(`validation ok: ${skills.length} skill(s)`);
for (const dir of skills) {
  console.log(`  - ${path.relative(root, dir).split(path.sep).join('/')}`);
}