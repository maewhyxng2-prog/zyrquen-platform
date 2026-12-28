import type {
  CommandRiskAssessment,
  FileFolder,
  PermissionMode,
  ResourceLimits,
} from '../types/zyrquen';

export const DEFAULT_RESOURCE_LIMITS: ResourceLimits = {
  timeoutMs: 30_000,
  maxCpuPercent: 50,
  maxMemoryMb: 512,
  maxDiskMb: 256,
};

interface RiskRule {
  pattern: RegExp;
  level: 'medium' | 'high';
  reason: string;
  mutating: boolean;
  injection?: boolean;
  pathTraversal?: boolean;
}

const RISK_RULES: RiskRule[] = [
  {
    pattern: /\brm\s+(-[a-z]*[rf][a-z]*|--recursive|--force)\b/i,
    level: 'high',
    reason: 'ตรวจพบคำสั่งลบไฟล์แบบถาวรหรือทั้งโฟลเดอร์ (rm -r / -f)',
    mutating: true,
  },
  {
    pattern: /\b(sudo|su|doas)\b/i,
    level: 'high',
    reason: 'ตรวจพบการยกระดับสิทธิ์ผู้ดูแลระบบ (sudo / su)',
    mutating: true,
  },
  {
    pattern: /\b(mkfs|fdisk|parted|dd|shutdown|reboot|poweroff|halt)\b/i,
    level: 'high',
    reason: 'ตรวจพบคำสั่งระดับระบบที่มีผลกระทบสูงต่อดิสก์หรือเครื่อง',
    mutating: true,
  },
  {
    pattern: /\b(chmod\s+777|chown\s+-R)\b/i,
    level: 'high',
    reason: 'ตรวจพบการเปลี่ยนแปลงสิทธิ์ไฟล์ในวงกว้าง',
    mutating: true,
  },
  {
    pattern: /\|\s*(sh|bash|zsh|fish|pwsh|powershell)\b/i,
    level: 'high',
    reason: 'ตรวจพบการส่งผลลัพธ์ผ่าน pipe เพื่อรันสคริปต์โดยตรง',
    mutating: true,
    injection: true,
  },
  {
    pattern: /\$\([^)]*\)|`[^`]+`|;\s*\S+|&&|\|\||\r|\n/,
    level: 'high',
    reason: 'ตรวจพบรูปแบบคำสั่งต่อเนื่องหรือ command substitution (เสี่ยง Command Injection)',
    mutating: true,
    injection: true,
  },
  {
    pattern: /\bkill\s+-9\b|\bpkill\b|\bkillall\b/i,
    level: 'high',
    reason: 'ตรวจพบคำสั่งบังคับยุติโปรเซส',
    mutating: true,
  },
  {
    pattern: /(^|\s|["'])(\.\.[\\/]|\/etc\/|\/root\/|\/proc\/|~\/\.ssh)/i,
    level: 'high',
    reason: 'ตรวจพบเส้นทางที่พยายามออกนอกขอบเขต Workspace (เสี่ยง Path Traversal)',
    mutating: false,
    pathTraversal: true,
  },
  {
    pattern: /(^|\s)(rm|del|erase|rmdir|truncate)\b/i,
    level: 'medium',
    reason: 'ตรวจพบคำสั่งลบไฟล์หรือโฟลเดอร์',
    mutating: true,
  },
  {
    pattern: /(^|\s)(mv|cp|mkdir|touch|ln|chmod|chown)\b/i,
    level: 'medium',
    reason: 'ตรวจพบคำสั่งแก้ไขหรือสร้างไฟล์/โฟลเดอร์',
    mutating: true,
  },
  {
    pattern: /(^|\s)(>|>>)\s*\S+/,
    level: 'medium',
    reason: 'ตรวจพบการเขียนทับหรือต่อท้ายไฟล์ (redirection)',
    mutating: true,
  },
  {
    pattern:
      /\b(git\s+(push|reset|clean|rebase|checkout\s+--)|npm\s+(install|uninstall|publish)|pnpm\s+(add|remove)|yarn\s+(add|remove)|pip\s+install|apt(-get)?\s+(install|remove|purge))\b/i,
    level: 'medium',
    reason: 'ตรวจพบคำสั่งติดตั้ง/แก้ไขแพ็กเกจหรือประวัติ repository',
    mutating: true,
  },
  {
    pattern: /\b(curl|wget|nc|netcat|ssh|scp|rsync)\b/i,
    level: 'medium',
    reason: 'ตรวจพบคำสั่งเชื่อมต่อเครือข่ายหรือโอนย้ายข้อมูลภายนอก',
    mutating: true,
  },
];

const SECRET_PATTERNS: { pattern: RegExp; replacement: string }[] = [
  {
    pattern:
      /(\b(?:password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|auth[_-]?token|database[_-]?url)\s*[=:]\s*)([^\s"']+|"[^"]*"|'[^']*')/gi,
    replacement: '$1[REDACTED]',
  },
  {
    pattern:
      /(--?(?:password|token|api-key|apikey|secret|auth)\s+)([^\s"']+|"[^"]*"|'[^']*')/gi,
    replacement: '$1[REDACTED]',
  },
  {
    pattern: /(Authorization\s*:\s*Bearer\s+)([^\s"']+)/gi,
    replacement: '$1[REDACTED]',
  },
  {
    pattern: /\b(sk-[a-zA-Z0-9_-]{12,}|AIza[0-9A-Za-z_-]{20,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})\b/g,
    replacement: '[REDACTED]',
  },
];

/**
 * Redact likely secrets, tokens, API keys, and passwords before writing to history or logs.
 */
export function redactSecrets(raw: string): { sanitized: string; redacted: boolean } {
  let sanitized = raw;
  let redacted = false;
  for (const rule of SECRET_PATTERNS) {
    const next = sanitized.replace(rule.pattern, rule.replacement);
    if (next !== sanitized) {
      redacted = true;
      sanitized = next;
    }
  }
  return { sanitized, redacted };
}

/**
 * Static deterministic command risk classifier.
 * Never executes or evaluates commands; frontend checks are advisory only and
 * MUST always be re-verified on the backend runtime.
 */
export function assessCommandRisk(
  rawCommand: string,
  permissionMode: PermissionMode
): CommandRiskAssessment {
  const command = rawCommand.trim();
  const reasons: string[] = [];
  let level: CommandRiskAssessment['level'] = 'low';
  let mutating = false;
  let hasInjectionRisk = false;
  let hasPathTraversalRisk = false;

  for (const rule of RISK_RULES) {
    if (rule.pattern.test(command)) {
      reasons.push(rule.reason);
      if (rule.mutating) mutating = true;
      if (rule.injection) hasInjectionRisk = true;
      if (rule.pathTraversal) hasPathTraversalRisk = true;
      if (rule.level === 'high') {
        level = 'high';
      } else if (rule.level === 'medium' && level === 'low') {
        level = 'medium';
      }
    }
  }

  const blockedInReadOnly =
    permissionMode === 'read-only' && (mutating || level !== 'low');
  const requiresApproval =
    !blockedInReadOnly &&
    (permissionMode === 'ask-all' || level === 'medium' || level === 'high');

  if (reasons.length === 0) {
    reasons.push('ไม่พบรูปแบบคำสั่งแก้ไขระบบหรือความเสี่ยงจากกฎตรวจสอบเบื้องต้นฝั่ง Frontend');
  }

  return {
    level,
    requiresApproval,
    blockedInReadOnly,
    hasInjectionRisk,
    hasPathTraversalRisk,
    reasons,
  };
}

export interface PathValidationResult {
  allowed: boolean;
  folder: FileFolder | null;
  normalizedPath: string;
  error?: string;
}

const VALID_FOLDERS: FileFolder[] = ['documents', 'datasets', 'templates', 'notes'];

/**
 * Validates workspace navigation paths to block path traversal outside the active project.
 */
export function validateWorkspacePath(
  input: string,
  projectId: string,
  currentFolder: FileFolder | null
): PathValidationResult {
  const trimmed = input.trim().replace(/\\/g, '/');
  const projectRoot = `/projects/${projectId}`;

  if (!trimmed || trimmed === '~' || trimmed === '/' || trimmed === projectRoot) {
    return { allowed: true, folder: null, normalizedPath: projectRoot };
  }

  if (trimmed === '..' || trimmed === '../') {
    if (currentFolder !== null) {
      return { allowed: true, folder: null, normalizedPath: projectRoot };
    }
    return {
      allowed: false,
      folder: currentFolder,
      normalizedPath: currentFolder ? `${projectRoot}/${currentFolder}` : projectRoot,
      error: 'ปฏิเสธการเข้าถึง: ไม่อนุญาตให้ออกนอกขอบเขตโปรเจกต์ (Path Traversal Guard)',
    };
  }

  // Reject any remaining traversal or system absolute path outside active project
  if (trimmed.includes('..') || (trimmed.startsWith('/') && !trimmed.startsWith(`${projectRoot}/`))) {
    return {
      allowed: false,
      folder: currentFolder,
      normalizedPath: currentFolder ? `${projectRoot}/${currentFolder}` : projectRoot,
      error: 'ปฏิเสธการเข้าถึง: เส้นทางอยู่นอกพื้นที่ที่ได้รับอนุญาตของโปรเจกต์นี้',
    };
  }

  const relative = trimmed.startsWith(`${projectRoot}/`)
    ? trimmed.slice(projectRoot.length + 1)
    : trimmed.replace(/^\.\//, '');
  const cleanFolder = relative.replace(/\/+$/, '') as FileFolder;

  if (!VALID_FOLDERS.includes(cleanFolder)) {
    return {
      allowed: false,
      folder: currentFolder,
      normalizedPath: currentFolder ? `${projectRoot}/${currentFolder}` : projectRoot,
      error: `ไม่พบโฟลเดอร์ "${relative}" ในโปรเจกต์นี้ หรือไม่มีสิทธิ์เข้าถึง`,
    };
  }

  return {
    allowed: true,
    folder: cleanFolder,
    normalizedPath: `${projectRoot}/${cleanFolder}`,
  };
}

export function getRiskLabel(level: CommandRiskAssessment['level']): string {
  switch (level) {
    case 'high':
      return 'ความเสี่ยงสูง';
    case 'medium':
      return 'ความเสี่ยงปานกลาง';
    case 'low':
      return 'ความเสี่ยงต่ำ';
  }
}

export function getRiskTone(level: CommandRiskAssessment['level']): string {
  switch (level) {
    case 'high':
      return 'text-[#d97373]';
    case 'medium':
      return 'text-[#d4a35d]';
    case 'low':
      return 'text-[#64b891]';
  }
}

export function getPermissionModeLabel(mode: PermissionMode): string {
  switch (mode) {
    case 'ask-risky':
      return 'ขออนุมัติคำสั่งที่มีความเสี่ยง';
    case 'ask-all':
      return 'ขออนุมัติทุกคำสั่ง';
    case 'read-only':
      return 'อ่านอย่างเดียว (บล็อกการแก้ไข)';
  }
}
