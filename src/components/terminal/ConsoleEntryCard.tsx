import { useState } from 'react';
import { ChevronDown, ChevronRight, ChevronUp } from 'lucide-react';
import type { ApprovalDecision, TerminalEntry, TerminalExecutionState } from '../../types/zyrquen';
import { getRiskLabel, getRiskTone } from '../../utils/commandPolicy';
import { formatThaiDateTime } from '../../utils/formatters';

interface ConsoleEntryCardProps {
  entry: TerminalEntry;
}

export function getExecutionStateTone(state: TerminalExecutionState): string {
  switch (state) {
    case 'COMPLETED':
      return 'text-[#4ade80]';
    case 'QUEUED':
    case 'RUNNING':
      return 'text-[#60a5fa]';
    case 'STOPPING':
      return 'text-[#fbbf24]';
    case 'STOPPED':
      return 'text-[#a1abc7]';
    case 'BLOCKED':
    case 'FAILED':
    case 'NOT CONNECTED':
      return 'text-[#f87171]';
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
  const [showDetails, setShowDetails] = useState(false);
  const hasStdout = Boolean(entry.stdout);
  const hasStderr = Boolean(entry.stderr);

  return (
    <article className="rounded-xl bg-[#0d1226] border border-[rgba(148,163,214,0.14)] overflow-hidden">
      {/* Minimal Header: Command + State + Exit Code */}
      <div className="px-3.5 py-2.5 border-b border-[rgba(148,163,214,0.10)] bg-[#10162c] flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex items-center gap-2 min-w-0 flex-1">
          <ChevronRight className="w-3.5 h-3.5 text-[#818cf8] shrink-0" />
          <code
            className="text-[#eef2ff] font-medium break-all"
            style={{ fontFamily: 'var(--font-mono)' }}
          >
            {entry.command}
          </code>
          {entry.wasRedacted && (
            <span className="text-[11px] text-[#fbbf24] whitespace-nowrap">
              · ปิดบัง Secret
            </span>
          )}
        </div>
        <div className="flex items-center gap-2 text-[11px] shrink-0">
          <span
            className={`font-semibold ${getExecutionStateTone(entry.executionState)}`}
            style={{ fontFamily: 'var(--font-mono)' }}
          >
            {entry.executionState}
          </span>
          {entry.exitCode !== null && (
            <span className="text-[#94a3b8] tabular-nums" style={{ fontFamily: 'var(--font-mono)' }}>
              exit {entry.exitCode}
            </span>
          )}
          <button
            type="button"
            onClick={() => setShowDetails((prev) => !prev)}
            className="inline-flex items-center gap-1 text-[#8f9bc2] hover:text-white cursor-pointer ml-1"
          >
            <span>{showDetails ? 'ซ่อน' : 'รายละเอียด'}</span>
            {showDetails ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
          </button>
        </div>
      </div>

      {/* Primary Output / Error (always visible, minimal clutter) */}
      {(hasStdout || hasStderr || entry.executionState === 'RUNNING' || entry.executionState === 'QUEUED') && (
        <div className="p-3.5 space-y-2.5 text-xs">
          {hasStdout && (
            <pre
              className="p-2.5 rounded-lg bg-[#070b16] border border-[rgba(148,163,214,0.10)] text-[#d8e0fa] whitespace-pre-wrap break-words max-h-[320px] overflow-y-auto"
              style={{ fontFamily: 'var(--font-mono)' }}
            >
              {entry.stdout}
            </pre>
          )}
          {hasStderr && (
            <pre
              className="p-2.5 rounded-lg bg-[#1a1019] border border-[#f87171]/25 text-[#fca5a5] whitespace-pre-wrap break-words max-h-[260px] overflow-y-auto"
              style={{ fontFamily: 'var(--font-mono)' }}
            >
              {entry.stderr}
            </pre>
          )}
          {!hasStdout && !hasStderr && (entry.executionState === 'RUNNING' || entry.executionState === 'QUEUED') && (
            <p className="text-[#93c5fd] text-xs">กำลังประมวลผลผ่าน Worker…</p>
          )}
        </div>
      )}

      {/* Collapsible Technical Metadata */}
      {showDetails && (
        <div className="px-3.5 py-2.5 border-t border-[rgba(148,163,214,0.10)] bg-[#080c19] text-[11px] text-[#8f9bc2] space-y-1.5 tabular-nums">
          <div className="flex flex-wrap gap-x-3 gap-y-1">
            <span>Exec: <span className="text-[#cbd5e1]" style={{ fontFamily: 'var(--font-mono)' }}>{entry.executionId}</span></span>
            <span>Session: <span className="text-[#cbd5e1]" style={{ fontFamily: 'var(--font-mono)' }}>{entry.sessionId}</span></span>
            <span>cwd: <span className="text-[#cbd5e1]" style={{ fontFamily: 'var(--font-mono)' }}>{entry.cwd}</span></span>
          </div>
          <div className="flex flex-wrap gap-x-3 gap-y-1">
            <span className={getRiskTone(entry.riskLevel)}>{getRiskLabel(entry.riskLevel)}</span>
            <span>· {getDecisionLabel(entry.approvalDecision)}</span>
            <span>· เวลา: {formatThaiDateTime(entry.timestamp)}</span>
            {entry.durationMs !== null && <span>· {entry.durationMs} ms</span>}
          </div>
          {(entry.startedAt || entry.endedAt) && (
            <div className="flex flex-wrap gap-x-3 gap-y-1 text-[#7884a8]">
              <span>เริ่ม: {entry.startedAt ? formatThaiDateTime(entry.startedAt) : '—'}</span>
              <span>สิ้นสุด: {entry.endedAt ? formatThaiDateTime(entry.endedAt) : '—'}</span>
            </div>
          )}
        </div>
      )}
    </article>
  );
}
