import {
  fetchWorkspaceSnapshot,
  fetchWorkspaceStatus,
  saveWorkspacePreferences,
  WorkspaceApiError,
} from '../services/workspaceApi';
import { fetchAuthConfig, AuthApiError, type AuthConfig } from '../services/authApi';
import { authSessionStore, handleBrowserAuthCallback, startBrowserLogin } from '../services/authController';
import { loadRemoteWorkspace } from '../services/remoteWorkspace';
import { toZyrquenSnapshot } from '../services/workspaceSnapshotAdapter';
import { useEffect, useRef, useState, type FormEvent } from 'react';
import type { RouteKey, UserPreferences, ZyrquenSnapshot } from '../types/zyrquen';
import { NAV_ITEMS } from '../components/layout/Sidebar';

interface SettingsViewProps {
  preferences: UserPreferences;
  onUpdatePreferences: (patch: Partial<UserPreferences>) => void;
  onRemoteWorkspaceLoaded?: (snapshot: ZyrquenSnapshot) => void;
}

type WorkspaceReadiness = {
  ok: boolean;
  state: 'READY' | 'BLOCKED';
  authentication: { configured: boolean; state: string };
  persistence: { configured: boolean; connected: boolean };
  blockers: string[];
  dataSource: string;
};

export function SettingsView({
  preferences,
  onUpdatePreferences,
  onRemoteWorkspaceLoaded,
}: SettingsViewProps) {
  const [displayName, setDisplayName] = useState(preferences.displayName);
  const [roleLabel, setRoleLabel] = useState(preferences.roleLabel);

  const [backendStatus, setBackendStatus] = useState<WorkspaceReadiness | null>(null);
  const [backendStatusError, setBackendStatusError] = useState<string | null>(null);
  const [backendStatusRetry, setBackendStatusRetry] = useState(0);
  const [authConfig, setAuthConfig] = useState<AuthConfig | null>(null);
  const [authConfigError, setAuthConfigError] = useState<string | null>(null);
  const [authSession, setAuthSession] = useState(() => authSessionStore.getState());
  const [loginPending, setLoginPending] = useState(false);
  const [loginError, setLoginError] = useState<string | null>(null);
  const [remoteLoadPending, setRemoteLoadPending] = useState(false);
  const [remoteLoadError, setRemoteLoadError] = useState<string | null>(null);
  const [remoteSummary, setRemoteSummary] = useState<string | null>(null);
  const [popupBlocked, setPopupBlocked] = useState(false);
  const popupRef = useRef<Window | null>(null);
  const popupPollRef = useRef<number | null>(null);
  const loadRemoteWorkspaceRef = useRef<(() => Promise<void>) | null>(null);

  const clearPopupTracking = () => {
    if (popupPollRef.current !== null) {
      window.clearInterval(popupPollRef.current);
      popupPollRef.current = null;
    }
    popupRef.current = null;
  };

  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      if (event.origin !== window.location.origin) return;
      if (!popupRef.current || event.source !== popupRef.current) return;
      const data: unknown = event.data;
      if (
        !data ||
        typeof data !== 'object' ||
        (data as { type?: unknown }).type !== 'ZYRQUEN_OIDC_CALLBACK' ||
        typeof (data as { callbackUrl?: unknown }).callbackUrl !== 'string'
      ) {
        return;
      }
      const callbackUrl = (data as { callbackUrl: string }).callbackUrl;
      try {
        if (new URL(callbackUrl).origin !== window.location.origin) return;
      } catch {
        return;
      }

      clearPopupTracking();
      setPopupBlocked(false);
      handleBrowserAuthCallback(callbackUrl)
        .then(() => {
          setAuthSession(authSessionStore.getState());
          setLoginError(null);
          setLoginPending(false);
          void loadRemoteWorkspaceRef.current?.();
        })
        .catch((error: unknown) => {
          setLoginPending(false);
          setLoginError(error instanceof Error ? error.message : 'AUTH_CALLBACK_FAILED');
        });
    };

    window.addEventListener('message', onMessage);
    return () => {
      window.removeEventListener('message', onMessage);
      clearPopupTracking();
    };
  }, []);

  const handleLogin = async () => {
    if (!authConfig?.configured || loginPending) return;
    setLoginPending(true);
    setLoginError(null);
    setPopupBlocked(false);

    const isInIframe = (() => {
      try {
        return window.self !== window.top;
      } catch {
        return true;
      }
    })();

    if (isInIframe) {
      // Open synchronously in click handler to avoid browser popup blockers.
      const popup = window.open('about:blank', 'zyrquen_oidc_login', 'width=520,height=680');
      if (!popup) {
        setLoginPending(false);
        setPopupBlocked(true);
        setLoginError('เบราว์เซอร์บล็อกหน้าต่างป๊อปอัป กรุณาอนุญาตป๊อปอัปหรือเปิดแอปในแท็บใหม่เพื่อเข้าสู่ระบบ');
        return;
      }
      popupRef.current = popup;
      try {
        const result = await startBrowserLogin();
        if (popup.closed) {
          clearPopupTracking();
          setLoginPending(false);
          return;
        }
        popup.location.href = result.authorizationUrl;
        popupPollRef.current = window.setInterval(() => {
          if (popup.closed) {
            clearPopupTracking();
            setLoginPending(false);
          }
        }, 500);
      } catch (error) {
        if (!popup.closed) popup.close();
        clearPopupTracking();
        setLoginPending(false);
        setLoginError(error instanceof Error ? error.message : 'AUTH_LOGIN_FAILED');
      }
      return;
    }

    try {
      const result = await startBrowserLogin();
      window.location.assign(result.authorizationUrl);
    } catch (error) {
      setLoginPending(false);
      setLoginError(error instanceof Error ? error.message : 'AUTH_LOGIN_FAILED');
    }
  };
  const handleLogout = () => {
    authSessionStore.clear();
    setAuthSession(authSessionStore.getState());
    setRemoteSummary(null);
    setRemoteLoadError(null);
  };
  const handleLoadRemoteWorkspace = async () => {
    if (remoteLoadPending) return;
    setRemoteLoadPending(true);
    setRemoteLoadError(null);
    setRemoteSummary(null);
    try {
      const result = await loadRemoteWorkspace(
        {
          getAccessToken: () => authSessionStore.getAccessToken(),
          fetchSnapshot: (token) => fetchWorkspaceSnapshot(token),
          savePreferences: (token, prefs) =>
            saveWorkspacePreferences(token, prefs as unknown as Record<string, unknown>),
          adapt: toZyrquenSnapshot,
        },
        preferences,
      );
      const snap = result.snapshot;
      onRemoteWorkspaceLoaded?.(result.snapshot);
      setRemoteSummary(
        'โหลด Workspace จริงสำเร็จ: โปรเจกต์ ' + snap.projects.length +
          ' · ไฟล์ ' + snap.files.length +
          ' · ทรัพยากร ' + snap.resources.length +
          ' · กิจกรรม ' + snap.activities.length +
          (result.initializedPreferences ? ' · ตั้งค่าเริ่มต้นครั้งแรกแล้ว' : ''),
      );
    } catch (error) {
      setRemoteLoadError(error instanceof Error ? error.message : 'REMOTE_WORKSPACE_LOAD_FAILED');
    } finally {
      setRemoteLoadPending(false);
    }
  };
  loadRemoteWorkspaceRef.current = handleLoadRemoteWorkspace;

  useEffect(() => {
    const controller = new AbortController();
    fetchWorkspaceStatus({ signal: controller.signal })
      .then((status) => {
        if (typeof status.state !== 'string' || !status.blockers || typeof status.dataSource !== 'string') {
          throw new WorkspaceApiError('WORKSPACE_STATUS_INVALID', 0);
        }
        setBackendStatus(status as unknown as WorkspaceReadiness);
        setBackendStatusError(null);
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        setBackendStatus(null);
        setBackendStatusError(
          error instanceof WorkspaceApiError
            ? error.code
            : error instanceof Error ? error.message : 'STATUS_UNAVAILABLE',
        );
      });
    return () => controller.abort();
  }, [backendStatusRetry]);

  useEffect(() => {
    const controller = new AbortController();
    fetchAuthConfig({ signal: controller.signal })
      .then((config) => {
        setAuthConfig(config);
        setAuthConfigError(null);
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        setAuthConfig(null);
        setAuthConfigError(
          error instanceof AuthApiError
            ? error.code
            : error instanceof Error ? error.message : 'AUTH_CONFIG_UNAVAILABLE',
        );
      });
    return () => controller.abort();
  }, [backendStatusRetry]);

  useEffect(() => {
    setDisplayName(preferences.displayName);
    setRoleLabel(preferences.roleLabel);
  }, [preferences.displayName, preferences.roleLabel]);

  const handleSaveProfile = (event: FormEvent) => {
    event.preventDefault();
    onUpdatePreferences({
      displayName: displayName.trim() || 'ผู้ใช้งาน',
      roleLabel: roleLabel.trim() || 'Product Workspace',
    });
  };

  return (
    <div className="max-w-[920px] mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8 space-y-6">
      <div className="pb-5 border-b border-[rgba(148,163,184,0.12)] space-y-1">
        <h1
          className="text-2xl font-semibold text-[#edf2f7]"
          style={{ fontFamily: 'var(--font-display)' }}
        >
          ตั้งค่า
        </h1>
        <p className="text-sm text-[#8796a9]">
          กำหนดค่าพื้นที่ทำงาน บัญชี และตรวจสอบสถานะการเชื่อมต่อ · ค่าปรับแต่งบันทึกในเบราว์เซอร์นี้
        </p>
      </div>

      {/* Profile Preferences */}
      <form
        onSubmit={handleSaveProfile}
        className="rounded-xl bg-[#0e1522] border border-[rgba(148,163,184,0.14)] p-5 space-y-4"
      >
        <div>
          <h2 className="text-base font-semibold text-[#edf2f7]">โปรไฟล์</h2>
          <p className="text-xs text-[#6f7f94] mt-0.5">แสดงในหน้า Dashboard และส่วนล่างของ Sidebar</p>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label htmlFor="pref-name" className="block text-xs text-[#cbd5e1] mb-1.5">
              ชื่อที่แสดง
            </label>
            <input
              id="pref-name"
              type="text"
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              className="w-full h-10 px-3 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.18)] text-sm text-[#edf2f7] focus:border-[#7aa7d9] focus:outline-none"
            />
          </div>
          <div>
            <label htmlFor="pref-role" className="block text-xs text-[#cbd5e1] mb-1.5">
              บทบาท / ทีม
            </label>
            <input
              id="pref-role"
              type="text"
              value={roleLabel}
              onChange={(e) => setRoleLabel(e.target.value)}
              className="w-full h-10 px-3 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.18)] text-sm text-[#edf2f7] focus:border-[#7aa7d9] focus:outline-none"
            />
          </div>
        </div>

        <div className="flex justify-end">
          <button
            type="submit"
            className="px-4 py-2 rounded-lg bg-[#7aa7d9] hover:bg-[#90b9e5] text-[#07101c] text-xs font-semibold cursor-pointer"
          >
            บันทึกโปรไฟล์
          </button>
        </div>
      </form>

      {/* Workspace Behavior */}
      <section className="rounded-xl bg-[#0e1522] border border-[rgba(148,163,184,0.14)] p-5 space-y-5">
        <div>
          <h2 className="text-base font-semibold text-[#edf2f7]">การแสดงผล</h2>
          <p className="text-xs text-[#6f7f94] mt-0.5">การเปลี่ยนแปลงจะมีผลทันที</p>
        </div>

        <div className="space-y-4 divide-y divide-[rgba(148,163,184,0.10)]">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-1">
            <div>
              <p className="text-sm text-[#edf2f7]">หน้าเริ่มต้นเมื่อเปิดแอป</p>
              <p className="text-xs text-[#6f7f94]">กำหนดหน้าที่จะแสดงเป็นลำดับแรก</p>
            </div>
            <select
              value={preferences.defaultRoute}
              onChange={(e) =>
                onUpdatePreferences({ defaultRoute: e.target.value as RouteKey })
              }
              aria-label="หน้าเริ่มต้นเมื่อเปิดแอป"
              className="h-9 px-3 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.18)] text-xs text-[#edf2f7] focus:border-[#7aa7d9] focus:outline-none"
            >
              {NAV_ITEMS.map((item) => (
                <option key={item.key} value={item.key}>
                  {item.label}
                </option>
              ))}
            </select>
          </div>

          <label className="flex items-center justify-between gap-4 pt-4 cursor-pointer">
            <div>
              <p className="text-sm text-[#edf2f7]">ยุบ Sidebar เป็นค่าเริ่มต้น (Desktop)</p>
              <p className="text-xs text-[#6f7f94]">แสดงเฉพาะไอคอนเพื่อเพิ่มพื้นที่หน้าจอหลัก</p>
            </div>
            <input
              type="checkbox"
              checked={preferences.sidebarCollapsedByDefault}
              onChange={(e) =>
                onUpdatePreferences({ sidebarCollapsedByDefault: e.target.checked })
              }
              className="w-4 h-4 accent-[#7aa7d9] cursor-pointer"
            />
          </label>

          <label className="flex items-center justify-between gap-4 pt-4 cursor-pointer">
            <div>
              <p className="text-sm text-[#edf2f7]">โหมดความหนาแน่นสูง (Compact)</p>
              <p className="text-xs text-[#6f7f94]">ลดระยะห่างภายในการ์ดสรุปบนหน้า Dashboard</p>
            </div>
            <input
              type="checkbox"
              checked={preferences.compactDensity}
              onChange={(e) =>
                onUpdatePreferences({ compactDensity: e.target.checked })
              }
              className="w-4 h-4 accent-[#7aa7d9] cursor-pointer"
            />
          </label>

          <label className="flex items-center justify-between gap-4 pt-4 cursor-pointer">
            <div>
              <p className="text-sm text-[#edf2f7]">ลดการเคลื่อนไหว (Reduce Motion)</p>
              <p className="text-xs text-[#6f7f94]">ปิด Transition ที่ไม่จำเป็นขณะใช้งาน</p>
            </div>
            <input
              type="checkbox"
              checked={preferences.reduceMotion}
              onChange={(e) =>
                onUpdatePreferences({ reduceMotion: e.target.checked })
              }
              className="w-4 h-4 accent-[#7aa7d9] cursor-pointer"
            />
          </label>
        </div>
      </section>

      {/* Live Backend Readiness */}
      <section className="rounded-xl bg-[#0e1522] border border-[rgba(148,163,184,0.14)] p-5 space-y-3">
        <div className="flex items-center justify-between gap-3">
          <h2 className="text-base font-semibold text-[#edf2f7]">สถานะระบบและฐานข้อมูล</h2>
          <div className="flex shrink-0 items-center gap-2">
            <span className={`text-xs font-semibold ${backendStatus?.state === 'READY' ? 'text-emerald-400' : 'text-amber-400'}`}>
              {backendStatus?.state ?? (backendStatusError ? 'UNVERIFIED' : 'CHECKING')}
            </span>
            <button
              type="button"
              onClick={() => {
                setBackendStatus(null);
                setBackendStatusError(null);
                setAuthConfig(null);
                setAuthConfigError(null);
                setAuthSession(authSessionStore.getState());
                setBackendStatusRetry((value) => value + 1);
              }}
              className="rounded-md border border-[rgba(148,163,184,0.25)] px-2 py-1 text-xs font-semibold text-[#cbd5e1]"
            >
              ตรวจอีกครั้ง
            </button>
          </div>
        </div>
        {backendStatus ? (
          <>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div className="rounded-lg bg-[#080d16] p-3">
                <p className="text-xs text-[#8796a9]">Authentication</p>
                <p className="text-sm text-[#edf2f7] mt-1">{backendStatus.authentication.state}</p>
              </div>
              <div className="rounded-lg bg-[#080d16] p-3">
                <p className="text-xs text-[#8796a9]">PostgreSQL</p>
                <p className="text-sm text-[#edf2f7] mt-1">
                  {backendStatus.persistence.configured ? (backendStatus.persistence.connected ? 'CONNECTED' : 'NOT_CONNECTED') : 'NOT_CONFIGURED'}
                </p>
              </div>
            </div>
            <p className="text-xs text-[#9aa7b8]">แหล่งข้อมูลที่ API เตรียมใช้: PostgreSQL · approved: false · executionAllowed: false</p>
            {backendStatus.blockers.length > 0 && (
              <ul className="list-disc pl-5 text-xs text-amber-300 space-y-1">
                {backendStatus.blockers.map((blocker) => <li key={blocker}>{blocker}</li>)}
              </ul>
            )}
            {backendStatus.state === 'READY' && (
              <p className="text-xs text-emerald-300">Backend และฐานข้อมูลพร้อมตาม health check เท่านั้น ยังไม่ใช่หลักฐานการทดสอบ CRUD จากหน้าเว็บ</p>
            )}
          </>
        ) : (
          <p className="text-sm text-[#9aa7b8]">
            {backendStatusError ? `ตรวจสถานะไม่ได้: ${backendStatusError}` : 'กำลังตรวจสอบสถานะจาก Backend จริง...'}
          </p>
        )}
        <div className="rounded-lg border border-[rgba(148,163,184,0.14)] p-3 space-y-2">
          <div className="flex items-center justify-between gap-3">
            <h3 className="text-sm font-semibold text-[#edf2f7]">บัญชีและการเข้าสู่ระบบ</h3>
            <span className={`text-xs font-semibold ${authConfig?.configured ? 'text-emerald-400' : 'text-amber-400'}`}>
              {authConfig?.state ?? (authConfigError ? 'UNVERIFIED' : 'CHECKING')}
            </span>
          </div>
          {authConfig?.configured ? (
            <div className="text-xs text-[#9aa7b8] space-y-1 break-all">
              <p>Issuer: {authConfig.issuer}</p>
              <p>Client: {authConfig.clientId}</p>
              <p>Scopes: {authConfig.scopes.join(' ')}</p>
            </div>
          ) : authConfig ? (
            <ul className="list-disc pl-5 text-xs text-amber-300 space-y-1">
              {authConfig.blockers.map((blocker) => <li key={blocker}>{blocker}</li>)}
            </ul>
          ) : (
            <p className="text-sm text-[#9aa7b8]">
              {authConfigError ? `ตรวจ Auth config ไม่ได้: ${authConfigError}` : 'กำลังตรวจสอบ Auth config จาก Backend จริง...'}
            </p>
          )}
          {authSession.authenticated ? (
            <div className="space-y-2">
              <p className="text-xs text-emerald-300 break-all">
                เข้าสู่ระบบแล้ว: {authSession.subject}
                {authSession.expiresAt
                  ? ' · หมดอายุ ' + new Date(authSession.expiresAt).toLocaleString('th-TH')
                  : ''}
              </p>
              <button
                type="button"
                onClick={handleLogout}
                className="w-full sm:w-auto rounded-md border border-[rgba(148,163,184,0.25)] px-3 py-2 text-xs font-semibold text-[#cbd5e1]"
              >
                ออกจากระบบ
              </button>
              <button
                type="button"
                disabled={remoteLoadPending}
                onClick={handleLoadRemoteWorkspace}
                className="w-full sm:w-auto rounded-md border border-[rgba(148,163,184,0.25)] px-3 py-2 text-xs font-semibold text-[#cbd5e1] disabled:cursor-not-allowed disabled:opacity-50"
              >
                {remoteLoadPending ? 'กำลังโหลด Workspace...' : 'โหลด Workspace จริง'}
              </button>
              {remoteSummary && (
                <p className="text-xs text-emerald-300 break-all">{remoteSummary}</p>
              )}
              {remoteLoadError && (
                <p className="text-xs text-rose-300 break-all">
                  โหลด Workspace ไม่สำเร็จ: {remoteLoadError}
                </p>
              )}
            </div>
          ) : (
            <button
              type="button"
              disabled={!authConfig?.configured || loginPending}
              onClick={handleLogin}
              className="w-full sm:w-auto rounded-md border border-[rgba(148,163,184,0.25)] px-3 py-2 text-xs font-semibold text-[#cbd5e1] disabled:cursor-not-allowed disabled:opacity-50"
            >
              {loginPending
                ? 'กำลังตรวจสอบผู้ให้บริการ...'
                : authConfig?.configured
                  ? 'เข้าสู่ระบบด้วย OIDC (PKCE)'
                  : 'เข้าสู่ระบบไม่ได้: Auth ยังไม่พร้อม'}
            </button>
          )}
          {loginError && (
            <div className="space-y-2">
              <p className="text-xs text-rose-300 break-all">เข้าสู่ระบบไม่สำเร็จ: {loginError}</p>
              {popupBlocked && (
                <a
                  href={window.location.href}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-block rounded-md border border-[rgba(148,163,184,0.25)] px-3 py-1.5 text-xs font-semibold text-[#cbd5e1] hover:text-white"
                >
                  เปิดแอปในแท็บใหม่เพื่อเข้าสู่ระบบ
                </a>
              )}
            </div>
          )}
        </div>
        <p className="text-xs text-[#6f7f94]">
          สถานะด้านบนมาจาก Workspace API Client จริง แต่ข้อมูลในหน้าแอปยังเป็นข้อมูลว่างในเบราว์เซอร์นี้ จนกว่าจะเชื่อม Authentication และโหลด Snapshot จริงครบถ้วน
        </p>
      </section>
    </div>
  );
}
