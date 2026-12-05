import crypto from 'crypto';
import fs from 'fs';
import path from 'path';

export const DEFAULT_CHECKPOINTS_DIR = '/content/zyrquen-resume/checkpoints';

export interface CheckpointManifestEntry {
  filename: string;
  sha256: string;
}

export const PR56_CHECKPOINT_MANIFEST: Record<number, CheckpointManifestEntry> = {
  5000: {
    filename: 'v2_teacher_transfer_step5000.json.gz',
    sha256: '76c85f56c615590906bee1f7893e22301f7be1d430130cd2b882e1921d9d72ed',
  },
  6000: {
    filename: 'v2_teacher_transfer_run5000_step6000.json.gz',
    sha256: '3b7f0ed4de259a0b1db2135caf193c074409cadb3a599ae4656cfd4b3dffbca7',
  },
};

export interface VerifiedCheckpointResult {
  verified: boolean;
  step: number;
  filename: string;
  path: string;
  expectedSha256: string;
  actualSha256: string;
  sizeBytes: number;
}

export function verify_checkpoint_hash(
  step: number,
  checkpointsDir: string = DEFAULT_CHECKPOINTS_DIR,
  manifest: Record<number, CheckpointManifestEntry> = PR56_CHECKPOINT_MANIFEST
): VerifiedCheckpointResult {
  const entry = manifest[step];
  if (!entry) {
    throw new Error(`Step ${step} is not recorded in the PR #56 checkpoint manifest.`);
  }
  const filePath = path.join(checkpointsDir, entry.filename);
  if (!fs.existsSync(filePath)) {
    throw new Error(`Checkpoint file not found: ${filePath}`);
  }
  const buf = fs.readFileSync(filePath);
  const actualSha256 = crypto.createHash('sha256').update(buf).digest('hex');
  if (actualSha256.toLowerCase() !== entry.sha256.toLowerCase()) {
    throw new Error(
      `SHA-256 mismatch for step ${step} (${entry.filename}): expected ${entry.sha256}, got ${actualSha256}`
    );
  }
  return {
    verified: true,
    step,
    filename: entry.filename,
    path: filePath,
    expectedSha256: entry.sha256.toLowerCase(),
    actualSha256: actualSha256.toLowerCase(),
    sizeBytes: buf.length,
  };
}
