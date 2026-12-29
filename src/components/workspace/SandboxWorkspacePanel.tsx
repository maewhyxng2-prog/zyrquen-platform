import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Copy,
  Download,
  Eye,
  FileCode2,
  FileDiff,
  FilePlus2,
  FolderGit2,
  FolderPlus,
  Hammer,
  History,
  MessageSquare,
  RefreshCw,
  RotateCcw,
  Save,
  ScanSearch,
  Search,
  Smartphone,
  TerminalSquare,
  Trash2,
  WrapText,
  Wrench,
} from 'lucide-react';
import {
  createSandboxFile,
  createSandboxWorkspace,
  deleteSandboxFile,
  diagnoseSandboxWorkspace,
  fetchAppBuilderStatus,
  fetchSandboxFiles,
  fetchSnapshotDiff,
  getSandboxExportShaUrl,
  getSandboxExportZipUrl,
  listSandboxWorkspaces,
  readSandboxFile,
  rollbackSandboxSnapshot,
  saveSandboxFile,
  searchSandboxFiles,
  triggerSandboxBuild,
  verifySandboxCode,
  type AppBuilderStatusResponse,
  type FileDiffEntry,
  type SandboxDiagnoseResult,
  type SandboxWorkspaceSummary,
  type SnapshotManifest,
  type WorkspaceFileRecord,
  type WorkspaceSearchMatch,
} from '../../services/appBuilderApi';
import { SandboxPreviewModal } from '../appbuilder/SandboxPreviewModal';
import { UnifiedDiffView } from '../appbuilder/UnifiedDiffView';

interface SandboxWorkspacePanelProps {
  onNotify: (message: string) => void;
  initialWorkspaceId?: string | null;
  initialFilePath?: string | null;
  focusSeq?: number;
  onOpenChat?: () => void;
  onOpenTerminal?: () => void;
}

type MobilePane = 'files' | 'code' | 'history';

function triggerDownload(url: string, filename: string) {
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
}

function getUtf8ByteLength(text: string): number {
  return new TextEncoder().encode(text).length;
}

