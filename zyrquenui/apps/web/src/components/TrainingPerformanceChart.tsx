"use client";

import { useState, useSyncExternalStore } from "react";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  buildTrainingPerformanceSeries,
  formatLearningRate,
  formatMetricLoss,
  formatMetricPct,
  type TrainingChartSeriesPoint,
} from "@/lib/training-performance";
import type { TrainingRunSummary, TrainingTelemetryPayload } from "@/lib/types";
import { Icon } from "./Icon";
import { Panel } from "./Panel";
import { StatusBadge } from "./StatusBadge";

type ChartViewMode = "combined" | "loss" | "accuracy";

function subscribeClientMount() {
  return () => {};
}

function toneForTelemetryStatus(status: string | undefined): "good" | "warn" | "bad" | "info" | "neutral" {
  switch (status) {
    case "completed":
      return "good";
    case "running":
    case "queued":
      return "info";
    case "failed":
      return "bad";
    default:
      return "neutral";
  }
}

function formatUtcShort(iso: string | null): string | null {
  if (!iso) return null;
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return null;
  return parsed.toLocaleTimeString("th-TH", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

function PerformanceTooltip({
  active,
  payload,
}: {
  active?: boolean;
  payload?: Array<{ payload: TrainingChartSeriesPoint }>;
}) {
  if (!active || !payload || payload.length === 0) return null;
  const point = payload[0]?.payload;
  if (!point) return null;

  const timeLabel = formatUtcShort(point.wallTimeIso);

  return (
    <div className="radar-tooltip">
      <strong>
        Step {point.step.toLocaleString("th-TH")}
        {point.hasCheckpoint ? " · Checkpoint Verified" : ""}
      </strong>
      {timeLabel ? (
        <div className="radar-tooltip-row">
          <span>เวลาบันทึก</span>
          <span className="tabular-nums">{timeLabel}</span>
        </div>
      ) : null}
      <div className="radar-tooltip-row">
        <span>Train Loss</span>
        <strong className="tabular-nums">{formatMetricLoss(point.trainLoss)}</strong>
      </div>
      {point.valLoss !== null ? (
        <div className="radar-tooltip-row">
          <span>Val Loss</span>
          <strong className="tabular-nums">{formatMetricLoss(point.valLoss)}</strong>
        </div>
      ) : null}
      {point.accuracyPct !== null ? (
        <div className="radar-tooltip-row">
          <span>Accuracy</span>
          <strong className="tabular-nums">{formatMetricPct(point.accuracyPct)}</strong>
        </div>
      ) : null}
      {point.learningRate !== null ? (
        <div className="radar-tooltip-row">
          <span>Learning Rate</span>
          <span className="tabular-nums">{formatLearningRate(point.learningRate)}</span>
        </div>
      ) : null}
      {point.tokensPerSec !== null ? (
        <div className="radar-tooltip-row">
          <span>Throughput</span>
          <span className="tabular-nums">{point.tokensPerSec.toLocaleString("th-TH")} tok/s</span>
        </div>
      ) : null}
      {point.diverged ? (
        <div className="radar-tooltip-row">
          <span>สถานะ</span>
          <strong className="workflow-err-note">Diverged (NaN/Inf)</strong>
        </div>
      ) : null}
    </div>
  );
}

export function TrainingPerformanceChart({
  telemetry,
  runs,
  loading,
  selectedRunId,
  onSelectRun,
}: {
  telemetry: TrainingTelemetryPayload | null;
  runs: TrainingRunSummary[];
  loading: boolean;
  selectedRunId: string | null;
  onSelectRun: (runId: string) => void;
}) {
  const mounted = useSyncExternalStore(
    subscribeClientMount,
    () => true,
    () => false,
  );
  const [viewMode, setViewMode] = useState<ChartViewMode>("combined");

  const { points, summary } = buildTrainingPerformanceSeries(telemetry);
  const activeRunId = telemetry?.run_id ?? selectedRunId ?? runs[0]?.id ?? "";
  const activeRun = runs.find((r) => r.id === activeRunId) ?? null;

  const showLossSeries = viewMode === "combined" || viewMode === "loss";
  const showAccuracySeries =
    (viewMode === "combined" && summary.hasAccuracy) || viewMode === "accuracy";

  const stepSetInPoints = new Set(points.map((p) => p.step));
  const visibleCheckpointSteps = summary.checkpointSteps.filter((step) =>
    stepSetInPoints.has(step),
  );

  return (
    <Panel className="workflow-panel training-perf-panel" aria-live="polite">
      <div className="panel-heading">
        <div>
          <div className="eyebrow">
            <Icon name="activity" size={14} />
            <span>TRAINING PERFORMANCE TELEMETRY</span>
          </div>
          <h2>กราฟประสิทธิภาพการฝึกโมเดล (Loss &amp; Accuracy Over Time)</h2>
        </div>

        <div className="training-perf-controls">
          {runs.length > 0 ? (
            <select
              aria-label="เลือก Training Run เพื่อแสดงกราฟ"
              className="settings-select training-perf-select"
              disabled={loading}
              onChange={(e) => {
                if (e.target.value) onSelectRun(e.target.value);
              }}
              value={activeRunId}
            >
              {runs.map((run) => (
                <option key={run.id} value={run.id}>
                  {run.dataset_version} · {run.id.slice(0, 8)} ({run.status})
                </option>
              ))}
            </select>
          ) : null}

          {telemetry ? (
            <StatusBadge tone={toneForTelemetryStatus(telemetry.status)}>
              {telemetry.status}
            </StatusBadge>
          ) : null}

          {activeRunId ? (
            <button
              className="button button-secondary button-compact"
              disabled={loading}
              onClick={() => onSelectRun(activeRunId)}
              type="button"
            >
              {loading ? "กำลังโหลด..." : "รีเฟรช Telemetry"}
            </button>
          ) : null}
        </div>
      </div>

      <div className="training-perf-toolbar">
        <div className="workflow-filter-bar" role="group" aria-label="เลือกชุดตัวชี้วัดบนกราฟ">
          <button
            className={`workflow-filter-btn ${viewMode === "combined" ? "workflow-filter-btn-active" : ""}`}
            onClick={() => setViewMode("combined")}
            type="button"
          >
            ทั้งหมด (Loss &amp; Accuracy)
          </button>
          <button
            className={`workflow-filter-btn ${viewMode === "loss" ? "workflow-filter-btn-active" : ""}`}
            onClick={() => setViewMode("loss")}
            type="button"
          >
            Loss Curve
          </button>
          <button
            className={`workflow-filter-btn ${viewMode === "accuracy" ? "workflow-filter-btn-active" : ""}`}
            onClick={() => setViewMode("accuracy")}
            type="button"
          >
            Accuracy (%)
          </button>
        </div>

        <div className="training-perf-meta">
          {telemetry ? (
            <>
              <span>
                Run <code>{telemetry.run_id.slice(0, 12)}</code>
              </span>
              {activeRun ? (
                <>
                  <span aria-hidden="true">·</span>
                  <span>Dataset {activeRun.dataset_version}</span>
                </>
              ) : null}
              <span aria-hidden="true">·</span>
              <span className="tabular-nums">{summary.pointCount} จุดข้อมูล</span>
            </>
          ) : (
            <span>ดึงข้อมูลจริงจาก GET /training/runs/&#123;id&#125;/telemetry</span>
          )}
        </div>
      </div>

      <div className="training-perf-kpis">
        <div className="training-perf-kpi">
          <span className="metric-label">TRAIN LOSS ล่าสุด</span>
          <strong className="training-perf-kpi-val tabular-nums">
            {formatMetricLoss(summary.latestLoss)}
          </strong>
          <small className="training-perf-kpi-note tabular-nums">
            {summary.bestLoss !== null
              ? `ดีที่สุด ${formatMetricLoss(summary.bestLoss)}${
                  summary.lossDelta !== null
                    ? ` · Δ ${summary.lossDelta >= 0 ? "+" : ""}${summary.lossDelta.toFixed(4)}`
                    : ""
                }`
              : "ยังไม่มีค่า Loss"}
          </small>
        </div>

        <div className="training-perf-kpi">
          <span className="metric-label">VAL LOSS ล่าสุด</span>
          <strong className="training-perf-kpi-val tabular-nums">
            {formatMetricLoss(summary.latestValLoss)}
          </strong>
          <small className="training-perf-kpi-note tabular-nums">
            {summary.bestValLoss !== null
              ? `ดีที่สุด ${formatMetricLoss(summary.bestValLoss)}`
              : "ยังไม่มีค่า Validation Loss"}
          </small>
        </div>

        <div className="training-perf-kpi">
          <span className="metric-label">ACCURACY ล่าสุด</span>
          <strong className="training-perf-kpi-val tabular-nums">
            {formatMetricPct(summary.latestAccuracyPct)}
          </strong>
          <small className="training-perf-kpi-note tabular-nums">
            {summary.bestAccuracyPct !== null
              ? `สูงสุด ${formatMetricPct(summary.bestAccuracyPct)}${
                  summary.accuracyDeltaPct !== null
                    ? ` · Δ ${summary.accuracyDeltaPct >= 0 ? "+" : ""}${summary.accuracyDeltaPct.toFixed(2)}%`
                    : ""
                }`
              : "Telemetry รอบนี้บันทึกเฉพาะ Loss/LR"}
          </small>
        </div>

        <div className="training-perf-kpi">
          <span className="metric-label">STEP &amp; CHECKPOINTS</span>
          <strong className="training-perf-kpi-val tabular-nums">
            {summary.latestStep !== null
              ? `Step ${summary.latestStep.toLocaleString("th-TH")}`
              : "—"}
          </strong>
          <small className="training-perf-kpi-note tabular-nums">
            Checkpoints ผ่านตรวจ {telemetry?.checkpoints.length ?? 0} รายการ
            {summary.latestLearningRate !== null
              ? ` · LR ${formatLearningRate(summary.latestLearningRate)}`
              : ""}
          </small>
        </div>
      </div>

      {loading ? (
        <div className="training-perf-skeleton" aria-label="กำลังโหลดกราฟ Telemetry" />
      ) : !telemetry ? (
        <div className="training-perf-empty">
          <strong>ยังไม่ได้เลือก Telemetry ของงานฝึกโมเดล</strong>
          <p>
            {runs.length > 0
              ? "กดดู Telemetry จากประวัติการฝึกโมเดล หรือโหลดงานล่าสุดเพื่อแสดงกราฟ Loss และ Accuracy"
              : "เมื่อเริ่มงานฝึกโมเดลและระบบบันทึก metrics.jsonl แล้ว กราฟ Loss และ Accuracy จะแสดงที่นี่โดยอัตโนมัติ"}
          </p>
          {runs.length > 0 ? (
            <button
              className="button button-secondary button-compact"
              onClick={() => onSelectRun(runs[0].id)}
              type="button"
            >
              โหลด Telemetry งานล่าสุด
            </button>
          ) : null}
        </div>
      ) : points.length === 0 ? (
        <div className="training-perf-empty">
          <strong>ยังไม่มีจุดข้อมูล Metrics ใน Run {telemetry.run_id.slice(0, 8)}</strong>
          <p>
            สถานะปัจจุบันคือ <code>{telemetry.status}</code> · มี Verified Checkpoints{" "}
            {telemetry.checkpoints.length} รายการ (ระบบไม่สร้างกราฟจำลองเมื่อยังไม่มีค่าจริง)
          </p>
        </div>
      ) : viewMode === "accuracy" && !summary.hasAccuracy ? (
        <div className="training-perf-empty">
          <strong>Telemetry ของ Run นี้ยังไม่ได้บันทึกค่า Accuracy</strong>
          <p>
            ไฟล์ <code>metrics.jsonl</code> ของงานนี้บันทึกเฉพาะ Loss และ Learning Rate
            สามารถสลับไปที่มุมมอง <strong>Loss Curve</strong> เพื่อดูแนวโน้ม Loss ได้ทันที
          </p>
          <button
            className="button button-secondary button-compact"
            onClick={() => setViewMode("loss")}
            type="button"
          >
            สลับเป็น Loss Curve
          </button>
        </div>
      ) : (
        <div
          className="training-perf-chart-wrap"
          role="img"
          aria-label={`กราฟประสิทธิภาพการฝึกโมเดล Run ${telemetry.run_id}`}
        >
          {mounted ? (
            <ResponsiveContainer width="100%" height={290}>
              <ComposedChart
                data={points}
                margin={{ top: 10, right: showAccuracySeries ? 12 : 16, left: -6, bottom: 4 }}
              >
                <defs>
                  <linearGradient id="zyrquenTrainLossFill" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#3b82f6" stopOpacity={0.32} />
                    <stop offset="95%" stopColor="#3b82f6" stopOpacity={0.02} />
                  </linearGradient>
                </defs>
                <CartesianGrid stroke="#26364d" strokeDasharray="3 3" vertical={false} />
                <XAxis
                  dataKey="step"
                  stroke="#64748b"
                  tick={{ fill: "#94a3b8", fontSize: 11 }}
                  tickFormatter={(v: number) => `#${v}`}
                  tickLine={false}
                  axisLine={{ stroke: "#26364d" }}
                />

                {showLossSeries ? (
                  <YAxis
                    yAxisId="loss"
                    stroke="#64748b"
                    tick={{ fill: "#94a3b8", fontSize: 11 }}
                    tickFormatter={(v: number) => Number(v).toFixed(2)}
                    tickLine={false}
                    axisLine={false}
                    width={52}
                  />
                ) : null}

                {showAccuracySeries ? (
                  <YAxis
                    yAxisId="accuracy"
                    orientation={showLossSeries ? "right" : "left"}
                    domain={[0, 100]}
                    stroke="#64748b"
                    tick={{ fill: "#4ade80", fontSize: 11 }}
                    tickFormatter={(v: number) => `${v}%`}
                    tickLine={false}
                    axisLine={false}
                    width={48}
                  />
                ) : null}

                <Tooltip
                  cursor={{ stroke: "rgba(34, 211, 238, 0.35)", strokeWidth: 1 }}
                  content={<PerformanceTooltip />}
                />
                <Legend
                  wrapperStyle={{ fontSize: "12px", paddingTop: "8px", color: "#94a3b8" }}
                />

                {visibleCheckpointSteps.map((ckptStep) => (
                  <ReferenceLine
                    key={`ckpt-${ckptStep}`}
                    x={ckptStep}
                    yAxisId={showLossSeries ? "loss" : "accuracy"}
                    stroke="#94a3b8"
                    strokeDasharray="3 3"
                    strokeOpacity={0.65}
                  />
                ))}

                {showLossSeries && summary.hasTrainLoss ? (
                  <Area
                    yAxisId="loss"
                    type="monotone"
                    dataKey="trainLoss"
                    name="Train Loss"
                    stroke="#3b82f6"
                    strokeWidth={2}
                    fill="url(#zyrquenTrainLossFill)"
                    dot={points.length <= 24 ? { r: 3, fill: "#60a5fa", strokeWidth: 0 } : false}
                    activeDot={{ r: 5, fill: "#60a5fa", stroke: "#101827", strokeWidth: 2 }}
                    connectNulls
                  />
                ) : null}

                {showLossSeries && summary.hasValLoss ? (
                  <Line
                    yAxisId="loss"
                    type="monotone"
                    dataKey="valLoss"
                    name="Val Loss"
                    stroke="#60a5fa"
                    strokeWidth={2}
                    strokeDasharray="5 3"
                    dot={points.length <= 24 ? { r: 3, fill: "#60a5fa", strokeWidth: 0 } : false}
                    activeDot={{ r: 5, fill: "#60a5fa", stroke: "#101827", strokeWidth: 2 }}
                    connectNulls
                  />
                ) : null}

                {showAccuracySeries && summary.hasAccuracy ? (
                  <Line
                    yAxisId="accuracy"
                    type="monotone"
                    dataKey="accuracyPct"
                    name="Accuracy (%)"
                    stroke="#22c55e"
                    strokeWidth={2}
                    dot={points.length <= 24 ? { r: 3, fill: "#4ade80", strokeWidth: 0 } : false}
                    activeDot={{ r: 5, fill: "#4ade80", stroke: "#101827", strokeWidth: 2 }}
                    connectNulls
                  />
                ) : null}
              </ComposedChart>
            </ResponsiveContainer>
          ) : (
            <div className="training-perf-skeleton" />
          )}
        </div>
      )}

      {telemetry && telemetry.checkpoints.length > 0 ? (
        <div className="training-perf-checkpoints">
          <span className="metric-label">VERIFIED CHECKPOINTS ({telemetry.checkpoints.length})</span>
          <div className="training-perf-ckpt-list">
            {telemetry.checkpoints.slice(-6).map((ckpt) => (
              <span className="training-perf-ckpt-item tabular-nums" key={`${ckpt.step}-${ckpt.file}`}>
                Step {ckpt.step} · <code>{ckpt.file}</code> · {ckpt.sha256.slice(0, 10)}…
              </span>
            ))}
          </div>
        </div>
      ) : null}
    </Panel>
  );
}
