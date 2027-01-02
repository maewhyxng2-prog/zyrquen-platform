import assert from 'node:assert/strict';
import test from 'node:test';
import {
  buildSanitizedChildEnv,
  closeLiveTerminalSession,
  createLiveTerminalSession,
  executeInLiveTerminal,
  probeLiveTerminalCapabilities,
  redactSecretsForAudit,
  resizeLiveTerminalSession,
} from './liveTerminal.ts';

test('probeLiveTerminalCapabilities detects real shell, PTY, and workspace root', () => {
  const caps = probeLiveTerminalCapabilities(process.env, true);
  assert.equal(caps.bashAvailable, true);
  assert.equal(caps.available, true);
  assert.ok(caps.backend === 'pty' || caps.backend === 'spawn');
  assert.ok(caps.workspaceRoot.length > 0);
});

test('buildSanitizedChildEnv strips all secrets using strict allowlist', () => {
  const env = buildSanitizedChildEnv('/app/applet', '/app/applet', 100, 30, {
    PATH: '/usr/bin:/bin',
    DATABASE_URL: 'postgresql://user:secret@host/db',
    SQL_PASSWORD: 'super-secret-password',
    GEMINI_API_KEY: 'AIzaSecretKeyValue123456',
    ZYRQUEN_AUTH_CLIENT_SECRET: 'top-secret',
    AUTH_TOKEN: 'jwt-secret',
  });
  assert.equal(env.PATH, '/usr/bin:/bin');
  assert.equal(env.COLUMNS, '100');
  assert.equal(env.LINES, '30');
  assert.equal(env.DATABASE_URL, undefined);
  assert.equal(env.SQL_PASSWORD, undefined);
  assert.equal(env.GEMINI_API_KEY, undefined);
  assert.equal(env.ZYRQUEN_AUTH_CLIENT_SECRET, undefined);
  assert.equal(env.AUTH_TOKEN, undefined);
});

test('redactSecretsForAudit scrubs DSNs, bearer tokens, and secret assignments', () => {
  const raw = 'DATABASE_URL=postgresql://u:p@h/db API_KEY=mysecret curl -H "Authorization: Bearer abc.def.ghi"';
  const redacted = redactSecretsForAudit(raw);
  assert.ok(!redacted.includes('u:p@h'));
  assert.ok(!redacted.includes('mysecret'));
  assert.ok(!redacted.includes('abc.def.ghi'));
});

test('live terminal executes real pwd, ls, cd, echo, secret-isolation, error exit code, resize, and Ctrl+C SIGINT', async () => {
  const session = createLiveTerminalSession('test-admin-subject');
  try {
    // 1. pwd
    let out1 = '';
    const r1 = await executeInLiveTerminal(session, { command: 'pwd' }, (ev) => {
      if (ev.type === 'stdout') out1 += ev.data;
    }).promise;
    assert.equal(r1.exitCode, 0);
    assert.equal(out1.trim(), session.workspaceRoot);

    // 2. ls
    let out2 = '';
    const r2 = await executeInLiveTerminal(session, { command: 'ls' }, (ev) => {
      if (ev.type === 'stdout') out2 += ev.data;
    }).promise;
    assert.equal(r2.exitCode, 0);
    assert.ok(out2.includes('package.json'));

    // 3. echo + verify secrets are NOT present in child env
    let out3 = '';
    const r3 = await executeInLiveTerminal(
      session,
      { command: 'echo "HELLO_REAL_TERM:$DATABASE_URL:$SQL_PASSWORD:$GEMINI_API_KEY"' },
      (ev) => {
        if (ev.type === 'stdout') out3 += ev.data;
      },
    ).promise;
    assert.equal(r3.exitCode, 0);
    assert.equal(out3.trim(), 'HELLO_REAL_TERM:::');

    // 4. persistent cd within workspace + reset
    let out4 = '';
    const r4 = await executeInLiveTerminal(session, { command: 'cd src && pwd' }, (ev) => {
      if (ev.type === 'stdout') out4 += ev.data;
    }).promise;
    assert.equal(r4.exitCode, 0);
    assert.ok(out4.trim().endsWith('/src'));
    assert.ok(session.cwd.endsWith('/src'));

    // Verify cwd persists on next command
    let out4b = '';
    await executeInLiveTerminal(session, { command: 'pwd' }, (ev) => {
      if (ev.type === 'stdout') out4b += ev.data;
    }).promise;
    assert.ok(out4b.trim().endsWith('/src'));

    // cd back to root
    await executeInLiveTerminal(session, { command: 'cd ..' }, () => {}).promise;
    assert.equal(session.cwd, session.workspaceRoot);

    // 5. cd outside workspace is clamped
    let errClamp = '';
    await executeInLiveTerminal(session, { command: 'cd /etc' }, (ev) => {
      if (ev.type === 'stderr') errClamp += ev.data;
    }).promise;
    assert.equal(session.cwd, session.workspaceRoot);
    assert.ok(errClamp.includes('workspace'));

    // 6. error command returns non-zero exit code and stderr
    let errOut = '';
    const rErr = await executeInLiveTerminal(
      session,
      { command: 'ls /nonexistent-zyrquen-path-check' },
      (ev) => {
        if (ev.type === 'stderr') errOut += ev.data;
        if (ev.type === 'stdout') errOut += ev.data;
      },
    ).promise;
    assert.notEqual(rErr.exitCode, 0);
    assert.ok(errOut.length > 0);

    // 7. resize updates session cols/rows
    const resized = resizeLiveTerminalSession(session, 132, 42);
    assert.equal(resized.cols, 132);
    assert.equal(resized.rows, 42);

    // 8. Ctrl+C (SIGINT) stops hanging command
    const hang = executeInLiveTerminal(session, { command: 'sleep 30', timeoutMs: 15000 }, () => {});
    await new Promise((r) => setTimeout(r, 400));
    const sigSent = session.activeExecution?.sendSignal('SIGINT');
    assert.equal(sigSent, true);
    const hangResult = await hang.promise;
    assert.equal(hangResult.cancelled, true);
    assert.notEqual(hangResult.exitCode, 0);
    assert.ok(hangResult.durationMs < 10_000);
  } finally {
    closeLiveTerminalSession(session.id, 'test-admin-subject');
  }
});
