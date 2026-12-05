// Node fallback must never report stubbed capabilities as working. Calls the real fallback functions.
import { describe, expect, it } from 'vitest';
import { runFallbackBenchmark, runFallbackCoreCommand, runFallbackDbBridge } from '../server/server_fallback.ts';

const bridge = (a: string, p: Record<string, unknown> = {}) => runFallbackDbBridge(a, p) as any;
const core = (c: string, p: Record<string, unknown> = {}) => runFallbackCoreCommand(c, p) as any;

describe('Node fallback honesty', () => {
  it('reports native core/training as not ready and uses measured disk values', () => {
    const h = core('health');
    expect(h.native_core_ready).toBe(false);
    expect(h.native_training_ready).toBe(false);
    expect(h.metrics.disk_total_gb === null || h.metrics.disk_total_gb !== 20).toBe(true);
  });

  it('BLOCKS everything that needs the Python/PyTorch core', () => {
    for (const c of ['evaluate', 'run_mission', 'run_experiment', 'run_continual_round', 'evaluate_code_model']) {
      expect(core(c).status, c).toBe('BLOCKED');
      expect(core(c).ok, c).toBe(false);
    }
    expect(runFallbackBenchmark('x').status).toBe('BLOCKED');
    for (const a of ['tool_center_execute', 'tool_center_orchestrate', 'tool_center_verify', 'tool_center_self_improve', 'iw_submit_command', 'iw_train_candidate', 'iw_promote_checkpoint', 'tool_center_engineering_benchmark']) {
      expect(bridge(a).status, a).toBe('BLOCKED');
    }
    expect(core('infer', { mode: 'model', prompt: 'hello' }).status).toBe('BLOCKED');
    expect(core('infer', { mode: 'plan', prompt: 'hello' }).status).toBe('BLOCKED');
  });

  it('workflows: only measured system_ops runs; data_pipeline and native_training are BLOCKED', () => {
    expect(core('run_workflow', { group_id: 'native_training' }).status).toBe('BLOCKED');
    expect(core('run_workflow', { group_id: 'data_pipeline' }).status).toBe('BLOCKED');
    const r = core('run_workflow', { group_id: 'system_ops', user_id: 'u' });
    expect(r.ok).toBe(true);
    const stages = JSON.parse(r.run.stages_json) as Array<{ detail: string }>;
    expect(stages.some((s) => /mem_available_mb=\d+/.test(s.detail))).toBe(true);
    expect(JSON.stringify(stages)).not.toContain('Executed in Node.js runtime');
  });

  it('tools: calc executes for real; every other tool is BLOCKED (no fake COMPLETED)', () => {
    const calc = bridge('tools_invoke', { tool_id: 'calc_compute', input: { expression: '2*(3+4)^2' }, user_id: 'u' });
    expect(calc.status).toBe('COMPLETED');
    expect(JSON.parse(calc.invocation.output_json).value).toBe(98);
    const bad = bridge('tools_invoke', { tool_id: 'calc_compute', input: { expression: 'process.exit()' }, user_id: 'u' });
    expect(bad.ok).toBe(false);
    expect(bridge('tools_invoke', { tool_id: 'doc_analyzer', input: {}, user_id: 'u' }).status).toBe('BLOCKED');
    expect(bridge('tools_invoke', { tool_id: 'workspace_fs', input: {}, user_id: 'u' }).status).toBe('BLOCKED');
  });

  it('tool center overview lists a catalog but zero executable capabilities', () => {
    const o = bridge('tool_center_overview', { user_id: 'u', user_role: 'admin' });
    expect(o.inventory.executable_capabilities).toBe(0);
    expect(o.dependency_environment.status).toBe('degraded');
    expect(o.toolkits.every((t: any) => t.execution_available === false)).toBe(true);
  });

  it('dataset ingest: real dedupe, real cross-dataset leakage block, real SHA-256 verification', () => {
    const a = core('ingest_dataset', { name: 'a', content: 'alpha one\nbeta two\nALPHA   one\ngamma three' });
    expect(a.ok).toBe(true);
    expect(a.deduplicated_removed).toBe(1);
    expect(a.dataset.total_records).toBe(3);
    expect(a.dataset.train_count + a.dataset.val_count + a.dataset.test_count).toBe(3);
    expect(a.dataset.leakage_detected).toBe(0);
    expect(core('verify_dataset', { dataset_id: a.dataset.id }).verified).toBe(true);
    const b = core('ingest_dataset', { name: 'b', content: 'beta two\ndelta four' });
    expect(b.dataset.leakage_detected).toBe(1);
    expect(b.dataset.status).toBe('LEAKAGE_BLOCKED');
    expect(b.leakage_report.overlapping_records).toBe(1);
    expect(b.leakage_report.semantic_check).toBe('NOT_RUN_NODE_FALLBACK');
  });
});
