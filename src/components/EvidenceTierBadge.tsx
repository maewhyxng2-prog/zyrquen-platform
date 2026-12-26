import { AlertTriangle, CheckCircle2, HelpCircle, ShieldAlert } from 'lucide-react';
import type { EvidenceIntegrityStatus, EvidenceTier } from '../types';

export function IntegrityMatchBadge({
  status,
  compact = false,
}: {
  status: EvidenceIntegrityStatus;
  compact?: boolean;
}) {
  const base =
    'inline-flex shrink-0 items-center gap-1 rounded-md border font-mono font-semibold whitespace-nowrap ' +
    (compact ? 'px-1.5 py-0.5 text-[10px]' : 'px-2 py-0.5 text-[11px]');

  if (status === 'MATCH') {
    return (
      <span
        data-testid="integrity-badge-match"
        className={`${base} border-[var(--color-success)]/40 bg-[var(--color-success)]/10 text-[var(--color-success)]`}
      >
        <CheckCircle2 className={compact ? 'h-3 w-3' : 'h-3.5 w-3.5'} aria-hidden="true" />
        MATCH
      </span>
    );
  }
  if (status === 'MISMATCH') {
    return (
      <span
        data-testid="integrity-badge-mismatch"
        className={`${base} border-[var(--color-danger)]/40 bg-[var(--color-danger)]/10 text-[var(--color-danger)]`}
      >
        <ShieldAlert className={compact ? 'h-3 w-3' : 'h-3.5 w-3.5'} aria-hidden="true" />
        MISMATCH
      </span>
    );
  }
  if (status === 'MISSING') {
    return (
      <span
        data-testid="integrity-badge-missing"
        className={`${base} border-[var(--color-danger)]/40 bg-[var(--color-danger)]/10 text-[var(--color-danger)]`}
      >
        <AlertTriangle className={compact ? 'h-3 w-3' : 'h-3.5 w-3.5'} aria-hidden="true" />
        MISSING
      </span>
    );
  }
  return (
    <span
      data-testid="integrity-badge-unverified"
      className={`${base} border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-text-secondary)]`}
    >
      <HelpCircle className={compact ? 'h-3 w-3' : 'h-3.5 w-3.5'} aria-hidden="true" />
      UNVERIFIED
    </span>
  );
}

export function EvidenceTierBadge({
  tier,
  compact = false,
}: {
  tier: EvidenceTier;
  compact?: boolean;
}) {
  const base =
    'inline-flex shrink-0 items-center gap-1 rounded-md border font-mono whitespace-nowrap ' +
    (compact ? 'px-1.5 py-0.5 text-[10px]' : 'px-2 py-0.5 text-[11px]');

  if (tier === 'DOCKER_VERIFIED') {
    return (
      <span
        data-testid="evidence-badge-docker-verified"
        className={`${base} border-[var(--color-success)]/40 bg-[var(--color-success)]/10 text-[var(--color-success)]`}
      >
        <CheckCircle2 className={compact ? 'h-3 w-3' : 'h-3.5 w-3.5'} aria-hidden="true" />
        Docker-verified
      </span>
    );
  }
  if (tier === 'HOST_EXECUTED') {
    return (
      <span
        data-testid="evidence-badge-host-executed"
        className={`${base} border-[var(--color-warning)]/40 bg-[var(--color-warning)]/10 text-[var(--color-warning)]`}
      >
        <AlertTriangle className={compact ? 'h-3 w-3' : 'h-3.5 w-3.5'} aria-hidden="true" />
        Host-executed
      </span>
    );
  }
  if (tier === 'BLOCKED') {
    return (
      <span
        data-testid="evidence-badge-blocked"
        className={`${base} border-[var(--color-danger)]/40 bg-[var(--color-danger)]/10 text-[var(--color-danger)]`}
      >
        <ShieldAlert className={compact ? 'h-3 w-3' : 'h-3.5 w-3.5'} aria-hidden="true" />
        Blocked
      </span>
    );
  }
  return (
    <span
      data-testid="evidence-badge-unverified"
      className={`${base} border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-text-secondary)]`}
    >
      <HelpCircle className={compact ? 'h-3 w-3' : 'h-3.5 w-3.5'} aria-hidden="true" />
      Unverified
    </span>
  );
}

export function SandboxStatusBadge({ status }: { status: string }) {
  const up = String(status || 'BLOCKED').toUpperCase();
  const base =
    'inline-flex shrink-0 items-center gap-1 rounded-md border px-2 py-0.5 font-mono text-[11px] font-semibold whitespace-nowrap';

  if (up === 'READY') {
    return (
      <span className={`${base} border-[var(--color-success)]/40 bg-[var(--color-success)]/10 text-[var(--color-success)]`}>
        <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
        READY (Docker)
      </span>
    );
  }
  if (up === 'READY_FALLBACK') {
    return (
      <span className={`${base} border-[var(--color-warning)]/40 bg-[var(--color-warning)]/10 text-[var(--color-warning)]`}>
        <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
        READY_FALLBACK (bwrap)
      </span>
    );
  }
  return (
    <span className={`${base} border-[var(--color-danger)]/40 bg-[var(--color-danger)]/10 text-[var(--color-danger)]`}>
      <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
      BLOCKED
    </span>
  );
}