export function SandboxWorkspacePanel({
  onNotify,
  initialWorkspaceId = null,
  initialFilePath = null,
  focusSeq = 0,
  onOpenChat,
  onOpenTerminal,
}: SandboxWorkspacePanelProps) {
  const [workspaces, setWorkspaces] = useState<SandboxWorkspaceSummary[]>([]);
  const [storage, setStorage] = useState<AppBuilderStatusResponse['storage'] | null>(null);
  const [workerStatus, setWorkerStatus] = useState<AppBuilderStatusResponse['worker'] | null>(null);
  const [showWorkerBlockers, setShowWorkerBlockers] = useState(false);

  const [selectedWs, setSelectedWs] = useState<string>('');
  const [files, setFiles] = useState<WorkspaceFileRecord[]>([]);
  const [snapshots, setSnapshots] = useState<SnapshotManifest[]>([]);
  const [activeFilePath, setActiveFilePath] = useState<string | null>(null);
  const [editorContent, setEditorContent] = useState('');
  const [savedContent, setSavedContent] = useState('');
  const [activeFileSha, setActiveFileSha] = useState('');
  const [wordWrap, setWordWrap] = useState(true);

  const [lastDiff, setLastDiff] = useState<FileDiffEntry | null>(null);
  const [lastDiffSourceLabel, setLastDiffSourceLabel] = useState<string>('การบันทึกล่าสุด');
  const [loadedSnapDiffs, setLoadedSnapDiffs] = useState<{
    snapshotId: string;
    diffs: FileDiffEntry[];
    selectedPath: string | null;
  } | null>(null);
  const [loadingSnapDiffId, setLoadingSnapDiffId] = useState<string | null>(null);
  const [snapFilterMode, setSnapFilterMode] = useState<'file' | 'all'>('all');

  const [diagnoseReport, setDiagnoseReport] = useState<SandboxDiagnoseResult | null>(null);
  const [buildFeedback, setBuildFeedback] = useState<{
    code: string;
    message: string;
    blockers: string[];
  } | null>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Android-first responsive navigation
  const [mobilePane, setMobilePane] = useState<MobilePane>('files');
  const [tabletHistoryOpen, setTabletHistoryOpen] = useState(false);

  // M4.3 controls
  const [showPreview, setShowPreview] = useState(false);
  const [creatingWs, setCreatingWs] = useState(false);
  const [newWsId, setNewWsId] = useState('');
  const [creatingFile, setCreatingFile] = useState(false);
  const [newFilePath, setNewFilePath] = useState('');
  const [confirmDeletePath, setConfirmDeletePath] = useState<string | null>(null);
  const [confirmRollbackSnap, setConfirmRollbackSnap] = useState<SnapshotManifest | null>(null);
  const [zipWarning, setZipWarning] = useState<{ issues: number; messages: string[] } | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [searchMatches, setSearchMatches] = useState<WorkspaceSearchMatch[] | null>(null);
  const [searching, setSearching] = useState(false);

  const loadWorkspaceDetails = useCallback(async (wsId: string) => {
    if (!wsId) {
      setFiles([]);
      setSnapshots([]);
      return [] as WorkspaceFileRecord[];
    }
    const res = await fetchSandboxFiles(wsId);
    setFiles(res.files);
    setSnapshots(res.snapshots);
    return res.files;
  }, []);

  const refreshWorkerStatus = useCallback(async () => {
    try {
      const status = await fetchAppBuilderStatus();
      setWorkerStatus(status.worker);
      setStorage(status.storage);
    } catch {
      // keep existing status honest; never synthesize ready
    }
  }, []);

  const handleOpenFile = useCallback(
    async (relPath: string, wsOverride?: string) => {
      const targetWs = wsOverride ?? selectedWs;
      if (!targetWs) return;
      setBusy(true);
      setError(null);
      setConfirmDeletePath(null);
      try {
        const res = await readSandboxFile(targetWs, relPath);
        setActiveFilePath(res.file.path);
        setEditorContent(res.file.content);
        setSavedContent(res.file.content);
        setActiveFileSha(res.file.sha256);
        setMobilePane('code');
      } catch (err) {
        setError(err instanceof Error ? err.message : 'เปิดไฟล์ไม่สำเร็จ');
      } finally {
        setBusy(false);
      }
    },
    [selectedWs],
  );

  const refreshAll = useCallback(
    async (preferredWs?: string, preferredFile?: string | null) => {
      setLoading(true);
      setError(null);
      try {
        const [res] = await Promise.all([listSandboxWorkspaces(), refreshWorkerStatus()]);
        setWorkspaces(res.workspaces);
        setStorage(res.storage);
        const nextWs =
          preferredWs && res.workspaces.some((w) => w.workspaceId === preferredWs)
            ? preferredWs
            : selectedWs && res.workspaces.some((w) => w.workspaceId === selectedWs)
              ? selectedWs
              : res.workspaces[0]?.workspaceId ?? '';
        setSelectedWs(nextWs);
        if (nextWs) {
          const loadedFiles = await loadWorkspaceDetails(nextWs);
          if (preferredFile && loadedFiles.some((f) => f.path === preferredFile)) {
            await handleOpenFile(preferredFile, nextWs);
          } else if (preferredWs && preferredWs !== selectedWs && loadedFiles[0]) {
            await handleOpenFile(loadedFiles[0].path, nextWs);
          }
        } else {
          setFiles([]);
          setSnapshots([]);
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : 'ไม่สามารถโหลดรายการ Sandbox Workspace ได้');
      } finally {
        setLoading(false);
      }
    },
    [handleOpenFile, loadWorkspaceDetails, refreshWorkerStatus, selectedWs],
  );

  useEffect(() => {
    void refreshAll(initialWorkspaceId ?? undefined, initialFilePath ?? undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Focus specific workspace/file when arriving from Chat Agent -> "เปิดใน Workspace"
  useEffect(() => {
    if (!initialWorkspaceId || focusSeq === 0) return;
    setLastDiff(null);
    setLoadedSnapDiffs(null);
    setDiagnoseReport(null);
    setBuildFeedback(null);
    setSearchMatches(null);
    setSearchQuery('');
    void refreshAll(initialWorkspaceId, initialFilePath ?? undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialWorkspaceId, initialFilePath, focusSeq]);

  const isDirty = activeFilePath !== null && editorContent !== savedContent;

  const lineCount = useMemo(
    () => (activeFilePath === null ? 0 : editorContent === '' ? 1 : editorContent.split(/\r?\n/).length),
    [activeFilePath, editorContent],
  );

  const editorBytes = useMemo(
    () => (activeFilePath === null ? 0 : getUtf8ByteLength(editorContent)),
    [activeFilePath, editorContent],
  );

  const matchingSnapshotsCount = useMemo(() => {
    if (!activeFilePath) return 0;
    return snapshots.filter((s) => s.files.some((f) => f.path === activeFilePath)).length;
  }, [activeFilePath, snapshots]);

  const visibleSnapshots = useMemo(() => {
    if (snapFilterMode === 'file' && activeFilePath) {
      return snapshots.filter((s) => s.files.some((f) => f.path === activeFilePath));
    }
    return snapshots;
  }, [activeFilePath, snapFilterMode, snapshots]);

  // Reset file-only filter if active file is cleared
  useEffect(() => {
    if (!activeFilePath && snapFilterMode === 'file') {
      setSnapFilterMode('all');
    }
  }, [activeFilePath, snapFilterMode]);

  const workerReady =
    workerStatus !== null &&
    workerStatus.executionAllowed === true &&
    workerStatus.blockers.length === 0;
  const workerBlockerCount = workerStatus?.blockers.length ?? 0;

  const handleSelectWorkspace = async (wsId: string) => {
    setSelectedWs(wsId);
    setActiveFilePath(null);
    setEditorContent('');
    setSavedContent('');
    setActiveFileSha('');
    setLastDiff(null);
    setLoadedSnapDiffs(null);
    setDiagnoseReport(null);
    setBuildFeedback(null);
    setSearchQuery('');
    setSearchMatches(null);
    setConfirmDeletePath(null);
    setConfirmRollbackSnap(null);
    setZipWarning(null);
    setSnapFilterMode('all');
    setError(null);
    if (!wsId) return;
    setLoading(true);
    try {
      await loadWorkspaceDetails(wsId);
      setMobilePane('files');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'โหลดไฟล์ไม่สำเร็จ');
    } finally {
      setLoading(false);
    }
  };

  const handleCreateWorkspace = async () => {
    const trimmed = newWsId.trim();
    if (!trimmed) return;
    setBusy(true);
    setError(null);
    try {
      const res = await createSandboxWorkspace(trimmed);
      setCreatingWs(false);
      setNewWsId('');
      await refreshAll(res.workspaceId);
      onNotify(`สร้าง Workspace "${res.workspaceId}" แล้ว`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'สร้าง Workspace ไม่สำเร็จ');
    } finally {
      setBusy(false);
    }
  };

  const handleCreateFile = async () => {
    if (!selectedWs || !newFilePath.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const rel = newFilePath.trim();
      const res = await createSandboxFile(selectedWs, rel, '');
      setCreatingFile(false);
      setNewFilePath('');
      setLastDiff(res.diff);
      setLastDiffSourceLabel(`สร้างไฟล์ (${res.snapshot.snapshotId.slice(0, 14)})`);
      setActiveFilePath(res.file.path);
      setEditorContent('');
      setSavedContent('');
      setActiveFileSha(res.file.sha256);
      setMobilePane('code');
      await loadWorkspaceDetails(selectedWs);
      onNotify(`สร้างไฟล์ ${rel} พร้อม Snapshot แล้ว`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'สร้างไฟล์ไม่สำเร็จ');
    } finally {
      setBusy(false);
    }
  };

  const handleSave = async () => {
    if (!selectedWs || !activeFilePath) return;
    setBusy(true);
    setError(null);
    try {
      const res = await saveSandboxFile(selectedWs, activeFilePath, editorContent);
      setSavedContent(editorContent);
      setActiveFileSha(res.file.sha256);
      setLastDiff(res.diff);
      setLastDiffSourceLabel(`บันทึกล่าสุด (${res.snapshot.snapshotId.slice(0, 14)})`);
      await loadWorkspaceDetails(selectedWs);
      onNotify(`บันทึก ${activeFilePath} พร้อม Snapshot ${res.snapshot.snapshotId.slice(0, 14)} แล้ว`);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'บันทึกไฟล์ไม่สำเร็จ';
      setError(msg);
      onNotify(msg);
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmDeleteFile = async (relPath: string) => {
    if (!selectedWs) return;
    setBusy(true);
    setError(null);
    try {
      const res = await deleteSandboxFile(selectedWs, relPath);
      setFiles(res.files);
      setLastDiff(res.diff);
      setLastDiffSourceLabel(`ลบไฟล์ (${res.snapshot.snapshotId.slice(0, 14)})`);
      setConfirmDeletePath(null);
      if (activeFilePath === relPath) {
        setActiveFilePath(null);
        setEditorContent('');
        setSavedContent('');
        setActiveFileSha('');
      }
      await loadWorkspaceDetails(selectedWs);
      onNotify(`ลบไฟล์ ${relPath} แล้ว (สามารถ Rollback กู้คืนได้จาก Snapshot History)`);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'ลบไฟล์ไม่สำเร็จ';
      setError(msg);
      onNotify(msg);
    } finally {
      setBusy(false);
    }
  };

  const handleViewSnapshotDiff = async (snap: SnapshotManifest) => {
    if (!selectedWs) return;
    if (loadedSnapDiffs?.snapshotId === snap.snapshotId) {
      setLoadedSnapDiffs(null);
      return;
    }
    setLoadingSnapDiffId(snap.snapshotId);
    setError(null);
    try {
      const res = await fetchSnapshotDiff(selectedWs, snap.snapshotId);
      const preferred =
        (activeFilePath && res.diffs.find((d) => d.path === activeFilePath)?.path) ||
        res.diffs[0]?.path ||
        null;
      setLoadedSnapDiffs({
        snapshotId: snap.snapshotId,
        diffs: res.diffs,
        selectedPath: preferred,
      });
      const chosen = res.diffs.find((d) => d.path === preferred) ?? null;
      if (chosen) {
        setLastDiff(chosen);
        setLastDiffSourceLabel(`Snapshot ${snap.snapshotId.slice(0, 14)}`);
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'ไม่พบไฟล์ Diff สำหรับ Snapshot นี้';
      onNotify(msg);
      setError(msg);
    } finally {
      setLoadingSnapDiffId(null);
    }
  };

  const handleExecuteRollback = async (snapshotId: string) => {
    if (!selectedWs) return;
    setBusy(true);
    setError(null);
    try {
      const res = await rollbackSandboxSnapshot(selectedWs, snapshotId);
      setFiles(res.files);
      setConfirmRollbackSnap(null);
      setLoadedSnapDiffs(null);
      await loadWorkspaceDetails(selectedWs);
      if (activeFilePath && res.files.some((f) => f.path === activeFilePath)) {
        const refreshed = await readSandboxFile(selectedWs, activeFilePath);
        setEditorContent(refreshed.file.content);
        setSavedContent(refreshed.file.content);
        setActiveFileSha(refreshed.file.sha256);
      } else {
        setActiveFilePath(null);
        setEditorContent('');
        setSavedContent('');
      }
      setLastDiff(null);
      onNotify(
        `Atomic Rollback สำเร็จ (คืนค่า ${res.restored.length} · ลบ ${res.removed.length} ไฟล์)`,
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Rollback ไม่สำเร็จ';
      setError(msg);
      onNotify(msg);
    } finally {
      setBusy(false);
    }
  };

  const handleSearch = async () => {
    if (!selectedWs) return;
    const q = searchQuery.trim();
    if (!q) {
      setSearchMatches(null);
      return;
    }
    setSearching(true);
    setError(null);
    try {
      const res = await searchSandboxFiles(selectedWs, q);
      setSearchMatches(res.matches);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'ค้นหาข้ามไฟล์ไม่สำเร็จ');
    } finally {
      setSearching(false);
    }
  };

  const handleDiagnose = async () => {
    if (!selectedWs) return;
    setBusy(true);
    setError(null);
    try {
      const report = await diagnoseSandboxWorkspace(selectedWs);
      setDiagnoseReport(report);
      setMobilePane('code');
      onNotify(
        report.ok
          ? `ตรวจโค้ด & Bundle ผ่าน (${report.verifyReport.filesChecked} ไฟล์)`
          : `พบข้อควรแก้ไข ${report.repairProposals.length} รายการ`,
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'ตรวจวิเคราะห์ไม่สำเร็จ';
      setError(msg);
      onNotify(msg);
    } finally {
      setBusy(false);
    }
  };

  const handleExportZipWithVerify = async () => {
    if (!selectedWs) return;
    setBusy(true);
    setZipWarning(null);
    try {
      const verify = await verifySandboxCode(selectedWs);
      const findings = [
        ...verify.syntaxErrors,
        ...verify.dependencyViolations,
        ...verify.secretFindings,
        ...verify.dangerousFindings,
      ];
      if (!verify.ok && findings.length > 0) {
        setZipWarning({
          issues: findings.length,
          messages: findings.slice(0, 5).map((f) => `[${f.rule}] ${f.path}: ${f.message}`),
        });
        onNotify(`ตรวจพบปัญหา ${findings.length} รายการก่อน Export ZIP`);
        return;
      }
      triggerDownload(getSandboxExportZipUrl(selectedWs), `${selectedWs}.zip`);
      onNotify(`ตรวจโค้ดผ่านและเริ่มดาวน์โหลด ${selectedWs}.zip แล้ว`);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'ตรวจสอบก่อน Export ไม่สำเร็จ';
      setError(msg);
      onNotify(msg);
    } finally {
      setBusy(false);
    }
  };

  const handleBuild = async (target: 'web' | 'android') => {
    if (!selectedWs) return;
    setBusy(true);
    try {
      const res = await triggerSandboxBuild(selectedWs, target);
      setBuildFeedback(res);
      setMobilePane('code');
      onNotify(`${res.code}: ${res.message}`);
    } finally {
      setBusy(false);
    }
  };

  const handleCopyPath = async () => {
    if (!activeFilePath) return;
    try {
      await navigator.clipboard.writeText(`${selectedWs}/${activeFilePath}`);
      onNotify(`คัดลอกพาธ ${selectedWs}/${activeFilePath} แล้ว`);
    } catch {
      onNotify('เบราว์เซอร์ไม่อนุญาตให้คัดลอกอัตโนมัติ');
    }
  };

  const renderExplorerPane = () => (
    <div className="h-full overflow-y-auto p-3 space-y-2.5 bg-[#0b111d]">
      <div className="flex items-center justify-between gap-2 text-[11px] font-semibold text-[#cbd5e1]">
        <span>ไฟล์จริง ({files.length})</span>
        <button
          type="button"
          onClick={() => setCreatingFile((prev) => !prev)}
          className="inline-flex items-center gap-1 min-h-[36px] md:min-h-[26px] rounded-md border border-violet-400/35 bg-violet-950/35 px-2.5 md:px-2 py-1 md:py-0.5 text-[11px] md:text-[10.5px] text-violet-200 hover:bg-violet-900/45 cursor-pointer"
        >
          <FilePlus2 className="w-3.5 h-3.5 md:w-3 md:h-3" />
          <span>ไฟล์ใหม่</span>
        </button>
      </div>

      {creatingFile && (
        <div className="rounded-lg border border-violet-400/30 bg-[#080d16] p-2.5 space-y-2 text-xs">
          <input
            value={newFilePath}
            onChange={(e) => setNewFilePath(e.target.value)}
            placeholder="เช่น src/utils.ts"
            className="w-full h-10 md:h-7 rounded bg-[#0c1224] border border-[rgba(148,163,184,0.2)] px-2.5 text-xs md:text-[11px] text-white"
            style={{ fontFamily: 'var(--font-mono)' }}
          />
          <div className="flex gap-2">
            <button
              type="button"
              disabled={busy || !newFilePath.trim()}
              onClick={() => void handleCreateFile()}
              className="min-h-[40px] md:min-h-0 rounded bg-[#6d4aff] px-3 py-1 text-xs md:text-[10.5px] font-semibold text-white disabled:opacity-45 cursor-pointer"
            >
              สร้าง
            </button>
            <button
              type="button"
              onClick={() => setCreatingFile(false)}
              className="min-h-[40px] md:min-h-0 rounded border border-[rgba(148,163,184,0.2)] px-3 py-1 text-xs md:text-[10.5px] text-[#cbd5e1] cursor-pointer"
            >
              ยกเลิก
            </button>
          </div>
        </div>
      )}

      {/* Cross-file Search */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void handleSearch();
        }}
        className="flex gap-1.5"
      >
        <div className="relative flex-1 min-w-0">
          <Search className="w-3.5 h-3.5 md:w-3 md:h-3 text-[#6f7f94] absolute left-2.5 md:left-2 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            type="search"
            value={searchQuery}
            onChange={(e) => {
              setSearchQuery(e.target.value);
              if (!e.target.value.trim()) setSearchMatches(null);
            }}
            placeholder="ค้นหาข้อความข้ามไฟล์..."
            aria-label="ค้นหาข้อความข้ามไฟล์ใน Workspace"
            className="w-full h-10 md:h-7 pl-8 md:pl-7 pr-2 rounded-md bg-[#080d16] border border-[rgba(148,163,184,0.18)] text-xs md:text-[11px] text-white placeholder:text-[#6f7f94]"
          />
        </div>
        <button
          type="submit"
          disabled={searching}
          className="h-10 md:h-7 px-3 md:px-2 rounded-md border border-[rgba(148,163,184,0.2)] bg-[#13192f] text-xs md:text-[10.5px] text-[#dce4ff] cursor-pointer shrink-0"
        >
          {searching ? '...' : 'หา'}
        </button>
      </form>

      {searchMatches !== null && (
        <div className="rounded-lg border border-sky-400/25 bg-[#080d16] p-2 space-y-1.5 text-[11px]">
          <div className="flex items-center justify-between text-sky-200 font-medium">
            <span>ผลการค้นหา ({searchMatches.length})</span>
            <button
              type="button"
              onClick={() => {
                setSearchMatches(null);
                setSearchQuery('');
              }}
              className="text-[10.5px] text-[#8f9bc2] hover:text-white cursor-pointer"
            >
              ล้าง
            </button>
          </div>
          {searchMatches.length === 0 ? (
            <p className="text-[#7f8cb0]">ไม่พบข้อความที่ตรงกัน</p>
          ) : (
            <ul className="max-h-40 overflow-y-auto space-y-1">
              {searchMatches.map((m, idx) => (
                <li key={`${m.path}:${m.line}:${idx}`}>
                  <button
                    type="button"
                    onClick={() => void handleOpenFile(m.path)}
                    className="w-full min-h-[40px] md:min-h-0 text-left rounded px-2 py-1.5 hover:bg-[#131c2c] cursor-pointer"
                  >
                    <p className="text-sky-300 truncate" style={{ fontFamily: 'var(--font-mono)' }}>
                      {m.path}:{m.line}
                    </p>
                    <p className="text-[#9aa7cc] truncate" style={{ fontFamily: 'var(--font-mono)' }}>
                      {m.preview}
                    </p>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      <ul className="space-y-1">
        {files.map((file) => {
          const selected = file.path === activeFilePath;
          return (
            <li key={file.path}>
              <button
                type="button"
                onClick={() => void handleOpenFile(file.path)}
                className={`w-full min-h-[44px] md:min-h-0 text-left px-2.5 py-2 rounded-lg text-xs transition-colors cursor-pointer ${
                  selected
                    ? 'bg-[#6d4aff]/20 border border-[#7c5cff]/45 text-white'
                    : 'border border-transparent text-[#b8c4e0] hover:bg-[#131c2c] hover:text-white'
                }`}
              >
                <div className="flex items-center gap-1.5 min-w-0">
                  <FileCode2 className="w-3.5 h-3.5 shrink-0 text-[#a78bfa]" />
                  <span className="truncate" style={{ fontFamily: 'var(--font-mono)' }}>
                    {file.path}
                  </span>
                </div>
                <p
                  className="text-[10px] text-[#7f8cb0] mt-0.5 pl-5 tabular-nums"
                  style={{ fontFamily: 'var(--font-mono)' }}
                  title={file.sha256}
                >
                  sha:{file.sha256.slice(0, 10)} · {file.bytes}B
                </p>
              </button>
            </li>
          );
        })}
        {files.length === 0 && (
          <li className="text-xs text-[#6f7f94] py-4 text-center">
            ไม่มีไฟล์ใน Workspace นี้
          </li>
        )}
      </ul>
    </div>
  );

  const renderHistoryPane = () => (
    <div className="h-full overflow-y-auto p-3 space-y-2.5 bg-[#0b111d]">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 text-[11px] font-semibold text-[#cbd5e1]">
          <History className="w-3.5 h-3.5 text-[#a78bfa]" />
          <span>Snapshot ({visibleSnapshots.length}/{snapshots.length})</span>
        </div>
        {activeFilePath && (
          <div className="flex items-center rounded-md border border-[rgba(148,163,184,0.2)] bg-[#080d16] p-0.5 text-[10px]">
            <button
              type="button"
              onClick={() => setSnapFilterMode('file')}
              className={`px-2 py-1 rounded cursor-pointer ${
                snapFilterMode === 'file' ? 'bg-[#6d4aff]/30 text-white font-medium' : 'text-[#8796a9]'
              }`}
            >
              ไฟล์นี้ ({matchingSnapshotsCount})
            </button>
            <button
              type="button"
              onClick={() => setSnapFilterMode('all')}
              className={`px-2 py-1 rounded cursor-pointer ${
                snapFilterMode === 'all' ? 'bg-[#6d4aff]/30 text-white font-medium' : 'text-[#8796a9]'
              }`}
            >
              ทั้งหมด
            </button>
          </div>
        )}
      </div>

      {activeFilePath && snapFilterMode === 'file' && (
        <p className="text-[10.5px] text-[#8f9bc2] truncate" style={{ fontFamily: 'var(--font-mono)' }}>
          กรองเฉพาะ: {activeFilePath}
        </p>
      )}

      <ul className="space-y-2">
        {visibleSnapshots.map((snap) => {
          const confirming = confirmRollbackSnap?.snapshotId === snap.snapshotId;
          const isDiffOpen = loadedSnapDiffs?.snapshotId === snap.snapshotId;
          const isDiffLoading = loadingSnapDiffId === snap.snapshotId;
          const touchesActiveFile = activeFilePath
            ? snap.files.some((f) => f.path === activeFilePath)
            : false;

          return (
            <li
              key={snap.snapshotId}
              className={`rounded-lg border p-2.5 space-y-1.5 text-[11px] ${
                touchesActiveFile
                  ? 'border-violet-400/35 bg-[#0e1226]'
                  : 'border-[rgba(148,163,184,0.14)] bg-[#080d16]'
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <p
                  className="font-semibold text-[#e2e8ff] truncate"
                  style={{ fontFamily: 'var(--font-mono)' }}
                >
                  {snap.snapshotId}
                </p>
                {touchesActiveFile && (
                  <span className="shrink-0 rounded bg-violet-500/20 px-1.5 py-0.5 text-[9.5px] text-violet-200">
                    ไฟล์นี้
                  </span>
                )}
              </div>
              <p className="text-[#9aa7cc] break-words">เหตุผล: {snap.reason}</p>
              <p
                className="text-[10px] text-[#7f8cb0] truncate"
                style={{ fontFamily: 'var(--font-mono)' }}
                title={snap.manifestSha256}
              >
                manifest: {snap.manifestSha256.slice(0, 14)}… ({snap.files.length} ไฟล์)
              </p>
              <p className="text-[10px] text-[#6f7f94]">
                {new Date(snap.createdAt).toLocaleString('th-TH')}
              </p>

              <div className="flex flex-wrap gap-1.5 pt-0.5">
                <button
                  type="button"
                  disabled={isDiffLoading}
                  onClick={() => void handleViewSnapshotDiff(snap)}
                  className={`inline-flex items-center gap-1 min-h-[38px] md:min-h-[26px] rounded-md border px-2.5 md:px-2 py-1 text-[11px] md:text-[10.5px] font-medium cursor-pointer disabled:opacity-45 ${
                    isDiffOpen
                      ? 'border-violet-400/60 bg-violet-900/45 text-white'
                      : 'border-sky-400/35 bg-sky-950/30 text-sky-200 hover:bg-sky-900/45'
                  }`}
                >
                  <FileDiff className="w-3.5 h-3.5 md:w-3 md:h-3" />
                  <span>{isDiffLoading ? 'กำลังโหลด...' : isDiffOpen ? 'ซ่อน Diff' : 'ดู Diff'}</span>
                </button>

                {!confirming && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => setConfirmRollbackSnap(snap)}
                    className="inline-flex items-center gap-1 min-h-[38px] md:min-h-[26px] rounded-md border border-amber-400/35 bg-amber-950/35 px-2.5 md:px-2 py-1 text-[11px] md:text-[10.5px] font-medium text-amber-200 hover:bg-amber-900/45 disabled:opacity-45 cursor-pointer"
                  >
                    <RotateCcw className="w-3.5 h-3.5 md:w-3 md:h-3" />
                    <span>Rollback</span>
                  </button>
                )}
              </div>

              {isDiffOpen && loadedSnapDiffs && (
                <div className="mt-1.5 rounded-lg border border-violet-400/30 bg-[#050812] overflow-hidden space-y-1.5 p-2">
                  {loadedSnapDiffs.diffs.length === 0 ? (
                    <p className="text-[10.5px] text-[#8f9bc2]">ไม่มีข้อมูล Diff ใน Snapshot นี้</p>
                  ) : (
                    <>
                      {loadedSnapDiffs.diffs.length > 1 && (
                        <select
                          value={loadedSnapDiffs.selectedPath ?? ''}
                          onChange={(e) => {
                            const nextPath = e.target.value;
                            setLoadedSnapDiffs((prev) =>
                              prev ? { ...prev, selectedPath: nextPath } : null,
                            );
                            const chosen = loadedSnapDiffs.diffs.find((d) => d.path === nextPath);
                            if (chosen) {
                              setLastDiff(chosen);
                              setLastDiffSourceLabel(`Snapshot ${snap.snapshotId.slice(0, 14)}`);
                            }
                          }}
                          aria-label="เลือกไฟล์ใน Diff ของ Snapshot"
                          className="w-full h-9 md:h-7 rounded border border-[rgba(148,163,184,0.22)] bg-[#0b111d] px-2 text-[10.5px] text-white"
                          style={{ fontFamily: 'var(--font-mono)' }}
                        >
                          {loadedSnapDiffs.diffs.map((d) => (
                            <option key={d.path} value={d.path}>
                              [{d.action}] {d.path}
                            </option>
                          ))}
                        </select>
                      )}
                      {(() => {
                        const selectedDiff =
                          loadedSnapDiffs.diffs.find(
                            (d) => d.path === loadedSnapDiffs.selectedPath,
                          ) ?? loadedSnapDiffs.diffs[0];
                        if (!selectedDiff) return null;
                        return (
                          <div className="space-y-1">
                            <p
                              className="text-[10px] text-violet-200 truncate"
                              style={{ fontFamily: 'var(--font-mono)' }}
                            >
                              {selectedDiff.path} ({selectedDiff.action})
                            </p>
                            <UnifiedDiffView diff={selectedDiff.unifiedDiff} maxHeightClass="max-h-52" />
                          </div>
                        );
                      })()}
                    </>
                  )}
                </div>
              )}

              {confirming && (
                <div className="rounded border border-amber-400/40 bg-amber-950/40 p-2 space-y-2 text-[11px] text-amber-100">
                  <p>ยืนยันย้อนกลับ {snap.files.length} ไฟล์ ไปที่ Snapshot นี้?</p>
                  <div className="flex gap-1.5">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleExecuteRollback(snap.snapshotId)}
                      className="min-h-[38px] md:min-h-0 rounded bg-amber-500 px-3 py-1 text-[11px] md:text-[10px] font-semibold text-[#111] cursor-pointer"
                    >
                      ยืนยัน Rollback
                    </button>
                    <button
                      type="button"
                      onClick={() => setConfirmRollbackSnap(null)}
                      className="min-h-[38px] md:min-h-0 rounded border border-[rgba(148,163,184,0.25)] px-3 py-1 text-[11px] md:text-[10px] text-[#e2e8ff] cursor-pointer"
                    >
                      ยกเลิก
                    </button>
                  </div>
                </div>
              )}
            </li>
          );
        })}
        {visibleSnapshots.length === 0 && (
          <li className="text-xs text-[#6f7f94] py-4 text-center">
            {snapFilterMode === 'file'
              ? 'ยังไม่มี Snapshot ที่แตะไฟล์นี้ (สลับเป็น "ทั้งหมด" เพื่อดูรายการอื่น)'
              : 'ยังไม่มี Snapshot'}
          </li>
        )}
      </ul>
    </div>
  );

  return (
    <div className="flex flex-col flex-1 min-h-0 overflow-hidden bg-[#080d16]">
      {showPreview && selectedWs && (
        <SandboxPreviewModal
          workspaceId={selectedWs}
          onClose={() => setShowPreview(false)}
          onOpenFile={(relPath) => void handleOpenFile(relPath)}
        />
      )}

      {/* Dev-host persistence disclosure banner */}
      {storage && !storage.workspaceRootConfigured && (
        <div className="px-3 sm:px-4 py-2 bg-[#1e151a] border-b border-amber-400/25 flex items-start gap-2 text-[11px] text-amber-200 shrink-0">
          <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5 text-amber-300" />
          <p className="leading-snug">
            <strong>พื้นที่พัฒนา (ข้อมูลอาจไม่ถาวร):</strong>{' '}
            {storage.persistentWarning ??
              'ยังไม่ได้ตั้งค่า DATA_DIR หรือ ZYRQUEN_WORKSPACE_ROOT บนโฮสต์ถาวร'}
          </p>
        </div>
      )}

      {/* Unified Workflow Strip: Chat -> Files -> Preview -> Terminal (honest BLOCKED status) */}
      <div className="px-3 sm:px-4 py-1.5 bg-[#090e19] border-b border-[rgba(148,163,184,0.12)] flex flex-col gap-1.5 shrink-0">
        <div className="flex items-center gap-1.5 overflow-x-auto pb-0.5">
          {onOpenChat && (
            <button
              type="button"
              onClick={onOpenChat}
              className="inline-flex items-center gap-1.5 min-h-[38px] md:min-h-[28px] px-2.5 rounded-lg border border-[rgba(148,163,184,0.2)] bg-[#0e1522] text-[11px] font-medium text-[#cbd5e1] hover:text-white hover:border-[#7c5cff]/50 whitespace-nowrap shrink-0 cursor-pointer"
            >
              <MessageSquare className="w-3.5 h-3.5 text-[#a78bfa]" />
              <span>แชท Agent</span>
            </button>
          )}
          <span className="text-[#4b5a73] text-[11px] shrink-0" aria-hidden="true">→</span>
          <span className="inline-flex items-center gap-1 min-h-[38px] md:min-h-[28px] px-2.5 rounded-lg border border-violet-400/40 bg-violet-950/35 text-[11px] font-semibold text-white whitespace-nowrap shrink-0">
            <FileCode2 className="w-3.5 h-3.5 text-[#a78bfa]" />
            <span>Workspace</span>
          </span>
          {selectedWs && (
            <>
              <span className="text-[#4b5a73] text-[11px] shrink-0" aria-hidden="true">→</span>
              <button
                type="button"
                disabled={busy}
                onClick={() => setShowPreview(true)}
                className="inline-flex items-center gap-1 min-h-[38px] md:min-h-[28px] px-2.5 rounded-lg border border-sky-400/40 bg-sky-950/35 text-[11px] font-medium text-sky-200 hover:bg-sky-900/45 whitespace-nowrap shrink-0 cursor-pointer"
              >
                <Eye className="w-3.5 h-3.5" />
                <span>Preview</span>
              </button>
            </>
          )}
          <span className="text-[#4b5a73] text-[11px] shrink-0" aria-hidden="true">→</span>
          <div className="inline-flex items-center gap-1 shrink-0">
            {onOpenTerminal && (
              <button
                type="button"
                onClick={onOpenTerminal}
                className={`inline-flex items-center gap-1.5 min-h-[38px] md:min-h-[28px] px-2.5 rounded-lg border text-[11px] font-medium whitespace-nowrap cursor-pointer ${
                  workerReady
                    ? 'border-emerald-400/40 bg-emerald-950/35 text-emerald-200'
                    : 'border-amber-400/40 bg-amber-950/35 text-amber-200 hover:bg-amber-900/45'
                }`}
              >
                <TerminalSquare className="w-3.5 h-3.5" />
                <span>
                  {workerStatus === null
                    ? 'Terminal (กำลังตรวจ...)'
                    : workerReady
                      ? 'Terminal (พร้อม)'
                      : `Terminal · BLOCKED (${workerBlockerCount})`}
                </span>
              </button>
            )}
            {workerStatus && !workerReady && (
              <button
                type="button"
                onClick={() => setShowWorkerBlockers((prev) => !prev)}
                className="inline-flex items-center justify-center min-h-[38px] min-w-[34px] md:min-h-[28px] md:min-w-[26px] rounded-lg border border-amber-400/35 bg-amber-950/30 text-amber-200 cursor-pointer"
                aria-label="แสดงรายละเอียดสถานะ BLOCKED ของ Terminal"
                title="แสดงสาเหตุที่ Terminal/Worker ยัง BLOCKED"
              >
                {showWorkerBlockers ? (
                  <ChevronUp className="w-3.5 h-3.5" />
                ) : (
                  <ChevronDown className="w-3.5 h-3.5" />
                )}
              </button>
            )}
          </div>
        </div>

        {showWorkerBlockers && workerStatus && !workerReady && (
          <div className="rounded-lg border border-amber-400/30 bg-[#18121a] px-2.5 py-2 text-[10.5px] text-amber-100 space-y-1">
            <p className="font-semibold text-amber-200">
              Worker Execution: {workerStatus.execution} (executionAllowed={String(workerStatus.executionAllowed)})
            </p>
            <p className="text-amber-200/85 break-words" style={{ fontFamily: 'var(--font-mono)' }}>
              {workerStatus.blockers.join(', ')}
            </p>
          </div>
        )}
      </div>

      {/* Workspace Selector & Action Toolbar */}
      <div className="px-3 sm:px-4 py-2 bg-[#0b111d] border-b border-[rgba(148,163,184,0.12)] flex flex-col sm:flex-row sm:flex-wrap sm:items-center gap-2 shrink-0">
        <div className="flex items-center gap-1.5 min-w-0">
          <FolderGit2 className="w-4 h-4 text-[#a78bfa] shrink-0" />
          <select
            value={selectedWs}
            onChange={(e) => void handleSelectWorkspace(e.target.value)}
            aria-label="เลือก Sandbox Workspace"
            className="flex-1 sm:flex-none min-w-0 h-10 md:h-8 px-2.5 rounded-lg bg-[#0e1522] border border-[rgba(148,163,184,0.2)] text-xs font-medium text-[#edf2f7] focus:border-[#7c5cff] focus:outline-none sm:max-w-[230px]"
          >
            {workspaces.length === 0 ? (
              <option value="">ยังไม่มี Sandbox Workspace</option>
            ) : (
              workspaces.map((ws) => (
                <option key={ws.workspaceId} value={ws.workspaceId}>
                  {ws.workspaceId} ({ws.fileCount} ไฟล์)
                </option>
              ))
            )}
          </select>
          <button
            type="button"
            onClick={() => setCreatingWs((prev) => !prev)}
            className="inline-flex items-center gap-1 h-10 md:h-8 px-2.5 md:px-2 rounded-lg border border-violet-400/35 bg-violet-950/30 text-[11px] text-violet-200 hover:bg-violet-900/45 shrink-0 cursor-pointer"
            title="สร้างโปรเจกต์ Workspace ใหม่"
          >
            <FolderPlus className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">โปรเจกต์ใหม่</span>
          </button>
          <button
            type="button"
            onClick={() => void refreshAll(selectedWs)}
            disabled={loading || busy}
            className="inline-flex items-center justify-center h-10 w-10 md:h-8 md:w-8 rounded-lg border border-[rgba(148,163,184,0.2)] bg-[#0e1522] text-[#cbd5e1] hover:text-white disabled:opacity-45 shrink-0 cursor-pointer"
            aria-label="รีเฟรชรายการ Workspace"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          </button>
        </div>

        {selectedWs && (
          <div className="flex items-center gap-1.5 overflow-x-auto pb-0.5 sm:pb-0 sm:ml-auto">
            <button
              type="button"
              disabled={busy}
              onClick={() => setShowPreview(true)}
              className="inline-flex items-center gap-1 h-10 md:h-8 px-2.5 rounded-lg border border-sky-400/45 bg-sky-950/45 text-[11px] font-semibold text-sky-200 hover:bg-sky-900/55 disabled:opacity-45 whitespace-nowrap shrink-0 cursor-pointer"
            >
              <Eye className="w-3.5 h-3.5" />
              <span>Live Preview</span>
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleDiagnose()}
              className="inline-flex items-center gap-1 h-10 md:h-8 px-2.5 rounded-lg border border-violet-400/35 bg-violet-950/35 text-[11px] font-medium text-violet-200 hover:bg-violet-900/45 disabled:opacity-45 whitespace-nowrap shrink-0 cursor-pointer"
            >
              <ScanSearch className="w-3.5 h-3.5" />
              <span>ตรวจ &amp; ซ่อม</span>
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleExportZipWithVerify()}
              className="inline-flex items-center gap-1 h-10 md:h-8 px-2.5 rounded-lg border border-emerald-400/35 bg-emerald-950/35 text-[11px] font-medium text-emerald-200 hover:bg-emerald-900/45 disabled:opacity-45 whitespace-nowrap shrink-0 cursor-pointer"
            >
              <Download className="w-3.5 h-3.5" />
              <span>ZIP</span>
            </button>
            <a
              href={getSandboxExportShaUrl(selectedWs)}
              download={`${selectedWs}.zip.sha256`}
              className="inline-flex items-center h-10 md:h-8 px-2.5 md:px-2 rounded-lg border border-[rgba(148,163,184,0.2)] bg-[#0e1522] text-[11px] font-medium text-[#cbd5e1] hover:text-white whitespace-nowrap shrink-0"
            >
              .sha256
            </a>
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleBuild('web')}
              className="inline-flex items-center gap-1 h-10 md:h-8 px-2.5 rounded-lg border border-[rgba(148,163,184,0.2)] bg-[#0e1522] text-[11px] font-medium text-[#cbd5e1] hover:text-white disabled:opacity-45 whitespace-nowrap shrink-0 cursor-pointer"
            >
              <Hammer className="w-3.5 h-3.5" />
              <span>Web Build</span>
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleBuild('android')}
              className="inline-flex items-center gap-1 h-10 md:h-8 px-2.5 rounded-lg border border-[rgba(148,163,184,0.2)] bg-[#0e1522] text-[11px] font-medium text-[#cbd5e1] hover:text-white disabled:opacity-45 whitespace-nowrap shrink-0 cursor-pointer"
            >
              <Smartphone className="w-3.5 h-3.5" />
              <span>APK</span>
            </button>
            {/* Tablet / Landscape toggle for Snapshot History column */}
            <button
              type="button"
              onClick={() => setTabletHistoryOpen((prev) => !prev)}
              className={`hidden md:inline-flex lg:hidden items-center gap-1 h-8 px-2.5 rounded-lg border text-[11px] font-medium whitespace-nowrap shrink-0 cursor-pointer ${
                tabletHistoryOpen
                  ? 'border-violet-400/50 bg-violet-950/45 text-white'
                  : 'border-[rgba(148,163,184,0.2)] bg-[#0e1522] text-[#cbd5e1]'
              }`}
            >
              <History className="w-3.5 h-3.5" />
              <span>ประวัติ ({snapshots.length})</span>
            </button>
          </div>
        )}
      </div>

      {/* Inline New Workspace Bar */}
      {creatingWs && (
        <div className="px-3 sm:px-4 py-2 bg-[#0f1629] border-b border-violet-400/25 flex flex-wrap items-center gap-2 text-xs shrink-0">
          <input
            value={newWsId}
            onChange={(e) => setNewWsId(e.target.value)}
            placeholder="ชื่อ Workspace (เช่น booking-app-web)"
            className="h-10 md:h-8 flex-1 min-w-[180px] max-w-sm rounded-lg border border-[rgba(148,163,184,0.22)] bg-[#080d16] px-2.5 text-white"
            style={{ fontFamily: 'var(--font-mono)' }}
          />
          <button
            type="button"
            disabled={busy || !newWsId.trim()}
            onClick={() => void handleCreateWorkspace()}
            className="h-10 md:h-8 px-3 rounded-lg bg-[#6d4aff] text-white font-semibold disabled:opacity-45 cursor-pointer"
          >
            สร้าง Workspace
          </button>
          <button
            type="button"
            onClick={() => setCreatingWs(false)}
            className="h-10 md:h-8 px-3 rounded-lg border border-[rgba(148,163,184,0.2)] text-[#cbd5e1] cursor-pointer"
          >
            ยกเลิก
          </button>
        </div>
      )}

      {/* Auto-Verify ZIP Warning */}
      {zipWarning && selectedWs && (
        <div className="mx-3 sm:mx-4 mt-2 rounded-xl border border-amber-400/40 bg-amber-950/35 p-3 space-y-1.5 text-xs text-amber-100 shrink-0">
          <p className="font-semibold">
            ตรวจโค้ดก่อน Export ZIP พบปัญหา {zipWarning.issues} รายการ:
          </p>
          {zipWarning.messages.map((m, i) => (
            <p key={i} className="text-[11px] break-words" style={{ fontFamily: 'var(--font-mono)' }}>
              • {m}
            </p>
          ))}
          <div className="flex flex-wrap gap-2 pt-1">
            <button
              type="button"
              onClick={() => {
                setZipWarning(null);
                triggerDownload(getSandboxExportZipUrl(selectedWs), `${selectedWs}.zip`);
              }}
              className="min-h-[40px] md:min-h-0 rounded-lg bg-amber-500 px-3 py-1.5 text-[11px] font-semibold text-[#111] cursor-pointer"
            >
              ยอมรับและดาวน์โหลด ZIP ต่อ
            </button>
            <button
              type="button"
              onClick={() => setZipWarning(null)}
              className="min-h-[40px] md:min-h-0 rounded-lg border border-[rgba(148,163,184,0.25)] px-3 py-1.5 text-[11px] text-[#e2e8ff] cursor-pointer"
            >
              ยกเลิกเพื่อแก้โค้ดก่อน
            </button>
          </div>
        </div>
      )}

      {error && (
        <div className="mx-3 sm:mx-4 mt-2 rounded-lg border border-red-400/35 bg-red-950/30 px-3 py-2 text-xs text-red-200 shrink-0">
          {error}
        </div>
      )}

      {workspaces.length === 0 ? (
        <div className="flex-1 flex flex-col items-center justify-center p-8 text-center space-y-3">
          <FolderGit2 className="w-8 h-8 text-[#6f7f94]" />
          <p className="text-sm font-medium text-[#edf2f7]">
            ยังไม่มีไฟล์จริงใน Sandbox Workspace
          </p>
          <p className="text-xs text-[#8796a9] max-w-md">
            ไปที่หน้า เวิร์กโฟลว์ Agent แล้วสั่งสร้างแอป (เช่น &ldquo;สร้างแอปรายรับรายจ่าย&rdquo; หรือ
            &ldquo;สร้างแอปจัดการสินค้า&rdquo;) จากนั้นกดปุ่ม ApprovalGate เพื่อสร้างไฟล์จริง
          </p>
          {onOpenChat && (
            <button
              type="button"
              onClick={onOpenChat}
              className="inline-flex items-center gap-1.5 min-h-[42px] px-4 rounded-lg bg-[#6d4aff] text-white text-xs font-semibold cursor-pointer"
            >
              <MessageSquare className="w-4 h-4" />
              <span>ไปหน้าแชท Agent</span>
            </button>
          )}
        </div>
      ) : (
        <>
          {/* Android Portrait Pane Switcher (< md) */}
          <div className="md:hidden grid grid-cols-3 gap-1 p-1.5 bg-[#0b111d] border-b border-[rgba(148,163,184,0.14)] shrink-0">
            <button
              type="button"
              onClick={() => setMobilePane('files')}
              className={`min-h-[42px] rounded-lg text-xs font-medium cursor-pointer flex items-center justify-center gap-1 ${
                mobilePane === 'files'
                  ? 'bg-[#6d4aff]/25 border border-[#7c5cff]/50 text-white'
                  : 'border border-transparent text-[#8796a9]'
              }`}
            >
              <FileCode2 className="w-3.5 h-3.5" />
              <span>ไฟล์ ({files.length})</span>
            </button>
            <button
              type="button"
              onClick={() => setMobilePane('code')}
              className={`min-h-[42px] rounded-lg text-xs font-medium cursor-pointer flex items-center justify-center gap-1 ${
                mobilePane === 'code'
                  ? 'bg-[#6d4aff]/25 border border-[#7c5cff]/50 text-white'
                  : 'border border-transparent text-[#8796a9]'
              }`}
            >
              <span>โค้ด{isDirty ? ' •' : ''}</span>
            </button>
            <button
              type="button"
              onClick={() => setMobilePane('history')}
              className={`min-h-[42px] rounded-lg text-xs font-medium cursor-pointer flex items-center justify-center gap-1 ${
                mobilePane === 'history'
                  ? 'bg-[#6d4aff]/25 border border-[#7c5cff]/50 text-white'
                  : 'border border-transparent text-[#8796a9]'
              }`}
            >
              <History className="w-3.5 h-3.5" />
              <span>ประวัติ ({snapshots.length})</span>
            </button>
          </div>

          {/* Responsive Panes:
              - Portrait (< md): single active pane full-height
              - Landscape / Tablet (md..lg): split Explorer + Code, toggleable History overlay/column
              - Desktop (lg+): full 3-column layout */}
          <div className="relative flex-1 min-h-0 overflow-hidden grid grid-cols-1 md:grid-cols-[235px_minmax(0,1fr)] lg:grid-cols-[265px_minmax(0,1fr)_300px]">
            {/* Column 1: File Explorer */}
            <div
              className={`min-h-0 overflow-hidden border-r border-[rgba(148,163,184,0.12)] ${
                mobilePane === 'files' ? 'block' : 'hidden md:block'
              }`}
            >
              {renderExplorerPane()}
            </div>

            {/* Column 2: Code Editor + Diagnose/Build/Diff Output */}
            <div
              className={`min-h-0 overflow-y-auto p-3 sm:p-4 space-y-3 flex-col ${
                mobilePane === 'code' ? 'flex' : 'hidden md:flex'
              }`}
            >
              {diagnoseReport && (
                <div
                  className={`rounded-xl border p-3 text-xs space-y-1.5 ${
                    diagnoseReport.ok
                      ? 'border-emerald-400/35 bg-emerald-950/25 text-emerald-200'
                      : 'border-red-400/35 bg-red-950/25 text-red-200'
                  }`}
                >
                  <p className="font-semibold flex items-center gap-1.5">
                    <CheckCircle2 className="w-3.5 h-3.5 shrink-0" />
                    <span>
                      {diagnoseReport.ok ? 'PASS: พร้อม Preview & Export' : 'พบข้อควรแก้ไข'} ·{' '}
                      {diagnoseReport.verifyReport.filesChecked} ไฟล์ ({diagnoseReport.verifyReport.parserBackend}) ·
                      previewReady={String(diagnoseReport.previewReady)}
                    </span>
                  </p>
                  <p className="text-[10.5px]" style={{ fontFamily: 'var(--font-mono)' }}>
                    syntax:{diagnoseReport.verifyReport.syntaxErrors.length} · deps:
                    {diagnoseReport.verifyReport.dependencyViolations.length} · secrets:
                    {diagnoseReport.verifyReport.secretFindings.length} · dangerous:
                    {diagnoseReport.verifyReport.dangerousFindings.length}
                  </p>
                  {diagnoseReport.repairProposals.map((p) => (
                    <div key={p.id} className="rounded-lg bg-[#090d1a]/75 p-2 space-y-0.5 text-[11px] text-amber-100">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold flex items-center gap-1" style={{ fontFamily: 'var(--font-mono)' }}>
                          <Wrench className="w-3 h-3 text-amber-300" />
                          [{p.rule}] {p.path}
                        </span>
                        {!p.path.endsWith('/') && (
                          <button
                            type="button"
                            onClick={() => void handleOpenFile(p.path)}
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
                <div className="rounded-xl border border-amber-400/30 bg-[#19131c] p-3 text-xs space-y-1">
                  <p className="font-semibold text-amber-200 flex items-center gap-1.5">
                    <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
                    <span>
                      {buildFeedback.code}: {buildFeedback.message}
                    </span>
                  </p>
                  {buildFeedback.blockers.length > 0 && (
                    <p
                      className="text-[10.5px] text-amber-200/80 break-words"
                      style={{ fontFamily: 'var(--font-mono)' }}
                    >
                      {buildFeedback.blockers.join(', ')}
                    </p>
                  )}
                </div>
              )}

              {activeFilePath ? (
                <div className="flex flex-col flex-1 min-h-[260px] rounded-xl border border-[rgba(148,163,184,0.16)] bg-[#0b111d] overflow-hidden">
                  <div className="px-3 py-2 border-b border-[rgba(148,163,184,0.12)] flex flex-wrap items-center justify-between gap-2">
                    <div className="min-w-0 flex-1">
                      <p
                        className="text-xs font-semibold text-white truncate"
                        style={{ fontFamily: 'var(--font-mono)' }}
                      >
                        {activeFilePath}{' '}
                        {isDirty && <span className="text-amber-300">• ยังไม่บันทึก</span>}
                      </p>
                      <p
                        className="text-[10px] text-[#7f8cb0] truncate"
                        style={{ fontFamily: 'var(--font-mono)' }}
                        title={activeFileSha}
                      >
                        sha256: {activeFileSha}
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                      <button
                        type="button"
                        onClick={() => setWordWrap((prev) => !prev)}
                        className={`inline-flex items-center gap-1 h-9 md:h-8 px-2 rounded-lg border text-[11px] cursor-pointer ${
                          wordWrap
                            ? 'border-sky-400/40 bg-sky-950/35 text-sky-200'
                            : 'border-[rgba(148,163,184,0.2)] bg-[#0e1522] text-[#9aa7b8]'
                        }`}
                        title="สลับการตัดบรรทัด"
                        aria-pressed={wordWrap}
                      >
                        <WrapText className="w-3.5 h-3.5" />
                        <span className="hidden sm:inline">ตัดบรรทัด</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleCopyPath()}
                        className="inline-flex items-center justify-center h-9 w-9 md:h-8 md:w-8 rounded-lg border border-[rgba(148,163,184,0.2)] bg-[#0e1522] text-[#9aa7b8] hover:text-white cursor-pointer"
                        title="คัดลอกพาธไฟล์"
                        aria-label="คัดลอกพาธไฟล์"
                      >
                        <Copy className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setSnapFilterMode('file');
                          setMobilePane('history');
                          setTabletHistoryOpen(true);
                        }}
                        className="lg:hidden inline-flex items-center gap-1 h-9 md:h-8 px-2 rounded-lg border border-violet-400/35 bg-violet-950/35 text-[11px] text-violet-200 cursor-pointer"
                        title="ดู Snapshot และ Diff ของไฟล์นี้"
                      >
                        <History className="w-3.5 h-3.5" />
                        <span>({matchingSnapshotsCount})</span>
                      </button>
                      <button
                        type="button"
                        disabled={busy || !isDirty}
                        onClick={() => void handleSave()}
                        className="inline-flex items-center gap-1.5 h-9 md:h-8 px-3 rounded-lg bg-gradient-to-r from-[#7c4dff] to-[#5b4ce8] text-xs font-semibold text-white hover:brightness-110 disabled:opacity-45 cursor-pointer"
                      >
                        <Save className="w-3.5 h-3.5" />
                        <span>บันทึก</span>
                      </button>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => setConfirmDeletePath(activeFilePath)}
                        className="inline-flex items-center gap-1 h-9 md:h-8 px-2.5 rounded-lg border border-red-400/35 bg-red-950/30 text-xs text-red-200 hover:bg-red-900/45 disabled:opacity-45 cursor-pointer"
                        aria-label={`ลบไฟล์ ${activeFilePath}`}
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                        <span className="hidden sm:inline">ลบ</span>
                      </button>
                    </div>
                  </div>

                  {confirmDeletePath === activeFilePath && (
                    <div className="px-3 py-2 bg-red-950/40 border-b border-red-400/30 flex flex-wrap items-center justify-between gap-2 text-xs text-red-100">
                      <span>
                        ยืนยันลบ <strong style={{ fontFamily: 'var(--font-mono)' }}>{activeFilePath}</strong> ? (จะเก็บ Snapshot ก่อนลบเพื่อกู้คืนได้)
                      </span>
                      <div className="flex gap-1.5">
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handleConfirmDeleteFile(activeFilePath)}
                          className="min-h-[38px] md:min-h-0 rounded bg-red-500 px-3 py-1 text-[11px] font-semibold text-white cursor-pointer"
                        >
                          ยืนยันลบ
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmDeletePath(null)}
                          className="min-h-[38px] md:min-h-0 rounded border border-[rgba(148,163,184,0.25)] px-3 py-1 text-[11px] text-[#e2e8ff] cursor-pointer"
                        >
                          ยกเลิก
                        </button>
                      </div>
                    </div>
                  )}

                  <textarea
                    value={editorContent}
                    onChange={(e) => setEditorContent(e.target.value)}
                    wrap={wordWrap ? 'soft' : 'off'}
                    spellCheck={false}
                    className={`flex-1 min-h-[240px] w-full p-3 bg-[#050812] text-xs text-[#e2e8ff] leading-relaxed focus:outline-none resize-y ${
                      wordWrap ? 'whitespace-pre-wrap break-words' : 'whitespace-pre overflow-x-auto'
                    }`}
                    style={{ fontFamily: 'var(--font-mono)' }}
                    aria-label={`แก้ไขไฟล์ ${activeFilePath}`}
                  />

                  {/* Status Bar: line count / bytes / SHA-256 */}
                  <div
                    className="px-3 py-1.5 bg-[#090e19] border-t border-[rgba(148,163,184,0.12)] flex flex-wrap items-center justify-between gap-2 text-[10.5px] text-[#8f9bc2] tabular-nums"
                    style={{ fontFamily: 'var(--font-mono)' }}
                  >
                    <div className="flex items-center gap-3">
                      <span>{lineCount.toLocaleString()} บรรทัด</span>
                      <span>{editorBytes.toLocaleString()} B</span>
                      <span>{wordWrap ? 'wrap:on' : 'wrap:off'}</span>
                    </div>
                    <span className="truncate" title={activeFileSha}>
                      sha:{activeFileSha.slice(0, 16)}…
                    </span>
                  </div>
                </div>
              ) : (
                <div className="rounded-xl border border-[rgba(148,163,184,0.14)] bg-[#0b111d] p-8 text-center text-xs text-[#8796a9] space-y-2">
                  <p>
                    เลือกไฟล์เพื่อเปิดดู แก้ไข ลบ หรือกดปุ่ม Live Preview เพื่อทดสอบแอปใน iframe ที่แยก Sandbox
                  </p>
                  <button
                    type="button"
                    onClick={() => setMobilePane('files')}
                    className="md:hidden inline-flex items-center gap-1.5 min-h-[40px] px-4 rounded-lg border border-violet-400/40 bg-violet-950/35 text-violet-200 cursor-pointer"
                  >
                    <FileCode2 className="w-4 h-4" />
                    <span>ไปเลือกไฟล์</span>
                  </button>
                </div>
              )}

              {lastDiff && (
                <div className="rounded-xl border border-violet-400/30 bg-[#0b111d] overflow-hidden">
                  <div className="px-3 py-2 border-b border-[rgba(148,163,184,0.12)] flex flex-wrap items-center justify-between gap-2 text-xs">
                    <span className="font-semibold text-violet-200" style={{ fontFamily: 'var(--font-mono)' }}>
                      {lastDiffSourceLabel}: {lastDiff.path} ({lastDiff.action})
                    </span>
                    <span className="text-[10px] text-[#8f9bc2]" style={{ fontFamily: 'var(--font-mono)' }}>
                      {lastDiff.beforeSha256?.slice(0, 8) ?? 'null'} →{' '}
                      {lastDiff.afterSha256?.slice(0, 8) ?? 'null'}
                    </span>
                  </div>
                  <UnifiedDiffView diff={lastDiff.unifiedDiff} maxHeightClass="max-h-60" />
                </div>
              )}
            </div>

            {/* Column 3: Snapshot History & Contextual Diff (Desktop always visible; Mobile tab; Tablet overlay) */}
            <div
              className={`min-h-0 overflow-hidden border-l border-[rgba(148,163,184,0.12)] ${
                mobilePane === 'history'
                  ? 'block'
                  : 'hidden lg:block'
              }`}
            >
              {renderHistoryPane()}
            </div>

            {/* Tablet / Landscape slide-over drawer for History */}
            {tabletHistoryOpen && (
              <div className="hidden md:flex lg:hidden absolute inset-y-0 right-0 z-20 w-[310px] max-w-[85%] flex-col bg-[#0b111d] border-l border-[rgba(148,163,184,0.2)] shadow-2xl">
                <div className="px-3 py-2 border-b border-[rgba(148,163,184,0.14)] flex items-center justify-between">
                  <span className="text-xs font-semibold text-white">Snapshot &amp; Diff</span>
                  <button
                    type="button"
                    onClick={() => setTabletHistoryOpen(false)}
                    className="h-8 px-2.5 rounded-md border border-[rgba(148,163,184,0.2)] text-[11px] text-[#cbd5e1] cursor-pointer"
                  >
                    ปิด
                  </button>
                </div>
                <div className="flex-1 min-h-0 overflow-hidden">{renderHistoryPane()}</div>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
