#!/usr/bin/env node
/**
 * ZYRQUEN — Production Readiness Consolidator (`tmp/readiness.json` + `readiness.json`)
 * 1. Ensures `tmp/build_ci.log` is present (runs `verify_reproducible_npm_ci.mjs` if missing or `--refresh-ci`).
 * 2. Executes Frontend/API build, lint (`tsc` + `eslint`), Python core compile, and production boot checks,
 *    writing the build probe snapshot to `tmp/readiness.json`.
 * 3. Combines and compares `tmp/build_ci.log` + `tmp/readiness.json` into root `readiness.json`,
 *    reporting Production Readiness status, file size comparison, and all pending warnings/blockers.
 */

import { execFileSync, spawn, spawnSync } from 'node:child_process';
import crypto from 'node:crypto';
import fs from 'node:fs';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const ROOT_DIR = path.resolve(__dirname, '..');

function sha256File(filePath) {
  if (!fs.existsSync(filePath) || !fs.statSync(filePath).isFile()) return null;
  const hash = crypto.createHash('sha256');
  hash.update(fs.readFileSync(filePath));
  return hash.digest('hex');
}

function getDirStats(dirPath, filterFn = null) {
  if (!fs.existsSync(dirPath)) {
    return { exists: false, file_count: 0, total_bytes: 0, files: [] };
  }
  const files = [];
  let totalBytes = 0;
  const walk = (current) => {
    for (const entry of fs.readdirSync(current, { withFileTypes: true })) {
      const full = path.join(current, entry.name);
      if (entry.isDirectory()) {
        if (entry.name === 'node_modules' || entry.name === '__pycache__') continue;
        walk(full);
      } else if (entry.isFile()) {
        if (filterFn && !filterFn(full)) continue;
        const size = fs.statSync(full).size;
        totalBytes += size;
        files.push({
          path: path.relative(ROOT_DIR, full),
          size_bytes: size,
        });
      }
    }
  };
  walk(dirPath);
  files.sort((a, b) => b.size_bytes - a.size_bytes);
  return { exists: true, file_count: files.length, total_bytes: totalBytes, files };
}

function checkFiles(baseDir, relPaths) {
  return relPaths.map((rel) => {
    const abs = path.join(baseDir, rel);
    const exists = fs.existsSync(abs);
    const isFile = exists && fs.statSync(abs).isFile();
    return {
      path: rel,
      exists,
      size_bytes: isFile ? fs.statSync(abs).size : null,
      sha256: isFile ? sha256File(abs) : null,
    };
  });
}

function parseArgs(argv) {
  const opts = {
    strict: argv.includes('--strict'),
    refreshCi: argv.includes('--refresh-ci'),
    skipBuild: argv.includes('--skip-build'),
    skipLint: argv.includes('--skip-lint'),
    skipBoot: argv.includes('--skip-boot'),
    ciLogPath: path.join(ROOT_DIR, 'tmp', 'build_ci.log'),
    tmpReadinessPath: path.join(ROOT_DIR, 'tmp', 'readiness.json'),
    outPath: path.join(ROOT_DIR, 'readiness.json'),
  };
  const outIdx = argv.indexOf('--out');
  if (outIdx !== -1 && argv[outIdx + 1]) {
    opts.outPath = path.resolve(ROOT_DIR, argv[outIdx + 1]);
  }
  return opts;
}

function runCmd(cmd, args, cwd = ROOT_DIR) {
  const started = Date.now();
  const res = spawnSync(cmd, args, {
    cwd,
    encoding: 'utf-8',
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  return {
    ok: res.status === 0 && !res.error,
    exit_code: res.status,
    duration_ms: Date.now() - started,
    stdout: String(res.stdout || '').trim(),
    stderr: String(res.stderr || '').trim(),
  };
}

function parseBuildCiLog(ciLogPath) {
  if (!fs.existsSync(ciLogPath)) {
    return { exists: false, parsed: null };
  }
  const raw = fs.readFileSync(ciLogPath, 'utf-8');
  const getMatch = (re) => {
    const m = raw.match(re);
    return m ? m[1] : null;
  };
  const exitStr = getMatch(/\(exit=(\d+),\s*duration_ms=(\d+)\)/);
  const durMatch = raw.match(/\(exit=(\d+),\s*duration_ms=(\d+)\)/);

  return {
    exists: true,
    path: path.relative(ROOT_DIR, ciLogPath),
    size_bytes: fs.statSync(ciLogPath).size,
    sha256: sha256File(ciLogPath),
    parsed: {
      started_at: getMatch(/started_at=([^\s]+)/),
      completed_at: getMatch(/completed_at=([^\s]+)/),
      node_version: getMatch(/node=([^\s]+)/),
      npm_ci_exit_code: durMatch ? Number(durMatch[1]) : (exitStr ? Number(exitStr) : null),
      npm_ci_duration_ms: durMatch ? Number(durMatch[2]) : null,
      package_json_sha256_before: getMatch(/package_json_sha256_before=([a-f0-9]+)/),
      package_lock_sha256_before: getMatch(/package_lock_sha256_before=([a-f0-9]+)/),
      package_lock_sha256_after: getMatch(/package_lock_sha256_after=([a-f0-9]+)/),
      lockfile_immutable: getMatch(/immutable=(true|false)/) === 'true',
      forbidden_lockfiles: JSON.parse(getMatch(/forbidden_lockfiles=(\[.*?\])/) || '[]'),
      packages_verified: Number(getMatch(/packages_verified=(\d+)/) || 0),
      mismatches: Number(getMatch(/mismatches=(\d+)/) || 0),
      missing_on_disk: Number(getMatch(/missing_on_disk=(\d+)/) || 0),
      npm_ls_ok: getMatch(/npm_ls_ok=(true|false)/) === 'true',
      verdict: getMatch(/verdict=(PASS|FAIL)/) || 'FAIL',
    },
  };
}

function getFreePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.listen(0, '127.0.0.1', () => {
      const addr = srv.address();
      if (!addr || typeof addr === 'string') {
        srv.close(() => reject(new Error('Unable to allocate ephemeral port')));
        return;
      }
      const port = addr.port;
      srv.close(() => resolve(port));
    });
    srv.on('error', reject);
  });
}

