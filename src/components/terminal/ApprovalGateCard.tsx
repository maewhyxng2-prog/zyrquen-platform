import { Ban, Check, ShieldAlert } from 'lucide-react';
import type { PendingCommandApproval } from '../../types/zyrquen';
import { getRiskLabel, getRiskTone } from '../../utils/commandPolicy';

interface ApprovalGateCardProps {
  approval: PendingCommandApproval;
  busy?: boolean;
  onApprove: () => void;
  onReject: () => void;
}

export function ApprovalGateCard({
  approval,
  busy = false,
  onApprove,
  onReject,
}: ApprovalGateCardProps) {
  const isBackend = Boolean(approval.commandSha256);
  const runtimeLabel =
    approval.runtime === 'backend' ? 'Backend Worker' : approval.runtime === 'local' ? 'Local' : 'Cloud';
  return (
    <div
      role="alertdialog"
      aria-label="Approval Gate — ตรวจสอบก่อนดำเนินการ"
      className="mx-3 sm:mx-5 mb-3 rounded-lg bg-[#141923] border border-[#d4a35d]/40 p-4 space-y-3 shrink-0"
    >
      <div className="flex items-start gap-3">
        <ShieldAlert className="w-5 h-5 text-[#d4a35d] shrink-0 mt-0.5" />
        <div className="min-w-0 flex-1 space-y-1.5">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="font-semibold text-[#edf2f7]">
              Approval Gate · การตัดสินใจสิทธิ์
            </span>
            <span className={getRiskTone(approval.risk.level)}>
              {getRiskLabel(approval.risk.level)}
            </span>
            {approval.containsSecret && (
              <span className="text-[#d4a35d]">· ปิดบัง Secret แล้ว</span>
            )}
          </div>

          <code
            className="block text-xs text-[#edf2f7] bg-[#080d16] border border-[rgba(148,163,184,0.16)] rounded px-2.5 py-1.5 break-all"
            style={{ fontFamily: 'var(--font-mono)' }}
          >
            {approval.sanitizedCommand}
          </code>

          <p className="text-xs text-[#9aa7b8] leading-relaxed">
            {approval.risk.reasons.join(' · ')}
          </p>

          <p className="text-[11px] text-[#6f7f94] leading-relaxed">
            Execution ID: <span style={{ fontFamily: 'var(--font-mono)' }}>{approval.executionId}</span>
            {' · '}cwd: <span style={{ fontFamily: 'var(--font-mono)' }}>{approval.cwd}</span>
            {' · '}Runtime: {runtimeLabel}
            {isBackend ? '' : ' (NOT CONNECTED)'}
          </p>

          {isBackend ? (
            <p className="text-[11px] text-[#d4a35d] leading-relaxed">
              Backend กำหนด Admin Approval ทุก Execution ไม่ว่าโหมดสิทธิ์จะเป็นอะไร
              การกดอนุมัติจะส่งคำตัดสินไป Backend (ต้องเป็นบัญชี admin) แล้ว Execute ทันที
              {' · '}command hash: <span style={{ fontFamily: 'var(--font-mono)' }}>{approval.commandSha256?.slice(0, 16)}…</span>
            </p>
          ) : (
            <p className="text-[11px] text-[#d4a35d]">
              หมายเหตุ: การอนุมัติจากหน้าจอนี้หรือจากข้อความแชทไม่ถือเป็น Admin Approval ฝั่ง Backend —
              เมื่อมี Runtime จริง ระบบฝั่ง Backend ต้องตรวจสอบสิทธิ์ซ้ำทุกครั้ง
            </p>
          )}
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-end gap-2">
        <button
          type="button"
          onClick={onReject}
          disabled={busy}
          className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.18)] hover:border-[#d97373]/50 disabled:opacity-40 disabled:cursor-not-allowed text-xs font-medium text-[#edf2f7] cursor-pointer"
        >
          <Ban className="w-3.5 h-3.5 text-[#d97373]" />
          <span>ปฏิเสธ (Block)</span>
        </button>
        <button
          type="button"
          onClick={onApprove}
          disabled={busy}
          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-[#d4a35d] hover:bg-[#dfb374] disabled:opacity-40 disabled:cursor-not-allowed text-[#171105] text-xs font-semibold cursor-pointer"
        >
          <Check className="w-3.5 h-3.5" />
          <span>{busy ? 'กำลังดำเนินการ…' : isBackend ? 'อนุมัติและ Execute' : 'บันทึกการอนุมัติฝั่ง UI'}</span>
        </button>
      </div>
    </div>
  );
}
