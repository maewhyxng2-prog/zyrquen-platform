import { apiRequest } from './api';

const COMMAND_INTENT =
  /(ตรวจ|เช็ก|เช็ค|แก้บั๊ก|ซ่อม|รันทดสอบ|รันเทสต์|รัน test|build|บิลด์|git|สร้างไฟล์|เขียนไฟล์|lint|typecheck|วิเคราะห์โค้ด|ดู diff|สถานะโปรเจกต์|ทดสอบโปรเจกต์)/i;
const APPROVAL = /^(อนุมัติ|approve|ยืนยัน|ทำเลย|ดำเนินการเลย)[.! ]*$/i;
const REJECTION = /^(ปฏิเสธ|ไม่อนุมัติ|reject|deny)[.! ]*$/i;

export function isCommandIntent(text: string): boolean { return COMMAND_INTENT.test(text.trim()); }
export function getApprovalDecision(text: string): 'approve' | 'reject' | null {
  const value = text.trim();
  if (APPROVAL.test(value)) return 'approve';
  if (REJECTION.test(value)) return 'reject';
  return null;
}
export function isApprovalReply(text: string): boolean { return getApprovalDecision(text) !== null; }

export interface PendingToolCenterApproval { capability_id: string; name?: string; invocation_id: string; }
export interface ChatCommandResult {
  ok: boolean; status?: string; delivery_verdict?: string; goal?: string;
  plan?: { selected?: string[]; pending_approval?: PendingToolCenterApproval[]; blocked?: Array<{ capability_id: string; reason?: string }>; };
  steps?: Array<{ step_id: string; capability_id: string }>;
  execution?: { steps?: Array<{ capability_id: string; status: string; error?: string | null }> } | null;
}

export async function runChatCommand(token: string, goal: string, signal?: AbortSignal): Promise<ChatCommandResult> {
  return apiRequest<ChatCommandResult>('/api/tool-center/command', { method: 'POST', token, signal, body: { goal } });
}

export async function decideToolCenterInvocation(token: string, invocationId: string, decision: 'approve' | 'reject', signal?: AbortSignal): Promise<{ ok: boolean; status?: string; error?: string; invocation?: { status?: string } }> {
  return apiRequest(`/api/admin/tool-center-invocations/${encodeURIComponent(invocationId)}/decide`, { method: 'POST', token, signal, body: { decision } });
}

export function formatCommandReport(result: ChatCommandResult, canApprove = false): string {
  const lines: string[] = [];
  const pending = result.plan?.pending_approval ?? [];
  const executed = result.execution?.steps ?? [];
  if (pending.length) {
    lines.push('มีขั้นตอนที่ต้องรออนุมัติก่อนดำเนินการ:');
    if (executed.length) {
      lines.push('ขั้นตอนที่ไม่ต้องอนุมัติได้ทำงานแล้ว:');
      for (const step of executed) lines.push(`• ${step.capability_id}: ${step.status}${step.error ? ` (${step.error})` : ''}`);
    }
    for (const item of pending) lines.push(`• ${item.name || item.capability_id} (Invocation: ${item.invocation_id})`);
    lines.push(canApprove ? 'Admin สามารถพิมพ์ "อนุมัติ" หรือ "ปฏิเสธ" เพื่อจัดการคำขอเหล่านี้ได้' : 'การอนุมัติหรือปฏิเสธต้องดำเนินการโดยบัญชี Admin เท่านั้น');
  } else if (executed.length) {
    lines.push(`ลงมือทำแล้วครับ ผลรวม: ${result.delivery_verdict || result.status || '-'}`);
    for (const step of executed) lines.push(`• ${step.capability_id}: ${step.status}${step.error ? ` (${step.error})` : ''}`);
  } else {
    lines.push(`ยังลงมือไม่ได้ครับ สถานะ: ${result.status || 'ไม่ทราบ'}`);
  }
  const blocked = result.plan?.blocked ?? [];
  if (blocked.length) {
    lines.push('', 'ถูกบล็อกตามสิทธิ์หรือไม่สามารถสร้างคำขออนุมัติได้:');
    for (const item of blocked) lines.push(`• ${item.capability_id}${item.reason ? `: ${item.reason}` : ''}`);
  }
  return lines.join('\n');
}


export interface PendingApprovalStorage {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

function pendingApprovalStorageKey(conversationId: string): string {
  return `zyrquen:pending-tool-center-approvals:${conversationId}`;
}

export function readPendingToolCenterApprovals(
  storage: PendingApprovalStorage | null | undefined,
  conversationId: string | null | undefined,
): PendingToolCenterApproval[] {
  if (!storage || !conversationId) return [];
  try {
    const raw = storage.getItem(pendingApprovalStorageKey(conversationId));
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.flatMap((item): PendingToolCenterApproval[] => {
      if (!item || typeof item !== 'object') return [];
      const value = item as Record<string, unknown>;
      if (typeof value.invocation_id !== 'string' || !value.invocation_id.trim()) return [];
      if (typeof value.capability_id !== 'string' || !value.capability_id.trim()) return [];
      return [{
        invocation_id: value.invocation_id,
        capability_id: value.capability_id,
        ...(typeof value.name === 'string' ? { name: value.name } : {}),
      }];
    });
  } catch {
    return [];
  }
}

export function writePendingToolCenterApprovals(
  storage: PendingApprovalStorage | null | undefined,
  conversationId: string | null | undefined,
  pending: PendingToolCenterApproval[],
): void {
  if (!storage || !conversationId) return;
  try {
    const key = pendingApprovalStorageKey(conversationId);
    if (pending.length === 0) storage.removeItem(key);
    else storage.setItem(key, JSON.stringify(pending));
  } catch {
    // Storage is best-effort; backend authorization remains authoritative.
  }
}
