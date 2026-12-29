import { ChevronRight } from 'lucide-react';
import type { ApprovalDecision, TerminalEntry, TerminalExecutionState } from '../../types/zyrquen';
import { getRiskLabel, getRiskTone } from '../../utils/commandPolicy';
import { formatThaiDateTime } from '../../utils/formatters';

interface ConsoleEntryCardProps {
  entry: TerminalEntry;
}

export function getExecutionStateTone(state: TerminalExecutionState): string {
  switch (state) {
    case 'COMPLETED':
      return 'text-[#64b891]';
    case 'QUEUED':
    case 'RUNNING':
      return 'text-[#7aa7d9]';
    case 'STOPPING':
      return 'text-[#d4a35d]';
    case 'STOPPED':
      return 'text-[#9aa7b8]';
    case 'BLOCKED':
    case 'FAILED':
    case 'NOT CONNECTED':
      return 'text-[#d97373]';
    default:
      return 'text-[#cbd5e1]';
  }
}

function getDecisionLabel(decision: ApprovalDecision): string {
  switch (decision) {
    case 'NOT_REQUIRED':
      return 'ไม่ต้องขออนุมัติเบื้องต้น';
    case 'PENDING':
      return 'รอการตัดสินใจ';
    case 'REJECTED':
      return 'ปฏิเสธคำสั่ง';
    case 'APPROVED':
      return 'Admin อนุมัติผ่าน Backend แล้ว';
    case 'APPROVED_PENDING_BACKEND_AUTH':
      return 'อนุมัติฝั่ง UI (รอ Backend ตรวจซ้ำ)';
  }
}

export function ConsoleEntryCard({ entry }: ConsoleEntryCardProps) {
  return (
    <article className="rounded-lg bg-[#0e1522] border border-[rgba(148,163,184,0.14)] overflow-hidden">
      <div className="px-4 py-2.5 border-b border-[rgba(148,163,184,0.10)] bg-[#0b111d] flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex items-center gap-2 min-w-0">
          <ChevronRight className="w-3.5 h-3.5 text-[#7aa7d9] shrink-0" />
          <code
            className="text-[#edf2f7] font-medium break-all"
            style={{ fontFamily: 'var(--font-mono)' }}
          >
            {entry.command}
          </code>
          {entry.wasRedacted && (
            <span className="text-[11px] text-[#d4a35d] whitespace-nowrap">
              · ปิดบัง Secret แล้ว
            </span>
          )}
        </div>
        <span className="text-[11px] text-[#6f7f94] tabular-nums whitespace-nowrap">
          {formatThaiDateTime(entry.timestamp)}
        </span>
      </div>

      <div className="px-4 py-3 space-y-3 text-xs">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] tabular-nums">
          <span className="text-[#6f7f94]">
            Exec: <span className="text-[#cbd5e1]" style={{ fontFamily: 'var(--font-mono)' }}>{entry.executionId}</span>
          </span>
          <span className="text-[#4f5d70]" aria-hidden="true">·</span>
          <span className="text-[#6f7f94]">
            Session: <span className="text-[#cbd5e1]" style={{ fontFamily: 'var(--font-mono)' }}>{entry.sessionId}</span>
          </span>
          <span className="text-[#4f5d70]" aria-hidden="true">·</span>
          <span className="text-[#6f7f94]">
            cwd: <span className="text-[#cbd5e1]" style={{ fontFamily: 'var(--font-mono)' }}>{entry.cwd}</span>
          </span>
          <span className="text-[#4f5d70]" aria-hidden="true">·</span>
          <span className={getRiskTone(entry.riskLevel)}>
            {getRiskLabel(entry.riskLevel)}
          </span>
          <span className="text-[#4f5d70]" aria-hidden="true">·</span>
          <span className="text-[#9aa7b8]">{getDecisionLabel(entry.approvalDecision)}</span>
          <span className="text-[#4f5d70]" aria-hidden="true">·</span>
          <span
            className={getExecutionStateTone(entry.executionState)}
            style={{ fontFamily: 'var(--font-mono)' }}
          >
            {entry.executionState}
          </span>
          <span className="text-[#4f5d70]" aria-hidden="true">·</span>
          <span className="text-[#cbd5e1]" style={{ fontFamily: 'var(--font-mono)' }}>
            Exit Code: {entry.exitCode === null ? '—' : entry.exitCode}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-[#6f7f94] tabular-nums">
          <span>
            เริ่ม: {entry.startedAt ? formatThaiDateTime(entry.startedAt) : '— (ยังไม่มี Execution จริง)'}
          </span>
          <span>
            สิ้นสุด: {entry.endedAt ? formatThaiDateTime(entry.endedAt) : '—'}
          </span>
          <span>
            ระยะเวลา: {entry.durationMs !== null ? `${entry.durationMs} ms` : '—'}
          </span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
          <div className="p-2.5 rounded-md bg-[#080d16] border border-[rgba(148,163,184,0.10)] space-y-1">
            <p
              className="text-[11px] font-medium text-[#6f7f94]"
              style={{ fontFamily: 'var(--font-mono)' }}
            >
              stdout
            </p>
            <pre
              className="text-xs text-[#9aa7b8] whitespace-pre-wrap break-words"
              style={{ fontFamily: 'var(--font-mono)' }}
            >
              {entry.stdout || '— (ไม่มีข้อมูล stdout)'}
            </pre>
          </div>

          <div className="p-2.5 rounded-md bg-[#080d16] border border-[rgba(148,163,184,0.10)] space-y-1">
            <p
              className="text-[11px] font-medium text-[#d97373]"
              style={{ fontFamily: 'var(--font-mono)' }}
            >
              stderr
            </p>
            <pre
              className="text-xs text-[#cbd5e1] whitespace-pre-wrap break-words"
              style={{ fontFamily: 'var(--font-mono)' }}
            >
              {entry.stderr || '— (ไม่มีข้อมูล stderr)'}
            </pre>
          </div>
        </div>
      </div>
    </article>
  );
}
