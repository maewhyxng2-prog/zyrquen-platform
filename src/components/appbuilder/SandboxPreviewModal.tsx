import { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  Monitor,
  RefreshCw,
  ShieldAlert,
  Smartphone,
  Wrench,
  X,
} from 'lucide-react';
import {
  fetchSandboxPreview,
  type RepairProposal,
  type SandboxPreviewResult,
} from '../../services/appBuilderApi';

interface SandboxPreviewModalProps {
  workspaceId: string;
  onClose: () => void;
  onOpenFile?: (relPath: string) => void;
}

export function SandboxPreviewModal({
  workspaceId,
  onClose,
  onOpenFile,
}: SandboxPreviewModalProps) {
  const [viewport, setViewport] = useState<'mobile' | 'desktop'>('mobile');
  const [loading, setLoading] = useState(true);
  const [preview, setPreview] = useState<SandboxPreviewResult | null>(null);
  const [errorCode, setErrorCode] = useState<string | null>(null);
  const [proposals, setProposals] = useState<RepairProposal[]>([]);

  const loadPreview = useCallback(async () => {
    setLoading(true);
    setErrorCode(null);
    setProposals([]);
    try {
      const res = await fetchSandboxPreview(workspaceId);
      if (res.ok) {
        setPreview(res);
      } else {
        setPreview(null);
        setErrorCode(res.code);
        setProposals(res.repairProposals);
      }
    } catch (err) {
      setPreview(null);
      setErrorCode(err instanceof Error ? err.message : 'PREVIEW_LOAD_FAILED');
    } finally {
      setLoading(false);
    }
  }, [workspaceId]);

  useEffect(() => {
    void loadPreview();
  }, [loadPreview]);

  return (
    <div
      className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-2 sm:p-4"
      role="dialog"
      aria-modal="true"
      aria-label={`Live Preview ${workspaceId}`}
    >
      <div className="w-full max-w-5xl h-[92dvh] rounded-2xl border border-[rgba(148,163,214,0.28)] bg-[#0b0f1f] flex flex-col overflow-hidden shadow-2xl">
        {/* Header */}
        <div className="px-3 py-2.5 border-b border-[rgba(148,163,214,0.16)] bg-[#0f1428] flex flex-wrap items-center justify-between gap-2 shrink-0">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-1.5">
              <p className="text-xs sm:text-sm font-semibold text-white truncate">
                Live Preview: {workspaceId}
              </p>
              <span className="inline-flex items-center rounded border border-amber-400/40 bg-amber-950/40 px-1.5 py-0.5 text-[9.5px] font-semibold text-amber-200">
                Sandbox iframe · ไม่ใช่ Worker Build จริง
              </span>
            </div>
            {preview && (
              <p
                className="text-[10px] text-[#8f9bc2] truncate mt-0.5"
                style={{ fontFamily: 'var(--font-mono)' }}
              >
                esbuild · {preview.bundleBytes.toLocaleString()}B · sha256:{preview.sha256.slice(0, 14)}… · sandbox=&quot;allow-scripts&quot; (no same-origin)
              </p>
            )}
          </div>

          <div className="flex items-center gap-1.5 shrink-0">
            <div className="flex items-center rounded-lg border border-[rgba(148,163,214,0.2)] bg-[#090d1b] p-0.5">
              <button
                type="button"
                onClick={() => setViewport('mobile')}
                className={`inline-flex items-center gap-1 px-2 py-1 rounded-md text-[10.5px] cursor-pointer ${
                  viewport === 'mobile' ? 'bg-[#6d4aff] text-white font-semibold' : 'text-[#9aa7cc]'
                }`}
              >
                <Smartphone className="w-3 h-3" />
                <span>มือถือ</span>
              </button>
              <button
                type="button"
                onClick={() => setViewport('desktop')}
                className={`inline-flex items-center gap-1 px-2 py-1 rounded-md text-[10.5px] cursor-pointer ${
                  viewport === 'desktop' ? 'bg-[#6d4aff] text-white font-semibold' : 'text-[#9aa7cc]'
                }`}
              >
                <Monitor className="w-3 h-3" />
                <span>เดสก์ท็อป</span>
              </button>
            </div>
            <button
              type="button"
              onClick={() => void loadPreview()}
              disabled={loading}
              className="inline-flex items-center justify-center h-8 w-8 rounded-lg border border-[rgba(148,163,214,0.22)] bg-[#13192f] text-[#cbd5e1] hover:text-white disabled:opacity-45 cursor-pointer"
              aria-label="รีเฟรช Live Preview"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            </button>
            <button
              type="button"
              onClick={onClose}
              className="inline-flex items-center justify-center h-8 w-8 rounded-lg border border-[rgba(148,163,214,0.22)] bg-[#13192f] text-[#cbd5e1] hover:text-white cursor-pointer"
              aria-label="ปิด Live Preview"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Body */}
        <div className="flex-1 min-h-0 overflow-auto bg-[#060913] p-3 flex justify-center">
          {loading ? (
            <div className="flex flex-col items-center justify-center gap-2 text-xs text-[#9aa7cc]">
              <RefreshCw className="w-5 h-5 animate-spin text-[#a78bfa]" />
              <span>กำลังตรวจความปลอดภัยและ bundle แอปด้วย esbuild...</span>
            </div>
          ) : errorCode ? (
            <div className="max-w-xl w-full my-auto rounded-xl border border-red-400/35 bg-[#190f18] p-4 space-y-3 text-xs">
              <div className="flex items-start gap-2 text-red-200">
                <ShieldAlert className="w-4 h-4 shrink-0 mt-0.5 text-red-300" />
                <div>
                  <p className="font-semibold">ระงับ Live Preview (Fail-closed): {errorCode}</p>
                  <p className="text-[11px] text-red-200/80 mt-0.5">
                    ระบบไม่รันโค้ดที่ยังไม่ผ่านการตรวจ syntax, dependency allowlist, Secret หรือรูปแบบที่เสี่ยง
                  </p>
                </div>
              </div>
              {proposals.length > 0 && (
                <div className="space-y-2 pt-1 border-t border-red-400/20">
                  <p className="flex items-center gap-1.5 font-semibold text-amber-200">
                    <Wrench className="w-3.5 h-3.5" />
                    <span>ข้อเสนอการซ่อม ({proposals.length} รายการ)</span>
                  </p>
                  {proposals.map((p) => (
                    <div
                      key={p.id}
                      className="rounded-lg border border-amber-400/25 bg-[#0e0c18] p-2.5 space-y-1 text-[11px]"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-white" style={{ fontFamily: 'var(--font-mono)' }}>
                          [{p.rule}] {p.path}
                        </span>
                        {onOpenFile && p.path && !p.path.endsWith('/') && (
                          <button
                            type="button"
                            onClick={() => {
                              onOpenFile(p.path);
                              onClose();
                            }}
                            className="text-[10.5px] text-sky-300 hover:text-white underline cursor-pointer shrink-0"
                          >
                            เปิดแก้ไฟล์
                          </button>
                        )}
                      </div>
                      <p className="text-red-200/90">{p.message}</p>
                      <p className="text-amber-200/90">แนะนำ: {p.suggestion}</p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ) : preview ? (
            <div
              className={`h-full flex flex-col transition-all ${
                viewport === 'mobile'
                  ? 'w-[390px] max-w-full rounded-[24px] border-2 border-[rgba(148,163,214,0.32)] overflow-hidden shadow-2xl bg-[#0b1020]'
                  : 'w-full rounded-xl border border-[rgba(148,163,214,0.2)] overflow-hidden bg-[#0b1020]'
              }`}
            >
              <iframe
                title={`ZYRQUEN Preview ${workspaceId}`}
                sandbox="allow-scripts"
                srcDoc={preview.html}
                className="w-full flex-1 border-0 bg-[#0b1020]"
              />
            </div>
          ) : null}
        </div>

        <div className="px-3 py-1.5 bg-[#0f1428] border-t border-[rgba(148,163,214,0.12)] flex items-center gap-1.5 text-[10px] text-[#9aa7cc] shrink-0">
          <AlertTriangle className="w-3 h-3 text-amber-300 shrink-0" />
          <span>
            แยก origin ด้วย sandbox=&quot;allow-scripts&quot; + CSP ปิดการเชื่อมต่อเครือข่าย ข้อมูลในฟอร์ม Preview เก็บเฉพาะในหน่วยความจำรอบนี้
          </span>
        </div>
      </div>
    </div>
  );
}
