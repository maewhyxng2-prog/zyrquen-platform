import esbuild from 'esbuild';
import fs from 'node:fs/promises';
import { createRequire } from 'node:module';
import path from 'node:path';
import {
  resolveSafeFilePath,
  resolveWorkspaceDir,
  sha256Text,
} from './appBuilder.ts';
import { verifyWorkspaceCode, type WorkspaceVerifyReport } from './appVerify.ts';

const requireFromHost = createRequire(import.meta.url);
const ALLOWED_RUNTIME_IMPORTS = new Set([
  'react',
  'react/jsx-runtime',
  'react/jsx-dev-runtime',
  'react-dom',
  'react-dom/client',
]);

export interface RepairProposal {
  id: string;
  severity: 'error' | 'warning';
  path: string;
  rule: string;
  message: string;
  suggestion: string;
}

export interface SandboxPreviewResult {
  ok: true;
  workspaceId: string;
  mode: 'client_sandbox_esbuild';
  isWorkerBuild: false;
  html: string;
  bundleBytes: number;
  sha256: string;
  verifyReport: WorkspaceVerifyReport;
  builtAt: string;
}

export interface SandboxDiagnoseResult {
  ok: boolean;
  workspaceId: string;
  verifyReport: WorkspaceVerifyReport;
  previewReady: boolean;
  previewError: string | null;
  repairProposals: RepairProposal[];
  diagnosedAt: string;
}

function escapeInlineScript(js: string): string {
  return js.replace(/<\/script/gi, '<\\/script');
}

function escapeInlineStyle(css: string): string {
  return css.replace(/<\/style/gi, '<\\/style');
}

