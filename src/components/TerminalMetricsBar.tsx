import { useEffect, useState } from 'react';
import { Clock, Cpu, RefreshCw, Server } from 'lucide-react';

export interface BrowserMemoryMetrics {
  usedBytes: number;
  limitBytes: number | null;
}

export interface ServerMemoryMetrics {
  usedMb: number;
  totalMb: number;
  availableMb: number;
  source: string;
}

interface PerformanceWithMemory extends Performance {
  memory?: {
    usedJSHeapSize?: number;
    totalJSHeapSize?: number;
    jsHeapSizeLimit?: number;
  };
}

export function readBrowserJsHeapMemory(): BrowserMemoryMetrics | null {
  if (typeof performance === 'undefined') return null;
  const mem = (performance as PerformanceWithMemory).memory;
  if (!mem || typeof mem.usedJSHeapSize !== 'number' || !Number.isFinite(mem.usedJSHeapSize) || mem.usedJSHeapSize < 0) {
    return null;
  }
  const limitBytes =
    typeof mem.jsHeapSizeLimit === 'number' && Number.isFinite(mem.jsHeapSizeLimit) && mem.jsHeapSizeLimit > 0
      ? mem.jsHeapSizeLimit
      : null;
  return { usedBytes: mem.usedJSHeapSize, limitBytes };
}

export function formatCommandDuration(ms: number | null): string {
  if (ms === null || !Number.isFinite(ms) || ms < 0) return 'N/A';
  if (ms < 10) return `${ms.toFixed(1)} ms`;
  if (ms < 1000) return `${Math.round(ms)} ms`;
  return `${(ms / 1000).toFixed(2)} s`;
}

function formatBytesToMb(bytes: number): string {
  const mb = bytes / (1024 * 1024);
  return mb >= 100 ? mb.toFixed(0) : mb.toFixed(1);
}

interface TerminalMetricsBarProps {
  running: boolean;
  elapsedMs: number;
  lastDurationMs: number | null;
  lastOutcome: 'ok' | 'failed' | null;
  serverMemory: ServerMemoryMetrics | null;
  serverMemoryLoading?: boolean;
  onRefreshServerMemory?: () => void;
}

export function TerminalMetricsBar({
  running,
  elapsedMs,
  lastDurationMs,
  lastOutcome,
  serverMemory,
  serverMemoryLoading = false,
  onRefreshServerMemory,
}: TerminalMetricsBarProps) {
  const [browserHeap, setBrowserHeap] = useState<BrowserMemoryMetrics | null>(() => readBrowserJsHeapMemory());

  useEffect(() => {
    if (readBrowserJsHeapMemory() === null) return undefined;
    const kick = window.setTimeout(() => {
      setBrowserHeap(readBrowserJsHeapMemory());
    }, 0);
    const id = window.setInterval(() => {
      setBrowserHeap(readBrowserJsHeapMemory());
    }, 5000);
    return () => {
      window.clearTimeout(kick);
      window.clearInterval(id);
    };
  }, [lastDurationMs]);

  const displayedDuration = running
    ? formatCommandDuration(elapsedMs)
    : formatCommandDuration(lastDurationMs);

  const durationCaption = running
    ? 'Running (client timer)'
    : lastDurationMs === null
      ? 'No command measured'
      : lastOutcome === 'failed'
        ? 'Last run failed'
        : 'Last run completed';

  const heapText = browserHeap
    ? browserHeap.limitBytes
      ? `${formatBytesToMb(browserHeap.usedBytes)} / ${formatBytesToMb(browserHeap.limitBytes)} MB`
      : `${formatBytesToMb(browserHeap.usedBytes)} MB`
    : 'N/A';

  const serverRamText = serverMemory
    ? `${serverMemory.usedMb.toFixed(0)} / ${serverMemory.totalMb.toFixed(0)} MB`
    : 'N/A';

  return (
    <div
      aria-label="Terminal real-time metrics"
      className="mt-3 grid w-full min-w-0 grid-cols-1 gap-2 min-[340px]:grid-cols-2 lg:grid-cols-3"
    >
      {/* Command Duration (monotonic performance.now()) */}
      <div className="flex min-w-0 items-start gap-2.5 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2.5">
        <Clock
          className={`mt-0.5 h-4 w-4 shrink-0 ${
            running ? 'text-[var(--color-accent)]' : 'text-[var(--color-text-muted)]'
          }`}
          aria-hidden="true"
        />
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5 text-[11px] font-medium text-[var(--color-text-muted)]">
            <span className="truncate">Command duration</span>
            {running && (
              <span
                aria-label="Command running"
                className="inline-block h-1.5 w-1.5 shrink-0 rounded-full bg-[var(--color-accent)]"
              />
            )}
          </div>
          <div
            data-testid="metric-command-duration"
            className="mt-0.5 truncate font-mono text-sm font-semibold tabular-nums text-[var(--color-text)]"
          >
            {displayedDuration}
          </div>
          <div className="truncate text-[10px] text-[var(--color-text-muted)]">
            {durationCaption}
          </div>
        </div>
      </div>

      {/* Browser JS Heap (performance.memory only — never Server/Worker RAM) */}
      <div className="flex min-w-0 items-start gap-2.5 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2.5">
        <Cpu className="mt-0.5 h-4 w-4 shrink-0 text-[var(--color-text-muted)]" aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <div className="truncate text-[11px] font-medium text-[var(--color-text-muted)]">
            Browser JS heap
          </div>
          <div
            data-testid="metric-browser-heap"
            className="mt-0.5 truncate font-mono text-sm font-semibold tabular-nums text-[var(--color-text)]"
          >
            {heapText}
          </div>
          <div className="truncate text-[10px] text-[var(--color-text-muted)]">
            {browserHeap ? 'performance.memory (not server)' : 'Unsupported in browser'}
          </div>
        </div>
      </div>

      {/* Server Host RAM (real GET /api/tool-center resource_snapshot.system only) */}
      <div className="flex min-w-0 items-start justify-between gap-2 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2.5 min-[340px]:col-span-2 lg:col-span-1">
        <div className="flex min-w-0 items-start gap-2.5">
          <Server className="mt-0.5 h-4 w-4 shrink-0 text-[var(--color-text-muted)]" aria-hidden="true" />
          <div className="min-w-0">
            <div className="truncate text-[11px] font-medium text-[var(--color-text-muted)]">
              Server host RAM
            </div>
            <div
              data-testid="metric-server-ram"
              className="mt-0.5 truncate font-mono text-sm font-semibold tabular-nums text-[var(--color-text)]"
            >
              {serverRamText}
            </div>
            <div className="truncate text-[10px] text-[var(--color-text-muted)]">
              {serverMemory ? serverMemory.source : 'Load via /api/tool-center'}
            </div>
          </div>
        </div>
        {onRefreshServerMemory && (
          <button
            type="button"
            onClick={onRefreshServerMemory}
            disabled={serverMemoryLoading}
            aria-label="Refresh server memory metric"
            title="Fetch real server host RAM from GET /api/tool-center"
            className="flex min-h-[36px] min-w-[36px] shrink-0 items-center justify-center rounded-lg text-[var(--color-text-muted)] transition-colors hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)] disabled:opacity-40"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${serverMemoryLoading ? 'animate-spin' : ''}`}
              aria-hidden="true"
            />
          </button>
        )}
      </div>
    </div>
  );
}
