#!/usr/bin/env node
/**
 * ZYRQUEN — Reproducible `npm ci` Verification Script
 * Runs `npm ci`, verifies lockfile immutability + on-disk node_modules integrity,
 * writes detailed execution logs to `tmp/build_ci.log`, and outputs JSON status to stdout.
 */

import { spawnSync } from 'node:child_process';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const ROOT_DIR = path.resolve(__dirname, '..');

function sha256File(filePath) {
  const hash = crypto.createHash('sha256');
  hash.update(fs.readFileSync(filePath));
  return hash.digest('hex');
}

function listMatches(list, value) {
  // npm os/cpu/libc semantics: entries may be negated with "!"; a package is applicable if the
  // value is not negated and (when there are positive entries) is among them.
  const neg = list.filter((x) => x.startsWith('!')).map((x) => x.slice(1));
  const pos = list.filter((x) => !x.startsWith('!'));
  if (neg.includes(value)) return false;
  return pos.length === 0 || pos.includes(value);
}

function currentLibc() {
  if (process.platform !== 'linux') return null;
  try {
    return process.report.getReport().header.glibcVersionRuntime ? 'glibc' : 'musl';
  } catch {
    return null;
  }
}

// True when a lock entry is restricted to another platform, so npm ci legitimately does not install it.
function notApplicableHere(meta) {
  if (Array.isArray(meta.os) && !listMatches(meta.os, process.platform)) return true;
  if (Array.isArray(meta.cpu) && !listMatches(meta.cpu, process.arch)) return true;
  const libc = currentLibc();
  if (Array.isArray(meta.libc) && libc && !listMatches(meta.libc, libc)) return true;
  return false;
}

function parseArgs(argv) {
  const opts = {
    skipInstall: argv.includes('--skip-install'),
    logPath: path.join(ROOT_DIR, 'tmp', 'build_ci.log'),
    outPath: null,
  };
  const logIdx = argv.indexOf('--log');
  if (logIdx !== -1 && argv[logIdx + 1]) {
    opts.logPath = path.resolve(ROOT_DIR, argv[logIdx + 1]);
  }
  const outIdx = argv.indexOf('--out');
  if (outIdx !== -1 && argv[outIdx + 1]) {
    opts.outPath = path.resolve(ROOT_DIR, argv[outIdx + 1]);
  }
  return opts;
}

