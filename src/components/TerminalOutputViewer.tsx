import { Fragment, useMemo, useState, type ReactNode } from 'react';
import {
  AlertTriangle,
  Check,
  ChevronDown,
  ChevronRight,
  Copy,
  Maximize2,
  Minimize2,
  Search,
  ShieldAlert,
  WrapText,
  X,
} from 'lucide-react';

export interface ToolExecutionEntry {
  id: string;
  actionId: string;
  label: string;
  capability: string;
  risk: string;
  requestInput: Record<string, unknown>;
  status: string;
  httpStatus?: number | null;
  ok: boolean;
  durationMs: number;
  backendLatencyMs?: number | null;
  at: string;
  result?: Record<string, unknown> | null;
  error?: string | null;
}

type OutputViewMode = 'formatted' | 'raw' | 'structured';

const JSON_TOKEN_REGEX =
  /("(?:\\u[a-fA-F0-9]{4}|\\[^u]|[^\\"])*"(?:\s*:)?|\b(?:true|false|null)\b|-?\d+(?:\.\d*)?(?:[eE][+-]?\d+)?)/g;

const ERROR_LINE_REGEX = /\b(error|failed|exception|traceback|denied|blocked|refused|fatal|enoent|eacces|timeout)\b/i;
const SUCCESS_LINE_REGEX = /\b(passed|success|completed|ok|verified|clean)\b/i;
const WARN_LINE_REGEX = /\b(warn|warning|pending_approval|deprecated|skipped|unverified)\b/i;

function highlightSearchMatches(text: string, query: string) {
  if (!query) return text;
  const escaped = query.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const regex = new RegExp(`(${escaped})`, 'gi');
  const parts = text.split(regex);
  if (parts.length <= 1) return text;
  return parts.map((part, idx) =>
    part.toLowerCase() === query.toLowerCase() ? (
      <mark
        key={idx}
        className="rounded bg-amber-400/30 px-0.5 text-amber-100"
      >
        {part}
      </mark>
    ) : (
      <Fragment key={idx}>{part}</Fragment>
    )
  );
}

function renderJsonLine(line: string, searchQuery: string) {
  const nodes: ReactNode[] = [];
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  JSON_TOKEN_REGEX.lastIndex = 0;

  while ((match = JSON_TOKEN_REGEX.exec(line)) !== null) {
    if (match.index > lastIndex) {
      nodes.push(highlightSearchMatches(line.slice(lastIndex, match.index), searchQuery) as string);
    }
    const token = match[0];
    let cls: string;
    if (token.startsWith('"')) {
      cls = token.endsWith(':') ? 'text-sky-300' : 'text-emerald-300';
    } else if (token === 'true' || token === 'false') {
      cls = 'text-violet-300';
    } else if (token === 'null') {
      cls = 'text-slate-400 italic';
    } else {
      cls = 'text-amber-300';
    }
    nodes.push(
      <span key={`${match.index}-${token.length}`} className={cls}>
        {highlightSearchMatches(token, searchQuery)}
      </span>
    );
    lastIndex = match.index + token.length;
  }

  if (lastIndex < line.length) {
    nodes.push(highlightSearchMatches(line.slice(lastIndex), searchQuery) as string);
  }
  return nodes.length > 0 ? nodes : line || ' ';
}

function renderPlainLine(line: string, searchQuery: string) {
  let cls = 'text-slate-200';
  if (ERROR_LINE_REGEX.test(line)) {
    cls = 'text-rose-300';
  } else if (WARN_LINE_REGEX.test(line)) {
    cls = 'text-amber-300';
  } else if (SUCCESS_LINE_REGEX.test(line)) {
    cls = 'text-emerald-300';
  }
  return <span className={cls}>{highlightSearchMatches(line, searchQuery)}</span>;
}

