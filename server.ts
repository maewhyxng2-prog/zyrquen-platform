import crypto from 'crypto';
import { execFile, spawn, type ChildProcessWithoutNullStreams } from 'child_process';
import dotenv from 'dotenv';
import express from 'express';
import rateLimit from 'express-rate-limit';
import type { NextFunction, Request, Response } from 'express';
import fs from 'fs';
import path from 'path';
import readline from 'readline';
import { fileURLToPath } from 'url';
import { getAdminGitSyncStatus } from './src/server/server_git_status.ts';

dotenv.config();

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
function resolveServerPort(): number {
  const portFlagIdx = process.argv.indexOf('--port');
  if (portFlagIdx !== -1 && process.argv[portFlagIdx + 1]) {
    const cliPort = Number(process.argv[portFlagIdx + 1]);
    if (Number.isFinite(cliPort) && cliPort > 0) return cliPort;
  }
  return Number(process.env.PORT) || 3000;
}
const PORT = resolveServerPort();
const SESSION_SECRET =
  process.env.ZYRQUEN_SESSION_SECRET || crypto.randomBytes(32).toString('hex');
const TOKEN_TTL_MS = 24 * 60 * 60 * 1000;
const revokedTokenIds = new Set<string>();

const codeTrainingApprovalRateLimit = rateLimit({
  windowMs: Number(process.env.ZYRQUEN_CODE_TRAINING_APPROVAL_WINDOW_MS) || 15 * 60 * 1000,
  limit: Number(process.env.ZYRQUEN_CODE_TRAINING_APPROVAL_RATE_LIMIT) || 30,
  standardHeaders: 'draft-7',
  legacyHeaders: false,
  handler: (_req, res) => {
    res.status(429).json({ ok: false, error: 'Too many code-training requests. Try again later.' });
  },
});

const codeTrainingExecutionRateLimit = rateLimit({
  windowMs: Number(process.env.ZYRQUEN_CODE_TRAINING_EXECUTE_WINDOW_MS) || 15 * 60 * 1000,
  limit: Number(process.env.ZYRQUEN_CODE_TRAINING_EXECUTE_RATE_LIMIT) || 3,
  standardHeaders: 'draft-7',
  legacyHeaders: false,
  keyGenerator: (req) => {
    const authedReq = req as AuthedRequest;
    return authedReq.user?.id || req.ip || 'anonymous';
  },
  handler: (_req, res) => {
    res.status(429).json({
      ok: false,
      error: 'Too many code-training execution requests. Please try again later.',
      code: 'CODE_TRAINING_RATE_LIMITED',
    });
  },
});

const toolCenterCommandRateLimit = rateLimit({
  windowMs: Number(process.env.ZYRQUEN_TOOL_CENTER_COMMAND_WINDOW_MS) || 15 * 60 * 1000,
  limit: Number(process.env.ZYRQUEN_TOOL_CENTER_COMMAND_RATE_LIMIT) || 30,
  standardHeaders: 'draft-7',
  legacyHeaders: false,
  handler: (_req, res) => {
    res.status(429).json({
      ok: false,
      error: 'Too many tool-center command requests. Please try again later.',
      code: 'TOOL_CENTER_COMMAND_RATE_LIMITED',
    });
  },
});

export class PythonBackendUnavailableError extends Error {
  readonly statusCode = 503;
  readonly code = 'PYTHON_BACKEND_UNAVAILABLE';

  constructor(
    message = 'Python Native Core worker is unavailable (fail-closed: 503 Service Unavailable).'
  ) {
    super(message);
    this.name = 'PythonBackendUnavailableError';
  }
}

function sendExpBBlocked(res: Response, err: unknown): void {
  const raw = err instanceof Error ? err.message : String(err || 'Exp B approval service unavailable');
  const message = raw.startsWith('BLOCKED:') ? raw : `BLOCKED: ${raw}`;
  res.status(503).json({ ok: false, status: 'BLOCKED', error: message });
}

function sendRouteError(
  res: Response,
  err: unknown,
  fallbackStatus: number,
  fallbackMessage: string
): void {
  if (err instanceof PythonBackendUnavailableError) {
    res.status(503).json({
      ok: false,
      error: err.message,
      code: err.code,
      nativeCore: 'offline',
    });
    return;
  }
  res.status(fallbackStatus).json({
    ok: false,
    error: err instanceof Error ? err.message : fallbackMessage,
  });
}

export interface AuthUser {
  id: string;
  email: string;
  display_name: string;
  role: 'admin' | 'user';
  created_at: string;
  email_verified?: boolean;
  email_verified_at?: string | null;
  avatar_url?: string | null;
  has_password?: boolean;
}

interface AuthedRequest extends Request {
  user?: AuthUser;
  tokenJti?: string;
  tokenExp?: number;
}

interface PendingWorkerCall {
  resolve: (value: unknown) => void;
  reject: (reason?: unknown) => void;
  timer: NodeJS.Timeout;
}

class PythonWorkerClient {
  private child: ChildProcessWithoutNullStreams | null = null;
  private readyPromise: Promise<void> | null = null;
  private pending = new Map<string, PendingWorkerCall>();
  private rl: readline.Interface | null = null;
  private stderrTail = '';
  readonly dataDir: string;
  readonly pythonBin: string;

  constructor(dataDir: string, pythonBin: string) {
    this.dataDir = dataDir;
    this.pythonBin = pythonBin;
  }

  private ensureStarted(): Promise<void> {
    if (this.readyPromise && this.child && !this.child.killed && this.child.exitCode === null) {
      return this.readyPromise;
    }

    this.readyPromise = new Promise<void>((resolve, reject) => {
      const workerPath = path.resolve(__dirname, 'python_core', 'worker.py');
      const child = spawn(this.pythonBin, [workerPath], {
        cwd: __dirname,
        stdio: ['pipe', 'pipe', 'pipe'],
        env: {
          ...process.env,
          PYTHONPATH: path.resolve(__dirname, 'python_core'),
        },
      });
      this.child = child;
      this.stderrTail = '';

      let settledReady = false;
      const rl = readline.createInterface({ input: child.stdout, crlfDelay: Infinity });
      this.rl = rl;

      child.stderr.on('data', (chunk: Buffer) => {
        this.stderrTail = (this.stderrTail + chunk.toString('utf-8')).slice(-2000);
      });

      rl.on('line', (line: string) => {
        if (!line.trim()) return;
        let msg: { id?: string; ready?: boolean; ok?: boolean; result?: unknown; error?: string };
        try {
          msg = JSON.parse(line);
        } catch {
          return;
        }
        if (msg.ready && !settledReady) {
          settledReady = true;
          if (this.pending.size === 0) {
            child.unref();
          }
          resolve();
          return;
        }
        if (!msg.id) return;
        const entry = this.pending.get(msg.id);
        if (!entry) return;
        this.pending.delete(msg.id);
        clearTimeout(entry.timer);
        if (this.pending.size === 0) {
          child.unref();
        }
        if (msg.ok) {
          entry.resolve(msg.result);
        } else {
          entry.reject(new Error(msg.error || 'Python worker call failed'));
        }
      });

      const failAll = (err: Error) => {
        if (!settledReady) {
          settledReady = true;
          reject(err);
        }
        for (const [id, entry] of this.pending.entries()) {
          clearTimeout(entry.timer);
          entry.reject(err);
          this.pending.delete(id);
        }
        this.rl?.close();
        this.rl = null;
        this.child = null;
        this.readyPromise = null;
      };

      child.on('error', (err) => failAll(err));
      child.on('exit', (code) => {
        failAll(new Error(this.stderrTail.trim() || `Python worker exited with code ${code ?? 'unknown'}`));
      });
    });

    return this.readyPromise;
  }

  async call<T>(
    scriptName: 'zyrquen_core.py' | 'db_bridge.py',
    input: Record<string, unknown>,
    timeoutMs = 60_000
  ): Promise<T> {
    const maxPendingRaw = Number(process.env.ZYRQUEN_WORKER_MAX_PENDING);
    const maxPending =
      Number.isFinite(maxPendingRaw) && maxPendingRaw >= 8 ? Math.floor(maxPendingRaw) : 256;
    if (this.pending.size >= maxPending) {
      throw new PythonBackendUnavailableError(
        `Python worker queue saturated (${this.pending.size}/${maxPending} in flight); try again shortly.`
      );
    }
    await this.ensureStarted();
    const child = this.child;
    if (!child || child.exitCode !== null) {
      throw new Error('Python worker unavailable');
    }
    const id = crypto.randomUUID();
    return new Promise<T>((resolve, reject) => {
      const timer = setTimeout(() => {
        const entry = this.pending.get(id);
        if (entry) {
          this.pending.delete(id);
          if (this.pending.size === 0 && this.child) {
            this.child.unref();
          }
          entry.reject(new Error(`Python worker timeout for ${scriptName}`));
        }
      }, timeoutMs);
      timer.unref();
      this.pending.set(id, {
        resolve: resolve as (v: unknown) => void,
        reject,
        timer,
      });
      child.ref();
      const frame = JSON.stringify({ id, script: scriptName, input }) + '\n';
      child.stdin.write(frame, (err) => {
        if (err) {
          const entry = this.pending.get(id);
          if (entry) {
            clearTimeout(entry.timer);
            this.pending.delete(id);
            if (this.pending.size === 0 && this.child) {
              this.child.unref();
            }
            entry.reject(err);
          }
        }
      });
    });
  }

  dispose(): void {
    for (const [id, entry] of this.pending.entries()) {
      clearTimeout(entry.timer);
      entry.reject(new Error('Python worker disposed'));
      this.pending.delete(id);
    }
    this.rl?.close();
    this.rl = null;
    if (this.child && this.child.exitCode === null) {
      this.child.kill('SIGTERM');
    }
    this.child = null;
    this.readyPromise = null;
  }
}

export interface GpuThermalDeviceInfo {
  index: number;
  name: string;
  temperature_c: number | null;
  utilization_pct: number | null;
  memory_used_mb: number | null;
  memory_total_mb: number | null;
  power_watts: number | null;
  driver_version: string | null;
}

export interface GpuThermalProbeResponse {
  ok: true;
  available: boolean;
  devices: GpuThermalDeviceInfo[];
  reason?: string;
  checked_at: string;
}

function parseOptionalGpuNumber(raw: string | undefined): number | null {
  if (!raw) return null;
  const trimmed = raw.trim();
  if (!trimmed || /^(N\/A|\[N\/A\]|NONE|UNKNOWN)$/i.test(trimmed)) return null;
  const parsed = Number(trimmed);
  return Number.isFinite(parsed) ? parsed : null;
}

export function parseNvidiaSmiThermalCsv(csvOutput: string): GpuThermalDeviceInfo[] {
  const devices: GpuThermalDeviceInfo[] = [];
  for (const line of csvOutput.split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed) continue;
    const parts = trimmed.split(',').map((p) => p.trim());
    if (parts.length < 3) continue;
    const rawIdx = Number(parts[0]);
    devices.push({
      index: Number.isFinite(rawIdx) ? rawIdx : devices.length,
      name: parts[1] || `GPU ${devices.length}`,
      temperature_c: parseOptionalGpuNumber(parts[2]),
      utilization_pct: parseOptionalGpuNumber(parts[3]),
      memory_used_mb: parseOptionalGpuNumber(parts[4]),
      memory_total_mb: parseOptionalGpuNumber(parts[5]),
      power_watts: parseOptionalGpuNumber(parts[6]),
      driver_version: parts[7] || null,
    });
  }
  return devices;
}

export async function probeNvidiaThermalStatus(): Promise<GpuThermalProbeResponse> {
  const checkedAt = new Date().toISOString();
  return new Promise((resolve) => {
    execFile(
      'nvidia-smi',
      [
        '--query-gpu=index,name,temperature.gpu,utilization.gpu,memory.used,memory.total,power.draw,driver_version',
        '--format=csv,noheader,nounits',
      ],
      { timeout: 2500 },
      (error, stdout) => {
        if (error || !stdout || !stdout.trim()) {
          resolve({
            ok: true,
            available: false,
            devices: [],
            reason: 'ไม่พบ GPU NVIDIA หรือคำสั่ง nvidia-smi ในเครื่องเซิร์ฟเวอร์นี้',
            checked_at: checkedAt,
          });
          return;
        }
        const devices = parseNvidiaSmiThermalCsv(stdout);
        resolve({
          ok: true,
          available: devices.length > 0,
          devices,
          ...(devices.length === 0
            ? { reason: 'nvidia-smi ไม่ได้รายงานข้อมูล GPU ที่ใช้งานอยู่' }
            : {}),
          checked_at: checkedAt,
        });
      }
    );
  });
}

let activeWorker: PythonWorkerClient | null = null;
let exitHookRegistered = false;

function getPythonBin(): string {
  return (process.env.ZYRQUEN_PYTHON_BIN || '').trim() || 'python3';
}

function getPythonWorker(): PythonWorkerClient {
  const currentDataDir = process.env.ZYRQUEN_DATA_DIR || '';
  const currentPythonBin = getPythonBin();
  if (
    activeWorker &&
    (activeWorker.dataDir !== currentDataDir || activeWorker.pythonBin !== currentPythonBin)
  ) {
    activeWorker.dispose();
    activeWorker = null;
  }
  if (!activeWorker) {
    activeWorker = new PythonWorkerClient(currentDataDir, currentPythonBin);
  }
  if (!exitHookRegistered) {
    exitHookRegistered = true;
    process.once('exit', () => {
      activeWorker?.dispose();
    });
  }
  return activeWorker;
}

function isWorkerUnavailableError(err: unknown): boolean {
  if (err instanceof PythonBackendUnavailableError) return true;
  const code = (err as NodeJS.ErrnoException | undefined)?.code;
  const message = err instanceof Error ? err.message : String(err);
  return (
    code === 'ENOENT' ||
    code === 'EACCES' ||
    /spawn .* (ENOENT|EACCES)|Python worker unavailable|Python worker exited|Python worker disposed/i.test(
      message
    )
  );
}

async function runPythonScript<T = Record<string, unknown>>(
  scriptName: 'zyrquen_core.py' | 'db_bridge.py',
  input: Record<string, unknown>
): Promise<T> {
  if (process.env.ZYRQUEN_NODE_FALLBACK === '1') {
    throw new PythonBackendUnavailableError(
      'Node.js in-memory fallback is disabled; Python Native Core worker is required (503 Service Unavailable).'
    );
  }
  try {
    return await getPythonWorker().call<T>(scriptName, input);
  } catch (err) {
    if (isWorkerUnavailableError(err)) {
      const detail = err instanceof Error ? err.message : String(err);
      throw new PythonBackendUnavailableError(
        `Python Native Core worker is unavailable: ${detail}`
      );
    }
    throw err;
  }
}

function hashPassword(password: string): string {
  const salt = crypto.randomBytes(16).toString('hex');
  const derived = crypto.scryptSync(password, salt, 64).toString('hex');
  return `${salt}:${derived}`;
}

function verifyPassword(password: string, storedHash: string): boolean {
  const parts = storedHash.split(':');
  if (parts.length !== 2) return false;
  const [salt, expectedHex] = parts;
  const derived = crypto.scryptSync(password, salt, 64);
  const expected = Buffer.from(expectedHex, 'hex');
  if (derived.length !== expected.length) return false;
  return crypto.timingSafeEqual(derived, expected);
}

function signToken(user: AuthUser): string {
  const payload = {
    sub: user.id,
    email: user.email,
    role: user.role,
    jti: crypto.randomUUID(),
    exp: Date.now() + TOKEN_TTL_MS,
  };
  const encoded = Buffer.from(JSON.stringify(payload)).toString('base64url');
  const sig = crypto
    .createHmac('sha256', SESSION_SECRET)
    .update(encoded)
    .digest('base64url');
  return `${encoded}.${sig}`;
}

function verifyToken(token: string): { sub: string; jti: string; exp: number } | null {
  const parts = token.split('.');
  if (parts.length !== 2) return null;
  const [encoded, sig] = parts;
  const expectedSig = crypto
    .createHmac('sha256', SESSION_SECRET)
    .update(encoded)
    .digest('base64url');
  const a = Buffer.from(sig);
  const b = Buffer.from(expectedSig);
  if (a.length !== b.length || !crypto.timingSafeEqual(a, b)) return null;
  try {
    const parsed = JSON.parse(Buffer.from(encoded, 'base64url').toString('utf-8')) as {
      sub: string;
      jti: string;
      exp: number;
    };
    if (!parsed.sub || !parsed.jti || parsed.exp < Date.now()) return null;
    if (revokedTokenIds.has(parsed.jti)) return null;
    return parsed;
  } catch {
    return null;
  }
}

const SESSION_COOKIE_NAME = 'zyrquen_session';

function parseCookies(cookieHeader: string | undefined): Record<string, string> {
  const out: Record<string, string> = {};
  if (!cookieHeader) return out;
  for (const part of cookieHeader.split(';')) {
    const idx = part.indexOf('=');
    if (idx === -1) continue;
    const key = part.slice(0, idx).trim();
    const val = part.slice(idx + 1).trim();
    if (key) {
      try {
        out[key] = decodeURIComponent(val);
      } catch {
        out[key] = val;
      }
    }
  }
  return out;
}

function setSessionCookie(req: Request, res: Response, token: string): void {
  const isHttps = req.secure || req.headers['x-forwarded-proto'] === 'https';
  const attrs = [
    `${SESSION_COOKIE_NAME}=${encodeURIComponent(token)}`,
    'HttpOnly',
    'Path=/',
    `Max-Age=${Math.floor(TOKEN_TTL_MS / 1000)}`,
    isHttps ? 'SameSite=None; Secure; Partitioned' : 'SameSite=Lax',
  ];
  res.setHeader('Set-Cookie', attrs.join('; '));
}

function clearSessionCookie(req: Request, res: Response): void {
  const isHttps = req.secure || req.headers['x-forwarded-proto'] === 'https';
  const attrs = [
    `${SESSION_COOKIE_NAME}=`,
    'HttpOnly',
    'Path=/',
    'Max-Age=0',
    isHttps ? 'SameSite=None; Secure; Partitioned' : 'SameSite=Lax',
  ];
  res.setHeader('Set-Cookie', attrs.join('; '));
}

function isValidEmail(email: string): boolean {
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email) && email.length <= 160;
}

type OAuthProvider = 'google' | 'github';

interface PendingOAuthState {
  nonce: string;
  provider: OAuthProvider;
  intent: 'login' | 'link';
  userId?: string;
  redirectUri: string;
  codeVerifier: string;
  targetOrigin: string;
  expiresAt: number;
}

const OAUTH_STATE_TTL_MS = 10 * 60 * 1000;
const pendingOAuthStates = new Map<string, PendingOAuthState>();

function pruneExpiredOAuthStates(): void {
  const now = Date.now();
  for (const [nonce, entry] of pendingOAuthStates.entries()) {
    if (entry.expiresAt <= now) {
      pendingOAuthStates.delete(nonce);
    }
  }
}

function signOAuthState(nonce: string): string {
  const sig = crypto
    .createHmac('sha256', SESSION_SECRET)
    .update(`oauth_state:${nonce}`)
    .digest('base64url');
  return `${nonce}.${sig}`;
}

function verifyOAuthState(rawState: string): string | null {
  const parts = rawState.split('.');
  if (parts.length !== 2) return null;
  const [nonce, sig] = parts;
  if (!nonce || !sig) return null;
  const expected = crypto
    .createHmac('sha256', SESSION_SECRET)
    .update(`oauth_state:${nonce}`)
    .digest('base64url');
  const a = Buffer.from(sig);
  const b = Buffer.from(expected);
  if (a.length !== b.length || !crypto.timingSafeEqual(a, b)) return null;
  return nonce;
}

function createPkcePair(): { codeVerifier: string; codeChallenge: string } {
  const codeVerifier = crypto.randomBytes(32).toString('base64url');
  const codeChallenge = crypto
    .createHash('sha256')
    .update(codeVerifier)
    .digest('base64url');
  return { codeVerifier, codeChallenge };
}

function normalizeOrigin(candidate: string | undefined): string | null {
  if (!candidate) return null;
  try {
    const parsed = new URL(candidate.trim());
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return null;
    return parsed.origin;
  } catch {
    return null;
  }
}

function resolvePublicBaseUrl(req: Request): string {
  const configuredAppUrl = normalizeOrigin(process.env.APP_URL);
  if (configuredAppUrl) {
    return configuredAppUrl;
  }
  const forwardedProto = String(req.headers['x-forwarded-proto'] || '')
    .split(',')[0]
    .trim();
  const proto = forwardedProto || (req.secure ? 'https' : req.protocol || 'http');
  const host = String(req.headers['x-forwarded-host'] || req.get('host') || '')
    .split(',')[0]
    .trim();
  if (host) {
    return `${proto}://${host}`;
  }
  return `http://127.0.0.1:${PORT}`;
}

function resolveAllowedClientOrigin(req: Request, originParam: unknown): string {
  const baseOrigin = resolvePublicBaseUrl(req);
  const requestedOrigin = normalizeOrigin(typeof originParam === 'string' ? originParam : '');
  if (!requestedOrigin) return baseOrigin;
  try {
    const host = new URL(requestedOrigin).hostname;
    if (host === 'localhost' || host === '127.0.0.1' || host.endsWith('.run.app')) {
      return requestedOrigin;
    }
  } catch {
    // ignore invalid
  }
  return baseOrigin;
}

function allowTestOAuthEndpoints(): boolean {
  return (
    (process.env.NODE_ENV === 'test' || Boolean(process.env.VITEST)) &&
    process.env.ZYRQUEN_OAUTH_ALLOW_TEST_ENDPOINTS === '1'
  );
}

interface ManualOAuthConfigEntry {
  clientId: string;
  clientSecret: string;
  secretMasked: string;
  updatedAt: string | null;
  updatedBy: string | null;
}

const manualOAuthConfigs = new Map<OAuthProvider, ManualOAuthConfigEntry>();
let manualOAuthLoaded = false;

function resolveServerDataDir(): string {
  const raw = (process.env.ZYRQUEN_DATA_DIR || '').trim();
  return raw ? path.resolve(raw) : path.resolve(__dirname, 'data');
}

function getOAuthEncryptionKey(): Buffer {
  const envSecret =
    (process.env.ZYRQUEN_SESSION_SECRET || '').trim() ||
    (process.env.ZYRQUEN_APPROVAL_SECRET || '').trim();
  if (envSecret) {
    return crypto.createHash('sha256').update(`zyrquen-oauth-enc-v1:${envSecret}`).digest();
  }
  const dataDir = resolveServerDataDir();
  fs.mkdirSync(dataDir, { recursive: true });
  const keyPath = path.join(dataDir, '.oauth_master_key');
  if (fs.existsSync(keyPath)) {
    const existingHex = fs.readFileSync(keyPath, 'utf-8').trim();
    if (/^[0-9a-f]{64}$/i.test(existingHex)) {
      return Buffer.from(existingHex, 'hex');
    }
  }
  const freshKey = crypto.randomBytes(32);
  fs.writeFileSync(keyPath, freshKey.toString('hex'), { encoding: 'utf-8', mode: 0o600 });
  return freshKey;
}

function encryptOAuthSecret(plaintext: string): string {
  const key = getOAuthEncryptionKey();
  const iv = crypto.randomBytes(12);
  const cipher = crypto.createCipheriv('aes-256-gcm', key, iv);
  const encrypted = Buffer.concat([cipher.update(plaintext, 'utf-8'), cipher.final()]);
  const tag = cipher.getAuthTag();
  return `v1.${iv.toString('base64url')}.${tag.toString('base64url')}.${encrypted.toString('base64url')}`;
}

function decryptOAuthSecret(encoded: string): string | null {
  const parts = encoded.split('.');
  if (parts.length !== 4 || parts[0] !== 'v1') return null;
  try {
    const key = getOAuthEncryptionKey();
    const iv = Buffer.from(parts[1], 'base64url');
    const tag = Buffer.from(parts[2], 'base64url');
    const ciphertext = Buffer.from(parts[3], 'base64url');
    const decipher = crypto.createDecipheriv('aes-256-gcm', key, iv);
    decipher.setAuthTag(tag);
    return Buffer.concat([decipher.update(ciphertext), decipher.final()]).toString('utf-8');
  } catch {
    return null;
  }
}

function maskOAuthSecret(secret: string): string {
  const trimmed = secret.trim();
  if (!trimmed) return '';
  if (trimmed.length >= 12) {
    return `••••••••${trimmed.slice(-4)}`;
  }
  return '••••••••';
}

async function refreshManualOAuthConfigs(): Promise<void> {
  try {
    const res = await runPythonScript<{
      ok: boolean;
      configs?: Array<{
        provider: string;
        client_id: string;
        client_secret_enc: string;
        secret_masked?: string;
        updated_by?: string | null;
        updated_at?: string | null;
      }>;
    }>('db_bridge.py', { action: 'oauth_config_get', payload: {} });
    manualOAuthConfigs.clear();
    if (res.ok && Array.isArray(res.configs)) {
      for (const row of res.configs) {
        const provider = String(row.provider || '').toLowerCase();
        if (provider !== 'google' && provider !== 'github') continue;
        const decrypted = decryptOAuthSecret(String(row.client_secret_enc || ''));
        if (!decrypted || !row.client_id) continue;
        manualOAuthConfigs.set(provider, {
          clientId: String(row.client_id).trim(),
          clientSecret: decrypted,
          secretMasked: row.secret_masked || maskOAuthSecret(decrypted),
          updatedAt: row.updated_at ?? null,
          updatedBy: row.updated_by ?? null,
        });
      }
    }
    manualOAuthLoaded = true;
  } catch {
    manualOAuthLoaded = true;
  }
}

async function ensureManualOAuthConfigsLoaded(): Promise<void> {
  if (!manualOAuthLoaded) {
    await refreshManualOAuthConfigs();
  }
}

function getOAuthProviderConfig(provider: OAuthProvider, baseUrl: string) {
  const cleanBase = baseUrl.replace(/\/+$/, '');
  const callbackPath = `/api/auth/oauth/${provider}/callback`;
  const callbackUrl = `${cleanBase}${callbackPath}`;
  const manual = manualOAuthConfigs.get(provider);

  if (provider === 'github') {
    const envClientId = (process.env.GITHUB_OAUTH_CLIENT_ID || '').trim();
    const envClientSecret = (process.env.GITHUB_OAUTH_CLIENT_SECRET || '').trim();
    const clientId = manual?.clientId || envClientId;
    const clientSecret = manual?.clientSecret || envClientSecret;
    const source: 'manual' | 'env' | 'none' = manual
      ? 'manual'
      : envClientId && envClientSecret
        ? 'env'
        : 'none';
    const useTest = allowTestOAuthEndpoints();
    return {
      provider,
      name: 'GitHub',
      configured: Boolean(clientId && clientSecret),
      source,
      clientId,
      clientSecret,
      secretMasked: manual?.secretMasked || (envClientSecret ? maskOAuthSecret(envClientSecret) : ''),
      updatedAt: manual?.updatedAt ?? null,
      updatedBy: manual?.updatedBy ?? null,
      scopes: ['read:user', 'user:email'],
      callbackPath,
      callbackUrl,
      authorizeUrl:
        (useTest && process.env.ZYRQUEN_GITHUB_AUTH_URL) ||
        'https://github.com/login/oauth/authorize',
      tokenUrl:
        (useTest && process.env.ZYRQUEN_GITHUB_TOKEN_URL) ||
        'https://github.com/login/oauth/access_token',
      userUrl:
        (useTest && process.env.ZYRQUEN_GITHUB_USER_URL) ||
        'https://api.github.com/user',
      emailsUrl:
        (useTest && process.env.ZYRQUEN_GITHUB_EMAILS_URL) ||
        'https://api.github.com/user/emails',
    };
  }

  const envClientId = (process.env.GOOGLE_OAUTH_CLIENT_ID || '').trim();
  const envClientSecret = (process.env.GOOGLE_OAUTH_CLIENT_SECRET || '').trim();
  const clientId = manual?.clientId || envClientId;
  const clientSecret = manual?.clientSecret || envClientSecret;
  const source: 'manual' | 'env' | 'none' = manual
    ? 'manual'
    : envClientId && envClientSecret
      ? 'env'
      : 'none';
  const useTest = allowTestOAuthEndpoints();
  return {
    provider,
    name: 'Google',
    configured: Boolean(clientId && clientSecret),
    source,
    clientId,
    clientSecret,
    secretMasked: manual?.secretMasked || (envClientSecret ? maskOAuthSecret(envClientSecret) : ''),
    updatedAt: manual?.updatedAt ?? null,
    updatedBy: manual?.updatedBy ?? null,
    scopes: ['openid', 'email', 'profile'],
    callbackPath,
    callbackUrl,
    authorizeUrl:
      (useTest && process.env.ZYRQUEN_GOOGLE_AUTH_URL) ||
      'https://accounts.google.com/o/oauth2/v2/auth',
    tokenUrl:
      (useTest && process.env.ZYRQUEN_GOOGLE_TOKEN_URL) ||
      'https://oauth2.googleapis.com/token',
    userInfoUrl:
      (useTest && process.env.ZYRQUEN_GOOGLE_USERINFO_URL) ||
      'https://openidconnect.googleapis.com/v1/userinfo',
  };
}

