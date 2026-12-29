import { createHash } from 'node:crypto';
import { probeAndroidToolchain, type AndroidToolchainStatus } from './appBuilder.ts';
import { evaluateExecutionGates, type ExecutionGateSnapshot } from './executionBridge.ts';
import { ownerNamespaceSegment } from './terminalEvidence.ts';

export type AndroidBuildVariant = 'debug' | 'release';

export interface ApkInspectionResult {
  valid: boolean;
  sizeBytes: number;
  sha256: string;
  sha256Matched: boolean | null;
  entryCount: number;
  hasAndroidManifest: boolean;
  hasDex: boolean;
  hasSignatureEntry: boolean;
  unsafeEntries: string[];
  errors: string[];
}

export interface AndroidBuildReadiness {
  status: 'ANDROID_BUILD_BLOCKED' | 'READY_FOR_ANDROID_BUILD';
  toolchain: AndroidToolchainStatus;
  blockers: string[];
  variant: AndroidBuildVariant;
  ownerHash: string;
  workspaceId: string;
  plannedSteps: string[];
  approved: false;
  executionAllowed: false;
  checkedAt: string;
}

const MAX_APK_BYTES = 250 * 1024 * 1024;
const ZIP_LOCAL_SIG = 0x04034b50;
const ZIP_CENTRAL_SIG = 0x02014b50;
const ZIP_EOCD_SIG = 0x06054b50;

function isSafeArchiveEntry(name: string): boolean {
  if (!name || name.includes('\0') || name.includes('\\')) return false;
  if (name.startsWith('/')) return false;
  const parts = name.split('/');
  return !parts.some((p) => p === '..');
}

/**
 * Pure read-only APK/ZIP structural verifier — parses central directory without extracting
 * anything to disk (prevents Zip Slip) and validates required Android package markers.
 */
export function verifyApkArtifact(buffer: Buffer, expectedSha256?: string): ApkInspectionResult {
  const sha256 = createHash('sha256').update(buffer).digest('hex');
  const sha256Matched = expectedSha256 ? sha256 === expectedSha256.trim().toLowerCase() : null;
  const errors: string[] = [];
  const unsafeEntries: string[] = [];
  let entryCount = 0;
  let hasAndroidManifest = false;
  let hasDex = false;
  let hasSignatureEntry = false;

  if (buffer.byteLength === 0) {
    errors.push('EMPTY_ARTIFACT');
  } else if (buffer.byteLength > MAX_APK_BYTES) {
    errors.push('ARTIFACT_TOO_LARGE');
  } else if (buffer.byteLength < 22 || buffer.readUInt32LE(0) !== ZIP_LOCAL_SIG) {
    errors.push('INVALID_ZIP_MAGIC');
  } else {
    // Locate End of Central Directory (search backward within ZIP max comment window).
    const minOffset = Math.max(0, buffer.byteLength - 65557);
    let eocdOffset = -1;
    for (let i = buffer.byteLength - 22; i >= minOffset; i -= 1) {
      if (buffer.readUInt32LE(i) === ZIP_EOCD_SIG) {
        eocdOffset = i;
        break;
      }
    }
    if (eocdOffset < 0) {
      errors.push('ZIP_EOCD_MISSING');
    } else {
      const cdOffset = buffer.readUInt32LE(eocdOffset + 16);
      const cdSize = buffer.readUInt32LE(eocdOffset + 12);
      const expectedTotal = buffer.readUInt16LE(eocdOffset + 10);
      if (cdOffset + cdSize > eocdOffset) {
        errors.push('ZIP_CENTRAL_DIR_OUT_OF_BOUNDS');
      } else {
        let cursor = cdOffset;
        const end = cdOffset + cdSize;
        while (cursor + 46 <= end && entryCount < 20_000) {
          if (buffer.readUInt32LE(cursor) !== ZIP_CENTRAL_SIG) {
            errors.push('ZIP_CENTRAL_ENTRY_CORRUPT');
            break;
          }
          const nameLen = buffer.readUInt16LE(cursor + 28);
          const extraLen = buffer.readUInt16LE(cursor + 30);
          const commentLen = buffer.readUInt16LE(cursor + 32);
          const nameStart = cursor + 46;
          const nameEnd = nameStart + nameLen;
          if (nameEnd > buffer.byteLength) {
            errors.push('ZIP_ENTRY_NAME_TRUNCATED');
            break;
          }
          const name = buffer.subarray(nameStart, nameEnd).toString('utf8');
          if (!isSafeArchiveEntry(name)) {
            unsafeEntries.push(name);
          }
          if (name === 'AndroidManifest.xml') hasAndroidManifest = true;
          if (/^classes\d*\.dex$/.test(name)) hasDex = true;
          if (/^META-INF\/.+\.(RSA|DSA|EC|SF)$/i.test(name)) hasSignatureEntry = true;
          entryCount += 1;
          cursor = nameEnd + extraLen + commentLen;
        }
        if (entryCount !== expectedTotal && errors.length === 0) {
          errors.push('ZIP_ENTRY_COUNT_MISMATCH');
        }
      }
    }
  }

  if (unsafeEntries.length > 0) errors.push('UNSAFE_ARCHIVE_ENTRIES');
  if (errors.length === 0 && !hasAndroidManifest) errors.push('ANDROID_MANIFEST_MISSING');
  if (errors.length === 0 && !hasDex) errors.push('ANDROID_DEX_MISSING');
  if (sha256Matched === false) errors.push('SHA256_MISMATCH');

  return {
    valid: errors.length === 0,
    sizeBytes: buffer.byteLength,
    sha256,
    sha256Matched,
    entryCount,
    hasAndroidManifest,
    hasDex,
    hasSignatureEntry,
    unsafeEntries,
    errors,
  };
}

export function createAndroidBuildPlan(
  workspaceId: string,
  ownerSubject: string,
  variant: AndroidBuildVariant,
  gates: ExecutionGateSnapshot,
): AndroidBuildReadiness {
  const toolchain = probeAndroidToolchain();
  const gateBlockers = evaluateExecutionGates(gates);
  const blockers = [...new Set([...gateBlockers, ...toolchain.blockers])];
  const gradleTask = variant === 'release' ? 'assembleRelease' : 'assembleDebug';

  return {
    status: blockers.length === 0 ? 'READY_FOR_ANDROID_BUILD' : 'ANDROID_BUILD_BLOCKED',
    toolchain,
    blockers,
    variant,
    ownerHash: ownerNamespaceSegment(ownerSubject),
    workspaceId,
    plannedSteps: [
      'verify_web_dist_bundle',
      'sync_capacitor_android_project',
      `gradle_${gradleTask}`,
      'verify_apk_manifest_dex_sha256',
      'export_signed_artifact_manifest',
    ],
    approved: false,
    executionAllowed: false,
    checkedAt: new Date().toISOString(),
  };
}
