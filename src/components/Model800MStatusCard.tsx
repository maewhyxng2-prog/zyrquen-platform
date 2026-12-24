import { useEffect, useState } from 'react';
import { AlertTriangle, BrainCircuit, CheckCircle2, Cpu, ShieldAlert } from 'lucide-react';
import { apiRequest } from '../lib/api';

interface Model800MStatusResponse {
  ok?: boolean;
  architecture?: string;
  parameter_count?: number;
  weights_memory_estimate_gb?: { fp32?: number; bf16?: number };
  torch_available?: boolean;
  cuda_available?: boolean;
  cuda_device_name?: string | null;
  checkpoint_configured?: boolean;
  checkpoint_path_label?: string | null;
  checkpoint_present?: boolean;
  weights_ready?: boolean;
  connected_to_orchestrator?: boolean;
  adapter_status?: string;
  blockers?: string[];
  notes?: string;
}

export function Model800MStatusCard({ token }: { token: string | null }) {
  const [status, setStatus] = useState<Model800MStatusResponse | null>(null);
  const [loadedToken, setLoadedToken] = useState<string | null>(null);
  const [requestError, setRequestError] = useState<{ token: string; message: string } | null>(null);

  useEffect(() => {
    if (!token) return undefined;
    const controller = new AbortController();
    let active = true;
    const requestToken = token;
    apiRequest<Model800MStatusResponse>('/api/models/800m/status', { token, signal: controller.signal })
      .then((res) => {
        if (active) setStatus(res);
      })
      .catch(() => {
        if (active) setRequestError({ token: requestToken, message: 'ไม่สามารถดึงสถานะ 800M Adapter ได้' });
      })
      .finally(() => {
        if (active) setLoadedToken(requestToken);
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [token]);

  const isLoading = Boolean(token) && loadedToken !== token;
  const visibleError = !token
    ? 'Not Connected'
    : requestError?.token === token
      ? requestError.message
      : null;
  const blockers = status?.blockers || [];
  const connected = status?.connected_to_orchestrator === true;

  return (
    <section
      aria-label="สถานะ ZYRQUEN 800M Adapter"
      className="zyrq-glass-card rounded-2xl p-4 text-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--color-border)] pb-3">
        <div className="flex items-center gap-2.5">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl border border-violet-400/30 bg-violet-500/15 text-violet-300">
            <BrainCircuit className="h-4 w-4" aria-hidden="true" />
          </span>
          <div>
            <h2 className="font-display text-sm font-bold text-[var(--color-text)]">
              ZYRQUEN 800M Adapter
            </h2>
            <p className="font-mono text-[10px] text-[var(--color-text-muted)]">
              {status?.architecture || 'ZYRQUEN_800M_INDEPENDENT'} ·{' '}
              {(status?.parameter_count ?? 800401408).toLocaleString()} params
            </p>
          </div>
        </div>

        <span
          className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 font-mono text-[10px] font-semibold ${
            status?.weights_ready
              ? 'border-emerald-400/35 bg-emerald-500/15 text-emerald-300'
              : 'border-amber-400/35 bg-amber-500/15 text-amber-300'
          }`}
        >
          {status?.weights_ready ? (
            <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
          ) : (
            <AlertTriangle className="h-3 w-3" aria-hidden="true" />
          )}
          {isLoading ? 'CHECKING' : status?.adapter_status || 'UNKNOWN'}
        </span>
      </div>

      {visibleError ? (
        <p className="pt-3 text-[var(--color-text-secondary)]">{visibleError}</p>
      ) : (
        <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
          <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)]/70 p-2.5">
            <p className="text-[10px] text-[var(--color-text-muted)]">PyTorch</p>
            <p className="mt-0.5 font-mono font-semibold text-[var(--color-text)]">
              {status?.torch_available ? 'Available' : 'Missing'}
            </p>
          </div>
          <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)]/70 p-2.5">
            <p className="inline-flex items-center gap-1 text-[10px] text-[var(--color-text-muted)]">
              <Cpu className="h-3 w-3" aria-hidden="true" /> CUDA
            </p>
            <p className="mt-0.5 truncate font-mono font-semibold text-[var(--color-text)]">
              {status?.cuda_available ? status.cuda_device_name || 'Ready' : 'Unavailable'}
            </p>
          </div>
          <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)]/70 p-2.5">
            <p className="text-[10px] text-[var(--color-text-muted)]">Checkpoint</p>
            <p className="mt-0.5 truncate font-mono font-semibold text-[var(--color-text)]">
              {status?.checkpoint_present
                ? status.checkpoint_path_label || 'Present'
                : 'Not Found'}
            </p>
          </div>
          <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)]/70 p-2.5">
            <p className="text-[10px] text-[var(--color-text-muted)]">Orchestrator Link</p>
            <p className="mt-0.5 font-mono font-semibold text-[var(--color-text)]">
              {connected ? 'Connected' : 'Not Connected'}
            </p>
          </div>
        </div>
      )}

      {blockers.length > 0 && (
        <div className="mt-3 flex flex-wrap items-center gap-1.5 rounded-xl border border-amber-400/25 bg-amber-500/10 px-3 py-2 text-[11px] text-amber-200">
          <ShieldAlert className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          <span className="font-medium">Blockers:</span>
          {blockers.map((b) => (
            <span key={b} className="rounded-md bg-black/30 px-1.5 py-0.5 font-mono text-[10px]">
              {b}
            </span>
          ))}
        </div>
      )}
    </section>
  );
}