function escapeHtmlText(val: string): string {
  return val
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function renderOAuthCallbackHtml(
  targetOrigin: string,
  payload: Record<string, unknown>,
  statusLabel: string
): string {
  const safePayloadJson = JSON.stringify(payload).replace(/</g, '\\u003c');
  const safeOriginJson = JSON.stringify(targetOrigin || '*').replace(/</g, '\\u003c');
  const safeLabel = escapeHtmlText(statusLabel);
  return `<!DOCTYPE html>
<html lang="th">
<head><meta charset="utf-8"><title>ZYRQUEN Authentication</title></head>
<body style="font-family:system-ui,sans-serif;background:#090d16;color:#e2e8f0;display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0;padding:24px;text-align:center;">
  <div>
    <p style="font-size:15px;margin:0 0 8px;">${safeLabel}</p>
    <p style="font-size:12px;color:#94a3b8;margin:0;">หน้าต่างนี้จะปิดลงโดยอัตโนมัติ...</p>
  </div>
  <script>
    (function () {
      var payload = ${safePayloadJson};
      var targetOrigin = ${safeOriginJson};
      try {
        if (window.opener && !window.opener.closed) {
          try {
            window.opener.postMessage(payload, targetOrigin);
          } catch (_err) {
            window.opener.postMessage(payload, '*');
          }
          window.close();
          return;
        }
      } catch (_e) {}
      if (payload && payload.type === 'OAUTH_AUTH_SUCCESS') {
        window.location.replace('/');
      }
    })();
  </script>
</body>
</html>`;
}

async function sendTransactionalEmail(params: {
  to: string;
  subject: string;
  html: string;
  text: string;
}): Promise<{ sent: boolean; reason: string | null }> {
  const apiKey = (process.env.RESEND_API_KEY || '').trim();
  const from = (process.env.EMAIL_FROM || '').trim();
  if (!apiKey || !from) {
    return { sent: false, reason: 'EMAIL_PROVIDER_NOT_CONFIGURED' };
  }
  try {
    const resp = await fetch('https://api.resend.com/emails', {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${apiKey}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        from,
        to: [params.to],
        subject: params.subject,
        html: params.html,
        text: params.text,
      }),
      signal: AbortSignal.timeout(10_000),
    });
    if (!resp.ok) {
      return { sent: false, reason: `EMAIL_PROVIDER_HTTP_${resp.status}` };
    }
    return { sent: true, reason: null };
  } catch {
    return { sent: false, reason: 'EMAIL_SEND_FAILED' };
  }
}

async function issueAndSendVerificationEmail(
  req: Request,
  user: Pick<AuthUser, 'id' | 'email' | 'display_name'>
): Promise<{ required: boolean; emailSent: boolean; deliveryReason: string | null }> {
  const rawToken = crypto.randomBytes(32).toString('base64url');
  const tokenHash = crypto.createHash('sha256').update(rawToken).digest('hex');
  await runPythonScript('db_bridge.py', {
    action: 'auth_create_token',
    payload: {
      user_id: user.id,
      token_type: 'email_verify',
      token_hash: tokenHash,
      target_email: user.email,
      expires_at: new Date(Date.now() + 24 * 60 * 60 * 1000).toISOString().replace(/\.\d{3}Z$/, 'Z'),
    },
  });

  const baseUrl = resolvePublicBaseUrl(req);
  const verifyUrl = `${baseUrl}/?verify_token=${encodeURIComponent(rawToken)}`;
  const safeName = escapeHtmlText(user.display_name || user.email);
  const safeVerifyUrl = escapeHtmlText(verifyUrl);
  const delivery = await sendTransactionalEmail({
    to: user.email,
    subject: 'ยืนยันอีเมลสำหรับบัญชี ZYRQUEN ของคุณ',
    text: `สวัสดี ${user.display_name || user.email},\n\nกรุณาคลิกลิงก์ด้านล่างเพื่อยืนยันอีเมลสำหรับบัญชี ZYRQUEN ของคุณ (ลิงก์มีอายุ 24 ชั่วโมง):\n${verifyUrl}\n`,
    html: `<div style="font-family:system-ui,sans-serif;max-width:520px;margin:0 auto;padding:24px;color:#0f172a;">
      <h2 style="margin:0 0 12px;">ยืนยันอีเมลบัญชี ZYRQUEN</h2>
      <p>สวัสดี ${safeName},</p>
      <p>กรุณากดปุ่มด้านล่างเพื่อยืนยันที่อยู่อีเมลของคุณ (ลิงก์มีอายุ 24 ชั่วโมง):</p>
      <p style="margin:24px 0;"><a href="${safeVerifyUrl}" style="display:inline-block;background:#2563eb;color:#ffffff;padding:12px 20px;border-radius:10px;text-decoration:none;font-weight:600;">Verify Email</a></p>
      <p style="font-size:12px;color:#475569;word-break:break-all;">หรือคัดลอกลิงก์นี้: ${safeVerifyUrl}</p>
    </div>`,
  });

  return {
    required: true,
    emailSent: delivery.sent,
    deliveryReason: delivery.reason,
  };
}


async function requireAuth(req: AuthedRequest, res: Response, next: NextFunction) {
  const header = req.headers.authorization || '';
  const bearerToken = header.startsWith('Bearer ') ? header.slice(7).trim() : '';
  const cookieToken = parseCookies(req.headers.cookie)[SESSION_COOKIE_NAME] || '';
  const token = bearerToken || cookieToken;
  if (!token) {
    res.status(401).json({ error: 'Authentication required' });
    return;
  }
  const isMutation = ['POST', 'PUT', 'PATCH', 'DELETE'].includes(req.method.toUpperCase());
  if (!bearerToken && cookieToken && isMutation) {
    const requestedWith = String(req.headers['x-requested-with'] || '');
    const originHeader = String(req.headers.origin || '');
    const expectedHost = String(req.headers['x-forwarded-host'] || req.headers.host || '').split(',')[0].trim();
    let originMatches = false;
    if (originHeader && expectedHost) {
      try {
        originMatches = new URL(originHeader).host === expectedHost;
      } catch {
        originMatches = false;
      }
    }
    if (!requestedWith && !originMatches) {
      res.status(403).json({ error: 'CSRF check failed for cookie-authenticated mutation' });
      return;
    }
  }
  const decoded = verifyToken(token);
  if (!decoded) {
    res.status(401).json({ error: 'Invalid or expired session token' });
    return;
  }
  try {
    const revokedCheck = await runPythonScript<{ ok: boolean; revoked?: boolean }>('db_bridge.py', {
      action: 'auth_is_token_revoked',
      payload: { jti: decoded.jti },
    });
    if (revokedCheck.revoked) {
      revokedTokenIds.add(decoded.jti);
      res.status(401).json({ error: 'Invalid or expired session token' });
      return;
    }
    const result = await runPythonScript<{ ok: boolean; user: AuthUser | null }>('db_bridge.py', {
      action: 'auth_find_by_id',
      payload: { user_id: decoded.sub },
    });
    if (!result.ok || !result.user) {
      res.status(401).json({ error: 'Account no longer exists' });
      return;
    }
    req.user = result.user;
    req.tokenJti = decoded.jti;
    req.tokenExp = decoded.exp;
    next();
  } catch (err) {
    if (err instanceof PythonBackendUnavailableError) {
      res.status(503).json({
        ok: false,
        error: err.message,
        code: err.code,
        nativeCore: 'offline',
      });
      return;
    }
    res.status(500).json({ error: 'Session verification failed' });
  }
}

function requireAdmin(req: AuthedRequest, res: Response, next: NextFunction) {
  if (!req.user || req.user.role !== 'admin') {
    res.status(403).json({ error: 'Administrator privileges required' });
    return;
  }
  next();
}

// Optional External Runtime Adapter (DISABLED BY DEFAULT; never auto-invoked, never fallback when Native fails)
function isExternalRuntimeEnabledByOperator(): boolean {
  return ['1', 'true', 'yes'].includes(
    String(process.env.ZYRQUEN_ENABLE_EXTERNAL_RUNTIME || '')
      .trim()
      .toLowerCase()
  );
}

function getGeminiExternalRuntimeStatus(overrides: Record<string, unknown> = {}) {
  const advisoryUrl = (process.env.ZYRQUEN_EXTERNAL_ADVISORY_URL || '').trim();
  const apiKey = (process.env.GEMINI_API_KEY || '').trim();
  const enabled = isExternalRuntimeEnabledByOperator();
  const configured = Boolean(enabled && apiKey && advisoryUrl.startsWith('https://'));
  return {
    enabled,
    enabled_by_default: false,
    auto_invoke: false,
    fallback_allowed: false,
    primary_intelligence: 'ZYRQUEN Native Model',
    configured,
    used: false,
    status: configured ? 'STANDBY_OPT_IN' : 'DISABLED_BY_DEFAULT',
    verified_as_ground_truth: false,
    used_for_native_evaluation: false,
    used_as_learning_evidence: false,
    ...overrides,
  };
}

async function invokeGeminiExternalAdvisory(command: string, requested: boolean) {
  const advisoryUrl = (process.env.ZYRQUEN_EXTERNAL_ADVISORY_URL || '').trim();
  const apiKey = (process.env.GEMINI_API_KEY || '').trim();
  const enabled = isExternalRuntimeEnabledByOperator();
  if (!enabled || !apiKey || !advisoryUrl.startsWith('https://')) {
    return getGeminiExternalRuntimeStatus({
      used: false,
      status: 'DISABLED_BY_DEFAULT',
      note: 'Optional External Runtime is DISABLED BY DEFAULT; ZYRQUEN Native Model runs as primary intelligence with zero external fallback.',
    });
  }
  if (!requested) {
    return getGeminiExternalRuntimeStatus({
      used: false,
      status: 'STANDBY_OPT_IN',
      note: 'Optional External Runtime is on opt-in standby and is never auto-invoked or used as fallback.',
    });
  }
  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 6000);
    const resp = await fetch(advisoryUrl, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'x-goog-api-key': apiKey,
      },
      signal: controller.signal,
      body: JSON.stringify({
        contents: [
          {
            parts: [
              {
                text: `Provide a concise technical analysis hint (max 4 bullets, advisory only, never claim verification) for engineering task: ${command.slice(0, 600)}`,
              },
            ],
          },
        ],
      }),
    });
    clearTimeout(timer);
    if (!resp.ok) {
      return getGeminiExternalRuntimeStatus({
        used: false,
        status: 'UNAVAILABLE',
        note: `Optional External Runtime returned HTTP ${resp.status}; Native-First Workflow Engine continues without external fallback.`,
      });
    }
    const data = (await resp.json()) as {
      candidates?: Array<{ content?: { parts?: Array<{ text?: string }> } }>;
    };
    const text = (data.candidates?.[0]?.content?.parts?.[0]?.text || '').trim();
    return getGeminiExternalRuntimeStatus({
      used: Boolean(text),
      status: text ? 'ADVISORY_ONLY' : 'EMPTY',
      verified_as_ground_truth: false,
      used_for_native_evaluation: false,
      used_as_learning_evidence: false,
      advisory_preview: text ? text.slice(0, 600) : null,
      note: 'Optional external advisory provenance recorded; excluded from Ground Truth, Native Evaluation, and learning evidence.',
    });
  } catch {
    return getGeminiExternalRuntimeStatus({
      used: false,
      status: 'UNAVAILABLE',
      note: 'Optional External Runtime request failed or timed out; Native-First Workflow Engine continues without external fallback.',
    });
  }
}