async function probeServerBoot({ envOverrides = {}, expectFailClosed = false }) {
  const port = await getFreePort();
  const tmpDataDir = fs.mkdtempSync(path.join(os.tmpdir(), 'zyrquen-prod-probe-'));
  let child = null;
  let logs = '';

  try {
    child = spawn(process.execPath, ['server.ts', '--port', String(port)], {
      cwd: ROOT_DIR,
      env: {
        ...process.env,
        NODE_ENV: 'production',
        ZYRQUEN_DATA_DIR: tmpDataDir,
        ...envOverrides,
      },
      stdio: ['ignore', 'pipe', 'pipe'],
    });

    child.stdout.on('data', (chunk) => {
      logs = (logs + chunk.toString('utf-8')).slice(-4000);
    });
    child.stderr.on('data', (chunk) => {
      logs = (logs + chunk.toString('utf-8')).slice(-4000);
    });

    for (let attempt = 0; attempt < 40; attempt++) {
      if (child.exitCode !== null) {
        return {
          ok: false,
          error: `Production server exited early with code ${child.exitCode}`,
          logs,
        };
      }
      try {
        const healthRes = await fetch(`http://127.0.0.1:${port}/api/health`);
        const healthJson = await healthRes.json();
        const manifestRes = await fetch(`http://127.0.0.1:${port}/api/platform/manifest`);
        const manifestJson = await manifestRes.json();
        const authStatusRes = await fetch(`http://127.0.0.1:${port}/api/auth/status`);
        const authStatusJson = await authStatusRes.json();
        const indexRes = await fetch(`http://127.0.0.1:${port}/`);
        const indexHtml = await indexRes.text();

        const indexOk = indexRes.status === 200 && indexHtml.includes('<div id="root">');
        if (expectFailClosed) {
          return {
            ok:
              healthRes.status === 503 &&
              healthJson.ok === false &&
              healthJson.nativeCore === 'offline' &&
              manifestRes.status === 503 &&
              manifestJson.native_core?.status === 'offline' &&
              authStatusRes.status === 503 &&
              authStatusJson.code === 'PYTHON_BACKEND_UNAVAILABLE' &&
              authStatusJson.nativeCore === 'offline' &&
              indexOk,
            health_status: healthRes.status,
            health_payload: healthJson,
            manifest_status: manifestRes.status,
            manifest_native_core_status: manifestJson.native_core?.status ?? null,
            auth_status_code: authStatusRes.status,
            auth_status_error_code: authStatusJson.code ?? null,
            index_status: indexRes.status,
            index_serves_spa: indexOk,
          };
        }

        return {
          ok:
            healthRes.status === 200 &&
            healthJson.ok === true &&
            healthJson.nativeCore === 'ready' &&
            manifestRes.status === 200 &&
            manifestJson.platform === 'ZYRQUEN' &&
            manifestJson.native_core?.status === 'ready' &&
            authStatusRes.status === 200 &&
            typeof authStatusJson.initialized === 'boolean' &&
            indexOk,
          health_status: healthRes.status,
          health_payload: healthJson,
          manifest_status: manifestRes.status,
          manifest_native_core_status: manifestJson.native_core?.status ?? null,
          auth_status_code: authStatusRes.status,
          index_status: indexRes.status,
          index_serves_spa: indexOk,
        };
      } catch {
        await new Promise((r) => setTimeout(r, 250));
      }
    }

    return { ok: false, error: 'Timed out waiting for production server health', logs };
  } finally {
    if (child && child.exitCode === null) {
      child.kill('SIGTERM');
      await new Promise((resolve) => {
        const timer = setTimeout(() => {
          if (child && child.exitCode === null) child.kill('SIGKILL');
          resolve();
        }, 1500);
        child.once('exit', () => {
          clearTimeout(timer);
          resolve();
        });
      });
    }
    fs.rmSync(tmpDataDir, { recursive: true, force: true });
  }
}