function extractReadableBlocks(result: Record<string, unknown>) {
  const blocks: Array<{ label: string; kind: 'text' | 'json'; value: string }> = [];
  const output = result.output;

  if (typeof output === 'string' && output.trim()) {
    blocks.push({ label: 'Output', kind: 'text', value: output });
  } else if (output && typeof output === 'object' && !Array.isArray(output)) {
    const outObj = output as Record<string, unknown>;
    const preferredOrder = ['stdout', 'stderr', 'content', 'summary', 'diff', 'branch', 'files', 'entries'];
    const seen = new Set<string>();

    for (const key of preferredOrder) {
      if (!(key in outObj) || outObj[key] === undefined || outObj[key] === null) continue;
      seen.add(key);
      const val = outObj[key];
      if (typeof val === 'string') {
        blocks.push({ label: key, kind: 'text', value: val });
      } else {
        blocks.push({ label: key, kind: 'json', value: JSON.stringify(val, null, 2) });
      }
    }

    const rest: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(outObj)) {
      if (!seen.has(k)) rest[k] = v;
    }
    if (Object.keys(rest).length > 0) {
      blocks.push({ label: seen.size > 0 ? 'Additional output' : 'Output', kind: 'json', value: JSON.stringify(rest, null, 2) });
    }
  } else if (Array.isArray(output)) {
    blocks.push({ label: 'Output', kind: 'json', value: JSON.stringify(output, null, 2) });
  }

  if (typeof result.error === 'string' && result.error.trim()) {
    blocks.unshift({ label: 'Error', kind: 'text', value: result.error });
  }

  return blocks;
}

export function formatStatusBadgeTone(status: string, ok?: boolean) {
  const upper = status.toUpperCase();
  if (upper === 'BLOCKED' || upper === 'PERMISSION_BLOCKED') {
    return 'text-[var(--color-danger)] border-[var(--color-danger)]/35 bg-[var(--color-danger-bg)]';
  }
  if (upper === 'FAILED' || upper === 'ERROR' || upper === 'TIMEOUT') {
    return 'text-[var(--color-danger)] border-[var(--color-danger)]/35 bg-[var(--color-danger-bg)]';
  }
  if (upper === 'PENDING_APPROVAL' || upper === 'NEEDS_APPROVAL' || upper === 'PARTIAL_SUCCESS') {
    return 'text-[var(--color-warning)] border-[var(--color-warning)]/35 bg-[var(--color-warning-bg)]';
  }
  if (upper === 'COMPLETED' || upper === 'PASS' || upper === 'SUCCESS' || ok === true) {
    return 'text-[var(--color-success)] border-[var(--color-success)]/35 bg-[var(--color-success-bg)]';
  }
  return 'text-[var(--color-text-secondary)] border-[var(--color-border)] bg-[var(--color-surface-raised)]';
}

interface TerminalOutputViewerProps {
  running: boolean;
  runningLabel?: string;
  elapsedMs: number;
  activeEntry: ToolExecutionEntry | null;
  error: string | null;
  errorStatus?: number | null;
  endpointLabel?: string;
  onRetry?: () => void;
  onCancel?: () => void;
}

