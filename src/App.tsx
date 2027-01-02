import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ShieldCheck } from 'lucide-react';
import { ConfirmDialog } from './components/common/ConfirmDialog';
import { Toast, type ToastMessage } from './components/common/Toast';
import { Sidebar } from './components/layout/Sidebar';
import { TopHeader } from './components/layout/TopHeader';
import { CreateProjectModal } from './components/modals/CreateProjectModal';
import { KeyboardShortcutsModal } from './components/modals/KeyboardShortcutsModal';
import { zyrquenRepository } from './services/storageRepository';
import type {
  ActivityCategory,
  FileFolder,
  FileFormat,
  Project,
  ProjectStatus,
  ResourceItem,
  RouteKey,
  UserPreferences,
  WorkspaceFile,
  ZyrquenSnapshot,
} from './types/zyrquen';
import { createId } from './utils/formatters';
import { authSessionStore, handleBrowserAuthCallback } from './services/authController';
import { loadRemoteWorkspace } from './services/remoteWorkspace';
import { fetchWorkspaceSnapshot, fetchWorkspaceStatus, saveWorkspacePreferences } from './services/workspaceApi';
import { toZyrquenSnapshot } from './services/workspaceSnapshotAdapter';
import {
  applySnapshotSync,
  createWorkspaceSyncDeps,
  planSnapshotSync,
  WorkspaceSyncError,
} from './services/workspaceSync';
import { AgentChat } from './components/agent/AgentChat';
import type { AgentWorkspaceTab } from './views/AgentWorkflowView';

// Lazy-loaded route views
const ActivityView = lazy(() => import('./views/ActivityView').then((m) => ({ default: m.ActivityView })));
const HomeDashboard = lazy(() => import('./views/HomeDashboard').then((m) => ({ default: m.HomeDashboard })));
const ProjectsView = lazy(() => import('./views/ProjectsView').then((m) => ({ default: m.ProjectsView })));
const ResourcesView = lazy(() => import('./views/ResourcesView').then((m) => ({ default: m.ResourcesView })));
const SettingsView = lazy(() => import('./views/SettingsView').then((m) => ({ default: m.SettingsView })));
const SystemCenterView = lazy(() => import('./views/SystemCenterView').then((m) => ({ default: m.SystemCenterView })));
const TerminalView = lazy(() => import('./views/TerminalView').then((m) => ({ default: m.TerminalView })));
const ToolsView = lazy(() => import('./views/ToolsView').then((m) => ({ default: m.ToolsView })));
const AgentWorkflowView = lazy(() => import('./views/AgentWorkflowView').then((m) => ({ default: m.AgentWorkflowView })));
const DatasetExplorerView = lazy(() => import('./views/DatasetExplorerView').then((m) => ({ default: m.DatasetExplorerView })));
const WorkspaceView = lazy(() => import('./views/WorkspaceView').then((m) => ({ default: m.WorkspaceView })));

const VALID_ROUTES: RouteKey[] = [
  'home',
  'projects',
  'workspace',
  'agent',
  'terminal',
  'datasets',
  'resources',
  'tools',
  'activity',
  'settings',
  'system',
];

