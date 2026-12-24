import { apiRequest } from './api';

// Chat is the commander. When the user asks for real work, Chat sends the
// goal to the Tool Center (Terminal executor) instead of only replying
// with text. Evidence comes back from actual execution, never invented.
const COMMAND_INTENT =
  /(ตรวจ|เช็ก|เช็ค|แก้บั๊ก|ซ่อม|รันทดสอบ|รันเทสต์|รัน test|build|บิลด์|git|สร้างไฟล์|เขียนไฟล์|lint|typecheck|วิเคราะห์โค้ด|ดู diff|สถานะโปรเจกต์|ทดสอบโปรเจกต์)/i;
const APPROVAL = /^(อนุมัติ|approve|ยืนยัน|ทำเลย|ดำเนินการเลย)[.! ]*$/i;

export function isCommandIntent(text: string): boolean {
  return COMMAND_INTENT.test(text.trim());
}
export function isApprovalReply(text: string): boolean {
  return APPROVAL.test(text.trim());
}

export interface ChatCommandResult {
  ok: boolean;
  status?: string;
  delivery_verdict?: string;
  goal?: string;
  plan?: {
    selected?: string[];
    pending_approval?: Array<{ capability_id: string; name?: string }>;
    blocked?: Array<{ capability_id: string; reason?: string }>;
  };
  steps?: Array<{ step_id: string; capability_id: string }>;
  execution?: {
    steps?: Array<{ capability_id: string; status: string; error?: string | null }>;
  } | null;
}

export async function runChatCommand(
  token: string,
  goal: string,
  approved = false,
  signal?: AbortSignal
): Promise<ChatCommandResult> {
  return apiRequest<ChatCommandResult>('/api/tool-center/command', {
    method: 'POST',
    token,
    signal,
    body: { goal, approved },
  });
}

export function formatCommandReport(result: ChatCommandResult): string {
  const lines: string[] = [];
  const executed = result.execution?.steps ?? [];
  if (executed.length) {
    lines.push(`ลงมือทำแล้วครับ ผลรวม: ${result.delivery_verdict || result.status || '-'}`);
    for (const step of executed) {
      lines.push(`• ${step.capability_id}: ${step.status}${step.error ? ` (${step.error})` : ''}`);
    }
  } else if (result.status === 'NEEDS_APPROVAL') {
    lines.push('งานนี้ต้องขออนุมัติก่อนลงมือครับ');
  } else {
    lines.push(`ยังลงมือไม่ได้ครับ สถานะ: ${result.status || 'ไม่ทราบ'}`);
  }
  const pending = result.plan?.pending_approval ?? [];
  if (pending.length) {
    lines.push('', 'รอการอนุมัติจากคุณ:');
    for (const p of pending) lines.push(`• ${p.name || p.capability_id}`);
    lines.push('พิมพ์ "อนุมัติ" เพื่อให้ทำต่อได้เลยครับ');
  }
  const blocked = result.plan?.blocked ?? [];
  if (blocked.length) {
    lines.push('', 'ถูกบล็อกตามสิทธิ์:');
    for (const b of blocked) lines.push(`• ${b.capability_id}${b.reason ? `: ${b.reason}` : ''}`);
  }
  return lines.join('\n');
}