async function verifyRootProductionBoot() {
  const liveProbe = await probeServerBoot({ expectFailClosed: false });
  const failClosedProbe = await probeServerBoot({
    expectFailClosed: true,
    envOverrides: {
      ZYRQUEN_PYTHON_BIN: '/nonexistent/zyrquen-python-missing',
      ZYRQUEN_NODE_FALLBACK: '1',
    },
  });

  return {
    ok: liveProbe.ok && failClosedProbe.ok,
    live_probe: liveProbe,
    fail_closed_503_probe: failClosedProbe,
  };
}

function runLintCheck(opts) {
  if (opts.skipLint) {
    return { skipped: true, ok: true, errors: 0, warnings: 0, warning_details: [] };
  }
  const tscRes = runCmd('npx', ['tsc', '--noEmit', '--noUnusedLocals', '--noUnusedParameters']);
  const eslintRes = runCmd('npx', ['eslint', '.', '--format', 'json']);

  let errors = tscRes.ok ? 0 : 1;
  let warnings = 0;
  const warningDetails = [];

  try {
    const parsed = JSON.parse(eslintRes.stdout || '[]');
    if (Array.isArray(parsed)) {
      for (const fileEntry of parsed) {
        errors += Number(fileEntry.errorCount || 0);
        warnings += Number(fileEntry.warningCount || 0);
        for (const msg of fileEntry.messages || []) {
          if (msg.severity === 1) {
            warningDetails.push({
              file: path.relative(ROOT_DIR, String(fileEntry.filePath || '')),
              line: msg.line ?? null,
              rule: msg.ruleId ?? 'unknown',
              message: msg.message ?? '',
            });
          }
        }
      }
    }
  } catch {
    if (!eslintRes.ok) errors += 1;
  }

  return {
    skipped: false,
    ok: tscRes.ok && eslintRes.ok && errors === 0,
    tsc_ok: tscRes.ok,
    duration_ms: tscRes.duration_ms + eslintRes.duration_ms,
    errors,
    warnings,
    status: errors === 0 ? (warnings > 0 ? 'PASS_WITH_WARNINGS' : 'PASS') : 'FAIL',
    warning_details: warningDetails,
  };
}

async function verifyFrontendRoot(opts) {
  let buildRes = { ok: true, skipped: true, duration_ms: 0, stderr: '' };
  if (!opts.skipBuild) {
    buildRes = { ...runCmd('npm', ['run', 'build']), skipped: false };
  }

  const srcStats = getDirStats(path.join(ROOT_DIR, 'src'));
  const distStats = getDirStats(path.join(ROOT_DIR, 'dist'));
  const distAssetsStats = getDirStats(path.join(ROOT_DIR, 'dist', 'assets'));
  const jsBytes = distAssetsStats.files
    .filter((f) => f.path.endsWith('.js'))
    .reduce((acc, f) => acc + f.size_bytes, 0);
  const cssBytes = distAssetsStats.files
    .filter((f) => f.path.endsWith('.css'))
    .reduce((acc, f) => acc + f.size_bytes, 0);

  const distIndex = checkFiles(ROOT_DIR, ['dist/index.html'])[0];
  const passed = buildRes.ok && distIndex.exists && distAssetsStats.file_count > 0;

  return {
    target: 'frontend_root (Vite + React SPA)',
    status: passed ? 'READY' : 'FAIL',
    build_success: buildRes.ok,
    build_duration_ms: buildRes.duration_ms,
    build_error: buildRes.ok ? null : buildRes.stderr || 'vite build failed',
    source_file_count: srcStats.file_count,
    source_total_bytes: srcStats.total_bytes,
    dist_exists: distStats.exists,
    dist_file_count: distStats.file_count,
    dist_total_bytes: distStats.total_bytes,
    dist_index: distIndex,
    dist_js_bytes: jsBytes,
    dist_css_bytes: cssBytes,
    dist_top_bundles: distAssetsStats.files.slice(0, 8),
  };
}