function readRouteFromHash(fallback: RouteKey): RouteKey {
  const hash = window.location.hash.replace(/^#\/?/, '').trim() as RouteKey;
  return VALID_ROUTES.includes(hash) ? hash : fallback;
}

export default function App() {
  const [snapshot, setSnapshot] = useState<ZyrquenSnapshot>(() =>
    zyrquenRepository.loadSnapshot()
  );

  const [activeRoute, setActiveRoute] = useState<RouteKey>(() => {
    const initial = readRouteFromHash(snapshot.preferences.defaultRoute);
    return initial === 'terminal' ? 'agent' : initial;
  });
  const [agentTab, setAgentTab] = useState<AgentWorkspaceTab>(() =>
    readRouteFromHash(snapshot.preferences.defaultRoute) === 'terminal' ? 'terminal' : 'chat'
  );
  const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(
    () => snapshot.preferences.sidebarCollapsedByDefault
  );
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [dataMode, setDataMode] = useState<'local' | 'remote'>('local');
  const [syncStatus, setSyncStatus] = useState<string | null>(null);
  const [syncTick, setSyncTick] = useState(0);
  const [apiReachable, setApiReachable] = useState<boolean | null>(null);
  const [dbConnected, setDbConnected] = useState(false);
  const lastSyncedSnapshotRef = useRef<ZyrquenSnapshot | null>(null);
  const syncInFlightRef = useRef(false);
  const syncBlockedRef = useRef(false);

  const [activeProjectId, setActiveProjectId] = useState<string | null>(
    () => snapshot.projects[0]?.id ?? null
  );
  const [activeFolder, setActiveFolder] = useState<FileFolder | null>('documents');
  const [activeFileId, setActiveFileId] = useState<string | null>(
    () =>
      snapshot.files.find((f) => f.projectId === snapshot.projects[0]?.id)?.id ??
      null
  );
  const [sandboxFocus, setSandboxFocus] = useState<{
    workspaceId: string;
    filePath?: string;
    seq: number;
  } | null>(null);

  const [projectModalOpen, setProjectModalOpen] = useState(false);
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  const [editingProject, setEditingProject] = useState<Project | null>(null);

  const [confirmState, setConfirmState] = useState<{
    title: string;
    description: string;
    confirmLabel: string;
    destructive?: boolean;
    onConfirm: () => void;
  } | null>(null);

  const [toast, setToast] = useState<ToastMessage | null>(null);

  const notify = useCallback((text: string, tone: ToastMessage['tone'] = 'success') => {
    setToast({ id: createId('toast'), text, tone });
  }, []);

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(null), 3200);
    return () => window.clearTimeout(timer);
  }, [toast]);

  // Monitor real API/database availability for TopHeader and footer status bar
  useEffect(() => {
    let cancelled = false;
    const checkStatus = async () => {
      try {
        const ws = await fetchWorkspaceStatus({ timeoutMs: 5000 });
        if (cancelled) return;
        setApiReachable(true);
        const persistence = ws.persistence as { connected?: boolean } | undefined;
        setDbConnected(persistence?.connected === true);
      } catch {
        if (!cancelled) {
          setApiReachable(false);
          setDbConnected(false);
        }
      }
    };
    void checkStatus();
    const timer = window.setInterval(() => void checkStatus(), 25000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, []);

  // Sync changes to LocalRepository
  useEffect(() => {
    if (dataMode === 'local') {
      zyrquenRepository.saveSnapshot(snapshot);
    }
  }, [snapshot, dataMode]);

  useEffect(() => {
    if (dataMode !== 'remote' || syncInFlightRef.current || syncBlockedRef.current) return;
    const previous = lastSyncedSnapshotRef.current;
    if (!previous) return;
    const hasDemoData = [
      ...snapshot.projects,
      ...snapshot.files,
      ...snapshot.resources,
      ...snapshot.activities,
    ].some((item) => item.isDemoData);
    if (hasDemoData) {
      syncBlockedRef.current = true;
      setSyncStatus('หยุดซิงก์: พบข้อมูล Demo ในโหมด Workspace จริง');
      return;
    }
    const operations = planSnapshotSync(previous, snapshot);
    if (operations.length === 0) return;
    syncInFlightRef.current = true;
    setSyncStatus('กำลังซิงก์ Workspace จริง...');
    applySnapshotSync(
      operations,
      createWorkspaceSyncDeps(() => authSessionStore.getAccessToken()),
    )
      .then(() => {
        lastSyncedSnapshotRef.current = snapshot;
        setSyncStatus('ซิงก์ Workspace จริงแล้ว · ' + operations.length + ' คำสั่ง');
      })
      .catch((error: unknown) => {
        syncBlockedRef.current = true;
        const completed =
          error instanceof WorkspaceSyncError ? error.completedOperations : 0;
        setSyncStatus(
          'ซิงก์ไม่สำเร็จ: ' +
            (error instanceof Error ? error.message : 'WORKSPACE_SYNC_FAILED') +
            ' · สำเร็จ ' + completed + '/' + operations.length + ' คำสั่ง',
        );
      })
      .finally(() => {
        syncInFlightRef.current = false;
        setSyncTick((value) => value + 1);
      });
  }, [snapshot, dataMode, syncTick]);

  // Apply reduce-motion preference cleanly on root html element
  useEffect(() => {
    document.documentElement.classList.toggle(
      'reduce-motion',
      snapshot.preferences.reduceMotion
    );
  }, [snapshot.preferences.reduceMotion]);

  // Keep SPA hash navigation synchronized (zero reload) — redirect legacy #/terminal to Agent Terminal tab
  useEffect(() => {
    if (window.location.hash.replace(/^#\/?/, '').trim() === 'terminal') {
      window.history.replaceState(null, '', '#/agent');
    }
    const onHashChange = () => {
      const next = readRouteFromHash(snapshot.preferences.defaultRoute);
      if (next === 'terminal') {
        setActiveRoute('agent');
        setAgentTab('terminal');
        window.history.replaceState(null, '', '#/agent');
        return;
      }
      setActiveRoute(next);
    };
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, [snapshot.preferences.defaultRoute]);

  const navigate = useCallback((route: RouteKey) => {
    if (route === 'terminal') {
      setActiveRoute('agent');
      setAgentTab('terminal');
      if (window.location.hash !== '#/agent') {
        window.history.replaceState(null, '', '#/agent');
      }
      window.scrollTo({ top: 0, behavior: 'auto' });
      return;
    }
    if (route === 'agent') {
      setActiveRoute('agent');
      setAgentTab('chat');
      if (window.location.hash !== '#/agent') {
        window.history.replaceState(null, '', '#/agent');
      }
      window.scrollTo({ top: 0, behavior: 'auto' });
      return;
    }
    setActiveRoute(route);
    if (window.location.hash !== `#/${route}`) {
      window.history.replaceState(null, '', `#/${route}`);
    }
    window.scrollTo({ top: 0, behavior: 'auto' });
  }, []);

  // Global keyboard shortcuts ('?', 'N', and 'G' + key quick-navigation chords)
  const pendingNavChordRef = useRef(false);
  const navChordTimerRef = useRef<number | null>(null);

  useEffect(() => {
    const clearChord = () => {
      pendingNavChordRef.current = false;
      if (navChordTimerRef.current !== null) {
        window.clearTimeout(navChordTimerRef.current);
        navChordTimerRef.current = null;
      }
    };

    const isEditableTarget = (target: EventTarget | null) => {
      if (!(target instanceof HTMLElement)) return false;
      const tag = target.tagName;
      return (
        tag === 'INPUT' ||
        tag === 'TEXTAREA' ||
        tag === 'SELECT' ||
        target.isContentEditable ||
        Boolean(target.closest('[contenteditable="true"]'))
      );
    };

    const NAV_CHORD_MAP: Record<string, RouteKey> = {
      h: 'home',
      p: 'projects',
      w: 'workspace',
      a: 'agent',
      t: 'terminal',
      r: 'resources',
      o: 'tools',
      c: 'activity',
      d: 'datasets',
      y: 'system',
      s: 'settings',
    };

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.ctrlKey || event.metaKey || event.altKey) {
        clearChord();
        return;
      }
      if (isEditableTarget(event.target)) {
        clearChord();
        return;
      }

      if (event.key === '?') {
        event.preventDefault();
        clearChord();
        setShortcutsOpen((prev) => !prev);
        return;
      }

      // Skip navigation/creation shortcuts while another modal is open
      if (shortcutsOpen || projectModalOpen || confirmState) {
        clearChord();
        return;
      }

      const key = event.key.toLowerCase();

      if (pendingNavChordRef.current) {
        clearChord();
        const targetRoute = NAV_CHORD_MAP[key];
        if (targetRoute) {
          event.preventDefault();
          navigate(targetRoute);
        }
        return;
      }

      if (key === 'g' && !event.shiftKey) {
        pendingNavChordRef.current = true;
        navChordTimerRef.current = window.setTimeout(() => {
          pendingNavChordRef.current = false;
          navChordTimerRef.current = null;
        }, 900);
        return;
      }

      if (key === 'n' && !event.shiftKey) {
        event.preventDefault();
        setEditingProject(null);
        setProjectModalOpen(true);
      }
    };

    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
      clearChord();
    };
  }, [navigate, shortcutsOpen, projectModalOpen, confirmState]);

  const authCallbackStarted = useRef(false);
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const isCallbackPath =
      window.location.pathname === '/auth/callback' ||
      window.location.pathname === '/auth/callback/';
    const isRedirectedCallback =
      params.has('state') && (params.has('code') || params.has('error'));
    if ((!isCallbackPath && !isRedirectedCallback) || authCallbackStarted.current) return;
    authCallbackStarted.current = true;
    const callbackUrl = window.location.href;
    handleBrowserAuthCallback(callbackUrl)
      .then(async () => {
        window.history.replaceState(null, '', '/#/settings');
        setActiveRoute('settings');
        try {
          const result = await loadRemoteWorkspace(
            {
              getAccessToken: () => authSessionStore.getAccessToken(),
              fetchSnapshot: (token) => fetchWorkspaceSnapshot(token),
              savePreferences: (token, prefs) =>
                saveWorkspacePreferences(token, prefs as unknown as Record<string, unknown>),
              adapt: toZyrquenSnapshot,
            },
            snapshot.preferences,
          );
          const remoteSnapshot = result.snapshot;
          lastSyncedSnapshotRef.current = remoteSnapshot;
          syncBlockedRef.current = false;
          setDataMode('remote');
          setSnapshot(remoteSnapshot);
          setActiveProjectId(remoteSnapshot.projects[0]?.id ?? null);
          setActiveFileId(
            remoteSnapshot.files.find((f) => f.projectId === remoteSnapshot.projects[0]?.id)?.id ?? null,
          );
          setSyncStatus('ใช้ Workspace จริงแล้ว');
          notify('เข้าสู่ระบบและโหลด Workspace จริงแล้ว');
        } catch (error: unknown) {
          notify(
            'เข้าสู่ระบบสำเร็จ แต่โหลด Workspace จริงไม่สำเร็จ: ' +
              (error instanceof Error ? error.message : 'REMOTE_WORKSPACE_LOAD_FAILED'),
          );
        }
      })
      .catch((error: unknown) => {
        window.history.replaceState(null, '', '/#/settings');
        setActiveRoute('settings');
        notify(
          'เข้าสู่ระบบไม่สำเร็จ: ' +
            (error instanceof Error ? error.message : 'AUTH_CALLBACK_FAILED'),
        );
      });
  }, [notify]);

  const handleRemoteWorkspaceLoaded = useCallback(
    (remoteSnapshot: ZyrquenSnapshot) => {
      lastSyncedSnapshotRef.current = remoteSnapshot;
      syncBlockedRef.current = false;
      setDataMode('remote');
      setSnapshot(remoteSnapshot);
      setActiveProjectId(remoteSnapshot.projects[0]?.id ?? null);
      setActiveFileId(
        remoteSnapshot.files.find((f) => f.projectId === remoteSnapshot.projects[0]?.id)?.id ??
          null,
      );
      setSyncStatus('ใช้ Workspace จริงแล้ว');
      notify('สลับไป Workspace จริงแล้ว');
    },
    [notify],
  );

  const recordActivity = useCallback(
    (title: string, detail: string, category: ActivityCategory, projectId?: string) => {
      const entry = {
        id: createId('act'),
        title,
        detail,
        category,
        projectId,
        timestamp: new Date().toISOString(),
        isDemoData: false,
      };
      setSnapshot((prev) => ({
        ...prev,
        activities: [entry, ...prev.activities],
      }));
    },
    []
  );

  const activeProject = useMemo(
    () => snapshot.projects.find((p) => p.id === activeProjectId) ?? null,
    [snapshot.projects, activeProjectId]
  );

  const handleOpenCreateModal = () => {
    setEditingProject(null);
    setProjectModalOpen(true);
  };

  const handleOpenEditModal = (project: Project) => {
    setEditingProject(project);
    setProjectModalOpen(true);
  };

  const handleSubmitProjectModal = (payload: {
    name: string;
    description: string;
    category: string;
    owner: string;
    status: ProjectStatus;
  }) => {
    const now = new Date().toISOString();
    if (editingProject) {
      setSnapshot((prev) => ({
        ...prev,
        projects: prev.projects.map((p) =>
          p.id === editingProject.id ? { ...p, ...payload, updatedAt: now } : p
        ),
        activities: [
          {
            id: createId('act'),
            title: `แก้ไขโปรเจกต์ ${payload.name}`,
            detail: `อัปเดตรายละเอียดและสถานะโปรเจกต์`,
            category: 'project',
            projectId: editingProject.id,
            timestamp: now,
            isDemoData: false,
          },
          ...prev.activities,
        ],
      }));
      notify(`บันทึกการแก้ไขโปรเจกต์ "${payload.name}" แล้ว`);
      return;
    }

    const newProjectId = createId('proj');
    const newProject: Project = {
      id: newProjectId,
      ...payload,
      createdAt: now,
      updatedAt: now,
      isDemoData: false,
    };
    const starterFile: WorkspaceFile = {
      id: createId('file'),
      projectId: newProjectId,
      name: 'overview.md',
      folder: 'documents',
      format: 'markdown',
      sizeBytes: 1024,
      createdAt: now,
      updatedAt: now,
      isDemoData: false,
      content: `# ${payload.name}\n\n${payload.description}\n\n## บันทึกเริ่มต้น\n- สร้างในพื้นที่ทำงาน ZYRQUEN\n- แก้ไขหรือเพิ่มไฟล์ได้จากแถบ File Explorer`,
    };

    setSnapshot((prev) => ({
      ...prev,
      projects: [newProject, ...prev.projects],
      files: [starterFile, ...prev.files],
      activities: [
        {
          id: createId('act'),
          title: `สร้างโปรเจกต์ ${payload.name}`,
          detail: `หมวดหมู่: ${payload.category} · พร้อมไฟล์เริ่มต้น overview.md`,
          category: 'project',
          projectId: newProjectId,
          timestamp: now,
          isDemoData: false,
        },
        ...prev.activities,
      ],
    }));

    setActiveProjectId(newProjectId);
    navigate('workspace');
    notify(`สร้างโปรเจกต์ "${payload.name}" แล้ว`);
  };

  const handleDuplicateProject = (project: Project) => {
    const now = new Date().toISOString();
    const copyId = createId('proj');
    const copyName = `${project.name} (สำเนา)`;
    const copiedFiles = snapshot.files
      .filter((f) => f.projectId === project.id)
      .map((f) => ({
        ...f,
        id: createId('file'),
        projectId: copyId,
        createdAt: now,
        updatedAt: now,
        isDemoData: false,
      }));

    setSnapshot((prev) => ({
      ...prev,
      projects: [
        {
          ...project,
          id: copyId,
          name: copyName,
          status: 'draft',
          createdAt: now,
          updatedAt: now,
          isDemoData: false,
        },
        ...prev.projects,
      ],
      files: [...copiedFiles, ...prev.files],
      activities: [
        {
          id: createId('act'),
          title: `สร้างสำเนาโปรเจกต์ ${copyName}`,
          detail: `คัดลอกพร้อมไฟล์จำนวน ${copiedFiles.length} ไฟล์`,
          category: 'project',
          projectId: copyId,
          timestamp: now,
          isDemoData: false,
        },
        ...prev.activities,
      ],
    }));
    notify(`สร้างสำเนา "${copyName}" แล้ว`);
  };

  const handleRequestDeleteProject = (project: Project) => {
    setConfirmState({
      title: 'ลบโปรเจกต์นี้หรือไม่?',
      description: `โปรเจกต์ "${project.name}" และไฟล์ทั้งหมดภายในโปรเจกต์จะถูกลบออกจากเบราว์เซอร์นี้`,
      confirmLabel: 'ลบโปรเจกต์',
      destructive: true,
      onConfirm: () => {
        const now = new Date().toISOString();
        const remainingProjects = snapshot.projects.filter((p) => p.id !== project.id);
        if (activeProjectId === project.id) {
          setActiveProjectId(remainingProjects[0]?.id ?? null);
        }
        setSnapshot((prev) => ({
          ...prev,
          projects: prev.projects.filter((p) => p.id !== project.id),
          files: prev.files.filter((f) => f.projectId !== project.id),
          resources: prev.resources.map((r) =>
            r.projectId === project.id ? { ...r, projectId: null } : r
          ),
          activities: [
            {
              id: createId('act'),
              title: `ลบโปรเจกต์ ${project.name}`,
              detail: 'นำออกจากพื้นที่ทำงานในเบราว์เซอร์แล้ว',
              category: 'project',
              timestamp: now,
              isDemoData: false,
            },
            ...prev.activities,
          ],
        }));
        setConfirmState(null);
        notify(`ลบโปรเจกต์ "${project.name}" แล้ว`, 'default');
      },
    });
  };

  const handleUpdateProjectInline = (
    projectId: string,
    patch: Partial<Pick<Project, 'name' | 'description' | 'status'>>
  ) => {
    const now = new Date().toISOString();
    setSnapshot((prev) => ({
      ...prev,
      projects: prev.projects.map((p) =>
        p.id === projectId ? { ...p, ...patch, updatedAt: now } : p
      ),
    }));
    if (patch.status) {
      const target = snapshot.projects.find((p) => p.id === projectId);
      recordActivity(
        `อัปเดตสถานะโปรเจกต์ ${target?.name ?? ''}`,
        `เปลี่ยนสถานะเรียบร้อยแล้ว`,
        'project',
        projectId
      );
      notify('อัปเดตสถานะโปรเจกต์แล้ว');
    }
  };

  const handleCreateFile = (
    projectId: string,
    name: string,
    folder: FileFolder,
    format: FileFormat
  ): WorkspaceFile => {
    const now = new Date().toISOString();
    const defaultContent =
      format === 'json'
        ? '{\n  "note": "ข้อมูลใหม่ใน Workspace"\n}'
        : format === 'csv'
          ? 'คอลัมน์1,คอลัมน์2,หมายเหตุ\nตัวอย่าง A,100,เริ่มต้น'
          : format === 'checklist'
            ? 'รายการตรวจสอบใหม่'
            : `# ${name}\n\nเริ่มพิมพ์รายละเอียดของคุณที่นี่...`;

    const file: WorkspaceFile = {
      id: createId('file'),
      projectId,
      name,
      folder,
      format,
      sizeBytes: Math.max(new Blob([defaultContent]).size, 1024),
      content: defaultContent,
      checklist:
        format === 'checklist'
          ? [{ id: createId('chk'), text: 'รายการเริ่มต้น', done: false }]
          : undefined,
      createdAt: now,
      updatedAt: now,
      isDemoData: false,
    };

    setSnapshot((prev) => ({
      ...prev,
      files: [file, ...prev.files],
      projects: prev.projects.map((p) =>
        p.id === projectId ? { ...p, updatedAt: now } : p
      ),
      activities: [
        {
          id: createId('act'),
          title: `สร้างไฟล์ ${name}`,
          detail: `สร้างในรูปแบบ ${format.toUpperCase()}`,
          category: 'file',
          projectId,
          timestamp: now,
          isDemoData: false,
        },
        ...prev.activities,
      ],
    }));
    notify(`สร้างไฟล์ "${name}" แล้ว`);
    return file;
  };

  const handleUpdateFile = (
    fileId: string,
    patch: Partial<Pick<WorkspaceFile, 'name' | 'content' | 'checklist' | 'sizeBytes'>>
  ) => {
    const now = new Date().toISOString();
    setSnapshot((prev) => {
      const target = prev.files.find((f) => f.id === fileId);
      return {
        ...prev,
        files: prev.files.map((f) =>
          f.id === fileId ? { ...f, ...patch, updatedAt: now, isDemoData: false } : f
        ),
        projects: target
          ? prev.projects.map((p) =>
              p.id === target.projectId ? { ...p, updatedAt: now } : p
            )
          : prev.projects,
      };
    });
  };

  const handleDuplicateFile = (file: WorkspaceFile): WorkspaceFile => {
    const now = new Date().toISOString();
    const copy: WorkspaceFile = {
      ...file,
      id: createId('file'),
      name: `${file.name}-copy`,
      createdAt: now,
      updatedAt: now,
      isDemoData: false,
      checklist: file.checklist?.map((i) => ({ ...i, id: createId('chk') })),
    };
    setSnapshot((prev) => ({
      ...prev,
      files: [copy, ...prev.files],
      activities: [
        {
          id: createId('act'),
          title: `สร้างสำเนาไฟล์ ${copy.name}`,
          detail: `คัดลอกจาก ${file.name}`,
          category: 'file',
          projectId: file.projectId,
          timestamp: now,
          isDemoData: false,
        },
        ...prev.activities,
      ],
    }));
    notify(`สร้างสำเนาไฟล์ "${copy.name}" แล้ว`);
    return copy;
  };

  const handleRequestDeleteFile = (file: WorkspaceFile) => {
    setConfirmState({
      title: 'ลบไฟล์นี้หรือไม่?',
      description: `ไฟล์ "${file.name}" จะถูกลบออกจากโปรเจกต์ในเบราว์เซอร์ของคุณ`,
      confirmLabel: 'ลบไฟล์',
      destructive: true,
      onConfirm: () => {
        const now = new Date().toISOString();
        setSnapshot((prev) => ({
          ...prev,
          files: prev.files.filter((f) => f.id !== file.id),
          activities: [
            {
              id: createId('act'),
              title: `ลบไฟล์ ${file.name}`,
              detail: 'นำออกจาก File Explorer แล้ว',
              category: 'file',
              projectId: file.projectId,
              timestamp: now,
              isDemoData: false,
            },
            ...prev.activities,
          ],
        }));
        setConfirmState(null);
        notify(`ลบไฟล์ "${file.name}" แล้ว`, 'default');
      },
    });
  };

  const handleAddResource = (
    payload: Omit<ResourceItem, 'id' | 'addedAt' | 'isDemoData'>
  ) => {
    const now = new Date().toISOString();
    const item: ResourceItem = {
      ...payload,
      id: createId('res'),
      addedAt: now,
      isDemoData: false,
    };
    setSnapshot((prev) => ({
      ...prev,
      resources: [item, ...prev.resources],
      activities: [
        {
          id: createId('act'),
          title: `นำเข้าไฟล์ ${payload.name}`,
          detail: `เพิ่มใน Data & Resources (เฉพาะข้อมูลตัวอย่างในเครื่อง)`,
          category: 'resource',
          projectId: payload.projectId ?? undefined,
          timestamp: now,
          isDemoData: false,
        },
        ...prev.activities,
      ],
    }));
    notify(`นำเข้า "${payload.name}" เข้าสู่ Data & Resources แล้ว`);
  };

  const handleAssignResourceProject = (resourceId: string, projectId: string | null) => {
    setSnapshot((prev) => ({
      ...prev,
      resources: prev.resources.map((r) =>
        r.id === resourceId ? { ...r, projectId } : r
      ),
    }));
    notify('อัปเดตการผูกโปรเจกต์ของทรัพยากรแล้ว');
  };

  const handleRequestDeleteResource = (resource: ResourceItem) => {
    setConfirmState({
      title: 'ลบทรัพยากรนี้หรือไม่?',
      description: `"${resource.name}" จะถูกลบออกจากคลัง Data & Resources ในเบราว์เซอร์นี้`,
      confirmLabel: 'ลบทรัพยากร',
      destructive: true,
      onConfirm: () => {
        const now = new Date().toISOString();
        setSnapshot((prev) => ({
          ...prev,
          resources: prev.resources.filter((r) => r.id !== resource.id),
          activities: [
            {
              id: createId('act'),
              title: `ลบทรัพยากร ${resource.name}`,
              detail: 'นำออกจาก Data & Resources แล้ว',
              category: 'resource',
              timestamp: now,
              isDemoData: false,
            },
            ...prev.activities,
          ],
        }));
        setConfirmState(null);
        notify(`ลบ "${resource.name}" แล้ว`, 'default');
      },
    });
  };

  const handleUpdatePreferences = (patch: Partial<UserPreferences>) => {
    setSnapshot((prev) => ({
      ...prev,
      preferences: { ...prev.preferences, ...patch },
    }));
    if (typeof patch.sidebarCollapsedByDefault === 'boolean') {
      setSidebarCollapsed(patch.sidebarCollapsedByDefault);
    }
    recordActivity('บันทึกการตั้งค่า', 'อัปเดตการตั้งค่าพื้นที่ทำงานในเบราว์เซอร์', 'settings');
    notify('บันทึกการตั้งค่าเรียบร้อยแล้ว');
  };


  const handleOpenWorkspace = (projectId?: string) => {
    if (projectId) setActiveProjectId(projectId);
    navigate('workspace');
  };

  return (
    <div className="min-h-screen flex bg-[#070a14] text-[#eef2ff]">
      <Sidebar
        activeRoute={activeRoute}
        onNavigate={navigate}
        collapsed={sidebarCollapsed}
        onToggleCollapse={() => setSidebarCollapsed((prev) => !prev)}
        mobileOpen={mobileMenuOpen}
        onCloseMobile={() => setMobileMenuOpen(false)}
        preferences={snapshot.preferences}
      />

      <div className="flex-1 min-w-0 flex flex-col">
        <TopHeader
          activeRoute={activeRoute}
          activeProjectName={activeProject?.name}
          preferences={snapshot.preferences}
          projects={snapshot.projects}
          files={snapshot.files}
          resources={snapshot.resources}
          activities={snapshot.activities}
          apiReachable={apiReachable}
          dbConnected={dbConnected}
          onOpenMobileMenu={() => setMobileMenuOpen(true)}
          onCreateProject={handleOpenCreateModal}
          onNavigate={navigate}
          onOpenWorkspace={handleOpenWorkspace}
          onOpenShortcuts={() => setShortcutsOpen(true)}
        />

        <div className="flex-1 min-w-0">
          <Suspense fallback={<div className="p-6 text-sm text-slate-400">กำลังโหลดหน้า...</div>}>
          {activeRoute === 'home' && (
            <HomeDashboard
              preferences={snapshot.preferences}
              projects={snapshot.projects}
              files={snapshot.files}
              resources={snapshot.resources}
              activities={snapshot.activities}
              onCreateProject={handleOpenCreateModal}
              onOpenWorkspace={handleOpenWorkspace}
              onNavigate={navigate}
              onQuickImportResource={() => navigate('resources')}
            />
          )}

          {activeRoute === 'projects' && (
            <ProjectsView
              projects={snapshot.projects}
              files={snapshot.files}
              onCreateProject={handleOpenCreateModal}
              onEditProject={handleOpenEditModal}
              onDuplicateProject={handleDuplicateProject}
              onRequestDeleteProject={handleRequestDeleteProject}
              onOpenWorkspace={handleOpenWorkspace}
            />
          )}

          {activeRoute === 'workspace' && (
            <WorkspaceView
              projects={snapshot.projects}
              activeProjectId={activeProjectId}
              files={snapshot.files}
              activities={snapshot.activities}
              onSelectProject={(projectId) => {
                setActiveProjectId(projectId);
                const firstFile = snapshot.files.find((f) => f.projectId === projectId);
                setActiveFolder(firstFile?.folder ?? null);
                setActiveFileId(firstFile?.id ?? null);
              }}
              onUpdateProject={handleUpdateProjectInline}
              onCreateProject={handleOpenCreateModal}
              onCreateFile={handleCreateFile}
              onUpdateFile={handleUpdateFile}
              onDuplicateFile={handleDuplicateFile}
              onRequestDeleteFile={handleRequestDeleteFile}
              onRecordActivity={recordActivity}
              onNotify={(msg) => notify(msg)}
              externalSelectedFileId={activeFileId}
              externalActiveFolder={activeFolder}
              onSelectedFileChange={(fileId, folder) => {
                setActiveFileId(fileId);
                if (folder !== undefined) setActiveFolder(folder);
              }}
              initialSandboxWorkspaceId={sandboxFocus?.workspaceId ?? null}
              initialSandboxFilePath={sandboxFocus?.filePath ?? null}
              sandboxFocusSeq={sandboxFocus?.seq ?? 0}
              onOpenChat={() => navigate('agent')}
              onOpenTerminal={() => navigate('terminal')}
            />
          )}

          {(activeRoute === 'agent' || activeRoute === 'terminal') && (
            <AgentWorkflowView
              projects={snapshot.projects}
              files={snapshot.files}
              dataMode={dataMode}
              getAccessToken={() => authSessionStore.getAccessToken()}
              onNotify={(msg) => notify(msg)}
              activeTab={activeRoute === 'terminal' ? 'terminal' : agentTab}
              onTabChange={setAgentTab}
              agentChat={
                <AgentChat
                  projects={snapshot.projects}
                  files={snapshot.files}
                  activeProjectId={activeProjectId}
                  dataMode={dataMode}
                  getAccessToken={() => authSessionStore.getAccessToken()}
                  onNotify={(msg) => notify(msg)}
                  onOpenTerminal={() => setAgentTab('terminal')}
                  onOpenSettings={() => navigate('settings')}
                  onOpenInWorkspace={(workspaceId, filePath) => {
                    setSandboxFocus((prev) => ({
                      workspaceId,
                      filePath,
                      seq: (prev?.seq ?? 0) + 1,
                    }));
                    navigate('workspace');
                  }}
                />
              }
              terminalPanel={
                <TerminalView
                  projects={snapshot.projects}
                  activeProjectId={activeProjectId}
                  activeFolder={activeFolder}
                  selectedFileId={activeFileId}
                  files={snapshot.files}
                  onSelectProject={(projectId) => {
                    setActiveProjectId(projectId);
                    const firstFile = snapshot.files.find((f) => f.projectId === projectId);
                    setActiveFolder(firstFile?.folder ?? null);
                    setActiveFileId(firstFile?.id ?? null);
                  }}
                  onSelectWorkingDirectory={(folder, fileId) => {
                    setActiveFolder(folder);
                    if (fileId !== undefined) setActiveFileId(fileId);
                  }}
                  onOpenFileInWorkspace={(projectId, fileId) => {
                    const file = snapshot.files.find((f) => f.id === fileId);
                    setActiveProjectId(projectId);
                    setActiveFolder(file?.folder ?? null);
                    setActiveFileId(fileId);
                    navigate('workspace');
                  }}
                  onRecordActivity={recordActivity}
                  onNotify={(msg) => notify(msg)}
                  getAccessToken={() => authSessionStore.getAccessToken()}
                />
              }
            />
          )}

          {activeRoute === 'resources' && (
            <ResourcesView
              resources={snapshot.resources}
              projects={snapshot.projects}
              onAddResource={handleAddResource}
              onAssignResourceProject={handleAssignResourceProject}
              onRequestDeleteResource={handleRequestDeleteResource}
              onNotify={(msg) => notify(msg)}
            />
          )}

          {activeRoute === 'tools' && (
            <ToolsView
              onNotify={(msg) => notify(msg)}
              onLogToolUse={(title, detail) => recordActivity(title, detail, 'tool')}
            />
          )}

          {activeRoute === 'activity' && (
            <ActivityView
              activities={snapshot.activities}
              projects={snapshot.projects}
              onNotify={(msg) => notify(msg)}
            />
          )}

          {activeRoute === 'datasets' && (
            <DatasetExplorerView onNotify={(msg) => notify(msg)} />
          )}

          {activeRoute === 'system' && <SystemCenterView onOpenDatasets={() => navigate('datasets')} />}

          {activeRoute === 'settings' && (
            <SettingsView
              preferences={snapshot.preferences}
              onUpdatePreferences={handleUpdatePreferences}
              onRemoteWorkspaceLoaded={handleRemoteWorkspaceLoaded}
            />
          )}
          </Suspense>
        </div>

        <footer className="mt-auto border-t border-[rgba(148,163,214,0.12)] bg-[#090d1b]/95 px-4 sm:px-6 h-11 flex items-center justify-between gap-4 text-xs text-[#b6c0df] shrink-0">
          <div className="flex items-center gap-3 min-w-0">
            <span className="inline-flex items-center gap-2 whitespace-nowrap">
              <span
                className={`w-2 h-2 rounded-full ${
                  apiReachable === null
                    ? 'bg-[#94a3b8]'
                    : !apiReachable
                      ? 'bg-[#ef4444]'
                      : dbConnected
                        ? 'bg-[#22c55e]'
                        : 'bg-[#f59e0b]'
                }`}
                aria-hidden="true"
              />
              {apiReachable === false
                ? 'API ออฟไลน์'
                : dbConnected
                  ? 'ระบบทำงานปกติ'
                  : 'โหมดในเครื่อง (API พร้อม)'}
            </span>
          </div>

          <div className="hidden md:flex items-center gap-3 text-[#8f9bc2] whitespace-nowrap">
            <span className="w-28 h-[3px] rounded-full bg-gradient-to-r from-[#7c3aed] to-[#2563eb]" aria-hidden="true" />
            <span>พร้อมใช้งาน · ZYRQUEN Platform</span>
          </div>

          <button
            type="button"
            onClick={() => navigate('system')}
            className="inline-flex items-center gap-1.5 text-[#c7d2fe] hover:text-white transition-colors whitespace-nowrap shrink-0 cursor-pointer"
          >
            <ShieldCheck className="w-4 h-4 text-[#60a5fa]" />
            <span>ปลอดภัยด้วย ApprovalGate</span>
          </button>
        </footer>
      </div>

      <CreateProjectModal
        open={projectModalOpen}
        editingProject={editingProject}
        onClose={() => {
          setProjectModalOpen(false);
          setEditingProject(null);
        }}
        onSubmit={handleSubmitProjectModal}
      />

      <KeyboardShortcutsModal
        open={shortcutsOpen}
        onClose={() => setShortcutsOpen(false)}
      />

      <ConfirmDialog
        open={Boolean(confirmState)}
        title={confirmState?.title ?? ''}
        description={confirmState?.description ?? ''}
        confirmLabel={confirmState?.confirmLabel}
        destructive={confirmState?.destructive}
        onConfirm={() => confirmState?.onConfirm()}
        onCancel={() => setConfirmState(null)}
      />

      {dataMode === 'remote' && syncStatus && (
        <div className="fixed bottom-3 left-3 z-50 max-w-[80vw] rounded-md border border-[rgba(148,163,184,0.25)] bg-[#0b1220] px-3 py-2 text-xs text-[#cbd5e1]">
          {syncStatus}
        </div>
      )}
      <Toast toast={toast} onDismiss={() => setToast(null)} />
    </div>
  );
}
