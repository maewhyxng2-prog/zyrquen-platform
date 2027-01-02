import { useCallback, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react';
import {
  History,
  RefreshCw,
  Square,
  TerminalSquare,
  Trash2,
} from 'lucide-react';
import { authSessionStore } from '../../services/authController';
import {
  LiveTerminalApiError,
  closeLiveTerminalApi,
  createLiveTerminalSessionApi,
  describeTerminalReasonThai,
  execLiveTerminalStream,
  fetchLiveTerminalHistoryApi,
  fetchLiveTerminalStatus,
  resizeLiveTerminalApi,
  signalLiveTerminalApi,
  type LiveTerminalHistoryRecord,
  type LiveTerminalStatusResponse,
} from '../../services/liveTerminalApi';

interface OutputLine {
  id: string;
  kind: 'command' | 'stdout' | 'stderr' | 'notice' | 'exit';
  text: string;
  cwd?: string;
  exitCode?: number | null;
  durationMs?: number;
  cancelled?: boolean;
  timedOut?: boolean;
  auditSaved?: boolean;
}

interface LiveTerminalTabProps {
  onNavigateSettings?: () => void;
}

function makeId(): string {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

export function LiveTerminalTab({ onNavigateSettings }: LiveTerminalTabProps) {
  const [status, setStatus] = useState<LiveTerminalStatusResponse | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [cwd, setCwd] = useState<string>('');
  const [connecting, setConnecting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [lines, setLines] = useState<OutputLine[]>([]);
  const [command, setCommand] = useState('');
  const [running, setRunning] = useState(false);
  const [timeoutSec, setTimeoutSec] = useState(30);
  const [dims, setDims] = useState({ cols: 100, rows: 28 });

  const [cmdHistory, setCmdHistory] = useState<string[]>([]);
  const [historyCursor, setHistoryCursor] = useState<number>(-1);
  const [serverHistory, setServerHistory] = useState<LiveTerminalHistoryRecord[]>([]);
  const [showHistory, setShowHistory] = useState(false);

  const viewportRef = useRef<HTMLDivElement | null>(null);
  const outputEndRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const resizeTimerRef = useRef<number | null>(null);
  const sessionIdRef = useRef<string | null>(null);
  sessionIdRef.current = sessionId;

  const connected = Boolean(sessionId && status?.executionAllowed);

  const scrollToBottom = useCallback(() => {
    window.requestAnimationFrame(() => {
      outputEndRef.current?.scrollIntoView({ block: 'end' });
    });
  }, []);

  const appendChunk = useCallback(
    (kind: 'stdout' | 'stderr' | 'notice', chunk: string) => {
      if (!chunk) return;
      setLines((prev) => {
        const last = prev[prev.length - 1];
        if (last && last.kind === kind) {
          const next = prev.slice();
          next[next.length - 1] = { ...last, text: last.text + chunk };
          return next;
        }
        return [...prev, { id: makeId(), kind, text: chunk }];
      });
      scrollToBottom();
    },
    [scrollToBottom],
  );

  const connect = useCallback(async () => {
    setConnecting(true);
    setErrorMsg(null);
    const token = authSessionStore.getAccessToken();
    try {
      const st = await fetchLiveTerminalStatus(token);
      setStatus(st);
      if (st.workspaceRoot) setCwd(st.workspaceRoot);

      if (!token || !st.executionAllowed) {
        setSessionId(null);
        setErrorMsg(describeTerminalReasonThai(st.reason));
        return;
      }

      if (sessionIdRef.current) {
        void closeLiveTerminalApi(token, sessionIdRef.current);
      }

      const session = await createLiveTerminalSessionApi(token);
      setSessionId(session.sessionId);
      setCwd(session.cwd);
      setDims({ cols: session.cols, rows: session.rows });
      setLines((prev) => [
        ...prev,
        {
          id: makeId(),
          kind: 'notice',
          text: `เชื่อมต่อแล้ว · backend: ${session.ptySupported ? 'PTY จริง (/dev/ptmx)' : 'child_process spawn'} · cwd: ${session.cwd}`,
        },
      ]);

      const hist = await fetchLiveTerminalHistoryApi(token, session.sessionId).catch(() => null);
      if (hist) setServerHistory(hist.history);
      scrollToBottom();
    } catch (err) {
      setSessionId(null);
      if (err instanceof LiveTerminalApiError) {
        setErrorMsg(describeTerminalReasonThai(err.code));
      } else {
        setErrorMsg(err instanceof Error ? err.message : 'เชื่อมต่อ Terminal ไม่สำเร็จ');
      }
    } finally {
      setConnecting(false);
    }
  }, [scrollToBottom]);

  useEffect(() => {
    void connect();
    return () => {
      const token = authSessionStore.getAccessToken();
      if (token && sessionIdRef.current) {
        void closeLiveTerminalApi(token, sessionIdRef.current);
      }
      if (resizeTimerRef.current !== null) window.clearTimeout(resizeTimerRef.current);
    };
  }, [connect]);

  // Real PTY resize synchronization from container dimensions
  useEffect(() => {
    const el = viewportRef.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver((entries) => {
      const rect = entries[0]?.contentRect;
      if (!rect) return;
      const nextCols = Math.max(20, Math.min(500, Math.floor((rect.width - 28) / 7.8)));
      const nextRows = Math.max(8, Math.min(200, Math.floor((rect.height - 24) / 20)));
      setDims((prev) => {
        if (prev.cols === nextCols && prev.rows === nextRows) return prev;
        if (resizeTimerRef.current !== null) window.clearTimeout(resizeTimerRef.current);
        resizeTimerRef.current = window.setTimeout(() => {
          const token = authSessionStore.getAccessToken();
          if (token && sessionIdRef.current) {
            void resizeLiveTerminalApi(token, sessionIdRef.current, nextCols, nextRows).catch(() => {});
          }
        }, 200);
        return { cols: nextCols, rows: nextRows };
      });
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  const sendCtrlC = useCallback(async () => {
    const token = authSessionStore.getAccessToken();
    if (!token || !sessionId || !running) return;
    try {
      await signalLiveTerminalApi(token, sessionId, 'SIGINT');
      appendChunk('notice', '\n^C (ส่ง SIGINT ไปยัง process group แล้ว)\n');
    } catch (err) {
      appendChunk(
        'stderr',
        `\nส่ง Ctrl+C ไม่สำเร็จ: ${err instanceof Error ? err.message : 'ERROR'}\n`,
      );
    }
  }, [appendChunk, running, sessionId]);

  const runCommand = async (raw: string) => {
    const trimmed = raw.trim();
    if (!trimmed || running) return;

    if (trimmed === 'clear' || trimmed === 'cls') {
      setLines([]);
      setCommand('');
      setHistoryCursor(-1);
      return;
    }

    const token = authSessionStore.getAccessToken();
    if (!token || !sessionId) {
      setErrorMsg(describeTerminalReasonThai('ADMIN_AUTH_REQUIRED'));
      return;
    }

    setCmdHistory((prev) => (prev[prev.length - 1] === trimmed ? prev : [...prev.slice(-99), trimmed]));
    setHistoryCursor(-1);
    setCommand('');
    setRunning(true);
    setErrorMsg(null);
    setLines((prev) => [
      ...prev,
      { id: makeId(), kind: 'command', text: trimmed, cwd },
    ]);
    scrollToBottom();

    try {
      const exitPayload = await execLiveTerminalStream(
        token,
        sessionId,
        {
          command: trimmed,
          cols: dims.cols,
          rows: dims.rows,
          timeoutMs: timeoutSec * 1000,
        },
        {
          onStdout: (chunk) => appendChunk('stdout', chunk),
          onStderr: (chunk) => appendChunk('stderr', chunk),
          onNotice: (chunk) => appendChunk('notice', chunk),
          onExit: (payload) => {
            if (payload.cwd) setCwd(payload.cwd);
            setLines((prev) => [
              ...prev,
              {
                id: makeId(),
                kind: 'exit',
                text: payload.cancelled
                  ? `หยุดด้วย Ctrl+C (exit ${payload.exitCode ?? 130})`
                  : payload.timedOut
                    ? `หมดเวลา (exit ${payload.exitCode ?? 124})`
                    : `exit ${payload.exitCode ?? '?'}`,
                exitCode: payload.exitCode,
                durationMs: payload.durationMs,
                cancelled: payload.cancelled,
                timedOut: payload.timedOut,
                auditSaved: payload.auditSaved,
              },
            ]);
            scrollToBottom();
          },
        },
      );

      if (exitPayload) {
        const hist = await fetchLiveTerminalHistoryApi(token, sessionId).catch(() => null);
        if (hist) setServerHistory(hist.history);
      }
    } catch (err) {
      if (err instanceof LiveTerminalApiError) {
        if (err.status === 401 || err.status === 403 || err.status === 404) {
          setSessionId(null);
        }
        const thai = describeTerminalReasonThai(err.code);
        setErrorMsg(thai);
        appendChunk('stderr', `\n${thai}\n`);
      } else {
        const msg = err instanceof Error ? err.message : 'EXEC_FAILED';
        setErrorMsg(msg);
        appendChunk('stderr', `\n${msg}\n`);
      }
    } finally {
      setRunning(false);
      window.setTimeout(() => inputRef.current?.focus(), 20);
    }
  };

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    void runCommand(command);
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.ctrlKey && event.key.toLowerCase() === 'c' && running) {
      event.preventDefault();
      void sendCtrlC();
      return;
    }
    if (event.key === 'ArrowUp') {
      if (cmdHistory.length === 0) return;
      event.preventDefault();
      const nextIdx = historyCursor === -1 ? cmdHistory.length - 1 : Math.max(0, historyCursor - 1);
      setHistoryCursor(nextIdx);
      setCommand(cmdHistory[nextIdx] ?? '');
    } else if (event.key === 'ArrowDown') {
      if (historyCursor === -1) return;
      event.preventDefault();
      if (historyCursor >= cmdHistory.length - 1) {
        setHistoryCursor(-1);
        setCommand('');
      } else {
        const nextIdx = historyCursor + 1;
        setHistoryCursor(nextIdx);
        setCommand(cmdHistory[nextIdx] ?? '');
      }
    }
  };

  return (
    <div className="flex-1 min-h-0 flex flex-col bg-[#070b14] text-[#eef2ff]">
      {/* Toolbar */}
      <div className="px-4 sm:px-6 py-2.5 bg-[#0c1220] border-b border-[rgba(148,163,184,0.14)] flex flex-wrap items-center justify-between gap-2.5 shrink-0">
        <div className="flex flex-wrap items-center gap-3 min-w-0">
          <div className="inline-flex items-center gap-2 text-xs font-medium">
            <TerminalSquare className="w-4 h-4 text-[#a5b4fc]" aria-hidden="true" />
            <span className={connected ? 'text-emerald-400' : 'text-amber-300'}>
              {connecting ? 'กำลังเชื่อมต่อ...' : connected ? 'connected' : 'disconnected'}
            </span>
          </div>
          <span className="text-xs text-[#6f7f94]" aria-hidden="true">·</span>
          <span className="text-xs text-[#9aa7b8] font-mono tabular-nums">
            {status?.ptySupported
              ? 'PTY (/dev/ptmx)'
              : status?.backend === 'spawn'
                ? 'spawn (ไม่มี PTY)'
                : 'ไม่พร้อม'}
          </span>
          <span className="text-xs text-[#6f7f94]" aria-hidden="true">·</span>
          <span
            className="text-xs text-[#8796a9] font-mono tabular-nums"
            title="ขนาด Terminal จริง (cols × rows)"
          >
            {dims.cols}×{dims.rows}
          </span>
          {cwd && (
            <>
              <span className="hidden sm:inline text-xs text-[#6f7f94]" aria-hidden="true">·</span>
              <span
                className="hidden sm:inline text-xs text-[#cbd5e1] font-mono truncate max-w-[320px]"
                title={cwd}
              >
                {cwd}
              </span>
            </>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2 shrink-0">
          <label className="inline-flex items-center gap-1.5 text-xs text-[#8796a9]">
            <span>Timeout</span>
            <select
              value={timeoutSec}
              onChange={(e) => setTimeoutSec(Number(e.target.value))}
              aria-label="กำหนดเวลาสูงสุดต่อคำสั่ง"
              className="h-8 px-2 rounded-md bg-[#080d16] border border-[rgba(148,163,184,0.18)] text-xs text-[#edf2f7] tabular-nums"
            >
              <option value={15}>15s</option>
              <option value={30}>30s</option>
              <option value={60}>60s</option>
              <option value={120}>120s</option>
            </select>
          </label>

          <button
            type="button"
            onClick={() => void sendCtrlC()}
            disabled={!running}
            className="inline-flex items-center gap-1.5 h-8 px-2.5 rounded-md border border-rose-500/35 bg-rose-500/12 hover:bg-rose-500/20 disabled:opacity-40 text-xs font-medium text-rose-200 transition-colors cursor-pointer"
          >
            <Square className="w-3 h-3 fill-current" aria-hidden="true" />
            <span>Ctrl+C</span>
          </button>

          <button
            type="button"
            onClick={() => setShowHistory((prev) => !prev)}
            className={`inline-flex items-center gap-1.5 h-8 px-2.5 rounded-md border text-xs font-medium transition-colors cursor-pointer ${
              showHistory
                ? 'border-[#7c5cff]/50 bg-[#7c5cff]/20 text-white'
                : 'border-[rgba(148,163,184,0.18)] bg-[#080d16] text-[#cbd5e1] hover:text-white'
            }`}
          >
            <History className="w-3.5 h-3.5" aria-hidden="true" />
            <span>ประวัติ ({serverHistory.length})</span>
          </button>

          <button
            type="button"
            onClick={() => setLines([])}
            className="inline-flex items-center gap-1.5 h-8 px-2.5 rounded-md border border-[rgba(148,163,184,0.18)] bg-[#080d16] hover:text-white text-xs font-medium text-[#cbd5e1] transition-colors cursor-pointer"
          >
            <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Clear</span>
          </button>

          <button
            type="button"
            onClick={() => void connect()}
            disabled={connecting || running}
            className="inline-flex items-center gap-1.5 h-8 px-3 rounded-md border border-[#7c5cff]/45 bg-[#7c5cff]/18 hover:bg-[#7c5cff]/28 disabled:opacity-50 text-xs font-semibold text-white transition-colors cursor-pointer"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${connecting ? 'animate-spin' : ''}`} aria-hidden="true" />
            <span>Reconnect</span>
          </button>
        </div>
      </div>

      {/* Disconnected / Auth Error Banner */}
      {(!connected || errorMsg) && (
        <div className="px-4 sm:px-6 py-3 bg-[#1a1320] border-b border-amber-500/25 flex flex-wrap items-center justify-between gap-3 shrink-0">
          <p className="text-xs text-amber-200 leading-relaxed">
            {errorMsg || describeTerminalReasonThai(status?.reason ?? null)}
          </p>
          {onNavigateSettings &&
            (status?.reason === 'ADMIN_AUTH_REQUIRED' ||
              status?.reason === 'INVALID_OR_EXPIRED_TOKEN' ||
              status?.reason === 'ADMIN_ROLE_REQUIRED' ||
              !authSessionStore.getAccessToken()) && (
              <button
                type="button"
                onClick={onNavigateSettings}
                className="px-3 py-1.5 rounded-md bg-[#7c5cff] hover:bg-[#9075ff] text-white text-xs font-semibold cursor-pointer whitespace-nowrap"
              >
                ไปหน้าตั้งค่าเพื่อเข้าสู่ระบบ
              </button>
            )}
        </div>
      )}

      {/* Main Output + Optional History Pane */}
      <div className="flex-1 min-h-0 flex">
        <div
          ref={viewportRef}
          onClick={() => inputRef.current?.focus()}
          className="flex-1 min-w-0 min-h-0 overflow-y-auto px-4 sm:px-6 py-4 space-y-2 text-[13px] leading-relaxed"
          style={{ fontFamily: 'var(--font-mono)' }}
        >
          {lines.length === 0 && (
            <p className="text-xs text-[#707c9e]">
              {connected
                ? `พร้อมรับคำสั่งจริงใน ${cwd || status?.workspaceRoot || ''} — รองรับ stdout/stderr streaming, Ctrl+C, ↑↓ ประวัติคำสั่ง และบันทึก audit log ลง Cloud SQL`
                : 'ยังไม่ได้เชื่อมต่อ session — กด Reconnect หลังเข้าสู่ระบบด้วยบัญชี admin'}
            </p>
          )}

          {lines.map((line) => {
            if (line.kind === 'command') {
              return (
                <div key={line.id} className="pt-1 flex items-baseline gap-2 flex-wrap">
                  <span className="text-[#818cf8] text-xs">{line.cwd || cwd} $</span>
                  <span className="text-white font-medium break-all">{line.text}</span>
                </div>
              );
            }
            if (line.kind === 'stdout') {
              return (
                <pre
                  key={line.id}
                  className="m-0 whitespace-pre-wrap break-words text-[#e2e8f0]"
                >
                  {line.text}
                </pre>
              );
            }
            if (line.kind === 'stderr') {
              return (
                <pre
                  key={line.id}
                  className="m-0 whitespace-pre-wrap break-words text-[#fca5a5]"
                >
                  {line.text}
                </pre>
              );
            }
            if (line.kind === 'notice') {
              return (
                <pre
                  key={line.id}
                  className="m-0 whitespace-pre-wrap break-words text-xs text-amber-300"
                >
                  {line.text}
                </pre>
              );
            }
            return (
              <div
                key={line.id}
                className="text-[11px] text-[#707c9e] pb-1 border-b border-[rgba(148,163,184,0.08)] tabular-nums flex flex-wrap items-center gap-2"
              >
                <span
                  className={
                    line.cancelled || line.timedOut
                      ? 'text-amber-300'
                      : line.exitCode === 0
                        ? 'text-emerald-400'
                        : 'text-rose-400'
                  }
                >
                  {line.text}
                </span>
                {typeof line.durationMs === 'number' && (
                  <span>· {line.durationMs} ms</span>
                )}
                {line.auditSaved === false && (
                  <span className="text-amber-300">· audit log บันทึกไม่สำเร็จ</span>
                )}
              </div>
            );
          })}
          <div ref={outputEndRef} />
        </div>

        {showHistory && (
          <aside className="w-72 shrink-0 border-l border-[rgba(148,163,184,0.14)] bg-[#0b101d] overflow-y-auto p-3 space-y-2 hidden md:block">
            <p className="text-xs font-semibold text-[#eef2ff] px-1">ประวัติคำสั่ง (Session)</p>
            {serverHistory.length === 0 ? (
              <p className="text-xs text-[#707c9e] px-1">ยังไม่มีคำสั่งที่รันใน session นี้</p>
            ) : (
              <div className="divide-y divide-[rgba(148,163,184,0.08)]">
                {[...serverHistory].reverse().map((item) => (
                  <button
                    key={item.executionId}
                    type="button"
                    onClick={() => {
                      setCommand(item.command);
                      inputRef.current?.focus();
                    }}
                    className="w-full text-left py-2 px-1.5 hover:bg-white/[0.04] rounded-md transition-colors cursor-pointer"
                  >
                    <p
                      className="text-xs text-[#e2e8f0] truncate"
                      style={{ fontFamily: 'var(--font-mono)' }}
                    >
                      {item.command}
                    </p>
                    <p className="text-[11px] text-[#707c9e] tabular-nums mt-0.5">
                      <span
                        className={
                          item.exitCode === 0 ? 'text-emerald-400' : 'text-rose-400'
                        }
                      >
                        exit {item.exitCode ?? '?'}
                      </span>
                      {' · '}
                      {item.durationMs} ms
                    </p>
                  </button>
                ))}
              </div>
            )}
          </aside>
        )}
      </div>

      {/* Prompt Input Bar */}
      <form
        onSubmit={handleSubmit}
        className="px-4 sm:px-6 py-3 bg-[#0a0f1c] border-t border-[rgba(148,163,184,0.14)] flex items-center gap-2.5 shrink-0"
        style={{ fontFamily: 'var(--font-mono)' }}
      >
        <span className="text-xs text-[#818cf8] truncate max-w-[180px] sm:max-w-[260px] shrink-0">
          {cwd ? `${cwd.split('/').pop() || '/'}` : '~'} $
        </span>
        <input
          ref={inputRef}
          type="text"
          value={command}
          onChange={(e) => setCommand(e.target.value)}
          onKeyDown={handleKeyDown}
          disabled={!connected}
          placeholder={
            connected
              ? running
                ? 'กำลังทำงาน... กด Ctrl+C เพื่อหยุด'
                : 'พิมพ์คำสั่ง เช่น pwd, ls, cd src, git status'
              : 'ต้องเชื่อมต่อสิทธิ์ admin ก่อนรันคำสั่ง'
          }
          aria-label="ป้อนคำสั่งใน Workspace Terminal"
          autoComplete="off"
          spellCheck={false}
          className="flex-1 min-w-0 bg-transparent text-[13px] text-white placeholder:text-[#5d6a8c] focus:outline-none disabled:cursor-not-allowed"
        />
        <button
          type="submit"
          disabled={!connected || running || !command.trim()}
          className="px-3.5 py-1.5 rounded-md bg-[#7c5cff] hover:bg-[#9075ff] disabled:opacity-40 text-xs font-sans font-semibold text-white transition-colors cursor-pointer whitespace-nowrap"
        >
          {running ? 'กำลังรัน...' : 'รันคำสั่ง'}
        </button>
      </form>
    </div>
  );
}