function verifyAppsWeb(opts) {
  const webDir = path.join(ROOT_DIR, 'apps', 'web');
  if (!fs.existsSync(webDir)) {
    return {
      target: 'apps/web (Next.js — Retired)',
      retired_from_active_path: true,
      status: 'RETIRED_ABSENT',
      build_success: false,
      build_total_bytes: 0,
      reason: 'Retired legacy Next.js directory absent from workspace; Root Vite+React SPA + Express server.ts is the sole active runtime.',
      required_files: checkFiles(ROOT_DIR, [
        'apps/web/package.json',
        'apps/web/Dockerfile',
        'apps/web/next.config.ts',
        'apps/web/.next/BUILD_ID',
      ]),
    };
  }

  const requiredFiles = checkFiles(webDir, ['package.json', 'Dockerfile']);
  const missingFiles = requiredFiles.filter((f) => !f.exists).map((f) => `apps/web/${f.path}`);
  const hasNextConfig =
    fs.existsSync(path.join(webDir, 'next.config.ts')) ||
    fs.existsSync(path.join(webDir, 'next.config.mjs')) ||
    fs.existsSync(path.join(webDir, 'next.config.js'));

  let buildRes = { ok: fs.existsSync(path.join(webDir, '.next', 'BUILD_ID')), skipped: true, duration_ms: 0 };
  if (!opts.skipBuild && fs.existsSync(path.join(webDir, 'package.json'))) {
    buildRes = { ...runCmd('npm', ['run', 'build'], webDir), skipped: false };
  }

  const nextDirStats = getDirStats(path.join(webDir, '.next'));
  const nextBuildIdPath = path.join(webDir, '.next', 'BUILD_ID');
  const standaloneServerPath = path.join(webDir, '.next', 'standalone', 'server.js');
  const buildId = fs.existsSync(nextBuildIdPath)
    ? fs.readFileSync(nextBuildIdPath, 'utf-8').trim()
    : null;

  const ready =
    missingFiles.length === 0 &&
    hasNextConfig &&
    buildRes.ok &&
    Boolean(buildId) &&
    fs.existsSync(standaloneServerPath);

  return {
    target: 'apps/web (Next.js)',
    status: ready ? 'READY' : 'FAIL',
    build_success: buildRes.ok,
    build_duration_ms: buildRes.duration_ms,
    required_files: requiredFiles,
    missing_files: missingFiles,
    next_config_present: hasNextConfig,
    next_build_id: buildId,
    standalone_server_present: fs.existsSync(standaloneServerPath),
    build_total_bytes: nextDirStats.total_bytes,
  };
}

async function verifyApiExpressAndPythonCore(opts) {
  const coreFiles = checkFiles(ROOT_DIR, [
    'server.ts',
    'python_core/worker.py',
    'python_core/zyrquen_core.py',
    'python_core/db_bridge.py',
    'python_core/restoreproof_backend/server.py',
  ]);
  const missingFiles = coreFiles.filter((f) => !f.exists).map((f) => f.path);
  const silentFallbackRemoved = !fs.existsSync(
    path.join(ROOT_DIR, 'src', 'server', 'server_fallback.ts')
  );
  const pyCompile = runCmd('python3', ['-m', 'compileall', '-q', 'python_core']);
  const pyCoreStats = getDirStats(path.join(ROOT_DIR, 'python_core'), (f) => f.endsWith('.py'));

  let bootProbe = { ok: true, skipped: true };
  if (!opts.skipBoot && pyCompile.ok && fs.existsSync(path.join(ROOT_DIR, 'dist', 'index.html'))) {
    bootProbe = await verifyRootProductionBoot();
  }

  const ready = missingFiles.length === 0 && silentFallbackRemoved && pyCompile.ok && bootProbe.ok;

  return {
    target: 'api_root (Express server.ts + Python 3.11 Native Core)',
    status: ready ? 'READY' : 'FAIL',
    required_files: coreFiles,
    missing_files: missingFiles,
    silent_node_fallback_removed: silentFallbackRemoved,
    python_core_compile_ok: pyCompile.ok,
    python_core_file_count: pyCoreStats.file_count,
    python_core_total_bytes: pyCoreStats.total_bytes,
    server_ts_size_bytes: coreFiles[0].size_bytes,
    production_boot_probe: bootProbe,
  };
}

