import { useEffect, useMemo, useState } from 'react';
import {
  Activity,
  Check,
  Copy,
  Download,
  FileCode2,
  FilePlus2,
  FileSpreadsheet,
  FileText,
  Folder,
  ListChecks,
  PanelLeft,
  PanelRight,
  Plus,
  Search,
  TerminalSquare,
  Trash2,
  Wrench,
} from 'lucide-react';
import { SandboxWorkspacePanel } from '../components/workspace/SandboxWorkspacePanel';
import { LiveTerminalTab } from '../components/workspace/LiveTerminalTab';
import type {
  ActivityEntry,
  ChecklistItem,
  FileFolder,
  FileFormat,
  Project,
  ProjectStatus,
  WorkspaceFile,
} from '../types/zyrquen';
import {
  createId,
  formatBytes,
  formatThaiDateTime,
  getFolderLabel,
  getProjectStatusLabel,
  getTextStats,
  parseCsvRows,
  triggerFileDownload,
} from '../utils/formatters';

interface WorkspaceViewProps {
  projects: Project[];
  activeProjectId: string | null;
  files: WorkspaceFile[];
  activities: ActivityEntry[];
  onSelectProject: (projectId: string) => void;
  onUpdateProject: (projectId: string, patch: Partial<Pick<Project, 'name' | 'description' | 'status'>>) => void;
  onCreateProject: () => void;
  onCreateFile: (projectId: string, name: string, folder: FileFolder, format: FileFormat) => WorkspaceFile;
  onUpdateFile: (fileId: string, patch: Partial<Pick<WorkspaceFile, 'name' | 'content' | 'checklist' | 'sizeBytes'>>) => void;
  onDuplicateFile: (file: WorkspaceFile) => WorkspaceFile;
  onRequestDeleteFile: (file: WorkspaceFile) => void;
  onRecordActivity: (title: string, detail: string, category: ActivityEntry['category'], projectId?: string) => void;
  onNotify: (message: string) => void;
  externalSelectedFileId?: string | null;
  externalActiveFolder?: FileFolder | null;
  onSelectedFileChange?: (fileId: string | null, folder: FileFolder | null) => void;
  initialSandboxWorkspaceId?: string | null;
  initialSandboxFilePath?: string | null;
  sandboxFocusSeq?: number;
  onOpenChat?: () => void;
  onOpenTerminal?: () => void;
}

const FOLDERS: FileFolder[] = ['documents', 'datasets', 'templates', 'notes'];

function getFileIcon(format: FileFormat) {
  switch (format) {
    case 'csv':
      return FileSpreadsheet;
    case 'json':
      return FileCode2;
    case 'checklist':
      return ListChecks;
    default:
      return FileText;
  }
}