export function TerminalOutputViewer({
  running,
  runningLabel,
  elapsedMs,
  activeEntry,
  error,
  errorStatus,
  endpointLabel = 'POST /api/tool-center/execute',
  onRetry,
  onCancel,
}: TerminalOutputViewerProps) {
  const [viewMode, setViewMode] = useState<OutputViewMode>('formatted');
  const [wrapLines, setWrapLines] = useState(true);
  const [showLineNumbers, setShowLineNumbers] = useState(true);
  const [expanded, setExpanded] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [copied, setCopied] = useState(false);
  const [showDetails, setShowDetails] = useState(false);

  const rawJson = useMemo(() => {
    if (!activeEntry?.result) return '';
    return JSON.stringify(activeEntry.result, null, 2);
  }, [activeEntry]);

  const readableBlocks = useMemo(() => {
    if (!activeEntry?.result) return [];
    return extractReadableBlocks(activeEntry.result);
  }, [activeEntry]);

  const displayText = useMemo(() => {
    if (error) return error;
    if (!activeEntry?.result) return '';
    if (viewMode === 'structured' && readableBlocks.length > 0) {
      return readableBlocks.map((b) => `[${b.label}]\n${b.value}`).join('\n\n');
    }
    return rawJson;
  }, [activeEntry, error, rawJson, readableBlocks, viewMode]);

  const lines = useMemo(() => displayText.split('\n'), [displayText]);

  const matchCount = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q || !displayText) return 0;
    let count = 0;
    let idx = 0;
    const lower = displayText.toLowerCase();
    while ((idx = lower.indexOf(q, idx)) !== -1) {
      count += 1;
      idx += q.length;
    }
    return count;
  }, [displayText, searchQuery]);

  async function handleCopy() {
    if (!displayText) return;
    try {
      await navigator.clipboard.writeText(displayText);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // Clipboard API may be blocked in restricted contexts; fail silently
    }
  }

  const realExitCode = useMemo(() => {
    const res = activeEntry?.result;
    if (!res) return null;
    if (typeof res.exit_code === 'number' && Number.isFinite(res.exit_code)) {
      return res.exit_code;
    }
    const out = res.output;
    if (out && typeof out === 'object' && !Array.isArray(out)) {
      const code = (out as Record<string, unknown>).exit_code;
      if (typeof code === 'number' && Number.isFinite(code)) {
        return code;
      }
    }
    return null;
  }, [activeEntry]);

  const effectiveStatus = running
    ? 'RUNNING'
    : error
      ? errorStatus === 403
        ? 'BLOCKED'
        : 'FAILED'
      : activeEntry?.status || 'IDLE';

  const hasResult = Boolean(activeEntry?.result);
  const effectiveDuration = running
    ? `${(elapsedMs / 1000).toFixed(1)}s`
    : activeEntry
      ? `${activeEntry.durationMs} ms`
      : null;

  const isBlocked = effectiveStatus === 'BLOCKED' || errorStatus === 403;
  const isPendingApproval = effectiveStatus === 'PENDING_APPROVAL' || effectiveStatus === 'NEEDS_APPROVAL';

  return (
    <div
      className={`overflow-hidden rounded-xl border border-[#232936] bg-[#0A0D14] text-slate-100 ${
        expanded ? 'fixed inset-3 z-50 flex flex-col shadow-2xl sm:inset-6' : ''
      }`}
    >
      {/* Terminal Console Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/10 bg-[#0F131D] px-3 py-2">
        <div className="flex min-w-0 items-center gap-2 text-xs font-mono text-slate-300">
          <span className="truncate font-medium text-slate-200">
            zyrquen-tool-center
          </span>
          <span className="text-slate-600" aria-hidden="true">/</span>
          <span
            className={`whitespace-nowrap text-[11px] ${
              running
                ? 'text-sky-300'
                : isBlocked || effectiveStatus === 'FAILED'
                  ? 'text-rose-300'
                  : isPendingApproval
                    ? 'text-amber-300'
                    : hasResult
                      ? 'text-emerald-300'
                      : 'text-slate-400'
            }`}
          >
            {effectiveStatus}
          </span>
          {effectiveDuration && (
            <>
              <span className="hidden text-slate-600 sm:inline" aria-hidden="true">·</span>
              <span className="hidden font-mono text-[11px] tabular-nums text-slate-400 sm:inline">
                {effectiveDuration}
              </span>
            </>
          )}
          {!running && realExitCode !== null && (
            <>
              <span className="text-slate-600" aria-hidden="true">·</span>
              <span
                className={`rounded border px-1.5 py-0.5 font-mono text-[10px] tabular-nums ${
                  realExitCode === 0
                    ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
                    : 'border-rose-500/30 bg-rose-500/10 text-rose-300'
                }`}
              >
                exit {realExitCode}
              </span>
            </>
          )}
        </div>

        <div className="flex shrink-0 items-center gap-1">
          {hasResult && (
            <div
              role="tablist"
              aria-label="Output format"
              className="mr-1 inline-flex items-center rounded-lg border border-white/10 bg-black/25 p-0.5 text-[11px]"
            >
              <button
                type="button"
                role="tab"
                aria-selected={viewMode === 'formatted'}
                onClick={() => setViewMode('formatted')}
                className={`rounded-md px-2 py-1 whitespace-nowrap transition-colors ${
                  viewMode === 'formatted'
                    ? 'bg-sky-500/20 text-sky-200'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                JSON
              </button>
              {readableBlocks.length > 0 && (
                <button
                  type="button"
                  role="tab"
                  aria-selected={viewMode === 'structured'}
                  onClick={() => setViewMode('structured')}
                  className={`rounded-md px-2 py-1 whitespace-nowrap transition-colors ${
                    viewMode === 'structured'
                      ? 'bg-sky-500/20 text-sky-200'
                      : 'text-slate-400 hover:text-slate-200'
                  }`}
                >
                  Readable
                </button>
              )}
              <button
                type="button"
                role="tab"
                aria-selected={viewMode === 'raw'}
                onClick={() => setViewMode('raw')}
                className={`rounded-md px-2 py-1 whitespace-nowrap transition-colors ${
                  viewMode === 'raw'
                    ? 'bg-sky-500/20 text-sky-200'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                Raw
              </button>
            </div>
          )}

          <button
            type="button"
            onClick={() => {
              setSearchOpen((open) => !open);
              if (searchOpen) setSearchQuery('');
            }}
            disabled={!displayText}
            aria-label="Search output"
            title="Search output"
            className="flex h-8 w-8 items-center justify-center rounded-lg text-slate-400 transition-colors hover:bg-white/10 hover:text-slate-100 disabled:opacity-35"
          >
            <Search className="h-3.5 w-3.5" aria-hidden="true" />
          </button>

          <button
            type="button"
            onClick={() => setWrapLines((w) => !w)}
            aria-label={wrapLines ? 'Disable line wrap' : 'Enable line wrap'}
            aria-pressed={wrapLines}
            title={wrapLines ? 'Wrap lines: on' : 'Wrap lines: off'}
            className={`flex h-8 w-8 items-center justify-center rounded-lg transition-colors hover:bg-white/10 ${
              wrapLines ? 'text-sky-300' : 'text-slate-400 hover:text-slate-100'
            }`}
          >
            <WrapText className="h-3.5 w-3.5" aria-hidden="true" />
          </button>

          <button
            type="button"
            onClick={() => setShowLineNumbers((n) => !n)}
            aria-label={showLineNumbers ? 'Hide line numbers' : 'Show line numbers'}
            aria-pressed={showLineNumbers}
            title={showLineNumbers ? 'Line numbers: on' : 'Line numbers: off'}
            className={`hidden h-8 items-center justify-center rounded-lg px-2 font-mono text-[11px] transition-colors hover:bg-white/10 sm:flex ${
              showLineNumbers ? 'text-sky-300' : 'text-slate-400 hover:text-slate-100'
            }`}
          >
            #
          </button>

          <button
            type="button"
            onClick={() => void handleCopy()}
            disabled={!displayText}
            aria-label={copied ? 'Output copied' : 'Copy output'}
            title={copied ? 'Copied' : 'Copy output'}
            className="flex h-8 w-8 items-center justify-center rounded-lg text-slate-400 transition-colors hover:bg-white/10 hover:text-slate-100 disabled:opacity-35"
          >
            {copied ? <Check className="h-3.5 w-3.5 text-emerald-400" aria-hidden="true" /> : <Copy className="h-3.5 w-3.5" aria-hidden="true" />}
          </button>

          <button
            type="button"
            onClick={() => setExpanded((e) => !e)}
            aria-label={expanded ? 'Exit fullscreen output' : 'Expand output'}
            title={expanded ? 'Exit fullscreen' : 'Expand output'}
            className="flex h-8 w-8 items-center justify-center rounded-lg text-slate-400 transition-colors hover:bg-white/10 hover:text-slate-100"
          >
            {expanded ? <Minimize2 className="h-3.5 w-3.5" aria-hidden="true" /> : <Maximize2 className="h-3.5 w-3.5" aria-hidden="true" />}
          </button>
        </div>
      </div>

      {/* Inline Output Search Bar */}
      {searchOpen && (
        <div className="flex items-center gap-2 border-b border-white/10 bg-[#0D111A] px-3 py-2">
          <Search className="h-3.5 w-3.5 shrink-0 text-slate-400" aria-hidden="true" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Filter or highlight text in output..."
            aria-label="Filter output text"
            className="min-w-0 flex-1 bg-transparent font-mono text-xs text-slate-100 placeholder:text-slate-500 focus:outline-none"
          />
          {searchQuery && (
            <span className="shrink-0 font-mono text-[11px] tabular-nums text-slate-400">
              {matchCount} match{matchCount === 1 ? '' : 'es'}
            </span>
          )}
          <button
            type="button"
            onClick={() => {
              setSearchQuery('');
              setSearchOpen(false);
            }}
            aria-label="Close output search"
            className="flex h-6 w-6 items-center justify-center rounded text-slate-400 hover:bg-white/10 hover:text-slate-100"
          >
            <X className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </div>
      )}

      {/* Semantic State Notice for Blocked / Approval Pending */}
      {!running && isBlocked && (
        <div className="flex items-start gap-2.5 border-b border-rose-500/25 bg-rose-500/10 px-3 py-2.5 text-xs text-rose-200">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-rose-300" aria-hidden="true" />
          <div className="min-w-0">
            <p className="font-medium">Execution blocked by backend policy</p>
            <p className="mt-0.5 text-rose-200/80">
              {errorStatus ? `HTTP ${errorStatus} · ` : ''}Permission, role, or sandbox boundary denied this request.
            </p>
          </div>
        </div>
      )}

      {!running && !error && isPendingApproval && (
        <div className="flex items-start gap-2.5 border-b border-amber-500/25 bg-amber-500/10 px-3 py-2.5 text-xs text-amber-100">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-300" aria-hidden="true" />
          <div className="min-w-0">
            <p className="font-medium">Approval required before execution</p>
            <p className="mt-0.5 text-amber-100/80">
              Backend held this request in the approval gate. Review it in Agent Approvals before retrying.
            </p>
          </div>
        </div>
      )}

      {/* Main Console Viewport */}
      <div
        className={`zyrq-log-scroll font-mono text-[12px] leading-5 ${
          expanded ? 'min-h-0 flex-1 overflow-y-auto' : 'max-h-[680px] min-h-[200px] resize-y overflow-y-auto'
        } p-3`}
      >
        {running ? (
          <div className="flex flex-col items-start gap-2.5 py-2" aria-live="polite">
            <p className="text-sky-300">
              Executing registered capability{runningLabel ? `: ${runningLabel}` : ''}…
            </p>
            <p className="text-[11px] tabular-nums text-slate-400">
              รอผลตอบกลับจริงจาก Backend ({(elapsedMs / 1000).toFixed(1)}s)
            </p>
            {onCancel && (
              <button
                type="button"
                onClick={onCancel}
                className="min-h-[34px] rounded-lg border border-rose-400/35 bg-rose-500/10 px-3 text-xs font-medium text-rose-200 transition-colors hover:bg-rose-500/20"
              >
                หยุดรอผลลัพธ์ (Cancel)
              </button>
            )}
          </div>
        ) : error ? (
          <div role="alert" className="space-y-3">
            <pre
              className={`font-mono text-[12px] leading-5 text-rose-300 ${
                wrapLines ? 'whitespace-pre-wrap break-words' : 'whitespace-pre'
              }`}
            >
              {error}
            </pre>
            {onRetry && (
              <button
                type="button"
                onClick={onRetry}
                className="min-h-[36px] rounded-lg border border-rose-400/35 bg-rose-500/10 px-3 text-xs font-medium text-rose-200 transition-colors hover:bg-rose-500/20"
              >
                Retry request
              </button>
            )}
          </div>
        ) : hasResult ? (
          viewMode === 'structured' && readableBlocks.length > 0 ? (
            <div className="space-y-4">
              {readableBlocks.map((block) => {
                const isStderr = block.label === 'stderr' || block.label === 'Error';
                const isStdout = block.label === 'stdout';
                return (
                  <div key={block.label} className="space-y-1.5">
                    <div
                      className={`flex items-center justify-between text-[11px] font-medium ${
                        isStderr ? 'text-rose-300' : isStdout ? 'text-emerald-300' : 'text-slate-400'
                      }`}
                    >
                      <span>{block.label}</span>
                      {isStderr && <span className="font-mono text-[10px] opacity-80">STDERR</span>}
                      {isStdout && <span className="font-mono text-[10px] opacity-80">STDOUT</span>}
                    </div>
                    <pre
                      className={`rounded-lg border p-3 font-mono text-[12px] leading-5 ${
                        isStderr
                          ? 'border-rose-500/30 bg-rose-950/20'
                          : isStdout
                            ? 'border-emerald-500/20 bg-black/35'
                            : 'border-white/10 bg-black/30'
                      } ${
                        wrapLines ? 'whitespace-pre-wrap break-words' : 'overflow-x-auto whitespace-pre'
                      }`}
                    >
                      {block.value.split('\n').map((line, i) => (
                        <div key={i}>
                          {block.kind === 'json'
                            ? renderJsonLine(line, searchQuery.trim())
                            : renderPlainLine(line, searchQuery.trim())}
                        </div>
                      ))}
                    </pre>
                  </div>
                );
              })}
            </div>
          ) : viewMode === 'raw' ? (
            <pre
              className={`font-mono text-[12px] leading-5 text-slate-200 ${
                wrapLines ? 'whitespace-pre-wrap break-words' : 'whitespace-pre'
              }`}
            >
              {rawJson}
            </pre>
          ) : (
            <div className={wrapLines ? 'break-words' : 'overflow-x-auto'}>
              {lines.map((line, i) => (
                <div
                  key={i}
                  className={`flex gap-3 ${wrapLines ? 'whitespace-pre-wrap' : 'whitespace-pre'}`}
                >
                  {showLineNumbers && (
                    <span
                      aria-hidden="true"
                      className="w-8 shrink-0 select-none text-right tabular-nums text-slate-600"
                    >
                      {i + 1}
                    </span>
                  )}
                  <span className="min-w-0 flex-1">
                    {renderJsonLine(line, searchQuery.trim())}
                  </span>
                </div>
              ))}
            </div>
          )
        ) : (
          <div className="flex flex-col gap-1.5 py-2 text-slate-400">
            <p className="text-slate-300">
              No command has been executed yet.
            </p>
            <p className="text-[11px] leading-5 text-slate-500">
              Select a registered capability above and run it through Tool Center. Output reflects real backend responses only.
            </p>
          </div>
        )}
      </div>

      {/* Collapsible Technical Execution Details (Hidden by Default) */}
      {(activeEntry || error) && (
        <div className="border-t border-white/10 bg-[#0D111A]">
          <button
            type="button"
            onClick={() => setShowDetails((open) => !open)}
            aria-expanded={showDetails}
            className="flex min-h-[40px] w-full items-center justify-between px-3 text-[11px] font-medium text-slate-400 transition-colors hover:bg-white/5 hover:text-slate-200"
          >
            <span className="flex items-center gap-1.5">
              {showDetails ? (
                <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
              ) : (
                <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
              )}
              <span>Technical details</span>
            </span>
            <span className="font-mono tabular-nums text-slate-500">
              {activeEntry
                ? `${activeEntry.capability} · ${activeEntry.durationMs} ms`
                : `HTTP ${errorStatus ?? 'N/A'}`}
            </span>
          </button>

          {showDetails && (
            <div className="space-y-2 border-t border-white/10 px-3 py-2.5 font-mono text-[11px] text-slate-300">
              <div className="grid gap-1.5 sm:grid-cols-2">
                <div>
                  <span className="text-slate-500">Endpoint: </span>
                  <span>{endpointLabel}</span>
                </div>
                {activeEntry && (
                  <>
                    <div>
                      <span className="text-slate-500">Capability: </span>
                      <span>{activeEntry.capability}</span>
                    </div>
                    <div>
                      <span className="text-slate-500">Client duration: </span>
                      <span className="tabular-nums">{activeEntry.durationMs} ms</span>
                    </div>
                    {typeof activeEntry.backendLatencyMs === 'number' && (
                      <div>
                        <span className="text-slate-500">Backend latency: </span>
                        <span className="tabular-nums">{activeEntry.backendLatencyMs.toFixed(1)} ms</span>
                      </div>
                    )}
                    <div>
                      <span className="text-slate-500">Timestamp: </span>
                      <span className="tabular-nums">{activeEntry.at}</span>
                    </div>
                    <div>
                      <span className="text-slate-500">Risk tier: </span>
                      <span>{activeEntry.risk}</span>
                    </div>
                  </>
                )}
              </div>

              {activeEntry && (
                <div className="pt-1">
                  <div className="mb-1 text-slate-500">Request payload</div>
                  <pre className="zyrq-log-scroll overflow-x-auto rounded-lg border border-white/10 bg-black/30 p-2 text-[11px] text-slate-300">
                    {JSON.stringify(
                      {
                        capabilityId: activeEntry.capability,
                        input: activeEntry.requestInput,
                      },
                      null,
                      2
                    )}
                  </pre>
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