function verifyAppsApiFastApi() {
  const expectedFiles = [
    'apps/api/__init__.py',
    'apps/api/Dockerfile',
    'apps/api/main.py',
    'apps/api/routers/admin.py',
    'apps/api/routers/workflows.py',
    'apps/core/workflow/__init__.py',
    'apps/core/workflow/governance.py',
    'apps/core/workflow/models.py',
    'apps/core/workflow/store.py',
    'apps/core/native/__init__.py',
  ];
  const fileChecks = checkFiles(ROOT_DIR, expectedFiles);
  const missingFiles = fileChecks.filter((f) => !f.exists).map((f) => f.path);
  const appsStats = getDirStats(path.join(ROOT_DIR, 'apps'), (f) => f.endsWith('.py'));

  const pyModulesCheck = runCmd('python3', [
    '-c',
    [
      'import json',
      'mods = ["fastapi", "pydantic", "uvicorn", "httpx", "sqlite3"]',
      'out = {}',
      'for m in mods:',
      '  try:',
      '    __import__(m)',
      '    out[m] = True',
      '  except Exception as e:',
      '    out[m] = str(e)',
      'print(json.dumps(out))',
    ].join('\n'),
  ]);

  let moduleStatus = {};
  if (pyModulesCheck.ok) {
    try {
      moduleStatus = JSON.parse(pyModulesCheck.stdout);
    } catch {
      moduleStatus = { parse_error: pyModulesCheck.stdout };
    }
  }

  const missingPythonPackages = Object.entries(moduleStatus)
    .filter(([, val]) => val !== true)
    .map(([name]) => name);

  const appsCompile = runCmd('python3', ['-m', 'compileall', '-q', 'apps']);

  let fastapiImportOk = false;
  let fastapiImportError = null;
  if (missingFiles.length === 0 && missingPythonPackages.length === 0) {
    const importRes = runCmd('python3', ['-c', 'import apps.api.main; print("ok")']);
    fastapiImportOk = importRes.ok;
    fastapiImportError = importRes.ok ? null : importRes.stderr;
  }

  const ready =
    missingFiles.length === 0 &&
    missingPythonPackages.length === 0 &&
    appsCompile.ok &&
    fastapiImportOk;

  return {
    target: 'apps/api (FastAPI — Retired)',
    retired_from_active_path: true,
    status: ready ? 'READY' : 'RETIRED_INCOMPLETE',
    required_files: fileChecks,
    missing_files: missingFiles,
    apps_py_file_count: appsStats.file_count,
    apps_py_total_bytes: appsStats.total_bytes,
    python_packages: moduleStatus,
    missing_python_packages: missingPythonPackages,
    apps_compile_ok: appsCompile.ok,
    fastapi_entrypoint_import_ok: fastapiImportOk,
    fastapi_import_error: fastapiImportError,
  };
}

function readTextIfExists(relPath) {
  const abs = path.join(ROOT_DIR, relPath);
  return fs.existsSync(abs) ? fs.readFileSync(abs, 'utf-8') : '';
}