export function WorkspaceView({
  projects,
  activeProjectId,
  files,
  activities,
  onSelectProject,
  onUpdateProject,
  onCreateProject,
  onCreateFile,
  onUpdateFile,
  onDuplicateFile,
  onRequestDeleteFile,
  onRecordActivity,
  onNotify,
  externalSelectedFileId,
  externalActiveFolder,
  onSelectedFileChange,
  initialSandboxWorkspaceId,
  initialSandboxFilePath,
  sandboxFocusSeq,
  onOpenChat,
  onOpenTerminal,
}: WorkspaceViewProps) {
  const activeProject =
    projects.find((p) => p.id === activeProjectId) ?? projects[0] ?? null;

  const projectFiles = useMemo(
    () => (activeProject ? files.filter((f) => f.projectId === activeProject.id) : []),
    [files, activeProject]
  );

  const [selectedFileId, setSelectedFileId] = useState<string | null>(
    externalSelectedFileId && projectFiles.some((f) => f.id === externalSelectedFileId)
      ? externalSelectedFileId
      : (projectFiles[0]?.id ?? null)
  );
  const [explorerOpen, setExplorerOpen] = useState(true);
  const [rightPanelOpen, setRightPanelOpen] = useState(true);
  const [workspaceMode, setWorkspaceMode] = useState<'local' | 'sandbox' | 'terminal'>('sandbox');
  useEffect(() => {
    if (initialSandboxWorkspaceId) {
      setWorkspaceMode('sandbox');
    }
  }, [initialSandboxWorkspaceId, sandboxFocusSeq]);
  const [rightTab, setRightTab] = useState<'tools' | 'activity'>('tools');
  const [mobilePane, setMobilePane] = useState<'editor' | 'files' | 'tools' | 'activity'>('editor');

  const [fileSearch, setFileSearch] = useState('');
  const [creatingFile, setCreatingFile] = useState(false);
  const [newFileName, setNewFileName] = useState('');
  const [newFileFolder, setNewFileFolder] = useState<FileFolder>('documents');
  const [newFileFormat, setNewFileFormat] = useState<FileFormat>('markdown');

  const [editorMode, setEditorMode] = useState<'edit' | 'preview'>('edit');
  const [csvFilter, setCsvFilter] = useState('');
  const [newChecklistText, setNewChecklistText] = useState('');

  // Quick calculator inside Tools Panel
  const [calcBase, setCalcBase] = useState('10000');
  const [calcRate, setCalcRate] = useState('7');

  useEffect(() => {
    if (
      externalSelectedFileId &&
      projectFiles.some((f) => f.id === externalSelectedFileId)
    ) {
      setSelectedFileId(externalSelectedFileId);
    } else if (!projectFiles.some((f) => f.id === selectedFileId)) {
      setSelectedFileId(projectFiles[0]?.id ?? null);
    }
  }, [activeProject?.id, externalSelectedFileId, projectFiles, selectedFileId]);

  const activeFile = useMemo(
    () => projectFiles.find((f) => f.id === selectedFileId) ?? null,
    [projectFiles, selectedFileId]
  );

  const filteredFiles = useMemo(() => {
    const q = fileSearch.trim().toLowerCase();
    if (!q) return projectFiles;
    return projectFiles.filter((f) => f.name.toLowerCase().includes(q));
  }, [projectFiles, fileSearch]);

  const projectActivities = useMemo(
    () =>
      activeProject
        ? activities.filter((a) => !a.projectId || a.projectId === activeProject.id).slice(0, 12)
        : [],
    [activities, activeProject]
  );

  const jsonStatus = useMemo(() => {
    if (!activeFile || activeFile.format !== 'json') return null;
    try {
      JSON.parse(activeFile.content);
      return { valid: true, message: 'รูปแบบ JSON ถูกต้อง' };
    } catch (error) {
      return {
        valid: false,
        message: error instanceof Error ? error.message : 'รูปแบบ JSON ไม่ถูกต้อง',
      };
    }
  }, [activeFile]);

  const parsedCsv = useMemo(() => {
    if (!activeFile || activeFile.format !== 'csv') return null;
    const result = parseCsvRows(activeFile.content);
    const q = csvFilter.trim().toLowerCase();
    const rows = q
      ? result.rows.filter((row) => row.some((cell) => cell.toLowerCase().includes(q)))
      : result.rows;
    return { headers: result.headers, rows, totalRows: result.rows.length };
  }, [activeFile, csvFilter]);

  const textStats = useMemo(
    () => getTextStats(activeFile?.content ?? ''),
    [activeFile?.content]
  );

  const modeTabBar = (
    <div className="px-4 sm:px-6 py-2 bg-[#0b111d] border-b border-[rgba(148,163,184,0.14)] flex items-center gap-1.5 shrink-0">
      <button
        type="button"
        onClick={() => setWorkspaceMode('sandbox')}
        className={`px-3 py-1.5 rounded-lg text-xs font-medium cursor-pointer transition-colors ${
          workspaceMode === 'sandbox'
            ? 'bg-[#6d4aff]/25 border border-[#7c5cff]/50 text-white'
            : 'border border-transparent text-[#8796a9] hover:text-[#edf2f7]'
        }`}
      >
        Sandbox App Builder (ไฟล์จริง)
      </button>
      <button
        type="button"
        onClick={() => setWorkspaceMode('local')}
        className={`px-3 py-1.5 rounded-lg text-xs font-medium cursor-pointer transition-colors ${
          workspaceMode === 'local'
            ? 'bg-[#7aa7d9]/18 border border-[#7aa7d9]/40 text-white'
            : 'border border-transparent text-[#8796a9] hover:text-[#edf2f7]'
        }`}
      >
        โปรเจกต์ในเครื่อง
      </button>
      <button
        type="button"
        onClick={() => setWorkspaceMode('terminal')}
        className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium cursor-pointer transition-colors ${
          workspaceMode === 'terminal'
            ? 'bg-emerald-500/18 border border-emerald-500/45 text-emerald-200'
            : 'border border-transparent text-[#8796a9] hover:text-[#edf2f7]'
        }`}
      >
        <TerminalSquare className="w-3.5 h-3.5" aria-hidden="true" />
        <span>Terminal</span>
      </button>
    </div>
  );

  if (workspaceMode === 'terminal') {
    return (
      <div className="flex flex-col h-[calc(100vh-3.5rem)] min-h-[560px]">
        {modeTabBar}
        <LiveTerminalTab
          onNavigateSettings={() => {
            window.location.hash = '#/settings';
          }}
        />
      </div>
    );
  }

  if (workspaceMode === 'sandbox') {
    return (
      <div className="flex flex-col h-[calc(100vh-3.5rem)] min-h-[560px]">
        {modeTabBar}
        <SandboxWorkspacePanel
          onNotify={onNotify}
          initialWorkspaceId={initialSandboxWorkspaceId}
          initialFilePath={initialSandboxFilePath}
          focusSeq={sandboxFocusSeq}
          onOpenChat={onOpenChat}
          onOpenTerminal={onOpenTerminal}
        />
      </div>
    );
  }

  if (!activeProject) {
    return (
      <div className="flex flex-col h-[calc(100vh-3.5rem)] min-h-[560px]">
        {modeTabBar}
        <div className="max-w-xl mx-auto px-4 py-20 text-center space-y-4">
          <h1 className="text-xl font-semibold text-[#edf2f7]">ยังไม่มีโปรเจกต์ใน Workspace</h1>
          <p className="text-sm text-[#9aa7b8]">
            สร้างโปรเจกต์แรกของคุณเพื่อเริ่มจัดการไฟล์ เอกสาร และเครื่องมือภายในพื้นที่ทำงาน
          </p>
          <button
            type="button"
            onClick={onCreateProject}
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg bg-[#7aa7d9] hover:bg-[#90b9e5] text-[#07101c] text-sm font-semibold transition-colors cursor-pointer"
          >
            <Plus className="w-4 h-4" />
            <span>สร้างโปรเจกต์ใหม่</span>
          </button>
        </div>
      </div>
    );
  }

  const handleConfirmCreateFile = () => {
    const trimmed = newFileName.trim();
    if (!trimmed) return;
    const created = onCreateFile(activeProject.id, trimmed, newFileFolder, newFileFormat);
    setSelectedFileId(created.id);
    onSelectedFileChange?.(created.id, created.folder);
    setNewFileName('');
    setCreatingFile(false);
    setMobilePane('editor');
  };

  const handleToggleChecklistItem = (itemId: string) => {
    if (!activeFile?.checklist) return;
    const nextList: ChecklistItem[] = activeFile.checklist.map((item) =>
      item.id === itemId ? { ...item, done: !item.done } : item
    );
    onUpdateFile(activeFile.id, { checklist: nextList });
  };

  const handleAddChecklistItem = () => {
    if (!activeFile || !newChecklistText.trim()) return;
    const nextList: ChecklistItem[] = [
      ...(activeFile.checklist ?? []),
      { id: createId('chk'), text: newChecklistText.trim(), done: false },
    ];
    onUpdateFile(activeFile.id, { checklist: nextList });
    setNewChecklistText('');
  };

  const handleRemoveChecklistItem = (itemId: string) => {
    if (!activeFile?.checklist) return;
    onUpdateFile(activeFile.id, {
      checklist: activeFile.checklist.filter((item) => item.id !== itemId),
    });
  };

  const handleCopyContent = async () => {
    if (!activeFile) return;
    try {
      const textToCopy =
        activeFile.format === 'checklist'
          ? (activeFile.checklist ?? [])
              .map((i) => `[${i.done ? 'x' : ' '}] ${i.text}`)
              .join('\n')
          : activeFile.content;
      await navigator.clipboard.writeText(textToCopy);
      onNotify(`คัดลอกเนื้อหาของ ${activeFile.name} แล้ว`);
    } catch {
      onNotify('เบราว์เซอร์ไม่อนุญาตให้คัดลอกอัตโนมัติ');
    }
  };

  const handleDownloadFile = () => {
    if (!activeFile) return;
    const body =
      activeFile.format === 'checklist'
        ? (activeFile.checklist ?? [])
            .map((i) => `- [${i.done ? 'x' : ' '}] ${i.text}`)
            .join('\n')
        : activeFile.content;
    const filename = activeFile.name.includes('.')
      ? activeFile.name
      : `${activeFile.name}.md`;
    triggerFileDownload(filename, body, 'text/plain;charset=utf-8');
    onRecordActivity(
      `ส่งออกไฟล์ ${filename}`,
      `ดาวน์โหลดไฟล์จากโปรเจกต์ ${activeProject.name}`,
      'file',
      activeProject.id
    );
    onNotify(`ดาวน์โหลด ${filename} แล้ว`);
  };

  const calcBaseNum = Number.parseFloat(calcBase) || 0;
  const calcRateNum = Number.parseFloat(calcRate) || 0;
  const calcDiff = calcBaseNum * (calcRateNum / 100);
  const calcTotal = calcBaseNum + calcDiff;

  const renderExplorerContent = () => (
    <div className="flex flex-col h-full">
      <div className="p-3 border-b border-[rgba(148,163,184,0.12)] space-y-2.5">
        <div className="flex items-center justify-between gap-2">
          <span className="text-xs font-semibold text-[#cbd5e1]">File Explorer</span>
          <button
            type="button"
            onClick={() => setCreatingFile((prev) => !prev)}
            className="inline-flex items-center gap-1 px-2 py-1 rounded-md text-xs text-[#7aa7d9] hover:bg-[#7aa7d9]/14 transition-colors cursor-pointer whitespace-nowrap"
          >
            <FilePlus2 className="w-3.5 h-3.5" />
            <span>ไฟล์ใหม่</span>
          </button>
        </div>

        <div className="relative">
          <Search
            className="w-3.5 h-3.5 text-[#6f7f94] absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none"
            aria-hidden="true"
          />
          <input
            type="search"
            value={fileSearch}
            onChange={(e) => setFileSearch(e.target.value)}
            placeholder="กรองชื่อไฟล์"
            aria-label="ค้นหาไฟล์ในโปรเจกต์"
            className="w-full h-8 pl-8 pr-2.5 rounded-md bg-[#080d16] border border-[rgba(148,163,184,0.14)] text-xs text-[#edf2f7] placeholder:text-[#6f7f94] focus:border-[#7aa7d9] focus:outline-none"
          />
        </div>

        {creatingFile && (
          <div className="p-2.5 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.18)] space-y-2">
            <input
              type="text"
              value={newFileName}
              onChange={(e) => setNewFileName(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') handleConfirmCreateFile();
                if (e.key === 'Escape') {
                  setCreatingFile(false);
                  setNewFileName('');
                }
              }}
              placeholder="เช่น meeting-notes.md"
              className="w-full h-8 px-2.5 rounded bg-[#0e1522] border border-[rgba(148,163,184,0.16)] text-xs text-[#edf2f7] focus:border-[#7aa7d9] focus:outline-none"
              autoFocus
            />
            <div className="grid grid-cols-2 gap-1.5">
              <select
                value={newFileFolder}
                onChange={(e) => setNewFileFolder(e.target.value as FileFolder)}
                aria-label="เลือกโฟลเดอร์"
                className="h-7 px-1.5 rounded bg-[#0e1522] border border-[rgba(148,163,184,0.14)] text-[11px] text-[#cbd5e1]"
              >
                {FOLDERS.map((folder) => (
                  <option key={folder} value={folder}>
                    {getFolderLabel(folder)}
                  </option>
                ))}
              </select>
              <select
                value={newFileFormat}
                onChange={(e) => setNewFileFormat(e.target.value as FileFormat)}
                aria-label="เลือกรูปแบบไฟล์"
                className="h-7 px-1.5 rounded bg-[#0e1522] border border-[rgba(148,163,184,0.14)] text-[11px] text-[#cbd5e1]"
              >
                <option value="markdown">Markdown</option>
                <option value="checklist">Checklist</option>
                <option value="csv">CSV</option>
                <option value="json">JSON</option>
                <option value="text">Text</option>
              </select>
            </div>
            <div className="flex items-center justify-end gap-1.5">
              <button
                type="button"
                onClick={() => setCreatingFile(false)}
                className="px-2 py-1 text-[11px] text-[#8796a9] hover:text-[#edf2f7] cursor-pointer"
              >
                ยกเลิก
              </button>
              <button
                type="button"
                onClick={handleConfirmCreateFile}
                className="px-2.5 py-1 rounded bg-[#7aa7d9] text-[#07101c] text-[11px] font-semibold cursor-pointer"
              >
                สร้าง
              </button>
            </div>
          </div>
        )}
      </div>

      <div className="flex-1 overflow-y-auto p-2 space-y-4">
        <p
          className="px-2 pt-1 text-[11px] text-[#6f7f94] truncate"
          style={{ fontFamily: 'var(--font-mono)' }}
          title={
            activeProject
              ? `/projects/${activeProject.id}${externalActiveFolder ? `/${externalActiveFolder}` : ''}`
              : ''
          }
        >
          cwd: /projects/{activeProject.id}
          {externalActiveFolder ? `/${externalActiveFolder}` : ''}
        </p>

        {FOLDERS.map((folder) => {
          const folderFiles = filteredFiles.filter((f) => f.folder === folder);
          if (folderFiles.length === 0) return null;
          const isActiveFolder = externalActiveFolder === folder;
          return (
            <div key={folder} className="space-y-1">
              <button
                type="button"
                onClick={() => onSelectedFileChange?.(activeFile?.id ?? null, folder)}
                className={`w-full flex items-center gap-1.5 px-2 py-1 rounded text-[11px] font-medium transition-colors cursor-pointer ${
                  isActiveFolder
                    ? 'text-[#7aa7d9] bg-[#7aa7d9]/10'
                    : 'text-[#6f7f94] hover:text-[#cbd5e1] hover:bg-[#131c2c]'
                }`}
              >
                <Folder className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                <span>{getFolderLabel(folder)}</span>
                <span className="ml-auto tabular-nums">{folderFiles.length}</span>
              </button>
              {folderFiles.map((file) => {
                const Icon = getFileIcon(file.format);
                const isSelected = activeFile?.id === file.id;
                return (
                  <button
                    key={file.id}
                    type="button"
                    onClick={() => {
                      setSelectedFileId(file.id);
                      onSelectedFileChange?.(file.id, file.folder);
                      setMobilePane('editor');
                    }}
                    className={`w-full flex items-center gap-2 px-2.5 py-2 rounded-md text-xs transition-colors text-left cursor-pointer ${
                      isSelected
                        ? 'bg-[#7aa7d9]/14 text-[#edf2f7]'
                        : 'text-[#9aa7b8] hover:text-[#edf2f7] hover:bg-[#131c2c]'
                    }`}
                  >
                    <Icon
                      className={`w-3.5 h-3.5 shrink-0 ${
                        isSelected ? 'text-[#7aa7d9]' : 'text-[#6f7f94]'
                      }`}
                    />
                    <span className="truncate">{file.name}</span>
                  </button>
                );
              })}
            </div>
          );
        })}

        {filteredFiles.length === 0 && (
          <p className="px-3 py-6 text-center text-xs text-[#6f7f94]">
            ไม่พบไฟล์ในโปรเจกต์นี้
          </p>
        )}
      </div>
    </div>
  );

  const renderToolsContent = () => (
    <div className="p-4 space-y-5 overflow-y-auto h-full">
      <section className="space-y-2.5">
        <h3 className="text-xs font-semibold text-[#cbd5e1]">การทำงานกับไฟล์ปัจจุบัน</h3>
        {activeFile ? (
          <div className="grid grid-cols-1 gap-2">
            <button
              type="button"
              onClick={handleCopyContent}
              className="w-full inline-flex items-center gap-2 px-3 py-2 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.14)] hover:border-[#7aa7d9]/40 text-xs text-[#edf2f7] transition-colors cursor-pointer"
            >
              <Copy className="w-3.5 h-3.5 text-[#7aa7d9]" />
              <span>คัดลอกเนื้อหา</span>
            </button>
            <button
              type="button"
              onClick={handleDownloadFile}
              className="w-full inline-flex items-center gap-2 px-3 py-2 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.14)] hover:border-[#7aa7d9]/40 text-xs text-[#edf2f7] transition-colors cursor-pointer"
            >
              <Download className="w-3.5 h-3.5 text-[#7aa7d9]" />
              <span>ดาวน์โหลดไฟล์</span>
            </button>
            <button
              type="button"
              onClick={() => {
                const copy = onDuplicateFile(activeFile);
                setSelectedFileId(copy.id);
                onSelectedFileChange?.(copy.id, copy.folder);
              }}
              className="w-full inline-flex items-center gap-2 px-3 py-2 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.14)] hover:border-[#7aa7d9]/40 text-xs text-[#edf2f7] transition-colors cursor-pointer"
            >
              <FilePlus2 className="w-3.5 h-3.5 text-[#9aa7b8]" />
              <span>สร้างสำเนาไฟล์</span>
            </button>
          </div>
        ) : (
          <p className="text-xs text-[#6f7f94]">เลือกไฟล์เพื่อใช้งานคำสั่ง</p>
        )}
      </section>

      {activeFile && (
        <section className="pt-4 border-t border-[rgba(148,163,184,0.10)] space-y-2">
          <h3 className="text-xs font-semibold text-[#cbd5e1]">สถิติเนื้อหา (คำนวณจริง)</h3>
          <dl className="grid grid-cols-2 gap-2.5 text-xs">
            <div className="p-2.5 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.10)]">
              <dt className="text-[#6f7f94]">อักขระ</dt>
              <dd className="text-[#edf2f7] font-medium mt-0.5 tabular-nums" style={{ fontFamily: 'var(--font-mono)' }}>
                {textStats.characters.toLocaleString()}
              </dd>
            </div>
            <div className="p-2.5 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.10)]">
              <dt className="text-[#6f7f94]">บรรทัด</dt>
              <dd className="text-[#edf2f7] font-medium mt-0.5 tabular-nums" style={{ fontFamily: 'var(--font-mono)' }}>
                {textStats.lines.toLocaleString()}
              </dd>
            </div>
            <div className="p-2.5 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.10)]">
              <dt className="text-[#6f7f94]">ขนาดข้อมูล</dt>
              <dd className="text-[#edf2f7] font-medium mt-0.5 tabular-nums" style={{ fontFamily: 'var(--font-mono)' }}>
                {formatBytes(textStats.estimatedBytes)}
              </dd>
            </div>
            <div className="p-2.5 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.10)]">
              <dt className="text-[#6f7f94]">คำโดยประมาณ</dt>
              <dd className="text-[#edf2f7] font-medium mt-0.5 tabular-nums" style={{ fontFamily: 'var(--font-mono)' }}>
                {textStats.words.toLocaleString()}
              </dd>
            </div>
          </dl>
        </section>
      )}

      <section className="pt-4 border-t border-[rgba(148,163,184,0.10)] space-y-2.5">
        <h3 className="text-xs font-semibold text-[#cbd5e1]">เครื่องคำนวณร้อยละด่วน</h3>
        <div className="space-y-2 text-xs">
          <div>
            <label htmlFor="ws-calc-base" className="text-[#6f7f94] block mb-1">
              จำนวนตั้งต้น
            </label>
            <input
              id="ws-calc-base"
              type="number"
              value={calcBase}
              onChange={(e) => setCalcBase(e.target.value)}
              className="w-full h-8 px-2.5 rounded-md bg-[#080d16] border border-[rgba(148,163,184,0.16)] text-[#edf2f7] tabular-nums"
              style={{ fontFamily: 'var(--font-mono)' }}
            />
          </div>
          <div>
            <label htmlFor="ws-calc-rate" className="text-[#6f7f94] block mb-1">
              อัตรา (%)
            </label>
            <input
              id="ws-calc-rate"
              type="number"
              step="0.1"
              value={calcRate}
              onChange={(e) => setCalcRate(e.target.value)}
              className="w-full h-8 px-2.5 rounded-md bg-[#080d16] border border-[rgba(148,163,184,0.16)] text-[#edf2f7] tabular-nums"
              style={{ fontFamily: 'var(--font-mono)' }}
            />
          </div>
          <div className="pt-1 space-y-1 tabular-nums" style={{ fontFamily: 'var(--font-mono)' }}>
            <div className="flex justify-between text-[#9aa7b8]">
              <span>ส่วนเพิ่ม</span>
              <span>{calcDiff.toLocaleString('th-TH', { maximumFractionDigits: 2 })}</span>
            </div>
            <div className="flex justify-between text-[#edf2f7] font-medium">
              <span>ยอดรวม</span>
              <span>{calcTotal.toLocaleString('th-TH', { maximumFractionDigits: 2 })}</span>
            </div>
          </div>
        </div>
      </section>
    </div>
  );

  const renderActivityContent = () => (
    <div className="p-4 space-y-3 overflow-y-auto h-full">
      <h3 className="text-xs font-semibold text-[#cbd5e1]">กิจกรรมในโปรเจกต์นี้</h3>
      {projectActivities.length === 0 ? (
        <p className="text-xs text-[#6f7f94]">ยังไม่มีกิจกรรมในโปรเจกต์นี้</p>
      ) : (
        <div className="space-y-3">
          {projectActivities.map((entry) => (
            <div
              key={entry.id}
              className="pb-3 border-b border-[rgba(148,163,184,0.10)] last:border-b-0"
            >
              <p className="text-xs font-medium text-[#edf2f7] leading-snug">{entry.title}</p>
              <p className="text-[11px] text-[#8796a9] mt-0.5 leading-relaxed">
                {entry.detail}
              </p>
              <p className="text-[11px] text-[#6f7f94] mt-1 tabular-nums">
                {formatThaiDateTime(entry.timestamp)}
              </p>
            </div>
          ))}
        </div>
      )}
    </div>
  );

  return (
    <div className="flex flex-col h-[calc(100vh-3.5rem)] min-h-[560px]">
      {modeTabBar}
      {/* Project Overview Bar */}
      <div className="px-4 sm:px-6 py-3 bg-[#0b111d] border-b border-[rgba(148,163,184,0.12)] flex flex-col lg:flex-row lg:items-center justify-between gap-3 shrink-0">
        <div className="flex flex-wrap items-center gap-3 min-w-0">
          <select
            value={activeProject.id}
            onChange={(e) => onSelectProject(e.target.value)}
            aria-label="เลือกโปรเจกต์ที่กำลังเปิด"
            className="h-9 px-3 rounded-lg bg-[#0e1522] border border-[rgba(148,163,184,0.18)] text-sm font-medium text-[#edf2f7] focus:border-[#7aa7d9] focus:outline-none max-w-full sm:max-w-[280px]"
          >
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>

          <select
            value={activeProject.status}
            onChange={(e) =>
              onUpdateProject(activeProject.id, {
                status: e.target.value as ProjectStatus,
              })
            }
            aria-label="เปลี่ยนสถานะโปรเจกต์"
            className="h-9 px-2.5 rounded-lg bg-[#0e1522] border border-[rgba(148,163,184,0.14)] text-xs text-[#cbd5e1] focus:border-[#7aa7d9] focus:outline-none"
          >
            {(['draft', 'active', 'paused', 'completed'] as ProjectStatus[]).map((status) => (
              <option key={status} value={status}>
                {getProjectStatusLabel(status)}
              </option>
            ))}
          </select>

          <span className="text-xs text-[#6f7f94] truncate hidden xl:inline">
            {activeProject.category} · {projectFiles.length} ไฟล์
          </span>
        </div>

        {/* Desktop Panel Toggles */}
        <div className="hidden lg:flex items-center gap-1.5 shrink-0">
          <button
            type="button"
            onClick={() => setExplorerOpen((prev) => !prev)}
            className={`inline-flex items-center gap-1.5 h-8 px-2.5 rounded-md text-xs font-medium border transition-colors cursor-pointer whitespace-nowrap ${
              explorerOpen
                ? 'bg-[#7aa7d9]/14 text-[#edf2f7] border-[#7aa7d9]/26'
                : 'bg-[#0e1522] text-[#9aa7b8] border-[rgba(148,163,184,0.14)] hover:text-[#edf2f7]'
            }`}
          >
            <PanelLeft className="w-3.5 h-3.5" />
            <span>ไฟล์</span>
          </button>

          <button
            type="button"
            onClick={() => setRightPanelOpen((prev) => !prev)}
            className={`inline-flex items-center gap-1.5 h-8 px-2.5 rounded-md text-xs font-medium border transition-colors cursor-pointer whitespace-nowrap ${
              rightPanelOpen
                ? 'bg-[#7aa7d9]/14 text-[#edf2f7] border-[#7aa7d9]/26'
                : 'bg-[#0e1522] text-[#9aa7b8] border-[rgba(148,163,184,0.14)] hover:text-[#edf2f7]'
            }`}
          >
            <PanelRight className="w-3.5 h-3.5" />
            <span>เครื่องมือ & กิจกรรม</span>
          </button>
        </div>

        {/* Mobile / Tablet Pane Switcher */}
        <div className="flex lg:hidden items-center gap-1 p-1 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.14)] overflow-x-auto">
          {(
            [
              { key: 'files', label: 'ไฟล์' },
              { key: 'editor', label: 'พื้นที่ทำงาน' },
              { key: 'tools', label: 'เครื่องมือ' },
              { key: 'activity', label: 'กิจกรรม' },
            ] as const
          ).map((tab) => (
            <button
              key={tab.key}
              type="button"
              onClick={() => setMobilePane(tab.key)}
              className={`flex-1 px-2.5 py-1.5 rounded-md text-xs font-medium whitespace-nowrap cursor-pointer ${
                mobilePane === tab.key
                  ? 'bg-[#7aa7d9]/16 text-[#edf2f7]'
                  : 'text-[#8796a9]'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>
      </div>

      {/* Expandable 3-Column Desktop Layout */}
      <div className="flex-1 flex min-h-0 overflow-hidden">
        {/* Left Pane: File Explorer */}
        <div
          className={`bg-[#0b111d] border-r border-[rgba(148,163,184,0.12)] shrink-0 overflow-hidden ${
            mobilePane === 'files' ? 'block w-full' : 'hidden'
          } ${explorerOpen ? 'lg:block lg:w-[250px]' : 'lg:hidden'}`}
        >
          {renderExplorerContent()}
        </div>

        {/* Center Pane: Main Working Area */}
        <main
          className={`flex-1 min-w-0 bg-[#080d16] flex flex-col overflow-hidden ${
            mobilePane === 'editor' ? 'flex' : 'hidden lg:flex'
          }`}
        >
          {!activeFile ? (
            <div className="flex-1 flex flex-col items-center justify-center p-8 text-center space-y-3">
              <p className="text-sm text-[#cbd5e1]">
                ยังไม่ได้เลือกไฟล์ในโปรเจกต์ {activeProject.name}
              </p>
              <button
                type="button"
                onClick={() => {
                  const created = onCreateFile(
                    activeProject.id,
                    'untitled-note.md',
                    'documents',
                    'markdown'
                  );
                  setSelectedFileId(created.id);
                  onSelectedFileChange?.(created.id, created.folder);
                }}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[#7aa7d9] hover:bg-[#90b9e5] text-[#07101c] text-xs font-semibold cursor-pointer"
              >
                <FilePlus2 className="w-4 h-4" />
                <span>สร้างเอกสารใหม่</span>
              </button>
            </div>
          ) : (
            <>
              {/* Active File Header */}
              <div className="px-4 sm:px-6 py-3 border-b border-[rgba(148,163,184,0.12)] flex flex-wrap items-center justify-between gap-3 shrink-0">
                <div className="min-w-0">
                  <div className="flex items-center gap-2 min-w-0">
                    <h2 className="text-sm font-semibold text-[#edf2f7] truncate">
                      {activeFile.name}
                    </h2>
                    <span className="text-[11px] text-[#6f7f94] shrink-0">
                      {getFolderLabel(activeFile.folder)}
                    </span>
                  </div>
                  <p className="text-[11px] text-[#6f7f94] mt-0.5 tabular-nums">
                    บันทึกในเบราว์เซอร์ล่าสุด: {formatThaiDateTime(activeFile.updatedAt)}
                  </p>
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  {(activeFile.format === 'markdown' || activeFile.format === 'csv') && (
                    <div className="flex items-center gap-0.5 p-0.5 rounded-md bg-[#0e1522] border border-[rgba(148,163,184,0.14)]">
                      <button
                        type="button"
                        onClick={() => setEditorMode('edit')}
                        className={`px-2.5 py-1 rounded text-xs cursor-pointer ${
                          editorMode === 'edit'
                            ? 'bg-[#7aa7d9]/16 text-[#edf2f7]'
                            : 'text-[#8796a9]'
                        }`}
                      >
                        แก้ไข
                      </button>
                      <button
                        type="button"
                        onClick={() => setEditorMode('preview')}
                        className={`px-2.5 py-1 rounded text-xs cursor-pointer ${
                          editorMode === 'preview'
                            ? 'bg-[#7aa7d9]/16 text-[#edf2f7]'
                            : 'text-[#8796a9]'
                        }`}
                      >
                        ตัวอย่าง
                      </button>
                    </div>
                  )}

                  <button
                    type="button"
                    onClick={() => onRequestDeleteFile(activeFile)}
                    title="ลบไฟล์นี้"
                    aria-label={`ลบไฟล์ ${activeFile.name}`}
                    className="w-8 h-8 rounded-md flex items-center justify-center text-[#8796a9] hover:text-[#d97373] hover:bg-[#d97373]/12 transition-colors cursor-pointer"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              </div>

              {/* Dynamic Editor Body */}
              <div className="flex-1 overflow-y-auto p-4 sm:p-6 space-y-4">
                {/* Inline Project Description Note */}
                <p className="text-xs text-[#6f7f94] pb-3 border-b border-[rgba(148,163,184,0.08)]">
                  ขอบเขตโปรเจกต์: {activeProject.description}
                </p>

                {activeFile.format === 'checklist' ? (
                  <div className="max-w-2xl space-y-4">
                    <div className="flex items-center justify-between text-xs text-[#9aa7b8] tabular-nums">
                      <span>{activeFile.content}</span>
                      <span>
                        เสร็จแล้ว {(activeFile.checklist ?? []).filter((i) => i.done).length}/
                        {(activeFile.checklist ?? []).length}
                      </span>
                    </div>

                    <div className="space-y-2">
                      {(activeFile.checklist ?? []).map((item) => (
                        <div
                          key={item.id}
                          className="flex items-start justify-between gap-3 p-3 rounded-lg bg-[#0e1522] border border-[rgba(148,163,184,0.12)]"
                        >
                          <button
                            type="button"
                            onClick={() => handleToggleChecklistItem(item.id)}
                            className="flex items-start gap-3 text-left flex-1 cursor-pointer"
                          >
                            <span
                              className={`w-4 h-4 mt-0.5 rounded border flex items-center justify-center shrink-0 transition-colors ${
                                item.done
                                  ? 'bg-[#64b891] border-[#64b891] text-[#07140d]'
                                  : 'border-[rgba(148,163,184,0.35)] bg-transparent'
                              }`}
                            >
                              {item.done && <Check className="w-3 h-3 stroke-[2.5]" />}
                            </span>
                            <span
                              className={`text-sm leading-snug ${
                                item.done ? 'line-through text-[#6f7f94]' : 'text-[#edf2f7]'
                              }`}
                            >
                              {item.text}
                            </span>
                          </button>
                          <button
                            type="button"
                            onClick={() => handleRemoveChecklistItem(item.id)}
                            aria-label={`ลบรายการ ${item.text}`}
                            className="text-[#6f7f94] hover:text-[#d97373] transition-colors shrink-0 cursor-pointer"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      ))}
                    </div>

                    <div className="flex items-center gap-2 pt-2">
                      <input
                        type="text"
                        value={newChecklistText}
                        onChange={(e) => setNewChecklistText(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') handleAddChecklistItem();
                        }}
                        placeholder="เพิ่มรายการตรวจสอบใหม่..."
                        className="flex-1 h-9 px-3 rounded-lg bg-[#0e1522] border border-[rgba(148,163,184,0.18)] text-sm text-[#edf2f7] placeholder:text-[#6f7f94] focus:border-[#7aa7d9] focus:outline-none"
                      />
                      <button
                        type="button"
                        onClick={handleAddChecklistItem}
                        className="h-9 px-3.5 rounded-lg bg-[#7aa7d9] hover:bg-[#90b9e5] text-[#07101c] text-xs font-semibold cursor-pointer whitespace-nowrap"
                      >
                        เพิ่มรายการ
                      </button>
                    </div>
                  </div>
                ) : activeFile.format === 'csv' && editorMode === 'preview' && parsedCsv ? (
                  <div className="space-y-3">
                    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                      <p className="text-xs text-[#9aa7b8] tabular-nums">
                        แสดง {parsedCsv.rows.length} จาก {parsedCsv.totalRows} แถว
                      </p>
                      <input
                        type="search"
                        value={csvFilter}
                        onChange={(e) => setCsvFilter(e.target.value)}
                        placeholder="ค้นหาในตาราง CSV"
                        className="h-8 px-3 rounded-md bg-[#0e1522] border border-[rgba(148,163,184,0.16)] text-xs text-[#edf2f7] focus:border-[#7aa7d9] focus:outline-none sm:w-56"
                      />
                    </div>
                    <div className="rounded-lg border border-[rgba(148,163,184,0.14)] overflow-x-auto bg-[#0e1522]">
                      <table className="w-full text-left border-collapse text-xs min-w-[520px]">
                        <thead>
                          <tr className="border-b border-[rgba(148,163,184,0.14)] bg-[#0b111d] text-[#9aa7b8]">
                            {parsedCsv.headers.map((header, idx) => (
                              <th key={`${header}-${idx}`} className="py-2.5 px-3 font-medium whitespace-nowrap">
                                {header}
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-[rgba(148,163,184,0.08)]">
                          {parsedCsv.rows.map((row, rowIdx) => (
                            <tr key={rowIdx} className="hover:bg-[#131c2c]">
                              {row.map((cell, cellIdx) => (
                                <td key={cellIdx} className="py-2.5 px-3 text-[#cbd5e1] tabular-nums">
                                  {cell}
                                </td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                ) : activeFile.format === 'markdown' && editorMode === 'preview' ? (
                  <article className="max-w-3xl space-y-3 text-sm leading-relaxed text-[#cbd5e1]">
                    {activeFile.content.split(/\r?\n/).map((line, idx) => {
                      if (line.startsWith('# ')) {
                        return (
                          <h3 key={idx} className="text-xl font-semibold text-[#edf2f7] pt-2">
                            {line.slice(2)}
                          </h3>
                        );
                      }
                      if (line.startsWith('## ')) {
                        return (
                          <h4 key={idx} className="text-base font-semibold text-[#edf2f7] pt-3">
                            {line.slice(3)}
                          </h4>
                        );
                      }
                      if (line.startsWith('- ')) {
                        return (
                          <p key={idx} className="pl-4 text-[#9aa7b8]">
                            • {line.slice(2)}
                          </p>
                        );
                      }
                      if (/^\d+\.\s/.test(line)) {
                        return (
                          <p key={idx} className="pl-4 text-[#9aa7b8] tabular-nums">
                            {line}
                          </p>
                        );
                      }
                      if (line.trim() === '') return <div key={idx} className="h-1" />;
                      return <p key={idx}>{line}</p>;
                    })}
                  </article>
                ) : (
                  <div className="space-y-2.5">
                    {jsonStatus && (
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <p
                          className={`text-xs ${
                            jsonStatus.valid ? 'text-[#64b891]' : 'text-[#d97373]'
                          }`}
                        >
                          {jsonStatus.message}
                        </p>
                        {jsonStatus.valid && (
                          <button
                            type="button"
                            onClick={() => {
                              try {
                                const formatted = JSON.stringify(JSON.parse(activeFile.content), null, 2);
                                onUpdateFile(activeFile.id, {
                                  content: formatted,
                                  sizeBytes: Math.max(new Blob([formatted]).size, 1024),
                                });
                                onNotify('จัดรูปแบบ JSON แล้ว');
                              } catch {
                                onNotify('ไม่สามารถจัดรูปแบบ JSON ได้');
                              }
                            }}
                            className="px-2.5 py-1 rounded-md border border-[rgba(148,163,184,0.2)] bg-[#0e1522] hover:bg-[#162033] text-[11px] text-[#cbd5e1] cursor-pointer"
                          >
                            จัดรูปแบบ JSON
                          </button>
                        )}
                      </div>
                    )}
                    <textarea
                      value={activeFile.content}
                      onChange={(e) => {
                        const value = e.target.value;
                        onUpdateFile(activeFile.id, {
                          content: value,
                          sizeBytes: Math.max(new Blob([value]).size, 1024),
                        });
                      }}
                      aria-label={`แก้ไขเนื้อหา ${activeFile.name}`}
                      className="w-full min-h-[380px] p-4 rounded-lg bg-[#0e1522] border border-[rgba(148,163,184,0.14)] text-sm text-[#edf2f7] leading-relaxed focus:border-[#7aa7d9] focus:outline-none resize-y"
                      style={{
                        fontFamily:
                          activeFile.format === 'json' || activeFile.format === 'csv'
                            ? 'var(--font-mono)'
                            : 'var(--font-sans)',
                      }}
                    />
                    <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#6f7f94] tabular-nums">
                      <span>
                        {textStats.lines.toLocaleString()} บรรทัด · {textStats.words.toLocaleString()} คำ · {textStats.characters.toLocaleString()} อักขระ · {formatBytes(textStats.estimatedBytes)}
                      </span>
                      <span>บันทึกอัตโนมัติในเบราว์เซอร์</span>
                    </div>
                  </div>
                )}
              </div>
            </>
          )}
        </main>

        {/* Right Pane: Tools & Activity Panel */}
        <aside
          className={`bg-[#0b111d] border-l border-[rgba(148,163,184,0.12)] shrink-0 flex-col overflow-hidden ${
            mobilePane === 'tools' || mobilePane === 'activity'
              ? 'flex w-full'
              : 'hidden'
          } ${rightPanelOpen ? 'lg:flex lg:w-[276px]' : 'lg:hidden'}`}
        >
          <div className="hidden lg:flex border-b border-[rgba(148,163,184,0.12)] p-2 gap-1 shrink-0">
            <button
              type="button"
              onClick={() => setRightTab('tools')}
              className={`flex-1 inline-flex items-center justify-center gap-1.5 h-8 rounded-md text-xs font-medium cursor-pointer ${
                rightTab === 'tools'
                  ? 'bg-[#7aa7d9]/14 text-[#edf2f7]'
                  : 'text-[#8796a9] hover:text-[#edf2f7]'
              }`}
            >
              <Wrench className="w-3.5 h-3.5" />
              <span>เครื่องมือ</span>
            </button>
            <button
              type="button"
              onClick={() => setRightTab('activity')}
              className={`flex-1 inline-flex items-center justify-center gap-1.5 h-8 rounded-md text-xs font-medium cursor-pointer ${
                rightTab === 'activity'
                  ? 'bg-[#7aa7d9]/14 text-[#edf2f7]'
                  : 'text-[#8796a9] hover:text-[#edf2f7]'
              }`}
            >
              <Activity className="w-3.5 h-3.5" />
              <span>กิจกรรม</span>
            </button>
          </div>

          <div className="flex-1 min-h-0">
            <div className="hidden lg:block h-full">
              {rightTab === 'tools' ? renderToolsContent() : renderActivityContent()}
            </div>
            <div className="lg:hidden h-full">
              {mobilePane === 'activity' ? renderActivityContent() : renderToolsContent()}
            </div>
          </div>
        </aside>
      </div>
    </div>
  );
}