export async function createApp(options: { attachVite?: boolean } = {}) {
  try {
    await runPythonScript('zyrquen_core.py', { cmd: 'init', payload: {} });
  } catch (err) {
    if (err instanceof PythonBackendUnavailableError) {
      console.error(
        '[ZYRQUEN] Python worker unavailable during startup; API routes will fail closed with HTTP 503.'
      );
    } else {
      throw err;
    }
  }
  await refreshManualOAuthConfigs();

  const app = express();
  const wrapAsyncHandler = (fn: unknown): unknown => {
    if (typeof fn !== 'function' || fn.length === 4) return fn;
    return function wrappedAsyncHandler(req: Request, res: Response, next: NextFunction) {
      try {
        const out = (fn as (req: Request, res: Response, next: NextFunction) => unknown)(
          req,
          res,
          next
        );
        if (out && typeof (out as Promise<unknown>).catch === 'function') {
          (out as Promise<unknown>).catch(next);
        }
      } catch (err) {
        next(err);
      }
    };
  };
  for (const method of ['get', 'post', 'put', 'patch', 'delete'] as const) {
    const original = app[method].bind(app) as (...args: unknown[]) => unknown;
    (app as unknown as Record<string, (...args: unknown[]) => unknown>)[method] = (
      ...args: unknown[]
    ) => {
      if (method === 'get' && args.length === 1) {
        return original(...args);
      }
      const wrappedArgs = args.map((arg, idx) => {
        if (idx === 0) return arg;
        if (Array.isArray(arg)) return arg.map(wrapAsyncHandler);
        return wrapAsyncHandler(arg);
      });
      return original(...wrappedArgs);
    };
  }
  app.set('trust proxy', 1);
  app.use(express.json({ limit: '2mb' }));

  // Platform-independent versioned API routing: /api/v1/* -> /api/*
  app.use((req: Request, res: Response, next: NextFunction) => {
    if (
      req.url === '/api/v1' ||
      req.url.startsWith('/api/v1/') ||
      req.url.startsWith('/api/v1?')
    ) {
      res.setHeader('X-ZYRQUEN-API-Version', 'v1');
      req.url = req.url.replace(/^\/api\/v1(?=\/|\?|$)/, '/api');
    }
    next();
  });

  // Record API usage latency for authenticated /api routes
  app.use('/api', (req: AuthedRequest, res: Response, next: NextFunction) => {
    const started = performance.now();
    res.on('finish', () => {
      if (req.user && !req.path.startsWith('/health')) {
        const latencyMs = Math.round((performance.now() - started) * 10) / 10;
        void runPythonScript('db_bridge.py', {
          action: 'log_api_usage',
          payload: {
            user_id: req.user.id,
            key_id: null,
            endpoint: req.path,
            method: req.method,
            status_code: res.statusCode,
            latency_ms: latencyMs,
          },
        }).catch(() => {});
      }
    });
    next();
  });

  app.get('/api/platform/manifest', async (_req, res) => {
    try {
      const pyHealth = await runPythonScript<{
        ok: boolean;
        native_core_ready?: boolean;
        native_training_ready?: boolean;
        metrics: Record<string, unknown>;
        counts: Record<string, number>;
      }>('zyrquen_core.py', { cmd: 'health', payload: {} });
      const nativeReady = pyHealth.ok && pyHealth.native_core_ready !== false;
      const nativeTrainingReady =
        pyHealth.ok && pyHealth.native_training_ready !== false;
      res.json({
        platform: 'ZYRQUEN',
        tagline: 'Autonomous Foundational Intelligence',
        architecture: 'One Native Intelligence Core, Multiple Platforms',
        api_version: 'v1',
        supported_api_prefixes: ['/api/v1', '/api'],
        supported_clients: ['web', 'desktop', 'mobile-android', 'mobile-ios', 'cli'],
        browser_dependencies_in_core: false,
        external_models_used: false,
        data_portability: ['json', 'jsonl', 'sqlite-wal', 'json.gz-checkpoint'],
        native_core: {
          status: nativeReady ? 'ready' : 'degraded',
          native_training_ready: nativeTrainingReady,
          counts: pyHealth.counts,
          python_version: pyHealth.metrics?.python_version,
        },
        capabilities: [
          'inference',
          'causal_reasoning',
          'knowledge_graph',
          'dag_missions',
          'native_transformer_training',
          'continual_learning_replay',
          'failure_driven_curriculum',
          'scientific_evaluation',
        ],
      });
    } catch {
      res.status(503).json({
        platform: 'ZYRQUEN',
        api_version: 'v1',
        native_core: { status: 'offline', native_training_ready: false },
      });
    }
  });

  app.get('/api/health', async (_req, res) => {
    try {
      const pyHealth = await runPythonScript<{
        ok: boolean;
        native_core_ready?: boolean;
        native_training_ready?: boolean;
        metrics: Record<string, unknown>;
        counts: Record<string, number>;
      }>('zyrquen_core.py', { cmd: 'health', payload: {} });
      const nativeReady = pyHealth.ok && pyHealth.native_core_ready !== false;
      const nativeTrainingReady =
        pyHealth.ok && pyHealth.native_training_ready !== false;
      res.json({
        ok: true,
        nativeCore: nativeReady ? 'ready' : 'degraded',
        nativeTrainingReady,
        pythonVersion: pyHealth.metrics?.python_version,
        counts: pyHealth.counts,
        timestamp: new Date().toISOString(),
      });
    } catch {
      res.status(503).json({ ok: false, nativeCore: 'offline', timestamp: new Date().toISOString() });
    }
  });

  app.get('/api/auth/status', async (_req, res) => {
    try {
      const status = await runPythonScript<{ ok: boolean; initialized: boolean; user_count: number }>(
        'db_bridge.py',
        { action: 'auth_status', payload: {} }
      );
      const envPasscodeConfigured = Boolean((process.env.ZYRQUEN_ADMIN_PASSCODE || '').trim());
      res.json({
        initialized: status.initialized,
        userCount: status.user_count,
        envPasscodeConfigured,
      });
    } catch (err) {
      sendRouteError(res, err, 500, 'Unable to check auth status');
    }
  });

  app.post('/api/auth/claim-admin', async (req, res) => {
    const email = String(req.body?.email || '').trim().toLowerCase();
    const displayName = String(req.body?.displayName || '').trim();
    const password = String(req.body?.password || '');
    const passcode = String(req.body?.passcode || '');

    if (!isValidEmail(email) || displayName.length < 2 || displayName.length > 80 || password.length < 8 || password.length > 256) {
      res.status(400).json({ error: 'Provide a valid email, display name (2+ chars), and password (8-256 chars).' });
      return;
    }

    const status = await runPythonScript<{ ok: boolean; initialized: boolean }>('db_bridge.py', {
      action: 'auth_status',
      payload: {},
    });
    if (status.initialized) {
      res.status(409).json({ error: 'Administrator already claimed. Sign in instead.' });
      return;
    }

    const configuredPasscode = (process.env.ZYRQUEN_ADMIN_PASSCODE || '').trim();
    if (configuredPasscode) {
      const a = Buffer.from(passcode);
      const b = Buffer.from(configuredPasscode);
      if (a.length !== b.length || !crypto.timingSafeEqual(a, b)) {
        res.status(403).json({ error: 'Invalid administrator setup passcode.' });
        return;
      }
    }

    const created = await runPythonScript<{ ok: boolean; user?: AuthUser; error?: string }>('db_bridge.py', {
      action: 'auth_create_user',
      payload: {
        email,
        display_name: displayName,
        role: 'admin',
        password_hash: hashPassword(password),
      },
    });
    if (!created.ok || !created.user) {
      const isDup = created.error?.includes('UNIQUE');
      res.status(isDup ? 409 : 400).json({
        error: isDup ? 'อีเมลนี้ถูกใช้งานแล้ว กรุณาใช้อีเมลอื่น' : created.error || 'Failed to claim admin account',
      });
      return;
    }

    await runPythonScript('db_bridge.py', {
      action: 'log_audit',
      payload: {
        actor_id: created.user.id,
        actor_email: created.user.email,
        action: 'ADMIN_CLAIMED',
        target: created.user.id,
        outcome: 'SUCCESS',
      },
    });

    const token = signToken(created.user);
    setSessionCookie(req, res, token);
    res.status(201).json({ token, user: created.user });
  });

  app.post('/api/auth/register', async (req, res) => {
    const email = String(req.body?.email || '').trim().toLowerCase();
    const displayName = String(req.body?.displayName || '').trim();
    const password = String(req.body?.password || '');
    const confirmPassword = req.body?.confirmPassword !== undefined ? String(req.body.confirmPassword) : undefined;

    if (!isValidEmail(email)) {
      res.status(400).json({ error: 'รูปแบบอีเมลไม่ถูกต้อง กรุณาตรวจสอบอีกครั้ง' });
      return;
    }
    if (displayName.length < 2 || displayName.length > 80) {
      res.status(400).json({ error: 'ชื่อที่แสดงต้องมีความยาว 2–80 ตัวอักษร' });
      return;
    }
    if (password.length < 8 || password.length > 256) {
      res.status(400).json({ error: 'รหัสผ่านต้องมีความยาว 8–256 ตัวอักษร' });
      return;
    }
    if (confirmPassword !== undefined && password !== confirmPassword) {
      res.status(400).json({ error: 'รหัสผ่านและยืนยันรหัสผ่านไม่ตรงกัน' });
      return;
    }

    const existing = await runPythonScript<{ ok: boolean; user: AuthUser | null }>('db_bridge.py', {
      action: 'auth_find_by_email',
      payload: { email },
    });
    if (existing.user) {
      res.status(409).json({ error: 'อีเมลนี้ถูกสมัครสมาชิกแล้ว กรุณาเข้าสู่ระบบหรือใช้อีเมลอื่น' });
      return;
    }

    const created = await runPythonScript<{ ok: boolean; user?: AuthUser; error?: string }>('db_bridge.py', {
      action: 'auth_create_user',
      payload: {
        email,
        display_name: displayName,
        role: 'user',
        password_hash: hashPassword(password),
      },
    });
    if (!created.ok || !created.user) {
      const isDup = created.error?.includes('UNIQUE');
      res.status(isDup ? 409 : 400).json({
        error: isDup ? 'อีเมลนี้ถูกสมัครสมาชิกแล้ว กรุณาเข้าสู่ระบบหรือใช้อีเมลอื่น' : created.error || 'สมัครสมาชิกไม่สำเร็จ',
      });
      return;
    }

    const verification = await issueAndSendVerificationEmail(req, created.user);

    await runPythonScript('db_bridge.py', {
      action: 'log_audit',
      payload: {
        actor_id: created.user.id,
        actor_email: created.user.email,
        action: 'AUTH_REGISTER',
        target: created.user.id,
        outcome: verification.emailSent ? 'SUCCESS_VERIFICATION_SENT' : 'SUCCESS_EMAIL_NOT_CONFIGURED',
      },
    });

    const token = signToken(created.user);
    setSessionCookie(req, res, token);
    res.status(201).json({ token, user: created.user, verification });
  });

  app.post('/api/auth/login', async (req, res) => {
    const email = String(req.body?.email || '').trim().toLowerCase();
    const password = String(req.body?.password || '');
    if (!isValidEmail(email) || !password || password.length > 256) {
      res.status(400).json({ error: 'กรุณากรอกอีเมลและรหัสผ่านให้ถูกต้อง' });
      return;
    }

    const found = await runPythonScript<{
      ok: boolean;
      user: (AuthUser & { password_hash: string }) | null;
    }>('db_bridge.py', {
      action: 'auth_find_by_email',
      payload: { email },
    });

    if (!found.user || !verifyPassword(password, found.user.password_hash)) {
      res.status(401).json({ error: 'อีเมลหรือรหัสผ่านไม่ถูกต้อง' });
      return;
    }

    const safeUser: AuthUser = {
      id: found.user.id,
      email: found.user.email,
      display_name: found.user.display_name,
      role: found.user.role,
      created_at: found.user.created_at,
      email_verified: Boolean(found.user.email_verified),
      email_verified_at: found.user.email_verified_at ?? null,
      avatar_url: found.user.avatar_url ?? null,
      has_password: Boolean(found.user.has_password ?? (found.user.password_hash && found.user.password_hash.includes(':'))),
    };

    await runPythonScript('db_bridge.py', {
      action: 'log_audit',
      payload: {
        actor_id: safeUser.id,
        actor_email: safeUser.email,
        action: 'AUTH_LOGIN',
        target: safeUser.id,
        outcome: 'SUCCESS',
      },
    });

    const token = signToken(safeUser);
    setSessionCookie(req, res, token);
    res.json({ token, user: safeUser });
  });

  app.post('/api/auth/logout', requireAuth, async (req: AuthedRequest, res: Response) => {
    if (req.tokenJti) {
      revokedTokenIds.add(req.tokenJti);
      await runPythonScript('db_bridge.py', {
        action: 'auth_revoke_token',
        payload: {
          jti: req.tokenJti,
          user_id: req.user?.id || null,
          expires_at: new Date(req.tokenExp || Date.now() + TOKEN_TTL_MS).toISOString(),
        },
      });
    }
    clearSessionCookie(req, res);
    if (req.user) {
      await runPythonScript('db_bridge.py', {
        action: 'log_audit',
        payload: {
          actor_id: req.user.id,
          actor_email: req.user.email,
          action: 'AUTH_LOGOUT',
          target: req.user.id,
          outcome: 'SUCCESS',
        },
      });
    }
    res.json({ ok: true });
  });

  app.get('/api/auth/me', requireAuth, (req: AuthedRequest, res: Response) => {
    res.json({ user: req.user });
  });

  app.get('/api/auth/providers', async (req: Request, res: Response) => {
    await ensureManualOAuthConfigsLoaded();
    const baseUrl = resolvePublicBaseUrl(req);
    const github = getOAuthProviderConfig('github', baseUrl);
    const google = getOAuthProviderConfig('google', baseUrl);
    const emailConfigured = Boolean(
      (process.env.RESEND_API_KEY || '').trim() && (process.env.EMAIL_FROM || '').trim()
    );
    res.json({
      providers: {
        github: {
          id: 'github',
          name: github.name,
          configured: github.configured,
          source: github.source,
          scopes: github.scopes,
          callbackPath: github.callbackPath,
          callbackUrl: github.callbackUrl,
        },
        google: {
          id: 'google',
          name: google.name,
          configured: google.configured,
          source: google.source,
          scopes: google.scopes,
          callbackPath: google.callbackPath,
          callbackUrl: google.callbackUrl,
        },
      },
      emailVerification: {
        emailProviderConfigured: emailConfigured,
        provider: emailConfigured ? 'resend' : null,
      },
    });
  });

  app.get('/api/auth/oauth/:provider/url', async (req: Request, res: Response) => {
    await ensureManualOAuthConfigsLoaded();
    const rawProvider = String(req.params.provider || '').toLowerCase();
    if (rawProvider !== 'github' && rawProvider !== 'google') {
      res.status(400).json({ error: 'Unsupported OAuth provider' });
      return;
    }
    const provider: OAuthProvider = rawProvider;
    const intent = req.query.intent === 'link' ? 'link' : 'login';

    let linkUserId: string | undefined;
    if (intent === 'link') {
      const header = req.headers.authorization || '';
      const bearerToken = header.startsWith('Bearer ') ? header.slice(7).trim() : '';
      const cookieToken = parseCookies(req.headers.cookie)[SESSION_COOKIE_NAME] || '';
      const tok = bearerToken || cookieToken;
      // verifyToken verifies HMAC signature, expiry and revocation
      // codeql[js/user-controlled-bypass]
      const decoded = tok ? verifyToken(tok) : null;
      if (!decoded) {
        res.status(401).json({ error: 'Authentication required to link an external account' });
        return;
      }
      const revokedCheck = await runPythonScript<{ ok: boolean; revoked?: boolean }>('db_bridge.py', {
        action: 'auth_is_token_revoked',
        payload: { jti: decoded.jti },
      });
      if (revokedCheck.revoked) {
        revokedTokenIds.add(decoded.jti);
        res.status(401).json({ error: 'Authentication required to link an external account' });
        return;
      }
      linkUserId = decoded.sub;
    }

    const baseUrl = resolvePublicBaseUrl(req);
    const cfg = getOAuthProviderConfig(provider, baseUrl);
    if (!cfg.configured) {
      res.status(503).json({
        error: `ยังไม่ได้ตั้งค่า ${cfg.name} OAuth 2.0 บนเซิร์ฟเวอร์ (${provider === 'github' ? 'GITHUB_OAUTH_CLIENT_ID / GITHUB_OAUTH_CLIENT_SECRET' : 'GOOGLE_OAUTH_CLIENT_ID / GOOGLE_OAUTH_CLIENT_SECRET'})`,
        code: 'OAUTH_NOT_CONFIGURED',
        provider,
        callbackUrl: cfg.callbackUrl,
      });
      return;
    }

    pruneExpiredOAuthStates();
    const nonce = crypto.randomBytes(24).toString('base64url');
    const signedState = signOAuthState(nonce);
    const { codeVerifier, codeChallenge } = createPkcePair();
    const targetOrigin = resolveAllowedClientOrigin(req, req.query.origin);

    pendingOAuthStates.set(nonce, {
      nonce,
      provider,
      intent,
      userId: linkUserId,
      redirectUri: cfg.callbackUrl,
      codeVerifier,
      targetOrigin,
      expiresAt: Date.now() + OAUTH_STATE_TTL_MS,
    });

    const params = new URLSearchParams({
      client_id: cfg.clientId,
      redirect_uri: cfg.callbackUrl,
      response_type: 'code',
      scope: cfg.scopes.join(' '),
      state: signedState,
      code_challenge: codeChallenge,
      code_challenge_method: 'S256',
    });
    if (provider === 'google') {
      params.set('prompt', 'select_account');
    }

    res.json({
      url: `${cfg.authorizeUrl}?${params.toString()}`,
      provider,
      callbackUrl: cfg.callbackUrl,
    });
  });

  app.get(
    ['/api/auth/oauth/:provider/callback', '/api/auth/oauth/:provider/callback/'],
    async (req: Request, res: Response) => {
      const rawProvider = String(req.params.provider || '').toLowerCase();
      const defaultOrigin = resolvePublicBaseUrl(req);
      // provider allowlist check
      // codeql[js/user-controlled-bypass]
      if (rawProvider !== 'github' && rawProvider !== 'google') {
        res
          .status(400)
          .type('html')
          .send(
            renderOAuthCallbackHtml(
              defaultOrigin,
              { type: 'OAUTH_AUTH_ERROR', error: 'ผู้ให้บริการ OAuth ไม่ถูกต้อง' },
              'ผู้ให้บริการไม่ถูกต้อง'
            )
          );
        return;
      }
      const provider: OAuthProvider = rawProvider;
      const rawState = String(req.query.state || '');
      const nonce = verifyOAuthState(rawState);
      const stateEntry = nonce ? pendingOAuthStates.get(nonce) : undefined;
      if (nonce) pendingOAuthStates.delete(nonce);

      const targetOrigin = stateEntry?.targetOrigin || defaultOrigin;

      // OAuth error branch returns error page only
      // codeql[js/user-controlled-bypass]
      if (req.query.error) {
        const providerErr = String(req.query.error_description || req.query.error || 'การเข้าสู่ระบบถูกยกเลิก');
        res
          .status(400)
          .type('html')
          .send(
            renderOAuthCallbackHtml(
              targetOrigin,
              { type: 'OAUTH_AUTH_ERROR', provider, error: providerErr },
              'การยืนยันตัวตนถูกยกเลิก'
            )
          );
        return;
      }

      if (
        !stateEntry ||
        stateEntry.provider !== provider ||
        stateEntry.expiresAt <= Date.now()
      ) {
        res
          .status(400)
          .type('html')
          .send(
            renderOAuthCallbackHtml(
              targetOrigin,
              {
                type: 'OAUTH_AUTH_ERROR',
                provider,
                error: 'OAuth state ไม่ถูกต้องหรือหมดอายุ กรุณาลองใหม่อีกครั้ง',
              },
              'เซสชัน OAuth หมดอายุ'
            )
          );
        return;
      }

      const code = String(req.query.code || '').trim();
      // missing authorization code returns error only
      // codeql[js/user-controlled-bypass]
      if (!code) {
        res
          .status(400)
          .type('html')
          .send(
            renderOAuthCallbackHtml(
              targetOrigin,
              { type: 'OAUTH_AUTH_ERROR', provider, error: 'ไม่ได้รับ Authorization Code จากผู้ให้บริการ' },
              'ไม่ได้รับรหัสยืนยันจากผู้ให้บริการ'
            )
          );
        return;
      }

      await ensureManualOAuthConfigsLoaded();
      const cfg = getOAuthProviderConfig(provider, defaultOrigin);
      if (!cfg.configured) {
        res
          .status(503)
          .type('html')
          .send(
            renderOAuthCallbackHtml(
              targetOrigin,
              { type: 'OAUTH_AUTH_ERROR', provider, error: 'OAuth provider is not configured on server' },
              'ยังไม่ได้ตั้งค่า OAuth บนเซิร์ฟเวอร์'
            )
          );
        return;
      }

      try {
        let providerUserId = '';
        let providerEmail = '';
        let providerEmailVerified = false;
        let providerDisplayName = '';
        let providerAvatarUrl = '';

        if (provider === 'github') {
          const tokenResp = await fetch(cfg.tokenUrl, {
            method: 'POST',
            headers: {
              Accept: 'application/json',
              'Content-Type': 'application/x-www-form-urlencoded',
            },
            body: new URLSearchParams({
              client_id: cfg.clientId,
              client_secret: cfg.clientSecret,
              code,
              redirect_uri: stateEntry.redirectUri,
              code_verifier: stateEntry.codeVerifier,
            }).toString(),
            signal: AbortSignal.timeout(12_000),
          });
          const tokenJson = (await tokenResp.json().catch(() => ({}))) as {
            access_token?: string;
            error_description?: string;
            error?: string;
          };
          if (!tokenResp.ok || !tokenJson.access_token) {
            throw new Error(tokenJson.error_description || tokenJson.error || 'GitHub token exchange failed');
          }

          const ghHeaders = {
            Authorization: `Bearer ${tokenJson.access_token}`,
            Accept: 'application/vnd.github+json',
            'User-Agent': 'ZYRQUEN-Platform',
          };
          const [userResp, emailsResp] = await Promise.all([
            fetch(cfg.userUrl!, { headers: ghHeaders, signal: AbortSignal.timeout(10_000) }),
            fetch(cfg.emailsUrl!, { headers: ghHeaders, signal: AbortSignal.timeout(10_000) }),
          ]);
          if (!userResp.ok) {
            throw new Error(`GitHub user lookup failed (${userResp.status})`);
          }
          const ghUser = (await userResp.json()) as {
            id?: number | string;
            login?: string;
            name?: string;
            email?: string;
            avatar_url?: string;
          };
          providerUserId = ghUser.id !== undefined ? String(ghUser.id) : '';
          providerDisplayName = String(ghUser.name || ghUser.login || '').trim();
          providerAvatarUrl = String(ghUser.avatar_url || '').trim();

          if (emailsResp.ok) {
            const emails = (await emailsResp.json().catch(() => [])) as Array<{
              email?: string;
              primary?: boolean;
              verified?: boolean;
            }>;
            const preferred =
              emails.find((e) => e.primary && e.verified) ||
              emails.find((e) => e.verified) ||
              emails.find((e) => e.primary) ||
              emails[0];
            if (preferred?.email) {
              providerEmail = String(preferred.email).trim().toLowerCase();
              providerEmailVerified = Boolean(preferred.verified);
            }
          }
          if (!providerEmail && ghUser.email) {
            providerEmail = String(ghUser.email).trim().toLowerCase();
            providerEmailVerified = false;
          }
        } else {
          const tokenResp = await fetch(cfg.tokenUrl, {
            method: 'POST',
            headers: {
              Accept: 'application/json',
              'Content-Type': 'application/x-www-form-urlencoded',
            },
            body: new URLSearchParams({
              client_id: cfg.clientId,
              client_secret: cfg.clientSecret,
              code,
              redirect_uri: stateEntry.redirectUri,
              code_verifier: stateEntry.codeVerifier,
              grant_type: 'authorization_code',
            }).toString(),
            signal: AbortSignal.timeout(12_000),
          });
          const tokenJson = (await tokenResp.json().catch(() => ({}))) as {
            access_token?: string;
            error_description?: string;
            error?: string;
          };
          if (!tokenResp.ok || !tokenJson.access_token) {
            throw new Error(tokenJson.error_description || tokenJson.error || 'Google token exchange failed');
          }

          const infoResp = await fetch(cfg.userInfoUrl!, {
            headers: {
              Authorization: `Bearer ${tokenJson.access_token}`,
              Accept: 'application/json',
            },
            signal: AbortSignal.timeout(10_000),
          });
          if (!infoResp.ok) {
            throw new Error(`Google userinfo lookup failed (${infoResp.status})`);
          }
          const gUser = (await infoResp.json()) as {
            sub?: string;
            email?: string;
            email_verified?: boolean;
            name?: string;
            picture?: string;
          };
          providerUserId = String(gUser.sub || '').trim();
          providerEmail = String(gUser.email || '').trim().toLowerCase();
          providerEmailVerified = Boolean(gUser.email_verified);
          providerDisplayName = String(gUser.name || '').trim();
          providerAvatarUrl = String(gUser.picture || '').trim();
        }

        // stateEntry comes from server-side map keyed by HMAC-verified nonce
        // codeql[js/user-controlled-bypass]
        if (stateEntry.intent === 'link' && stateEntry.userId) {
          const linkRes = await runPythonScript<{
            ok: boolean;
            identity?: Record<string, unknown>;
            error?: string;
            error_code?: string;
          }>('db_bridge.py', {
            action: 'auth_link_identity',
            payload: {
              user_id: stateEntry.userId,
              provider,
              provider_user_id: providerUserId,
              email: providerEmail,
              email_verified: providerEmailVerified,
              display_name: providerDisplayName,
              avatar_url: providerAvatarUrl,
            },
          });

          if (!linkRes.ok) {
            res
              .status(409)
              .type('html')
              .send(
                renderOAuthCallbackHtml(
                  targetOrigin,
                  {
                    type: 'OAUTH_AUTH_ERROR',
                    provider,
                    code: linkRes.error_code || 'LINK_FAILED',
                    error: linkRes.error || 'ไม่สามารถเชื่อมบัญชีภายนอกได้',
                  },
                  'ไม่สามารถเชื่อมบัญชีได้'
                )
              );
            return;
          }

          await runPythonScript('db_bridge.py', {
            action: 'log_audit',
            payload: {
              actor_id: stateEntry.userId,
              actor_email: providerEmail || stateEntry.userId,
              action: 'AUTH_IDENTITY_LINK',
              target: `${provider}:${providerUserId}`,
              outcome: 'SUCCESS',
            },
          });

          res
            .status(200)
            .type('html')
            .send(
              renderOAuthCallbackHtml(
                targetOrigin,
                {
                  type: 'OAUTH_LINK_SUCCESS',
                  provider,
                  identity: linkRes.identity,
                },
                `เชื่อมต่อบัญชี ${cfg.name} เรียบร้อยแล้ว`
              )
            );
          return;
        }

        const loginRes = await runPythonScript<{
          ok: boolean;
          action?: string;
          user?: AuthUser;
          error?: string;
          error_code?: string;
        }>('db_bridge.py', {
          action: 'auth_oauth_login_or_register',
          payload: {
            provider,
            provider_user_id: providerUserId,
            email: providerEmail,
            email_verified: providerEmailVerified,
            display_name: providerDisplayName,
            avatar_url: providerAvatarUrl,
          },
        });

        if (!loginRes.ok || !loginRes.user) {
          res
            .status(403)
            .type('html')
            .send(
              renderOAuthCallbackHtml(
                targetOrigin,
                {
                  type: 'OAUTH_AUTH_ERROR',
                  provider,
                  code: loginRes.error_code || 'OAUTH_REJECTED',
                  error: loginRes.error || 'ไม่สามารถเข้าสู่ระบบผ่านบัญชีภายนอกได้',
                },
                'ไม่สามารถเข้าสู่ระบบได้'
              )
            );
          return;
        }

        const sessionToken = signToken(loginRes.user);
        setSessionCookie(req, res, sessionToken);

        await runPythonScript('db_bridge.py', {
          action: 'log_audit',
          payload: {
            actor_id: loginRes.user.id,
            actor_email: loginRes.user.email,
            action: 'AUTH_OAUTH_LOGIN',
            target: `${provider}:${loginRes.action || 'login'}`,
            outcome: 'SUCCESS',
          },
        });

        res
          .status(200)
          .type('html')
          .send(
            renderOAuthCallbackHtml(
              targetOrigin,
              {
                type: 'OAUTH_AUTH_SUCCESS',
                provider,
                token: sessionToken,
                user: loginRes.user,
              },
              `เข้าสู่ระบบด้วย ${cfg.name} สำเร็จ`
            )
          );
      } catch (err) {
        res
          .status(500)
          .type('html')
          .send(
            renderOAuthCallbackHtml(
              targetOrigin,
              {
                type: 'OAUTH_AUTH_ERROR',
                provider,
                error: err instanceof Error ? err.message : 'OAuth authentication failed',
              },
              'การยืนยันตัวตนไม่สำเร็จ'
            )
          );
      }
    }
  );

  app.post('/api/auth/verification/resend', requireAuth, async (req: AuthedRequest, res: Response) => {
    const user = req.user!;
    if (user.email_verified) {
      res.json({ ok: true, alreadyVerified: true });
      return;
    }
    const verification = await issueAndSendVerificationEmail(req, user);
    await runPythonScript('db_bridge.py', {
      action: 'log_audit',
      payload: {
        actor_id: user.id,
        actor_email: user.email,
        action: 'AUTH_VERIFICATION_RESEND',
        target: user.id,
        outcome: verification.emailSent ? 'SENT' : verification.deliveryReason || 'NOT_SENT',
      },
    });
    res.json({ ok: true, alreadyVerified: false, verification });
  });

  app.post('/api/auth/verify-email', async (req: Request, res: Response) => {
    const rawToken = String(req.body?.token || '').trim();
    if (!rawToken || rawToken.length < 16 || rawToken.length > 512) {
      res.status(400).json({ error: 'โทเคนยืนยันอีเมลไม่ถูกต้อง' });
      return;
    }
    const tokenHash = crypto.createHash('sha256').update(rawToken).digest('hex');
    const verified = await runPythonScript<{
      ok: boolean;
      user?: AuthUser;
      error?: string;
    }>('db_bridge.py', {
      action: 'auth_consume_email_verify_token',
      payload: { token_hash: tokenHash },
    });
    if (!verified.ok || !verified.user) {
      res.status(400).json({ error: verified.error || 'ลิงก์ยืนยันอีเมลไม่ถูกต้องหรือหมดอายุแล้ว' });
      return;
    }
    await runPythonScript('db_bridge.py', {
      action: 'log_audit',
      payload: {
        actor_id: verified.user.id,
        actor_email: verified.user.email,
        action: 'AUTH_EMAIL_VERIFIED',
        target: verified.user.id,
        outcome: 'SUCCESS',
      },
    });
    res.json({ ok: true, user: verified.user });
  });

  app.post('/api/auth/forgot-password', async (req: Request, res: Response) => {
    const email = String(req.body?.email || '').trim().toLowerCase();
    if (!isValidEmail(email)) {
      res.status(400).json({ error: 'กรุณากรอกอีเมลให้ถูกต้อง' });
      return;
    }

    const found = await runPythonScript<{ ok: boolean; user: AuthUser | null }>('db_bridge.py', {
      action: 'auth_find_by_email',
      payload: { email },
    });
    let emailSent = false;
    let deliveryReason: string | null = null;
    if (found.ok && found.user) {
      const rawToken = crypto.randomBytes(32).toString('base64url');
      const tokenHash = crypto.createHash('sha256').update(rawToken).digest('hex');
      await runPythonScript('db_bridge.py', {
        action: 'auth_create_token',
        payload: {
          user_id: found.user.id,
          token_type: 'password_reset',
          token_hash: tokenHash,
          target_email: found.user.email,
          expires_at: new Date(Date.now() + 30 * 60 * 1000).toISOString().replace(/\.\d{3}Z$/, 'Z'),
        },
      });
      const resetUrl = `${resolvePublicBaseUrl(req)}/?reset_token=${encodeURIComponent(rawToken)}`;
      const safeResetUrl = escapeHtmlText(resetUrl);
      const delivery = await sendTransactionalEmail({
        to: found.user.email,
        subject: 'รีเซ็ตรหัสผ่านบัญชี ZYRQUEN ของคุณ',
        text: `คุณได้ร้องขอการรีเซ็ตรหัสผ่านบัญชี ZYRQUEN (ลิงก์มีอายุ 30 นาที):\n${resetUrl}\n`,
        html: `<div style="font-family:system-ui,sans-serif;max-width:520px;margin:0 auto;padding:24px;color:#0f172a;">
          <h2 style="margin:0 0 12px;">รีเซ็ตรหัสผ่าน ZYRQUEN</h2>
          <p>กดปุ่มด้านล่างเพื่อตั้งรหัสผ่านใหม่ (ลิงก์มีอายุ 30 นาที):</p>
          <p style="margin:24px 0;"><a href="${safeResetUrl}" style="display:inline-block;background:#2563eb;color:#ffffff;padding:12px 20px;border-radius:10px;text-decoration:none;font-weight:600;">ตั้งรหัสผ่านใหม่</a></p>
        </div>`,
      });
      emailSent = delivery.sent;
      deliveryReason = delivery.reason;
      await runPythonScript('db_bridge.py', {
        action: 'log_audit',
        payload: {
          actor_id: found.user.id,
          actor_email: found.user.email,
          action: 'AUTH_PASSWORD_RESET_REQUESTED',
          target: found.user.id,
          outcome: emailSent ? 'SENT' : deliveryReason || 'NOT_SENT',
        },
      });
    }

    res.json({
      ok: true,
      message: 'หากอีเมลนี้ลงทะเบียนอยู่ในระบบ เราได้ดำเนินการส่งคำแนะนำสำหรับรีเซ็ตรหัสผ่านแล้ว',
      emailProviderConfigured: Boolean(
        (process.env.RESEND_API_KEY || '').trim() && (process.env.EMAIL_FROM || '').trim()
      ),
      deliveryReason: emailSent ? null : deliveryReason,
    });
  });

  app.post('/api/auth/reset-password', async (req: Request, res: Response) => {
    const rawToken = String(req.body?.token || '').trim();
    const newPassword = String(req.body?.password || '');
    if (!rawToken || rawToken.length < 16 || rawToken.length > 512) {
      res.status(400).json({ error: 'โทเคนรีเซ็ตรหัสผ่านไม่ถูกต้อง' });
      return;
    }
    if (newPassword.length < 8 || newPassword.length > 256) {
      res.status(400).json({ error: 'รหัสผ่านใหม่ต้องมีความยาว 8–256 ตัวอักษร' });
      return;
    }
    const tokenHash = crypto.createHash('sha256').update(rawToken).digest('hex');
    const result = await runPythonScript<{ ok: boolean; user?: AuthUser; error?: string }>('db_bridge.py', {
      action: 'auth_consume_password_reset_token',
      payload: {
        token_hash: tokenHash,
        new_password_hash: hashPassword(newPassword),
      },
    });
    if (!result.ok || !result.user) {
      res.status(400).json({ error: result.error || 'ลิงก์รีเซ็ตรหัสผ่านไม่ถูกต้องหรือหมดอายุแล้ว' });
      return;
    }
    await runPythonScript('db_bridge.py', {
      action: 'log_audit',
      payload: {
        actor_id: result.user.id,
        actor_email: result.user.email,
        action: 'AUTH_PASSWORD_RESET_COMPLETED',
        target: result.user.id,
        outcome: 'SUCCESS',
      },
    });
    res.json({ ok: true });
  });

  app.get('/api/auth/identities', requireAuth, async (req: AuthedRequest, res: Response) => {
    const result = await runPythonScript<{
      ok: boolean;
      email: string;
      email_verified: boolean;
      email_verified_at: string | null;
      has_password: boolean;
      identities: Array<Record<string, unknown>>;
    }>('db_bridge.py', {
      action: 'auth_list_identities',
      payload: { user_id: req.user!.id },
    });
    res.json(result);
  });

  app.delete('/api/auth/identities/:provider', requireAuth, async (req: AuthedRequest, res: Response) => {
    const rawProvider = String(req.params.provider || '').toLowerCase();
    if (rawProvider !== 'github' && rawProvider !== 'google') {
      res.status(400).json({ error: 'Invalid provider' });
      return;
    }
    const result = await runPythonScript<{
      ok: boolean;
      error?: string;
      error_code?: string;
    }>('db_bridge.py', {
      action: 'auth_unlink_identity',
      payload: { user_id: req.user!.id, provider: rawProvider },
    });
    if (!result.ok) {
      const status =
        result.error_code === 'NOT_FOUND'
          ? 404
          : result.error_code === 'LOCKOUT_PREVENTED'
            ? 409
            : 400;
      res.status(status).json({ error: result.error || 'ไม่สามารถยกเลิกการเชื่อมต่อบัญชีได้' });
      return;
    }
    await runPythonScript('db_bridge.py', {
      action: 'log_audit',
      payload: {
        actor_id: req.user!.id,
        actor_email: req.user!.email,
        action: 'AUTH_IDENTITY_UNLINK',
        target: rawProvider,
        outcome: 'SUCCESS',
      },
    });
    res.json({ ok: true, provider: rawProvider });
  });

  app.post('/api/auth/password', requireAuth, async (req: AuthedRequest, res: Response) => {
    const currentPassword = String(req.body?.currentPassword || '');
    const newPassword = String(req.body?.newPassword || '');
    if (newPassword.length < 8 || newPassword.length > 256) {
      res.status(400).json({ error: 'รหัสผ่านใหม่ต้องมีความยาว 8–256 ตัวอักษร' });
      return;
    }
    const found = await runPythonScript<{
      ok: boolean;
      user: (AuthUser & { password_hash: string }) | null;
    }>('db_bridge.py', {
      action: 'auth_find_by_email',
      payload: { email: req.user!.email },
    });
    if (!found.user) {
      res.status(404).json({ error: 'Account not found' });
      return;
    }
    const alreadyHasPassword = Boolean(found.user.password_hash && found.user.password_hash.includes(':'));
    if (alreadyHasPassword) {
      if (!currentPassword || !verifyPassword(currentPassword, found.user.password_hash)) {
        res.status(401).json({ error: 'รหัสผ่านปัจจุบันไม่ถูกต้อง' });
        return;
      }
    }
    const updated = await runPythonScript<{ ok: boolean; error?: string }>('db_bridge.py', {
      action: 'auth_set_password',
      payload: {
        user_id: req.user!.id,
        new_password_hash: hashPassword(newPassword),
      },
    });
    if (!updated.ok) {
      res.status(400).json({ error: updated.error || 'อัปเดตรหัสผ่านไม่สำเร็จ' });
      return;
    }
    await runPythonScript('db_bridge.py', {
      action: 'log_audit',
      payload: {
        actor_id: req.user!.id,
        actor_email: req.user!.email,
        action: alreadyHasPassword ? 'AUTH_PASSWORD_CHANGED' : 'AUTH_PASSWORD_SET',
        target: req.user!.id,
        outcome: 'SUCCESS',
      },
    });
    res.json({ ok: true, has_password: true });
  });

  app.get('/api/home', requireAuth, async (req: AuthedRequest, res: Response) => {
    const summary = await runPythonScript('db_bridge.py', {
      action: 'home_summary',
      payload: { user_id: req.user!.id },
    });
    res.json(summary);
  });

  app.get('/api/conversations', requireAuth, async (req: AuthedRequest, res: Response) => {
    const data = await runPythonScript('db_bridge.py', {
      action: 'conv_list',
      payload: { user_id: req.user!.id },
    });
    res.json(data);
  });

  app.post('/api/conversations', requireAuth, async (req: AuthedRequest, res: Response) => {
    const title = String(req.body?.title || 'New Native Session').slice(0, 120);
    const mode = ['auto', 'math', 'knowledge', 'model', 'plan'].includes(req.body?.mode)
      ? req.body.mode
      : 'auto';
    const data = await runPythonScript('db_bridge.py', {
      action: 'conv_create',
      payload: { user_id: req.user!.id, title, mode },
    });
    res.status(201).json(data);
  });

  app.get('/api/conversations/:id', requireAuth, async (req: AuthedRequest, res: Response) => {
    const data = await runPythonScript<{ ok: boolean; error?: string }>('db_bridge.py', {
      action: 'conv_get',
      payload: { user_id: req.user!.id, conversation_id: req.params.id },
    });
    if (!data.ok) {
      res.status(404).json({ error: data.error || 'Conversation not found' });
      return;
    }
    res.json(data);
  });

  app.get('/api/conversations/:id/summary', requireAuth, async (req: AuthedRequest, res: Response) => {
    const data = await runPythonScript<{ ok: boolean; error?: string; summary?: Record<string, unknown> }>(
      'db_bridge.py',
      {
        action: 'conv_summary',
        payload: { user_id: req.user!.id, conversation_id: req.params.id },
      }
    );
    if (!data.ok) {
      res.status(404).json({ error: data.error || 'Conversation not found' });
      return;
    }
    res.json(data);
  });

  app.delete('/api/conversations/:id', requireAuth, async (req: AuthedRequest, res: Response) => {
    const data = await runPythonScript<{ ok: boolean }>('db_bridge.py', {
      action: 'conv_delete',
      payload: { user_id: req.user!.id, conversation_id: req.params.id },
    });
    if (!data.ok) {
      res.status(404).json({ error: 'Conversation not found' });
      return;
    }
    res.json({ ok: true });
  });

  app.post('/api/conversations/:id/messages', requireAuth, async (req: AuthedRequest, res: Response) => {
    const prompt = String(req.body?.content || '').trim();
    const attachment = String(req.body?.attachment || '').slice(0, 8000);
    const mode = ['auto', 'math', 'knowledge', 'model', 'plan'].includes(req.body?.mode)
      ? req.body.mode
      : 'auto';
    const rawModelVersion =
      req.body?.metadata?.modelVersion ||
      req.body?.metadata?.model_version ||
      req.body?.modelVariant ||
      'zyrquen-omega-v1';
    const modelVersion = String(rawModelVersion).trim().slice(0, 64) || 'zyrquen-omega-v1';

    if (!prompt && !attachment) {
      res.status(400).json({ error: 'Message content or attachment is required.' });
      return;
    }

    try {
      // Verify ownership before inference
      const convCheck = await runPythonScript<{ ok: boolean }>('db_bridge.py', {
        action: 'conv_get',
        payload: { user_id: req.user!.id, conversation_id: req.params.id },
      });
      if (!convCheck.ok) {
        res.status(404).json({ error: 'Conversation not found' });
        return;
      }

      const inference = await runPythonScript<{
        ok: boolean;
        error?: string;
        content?: string;
        status?: string;
        trace?: Record<string, unknown>;
      }>('zyrquen_core.py', {
        cmd: 'infer',
        payload: {
          prompt: prompt || 'Analyze attached context',
          mode,
          user_id: req.user!.id,
          conversation_id: req.params.id,
          attachment,
          model_version: modelVersion,
        },
      });

      if (!inference.ok || typeof inference.content !== 'string' || !inference.status) {
        res.status(502).json({
          error: inference.error || 'Python Native Core failed to return a valid inference response',
        });
        return;
      }
      if (inference.trace?.external_models_used !== false) {
        res.status(500).json({ error: 'Native integrity violation: external_models_used must be false' });
        return;
      }

      const userDisplay = attachment
        ? `${prompt || 'Attached snippet'}\n\n[Attachment: ${attachment.length} chars]`
        : prompt;

      const saved = await runPythonScript<{ ok: boolean; error?: string }>('db_bridge.py', {
        action: 'conv_save_exchange',
        payload: {
          user_id: req.user!.id,
          conversation_id: req.params.id,
          user_content: userDisplay,
          mode,
          assistant_content: inference.content,
          assistant_status: inference.status,
          trace: inference.trace,
        },
      });

      if (!saved.ok) {
        res.status(500).json({ error: saved.error || 'Failed to persist message' });
        return;
      }
      res.status(201).json(saved);
    } catch (err) {
      sendRouteError(res, err, 500, 'Native inference failed');
    }
  });

  app.post('/api/conversations/:id/stream', requireAuth, async (req: AuthedRequest, res: Response) => {
    const prompt = String(req.body?.content || '').trim();
    const attachment = String(req.body?.attachment || '').slice(0, 8000);
    const mode = ['auto', 'math', 'knowledge', 'model', 'plan'].includes(req.body?.mode)
      ? req.body.mode
      : 'auto';
    const rawModelVersion =
      req.body?.metadata?.modelVersion ||
      req.body?.metadata?.model_version ||
      req.body?.modelVariant ||
      'zyrquen-omega-v1';
    const modelVersion = String(rawModelVersion).trim().slice(0, 64) || 'zyrquen-omega-v1';

    if (!prompt && !attachment) {
      res.status(400).json({ error: 'Message content or attachment is required.' });
      return;
    }

    try {
      const convCheck = await runPythonScript<{ ok: boolean }>('db_bridge.py', {
        action: 'conv_get',
        payload: { user_id: req.user!.id, conversation_id: req.params.id },
      });
      if (!convCheck.ok) {
        res.status(404).json({ error: 'Conversation not found' });
        return;
      }

      const inference = await runPythonScript<{
        ok: boolean;
        error?: string;
        content?: string;
        status?: string;
        trace?: Record<string, unknown>;
      }>('zyrquen_core.py', {
        cmd: 'infer',
        payload: {
          prompt: prompt || 'Analyze attached context',
          mode,
          user_id: req.user!.id,
          conversation_id: req.params.id,
          attachment,
          model_version: modelVersion,
        },
      });

      if (!inference.ok || typeof inference.content !== 'string' || !inference.status) {
        res.status(502).json({
          error: inference.error || 'Python Native Core failed to return a valid inference response',
        });
        return;
      }
      if (inference.trace?.external_models_used !== false) {
        res.status(500).json({ error: 'Native integrity violation: external_models_used must be false' });
        return;
      }

      const userDisplay = attachment
        ? `${prompt || 'Attached snippet'}\n\n[Attachment: ${attachment.length} chars]`
        : prompt;

      const saved = await runPythonScript<{
        ok: boolean;
        error?: string;
        title?: string;
        user_message?: Record<string, unknown>;
        assistant_message?: Record<string, unknown>;
      }>('db_bridge.py', {
        action: 'conv_save_exchange',
        payload: {
          user_id: req.user!.id,
          conversation_id: req.params.id,
          user_content: userDisplay,
          mode,
          assistant_content: inference.content,
          assistant_status: inference.status,
          trace: inference.trace,
        },
      });

      if (!saved.ok) {
        res.status(500).json({ error: saved.error || 'Failed to persist message' });
        return;
      }

      res.setHeader('Content-Type', 'text/event-stream; charset=utf-8');
      res.setHeader('Cache-Control', 'no-cache, no-transform');
      res.setHeader('Connection', 'keep-alive');

      const writeEvent = (event: string, data: unknown) => {
        res.write(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`);
      };

      writeEvent('meta', {
        title: saved.title,
        modelVersion,
        user_message: saved.user_message,
      });

      const fullText = inference.content;
      const chunkSize = 48;
      for (let i = 0; i < fullText.length; i += chunkSize) {
        writeEvent('delta', { delta: fullText.slice(i, i + chunkSize) });
      }

      writeEvent('done', {
        title: saved.title,
        modelVersion,
        user_message: saved.user_message,
        assistant_message: saved.assistant_message,
      });
      res.end();
    } catch (err) {
      if (!res.headersSent) {
        sendRouteError(res, err, 500, 'Native streaming inference failed');
      } else {
        res.write(
          `event: error\ndata: ${JSON.stringify({ error: err instanceof Error ? err.message : 'Native streaming inference failed' })}\n\n`
        );
        res.end();
      }
    }
  });

  app.get('/api/knowledge', requireAuth, async (req: AuthedRequest, res: Response) => {
    const q = String(req.query.q || '').slice(0, 120);
    const data = await runPythonScript('db_bridge.py', {
      action: 'knowledge_list',
      payload: { q },
    });
    res.json(data);
  });

  app.post('/api/knowledge', requireAuth, async (req: AuthedRequest, res: Response) => {
    const subject = String(req.body?.subject || '').trim().slice(0, 120);
    const relation = String(req.body?.relation || '').trim().slice(0, 80);
    const object = String(req.body?.object || '').trim().slice(0, 200);
    if (!subject || !relation || !object) {
      res.status(400).json({ error: 'Subject, relation, and object are all required.' });
      return;
    }
    const created = await runPythonScript('db_bridge.py', {
      action: 'knowledge_create',
      payload: {
        subject,
        relation,
        object,
        user_id: req.user!.id,
        source: 'memory_studio',
      },
    });
    res.status(201).json(created);
  });

  app.delete('/api/knowledge/:id', requireAuth, async (req: AuthedRequest, res: Response) => {
    const deleted = await runPythonScript<{ ok: boolean }>('db_bridge.py', {
      action: 'knowledge_delete',
      payload: {
        triple_id: req.params.id,
        user_id: req.user!.id,
        is_admin: req.user!.role === 'admin',
      },
    });
    if (!deleted.ok) {
      res.status(404).json({ error: 'Triple not found or insufficient permission' });
      return;
    }
    res.json({ ok: true });
  });

  app.get('/api/workflows', requireAuth, async (req: AuthedRequest, res: Response) => {
    const data = await runPythonScript('db_bridge.py', {
      action: 'workflows_list',
      payload: {
        user_id: req.user!.id,
        is_admin: req.user!.role === 'admin',
      },
    });
    res.json(data);
  });

  app.get('/api/workflows/reasoning-traces', requireAuth, async (req: AuthedRequest, res: Response) => {
    const q = String(req.query.q || '').trim().slice(0, 120);
    const status = String(req.query.status || '').trim().slice(0, 32);
    const rawLimit = Number(req.query.limit ?? 40);
    const limit = Number.isFinite(rawLimit) ? Math.max(1, Math.min(100, Math.round(rawLimit))) : 40;
    const data = await runPythonScript('db_bridge.py', {
      action: 'reasoning_traces_list',
      payload: {
        user_id: req.user!.id,
        is_admin: req.user!.role === 'admin',
        q,
        status,
        limit,
      },
    });
    res.json(data);
  });

  type WorkflowLogRunRecord = {
    id: string;
    group_id?: string;
    status?: string;
    triggered_by?: string | null;
    summary?: string | null;
    stages_json?: string | null;
    created_at?: string | null;
    updated_at?: string | null;
  };

  const handleWorkflowLogs = async (req: AuthedRequest, res: Response) => {
    try {
      const activeOnly = String(req.query.active_only ?? 'true').toLowerCase() !== 'false';
      const runIdFilter = String(req.query.run_id ?? '').trim() || null;
      if (runIdFilter && !/^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/.test(runIdFilter)) {
        res.status(400).json({ error: 'Invalid workflow run_id identifier.' });
        return;
      }
      const rawLevel = String(req.query.level ?? '').trim().toUpperCase();
      if (rawLevel && !['ALL', 'INFO', 'WARN', 'ERROR'].includes(rawLevel)) {
        res.status(400).json({ error: 'Invalid log level filter (expected ALL, INFO, WARN, or ERROR).' });
        return;
      }
      const levelFilter = rawLevel && rawLevel !== 'ALL' ? rawLevel : null;
      const searchFilter = String(req.query.search ?? req.query.q ?? '').trim().toLowerCase();

      const rawLimit = Number(req.query.limit ?? 100);
      const limit = Number.isFinite(rawLimit) ? Math.max(1, Math.min(500, Math.round(rawLimit))) : 100;
      const isAdmin = req.user!.role === 'admin';
      const currentUid = req.user!.id;

      let explicitRun: WorkflowLogRunRecord | null = null;
      if (runIdFilter) {
        const lookup = await runPythonScript<{
          ok: boolean;
          run?: WorkflowLogRunRecord | null;
        }>('db_bridge.py', {
          action: 'workflow_get_run',
          payload: { run_id: runIdFilter },
        });
        explicitRun = lookup.run ?? null;
        if (!explicitRun) {
          res.status(404).json({ error: 'Workflow run not found' });
          return;
        }
        if (!isAdmin && explicitRun.triggered_by !== currentUid) {
          res.status(403).json({ error: 'Forbidden' });
          return;
        }
      }

      const data = await runPythonScript<{
        ok: boolean;
        runs?: WorkflowLogRunRecord[];
      }>('db_bridge.py', {
        action: 'workflows_list',
        payload: {
          user_id: currentUid,
          is_admin: isAdmin,
        },
      });

      const activeStatuses = new Set([
        'PENDING',
        'PENDING_APPROVAL',
        'RUNNING',
        'VERIFYING',
        'WAITING_APPROVAL',
        'WAITING_RESOURCE',
      ]);

      const levelFor = (st?: string | null): 'INFO' | 'WARN' | 'ERROR' => {
        const upper = String(st || '').toUpperCase();
        if (upper.includes('FAIL') || upper.includes('ERROR') || upper.includes('REJECT')) return 'ERROR';
        if (upper.includes('WAIT') || upper.includes('PENDING') || upper.includes('BLOCK') || upper.includes('CANCEL')) return 'WARN';
        return 'INFO';
      };

      const runs = (Array.isArray(data.runs) ? data.runs : []).filter(
        (r) => isAdmin || r.triggered_by === currentUid
      );
      const activeRuns = runs.filter((r) => activeStatuses.has(String(r.status || '').toUpperCase()));
      const targetRuns = explicitRun
        ? [explicitRun]
        : activeOnly
          ? activeRuns
          : runs.slice(0, 25);

      const items: Array<Record<string, unknown>> = [];
      for (const r of targetRuns) {
        const status = String(r.status || 'UNKNOWN');
        const workflowKey = String(r.group_id || 'workflow');
        const ts = r.updated_at || r.created_at || null;
        items.push({
          id: `run:${r.id}:${status}`,
          run_id: r.id,
          workflow_key: workflowKey,
          step_key: null,
          level: levelFor(status),
          event_type: `workflow.${status.toLowerCase()}`,
          status,
          actor_id: r.triggered_by || 'orchestrator',
          message: r.summary || `Workflow ${workflowKey} is ${status}`,
          details: null,
          timestamp: ts,
        });

        if (typeof r.stages_json === 'string' && r.stages_json.trim()) {
          try {
            const stages = JSON.parse(r.stages_json) as Array<Record<string, unknown>>;
            if (Array.isArray(stages)) {
              stages.forEach((stage, idx) => {
                const stepKey = String(stage.name || stage.step_key || stage.stage || `stage_${idx + 1}`);
                const stepStatus = String(stage.status || status);
                items.push({
                  id: `step:${r.id}:${stepKey}:${stepStatus}:${idx}`,
                  run_id: r.id,
                  workflow_key: workflowKey,
                  step_key: stepKey,
                  level: levelFor(stepStatus),
                  event_type: `step.${stepStatus.toLowerCase()}`,
                  status: stepStatus,
                  actor_id: r.triggered_by || 'orchestrator',
                  message: String(stage.detail || stage.summary || `${stepKey}: ${stepStatus}`),
                  details: null,
                  timestamp: String(stage.updated_at || stage.finished_at || stage.started_at || ts || ''),
                });
              });
            }
          } catch {
            // Ignore malformed stage JSON
          }
        }
      }

      if (targetRuns.length > 0) {
        const auditData = await runPythonScript<{
          ok: boolean;
          logs?: Array<{
            id: string;
            actor_id?: string | null;
            action?: string | null;
            target?: string | null;
            outcome?: string | null;
            workflow_key?: string | null;
            created_at?: string | null;
          }>;
        }>('db_bridge.py', {
          action: 'workflow_audit_logs',
          payload: {
            user_id: currentUid,
            is_admin: isAdmin,
            run_ids: targetRuns.map((r) => r.id),
            limit,
          },
        }).catch(() => ({ ok: false, logs: [] }));

        for (const audit of Array.isArray(auditData.logs) ? auditData.logs : []) {
          const outcome = String(audit.outcome || 'INFO');
          const actionLabel = String(audit.action || 'AUDIT');
          const workflowKey = String(audit.workflow_key || 'workflow');
          items.push({
            id: `audit:${audit.id}`,
            run_id: String(audit.target || ''),
            workflow_key: workflowKey,
            step_key: null,
            level: levelFor(outcome),
            event_type: `audit.${actionLabel.toLowerCase()}`,
            status: outcome,
            actor_id: audit.actor_id || 'system',
            message: `${actionLabel} (${workflowKey}) -> ${outcome}`,
            details: null,
            timestamp: audit.created_at ?? null,
          });
        }
      }

      const filteredItems = items.filter((entry) => {
        if (levelFilter && String(entry.level || '').toUpperCase() !== levelFilter) {
          return false;
        }
        if (searchFilter) {
          const haystack = [
            entry.message,
            entry.workflow_key,
            entry.step_key,
            entry.event_type,
            entry.status,
            entry.run_id,
          ]
            .map((v) => String(v || '').toLowerCase())
            .join(' ');
          if (!haystack.includes(searchFilter)) {
            return false;
          }
        }
        return true;
      });

      filteredItems.sort((a, b) => String(b.timestamp || '').localeCompare(String(a.timestamp || '')));

      res.json({
        items: filteredItems.slice(0, limit),
        active_runs: activeRuns.map((r) => ({
          id: r.id,
          workflow_key: String(r.group_id || 'workflow'),
          status: String(r.status || 'UNKNOWN'),
          started_at: r.created_at ?? null,
        })),
        active_only: activeOnly,
        polled_at: new Date().toISOString(),
      });
    } catch (err) {
      sendRouteError(res, err, 500, 'Unable to fetch workflow logs.');
    }
  };

  app.get('/api/workflows/logs', requireAuth, handleWorkflowLogs);
  app.get('/api/v1/workflows/logs', requireAuth, handleWorkflowLogs);

  app.post('/api/workflows/:groupId/run', requireAuth, async (req: AuthedRequest, res: Response) => {
    const datasetId = req.body?.datasetId ? String(req.body.datasetId) : null;
    const result = await runPythonScript<{ ok: boolean; run?: Record<string, unknown>; error?: string }>(
      'zyrquen_core.py',
      {
        cmd: 'run_workflow',
        payload: {
          group_id: req.params.groupId,
          user_id: req.user!.id,
          approved_by: null,
          dataset_id: datasetId,
        },
      }
    );
    if (!result.ok) {
      res.status(400).json({ error: result.error || 'Workflow run failed' });
      return;
    }
    await runPythonScript('db_bridge.py', {
      action: 'log_audit',
      payload: {
        actor_id: req.user!.id,
        actor_email: req.user!.email,
        action: `WORKFLOW_${req.params.groupId.toUpperCase()}`,
        target: String(result.run?.id || req.params.groupId),
        outcome: String(result.run?.status || 'UNKNOWN'),
      },
    });
    res.status(201).json(result);
  });

  app.get('/api/autonomous/missions', requireAuth, async (_req: AuthedRequest, res: Response) => {
    const data = await runPythonScript('db_bridge.py', {
      action: 'missions_list',
      payload: {},
    });
    res.json(data);
  });

  app.post('/api/autonomous/missions', requireAuth, async (req: AuthedRequest, res: Response) => {
    const goal = String(req.body?.goal || '').trim().slice(0, 400);
    if (!goal) {
      res.status(400).json({ error: 'Mission goal is required.' });
      return;
    }
    const enableResearch = (req.body?.enableResearch ?? req.body?.enable_research) !== false;
    const enableKnowledgeDev =
      (req.body?.enableKnowledgeDev ?? req.body?.enable_knowledge_dev) !== false;
    const enablePlanning = (req.body?.enablePlanning ?? req.body?.enable_planning) !== false;
    const enableExecution = (req.body?.enableExecution ?? req.body?.enable_execution) !== false;

    const result = await runPythonScript<{
      ok: boolean;
      error?: string;
      mission?: Record<string, unknown>;
    }>('zyrquen_core.py', {
      cmd: 'run_mission',
      payload: {
        goal,
        user_id: req.user!.id,
        user_role: req.user!.role,
        enable_research: enableResearch,
        enable_knowledge_dev: enableKnowledgeDev,
        enable_planning: enablePlanning,
        enable_execution: enableExecution,
      },
    });
    if (!result.ok || !result.mission) {
      res.status(400).json({ error: result.error || 'Autonomous mission failed' });
      return;
    }
    if (Number(result.mission.external_models_used ?? 0) !== 0) {
      res.status(500).json({ error: 'Native integrity violation: external_models_used must be 0' });
      return;
    }
    await runPythonScript('db_bridge.py', {
      action: 'log_audit',
      payload: {
        actor_id: req.user!.id,
        actor_email: req.user!.email,
        action: 'AUTONOMOUS_MISSION',
        target: String(result.mission.id || 'mission'),
        outcome: String(result.mission.status || 'UNKNOWN'),
      },
    });
    res.status(201).json(result);
  });

  app.get('/api/autonomous/missions/:id', requireAuth, async (req: AuthedRequest, res: Response) => {
    const missionId = String(req.params.id || '').trim().slice(0, 64);
    if (!missionId) {
      res.status(400).json({ error: 'Mission id is required.' });
      return;
    }
    const data = await runPythonScript<{ ok: boolean; error?: string }>('db_bridge.py', {
      action: 'mission_detail',
      payload: { mission_id: missionId },
    });
    if (!data.ok) {
      res.status(404).json({ error: data.error || 'Mission not found' });
      return;
    }
    res.json(data);
  });

  app.post('/api/autonomous/missions/:id/resume', requireAuth, async (req: AuthedRequest, res: Response) => {
    const missionId = String(req.params.id || '').trim().slice(0, 64);
    if (!missionId) {
      res.status(400).json({ error: 'Mission id is required.' });
      return;
    }
    const detail = await runPythonScript<{
      ok: boolean;
      mission?: { created_by?: string };
      error?: string;
    }>('db_bridge.py', {
      action: 'mission_detail',
      payload: { mission_id: missionId },
    });
    if (!detail.ok || !detail.mission) {
      res.status(404).json({ error: detail.error || 'Mission not found' });
      return;
    }
    if (detail.mission.created_by !== req.user!.id && req.user!.role !== 'admin') {
      res.status(403).json({ error: 'Insufficient permission to resume this mission' });
      return;
    }
    const result = await runPythonScript<{
      ok: boolean;
      error?: string;
      mission?: Record<string, unknown>;
    }>('zyrquen_core.py', {
      cmd: 'resume_mission',
      payload: {
        mission_id: missionId,
        approved_by: null,
      },
    });
    if (!result.ok || !result.mission) {
      res.status(400).json({ error: result.error || 'Unable to resume mission' });
      return;
    }
    await runPythonScript('db_bridge.py', {
      action: 'log_audit',
      payload: {
        actor_id: req.user!.id,
        actor_email: req.user!.email,
        action: 'AUTONOMOUS_MISSION_RESUME',
        target: missionId,
        outcome: String(result.mission.status || 'UNKNOWN'),
      },
    });
    res.json(result);
  });

  app.post('/api/autonomous/missions/:id/cancel', requireAuth, async (req: AuthedRequest, res: Response) => {
    const missionId = String(req.params.id || '').trim().slice(0, 64);
    if (!missionId) {
      res.status(400).json({ error: 'Mission id is required.' });
      return;
    }
    const detail = await runPythonScript<{
      ok: boolean;
      mission?: { created_by?: string };
      error?: string;
    }>('db_bridge.py', {
      action: 'mission_detail',
      payload: { mission_id: missionId },
    });
    if (!detail.ok || !detail.mission) {
      res.status(404).json({ error: detail.error || 'Mission not found' });
      return;
    }
    if (detail.mission.created_by !== req.user!.id && req.user!.role !== 'admin') {
      res.status(403).json({ error: 'Insufficient permission to cancel this mission' });
      return;
    }
    const result = await runPythonScript<{
      ok: boolean;
      error?: string;
      mission?: Record<string, unknown>;
    }>('zyrquen_core.py', {
      cmd: 'cancel_mission',
      payload: { mission_id: missionId },
    });
    if (!result.ok || !result.mission) {
      res.status(400).json({ error: result.error || 'Unable to cancel mission' });
      return;
    }
    await runPythonScript('db_bridge.py', {
      action: 'log_audit',
      payload: {
        actor_id: req.user!.id,
        actor_email: req.user!.email,
        action: 'AUTONOMOUS_MISSION_CANCEL',
        target: missionId,
        outcome: String(result.mission.status || 'CANCELLED'),
      },
    });
    res.json(result);
  });

  app.post(
    '/api/workflows/runs/:runId/decide',
    requireAuth,
    requireAdmin,
    async (req: AuthedRequest, res: Response) => {
      const rawDecision = req.body?.decision;
      if (rawDecision !== 'approve' && rawDecision !== 'reject') {
        res.status(400).json({
          ok: false,
          error: 'Decision must be either approve or reject.',
        });
        return;
      }
      const decision = rawDecision;
      const datasetId = req.body?.datasetId ? String(req.body.datasetId) : null;
      const result = await runPythonScript<{ ok: boolean; error?: string }>('db_bridge.py', {
        action: 'workflow_decide',
        payload: {
          run_id: req.params.runId,
          decision,
          admin_email: req.user!.email,
          admin_id: req.user!.id,
          admin_role: req.user!.role,
          dataset_id: datasetId,
        },
      });
      if (!result.ok) {
        res.status(400).json({ error: result.error || 'Decision failed' });
        return;
      }
      await runPythonScript('db_bridge.py', {
        action: 'log_audit',
        payload: {
          actor_id: req.user!.id,
          actor_email: req.user!.email,
          action: `APPROVAL_GATE_${decision.toUpperCase()}`,
          target: req.params.runId,
          outcome: 'RECORDED',
        },
      });
      res.json(result);
    }
  );

  app.get('/api/developer/overview', requireAuth, async (req: AuthedRequest, res: Response) => {
    const data = await runPythonScript('db_bridge.py', {
      action: 'dev_overview',
      payload: { user_id: req.user!.id },
    });
    res.json(data);
  });

  app.get('/api/developer/gpu-thermal', requireAuth, async (_req: AuthedRequest, res: Response) => {
    const status = await probeNvidiaThermalStatus();
    res.json(status);
  });

  app.get(
    '/api/developer/artifacts/:version/download',
    requireAuth,
    async (req: AuthedRequest, res: Response) => {
      const versionParam = String(req.params.version || '').trim();
      const kind = String(req.query.kind || '').trim().toLowerCase();
      if (!/^[A-Za-z0-9._-]{1,64}$/.test(versionParam)) {
        res.status(400).json({ error: 'Invalid model version identifier.' });
        return;
      }
      if (kind !== 'logs' && kind !== 'manifest') {
        res.status(400).json({ error: "Query parameter 'kind' must be 'logs' or 'manifest'." });
        return;
      }

      const result = await runPythonScript<{
        ok: boolean;
        status?: number;
        error?: string;
        filename?: string;
        content_type?: string;
        content?: string;
      }>('db_bridge.py', {
        action: 'dev_artifact_download',
        payload: { version: versionParam, kind },
      });

      if (!result.ok || typeof result.content !== 'string') {
        const statusCode = result.status === 400 || result.status === 404 ? result.status : 404;
        res.status(statusCode).json({ error: result.error || 'Training artifact not found.' });
        return;
      }

      const safeFilename = String(result.filename || `zyrquen-${versionParam}-${kind}.json`).replace(
        /[^A-Za-z0-9._-]/g,
        '_'
      );
      const fileSha256 = crypto.createHash('sha256').update(result.content, 'utf8').digest('hex');

      await runPythonScript('db_bridge.py', {
        action: 'log_audit',
        payload: {
          actor_id: req.user!.id,
          actor_email: req.user!.email,
          action: 'TRAINING_ARTIFACT_DOWNLOAD',
          target: `${versionParam}:${kind}`,
          outcome: `OK (${fileSha256.slice(0, 12)})`,
        },
      }).catch(() => null);

      res.setHeader('Content-Disposition', `attachment; filename="${safeFilename}"`);
      res.setHeader('X-Content-Type-Options', 'nosniff');
      res.setHeader('Cache-Control', 'no-store, no-cache, must-revalidate');
      res.setHeader('Pragma', 'no-cache');
      res.setHeader('X-Zyrquen-File-Sha256', fileSha256);
      res.setHeader('Content-Type', result.content_type || 'application/json; charset=utf-8');
      res.status(200).send(result.content);
    }
  );

  app.post('/api/developer/keys', requireAuth, async (req: AuthedRequest, res: Response) => {
    const name = String(req.body?.name || '').trim().slice(0, 64);
    const scopes = Array.isArray(req.body?.scopes)
      ? req.body.scopes.map(String).slice(0, 5)
      : ['infer:read'];
    if (name.length < 2) {
      res.status(400).json({ error: 'API key name must be at least 2 characters.' });
      return;
    }
    const rawSecret = `zyrq_${crypto.randomBytes(24).toString('hex')}`;
    const keyPrefix = rawSecret.slice(0, 12);
    const keyHash = crypto.createHash('sha256').update(rawSecret).digest('hex');

    const created = await runPythonScript<{ ok: boolean; key?: Record<string, unknown> }>('db_bridge.py', {
      action: 'dev_key_create',
      payload: {
        user_id: req.user!.id,
        name,
        key_prefix: keyPrefix,
        key_hash: keyHash,
        scopes,
        quota_daily: 1000,
      },
    });
    res.status(201).json({ ...created, plaintextKey: rawSecret });
  });

  app.delete('/api/developer/keys/:id', requireAuth, async (req: AuthedRequest, res: Response) => {
    const data = await runPythonScript<{ ok: boolean }>('db_bridge.py', {
      action: 'dev_key_revoke',
      payload: { key_id: req.params.id, user_id: req.user!.id },
    });
    if (!data.ok) {
      res.status(404).json({ error: 'API key not found' });
      return;
    }
    res.json({ ok: true });
  });

  app.post('/api/developer/keys/bulk-revoke', requireAuth, async (req: AuthedRequest, res: Response) => {
    const rawIds = Array.isArray(req.body?.ids) ? req.body.ids : null;
    if (!rawIds || rawIds.length === 0) {
      res.status(400).json({ error: 'กรุณาเลือก API Key อย่างน้อย 1 รายการ' });
      return;
    }
    const ids = Array.from(
      new Set(rawIds.map((id: unknown) => String(id || '').trim()).filter(Boolean))
    ).slice(0, 100);
    if (ids.length === 0) {
      res.status(400).json({ error: 'กรุณาเลือก API Key อย่างน้อย 1 รายการ' });
      return;
    }

    const data = await runPythonScript<{
      ok: boolean;
      revoked_ids?: string[];
      revoked_count?: number;
      error?: string;
    }>('db_bridge.py', {
      action: 'dev_key_bulk_revoke',
      payload: { key_ids: ids, user_id: req.user!.id },
    });

    if (!data.ok || !data.revoked_count) {
      res.status(404).json({ error: 'ไม่พบ API Key ที่ใช้งานอยู่ตามรายการที่เลือก' });
      return;
    }

    await runPythonScript('db_bridge.py', {
      action: 'log_audit',
      payload: {
        actor_id: req.user!.id,
        actor_email: req.user!.email,
        action: 'API_KEYS_BULK_REVOKE',
        target: `${data.revoked_count} keys`,
        outcome: 'SUCCESS',
        details_json: JSON.stringify({ revoked_ids: data.revoked_ids || [] }),
      },
    });

    res.json({
      ok: true,
      revokedIds: data.revoked_ids || [],
      revokedCount: data.revoked_count,
    });
  });

  app.post('/api/developer/datasets', requireAuth, async (req: AuthedRequest, res: Response) => {
    const name = String(req.body?.name || '').trim().slice(0, 80);
    const content = req.body?.content !== undefined ? String(req.body.content).slice(0, 1500000) : '';
    const splits =
      req.body?.splits && typeof req.body.splits === 'object' && !Array.isArray(req.body.splits)
        ? req.body.splits
        : undefined;
    const provenance = String(req.body?.provenance || 'developer_manual_corpus').trim().slice(0, 160);
    const sourceName = String(
      req.body?.sourceName || req.body?.source_name || provenance || 'developer_manual_corpus'
    )
      .trim()
      .slice(0, 120);
    const license = String(req.body?.license || 'INTERNAL_VERIFIED').trim().slice(0, 120);
    const format = String(req.body?.format || 'auto').trim().toLowerCase().slice(0, 24);
    const extractKg = req.body?.extractKg ?? req.body?.extract_kg ?? true;
    const redactPii = req.body?.redactPii ?? req.body?.redact_pii ?? true;
    const strictEntityIsolation =
      req.body?.strictEntityIsolation ?? req.body?.strict_entity_isolation ?? false;

    if (!name || (!content && !splits)) {
      res.status(400).json({ error: 'Dataset name and content (or splits) are required.' });
      return;
    }
    const result = await runPythonScript<{
      ok: boolean;
      dataset?: { id: string; name: string; total_records: number; status?: string; source_format?: string };
      kg_proposal?: { id: string; status: string; triple_count: number } | null;
      pii_redaction_summary?: {
        email: number;
        thai_id: number;
        card_number: number;
        phone: number;
        total_redacted: number;
      };
      error?: string;
    }>('zyrquen_core.py', {
      cmd: 'ingest_dataset',
      payload: {
        name,
        content,
        splits,
        provenance,
        source_name: sourceName,
        license,
        format,
        extract_kg: Boolean(extractKg),
        redact_pii: Boolean(redactPii),
        strict_entity_isolation: Boolean(strictEntityIsolation),
        user_id: req.user!.id,
      },
    });
    if (!result.ok) {
      res.status(400).json({ error: result.error || 'Dataset ingestion failed' });
      return;
    }
    const piiSummary = result.pii_redaction_summary;
    const totalPiiRedacted = Number(piiSummary?.total_redacted || 0);
    await runPythonScript('db_bridge.py', {
      action: 'log_audit',
      payload: {
        actor_id: req.user!.id,
        actor_email: req.user!.email,
        action: 'DATASET_INGEST',
        target: String(result.dataset?.id || name),
        outcome: `${String(result.dataset?.status || 'READY')} (${result.dataset?.total_records ?? 0} records)`,
        details: {
          pii_redacted: Boolean(redactPii),
          pii_redaction_summary: piiSummary || null,
          source_format: result.dataset?.source_format || format,
        },
      },
    });
    if (Boolean(redactPii) && totalPiiRedacted > 0) {
      await runPythonScript('db_bridge.py', {
        action: 'log_audit',
        payload: {
          actor_id: req.user!.id,
          actor_email: req.user!.email,
          action: 'PII_REDACTION',
          target: String(result.dataset?.id || name),
          outcome: `REDACTED_${totalPiiRedacted}_PII_ITEMS`,
          details: {
            event_category: 'pii_redaction',
            pii_redacted: true,
            total_redacted: totalPiiRedacted,
            categories: piiSummary,
            dataset_name: name,
          },
        },
      });
    }
    res.status(201).json(result);
  });

  app.get('/api/developer/datasets/:id/verify', requireAuth, async (req: AuthedRequest, res: Response) => {
    const datasetId = String(req.params.id || '').trim().slice(0, 64);
    if (!datasetId) {
      res.status(400).json({ error: 'Dataset ID is required.' });
      return;
    }
    const result = await runPythonScript<{ ok: boolean; verified?: boolean; error?: string }>(
      'zyrquen_core.py',
      {
        cmd: 'verify_dataset',
        payload: { dataset_id: datasetId },
      }
    );
    if (!result.ok && result.error === 'Dataset not found') {
      res.status(404).json({ error: result.error });
      return;
    }
    res.json(result);
  });

  app.get('/api/developer/kg-proposals', requireAuth, async (_req: AuthedRequest, res: Response) => {
    const data = await runPythonScript('db_bridge.py', {
      action: 'kg_proposals_list',
      payload: {},
    });
    res.json(data);
  });

  app.post('/api/developer/evaluate', requireAuth, async (req: AuthedRequest, res: Response) => {
    const suiteName = String(req.body?.suiteName || 'ZYRQUEN Scientific Benchmark v1').slice(0, 80);
    const result = await runPythonScript<{
      ok: boolean;
      evaluation?: Record<string, unknown>;
      error?: string;
    }>('zyrquen_core.py', {
      cmd: 'evaluate',
      payload: { user_id: req.user!.id, suite_name: suiteName },
    });
    if (!result.ok) {
      res.status(400).json({ error: result.error || 'Evaluation failed' });
      return;
    }
    await runPythonScript('db_bridge.py', {
      action: 'log_audit',
      payload: {
        actor_id: req.user!.id,
        actor_email: req.user!.email,
        action: 'SCIENTIFIC_EVALUATION',
        target: String(result.evaluation?.id || 'suite'),
        outcome: String(result.evaluation?.overall_status || 'UNKNOWN'),
      },
    });
    res.status(201).json(result);
  });

  app.post('/api/developer/curate-corpus', requireAuth, async (req: AuthedRequest, res: Response) => {
    const name = String(req.body?.name || 'verified-knowledge-corpus').trim().slice(0, 80) || 'verified-knowledge-corpus';
    const result = await runPythonScript<{ ok: boolean; error?: string; dataset?: Record<string, unknown> }>(
      'zyrquen_core.py',
      {
        cmd: 'curate_corpus',
        payload: { user_id: req.user!.id, name },
      }
    );
    if (!result.ok) {
      res.status(400).json({ error: result.error || 'Corpus curation failed' });
      return;
    }
    await runPythonScript('db_bridge.py', {
      action: 'log_audit',
      payload: {
        actor_id: req.user!.id,
        actor_email: req.user!.email,
        action: 'CORPUS_CURATED',
        target: String(result.dataset?.id || name),
        outcome: 'READY',
      },
    });
    res.status(201).json(result);
  });

  app.post('/api/developer/experiments', requireAuth, async (req: AuthedRequest, res: Response) => {
    const datasetId = req.body?.datasetId ? String(req.body.datasetId).trim().slice(0, 64) : null;
    const rawEpochs = Number(req.body?.epochs ?? 8);
    const epochs = Number.isFinite(rawEpochs) ? Math.max(2, Math.min(20, Math.round(rawEpochs))) : 8;
    const rawSeed = Number(req.body?.seed ?? 42);
    const seed = Number.isFinite(rawSeed) ? Math.round(rawSeed) : 42;
    const result = await runPythonScript<{
      ok: boolean;
      error?: string;
      experiment?: Record<string, unknown>;
      improved?: boolean;
    }>('zyrquen_core.py', {
      cmd: 'run_experiment',
      payload: {
        user_id: req.user!.id,
        dataset_id: datasetId,
        epochs,
        seed,
        require_baseline_and_approval: true,
      },
    });
    if (!result.ok) {
      res.status(400).json({ error: result.error || 'Neural experiment failed' });
      return;
    }
    await runPythonScript('db_bridge.py', {
      action: 'log_audit',
      payload: {
        actor_id: req.user!.id,
        actor_email: req.user!.email,
        action: 'NEURAL_EXPERIMENT_RUN',
        target: String(result.experiment?.id || 'experiment'),
        outcome: String(result.experiment?.approval_status || 'RECORDED'),
      },
    });
    res.status(201).json(result);
  });

  app.post('/api/developer/code-training/curate', requireAuth, async (req: AuthedRequest, res: Response) => {
    const name =
      String(req.body?.name || 'code-problem-solving-corpus').trim().slice(0, 80) ||
      'code-problem-solving-corpus';
    const extraTasks = Array.isArray(req.body?.extraTasks) ? req.body.extraTasks.slice(0, 25) : undefined;
    const result = await runPythonScript<{
      ok: boolean;
      error?: string;
      dataset?: Record<string, unknown>;
      code_verification?: Record<string, unknown>;
    }>('zyrquen_core.py', {
      cmd: 'curate_code_corpus',
      payload: {
        user_id: req.user!.id,
        name,
        extra_tasks: extraTasks,
      },
    });
    if (!result.ok) {
      res.status(400).json({ error: result.error || 'Code corpus curation failed' });
      return;
    }
    await runPythonScript('db_bridge.py', {
      action: 'log_audit',
      payload: {
        actor_id: req.user!.id,
        actor_email: req.user!.email,
        action: 'CODE_CORPUS_CURATED',
        target: String(result.dataset?.id || name),
        outcome: `VERIFIED_${String(result.code_verification?.verified_tasks ?? 0)}`,
      },
    });
    res.status(201).json(result);
  });

  app.post('/api/developer/code-training/experiment', requireAuth, async (req: AuthedRequest, res: Response) => {
    const datasetId = req.body?.datasetId ? String(req.body.datasetId).trim().slice(0, 64) : null;
    const rawEpochs = Number(req.body?.epochs ?? 3);
    const epochs = Number.isFinite(rawEpochs) ? Math.max(2, Math.min(8, Math.round(rawEpochs))) : 3;
    const rawSeed = Number(req.body?.seed ?? 42);
    const seed = Number.isFinite(rawSeed) ? Math.round(rawSeed) : 42;
    let result: {
      ok: boolean;
      status?: string;
      error?: string;
      run_id?: string;
      ticket_id?: string;
      expires_at?: string;
      binding?: Record<string, unknown>;
      message?: string;
    };
    try {
      result = await runPythonScript<typeof result>('zyrquen_core.py', {
        cmd: 'request_exp_b_training',
        payload: {
          authenticated_user_id: req.user!.id,
          dataset_id: datasetId,
          epochs,
          seed,
        },
      });
    } catch (err) {
      sendExpBBlocked(res, err);
      return;
    }
    if (!result.ok) {
      res.status(400).json(result);
      return;
    }
    await runPythonScript('db_bridge.py', {
      action: 'log_audit',
      payload: {
        actor_id: req.user!.id,
        actor_email: req.user!.email,
        action: 'EXP_B_TIER2_REQUESTED',
        target: String(result.run_id || ''),
        outcome: String(result.status || 'PENDING_APPROVAL'),
      },
    });
    res.status(201).json(result);
  });

  app.post('/api/developer/code-training/approval/:id/decide', codeTrainingApprovalRateLimit, requireAuth, async (req: AuthedRequest, res: Response) => {
    const rawDecision = String(req.body?.decision || '').toLowerCase();
    if (!['approve', 'reject'].includes(rawDecision)) {
      res.status(400).json({ ok: false, error: 'decision must be approve or reject' });
      return;
    }
    let result: { ok: boolean; error?: string; status?: string; ticket_id?: string };
    try {
      result = await runPythonScript<typeof result>('zyrquen_core.py', {
        cmd: 'decide_exp_b_approval',
        payload: {
          approval_id: String(req.params.id || '').trim().slice(0, 64),
          authenticated_user_id: req.user!.id,
          authenticated_role: req.user!.role,
          configured_owner_user_id: String(process.env.ZYRQUEN_PROJECT_OWNER_USER_ID || '').trim(),
          approve: rawDecision === 'approve',
          reason: String(req.body?.reason || '').trim().slice(0, 400),
        },
      });
    } catch (err) {
      sendExpBBlocked(res, err);
      return;
    }
    if (!result.ok) {
      res.status(403).json(result);
      return;
    }
    await runPythonScript('db_bridge.py', {
      action: 'log_audit',
      payload: {
        actor_id: req.user!.id,
        actor_email: req.user!.email,
        action: `EXP_B_TIER2_${rawDecision.toUpperCase()}`,
        target: String(result.ticket_id || req.params.id),
        outcome: String(result.status || rawDecision.toUpperCase()),
      },
    });
    res.json(result);
  });

  app.post('/api/developer/code-training/experiment/:runId/execute', codeTrainingApprovalRateLimit, requireAuth, codeTrainingExecutionRateLimit, async (req: AuthedRequest, res: Response) => {
    const approvalId = String(req.body?.approvalId || '').trim().slice(0, 64);
    if (!approvalId) {
      res.status(400).json({ ok: false, error: 'approvalId is required' });
      return;
    }
    let result: {
      ok: boolean;
      status?: string;
      error?: string;
      run_id?: string;
      experiment?: Record<string, unknown>;
      metrics?: Record<string, unknown>;
      recovery?: Record<string, unknown>;
    };
    try {
      result = await runPythonScript<typeof result>('zyrquen_core.py', {
        cmd: 'execute_exp_b_training',
        payload: {
          run_id: String(req.params.runId || '').trim().slice(0, 64),
          approval_id: approvalId,
          authenticated_user_id: req.user!.id,
          authenticated_role: req.user!.role,
        },
      });
    } catch (err) {
      sendExpBBlocked(res, err);
      return;
    }
    if (!result.ok) {
      res.status(400).json(result);
      return;
    }
    await runPythonScript('db_bridge.py', {
      action: 'log_audit',
      payload: {
        actor_id: req.user!.id,
        actor_email: req.user!.email,
        action: 'EXP_B_TIER2_EXECUTED',
        target: String(result.run_id || req.params.runId),
        outcome: String(result.status || 'UNKNOWN'),
      },
    });
    res.status(201).json(result);
  });

  app.post('/api/developer/code-training/evaluate', requireAuth, async (req: AuthedRequest, res: Response) => {
    const result = await runPythonScript<{
      ok: boolean;
      status?: string;
      error?: string;
      external_models_used?: boolean;
    }>('zyrquen_core.py', {
      cmd: 'evaluate_code_model',
      payload: {},
    });
    if (!result.ok) {
      res.status(400).json({ error: result.error || 'Code model evaluation failed' });
      return;
    }
    await runPythonScript('db_bridge.py', {
      action: 'log_audit',
      payload: {
        actor_id: req.user!.id,
        actor_email: req.user!.email,
        action: 'CODE_MODEL_EVALUATED',
        target: 'native_code_probe',
        outcome: String(result.status || 'UNKNOWN'),
      },
    });
    res.status(200).json(result);
  });

  app.post('/api/developer/real-only-training', requireAuth, requireAdmin, async (req: AuthedRequest, res: Response) => {
    const dataPath = String(req.body?.dataPath || '').trim().slice(0, 300);
    if (!dataPath) {
      res.status(400).json({ ok: false, status: 'BLOCKED', error: 'STOP: dataPath is required for real-only JSONL training.' });
      return;
    }
    const rawEpochs = Number(req.body?.epochs ?? 5);
    const epochs = Number.isFinite(rawEpochs) ? Math.max(1, Math.min(200, Math.round(rawEpochs))) : 5;
    const rawLr = Number(req.body?.lr ?? 0.05);
    const lr = Number.isFinite(rawLr) && rawLr > 0 && rawLr <= 1.0 ? rawLr : 0.05;
    const rawSeed = Number(req.body?.seed ?? 42);
    const seed = Number.isFinite(rawSeed) ? Math.round(rawSeed) : 42;
    const rawMinSamples = Number(req.body?.minSamples ?? 30);
    const minSamples = Number.isFinite(rawMinSamples) ? Math.max(30, Math.min(10000, Math.round(rawMinSamples))) : 30;

    const result = await runPythonScript<{
      ok: boolean;
      status?: string;
      error?: string;
      run_id?: string;
      approval?: string;
      external_models_used?: boolean;
    }>('zyrquen_core.py', {
      cmd: 'run_real_only_jsonl_training',
      payload: {
        user_id: req.user!.id,
        data_path: dataPath,
        epochs,
        lr,
        seed,
        min_samples: minSamples,
        sandbox_audit: Boolean(req.body?.sandboxAudit),
        require_sandbox_pass: Boolean(req.body?.requireSandboxPass),
      },
    });
    if (!result.ok) {
      res.status(400).json(result);
      return;
    }
    await runPythonScript('db_bridge.py', {
      action: 'log_audit',
      payload: {
        actor_id: req.user!.id,
        actor_email: req.user!.email,
        action: 'REAL_ONLY_JSONL_TRAINING',
        target: String(result.run_id || 'real-only-run'),
        outcome: String(result.approval || result.status || 'RECORDED'),
      },
    });
    res.status(201).json(result);
  });

  app.post('/api/developer/curriculum/synthesize', requireAuth, async (req: AuthedRequest, res: Response) => {
    const rawLimit = Number(req.body?.limit ?? 50);
    const limit = Number.isFinite(rawLimit) ? Math.max(1, Math.min(200, Math.round(rawLimit))) : 50;
    const heldoutPrompts = Array.isArray(req.body?.heldoutPrompts)
      ? req.body.heldoutPrompts.slice(0, 200).map((item: unknown) => String(item))
      : undefined;

    const result = await runPythonScript<{
      ok: boolean;
      error?: string;
      curriculum_count?: number;
      manifest_sha256?: string;
    }>('zyrquen_core.py', {
      cmd: 'synthesize_curriculum',
      payload: { limit, heldout_prompts: heldoutPrompts },
    });
    if (!result.ok) {
      res.status(400).json({ error: result.error || 'Curriculum synthesis failed' });
      return;
    }
    await runPythonScript('db_bridge.py', {
      action: 'log_audit',
      payload: {
        actor_id: req.user!.id,
        actor_email: req.user!.email,
        action: 'CURRICULUM_SYNTHESIZED',
        target: String(result.manifest_sha256 || 'curriculum').slice(0, 16),
        outcome: `ITEMS_${String(result.curriculum_count ?? 0)}`,
      },
    });
    res.status(201).json(result);
  });

  app.post('/api/developer/continual-learning/run', requireAuth, async (req: AuthedRequest, res: Response) => {
    const newTrainLines = Array.isArray(req.body?.newTrainLines)
      ? req.body.newTrainLines.slice(0, 200).map((s: unknown) => String(s))
      : undefined;
    const anchorLines = Array.isArray(req.body?.anchorLines)
      ? req.body.anchorLines.slice(0, 200).map((s: unknown) => String(s))
      : undefined;
    const rawEpochs = Number(req.body?.epochs ?? 6);
    const epochs = Number.isFinite(rawEpochs) ? Math.max(1, Math.min(20, Math.round(rawEpochs))) : 6;
    const rawReplay = Number(req.body?.replayRatio ?? 0.35);
    const replayRatio = Number.isFinite(rawReplay) ? Math.max(0, Math.min(1, rawReplay)) : 0.35;
    const rawLambda = Number(req.body?.anchorL2Lambda ?? 0.02);
    const anchorL2Lambda = Number.isFinite(rawLambda) ? Math.max(0, Math.min(1, rawLambda)) : 0.02;
    const rawSeed = Number(req.body?.seed ?? 42);
    const seed = Number.isFinite(rawSeed) ? Math.round(rawSeed) : 42;

    const result = await runPythonScript<{
      ok: boolean;
      error?: string;
      experiment?: Record<string, unknown>;
      catastrophic_forgetting_detected?: boolean;
    }>('zyrquen_core.py', {
      cmd: 'run_continual_round',
      payload: {
        user_id: req.user!.id,
        new_train_lines: newTrainLines,
        anchor_lines: anchorLines,
        epochs,
        replay_ratio: replayRatio,
        anchor_l2_lambda: anchorL2Lambda,
        seed,
      },
    });
    if (!result.ok) {
      res.status(400).json({ error: result.error || 'Continual learning round failed' });
      return;
    }
    await runPythonScript('db_bridge.py', {
      action: 'log_audit',
      payload: {
        actor_id: req.user!.id,
        actor_email: req.user!.email,
        action: 'CONTINUAL_LEARNING_ROUND',
        target: String(result.experiment?.id || 'continual'),
        outcome: String(result.experiment?.approval_status || 'RECORDED'),
      },
    });
    res.status(201).json(result);
  });

  const ALLOWED_BENCHMARK_MODELS = new Set([
    'zyrquen-omega-v1',
    'zyrquen-ast-pro',
    'zyrquen-kg-v2',
    'zyrquen-ngram-ckpt',
    'zyrquen-neural-v1',
  ]);

  app.post('/api/developer/benchmark', requireAuth, async (req: AuthedRequest, res: Response) => {
    const requestedModel = String(req.body?.modelVersion || 'zyrquen-omega-v1').trim();
    if (!ALLOWED_BENCHMARK_MODELS.has(requestedModel)) {
      res.status(400).json({ error: 'Unsupported modelVersion for native benchmark' });
      return;
    }

    try {
      if (process.env.ZYRQUEN_NODE_FALLBACK === '1') {
        throw new PythonBackendUnavailableError(
          'Node.js in-memory fallback is disabled; native capability benchmark requires Python 3.11+ Native Core.'
        );
      }

      let report: Record<string, unknown>;
      try {
        report = await new Promise<Record<string, unknown>>((resolve, reject) => {
          const pyCode = [
            'import json, sys',
            'from tests.benchmark_suite import run_capability_benchmark',
            'print(json.dumps(run_capability_benchmark(model_version=sys.argv[1], persist_baseline=True), ensure_ascii=False))',
          ].join('; ');
          const child = spawn(getPythonBin(), ['-c', pyCode, requestedModel], {
            cwd: __dirname,
            stdio: ['ignore', 'pipe', 'pipe'],
            env: {
              ...process.env,
              PYTHONPATH: path.resolve(__dirname, 'python_core'),
            },
          });

          let stdout = '';
          let stderr = '';
          const timer = setTimeout(() => {
            child.kill('SIGTERM');
            reject(new Error('Native capability benchmark timed out'));
          }, 60_000);

          child.stdout.on('data', (chunk: Buffer) => {
            stdout += chunk.toString('utf-8');
          });
          child.stderr.on('data', (chunk: Buffer) => {
            stderr += chunk.toString('utf-8');
          });
          child.on('error', (err) => {
            clearTimeout(timer);
            reject(err);
          });
          child.on('close', (code) => {
            clearTimeout(timer);
            if (code !== 0) {
              reject(new Error(stderr.trim() || `Benchmark exited with code ${code}`));
              return;
            }
            try {
              const parsed = JSON.parse(stdout.trim()) as Record<string, unknown>;
              resolve(parsed);
            } catch (err) {
              reject(new Error(`Invalid JSON from benchmark_suite.py: ${(err as Error).message}`));
            }
          });
        });
      } catch (spawnErr) {
        if (isWorkerUnavailableError(spawnErr)) {
          throw new PythonBackendUnavailableError(
            'Native capability benchmark requires Python 3.11+ Native Core (unavailable).'
          );
        }
        throw spawnErr;
      }

      const summary = (report.summary || {}) as Record<string, unknown>;
      await runPythonScript('db_bridge.py', {
        action: 'log_audit',
        payload: {
          actor_id: req.user!.id,
          actor_email: req.user!.email,
          action: 'CAPABILITY_BENCHMARK_RUN',
          target: requestedModel,
          outcome: `${String(summary.passed ?? 0)}/${String(summary.total_cases ?? 0)}`,
        },
      });

      res.status(200).json({
        ok: true,
        executed_at: new Date().toISOString(),
        report,
      });
    } catch (err) {
      sendRouteError(res, err, 500, 'Native capability benchmark failed');
    }
  });

  app.get('/api/developer/tools', requireAuth, async (req: AuthedRequest, res: Response) => {
    const data = await runPythonScript('db_bridge.py', {
      action: 'tools_overview',
      payload: { user_id: req.user!.id },
    });
    res.json(data);
  });

  app.post('/api/developer/workspace-files', requireAuth, async (req: AuthedRequest, res: Response) => {
    const filename = String(req.body?.filename || '').trim().slice(0, 96);
    const content = String(req.body?.content || '').slice(0, 50000);
    if (!filename || !content) {
      res.status(400).json({ error: 'Filename and content are required.' });
      return;
    }
    const result = await runPythonScript<{ ok: boolean; error?: string; file?: Record<string, unknown> }>(
      'db_bridge.py',
      {
        action: 'tools_upload_file',
        payload: { filename, content },
      }
    );
    if (!result.ok) {
      res.status(400).json({ error: result.error || 'Failed to save workspace file' });
      return;
    }
    res.status(201).json(result);
  });

  app.post(
    '/api/developer/tools/:toolId/invoke',
    requireAuth,
    async (req: AuthedRequest, res: Response) => {
      const toolId = String(req.params.toolId || '').trim();
      const input =
        req.body?.input && typeof req.body.input === 'object' ? req.body.input : {};
      const result = await runPythonScript<{
        ok: boolean;
        status?: string;
        error?: string;
        invocation?: Record<string, unknown>;
      }>('db_bridge.py', {
        action: 'tools_invoke',
        payload: {
          tool_id: toolId,
          input,
          user_id: req.user!.id,
          conversation_id: req.body?.conversationId ? String(req.body.conversationId) : null,
        },
      });
      if (!result.ok) {
        res.status(400).json({ error: result.error || 'Tool invocation failed' });
        return;
      }
      await runPythonScript('db_bridge.py', {
        action: 'log_audit',
        payload: {
          actor_id: req.user!.id,
          actor_email: req.user!.email,
          action: `TOOL_INVOKE_${toolId.toUpperCase()}`,
          target: String(result.invocation?.id || toolId),
          outcome: String(result.status || 'UNKNOWN'),
        },
      });
      res.status(201).json(result);
    }
  );

  // --- ZYRQUEN Native Tool Center & Background Support Systems API ---
  app.get('/api/tool-center', requireAuth, async (req: AuthedRequest, res: Response) => {
    const data = await runPythonScript('db_bridge.py', {
      action: 'tool_center_overview',
      payload: { user_id: req.user!.id, user_role: req.user!.role },
    });
    res.json(data);
  });

  app.post('/api/tool-center/resolve', requireAuth, async (req: AuthedRequest, res: Response) => {
    const goal = String(req.body?.goal || '').trim().slice(0, 600);
    if (!goal) {
      res.status(400).json({ error: 'goal is required.' });
      return;
    }
    const data = await runPythonScript('db_bridge.py', {
      action: 'tool_center_resolve',
      payload: { goal, user_role: req.user!.role },
    });
    res.json(data);
  });

  app.post('/api/tool-center/execute', requireAuth, async (req: AuthedRequest, res: Response) => {
    try {
      const capabilityId = String(req.body?.capabilityId || req.body?.capability_id || '').trim().slice(0, 120);
      if (!capabilityId) {
        res.status(400).json({ error: 'capabilityId is required.' });
        return;
      }
      const input = req.body?.input && typeof req.body.input === 'object' ? req.body.input : {};
      const result = await runPythonScript<{
        ok: boolean;
        status?: string;
        error?: string;
      }>('db_bridge.py', {
        action: 'tool_center_execute',
        payload: {
          capability_id: capabilityId,
          input,
          user_id: req.user!.id,
          user_role: req.user!.role,
          project_id: req.body?.projectId ? String(req.body.projectId).slice(0, 64) : null,
          conversation_id: req.body?.conversationId ? String(req.body.conversationId).slice(0, 64) : null,
        },
      });
      if (result.status === 'BLOCKED') {
        res.status(403).json(result);
        return;
      }
      if (!result.ok) {
        res.status(400).json(result);
        return;
      }
      res.status(result.status === 'PENDING_APPROVAL' ? 202 : 201).json(result);
    } catch (err) {
      if (err instanceof PythonBackendUnavailableError) {
        sendRouteError(res, err, 503, err.message);
        return;
      }
      res.status(500).json({
        ok: false,
        status: 'FAILED',
        error: err instanceof Error ? err.message : 'Tool execution failed.',
      });
    }
  });

  // --- Multi-file Persistent App Builder API (backed by Python Tool Center Sandbox) ---
  app.get('/api/app-builder/workspaces', requireAuth, async (req: AuthedRequest, res: Response) => {
    try {
      const result = await runPythonScript<{
        ok: boolean;
        status?: string;
        error?: string;
        output?: Record<string, unknown>;
      }>('db_bridge.py', {
        action: 'tool_center_execute',
        payload: {
          capability_id: 'development.workspace_history',
          input: { action: 'list_workspaces' },
          user_id: req.user!.id,
          user_role: req.user!.role,
        },
      });
      if (result.status === 'BLOCKED') {
        res.status(403).json(result);
        return;
      }
      if (!result.ok) {
        res.status(400).json(result);
        return;
      }
      res.json(result);
    } catch (err) {
      if (err instanceof PythonBackendUnavailableError) {
        sendRouteError(res, err, 503, err.message);
        return;
      }
      res.status(500).json({
        ok: false,
        status: 'FAILED',
        error: err instanceof Error ? err.message : 'Unable to list app builder workspaces.',
      });
    }
  });

  app.post('/api/app-builder/build', requireAuth, async (req: AuthedRequest, res: Response) => {
    try {
      const workspace = String(req.body?.workspace || '').trim().slice(0, 64);
      if (!workspace) {
        res.status(400).json({ ok: false, error: 'workspace is required.' });
        return;
      }
      const rawBody = (req.body && typeof req.body === 'object' ? req.body : {}) as Record<string, unknown>;
      const inputPayload: Record<string, unknown> = {
        workspace,
        goal: String(rawBody.goal || '').trim().slice(0, 500),
        app_name: String(rawBody.appName ?? rawBody.app_name ?? workspace).trim().slice(0, 64),
        blueprint: String(rawBody.blueprint || 'auto').trim().slice(0, 48),
        mode: String(rawBody.mode || 'upsert').trim().slice(0, 24),
        auto_repair: rawBody.autoRepair ?? rawBody.auto_repair ?? true,
        max_repair_rounds: Number(rawBody.maxRepairRounds ?? rawBody.max_repair_rounds ?? 2),
        rollback_on_failure: rawBody.rollbackOnFailure ?? rawBody.rollback_on_failure ?? true,
      };
      if (rawBody.files && typeof rawBody.files === 'object' && !Array.isArray(rawBody.files)) {
        inputPayload.files = rawBody.files;
      }
      if (rawBody.patches && typeof rawBody.patches === 'object' && !Array.isArray(rawBody.patches)) {
        inputPayload.patches = rawBody.patches;
      }
      const deleteFiles = rawBody.deleteFiles ?? rawBody.delete_files;
      if (Array.isArray(deleteFiles) && deleteFiles.length > 0) {
        inputPayload.delete_files = deleteFiles.map((item) => String(item));
      }

      const result = await runPythonScript<{
        ok: boolean;
        status?: string;
        error?: string;
      }>('db_bridge.py', {
        action: 'tool_center_execute',
        payload: {
          capability_id: 'development.app_builder',
          input: inputPayload,
          user_id: req.user!.id,
          user_role: req.user!.role,
          project_id: rawBody.projectId ? String(rawBody.projectId).slice(0, 64) : null,
          conversation_id: rawBody.conversationId ? String(rawBody.conversationId).slice(0, 64) : null,
        },
      });
      if (result.status === 'BLOCKED') {
        res.status(403).json(result);
        return;
      }
      if (!result.ok) {
        res.status(400).json(result);
        return;
      }
      res.status(201).json(result);
    } catch (err) {
      if (err instanceof PythonBackendUnavailableError) {
        sendRouteError(res, err, 503, err.message);
        return;
      }
      res.status(500).json({
        ok: false,
        status: 'FAILED',
        error: err instanceof Error ? err.message : 'App builder execution failed.',
      });
    }
  });

  app.post('/api/app-builder/verify', requireAuth, async (req: AuthedRequest, res: Response) => {
    try {
      const workspace = String(req.body?.workspace || '').trim().slice(0, 64);
      if (!workspace) {
        res.status(400).json({ ok: false, error: 'workspace is required.' });
        return;
      }
      const rawBody = (req.body && typeof req.body === 'object' ? req.body : {}) as Record<string, unknown>;
      const result = await runPythonScript<{
        ok: boolean;
        status?: string;
        error?: string;
      }>('db_bridge.py', {
        action: 'tool_center_execute',
        payload: {
          capability_id: 'development.real_build_runner',
          input: {
            workspace,
            run_lint: rawBody.runLint ?? rawBody.run_lint ?? true,
            run_tests: rawBody.runTests ?? rawBody.run_tests ?? true,
            timeout_s: Number(rawBody.timeoutS ?? rawBody.timeout_s ?? 8),
          },
          user_id: req.user!.id,
          user_role: req.user!.role,
        },
      });
      if (result.status === 'BLOCKED') {
        res.status(403).json(result);
        return;
      }
      if (!result.ok) {
        res.status(400).json(result);
        return;
      }
      res.status(200).json(result);
    } catch (err) {
      if (err instanceof PythonBackendUnavailableError) {
        sendRouteError(res, err, 503, err.message);
        return;
      }
      res.status(500).json({
        ok: false,
        status: 'FAILED',
        error: err instanceof Error ? err.message : 'App verification failed.',
      });
    }
  });

  app.post('/api/app-builder/history', requireAuth, async (req: AuthedRequest, res: Response) => {
    try {
      const rawBody = (req.body && typeof req.body === 'object' ? req.body : {}) as Record<string, unknown>;
      const action = String(rawBody.action || 'list').trim().toLowerCase();
      const workspace = String(rawBody.workspace || '').trim().slice(0, 64);
      if (action !== 'list_workspaces' && !workspace) {
        res.status(400).json({ ok: false, error: 'workspace is required.' });
        return;
      }
      const inputPayload: Record<string, unknown> = { action };
      if (workspace) inputPayload.workspace = workspace;
      if (rawBody.snapshotId ?? rawBody.snapshot_id) {
        inputPayload.snapshot_id = String(rawBody.snapshotId ?? rawBody.snapshot_id);
      }
      if (rawBody.baseSnapshotId ?? rawBody.base_snapshot_id) {
        inputPayload.base_snapshot_id = String(rawBody.baseSnapshotId ?? rawBody.base_snapshot_id);
      }
      if (rawBody.filePath ?? rawBody.file_path) {
        inputPayload.file_path = String(rawBody.filePath ?? rawBody.file_path);
      }
      if (rawBody.label) {
        inputPayload.label = String(rawBody.label).slice(0, 140);
      }

      const result = await runPythonScript<{
        ok: boolean;
        status?: string;
        error?: string;
      }>('db_bridge.py', {
        action: 'tool_center_execute',
        payload: {
          capability_id: 'development.workspace_history',
          input: inputPayload,
          user_id: req.user!.id,
          user_role: req.user!.role,
        },
      });
      if (result.status === 'BLOCKED') {
        res.status(403).json(result);
        return;
      }
      if (!result.ok) {
        res.status(400).json(result);
        return;
      }
      res.status(200).json(result);
    } catch (err) {
      if (err instanceof PythonBackendUnavailableError) {
        sendRouteError(res, err, 503, err.message);
        return;
      }
      res.status(500).json({
        ok: false,
        status: 'FAILED',
        error: err instanceof Error ? err.message : 'Workspace history operation failed.',
      });
    }
  });

  app.post('/api/tool-center/orchestrate', requireAuth, async (req: AuthedRequest, res: Response) => {
    const goal = String(req.body?.goal || '').trim().slice(0, 600);
    const steps = Array.isArray(req.body?.steps) ? req.body.steps : null;
    if (!goal || !steps || steps.length === 0) {
      res.status(400).json({ error: 'goal and non-empty steps array are required.' });
      return;
    }
    const result = await runPythonScript<{
      ok: boolean;
      status?: string;
      error_code?: string;
      error?: string;
    }>('db_bridge.py', {
      action: 'tool_center_orchestrate',
      payload: {
        goal,
        steps,
        user_id: req.user!.id,
        user_role: req.user!.role,
        shared_context: req.body?.sharedContext && typeof req.body.sharedContext === 'object' ? req.body.sharedContext : null,
        idempotency_scope: req.body?.idempotencyScope ? String(req.body.idempotencyScope).slice(0, 80) : null,
        enable_parallel: req.body?.enableParallel !== false,
      },
    });
    if (result.error_code === 'PERMISSION_BLOCKED') {
      res.status(403).json(result);
      return;
    }
    if (!result.ok && result.status !== 'PARTIAL_SUCCESS') {
      res.status(400).json(result);
      return;
    }
    res.status(200).json(result);
  });

  // Chat is the commander: one natural-language goal -> plan -> real
  // Tool Center execution -> evidence. Approval-required steps are held
  // back unless the user explicitly approved in chat.
  app.post('/api/tool-center/command', toolCenterCommandRateLimit, requireAuth, async (req: AuthedRequest, res: Response) => {
    const goal = String(req.body?.goal || '').trim().slice(0, 600);
    if (!goal) {
      res.status(400).json({ error: 'goal is required.' });
      return;
    }
    const result = await runPythonScript<{ ok: boolean; status?: string }>('db_bridge.py', {
      action: 'tool_center_command',
      payload: {
        goal,
        user_id: req.user!.id,
        user_role: req.user!.role,
        approved: req.body?.approved === true,
        shared_input: req.body?.sharedInput && typeof req.body.sharedInput === 'object' ? req.body.sharedInput : null,
      },
    });
    res.status(result.ok || result.status === 'NEEDS_APPROVAL' ? 200 : 400).json(result);
  });

  app.post('/api/tool-center/verify', requireAuth, async (req: AuthedRequest, res: Response) => {
    const toolkitId = req.body?.toolkitId ? String(req.body.toolkitId).trim().slice(0, 64) : '';
    const result = await runPythonScript<{ ok: boolean; error?: string }>('db_bridge.py', {
      action: 'tool_center_verify',
      payload: { toolkit_id: toolkitId || null },
    });
    if (!result.ok) {
      res.status(400).json(result);
      return;
    }
    res.json(result);
  });

  app.post(
    '/api/tool-center/self-improve',
    requireAuth,
    requireAdmin,
    async (req: AuthedRequest, res: Response) => {
      const sandboxProbeCode =
        typeof req.body?.sandboxProbeCode === 'string'
          ? req.body.sandboxProbeCode.slice(0, 12000)
          : undefined;
      const result = await runPythonScript<{ ok: boolean; error?: string }>('db_bridge.py', {
        action: 'tool_center_self_improve',
        payload: {
          user_id: req.user!.id,
          sandbox_probe_code: sandboxProbeCode,
        },
      });
      if (!result.ok) {
        res.status(400).json(result);
        return;
      }
      res.status(201).json(result);
    }
  );

  app.post(
    '/api/tool-center/engineering/benchmark',
    requireAuth,
    async (_req: AuthedRequest, res: Response) => {
      const result = await runPythonScript<{ ok: boolean; error?: string }>('db_bridge.py', {
        action: 'tool_center_engineering_benchmark',
        payload: {},
      });
      if (!result.ok) {
        res.status(400).json(result);
        return;
      }
      res.json(result);
    }
  );

  app.get('/api/intelligence-workflow/overview', requireAuth, async (_req: AuthedRequest, res: Response) => {
    const extStatus = getGeminiExternalRuntimeStatus();
    const result = await runPythonScript<{ ok: boolean; error?: string }>('db_bridge.py', {
      action: 'iw_overview',
      payload: { external_runtime_status: extStatus },
    });
    res.json(result);
  });

  app.get('/api/intelligence-workflow/runs/:id', requireAuth, async (req: AuthedRequest, res: Response) => {
    const result = await runPythonScript<{ ok: boolean; run?: unknown; error?: string }>('db_bridge.py', {
      action: 'iw_get_run',
      payload: { run_id: req.params.id },
    });
    if (!result.ok || !result.run) {
      res.status(404).json({ ok: false, error: result.error || 'Workflow run not found.' });
      return;
    }
    res.json(result);
  });

  app.post('/api/intelligence-workflow/commands', requireAuth, async (req: AuthedRequest, res: Response) => {
    const body = (req.body && typeof req.body === 'object' ? req.body : {}) as Record<string, unknown>;
    const command = String(body.command || '').trim().slice(0, 2000);
    if (!command) {
      res.status(400).json({ ok: false, status: 'BLOCKED', error: 'command is required.' });
      return;
    }
    const useExternalAdvisory = Boolean(body.useExternalAdvisory ?? body.use_external_advisory ?? false);
    const extStatus = await invokeGeminiExternalAdvisory(command, useExternalAdvisory);
    const rawRepoPath = body.repoPath ?? body.repo_path;
    const rawVerifyTests = body.repoVerifyTests ?? body.repo_verify_tests ?? body.testPaths ?? body.test_paths;
    const clientHashAttempted = Boolean(
      body.diffSha256 ?? body.diff_sha256 ?? body.evidenceSha256 ?? body.evidence_sha256 ?? body.manifestSha256 ?? body.manifest_sha256 ?? body.evidenceManifest ?? body.evidence_manifest
    );
    const result = await runPythonScript<{ ok: boolean; status?: string; error?: string; run?: unknown }>(
      'db_bridge.py',
      {
        action: 'iw_submit_command',
        payload: {
          command,
          mode: String(body.mode || 'auto').slice(0, 32),
          permission_policy: String(body.permissionPolicy ?? body.permission_policy ?? 'approval_required').slice(0, 32),
          target_path: String(body.targetPath ?? body.target_path ?? (rawRepoPath ? '.' : 'python_core')).slice(0, 200),
          repo_path: typeof rawRepoPath === 'string' && rawRepoPath.trim() ? rawRepoPath.trim().slice(0, 500) : undefined,
          repo_verify_tests: Array.isArray(rawVerifyTests) ? rawVerifyTests.slice(0, 50) : undefined,
          repo_edits: (body.repoEdits ?? body.repo_edits) && typeof (body.repoEdits ?? body.repo_edits) === 'object' ? (body.repoEdits ?? body.repo_edits) : undefined,
          workspace: String(body.workspace || 'default').slice(0, 64),
          sandbox_files: body.sandboxFiles ?? body.sandbox_files ?? null,
          candidate_edits: body.candidateEdits ?? body.candidate_edits ?? null,
          apply_repair: Boolean(body.applyRepair ?? body.apply_repair ?? false),
          stderr: typeof body.stderr === 'string' ? body.stderr.slice(0, 8000) : undefined,
          skip_verify: Boolean(body.skipVerify ?? body.skip_verify ?? false),
          client_hash_attempted: clientHashAttempted,
          user_id: req.user!.id,
          user_role: req.user!.role,
          external_runtime_status: extStatus,
        },
      }
    );
    if (!result.ok) {
      res.status(result.status === 'BLOCKED' ? 403 : 400).json(result);
      return;
    }
    if (extStatus.used) {
      await runPythonScript('db_bridge.py', {
        action: 'log_audit',
        payload: {
          actor_id: req.user!.id,
          actor_email: req.user!.email,
          action: 'EXTERNAL_RUNTIME_ADVISORY_USED',
          target: String((result.run as { id?: string } | undefined)?.id || 'run'),
          outcome: 'ADVISORY_PROVENANCE_RECORDED',
        },
      });
    }
    res.status(201).json(result);
  });

  app.post('/api/intelligence-workflow/repo-repair', requireAuth, async (req: AuthedRequest, res: Response) => {
    const body = (req.body && typeof req.body === 'object' ? req.body : {}) as Record<string, unknown>;
    const repoPath = String(body.repoPath ?? body.repo_path ?? '').trim().slice(0, 500);
    const command = String(body.command || '').trim().slice(0, 2000);
    if (!repoPath) {
      res.status(400).json({ ok: false, status: 'BLOCKED', reason: 'INVALID_REPOSITORY', error: 'repoPath is required.' });
      return;
    }
    if (!command) {
      res.status(400).json({ ok: false, status: 'BLOCKED', error: 'command is required.' });
      return;
    }
    const rawVerifyTests = body.repoVerifyTests ?? body.repo_verify_tests ?? body.testPaths ?? body.test_paths;
    const useExternalAdvisory = Boolean(body.useExternalAdvisory ?? body.use_external_advisory ?? false);
    const extStatus = await invokeGeminiExternalAdvisory(command, useExternalAdvisory);
    const clientHashAttempted = Boolean(
      body.diffSha256 ?? body.diff_sha256 ?? body.evidenceSha256 ?? body.evidence_sha256 ?? body.manifestSha256 ?? body.manifest_sha256 ?? body.evidenceManifest ?? body.evidence_manifest
    );
    const result = await runPythonScript<{ ok: boolean; status?: string; reason?: string; error?: string; run?: unknown }>(
      'db_bridge.py',
      {
        action: 'iw_submit_command',
        payload: {
          command,
          mode: String(body.mode || 'auto').slice(0, 32),
          permission_policy: String(body.permissionPolicy ?? body.permission_policy ?? 'approval_required').slice(0, 32),
          target_path: String(body.targetPath ?? body.target_path ?? '.').slice(0, 200),
          repo_path: repoPath,
          repo_verify_tests: Array.isArray(rawVerifyTests) ? rawVerifyTests.slice(0, 50) : undefined,
          repo_edits: (body.repoEdits ?? body.repo_edits) && typeof (body.repoEdits ?? body.repo_edits) === 'object' ? (body.repoEdits ?? body.repo_edits) : undefined,
          apply_repair: body.applyRepair !== undefined ? Boolean(body.applyRepair) : (body.apply_repair !== undefined ? Boolean(body.apply_repair) : undefined),
          stderr: typeof body.stderr === 'string' ? body.stderr.slice(0, 8000) : undefined,
          client_hash_attempted: clientHashAttempted,
          user_id: req.user!.id,
          user_role: req.user!.role,
          external_runtime_status: extStatus,
        },
      }
    );
    if (!result.ok) {
      const code = result.reason === 'INVALID_REPOSITORY' ? 400 : (result.status === 'BLOCKED' ? 403 : 400);
      res.status(code).json(result);
      return;
    }
    const stagedRun = (result.run && typeof result.run === 'object' ? result.run : {}) as {
      id?: string;
      status?: string;
    };
    await runPythonScript('db_bridge.py', {
      action: 'log_audit',
      payload: {
        actor_id: req.user!.id,
        actor_email: req.user!.email,
        action: 'IW_REPO_REPAIR_WORKFLOW',
        target: String(stagedRun.id || repoPath),
        outcome: String(stagedRun.status || result.status || 'RECORDED'),
      },
    });
    res.status(201).json(result);
  });

  app.post(
    '/api/intelligence-workflow/runs/:id/approve',
    requireAuth,
    requireAdmin,
    async (req: AuthedRequest, res: Response) => {
      const body = (req.body && typeof req.body === 'object' ? req.body : {}) as Record<string, unknown>;
      const rawDecision = body.decision;
      if (rawDecision !== 'approve' && rawDecision !== 'reject') {
        res.status(400).json({
          ok: false,
          error: 'Decision must be either approve or reject.',
        });
        return;
      }
      const decision = rawDecision;
      const rawApprovalId = body.approvalId ?? body.approval_id ?? body.tier2ApprovalId ?? body.tier2_approval_id;
      const rawHmac = body.approvalHmac ?? body.approval_hmac ?? body.signatureHmac ?? body.signature_hmac;
      const rawExpectedDiff = body.expectedDiffSha256 ?? body.expected_diff_sha256 ?? body.diffSha256 ?? body.diff_sha256;
      const result = await runPythonScript<{ ok: boolean; status?: string; reason?: string; error?: string }>('db_bridge.py', {
        action: 'iw_approve_run',
        payload: {
          run_id: req.params.id,
          decision,
          approval_id: typeof rawApprovalId === 'string' ? rawApprovalId.slice(0, 128) : undefined,
          approval_hmac: typeof rawHmac === 'string' ? rawHmac.slice(0, 256) : undefined,
          expected_diff_sha256: typeof rawExpectedDiff === 'string' ? rawExpectedDiff.slice(0, 128) : undefined,
          reason: typeof body.reason === 'string' ? body.reason.slice(0, 500) : undefined,
          admin_id: req.user!.id,
          admin_email: req.user!.email,
          user_role: req.user!.role,
        },
      });
      if (!result.ok) {
        res.status(result.status === 'BLOCKED' ? 403 : 400).json(result);
        return;
      }
      await runPythonScript('db_bridge.py', {
        action: 'log_audit',
        payload: {
          actor_id: req.user!.id,
          actor_email: req.user!.email,
          action: `IW_APPROVAL_${decision.toUpperCase()}`,
          target: req.params.id,
          outcome: 'RECORDED',
        },
      });
      res.json(result);
    }
  );

  app.post('/api/intelligence-workflow/runs/:id/verify', requireAuth, async (req: AuthedRequest, res: Response) => {
    const action = req.body?.action === 'claim_success' ? 'claim_success' : 'reverify';
    const result = await runPythonScript<{ ok: boolean; rejected?: boolean; status?: string; error?: string }>(
      'db_bridge.py',
      {
        action: 'iw_verify_run',
        payload: {
          run_id: req.params.id,
          action,
          user_id: req.user!.id,
          user_role: req.user!.role,
        },
      }
    );
    if (!result.ok) {
      res.status(result.rejected ? 422 : 400).json(result);
      return;
    }
    res.json(result);
  });

  app.post('/api/intelligence-workflow/learning/curate', requireAuth, async (req: AuthedRequest, res: Response) => {
    const body = (req.body && typeof req.body === 'object' ? req.body : {}) as Record<string, unknown>;
    const result = await runPythonScript<{ ok: boolean; status?: string; error?: string }>('db_bridge.py', {
      action: 'iw_curate_learning',
      payload: {
        run_id: body.runId ?? body.run_id ?? null,
        record_kind: body.recordKind ?? body.record_kind ?? 'verified_example',
        input_text: body.inputText ?? body.input_text ?? '',
        expected_output: body.expectedOutput ?? body.expected_output ?? '',
        actual_output: body.actualOutput ?? body.actual_output ?? null,
        root_cause: body.rootCause ?? body.root_cause ?? null,
        source_origin: body.sourceOrigin ?? body.source_origin ?? 'Workflow Engine',
        verified_by_runner: Boolean(body.verifiedByRunner ?? body.verified_by_runner ?? false),
        independent_verification_passed: Boolean(
          body.independentVerificationPassed ?? body.independent_verification_passed ?? false
        ),
        evidence_sha256: body.evidenceSha256 ?? body.evidence_sha256 ?? null,
        preferred_split: body.preferredSplit ?? body.preferred_split ?? null,
        hardness_hint: Number(body.hardnessHint ?? body.hardness_hint ?? 1.0),
        build_manifest: Boolean(body.buildManifest ?? body.build_manifest ?? false),
        user_id: req.user!.id,
      },
    });
    if (!result.ok) {
      res.status(result.status === 'BLOCKED' ? 403 : 400).json(result);
      return;
    }
    res.status(201).json(result);
  });

  app.post(
    '/api/intelligence-workflow/learning/train',
    requireAuth,
    requireAdmin,
    async (req: AuthedRequest, res: Response) => {
      const body = (req.body && typeof req.body === 'object' ? req.body : {}) as Record<string, unknown>;
      const tier2Authorized = Boolean(body.tier2Authorized ?? body.tier2_authorized ?? false);
      if (!tier2Authorized) {
        res.status(403).json({
          ok: false,
          status: 'BLOCKED',
          reason: 'TIER2_AUTHORIZATION_REQUIRED',
          error: 'Tier-2 explicit authorization confirmation (tier2Authorized=true) is required for candidate checkpoint training.',
        });
        return;
      }
      const backendRaw = typeof body.backend === 'string' ? body.backend.trim().slice(0, 32) : undefined;
      const requireCuda = body.requireCuda !== undefined || body.require_cuda !== undefined
        ? Boolean(body.requireCuda ?? body.require_cuda)
        : undefined;
      const allowCpu = body.allowCpu !== undefined || body.allow_cpu !== undefined
        ? Boolean(body.allowCpu ?? body.allow_cpu)
        : undefined;
      const result = await runPythonScript<{ ok: boolean; status?: string; error?: string }>('db_bridge.py', {
        action: 'iw_train_candidate',
        payload: {
          user_id: req.user!.id,
          user_role: req.user!.role,
          actor_email: req.user!.email,
          tier2_authorized: true,
          dataset_name: body.datasetName ?? body.dataset_name ?? 'verified-ohem-manifest',
          epochs: Number(body.epochs ?? 5),
          seed: Number(body.seed ?? 42),
          ...(backendRaw ? { backend: backendRaw } : {}),
          ...(requireCuda !== undefined ? { require_cuda: requireCuda } : {}),
          ...(allowCpu !== undefined ? { allow_cpu: allowCpu } : {}),
        },
      });
      if (!result.ok) {
        const code = result.status === 'WAITING_FOR_CUDA' ? 409 : result.status === 'BLOCKED' ? 403 : 400;
        res.status(code).json(result);
        return;
      }
      res.status(201).json(result);
    }
  );

  app.post(
    '/api/intelligence-workflow/learning/promote',
    requireAuth,
    requireAdmin,
    async (req: AuthedRequest, res: Response) => {
      const body = (req.body && typeof req.body === 'object' ? req.body : {}) as Record<string, unknown>;
      const tier2Authorized = Boolean(body.tier2Authorized ?? body.tier2_authorized ?? false);
      if (!tier2Authorized) {
        res.status(403).json({
          ok: false,
          status: 'BLOCKED',
          reason: 'TIER2_AUTHORIZATION_REQUIRED',
          error: 'Tier-2 explicit authorization confirmation (tier2Authorized=true) is required to promote Active Weights.',
        });
        return;
      }
      const result = await runPythonScript<{ ok: boolean; status?: string; error?: string }>('db_bridge.py', {
        action: 'iw_promote_checkpoint',
        payload: {
          user_id: req.user!.id,
          user_role: req.user!.role,
          actor_email: req.user!.email,
          tier2_authorized: true,
          candidate_checkpoint_id: body.candidateCheckpointId ?? body.candidate_checkpoint_id ?? null,
        },
      });
      if (!result.ok) {
        res.status(result.status === 'BLOCKED' ? 403 : 400).json(result);
        return;
      }
      res.json(result);
    }
  );

  app.get('/api/self-repair/overview', requireAuth, async (req: AuthedRequest, res: Response) => {
    const rawLife = String(req.query.lifecycle ?? '').trim().toUpperCase();
    const allowedLifecycles = new Set(['TRAINING', 'EVALUATION', 'BACKUP', 'RESTORE']);
    const lifecycle = allowedLifecycles.has(rawLife) ? rawLife : undefined;
    const rawLimit = Number(req.query.limit ?? 25);
    const limit = Number.isFinite(rawLimit) ? Math.max(1, Math.min(100, Math.trunc(rawLimit))) : 25;

    const result = await runPythonScript<{ ok: boolean; error?: string }>('db_bridge.py', {
      action: 'self_repair_overview',
      payload: {
        user_id: req.user!.id,
        user_role: req.user!.role,
        ...(lifecycle ? { lifecycle } : {}),
        limit,
      },
    });
    res.setHeader('Cache-Control', 'no-store, no-cache, must-revalidate');
    res.status(result.ok ? 200 : 500).json(result);
  });

  app.post(
    '/api/self-repair/probe-environment',
    requireAuth,
    requireAdmin,
    async (req: AuthedRequest, res: Response) => {
      const body = (req.body && typeof req.body === 'object' ? req.body : {}) as Record<string, unknown>;
      const targetPath = String(body.targetPath ?? body.target_path ?? '.').trim() || '.';
      if (
        targetPath.includes('\0') ||
        targetPath.includes('\\') ||
        targetPath.startsWith('/') ||
        targetPath.split('/').some((seg) => seg === '..')
      ) {
        res.status(400).json({ ok: false, status: 'BLOCKED', error: 'Invalid relative targetPath.' });
        return;
      }
      const result = await runPythonScript<{ ok: boolean; status?: string; error?: string }>('db_bridge.py', {
        action: 'self_repair_probe_env',
        payload: {
          user_id: req.user!.id,
          actor_email: req.user!.email,
          target_path: targetPath.slice(0, 200),
        },
      });
      res.status(result.ok ? 200 : result.status === 'BLOCKED' ? 403 : 400).json(result);
    }
  );

  app.post(
    '/api/self-repair/ingest',
    requireAuth,
    requireAdmin,
    async (req: AuthedRequest, res: Response) => {
      const body = (req.body && typeof req.body === 'object' ? req.body : {}) as Record<string, unknown>;
      const rawRepoPath = String(body.repoPath ?? body.repo_path ?? '.').trim() || '.';
      if (rawRepoPath.includes('\0') || rawRepoPath.includes('..')) {
        res.status(400).json({ ok: false, status: 'BLOCKED', error: 'Invalid repoPath.' });
        return;
      }
      const rawLife = String(body.lifecycleStage ?? body.lifecycle_stage ?? 'EVALUATION').trim().toUpperCase();
      const lifecycleStage = ['TRAINING', 'EVALUATION', 'BACKUP', 'RESTORE'].includes(rawLife)
        ? rawLife
        : 'EVALUATION';
      const rawStatus = String(body.verificationStatus ?? body.verification_status ?? 'UNVERIFIED')
        .trim()
        .toUpperCase()
        .replace(/_/g, ' ');
      const verificationStatus = ['PASS', 'FAIL', 'BLOCKED', 'UNVERIFIED', 'NOT RUN'].includes(rawStatus)
        ? rawStatus
        : 'UNVERIFIED';

      const result = await runPythonScript<{ ok: boolean; status?: string; error?: string }>('db_bridge.py', {
        action: 'self_repair_record_run',
        payload: {
          user_id: req.user!.id,
          actor_email: req.user!.email,
          repo_path: rawRepoPath.slice(0, 240),
          repo_name: String(body.repoName ?? body.repo_name ?? '').trim().slice(0, 120),
          lifecycle_stage: lifecycleStage,
          commits_seen: Math.max(0, Math.trunc(Number(body.commitsSeen ?? body.commits_seen ?? 0) || 0)),
          candidate_commits: Math.max(0, Math.trunc(Number(body.candidateCommits ?? body.candidate_commits ?? 0) || 0)),
          filtered_test_only_commits: Math.max(
            0,
            Math.trunc(Number(body.filteredTestOnlyCommits ?? body.filtered_test_only_commits ?? 0) || 0)
          ),
          test_before_count: Math.max(0, Math.trunc(Number(body.testBeforeCount ?? body.test_before_count ?? 0) || 0)),
          test_after_count: Math.max(0, Math.trunc(Number(body.testAfterCount ?? body.test_after_count ?? 0) || 0)),
          verified_pairs_count: Math.max(
            0,
            Math.trunc(Number(body.verifiedPairsCount ?? body.verified_pairs_count ?? 0) || 0)
          ),
          verification_status: verificationStatus,
          backend: String(body.backend ?? 'pure_python').trim().slice(0, 64),
          cuda_available: Boolean(body.cudaAvailable ?? body.cuda_available ?? false),
          manifest_sha256:
            typeof (body.manifestSha256 ?? body.manifest_sha256) === 'string'
              ? String(body.manifestSha256 ?? body.manifest_sha256).trim().slice(0, 128)
              : null,
          checkpoint_sha256:
            typeof (body.checkpointSha256 ?? body.checkpoint_sha256) === 'string'
              ? String(body.checkpointSha256 ?? body.checkpoint_sha256).trim().slice(0, 128)
              : null,
          environment: body.environment && typeof body.environment === 'object' ? body.environment : {},
          attempts: Array.isArray(body.attempts) ? body.attempts.slice(0, 40) : [],
          training: body.training && typeof body.training === 'object' ? body.training : {},
          // Web ingest never accepts client-supplied Tier-2 approvals or secret overrides
          security: { read_only: true },
        },
      });
      res.status(result.ok ? 201 : 400).json(result);
    }
  );

  app.get('/api/native/v2/step10056/status', requireAuth, async (_req: AuthedRequest, res: Response) => {
    const result = await runPythonScript<{ ok: boolean; status?: string; error?: string }>('db_bridge.py', {
      action: 'v2_step10056_status',
      payload: {},
    });
    res.status(result.ok ? 200 : 503).json(result);
  });

  app.post('/api/native/v2/step10056/governance/request', requireAuth, async (req: AuthedRequest, res: Response) => {
    const body = (req.body && typeof req.body === 'object' ? req.body : {}) as Record<string, unknown>;
    const roundNumber = Number(body.roundNumber ?? body.round_number ?? 1);
    const resumeCheckpointPath =
      typeof (body.resumeCheckpointPath ?? body.resume_checkpoint_path) === 'string'
        ? String(body.resumeCheckpointPath ?? body.resume_checkpoint_path).trim().slice(0, 512)
        : undefined;
    const result = await runPythonScript<{
      ok: boolean;
      status?: string;
      reason?: string;
      approval?: { id?: string };
      error?: string;
    }>('db_bridge.py', {
      action: 'v2_step10056_request_approval',
      payload: {
        user_id: req.user!.id,
        round_number: roundNumber,
        ...(resumeCheckpointPath ? { resume_checkpoint_path: resumeCheckpointPath } : {}),
        dataset_preset: String(body.datasetPreset ?? body.dataset_preset ?? 'scaled_coding_repair').slice(0, 64),
        ttl_seconds: Number(body.ttlSeconds ?? body.ttl_seconds ?? 3600),
      },
    });
    if (!result.ok) {
      res.status(result.status === 'BLOCKED' ? 403 : 400).json(result);
      return;
    }
    await runPythonScript('db_bridge.py', {
      action: 'log_audit',
      payload: {
        actor_id: req.user!.id,
        actor_email: req.user!.email,
        action: 'TIER2_V2_STEP10056_APPROVAL_REQUESTED',
        target: String(result.approval?.id || 'checkpoint:step10056'),
        outcome: 'PENDING_APPROVAL',
      },
    });
    res.status(201).json(result);
  });

  app.post(
    '/api/native/v2/step10056/governance/decide',
    requireAuth,
    requireAdmin,
    async (req: AuthedRequest, res: Response) => {
      const body = (req.body && typeof req.body === 'object' ? req.body : {}) as Record<string, unknown>;
      const decision = body.decision === 'reject' ? 'reject' : body.decision === 'approve' ? 'approve' : '';
      if (!decision) {
        res.status(400).json({ ok: false, status: 'BLOCKED', error: "decision must be 'approve' or 'reject'." });
        return;
      }
      const approvalId = String(body.approvalId ?? body.approval_id ?? '').trim().slice(0, 64);
      const result = await runPythonScript<{ ok: boolean; status?: string; error?: string }>('db_bridge.py', {
        action: 'v2_step10056_decide_approval',
        payload: {
          approval_id: approvalId,
          decision,
          admin_id: req.user!.id,
          user_role: req.user!.role,
          reason: String(body.reason ?? '').slice(0, 400),
        },
      });
      if (!result.ok) {
        res.status(result.status === 'BLOCKED' ? 403 : 400).json(result);
        return;
      }
      await runPythonScript('db_bridge.py', {
        action: 'log_audit',
        payload: {
          actor_id: req.user!.id,
          actor_email: req.user!.email,
          action: `TIER2_V2_STEP10056_APPROVAL_${decision.toUpperCase()}`,
          target: approvalId,
          outcome: String(result.status || decision.toUpperCase()),
        },
      });
      res.json(result);
    }
  );

  app.post(
    '/api/native/v2/step10056/resume-train',
    requireAuth,
    requireAdmin,
    async (req: AuthedRequest, res: Response) => {
      const body = (req.body && typeof req.body === 'object' ? req.body : {}) as Record<string, unknown>;
      const approvalId = String(body.approvalId ?? body.approval_id ?? '').trim().slice(0, 64);
      const roundNumber = Number(body.roundNumber ?? body.round_number ?? 1);
      const resumeCheckpointPath =
        typeof (body.resumeCheckpointPath ?? body.resume_checkpoint_path) === 'string'
          ? String(body.resumeCheckpointPath ?? body.resume_checkpoint_path).trim().slice(0, 512)
          : undefined;
      const checkpointEveryRaw = body.checkpointEvery ?? body.checkpoint_every;
      const result = await runPythonScript<{
        ok: boolean;
        status?: string;
        reason?: string;
        candidate_checkpoint?: { id?: string };
        error?: string;
      }>('db_bridge.py', {
        action: 'v2_step10056_resume_train',
        payload: {
          user_id: req.user!.id,
          user_role: req.user!.role,
          actor_email: req.user!.email,
          approval_id: approvalId,
          round_number: roundNumber,
          ...(resumeCheckpointPath ? { resume_checkpoint_path: resumeCheckpointPath } : {}),
          ...(checkpointEveryRaw !== undefined ? { checkpoint_every: Number(checkpointEveryRaw) } : {}),
          ...(body.runUnseenEval !== undefined ? { run_unseen_eval: Boolean(body.runUnseenEval) } : {}),
          dataset_preset: String(body.datasetPreset ?? body.dataset_preset ?? 'scaled_coding_repair').slice(0, 64),
          steps: Number(body.steps ?? 500),
          batch_size: Number(body.batchSize ?? body.batch_size ?? 2),
          replay_ratio: Number(body.replayRatio ?? body.replay_ratio ?? 0.25),
          ...(body.lr !== undefined ? { lr: Number(body.lr) } : {}),
          ...(typeof (body.lrDecay ?? body.lr_decay) === 'string'
            ? { lr_decay: String(body.lrDecay ?? body.lr_decay).trim().slice(0, 24) }
            : {}),
          ...((body.lrDecaySteps ?? body.lr_decay_steps) !== undefined
            ? { lr_decay_steps: Number(body.lrDecaySteps ?? body.lr_decay_steps) }
            : {}),
          ...((body.minLrRatio ?? body.min_lr_ratio) !== undefined
            ? { min_lr_ratio: Number(body.minLrRatio ?? body.min_lr_ratio) }
            : {}),
          require_cuda: true,
        },
      });
      if (!result.ok) {
        const httpStatus =
          result.status === 'WAITING_FOR_CUDA' ? 409 : result.status === 'BLOCKED' ? 403 : 400;
        res.status(httpStatus).json(result);
        return;
      }
      res.status(201).json(result);
    }
  );

  app.get('/api/admin/audit-logs', requireAuth, requireAdmin, async (req: AuthedRequest, res: Response) => {
    const requestedLimit = Number(req.query.limit ?? 500);
    const limit = Number.isFinite(requestedLimit)
      ? Math.max(1, Math.min(Math.trunc(requestedLimit), 500))
      : 500;
    const logs = await runPythonScript('db_bridge.py', {
      action: 'admin_audit_logs',
      payload: { limit },
    });
    res.json(logs);
  });

  app.post('/api/admin/audit-logs/export', requireAuth, requireAdmin, async (req: AuthedRequest, res: Response) => {
    const format = req.body?.format === 'json' ? 'JSON' : 'CSV';
    const exportedCount = Number(req.body?.exported_count);
    if (!Number.isInteger(exportedCount) || exportedCount < 0 || exportedCount > 500) {
      res.status(400).json({ error: 'Invalid exported_count' });
      return;
    }
    await runPythonScript('db_bridge.py', {
      action: 'log_audit',
      payload: {
        actor_id: req.user!.id,
        actor_email: req.user!.email,
        action: 'PII_AUDIT_EXPORT',
        target: 'PII_AUDIT_LOGS',
        outcome: 'SUCCESS',
        details: { format, exported_count: exportedCount, includes_raw_pii: false },
      },
    });
    res.status(201).json({ ok: true });
  });

  app.get('/api/admin/overview', requireAuth, requireAdmin, async (_req: AuthedRequest, res: Response) => {
    const data = await runPythonScript('db_bridge.py', {
      action: 'admin_overview',
      payload: {},
    });
    res.json(data);
  });

  app.get('/api/admin/git-status', requireAuth, requireAdmin, async (req: AuthedRequest, res: Response) => {
    const refresh = req.query.refresh === '1' || req.query.refresh === 'true';
    const status = await getAdminGitSyncStatus({
      cwd: __dirname,
      refresh,
    });
    res.setHeader('Cache-Control', 'no-store, no-cache, must-revalidate');
    res.json(status);
  });

  const ALLOWLISTED_EVIDENCE_FILES: ReadonlyArray<{
    id: string;
    label: string;
    file: string;
    sidecar: string | null;
    baselineExpectedSha256: string | null;
    provenance: string;
    tier: 'DOCKER_VERIFIED' | 'HOST_EXECUTED' | 'UNVERIFIED' | 'BLOCKED';
  }> = [
    {
      id: 'evidence_update_20261224.md',
      label: 'Immutable Baseline Record (Appendix A)',
      file: 'evidence_update_20261224.md',
      sidecar: null,
      baselineExpectedSha256: '5f51360ebfc60a5693dee6b4b42513c667eedd6b2f647da40525e9480398c789',
      provenance: 'immutable_record',
      tier: 'UNVERIFIED',
    },
    {
      id: 'evidence_update_20261226.md',
      label: 'Append-Only Evidence Record (Through Appendix P)',
      file: 'evidence_update_20261226.md',
      sidecar: 'evidence_update_20261226.md.sha256',
      baselineExpectedSha256: null,
      provenance: 'append_only_host_reported',
      tier: 'HOST_EXECUTED',
    },
    {
      id: 'allowance_update_20261226.md',
      label: 'Append-Only Allowance Status Record (2026-12-26)',
      file: 'allowance_update_20261226.md',
      sidecar: 'allowance_update_20261226.md.sha256',
      baselineExpectedSha256: null,
      provenance: 'append_only_status_record',
      tier: 'UNVERIFIED',
    },
  ];

  const VERIFICATION_POLICY = {
    docker_required_for_mining: true,
    unsandboxed_host_fallback_allowed: false,
    training_allowed: false,
    push_allowed: false,
    approval_gate_mutated: false,
  } as const;

  function inspectAllowlistedEvidence(options?: {
    id?: string;
    expectedSha256?: string | null;
  }) {
    const checkedAt = new Date().toISOString();
    const targetId = typeof options?.id === 'string' && options.id.trim() ? options.id.trim() : null;
    const suppliedExpected =
      typeof options?.expectedSha256 === 'string' && /^[0-9a-f]{64}$/i.test(options.expectedSha256.trim())
        ? options.expectedSha256.trim().toLowerCase()
        : null;

    const specs = targetId
      ? ALLOWLISTED_EVIDENCE_FILES.filter((item) => item.id === targetId)
      : ALLOWLISTED_EVIDENCE_FILES;

    return specs.map((spec) => {
      const fullPath = path.resolve(__dirname, spec.file);
      if (!fullPath.startsWith(path.resolve(__dirname) + path.sep) || !fs.existsSync(fullPath)) {
        return {
          id: spec.id,
          label: spec.label,
          provenance: spec.provenance,
          exists: false,
          byte_size: null,
          computed_sha256: null,
          expected_sha256: suppliedExpected ?? spec.baselineExpectedSha256,
          sidecar_sha256: null,
          sidecar_present: false,
          sidecar_match: null,
          expected_match: null,
          status: 'BLOCKED' as const,
          integrity_status: 'MISSING' as const,
          tier: 'BLOCKED' as const,
          reason: 'file_not_found',
          checked_at: checkedAt,
        };
      }
      try {
        const stat = fs.statSync(fullPath);
        const raw = fs.readFileSync(fullPath);
        const computedSha = crypto.createHash('sha256').update(raw).digest('hex');

        let sidecarSha: string | null = null;
        let sidecarPresent = false;
        let sidecarMatch: boolean | null = null;
        if (spec.sidecar) {
          const scPath = path.resolve(__dirname, spec.sidecar);
          if (scPath.startsWith(path.resolve(__dirname) + path.sep) && fs.existsSync(scPath)) {
            sidecarPresent = true;
            const scText = fs.readFileSync(scPath, 'utf-8').trim();
            const match = scText.match(/^([0-9a-f]{64})\b/i);
            sidecarSha = match ? match[1].toLowerCase() : null;
            sidecarMatch = sidecarSha ? sidecarSha === computedSha : false;
          }
        }

        const expectedSha = suppliedExpected ?? spec.baselineExpectedSha256;
        const expectedMatch = expectedSha ? expectedSha === computedSha : null;
        const hasMismatch = sidecarMatch === false || expectedMatch === false;
        const isVerified = !hasMismatch && (sidecarMatch === true || expectedMatch === true);
        const integrityStatus = hasMismatch
          ? ('MISMATCH' as const)
          : isVerified
            ? ('MATCH' as const)
            : ('UNVERIFIED' as const);

        return {
          id: spec.id,
          label: spec.label,
          provenance: spec.provenance,
          exists: true,
          byte_size: stat.size,
          computed_sha256: computedSha,
          expected_sha256: expectedSha,
          sidecar_sha256: sidecarSha,
          sidecar_present: sidecarPresent,
          sidecar_match: sidecarMatch,
          expected_match: expectedMatch,
          status: hasMismatch ? ('MISMATCH' as const) : isVerified ? ('VERIFIED' as const) : ('UNVERIFIED' as const),
          integrity_status: integrityStatus,
          tier: hasMismatch ? ('BLOCKED' as const) : spec.tier,
          reason: hasMismatch ? 'sha256_mismatch' : undefined,
          checked_at: checkedAt,
        };
      } catch {
        return {
          id: spec.id,
          label: spec.label,
          provenance: spec.provenance,
          exists: false,
          byte_size: null,
          computed_sha256: null,
          expected_sha256: suppliedExpected ?? spec.baselineExpectedSha256,
          sidecar_sha256: null,
          sidecar_present: false,
          sidecar_match: null,
          expected_match: null,
          status: 'BLOCKED' as const,
          integrity_status: 'MISSING' as const,
          tier: 'BLOCKED' as const,
          reason: 'read_error',
          checked_at: checkedAt,
        };
      }
    });
  }

  function computeIntegritySummary(records: ReturnType<typeof inspectAllowlistedEvidence>) {
    return {
      match: records.filter((r) => r.integrity_status === 'MATCH').length,
      mismatch: records.filter((r) => r.integrity_status === 'MISMATCH').length,
      missing: records.filter((r) => r.integrity_status === 'MISSING').length,
      unverified: records.filter((r) => r.integrity_status === 'UNVERIFIED').length,
    };
  }

  async function inspectConnectorsReadOnly(refreshRemote = false) {
    const checkedAt = new Date().toISOString();
    const githubRepo = 'maewhyxng2-prog/zyrquen-platform';
    const githubToken = (process.env.GITHUB_TOKEN || '').trim();
    const gitSync = await getAdminGitSyncStatus({ cwd: __dirname, refresh: refreshRemote }).catch(() => null);

    let remoteChecked = false;
    let remoteDefaultBranch: string | null = null;
    let remotePushedAt: string | null = null;
    const knownSha = gitSync?.local_sha || gitSync?.origin_sha || null;
    let remoteStatus: 'READY' | 'UNVERIFIED' | 'BLOCKED' = knownSha ? 'UNVERIFIED' : 'BLOCKED';
    let remoteReason = knownSha ? 'local_git_metadata_only' : 'no_git_metadata_or_token';

    if (refreshRemote && githubToken) {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 5000);
      try {
        const ghRes = await fetch(`https://api.github.com/repos/${githubRepo}`, {
          method: 'GET',
          headers: {
            Accept: 'application/vnd.github+json',
            Authorization: `Bearer ${githubToken}`,
            'User-Agent': 'zyrquen-readonly-metadata-check',
          },
          signal: controller.signal,
        });
        remoteChecked = true;
        if (ghRes.ok) {
          const payload = (await ghRes.json()) as { default_branch?: string; pushed_at?: string };
          remoteDefaultBranch = typeof payload.default_branch === 'string' ? payload.default_branch : null;
          remotePushedAt = typeof payload.pushed_at === 'string' ? payload.pushed_at : null;
          remoteStatus = 'READY';
          remoteReason = 'github_api_metadata_verified';
        } else {
          remoteStatus = 'BLOCKED';
          remoteReason = `github_api_http_${ghRes.status}`;
        }
      } catch {
        remoteChecked = true;
        remoteStatus = 'BLOCKED';
        remoteReason = 'github_api_unreachable';
      } finally {
        clearTimeout(timer);
      }
    } else if (githubToken) {
      remoteStatus = 'UNVERIFIED';
      remoteReason = 'token_configured_click_sync_to_probe';
    }

    const driveTokenPresent = Boolean(
      (process.env.GOOGLE_DRIVE_ACCESS_TOKEN || process.env.ZYRQUEN_GOOGLE_DRIVE_TOKEN || '').trim()
    );
    const driveFolderId = (process.env.GOOGLE_DRIVE_FOLDER_ID || process.env.ZYRQUEN_DRIVE_FOLDER_ID || '').trim();
    const driveFolderValid = Boolean(driveFolderId && /^[a-zA-Z0-9_-]{10,128}$/.test(driveFolderId));

    return {
      github: {
        repo: githubRepo,
        configured: Boolean(githubToken),
        mode: 'read_only_metadata_only' as const,
        push_allowed: false as const,
        status: remoteStatus,
        reason: remoteReason,
        branch: gitSync?.branch ?? null,
        commit_sha: knownSha,
        sync_status: gitSync?.sync_status ?? null,
        remote_checked: remoteChecked,
        remote_default_branch: remoteDefaultBranch,
        remote_pushed_at: remotePushedAt,
        checked_at: checkedAt,
      },
      google_drive: {
        configured: driveTokenPresent,
        mode: 'read_only_metadata_only' as const,
        write_allowed: false as const,
        status: driveTokenPresent && driveFolderValid
          ? ('READY' as const)
          : driveTokenPresent
            ? ('UNVERIFIED' as const)
            : ('BLOCKED' as const),
        reason: driveTokenPresent
          ? driveFolderValid
            ? 'drive_metadata_env_configured'
            : 'drive_folder_id_missing_or_invalid'
          : 'missing_google_drive_access_token',
        folder_id_present: driveFolderValid,
        checked_at: checkedAt,
      },
    };
  }

  function computeEvidenceTierSummary(
    minerPayload: Record<string, unknown> | null,
    evidenceRecords: ReturnType<typeof inspectAllowlistedEvidence>
  ) {
    const manifest = (minerPayload?.latest_manifest && typeof minerPayload.latest_manifest === 'object'
      ? minerPayload.latest_manifest
      : null) as Record<string, unknown> | null;
    const dockerVerified =
      manifest && manifest.sandbox_mode === 'docker_sandbox' && typeof manifest.verified_tasks === 'number'
        ? manifest.verified_tasks
        : 0;
    const hostExecuted = evidenceRecords.filter((r) => r.tier === 'HOST_EXECUTED').length;
    const unverified = evidenceRecords.filter((r) => r.tier === 'UNVERIFIED').length;
    const sandboxBlocked = (minerPayload?.sandbox as Record<string, unknown> | undefined)?.ok ? 0 : 1;
    const blocked = evidenceRecords.filter((r) => r.tier === 'BLOCKED').length + sandboxBlocked;

    return {
      docker_verified: dockerVerified,
      host_executed: hostExecuted,
      unverified,
      blocked,
      note: 'Docker-verified counts come strictly from hardened docker_sandbox manifests. Host-executed/self-reported records are never promoted to Docker-verified.',
    };
  }

  function runMinerCliReadOnly(args: string[]): Promise<{
    exitCode: number;
    parsed: Record<string, unknown> | null;
  }> {
    const pythonBin = getPythonBin();
    return new Promise((resolve) => {
      execFile(
        pythonBin,
        ['-m', 'zyrquen_autonomous_miner.cli', ...args],
        {
          cwd: __dirname,
          timeout: 12_000,
          maxBuffer: 512 * 1024,
          env: {
            ...process.env,
            PYTHONPATH: __dirname,
          },
        },
        (error, stdout) => {
          const exitCode = error && typeof (error as { code?: unknown }).code === 'number'
            ? Number((error as { code?: number }).code)
            : error
              ? 1
              : 0;
          if (!stdout?.trim()) {
            resolve({ exitCode, parsed: null });
            return;
          }
          try {
            const parsed = JSON.parse(stdout) as Record<string, unknown>;
            resolve({ exitCode, parsed });
          } catch {
            resolve({ exitCode, parsed: null });
          }
        }
      );
    });
  }

  app.get('/api/miner/summary', requireAuth, async (_req: AuthedRequest, res: Response) => {
    const outDir = path.resolve(resolveServerDataDir(), 'autonomous_miner_v8');
    res.setHeader('Cache-Control', 'no-store, no-cache, must-revalidate');
    const checkedAt = new Date().toISOString();
    const { parsed } = await runMinerCliReadOnly(['export-status', '--output-dir', outDir]);
    const evidenceRecords = inspectAllowlistedEvidence();
    const integritySummary = computeIntegritySummary(evidenceRecords);
    const connectors = await inspectConnectorsReadOnly(false);
    const connectorsSummary = {
      github_status: connectors.github.status,
      drive_status: connectors.google_drive.status,
    };
    if (!parsed) {
      res.json({
        ok: false,
        schema: 'zyrquen.autonomous_miner.v8',
        checked_at: checkedAt,
        sandbox: {
          status: 'BLOCKED',
          reason: 'miner_status_probe_failed',
          isolation_tier: null,
          fallback_used: false,
          unsandboxed_host_fallback_allowed: false,
          network: 'none',
        },
        queue_counts: {},
        evidence_tiers: computeEvidenceTierSummary(null, evidenceRecords),
        integrity_summary: integritySummary,
        connectors_summary: connectorsSummary,
        verification_policy: VERIFICATION_POLICY,
      });
      return;
    }
    const sb = (parsed.sandbox && typeof parsed.sandbox === 'object' ? parsed.sandbox : {}) as Record<string, unknown>;
    res.json({
      ok: true,
      schema: String(parsed.schema || 'zyrquen.autonomous_miner.v8'),
      checked_at: checkedAt,
      sandbox: {
        status: String(sb.status || 'BLOCKED'),
        reason: String(sb.reason || 'unknown'),
        isolation_tier: typeof sb.isolation_tier === 'string' ? sb.isolation_tier : null,
        fallback_used: Boolean(sb.fallback_used),
        unsandboxed_host_fallback_allowed: false,
        network: String(sb.network || 'none'),
      },
      queue_counts: (parsed.queue_counts && typeof parsed.queue_counts === 'object'
        ? parsed.queue_counts
        : {}) as Record<string, number>,
      evidence_tiers: computeEvidenceTierSummary(parsed, evidenceRecords),
      integrity_summary: integritySummary,
      connectors_summary: connectorsSummary,
      verification_policy: VERIFICATION_POLICY,
    });
  });

  app.get('/api/admin/miner-status', requireAuth, requireAdmin, async (_req: AuthedRequest, res: Response) => {
    const outDir = path.resolve(resolveServerDataDir(), 'autonomous_miner_v8');
    res.setHeader('Cache-Control', 'no-store, no-cache, must-revalidate');
    const checkedAt = new Date().toISOString();
    const [{ parsed }, githubSync] = await Promise.all([
      runMinerCliReadOnly(['export-status', '--output-dir', outDir]),
      getAdminGitSyncStatus({ cwd: __dirname }).catch(() => null),
    ]);
    const evidenceRecords = inspectAllowlistedEvidence();
    if (!parsed) {
      res.status(503).json({
        ok: false,
        status: 'BLOCKED',
        reason: 'miner_status_probe_failed',
        checked_at: checkedAt,
        github_sync: githubSync,
        evidence_records: evidenceRecords,
        evidence_tiers: computeEvidenceTierSummary(null, evidenceRecords),
        verification_policy: VERIFICATION_POLICY,
      });
      return;
    }
    res.json({
      ...parsed,
      checked_at: checkedAt,
      github_sync: githubSync,
      evidence_records: evidenceRecords,
      evidence_tiers: computeEvidenceTierSummary(parsed, evidenceRecords),
      verification_policy: VERIFICATION_POLICY,
    });
  });

  app.post('/api/admin/miner-preflight', requireAuth, requireAdmin, async (req: AuthedRequest, res: Response) => {
    res.setHeader('Cache-Control', 'no-store, no-cache, must-revalidate');
    const body = (req.body && typeof req.body === 'object' ? req.body : {}) as Record<string, unknown>;
    const rawImage = typeof body.image === 'string' ? body.image.trim() : '';
    if (rawImage.length > 300 || /[\r\n\0]/.test(rawImage)) {
      res.status(400).json({
        ok: false,
        status: 'BLOCKED',
        reason: 'invalid_image_input',
        checked_at: new Date().toISOString(),
        read_only: true,
        miner_started: false,
      });
      return;
    }
    const allowBwrapFallback = Boolean(body.allowBwrapFallback);
    const allowTagImage = Boolean(body.allowTagImage);

    const args = ['preflight'];
    if (rawImage) {
      args.push('--image', rawImage);
    }
    if (allowBwrapFallback) {
      args.push('--allow-bwrap-fallback');
    }
    if (allowTagImage) {
      args.push('--allow-tag-image');
    }

    const { exitCode, parsed } = await runMinerCliReadOnly(args);
    const checkedAt = new Date().toISOString();
    if (!parsed) {
      res.status(503).json({
        ok: false,
        status: 'BLOCKED',
        reason: 'preflight_probe_failed',
        preflight_exit_code: exitCode,
        checked_at: checkedAt,
        read_only: true,
        miner_started: false,
      });
      return;
    }
    res.json({
      ok: true,
      ...parsed,
      preflight_exit_code: exitCode,
      checked_at: checkedAt,
      read_only: true,
      miner_started: false,
    });
  });

  app.post('/api/admin/evidence-verify', requireAuth, requireAdmin, (req: AuthedRequest, res: Response) => {
    res.setHeader('Cache-Control', 'no-store, no-cache, must-revalidate');
    const body = (req.body && typeof req.body === 'object' ? req.body : {}) as Record<string, unknown>;
    const id = typeof body.id === 'string' && body.id.trim() ? body.id.trim() : undefined;
    if (id && !ALLOWLISTED_EVIDENCE_FILES.some((item) => item.id === id)) {
      res.status(400).json({
        ok: false,
        status: 'BLOCKED',
        reason: 'evidence_id_not_allowlisted',
        checked_at: new Date().toISOString(),
        read_only: true,
        records: [],
      });
      return;
    }
    const rawExpected = typeof body.expectedSha256 === 'string' ? body.expectedSha256.trim() : '';
    if (rawExpected && !/^[0-9a-f]{64}$/i.test(rawExpected)) {
      res.status(400).json({
        ok: false,
        status: 'BLOCKED',
        reason: 'expected_sha256_invalid_format',
        checked_at: new Date().toISOString(),
        read_only: true,
        records: [],
      });
      return;
    }
    const records = inspectAllowlistedEvidence({
      id,
      expectedSha256: rawExpected || null,
    });
    res.json({
      ok: true,
      checked_at: new Date().toISOString(),
      read_only: true,
      records,
      integrity_summary: computeIntegritySummary(records),
    });
  });

  app.get('/api/evidence/records', requireAuth, async (_req: AuthedRequest, res: Response) => {
    res.setHeader('Cache-Control', 'no-store, no-cache, must-revalidate');
    const outDir = path.resolve(resolveServerDataDir(), 'autonomous_miner_v8');
    const { parsed } = await runMinerCliReadOnly(['export-status', '--output-dir', outDir]);
    const records = inspectAllowlistedEvidence();
    res.json({
      ok: true,
      read_only: true,
      checked_at: new Date().toISOString(),
      records,
      integrity_summary: computeIntegritySummary(records),
      evidence_tiers: computeEvidenceTierSummary(parsed, records),
      verification_policy: VERIFICATION_POLICY,
    });
  });

  app.get('/api/evidence/records/:id', requireAuth, (req: AuthedRequest, res: Response) => {
    res.setHeader('Cache-Control', 'no-store, no-cache, must-revalidate');
    const rawId = typeof req.params.id === 'string' ? req.params.id.trim() : '';
    const spec = ALLOWLISTED_EVIDENCE_FILES.find((item) => item.id === rawId);
    if (!spec) {
      res.status(404).json({
        ok: false,
        read_only: true,
        reason: 'evidence_id_not_allowlisted',
      });
      return;
    }
    const baseDir = path.resolve(__dirname);
    const fullPath = path.resolve(baseDir, spec.file);
    if (!fullPath.startsWith(baseDir + path.sep) || !fs.existsSync(fullPath)) {
      const [missingRecord] = inspectAllowlistedEvidence({ id: spec.id });
      res.status(404).json({
        ok: false,
        read_only: true,
        reason: 'file_not_found',
        record: {
          ...missingRecord,
          integrity_status: 'MISSING',
          line_count: 0,
          truncated: false,
          preview_bytes: 0,
          content: '',
          environment: {
            node_version: process.version,
            platform: process.platform,
            sandbox_isolation: 'docker_required_no_host_fallback',
          },
        },
      });
      return;
    }
    try {
      const [verified] = inspectAllowlistedEvidence({ id: spec.id });
      const rawBuf = fs.readFileSync(fullPath);
      const MAX_PREVIEW_BYTES = 200 * 1024;
      const truncated = rawBuf.byteLength > MAX_PREVIEW_BYTES;
      const previewBuf = truncated ? rawBuf.subarray(0, MAX_PREVIEW_BYTES) : rawBuf;
      const content = previewBuf.toString('utf-8');
      const lineCount = content.split(/\r?\n/).length;
      res.json({
        ok: true,
        read_only: true,
        record: {
          ...verified,
          integrity_status: verified.integrity_status || 'UNVERIFIED',
          line_count: lineCount,
          truncated,
          preview_bytes: previewBuf.byteLength,
          content,
          environment: {
            node_version: process.version,
            platform: process.platform,
            sandbox_isolation: 'docker_required_no_host_fallback',
          },
        },
      });
    } catch {
      res.status(500).json({
        ok: false,
        read_only: true,
        reason: 'read_error',
      });
    }
  });

  app.post('/api/evidence/audit-export', requireAuth, async (req: AuthedRequest, res: Response) => {
    res.setHeader('Cache-Control', 'no-store, no-cache, must-revalidate');
    const outDir = path.resolve(resolveServerDataDir(), 'autonomous_miner_v8');
    const [{ parsed }, connectors] = await Promise.all([
      runMinerCliReadOnly(['export-status', '--output-dir', outDir]),
      inspectConnectorsReadOnly(false),
    ]);
    const records = inspectAllowlistedEvidence();
    const sb = (parsed?.sandbox && typeof parsed.sandbox === 'object' ? parsed.sandbox : {}) as Record<string, unknown>;
    const exportedAt = new Date().toISOString();
    const payload = {
      schema: 'zyrquen.audit_bundle.v1' as const,
      read_only: true as const,
      exported_at: exportedAt,
      exported_by: {
        user_id: req.user?.id || 'unknown',
        role: req.user?.role || 'user',
      },
      policy: VERIFICATION_POLICY,
      environment: {
        node_version: process.version,
        platform: process.platform,
        sandbox_status: String(sb.status || 'BLOCKED'),
        sandbox_reason: String(sb.reason || 'miner_status_probe_failed'),
        isolation_tier: typeof sb.isolation_tier === 'string' ? sb.isolation_tier : null,
        unsandboxed_host_fallback_allowed: false as const,
      },
      evidence_tiers: computeEvidenceTierSummary(parsed, records),
      integrity_summary: computeIntegritySummary(records),
      records,
      connectors_snapshot: connectors,
    };
    const canonicalJson = JSON.stringify(payload);
    const manifestSha256 = crypto.createHash('sha256').update(canonicalJson).digest('hex');
    const envSecretConfigured = Boolean((process.env.ZYRQUEN_SESSION_SECRET || '').trim());
    const signatureValue = crypto
      .createHmac('sha256', SESSION_SECRET)
      .update(manifestSha256)
      .digest('hex');

    res.json({
      ...payload,
      manifest_sha256: manifestSha256,
      signature: {
        algorithm: 'HMAC-SHA256' as const,
        value: signatureValue,
        key_scope: envSecretConfigured ? ('server_env_secret' as const) : ('server_ephemeral_memory' as const),
        verifiable_externally: envSecretConfigured,
        note: envSecretConfigured
          ? 'Signed with server-configured ZYRQUEN_SESSION_SECRET via HMAC-SHA256 over manifest_sha256.'
          : 'Signed with ephemeral in-memory server key for this session; configure ZYRQUEN_SESSION_SECRET for persistent cross-restart HMAC verification.',
      },
    });
  });

  app.post('/api/connectors/metadata-sync', requireAuth, async (_req: AuthedRequest, res: Response) => {
    res.setHeader('Cache-Control', 'no-store, no-cache, must-revalidate');
    const connectors = await inspectConnectorsReadOnly(true);
    res.json({
      ok: true,
      read_only: true,
      checked_at: new Date().toISOString(),
      connectors,
    });
  });

  function buildAdminOAuthResponse(baseUrl: string) {
    const google = getOAuthProviderConfig('google', baseUrl);
    const github = getOAuthProviderConfig('github', baseUrl);
    return {
      ok: true,
      providers: {
        google: {
          id: 'google' as const,
          name: google.name,
          configured: google.configured,
          source: google.source,
          clientId: google.clientId || '',
          hasSecret: Boolean(google.clientSecret),
          secretMasked: google.secretMasked,
          callbackUrl: google.callbackUrl,
          updatedAt: google.updatedAt,
          updatedBy: google.updatedBy,
        },
        github: {
          id: 'github' as const,
          name: github.name,
          configured: github.configured,
          source: github.source,
          clientId: github.clientId || '',
          hasSecret: Boolean(github.clientSecret),
          secretMasked: github.secretMasked,
          callbackUrl: github.callbackUrl,
          updatedAt: github.updatedAt,
          updatedBy: github.updatedBy,
        },
      },
    };
  }

  app.get('/api/admin/oauth/config', requireAuth, requireAdmin, async (req: AuthedRequest, res: Response) => {
    await refreshManualOAuthConfigs();
    res.setHeader('Cache-Control', 'no-store, no-cache, must-revalidate');
    res.json(buildAdminOAuthResponse(resolvePublicBaseUrl(req)));
  });

  app.put(
    '/api/admin/oauth/config/:provider',
    requireAuth,
    requireAdmin,
    async (req: AuthedRequest, res: Response) => {
      const rawProvider = String(req.params.provider || '').trim().toLowerCase();
      if (rawProvider !== 'google' && rawProvider !== 'github') {
        res.status(400).json({ error: 'Unsupported OAuth provider' });
        return;
      }
      const provider: OAuthProvider = rawProvider;
      await ensureManualOAuthConfigsLoaded();

      const rawClientId = typeof req.body?.clientId === 'string' ? req.body.clientId.trim() : '';
      const rawClientSecret =
        typeof req.body?.clientSecret === 'string' ? req.body.clientSecret.trim() : '';

      const hasInvalidControl = (value: string, allowSpaces: boolean) =>
        [...value].some((ch) => {
          const code = ch.charCodeAt(0);
          return code < 32 || code === 127 || (!allowSpaces && /\s/.test(ch));
        });

      if (!rawClientId || rawClientId.length < 8 || rawClientId.length > 256 || hasInvalidControl(rawClientId, false)) {
        res.status(400).json({ error: 'Client ID ไม่ถูกต้อง (ต้องมีความยาว 8-256 ตัวอักษรและไม่มีช่องว่าง)' });
        return;
      }

      const existingManual = manualOAuthConfigs.get(provider);
      const effectiveSecret = rawClientSecret || existingManual?.clientSecret || '';
      if (!effectiveSecret || effectiveSecret.length < 8 || effectiveSecret.length > 512 || hasInvalidControl(effectiveSecret, true)) {
        res.status(400).json({ error: 'กรุณาระบุ Client Secret ที่ถูกต้อง (ความยาว 8-512 ตัวอักษร)' });
        return;
      }

      const encryptedSecret = encryptOAuthSecret(effectiveSecret);
      const masked = maskOAuthSecret(effectiveSecret);

      const saved = await runPythonScript<{ ok: boolean; error?: string }>('db_bridge.py', {
        action: 'oauth_config_upsert',
        payload: {
          provider,
          client_id: rawClientId,
          client_secret_enc: encryptedSecret,
          secret_masked: masked,
          actor_id: req.user!.id,
          actor_email: req.user!.email,
        },
      });
      if (!saved.ok) {
        res.status(500).json({ error: saved.error || 'ไม่สามารถบันทึกการตั้งค่า OAuth ได้' });
        return;
      }

      await refreshManualOAuthConfigs();
      res.setHeader('Cache-Control', 'no-store, no-cache, must-revalidate');
      res.json(buildAdminOAuthResponse(resolvePublicBaseUrl(req)));
    }
  );

  app.delete(
    '/api/admin/oauth/config/:provider',
    requireAuth,
    requireAdmin,
    async (req: AuthedRequest, res: Response) => {
      const rawProvider = String(req.params.provider || '').trim().toLowerCase();
      if (rawProvider !== 'google' && rawProvider !== 'github') {
        res.status(400).json({ error: 'Unsupported OAuth provider' });
        return;
      }
      const provider: OAuthProvider = rawProvider;
      const cleared = await runPythonScript<{ ok: boolean; error?: string }>('db_bridge.py', {
        action: 'oauth_config_delete',
        payload: {
          provider,
          actor_id: req.user!.id,
          actor_email: req.user!.email,
        },
      });
      if (!cleared.ok) {
        res.status(500).json({ error: cleared.error || 'ไม่สามารถล้างการตั้งค่า OAuth ได้' });
        return;
      }

      await refreshManualOAuthConfigs();
      res.setHeader('Cache-Control', 'no-store, no-cache, must-revalidate');
      res.json(buildAdminOAuthResponse(resolvePublicBaseUrl(req)));
    }
  );

  app.post(
    '/api/admin/overview/summary',
    requireAuth,
    requireAdmin,
    async (req: AuthedRequest, res: Response) => {
      const summary = await runPythonScript<{ ok: boolean; error?: string }>('db_bridge.py', {
        action: 'admin_overview_summary',
        payload: {
          actor_id: req.user!.id,
          actor_email: req.user!.email,
        },
      });
      if (!summary.ok) {
        res.status(500).json({ error: summary.error || 'Failed to generate admin overview summary' });
        return;
      }
      res.setHeader('Cache-Control', 'no-store, no-cache, must-revalidate');
      res.json(summary);
    }
  );

  app.get(
    '/api/admin/audit-logs/export',
    requireAuth,
    requireAdmin,
    async (req: AuthedRequest, res: Response) => {
      const rawFocus = String(req.query.focus || 'pii_redaction').trim().toLowerCase();
      const focus = rawFocus === 'all' ? 'all' : 'pii_redaction';
      const rawFormat = String(req.query.format || 'json').trim().toLowerCase();
      const format = rawFormat === 'csv' ? 'csv' : 'json';
      const rawLimit = Number(req.query.limit ?? 1000);
      const limit = Number.isFinite(rawLimit) ? Math.max(1, Math.min(5000, Math.floor(rawLimit))) : 1000;

      const exportData = await runPythonScript<{
        ok: boolean;
        error?: string;
        schema: string;
        focus: 'pii_redaction' | 'all';
        format: 'json' | 'csv';
        exported_at: string;
        exported_by: { id: string; actor_email_masked: string };
        total_scanned: number;
        pii_redaction_event_count: number;
        exported_count: number;
        integrity_sha256: string;
        sanitization_applied: boolean;
        events: Array<{
          id: string;
          created_at: string;
          actor_id: string;
          actor_email_masked: string;
          action: string;
          target: string;
          outcome: string;
          is_pii_redaction_event: boolean;
          pii_redaction_summary: Record<string, unknown> | null;
          details: Record<string, unknown>;
          export_redactions_applied: number;
        }>;
      }>('db_bridge.py', {
        action: 'admin_export_audit_logs',
        payload: {
          actor_id: req.user!.id,
          actor_email: req.user!.email,
          focus,
          format,
          limit,
        },
      });

      if (!exportData.ok) {
        res.status(500).json({ error: exportData.error || 'Audit log export failed' });
        return;
      }

      const safeStamp = new Date().toISOString().replace(/[:.]/g, '-');
      const filename = `zyrquen-audit-${focus}-${safeStamp}.${format}`;

      res.setHeader('Content-Disposition', `attachment; filename="${filename}"`);
      res.setHeader('X-Content-Type-Options', 'nosniff');
      res.setHeader('Cache-Control', 'no-store, no-cache, must-revalidate');
      res.setHeader('Pragma', 'no-cache');
      res.setHeader('X-Zyrquen-Export-Sha256', exportData.integrity_sha256);
      res.setHeader('X-Zyrquen-Export-Count', String(exportData.exported_count));
      res.setHeader('X-Zyrquen-Pii-Events', String(exportData.pii_redaction_event_count));

      if (format === 'csv') {
        const escapeSafeCsvCell = (val: unknown): string => {
          const raw = val === null || val === undefined ? '' : String(val);
          const flattened = raw.replace(/\r?\n/g, ' ');
          const neutralized = /^[=+\-@\t\r]/.test(flattened) ? `'${flattened}` : flattened;
          return /[",]/.test(neutralized) ? `"${neutralized.replace(/"/g, '""')}"` : neutralized;
        };
        const headers = [
          'id',
          'created_at',
          'actor_id',
          'actor_email_masked',
          'action',
          'target',
          'outcome',
          'is_pii_redaction_event',
          'pii_redaction_summary',
          'details_json',
          'integrity_sha256',
        ];
        const rows = exportData.events.map((ev) =>
          [
            ev.id,
            ev.created_at,
            ev.actor_id,
            ev.actor_email_masked,
            ev.action,
            ev.target,
            ev.outcome,
            ev.is_pii_redaction_event ? 'true' : 'false',
            ev.pii_redaction_summary ? JSON.stringify(ev.pii_redaction_summary) : '',
            JSON.stringify(ev.details || {}),
            exportData.integrity_sha256,
          ]
            .map(escapeSafeCsvCell)
            .join(',')
        );
        const csvBody = [headers.join(','), ...rows].join('\r\n');
        const fileSha256 = crypto.createHash('sha256').update(csvBody, 'utf8').digest('hex');
        res.setHeader('X-Zyrquen-File-Sha256', fileSha256);
        res.setHeader('Content-Type', 'text/csv; charset=utf-8');
        res.status(200).send(csvBody);
        return;
      }

      const jsonBody = JSON.stringify(exportData, null, 2);
      const fileSha256 = crypto.createHash('sha256').update(jsonBody, 'utf8').digest('hex');
      res.setHeader('X-Zyrquen-File-Sha256', fileSha256);
      res.setHeader('Content-Type', 'application/json; charset=utf-8');
      res.status(200).send(jsonBody);
    }
  );

  app.patch(
    '/api/admin/users/:id/role',
    requireAuth,
    requireAdmin,
    async (req: AuthedRequest, res: Response) => {
      const role = req.body?.role === 'admin' ? 'admin' : 'user';
      if (req.params.id === req.user!.id && role !== 'admin') {
        res.status(400).json({ error: 'Cannot demote your own active administrator account.' });
        return;
      }
      const updated = await runPythonScript<{ ok: boolean }>('db_bridge.py', {
        action: 'admin_user_role',
        payload: { target_user_id: req.params.id, role },
      });
      if (!updated.ok) {
        res.status(404).json({ error: 'User not found' });
        return;
      }
      await runPythonScript('db_bridge.py', {
        action: 'log_audit',
        payload: {
          actor_id: req.user!.id,
          actor_email: req.user!.email,
          action: 'ROLE_UPDATED',
          target: req.params.id,
          outcome: role.toUpperCase(),
        },
      });
      res.json({ ok: true });
    }
  );

  app.patch(
    '/api/admin/tools/:toolId',
    requireAuth,
    requireAdmin,
    async (req: AuthedRequest, res: Response) => {
      const permissionMode = req.body?.permission_mode ? String(req.body.permission_mode) : undefined;
      const enabled = typeof req.body?.enabled === 'boolean' ? req.body.enabled : undefined;
      const quotaDaily =
        req.body?.quota_daily !== undefined ? Number(req.body.quota_daily) : undefined;
      const endpointAllowlist = Array.isArray(req.body?.endpoint_allowlist)
        ? req.body.endpoint_allowlist.map(String)
        : undefined;

      const updated = await runPythonScript<{ ok: boolean; error?: string; tool?: Record<string, unknown> }>(
        'db_bridge.py',
        {
          action: 'admin_tools_update',
          payload: {
            tool_id: req.params.toolId,
            permission_mode: permissionMode,
            enabled,
            quota_daily: quotaDaily,
            endpoint_allowlist: endpointAllowlist,
          },
        }
      );
      if (!updated.ok) {
        res.status(400).json({ error: updated.error || 'Failed to update tool policy' });
        return;
      }
      await runPythonScript('db_bridge.py', {
        action: 'log_audit',
        payload: {
          actor_id: req.user!.id,
          actor_email: req.user!.email,
          action: 'ADMIN_TOOL_POLICY_UPDATED',
          target: req.params.toolId,
          outcome: String(updated.tool?.permission_mode || 'UPDATED').toUpperCase(),
        },
      });
      res.json(updated);
    }
  );

  app.post(
    '/api/admin/tool-invocations/:invocationId/decide',
    requireAuth,
    requireAdmin,
    async (req: AuthedRequest, res: Response) => {
      const decision = req.body?.decision === 'reject' ? 'reject' : 'approve';
      const result = await runPythonScript<{ ok: boolean; error?: string; status?: string }>(
        'db_bridge.py',
        {
          action: 'admin_tool_decide',
          payload: {
            invocation_id: req.params.invocationId,
            decision,
            admin_email: req.user!.email,
          },
        }
      );
      if (!result.ok) {
        res.status(400).json({ error: result.error || 'Tool decision failed' });
        return;
      }
      await runPythonScript('db_bridge.py', {
        action: 'log_audit',
        payload: {
          actor_id: req.user!.id,
          actor_email: req.user!.email,
          action: `TOOL_GATE_${decision.toUpperCase()}`,
          target: req.params.invocationId,
          outcome: String(result.status || decision.toUpperCase()),
        },
      });
      res.json(result);
    }
  );

  app.post(
    '/api/admin/experiments/:id/decide',
    requireAuth,
    requireAdmin,
    async (req: AuthedRequest, res: Response) => {
      const expId = String(req.params.id || '').trim().slice(0, 64);
      const decision = req.body?.decision === 'reject' ? 'reject' : 'approve';
      const result = await runPythonScript<{
        ok: boolean;
        error?: string;
        experiment?: Record<string, unknown>;
      }>('zyrquen_core.py', {
        cmd: 'decide_experiment',
        payload: {
          experiment_id: expId,
          decision,
          admin_email: req.user!.email,
          admin_id: req.user!.id,
        },
      });
      if (!result.ok) {
        res.status(400).json({ error: result.error || 'Experiment decision failed' });
        return;
      }
      await runPythonScript('db_bridge.py', {
        action: 'log_audit',
        payload: {
          actor_id: req.user!.id,
          actor_email: req.user!.email,
          action: `EXPERIMENT_GATE_${decision.toUpperCase()}`,
          target: expId,
          outcome: String(result.experiment?.approval_status || decision.toUpperCase()),
        },
      });
      res.json(result);
    }
  );

  app.post(
    '/api/admin/kg-proposals/:id/decide',
    requireAuth,
    requireAdmin,
    async (req: AuthedRequest, res: Response) => {
      const proposalId = String(req.params.id || '').trim().slice(0, 64);
      const decision = req.body?.decision === 'reject' ? 'reject' : 'approve';
      const reason = req.body?.reason ? String(req.body.reason).trim().slice(0, 240) : undefined;
      const result = await runPythonScript<{
        ok: boolean;
        error?: string;
        proposal?: Record<string, unknown>;
        committed_triples?: number;
      }>('zyrquen_core.py', {
        cmd: 'decide_kg_proposal',
        payload: {
          proposal_id: proposalId,
          decision,
          admin_email: req.user!.email,
          admin_id: req.user!.id,
          reason,
        },
      });
      if (!result.ok) {
        res.status(400).json({ error: result.error || 'Knowledge Graph proposal decision failed' });
        return;
      }
      await runPythonScript('db_bridge.py', {
        action: 'log_audit',
        payload: {
          actor_id: req.user!.id,
          actor_email: req.user!.email,
          action: `KG_INGEST_GATE_${decision.toUpperCase()}`,
          target: proposalId,
          outcome: String(result.proposal?.status || decision.toUpperCase()),
        },
      });
      res.json(result);
    }
  );

  app.post(
    '/api/admin/tool-center-invocations/:invocationId/decide',
    requireAuth,
    requireAdmin,
    async (req: AuthedRequest, res: Response) => {
      const rawDecision = req.body?.decision;
      if (rawDecision !== 'approve' && rawDecision !== 'reject') {
        res.status(400).json({ ok: false, status: 'BLOCKED', error: "decision must be 'approve' or 'reject'." });
        return;
      }
      const decision = rawDecision;
      const result = await runPythonScript<{ ok: boolean; error?: string; status?: string }>(
        'db_bridge.py',
        {
          action: 'tool_center_decide',
          payload: {
            invocation_id: String(req.params.invocationId || '').trim().slice(0, 64),
            decision,
            admin_email: req.user!.email,
          },
        }
      );
      if (!result.ok) {
        res.status(400).json({ error: result.error || 'Tool Center invocation decision failed' });
        return;
      }
      res.json(result);
    }
  );

  app.post(
    '/api/admin/improvement-proposals/:id/decide',
    requireAuth,
    requireAdmin,
    async (req: AuthedRequest, res: Response) => {
      const proposalId = String(req.params.id || '').trim().slice(0, 64);
      const rawDecision = req.body?.decision;
      if (rawDecision !== 'approve' && rawDecision !== 'reject') {
        res.status(400).json({ ok: false, status: 'BLOCKED', error: "decision must be 'approve' or 'reject'." });
        return;
      }
      const decision = rawDecision;
      const reason = req.body?.reason ? String(req.body.reason).trim().slice(0, 240) : undefined;
      const result = await runPythonScript<{ ok: boolean; error?: string; status?: string }>(
        'db_bridge.py',
        {
          action: 'tool_center_decide_improvement',
          payload: {
            proposal_id: proposalId,
            decision,
            admin_email: req.user!.email,
            admin_id: req.user!.id,
            reason,
          },
        }
      );
      if (!result.ok) {
        res.status(400).json({ error: result.error || 'Improvement proposal decision failed' });
        return;
      }
      res.json(result);
    }
  );

  // RealityCheck — RestoreProof (Sandbox & Full Control Center)
  type RestoreProofBridgeResult = {
    ok: boolean;
    status_code?: number;
    error?: string;
    [key: string]: unknown;
  };

  async function callRestoreProofBridge(
    action: string,
    payload: Record<string, unknown>,
    res: Response,
    successStatus = 200
  ): Promise<void> {
    try {
      const result = await runPythonScript<RestoreProofBridgeResult>('db_bridge.py', {
        action,
        payload,
      });
      if (!result || typeof result !== 'object' || !result.ok) {
        const code = typeof result?.status_code === 'number' ? result.status_code : 400;
        res.status(code).json({
          ok: false,
          error: result?.error || `RestoreProof action failed (${action})`,
        });
        return;
      }
      res.status(successStatus).json(result);
    } catch (err) {
      sendRouteError(res, err, 500, 'RestoreProof bridge failure');
    }
  }

  app.get('/api/restoreproof/status', requireAuth, async (_req: AuthedRequest, res: Response) => {
    await callRestoreProofBridge('restoreproof_status', {}, res, 200);
  });

  app.post(
    '/api/restoreproof/verify-scenario',
    requireAuth,
    async (req: AuthedRequest, res: Response) => {
      const scenario = String(req.body?.scenario || '').trim();
      const allowedScenarios = new Set([
        'valid_sqlite_backup',
        'corrupt_archive',
        'missing_tampered_file',
        'failed_health_check',
        'run_all_3_failures',
      ]);
      if (!allowedScenarios.has(scenario)) {
        res.status(400).json({ ok: false, error: `Unsupported scenario: ${scenario || '(empty)'}` });
        return;
      }
      await callRestoreProofBridge(
        'restoreproof_verify_scenario',
        { scenario, actor: req.user!.email },
        res,
        201
      );
    }
  );

  app.post(
    '/api/restoreproof/verify-bundle',
    requireAuth,
    async (req: AuthedRequest, res: Response) => {
      await callRestoreProofBridge(
        'restoreproof_verify_bundle',
        {
          sourceName: req.body?.sourceName,
          backupType: req.body?.backupType,
          files: req.body?.files,
          minFiles: req.body?.minFiles,
          simulateTamper: req.body?.simulateTamper,
          actor: req.user!.email,
        },
        res,
        201
      );
    }
  );

  app.delete('/api/restoreproof/history', requireAuth, async (_req: AuthedRequest, res: Response) => {
    await callRestoreProofBridge('restoreproof_history_clear', {}, res, 200);
  });

  app.get(
    '/api/restoreproof/control/overview',
    requireAuth,
    async (req: AuthedRequest, res: Response) => {
      await callRestoreProofBridge(
        'rp_control_overview',
        { actor: req.user!.email },
        res,
        200
      );
    }
  );

  app.post(
    '/api/restoreproof/control/backups',
    requireAuth,
    async (req: AuthedRequest, res: Response) => {
      await callRestoreProofBridge(
        'rp_control_create_backup',
        {
          name: req.body?.name,
          preset: req.body?.preset,
          uri: req.body?.uri,
          backup_format: req.body?.backup_format,
          actor: req.user!.email,
        },
        res,
        201
      );
    }
  );

  app.post(
    '/api/restoreproof/control/backups/:id/check',
    requireAuth,
    async (req: AuthedRequest, res: Response) => {
      await callRestoreProofBridge(
        'rp_control_check_backup',
        {
          backup_id: String(req.params.id || '').trim().slice(0, 64),
          actor: req.user!.email,
        },
        res,
        200
      );
    }
  );

  app.delete(
    '/api/restoreproof/control/backups/:id',
    requireAuth,
    async (req: AuthedRequest, res: Response) => {
      await callRestoreProofBridge(
        'rp_control_delete_backup',
        {
          backup_id: String(req.params.id || '').trim().slice(0, 64),
          actor: req.user!.email,
        },
        res,
        200
      );
    }
  );

  app.post(
    '/api/restoreproof/control/targets',
    requireAuth,
    async (req: AuthedRequest, res: Response) => {
      await callRestoreProofBridge(
        'rp_control_create_target',
        {
          name: req.body?.name,
          engine: req.body?.engine,
          isolation_mode: req.body?.isolation_mode,
          target_dbname: req.body?.target_dbname,
          host: req.body?.host,
          port: req.body?.port,
          user: req.body?.user,
          drop_after_verify: req.body?.drop_after_verify,
          actor: req.user!.email,
        },
        res,
        201
      );
    }
  );

  app.delete(
    '/api/restoreproof/control/targets/:id',
    requireAuth,
    async (req: AuthedRequest, res: Response) => {
      await callRestoreProofBridge(
        'rp_control_delete_target',
        {
          target_id: String(req.params.id || '').trim().slice(0, 64),
          actor: req.user!.email,
        },
        res,
        200
      );
    }
  );

  app.post(
    '/api/restoreproof/control/verifications',
    requireAuth,
    async (req: AuthedRequest, res: Response) => {
      await callRestoreProofBridge(
        'rp_control_start_verification',
        {
          backup_source_id: req.body?.backup_source_id,
          target_id: req.body?.target_id,
          target_dbname: req.body?.target_dbname,
          isolation_mode: req.body?.isolation_mode,
          min_total_rows: req.body?.min_total_rows,
          required_tables: req.body?.required_tables,
          priority: req.body?.priority,
          timeout_sec: req.body?.timeout_sec,
          max_retries: req.body?.max_retries,
          drop_after_verify: req.body?.drop_after_verify,
          skip_sha256: req.body?.skip_sha256,
          expected_sha256: req.body?.expected_sha256,
          worker_id: req.body?.worker_id,
          actor: req.user!.email,
        },
        res,
        201
      );
    }
  );

  app.post(
    '/api/restoreproof/control/runs/:id/cancel',
    requireAuth,
    async (req: AuthedRequest, res: Response) => {
      await callRestoreProofBridge(
        'rp_control_cancel_run',
        {
          run_id: String(req.params.id || '').trim().slice(0, 64),
          actor: req.user!.email,
        },
        res,
        200
      );
    }
  );

  app.post(
    '/api/restoreproof/control/runs/:id/retry',
    requireAuth,
    async (req: AuthedRequest, res: Response) => {
      await callRestoreProofBridge(
        'rp_control_retry_run',
        {
          run_id: String(req.params.id || '').trim().slice(0, 64),
          force: Boolean(req.body?.force),
          actor: req.user!.email,
        },
        res,
        201
      );
    }
  );

  app.get(
    '/api/restoreproof/control/compare',
    requireAuth,
    async (req: AuthedRequest, res: Response) => {
      await callRestoreProofBridge(
        'rp_control_compare_runs',
        {
          run_a: String(req.query.a || '').trim().slice(0, 64),
          run_b: String(req.query.b || '').trim().slice(0, 64),
          actor: req.user!.email,
        },
        res,
        200
      );
    }
  );

  app.post(
    '/api/restoreproof/control/workers',
    requireAuth,
    requireAdmin,
    async (req: AuthedRequest, res: Response) => {
      await callRestoreProofBridge(
        'rp_control_save_worker',
        {
          id: req.body?.id,
          name: req.body?.name,
          endpoint: req.body?.endpoint,
          isolation_modes: req.body?.isolation_modes,
          max_concurrent: req.body?.max_concurrent,
          status: req.body?.status,
          actor: req.user!.email,
        },
        res,
        200
      );
    }
  );

  app.put(
    '/api/restoreproof/control/policies',
    requireAuth,
    requireAdmin,
    async (req: AuthedRequest, res: Response) => {
      await callRestoreProofBridge(
        'rp_control_update_policies',
        {
          ...((req.body as Record<string, unknown>) || {}),
          actor: req.user!.email,
        },
        res,
        200
      );
    }
  );

  app.post(
    '/api/restoreproof/control/assistant/command',
    requireAuth,
    async (req: AuthedRequest, res: Response) => {
      await callRestoreProofBridge(
        'rp_control_assistant_command',
        {
          message: req.body?.message,
          confirm_execution: Boolean(req.body?.confirm_execution),
          context_run_id: req.body?.context_run_id,
          context_backup_id: req.body?.context_backup_id,
          actor: req.user!.email,
        },
        res,
        200
      );
    }
  );

  app.use('/api', (err: unknown, _req: Request, res: Response, next: NextFunction) => {
    if (res.headersSent) {
      next(err);
      return;
    }
    if (err instanceof PythonBackendUnavailableError) {
      res.status(503).json({
        ok: false,
        error: err.message,
        code: err.code,
        nativeCore: 'offline',
      });
      return;
    }
    res.status(500).json({
      ok: false,
      error: err instanceof Error ? err.message : 'Internal server error',
    });
  });

  const isProductionEnv =
    process.env.NODE_ENV === 'production' ||
    (Boolean(process.env.K_SERVICE) && process.env.NODE_ENV !== 'development');
  const shouldAttachVite = options.attachVite ?? !isProductionEnv;
  if (shouldAttachVite) {
    const { createServer: createViteServer } = await import('vite');
    const disableHmr =
      process.env.DISABLE_HMR === 'true' || Boolean(process.env.K_SERVICE);
    const vite = await createViteServer({
      server: {
        middlewareMode: true,
        ...(disableHmr ? { hmr: false, ws: false, watch: null } : {}),
      },
      appType: 'spa',
    });
    if (disableHmr) {
      app.get('/@vite/client', async (_req, res, next) => {
        try {
          const transformed = await vite.transformRequest('/@vite/client');
          if (!transformed) {
            next();
            return;
          }
          const noWsCode = transformed.code.replace(
            /const createWebSocketModuleRunnerTransport\s*=\s*\(([^)]*)\)\s*=>\s*\{/,
            'const createWebSocketModuleRunnerTransport = () => ({ async connect() {}, disconnect() {}, send() {} });\nconst _unusedWebSocketModuleRunnerTransport = ($1) => {'
          );
          res
            .status(200)
            .type('application/javascript')
            .set('Cache-Control', 'no-store')
            .send(noWsCode);
        } catch (err) {
          next(err);
        }
      });
    }
    app.use(vite.middlewares);
  } else if (isProductionEnv) {
    const distDir = path.resolve(__dirname, 'dist');
    app.use(
      express.static(distDir, {
        maxAge: '7d',
        setHeaders: (res, filePath) => {
          if (filePath.endsWith(`${path.sep}index.html`)) {
            res.setHeader('Cache-Control', 'no-cache');
          } else if (filePath.includes(`${path.sep}assets${path.sep}`)) {
            res.setHeader('Cache-Control', 'public, max-age=31536000, immutable');
          }
        },
      })
    );
    app.get('*', (_req, res) => {
      const indexFile = path.resolve(distDir, 'index.html');
      if (fs.existsSync(indexFile)) {
        res.sendFile(indexFile);
      } else {
        res.status(404).send('Build output missing. Run npm run build.');
      }
    });
  }

  return app;
}

async function startServer() {
  const app = await createApp();
  app.listen(PORT, '0.0.0.0', () => {
    console.log(`ZYRQUEN server listening on http://0.0.0.0:${PORT}`);
  });
}

const isDirectEntry =
  Boolean(process.argv[1]) &&
  path.resolve(process.argv[1]) === __filename &&
  process.env.ZYRQUEN_NO_AUTOSTART !== '1';

if (isDirectEntry) {
  startServer().catch((err) => {
    console.error('Failed to start ZYRQUEN server:', err);
    process.exit(1);
  });
}
