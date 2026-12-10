import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  Archive,
  BrainCircuit,
  CheckCircle2,
  ChevronRight,
  Code2,
  Download,
  ExternalLink,
  FileCode2,
  FileSpreadsheet,
  FileText,
  Folder,
  FolderOpen,
  HardDrive,
  Link2,
  LogOut,
  MessageSquarePlus,
  RefreshCw,
  Search,
  Sparkles,
  Star,
  X,
} from 'lucide-react';
import { apiRequest, ApiError } from '../lib/api';
import {
  downloadDriveFileBlob,
  DriveApiError,
  fetchDriveAbout,
  fetchDriveFileMetadata,
  fetchPriorityBundle,
  formatBytesCompact,
  listDriveFolderFiles,
  parseDriveUrlOrId,
  PINNED_DRIVE_SOURCES,
  readDriveFileContent,
  sanitizeWorkspaceArtifactFilename,
  scoreDriveItemImportance,
  type DriveAboutInfo,
  type DriveContentPreview,
  type DriveSourcePreset,
  type ScoredDriveItem,
} from '../lib/driveApi';
import {
  clearDriveAccessToken,
  getDriveAccessToken,
  googleDriveLogout,
  googleDriveSignIn,
  initDriveAuth,
  PREFERRED_DRIVE_ACCOUNT,
} from '../lib/driveAuth';
import { externalToolAdapter } from '../lib/tools';
import type { AppScreen, ReasoningMode, ToolsOverview, User } from '../types';

interface GoogleDriveViewProps {
  token: string;
  user: User;
  onStartPrompt: (prompt: string, mode: ReasoningMode, attachment?: string) => Promise<void> | void;
  onNavigate: (screen: AppScreen) => void;
}

type DriveFilterTab = 'important' | 'documents' | 'code_data' | 'folders' | 'all';

interface PendingConfirmAction {
  kind: 'save_artifact' | 'save_knowledge';
  title: string;
  description: string;
  detailLines: string[];
  confirmLabel: string;
  onConfirm: () => Promise<void>;
}

