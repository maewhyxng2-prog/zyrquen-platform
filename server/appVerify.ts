import esbuild from 'esbuild';
import path from 'node:path';
import { ALLOWED_WEB_DEPENDENCIES, listWorkspaceFiles, readWorkspaceFile } from './appBuilder.ts';

export interface CodeVerifyFinding {
  path: string;
  rule: string;
  message: string;
  severity: 'error' | 'warning';
}

export interface WorkspaceVerifyReport {
  ok: boolean;
  workspaceId: string;
  filesChecked: number;
  parserBackend: 'esbuild.transform';
  syntaxErrors: CodeVerifyFinding[];
  dependencyViolations: CodeVerifyFinding[];
  secretFindings: CodeVerifyFinding[];
  dangerousFindings: CodeVerifyFinding[];
  checkedAt: string;
}

const SECRET_RULES: Array<{ rule: string; re: RegExp; message: string }> = [
  { rule: 'AWS_ACCESS_KEY', re: /AKIA[0-9A-Z]{16}/, message: 'พบ AWS Access Key' },
  { rule: 'GITHUB_TOKEN', re: /gh[pousr]_[A-Za-z0-9_]{30,}/, message: 'พบ GitHub Token' },
  { rule: 'GOOGLE_API_KEY', re: /AIza[0-9A-Za-z\-_]{35}/, message: 'พบ Google API Key' },
  { rule: 'OPENAI_STYLE_KEY', re: /sk-[A-Za-z0-9]{20,}/, message: 'พบ API Key รูปแบบ sk-...' },
  { rule: 'PRIVATE_KEY', re: /-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----/, message: 'พบ Private Key' },
  {
    rule: 'HARDCODED_SECRET',
    re: /\b(?:apiKey|secret|password|clientSecret)\s*[:=]\s*['"][^'"]{8,}['"]/i,
    message: 'พบการฝังค่า Secret/Password ในโค้ด',
  },
];

const DANGEROUS_RULES: Array<{ rule: string; re: RegExp; message: string }> = [
  { rule: 'EVAL_CALL', re: /\beval\s*\(/, message: 'พบการใช้ eval()' },
  { rule: 'NEW_FUNCTION', re: /\bnew\s+Function\s*\(/, message: 'พบการใช้ new Function()' },
  { rule: 'CHILD_PROCESS', re: /child_process|\bexecSync\s*\(|\bspawnSync\s*\(/, message: 'พบการเรียก shell/child_process' },
  { rule: 'RAW_HTML_INJECTION', re: /dangerouslySetInnerHTML|document\.write\s*\(/, message: 'พบการแทรก HTML ดิบที่เสี่ยง XSS' },
  { rule: 'DESTRUCTIVE_CMD', re: /\brm\s+-rf\b|curl\s+[^|\n]+\|\s*sh/i, message: 'พบคำสั่งระบบอันตราย' },
];

const ALLOWED_SET = new Set<string>(ALLOWED_WEB_DEPENDENCIES);

export async function verifyWorkspaceCode(workspaceId: string): Promise<WorkspaceVerifyReport> {
  const files = await listWorkspaceFiles(workspaceId);
  const syntaxErrors: CodeVerifyFinding[] = [];
  const dependencyViolations: CodeVerifyFinding[] = [];
  const secretFindings: CodeVerifyFinding[] = [];
  const dangerousFindings: CodeVerifyFinding[] = [];

  for (const record of files) {
    const { content } = await readWorkspaceFile(workspaceId, record.path);
    const ext = path.posix.extname(record.path).toLowerCase();

    // 1. Parse TS / TSX / JS / JSX using existing esbuild transformer (no execution!)
    if (ext === '.ts' || ext === '.tsx' || ext === '.js' || ext === '.jsx') {
      const loader = ext.slice(1) as 'ts' | 'tsx' | 'js' | 'jsx';
      try {
        await esbuild.transform(content, { loader, format: 'esm', sourcefile: record.path });
      } catch (err) {
        const msg = err instanceof Error ? err.message.split('\n')[0] : 'SYNTAX_ERROR';
        syntaxErrors.push({
          path: record.path,
          rule: 'PARSE_ERROR',
          message: msg,
          severity: 'error',
        });
      }
    }

    // 2. Parse JSON & verify package.json allowlist
    if (ext === '.json') {
      try {
        const parsed = JSON.parse(content) as Record<string, unknown>;
        if (record.path === 'package.json') {
          for (const section of ['dependencies', 'devDependencies'] as const) {
            const deps = parsed[section];
            if (deps && typeof deps === 'object' && !Array.isArray(deps)) {
              for (const depName of Object.keys(deps as Record<string, unknown>)) {
                if (!ALLOWED_SET.has(depName)) {
                  dependencyViolations.push({
                    path: record.path,
                    rule: 'DEPENDENCY_NOT_ALLOWLISTED',
                    message: `dependency "${depName}" ใน ${section} ไม่อยู่ใน allowlist`,
                    severity: 'error',
                  });
                }
              }
            }
          }
        }
      } catch (err) {
        syntaxErrors.push({
          path: record.path,
          rule: 'JSON_PARSE_ERROR',
          message: err instanceof Error ? err.message : 'INVALID_JSON',
          severity: 'error',
        });
      }
    }

    // 3. Scan secrets
    for (const rule of SECRET_RULES) {
      if (rule.re.test(content)) {
        secretFindings.push({
          path: record.path,
          rule: rule.rule,
          message: rule.message,
          severity: 'error',
        });
      }
    }

    // 4. Scan dangerous patterns (skip README/markdown docs mentioning words harmlessly)
    if (ext !== '.md') {
      for (const rule of DANGEROUS_RULES) {
        if (rule.re.test(content)) {
          dangerousFindings.push({
            path: record.path,
            rule: rule.rule,
            message: rule.message,
            severity: 'error',
          });
        }
      }
    }
  }

  const ok =
    syntaxErrors.length === 0 &&
    dependencyViolations.length === 0 &&
    secretFindings.length === 0 &&
    dangerousFindings.length === 0;

  return {
    ok,
    workspaceId,
    filesChecked: files.length,
    parserBackend: 'esbuild.transform',
    syntaxErrors,
    dependencyViolations,
    secretFindings,
    dangerousFindings,
    checkedAt: new Date().toISOString(),
  };
}