function main() {
  const opts = parseArgs(process.argv.slice(2));
  const pkgJsonPath = path.join(ROOT_DIR, 'package.json');
  const lockPath = path.join(ROOT_DIR, 'package-lock.json');
  const logLines = [
    `[ZYRQUEN npm ci verification] started_at=${new Date().toISOString()}`,
    `node=${process.version} cwd=${ROOT_DIR}`,
  ];

  const writeLog = () => {
    fs.mkdirSync(path.dirname(opts.logPath), { recursive: true });
    fs.writeFileSync(opts.logPath, logLines.join('\n') + '\n', 'utf-8');
  };

  const forbiddenLockfiles = [
    'bun.lock',
    'bun.lockb',
    'yarn.lock',
    'pnpm-lock.yaml',
    'npm-shrinkwrap.json',
  ];
  const presentForbidden = forbiddenLockfiles.filter((name) =>
    fs.existsSync(path.join(ROOT_DIR, name))
  );

  if (!fs.existsSync(pkgJsonPath) || !fs.existsSync(lockPath)) {
    logLines.push('ERROR: Missing package.json or package-lock.json');
    writeLog();
    const failReport = {
      schema: 'zyrquen.npm_ci_reproducibility.v1',
      checked_at: new Date().toISOString(),
      status: 'FAILED',
      verdict: 'FAIL',
      reason: 'Missing package.json or package-lock.json',
      forbidden_lockfiles_present: presentForbidden,
      log_file: path.relative(ROOT_DIR, opts.logPath),
    };
    console.log(JSON.stringify(failReport, null, 2));
    process.exit(1);
  }

  const pkgShaBefore = sha256File(pkgJsonPath);
  const lockRawBefore = fs.readFileSync(lockPath, 'utf-8');
  const lockShaBefore = sha256File(lockPath);
  let lockSyntaxError = null;
  let lockStartsWithBrace = lockRawBefore.trimStart().startsWith('{');
  if (!lockStartsWithBrace) {
    lockSyntaxError = 'package-lock.json contains non-JSON text before opening "{" (corrupted lockfile)';
  } else {
    try {
      const parsedBefore = JSON.parse(lockRawBefore);
      if (!parsedBefore || typeof parsedBefore !== 'object' || !parsedBefore.packages) {
        lockSyntaxError = 'package-lock.json parsed but is missing required "packages" map';
      }
    } catch (err) {
      lockSyntaxError = `package-lock.json JSON parse failed: ${err instanceof Error ? err.message : String(err)}`;
    }
  }

  logLines.push(`package_json_sha256_before=${pkgShaBefore}`);
  logLines.push(`package_lock_sha256_before=${lockShaBefore}`);
  logLines.push(`package_lock_valid_json_before=${lockSyntaxError === null}`);
  logLines.push(`forbidden_lockfiles=${JSON.stringify(presentForbidden)}`);

  if (lockSyntaxError) {
    logLines.push(`ERROR: ${lockSyntaxError}`);
    logLines.push(`verdict=FAIL completed_at=${new Date().toISOString()}`);
    writeLog();
    const failReport = {
      schema: 'zyrquen.npm_ci_reproducibility.v1',
      checked_at: new Date().toISOString(),
      status: 'FAILED',
      verdict: 'FAIL',
      reproducible: false,
      lockfile_corrupted: true,
      reason: lockSyntaxError,
      package_lock_size_bytes: fs.statSync(lockPath).size,
      package_lock_sha256_before: lockShaBefore,
      forbidden_lockfiles_present: presentForbidden,
      log_file: path.relative(ROOT_DIR, opts.logPath),
      log_file_size_bytes: fs.statSync(opts.logPath).size,
      log_file_sha256: sha256File(opts.logPath),
    };
    console.log(JSON.stringify(failReport, null, 2));
    process.exit(1);
  }

  let npmCiDurationMs = 0;
  let npmCiExecuted = false;
  let npmCiExitCode = null;
  let npmCiError = null;

  if (!opts.skipInstall) {
    const started = Date.now();
    const res = spawnSync('npm', ['ci', '--no-audit', '--no-fund'], {
      cwd: ROOT_DIR,
      encoding: 'utf-8',
      stdio: ['ignore', 'pipe', 'pipe'],
    });
    npmCiDurationMs = Date.now() - started;
    npmCiExitCode = res.status;
    npmCiExecuted = res.status === 0 && !res.error;
    if (res.error) {
      npmCiError = res.error.message;
    } else if (res.status !== 0) {
      npmCiError = (res.stderr || res.stdout || `npm ci exited with status ${res.status}`).trim();
    }
    logLines.push(`--- npm ci --no-audit --no-fund (exit=${res.status}, duration_ms=${npmCiDurationMs}) ---`);
    if (res.stdout) logLines.push(res.stdout.trim());
    if (res.stderr) logLines.push('[stderr]\n' + res.stderr.trim());
  } else {
    logLines.push('--- npm ci skipped (--skip-install) ---');
  }

  const pkgShaAfter = sha256File(pkgJsonPath);
  const lockShaAfter = sha256File(lockPath);
  const lockfileImmutable = lockShaBefore === lockShaAfter && pkgShaBefore === pkgShaAfter;
  logLines.push(`package_lock_sha256_after=${lockShaAfter} immutable=${lockfileImmutable}`);

  const lockJson = JSON.parse(fs.readFileSync(lockPath, 'utf-8'));
  const nmLockPath = path.join(ROOT_DIR, 'node_modules', '.package-lock.json');
  const nmLockExists = fs.existsSync(nmLockPath);
  const nmLockJson = nmLockExists ? JSON.parse(fs.readFileSync(nmLockPath, 'utf-8')) : null;

  const expectedPackages = lockJson.packages || {};
  const installedPackages = (nmLockJson && nmLockJson.packages) || {};

  const mismatches = [];
  const missingOnDisk = [];
  let verifiedCount = 0;

  for (const [pkgKey, meta] of Object.entries(expectedPackages)) {
    if (!pkgKey || pkgKey === '') continue;
    if (meta.link) continue;

    const instMeta = installedPackages[pkgKey];
    if (!instMeta) {
      if (notApplicableHere(meta)) continue;
      mismatches.push({ package: pkgKey, reason: 'missing_in_node_modules_lock' });
      continue;
    }
    if (meta.version !== instMeta.version) {
      mismatches.push({
        package: pkgKey,
        reason: 'version_mismatch',
        expected: meta.version,
        actual: instMeta.version,
      });
      continue;
    }
    if (meta.integrity && instMeta.integrity && meta.integrity !== instMeta.integrity) {
      mismatches.push({
        package: pkgKey,
        reason: 'integrity_mismatch',
        expected: meta.integrity,
        actual: instMeta.integrity,
      });
      continue;
    }
    if (meta.resolved && instMeta.resolved && meta.resolved !== instMeta.resolved) {
      mismatches.push({
        package: pkgKey,
        reason: 'resolved_url_mismatch',
        expected: meta.resolved,
        actual: instMeta.resolved,
      });
      continue;
    }

    const diskPkgJson = path.join(ROOT_DIR, pkgKey, 'package.json');
    if (!fs.existsSync(diskPkgJson)) {
      if (notApplicableHere(meta)) continue;
      missingOnDisk.push(pkgKey);
      continue;
    }
    const diskPkg = JSON.parse(fs.readFileSync(diskPkgJson, 'utf-8'));
    if (diskPkg.version !== meta.version) {
      mismatches.push({
        package: pkgKey,
        reason: 'disk_package_json_version_mismatch',
        expected: meta.version,
        actual: diskPkg.version,
      });
      continue;
    }
    verifiedCount += 1;
  }

  const lsRes = spawnSync('npm', ['ls', '--depth=0', '--json'], {
    cwd: ROOT_DIR,
    encoding: 'utf-8',
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  let npmLsOk = false;
  let npmLsProblems = [];
  try {
    const lsParsed = JSON.parse(lsRes.stdout || '{}');
    npmLsProblems = Array.isArray(lsParsed.problems) ? lsParsed.problems : [];
    npmLsOk = lsRes.status === 0 && npmLsProblems.length === 0;
  } catch {
    npmLsProblems = [lsRes.stderr ? lsRes.stderr.trim() : `npm ls exit=${lsRes.status}`];
    npmLsOk = false;
  }

  logLines.push(`--- verification summary ---`);
  logLines.push(`packages_verified=${verifiedCount} mismatches=${mismatches.length} missing_on_disk=${missingOnDisk.length}`);
  logLines.push(`npm_ls_ok=${npmLsOk} problems=${JSON.stringify(npmLsProblems)}`);
  if (mismatches.length > 0) logLines.push(`mismatches_detail=${JSON.stringify(mismatches.slice(0, 20))}`);
  if (missingOnDisk.length > 0) logLines.push(`missing_on_disk_detail=${JSON.stringify(missingOnDisk.slice(0, 20))}`);

  const passed =
    presentForbidden.length === 0 &&
    (opts.skipInstall || (npmCiExecuted && !npmCiError)) &&
    lockfileImmutable &&
    nmLockExists &&
    mismatches.length === 0 &&
    missingOnDisk.length === 0 &&
    npmLsOk;

  logLines.push(`verdict=${passed ? 'PASS' : 'FAIL'} completed_at=${new Date().toISOString()}`);
  writeLog();

  const report = {
    schema: 'zyrquen.npm_ci_reproducibility.v1',
    checked_at: new Date().toISOString(),
    status: passed ? 'SUCCESS' : 'FAILED',
    verdict: passed ? 'PASS' : 'FAIL',
    reproducible: passed,
    node_version: process.version,
    lockfile_version: lockJson.lockfileVersion ?? null,
    npm_ci_executed: npmCiExecuted,
    npm_ci_exit_code: npmCiExitCode,
    npm_ci_duration_ms: npmCiDurationMs,
    npm_ci_error: npmCiError,
    package_json_size_bytes: fs.statSync(pkgJsonPath).size,
    package_lock_size_bytes: fs.statSync(lockPath).size,
    package_json_sha256: pkgShaAfter,
    package_lock_sha256_before: lockShaBefore,
    package_lock_sha256_after: lockShaAfter,
    lockfile_immutable: lockfileImmutable,
    forbidden_lockfiles_present: presentForbidden,
    node_modules_lock_present: nmLockExists,
    packages_verified_count: verifiedCount,
    mismatch_count: mismatches.length,
    missing_on_disk_count: missingOnDisk.length,
    mismatches: mismatches.slice(0, 20),
    missing_on_disk: missingOnDisk.slice(0, 20),
    npm_ls_ok: npmLsOk,
    npm_ls_problems: npmLsProblems.slice(0, 20),
    log_file: path.relative(ROOT_DIR, opts.logPath),
    log_file_size_bytes: fs.statSync(opts.logPath).size,
    log_file_sha256: sha256File(opts.logPath),
  };

  if (opts.outPath) {
    fs.mkdirSync(path.dirname(opts.outPath), { recursive: true });
    fs.writeFileSync(opts.outPath, JSON.stringify(report, null, 2) + '\n', 'utf-8');
  }

  console.log(JSON.stringify(report, null, 2));
  process.exit(passed ? 0 : 1);
}

main();