function hasBrokenRelativeLinks(relMdPath) {
  const raw = readTextIfExists(relMdPath);
  if (!raw) return [];
  const baseDir = path.dirname(path.join(ROOT_DIR, relMdPath));
  const broken = [];
  for (const match of raw.matchAll(/\[[^\]]+\]\(([^)#]+)(?:#[^)]*)?\)/g)) {
    const target = match[1].trim();
    if (!target || target.startsWith('http://') || target.startsWith('https://') || target.startsWith('mailto:')) {
      continue;
    }
    const fromRoot = path.join(ROOT_DIR, target);
    const fromDoc = path.join(baseDir, target);
    if (!fs.existsSync(fromRoot) && !fs.existsSync(fromDoc)) {
      broken.push(target);
    }
  }
  return broken;
}

function verifyRepoAlignment() {
  const readme = readTextIfExists('README.md');
  const dockerfile = readTextIfExists('Dockerfile');
  const compose = readTextIfExists('docker-compose.yml');
  const cloudDocs = readTextIfExists('docs/CLOUD_DEPLOYMENT.md');
  const archDocs = readTextIfExists('docs/ARCHITECTURE.md');
  const deployChecklist = readTextIfExists('docs/operations/DEPLOYMENT_READINESS.md');
  const knownLimitations = readTextIfExists('docs/operations/KNOWN_LIMITATIONS.md');
  const gitignore = readTextIfExists('.gitignore');
  const ciYml = readTextIfExists('.github/workflows/ci.yml');
  const nodeYml = readTextIfExists('.github/workflows/node.js.yml');
  const nextYml = readTextIfExists('.github/workflows/nextjs.yml');
  const apiYml = readTextIfExists('.github/workflows/api-tests.yml');
  const securityYml = readTextIfExists('.github/workflows/security.yml');
  const brokenReadmeLinks = hasBrokenRelativeLinks('README.md');

  const checks = {
    readme_aligned:
      Boolean(readme) &&
      readme.includes('server.ts') &&
      readme.includes('503') &&
      !readme.includes('apps/web/Dockerfile') &&
      !readme.includes('apps/api/Dockerfile') &&
      brokenReadmeLinks.length === 0,
    immutable_dockerfile_present:
      Boolean(dockerfile) &&
      dockerfile.includes('npm ci') &&
      dockerfile.includes('npm run build') &&
      dockerfile.includes('/api/health') &&
      dockerfile.includes('node'),
    docker_compose_immutable_aligned:
      Boolean(compose) &&
      compose.includes('dockerfile: Dockerfile') &&
      compose.includes('/api/health') &&
      !compose.includes('apt-get install') &&
      !compose.includes('apps/web/Dockerfile') &&
      !compose.includes('apps/api/Dockerfile'),
    cloud_deployment_docs_aligned:
      Boolean(cloudDocs) &&
      cloudDocs.includes('server.ts') &&
      cloudDocs.includes('python_core/worker.py') &&
      cloudDocs.includes('503') &&
      cloudDocs.includes('ZYRQUEN_DATA_DIR'),
    architecture_docs_aligned:
      Boolean(archDocs) &&
      archDocs.includes('server.ts') &&
      archDocs.includes('503') &&
      !archDocs.includes('Web Client & FastAPI Control Plane (`apps/web/`, `apps/api/`): Implemented'),
    operations_docs_aligned:
      Boolean(deployChecklist) &&
      Boolean(knownLimitations) &&
      deployChecklist.includes('/api/health') &&
      deployChecklist.includes('ZYRQUEN_DATA_DIR') &&
      knownLimitations.includes('server.ts') &&
      !deployChecklist.includes('- [ ] ตรวจ `/livez` และ `/readyz`'),
    gitignore_tracks_package_lock:
      Boolean(gitignore) &&
      !/^\s*package-lock\.json\s*$/m.test(gitignore),
    ci_workflow_uses_npm_ci_and_smoke:
      Boolean(ciYml) &&
      (ciYml.includes('verify:ci-repro') || ciYml.includes('npm ci')) &&
      ciYml.includes('verify_production_readiness.mjs'),
    nodejs_workflow_uses_npm_ci_and_503_test:
      Boolean(nodeYml) &&
      !nodeYml.includes('src/server/server_fallback.ts') &&
      nodeYml.includes('npm ci') &&
      nodeYml.includes('fail_closed_503.test.ts'),
    nextjs_legacy_workflow_isolated:
      Boolean(nextYml) &&
      nextYml.includes('workflow_dispatch:') &&
      !/^\s*(push|pull_request):/m.test(nextYml),
    api_tests_workflow_uses_npm_ci_and_smoke:
      Boolean(apiYml) &&
      apiYml.includes('npm ci') &&
      apiYml.includes('verify_production_readiness.mjs'),
    security_workflow_uses_npm_ci:
      Boolean(securityYml) &&
      securityYml.includes('npm ci') &&
      !securityYml.includes('npm install'),
  };

  const failedChecks = Object.entries(checks)
    .filter(([, pass]) => !pass)
    .map(([name]) => name);

  return {
    ok: failedChecks.length === 0,
    status: failedChecks.length === 0 ? 'ALIGNED' : 'DRIFT_DETECTED',
    checks,
    broken_readme_links: brokenReadmeLinks,
    failed_checks: failedChecks,
  };
}

function verifyEnvAndInfra() {
  const envExamplePath = path.join(ROOT_DIR, '.env.example');
  const envKeys = fs.existsSync(envExamplePath)
    ? fs
        .readFileSync(envExamplePath, 'utf-8')
        .split(/\r?\n/)
        .map((l) => l.trim())
        .filter((l) => l && !l.startsWith('#') && l.includes('='))
        .map((l) => l.split('=')[0])
    : [];

  const requiredKeys = [
    'APP_URL',
    'DATABASE_URL',
    'GEMINI_API_KEY',
    'PORT',
    'ZYRQUEN_APPROVAL_SECRET',
    'ZYRQUEN_DATA_DIR',
    'ZYRQUEN_SESSION_SECRET',
    'ZYRQUEN_WORKFLOW_DB_PATH',
  ];
  const missingEnvKeys = requiredKeys.filter((k) => !envKeys.includes(k));

  return {
    env_example_present: fs.existsSync(envExamplePath),
    env_example_size_bytes: fs.existsSync(envExamplePath) ? fs.statSync(envExamplePath).size : 0,
    env_example_key_count: envKeys.length,
    missing_required_env_keys: missingEnvKeys,
    docker_compose_present: fs.existsSync(path.join(ROOT_DIR, 'docker-compose.yml')),
    status: missingEnvKeys.length === 0 ? 'READY' : 'WARN',
  };
}

async function main() {
  const opts = parseArgs(process.argv.slice(2));

  // Step 1: Ensure tmp/build_ci.log exists (re-run npm ci check if missing or --refresh-ci)
  if (opts.refreshCi || !fs.existsSync(opts.ciLogPath)) {
    const ciRes = spawnSync(
      process.execPath,
      [path.join(__dirname, 'verify_reproducible_npm_ci.mjs'), '--log', opts.ciLogPath],
      { cwd: ROOT_DIR, encoding: 'utf-8', stdio: ['ignore', 'pipe', 'pipe'] }
    );
    if (ciRes.status !== 0 && !fs.existsSync(opts.ciLogPath)) {
      throw new Error(`Failed to generate ${opts.ciLogPath}: ${ciRes.stderr}`);
    }
  }
  const ciLog = parseBuildCiLog(opts.ciLogPath);

  // Step 2: Run build, lint, API, fail-closed boot probes, and alignment checks -> tmp/readiness.json
  const lint = runLintCheck(opts);
  const frontendRoot = await verifyFrontendRoot(opts);
  const appsWeb = verifyAppsWeb(opts);
  const apiRoot = await verifyApiExpressAndPythonCore(opts);
  const appsApi = verifyAppsApiFastApi();
  const envInfra = verifyEnvAndInfra();
  const repoAlignment = verifyRepoAlignment();

  const tmpReadinessPayload = {
    schema: 'zyrquen.tmp_build_readiness.v2',
    generated_at: new Date().toISOString(),
    node_version: process.version,
    lint,
    frontend_root: frontendRoot,
    apps_web: appsWeb,
    api_root: apiRoot,
    apps_api: appsApi,
    environment_and_infra: envInfra,
    repo_alignment: repoAlignment,
  };
  fs.mkdirSync(path.dirname(opts.tmpReadinessPath), { recursive: true });
  fs.writeFileSync(
    opts.tmpReadinessPath,
    JSON.stringify(tmpReadinessPayload, null, 2) + '\n',
    'utf-8'
  );

  // Step 3: Consolidate & compare tmp/build_ci.log + tmp/readiness.json into readiness.json
  const ciParsed = ciLog.parsed;
  const ciPassed = Boolean(ciLog.exists && ciParsed && ciParsed.verdict === 'PASS');
  const activeStackReady =
    ciPassed &&
    lint.ok &&
    frontendRoot.status === 'READY' &&
    apiRoot.status === 'READY' &&
    envInfra.status === 'READY' &&
    repoAlignment.ok;
  const fullMultiServiceReady =
    activeStackReady && appsWeb.status === 'READY' && appsApi.status === 'READY';

  const pkgLockBytes = fs.existsSync(path.join(ROOT_DIR, 'package-lock.json'))
    ? fs.statSync(path.join(ROOT_DIR, 'package-lock.json')).size
    : null;
  const pkgJsonBytes = fs.existsSync(path.join(ROOT_DIR, 'package.json'))
    ? fs.statSync(path.join(ROOT_DIR, 'package.json')).size
    : null;
  const lockShaNow = sha256File(path.join(ROOT_DIR, 'package-lock.json'));

  const blockers = [];
  if (!ciPassed) blockers.push(`CI npm ci failed or missing (${ciLog.path || 'tmp/build_ci.log'})`);
  if (!lint.ok) blockers.push(`Typecheck/ESLint errors detected: ${lint.errors}`);
  if (frontendRoot.status !== 'READY') blockers.push('Root Vite frontend build failed');
  if (apiRoot.status !== 'READY') blockers.push('Root Express + Python Core API boot/fail-closed 503 probe failed');
  if (envInfra.status !== 'READY') {
    blockers.push(`Missing required .env.example keys: ${envInfra.missing_required_env_keys.join(', ')}`);
  }
  if (!repoAlignment.ok) {
    blockers.push(`Repo docs/Compose/workflow alignment drift: ${repoAlignment.failed_checks.join(', ')}`);
  }

  const pendingWarnings = [];
  if (lint.warnings > 0) {
    pendingWarnings.push({
      id: 'ESLINT_WARNINGS',
      severity: 'warning',
      count: lint.warnings,
      summary: `${lint.warnings} pre-existing ESLint warnings (react-hooks/exhaustive-deps); 0 errors`,
      details: lint.warning_details,
    });
  }
  if (!fullMultiServiceReady) {
    pendingWarnings.push({
      id: 'RETIRED_LEGACY_SUBDIRS',
      severity: 'info',
      count: 2,
      summary: `Retired apps/web (${appsWeb.status}) and apps/api (${appsApi.status}) excluded from active Vite+Express+Python3 runtime path.`,
    });
  }
  if (!fs.existsSync(path.join(ROOT_DIR, '.git'))) {
    pendingWarnings.push({
      id: 'NO_GIT_METADATA',
      severity: 'info',
      count: 1,
      summary: 'No .git directory in this imported workspace; PR/commit/Tier-2 HMAC approval must be applied in the source GitHub clone.',
    });
  }
  pendingWarnings.push({
    id: 'GOVERNANCE_AND_MODEL_BOUNDARY',
    severity: 'info',
    count: 1,
    summary: 'Runtime/infra readiness only: Production public release still requires Tier-2 governance approval, external sign-off, and verified trained model artifacts.',
  });

  const hasGitMetadata = fs.existsSync(path.join(ROOT_DIR, '.git'));
  const overallStatus = activeStackReady
    ? lint.warnings > 0
      ? 'LOCAL_ACTIVE_STACK_READY_WITH_WARNINGS'
      : 'LOCAL_ACTIVE_STACK_READY__RELEASE_NOT_APPROVED'
    : 'NOT_READY_FAILED';

  const consolidated = {
    schema: 'zyrquen.consolidated_readiness.v5',
    generated_at: new Date().toISOString(),
    node_version: process.version,
    working_directory: ROOT_DIR,
    has_git_metadata: hasGitMetadata,
    active_runtime_topology: 'Vite + React SPA (dist/) -> Express (server.ts) -> Python 3.11 Native Worker',
    local_active_stack_ready: activeStackReady,
    active_stack_production_ready: activeStackReady,
    root_app_production_ready: activeStackReady,
    github_ci_verified: false,
    public_production_approved: false,
    production_release_approval: 'NOT_APPROVED',
    legacy_monorepo_ready: fullMultiServiceReady,
    overall_status: overallStatus,
    summary: activeStackReady
      ? `ระบบหลักใน Workspace (Vite SPA + Express + Python 3.11) ผ่านการตรวจสอบ Local Build/Start และ Fail-Closed 503 แล้ว (${lint.warnings} lint warnings) — ยังไม่ใช่หลักฐาน GitHub CI บน Target Commit และ Production Release ยังคงสถานะ NOT APPROVED`
      : 'ไม่พร้อมสำหรับ Production เนื่องจากมีขั้นตอนหลักใน Workspace ไม่ผ่าน',
    sources: {
      build_ci_log: {
        path: 'tmp/build_ci.log',
        exists: ciLog.exists,
        size_bytes: ciLog.size_bytes ?? 0,
        sha256: ciLog.sha256 ?? null,
        parsed: ciParsed,
      },
      tmp_readiness_json: {
        path: 'tmp/readiness.json',
        exists: true,
        size_bytes: fs.statSync(opts.tmpReadinessPath).size,
        sha256: sha256File(opts.tmpReadinessPath),
      },
    },
    comparison: {
      ci_vs_build_status: {
        npm_ci_from_log: ciParsed?.verdict ?? 'MISSING',
        npm_ci_duration_ms: ciParsed?.npm_ci_duration_ms ?? null,
        lockfile_sha256_consistent: Boolean(
          ciParsed &&
            lockShaNow &&
            ciParsed.package_lock_sha256_before === ciParsed.package_lock_sha256_after &&
            ciParsed.package_lock_sha256_after === lockShaNow
        ),
        lint_status: lint.status,
        lint_errors: lint.errors,
        lint_warnings: lint.warnings,
        frontend_root_build: frontendRoot.status,
        api_root_runtime_and_boot: apiRoot.status,
        api_root_live_200_ok: apiRoot.production_boot_probe?.live_probe?.ok ?? null,
        api_root_fail_closed_503_ok: apiRoot.production_boot_probe?.fail_closed_503_probe?.ok ?? null,
        repo_docs_and_workflows_alignment: repoAlignment.status,
        retired_apps_web_status: appsWeb.status,
        retired_apps_api_status: appsApi.status,
      },
      file_size_comparison: {
        dependencies: {
          package_json_bytes: pkgJsonBytes,
          package_lock_bytes: pkgLockBytes,
          build_ci_log_bytes: ciLog.size_bytes ?? 0,
          tmp_readiness_json_bytes: fs.statSync(opts.tmpReadinessPath).size,
        },
        frontend: {
          root_src_bytes: frontendRoot.source_total_bytes,
          root_dist_total_bytes: frontendRoot.dist_total_bytes,
          root_dist_index_html_bytes: frontendRoot.dist_index?.size_bytes ?? null,
          root_dist_js_bytes: frontendRoot.dist_js_bytes,
          root_dist_css_bytes: frontendRoot.dist_css_bytes,
          root_build_vs_src_pct:
            frontendRoot.source_total_bytes > 0
              ? Math.round((frontendRoot.dist_total_bytes / frontendRoot.source_total_bytes) * 1000) / 10
              : null,
          retired_apps_web_build_bytes: appsWeb.build_total_bytes,
        },
        api: {
          server_ts_bytes: apiRoot.server_ts_size_bytes,
          python_core_total_bytes: apiRoot.python_core_total_bytes,
          retired_apps_py_total_bytes: appsApi.apps_py_total_bytes,
          active_backend_combined_bytes:
            (apiRoot.server_ts_size_bytes || 0) + (apiRoot.python_core_total_bytes || 0),
        },
      },
    },
    pending_items: {
      blocking_count: blockers.length,
      blockers,
      warning_count: pendingWarnings.reduce((sum, w) => sum + w.count, 0),
      warnings: pendingWarnings,
    },
  };

  fs.mkdirSync(path.dirname(opts.outPath), { recursive: true });
  fs.writeFileSync(opts.outPath, JSON.stringify(consolidated, null, 2) + '\n', 'utf-8');

  console.log(JSON.stringify(consolidated, null, 2));

  if (opts.strict) {
    process.exit(activeStackReady && lint.warnings === 0 ? 0 : 1);
  }
  process.exit(activeStackReady ? 0 : 1);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
