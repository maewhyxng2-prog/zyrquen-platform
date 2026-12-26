import { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  Download,
  FileCheck2,
  GitBranch,
  HardDrive,
  Lock,
  RefreshCw,
  ShieldCheck,
  TerminalSquare,
} from 'lucide-react';
import { apiRequest, ApiError } from '../lib/api';
import type {
  AppScreen,
  ConnectorMetadataSyncResponse,
  EvidenceIntegrityStatus,
  EvidenceRecordCheck,
  EvidenceVerifyResponse,
  MinerAdminStatusResponse,
  MinerPreflightResponse,
  MinerSummaryResponse,
  SettingsTab,
  SignedAuditExportResponse,
} from '../types';
import { CopyButton } from './CopyButton';
import { EvidenceTierBadge, IntegrityMatchBadge, SandboxStatusBadge } from './EvidenceTierBadge';

function deriveIntegrityStatus(rec: EvidenceRecordCheck): EvidenceIntegrityStatus {
  if (rec.integrity_status) return rec.integrity_status;
  if (!rec.exists || rec.reason === 'file_not_found' || rec.reason === 'read_error') return 'MISSING';
  if (rec.status === 'MISMATCH' || rec.sidecar_match === false || rec.expected_match === false) {
    return 'MISMATCH';
  }
  if (rec.status === 'VERIFIED' || rec.sidecar_match === true || rec.expected_match === true) {
    return 'MATCH';
  }
  return 'UNVERIFIED';
}