function formatThaiDate(iso?: string): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString('th-TH', {
    year: '2-digit',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function renderFileKindIcon(item: ScoredDriveItem) {
  if (item.isFolder) {
    return <Folder className="h-4 w-4 shrink-0 text-[var(--color-accent)]" aria-hidden="true" />;
  }
  if (item.mimeType === 'application/vnd.google-apps.spreadsheet' || /\.csv$/i.test(item.name)) {
    return <FileSpreadsheet className="h-4 w-4 shrink-0 text-[var(--color-success)]" aria-hidden="true" />;
  }
  if (item.category === 'code_data') {
    return <FileCode2 className="h-4 w-4 shrink-0 text-[var(--color-primary)]" aria-hidden="true" />;
  }
  return <FileText className="h-4 w-4 shrink-0 text-[var(--color-text-secondary)]" aria-hidden="true" />;
}

function GoogleSignInOfficialButton({
  loading,
  label = 'Sign in with Google',
  onClick,
}: {
  loading: boolean;
  label?: string;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      disabled={loading}
      onClick={onClick}
      className="gsi-material-button inline-flex min-h-[44px] items-center justify-center rounded-xl border border-[#747775]/45 bg-white px-4 py-2 text-sm font-medium text-[#1f1f1f] shadow-sm transition-all hover:bg-[#f8f9fa] active:bg-[#eef0f2] disabled:cursor-not-allowed disabled:opacity-60"
    >
      <div className="gsi-material-button-state" />
      <div className="gsi-material-button-content-wrapper flex items-center gap-3">
        <div className="gsi-material-button-icon h-5 w-5 shrink-0">
          <svg
            version="1.1"
            xmlns="http://www.w3.org/2000/svg"
            viewBox="0 0 48 48"
            style={{ display: 'block' }}
            aria-hidden="true"
          >
            <path
              fill="#EA4335"
              d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z"
            />
            <path
              fill="#4285F4"
              d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z"
            />
            <path
              fill="#FBBC05"
              d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z"
            />
            <path
              fill="#34A853"
              d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z"
            />
            <path fill="none" d="M0 0h48v48H0z" />
          </svg>
        </div>
        <span className="gsi-material-button-contents whitespace-nowrap">
          {loading ? 'กำลังเชื่อมต่อ Google Drive...' : label}
        </span>
      </div>
    </button>
  );
}

export function GoogleDriveView({
  token,
  user,
  onStartPrompt,
  onNavigate,
}: GoogleDriveViewProps) {
  const [driveToken, setDriveToken] = useState<string | null>(() => getDriveAccessToken());
  const [driveUserEmail, setDriveUserEmail] = useState<string | null>(null);
  const [driveUserName, setDriveUserName] = useState<string | null>(null);
  const [needsAuth, setNeedsAuth] = useState<boolean>(() => !getDriveAccessToken());
  const [isLoggingIn, setIsLoggingIn] = useState(false);
  const [aboutInfo, setAboutInfo] = useState<DriveAboutInfo | null>(null);

  const [activeScopeId, setActiveScopeId] = useState<string>('priority_bundle');
  const [folderTrail, setFolderTrail] = useState<Array<{ id: string; name: string }>>([]);
  const [customLinkInput, setCustomLinkInput] = useState('');
  const [customSources, setCustomSources] = useState<DriveSourcePreset[]>([]);

  const [items, setItems] = useState<ScoredDriveItem[]>([]);
  const [sourceErrors, setSourceErrors] = useState<
    Array<{ sourceId: string; label: string; message: string; status: number }>
  >([]);
  const [loadingItems, setLoadingItems] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [filterTab, setFilterTab] = useState<DriveFilterTab>('important');
  const [searchQuery, setSearchQuery] = useState('');
  const [mobilePane, setMobilePane] = useState<'list' | 'preview'>('list');

  const [selectedItem, setSelectedItem] = useState<ScoredDriveItem | null>(null);
  const [preview, setPreview] = useState<DriveContentPreview | null>(null);
  const [loadingPreview, setLoadingPreview] = useState(false);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [pendingConfirm, setPendingConfirm] = useState<PendingConfirmAction | null>(null);

  const previewRequestIdRef = useRef(0);

  const allSources = useMemo(
    () => [...PINNED_DRIVE_SOURCES, ...customSources],
    [customSources]
  );

  useEffect(() => {
    const unsubscribe = initDriveAuth(
      (fbUser, accessToken) => {
        setDriveToken(accessToken);
        setDriveUserEmail(fbUser.email || null);
        setDriveUserName(fbUser.displayName || null);
        setNeedsAuth(false);
      },
      (fbUser) => {
        setDriveToken(null);
        setDriveUserEmail(fbUser?.email || null);
        setDriveUserName(fbUser?.displayName || null);
        setAboutInfo(null);
        setNeedsAuth(true);
      }
    );
    return () => unsubscribe();
  }, []);

  const handleAuthExpired = useCallback(() => {
    clearDriveAccessToken();
    setDriveToken(null);
    setNeedsAuth(true);
    setError('สิทธิ์เข้าถึง Google Drive หมดอายุ กรุณากด Sign in with Google เพื่อเชื่อมต่อใหม่');
  }, []);

  const loadPriorityView = useCallback(
    async (accessToken: string, sourcesToLoad: readonly DriveSourcePreset[]) => {
      setLoadingItems(true);
      setError(null);
      setSourceErrors([]);
      try {
        const [aboutRes, bundle] = await Promise.all([
          fetchDriveAbout(accessToken).catch(() => null),
          fetchPriorityBundle(accessToken, sourcesToLoad),
        ]);
        if (aboutRes) {
          setAboutInfo(aboutRes);
          if (aboutRes.user?.emailAddress) setDriveUserEmail(aboutRes.user.emailAddress);
          if (aboutRes.user?.displayName) setDriveUserName(aboutRes.user.displayName);
        }
        if (bundle.authExpired) {
          handleAuthExpired();
          return;
        }
        setItems(bundle.items);
        setSourceErrors(bundle.sourceErrors);
        setSelectedIds(
          bundle.items
            .filter((item) => !item.isFolder && item.isImportant)
            .slice(0, 6)
            .map((item) => item.id)
        );
      } catch (err) {
        if (err instanceof DriveApiError && err.status === 401) {
          handleAuthExpired();
        } else {
          setError(err instanceof Error ? err.message : 'ไม่สามารถดึงข้อมูลจาก Google Drive ได้');
        }
      } finally {
        setLoadingItems(false);
      }
    },
    [handleAuthExpired]
  );

  const loadSingleTarget = useCallback(
    async (
      accessToken: string,
      target: { id: string; kind: 'folder' | 'file' | 'unknown'; label?: string },
      pushTrail = false
    ) => {
      setLoadingItems(true);
      setError(null);
      setSourceErrors([]);
      try {
        const meta = await fetchDriveFileMetadata(accessToken, target.id);
        const isFolder = meta.mimeType === 'application/vnd.google-apps.folder';
        if (isFolder) {
          const children = await listDriveFolderFiles(accessToken, target.id, 100);
          const scored = children
            .map((child) =>
              scoreDriveItemImportance(child, {
                sourceLabel: meta.name || target.label || target.id,
                sourceFolderId: target.id,
              })
            )
            .sort((a, b) => b.priorityScore - a.priorityScore);
          setItems(scored);
          setSelectedIds(
            scored.filter((i) => !i.isFolder && i.isImportant).slice(0, 6).map((i) => i.id)
          );
          if (pushTrail) {
            setFolderTrail((prev) => {
              const existingIdx = prev.findIndex((p) => p.id === meta.id);
              if (existingIdx >= 0) return prev.slice(0, existingIdx + 1);
              return [...prev, { id: meta.id, name: meta.name || target.id }];
            });
          } else {
            setFolderTrail([{ id: meta.id, name: meta.name || target.id }]);
          }
        } else {
          const scored = scoreDriveItemImportance(meta, {
            sourceLabel: target.label || 'ไฟล์เป้าหมายจากลิงก์',
          });
          setItems([scored]);
          setSelectedIds([scored.id]);
          setFolderTrail([]);
        }
      } catch (err) {
        if (err instanceof DriveApiError && err.status === 401) {
          handleAuthExpired();
        } else {
          setError(err instanceof Error ? err.message : 'ไม่สามารถเปิดรายการที่ระบุได้');
        }
      } finally {
        setLoadingItems(false);
      }
    },
    [handleAuthExpired]
  );

  useEffect(() => {
    if (!driveToken || needsAuth || activeScopeId !== 'priority_bundle') return undefined;
    let active = true;
    Promise.resolve().then(() => {
      if (active) void loadPriorityView(driveToken, allSources);
    });
    return () => {
      active = false;
    };
  }, [activeScopeId, allSources, driveToken, loadPriorityView, needsAuth]);

  const handleSelectItem = useCallback(
    async (item: ScoredDriveItem) => {
      setSelectedItem(item);
      setMobilePane('preview');
      setPreview(null);
      setNotice(null);

      if (!driveToken) {
        setNeedsAuth(true);
        return;
      }

      const reqId = ++previewRequestIdRef.current;
      setLoadingPreview(true);
      try {
        const res = await readDriveFileContent(driveToken, item);
        if (previewRequestIdRef.current === reqId) {
          setPreview(res);
        }
      } catch (err) {
        if (previewRequestIdRef.current !== reqId) return;
        if (err instanceof DriveApiError && err.status === 401) {
          handleAuthExpired();
        } else {
          setPreview({
            readable: false,
            truncated: false,
            formatLabel: item.mimeType || 'Error',
            content: '',
            byteLength: item.sizeBytes || 0,
            note: err instanceof Error ? err.message : 'ไม่สามารถอ่านเนื้อหาไฟล์นี้ได้',
          });
        }
      } finally {
        if (previewRequestIdRef.current === reqId) {
          setLoadingPreview(false);
        }
      }
    },
    [driveToken, handleAuthExpired]
  );

  async function handleGoogleLogin(forceSwitch = false) {
    setIsLoggingIn(true);
    setError(null);
    setNotice(null);
    try {
      const result = await googleDriveSignIn({
        loginHint: PREFERRED_DRIVE_ACCOUNT.email,
        forceAccountSelect: true,
      });
      setDriveToken(result.accessToken);
      setDriveUserEmail(result.user.email || null);
      setDriveUserName(result.user.displayName || null);
      setNeedsAuth(false);
      if (forceSwitch) {
        setNotice(`สลับบัญชี Google Drive เป็น ${result.user.email || result.user.displayName} แล้ว`);
      }
      setActiveScopeId('priority_bundle');
      setFolderTrail([]);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'ไม่สามารถเชื่อมต่อ Google Drive ได้ กรุณาอนุญาตหน้าต่างป๊อปอัปแล้วลองใหม่'
      );
    } finally {
      setIsLoggingIn(false);
    }
  }

  async function handleGoogleLogout() {
    await googleDriveLogout();
    setDriveToken(null);
    setAboutInfo(null);
    setItems([]);
    setSelectedItem(null);
    setPreview(null);
    setNeedsAuth(true);
    setNotice('ออกจากระบบ Google Drive เรียบร้อยแล้ว');
  }

  async function handleOpenSourcePreset(preset: DriveSourcePreset) {
    if (!driveToken) {
      setNeedsAuth(true);
      return;
    }
    setActiveScopeId(preset.id);
    setSelectedItem(null);
    setPreview(null);
    await loadSingleTarget(driveToken, { id: preset.id, kind: preset.kind, label: preset.label }, false);
  }

  async function handleOpenFolderItem(item: ScoredDriveItem) {
    if (!driveToken) {
      setNeedsAuth(true);
      return;
    }
    setActiveScopeId(item.id);
    setSelectedItem(null);
    setPreview(null);
    await loadSingleTarget(driveToken, { id: item.id, kind: 'folder', label: item.name }, true);
  }

  async function handleAddCustomDriveUrl(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const parsed = parseDriveUrlOrId(customLinkInput);
    if (!parsed) {
      setError('ลิงก์หรือรหัส Google Drive ไม่ถูกต้อง กรุณาวางลิงก์จาก drive.google.com หรือ docs.google.com');
      return;
    }
    if (!driveToken) {
      setNeedsAuth(true);
      return;
    }

    const exists = allSources.some((s) => s.id === parsed.id);
    if (!exists) {
      const nextSource: DriveSourcePreset = {
        id: parsed.id,
        kind: parsed.kind === 'folder' ? 'folder' : 'file',
        label: `ลิงก์เพิ่มเติม (${parsed.id.slice(0, 6)}...)`,
        url: customLinkInput.trim().startsWith('http')
          ? customLinkInput.trim()
          : `https://drive.google.com/open?id=${parsed.id}`,
        description: 'แหล่งข้อมูล Google Drive ที่เพิ่มด้วยตนเอง',
      };
      setCustomSources((prev) => [...prev, nextSource]);
    }
    setActiveScopeId(parsed.id);
    setCustomLinkInput('');
    await loadSingleTarget(driveToken, parsed, false);
  }

  async function handleSendSingleToWorkspace(item: ScoredDriveItem) {
    if (!driveToken) {
      setNeedsAuth(true);
      return;
    }
    setBusyAction('send_workspace');
    setError(null);
    try {
      const contentRes =
        preview && selectedItem?.id === item.id
          ? preview
          : await readDriveFileContent(driveToken, item);
      const header = [
        `# Google Drive Source: ${item.name}`,
        `- Drive ID: ${item.id}`,
        `- MIME: ${item.mimeType}`,
        `- Priority Score: ${item.priorityScore}/100 (${item.priorityReasons.join(', ')})`,
        item.webViewLink ? `- URL: ${item.webViewLink}` : '',
        '',
      ]
        .filter(Boolean)
        .join('\n');

      const body = contentRes.readable
        ? contentRes.content
        : contentRes.note || '(ไฟล์ไบนารี — ใช้ข้อมูลเมตาในการอ้างอิง)';
      const attachmentText = `${header}\n${body}`.slice(0, 8000);
      await onStartPrompt(
        `ช่วยวิเคราะห์ สรุปประเด็นสำคัญ และจัดทำแผนงานหรือข้อเสนอแนะจากไฟล์ "${item.name}" ที่ดึงมาจาก Google Drive`,
        'auto',
        attachmentText
      );
    } catch (err) {
      if (err instanceof DriveApiError && err.status === 401) {
        handleAuthExpired();
      } else {
        setError(err instanceof Error ? err.message : 'ไม่สามารถส่งไฟล์เข้าพื้นที่ทำงานได้');
      }
    } finally {
      setBusyAction(null);
    }
  }

  async function handleBatchPullImportantToWorkspace() {
    if (!driveToken) {
      setNeedsAuth(true);
      return;
    }
    const targets = items.filter((item) => selectedIds.includes(item.id) && !item.isFolder).slice(0, 6);
    if (targets.length === 0) {
      setError('กรุณาเลือกรายการสำคัญอย่างน้อย 1 ไฟล์ก่อนดึงข้อมูลเข้า Workspace');
      return;
    }
    setBusyAction('batch_pull');
    setError(null);
    try {
      const chunks: string[] = [];
      for (const item of targets) {
        try {
          const contentRes = await readDriveFileContent(driveToken, item);
          const snippet = contentRes.readable
            ? contentRes.content.slice(0, 1200)
            : contentRes.note || '(Binary/Media)';
          chunks.push(
            `## ${item.name} (Score ${item.priorityScore}/100)\nID: ${item.id} | Type: ${item.mimeType}\n${snippet}`
          );
        } catch {
          chunks.push(`## ${item.name} (Score ${item.priorityScore}/100)\nID: ${item.id} | (อ่านเนื้อหาไม่สำเร็จ)`);
        }
      }
      const combined = chunks.join('\n\n---\n\n').slice(0, 8000);
      await onStartPrompt(
        `ดึงข้อมูลสำคัญ ${targets.length} ไฟล์จาก Google Drive มาวิเคราะห์ร่วมกัน สรุปภาพรวม ความสัมพันธ์ และจุดที่ต้องดำเนินการต่อ`,
        'auto',
        combined
      );
    } finally {
      setBusyAction(null);
    }
  }

  async function handleRequestSaveArtifact(item: ScoredDriveItem) {
    if (!preview || !preview.readable || !preview.content.trim()) {
      setError('ไฟล์นี้ไม่มีเนื้อหาข้อความสำหรับบันทึกลงคลังผลงาน ZYRQUEN');
      return;
    }
    const targetFilename = sanitizeWorkspaceArtifactFilename(item.name, item.mimeType);
    let alreadyExists: boolean;
    try {
      const overview = await apiRequest<ToolsOverview>('/api/developer/tools', { token });
      alreadyExists = (overview.workspace_files || []).some((f) => f.name === targetFilename);
    } catch {
      alreadyExists = false;
    }

    setPendingConfirm({
      kind: 'save_artifact',
      title: alreadyExists
        ? `เขียนทับไฟล์ "${targetFilename}" ในคลังผลงาน?`
        : `บันทึก "${targetFilename}" ลงคลังผลงาน ZYRQUEN?`,
      description: alreadyExists
        ? 'พบไฟล์ชื่อเดียวกันในพื้นที่ทำงาน ZYRQUEN แล้ว การดำเนินการนี้จะเขียนทับเนื้อหาเดิมด้วยข้อมูลจาก Google Drive'
        : 'ระบบจะนำเนื้อหาสำคัญจาก Google Drive มาสร้างเป็นไฟล์ในคลังผลงาน (Artifacts) ของ ZYRQUEN',
      detailLines: [
        `ต้นฉบับ: ${item.name} (${item.id})`,
        `ชื่อไฟล์ปลายทาง: ${targetFilename}`,
        `ขนาดเนื้อหา: ${formatBytesCompact(preview.byteLength)}`,
      ],
      confirmLabel: alreadyExists ? 'ยืนยันเขียนทับไฟล์' : 'ยืนยันบันทึกไฟล์',
      onConfirm: async () => {
        setBusyAction('save_artifact');
        setError(null);
        try {
          const res = await externalToolAdapter.run(
            'workspace_file_read',
            {
              action: 'write',
              filename: targetFilename,
              content: preview.content.slice(0, 20000),
            },
            token,
            { userRole: user.role }
          );
          if (!res.ok) {
            setError(res.error || 'ไม่สามารถบันทึกลงคลังผลงานได้');
            return;
          }
          if (res.status === 'PENDING_APPROVAL') {
            setNotice(
              `ส่งคำขอเขียนไฟล์ "${targetFilename}" เข้าสู่ Approval Gate แล้ว (รอผู้ดูแลระบบอนุมัติ)`
            );
          } else {
            setNotice(`บันทึกไฟล์ "${targetFilename}" ลงในคลังผลงานเรียบร้อยแล้ว`);
          }
        } catch (err) {
          setError(err instanceof ApiError ? err.message : 'บันทึกลงคลังผลงานไม่สำเร็จ');
        } finally {
          setBusyAction(null);
        }
      },
    });
  }

  function handleRequestSaveKnowledge(item: ScoredDriveItem) {
    const summaryText = preview?.readable
      ? preview.content.replace(/\s+/g, ' ').trim().slice(0, 180)
      : `${item.mimeType} (${formatBytesCompact(item.sizeBytes)})`;

    setPendingConfirm({
      kind: 'save_knowledge',
      title: `บันทึก "${item.name}" เข้าสู่ Knowledge Graph?`,
      description:
        'ระบบจะบันทึกข้อมูลสรุปของไฟล์สำคัญนี้เข้าสู่กราฟความรู้ถาวรของ ZYRQUEN เพื่อใช้อ้างอิงในการถามตอบครั้งถัดไป',
      detailLines: [
        `Subject: ${item.name.slice(0, 120)}`,
        `Relation: google_drive_key_source`,
        `Object: ${summaryText || item.id}`,
      ],
      confirmLabel: 'ยืนยันบันทึกความรู้',
      onConfirm: async () => {
        setBusyAction('save_knowledge');
        setError(null);
        try {
          await apiRequest('/api/knowledge', {
            method: 'POST',
            token,
            body: {
              subject: item.name.slice(0, 120),
              relation: 'google_drive_key_source',
              object: (summaryText || item.webViewLink || item.id).slice(0, 200),
            },
          });
          setNotice(`บันทึก "${item.name}" เข้าสู่ Knowledge Graph เรียบร้อยแล้ว`);
        } catch (err) {
          setError(err instanceof ApiError ? err.message : 'บันทึกเข้า Knowledge Graph ไม่สำเร็จ');
        } finally {
          setBusyAction(null);
        }
      },
    });
  }

  async function handleDownloadFile(item: ScoredDriveItem) {
    if (!driveToken) {
      setNeedsAuth(true);
      return;
    }
    setBusyAction('download');
    setError(null);
    try {
      const { blob, downloadName } = await downloadDriveFileBlob(driveToken, item);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = downloadName;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      setNotice(`ดาวน์โหลด "${downloadName}" เรียบร้อยแล้ว`);
    } catch (err) {
      if (err instanceof DriveApiError && err.status === 401) {
        handleAuthExpired();
      } else {
        setError(err instanceof Error ? err.message : 'ไม่สามารถดาวน์โหลดไฟล์ได้');
      }
    } finally {
      setBusyAction(null);
    }
  }

  const counts = useMemo(() => {
    const important = items.filter((i) => i.isImportant).length;
    const documents = items.filter((i) => i.category === 'documents').length;
    const codeData = items.filter((i) => i.category === 'code_data').length;
    const folders = items.filter((i) => i.isFolder).length;
    return { important, documents, codeData, folders, all: items.length };
  }, [items]);

  const filteredItems = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return items.filter((item) => {
      if (filterTab === 'important' && !item.isImportant) return false;
      if (filterTab === 'documents' && item.category !== 'documents') return false;
      if (filterTab === 'code_data' && item.category !== 'code_data') return false;
      if (filterTab === 'folders' && !item.isFolder) return false;
      if (q) {
        const hay = `${item.name} ${item.sourceLabel} ${item.id} ${item.priorityReasons.join(' ')}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [filterTab, items, searchQuery]);

  const emailMismatch = Boolean(
    driveUserEmail &&
      driveUserEmail.toLowerCase() !== PREFERRED_DRIVE_ACCOUNT.email.toLowerCase()
  );

  const storagePercent = useMemo(() => {
    const usage = Number(aboutInfo?.storageQuota?.usage || 0);
    const limit = Number(aboutInfo?.storageQuota?.limit || 0);
    if (!limit || !Number.isFinite(usage) || !Number.isFinite(limit)) return null;
    return Math.min(100, Math.round((usage / limit) * 100));
  }, [aboutInfo]);

  return (
    <div className="mx-auto flex w-full max-w-7xl flex-1 flex-col gap-4 px-3 py-4 sm:px-6 sm:py-5">
      {/* Top Workspace Header */}
      <section className="rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-4 sm:p-5">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
          <div className="min-w-0">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.14em] text-[var(--color-accent)]">
              <HardDrive className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span>Google Drive Workspace Bridge</span>
            </div>
            <h1 className="mt-1 font-display text-xl font-bold tracking-tight text-[var(--color-text)] sm:text-2xl">
              เชื่อมต่อ Google Drive และดึงเฉพาะรายการสำคัญ
            </h1>
            <p className="mt-1 text-xs text-[var(--color-text-secondary)] sm:text-sm">
              บัญชีหลักที่กำหนด: <span className="font-semibold text-[var(--color-text)]">{PREFERRED_DRIVE_ACCOUNT.displayName}</span>{' '}
              (<span className="font-mono text-[var(--color-accent)]">{PREFERRED_DRIVE_ACCOUNT.email}</span>) · คัดกรองไฟล์เป้าหมายและโฟลเดอร์สำคัญเข้าสู่ ZYRQUEN
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2 shrink-0">
            {driveToken && !needsAuth ? (
              <>
                <div className="flex items-center gap-2.5 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2 text-xs">
                  <span className="h-2 w-2 shrink-0 rounded-full bg-[var(--color-success)]" aria-hidden="true" />
                  <div className="min-w-0">
                    <p className="truncate font-semibold text-[var(--color-text)]">
                      {driveUserName || PREFERRED_DRIVE_ACCOUNT.displayName}
                    </p>
                    <p className="truncate font-mono text-[11px] text-[var(--color-text-secondary)]">
                      {driveUserEmail || 'Google Drive เชื่อมต่อแล้ว'}
                      {storagePercent !== null ? ` · ใช้พื้นที่ ${storagePercent}%` : ''}
                    </p>
                  </div>
                </div>
                <button
                  type="button"
                  disabled={isLoggingIn}
                  onClick={() => void handleGoogleLogin(true)}
                  className="inline-flex min-h-[40px] items-center gap-1.5 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-xs font-medium text-[var(--color-text)] transition-colors hover:border-[var(--color-accent)] whitespace-nowrap"
                >
                  <RefreshCw className="h-3.5 w-3.5 text-[var(--color-accent)]" />
                  <span>สลับบัญชี Google</span>
                </button>
                <button
                  type="button"
                  onClick={() => void handleGoogleLogout()}
                  className="inline-flex min-h-[40px] items-center gap-1.5 rounded-xl border border-[var(--color-danger)]/35 bg-[var(--color-danger-bg)] px-3 text-xs font-medium text-[var(--color-danger)] transition-opacity hover:opacity-90 whitespace-nowrap"
                >
                  <LogOut className="h-3.5 w-3.5" />
                  <span>ตัดการเชื่อมต่อ</span>
                </button>
              </>
            ) : (
              <GoogleSignInOfficialButton
                loading={isLoggingIn}
                onClick={() => void handleGoogleLogin(false)}
              />
            )}
          </div>
        </div>

        {emailMismatch && !needsAuth && (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--color-warning)]/40 bg-[var(--color-warning-bg)] px-3.5 py-2.5 text-xs text-[var(--color-warning)]">
            <span>
              คุณกำลังเชื่อมต่อด้วยบัญชี <span className="font-mono font-semibold">{driveUserEmail}</span> ซึ่งต่างจากบัญชีหลักที่ระบุไว้ ({PREFERRED_DRIVE_ACCOUNT.email}) หากเปิดไฟล์ส่วนตัวไม่พบ กรุณาสลับบัญชี
            </span>
            <button
              type="button"
              onClick={() => void handleGoogleLogin(true)}
              className="rounded-lg border border-[var(--color-warning)]/50 px-2.5 py-1 font-semibold hover:bg-black/10 whitespace-nowrap"
            >
              สลับเป็น {PREFERRED_DRIVE_ACCOUNT.email}
            </button>
          </div>
        )}
      </section>

      {error && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[var(--color-danger)]/45 bg-[var(--color-danger-bg)] px-4 py-3 text-xs text-[var(--color-danger)]"
        >
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
          <button
            type="button"
            onClick={() => setError(null)}
            aria-label="ปิดข้อความแจ้งเตือน"
            className="rounded-lg p-1 hover:bg-black/10"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {notice && (
        <div
          role="status"
          className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[var(--color-success)]/45 bg-[var(--color-success-bg)] px-4 py-3 text-xs text-[var(--color-success)]"
        >
          <div className="flex items-center gap-2">
            <CheckCircle2 className="h-4 w-4 shrink-0" />
            <span>{notice}</span>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => onNavigate('artifacts')}
              className="underline hover:opacity-80 whitespace-nowrap"
            >
              ไปที่คลังผลงาน
            </button>
            <button
              type="button"
              onClick={() => setNotice(null)}
              aria-label="ปิดการแจ้งเตือน"
              className="rounded-lg p-1 hover:bg-black/10"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      )}

      {/* Unauthenticated Gate / Onboarding State */}
      {needsAuth || !driveToken ? (
        <section className="grid gap-4 lg:grid-cols-12">
          <div className="flex flex-col justify-between gap-5 rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-5 lg:col-span-7">
            <div>
              <p className="font-mono text-[11px] font-semibold uppercase tracking-wider text-[var(--color-accent)]">
                OAuth Client-Side · Memory Token Only
              </p>
              <h2 className="mt-1.5 font-display text-lg font-bold text-[var(--color-text)]">
                เข้าสู่ระบบด้วยบัญชี Google Drive เพื่อดึงรายการสำคัญ
              </h2>
              <p className="mt-2 text-sm leading-relaxed text-[var(--color-text-secondary)]">
                กดปุ่มด้านล่างเพื่อยืนยันสิทธิ์เข้าถึง Google Drive บนหน้าเว็บ ระบบจะจัดเก็บสิทธิ์ไว้ในหน่วยความจำชั่วคราวเท่านั้น และคัดกรองเฉพาะไฟล์สำคัญจากโฟลเดอร์ทั้ง 2 แหล่งและไฟล์เป้าหมายทั้ง 2 รายการให้คุณเลือกนำเข้าทันที
              </p>

              <div className="mt-4 flex items-center gap-3 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3">
                <img
                  src="/assets/aistudio/Screenshot_20261210_201046_com_google_android_apps_docs_NavigationActivity_1b73a19c.jpg"
                  alt="บัญชีหลัก Maewhyxng 001 (maewhyxng2@gmail.com)"
                  className="h-14 w-10 shrink-0 rounded-lg border border-[var(--color-border)] object-cover object-top"
                />
                <div className="min-w-0 text-xs">
                  <p className="font-semibold text-[var(--color-text)]">
                    บัญชีเป้าหมาย: {PREFERRED_DRIVE_ACCOUNT.displayName}
                  </p>
                  <p className="font-mono text-[var(--color-accent)]">
                    {PREFERRED_DRIVE_ACCOUNT.email}
                  </p>
                  <p className="mt-0.5 text-[var(--color-text-muted)]">
                    หน้าต่าง Google Sign-In จะแนะนำบัญชีนี้ให้คุณเลือกทันที
                  </p>
                </div>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-3">
              <GoogleSignInOfficialButton
                loading={isLoggingIn}
                label={`Sign in with Google (${PREFERRED_DRIVE_ACCOUNT.email})`}
                onClick={() => void handleGoogleLogin(false)}
              />
            </div>
          </div>

          <div className="rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-5 lg:col-span-5">
            <h3 className="text-sm font-semibold text-[var(--color-text)]">
              แหล่งข้อมูลเป้าหมายที่เตรียมไว้ ({PINNED_DRIVE_SOURCES.length} รายการ)
            </h3>
            <p className="mt-1 text-xs text-[var(--color-text-secondary)]">
              โฟลเดอร์และไฟล์จากลิงก์ที่คุณส่งมาจะถูกสแกนและจัดลำดับความสำคัญทันทีหลังเข้าสู่ระบบ
            </p>
            <div className="mt-3 divide-y divide-[var(--color-border)]/70">
              {PINNED_DRIVE_SOURCES.map((src) => (
                <div key={src.id} className="flex items-start justify-between gap-3 py-2.5 text-xs">
                  <div className="flex min-w-0 items-start gap-2.5">
                    {src.kind === 'folder' ? (
                      <Folder className="mt-0.5 h-4 w-4 shrink-0 text-[var(--color-accent)]" />
                    ) : (
                      <Star className="mt-0.5 h-4 w-4 shrink-0 text-[var(--color-warning)]" />
                    )}
                    <div className="min-w-0">
                      <p className="truncate font-medium text-[var(--color-text)]">{src.label}</p>
                      <p className="truncate font-mono text-[11px] text-[var(--color-text-muted)]">
                        {src.id}
                      </p>
                    </div>
                  </div>
                  <a
                    href={src.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex shrink-0 items-center gap-1 text-[11px] text-[var(--color-accent)] hover:underline"
                  >
                    <span>เปิด</span>
                    <ExternalLink className="h-3 w-3" />
                  </a>
                </div>
              ))}
            </div>
          </div>
        </section>
      ) : (
        <>
          {/* Source Selector + Custom Drive URL Bar */}
          <section className="rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-4">
            <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
              <div className="flex flex-wrap items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => {
                    setActiveScopeId('priority_bundle');
                    setFolderTrail([]);
                    void loadPriorityView(driveToken, allSources);
                  }}
                  className={`inline-flex min-h-[36px] items-center gap-1.5 rounded-xl border px-3 text-xs font-semibold transition-colors whitespace-nowrap ${
                    activeScopeId === 'priority_bundle'
                      ? 'border-[var(--color-primary)] bg-[var(--color-primary)]/15 text-[var(--color-primary)]'
                      : 'border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-text-secondary)] hover:text-[var(--color-text)]'
                  }`}
                >
                  <Sparkles className="h-3.5 w-3.5" />
                  <span>รวมรายการสำคัญทั้งหมด</span>
                </button>

                {allSources.map((src) => (
                  <button
                    key={src.id}
                    type="button"
                    onClick={() => void handleOpenSourcePreset(src)}
                    className={`inline-flex min-h-[36px] items-center gap-1.5 rounded-xl border px-3 text-xs font-medium transition-colors whitespace-nowrap ${
                      activeScopeId === src.id
                        ? 'border-[var(--color-accent)] bg-[var(--color-accent)]/15 text-[var(--color-accent)]'
                        : 'border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-text-secondary)] hover:text-[var(--color-text)]'
                    }`}
                  >
                    {src.kind === 'folder' ? (
                      <Folder className="h-3.5 w-3.5 shrink-0" />
                    ) : (
                      <Star className="h-3.5 w-3.5 shrink-0 text-[var(--color-warning)]" />
                    )}
                    <span>{src.label}</span>
                  </button>
                ))}
              </div>

              <form onSubmit={(e) => void handleAddCustomDriveUrl(e)} className="flex items-center gap-2 lg:min-w-[340px]">
                <div className="relative flex-1">
                  <Link2 className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--color-text-muted)]" />
                  <input
                    type="text"
                    value={customLinkInput}
                    onChange={(e) => setCustomLinkInput(e.target.value)}
                    placeholder="วางลิงก์โฟลเดอร์หรือไฟล์ Drive เพิ่มเติม..."
                    aria-label="วางลิงก์โฟลเดอร์หรือไฟล์ Google Drive"
                    className="min-h-[38px] w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] pl-9 pr-3 text-xs text-[var(--color-text)] placeholder:text-[var(--color-text-muted)] focus:outline-none"
                  />
                </div>
                <button
                  type="submit"
                  className="min-h-[38px] rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-xs font-semibold text-[var(--color-text)] hover:border-[var(--color-accent)] whitespace-nowrap"
                >
                  ดึงลิงก์
                </button>
              </form>
            </div>

            {folderTrail.length > 0 && (
              <nav aria-label="ตำแหน่งโฟลเดอร์" className="mt-3 flex flex-wrap items-center gap-1 border-t border-[var(--color-border)]/70 pt-2.5 text-xs">
                <button
                  type="button"
                  onClick={() => {
                    setActiveScopeId('priority_bundle');
                    setFolderTrail([]);
                    void loadPriorityView(driveToken, allSources);
                  }}
                  className="text-[var(--color-accent)] hover:underline"
                >
                  รวมแหล่งหลัก
                </button>
                {folderTrail.map((crumb) => (
                  <React.Fragment key={crumb.id}>
                    <ChevronRight className="h-3.5 w-3.5 text-[var(--color-text-muted)]" />
                    <button
                      type="button"
                      onClick={() =>
                        void loadSingleTarget(
                          driveToken,
                          { id: crumb.id, kind: 'folder', label: crumb.name },
                          true
                        )
                      }
                      className="font-medium text-[var(--color-text)] hover:text-[var(--color-accent)]"
                    >
                      {crumb.name}
                    </button>
                  </React.Fragment>
                ))}
              </nav>
            )}

            {sourceErrors.length > 0 && (
              <div className="mt-3 rounded-xl border border-[var(--color-warning)]/40 bg-[var(--color-warning-bg)] px-3.5 py-2.5 text-xs text-[var(--color-warning)]">
                <p className="font-semibold">
                  บางแหล่งข้อมูลยังเข้าถึงไม่ได้ด้วยบัญชีปัจจุบัน ({sourceErrors.length} รายการ):
                </p>
                <ul className="mt-1 space-y-0.5">
                  {sourceErrors.map((se) => (
                    <li key={se.sourceId} className="font-mono text-[11px]">
                      {se.label} ({se.sourceId}): {se.message}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </section>

          {/* Mobile Pane Switcher */}
          <div className="flex gap-2 lg:hidden">
            <button
              type="button"
              onClick={() => setMobilePane('list')}
              className={`min-h-[40px] flex-1 rounded-xl border text-xs font-semibold ${
                mobilePane === 'list'
                  ? 'border-[var(--color-primary)] bg-[var(--color-primary)]/15 text-[var(--color-primary)]'
                  : 'border-[var(--color-border)] bg-[var(--color-surface-raised)] text-[var(--color-text-secondary)]'
              }`}
            >
              รายการไฟล์ ({filteredItems.length})
            </button>
            <button
              type="button"
              onClick={() => setMobilePane('preview')}
              className={`min-h-[40px] flex-1 rounded-xl border text-xs font-semibold ${
                mobilePane === 'preview'
                  ? 'border-[var(--color-primary)] bg-[var(--color-primary)]/15 text-[var(--color-primary)]'
                  : 'border-[var(--color-border)] bg-[var(--color-surface-raised)] text-[var(--color-text-secondary)]'
              }`}
            >
              พรีวิว & นำเข้า
            </button>
          </div>

          {/* Main Split View: Priority Data Grid + Inspector */}
          <div className="grid min-h-[460px] flex-1 gap-4 lg:grid-cols-12">
            {/* Left: File Table */}
            <section
              className={`flex flex-col overflow-hidden rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] lg:col-span-7 ${
                mobilePane === 'preview' ? 'hidden lg:flex' : 'flex'
              }`}
            >
              {/* Filter Tabs + Search + Batch Action */}
              <div className="space-y-3 border-b border-[var(--color-border)] p-3.5 sm:p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1">
                    {(
                      [
                        { id: 'important', label: `สำคัญที่สุด (${counts.important})` },
                        { id: 'documents', label: `เอกสาร (${counts.documents})` },
                        { id: 'code_data', label: `โค้ด/ข้อมูล (${counts.codeData})` },
                        { id: 'folders', label: `โฟลเดอร์ (${counts.folders})` },
                        { id: 'all', label: `ทั้งหมด (${counts.all})` },
                      ] as const
                    ).map((tab) => (
                      <button
                        key={tab.id}
                        type="button"
                        onClick={() => setFilterTab(tab.id)}
                        className={`min-h-[32px] rounded-lg px-2.5 text-xs font-medium transition-colors whitespace-nowrap ${
                          filterTab === tab.id
                            ? 'bg-[var(--color-primary)]/18 text-[var(--color-primary)] font-semibold'
                            : 'text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]'
                        }`}
                      >
                        {tab.label}
                      </button>
                    ))}
                  </div>

                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      disabled={loadingItems}
                      onClick={() =>
                        activeScopeId === 'priority_bundle'
                          ? void loadPriorityView(driveToken, allSources)
                          : void loadSingleTarget(
                              driveToken,
                              { id: activeScopeId, kind: 'unknown' },
                              false
                            )
                      }
                      aria-label="รีเฟรชรายการ Drive"
                      className="inline-flex min-h-[34px] items-center gap-1 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 text-xs text-[var(--color-text-secondary)] hover:border-[var(--color-accent)] hover:text-[var(--color-text)]"
                    >
                      <RefreshCw className={`h-3.5 w-3.5 ${loadingItems ? 'animate-spin' : ''}`} />
                      <span>รีเฟรช</span>
                    </button>
                    <button
                      type="button"
                      disabled={busyAction !== null || selectedIds.length === 0}
                      onClick={() => void handleBatchPullImportantToWorkspace()}
                      className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg bg-[var(--color-primary)] px-3 text-xs font-semibold text-white transition-opacity hover:opacity-90 disabled:opacity-45 whitespace-nowrap"
                    >
                      <MessageSquarePlus className="h-3.5 w-3.5" />
                      <span>ดึงที่เลือกเข้า Workspace ({selectedIds.length})</span>
                    </button>
                  </div>
                </div>

                <div className="relative">
                  <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--color-text-muted)]" />
                  <input
                    type="text"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder="ค้นหาชื่อไฟล์ รหัส Drive ID หรือเหตุผลความสำคัญ..."
                    aria-label="ค้นหารายการ Google Drive"
                    className="min-h-[36px] w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] pl-9 pr-3 text-xs text-[var(--color-text)] placeholder:text-[var(--color-text-muted)] focus:outline-none"
                  />
                </div>
              </div>

              {/* Table Content */}
              <div className="min-h-0 flex-1 overflow-x-auto overflow-y-auto">
                {loadingItems ? (
                  <div className="space-y-2 p-4" aria-label="กำลังโหลดข้อมูลจาก Google Drive">
                    {Array.from({ length: 6 }).map((_, idx) => (
                      <div
                        key={idx}
                        className="h-[42px] w-full animate-pulse rounded-lg bg-[var(--color-surface)]"
                      />
                    ))}
                  </div>
                ) : filteredItems.length === 0 ? (
                  <div className="flex flex-col items-center justify-center px-6 py-12 text-center">
                    <FolderOpen className="h-8 w-8 text-[var(--color-text-muted)]" />
                    <p className="mt-3 text-sm font-semibold text-[var(--color-text)]">
                      ไม่พบรายการในตัวกรองนี้
                    </p>
                    <p className="mt-1 max-w-sm text-xs text-[var(--color-text-secondary)]">
                      {filterTab === 'important' && items.length > 0
                        ? 'ลองสลับไปดูแท็บ "ทั้งหมด" หรือวางลิงก์ไฟล์/โฟลเดอร์ Google Drive อื่นด้านบน'
                        : 'ตรวจสอบว่าบัญชี Google ที่เชื่อมต่อมีสิทธิ์อ่านโฟลเดอร์/ไฟล์ดังกล่าว หรือวางลิงก์ใหม่'}
                    </p>
                    {filterTab !== 'all' && items.length > 0 && (
                      <button
                        type="button"
                        onClick={() => setFilterTab('all')}
                        className="mt-4 min-h-[36px] rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-4 text-xs font-semibold text-[var(--color-text)] hover:border-[var(--color-accent)]"
                      >
                        แสดงทั้งหมด ({items.length})
                      </button>
                    )}
                  </div>
                ) : (
                  <table className="w-full border-collapse text-left text-xs">
                    <thead>
                      <tr className="border-b border-[var(--color-border)] bg-[var(--color-surface)] text-[11px] font-semibold uppercase tracking-wider text-[var(--color-text-muted)]">
                        <th className="w-9 px-3 py-2.5">
                          <input
                            type="checkbox"
                            aria-label="เลือกไฟล์สำคัญทั้งหมด"
                            checked={
                              filteredItems.some((i) => !i.isFolder) &&
                              filteredItems
                                .filter((i) => !i.isFolder)
                                .every((i) => selectedIds.includes(i.id))
                            }
                            onChange={(e) => {
                              const fileIds = filteredItems
                                .filter((i) => !i.isFolder)
                                .map((i) => i.id);
                              setSelectedIds(e.target.checked ? fileIds.slice(0, 6) : []);
                            }}
                          />
                        </th>
                        <th className="px-2 py-2.5">ชื่อไฟล์ / แหล่งที่มา</th>
                        <th className="px-2 py-2.5 text-right">ความสำคัญ</th>
                        <th className="hidden px-2 py-2.5 text-right sm:table-cell">ขนาด</th>
                        <th className="hidden px-3 py-2.5 text-right md:table-cell">แก้ไขล่าสุด</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[var(--color-border)]/60">
                      {filteredItems.map((item) => {
                        const isSelected = selectedItem?.id === item.id;
                        const isChecked = selectedIds.includes(item.id);
                        return (
                          <tr
                            key={item.id}
                            onClick={() => void handleSelectItem(item)}
                            className={`cursor-pointer transition-colors ${
                              isSelected
                                ? 'bg-[var(--color-primary)]/12'
                                : 'hover:bg-[var(--color-surface-hover)]/65'
                            }`}
                          >
                            <td
                              className="px-3 py-2.5 align-middle"
                              onClick={(e) => e.stopPropagation()}
                            >
                              {!item.isFolder ? (
                                <input
                                  type="checkbox"
                                  checked={isChecked}
                                  aria-label={`เลือก ${item.name}`}
                                  onChange={(e) => {
                                    setSelectedIds((prev) =>
                                      e.target.checked
                                        ? [...prev, item.id].slice(0, 6)
                                        : prev.filter((id) => id !== item.id)
                                    );
                                  }}
                                />
                              ) : (
                                <span className="text-[var(--color-text-muted)]">—</span>
                              )}
                            </td>
                            <td className="max-w-[260px] px-2 py-2.5 align-middle">
                              <div className="flex items-center gap-2">
                                {renderFileKindIcon(item)}
                                <div className="min-w-0">
                                  <p className="truncate font-medium text-[var(--color-text)]">
                                    {item.name}
                                  </p>
                                  <p className="truncate text-[11px] text-[var(--color-text-muted)]">
                                    {item.sourceLabel} · {item.priorityReasons.slice(0, 2).join(' · ')}
                                  </p>
                                </div>
                              </div>
                            </td>
                            <td className="px-2 py-2.5 text-right align-middle font-mono tabular-nums">
                              <span
                                className={
                                  item.priorityScore >= 65
                                    ? 'font-semibold text-[var(--color-success)]'
                                    : item.priorityScore >= 40
                                      ? 'font-medium text-[var(--color-accent)]'
                                      : 'text-[var(--color-text-muted)]'
                                }
                              >
                                {item.priorityScore}
                              </span>
                            </td>
                            <td className="hidden px-2 py-2.5 text-right align-middle font-mono text-[var(--color-text-secondary)] tabular-nums sm:table-cell">
                              {item.isFolder ? 'โฟลเดอร์' : formatBytesCompact(item.sizeBytes)}
                            </td>
                            <td className="hidden px-3 py-2.5 text-right align-middle font-mono text-[11px] text-[var(--color-text-secondary)] tabular-nums md:table-cell">
                              {formatThaiDate(item.modifiedTime)}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                )}
              </div>
            </section>

            {/* Right: Inspector & Selective Import */}
            <section
              className={`flex flex-col overflow-hidden rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] lg:col-span-5 ${
                mobilePane === 'list' ? 'hidden lg:flex' : 'flex'
              }`}
            >
              {!selectedItem ? (
                <div className="flex flex-1 flex-col items-center justify-center px-6 py-12 text-center">
                  <Code2 className="h-8 w-8 text-[var(--color-text-muted)]" />
                  <p className="mt-3 text-sm font-semibold text-[var(--color-text)]">
                    เลือกไฟล์จากรายการด้านซ้ายเพื่อพรีวิวและนำเข้า
                  </p>
                  <p className="mt-1 max-w-xs text-xs text-[var(--color-text-secondary)]">
                    ระบบจะอ่านเนื้อหาไฟล์เอกสาร โค้ด ตาราง หรือ JSON ให้ตรวจสอบก่อนส่งเข้า ZYRQUEN Workspace หรือ Artifacts
                  </p>
                </div>
              ) : (
                <div className="flex min-h-0 flex-1 flex-col">
                  <div className="border-b border-[var(--color-border)] p-4">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          {renderFileKindIcon(selectedItem)}
                          <h2 className="truncate text-sm font-bold text-[var(--color-text)]">
                            {selectedItem.name}
                          </h2>
                        </div>
                        <p className="mt-1 break-all font-mono text-[11px] text-[var(--color-text-muted)] tabular-nums">
                          ID: {selectedItem.id} · Score {selectedItem.priorityScore}/100 ·{' '}
                          {selectedItem.isFolder
                            ? 'Folder'
                            : formatBytesCompact(selectedItem.sizeBytes)}{' '}
                          · {formatThaiDate(selectedItem.modifiedTime)}
                        </p>
                        <p className="mt-1 text-[11px] text-[var(--color-accent)]">
                          เหตุผลสำคัญ: {selectedItem.priorityReasons.join(' · ')}
                        </p>
                      </div>
                      {selectedItem.webViewLink && (
                        <a
                          href={selectedItem.webViewLink}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex min-h-[32px] shrink-0 items-center gap-1 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 text-xs text-[var(--color-text)] hover:border-[var(--color-accent)] whitespace-nowrap"
                        >
                          <span>Drive</span>
                          <ExternalLink className="h-3 w-3" />
                        </a>
                      )}
                    </div>

                    {/* Actions */}
                    <div className="mt-3 flex flex-wrap gap-2">
                      {selectedItem.isFolder ? (
                        <button
                          type="button"
                          onClick={() => void handleOpenFolderItem(selectedItem)}
                          className="inline-flex min-h-[36px] items-center gap-1.5 rounded-xl bg-[var(--color-primary)] px-3.5 text-xs font-semibold text-white hover:opacity-90"
                        >
                          <FolderOpen className="h-3.5 w-3.5" />
                          <span>เปิดดูไฟล์ในโฟลเดอร์นี้</span>
                        </button>
                      ) : (
                        <>
                          <button
                            type="button"
                            disabled={busyAction !== null}
                            onClick={() => void handleSendSingleToWorkspace(selectedItem)}
                            className="inline-flex min-h-[36px] items-center gap-1.5 rounded-xl bg-[var(--color-primary)] px-3 text-xs font-semibold text-white hover:opacity-90 disabled:opacity-50"
                          >
                            <MessageSquarePlus className="h-3.5 w-3.5" />
                            <span>ส่งวิเคราะห์ใน Workspace</span>
                          </button>

                          {preview?.readable && (
                            <button
                              type="button"
                              disabled={busyAction !== null}
                              onClick={() => void handleRequestSaveArtifact(selectedItem)}
                              className="inline-flex min-h-[36px] items-center gap-1.5 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-xs font-medium text-[var(--color-text)] hover:border-[var(--color-accent)] disabled:opacity-50"
                            >
                              <Archive className="h-3.5 w-3.5 text-[var(--color-accent)]" />
                              <span>บันทึกเข้า Artifacts</span>
                            </button>
                          )}

                          <button
                            type="button"
                            disabled={busyAction !== null}
                            onClick={() => handleRequestSaveKnowledge(selectedItem)}
                            className="inline-flex min-h-[36px] items-center gap-1.5 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-xs font-medium text-[var(--color-text)] hover:border-[var(--color-accent)] disabled:opacity-50"
                          >
                            <BrainCircuit className="h-3.5 w-3.5 text-[var(--color-primary)]" />
                            <span>บันทึกความรู้</span>
                          </button>

                          <button
                            type="button"
                            disabled={busyAction !== null}
                            onClick={() => void handleDownloadFile(selectedItem)}
                            className="inline-flex min-h-[36px] items-center gap-1.5 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-xs font-medium text-[var(--color-text)] hover:border-[var(--color-accent)] disabled:opacity-50"
                          >
                            <Download className="h-3.5 w-3.5" />
                            <span>ดาวน์โหลด</span>
                          </button>
                        </>
                      )}
                    </div>
                  </div>

                  {/* Preview Area */}
                  <div className="min-h-0 flex-1 overflow-auto p-4">
                    {loadingPreview ? (
                      <div className="space-y-2">
                        <div className="h-4 w-1/3 animate-pulse rounded bg-[var(--color-surface)]" />
                        <div className="h-32 w-full animate-pulse rounded-xl bg-[var(--color-surface)]" />
                      </div>
                    ) : preview?.readable ? (
                      <div className="space-y-2">
                        <div className="flex items-center justify-between text-[11px] text-[var(--color-text-muted)]">
                          <span className="font-mono">{preview.formatLabel}</span>
                          {preview.truncated && (
                            <span className="text-[var(--color-warning)]">
                              แสดงตัวอย่างบางส่วน (512 KB แรก)
                            </span>
                          )}
                        </div>
                        <pre className="max-h-[420px] overflow-auto rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3 font-mono text-xs leading-relaxed text-[var(--color-text)] whitespace-pre-wrap break-words">
                          {preview.content || '(ไฟล์ว่าง)'}
                        </pre>
                      </div>
                    ) : (
                      <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-4 text-xs text-[var(--color-text-secondary)]">
                        <p className="font-mono text-[11px] text-[var(--color-text-muted)]">
                          {preview?.formatLabel || selectedItem.mimeType}
                        </p>
                        <p className="mt-2 leading-relaxed">
                          {preview?.note || 'ไม่สามารถแสดงตัวอย่างเนื้อหาได้โดยตรง'}
                        </p>
                      </div>
                    )}
                  </div>
                </div>
              )}
            </section>
          </div>
        </>
      )}

      {/* Confirmation Modal for Writing/Overwriting into ZYRQUEN */}
      {pendingConfirm && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 px-4 backdrop-blur-sm"
          onClick={() => setPendingConfirm(null)}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="drive-confirm-title"
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-md rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-5 shadow-2xl"
          >
            <h3
              id="drive-confirm-title"
              className="font-display text-base font-bold text-[var(--color-text)]"
            >
              {pendingConfirm.title}
            </h3>
            <p className="mt-2 text-xs leading-relaxed text-[var(--color-text-secondary)]">
              {pendingConfirm.description}
            </p>
            <div className="mt-3 space-y-1 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3 font-mono text-[11px] text-[var(--color-text-secondary)]">
              {pendingConfirm.detailLines.map((line, i) => (
                <p key={i} className="break-all">
                  {line}
                </p>
              ))}
            </div>
            <div className="mt-4 flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => setPendingConfirm(null)}
                className="min-h-[38px] rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-4 text-xs font-medium text-[var(--color-text)] hover:bg-[var(--color-surface-hover)]"
              >
                ยกเลิก
              </button>
              <button
                type="button"
                disabled={busyAction !== null}
                onClick={() => {
                  const action = pendingConfirm;
                  setPendingConfirm(null);
                  void action.onConfirm();
                }}
                className="min-h-[38px] rounded-xl bg-[var(--color-primary)] px-4 text-xs font-semibold text-white hover:opacity-90 disabled:opacity-50"
              >
                {pendingConfirm.confirmLabel}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
