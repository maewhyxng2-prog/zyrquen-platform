import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';

function collectServerFiles(target: string, out: string[] = []): string[] {
  if (!fs.existsSync(target)) return out;
  const stat = fs.statSync(target);
  if (stat.isFile()) {
    if (target.endsWith('.ts') && !target.endsWith('.test.ts')) out.push(target);
    return out;
  }
  for (const entry of fs.readdirSync(target, { withFileTypes: true })) {
    collectServerFiles(path.join(target, entry.name), out);
  }
  return out;
}

function referencedEnvNames(): Set<string> {
  const files = [...collectServerFiles('server'), ...collectServerFiles('server.ts')];
  const names = new Set<string>();
  for (const file of files) {
    const code = fs.readFileSync(file, 'utf8');
    const dotted = /process\.env\.([A-Z][A-Z0-9_]*)/g;
    const bracketed = /process\.env\[['"]([A-Z][A-Z0-9_]*)['"]\]/g;
    let match: RegExpExecArray | null;
    while ((match = dotted.exec(code)) !== null) names.add(match[1]);
    while ((match = bracketed.exec(code)) !== null) names.add(match[1]);
  }
  return new Set(
    [...names].filter(
      (name) =>
        name.startsWith('ZYRQUEN_') ||
        name === 'DATABASE_URL' ||
        name === 'DATABASE_SSL' ||
        name === 'APP_URL',
    ),
  );
}

test('env example documents every server configuration variable without template leftovers', () => {
  const example = fs.readFileSync('.env.example', 'utf8');
  const documented = new Set<string>();
  for (const line of example.split(/\r?\n/)) {
    const match = line.match(/^([A-Z][A-Z0-9_]*)=(.*)$/);
    if (!match) continue;
    documented.add(match[1]);
    assert.equal(
      /postgres(?:ql)?:\/\/[^\s:@]+:[^\s@]+@/i.test(match[2]),
      false,
      match[1] + ' must not contain a real credential',
    );
  }
  assert.equal(documented.has('GEMINI_API_KEY'), false);
  for (const name of referencedEnvNames()) {
    assert.equal(documented.has(name), true, name + ' missing from .env.example');
  }
  for (const name of [
    'ZYRQUEN_AUTH_JWKS_URL',
    'ZYRQUEN_AUTH_ISSUER',
    'ZYRQUEN_AUTH_AUDIENCE',
    'ZYRQUEN_AUTH_CLIENT_ID',
    'ZYRQUEN_AUTH_SCOPES',
  ]) {
    assert.equal(documented.has(name), true, name + ' missing from .env.example');
  }
});