function downloadJsonBundle(filename: string, payload: unknown) {
  const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function formatShortSha(sha: string | null | undefined): string {
  if (!sha) return 'N/A';
  return sha.length > 16 ? `${sha.slice(0, 12)}…${sha.slice(-6)}` : sha;
}

function formatBytes(size: number | null | undefined): string {
  if (size === null || size === undefined || !Number.isFinite(size)) return 'N/A';
  if (size < 1024) return `${size} B`;
  return `${(size / 1024).toFixed(1)} KB`;
}

function formatTimestamp(iso: string | undefined): string {
  if (!iso) return 'N/A';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString('th-TH', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}

interface MinerV8RepairSummaryCardProps {
  token: string | null | undefined;
  isAdmin?: boolean;
  onNavigate?: (screen: AppScreen, settingsTab?: SettingsTab) => void;
}

/**
 * Read-only Miner v8 & Sandbox status summary embedded inside Repository Repair views.
 * Never starts mining, never promotes host-executed/unverified records to Docker-verified.
 */
export function MinerV8RepairSummaryCard({
  token,
  isAdmin = false,
  onNavigate,
}: MinerV8RepairSummaryCardProps) {
  const [data, setData] = useState<MinerSummaryResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const res = await apiRequest<MinerSummaryResponse>('/api/miner/summary', { token });
      setData(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'ไม่สามารถอ่านสถานะ Miner v8 ได้');
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    if (!token) return undefined;
    let active = true;
    apiRequest<MinerSummaryResponse>('/api/miner/summary', { token })
      .then((res) => {
        if (active) {
          setData(res);
          setError(null);
        }
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof ApiError ? err.message : 'ไม่สามารถอ่านสถานะ Miner v8 ได้');
        }
      });
    return () => {
      active = false;
    };
  }, [token]);

  if (!token) {
    return (
      <div className="rounded-xl border border-dashed border-[var(--color-border)] bg-[var(--color-surface)] p-3.5 text-xs text-[var(--color-text-secondary)]">
        เข้าสู่ระบบเพื่อดูสถานะ Miner v8 และ Sandbox Preflight แบบเรียลไทม์
      </div>
    );
  }

  const sandboxStatus = data?.sandbox?.status || (error ? 'BLOCKED' : 'UNVERIFIED');
  const tiers = data?.evidence_tiers;
  const queueEntries = Object.entries(data?.queue_counts || {});

  return (
    <section
      aria-label="Miner v8 and Sandbox verification status"
      data-testid="miner-v8-repair-card"
      className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3.5 sm:p-4"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-xs font-semibold text-[var(--color-text)] sm:text-sm">
              Autonomous Miner v8 &amp; Sandbox Status
            </h3>
            {data ? (
              <SandboxStatusBadge status={sandboxStatus} />
            ) : loading ? (
              <span className="font-mono text-[11px] text-[var(--color-text-muted)]">Checking…</span>
            ) : (
              <SandboxStatusBadge status="BLOCKED" />
            )}
          </div>
          <p className="mt-1 break-words font-mono text-[11px] text-[var(--color-text-muted)]">
            {data
              ? `reason=${data.sandbox.reason} · network=${data.sandbox.network} · host_fallback=disabled`
              : error || 'Read-only status check'}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => void load()}
            disabled={loading}
            className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-2.5 text-[11px] font-medium text-[var(--color-text)] transition-colors hover:border-[var(--color-accent)]/60 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} aria-hidden="true" />
            Refresh
          </button>
          {isAdmin && onNavigate && (
            <button
              type="button"
              onClick={() => onNavigate('settings', 'admin')}
              className="inline-flex min-h-[34px] items-center gap-1 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-2.5 text-[11px] font-medium text-[var(--color-accent)] transition-colors hover:border-[var(--color-accent)]/60"
            >
              Preflight &amp; SHA-256
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          )}
        </div>
      </div>

      {error && (
        <div className="mt-2.5 rounded-lg border border-[var(--color-danger)]/35 bg-[var(--color-danger)]/10 px-3 py-2 text-xs text-[var(--color-danger)]">
          {error} — แสดงเป็น BLOCKED (ไม่ใช้ผลจำลอง)
        </div>
      )}

      {/* Distinct Evidence Tier Counters */}
      <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
        <div className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-2.5">
          <EvidenceTierBadge tier="DOCKER_VERIFIED" compact />
          <div className="mt-1.5 font-mono text-lg font-semibold tabular-nums text-[var(--color-text)]">
            {tiers?.docker_verified ?? 0}
          </div>
          <div className="text-[10px] text-[var(--color-text-muted)]">Sandbox manifest</div>
        </div>
        <div className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-2.5">
          <EvidenceTierBadge tier="HOST_EXECUTED" compact />
          <div className="mt-1.5 font-mono text-lg font-semibold tabular-nums text-[var(--color-text)]">
            {tiers?.host_executed ?? 0}
          </div>
          <div className="text-[10px] text-[var(--color-text-muted)]">Self-reported / host</div>
        </div>
        <div className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-2.5">
          <EvidenceTierBadge tier="UNVERIFIED" compact />
          <div className="mt-1.5 font-mono text-lg font-semibold tabular-nums text-[var(--color-text)]">
            {tiers?.unverified ?? 0}
          </div>
          <div className="text-[10px] text-[var(--color-text-muted)]">Pending proof</div>
        </div>
        <div className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-2.5">
          <EvidenceTierBadge tier="BLOCKED" compact />
          <div className="mt-1.5 font-mono text-lg font-semibold tabular-nums text-[var(--color-text)]">
            {tiers?.blocked ?? 1}
          </div>
          <div className="text-[10px] text-[var(--color-text-muted)]">Env / policy blocked</div>
        </div>
      </div>

      {/* Queue & policy footer */}
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-[var(--color-border)] pt-2.5 text-[11px] text-[var(--color-text-muted)]">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 font-mono">
          <span>
            Queue:{' '}
            {queueEntries.length === 0
              ? 'empty'
              : queueEntries.map(([k, v]) => `${k}=${v}`).join(', ')}
          </span>
          <span className="inline-flex items-center gap-1">
            <Lock className="h-3 w-3" aria-hidden="true" />
            Read-only · No auto-repair / training / push
          </span>
        </div>
        <span className="font-mono text-[10px]">
          {data?.checked_at ? formatTimestamp(data.checked_at) : '—'}
        </span>
      </div>
    </section>
  );
}

interface AdminMinerPreflightConsoleProps {
  token: string;
}

/**
 * Full Admin diagnostic console for live Miner v8 status, safe on-demand Sandbox Preflight
 * (never starts mining), SHA-256 evidence verification, and read-only audit/provenance trail.
 */
