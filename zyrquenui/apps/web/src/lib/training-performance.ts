import type { TrainingRunSummary, TrainingTelemetryPayload } from "./types";

export type TrainingChartSeriesPoint = {
  index: number;
  step: number;
  stepLabel: string;
  trainLoss: number | null;
  valLoss: number | null;
  accuracyPct: number | null;
  learningRate: number | null;
  tokensPerSec: number | null;
  wallTimeIso: string | null;
  diverged: boolean;
  hasCheckpoint: boolean;
};

export type TrainingPerformanceSummary = {
  pointCount: number;
  latestStep: number | null;
  latestLoss: number | null;
  bestLoss: number | null;
  lossDelta: number | null;
  latestValLoss: number | null;
  bestValLoss: number | null;
  latestAccuracyPct: number | null;
  bestAccuracyPct: number | null;
  accuracyDeltaPct: number | null;
  latestLearningRate: number | null;
  hasTrainLoss: boolean;
  hasValLoss: boolean;
  hasAccuracy: boolean;
  checkpointSteps: number[];
  divergedCount: number;
};

export type TrainingPerformanceSeries = {
  points: TrainingChartSeriesPoint[];
  summary: TrainingPerformanceSummary;
};

function asFiniteNumber(value: unknown): number | null {
  if (typeof value === "number" && Number.isFinite(value)) {
    return value;
  }
  if (typeof value === "string" && value.trim() !== "") {
    const parsed = Number(value);
    if (Number.isFinite(parsed)) return parsed;
  }
  return null;
}

function readFirstNumber(
  record: Record<string, unknown>,
  keys: readonly string[],
): number | null {
  for (const key of keys) {
    const val = asFiniteNumber(record[key]);
    if (val !== null) return val;
  }
  return null;
}

function normalizeAccuracyPct(record: Record<string, unknown>): number | null {
  const pctDirect = readFirstNumber(record, [
    "accuracy_pct",
    "val_accuracy_pct",
    "eval_accuracy_pct",
    "pass_rate_pct",
  ]);
  if (pctDirect !== null) {
    return Math.max(0, Math.min(100, Number(pctDirect.toFixed(2))));
  }

  const raw = readFirstNumber(record, [
    "accuracy",
    "val_accuracy",
    "eval_accuracy",
    "train_accuracy",
    "pass_rate",
    "unseen_pass_rate",
    "exec_pass_rate",
  ]);
  if (raw === null) return null;

  const pct = raw >= 0 && raw <= 1 ? raw * 100 : raw;
  return Math.max(0, Math.min(100, Number(pct.toFixed(2))));
}

function formatWallTime(record: Record<string, unknown>): string | null {
  const ts = record.timestamp ?? record.created_at;
  if (typeof ts === "string" && ts.trim()) {
    const parsed = new Date(ts);
    if (!Number.isNaN(parsed.getTime())) {
      return parsed.toISOString();
    }
  }
  const wallTime = asFiniteNumber(record.wall_time);
  if (wallTime !== null && wallTime > 0) {
    const millis = wallTime > 1e12 ? wallTime : wallTime * 1000;
    const parsed = new Date(millis);
    if (!Number.isNaN(parsed.getTime())) {
      return parsed.toISOString();
    }
  }
  return null;
}

