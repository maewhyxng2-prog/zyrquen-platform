import { useCallback, useEffect, useState } from 'react';
import {
  ArrowRight,
  Download,
  Eye,
  FileCheck2,
  GitBranch,
  HardDrive,
  Lock,
  RefreshCw,
  ShieldCheck,
} from 'lucide-react';
import { apiRequest, ApiError } from '../lib/api';
import type {
  AppScreen,
  ConnectorMetadataSyncResponse,
  EvidenceIntegrityStatus,
  EvidenceRecordCheck,
  EvidenceRecordDetailResponse,
  EvidenceRecordsListResponse,
  SignedAuditExportResponse,
} from '../types';
import { CopyButton } from './CopyButton';
import { EvidenceTierBadge, IntegrityMatchBadge } from './EvidenceTierBadge';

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

function formatBytes(size: number | null | undefined): string {
  if (size === null || size === undefined || !Number.isFinite(size)) return 'N/A';
  if (size < 1024) return `${size} B`;
  return `${(size / 1024).toFixed(1)} KB`;
}

function formatShortSha(sha: string | null | undefined): string {
  if (!sha) return 'N/A';
  return sha.length > 16 ? `${sha.slice(0, 12)}…${sha.slice(-6)}` : sha;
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
  });
}

function triggerJsonDownload(filename: string, payload: unknown) {
  const text = JSON.stringify(payload, null, 2);
  const blob = new Blob([text], { type: 'application/json;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/**
 * Full read-only Evidence Viewer with strict SHA-256 MATCH/MISMATCH/MISSING badges,
 * plain-text preview (no HTML injection), signed audit bundle export, and
 * read-only GitHub & Google Drive metadata sync check.
 */
export function EvidenceViewerPanel({
  token,
}: {
  token: string | null | undefined;
}) {
  const [listData, setListData] = useState<EvidenceRecordsListResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewData, setPreviewData] = useState<EvidenceRecordDetailResponse['record'] | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);

  const [exporting, setExporting] = useState(false);
  const [exportResult, setExportResult] = useState<SignedAuditExportResponse | null>(null);
  const [exportError, setExportError] = useState<string | null>(null);

  const [syncingConnectors, setSyncingConnectors] = useState(false);
  const [connectorData, setConnectorData] = useState<ConnectorMetadataSyncResponse | null>(null);
  const [connectorError, setConnectorError] = useState<string | null>(null);

  const loadList = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const res = await apiRequest<EvidenceRecordsListResponse>('/api/evidence/records', { token });
      setListData(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'ไม่สามารถโหลดรายการหลักฐานได้');
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    if (!token) return undefined;
    let active = true;
    apiRequest<EvidenceRecordsListResponse>('/api/evidence/records', { token })
      .then((res) => {
        if (active) {
          setListData(res);
          setError(null);
        }
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof ApiError ? err.message : 'ไม่สามารถโหลดรายการหลักฐานได้');
        }
      });
    return () => {
      active = false;
    };
  }, [token]);

  const handlePreview = async (id: string) => {
    if (!token) return;
    setSelectedId(id);
    setPreviewLoading(true);
    setPreviewError(null);
    try {
      const res = await apiRequest<EvidenceRecordDetailResponse>(
        `/api/evidence/records/${encodeURIComponent(id)}`,
        { token }
      );
      setPreviewData(res.record);
    } catch (err) {
      setPreviewData(null);
      setPreviewError(err instanceof ApiError ? err.message : 'ไม่สามารถอ่านไฟล์หลักฐานได้');
    } finally {
      setPreviewLoading(false);
    }
  };

  const handleExportSignedAudit = async () => {
    if (!token) return;
    setExporting(true);
    setExportError(null);
    try {
      const bundle = await apiRequest<SignedAuditExportResponse>('/api/evidence/audit-export', {
        method: 'POST',
        token,
      });
      setExportResult(bundle);
      const stamp = new Date(bundle.exported_at).toISOString().replace(/[:.]/g, '-');
      triggerJsonDownload(`zyrquen-signed-audit-${stamp}.json`, bundle);
    } catch (err) {
      setExportError(err instanceof ApiError ? err.message : 'ส่งออกชุดตรวจสอบไม่สำเร็จ');
    } finally {
      setExporting(false);
    }
  };

  const handleSyncConnectors = async () => {
    if (!token) return;
    setSyncingConnectors(true);
    setConnectorError(null);
    try {
      const res = await apiRequest<ConnectorMetadataSyncResponse>('/api/connectors/metadata-sync', {
        method: 'POST',
        token,
      });
      setConnectorData(res);
    } catch (err) {
      setConnectorError(err instanceof ApiError ? err.message : 'ตรวจ Metadata ของ GitHub/Drive ไม่สำเร็จ');
    } finally {
      setSyncingConnectors(false);
    }
  };

  if (!token) {
    return (
      <div className="rounded-xl border border-dashed border-[var(--color-border)] bg-[var(--color-surface)] p-4 text-xs text-[var(--color-text-secondary)]">
        เข้าสู่ระบบเพื่อเปิดดูไฟล์หลักฐานแบบอ่านอย่างเดียวและส่งออกชุดตรวจสอบที่ลงนามแล้ว
      </div>
    );
  }

  const records = listData?.records || [];
  const integrity = listData?.integrity_summary;

  return (
    <section
      data-testid="evidence-viewer-panel"
      className="space-y-4 rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-4"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <FileCheck2 className="h-4 w-4 text-[var(--color-accent)]" aria-hidden="true" />
            <h3 className="text-sm font-semibold text-[var(--color-text)]">
              Read-Only Evidence Viewer &amp; Signed Audit Export
            </h3>
            <span className="inline-flex items-center gap-1 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] px-1.5 py-0.5 font-mono text-[10px] text-[var(--color-text-muted)]">
              <Lock className="h-2.5 w-2.5" aria-hidden="true" />
              Read-only
            </span>
          </div>
          <p className="mt-1 text-xs text-[var(--color-text-secondary)]">
            เปิดดูหลักฐานจาก Allowlist พร้อมตราสัญลักษณ์ SHA-256 (MATCH / MISMATCH / MISSING) โดยไม่แก้ไขต้นฉบับ ไม่เริ่ม Training และไม่เปลี่ยน Approval Gate
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={loading}
            onClick={() => void loadList()}
            className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 text-[11px] font-medium text-[var(--color-text)] hover:border-[var(--color-accent)]/60 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} aria-hidden="true" />
            Refresh
          </button>
          <button
            type="button"
            disabled={syncingConnectors}
            onClick={() => void handleSyncConnectors()}
            data-testid="evidence-sync-connectors-btn"
            className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 text-[11px] font-medium text-[var(--color-text)] hover:border-[var(--color-accent)]/60 disabled:opacity-50"
          >
            <GitBranch className={`h-3.5 w-3.5 ${syncingConnectors ? 'animate-spin' : ''}`} aria-hidden="true" />
            {syncingConnectors ? 'Checking…' : 'Sync Metadata'}
          </button>
          <button
            type="button"
            disabled={exporting}
            onClick={() => void handleExportSignedAudit()}
            data-testid="export-signed-audit-btn"
            className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-[var(--color-accent)]/50 bg-[var(--color-accent)]/10 px-3 text-[11px] font-medium text-[var(--color-accent)] hover:bg-[var(--color-accent)]/20 disabled:opacity-50"
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            {exporting ? 'Signing…' : 'Export Signed Audit JSON'}
          </button>
        </div>
      </div>

      {/* Strict Hash Summary Counters */}
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <div className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-2.5">
          <IntegrityMatchBadge status="MATCH" compact />
          <div className="mt-1 font-mono text-base font-semibold tabular-nums text-[var(--color-text)]">
            {integrity?.match ?? 0}
          </div>
        </div>
        <div className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-2.5">
          <IntegrityMatchBadge status="MISMATCH" compact />
          <div className="mt-1 font-mono text-base font-semibold tabular-nums text-[var(--color-text)]">
            {integrity?.mismatch ?? 0}
          </div>
        </div>
        <div className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-2.5">
          <IntegrityMatchBadge status="MISSING" compact />
          <div className="mt-1 font-mono text-base font-semibold tabular-nums text-[var(--color-text)]">
            {integrity?.missing ?? 0}
          </div>
        </div>
        <div className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-2.5">
          <IntegrityMatchBadge status="UNVERIFIED" compact />
          <div className="mt-1 font-mono text-base font-semibold tabular-nums text-[var(--color-text)]">
            {integrity?.unverified ?? 0}
          </div>
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-[var(--color-danger)]/40 bg-[var(--color-danger)]/10 px-3 py-2 text-xs text-[var(--color-danger)]">
          {error}
        </div>
      )}
      {exportError && (
        <div className="rounded-lg border border-[var(--color-danger)]/40 bg-[var(--color-danger)]/10 px-3 py-2 text-xs text-[var(--color-danger)]">
          {exportError}
        </div>
      )}
      {connectorError && (
        <div className="rounded-lg border border-[var(--color-danger)]/40 bg-[var(--color-danger)]/10 px-3 py-2 text-xs text-[var(--color-danger)]">
          {connectorError}
        </div>
      )}

      {exportResult && (
        <div
          data-testid="signed-audit-summary"
          className="rounded-xl border border-[var(--color-success)]/35 bg-[var(--color-success)]/5 p-3 text-[11px]"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 font-semibold text-[var(--color-success)]">
              <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
              Signed Audit Bundle Ready ({exportResult.schema})
            </div>
            <CopyButton
              getText={() => exportResult.manifest_sha256}
              label="Copy Manifest SHA"
              ariaLabel="Copy signed audit manifest SHA-256"
              size="xs"
            />
          </div>
          <p className="mt-1 break-all font-mono text-[10px] text-[var(--color-text-secondary)]">
            manifest_sha256={formatShortSha(exportResult.manifest_sha256)} · sig={exportResult.signature.algorithm} ({formatShortSha(exportResult.signature.value)}) · key_scope={exportResult.signature.key_scope}
          </p>
          <p className="mt-1 text-[10px] text-[var(--color-text-muted)]">
            {exportResult.signature.note}
          </p>
        </div>
      )}

      {connectorData && (
        <div
          data-testid="connector-metadata-sync-result"
          className="grid gap-2 sm:grid-cols-2"
        >
          <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-2.5 text-[11px]">
            <div className="flex items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 font-medium text-[var(--color-text)]">
                <GitBranch className="h-3.5 w-3.5 text-[var(--color-accent)]" aria-hidden="true" />
                GitHub Metadata
              </span>
              <span className="font-mono text-[10px] font-semibold text-[var(--color-text-secondary)]">
                {connectorData.connectors.github.status}
              </span>
            </div>
            <p className="mt-1 break-words font-mono text-[10px] text-[var(--color-text-muted)]">
              {connectorData.connectors.github.reason} · push=false · remote_checked={String(connectorData.connectors.github.remote_checked)}
            </p>
          </div>
          <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-2.5 text-[11px]">
            <div className="flex items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 font-medium text-[var(--color-text)]">
                <HardDrive className="h-3.5 w-3.5 text-[var(--color-warning)]" aria-hidden="true" />
                Google Drive Metadata
              </span>
              <span className="font-mono text-[10px] font-semibold text-[var(--color-text-secondary)]">
                {connectorData.connectors.google_drive.status}
              </span>
            </div>
            <p className="mt-1 break-words font-mono text-[10px] text-[var(--color-text-muted)]">
              {connectorData.connectors.google_drive.reason} · write=false
            </p>
          </div>
        </div>
      )}

      {/* Records List + Safe Read-Only Preview */}
      <div className="grid gap-3 lg:grid-cols-[minmax(0,0.95fr)_minmax(0,1.05fr)]">
        <div className="space-y-2">
          {records.length === 0 ? (
            <div className="rounded-xl border border-dashed border-[var(--color-border)] bg-[var(--color-surface)] p-4 text-xs text-[var(--color-text-secondary)]">
              {loading ? 'กำลังโหลดรายการหลักฐาน…' : 'ไม่พบรายการหลักฐานใน Allowlist'}
            </div>
          ) : (
            records.map((rec) => {
              const status = deriveIntegrityStatus(rec);
              const isSelected = selectedId === rec.id;
              return (
                <div
                  key={rec.id}
                  className={`rounded-xl border p-3 text-xs transition-colors ${
                    isSelected
                      ? 'border-[var(--color-accent)] bg-[var(--color-accent)]/5'
                      : 'border-[var(--color-border)] bg-[var(--color-surface)]'
                  }`}
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="break-all font-mono font-semibold text-[var(--color-text)]">
                          {rec.id}
                        </span>
                        <IntegrityMatchBadge status={status} compact />
                        <EvidenceTierBadge tier={rec.tier} compact />
                      </div>
                      <p className="mt-1 text-[11px] text-[var(--color-text-secondary)]">
                        {rec.label} · {formatBytes(rec.byte_size)}
                      </p>
                      <p className="mt-0.5 break-all font-mono text-[10px] text-[var(--color-text-muted)]">
                        sha256: {formatShortSha(rec.computed_sha256)}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => void handlePreview(rec.id)}
                      data-testid={`preview-evidence-${rec.id}`}
                      className="inline-flex min-h-[30px] shrink-0 items-center gap-1 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-2.5 text-[11px] font-medium text-[var(--color-text)] hover:border-[var(--color-accent)]/60"
                    >
                      <Eye className="h-3.5 w-3.5" aria-hidden="true" />
                      View
                    </button>
                  </div>
                </div>
              );
            })
          )}
        </div>

        <div className="min-w-0 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3">
          {previewLoading ? (
            <p className="py-8 text-center font-mono text-xs text-[var(--color-text-muted)]">
              Loading read-only preview…
            </p>
          ) : previewError ? (
            <div className="rounded-lg border border-[var(--color-danger)]/40 bg-[var(--color-danger)]/10 px-3 py-2 text-xs text-[var(--color-danger)]">
              {previewError}
            </div>
          ) : previewData ? (
            <div className="space-y-2.5">
              <div className="flex flex-wrap items-start justify-between gap-2 border-b border-[var(--color-border)] pb-2">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="break-all font-mono text-xs font-semibold text-[var(--color-text)]">
                      {previewData.id}
                    </span>
                    <IntegrityMatchBadge status={deriveIntegrityStatus(previewData)} compact />
                    <EvidenceTierBadge tier={previewData.tier} compact />
                  </div>
                  <p className="mt-1 font-mono text-[10px] text-[var(--color-text-muted)]">
                    {formatBytes(previewData.byte_size)} · {previewData.line_count} lines · {formatTimestamp(previewData.checked_at)} · node {previewData.environment.node_version}
                  </p>
                </div>
                {previewData.computed_sha256 && (
                  <CopyButton
                    getText={() => previewData.computed_sha256 || ''}
                    label="Copy SHA"
                    ariaLabel={`Copy full SHA-256 for ${previewData.id}`}
                    size="xs"
                  />
                )}
              </div>
              {previewData.truncated && (
                <p className="rounded-md border border-[var(--color-warning)]/35 bg-[var(--color-warning)]/10 px-2.5 py-1.5 text-[10px] text-[var(--color-warning)]">
                  แสดงเฉพาะ {formatBytes(previewData.preview_bytes)} แรกเพื่อความเสถียรของเบราว์เซอร์ (SHA-256 คำนวณจากไฟล์ต้นฉบับเต็ม)
                </p>
              )}
              <pre
                data-testid="evidence-preview-content"
                className="max-h-[340px] overflow-auto rounded-lg border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-3 font-mono text-[11px] leading-relaxed whitespace-pre-wrap break-words text-[var(--color-text)]"
              >
                {previewData.content}
              </pre>
            </div>
          ) : (
            <div className="flex min-h-[160px] flex-col items-center justify-center gap-1.5 p-4 text-center text-xs text-[var(--color-text-muted)]">
              <FileCheck2 className="h-5 w-5 opacity-60" aria-hidden="true" />
              <p>เลือกหลักฐานทางซ้ายเพื่อเปิดดูเนื้อหาแบบอ่านอย่างเดียวและตรวจ Provenance</p>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}

/**
 * Compact read-only integrity & connector metadata card embedded inside
 * Datasets and Models workbench views.
 */
export function WorkbenchEvidenceIntegrityCard({
  token,
  contextLabel,
  onNavigate,
}: {
  token: string;
  contextLabel: 'Datasets' | 'Models';
  onNavigate: (screen: AppScreen) => void;
}) {
  const [data, setData] = useState<EvidenceRecordsListResponse | null>(null);
  const [syncing, setSyncing] = useState(false);
  const [syncStatus, setSyncStatus] = useState<ConnectorMetadataSyncResponse | null>(null);
  const [exporting, setExporting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    apiRequest<EvidenceRecordsListResponse>('/api/evidence/records', { token })
      .then((res) => {
        if (active) setData(res);
      })
      .catch(() => {
        if (active) setData(null);
      });
    return () => {
      active = false;
    };
  }, [token]);

  const handleQuickSync = async () => {
    setSyncing(true);
    setError(null);
    try {
      const res = await apiRequest<ConnectorMetadataSyncResponse>('/api/connectors/metadata-sync', {
        method: 'POST',
        token,
      });
      setSyncStatus(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'ตรวจ Metadata ไม่สำเร็จ');
    } finally {
      setSyncing(false);
    }
  };

  const handleQuickExport = async () => {
    setExporting(true);
    setError(null);
    try {
      const bundle = await apiRequest<SignedAuditExportResponse>('/api/evidence/audit-export', {
        method: 'POST',
        token,
      });
      const stamp = new Date(bundle.exported_at).toISOString().replace(/[:.]/g, '-');
      triggerJsonDownload(`zyrquen-audit-${contextLabel.toLowerCase()}-${stamp}.json`, bundle);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'ส่งออกชุดตรวจสอบไม่สำเร็จ');
    } finally {
      setExporting(false);
    }
  };

  const integrity = data?.integrity_summary;
  const tiers = data?.evidence_tiers;

  return (
    <section
      data-testid={`workbench-evidence-card-${contextLabel.toLowerCase()}`}
      className="rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3.5 text-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <FileCheck2 className="h-4 w-4 text-[var(--color-accent)]" aria-hidden="true" />
          <span className="font-semibold text-[var(--color-text)]">
            {contextLabel} Evidence &amp; SHA-256 Integrity
          </span>
          <span className="font-mono text-[10px] text-[var(--color-text-muted)]">
            Read-only
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={syncing}
            onClick={() => void handleQuickSync()}
            className="inline-flex min-h-[30px] items-center gap-1 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-2.5 text-[11px] text-[var(--color-text)] hover:border-[var(--color-accent)]/60 disabled:opacity-50"
          >
            <GitBranch className={`h-3 w-3 ${syncing ? 'animate-spin' : ''}`} aria-hidden="true" />
            Sync Metadata
          </button>
          <button
            type="button"
            disabled={exporting}
            onClick={() => void handleQuickExport()}
            className="inline-flex min-h-[30px] items-center gap-1 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-2.5 text-[11px] text-[var(--color-text)] hover:border-[var(--color-accent)]/60 disabled:opacity-50"
          >
            <Download className="h-3 w-3" aria-hidden="true" />
            Signed JSON
          </button>
          <button
            type="button"
            onClick={() => onNavigate('evidence')}
            className="inline-flex min-h-[30px] items-center gap-1 rounded-lg border border-[var(--color-accent)]/40 bg-[var(--color-accent)]/10 px-2.5 text-[11px] font-medium text-[var(--color-accent)] hover:bg-[var(--color-accent)]/20"
          >
            Open Viewer
            <ArrowRight className="h-3 w-3" aria-hidden="true" />
          </button>
        </div>
      </div>

      <div className="mt-2.5 flex flex-wrap items-center gap-2 font-mono text-[10px]">
        <IntegrityMatchBadge status="MATCH" compact />
        <span className="tabular-nums text-[var(--color-text-secondary)]">{integrity?.match ?? 0}</span>
        <IntegrityMatchBadge status="MISMATCH" compact />
        <span className="tabular-nums text-[var(--color-text-secondary)]">{integrity?.mismatch ?? 0}</span>
        <IntegrityMatchBadge status="MISSING" compact />
        <span className="tabular-nums text-[var(--color-text-secondary)]">{integrity?.missing ?? 0}</span>
        <span className="text-[var(--color-border)]">|</span>
        <EvidenceTierBadge tier="DOCKER_VERIFIED" compact />
        <span className="tabular-nums text-[var(--color-text-secondary)]">{tiers?.docker_verified ?? 0}</span>
        <EvidenceTierBadge tier="HOST_EXECUTED" compact />
        <span className="tabular-nums text-[var(--color-text-secondary)]">{tiers?.host_executed ?? 0}</span>
        <EvidenceTierBadge tier="UNVERIFIED" compact />
        <span className="tabular-nums text-[var(--color-text-secondary)]">{tiers?.unverified ?? 0}</span>
      </div>

      {syncStatus && (
        <p className="mt-2 font-mono text-[10px] text-[var(--color-text-muted)]">
          GitHub: {syncStatus.connectors.github.status} ({syncStatus.connectors.github.reason}) · Drive: {syncStatus.connectors.google_drive.status} ({syncStatus.connectors.google_drive.reason})
        </p>
      )}
      {error && (
        <p className="mt-2 text-[11px] text-[var(--color-danger)]">{error}</p>
      )}
    </section>
  );
}
