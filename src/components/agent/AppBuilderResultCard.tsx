import { useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Download,
  Eye,
  FileCode2,
  FolderOpen,
  Hammer,
  RotateCcw,
  Save,
  ScanSearch,
  ShieldCheck,
  SlidersHorizontal,
  Smartphone,
  Wrench,
} from 'lucide-react';
import {
  diagnoseSandboxWorkspace,
  getSandboxExportShaUrl,
  getSandboxExportZipUrl,
  readSandboxFile,
  rollbackSandboxSnapshot,
  saveSandboxFile,
  triggerSandboxBuild,
  verifySandboxCode,
  type AppBuilderApplyResponse,
  type AppBuilderPlan,
  type AppSpec,
  type FileDiffEntry,
  type SandboxDiagnoseResult,
  type WorkspaceFileRecord,
} from '../../services/appBuilderApi';
import { SandboxPreviewModal } from '../appbuilder/SandboxPreviewModal';
import { UnifiedDiffView } from '../appbuilder/UnifiedDiffView';
import { AppSpecInlineEditor } from './AppSpecInlineEditor';

interface AppBuilderPlanCardProps {
  plan: AppBuilderPlan;
  busy: boolean;
  applied?: boolean;
  onApproveApply: (plan: AppBuilderPlan) => void;
  onReviseSpec?: (spec: AppSpec) => void;
}