function escapeHtmlTitle(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function buildProposalsFromVerify(report: WorkspaceVerifyReport): RepairProposal[] {
  const proposals: RepairProposal[] = [];
  let idx = 1;

  for (const f of report.syntaxErrors) {
    proposals.push({
      id: `fix-${idx++}`,
      severity: f.severity,
      path: f.path,
      rule: f.rule,
      message: f.message,
      suggestion:
        f.rule === 'JSON_PARSE_ERROR'
          ? `เปิดไฟล์ ${f.path} เพื่อตรวจสอบเครื่องหมาย comma, quotes หรือวงเล็บปีกกาที่ขาด/เกิน`
          : `เปิดไฟล์ ${f.path} แล้วแก้ syntax Error ตามข้อความ parser ก่อน Preview หรือ Export`,
    });
  }
  for (const f of report.dependencyViolations) {
    proposals.push({
      id: `fix-${idx++}`,
      severity: f.severity,
      path: f.path,
      rule: f.rule,
      message: f.message,
      suggestion: `ลบ dependency ที่ไม่อยู่ใน allowlist ออกจาก ${f.path} (รองรับเฉพาะชุด React + Vite + TypeScript มาตรฐาน)`,
    });
  }
  for (const f of report.secretFindings) {
    proposals.push({
      id: `fix-${idx++}`,
      severity: f.severity,
      path: f.path,
      rule: f.rule,
      message: f.message,
      suggestion: `ลบค่า Secret/Key ออกจาก ${f.path} ทันที และย้ายไปใช้ environment variable ฝั่งเซิร์ฟเวอร์แทน`,
    });
  }
  for (const f of report.dangerousFindings) {
    proposals.push({
      id: `fix-${idx++}`,
      severity: f.severity,
      path: f.path,
      rule: f.rule,
      message: f.message,
      suggestion: `หลีกเลี่ยงรูปแบบที่เสี่ยงใน ${f.path} (เช่น eval, new Function, child_process, dangerouslySetInnerHTML)`,
    });
  }

  return proposals;
}

async function resolveRelativeCandidate(
  wsReal: string,
  baseDirRel: string,
  importPath: string,
): Promise<{ safeRel: string; fullPath: string } | null> {
  const joined = path.posix.normalize(
    baseDirRel ? `${baseDirRel}/${importPath}` : importPath,
  );
  const candidates = path.posix.extname(joined)
    ? [joined]
    : [
        joined,
        `${joined}.tsx`,
        `${joined}.ts`,
        `${joined}.jsx`,
        `${joined}.js`,
        `${joined}.css`,
        `${joined}/index.tsx`,
        `${joined}/index.ts`,
        `${joined}/index.js`,
      ];

  for (const candidate of candidates) {
    const { safeRel, fullPath } = await resolveSafeFilePath(wsReal, candidate);
    const st = await fs.lstat(fullPath).catch(() => null);
    if (st && st.isFile()) {
      return { safeRel, fullPath };
    }
  }
  return null;
}

async function bundleWorkspaceWithEsbuild(
  wsReal: string,
): Promise<{ js: string; css: string; title: string }> {
  const entryCandidates = ['src/main.tsx', 'src/main.jsx', 'src/App.tsx', 'src/App.jsx'];
  let entryRel: string | null = null;
  for (const candidate of entryCandidates) {
    const { fullPath } = await resolveSafeFilePath(wsReal, candidate);
    const st = await fs.lstat(fullPath).catch(() => null);
    if (st && st.isFile()) {
      entryRel = candidate;
      break;
    }
  }
  if (!entryRel) {
    throw new Error('PREVIEW_ENTRY_MISSING');
  }

  let title = 'ZYRQUEN Sandbox Preview';
  const indexHtmlPath = path.join(wsReal, 'index.html');
  const indexHtml = await fs.readFile(indexHtmlPath, 'utf8').catch(() => '');
  const titleMatch = indexHtml.match(/<title>([^<]{1,120})<\/title>/i);
  if (titleMatch?.[1]?.trim()) {
    title = titleMatch[1].trim();
  }

  const sandboxPlugin: esbuild.Plugin = {
    name: 'zyrquen-ws-sandbox',
    setup(build) {
      // Entry point inside sandbox
      build.onResolve({ filter: /^virtual:entry$/ }, () => ({
        path: entryRel!,
        namespace: 'ws-sandbox',
      }));

      // Imports originating from sandbox files are strictly confined to wsReal + React allowlist
      build.onResolve({ filter: /.*/, namespace: 'ws-sandbox' }, async (args) => {
        if (ALLOWED_RUNTIME_IMPORTS.has(args.path)) {
          const resolved = requireFromHost.resolve(args.path);
          return { path: resolved, namespace: 'file' };
        }
        if (args.path.startsWith('.') || args.path.startsWith('/')) {
          const relTarget = args.path.startsWith('/') ? args.path.slice(1) : args.path;
          const baseDir = path.posix.dirname(args.importer === 'virtual:entry' ? '' : args.importer);
          const effectiveBase = baseDir === '.' ? '' : baseDir;
          const found = await resolveRelativeCandidate(wsReal, effectiveBase, relTarget);
          if (!found) {
            return { errors: [{ text: `ไม่พบไฟล์ภายใน Workspace: ${args.path}` }] };
          }
          return { path: found.safeRel, namespace: 'ws-sandbox' };
        }
        return {
          errors: [
            {
              text: `ไม่อนุญาตให้ Live Preview โหลดแพ็กเกจภายนอก "${args.path}" (รองรับเฉพาะ React มาตรฐาน)`,
            },
          ],
        };
      });

      build.onLoad({ filter: /.*/, namespace: 'ws-sandbox' }, async (args) => {
        const { safeRel, fullPath } = await resolveSafeFilePath(wsReal, args.path);
        const contents = await fs.readFile(fullPath, 'utf8');
        const ext = path.posix.extname(safeRel).toLowerCase();
        const loader: esbuild.Loader =
          ext === '.tsx'
            ? 'tsx'
            : ext === '.ts'
              ? 'ts'
              : ext === '.jsx'
                ? 'jsx'
                : ext === '.js'
                  ? 'js'
                  : ext === '.css'
                    ? 'css'
                    : ext === '.json'
                      ? 'json'
                      : 'text';
        return { contents, loader, resolveDir: wsReal };
      });
    },
  };

  const result = await esbuild.build({
    entryPoints: ['virtual:entry'],
    bundle: true,
    write: false,
    outdir: 'out',
    format: 'iife',
    platform: 'browser',
    target: 'es2020',
    jsx: 'automatic',
    logLevel: 'silent',
    define: {
      'process.env.NODE_ENV': '"production"',
    },
    plugins: [sandboxPlugin],
  });

  let js = '';
  let css = '';
  for (const out of result.outputFiles ?? []) {
    if (out.path.endsWith('.js')) js += out.text;
    else if (out.path.endsWith('.css')) css += out.text;
  }

  return { js, css, title };
}

function buildIsolatedHtml(params: { title: string; js: string; css: string }): string {
  const safeTitle = escapeHtmlTitle(params.title);
  const safeCss = escapeInlineStyle(params.css);
  const safeJs = escapeInlineScript(params.js);

  // Strict CSP blocks network requests; opaque-origin safe in-memory localStorage fallback
  // keeps CRUD preview interactive without ever granting allow-same-origin!
  return `<!doctype html>
<html lang="th">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:;" />
  <title>${safeTitle}</title>
  <style>${safeCss}</style>
</head>
<body>
  <div id="root"></div>
  <script>
    (function () {
      try {
        var t = '__zyrquen_probe__';
        window.localStorage.setItem(t, '1');
        window.localStorage.removeItem(t);
      } catch (_e) {
        var mem = Object.create(null);
        Object.defineProperty(window, 'localStorage', {
          configurable: true,
          value: {
            getItem: function (k) { return Object.prototype.hasOwnProperty.call(mem, k) ? mem[k] : null; },
            setItem: function (k, v) { mem[k] = String(v); },
            removeItem: function (k) { delete mem[k]; },
            clear: function () { mem = Object.create(null); }
          }
        });
      }
      window.addEventListener('error', function (ev) {
        var root = document.getElementById('root');
        if (root && !root.hasChildNodes()) {
          root.innerHTML = '<div style="padding:16px;font-family:monospace;color:#fca5a5;background:#1a0f18;border:1px solid #f87171;border-radius:10px;margin:16px;">Preview Runtime Error: ' + String(ev.message || 'Unknown error').replace(/</g, '&lt;') + '</div>';
        }
      });
    })();
  </script>
  <script>${safeJs}</script>
</body>
</html>`;
}

export async function buildSandboxPreviewHtml(workspaceId: string): Promise<SandboxPreviewResult> {
  const verifyReport = await verifyWorkspaceCode(workspaceId);
  if (!verifyReport.ok) {
    const err = new Error('PREVIEW_BLOCKED_BY_VERIFY') as Error & {
      verifyReport?: WorkspaceVerifyReport;
      repairProposals?: RepairProposal[];
    };
    err.verifyReport = verifyReport;
    err.repairProposals = buildProposalsFromVerify(verifyReport);
    throw err;
  }

  const wsReal = await resolveWorkspaceDir(workspaceId, false);
  const bundled = await bundleWorkspaceWithEsbuild(wsReal);
  const html = buildIsolatedHtml(bundled);
  return {
    ok: true,
    workspaceId,
    mode: 'client_sandbox_esbuild',
    isWorkerBuild: false,
    html,
    bundleBytes: Buffer.byteLength(html, 'utf8'),
    sha256: sha256Text(html),
    verifyReport,
    builtAt: new Date().toISOString(),
  };
}

export async function diagnoseAndProposeRepairs(
  workspaceId: string,
): Promise<SandboxDiagnoseResult> {
  const verifyReport = await verifyWorkspaceCode(workspaceId);
  const repairProposals = buildProposalsFromVerify(verifyReport);
  let previewReady = false;
  let previewError: string | null = null;

  if (verifyReport.ok) {
    try {
      const wsReal = await resolveWorkspaceDir(workspaceId, false);
      await bundleWorkspaceWithEsbuild(wsReal);
      previewReady = true;
    } catch (err) {
      const msg = err instanceof Error ? err.message.split('\n')[0] : 'BUNDLE_FAILED';
      previewError = msg;
      repairProposals.push({
        id: `fix-${repairProposals.length + 1}`,
        severity: 'error',
        path: msg === 'PREVIEW_ENTRY_MISSING' ? 'src/main.tsx' : 'src/',
        rule: 'PREVIEW_BUNDLE_ERROR',
        message: msg,
        suggestion:
          msg === 'PREVIEW_ENTRY_MISSING'
            ? 'สร้างไฟล์ src/main.tsx หรือ src/App.tsx ที่ export default component หลัก'
            : 'ตรวจสอบ import path และชนิดไฟล์ภายใน Workspace ให้ตรงกัน',
      });
    }
  } else {
    previewError = 'PREVIEW_BLOCKED_BY_VERIFY';
  }

  return {
    ok: verifyReport.ok && previewReady,
    workspaceId,
    verifyReport,
    previewReady,
    previewError,
    repairProposals,
    diagnosedAt: new Date().toISOString(),
  };
}