export function buildTrainingPerformanceSeries(
  telemetry: TrainingTelemetryPayload | null,
): TrainingPerformanceSeries {
  if (!telemetry || !Array.isArray(telemetry.metrics)) {
    return {
      points: [],
      summary: {
        pointCount: 0,
        latestStep: null,
        latestLoss: null,
        bestLoss: null,
        lossDelta: null,
        latestValLoss: null,
        bestValLoss: null,
        latestAccuracyPct: null,
        bestAccuracyPct: null,
        accuracyDeltaPct: null,
        latestLearningRate: null,
        hasTrainLoss: false,
        hasValLoss: false,
        hasAccuracy: false,
        checkpointSteps: [],
        divergedCount: 0,
      },
    };
  }

  const checkpointStepSet = new Set<number>(
    (telemetry.checkpoints ?? [])
      .map((c) => c.step)
      .filter((step) => typeof step === "number" && Number.isFinite(step)),
  );

  const rawPoints = telemetry.metrics.map((raw, idx): TrainingChartSeriesPoint => {
    const rec = raw && typeof raw === "object" ? raw : {};
    const step =
      readFirstNumber(rec, ["step", "global_step", "iteration", "epoch"]) ?? idx + 1;
    const trainLoss = readFirstNumber(rec, [
      "loss",
      "train_loss",
      "corpus_probe_loss",
    ]);
    const valLoss = readFirstNumber(rec, [
      "val_loss",
      "eval_loss",
      "unseen_loss",
      "validation_loss",
    ]);
    const accuracyPct = normalizeAccuracyPct(rec);
    const learningRate = readFirstNumber(rec, [
      "lr",
      "learning_rate",
      "effective_lr",
    ]);
    const tokensPerSec = readFirstNumber(rec, ["tokens_per_sec", "tok_s"]);
    const diverged =
      rec.diverged === true ||
      rec.is_finite === false ||
      (rec.loss !== undefined && rec.loss !== null && trainLoss === null);

    return {
      index: idx + 1,
      step,
      stepLabel: `Step ${step}`,
      trainLoss: trainLoss !== null ? Number(trainLoss.toFixed(4)) : null,
      valLoss: valLoss !== null ? Number(valLoss.toFixed(4)) : null,
      accuracyPct,
      learningRate,
      tokensPerSec: tokensPerSec !== null ? Number(tokensPerSec.toFixed(1)) : null,
      wallTimeIso: formatWallTime(rec),
      diverged,
      hasCheckpoint: checkpointStepSet.has(step),
    };
  });

  const sorted = [...rawPoints].sort((a, b) => a.step - b.step || a.index - b.index);
  const points = sorted.map((point, i) => ({ ...point, index: i + 1 }));

  const trainLosses = points
    .map((p) => p.trainLoss)
    .filter((v): v is number => v !== null);
  const valLosses = points
    .map((p) => p.valLoss)
    .filter((v): v is number => v !== null);
  const accuracies = points
    .map((p) => p.accuracyPct)
    .filter((v): v is number => v !== null);
  const lrs = points
    .map((p) => p.learningRate)
    .filter((v): v is number => v !== null);

  const latestPoint = points.length > 0 ? points[points.length - 1] : null;
  const firstLoss = trainLosses.length > 0 ? trainLosses[0] : null;
  const latestLoss =
    trainLosses.length > 0 ? trainLosses[trainLosses.length - 1] : null;
  const firstAcc = accuracies.length > 0 ? accuracies[0] : null;
  const latestAcc =
    accuracies.length > 0 ? accuracies[accuracies.length - 1] : null;

  return {
    points,
    summary: {
      pointCount: points.length,
      latestStep: latestPoint ? latestPoint.step : null,
      latestLoss,
      bestLoss: trainLosses.length > 0 ? Math.min(...trainLosses) : null,
      lossDelta:
        firstLoss !== null && latestLoss !== null && trainLosses.length > 1
          ? Number((latestLoss - firstLoss).toFixed(4))
          : null,
      latestValLoss:
        valLosses.length > 0 ? valLosses[valLosses.length - 1] : null,
      bestValLoss: valLosses.length > 0 ? Math.min(...valLosses) : null,
      latestAccuracyPct: latestAcc,
      bestAccuracyPct: accuracies.length > 0 ? Math.max(...accuracies) : null,
      accuracyDeltaPct:
        firstAcc !== null && latestAcc !== null && accuracies.length > 1
          ? Number((latestAcc - firstAcc).toFixed(2))
          : null,
      latestLearningRate: lrs.length > 0 ? lrs[lrs.length - 1] : null,
      hasTrainLoss: trainLosses.length > 0,
      hasValLoss: valLosses.length > 0,
      hasAccuracy: accuracies.length > 0,
      checkpointSteps: Array.from(checkpointStepSet).sort((a, b) => a - b),
      divergedCount: points.filter((p) => p.diverged).length,
    },
  };
}

export function extractRunResultSummary(run: TrainingRunSummary): {
  trainLoss: number | null;
  valLoss: number | null;
  accuracyPct: number | null;
  steps: number | null;
} {
  const res = run.result;
  if (!res || typeof res !== "object") {
    return { trainLoss: null, valLoss: null, accuracyPct: null, steps: null };
  }
  return {
    trainLoss: readFirstNumber(res, ["train_loss", "loss"]),
    valLoss: readFirstNumber(res, ["val_loss", "eval_loss"]),
    accuracyPct: normalizeAccuracyPct(res),
    steps: readFirstNumber(res, ["steps", "global_step"]),
  };
}

export function formatMetricLoss(value: number | null): string {
  if (value === null || !Number.isFinite(value)) return "—";
  return value.toFixed(4);
}

export function formatMetricPct(value: number | null): string {
  if (value === null || !Number.isFinite(value)) return "—";
  return `${value.toFixed(1)}%`;
}

export function formatLearningRate(value: number | null): string {
  if (value === null || !Number.isFinite(value)) return "—";
  if (value === 0) return "0";
  return value < 0.001 ? value.toExponential(2) : value.toFixed(5);
}
