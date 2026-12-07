#!/usr/bin/env node
/**
 * ZYRQUEN — Production Readiness & Artifact Size Comparison Generator (`readiness.json`)
 * Aggregates:
 *  1. `npm ci` reproducible install results (`scripts/verify_reproducible_npm_ci.mjs` + `tmp/build_ci.log`)
 *  2. Frontend Production Build (Root Vite+React `dist/` & `apps/web` Next.js if present)
 *  3. API & Core Production Readiness (`server.ts`, `python_core/`, `apps/api/` FastAPI, production boot probe)
 *  4. File Size Comparisons across dependencies, frontend source vs build, and API modules
 *  5. Clear Production Readiness verdict written to `readiness.json` and printed to stdout.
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
    skipInstall: argv.includes('--skip-install'),
    skipBuild: argv.includes('--skip-build'),
    skipBoot: argv.includes('--skip-boot'),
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
  try {
    const stdout = execFileSync(cmd, args, {
      cwd,
      encoding: 'utf-8',
      stdio: ['ignore', 'pipe', 'pipe'],
    });
    return { ok: true, duration_ms: Date.now() - started, stdout: stdout.trim(), stderr: '' };
  } catch (err) {
    const e = err && typeof err === 'object' ? err : {};
    return {
      ok: false,
      duration_ms: Date.now() - started,
      stdout: 'stdout' in e ? String(e.stdout || '').trim() : '',
      stderr: 'stderr' in e ? String(e.stderr || '').trim() : (err instanceof Error ? err.message : String(err)),
    };
  }
}

function runNpmCiStage(opts) {
  const args = [path.join(__dirname, 'verify_reproducible_npm_ci.mjs')];
  if (opts.skipInstall) args.push('--skip-install');
  const res = spawnSync(process.execPath, args, {
    cwd: ROOT_DIR,
    encoding: 'utf-8',
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  try {
    const parsed = JSON.parse((res.stdout || '').trim());
    return { ok: res.status === 0, ...parsed };
  } catch {
    return {
      ok: false,
      status: 'FAILED',
      verdict: 'FAIL',
      error: (res.stderr || res.stdout || 'Failed to parse verify_reproducible_npm_ci output').trim(),
    };
  }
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

async function verifyRootProductionBoot() {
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
        const indexRes = await fetch(`http://127.0.0.1:${port}/`);
        const indexHtml = await indexRes.text();

        return {
          ok:
            healthRes.status === 200 &&
            healthJson.ok === true &&
            healthJson.nativeCore === 'ready' &&
            indexRes.status === 200 &&
            indexHtml.includes('<div id="root">'),
          health_status: healthRes.status,
          health_payload: healthJson,
          index_status: indexRes.status,
          index_serves_spa: indexHtml.includes('<div id="root">'),
        };
      } catch {
        await new Promise((r) => setTimeout(r, 250));
      }
    }

    return { ok: false, error: 'Timed out waiting for production server health', logs };
  } finally {
    if (child && child.exitCode === null) {
      child.kill('SIGTERM');
    }
    fs.rmSync(tmpDataDir, { recursive: true, force: true });
  }
}

async function verifyFrontendRoot(opts) {
  let buildRes = { ok: true, skipped: true, duration_ms: 0 };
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
      target: 'apps/web (Next.js)',
      status: 'MISSING_IN_WORKSPACE',
      build_success: false,
      build_total_bytes: 0,
      reason: 'Directory apps/web does not exist in this workspace (referenced by docker-compose.yml).',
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
    target: 'apps/api (FastAPI + Workflow Governance)',
    status: ready ? 'READY' : 'BLOCKED',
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

  const npmCi = runNpmCiStage(opts);
  const frontendRoot = await verifyFrontendRoot(opts);
  const appsWeb = verifyAppsWeb(opts);
  const apiRoot = await verifyApiExpressAndPythonCore(opts);
  const appsApi = verifyAppsApiFastApi();
  const envInfra = verifyEnvAndInfra();

  const rootAppReady =
    npmCi.verdict === 'PASS' &&
    frontendRoot.status === 'READY' &&
    apiRoot.status === 'READY' &&
    envInfra.status === 'READY';

  const fullMultiServiceReady =
    rootAppReady && appsWeb.status === 'READY' && appsApi.status === 'READY';

  const blockingReasons = [];
  if (npmCi.verdict !== 'PASS') blockingReasons.push(`npm ci failed: ${npmCi.npm_ci_error || 'lockfile mismatch'}`);
  if (frontendRoot.status !== 'READY') blockingReasons.push('Root Vite frontend build failed');
  if (apiRoot.status !== 'READY') blockingReasons.push('Root Express + Python Core API probe failed');
  if (appsWeb.status !== 'READY') blockingReasons.push(`apps/web: ${appsWeb.status} (${appsWeb.reason || 'build incomplete'})`);
  if (appsApi.status !== 'READY') {
    blockingReasons.push(
      `apps/api: ${appsApi.status} (missing files: ${appsApi.missing_files.length}, missing python packages: ${appsApi.missing_python_packages.join(', ') || 'none'})`
    );
  }

  const readiness = {
    schema: 'zyrquen.production_readiness.v2',
    generated_at: new Date().toISOString(),
    node_version: process.version,
    production_ready: fullMultiServiceReady,
    root_app_production_ready: rootAppReady,
    overall_status: fullMultiServiceReady
      ? 'READY'
      : rootAppReady
        ? 'NOT_READY_PARTIAL_MONOREPO_BLOCKED'
        : 'NOT_READY_FAILED',
    summary: fullMultiServiceReady
      ? 'All targets (npm ci, root app, apps/web, apps/api) passed production readiness checks.'
      : rootAppReady
        ? 'Root application (npm ci + Vite SPA dist + Express + Python 3.11 worker) is READY, but full multi-service Production Readiness is NOT READY because apps/web is missing in this workspace and apps/api lacks FastAPI entrypoint/dependencies.'
        : 'Production readiness checks failed on core root application stages.',
    blocking_reasons: blockingReasons,
    stages: {
      npm_ci_reproducible: {
        status: npmCi.verdict === 'PASS' ? 'PASS' : 'FAIL',
        duration_ms: npmCi.npm_ci_duration_ms ?? null,
        packages_verified: npmCi.packages_verified_count ?? 0,
        lockfile_immutable: Boolean(npmCi.lockfile_immutable),
        log_file: npmCi.log_file ?? 'tmp/build_ci.log',
      },
      frontend_root_build: {
        status: frontendRoot.status === 'READY' ? 'PASS' : 'FAIL',
        duration_ms: frontendRoot.build_duration_ms,
        dist_total_bytes: frontendRoot.dist_total_bytes,
        dist_file_count: frontendRoot.dist_file_count,
      },
      frontend_apps_web_build: {
        status: appsWeb.status,
        build_total_bytes: appsWeb.build_total_bytes,
      },
      api_root_runtime_and_boot: {
        status: apiRoot.status === 'READY' ? 'PASS' : 'FAIL',
        python_core_compile_ok: apiRoot.python_core_compile_ok,
        production_boot_ok: Boolean(apiRoot.production_boot_probe?.ok),
      },
      api_fastapi_readiness: {
        status: appsApi.status,
        apps_compile_ok: appsApi.apps_compile_ok,
        missing_files_count: appsApi.missing_files.length,
        missing_python_packages: appsApi.missing_python_packages,
      },
    },
    file_size_comparison: {
      dependencies: {
        package_json_bytes: npmCi.package_json_size_bytes ?? null,
        package_lock_bytes: npmCi.package_lock_size_bytes ?? null,
        ci_log_bytes: npmCi.log_file_size_bytes ?? null,
      },
      frontend: {
        root_src_bytes: frontendRoot.source_total_bytes,
        root_dist_total_bytes: frontendRoot.dist_total_bytes,
        root_dist_index_html_bytes: frontendRoot.dist_index?.size_bytes ?? null,
        root_dist_js_bytes: frontendRoot.dist_js_bytes,
        root_dist_css_bytes: frontendRoot.dist_css_bytes,
        root_build_compression_ratio_pct:
          frontendRoot.source_total_bytes > 0
            ? Math.round((frontendRoot.dist_total_bytes / frontendRoot.source_total_bytes) * 1000) / 10
            : null,
        apps_web_build_bytes: appsWeb.build_total_bytes,
      },
      api: {
        server_ts_bytes: apiRoot.server_ts_size_bytes,
        python_core_total_bytes: apiRoot.python_core_total_bytes,
        apps_py_total_bytes: appsApi.apps_py_total_bytes,
        core_api_combined_bytes:
          (apiRoot.server_ts_size_bytes || 0) +
          (apiRoot.python_core_total_bytes || 0) +
          (appsApi.apps_py_total_bytes || 0),
      },
    },
    details: {
      npm_ci: npmCi,
      frontend_root: frontendRoot,
      apps_web: appsWeb,
      api_root: apiRoot,
      apps_api: appsApi,
      environment_and_infra: envInfra,
    },
  };

  fs.mkdirSync(path.dirname(opts.outPath), { recursive: true });
  fs.writeFileSync(opts.outPath, JSON.stringify(readiness, null, 2) + '\n', 'utf-8');

  console.log(JSON.stringify(readiness, null, 2));

  if (opts.strict) {
    process.exit(fullMultiServiceReady ? 0 : 1);
  }
  process.exit(rootAppReady ? 0 : 1);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
