import { describe, expect, it } from "vitest";
import {
  buildTrainingPerformanceSeries,
  extractRunResultSummary,
  formatLearningRate,
  formatMetricLoss,
  formatMetricPct,
} from "./training-performance";
import type { TrainingRunSummary, TrainingTelemetryPayload } from "./types";

describe("buildTrainingPerformanceSeries", () => {
  it("normalizes step, loss, val_loss, accuracy, and checkpoint markers in ascending step order", () => {
    const telemetry: TrainingTelemetryPayload = {
      run_id: "run-123",
      status: "completed",
      epochs_completed: null,
      checkpoints: [
        { step: 20, file: "ckpt_00000020.pt", size_bytes: 1024, sha256: "a".repeat(64) },
      ],
      metrics: [
        { step: 20, loss: 2.15, val_loss: 2.31, accuracy: 0.48, lr: 0.0002, wall_time: 1732800020 },
        { step: 10, loss: 3.1, val_loss: 3.25, accuracy: 0.25, lr: 0.0003, wall_time: 1732800010 },
      ],
    };

    const { points, summary } = buildTrainingPerformanceSeries(telemetry);
    expect(points.map((p) => p.step)).toEqual([10, 20]);
    expect(points[0]?.accuracyPct).toBe(25);
    expect(points[0]?.hasCheckpoint).toBe(false);
    expect(points[1]?.accuracyPct).toBe(48);
    expect(points[1]?.hasCheckpoint).toBe(true);

    expect(summary.pointCount).toBe(2);
    expect(summary.latestStep).toBe(20);
    expect(summary.latestLoss).toBe(2.15);
    expect(summary.bestLoss).toBe(2.15);
    expect(summary.lossDelta).toBe(-0.95);
    expect(summary.latestValLoss).toBe(2.31);
    expect(summary.latestAccuracyPct).toBe(48);
    expect(summary.bestAccuracyPct).toBe(48);
    expect(summary.accuracyDeltaPct).toBe(23);
    expect(summary.hasTrainLoss).toBe(true);
    expect(summary.hasValLoss).toBe(true);
    expect(summary.hasAccuracy).toBe(true);
    expect(summary.checkpointSteps).toEqual([20]);
  });

  it("handles loss-only telemetry without accuracy or non-finite values safely", () => {
    const telemetry: TrainingTelemetryPayload = {
      run_id: "run-loss-only",
      status: "running",
      epochs_completed: null,
      checkpoints: [],
      metrics: [
        { step: 5, loss: 3.8, learning_rate: 0.0001, is_finite: true },
        { step: 10, loss: null, learning_rate: 0.0001, is_finite: false },
      ],
    };

    const { points, summary } = buildTrainingPerformanceSeries(telemetry);
    expect(points).toHaveLength(2);
    expect(points[1]?.diverged).toBe(true);
    expect(summary.hasTrainLoss).toBe(true);
    expect(summary.hasAccuracy).toBe(false);
    expect(summary.divergedCount).toBe(1);
    expect(formatMetricLoss(summary.latestLoss)).toBe("3.8000");
    expect(formatMetricPct(summary.latestAccuracyPct)).toBe("—");
    expect(formatLearningRate(0.0001)).toBe("1.00e-4");
  });

  it("returns empty series cleanly when telemetry is null", () => {
    const { points, summary } = buildTrainingPerformanceSeries(null);
    expect(points).toEqual([]);
    expect(summary.pointCount).toBe(0);
    expect(summary.latestStep).toBeNull();
  });

  it("extracts run summary metrics when present", () => {
    const run: TrainingRunSummary = {
      id: "run-sum",
      status: "completed",
      dataset_version: "0.1.0",
      created_at: "2026-11-28T00:00:00Z",
      started_at: "2026-11-28T00:00:01Z",
      finished_at: "2026-11-28T00:01:00Z",
      error_message: null,
      result: { steps: 100, train_loss: 1.85, val_loss: 2.02, accuracy: 0.62 },
    };

    expect(extractRunResultSummary(run)).toEqual({
      steps: 100,
      trainLoss: 1.85,
      valLoss: 2.02,
      accuracyPct: 62,
    });
  });
});
