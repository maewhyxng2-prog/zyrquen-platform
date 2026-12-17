export type VerificationAlertOutcome = 'pass' | 'fail';

export interface VerificationToastItem {
  id: string;
  outcome: VerificationAlertOutcome;
  title: string;
  detail: string;
  timestamp: string;
}

const MUTE_STORAGE_KEY = 'zyrquen_verification_sound_muted';

export function readAudioMutePreference(): boolean {
  try {
    if (typeof window === 'undefined' || !window.localStorage) return false;
    return window.localStorage.getItem(MUTE_STORAGE_KEY) === 'true';
  } catch {
    return false;
  }
}

export function writeAudioMutePreference(muted: boolean): void {
  try {
    if (typeof window === 'undefined' || !window.localStorage) return;
    window.localStorage.setItem(MUTE_STORAGE_KEY, muted ? 'true' : 'false');
  } catch {
    // Ignore storage quota or restricted context errors
  }
}

export function playVerificationAlertSound(
  outcome: VerificationAlertOutcome,
  muted: boolean
): boolean {
  if (muted || typeof window === 'undefined') return false;

  try {
    const win = window as unknown as {
      AudioContext?: typeof AudioContext;
      webkitAudioContext?: typeof AudioContext;
    };
    const AudioCtx = win.AudioContext || win.webkitAudioContext;
    if (typeof AudioCtx !== 'function') return false;

    const ctx = new AudioCtx();
    const now = ctx.currentTime;

    const scheduleTone = (
      freq: number,
      startOffset: number,
      durationSec: number,
      type: OscillatorType,
      peakGain: number
    ) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = type;
      osc.frequency.setValueAtTime(freq, now + startOffset);
      gain.gain.setValueAtTime(0.0001, now + startOffset);
      gain.gain.exponentialRampToValueAtTime(peakGain, now + startOffset + 0.015);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + startOffset + durationSec);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now + startOffset);
      osc.stop(now + startOffset + durationSec + 0.01);
    };

    if (outcome === 'pass') {
      // Subtle ascending two-tone confirmation chime
      scheduleTone(523.25, 0, 0.09, 'sine', 0.04);
      scheduleTone(659.25, 0.085, 0.13, 'sine', 0.045);
    } else {
      // Subtle low descending pulse for failures / blocked runs
      scheduleTone(329.63, 0, 0.11, 'triangle', 0.045);
      scheduleTone(246.94, 0.1, 0.15, 'triangle', 0.05);
    }

    if (typeof window.setTimeout === 'function') {
      window.setTimeout(() => {
        if (typeof ctx.close === 'function' && ctx.state !== 'closed') {
          ctx.close().catch(() => {});
        }
      }, 400);
    }
    return true;
  } catch {
    return false;
  }
}

export function downloadFormattedJson(filename: string, data: unknown): void {
  const serialized = JSON.stringify(data, null, 2);
  let url: string | null = null;
  let revokeObjectUrl = false;
  if (typeof URL !== 'undefined' && typeof URL.createObjectURL === 'function') {
    try {
      const blob = new Blob([serialized], { type: 'application/json;charset=utf-8' });
      url = URL.createObjectURL(blob);
      revokeObjectUrl = true;
    } catch {
      url = null;
    }
  }
  if (!url) {
    url = `data:application/json;charset=utf-8,${encodeURIComponent(serialized)}`;
  }
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  anchor.style.display = 'none';
  document.body.appendChild(anchor);
  anchor.click();
  document.body.removeChild(anchor);
  if (revokeObjectUrl && typeof URL.revokeObjectURL === 'function') {
    URL.revokeObjectURL(url);
  }
}
