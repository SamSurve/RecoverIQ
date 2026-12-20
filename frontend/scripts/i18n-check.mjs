import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const srcDir = path.resolve(__dirname, '../src');
const i18nDir = path.join(srcDir, 'i18n');

function flattenKeys(obj, prefix = '') {
  const keys = [];
  for (const [k, v] of Object.entries(obj)) {
    if (k === '_meta') continue;
    const full = prefix ? `${prefix}.${k}` : k;
    if (v && typeof v === 'object' && !Array.isArray(v)) {
      if (Object.prototype.hasOwnProperty.call(v, 'one') && Object.prototype.hasOwnProperty.call(v, 'other')) {
        keys.push(full);
      } else {
        keys.push(...flattenKeys(v, full));
      }
    } else {
      keys.push(full);
    }
  }
  return keys;
}

function walkFiles(dir) {
  const results = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      if (entry.name === '__tests__' || entry.name === 'test' || entry.name === 'i18n') continue;
      results.push(...walkFiles(full));
    } else if (/\.(jsx|js)$/.test(entry.name)) {
      results.push(full);
    }
  }
  return results;
}

const en = JSON.parse(fs.readFileSync(path.join(i18nDir, 'en.json'), 'utf8'));
const hi = JSON.parse(fs.readFileSync(path.join(i18nDir, 'hi.json'), 'utf8'));
const mr = JSON.parse(fs.readFileSync(path.join(i18nDir, 'mr.json'), 'utf8'));

const enKeys = new Set(flattenKeys(en));
const hiKeys = new Set(flattenKeys(hi));
const mrKeys = new Set(flattenKeys(mr));

const missingHi = [...enKeys].filter((k) => !hiKeys.has(k));
const missingMr = [...enKeys].filter((k) => !mrKeys.has(k));
const extraHi = [...hiKeys].filter((k) => !enKeys.has(k));
const extraMr = [...mrKeys].filter((k) => !enKeys.has(k));

const files = walkFiles(srcDir);
const combinedSource = files.map((f) => fs.readFileSync(f, 'utf8')).join('\n');

const dynamicPrefixes = [
  'status.',
  'errors.',
  'caseDetail.visitOutcomes.',
  'caseDetail.callOutcomes.',
  'caseDetail.eventLabels.',
  'overview.activityLabels.',
  'sentiment.level',
];

const unusedKeys = [...enKeys].filter((key) => {
  if (combinedSource.includes(key)) return false;
  if (dynamicPrefixes.some((p) => key.startsWith(p))) return false;
  return true;
});

// Heuristic JSX text-node detector (reports likely English prose left in JSX).
const HARDCODED_RE = />([A-Za-z][A-Za-z0-9 ,.'?!-]{3,})</g;
const ALLOWLIST = new Set([
  'RecoverIQ',
  'MOCK',
  'DPD',
  'GPS',
  'CSV',
  'INR',
  'EMI',
  'SMS',
  'WhatsApp',
  'Email',
  'OpenStreetMap',
]);
const hardcodedHits = [];

for (const file of files) {
  if (!file.endsWith('.jsx')) continue;
  const rel = path.relative(srcDir, file).replace(/\\/g, '/');
  const content = fs.readFileSync(file, 'utf8');
  let match;
  while ((match = HARDCODED_RE.exec(content)) !== null) {
    const text = match[1].trim();
    if (!text || ALLOWLIST.has(text) || /^[0-9\s]+$/.test(text)) continue;
    hardcodedHits.push({ file: rel, text });
  }
}

console.log('=== RecoverIQ i18n check ===');
console.log(`Total English keys: ${enKeys.size}`);
console.log(`Missing in hi.json: ${missingHi.length}`);
console.log(`Missing in mr.json: ${missingMr.length}`);
console.log(`Extra in hi.json: ${extraHi.length}`);
console.log(`Extra in mr.json: ${extraMr.length}`);
console.log(`Potentially unused keys (static scan): ${unusedKeys.length}`);
if (unusedKeys.length) console.log('  Sample unused:', unusedKeys.slice(0, 15).join(', '));
console.log(`Potential hardcoded JSX text nodes (heuristic): ${hardcodedHits.length}`);
if (hardcodedHits.length) {
  for (const hit of hardcodedHits.slice(0, 20)) {
    console.log(`  [${hit.file}] "${hit.text}"`);
  }
  if (hardcodedHits.length > 20) console.log(`  ...and ${hardcodedHits.length - 20} more.`);
}
console.log('Note: The hardcoded JSX detector uses a regex over >text< nodes (ignores attributes, template literals, and dynamic JSX expressions).');

if (missingHi.length || missingMr.length || extraHi.length || extraMr.length) {
  console.error('FAIL: Catalog key mismatch detected.');
  process.exit(1);
}
console.log('PASS: All three catalogs have exact key parity.');