export function AdminMinerPreflightConsole({ token }: AdminMinerPreflightConsoleProps) {
  const [statusData, setStatusData] = useState<MinerAdminStatusResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [statusError, setStatusError] = useState<string | null>(null);

  const [imageInput, setImageInput] = useState('');
  const [allowBwrapFallback, setAllowBwrapFallback] = useState(false);
  const [allowTagImage, setAllowTagImage] = useState(false);
  const [preflightRunning, setPreflightRunning] = useState(false);
  const [preflightResult, setPreflightResult] = useState<MinerPreflightResponse | null>(null);
  const [preflightError, setPreflightError] = useState<string | null>(null);

  const [evidenceRecords, setEvidenceRecords] = useState<EvidenceRecordCheck[]>([]);
  const [verifyingId, setVerifyingId] = useState<string | null>(null);
  const [customExpectedSha, setCustomExpectedSha] = useState('');
  const [customShaTargetId, setCustomShaTargetId] = useState('evidence_update_20261224.md');
  const [verifyError, setVerifyError] = useState<string | null>(null);
  const [exportingAudit, setExportingAudit] = useState(false);
  const [auditExportNotice, setAuditExportNotice] = useState<string | null>(null);
  const [syncingConnectors, setSyncingConnectors] = useState(false);
  const [connectorSync, setConnectorSync] = useState<ConnectorMetadataSyncResponse | null>(null);

  const loadAdminStatus = useCallback(async () => {
    setLoading(true);
    setStatusError(null);
    try {
      const res = await apiRequest<MinerAdminStatusResponse>('/api/admin/miner-status', { token });
      setStatusData(res);
      if (Array.isArray(res.evidence_records)) {
        setEvidenceRecords(res.evidence_records);
      }
    } catch (err) {
      setStatusError(err instanceof ApiError ? err.message : 'ไม่สามารถโหลดสถานะ Miner v8 ได้');
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    let active = true;
    apiRequest<MinerAdminStatusResponse>('/api/admin/miner-status', { token })
      .then((res) => {
        if (!active) return;
        setStatusData(res);
        setStatusError(null);
        if (Array.isArray(res.evidence_records)) {
          setEvidenceRecords(res.evidence_records);
        }
      })
      .catch((err) => {
        if (active) {
          setStatusError(err instanceof ApiError ? err.message : 'ไม่สามารถโหลดสถานะ Miner v8 ได้');
        }
      });
    return () => {
      active = false;
    };
  }, [token]);

  const handleRunPreflight = async () => {
    setPreflightRunning(true);
    setPreflightError(null);
    try {
      const res = await apiRequest<MinerPreflightResponse>('/api/admin/miner-preflight', {
        method: 'POST',
        token,
        body: {
          image: imageInput.trim() || undefined,
          allowBwrapFallback,
          allowTagImage,
        },
      });
      setPreflightResult(res);
    } catch (err) {
      setPreflightError(err instanceof ApiError ? err.message : 'รัน Sandbox Preflight ไม่สำเร็จ');
    } finally {
      setPreflightRunning(false);
    }
  };

  const handleVerifyEvidence = async (id?: string, expectedSha256?: string) => {
    setVerifyingId(id || '__ALL__');
    setVerifyError(null);
    try {
      const res = await apiRequest<EvidenceVerifyResponse>('/api/admin/evidence-verify', {
        method: 'POST',
        token,
        body: {
          id: id || undefined,
          expectedSha256: expectedSha256?.trim() || undefined,
        },
      });
      if (id) {
        setEvidenceRecords((prev) => {
          const updatedMap = new Map(res.records.map((r) => [r.id, r]));
          const next = prev.map((item) => updatedMap.get(item.id) || item);
          for (const rec of res.records) {
            if (!next.some((item) => item.id === rec.id)) next.push(rec);
          }
          return next;
        });
      } else {
        setEvidenceRecords(res.records);
      }
    } catch (err) {
      setVerifyError(err instanceof ApiError ? err.message : 'ตรวจสอบ SHA-256 ไม่สำเร็จ');
    } finally {
      setVerifyingId(null);
    }
  };

  const handleExportAuditBundle = async () => {
    setExportingAudit(true);
    setVerifyError(null);
    setAuditExportNotice(null);
    try {
      const bundle = await apiRequest<SignedAuditExportResponse>('/api/evidence/audit-export', {
        method: 'POST',
        token,
      });
      const stamp = new Date(bundle.exported_at).toISOString().replace(/[:.]/g, '-');
      downloadJsonBundle(`zyrquen-admin-signed-audit-${stamp}.json`, bundle);
      setAuditExportNotice(
        `Exported manifest ${formatShortSha(bundle.manifest_sha256)} (${bundle.signature.algorithm})`
      );
    } catch (err) {
      setVerifyError(err instanceof ApiError ? err.message : 'ส่งออกชุดตรวจสอบไม่สำเร็จ');
    } finally {
      setExportingAudit(false);
    }
  };

  const handleSyncConnectors = async () => {
    setSyncingConnectors(true);
    setVerifyError(null);
    try {
      const res = await apiRequest<ConnectorMetadataSyncResponse>('/api/connectors/metadata-sync', {
        method: 'POST',
        token,
      });
      setConnectorSync(res);
    } catch (err) {
      setVerifyError(err instanceof ApiError ? err.message : 'ตรวจ Metadata ของ GitHub/Drive ไม่สำเร็จ');
    } finally {
      setSyncingConnectors(false);
    }
  };

  const activeSandbox = preflightResult?.sandbox || statusData?.sandbox || null;
  const activeAttempts = activeSandbox?.attempts || [];
  const activeRemediation = activeSandbox?.remediation || [];

  return (
    <div className="space-y-5" data-testid="admin-miner-preflight-console">
      {/* 1. Sandbox Preflight Control (Safe, Read-Only Probe — Never Starts Mining) */}
      <section className="rounded-3xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-4 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <TerminalSquare className="h-4 w-4 text-[var(--color-accent)]" aria-hidden="true" />
              <h3 className="text-sm font-semibold text-[var(--color-text)] sm:text-base">
                Miner v8 Sandbox Preflight
              </h3>
              {activeSandbox ? (
                <SandboxStatusBadge status={activeSandbox.status} />
              ) : loading ? (
                <span className="font-mono text-xs text-[var(--color-text-muted)]">Loading…</span>
              ) : (
                <SandboxStatusBadge status="BLOCKED" />
              )}
            </div>
            <p className="mt-1 text-xs text-[var(--color-text-secondary)]">
              ตรวจสอบความพร้อม Docker / opt-in Bubblewrap แบบอ่านอย่างเดียว ไม่เริ่มการขุด ไม่ฝึกโมเดล และไม่ใช้ unsandboxed host fallback
            </p>
          </div>

          <button
            type="button"
            onClick={() => void loadAdminStatus()}
            disabled={loading}
            className="inline-flex min-h-[38px] items-center gap-1.5 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-xs font-medium text-[var(--color-text)] hover:border-[var(--color-accent)]/60 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} aria-hidden="true" />
            Refresh status
          </button>
        </div>

        {statusError && (
          <div className="mt-3 rounded-xl border border-[var(--color-danger)]/40 bg-[var(--color-danger)]/10 px-3.5 py-2.5 text-xs text-[var(--color-danger)]">
            {statusError} — สถานะถูกตั้งเป็น BLOCKED
          </div>
        )}

        {/* Controls */}
        <div className="mt-4 grid gap-3 lg:grid-cols-[minmax(0,1fr)_auto] lg:items-end">
          <div className="space-y-2.5">
            <label className="block text-[11px] font-medium text-[var(--color-text-secondary)]">
              Pinned Docker Image Digest (optional)
              <input
                type="text"
                value={imageInput}
                onChange={(e) => setImageInput(e.target.value)}
                placeholder="ghcr.io/org/image@sha256:…"
                aria-label="Docker image digest for preflight"
                className="mt-1 h-10 w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3 font-mono text-xs text-[var(--color-text)] placeholder:text-[var(--color-text-muted)] focus:border-[var(--color-focus)] focus:outline-none"
              />
            </label>
            <div className="flex flex-wrap gap-x-5 gap-y-2 text-xs text-[var(--color-text-secondary)]">
              <label className="inline-flex cursor-pointer items-center gap-2">
                <input
                  type="checkbox"
                  checked={allowBwrapFallback}
                  onChange={(e) => setAllowBwrapFallback(e.target.checked)}
                  className="h-4 w-4 rounded border-[var(--color-border)] accent-[var(--color-accent)]"
                />
                <span>Opt-in Bubblewrap probe (--allow-bwrap-fallback)</span>
              </label>
              <label className="inline-flex cursor-pointer items-center gap-2">
                <input
                  type="checkbox"
                  checked={allowTagImage}
                  onChange={(e) => setAllowTagImage(e.target.checked)}
                  className="h-4 w-4 rounded border-[var(--color-border)] accent-[var(--color-accent)]"
                />
                <span>Allow tag image (non-strict preflight)</span>
              </label>
            </div>
          </div>

          <button
            type="button"
            onClick={() => void handleRunPreflight()}
            disabled={preflightRunning}
            data-testid="run-sandbox-preflight-btn"
            className="inline-flex min-h-[42px] w-full items-center justify-center gap-2 rounded-xl bg-[var(--color-accent)] px-4 text-xs font-semibold text-slate-950 transition-opacity hover:opacity-90 disabled:opacity-50 lg:w-auto whitespace-nowrap"
          >
            <ShieldCheck className="h-4 w-4" aria-hidden="true" />
            {preflightRunning ? 'กำลังตรวจ Preflight…' : 'Run Sandbox Preflight'}
          </button>
        </div>

        {preflightError && (
          <div className="mt-3 rounded-xl border border-[var(--color-danger)]/40 bg-[var(--color-danger)]/10 px-3.5 py-2.5 text-xs text-[var(--color-danger)]">
            {preflightError}
          </div>
        )}

        {/* Active Sandbox Detail & Attempts */}
        {activeSandbox && (
          <div className="mt-4 space-y-3">
            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
              <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3">
                <div className="text-[10px] font-medium text-[var(--color-text-muted)]">Reason</div>
                <div className="mt-1 break-all font-mono text-xs text-[var(--color-text)]">
                  {activeSandbox.reason}
                </div>
              </div>
              <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3">
                <div className="text-[10px] font-medium text-[var(--color-text-muted)]">Isolation Tier / Network</div>
                <div className="mt-1 font-mono text-xs text-[var(--color-text)]">
                  {activeSandbox.isolation_tier || 'none'} · {activeSandbox.network || 'none'}
                </div>
              </div>
              <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3">
                <div className="text-[10px] font-medium text-[var(--color-text-muted)]">Host Fallback Policy</div>
                <div className="mt-1 font-mono text-xs text-[var(--color-danger)]">
                  {activeSandbox.unsandboxed_host_fallback_allowed ? 'ENABLED' : 'DISABLED (Fail-Closed)'}
                </div>
              </div>
              <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3">
                <div className="text-[10px] font-medium text-[var(--color-text-muted)]">Last Probe</div>
                <div className="mt-1 font-mono text-xs text-[var(--color-text)]">
                  {preflightResult
                    ? `exit ${preflightResult.preflight_exit_code} · ${formatTimestamp(preflightResult.checked_at)}`
                    : formatTimestamp(statusData?.checked_at)}
                </div>
              </div>
            </div>

            {activeSandbox.image_ref_warning && (
              <div className="flex items-start gap-2 rounded-xl border border-[var(--color-warning)]/40 bg-[var(--color-warning)]/10 px-3.5 py-2.5 text-xs text-[var(--color-warning)]">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                <span>
                  Image reference warning: <code className="font-mono">{activeSandbox.image_ref_warning}</code>
                </span>
              </div>
            )}

            {activeAttempts.length > 0 && (
              <div className="overflow-x-auto rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)]">
                <table className="w-full min-w-[440px] text-left text-xs">
                  <thead className="border-b border-[var(--color-border)] bg-[var(--color-surface-raised)] text-[10px] uppercase tracking-wider text-[var(--color-text-muted)]">
                    <tr>
                      <th className="px-3 py-2 font-medium">Sandbox Tier</th>
                      <th className="px-3 py-2 font-medium">Status</th>
                      <th className="px-3 py-2 font-medium">Reason</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--color-border)] font-mono text-[11px]">
                    {activeAttempts.map((att) => (
                      <tr key={att.tier}>
                        <td className="px-3 py-2 text-[var(--color-text)]">{att.tier}</td>
                        <td className="px-3 py-2">
                          <span
                            className={
                              att.status === 'READY' || att.status === 'READY_FALLBACK'
                                ? 'text-[var(--color-success)]'
                                : att.status === 'SKIPPED'
                                  ? 'text-[var(--color-text-muted)]'
                                  : 'text-[var(--color-danger)]'
                            }
                          >
                            {att.status}
                          </span>
                        </td>
                        <td className="break-all px-3 py-2 text-[var(--color-text-secondary)]">{att.reason}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {activeRemediation.length > 0 && (
              <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3.5 text-xs">
                <div className="font-semibold text-[var(--color-text)]">Remediation</div>
                <ul className="mt-1.5 list-disc space-y-1 pl-4 text-[var(--color-text-secondary)]">
                  {activeRemediation.map((tip) => (
                    <li key={tip}>{tip}</li>
                  ))}
                </ul>
              </div>
            )}

            {preflightResult && (
              <details className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3 text-xs">
                <summary className="cursor-pointer font-medium text-[var(--color-text)]">
                  Preflight Raw JSON Log (read_only={String(preflightResult.read_only)}, miner_started={String(preflightResult.miner_started)})
                </summary>
                <div className="mt-2 flex justify-end">
                  <CopyButton
                    getText={() => JSON.stringify(preflightResult, null, 2)}
                    label="Copy JSON"
                    ariaLabel="Copy preflight JSON output"
                    size="xs"
                  />
                </div>
                <pre className="mt-2 max-h-64 overflow-auto rounded-lg bg-[var(--color-bg)] p-3 font-mono text-[11px] leading-relaxed text-[var(--color-text-secondary)]">
                  {JSON.stringify(preflightResult, null, 2)}
                </pre>
              </details>
            )}
          </div>
        )}
      </section>

      {/* 2. Evidence SHA-256 Verification & Provenance Table */}
      <section className="rounded-3xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-4 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <FileCheck2 className="h-4 w-4 text-[var(--color-accent)]" aria-hidden="true" />
              <h3 className="text-sm font-semibold text-[var(--color-text)] sm:text-base">
                Evidence SHA-256 Verification &amp; Provenance
              </h3>
            </div>
            <p className="mt-1 text-xs text-[var(--color-text-secondary)]">
              ตรวจสอบเฉพาะไฟล์หลักฐานที่อนุญาต (Allowlist) เทียบกับไฟล์ `.sha256` หรือค่าคาดหวัง โดยไม่แก้ไขไฟล์ต้นฉบับ
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => void handleVerifyEvidence()}
              disabled={verifyingId !== null}
              data-testid="verify-all-evidence-btn"
              className="inline-flex min-h-[38px] items-center gap-1.5 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-xs font-medium text-[var(--color-text)] hover:border-[var(--color-accent)]/60 disabled:opacity-50"
            >
              <ShieldCheck className="h-3.5 w-3.5 text-[var(--color-accent)]" aria-hidden="true" />
              {verifyingId === '__ALL__' ? 'กำลังตรวจสอบ…' : 'Verify All Hashes'}
            </button>
            <button
              type="button"
              onClick={() => void handleExportAuditBundle()}
              disabled={exportingAudit}
              data-testid="admin-export-signed-audit-btn"
              className="inline-flex min-h-[38px] items-center gap-1.5 rounded-xl border border-[var(--color-accent)]/50 bg-[var(--color-accent)]/10 px-3 text-xs font-medium text-[var(--color-accent)] hover:bg-[var(--color-accent)]/20 disabled:opacity-50"
            >
              <Download className="h-3.5 w-3.5" aria-hidden="true" />
              {exportingAudit ? 'Signing…' : 'Export Signed Audit'}
            </button>
          </div>
        </div>

        {auditExportNotice && (
          <div className="mt-3 rounded-xl border border-[var(--color-success)]/35 bg-[var(--color-success)]/10 px-3.5 py-2 font-mono text-[11px] text-[var(--color-success)]">
            {auditExportNotice}
          </div>
        )}

        {verifyError && (
          <div className="mt-3 rounded-xl border border-[var(--color-danger)]/40 bg-[var(--color-danger)]/10 px-3.5 py-2.5 text-xs text-[var(--color-danger)]">
            {verifyError}
          </div>
        )}

        {/* Custom Expected SHA-256 Check */}
        <div className="mt-4 grid gap-2.5 rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3 sm:grid-cols-[minmax(0,220px)_minmax(0,1fr)_auto] sm:items-end">
          <label className="block text-[11px] font-medium text-[var(--color-text-secondary)]">
            Record
            <select
              value={customShaTargetId}
              onChange={(e) => setCustomShaTargetId(e.target.value)}
              aria-label="Evidence record to verify"
              className="mt-1 h-9 w-full rounded-lg border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-2.5 font-mono text-[11px] text-[var(--color-text)] focus:border-[var(--color-focus)] focus:outline-none"
            >
              {evidenceRecords.map((rec) => (
                <option key={rec.id} value={rec.id}>
                  {rec.id}
                </option>
              ))}
              {evidenceRecords.length === 0 && (
                <option value="evidence_update_20261224.md">evidence_update_20261224.md</option>
              )}
            </select>
          </label>
          <label className="block text-[11px] font-medium text-[var(--color-text-secondary)]">
            Compare against expected SHA-256 (64 hex, optional)
            <input
              type="text"
              value={customExpectedSha}
              onChange={(e) => setCustomExpectedSha(e.target.value)}
              placeholder="5f51360e…"
              aria-label="Expected SHA-256 checksum"
              className="mt-1 h-9 w-full rounded-lg border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-2.5 font-mono text-[11px] text-[var(--color-text)] placeholder:text-[var(--color-text-muted)] focus:border-[var(--color-focus)] focus:outline-none"
            />
          </label>
          <button
            type="button"
            disabled={verifyingId !== null}
            onClick={() => void handleVerifyEvidence(customShaTargetId, customExpectedSha)}
            className="inline-flex min-h-[36px] items-center justify-center gap-1.5 rounded-lg border border-[var(--color-accent)]/50 bg-[var(--color-accent)]/10 px-3 text-xs font-medium text-[var(--color-accent)] hover:bg-[var(--color-accent)]/20 disabled:opacity-50 whitespace-nowrap"
          >
            Check Hash
          </button>
        </div>

        {/* Records Cards (mobile-first, table-like density on desktop) */}
        <div className="mt-4 space-y-2.5">
          {evidenceRecords.length === 0 ? (
            <div className="rounded-xl border border-dashed border-[var(--color-border)] bg-[var(--color-surface)] p-4 text-xs text-[var(--color-text-secondary)]">
              ยังไม่ได้ตรวจสอบไฟล์หลักฐาน กด “Verify All Hashes” เพื่อเริ่มตรวจ SHA-256 จริงจากดิสก์
            </div>
          ) : (
            evidenceRecords.map((rec) => (
              <div
                key={rec.id}
                className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3.5 text-xs"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="break-all font-mono font-semibold text-[var(--color-text)]">
                        {rec.id}
                      </span>
                      <EvidenceTierBadge tier={rec.tier} compact />
                      <IntegrityMatchBadge status={deriveIntegrityStatus(rec)} compact />
                    </div>
                    <p className="mt-1 text-[11px] text-[var(--color-text-secondary)]">
                      {rec.label} · provenance: <code className="font-mono">{rec.provenance}</code> · size: {formatBytes(rec.byte_size)}
                    </p>
                  </div>
                  <div className="flex items-center gap-1.5">
                    {rec.computed_sha256 && (
                      <CopyButton
                        getText={() => rec.computed_sha256 || ''}
                        label="Copy SHA"
                        ariaLabel={`Copy SHA-256 for ${rec.id}`}
                        size="xs"
                      />
                    )}
                    <button
                      type="button"
                      disabled={verifyingId !== null}
                      onClick={() => void handleVerifyEvidence(rec.id)}
                      className="inline-flex min-h-[28px] items-center gap-1 rounded-md border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-2 text-[10px] font-medium text-[var(--color-text)] hover:border-[var(--color-accent)]/60 disabled:opacity-50"
                    >
                      Verify
                    </button>
                  </div>
                </div>

                <div className="mt-2.5 grid gap-1.5 border-t border-[var(--color-border)] pt-2 font-mono text-[10px] text-[var(--color-text-muted)] sm:grid-cols-2">
                  <div className="break-all">
                    computed: <span className="text-[var(--color-text-secondary)]">{formatShortSha(rec.computed_sha256)}</span>
                  </div>
                  <div className="break-all">
                    {rec.sidecar_present
                      ? `sidecar: ${formatShortSha(rec.sidecar_sha256)} (${rec.sidecar_match ? 'MATCH' : 'MISMATCH'})`
                      : rec.expected_sha256
                        ? `expected: ${formatShortSha(rec.expected_sha256)} (${rec.expected_match ? 'MATCH' : 'MISMATCH'})`
                        : 'sidecar/baseline: none'}
                  </div>
                </div>
              </div>
            ))
          )}
        </div>
      </section>

      {/* 3. Read-Only Connectors & Protected Boundaries */}
      <section className="grid gap-3 md:grid-cols-2">
        <div className="rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-4 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 font-semibold text-[var(--color-text)]">
              <GitBranch className="h-4 w-4 text-[var(--color-accent)]" aria-hidden="true" />
              <span>Connectors &amp; Checkpoints (Read-Only)</span>
            </div>
            <button
              type="button"
              disabled={syncingConnectors}
              onClick={() => void handleSyncConnectors()}
              data-testid="admin-sync-connectors-btn"
              className="inline-flex min-h-[28px] items-center gap-1 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-2 text-[10px] font-medium text-[var(--color-text)] hover:border-[var(--color-accent)]/60 disabled:opacity-50"
            >
              <RefreshCw className={`h-3 w-3 ${syncingConnectors ? 'animate-spin' : ''}`} aria-hidden="true" />
              Sync Metadata
            </button>
          </div>
          <dl className="mt-2.5 space-y-1.5 font-mono text-[11px] text-[var(--color-text-secondary)]">
            <div className="flex justify-between gap-2">
              <dt className="text-[var(--color-text-muted)]">GitHub</dt>
              <dd className="text-right">
                {connectorSync
                  ? `${connectorSync.connectors.github.status} (${connectorSync.connectors.github.reason})`
                  : `${statusData?.connectors?.github?.mode || 'read_only_metadata_only'} (push=false)`}
              </dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-[var(--color-text-muted)]">Google Drive</dt>
              <dd className="text-right">
                {connectorSync
                  ? `${connectorSync.connectors.google_drive.status} (${connectorSync.connectors.google_drive.reason})`
                  : statusData?.connectors?.google_drive?.status || 'BLOCKED'}
              </dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-[var(--color-text-muted)]">Git Sync</dt>
              <dd className="text-right">
                {connectorSync?.connectors.github.sync_status || statusData?.github_sync?.sync_status || 'UNVERIFIED'}
              </dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-[var(--color-text-muted)]">Checkpoints</dt>
              <dd className="text-right">{statusData?.checkpoints?.length ?? 0} immutable</dd>
            </div>
          </dl>
        </div>

        <div className="rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-4 text-xs">
          <div className="flex items-center gap-2 font-semibold text-[var(--color-text)]">
            <HardDrive className="h-4 w-4 text-[var(--color-warning)]" aria-hidden="true" />
            <span>Protected Boundaries</span>
          </div>
          <ul className="mt-2.5 space-y-1 text-[11px] text-[var(--color-text-secondary)]">
            <li className="flex items-center gap-1.5">
              <Lock className="h-3 w-3 text-[var(--color-text-muted)]" aria-hidden="true" />
              No benchmark or training trigger exposed here
            </li>
            <li className="flex items-center gap-1.5">
              <Lock className="h-3 w-3 text-[var(--color-text-muted)]" aria-hidden="true" />
              Original evidence files and Approval Gates remain untouched
            </li>
            <li className="flex items-center gap-1.5">
              <Lock className="h-3 w-3 text-[var(--color-text-muted)]" aria-hidden="true" />
              Host-executed / self-reported data never promoted to Docker-verified
            </li>
          </ul>
        </div>
      </section>
    </div>
  );
}