export function AppBuilderPlanCard({
  plan,
  busy,
  applied = false,
  onApproveApply,
  onReviseSpec,
}: AppBuilderPlanCardProps) {
  const [editingSpec, setEditingSpec] = useState(false);

  return (
    <div className="rounded-xl border border-violet-400/35 bg-[#090e1c] p-3 space-y-2.5 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="font-semibold text-white">{plan.templateLabel}</p>
          <p className="text-[10.5px] text-amber-200 mt-0.5">
            แผนจาก Spec ที่กำหนดไว้ชัดเจน (deterministic · ไม่ใช่คำตอบ AI ปลอม)
          </p>
        </div>
        <span className="rounded border border-amber-400/35 bg-amber-950/35 px-1.5 py-0.5 text-[10px] font-semibold text-amber-200">
          approved={applied ? 'true' : 'false'}
        </span>
      </div>

      <div className="text-[10.5px] text-[#9aa7cc] space-y-0.5" style={{ fontFamily: 'var(--font-mono)' }}>
        <p>workspace: sandbox_workspaces/{plan.workspaceId}</p>
        {plan.appSpec && (
          <p>
            spec: {plan.appSpec.entityName} · {plan.appSpec.fields.length} ฟิลด์
          </p>
        )}
        <p className="truncate">planSha256: {plan.planSha256}</p>
        <p>target: web (React + Vite + TS) · capacitor.config.ts: ready</p>
      </div>

      {editingSpec && plan.appSpec && onReviseSpec && (
        <AppSpecInlineEditor
          initialSpec={plan.appSpec}
          busy={busy}
          submitLabel="อัปเดตแผนจาก Spec ใหม่"
          onCancel={() => setEditingSpec(false)}
          onSubmitSpec={(nextSpec) => {
            setEditingSpec(false);
            onReviseSpec(nextSpec);
          }}
        />
      )}

      <ul className="max-h-40 overflow-y-auto divide-y divide-[rgba(148,163,214,0.1)] rounded-lg border border-[rgba(148,163,214,0.14)] bg-[#0c1224]">
        {plan.files.map((file) => (
          <li key={file.path} className="px-2.5 py-1.5 flex items-center justify-between gap-2 text-[11px]">
            <span className="text-[#e2e8ff] truncate" style={{ fontFamily: 'var(--font-mono)' }}>
              {file.path}
            </span>
            <span className="text-[10px] text-[#8f9bc2] shrink-0 tabular-nums">
              {file.action} · {file.bytes}B
            </span>
          </li>
        ))}
      </ul>

      <ul className="space-y-1 text-[10.5px] text-[#9aa7cc]">
        {plan.notes.map((note, idx) => (
          <li key={idx}>• {note}</li>
        ))}
      </ul>

      {!applied ? (
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={busy}
            onClick={() => onApproveApply(plan)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-[#7c4dff] to-[#5b4ce8] px-3 py-1.5 text-xs font-semibold text-white hover:brightness-110 disabled:opacity-45 cursor-pointer"
          >
            <ShieldCheck className="w-3.5 h-3.5" />
            <span>อนุมัติสร้างไฟล์จริง (ApprovalGate)</span>
          </button>
          {plan.appSpec && onReviseSpec && (
            <button
              type="button"
              disabled={busy}
              onClick={() => setEditingSpec((prev) => !prev)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-violet-400/35 bg-violet-950/35 px-2.5 py-1.5 text-[11px] font-medium text-violet-200 hover:bg-violet-900/45 disabled:opacity-45 cursor-pointer"
            >
              <SlidersHorizontal className="w-3 h-3" />
              <span>{editingSpec ? 'ซ่อนการแก้ Spec' : 'แก้ไข AppSpec'}</span>
            </button>
          )}
        </div>
      ) : (
        <span className="inline-flex items-center gap-1.5 text-[11px] font-medium text-emerald-300">
          <CheckCircle2 className="w-3.5 h-3.5" />
          <span>อนุมัติและเขียนไฟล์ลง Workspace จริงแล้ว</span>
        </span>
      )}
    </div>
  );
}

interface AppBuilderResultCardProps {
  workspaceId: string;
  initialResult: AppBuilderApplyResponse;
  onNotify: (message: string) => void;
  onOpenInWorkspace?: (workspaceId: string, filePath?: string) => void;
}

function triggerDownload(url: string, filename: string) {
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
}

export function AppBuilderResultCard({
  workspaceId,
  initialResult,
  onNotify,
  onOpenInWorkspace,
}: AppBuilderResultCardProps) {
  const [files, setFiles] = useState<WorkspaceFileRecord[]>(initialResult.files);
  const [diffs, setDiffs] = useState<FileDiffEntry[]>(initialResult.diffs);
  const [latestSnapshotId, setLatestSnapshotId] = useState(initialResult.snapshot.snapshotId);
  const [openDiffs, setOpenDiffs] = useState<Record<string, boolean>>({});
  const [editingPath, setEditingPath] = useState<string | null>(null);
  const [editingContent, setEditingContent] = useState('');
  const [editingSha, setEditingSha] = useState('');
  const [busy, setBusy] = useState(false);
  const [showPreview, setShowPreview] = useState(false);
  const [confirmRollback, setConfirmRollback] = useState(false);
  const [zipWarning, setZipWarning] = useState<{ issues: number; messages: string[] } | null>(null);
  const [diagnoseReport, setDiagnoseReport] = useState<SandboxDiagnoseResult | null>(null);
  const [buildFeedback, setBuildFeedback] = useState<{
    code: string;
    message: string;
    blockers: string[];
  } | null>({
    code: initialResult.buildGate.ready ? 'READY' : 'BUILD_BLOCKED',
    message: initialResult.buildGate.ready
      ? 'Worker พร้อมสำหรับการ Build'
      : 'ยัง Build/Preview ผ่าน Worker จริงไม่ได้ เพราะประตูความปลอดภัย Worker ยัง BLOCKED (Fail-closed)',
    blockers: initialResult.buildGate.blockers,
  });
  const [rolledBackNote, setRolledBackNote] = useState<string | null>(null);

  const openEditor = async (relPath: string) => {
    setBusy(true);
    try {
      const res = await readSandboxFile(workspaceId, relPath);
      setEditingPath(res.file.path);
      setEditingContent(res.file.content);
      setEditingSha(res.file.sha256);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'เปิดไฟล์ไม่สำเร็จ');
    } finally {
      setBusy(false);
    }
  };

  const handleSaveEdit = async () => {
    if (!editingPath) return;
    setBusy(true);
    try {
      const res = await saveSandboxFile(workspaceId, editingPath, editingContent);
      setLatestSnapshotId(res.snapshot.snapshotId);
      setDiffs((prev) => [res.diff, ...prev]);
      setFiles((prev) => prev.map((f) => (f.path === res.file.path ? res.file : f)));
      setEditingSha(res.file.sha256);
      setOpenDiffs((prev) => ({ ...prev, [res.diff.path]: true }));
      onNotify(`บันทึก ${editingPath} พร้อม Snapshot ${res.snapshot.snapshotId.slice(0, 12)} แล้ว`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'บันทึกไฟล์ไม่สำเร็จ');
    } finally {
      setBusy(false);
    }
  };

  const executeRollback = async () => {
    setBusy(true);
    try {
      const res = await rollbackSandboxSnapshot(workspaceId, latestSnapshotId);
      setFiles(res.files);
      setEditingPath(null);
      setConfirmRollback(false);
      setRolledBackNote(
        `Atomic Rollback สำเร็จ (Snapshot ${res.snapshotId.slice(0, 14)}) · คืนค่า ${res.restored.length} ไฟล์ · ลบไฟล์ใหม่ ${res.removed.length} ไฟล์`,
      );
      onNotify('Atomic Rollback เรียบร้อยแล้ว');
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'Rollback ไม่สำเร็จ');
    } finally {
      setBusy(false);
    }
  };

  const handleBuild = async (target: 'web' | 'android') => {
    setBusy(true);
    try {
      const res = await triggerSandboxBuild(workspaceId, target);
      setBuildFeedback(res);
      onNotify(`${res.code}: ${res.message}`);
    } finally {
      setBusy(false);
    }
  };

  const handleDiagnose = async () => {
    setBusy(true);
    try {
      const report = await diagnoseSandboxWorkspace(workspaceId);
      setDiagnoseReport(report);
      onNotify(
        report.ok
          ? `ตรวจโค้ด & Bundle ผ่าน (${report.verifyReport.filesChecked} ไฟล์)`
          : `พบข้อควรแก้ไข ${report.repairProposals.length} รายการ`,
      );
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'ตรวจวิเคราะห์ไม่สำเร็จ');
    } finally {
      setBusy(false);
    }
  };

  const handleExportZipWithVerify = async () => {
    setBusy(true);
    setZipWarning(null);
    try {
      const verify = await verifySandboxCode(workspaceId);
      const findings = [
        ...verify.syntaxErrors,
        ...verify.dependencyViolations,
        ...verify.secretFindings,
        ...verify.dangerousFindings,
      ];
      if (!verify.ok && findings.length > 0) {
        setZipWarning({
          issues: findings.length,
          messages: findings.slice(0, 4).map((f) => `[${f.rule}] ${f.path}: ${f.message}`),
        });
        onNotify(`พบปัญหา ${findings.length} รายการก่อน Export ZIP`);
        return;
      }
      triggerDownload(getSandboxExportZipUrl(workspaceId), `${workspaceId}.zip`);
      onNotify(`ตรวจโค้ดผ่านและเริ่มดาวน์โหลด ${workspaceId}.zip แล้ว`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'ตรวจสอบก่อน Export ไม่สำเร็จ');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="rounded-xl border border-emerald-400/30 bg-[#090e1c] p-3 space-y-3 text-xs">
      {showPreview && (
        <SandboxPreviewModal
          workspaceId={workspaceId}
          onClose={() => setShowPreview(false)}
          onOpenFile={(relPath) => void openEditor(relPath)}
        />
      )}

      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="font-semibold text-emerald-300 flex items-center gap-1.5">
          <CheckCircle2 className="w-3.5 h-3.5" />
          <span>ไฟล์จริงใน sandbox_workspaces/{workspaceId} ({files.length} ไฟล์)</span>
        </p>
        <div className="flex flex-wrap items-center gap-1.5">
          {onOpenInWorkspace && (
            <button
              type="button"
              disabled={busy}
              onClick={() => onOpenInWorkspace(workspaceId, editingPath ?? files[0]?.path)}
              className="inline-flex items-center gap-1 rounded-md border border-violet-400/45 bg-violet-950/45 px-2.5 py-1 text-[10.5px] font-semibold text-violet-100 hover:bg-violet-900/55 cursor-pointer"
            >
              <FolderOpen className="w-3 h-3" />
              <span>เปิดใน Workspace</span>
            </button>
          )}
          <button
            type="button"
            disabled={busy}
            onClick={() => setShowPreview(true)}
            className="inline-flex items-center gap-1 rounded-md border border-sky-400/40 bg-sky-950/40 px-2 py-1 text-[10.5px] font-semibold text-sky-200 hover:bg-sky-900/50 cursor-pointer"
          >
            <Eye className="w-3 h-3" />
            <span>Live Preview</span>
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => setConfirmRollback(true)}
            className="inline-flex items-center gap-1 rounded-md border border-amber-400/35 bg-amber-950/35 px-2 py-1 text-[10.5px] font-medium text-amber-200 hover:bg-amber-900/45 disabled:opacity-45 cursor-pointer"
          >
            <RotateCcw className="w-3 h-3" />
            <span>Atomic Rollback</span>
          </button>
        </div>
      </div>

      {confirmRollback && (
        <div className="rounded-lg border border-amber-400/45 bg-amber-950/35 p-2.5 space-y-2 text-[11px] text-amber-100">
          <p>
            ยืนยันการย้อนกลับไฟล์ด้วย Snapshot{' '}
            <strong style={{ fontFamily: 'var(--font-mono)' }}>{latestSnapshotId}</strong> ?
            การเปลี่ยนแปลงหลัง Snapshot นี้จะถูกย้อนกลับทั้งหมด
          </p>
          <div className="flex gap-1.5">
            <button
              type="button"
              disabled={busy}
              onClick={() => void executeRollback()}
              className="rounded-md bg-amber-500 px-2.5 py-1 text-[10.5px] font-semibold text-[#111] hover:bg-amber-400 disabled:opacity-45 cursor-pointer"
            >
              ยืนยัน Rollback
            </button>
            <button
              type="button"
              onClick={() => setConfirmRollback(false)}
              className="rounded-md border border-[rgba(148,163,214,0.25)] px-2.5 py-1 text-[10.5px] text-[#e2e8ff] cursor-pointer"
            >
              ยกเลิก
            </button>
          </div>
        </div>
      )}

      <p className="text-[10px] text-[#8f9bc2] break-all" style={{ fontFamily: 'var(--font-mono)' }}>
        snapshot: {latestSnapshotId} · manifestSha256: {initialResult.snapshot.manifestSha256}
      </p>

      {rolledBackNote && (
        <p className="rounded-lg border border-amber-400/30 bg-amber-950/30 px-2.5 py-1.5 text-[11px] text-amber-200">
          {rolledBackNote}
        </p>
      )}

      {/* Real Files List */}
      <ul className="max-h-40 overflow-y-auto divide-y divide-[rgba(148,163,214,0.1)] rounded-lg border border-[rgba(148,163,214,0.14)] bg-[#0c1224]">
        {files.map((file) => (
          <li key={file.path} className="px-2.5 py-1.5 flex items-center justify-between gap-2">
            <button
              type="button"
              onClick={() => void openEditor(file.path)}
              className="text-left min-w-0 flex-1 flex items-center gap-1.5 text-[11px] text-[#c7d2fe] hover:text-white cursor-pointer"
            >
              <FileCode2 className="w-3 h-3 shrink-0 text-[#8b7cff]" />
              <span className="truncate" style={{ fontFamily: 'var(--font-mono)' }}>
                {file.path}
              </span>
            </button>
            <span
              className="text-[10px] text-[#7f8cb0] shrink-0 tabular-nums"
              style={{ fontFamily: 'var(--font-mono)' }}
              title={file.sha256}
            >
              {file.sha256.slice(0, 8)} · {file.bytes}B
            </span>
          </li>
        ))}
        {files.length === 0 && (
          <li className="px-3 py-3 text-center text-[11px] text-[#7f8cb0]">
            ไม่มีไฟล์คงเหลือ (อาจถูก Rollback แล้ว)
          </li>
        )}
      </ul>

      {/* Inline File Viewer/Editor */}
      {editingPath && (
        <div className="rounded-lg border border-violet-400/30 bg-[#050812] p-2.5 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-[11px] font-medium text-white truncate" style={{ fontFamily: 'var(--font-mono)' }}>
              {editingPath} ({editingSha.slice(0, 8)})
            </span>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleSaveEdit()}
                className="inline-flex items-center gap-1 rounded-md bg-[#6d4aff] px-2.5 py-1 text-[10.5px] font-semibold text-white hover:brightness-110 disabled:opacity-45 cursor-pointer"
              >
                <Save className="w-3 h-3" />
                <span>บันทึก + Diff</span>
              </button>
              <button
                type="button"
                onClick={() => setEditingPath(null)}
                className="rounded-md border border-[rgba(148,163,214,0.2)] px-2 py-1 text-[10.5px] text-[#cbd5e1] cursor-pointer"
              >
                ปิด
              </button>
            </div>
          </div>
          <textarea
            value={editingContent}
            onChange={(e) => setEditingContent(e.target.value)}
            rows={8}
            className="w-full rounded-md border border-[rgba(148,163,214,0.2)] bg-[#0b1021] p-2 text-[11px] text-[#e2e8ff] focus:border-[#7c5cff] focus:outline-none"
            style={{ fontFamily: 'var(--font-mono)' }}
          />
        </div>
      )}

      {/* Colorized Unified Diff Evidence */}
      <div className="space-y-1.5">
        <p className="text-[11px] font-semibold text-[#cbd5e1]">
          Diff และหลักฐาน SHA-256 ({diffs.length} รายการ)
        </p>
        <div className="max-h-52 overflow-y-auto space-y-1">
          {diffs.slice(0, 8).map((diff, idx) => {
            const key = `${diff.path}-${idx}`;
            const expanded = Boolean(openDiffs[diff.path] || openDiffs[key]);
            return (
              <div key={key} className="rounded-lg border border-[rgba(148,163,214,0.14)] bg-[#0c1224] overflow-hidden">
                <button
                  type="button"
                  onClick={() => setOpenDiffs((prev) => ({ ...prev, [key]: !expanded }))}
                  className="w-full px-2.5 py-1.5 flex items-center justify-between gap-2 text-[10.5px] text-left cursor-pointer hover:bg-[#131b35]"
                >
                  <span className="truncate text-[#dce4ff]" style={{ fontFamily: 'var(--font-mono)' }}>
                    [{diff.action}] {diff.path}
                  </span>
                  {expanded ? (
                    <ChevronUp className="w-3 h-3 shrink-0 text-[#8f9bc2]" />
                  ) : (
                    <ChevronDown className="w-3 h-3 shrink-0 text-[#8f9bc2]" />
                  )}
                </button>
                {expanded && <UnifiedDiffView diff={diff.unifiedDiff} maxHeightClass="max-h-44" />}
              </div>
            );
          })}
        </div>
      </div>

      {/* Auto-Verify ZIP Export Warning */}
      {zipWarning && (
        <div className="rounded-lg border border-amber-400/40 bg-amber-950/35 p-2.5 space-y-1.5 text-[10.5px] text-amber-100">
          <p className="font-semibold">
            พบข้อควรตรวจสอบ {zipWarning.issues} รายการก่อน Export ZIP:
          </p>
          {zipWarning.messages.map((m, i) => (
            <p key={i} className="break-words" style={{ fontFamily: 'var(--font-mono)' }}>
              • {m}
            </p>
          ))}
          <div className="flex gap-1.5 pt-1">
            <button
              type="button"
              onClick={() => {
                setZipWarning(null);
                triggerDownload(getSandboxExportZipUrl(workspaceId), `${workspaceId}.zip`);
              }}
              className="rounded-md bg-amber-500 px-2.5 py-1 text-[10px] font-semibold text-[#111] cursor-pointer"
            >
              ดาวน์โหลด ZIP ต่อ
            </button>
            <button
              type="button"
              onClick={() => setZipWarning(null)}
              className="rounded-md border border-[rgba(148,163,214,0.25)] px-2.5 py-1 text-[10px] text-[#e2e8ff] cursor-pointer"
            >
              ยกเลิก
            </button>
          </div>
        </div>
      )}

      {/* Diagnose, Export ZIP & Honest Build/Android Gate Buttons */}
      <div className="pt-1 border-t border-[rgba(148,163,214,0.14)] space-y-2">
        <div className="flex flex-wrap gap-1.5">
          <button
            type="button"
            disabled={busy}
            onClick={() => void handleDiagnose()}
            className="inline-flex items-center gap-1 rounded-md border border-sky-400/35 bg-sky-950/35 px-2.5 py-1 text-[11px] font-medium text-sky-200 hover:bg-sky-900/45 disabled:opacity-45 cursor-pointer"
          >
            <ScanSearch className="w-3 h-3" />
            <span>ตรวจ &amp; เสนอซ่อม</span>
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => void handleExportZipWithVerify()}
            className="inline-flex items-center gap-1 rounded-md border border-emerald-400/35 bg-emerald-950/35 px-2.5 py-1 text-[11px] font-medium text-emerald-200 hover:bg-emerald-900/45 disabled:opacity-45 cursor-pointer"
          >
            <Download className="w-3 h-3" />
            <span>ดาวน์โหลด ZIP</span>
          </button>
          <a
            href={getSandboxExportShaUrl(workspaceId)}
            download={`${workspaceId}.zip.sha256`}
            className="inline-flex items-center gap-1 rounded-md border border-[rgba(148,163,214,0.25)] bg-[#13192f] px-2.5 py-1 text-[11px] font-medium text-[#cbd5e1] hover:bg-[#1c2544]"
          >
            <span>.sha256</span>
          </a>
          <button
            type="button"
            disabled={busy}
            onClick={() => void handleBuild('web')}
            className="inline-flex items-center gap-1 rounded-md border border-[rgba(148,163,214,0.25)] bg-[#13192f] px-2.5 py-1 text-[11px] font-medium text-[#e2e8ff] hover:bg-[#1c2544] disabled:opacity-45 cursor-pointer"
          >
            <Hammer className="w-3 h-3" />
            <span>Web Build</span>
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => void handleBuild('android')}
            className="inline-flex items-center gap-1 rounded-md border border-[rgba(148,163,214,0.25)] bg-[#13192f] px-2.5 py-1 text-[11px] font-medium text-[#e2e8ff] hover:bg-[#1c2544] disabled:opacity-45 cursor-pointer"
          >
            <Smartphone className="w-3 h-3" />
            <span>Android APK</span>
          </button>
        </div>

        {diagnoseReport && (
          <div
            className={`rounded-lg border p-2.5 space-y-1.5 text-[10.5px] ${
              diagnoseReport.ok
                ? 'border-emerald-400/30 bg-emerald-950/25 text-emerald-200'
                : 'border-red-400/35 bg-red-950/30 text-red-200'
            }`}
          >
            <p className="font-semibold">
              {diagnoseReport.ok ? 'PASS: พร้อม Preview & Export' : 'พบข้อควรแก้ไข'} ·{' '}
              {diagnoseReport.verifyReport.filesChecked} ไฟล์ ({diagnoseReport.verifyReport.parserBackend}) ·
              previewReady={String(diagnoseReport.previewReady)}
            </p>
            <p style={{ fontFamily: 'var(--font-mono)' }}>
              syntax:{diagnoseReport.verifyReport.syntaxErrors.length} · deps:
              {diagnoseReport.verifyReport.dependencyViolations.length} · secrets:
              {diagnoseReport.verifyReport.secretFindings.length} · dangerous:
              {diagnoseReport.verifyReport.dangerousFindings.length}
            </p>
            {diagnoseReport.repairProposals.map((p) => (
              <div key={p.id} className="rounded bg-[#090d1a]/70 p-2 space-y-0.5 text-amber-100">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold flex items-center gap-1" style={{ fontFamily: 'var(--font-mono)' }}>
                    <Wrench className="w-3 h-3 text-amber-300" />
                    [{p.rule}] {p.path}
                  </span>
                  {!p.path.endsWith('/') && (
                    <button
                      type="button"
                      onClick={() => void openEditor(p.path)}
                      className="text-sky-300 underline cursor-pointer shrink-0"
                    >
                      เปิดแก้
                    </button>
                  )}
                </div>
                <p className="text-red-200/90">{p.message}</p>
                <p className="text-amber-200/90">แนะนำ: {p.suggestion}</p>
              </div>
            ))}
          </div>
        )}

        {buildFeedback && (
          <div className="rounded-lg border border-amber-400/25 bg-[#19131c] p-2.5 space-y-1 text-[10.5px]">
            <p className="flex items-center gap-1.5 font-semibold text-amber-200">
              <AlertTriangle className="w-3 h-3 shrink-0" />
              <span>{buildFeedback.code}: {buildFeedback.message}</span>
            </p>
            {buildFeedback.blockers.length > 0 && (
              <p className="text-amber-200/80 break-words" style={{ fontFamily: 'var(--font-mono)' }}>
                {buildFeedback.blockers.join(', ')}
              </p>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
